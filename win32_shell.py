# -*- coding: utf-8 -*-
"""原生 Win32 + 单 WebView2 外壳（零 Tkinter 依赖，纯 Python 标准库 ctypes）。

这是 OIT「彻底去 Tk（方案 A）」的第一阶段基础内核：
1. 直接通过 Win32 `CreateWindowExW` 创建原生顶层窗口并运行原生消息循环；
2. 直接把单个 `ICoreWebView2Controller` 挂载到主窗口 HWND（复用 `pages.webview2_host`
   的 Runtime 查找与 COM 工具，不引入任何 `tkinter` 对象或 `after()` 轮询）；
3. 内置线程安全的 `post_callback(fn)`（通过自定义 `WM_APP + 1` 唤醒主线程，零空转）；
4. 提供极简统一 SPA 外壳预览入口（`python win32_shell.py` 可直接启动验证）。
"""

from __future__ import annotations

import ctypes
import queue
import sys
import threading
from typing import Callable

IS_WINDOWS = sys.platform == "win32"

if IS_WINDOWS:
    from ctypes import wintypes

    _WS_OVERLAPPEDWINDOW = 0x00CF0000
    _WS_VISIBLE = 0x10000000
    _CW_USEDEFAULT = 0x80000000
    _CS_HREDRAW = 0x0002
    _CS_VREDRAW = 0x0001
    _IDC_ARROW = 32512
    _COLOR_WINDOW = 5
    _SW_HIDE = 0
    _SW_SHOW = 5
    _WM_DESTROY = 0x0002
    _WM_SIZE = 0x0005
    _WM_MOVE = 0x0003
    _WM_CLOSE = 0x0010
    _WM_GETMINMAXINFO = 0x0024
    _WM_SETICON = 0x0080
    _WM_TIMER = 0x0113
    _WM_APP_CALLBACK = 0x8001  # WM_APP + 1: 后台线程唤醒主线程执行回调
    _IMAGE_ICON = 1
    _LR_LOADFROMFILE = 0x0010
    _LR_DEFAULTSIZE = 0x0040
    _SWP_NOMOVE = 0x0002
    _SWP_NOZORDER = 0x0004
    _SWP_NOSIZE = 0x0001

    class _MINMAXINFO(ctypes.Structure):
        _fields_ = [
            ("ptReserved", wintypes.POINT),
            ("ptMaxSize", wintypes.POINT),
            ("ptMaxPosition", wintypes.POINT),
            ("ptMinTrackSize", wintypes.POINT),
            ("ptMaxTrackSize", wintypes.POINT),
        ]

    _WNDPROC = ctypes.WINFUNCTYPE(
        ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
    )

    class _WNDCLASSEXW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.UINT),
            ("style", wintypes.UINT),
            ("lpfnWndProc", _WNDPROC),
            ("cbClsExtra", ctypes.c_int),
            ("cbWndExtra", ctypes.c_int),
            ("hInstance", wintypes.HINSTANCE),
            ("hIcon", wintypes.HICON),
            ("hCursor", wintypes.HANDLE),
            ("hbrBackground", wintypes.HBRUSH),
            ("lpszMenuName", wintypes.LPCWSTR),
            ("lpszClassName", wintypes.LPCWSTR),
            ("hIconSm", wintypes.HICON),
        ]

    class _MSG(ctypes.Structure):
        _fields_ = [
            ("hwnd", wintypes.HWND),
            ("message", wintypes.UINT),
            ("wParam", wintypes.WPARAM),
            ("lParam", wintypes.LPARAM),
            ("time", wintypes.DWORD),
            ("pt", wintypes.POINT),
            ("lPrivate", wintypes.DWORD),
        ]


