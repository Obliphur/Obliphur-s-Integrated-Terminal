"""Windows 后台提醒。复用宿主窗口的消息循环；临时图标不接管窗口的关闭行为。"""
import ctypes as c
from ctypes import wintypes as w
import sys
import threading
import time


if sys.platform == 'win32':
    _ui = c.WinDLL('user32')
    _ui.GetForegroundWindow.restype = w.HWND
    _ui.IsChild.argtypes = [w.HWND, w.HWND]
    _ui.IsWindowVisible.argtypes = [w.HWND]
    _ui.IsIconic.argtypes = [w.HWND]


class _Icon(c.Structure):
    # NOTIFYICONDATAW，使用默认回调格式（wParam 是图标编号）。
    _fields_ = [('size', w.DWORD), ('hwnd', w.HWND), ('ident', w.UINT), ('flags', w.UINT),
                ('message', w.UINT), ('icon', w.HICON), ('tip', w.WCHAR * 128),
                ('state', w.DWORD), ('mask', w.DWORD), ('info', w.WCHAR * 256),
                ('timeout', w.UINT), ('title', w.WCHAR * 64), ('style', w.DWORD),
                ('guid', w.BYTE * 16), ('balloon_icon', w.HICON)]


def _fit(text, capacity):
    """按 WCHAR 数而非 Python 字符数截断，给终止符留位，不拆开表情。"""
    clean = ' '.join(str(text).replace('\0', ' ').split())
    raw = clean.encode('utf-16-le', 'replace')
    if len(raw) < capacity * 2:
        return clean
    return raw[:(capacity - 2) * 2].decode('utf-16-le', 'ignore') + '…'


class TrayIcon:
    def __init__(self, window, restore, tip):
        self.window = window
        self.shell = c.WinDLL('shell32')
        self.ui = c.WinDLL('user32')
        com = c.WinDLL('comctl32')
        self.ui.LoadIconW.restype = w.HICON
        self.ui.SendMessageW.restype = c.c_ssize_t
        self.hwnd = w.HWND(window.hwnd)
        icon = self.ui.SendMessageW(self.hwnd, 0x7F, 0, 0) or self.ui.LoadIconW(None, 32512)
        self.data = _Icon(c.sizeof(_Icon), self.hwnd, 1, 7, 0x8042, icon, tip)
        self.visible = self.pinned = False
        self.timer = None
        recreated = self.ui.RegisterWindowMessageW('TaskbarCreated')
        proc = c.WINFUNCTYPE(c.c_ssize_t, w.HWND, w.UINT, w.WPARAM, w.LPARAM, c.c_size_t, c.c_size_t)
        com.DefSubclassProc.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
        com.DefSubclassProc.restype = c.c_ssize_t

        @proc
        def handler(hwnd, msg, wp, lp, uid, ref):
            if msg == self.data.message and wp == self.data.ident:
                if 0x402 <= lp <= 0x405 and self.balloon_event(lp):
                    return 0
                if lp in (0x202, 0x405):  # 左键或 NIN_BALLOONUSERCLICK
                    if not self.pinned:
                        self.hide()
                    window.post_callback(restore)
                elif lp == 0x205:
                    self.right_click()
                return 0
            if recreated and msg == recreated and self.visible:
                self.visible = False
                if self.pinned and not self.show():
                    window.post_callback(restore)
            if msg == 0x82:  # WM_NCDESTROY
                self.hide()
                self.attached = False
                com.RemoveWindowSubclass(self.hwnd, handler, 1)
            return com.DefSubclassProc(hwnd, msg, wp, lp)

        self.handler = handler
        self.attached = bool(com.SetWindowSubclass(self.hwnd, handler, 1, 0))

    def balloon_event(self, event):
        # 默认保持原有点击恢复行为；有多任务的宿主可绑定具体回执。
        return False

    def right_click(self):
        self.hide()

    def _add(self):
        if self.attached and not self.visible:
            self.visible = bool(self.shell.Shell_NotifyIconW(0, c.byref(self.data)))
        return self.visible

    def _cancel_timer(self):
        if self.timer is not None:
            self.window.after_cancel(self.timer)
            self.timer = None

    def show(self):
        # 已有临时通知时关闭到托盘：改为常驻，不能被旧定时器删掉。
        self._cancel_timer()
        self.pinned = self._add()
        return self.pinned

    def hide(self):
        self._cancel_timer()
        self.pinned = False
        if self.visible:
            self.shell.Shell_NotifyIconW(2, c.byref(self.data))
            self.visible = False

    def balloon(self, title, text, kind):
        if not self._add():
            return False
        info = _Icon(c.sizeof(_Icon), self.hwnd, self.data.ident, 0x10)  # NIF_INFO
        info.title, info.info = title, text
        # 声音仍由应用的音效设置决定，并尊重系统安静时间。
        info.style = 0x10 | 0x80 | {'warn': 2, 'error': 3}.get(kind, 1)
        ok = bool(self.shell.Shell_NotifyIconW(1, c.byref(info)))
        if not self.pinned:
            self._cancel_timer()
            self.timer = self.window.after(30000, self.hide)
        return ok


class DesktopNotifications:
    def __init__(self, window, name, tray=None):
        self.window = window
        self.name = name
        self.tray = tray
        self._recent = {}

    def foreground(self):
        hwnd = getattr(self.window, 'hwnd', 0)
        if not hwnd or sys.platform != 'win32':
            return True  # 启动阶段或无窗口宿主不补发历史消息
        if not _ui.IsWindowVisible(hwnd) or _ui.IsIconic(hwnd):
            return False
        active = _ui.GetForegroundWindow()
        return hwnd == active or bool(active and _ui.IsChild(hwnd, active))

    def _restore(self):
        win = self.window
        if win.state() == 'iconic':
            win.restore()
        elif win.state() == 'withdrawn':
            win.deiconify()
        win.lift()
        win.focus_force()

    def notify(self, title, text, kind='info'):
        # 同步确认可能紧接着等待回执，窗口线程直接投递；其他线程交给消息循环。
        if getattr(self.window, '_thread_id', None) == threading.get_native_id():
            self._show(title, text, kind)
        elif not self.foreground():
            self.window.post_callback(lambda: self._show(title, text, kind))

    def _show(self, title, text, kind, *, identity=None):
        if self.foreground():
            return 'foreground'
        title = _fit(f'{self.name} · {title}' if title else self.name, 64)
        text = _fit(text, 256)
        now = time.monotonic()
        self._recent = {k: stamp for k, stamp in self._recent.items() if now - stamp < 4}
        key = identity if identity is not None else (title, text, kind)
        if not text or key in self._recent:
            return 'ignored'
        try:
            if self.tray is None:
                self.tray = TrayIcon(self.window, self._restore, self.name)
            if self.tray.balloon(title, text, kind):
                self._recent[key] = now
                return 'submitted'
        except (AttributeError, OSError, ValueError):
            pass
        # 通知区不可用时只闪烁任务栏，不抢焦点或阻塞任务。
        _ui.FlashWindow(w.HWND(self.window.hwnd), True)
        return 'fallback'
