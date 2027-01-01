"""设置的按标签数据模型；共用 SettingsManager 的校验、延迟生效和原生对话框。"""

from datetime import datetime
import os
import webbrowser

import config
import recorder
import toast
import win32_dialogs
from config import COLORS
from i18n import tr
from settings_manager import APPLY_INSTANT, SETTINGS_PAGES, page_specs, chime_name
from sound_effects import EVENTS


_ALIASES = {
    'PAUSE_REWIND': '暂停专注 专注暂停 回退 倒扣',
    'BREAK_CARRY_RATE': '休息暂停 暂停休息 结余',
    'BREAK_WARN_ENABLED': '休息提醒 剩余一分钟 倒计时 提示',
    'BREAK_SOUND': '休息提醒 提示音 铃声',
    'HOUR_LOG_ENABLED': '整点提醒 每小时提醒',
    'CHIME_WAV': '整点提醒 报时 铃声',
    'WINDOW_SOUND': '窗口提醒',
    'FLOATING_TIMER_SOUND': '悬浮计时器 倒计时 计时器结束 铃声 提示音',
}
_FOCUS_TITLE = '专注确认提醒（还在吗）'


class SettingsModel:
    """无 Tkinter 继承的纯设置模型；仅借用宿主（master）调度定时回调与原生对话框父级。"""

    def __init__(self, master, settings, on_changed=None, on_sound=None,
                 on_dev_mode=None, on_font_scale=None,
                 on_theme=None, on_end_setup=None, updater=None, on_update_check=None,
                 on_update_install=None, on_update_relay=None, sync=None, achievements=None,
                 on_open_achievements=None, data_dir=None, recording=None, on_delete_record=None,
                 on_contract_theme=None, comm=None, on_open_rules=None,
                 alarm=None, ringer=None, co_alarm_fn=None, ring_busy=None,
                 username_get=None, username_set=None,
                 on_open_floating_picker=None, on_calibrate_floating_size=None,
                 on_open_floating_tool=None, on_open_reset=None):
        self.master = master
        self.comm = comm
        self.on_open_floating_picker = on_open_floating_picker
        self.on_open_reset = on_open_reset
        self.on_calibrate_floating_size = on_calibrate_floating_size
        self.on_open_floating_tool = on_open_floating_tool
        self.username_get = username_get
        self.username_set = username_set
        self.on_open_rules = on_open_rules
        self.alarm = alarm
        self.ringer = ringer
        self._co_alarm_fn = co_alarm_fn or (lambda: None)
        self._ring_busy = ring_busy or (lambda: False)
        self.sm = settings
        self.ach_store = achievements
        self.on_open_achievements = on_open_achievements
        self.data_dir = data_dir
        self.recording = recording or (lambda kind: False)
        self.on_delete_record = on_delete_record or (lambda cid, kind: None)
        self._rec_sig = {}
        self._cam_state = None
        self._cam_devices = []
        self.updater = updater
        self.on_update_check = on_update_check
        self.on_update_install = on_update_install
        self.on_update_relay = on_update_relay
        self.sync = sync
        self.on_changed = on_changed
        self.on_sound = on_sound
        self.on_dev_mode = on_dev_mode
        self.on_font_scale = on_font_scale
        self.on_theme = on_theme
        self.on_contract_theme = on_contract_theme
        self.on_end_setup = on_end_setup
        self._tab = "basic"
        self._sounds = {}
        self._ack = {}
        self._visible = False
        self.notify_changed = lambda: None

    def after(self, ms, fn, *args):
        after_fn = getattr(self.master, "after", None)
        if callable(after_fn):
            return after_fn(ms, fn, *args)
        fn(*args)
        return None

    def after_idle(self, fn, *args):
        idle_fn = getattr(self.master, "after_idle", None)
        if callable(idle_fn):
            return idle_fn(fn, *args)
        fn(*args)
        return None

    def winfo_toplevel(self):
        fn = getattr(self.master, "winfo_toplevel", None)
        return fn() if callable(fn) else self.master

    def winfo_children(self):
        return []

    def _badge(self, key: str):
        tag = self.sm.wait_tag(key)
        if tag == "instant":
            return tr("⚡ 即时生效"), COLORS["success"]
        if tag == "setup":
            return tr("⚡ 配置期内即时"), COLORS["success"]
        if tag == "free":
            return tr("⚡ 这一次修改免等待"), COLORS["success"]
        return "", COLORS["text_dim"]

    def _adapter_ok(self, key: str, value) -> bool:
        if key != "NET_MODE" or value != "adapter" or self.sm.value(key) == "adapter":
            return True
        try:
            peers = bool(self.sync and self.sync.peers())
        except Exception:
            peers = False
        if not peers:
            return True
        return toast.ask(tr("该模式没有正确适配所有功能,你真的要选择这个模式吗?"), title=tr("Adapter 断网方式"),
                         ok_text=tr("选择"), danger=True)

    def _confirm_setting_change(self, key: str, value) -> bool:
        if key != "CLI_SUBSCRIPTION_ENABLED" or not bool(value) or bool(self.sm.value(key)):
            return True
        return toast.ask(
            tr("直接在 OIT 使用 CLI 的订阅额度可能违反服务商规则并导致账号封禁,确定要开启吗?"),
            title=tr("CLI 订阅额度风险"), ok_text=tr("继续开启"),
            cancel_text=tr("取消"), danger=True)

    def _run_ui_hooks(self, keys) -> bool:
        if "FONT_SCALE" in keys and self.on_font_scale:
            self.on_font_scale()
            return True
        if ({"THEME", "THEME_AUTO_SWITCH", "THEME_AUTO_DAY", "THEME_AUTO_NIGHT",
             "THEME_AUTO_DAY_MIN", "THEME_AUTO_NIGHT_MIN"} & set(keys)) and self.on_theme:
            self.on_theme()
            return True
        if "CONTRACT_THEME" in keys and self.on_contract_theme:
            self.on_contract_theme()
            return True
        if any(k in config.PAGE_THEME_KEYS.values() for k in keys) and self.on_contract_theme:
            self.on_contract_theme()
            return True
        return False

    def _cancel(self, key: str):
        if self.sm.cancel(key):
            self.refresh()
            if self.on_changed:
                self.on_changed("cancel", key)

    def _cancel_all(self):
        n = self.sm.staged_count()
        if not n:
            return
        if not toast.ask(tr("取消全部 {n} 项待生效修改?").format(n=n), title=tr("取消待生效修改")):
            return
        self.sm.cancel_all()
        self.refresh()
        if self.on_changed:
            self.on_changed("cancel", None)

    def _end_setup(self):
        if not toast.ask(tr("结束后每次修改都要等 48 小时,不能撤销."), title=tr("结束配置期"), danger=True):
            return
        if self.on_end_setup:
            self.on_end_setup()
        self.refresh()

    def open_achievements(self):
        if callable(self.on_open_achievements):
            self.on_open_achievements()

    def _open_floating_picker_btn(self):
        if callable(self.on_open_floating_picker):
            self.on_open_floating_picker()

    def _open_floating_timer_btn(self):
        if callable(self.on_open_floating_tool):
            self.on_open_floating_tool("timer")
        elif callable(self.on_open_floating_picker):
            self.on_open_floating_picker()

    @staticmethod
    def _open_uri(uri: str):
        try:
            os.startfile(uri)
        except OSError:
            pass

    def _open_folder(self, kind: str):
        if not self.data_dir:
            return
        d = recorder.merged_dir(self.data_dir, kind)
        os.makedirs(d, exist_ok=True)
        self._open_uri(d)

    def _play_record(self, path: str):
        try:
            recorder.play(path)
        except Exception as e:
            toast.warn(tr("打不开这个录像: {e}", e=e))

    def _phone_cameras(self) -> list:
        out = []
        if self.sync is None:
            return out
        try:
            plat = self.sync.peers()
            for s in self.sync.device_states():
                if not s.get("online"):
                    continue
                p = plat.get(s["id"]) or {}
                if str(p.get("platform", "")).lower().startswith("android"):
                    out.append((str(s["id"]), str(s.get("name") or p.get("name") or "?")))
        except Exception:
            pass
        return out

    def _camera_label(self, value: str) -> str:
        value = str(value or "")
        if value.startswith("pc|"):
            for d in self._cam_devices:
                if d["id"] == value[3:]:
                    return d["name"]
            return tr("本机摄像头")
        if value.startswith("phone|"):
            pid = value[6:]
            try:
                for s in (self.sync.device_states() if self.sync is not None else []):
                    if s["id"] == pid:
                        return str(s.get("name") or "?")
            except Exception:
                pass
            return tr("手机")
        return tr("自动")

    def _build_cam_choices(self) -> tuple:
        phones = self._phone_cameras()
        choices = [("", tr("自动 (有本机摄像头就用本机)"))]
        for i, d in enumerate(self._cam_devices):
            choices.append((f"pc|{d['id']}", tr("本机 {n} · {name}", n=i + 1, name=d["name"])))
        for i, (did, name) in enumerate(phones):
            choices.append((f"phone|{did}", tr("手机 {n} · {name}", n=i + 1, name=name)))
        cur = str(self.sm.value("REC_CAMERA") or "")
        missing = bool(cur) and not any(v == cur for v, _l in choices)
        if missing:
            choices.append((cur, tr("不可用: {name}", name=self._camera_label(cur))))
        return choices, missing, phones

    def show(self):
        self._visible = True
        self.refresh()

    def hide(self):
        self._visible = False

    def show_tab(self, key):
        self._tab = key if key in dict(SETTINGS_PAGES) else 'basic'
        self.refresh()

    def refresh(self):
        if self._visible:
            self.notify_changed()

    def refresh_sync(self):
        if self._tab in ('basic', 'extra', 'record'):
            self.refresh()

    def refresh_alarm(self):
        if self._tab == 'alarm':
            self.refresh()

    def refresh_achievements(self):
        if self._tab == 'basic':
            self.refresh()

    def _sync_widget(self, key):
        self._ack[key] = self._ack.get(key, 0) + 1

    def _modules(self):
        if self._tab in ('comm', 'extra'):
            from . import web_mc
            yield web_mc
        if self._tab in ('comm', 'models'):
            from . import web_comm
            yield web_comm
        if self._tab in ('basic', 'alarm'):
            from . import web_devices
            yield web_devices
        if self._tab in ('basic', 'extra', 'record', 'floating'):
            from . import web_tools
            yield web_tools

    def _basic(self):
        cards = []
        def button(key, label):
            return dict(id=key, label=label, kind='button')
        left = self.sm.setup_left_seconds()
        if left > 0:
            cards.append(dict(title=f'配置期 · 还剩 {left//3600} 小时 {left%3600//60} 分',
                              rows=[button('end_setup', '结束配置期')]))
        if self.username_get and self.username_set:
            cards.append(dict(title='用户名', rows=[dict(kind='text', label='用户名', id='username',
                                                       value=str(self.username_get() or ''))]))
        u = self.updater
        if u is not None:
            status = {'checking': '正在检查…', 'latest': '已是最新版本', 'available': f'发现新版本 {u.latest_text}',
                      'downloading': '正在下载更新…', 'installed': f'已更新到 {u.latest_text}，重启后生效',
                      'dev': '开发版，请使用 git pull 更新', 'error': f'检查 / 更新失败：{u.error}'}.get(u.state, '')
            rows = [dict(kind='label', label=status)] if status else []
            rows.append(button('check', '检查更新'))
            if u.state == 'available':
                rows.append(button('install', '立即更新'))
            rows += [button('relay', '发给其他设备'), button('releases', '发布页')]
            cards.append(dict(title=f'当前版本 {config.APP_VERSION}', rows=rows))
        if getattr(self, 'on_open_reset', None):
            cards.append(dict(title='数据重置', rows=[dict(id='open_reset', label='重置并清除数据…', kind='button', danger=True)]))
        return cards

    def _field_options(self, key):
        pairs = self.sm.labeled_values(key, translate=True)
        if key in EVENTS:
            for path in (self.sm.value(key), self._sounds.get(key)):
                if path and path not in dict(pairs):
                    pairs.append((path, chime_name(path)))
        return {str(value): (value, label) for value, label in pairs}

    def _field(self, spec):
        key = spec['key']
        number = spec['kind'] == 'num'
        options = self._field_options(key)
        value = self.sm.ui_number(key) if number else self._sounds.get(key, self.sm.value(key))
        if key in EVENTS and not value:
            value = '__builtin__'  # 旧配置以空串表示默认提示音，下拉框使用选项值。
        label = spec.get('short') or spec.get('label') or key
        if key in config.WEEKDAY_KEYS:
            if config.WEEKDAY_KEYS.index(key) == datetime.now().weekday():
                label += '（今天）'
            label += ' → ' + config.fmt_hm(config.DAILY_LIMIT * float(self.sm.value(key)))
        pending = ''
        if self.sm.is_staged(key):
            target = self.sm.display_value(key, self.sm.staged(key)['value'])
            pending = f'待生效：{target} · {self.sm.apply_at_text(key)}'
        return dict(id=key, label=label, value=str(value), kind='select' if options and spec['kind']!='instant' else 'text',
                    options=[[v, lab] for v, (_, lab) in options.items()], unit=spec.get('unit',''),
                    modified=self.sm.value(key) != config.DEFAULT_SETTINGS.get(key),
                    pending=pending, badge=self._badge(key)[0], sound=key in EVENTS,
                    group=spec.get('group') or ('numbers' if number else 'options'),
                    instant=spec['kind']=='choice' and spec['apply']==APPLY_INSTANT,
                    ack=self._ack.get(key, 0))

    def _search_items(self):
        yield 'comm', 'mc.autostart', '自启动', 'Minecraft 场景环境 我的房间'
        yield 'extra', 'mc.status', 'Minecraft', '登录 游戏资源 修复 Java'
        # 只索引可见项的元数据，不加载其他页的设备、档案或动态卡片。
        for page, _ in SETTINGS_PAGES:
            for group in page_specs(page):
                for spec in group:
                    key = spec['key']
                    yield page, key, spec['label'], _ALIASES.get(key, '')
        yield 'timer', 'focus.check', _FOCUS_TITLE, '专注提醒 确认窗 超时 FOCUS_CHECK_EVERY FOCUS_CHECK_GRACE'
        if self.on_open_rules:
            yield 'net', 'rules', '规则', '名单 黑名单 白名单 过滤模式'
        if self.sm.in_setup():
            yield 'basic', 'end_setup', '结束配置期', ''
        if self.username_get and self.username_set:
            yield 'basic', 'username', '用户名', ''
        if getattr(self, 'on_open_reset', None):
            yield 'basic', 'open_reset', '重置并清除数据', '重置 清空 删除数据'
        if self.sync is not None:
            yield 'basic', 'sync.address', '设备同步', '绑定 设备地址'
        if self.updater is not None:
            yield 'basic', 'check', '检查更新', '版本'
        if self.alarm is not None:
            for key, label in [('mode', '闹钟模式'), ('time', '闹钟时间'), ('co_persona', '共时闹钟人设'),
                               ('tone', '铃声'), ('volume', '音量')]:
                yield 'alarm', 'alarm.' + key, label, '共时闹钟 闹钟'
        if self.comm is not None:
            from .web_comm import _MODELS
            yield 'models', 'models.api', '新增/修改 AI 配置', 'API'
            for role, title in _MODELS:
                yield 'models', 'models.' + role, title, ''
            for key, label in [('persona', '人设管理'), ('primary_persona', '主人设与伴侣设定'),
                               ('user_profile', '身份背景'), ('answer_images', '解答图片'),
                               ('pro_lang', '主动谈话语言'), ('sched_follow', '日程跟随'),
                               ('room_npc_chat', '情景房间 · 角色对话'),
                               ('room_npc_interval', '触发间隔'), ('room_npc_prob', '每次触发概率'),
                               ('room_npc_idle_min', '注意力半衰期'), ('show_avatar', '显示头像')]:
                yield 'comm', key, label, '高级参数' if key.startswith('room_npc_') and key != 'room_npc_chat' else ''
            yield 'extra', 'voice.settings', 'AI 语音配置', ''
        yield 'extra', 'external.choose', '外部软件安装位置', '公共安装目录 组件管理'
        yield 'record', 'camera.pick', '选择摄像头', '录像 目光 刻痕 设备'
        yield 'floating', 'floating.hotkey', '悬浮工具箱快捷键', '热键 网页工具 小工具 计时器'
        yield 'floating', 'floating.size', '悬浮窗默认大小', ''
        yield 'floating', 'floating.timer.autostart', '自动启动悬浮计时器', '计时器 自启动 正计时 倒计时'
        for key, label in [('comp.lasso', 'Process Lasso'), ('comp.java', 'Android 构建 Java'),
                           ('comp.cli', '订阅 CLI'), ('comp.obsidian', 'Obsidian'),
                           ('comp.semantic', '本地语义检索'), ('comp.eng_tts', '英语语音'),
                           ('comp.music', '音乐工具')]:
            yield 'extra', key, label, '组件管理 Edge Kokoro Piper 朗读' if key == 'comp.eng_tts' else '组件管理'

    def web_model(self):
        cards = self._basic() if self._tab == 'basic' else []
        if self._tab == 'timer':
            cards.append(dict(title=_FOCUS_TITLE, rows=[dict(kind='label', id='focus.check',
                label=f'普通专注每 {config.FOCUS_CHECK_EVERY // 60} 分钟一次，合约专注每 40–60 分钟一次。'
                      f'{config.FOCUS_CHECK_GRACE // 60} 分钟内未确认将自动结束专注。')]))
        if self._tab == 'net' and self.on_open_rules:
            cards.append(dict(title='规则', rows=[dict(kind='button', id='rules', label='打开')]))
        for module in self._modules():
            cards.extend(module.cards(self))
        choices, nums = page_specs(self._tab)
        due = int(self.sm.seconds_until_next() or 0)
        n = self.sm.staged_count()
        status = f'待生效修改 {n} 项 · 最近一项 {due//3600} 小时 {due%3600//60} 分后生效' if n else '当前没有待生效的修改'
        return dict(view='settings', tabs=SETTINGS_PAGES, tab=self._tab, cards=cards, search=list(self._search_items()),
                    current={spec['key']: self.sm.display_value(spec['key'], self.sm.value(spec['key']))
                             for page, _ in SETTINGS_PAGES for group in page_specs(page) for spec in group
                             if spec['kind'] in ('choice', 'num') and spec['key'] not in EVENTS},
                    fields=[self._field(s) for s in choices + nums], status=status, pending=n)

    def _submit(self, data, specs):
        if not isinstance(data, dict) or not data.keys() <= specs.keys():
            return False
        staged = instant = 0
        hooks, errors = [], []
        for key, raw in data.items():
            spec = specs[key]
            if not isinstance(raw, str):
                return False
            options = self._field_options(key)
            if spec['kind'] == 'num':
                value = self.sm.from_ui_number(key, raw)
            elif spec['kind'] == 'instant':
                value = options[raw][0] if raw in options else self.sm._coerce(key, raw.strip())
            elif raw in options:
                value = options[raw][0]
            else:
                return False
            if not self._confirm_setting_change(key, value) or not self._adapter_ok(key, value):
                self._sync_widget(key)
                continue
            status, msg = self.sm.stage(key, value)
            if status == 'invalid':
                errors.append(msg)
                continue
            self._sync_widget(key)
            self._sounds.pop(key, None)
            if status == 'dev' and self.on_dev_mode:
                self.on_dev_mode(config.dev_mode_enabled())
            if status == 'instant':
                instant += 1
                hooks.append(key)
            elif status == 'staged':
                staged += 1
            if status in ('staged','instant') and self.on_changed:
                self.on_changed(status, key)
        if errors:
            toast.warn('\n'.join(errors))
        elif instant or staged:
            toast.success(' · '.join(v for v in (f'{instant} 项已生效' if instant else '',
                                                f'{staged} 项已提交' if staged else '') if v))
        elif not data:
            toast.info('没有需要保存的修改')
        if hooks:
            self.after_idle(lambda: self._run_ui_hooks(hooks))
        return True

    def web_action(self, body):
        key, value = str(body.get('id', '')), body.get('value', '')
        op = body.get('type')
        if op == 'tab' and key in dict(SETTINGS_PAGES):
            self.show_tab(key)
            return True
        if op == 'save' and key == self._tab:
            return self._submit(value, {s['key']:s for group in page_specs(self._tab) for s in group})
        if op == 'cancel':
            if key == 'all':
                self._cancel_all()
            elif any(s['key']==key for group in page_specs(self._tab) for s in group):
                self._cancel(key)
            else:
                return False
            return True
        if self._tab == 'sound' and key in EVENTS:
            if op == 'pick':
                path = win32_dialogs.open_file(parent=self.winfo_toplevel(), title='选择提示音',
                                               filetypes=[('音频文件', '*.wav *.mp3')])
                if path:
                    self._sounds[key] = path
                    self._sync_widget(key)
                return True
            if op == 'preview' and value in self._field_options(key):
                if key == 'CHIME_WAV' and self.on_sound:
                    self.on_sound(value)
                else:
                    import sound_effects
                    sound_effects.play(key, self.data_dir or config.app_data_dir(), value)
                return True
        if op != 'card' or not isinstance(value, str):
            return False
        if self._tab == 'basic':
            if key == 'username' and self.username_set:
                name = value.strip()[:40]
                if name:
                    self.username_set(name)
                else:
                    toast.warn('用户名不能为空')
                return True
            if key == 'releases':
                import updater
                webbrowser.open(updater.RELEASES_PAGE)
                return True
            callbacks = dict(achievements=self.open_achievements, open_reset=getattr(self, 'on_open_reset', None),
                             check=self.on_update_check,
                             relay=self.on_update_relay, end_setup=self._end_setup if self.sm.in_setup() else None,
                             install=self.on_update_install if self.updater and self.updater.state=='available' else None)
            if key in callbacks and callbacks[key]:
                callbacks[key]()
                return True
        if self._tab == 'net' and key == 'rules' and self.on_open_rules:
            self.on_open_rules()
            return True
        return any(module.handle(self, key, value) for module in self._modules())


