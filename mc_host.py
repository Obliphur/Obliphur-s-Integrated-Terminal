"""受管游戏的 Win32 宿主。只接受本进程顶层客户区和已认证子进程的隐藏窗口。"""
import ctypes as C
from ctypes import wintypes as W
import os
import threading


class _Windows:
    def __init__(self):
        u = C.WinDLL('user32', use_last_error=True)
        def bind(name, result, *args):
            fn = getattr(u, name)
            fn.restype, fn.argtypes = result, args
            return fn
        h, b, i, d = W.HWND, W.BOOL, C.c_int, W.DWORD
        self.thread = bind('GetWindowThreadProcessId', d, h, C.POINTER(d))
        self.parent = bind('GetParent', h, h)
        self.root = bind('GetAncestor', h, h, W.UINT)
        self.visible = bind('IsWindowVisible', b, h)
        self.enabled = bind('IsWindowEnabled', b, h)
        self.minimized = bind('IsIconic', b, h)
        self.dpi = bind('GetDpiForWindow', W.UINT, h)
        self.context = bind('GetWindowDpiAwarenessContext', h, h)
        self.equal = bind('AreDpiAwarenessContextsEqual', b, h, h)
        self.rect = bind('GetClientRect', b, h, C.POINTER(W.RECT))
        self.get = bind('GetWindowLongW', d, h, i)
        self.put = bind('SetWindowLongW', W.LONG, h, i, W.LONG)
        self.reparent = bind('SetParent', h, h, h)
        self.position = bind('SetWindowPos', b, h, h, i, i, i, i, W.UINT)
        self.hide_async = bind('ShowWindowAsync', b, h, i)
        self.create = bind('CreateWindowExW', h, d, W.LPCWSTR, W.LPCWSTR, d,
                           i, i, i, i, h, W.HMENU, W.HINSTANCE, C.c_void_p)
        self.post = bind('PostMessageW', b, h, W.UINT, W.WPARAM, W.LPARAM)
        self.current_thread = C.WinDLL('kernel32').GetCurrentThreadId
        self.current_thread.restype, self.current_thread.argtypes = d, ()

    def owner(self, hwnd):
        pid = W.DWORD()
        return pid.value if not hwnd else (pid.value if self.thread(hwnd, C.byref(pid)) else 0)

    @staticmethod
    def checked(fn, *args):
        C.set_last_error(0)
        if not fn(*args) and C.get_last_error():
            raise C.WinError(C.get_last_error())


