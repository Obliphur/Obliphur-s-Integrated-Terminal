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

    def _alarm_mode(self):
        p = self.owner
        a = p.alarm
        comm = getattr(p, 'comm', None)
        if comm is not None and comm.co_alarm_pid() and comm.device() in comm.co_alarm_devs():
            return 'co'
        return 'fixed' if a.cfg['on'] else 'off'

    def _alarm(self):
        p = self.owner
        a, r = p.alarm, p.ringer
        cfg = a.cfg
        comm = getattr(p, 'comm', None)
        mode = self._alarm_mode()
        self._section('⏰  闹钟')
        mode_opts = [['off', tr('关闭')], ['fixed', tr('固定时间')]]
        if comm is not None:
            mode_opts.append(['co', tr('共时闹钟')])
        self._row('闹钟模式', mode, 'select', 'alarm.mode', self._set_mode, options=mode_opts)
        now = datetime.now()
        at = None
        if mode == 'fixed':
            self._row('时间 (HH:MM)', alarm.fmt_hm(*a.hm()), 'text', 'alarm.time', self._time)
            at = a.next_ring(now)
            status = tr('闹钟已关闭')
        elif mode == 'co' and comm is not None:
            from comm import comm_persona
            personas = [
                [comm_persona.pid_of(name), comm_persona.persona_title(name)]
                for name in comm_persona.list_personas(comm.personas)
            ]
            cur_pid = comm.co_alarm_pid()
            if personas:
                self._row('跟随人设', cur_pid, 'select', 'alarm.co_persona', self._set_co_persona, options=personas)
            co = p._co_alarm_fn()
            at = co(now) if co is not None else None
            status = tr('当前人设的日程里没有起床时间')
        else:
            status = tr('已关闭')
        if at is not None:
            status = tr('{day} {t}', day=alarm.day_word(at, now), t=f'{at:%H:%M}')
        self._row('下一次响铃', status)
        self._row('铃声', cfg['tone'], 'select', 'alarm.tone', self._tone,
                  options=[[key, tr(label)] for key, label in alarm.TONES])
        if cfg['tone'] == 'custom':
            self._row('当前文件', os.path.basename(cfg.get('custom') or '') or tr('还没有选文件'))
            self._button('alarm.file', '选择文件…', self._pick_file)
        if r and r.ringing:
            self._button('alarm.stop', '■ 停止', r.stop)
        else:
            self._button('alarm.preview', '▶ 试听', self._preview, disabled=r is None)
        self._row('音量 (%)', str(cfg['volume']), 'text', 'alarm.volume', self._volume)

    def _set_mode(self, mode):
        p = self.owner
        a = p.alarm
        comm = getattr(p, 'comm', None)
        me = comm.device() if comm is not None else ''
        if mode == 'off':
            a.set(on=False)
            if comm is not None and comm.co_alarm_pid() and me in comm.co_alarm_devs():
                rest = [d for d in comm.co_alarm_devs() if d != me]
                if rest:
                    comm.set_co_alarm_devs(rest)
                else:
                    comm.set_co_alarm('')
        elif mode == 'fixed':
            a.set(on=True)
            if comm is not None and comm.co_alarm_pid() and me in comm.co_alarm_devs():
                rest = [d for d in comm.co_alarm_devs() if d != me]
                if rest:
                    comm.set_co_alarm_devs(rest)
                else:
                    comm.set_co_alarm('')
        elif mode == 'co' and comm is not None:
            from comm import comm_persona
            a.set(on=False)
            pid = comm.co_alarm_pid()
            if not pid:
                names = comm_persona.list_personas(comm.personas)
                pid = comm_persona.pid_of(names[0]) if names else ''
            if not pid:
                toast.warn(tr('还没有可选的人设'))
                return False
            devs = list(comm.co_alarm_devs())
            if me and me not in devs:
                devs.append(me)
            comm.set_co_alarm(pid, devs)
        else:
            return False

    def _set_co_persona(self, pid):
        comm = getattr(self.owner, 'comm', None)
        if comm is None or not pid:
            return False
        me = comm.device()
        devs = list(comm.co_alarm_devs())
        if me and me not in devs:
            devs.append(me)
        comm.set_co_alarm(pid, devs)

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
        peers = s.peers()
        outgoing = (s.outgoing or {}).copy()
        busy = outgoing.get('state') in ('connecting', 'waiting')
        adding = not peers or busy or bool(getattr(p, '_sync_adding', False))
        managing = bool(getattr(p, '_sync_managing', False))
        fw = getattr(s, 'firewall', None) or {}
        has_err = any(bool(peer.get('last_err')) for peer in peers.values())

        self._section('🔗  设备同步')
        if not _proxy():
            self._row('两端都使用 Proxy 断网方式时才能同步.')
        if fw.get('blockers'):
            self._row('防火墙阻止 Python 入站连接', ', '.join(fw['blockers'][:4]))
        elif fw.get('error'):
            self._row('防火墙放行失败', fw['error'][:120])

        if peers:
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
                    live = {'running': tr('专注中'), 'break': tr('休息中')}.get(st.get('timer'), '')
                self._row(f"{peer['name']}", '  ·  '.join(filter(None, (role, when, live))))
                if managing:
                    key = _token(pid, peer.get('paired_at'), at)
                    self._button('sync.unpair.' + key, '取消解除绑定' if at else '解除绑定', partial(self._unpair, pid, peer, at))
            if has_err or managing:
                self._button('sync.now', '立即同步', s.sync_now)
            self._button('sync.toggle_add', '收起添加' if adding else '添加设备', self._toggle_add)
            self._button('sync.toggle_manage', '完成管理' if managing else '管理', self._toggle_manage)

        if adding:
            self._row('本机', tr('{name} · 端口 {port}', name=s.my_name, port=s.port or '-'))
            self._button('sync.discover', '寻找设备', partial(_discover, s))
            self._row('设备地址', getattr(p, '_sync_address', ''), 'text', 'sync.address', self._address)
            self._button('sync.connect', '手动连接', self._connect)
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

    def _toggle_add(self):
        self.owner._sync_adding = not bool(getattr(self.owner, '_sync_adding', False))

    def _toggle_manage(self):
        self.owner._sync_managing = not bool(getattr(self.owner, '_sync_managing', False))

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