CSS = r"""
#body{display:flex;flex-direction:column;overflow:hidden;padding:0;container-type:inline-size;overflow-wrap:anywhere;gap:0}
.app{max-width:86em;width:100%;margin:auto;padding:14px clamp(12px,2.4vw,28px) 12px}
/* 顶部居中搜索栏 */
.st-search{position:relative;flex:none;width:min(100%,38em);margin:2px auto 14px}
.st-search input{width:100%;min-width:0;padding:8px 14px;border-radius:999px;background:var(--bg-card);border:1px solid var(--border);transition:border-color .15s,box-shadow .15s}
.st-search input:hover{border-color:var(--accent)}
.st-search input:focus{border-color:var(--accent);box-shadow:0 0 0 3px color-mix(in srgb,var(--accent) 16%,transparent)}
.st-hits:not(:empty){position:absolute;inset:calc(100% + 6px) 0 auto;z-index:20;max-height:50vh;overflow:auto;background:var(--bg-card);border:1px solid var(--border);border-radius:12px;padding:6px;box-shadow:0 10px 28px rgba(0,0,0,.14)}
.st-hits button{display:block;width:100%;text-align:left;white-space:normal;background:transparent;border:0;border-radius:8px;padding:8px 11px;color:var(--text);transition:background .12s,color .12s}
.st-hits button:hover,.st-hits button:focus-visible{background:color-mix(in srgb,var(--accent) 12%,var(--bg));color:var(--accent);outline:0}
.st-hits .st-line{padding:10px 12px;color:var(--text-dim);justify-content:center}
.st-hit{outline:2px solid var(--accent);outline-offset:-2px;border-radius:8px;background:color-mix(in srgb,var(--accent) 7%,transparent)}
html[data-theme-name^="serene"] .st-main{display:flex;flex-direction:column}
html[data-theme-name^="serene"] .st-main .card{border-radius:var(--r-md);border-color:var(--hairline);box-shadow:var(--lift);padding:var(--sp-1) var(--sp-5)}
html[data-theme-name^="serene"] .st-main .card.is-danger-zone{order:9;border-color:color-mix(in srgb,var(--danger) 28%,var(--hairline))}
html[data-theme-name^="serene"] .st-line+.st-line{border-top-color:var(--hairline)}
html[data-theme-name^="serene"] .st-editor input:not([type=checkbox]),
html[data-theme-name^="serene"] .st-editor select,
html[data-theme-name^="serene"] .st-actions button,
html[data-theme-name^="serene"] .st-foot button{min-height:36px;border-radius:var(--r-sm)}
html[data-theme-name^="serene"] .st-tabs{border-right-color:var(--hairline)}
html[data-theme-name^="serene"] .st-tabs button{border-radius:var(--r-sm)}
html[data-theme-name^="serene"] .st-tabs button.accent{background:var(--wash-strong);border-color:transparent;box-shadow:inset 3px 0 var(--accent)}
html[data-theme-name^="serene"] .st-hit{outline:none;background:var(--wash);box-shadow:inset 3px 0 var(--accent);border-radius:var(--r-sm)}
html[data-theme-name^="serene"] .st-search input{border-radius:var(--r-pill);border-color:var(--hairline)}
html[data-theme-name^="serene"] .st-hits:not(:empty){border-radius:var(--r-md);box-shadow:var(--lift-float);border-color:var(--edge)}
html[data-theme-name^="serene"] .st-foot{border-top-color:var(--hairline)}
.st-theme-prev{display:inline-flex;align-items:center;gap:6px;padding:4px 8px;border-radius:8px;border:1px solid var(--border);flex:none}
.st-theme-prev i{display:inline-block;width:12px;height:12px;border-radius:3px;border:1px solid rgba(128,128,128,.25)}
/* 双栏工作区（对齐课程页 .workspace-shell）：左固定分类导航 + 右内容滚动区 */
.st-shell{flex:1;min-height:0;display:grid;grid-template-columns:clamp(10.5em,18vw,13em) minmax(0,1fr);grid-template-rows:minmax(0,1fr);gap:clamp(12px,2vw,24px);align-items:stretch}
.st-tabs{display:flex;flex-direction:column;gap:3px;min-width:0;min-height:0;overflow-y:auto;overflow-x:hidden;padding:2px 12px 6px 0;border-right:1px solid var(--border);scrollbar-gutter:stable}
.st-tabs button{width:100%;display:flex;align-items:center;text-align:left;font-size:.93em;padding:8px 12px;font-weight:500;border-radius:8px;border:1px solid transparent;background:transparent;color:var(--text-dim);white-space:nowrap;flex-shrink:0;transition:background .14s,color .14s,border-color .14s}
.st-tabs button:not(.accent):hover{background:color-mix(in srgb,var(--accent) 9%,var(--bg-card));color:var(--text);border-color:transparent;filter:none}
.st-tabs button.accent{background:color-mix(in srgb,var(--accent) 14%,var(--bg-card));color:var(--accent);border-color:color-mix(in srgb,var(--accent) 28%,var(--border));font-weight:650;filter:none}
.st-tabs button:focus-visible{outline:2px solid var(--accent);outline-offset:1px}
.st-content{min-width:0;min-height:0;display:flex;flex-direction:column}
.st-main .st-filtered{display:none}
.st-line.modified .st-name label::before{content:"● ";font-size:.75em;color:var(--accent)}
.st-main{overflow-y:auto;min-height:0;flex:1;scrollbar-gutter:stable;padding:2px 6px 6px 0}
/* 卡片与表单行 */
.st-main .card{padding:4px 1.25em;margin:0 0 14px;border-radius:12px;line-height:1.5;background:var(--bg-card);border:1px solid var(--border)}
.st-main .card:last-child{margin-bottom:0}
.st-details>summary{padding:12px 0;font-size:.98em;font-weight:650;color:var(--text-dim);cursor:pointer;list-style:none;display:flex;align-items:center;justify-content:space-between}
.st-details>summary::-webkit-details-marker{display:none}
.st-details>summary::after{content:"展开";font-size:.82em;font-weight:500;color:var(--text-dim)}
.st-details[open]>summary{color:var(--text);border-bottom:1px solid color-mix(in srgb,var(--border) 75%,transparent);margin-bottom:2px}
.st-details[open]>summary::after{content:"收起"}
.card>strong{display:block;padding:13px 0 6px;font-size:1.03em;font-weight:700;letter-spacing:-.01em;color:var(--text)}
.st-line,.st-info,.st-name,.st-editor,.st-actions,.st-pending,.st-foot{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.st-line{padding:12px 0;column-gap:1.25em;justify-content:space-between}
.st-line+.st-line{border-top:1px solid color-mix(in srgb,var(--border) 75%,transparent)}
.st-info,.st-name{flex:1 1 11em;min-width:0;gap:4px .75em;white-space:pre-wrap}
.st-name label{font-weight:500;color:var(--text)}
.st-info span{flex:auto;text-align:right;color:var(--text-dim)}
.st-info:only-child{flex-basis:100%}
.st-info+.st-actions{margin-left:auto}
.st-actions{max-width:100%;gap:6px}
.st-actions button,.st-foot button{max-width:100%;padding:6px 12px;border-radius:8px;font-size:.9em;transition:background .14s,border-color .14s,color .14s,filter .14s}
.st-actions button:not(.accent):not(.danger),.st-foot button:not(.accent):not(.danger){background:var(--bg);border-color:var(--border);color:var(--text)}
.st-actions button:not(.accent):not(.danger):hover:not(:disabled),.st-foot button:not(.accent):not(.danger):hover:not(:disabled){border-color:var(--accent);color:var(--accent);background:color-mix(in srgb,var(--accent) 8%,var(--bg));filter:none}
.st-editor{width:min(100%,21em);justify-content:flex-end;gap:8px}
.st-editor input:not([type=checkbox]),.st-editor select,.st-editor textarea{min-width:0;flex:1 1 8em;width:100%;max-width:100%;background:var(--bg);color:var(--text);border:1px solid var(--border);border-radius:8px;padding:6px 10px;transition:border-color .14s,box-shadow .14s}
.st-editor input:not([type=checkbox]):hover:not(:disabled),.st-editor select:hover:not(:disabled),.st-editor textarea:hover:not(:disabled){border-color:var(--accent)}
.st-editor input:not([type=checkbox]):focus,.st-editor select:focus,.st-editor textarea:focus{border-color:var(--accent);box-shadow:0 0 0 2px color-mix(in srgb,var(--accent) 16%,transparent);outline:0}
/* 开关控件：原生 checkbox 视觉美化，保留 checked 与键盘可访问性 */
.st-editor input[type=checkbox]{appearance:none;-webkit-appearance:none;position:relative;flex:0 0 auto;width:40px;height:22px;margin:0;border-radius:999px;background:var(--border);border:1px solid transparent;cursor:pointer;transition:background .18s,border-color .18s}
.st-editor input[type=checkbox]::before{content:"";position:absolute;top:2px;left:2px;width:16px;height:16px;border-radius:50%;background:var(--bg-card);box-shadow:0 1px 2px rgba(0,0,0,.22);transition:transform .18s}
.st-editor input[type=checkbox]:checked{background:var(--accent-fill)}
.st-editor input[type=checkbox]:checked::before{transform:translateX(18px);background:var(--on-accent-fill)}
.st-editor input[type=checkbox]:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.st-editor input[type=checkbox]:disabled{opacity:.45;cursor:not-allowed}
.st-editor textarea{font:inherit;min-height:92px;padding:9px 11px;resize:vertical;line-height:1.55}
.st-textarea .st-editor{width:100%}
.st-toggle .st-editor{width:auto}
.st-sound .st-name{flex-basis:12em}
.st-sound label{min-width:6em}
.st-sound .st-editor{flex:1 1 24em;max-width:32em}
.st-number .st-editor{width:auto;max-width:100%;flex-wrap:nowrap;margin-left:auto}
.st-number input:not([type=checkbox]){width:7em;flex:0 1 7em;text-align:right;font-variant-numeric:tabular-nums}
.st-number .st-unit{flex:0 0 2.2em;color:var(--text-dim);font-size:.9em}
.st-name small,.st-foot span{color:var(--text-dim);font-size:.87em}
.st-pending{color:var(--warn);flex-basis:100%;justify-content:space-between;padding:7px 10px;border-radius:8px;background:color-mix(in srgb,var(--warn) 10%,transparent);border:1px solid color-mix(in srgb,var(--warn) 26%,transparent)}
.st-pending button{font-size:.86em;padding:4px 10px;border-radius:7px;border-color:color-mix(in srgb,var(--warn) 38%,var(--border));background:transparent;color:var(--warn)}
.st-pending button:hover{background:color-mix(in srgb,var(--warn) 14%,transparent);border-color:var(--warn);filter:none}
/* 底部操作栏 */
.st-foot{flex:none;padding:11px 4px 2px 0;border-top:1px solid var(--border);margin-top:10px}
.st-foot span{flex:1 1 12em}
.st-foot button.accent{border-radius:8px;padding:7px 15px;font-weight:600}
.st-foot button.accent:hover:not(:disabled){filter:brightness(1.06)}
.st-foot:empty{display:none}
/* 窄窗口优雅退化为顶部单行横向可滚动标签条 */
@container (max-width:50em){
  .st-search{width:100%;margin-bottom:10px}
  .st-shell{grid-template-columns:minmax(0,1fr);grid-template-rows:auto minmax(0,1fr);gap:10px}
  .st-tabs{flex-direction:row;flex-wrap:nowrap;overflow-x:auto;overflow-y:hidden;padding:0 0 8px;border-right:0;border-bottom:1px solid var(--border);scrollbar-gutter:auto;gap:6px}
  .st-tabs button{width:auto;padding:6px 12px}
  .st-main{padding-right:4px}
}
@container (max-width:41em){
  .st-sound .st-name{flex-basis:100%}
  .st-sound .st-editor{max-width:100%}
}
@container (max-width:34em){
  .st-main .card{padding:4px .9em;border-radius:10px}
  .st-editor,.st-foot span{flex-basis:100%}
  .st-toggle .st-editor,.st-number .st-editor{flex-basis:auto}
  .st-foot{justify-content:flex-end}
}
@container (max-width:24em){
  .st-foot{gap:6px;padding-top:8px;margin-top:8px}
  .st-foot button{font-size:.86em;padding:6px 10px}
  .st-editor,.st-actions{gap:6px}
}
"""
JS = r"""
const root=$('body');
function add(p,tag,cls='',text=''){
  const el=document.createElement(tag);el.className=cls;el.textContent=text;p.append(el);return el;
}
function btn(p,title,fn,cls=''){
  const b=add(p,'button',cls,title);b.type='button';b.onclick=fn;return b;
}
function locate(key){
  if(state.onlyChanged){state.onlyChanged=false;state.filter?.()}
  const target=[...main.querySelectorAll('[data-key]')].find(el=>el.dataset.key===key);
  if(!target)return;
  const det=target.closest('details');
  if(det)det.open=true;
  const row=target.closest('.st-line')||target;
  main.querySelector('.st-hit')?.classList.remove('st-hit');
  row.classList.add('st-hit');
  row.tabIndex=-1;row.focus({preventScroll:true});
  row.scrollIntoView({block:'center',behavior:'instant'});
  clearTimeout(state.highlight);
  state.highlight=setTimeout(()=>row.classList.remove('st-hit'),3000);
}
if(!root.settings){
  const search=add(root,'div','st-search'),input=add(search,'input'),hits=add(search,'div','st-hits');
  input.type='search';input.placeholder='搜索全部设置';input.setAttribute('aria-label',input.placeholder);
  const shell=add(root,'div','st-shell'),tabs=add(shell,'div','st-tabs'),content=add(shell,'div','st-content');
  const main=add(content,'div','st-main'),foot=add(content,'div','st-foot');
  tabs.setAttribute('role','tablist');
  root.settings={tabs,main,foot,drafts:new Map(),positions:new Map()};
  const names=new Map(m.tabs);
  function results(){
    hits.replaceChildren();
    const q=input.value.trim().toLowerCase();
    if(!q)return;
    const terms=q.split(/\s+/);
    for(const [page,key,label,aliases] of state.items){
      const text=[names.get(page),label,key,aliases].join(' ').toLowerCase();
      if(!terms.every(t=>text.includes(t)))continue;
      const value=state.current?.[key];
      btn(hits,names.get(page)+'  ›  '+label+(value?'　·　'+value:''),()=>{
        input.value='';hits.replaceChildren();
        if(page===state.tab)locate(key);
        else{state.jump={page,key};action(page,'tab')}
      });
    }
    if(!hits.children.length)add(hits,'div','st-line','未找到相关设置');
    hits.scrollTop=0;
  }
  input.oninput=input.onfocus=results;
  search.onfocusout=e=>{if(!search.contains(e.relatedTarget))hits.replaceChildren()};
  search.onkeydown=e=>{
    if(e.isComposing)return;
    if(e.key==='Escape'){input.value='';hits.replaceChildren();input.focus()}
    if(e.target===input&&e.key==='Enter')hits.querySelector('button')?.click();
    if(e.key==='ArrowDown'||e.key==='ArrowUp'){
      e.preventDefault();
      const list=[input,...hits.querySelectorAll('button')];
      list[(list.indexOf(e.target)+(e.key==='ArrowDown'?1:-1)+list.length)%list.length].focus();
    }
  };
  for(const [id,title] of m.tabs)btn(tabs,title,()=>{state.jump=null;action(id,'tab')}).dataset.tab=id;
}
const state=root.settings,{main,tabs,foot,drafts,positions}=state;
state.items=m.search;state.current=m.current;
const changed=state.tab!==m.tab;
if(changed){
  if(state.tab)positions.set(state.tab,main.scrollTop);
  state.tab=m.tab;state.onlyChanged=false;state.filter=null;
  main.replaceChildren();foot.replaceChildren();
  for(const b of tabs.children){b.classList.toggle('accent',b.dataset.tab===m.tab);b.setAttribute('aria-pressed',String(b.dataset.tab===m.tab))}
}
const tab=m.tab;
const save=data=>action(tab,'save',data);
function renderEditor(row,r,field){
  row.classList.add('st-'+r.kind);
  row.classList.toggle('modified',!!r.modified || !!r.pending);
  if(r.sound)row.classList.add('st-sound');
  if(field&&r.group!=='options')row.classList.add('st-number');
  const name=add(row,'div','st-name');
  const label=add(name,'label','',r.label||'');
  if(r.badge)add(name,'small','',r.badge);
  const editor=add(row,'div','st-editor');
  const el=add(editor,r.kind==='select'?'select':r.kind==='textarea'?'textarea':'input');
  el.dataset.key=r.id;el.id='field-'+r.id;label.htmlFor=el.id;el.disabled=!!r.disabled;
  const draft=field?drafts.get(r.id):null;
  const val=draft?.value??r.value??'';
  if(r.kind==='select')for(const [v,t] of r.options||[]){const o=add(el,'option','',t);o.value=v}
  if(r.kind==='toggle'){el.type='checkbox';el.checked=String(val)==='1'}else el.value=val;
  const read=()=>r.kind==='toggle'?(el.checked?'1':'0'):el.value;
  if(!field){
    el.onchange=()=>action(r.id,'card',read());
    if(el.tagName==='INPUT'&&r.kind==='text')el.onkeydown=e=>{if(e.key==='Enter'&&!e.isComposing)el.blur()};
    return;
  }
  function stage(){save({[r.id]:read()})}
  el.oninput=()=>drafts.set(r.id,{value:read(),ack:r.ack});
  if(r.instant)el.onchange=stage;
  if(r.unit)add(editor,'span','st-unit',r.unit);
  if(!r.instant){
    const actions=add(editor,'div','st-actions');
    if(r.sound){
      btn(actions,'选择音频…',()=>action(r.id,'pick'));
      btn(actions,'试听',()=>action(r.id,'preview',read()));
    }
    btn(actions,'提交',stage);
    el.onkeydown=e=>{if(e.key==='Enter'&&!e.isComposing)stage()};
  }
  if(r.pending){
    const pending=add(row,'div','st-pending');
    add(pending,'small','',r.pending);
    btn(pending,'取消这项修改',()=>action(r.id,'cancel'));
  }
}
// 连续操作共用一排，跟随前面的状态或标题，遇到下一项就另起一排。
function renderCard(box,c){
  let host=box;
  if(c.collapsible){
    const det=add(box,'details','st-details');
    if(c.open)det.open=true;
    add(det,'summary','',c.title||'更多选项');
    host=det;
  }
  let row=null,actions=null;
  if(!c.collapsible&&c.title&&!(c.rows.length===1&&c.rows[0].label===c.title)){
    if(c.rows[0]?.kind==='button')row=add(host,'div','st-line');
    add(row||host,'strong','',c.title);
  }
  for(const r of c.rows){
    if(r.kind!=='button'){
      actions=null;
      row=add(host,'div','st-line');
      if(r.kind==='label'){
        if(r.id)row.dataset.key=r.id;
        const info=add(row,'div','st-info',r.label||'');
        if(r.value)add(info,'span','',r.value);
      }else{
        renderEditor(row,r,false);
        row=null;
      }
      continue;
    }
    if(!actions)actions=add(row||add(host,'div','st-line'),'div','st-actions');
    const b=btn(actions,r.label,()=>action(r.id,'card',''),r.danger?'danger':'');b.disabled=!!r.disabled;b.dataset.key=r.id;
    if(r.value)add(actions,'small','',r.value);
  }
}
// 按配置表分组选项和数值。逐行更新，避免倒计时和其他字段的提交打断输入。
let index=0;
function card(c){
  const old=main.children[index++],sig=JSON.stringify(c);
  if(old?.sig===sig)return;
  if(old?.contains(document.activeElement)&&document.activeElement.matches('input:not([type=checkbox]),textarea,select'))return;
  const box=document.createElement('section');box.className='card';box.sig=sig;
  renderCard(box,c);
  if(c.collapsible && old?.querySelector('summary')?.textContent===c.title && old.querySelector('details[open]'))box.querySelector('details').open=true;
  if(box.querySelector('.st-actions button.danger') && !box.querySelector('input,select,textarea'))box.classList.add('is-danger-zone');
  if(old)old.replaceWith(box);else main.append(box);
}
function fields(group,rows){
  const title={sleep:'睡觉时间',weekday:'每日联网倍率'}[group];
  let box=main.children[index++];
  if(box?.dataset.group!==group){
    const old=box;
    box=document.createElement('section');box.className='card st-fields';box.dataset.group=group;
    if(title)add(box,'strong','',title);
    if(old)old.replaceWith(box);else main.append(box);
  }
  const offset=title?1:0;
  rows.forEach((r,i)=>{
    if(drafts.get(r.id)?.ack!==r.ack)drafts.delete(r.id);
    const old=box.children[i+offset],sig=JSON.stringify(r);
    if(old?.sig===sig)return;
    const row=document.createElement('div');row.className='st-line';row.sig=sig;
    renderEditor(row,r,true);
    if(old)old.replaceWith(row);else box.append(row);
  });
  while(box.children.length>rows.length+offset)box.lastChild.remove();
}
const groups=new Map();
for(const r of m.fields){
  if(!groups.has(r.group))groups.set(r.group,[]);
  groups.get(r.group).push(r);
}
if(tab!=='basic')for(const c of m.cards)card(c);
for(const [group,rows] of groups)fields(group,rows);
if(tab==='basic')for(const c of m.cards)card(c);
while(main.children.length>index)main.lastChild.remove();
if(m.fields.length){
  if(!foot.children.length){
    add(foot,'span');
    state.filterButton=btn(foot,'只看已修改',()=>{state.onlyChanged=!state.onlyChanged;state.filter()});
    btn(foot,'保存本页修改',()=>{
      const data={};for(const r of m.fields)if(drafts.has(r.id))data[r.id]=drafts.get(r.id).value;
      save(data);
    },'accent');
    btn(foot,'取消全部待生效修改',()=>action('all','cancel'));
  }
  state.filter=()=>{
    let count=0;
    for(const box of main.children){
      let visible=false;
      for(const row of box.querySelectorAll('.st-line')){
        const field=row.querySelector('.st-editor [data-key]');
        const show=row.classList.contains('modified') || (field && drafts.has(field.dataset.key));
        if(show){visible=true;count++}
        row.classList.toggle('st-filtered',state.onlyChanged && !show);
      }
      box.classList.toggle('st-filtered',state.onlyChanged && !visible);
    }
    state.filterButton.textContent=state.onlyChanged?'显示全部':'只看已修改';
    state.filterButton.setAttribute('aria-pressed',String(!!state.onlyChanged));
    foot.firstChild.textContent=state.onlyChanged?'本页已修改 '+count+' 项':m.status;
  };
  state.filter();
  foot.lastChild.disabled=!m.pending;
}
// 主题页为全局与单页主题下拉框补充实时色板缩略预览。
if(tab==='theme'){
  const SWATCH={
    serene:['#F6F7F9','#FFFFFF','#526DA5','#252B36'],
    serene_dark:['#171A20','#20242C','#91ACE3','#E5E9F0'],
    classic:['#ffffff','#f8f9fa','#2563eb','#1e293b'],
    claude:['#faf9f5','#faf9f5','#c96442','#141413'],
    claude_dark:['#262624','#30302e','#d97757','#f5f4ee'],
    urban_will:['#000000','#061113','#a5f3ff','#e8f7f6'],
    ops:['#1f2023','#2c2d31','#c8202f','#f2f2f2'],
    urban:['#000000','#061113','#a5f3ff','#e8f7f6'],
  };
  for(const sel of main.querySelectorAll('select[data-key]')){
    if(!/THEME/i.test(sel.dataset.key))continue;
    let prev=sel.parentElement.querySelector('.st-theme-prev');
    const paint=()=>{
      const pal=SWATCH[sel.value];
      if(!pal){prev?.remove();prev=null;return}
      if(!prev){prev=document.createElement('span');prev.className='st-theme-prev';sel.parentElement.prepend(prev)}
      prev.style.background=pal[0];
      prev.replaceChildren();
      for(const col of pal.slice(1)){const sw=document.createElement('i');sw.style.background=col;prev.append(sw)}
      prev.title='主题预览：'+sel.value;
    };
    sel.addEventListener('change',paint);
    paint();
  }
}
// 页脚决定滚动区的实际高度，在它就位后恢复位置，避免页尾向上跳。
if(changed){
  main.scrollTop=positions.get(tab)||0;
  tabs.querySelector('.accent')?.scrollIntoView({block:'nearest',inline:'nearest'});
}
if(state.jump?.page===tab){locate(state.jump.key);state.jump=null}
"""