class Host:
    # 不捕获键盘、不使用跨线程 SetFocus。点击和失焦由 GLFW 所在线程处理。
    def __init__(self):
        self._win = _Windows() if os.name == 'nt' else None
        self._lock = threading.RLock()
        self._pid = self._hwnd = self._parent = self._container = 0
        self._seq = -1
        self._view = None
        self.visible = False
        self.width = self.height = 0

    def _ours(self):
        return self._hwnd and self._win.owner(self._hwnd) == self._pid

    def _hide(self):
        self.visible = False
        w, box = self._win, self._container
        # SWP_HIDEWINDOW | NOACTIVATE | NOZORDER | NOMOVE | NOSIZE。
        if box and w.owner(box) == os.getpid() and w.parent(box) == self._parent:
            # 界面线程必须立即隐藏，不能给下一次显示留一个排队的隐藏请求。
            if w.thread(box, None) == w.current_thread():
                if not w.position(box, 0, 0, 0, 0, 0, 0x97):
                    w.hide_async(box, 0)
            # 会话线程持锁时不向界面线程同步调用，也不排队覆盖下一次显示。
        if self._ours():
            if not w.position(self._hwnd, 0, 0, 0, 0, 0, 0x97):
                w.hide_async(self._hwnd, 0)

    def attach(self, pid, hwnd):
        with self._lock:
            w = self._win
            if (not w or type(pid) is not int or type(hwnd) is not int or
                    not 0 < hwnd < 1 << (C.sizeof(C.c_void_p)*8) or pid <= 0 or
                    pid == os.getpid() or w.owner(hwnd) != pid):
                raise ValueError('游戏窗口进程不匹配')
            if (self._pid, self._hwnd) == (pid, hwnd):
                return self._apply()
            if w.parent(hwnd) or w.get(hwnd, -16) & 0x40000000:
                raise ValueError('游戏窗口已有父窗')
            self._hide()
            self._pid, self._hwnd, self._parent = pid, hwnd, 0
            early = w.get(hwnd, -16) & 0x10000000
            self._hide()
            if early:
                self._pid = self._hwnd = 0
                raise ValueError('游戏窗口提前显示')
            # TOOLWINDOW，禁止 APPWINDOW；即使暂时没有房间页面也不入任务栏。
            w.checked(w.put, hwnd, -20, (w.get(hwnd, -20) & ~0x40000) | 0x80)
            return self._apply()

    def _accept(self, seq):
        if seq is None:
            return True
        if type(seq) is not int or seq <= self._seq:
            return False
        self._seq = seq
        return True

    def set_viewport(self, *, parent_hwnd, x, y, width, height, visible, dpi, seq=None, **kw):
        with self._lock:
            if not self._accept(seq):
                return False
            self._view = None
            if not visible:
                self._hide()
                return False
            if (not all(type(v) is int for v in (parent_hwnd, x, y, width, height, dpi)) or
                    not 0 < parent_hwnd < 1 << (C.sizeof(C.c_void_p)*8) or
                    min(x, y) < 0 or min(width, height) < 1 or max(width, height) > 16384):
                self._hide()
                raise ValueError('客户区参数无效')
            self._view = parent_hwnd, x, y, width, height, dpi
            return self._apply()

    def _apply(self):
        if not self._view or not self._hwnd:
            self._hide()
            return False
        w, h = self._win, self._hwnd
        p, x, y, width, height, dpi = self._view
        try:
            if not self._ours() or w.owner(p) != os.getpid() or w.root(p, 2) != p:
                raise ValueError('宿主或游戏窗口已失效')
            if ((w.parent(h) or 0) != self._container or self._parent not in (0, p)
                    or self._container and (w.owner(self._container) != os.getpid() or w.parent(self._container) != p)):
                raise ValueError('游戏父窗变化')
            if not w.equal(w.context(p), w.context(h)):
                raise ValueError('游戏与宿主 DPI 感知模式不匹配')
            rect = W.RECT()
            if (not w.visible(p) or w.minimized(p) or not w.enabled(p) or
                    not w.rect(p, C.byref(rect)) or w.dpi(p) != dpi or dpi <= 0 or
                    x + width > rect.right or y + height > rect.bottom):
                self._hide()
                return False
            if not self._parent:
                self._hide()
                # 先去掉 POPUP、标题栏、边框、系统菜单与大小控制，再设置 CHILD。
                w.checked(w.put, h, -16, (w.get(h, -16) & ~0x90CF0000) | 0x46000000)
                # 在 OIT 界面线程建立长寿命裁剪区；页面切换只隐藏，不销毁或脱离桌面。
                self._container = w.create(0, 'STATIC', '', 0x46000000, x, y, width, height,
                                           p, None, None, None)
                if not self._container:
                    raise C.WinError(C.get_last_error())
                self._parent = p
                w.checked(w.reparent, h, self._container)
            box = self._container
            if (w.parent(h) != box or w.parent(box) != p or not self._ours()
                    or not w.equal(w.context(box), w.context(h))):
                raise ValueError('嵌入后父窗或 DPI 感知模式校验失败')
            # 跨屏时三个窗口的 DPI 通知不一定同拍；暂时隐藏而不结束世界。
            if any(w.dpi(hwnd) != dpi for hwnd in (p, box, h)):
                self._hide()
                return False
            # 先调整内部窗口，再显示裁剪区，避免露出场景外的画面。
            if not w.position(h, 0, 0, 0, width, height, 0x70) or not w.position(box, 0, x, y, width, height, 0x50):
                raise C.WinError(C.get_last_error())
            if not w.visible(h) or w.parent(h) != box:
                raise ValueError('子窗未能显示')
            self.width, self.height, self.visible = width, height, True
            return True
        except Exception:
            self._hide()
            raise

    def detach_view(self, *, seq=None, **kw):
        with self._lock:
            if self._accept(seq):
                self._view = None
                self._hide()

    def close(self):
        with self._lock:
            self.detach_view()
            # 会话线程在 Job 回收之后通知创建线程释放，不能跨线程 DestroyWindow。
            box = self._container
            if box and self._win.owner(box) == os.getpid() and self._win.parent(box) == self._parent:
                self._win.post(box, 0x0010, 0, 0)
            self._container = 0
            self._pid = self._hwnd = self._parent = self.width = self.height = 0
            self._seq = -1
