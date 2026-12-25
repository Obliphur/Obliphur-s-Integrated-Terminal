"""网页设置的工具卡片。只向网页投递展示数据，操作及其参数留在本机。"""

import hashlib
import threading
import webbrowser
from functools import partial
from tkinter import TclError

import ai_voice
import config
import external_software
import floating_tools
import music_library
import music_tools
import recorder
import toast
from comm import comm_semantic
from course import english_tts_models
from i18n import tr
from ..voice_dialogs import open_voice_settings
from .settings_external import ExternalSettingsMixin
from .settings_extra import ExtraSettingsMixin
from .settings_record import RecordSettingsMixin, _fmt_size


class _Commands(ExternalSettingsMixin, ExtraSettingsMixin, RecordSettingsMixin):
    """复用原安装流程及文件对话框。父窗口仍为模型，刷新由 handle 统一通知。"""

    def __init__(self, page):
        self.page = page

    def __str__(self):
        return str(self.page)

    def __getattr__(self, name):
        return getattr(self.page, name)

    def _refresh_external_card(self):
        pass

    def _refresh_extra_page(self):
        pass

    def refresh_records(self):
        pass


class _Panel:
    """卡片和可执行操作共用一份定义；禁用项不注册回调。"""

    def __init__(self):
        self.cards = []
        self.actions = {}

    def card(self, title):
        self.rows = []
        self.cards.append({'title': tr(title), 'rows': self.rows})

    def label(self, text):
        self.rows.append({'kind': 'label', 'label': text})

    def button(self, key, label, fn, disabled=False):
        self.rows.append({'kind': 'button', 'id': key, 'label': label, 'disabled': bool(disabled)})
        if not disabled:
            self.actions[key] = (self.rows[-1], fn)

    def error_details(self, key, message):
        # 安装器的原始输出可能含环境变量、签名地址等，仅在本机弹窗中查看。
        if message:
            self.button(key + '.error', '查看失败详情', partial(toast.warn, str(message)))

    def field(self, key, label, kind, value, fn, options=None):
        row = {'kind': kind, 'id': key, 'label': label, 'value': str(value)}
        if options is not None:
            row['options'] = [[v, name] for v, name in options]
        self.rows.append(row)
        self.actions[key] = (row, fn)


def _voice(page, panel):
    comm = page.comm
    voice = comm.voice
    data = voice.data

    def save(**changes):
        voice.save(**changes)
        if 'gap' not in changes:
            comm._changed()
        comm._push()

    def assign(value):
        mapping = dict(voice.data['assign'])
        mapping[persona] = value
        save(assign=mapping)

    def gap(value):
        try:
            seconds = float(value)
        except ValueError:
            return False
        if not 0 <= seconds <= 60:
            return False
        save(gap=seconds)

    panel.card('🔊  AI 语音')
    panel.field('voice.enabled', '开启', 'toggle', int(data['enabled']), lambda v: save(enabled=v == '1'))
    panel.label('暂未找到适合的音色，默认音色可能达不到预期。')
    if not data['enabled']:
        return
    panel.button('voice.settings', 'AI 语音配置', lambda: open_voice_settings(page.winfo_toplevel(), comm))
    persona = comm.persona_name()
    selected = voice.selected(persona)
    # 配置只取名称和本地编号，不序列化配置对象或凭据。
    options = [['', '未选择']]
    for profile in data['profiles']:
        key = profile['id']
        if key == ai_voice.CLAUDIA and not ai_voice.is_claudia(persona):
            continue
        options.append([key, 'Claudia 默认（专用）' if key == ai_voice.CLAUDIA else profile['name']])
    panel.field('voice.profile', '语音配置', 'select', selected['id'] if selected else '', assign, options)
    panel.field('voice.auto', '自动播放', 'toggle', int(data['auto']), lambda v: save(auto=v == '1'))
    panel.field('voice.gap', '播放间隔（秒）', 'text', data['gap'], gap)


