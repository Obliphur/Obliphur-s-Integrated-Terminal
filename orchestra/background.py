"""桌面宿主的单实例唤回与通知区入口。调度仍归 Hub，不依赖窗口消息。"""
import ctypes as c
from ctypes import wintypes as w
import hashlib
import os
import threading


class Instance:
    def __init__(self, folder):
        key = hashlib.sha256(os.path.normcase(folder.resolve()).encode()).hexdigest()
        kernel = c.WinDLL('kernel32', use_last_error=True)
        kernel.CreateEventW.argtypes = [w.LPVOID, w.BOOL, w.BOOL, w.LPCWSTR]
        kernel.CreateEventW.restype = w.HANDLE
        c.set_last_error(0)
        self.handle = w.HANDLE(kernel.CreateEventW(None, False, False, 'Local\\OIT.Orchestra.' + key))
        if not self.handle:
            raise c.WinError(c.get_last_error())
        self.owner = c.get_last_error() != 183
        self.kernel = kernel
        self.stopping = False
        self.thread = None
        if not self.owner:
            kernel.SetEvent(self.handle)

    def watch(self, callback):
        self.callback = callback
        if self.thread:
            return
        def listen():
            while self.kernel.WaitForSingleObject(self.handle, -1) == 0 and not self.stopping:
                self.callback()
        self.thread = threading.Thread(target=listen, daemon=True, name='OrchestraWake')
        self.thread.start()

    def close(self):
        if self.thread:
            self.stopping = True
            self.kernel.SetEvent(self.handle)
            self.thread.join()
        self.kernel.CloseHandle(self.handle)


# NOTIFYICONDATAW V1 的字段前缀，长度取截止 szTip[64] 的偏移。
class _Icon(c.Structure):
    _fields_ = [('size', w.DWORD), ('hwnd', w.HWND), ('ident', w.UINT), ('flags', w.UINT),
                ('message', w.UINT), ('icon', w.HICON), ('tip', w.WCHAR * 64)]


class Tray:
    def __init__(self, window, restore, quit_app):
        self.shell = c.WinDLL('shell32')
        self.ui = c.WinDLL('user32')
        com = c.WinDLL('comctl32')
        self.ui.LoadIconW.restype = w.HICON
        self.ui.CreatePopupMenu.restype = w.HMENU
        self.ui.AppendMenuW.argtypes = [w.HMENU, w.UINT, c.c_size_t, w.LPCWSTR]
        self.hwnd = w.HWND(window.hwnd)
        self.data = _Icon(_Icon.tip.offset + 128, self.hwnd, 1, 7, 0x8042,
                          self.ui.LoadIconW(None, 32512), 'Orchestra · 左键打开，右键退出')
        self.visible = False
        self.attached = False
        recreated = self.ui.RegisterWindowMessageW('TaskbarCreated')
        proc = c.WINFUNCTYPE(c.c_ssize_t, w.HWND, w.UINT, w.WPARAM, w.LPARAM, c.c_size_t, c.c_size_t)
        com.DefSubclassProc.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
        com.DefSubclassProc.restype = c.c_ssize_t

        @proc
        def handler(hwnd, msg, wp, lp, uid, ref):
            if msg == self.data.message and wp == 1:
                if lp == 0x202:
                    window.post_callback(restore)
                elif lp == 0x205:
                    selected = self.menu()
                    if selected in (1, 2):
                        window.post_callback(restore if selected == 1 else quit_app)
                return 0
            if recreated and msg == recreated and self.visible:
                self.visible = False
                if not self.show():
                    window.post_callback(restore)
            if msg == 0x82:  # WM_NCDESTROY
                self.hide()
                com.RemoveWindowSubclass(self.hwnd, handler, 1)
            return com.DefSubclassProc(hwnd, msg, wp, lp)

        self.handler = handler
        self.attached = bool(com.SetWindowSubclass(self.hwnd, handler, 1, 0))

    def show(self):
        if self.attached and not self.visible:
            self.visible = bool(self.shell.Shell_NotifyIconW(0, c.byref(self.data)))
        return self.visible

    def hide(self):
        if self.visible:
            self.shell.Shell_NotifyIconW(2, c.byref(self.data))
            self.visible = False

    def menu(self):
        menu = w.HMENU(self.ui.CreatePopupMenu())
        if not menu:
            return 1
        try:
            point = w.POINT()
            self.ui.GetCursorPos(c.byref(point))
            self.ui.AppendMenuW(menu, 0, 1, '打开办公室')
            self.ui.AppendMenuW(menu, 0, 2, '退出 Orchestra')
            self.ui.SetForegroundWindow(self.hwnd)
            return self.ui.TrackPopupMenu(menu, 0x102, point.x, point.y, 0, self.hwnd, None)
        finally:
            self.ui.DestroyMenu(menu)
