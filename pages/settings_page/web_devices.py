"""设置页的本机闹钟和设备同步，只构造网页数据和本次可用的操作。"""

import hashlib
import ipaddress
import os
import re
import threading
from datetime import datetime
from functools import partial
import tkinter as tk
from tkinter import filedialog

import alarm
import config
import devsync
import toast
from i18n import tr
from ..sync_panel import sync_error_text, sync_state_text


class _Page:
    def __init__(self, owner):
        self.owner = owner
        self.cards = []
        self.actions = {}
        if owner._tab == 'alarm' and owner.alarm is not None:
            self._alarm()
        elif owner._tab == 'basic' and owner.sync is not None:
            self._sync()

    def _section(self, title):
        self.cards.append({'title': tr(title), 'rows': []})

    def _row(self, label, value='', kind='label', key='', action=None, **extra):
        row = dict(label=tr(label), value=value, kind=kind, **extra)
        if key:
            row['id'] = key
            if not row.get('disabled'):
                self.actions[key] = (row, action)
        self.cards[-1]['rows'].append(row)

    def _button(self, key, label, action, disabled=False):
        self._row(label, '', 'button', key, action, disabled=disabled)

    def _alarm(self):
        p = self.owner
        a, r = p.alarm, p.ringer
        cfg = a.cfg
        self._section('⏰  闹钟')
        self._row('开启 (每天重复)', '1' if cfg['on'] else '0', 'toggle', 'alarm.on',
                  lambda v: a.set(on=v == '1'))
        self._row('时间 (HH:MM)', alarm.fmt_hm(*a.hm()), 'text', 'alarm.time', self._time)
        now = datetime.now()
        co = p._co_alarm_fn()
        if co is not None:
            self._row('共时闹钟', tr('本机按「{name}」的起床时间响铃 (在 沟通 → ⏰ 里设置), 上面的开关和时间现在不生效; 铃声和音量照这里的设置.',
                                  name=p.comm.co_alarm_name()))
            at = co(now)
            status = tr('这个对象的日程里没有起床时间, 共时闹钟不会响.')
        else:
            at = a.next_ring(now)
            status = tr('闹钟已关闭')
        if at is not None:
            status = tr('下一次: {day} {t}', day=alarm.day_word(at, now), t=f'{at:%H:%M}')
        self._row('状态', status)

        self._section('🔔  铃声')
        self._row('铃声', cfg['tone'], 'select', 'alarm.tone', self._tone,
                  options=[[key, tr(label)] for key, label in alarm.TONES])
        if cfg['tone'] == 'custom':
            self._row('当前文件', os.path.basename(cfg.get('custom') or '') or tr('还没有选文件'))
            self._button('alarm.file', '选择文件…', self._pick_file)
        if r and r.ringing:
            self._button('alarm.stop', '■ 停止', r.stop)
        else:
            self._button('alarm.preview', '▶ 试听', self._preview, disabled=r is None)
        self._row('铃声会循环播放, 直到你在弹窗里关掉 (最多 5 分钟). 睡眠中也会响.')
        self._section('🔊  音量')
        self._row('音量 (%)', str(cfg['volume']), 'text', 'alarm.volume', self._volume)

    def _time(self, value):
        hm = alarm.parse_hm(value)
        if hm is None:
            toast.warn(tr('时间格式: 07:00'))
            return False
        self.owner.alarm.set(time=alarm.fmt_hm(*hm))

    def _volume(self, value):
        if not re.fullmatch('[0-9]{1,3}', value) or int(value) > 100:
            toast.warn(tr('音量应为 0 到 100 的整数.'))
            return False
        self.owner.alarm.set(volume=int(value))

    def _tone(self, value):
        a = self.owner.alarm
        if value == 'custom' and not a.cfg.get('custom'):
            self._pick_file()
        else:
            a.set(tone=value)

    def _pick_file(self):
        path = filedialog.askopenfilename(
            title=tr('选择铃声'), parent=self.owner.winfo_toplevel(),
            filetypes=[(tr('音频文件'), '*.wav *.mp3 *.m4a *.aac *.wma'), (tr('所有文件'), '*.*')])
        if path:
            self.owner.alarm.set(custom=path, tone='custom')

    def _preview(self):
        p = self.owner
        if p._ring_busy():
            toast.warn(tr('闹钟正在响.'))
        else:
            p.ringer.start(p.alarm.cfg, alarm.PREVIEW_SECONDS)

    def _sync(self):
        p = self.owner
        s = p.sync
        self._section('🔗  设备同步')
        self._row('本机', tr('{name} · 端口 {port}', name=s.my_name, port=s.port or '-'))
        if not _proxy():
            self._row('两端都使用 Proxy 断网方式时才能同步.')
        fw = getattr(s, 'firewall', None) or {}
        if fw.get('blockers'):
            self._row('Windows 防火墙里有阻止 Python 入站连接的规则, 其他设备连不进本机', ', '.join(fw['blockers'][:4]))
        elif fw.get('error'):
            self._row('没能在 Windows 防火墙里放行同步端口', fw['error'][:120])
        self._button('sync.discover', '🔍 寻找设备', partial(_discover, s))
        self._row('设备地址', getattr(p, '_sync_address', ''), 'text', 'sync.address', self._address)
        self._button('sync.connect', '按地址连接', self._connect)

        peers = s.peers()
        outgoing = (s.outgoing or {}).copy()
        busy = outgoing.get('state') in ('connecting', 'waiting')
        # 按设备显示操作，不用列表下标；发现线程更新地址后旧按钮自动失效。
        for pid, d in s.found.copy().items():
            if not pid or pid in peers or pid == s.my_id or pid != d.get('id'):
                continue
            addr, port = d['addr'], d['port']
            if not _endpoint(addr, port):
                continue
            key = _token(pid, addr, port, d['name'])
            info = f'{addr}:{port}'
            if d.get('net_mode') not in ('proxy', 'proxy_all'):
                info += '  · ' + tr('不是 Proxy 模式')
            self._row(f"{d['name']} ({d['platform']})", info)
            self._button('sync.local.' + key, '绑定 · 本机为母端', partial(self._pair, pid, d, True), busy)
            self._button('sync.remote.' + key, '绑定 · 对方为母端', partial(self._pair, pid, d, False), busy)
        text = _pair_status(outgoing)
        if text:
            self._row('绑定状态', text)
        if busy:
            self._button('sync.cancel', '取消', s.cancel_pairing)

        self._row('已绑定的设备', str(len(peers)))
        status = {st['id']: st for st in s.peer_status()}
        now = datetime.now().timestamp() * 1000
        for pid, peer in peers.items():
            role = '母端' if peer.get('mother') == pid else ('本机是母端' if peer.get('mother') == s.my_id else '')
            at = s.unbind_at(pid)
            if at:
                when = tr('将在 {t} 解除绑定', t=datetime.fromtimestamp(at / 1000).strftime('%m-%d %H:%M'))
            else:
                when = sync_state_text(peer.get('last_err'), peer.get('last_ok') or 0)
            st = status.get(pid, {})
            live = ''
            if now - float(st.get('ts', 0)) < 60_000:
                live = {'running': tr('专注中…'), 'break': tr('休息中 ☕')}.get(st.get('timer'), '')
            self._row(f"{peer['name']} ({peer['platform']})", '  ·  '.join(filter(None, (role, when, live))))
            key = _token(pid, peer.get('paired_at'), at)
            self._button('sync.unpair.' + key, '取消解除绑定' if at else '解除绑定', partial(self._unpair, pid, peer, at))
        self._button('sync.now', '立即同步', s.sync_now, disabled=not peers)

    def _address(self, value):
        value = value.strip()
        if value and not _parse_address(value):
            self.owner._sync_address = ''
            toast.warn(tr('地址格式: 192.168.1.5 或 192.168.1.5:17930'))
            return False
        self.owner._sync_address = value

    def _connect(self):
        p = self.owner
        endpoint = _parse_address(getattr(p, '_sync_address', ''))
        if not endpoint:
            toast.warn(tr('地址格式: 192.168.1.5 或 192.168.1.5:17930'))
            return False
        host, port = endpoint
        s = p.sync

        def go():
            try:
                d = s.hello(host, port)
                if (not isinstance(d, dict) or not isinstance(d.get('id'), str) or not d['id']
                        or d['id'] == s.my_id or not _endpoint(host, d.get('port', devsync.HTTP_PORT))):
                    raise ValueError(tr('无效的设备信息.'))
                s._note_found(d, host)
            except Exception as exc:
                msg = tr('连接失败: {e}', e=sync_error_text(exc))
                try:
                    p.after(0, toast.warn, msg)
                except (tk.TclError, RuntimeError):
                    pass

        threading.Thread(target=go, daemon=True).start()

    def _pair(self, pid, device, local):
        s = self.owner.sync
        if not _proxy():
            toast.warn(tr('两端都使用 Proxy 断网方式时才能同步.'))
            return False
        if not local and not toast.ask(tr('本机的设置, 名单和记录将被对方的数据替换.'), title=tr('绑定'), danger=True):
            return
        # 确认窗会运行事件循环，回来后再核对目标和绑定状态。
        d = s.found.get(pid)
        if (not d or pid in s.peers() or not _proxy() or (s.outgoing or {}).get('state') in ('connecting', 'waiting')
                or any(d.get(k) != device.get(k) for k in ('id', 'addr', 'port', 'name'))):
            return False
        s.start_pairing(d['addr'], d['port'], local)

    def _unpair(self, pid, peer, at):
        s = self.owner.sync
        name = peer['name']
        gone = peer.get('last_err') == 'unpaired'
        if at:
            ok = toast.ask(tr('取消解除和 {name} 的绑定?', name=name), title=tr('✕  取消解除绑定'))
        else:
            if gone:
                msg = tr('解除和 {name} 的绑定?', name=name)
            elif devsync.UNBIND_FREE:
                msg = tr('解除和 {name} 的绑定? (不会清空本机的数据.)', name=name)
            else:
                msg = tr('120 小时后解除和 {name} 的绑定, 并清空本机上的全部数据 ({name} 的数据不受影响). 期间可以取消.', name=name)
            ok = toast.ask(msg, title=tr('解除绑定'), danger=not devsync.UNBIND_FREE)
        if not ok:
            return
        current = s.peers().get(pid)
        if (not current or s.unbind_at(pid) != at or current.get('paired_at') != peer.get('paired_at')
                or (current.get('last_err') == 'unpaired') != gone):
            return False
        if at:
            s.cancel_unbind(pid)
            toast.info(tr('已取消解除绑定.'))
        else:
            s.request_unbind(pid)