def _external(cmd, panel):
    u = cmd.external
    busy, installed = u.location_busy, u.installed
    panel.card('Process Lasso')
    panel.label('在部署本地模型时，建议使用该软件。')
    state = {
        'downloading': f'正在下载 Process Lasso… {u.progress}%',
        'verifying': '正在校验 Bitsum 数字签名…',
        'configuring': '正在配置模型保护规则…',
        'installing': '正在安装 Process Lasso…',
        'ready': '已部署；Python / PyTorch 与 OIT 已排除抑制和内存整理.',
        'error': '部署失败',
    }.get(u.state, '已安装，点击重新部署可恢复模型保护规则.' if installed else '尚未安装 Process Lasso')
    panel.label(state)
    if u.state == 'error':
        panel.error_details('lasso', u.error)
    if installed:
        panel.label('安装位置: ' + u.installed_dir)
    panel.button('lasso.deploy', '重新部署并配置' if installed else '下载、安装并配置', cmd._deploy_external, busy)
    panel.button('lasso.open', '打开 Process Lasso', cmd._open_external, busy or not installed)

    panel.card('Android 构建 Java')
    ready = u.java_installed
    if u.java_state in ('downloading', 'verifying', 'installing'):
        panel.label(f'正在安装 Java… {u.java_progress}%')
    elif u.java_state == 'error':
        panel.label('Java 安装失败')
        panel.error_details('java', u.java_error)
    else:
        panel.label('Java 17 已就绪' if ready else 'Java 17 未安装')
    panel.button('java.install', '安装 Microsoft JDK 17', cmd._install_java, busy or ready)

    panel.card('订阅 CLI')
    panel.label('Antigravity CLI 是命令行工具，与普通的 Antigravity 桌面客户端不是同一个东西。')
    for key, info in cmd.cli_manager.status().items():
        name = external_software.CLI_INSTALLERS[key][0]
        status = '已安装' if info['installed'] else {
            'installing': '安装中…', 'manual': '已打开官方下载页面', 'error': '安装失败',
        }.get(info['state'], '未安装')
        panel.label(f'{name}: {status}')
        if info['state'] == 'error' and not info['installed']:
            panel.error_details('cli.' + key, info['error'])
        panel.button('cli.install.' + key, '安装 ' + name, partial(cmd._install_cli, key),
                     info['installed'] or info['state'] == 'installing')
    panel.label('安装后请在终端完成对应客户端的登录.')

    panel.card('Obsidian')
    directory = u.obsidian_dir
    panel.label('Obsidian 安装目录: ' + directory if directory else '未识别到 Obsidian，请选择安装目录。')
    panel.button('obsidian.choose', '选择 Obsidian 安装目录…', cmd._choose_obsidian_dir)
    panel.button('obsidian.download', '下载 Obsidian', partial(webbrowser.open, 'https://obsidian.md/download'))
    panel.button('obsidian.open', '打开 Obsidian', cmd._open_obsidian)


def _semantic(cmd, panel):
    panel.card('本地语义检索')
    status = cmd.semantic_mgr.status()
    panel.label('ONNX 运行环境: ' + ('已就绪' if status['runtime_ok'] else '未安装'))
    for key, info in status['models'].items():
        name = info['name']
        busy = info['state'] == 'installing'
        failed = info['state'] == 'error'
        if busy:
            state = info.get('stage') or '安装中…'
            if info.get('progress'):
                state += f" {int(info['progress'])}%"
        elif failed:
            state = '安装失败'
        else:
            state = '已安装' if info['installed'] else '未安装'
        panel.label(f'{name}: {state}')
        if failed:
            panel.error_details('semantic.' + key, info['error'])
        panel.button('semantic.install.' + key, '安装 ' + name, partial(cmd._install_semantic_model, key),
                     busy or (info['installed'] and not failed))
        panel.button('semantic.remove.' + key, '卸载 ' + name, partial(cmd._uninstall_semantic_model, key),
                     busy or not info['installed'])
    panel.button('semantic.folder', '打开模型目录', cmd._open_semantic_models_dir)