class Win32WebViewWindow:
    """零 Tkinter 依赖的原生 Win32 顶层窗口 + 单 WebView2 宿主。"""

    def __init__(
        self,
        title: str = "OIT",
        width: int = 1280,
        height: int = 820,
        *,
        user_data_dir: str = "",
        on_ready: Callable[["Win32WebViewWindow"], None] | None = None,
        on_close: Callable[[], None] | None = None,
    ):
        self.title = str(title or "OIT")
        self.width = max(480, int(width))
        self.height = max(360, int(height))
        self.user_data_dir = user_data_dir
        self._on_ready = on_ready
        self._on_close = on_close

        self.hwnd: int = 0
        self._closed = False
        self._ready = False
        self._pending_url = ""
        self._pending_html = ""
        self._env_ptr = 0
        self._ctrl_ptr = 0
        self._wv_ptr = 0
        self._com_refs: list = []
        self._cb_queue: queue.Queue[Callable[[], None]] = queue.Queue()
        self._timers: dict[int, Callable[[], None]] = {}
        self._next_timer_id = 100
        self._protocols: dict[str, Callable[[], None]] = {}
        self._min_size: tuple[int, int] | None = None
        self._icon_path = ""
        self._wndproc_ref = None
        self._class_name = f"OITWin32Shell_{id(self)}"

    def winfo_exists(self) -> bool:
        return not self._closed

    def winfo_id(self) -> int:
        return int(self.hwnd or 0)

    def winfo_toplevel(self):
        return self

    def title_set(self, text: str):
        self.title = str(text or "OIT")
        if IS_WINDOWS and self.hwnd:
            ctypes.windll.user32.SetWindowTextW(self.hwnd, self.title)

    def set_icon(self, ico_path: str):
        self._icon_path = str(ico_path or "")
        if IS_WINDOWS and self.hwnd and self._icon_path:
            hicon = ctypes.windll.user32.LoadImageW(
                None, self._icon_path, _IMAGE_ICON, 0, 0, _LR_LOADFROMFILE | _LR_DEFAULTSIZE
            )
            if hicon:
                ctypes.windll.user32.SendMessageW(self.hwnd, _WM_SETICON, 0, hicon)
                ctypes.windll.user32.SendMessageW(self.hwnd, _WM_SETICON, 1, hicon)

    def minsize(self, width: int, height: int):
        self._min_size = (max(0, int(width)), max(0, int(height)))

    def geometry(self, spec: str = None):
        """设置窗口大小/位置（支持 'WxH' 或 'WxH+X+Y'）。"""
        if not spec:
            return f"{self.width}x{self.height}"
        import re
        m = re.fullmatch(r"(\d+)x(\d+)(?:([+-]\d+)([+-]\d+))?", str(spec).strip())
        if not m:
            return None
        w, h = int(m.group(1)), int(m.group(2))
        self.width, self.height = w, h
        if IS_WINDOWS and self.hwnd:
            if m.group(3) is not None and m.group(4) is not None:
                x, y = int(m.group(3)), int(m.group(4))
                ctypes.windll.user32.SetWindowPos(self.hwnd, None, x, y, w, h, _SWP_NOZORDER)
            else:
                ctypes.windll.user32.SetWindowPos(self.hwnd, None, 0, 0, w, h, _SWP_NOMOVE | _SWP_NOZORDER)
        return None

    def withdraw(self):
        if IS_WINDOWS and self.hwnd:
            ctypes.windll.user32.ShowWindow(self.hwnd, _SW_HIDE)

    def deiconify(self):
        if IS_WINDOWS and self.hwnd:
            ctypes.windll.user32.ShowWindow(self.hwnd, _SW_SHOW)

    def protocol(self, name: str, fn: Callable[[], None]):
        if callable(fn):
            self._protocols[str(name)] = fn

    def after(self, delay_ms: int, fn: Callable, *args) -> int:
        """原生 Win32 一次性定时器（兼容 Tk after(ms, fn, *args) 签名，零 Tk 依赖）。"""
        if self._closed or not callable(fn):
            return 0
        tid = self._next_timer_id
        self._next_timer_id += 1
        self._timers[tid] = (lambda f=fn, a=args: f(*a)) if args else fn
        if IS_WINDOWS and self.hwnd:
            ctypes.windll.user32.SetTimer(self.hwnd, tid, max(1, int(delay_ms)), None)
        return tid

    def after_idle(self, fn: Callable, *args) -> int:
        """在当前消息队列空闲时立即执行回调（通过 WM_APP+1 唤醒，零轮询）。"""
        if self._closed or not callable(fn):
            return 0
        wrapped = (lambda f=fn, a=args: f(*a)) if args else fn
        self.post_callback(wrapped)
        return 0

    def after_cancel(self, timer_id: int | None):
        """取消通过 after() 注册的 Win32 定时器。"""
        if not timer_id:
            return
        tid = int(timer_id)
        self._timers.pop(tid, None)
        if IS_WINDOWS and self.hwnd:
            ctypes.windll.user32.KillTimer(self.hwnd, tid)

    def _fire_timer(self, tid: int):
        if IS_WINDOWS and self.hwnd:
            ctypes.windll.user32.KillTimer(self.hwnd, tid)
        fn = self._timers.pop(tid, None)
        if callable(fn):
            try:
                fn()
            except Exception:
                pass

    def post_callback(self, fn: Callable[[], None]):
        """线程安全地投递回调到 Win32 主线程（零轮询，通过 WM_APP+1 立即唤醒）。"""
        if self._closed or not IS_WINDOWS:
            return
        self._cb_queue.put(fn)
        if self.hwnd:
            ctypes.windll.user32.PostMessageW(self.hwnd, _WM_APP_CALLBACK, 0, 0)

    def navigate(self, url: str):
        """导航到指定 URL（未就绪时自动缓存，就绪后立即加载）。"""
        self._pending_url = str(url or "")
        self._pending_html = ""
        if self._ready and self._wv_ptr and not self._closed:
            from pages.webview2_host import _vcall
            _vcall(self._wv_ptr, 5, ctypes.c_long, wintypes.LPCWSTR)(self._wv_ptr, self._pending_url)

    def navigate_html(self, html: str):
        """直接渲染 HTML 字符串（未就绪时自动缓存）。"""
        self._pending_html = str(html or "")
        self._pending_url = ""
        if self._ready and self._wv_ptr and not self._closed:
            from pages.webview2_host import _vcall
            _vcall(self._wv_ptr, 6, ctypes.c_long, wintypes.LPCWSTR)(self._wv_ptr, self._pending_html)

    def sync_bounds(self):
        """将单个 WebView2 控制器精确贴合到原生主窗口客户区。"""
        if not (IS_WINDOWS and self._ready and self._ctrl_ptr and self.hwnd and not self._closed):
            return
        from pages.webview2_host import _vcall
        rect = wintypes.RECT()
        if ctypes.windll.user32.GetClientRect(self.hwnd, ctypes.byref(rect)):
            _vcall(self._ctrl_ptr, 6, ctypes.c_long, wintypes.RECT)(self._ctrl_ptr, rect)

    def _notify_moved(self):
        if not (IS_WINDOWS and self._ready and self._ctrl_ptr and not self._closed):
            return
        from pages.webview2_host import _vcall
        _vcall(self._ctrl_ptr, 23, ctypes.c_long)(self._ctrl_ptr)

    def _drain_callbacks(self):
        while True:
            try:
                fn = self._cb_queue.get_nowait()
            except queue.Empty:
                break
            try:
                fn()
            except Exception:
                pass

    def _init_webview2(self):
        from pages.webview2_host import (
            _ADDREF_TYPE,
            _COINIT_APARTMENTTHREADED,
            _HandlerObj,
            _HandlerVTable,
            _INVOKE_TYPE,
            _QI_TYPE,
            _RELEASE_TYPE,
            _vcall,
            default_webview_profile_dir,
            find_webview2_dll,
        )

        dll_path = find_webview2_dll()
        if not dll_path:
            raise RuntimeError("未检测到 Microsoft Edge WebView2 Runtime")

        ctypes.windll.ole32.CoInitializeEx(None, _COINIT_APARTMENTTHREADED)
        dll = ctypes.WinDLL(dll_path)
        create_env = dll.CreateCoreWebView2EnvironmentWithOptions
        create_env.argtypes = (wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.c_void_p, ctypes.c_void_p)
        create_env.restype = ctypes.c_long

        def _make_handler(cb):
            def qi(this, _riid, ppv):
                ppv[0] = this
                return 0
            def addref(_this):
                return 1
            def release(_this):
                return 1
            def invoke(_this, hr, obj_ptr):
                try:
                    cb(int(hr), int(obj_ptr or 0))
                except Exception:
                    pass
                return 0
            vt = _HandlerVTable(_QI_TYPE(qi), _ADDREF_TYPE(addref), _RELEASE_TYPE(release), _INVOKE_TYPE(invoke))
            co = _HandlerObj(ctypes.pointer(vt))
            self._com_refs.extend([vt, co])
            return ctypes.byref(co)

        def _on_ctrl(hr: int, ctrl_ptr: int):
            if hr < 0 or not ctrl_ptr or self._closed:
                return
            self._ctrl_ptr = ctrl_ptr
            wv_ptr = ctypes.c_void_p()
            _vcall(ctrl_ptr, 25, ctypes.c_long, ctypes.POINTER(ctypes.c_void_p))(ctrl_ptr, ctypes.byref(wv_ptr))
            self._wv_ptr = int(wv_ptr.value or 0)
            self._ready = True
            self.sync_bounds()
            _vcall(ctrl_ptr, 4, ctypes.c_long, wintypes.BOOL)(ctrl_ptr, 1)
            if self._pending_url:
                self.navigate(self._pending_url)
            elif self._pending_html:
                self.navigate_html(self._pending_html)
            if callable(self._on_ready):
                self._on_ready(self)

        def _on_env(hr: int, env_ptr: int):
            if hr < 0 or not env_ptr or self._closed:
                return
            self._env_ptr = env_ptr
            ctrl_handler = _make_handler(_on_ctrl)
            _vcall(env_ptr, 3, ctypes.c_long, wintypes.HWND, ctypes.c_void_p)(env_ptr, self.hwnd, ctrl_handler)

        user_dir = self.user_data_dir or default_webview_profile_dir()
        env_handler = _make_handler(_on_env)
        hr = create_env(None, user_dir, None, env_handler)
        if hr < 0:
            raise RuntimeError(f"CreateCoreWebView2EnvironmentWithOptions 失败: 0x{hr & 0xFFFFFFFF:08X}")

    def close(self):
        """释放 WebView2 COM 对象并关闭原生窗口。"""
        if self._closed:
            return
        self._closed = True
        self._ready = False
        if IS_WINDOWS:
            from pages.webview2_host import _com_release, _vcall
            if self._ctrl_ptr:
                try:
                    _vcall(self._ctrl_ptr, 24, ctypes.c_long)(self._ctrl_ptr)
                except Exception:
                    pass
                _com_release(self._ctrl_ptr)
            _com_release(self._wv_ptr)
            _com_release(self._env_ptr)
        self._ctrl_ptr = self._wv_ptr = self._env_ptr = 0
        if callable(self._on_close):
            try:
                self._on_close()
            except Exception:
                pass

    def destroy(self):
        """供 WM_DELETE_WINDOW 拦截器在保存完成后正式销毁原生窗口。"""
        self.close()
        if IS_WINDOWS and self.hwnd:
            hwnd = self.hwnd
            self.hwnd = 0
            ctypes.windll.user32.DestroyWindow(hwnd)

    def run(self):
        """创建原生 Win32 窗口并进入阻塞消息循环（零 Tkinter）。"""
        if not IS_WINDOWS:
            raise RuntimeError("Win32WebViewWindow 仅支持 Windows 平台")
        u32 = ctypes.windll.user32
        k32 = ctypes.windll.kernel32
        u32.DefWindowProcW.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
        u32.DefWindowProcW.restype = ctypes.c_ssize_t

        hinst = k32.GetModuleHandleW(None)

        def _wndproc(hwnd, msg, wp, lp):
            if msg == _WM_SIZE:
                self.sync_bounds()
                return 0
            if msg == _WM_MOVE:
                self._notify_moved()
                return 0
            if msg == _WM_APP_CALLBACK:
                self._drain_callbacks()
                return 0
            if msg == _WM_TIMER:
                self._fire_timer(int(wp))
                return 0
            if msg == _WM_GETMINMAXINFO and self._min_size:
                info = ctypes.cast(lp, ctypes.POINTER(_MINMAXINFO)).contents
                info.ptMinTrackSize.x = self._min_size[0]
                info.ptMinTrackSize.y = self._min_size[1]
                return 0
            if msg == _WM_CLOSE:
                handler = self._protocols.get("WM_DELETE_WINDOW")
                if handler is not None:
                    handler()
                    return 0
                self.close()
                u32.DestroyWindow(hwnd)
                return 0
            if msg == _WM_DESTROY:
                u32.PostQuitMessage(0)
                return 0
            return u32.DefWindowProcW(hwnd, msg, wp, lp)

        self._wndproc_ref = _WNDPROC(_wndproc)
        wc = _WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(_WNDCLASSEXW)
        wc.style = _CS_HREDRAW | _CS_VREDRAW
        wc.lpfnWndProc = self._wndproc_ref
        wc.hInstance = hinst
        wc.hCursor = u32.LoadCursorW(None, _IDC_ARROW)
        wc.hbrBackground = _COLOR_WINDOW + 1
        wc.lpszClassName = self._class_name
        u32.RegisterClassExW(ctypes.byref(wc))

        self.hwnd = u32.CreateWindowExW(
            0,
            self._class_name,
            self.title,
            _WS_OVERLAPPEDWINDOW | _WS_VISIBLE,
            _CW_USEDEFAULT,
            _CW_USEDEFAULT,
            self.width,
            self.height,
            None,
            None,
            hinst,
            None,
        )
        if not self.hwnd:
            raise RuntimeError("CreateWindowExW 创建原生窗口失败")

        if self._icon_path:
            self.set_icon(self._icon_path)
        u32.ShowWindow(self.hwnd, _SW_SHOW)
        u32.UpdateWindow(self.hwnd)
        self._init_webview2()

        msg = _MSG()
        while u32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            u32.TranslateMessage(ctypes.byref(msg))
            u32.DispatchMessageW(ctypes.byref(msg))


if __name__ == "__main__":
    from pages.unified_shell import UnifiedWebShellServer

    shell_srv = UnifiedWebShellServer()
    shell_srv.register_page("welcome", "🏠  首页", url="")
    shell_url = shell_srv.start()
    win = Win32WebViewWindow(
        title="OIT Native Win32 Shell (Zero-Tk)",
        on_close=shell_srv.stop,
    )
    win.navigate(shell_url)
    win.run()