def _proxy():
    return getattr(config, 'NET_MODE', 'adapter') in ('proxy', 'proxy_all')


def _token(*parts):
    """网页只拿到用于区分按钮的标识，不传设备记录或绑定密钥。"""
    return hashlib.sha256(repr(parts).encode('utf-8')).hexdigest()[:20]


def _endpoint(host, port):
    if not isinstance(host, str) or not 1 <= len(host) <= 253 or type(port) is not int or not 1 <= port <= 65535:
        return False
    if re.fullmatch('[0-9.]+', host):
        try:
            ipaddress.IPv4Address(host)
        except ValueError:
            return False
        return True
    return all(re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?', part) for part in host.split('.'))


def _parse_address(value):
    host, sep, text = value.partition(':')
    if sep and not re.fullmatch('[0-9]{1,5}', text):
        return None
    port = int(text) if sep else devsync.HTTP_PORT
    if _endpoint(host, port):
        return host, port


def _discover(sync):
    def go():
        try:
            sync.discover(2.5)
        except OSError:
            pass

    threading.Thread(target=go, daemon=True).start()
    toast.info(tr('正在寻找同一局域网里的 OIT…'))


def _pair_status(o):
    state = o.get('state')
    if state == 'waiting':
        return tr('配对码 {code} · 请在 {name} 上确认', code=o.get('code'), name=o.get('name'))
    if state == 'accepted':
        return tr('已绑定 {name}.', name=o.get('name'))
    if state == 'error':
        return tr('绑定失败: {e}', e=sync_error_text(o.get('error')))
    return tr({'connecting': '正在连接…', 'rejected': '对方拒绝了绑定.',
               'timeout': '对方没有在 2 分钟内确认.', 'cancelled': '已取消.'}.get(state, ''))


def cards(self) -> list:
    return _Page(self).cards


def handle(self, id, value) -> bool:
    """重建当前页允许的操作，不接受网页直接指定设备、文件路径或任意配置项。"""
    if not isinstance(id, str) or not isinstance(value, str) or len(value) > 260 or (value and not value.isprintable()):
        return False
    entry = _Page(self).actions.get(id)
    if not entry:
        return False
    row, action = entry
    kind = row['kind']
    if kind == 'button':
        if value:
            return False
        result = action()
    else:
        if kind == 'toggle' and value not in ('0', '1'):
            return False
        if kind == 'select' and not any(v == value for v, _ in row['options']):
            return False
        result = action(value)
    self.refresh()
    return result is not False