def _english_tts(cmd, panel):
    panel.card('英语语音')
    status = cmd.eng_tts_mgr.status()
    options = [[k, english_tts_models.ENGINE_LABELS[k]] for k in status['available_engines']]
    panel.field('eng_tts.engine', '语音模型', 'select', status['selected_engine'],
                lambda v: cmd.eng_tts_mgr.set_engine(v), options)
    panel.button('eng_tts.preview', '试听', cmd._preview_eng_tts,
                 bool(getattr(cmd.page, '_eng_tts_previewing', False)))
    panel.label('Edge 神经语音（在线）: ' + ('已就绪' if status['edge_ok'] else '未安装 edge-tts'))
    for key, info in status['models'].items():
        name = info['name']
        repair = info['files_present'] and not info['runtime_ok']
        busy = info['state'] == 'installing'
        failed = info['state'] == 'error'
        if busy:
            state = info.get('stage') or '安装中…'
            if info.get('progress'):
                state += f" {int(info['progress'])}%"
        elif failed:
            state = '安装失败'
        elif repair:
            state = '已下载，缺少运行依赖'
        elif info['has_files'] and not info['files_present']:
            state = '文件不完整'
        else:
            state = '已安装' if info['installed'] else '未安装'
        panel.label(f'{name}: {state}')
        if failed:
            panel.error_details('eng_tts.' + key, info['error'])
        panel.button('eng_tts.install.' + key, ('修复依赖 ' if repair else '安装 ') + name,
                     partial(cmd._install_eng_tts_model, key), busy or (info['installed'] and not failed))
        panel.button('eng_tts.remove.' + key, '卸载 ' + name, partial(cmd._uninstall_eng_tts_model, key),
                     busy or not info['has_files'])
    panel.button('eng_tts.folder', '打开模型目录', cmd._open_eng_tts_models_dir)


def _music(cmd, panel):
    panel.card('音乐工具')
    m = cmd.music
    status = m.status()
    blocked = cmd.external.location_busy or m.busy
    persona = cmd.comm.persona_name() if cmd.comm is not None else ''
    selected = cmd.music_library.selection(persona) if persona else None
    panel.button('music.all', '一键安装音乐工具', cmd._install_music,
                 blocked or all(s['ready'] for s in status.values()))
    for key, info in status.items():
        name = info['name']
        panel.label(name + (': 已就绪' if info['ready'] else ': 未安装'))
        panel.button('music.install.' + key, '安装 ' + name, partial(cmd._install_music, key), blocked or info['ready'])
    panel.button('music.convert', '转换文件…', cmd._convert_music,
                 blocked or not any(status[k]['ready'] for k in music_tools.CONVERTERS))
    panel.button('music.import', '导入乐谱到曲库…', cmd._import_music_score)
    panel.button('music.export', '导出所选曲目为 MIDI…', cmd._export_selected_midi,
                 blocked or not selected or not status['musescore']['ready'])
    result = m.result
    if m.busy:
        current, progress = m.current, m.progress
        name = music_tools.TOOLS[current].name if current in music_tools.TOOLS else ''
        if m.state == 'installing':
            panel.label(f'正在安装 {name}…' + (f' {progress}%' if 0 < progress < 100 else ''))
        else:
            panel.label(f'正在转换… {name}')
    elif m.state == 'error':
        panel.label('音乐任务失败')
        panel.error_details('music', m.error)
    elif isinstance(result, music_tools.MusicResult) and result.files:
        panel.label(f'已保存: {result.files[0]}')
    elif m.state == 'ready':
        panel.label('安装完成')


def _check_camera(page):
    if page._cam_state == 'checking':
        return
    page._cam_state = 'checking'

    def finish(consent, devices):
        page._cam_state = 'deny' if consent == 'deny' else 'checked'
        page._cam_devices = list(devices or [])
        if page._tab == 'record':
            page.refresh()

    def run():
        try:
            consent, devices = recorder.camera_consent(), recorder.camera_devices()
        except Exception:
            consent, devices = '', []
        try:
            page.after(0, finish, consent, devices)
        except (TclError, RuntimeError):  # 已退出
            pass

    threading.Thread(target=run, daemon=True).start()


