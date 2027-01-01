"""桌面宿主的单实例唤回与通知区入口。调度仍归 Hub，不依赖窗口消息。"""
import ctypes as c
from ctypes import wintypes as w
import hashlib
import os
import threading

from win32_notify import TrayIcon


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


class Tray(TrayIcon):
    def __init__(self, window, restore, quit_app):
        super().__init__(window, restore, 'Orchestra · 左键打开，右键退出')
        self.restore = restore
        self.quit_app = quit_app
        self.balloon_listener = None
        self.ui.CreatePopupMenu.restype = w.HMENU
        self.ui.AppendMenuW.argtypes = [w.HMENU, w.UINT, c.c_size_t, w.LPCWSTR]

    def balloon_event(self, event):
        if self.balloon_listener:
            return self.balloon_listener(event)
        return False

    def expire_balloon(self):
        # 缺少结束回调时不能假定系统已移除旧气泡。退役旧图标编号，让迟到的点击失效。
        pinned = self.pinned
        self.hide()
        self.data.ident += 1
        if pinned and not self.show():
            self.window.post_callback(self.restore)

    def set_pending(self, count, *, hidden, in_flight=False):
        tip = 'Orchestra · ' + (f'{count} 项待处理 · ' if count else '') + '左键打开，右键退出'
        changed = self.data.tip != tip
        self.data.tip = tip
        if count or hidden or in_flight:
            if self.show() and changed:
                self.shell.Shell_NotifyIconW(1, c.byref(self.data))
        elif self.pinned:
            self.hide()

    def right_click(self):
        selected = self.menu()
        if selected in (1, 2):
            self.window.post_callback(self.restore if selected == 1 else self.quit_app)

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