def _camera(page, panel):
    def choose(value):
        if value == str(page.sm.value('REC_CAMERA') or ''):
            return
        status, msg = page.sm.stage('REC_CAMERA', value)
        if status == 'invalid':
            toast.warn(msg)
            return False
        if page.on_changed:
            page.on_changed(status, 'REC_CAMERA')
        if status in ('instant', 'staged'):
            toast.info(tr(msg))

    panel.card('📷  摄像头权限')
    busy = page._cam_state == 'checking'
    n = len(page._cam_devices)
    if busy:
        panel.label('检查中…')
    elif page._cam_state == 'deny':
        panel.label(tr('✗ Windows 不允许桌面应用使用摄像头'))
    else:
        panel.label(tr(f'✓ 可以使用 · 摄像头 {n} 个' if n else '✗ 没有找到摄像头'))
    panel.button('camera.settings', '打开系统设置', partial(page._open_uri, 'ms-settings:privacy-webcam'))
    panel.button('camera.check', '重新检查', partial(_check_camera, page), busy)
    panel.card('📷  选择摄像头')
    choices, missing, phones = page._build_cam_choices()
    current = str(page.sm.value('REC_CAMERA') or '')
    panel.field('camera.pick', '摄像头', 'select', current, choose, choices)
    panel.label(f'本机 {n} 个摄像头 · 在线手机 {len(phones)} 台' + (' · 当前选择不可用' if missing else ''))
    panel.button('camera.refresh', '刷新', partial(_check_camera, page), busy)


def _records(page, panel, kind, title):
    panel.card(title)
    files = recorder.list_merged(page.data_dir, kind) if page.data_dir else []
    panel.label(f"{len(files)} 个 · {_fmt_size(sum(f['size'] for f in files))}")
    panel.button('record.folder.' + kind, '打开文件夹', partial(page._open_folder, kind), not page.data_dir)
    panel.label('录像超过 3 天会自动清除.')
    if page.recording(kind):
        panel.label('● 录制中, 结束后合并并同步.')
    elif not files:
        panel.label('还没有录像.')
    cmd = _Commands(page)
    for item in files[:60]:
        # 文件增删会使列表下标错位。用稳定标识匹配新快照，绝不接收网页路径。
        path = item['path']
        token = hashlib.sha256(str(path).encode('utf-8', 'surrogatepass')).hexdigest()
        when = item['start'].strftime('%Y-%m-%d %H:%M:%S') if item['start'] else item['name']
        panel.label(f"{when}   {_fmt_size(item['size'])}")
        panel.button(f'record.play.{kind}.{token}', '播放', partial(page._play_record, path))
        panel.button(f'record.delete.{kind}.{token}', '删除', partial(cmd._delete_record, path, kind))
    if len(files) > 60:
        panel.label(f'还有 {len(files) - 60} 个, 在文件夹里查看.')


def _floating(page, panel):
    def save(value):
        norm = floating_tools.normalize_hotkey(value)
        if not norm:
            toast.warn('快捷键格式无效：请至少包含一个修饰键(Ctrl/Alt/Shift/Win)和一个主键，例如 Ctrl+X+C。')
            return False
        status, msg = page.sm.stage('FLOATING_HOTKEY', norm)
        if status == 'invalid':
            toast.warn(msg)
            return False
        if callable(page.on_changed):
            page.on_changed(status, 'FLOATING_HOTKEY')
        toast.success(f'悬浮窗面板快捷键已保存：{norm}')

    def toggle_timer_autostart():
        cur = bool(int(page.sm.value('FLOATING_TIMER_AUTOSTART') or 0))
        page.sm.stage('FLOATING_TIMER_AUTOSTART', 0 if cur else 1)
        if callable(page.on_changed):
            page.on_changed('instant', 'FLOATING_TIMER_AUTOSTART')
        page.refresh()

    hk = str(page.sm.value('FLOATING_HOTKEY') or config.FLOATING_HOTKEY)
    width = int(page.sm.value('FLOATING_WIDTH') or config.FLOATING_WIDTH)
    height = int(page.sm.value('FLOATING_HEIGHT') or config.FLOATING_HEIGHT)
    autostart = bool(int(page.sm.value('FLOATING_TIMER_AUTOSTART') or 0))
    panel.card('悬浮工具箱快捷键')
    panel.field('floating.hotkey', '当前快捷键', 'text', hk, save)
    panel.button('floating.open', '打开悬浮工具箱', page._open_floating_picker_btn,
                 not callable(page.on_open_floating_picker))
    panel.label('支持组合键如 Ctrl+X+C、Alt+Space、Ctrl+Shift+P，至少包含一个修饰键(Ctrl/Alt/Shift/Win)和一个主键。')
    panel.card('悬浮窗默认大小')
    panel.label(f'当前默认大小: {width} × {height} px')
    panel.button('floating.size', '调整默认大小',
                 lambda: page.on_calibrate_floating_size(lambda _w, _h: page.refresh()),
                 not callable(page.on_calibrate_floating_size))
    panel.label('拖动示例窗口边缘调好尺寸后关闭窗口，即自动保存为所有网页悬浮窗的默认大小。')
    panel.card('悬浮计时器')
    panel.label(f"打开 OIT 时自动启动计时器: {'已开启' if autostart else '已关闭'}")
    panel.button('floating.timer.open', '打开计时器', page._open_floating_timer_btn,
                 not (callable(getattr(page, 'on_open_floating_tool', None)) or callable(page.on_open_floating_picker)))
    panel.button('floating.timer.autostart', '关闭自启动' if autostart else '开启自启动', toggle_timer_autostart)
    panel.button('floating.timer.sound', '前往设置倒计时音效', lambda: page.show_tab('sound'))
    panel.card('已内置悬浮工具')
    for tool in floating_tools.FLOATING_TOOLS:
        suffix = '内置小工具' if getattr(tool, 'kind', 'web') == 'builtin' or not tool.url else tool.url
        panel.label(f'• {tool.name}  ({suffix})')


def _panel(page):
    panel = _Panel()
    if page._tab in ('basic', 'extra'):
        directory = page.data_dir or config.app_data_dir()
        if not hasattr(page, 'external'):
            page.external = external_software.manager(directory)
        cmd = _Commands(page)
        if page._tab == 'basic':
            panel.card('外部软件')
            root = page.external.root
            panel.label('外部软件安装位置: ' + root if root else '尚未选择外部软件安装位置')
            panel.button('external.choose', '选择外部软件安装位置…', cmd._choose_external_root, page.external.location_busy)
        else:
            if not hasattr(page, 'music_library'):
                page.cli_manager = external_software.cli_manager()
                page.semantic_mgr = comm_semantic.model_manager(directory)
                page.music = music_tools.manager(directory, page.external)
                page.music_library = music_library.manager(directory)
            if not hasattr(page, 'eng_tts_mgr'):
                page.eng_tts_mgr = english_tts_models.model_manager(directory)
            if page.comm is not None:
                _voice(page, panel)
            _external(cmd, panel)
            _semantic(cmd, panel)
            _english_tts(cmd, panel)
            _music(cmd, panel)
    elif page._tab == 'record':
        _camera(page, panel)
        _records(page, panel, 'camera', '📷  摄像头 (目光)')
        _records(page, panel, 'screen', '🖥  屏幕 (刻痕)')
    elif page._tab == 'floating':
        _floating(page, panel)
    return panel


def cards(self) -> list:
    if self._tab == 'record' and self._cam_state is None:
        _check_camera(self)
    return _panel(self).cards


def handle(self, id, value) -> bool:
    """按当前页实时重建白名单，拦截跨页、已失效、禁用或伪造的操作。"""
    if not isinstance(id, str) or not id or len(id) > 128 or not isinstance(value, str) or '\0' in value:
        return False
    action = _panel(self).actions.get(id)
    if action is None:
        return False
    row, fn = action
    kind = row['kind']
    if kind == 'button':
        if value:
            return False
        fn()
    else:
        if kind == 'toggle' and value not in ('0', '1'):
            return False
        if kind == 'select' and not any(v == value for v, _ in row['options']):
            return False
        if kind == 'text' and (len(value) > 256 or not value.isprintable()):
            return False
        if fn(value) is False:
            self.refresh()
            return False
    self.refresh()
    return True
