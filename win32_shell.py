# -*- coding: utf-8 -*-
"""原生 Win32 + 单 WebView2 外壳（零 Tkinter 依赖，纯 Python 标准库 ctypes）。

能力：
1. 直接通过 Win32 `CreateWindowExW` 创建原生顶层/无边框/置顶/工具窗口并运行原生消息循环；
2. 直接把单个 `ICoreWebView2Controller` 挂载到窗口 HWND（复用 `pages.webview2_host`
   的 Runtime 查找与 COM 工具，零 Tk 对象或轮询）；
3. 支持 `--no-proxy-server`、`--disable-gpu-compositing`、暗色标题栏及首帧背景色同步；
4. 内置线程安全的 `post_callback(fn)`（`WM_APP + 1`）与兼容 Tk 签名的 `after` / `after_idle` / `after_cancel`。
"""

from __future__ import annotations

import ctypes
import itertools
import os
import queue
import re
import sys
import threading
from typing import Callable

IS_WINDOWS = sys.platform == "win32"

_ENV_ARG_LOCK = threading.Lock()
_CLASS_SEQ = itertools.count(1)

if IS_WINDOWS:
    from ctypes import wintypes

    _WS_OVERLAPPEDWINDOW = 0x00CF0000
    _WS_THICKFRAME = 0x00040000
    _WS_MAXIMIZEBOX = 0x00010000
    _WS_MINIMIZEBOX = 0x00020000
    _WS_POPUP = 0x80000000
    _WS_VISIBLE = 0x10000000
    _WS_EX_TOPMOST = 0x00000008
    _WS_EX_TOOLWINDOW = 0x00000080
    _WS_EX_LAYERED = 0x00080000
    _WS_EX_NOACTIVATE = 0x08000000
    _GWL_EXSTYLE = -20
    _LWA_ALPHA = 0x00000002
    _CW_USEDEFAULT = 0x80000000
    _CS_HREDRAW = 0x0002
    _CS_VREDRAW = 0x0001
    _IDC_ARROW = 32512
    _COLOR_WINDOW = 5
    _SW_HIDE = 0
    _SW_SHOW = 5
    _SW_SHOWNOACTIVATE = 4
    _SW_SHOWMAXIMIZED = 3
    _SW_MINIMIZE = 6
    _SW_RESTORE = 9
    _HWND_TOPMOST = -1
    _HWND_NOTOPMOST = -2
    _HWND_TOP = 0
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
    _SWP_NOACTIVATE = 0x0010
    _SM_CXSCREEN = 0
    _SM_CYSCREEN = 1

    # 独立 WinDLL 实例 + 完整 64 位 argtypes/restype，避免默认 c_int 截断指针与句柄导致 AV
    _u32 = ctypes.WinDLL("user32", use_last_error=True)
    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _g32 = ctypes.WinDLL("gdi32", use_last_error=True)
    _o32 = ctypes.WinDLL("ole32", use_last_error=True)

    _k32.GetModuleHandleW.argtypes = (wintypes.LPCWSTR,)
    _k32.GetModuleHandleW.restype = wintypes.HMODULE
    _k32.GetCurrentThreadId.argtypes = ()
    _k32.GetCurrentThreadId.restype = wintypes.DWORD

    _g32.CreateSolidBrush.argtypes = (wintypes.COLORREF,)
    _g32.CreateSolidBrush.restype = wintypes.HBRUSH
    _g32.DeleteObject.argtypes = (wintypes.HGDIOBJ,)
    _g32.DeleteObject.restype = wintypes.BOOL

    _o32.CoInitializeEx.argtypes = (ctypes.c_void_p, wintypes.DWORD)
    _o32.CoInitializeEx.restype = ctypes.c_long

    _u32.GetSystemMetrics.argtypes = (ctypes.c_int,)
    _u32.GetSystemMetrics.restype = ctypes.c_int
    _u32.GetWindowRect.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.RECT))
    _u32.GetWindowRect.restype = wintypes.BOOL
    _u32.GetClientRect.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.RECT))
    _u32.GetClientRect.restype = wintypes.BOOL
    _u32.IsIconic.argtypes = (wintypes.HWND,)
    _u32.IsIconic.restype = wintypes.BOOL
    _u32.IsZoomed.argtypes = (wintypes.HWND,)
    _u32.IsZoomed.restype = wintypes.BOOL
    _u32.SetWindowTextW.argtypes = (wintypes.HWND, wintypes.LPCWSTR)
    _u32.SetWindowTextW.restype = wintypes.BOOL
    _u32.LoadCursorW.argtypes = (wintypes.HINSTANCE, ctypes.c_void_p)
    _u32.LoadCursorW.restype = wintypes.HANDLE
    _u32.LoadImageW.argtypes = (wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT, ctypes.c_int, ctypes.c_int, wintypes.UINT)
    _u32.LoadImageW.restype = wintypes.HANDLE
    _u32.SendMessageW.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
    _u32.SendMessageW.restype = ctypes.c_ssize_t
    _u32.PostMessageW.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
    _u32.PostMessageW.restype = wintypes.BOOL
    _u32.SetWindowPos.argtypes = (wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT)
    _u32.SetWindowPos.restype = wintypes.BOOL
    _u32.GetWindowLongW.argtypes = (wintypes.HWND, ctypes.c_int)
    _u32.GetWindowLongW.restype = ctypes.c_long
    _u32.SetWindowLongW.argtypes = (wintypes.HWND, ctypes.c_int, ctypes.c_long)
    _u32.SetWindowLongW.restype = ctypes.c_long
    _u32.SetLayeredWindowAttributes.argtypes = (wintypes.HWND, wintypes.COLORREF, wintypes.BYTE, wintypes.DWORD)
    _u32.SetLayeredWindowAttributes.restype = wintypes.BOOL
    _u32.SetForegroundWindow.argtypes = (wintypes.HWND,)
    _u32.SetForegroundWindow.restype = wintypes.BOOL
    _u32.SetFocus.argtypes = (wintypes.HWND,)
    _u32.SetFocus.restype = wintypes.HWND
    _u32.ShowWindow.argtypes = (wintypes.HWND, ctypes.c_int)
    _u32.ShowWindow.restype = wintypes.BOOL
    _u32.UpdateWindow.argtypes = (wintypes.HWND,)
    _u32.UpdateWindow.restype = wintypes.BOOL
    _u32.SetTimer.argtypes = (wintypes.HWND, ctypes.c_size_t, wintypes.UINT, ctypes.c_void_p)
    _u32.SetTimer.restype = ctypes.c_size_t
    _u32.KillTimer.argtypes = (wintypes.HWND, ctypes.c_size_t)
    _u32.KillTimer.restype = wintypes.BOOL
    _u32.DestroyWindow.argtypes = (wintypes.HWND,)
    _u32.DestroyWindow.restype = wintypes.BOOL
    _u32.UnregisterClassW.argtypes = (wintypes.LPCWSTR, wintypes.HINSTANCE)
    _u32.UnregisterClassW.restype = wintypes.BOOL
    _u32.PostQuitMessage.argtypes = (ctypes.c_int,)
    _u32.PostQuitMessage.restype = None
    _u32.DefWindowProcW.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
    _u32.DefWindowProcW.restype = ctypes.c_ssize_t
    _u32.GetMessageW.argtypes = (ctypes.c_void_p, wintypes.HWND, wintypes.UINT, wintypes.UINT)
    _u32.GetMessageW.restype = ctypes.c_int
    _u32.TranslateMessage.argtypes = (ctypes.c_void_p,)
    _u32.TranslateMessage.restype = wintypes.BOOL
    _u32.DispatchMessageW.argtypes = (ctypes.c_void_p,)
    _u32.DispatchMessageW.restype = ctypes.c_ssize_t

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


def _parse_hex_rgb(hex_color: str) -> tuple[int, int, int] | None:
    s = str(hex_color or "").strip().lstrip("#")
    if len(s) == 6:
        try:
            return int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)
        except ValueError:
            return None
    return None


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
        topmost: bool = False,
        frameless: bool = False,
        resizable: bool = True,
        tool_window: bool = False,
        no_activate: bool = False,
        alpha: float | None = None,
        x: int | None = None,
        y: int | None = None,
        owner_hwnd: int = 0,
        use_system_proxy: bool = False,
        allow_context_menu: bool | None = None,
        enable_devtools: bool = False,
        bg_hex: str = "",
        maximized: bool = False,
        min_width: int = 120,
        min_height: int = 60,
    ):
        self.title = str(title or "OIT")
        self.width = max(int(min_width), int(width))
        self.height = max(int(min_height), int(height))
        self.x = int(x) if x is not None else None
        self.y = int(y) if y is not None else None
        self.user_data_dir = user_data_dir
        self._on_ready = on_ready
        self._on_close = on_close
        self._topmost = bool(topmost)
        self._frameless = bool(frameless)
        self._resizable = bool(resizable)
        self._tool_window = bool(tool_window)
        self._no_activate = bool(no_activate)
        self._alpha = float(alpha) if alpha is not None else None
        self._owner_hwnd = int(owner_hwnd or 0)
        self._use_system_proxy = bool(use_system_proxy)
        self._allow_context_menu = bool(use_system_proxy) if allow_context_menu is None else bool(allow_context_menu)
        self._enable_devtools = bool(enable_devtools)
        self._bg_hex = str(bg_hex or "")
        self._maximized = bool(maximized)

        self.hwnd: int = 0
        self._closed = False
        self._ready = False
        self._withdrawn = False
        self._pending_url = ""
        self._pending_html = ""
        self._env_ptr = 0
        self._ctrl_ptr = 0
        self._wv_ptr = 0
        self._com_refs: list = []
        self._cb_queue: queue.Queue[Callable[[], None]] = queue.Queue()
        self._timers: dict[int, tuple[int, Callable[[], None]]] = {}
        self._next_timer_id = 100
        self._protocols: dict[str, Callable[[], None]] = {}
        self._min_size: tuple[int, int] | None = None
        self._icon_path = ""
        self._wndproc_ref = None
        self._bg_brush = 0
        self._class_name = f"OITWin32Shell_{os.getpid()}_{next(_CLASS_SEQ)}"
        self._thread_id = 0
        self._resize_cb: Callable[[int, int], None] | None = None

    def winfo_exists(self) -> bool:
        return not self._closed

    def winfo_id(self) -> int:
        return int(self.hwnd or 0)

    def winfo_toplevel(self):
        return self

    def winfo_screenwidth(self) -> int:
        if IS_WINDOWS:
            return int(_u32.GetSystemMetrics(_SM_CXSCREEN) or 1920)
        return 1920

    def winfo_screenheight(self) -> int:
        if IS_WINDOWS:
            return int(_u32.GetSystemMetrics(_SM_CYSCREEN) or 1080)
        return 1080

    def _window_rect(self) -> tuple[int, int, int, int]:
        if IS_WINDOWS and self.hwnd:
            rc = wintypes.RECT()
            if _u32.GetWindowRect(self.hwnd, ctypes.byref(rc)):
                return int(rc.left), int(rc.top), int(rc.right - rc.left), int(rc.bottom - rc.top)
        return int(self.x or 0), int(self.y or 0), int(self.width), int(self.height)

    def winfo_x(self) -> int:
        return self._window_rect()[0]

    def winfo_y(self) -> int:
        return self._window_rect()[1]

    def winfo_rootx(self) -> int:
        return self._window_rect()[0]

    def winfo_rooty(self) -> int:
        return self._window_rect()[1]

    def winfo_width(self) -> int:
        return self._window_rect()[2]

    def winfo_height(self) -> int:
        return self._window_rect()[3]

    def state(self) -> str:
        if self._withdrawn:
            return "withdrawn"
        if IS_WINDOWS and self.hwnd:
            if _u32.IsIconic(self.hwnd):
                return "iconic"
            if _u32.IsZoomed(self.hwnd):
                return "zoomed"
        return "normal"

    def title_set(self, text: str):
        self.title = str(text or "OIT")
        if IS_WINDOWS and self.hwnd:
            _u32.SetWindowTextW(self.hwnd, self.title)

    def set_icon(self, ico_path: str):
        self._icon_path = str(ico_path or "")
        if IS_WINDOWS and self.hwnd and self._icon_path and os.path.isfile(self._icon_path):
            hicon = _u32.LoadImageW(
                None, self._icon_path, _IMAGE_ICON, 0, 0, _LR_LOADFROMFILE | _LR_DEFAULTSIZE
            )
            if hicon:
                _u32.SendMessageW(self.hwnd, _WM_SETICON, 0, int(hicon))
                _u32.SendMessageW(self.hwnd, _WM_SETICON, 1, int(hicon))

    def apply_titlebar_theme(self):
        if not (IS_WINDOWS and self.hwnd and not self._frameless):
            return
        try:
            import config
            config.apply_titlebar(int(self.hwnd))
        except Exception:
            pass

    def minsize(self, width: int, height: int):
        self._min_size = (max(0, int(width)), max(0, int(height)))

    def set_topmost(self, on: bool):
        self._topmost = bool(on)
        if IS_WINDOWS and self.hwnd:
            flags = _SWP_NOMOVE | _SWP_NOSIZE | (_SWP_NOACTIVATE if self._no_activate else 0)
            _u32.SetWindowPos(
                self.hwnd, _HWND_TOPMOST if self._topmost else _HWND_NOTOPMOST, 0, 0, 0, 0, flags
            )

    def set_alpha(self, alpha: float):
        a = max(0.05, min(1.0, float(alpha)))
        self._alpha = a
        if IS_WINDOWS and self.hwnd:
            ex = _u32.GetWindowLongW(self.hwnd, _GWL_EXSTYLE)
            if not (ex & _WS_EX_LAYERED):
                _u32.SetWindowLongW(self.hwnd, _GWL_EXSTYLE, ex | _WS_EX_LAYERED)
            _u32.SetLayeredWindowAttributes(self.hwnd, 0, int(round(a * 255)), _LWA_ALPHA)

    def attributes(self, name: str, value=None):
        if name == "-topmost":
            if value is None:
                return self._topmost
            self.set_topmost(bool(value))
            return None
        if name == "-alpha":
            if value is None:
                return 1.0 if self._alpha is None else self._alpha
            self.set_alpha(float(value))
            return None
        return None

    def lift(self):
        if IS_WINDOWS and self.hwnd:
            flags = _SWP_NOMOVE | _SWP_NOSIZE | (_SWP_NOACTIVATE if self._no_activate else 0)
            _u32.SetWindowPos(
                self.hwnd, _HWND_TOPMOST if self._topmost else _HWND_TOP, 0, 0, 0, 0, flags
            )

    def focus_force(self):
        if IS_WINDOWS and self.hwnd:
            _u32.SetForegroundWindow(self.hwnd)
            _u32.SetFocus(self.hwnd)

    def move_to(self, x: int, y: int, width: int | None = None, height: int | None = None):
        self.x, self.y = int(x), int(y)
        if width is not None:
            self.width = max(1, int(width))
        if height is not None:
            self.height = max(1, int(height))
        if IS_WINDOWS and self.hwnd:
            flags = _SWP_NOZORDER | (_SWP_NOACTIVATE if self._no_activate else 0)
            if width is None or height is None:
                flags |= _SWP_NOSIZE
            _u32.SetWindowPos(
                self.hwnd, None, self.x, self.y, self.width, self.height, flags
            )

    def geometry(self, spec: str = None):
        """设置或读取窗口大小/位置（支持 'WxH' 或 'WxH+X+Y' 或 'WxH-X-Y'）。"""
        if not spec:
            x, y, w, h = self._window_rect()
            return f"{w}x{h}{x:+d}{y:+d}"
        m = re.fullmatch(r"(\d+)x(\d+)(?:([+-]\d+)([+-]\d+))?", str(spec).strip())
        if not m:
            return None
        w, h = int(m.group(1)), int(m.group(2))
        self.width, self.height = w, h
        if m.group(3) is not None and m.group(4) is not None:
            x, y = int(m.group(3)), int(m.group(4))
            self.move_to(x, y, w, h)
        elif IS_WINDOWS and self.hwnd:
            flags = _SWP_NOMOVE | _SWP_NOZORDER | (_SWP_NOACTIVATE if self._no_activate else 0)
            _u32.SetWindowPos(self.hwnd, None, 0, 0, w, h, flags)
        return None

    wm_geometry = geometry

    def withdraw(self):
        self._withdrawn = True
        if IS_WINDOWS and self.hwnd:
            _u32.ShowWindow(self.hwnd, _SW_HIDE)

    def deiconify(self):
        self._withdrawn = False
        if IS_WINDOWS and self.hwnd:
            cmd = _SW_SHOWNOACTIVATE if self._no_activate else _SW_SHOW
            _u32.ShowWindow(self.hwnd, cmd)

    def iconify(self):
        if IS_WINDOWS and self.hwnd:
            _u32.ShowWindow(self.hwnd, _SW_MINIMIZE)

    def restore(self):
        self._withdrawn = False
        if IS_WINDOWS and self.hwnd:
            _u32.ShowWindow(self.hwnd, _SW_RESTORE)

    def protocol(self, name: str, fn: Callable[[], None]):
        if callable(fn):
            self._protocols[str(name)] = fn

    def after(self, delay_ms: int, fn: Callable, *args) -> int:
        """原生 Win32 一次性定时器（兼容 Tk after(ms, fn, *args) 签名，零 Tk 依赖）。"""
        if self._closed or not callable(fn):
            return 0
        tid = self._next_timer_id
        self._next_timer_id += 1
        delay = max(1, int(delay_ms))
        wrapped = (lambda f=fn, a=args: f(*a)) if args else fn
        self._timers[tid] = (delay, wrapped)
        if IS_WINDOWS and self.hwnd:
            _u32.SetTimer(self.hwnd, tid, delay, None)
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
            _u32.KillTimer(self.hwnd, tid)

    def _fire_timer(self, tid: int):
        if IS_WINDOWS and self.hwnd:
            _u32.KillTimer(self.hwnd, tid)
        entry = self._timers.pop(tid, None)
        fn = entry[1] if entry else None
        if callable(fn):
            try:
                fn()
            except Exception:
                import traceback
                traceback.print_exc(file=sys.stderr)

    def post_callback(self, fn: Callable[[], None]):
        """线程安全地投递回调到窗口所属 Win32 线程（WM_APP+1 立即唤醒）。"""
        if self._closed or not IS_WINDOWS:
            return
        self._cb_queue.put(fn)
        if self.hwnd:
            _u32.PostMessageW(self.hwnd, _WM_APP_CALLBACK, 0, 0)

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
        if _u32.GetClientRect(self.hwnd, ctypes.byref(rect)):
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

    def _apply_controller_background(self):
        if not (IS_WINDOWS and self._ctrl_ptr and not self._closed):
            return
        hex_color = self._bg_hex
        if not _parse_hex_rgb(hex_color):
            try:
                import config
                hex_color = config.COLORS.get("bg", "#12161f")
            except Exception:
                hex_color = "#12161f"
        rgb = _parse_hex_rgb(hex_color)
        if rgb is None:
            return
        try:
            from pages.webview2_host import _COREWEBVIEW2_COLOR, _GUID, _IID_CONTROLLER2, _com_release, _vcall
            ctrl2_ptr = ctypes.c_void_p()
            hr = _vcall(
                self._ctrl_ptr, 0, ctypes.c_long,
                ctypes.POINTER(_GUID), ctypes.POINTER(ctypes.c_void_p),
            )(self._ctrl_ptr, ctypes.byref(_IID_CONTROLLER2), ctypes.byref(ctrl2_ptr))
            if hr == 0 and ctrl2_ptr.value:
                c2 = int(ctrl2_ptr.value)
                try:
                    color = _COREWEBVIEW2_COLOR(255, rgb[0], rgb[1], rgb[2])
                    _vcall(c2, 27, ctypes.c_long, _COREWEBVIEW2_COLOR)(c2, color)
                finally:
                    _com_release(c2)
        except Exception:
            pass

    def _configure_settings(self):
        if not (IS_WINDOWS and self._wv_ptr):
            return
        try:
            from pages.webview2_host import _com_release, _vcall
            st_ptr = ctypes.c_void_p()
            hr = _vcall(self._wv_ptr, 3, ctypes.c_long, ctypes.POINTER(ctypes.c_void_p))(
                self._wv_ptr, ctypes.byref(st_ptr)
            )
            if hr == 0 and st_ptr.value:
                st = int(st_ptr.value)
                try:
                    # ICoreWebView2Settings:
                    # put_AreDefaultContextMenusEnabled=8, put_AreDevToolsEnabled=12, put_IsStatusBarEnabled=14
                    _vcall(st, 8, ctypes.c_long, wintypes.BOOL)(st, 1 if self._allow_context_menu else 0)
                    _vcall(st, 12, ctypes.c_long, wintypes.BOOL)(st, 1 if self._enable_devtools else 0)
                    _vcall(st, 14, ctypes.c_long, wintypes.BOOL)(st, 0)
                finally:
                    _com_release(st)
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
            default_floating_webview_profile_dir,
            default_webview_profile_dir,
            find_webview2_dll,
        )

        dll_path = find_webview2_dll()
        if not dll_path:
            raise RuntimeError("未检测到 Microsoft Edge WebView2 Runtime")

        user_dir = self.user_data_dir or (
            default_floating_webview_profile_dir() if self._use_system_proxy else default_webview_profile_dir()
        )
        os.makedirs(user_dir, exist_ok=True)
        _o32.CoInitializeEx(None, _COINIT_APARTMENTTHREADED)
        dll = ctypes.WinDLL(dll_path)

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
                    import traceback
                    traceback.print_exc(file=sys.stderr)
                return 0
            vt = _HandlerVTable(_QI_TYPE(qi), _ADDREF_TYPE(addref), _RELEASE_TYPE(release), _INVOKE_TYPE(invoke))
            co = _HandlerObj(ctypes.pointer(vt))
            self._com_refs.extend([vt, co])
            return ctypes.byref(co)

        def _on_ctrl(hr: int, ctrl_ptr: int):
            if hr < 0 or not ctrl_ptr or self._closed:
                if hr < 0:
                    print(f"[WebView2] CreateController callback failed: 0x{hr & 0xFFFFFFFF:08X}", file=sys.stderr)
                return
            _vcall(ctrl_ptr, 1, ctypes.c_ulong)(ctrl_ptr)  # AddRef
            self._ctrl_ptr = ctrl_ptr
            wv_ptr = ctypes.c_void_p()
            _vcall(ctrl_ptr, 25, ctypes.c_long, ctypes.POINTER(ctypes.c_void_p))(ctrl_ptr, ctypes.byref(wv_ptr))
            self._wv_ptr = int(wv_ptr.value or 0)
            self._ready = True
            self._apply_controller_background()
            self._configure_settings()
            self.sync_bounds()
            _vcall(ctrl_ptr, 4, ctypes.c_long, wintypes.BOOL)(ctrl_ptr, 1)
            if self._pending_url:
                self.navigate(self._pending_url)
            elif self._pending_html:
                self.navigate_html(self._pending_html)
            if callable(self._on_ready):
                self._on_ready(self)

        env_state = {"released": False}

        def _restore_env_once(has_prev, prev_extra):
            if env_state["released"]:
                return
            env_state["released"] = True
            try:
                if has_prev:
                    os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = prev_extra or ""
                else:
                    os.environ.pop("WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS", None)
            finally:
                try:
                    _ENV_ARG_LOCK.release()
                except RuntimeError:
                    pass

        _ENV_ARG_LOCK.acquire()
        has_prev = "WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS" in os.environ
        prev_extra = os.environ.get("WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS")
        tokens = [t for t in (prev_extra or "").split() if t != "--no-proxy-server"]
        if not self._use_system_proxy:
            tokens.append("--no-proxy-server")
        if "--disable-gpu-compositing" not in tokens:
            tokens.append("--disable-gpu-compositing")
        os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = " ".join(tokens)

        def _on_env(hr: int, env_ptr: int):
            _restore_env_once(has_prev, prev_extra)
            if hr < 0 or not env_ptr or self._closed:
                if hr < 0:
                    print(f"[WebView2] CreateEnv callback failed: 0x{hr & 0xFFFFFFFF:08X}", file=sys.stderr)
                return
            _vcall(env_ptr, 1, ctypes.c_ulong)(env_ptr)  # AddRef
            self._env_ptr = env_ptr
            ctrl_handler = _make_handler(_on_ctrl)
            hr2 = _vcall(env_ptr, 3, ctypes.c_long, wintypes.HWND, ctypes.c_void_p)(env_ptr, self.hwnd, ctrl_handler)
            if hr2 < 0:
                print(f"[WebView2] CreateController call failed: 0x{hr2 & 0xFFFFFFFF:08X}", file=sys.stderr)

        env_handler = _make_handler(_on_env)
        try:
            if hasattr(dll, "CreateWebViewEnvironmentWithOptionsInternal"):
                create_env = dll.CreateWebViewEnvironmentWithOptionsInternal
                create_env.argtypes = (
                    wintypes.BOOL,
                    ctypes.c_int,
                    wintypes.LPCWSTR,
                    ctypes.c_void_p,
                    ctypes.c_void_p,
                )
                create_env.restype = ctypes.c_long
                hr = create_env(True, 0, user_dir, None, env_handler)
            else:
                create_env = dll.CreateCoreWebView2EnvironmentWithOptions
                create_env.argtypes = (wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.c_void_p, ctypes.c_void_p)
                create_env.restype = ctypes.c_long
                hr = create_env(None, user_dir, None, env_handler)
        except Exception:
            _restore_env_once(has_prev, prev_extra)
            raise
        if hr < 0:
            _restore_env_once(has_prev, prev_extra)
            raise RuntimeError(f"WebView2 环境创建失败: 0x{hr & 0xFFFFFFFF:08X}")

    def close(self):
        """释放 WebView2 COM 对象并标记关闭。"""
        if self._closed:
            return
        self._closed = True
        self._ready = False
        if IS_WINDOWS and self.hwnd:
            for tid in list(self._timers.keys()):
                try:
                    _u32.KillTimer(self.hwnd, tid)
                except Exception:
                    pass
        self._timers.clear()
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
        """线程安全地关闭并销毁原生窗口。"""
        if not IS_WINDOWS:
            self.close()
            return
        cur_tid = _k32.GetCurrentThreadId()
        hwnd = self.hwnd
        if hwnd and self._thread_id and cur_tid != self._thread_id:
            self.post_callback(self.destroy)
            return
        self.close()
        if hwnd:
            self.hwnd = 0
            _u32.DestroyWindow(hwnd)
        if self._bg_brush:
            _g32.DeleteObject(self._bg_brush)
            self._bg_brush = 0

    def run(self):
        """创建原生 Win32 窗口并进入阻塞消息循环（零 Tkinter）。"""
        if not IS_WINDOWS:
            raise RuntimeError("Win32WebViewWindow 仅支持 Windows 平台")
        self._thread_id = _k32.GetCurrentThreadId()
        _u32.RegisterClassExW.argtypes = (ctypes.POINTER(_WNDCLASSEXW),)
        _u32.RegisterClassExW.restype = wintypes.ATOM
        _u32.CreateWindowExW.argtypes = (
            wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
            ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
            wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, ctypes.c_void_p,
        )
        _u32.CreateWindowExW.restype = wintypes.HWND

        hinst = _k32.GetModuleHandleW(None)

        def _wndproc(hwnd, msg, wp, lp):
            if msg == _WM_SIZE:
                self.sync_bounds()
                if callable(self._resize_cb):
                    try:
                        self._resize_cb(lp & 0xFFFF, (lp >> 16) & 0xFFFF)
                    except Exception:
                        pass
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
                _u32.DestroyWindow(hwnd)
                return 0
            if msg == _WM_DESTROY:
                self.close()
                _u32.PostQuitMessage(0)
                return 0
            return _u32.DefWindowProcW(hwnd, msg, wp, lp)

        bg_hex = self._bg_hex
        if not _parse_hex_rgb(bg_hex):
            try:
                import config
                bg_hex = config.COLORS.get("bg", "#12161f")
            except Exception:
                bg_hex = "#12161f"
        rgb = _parse_hex_rgb(bg_hex) or (18, 22, 31)
        colorref = rgb[0] | (rgb[1] << 8) | (rgb[2] << 16)
        self._bg_brush = _g32.CreateSolidBrush(colorref)

        self._wndproc_ref = _WNDPROC(_wndproc)
        wc = _WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(_WNDCLASSEXW)
        wc.style = _CS_HREDRAW | _CS_VREDRAW
        wc.lpfnWndProc = self._wndproc_ref
        wc.hInstance = hinst
        wc.hCursor = _u32.LoadCursorW(None, ctypes.c_void_p(_IDC_ARROW))
        wc.hbrBackground = self._bg_brush or (_COLOR_WINDOW + 1)
        wc.lpszClassName = self._class_name
        atom = _u32.RegisterClassExW(ctypes.byref(wc))
        registered = bool(atom)
        if not atom:
            err = ctypes.get_last_error()
            if err != 1410:  # ERROR_CLASS_ALREADY_EXISTS
                raise RuntimeError(f"RegisterClassExW 失败 (err={err})")

        try:
            if self._frameless:
                style = _WS_POPUP | _WS_VISIBLE
            else:
                style = _WS_OVERLAPPEDWINDOW | _WS_VISIBLE
                if not self._resizable:
                    style &= ~(_WS_THICKFRAME | _WS_MAXIMIZEBOX)
            ex_style = 0
            if self._topmost:
                ex_style |= _WS_EX_TOPMOST
            if self._tool_window:
                ex_style |= _WS_EX_TOOLWINDOW
            if self._no_activate:
                ex_style |= _WS_EX_NOACTIVATE
            if self._alpha is not None:
                ex_style |= _WS_EX_LAYERED

            wx = _CW_USEDEFAULT if self.x is None else self.x
            wy = _CW_USEDEFAULT if self.y is None else self.y
            self.hwnd = _u32.CreateWindowExW(
                ex_style,
                self._class_name,
                self.title,
                style,
                wx,
                wy,
                self.width,
                self.height,
                self._owner_hwnd or None,
                None,
                hinst,
                None,
            )
            if not self.hwnd:
                raise RuntimeError(f"CreateWindowExW 创建原生窗口失败 (err={ctypes.get_last_error()})")

            if self._alpha is not None:
                self.set_alpha(self._alpha)
            if self._icon_path:
                self.set_icon(self._icon_path)
            self.apply_titlebar_theme()
            for tid, (delay, _fn) in list(self._timers.items()):
                _u32.SetTimer(self.hwnd, tid, max(1, int(delay)), None)

            if self._withdrawn:
                _u32.ShowWindow(self.hwnd, _SW_HIDE)
            elif self._maximized:
                _u32.ShowWindow(self.hwnd, _SW_SHOWMAXIMIZED)
            else:
                _u32.ShowWindow(self.hwnd, _SW_SHOWNOACTIVATE if self._no_activate else _SW_SHOW)
            _u32.UpdateWindow(self.hwnd)
            self._init_webview2()

            msg = _MSG()
            while _u32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                _u32.TranslateMessage(ctypes.byref(msg))
                _u32.DispatchMessageW(ctypes.byref(msg))
        finally:
            if registered:
                try:
                    _u32.UnregisterClassW(self._class_name, hinst)
                except Exception:
                    pass


if __name__ == "__main__":
    from pages.unified_shell import UnifiedWebShellServer

    shell_srv = UnifiedWebShellServer()
    shell_srv.register_page("welcome", "首页", url="")
    shell_url = shell_srv.start()
    win = Win32WebViewWindow(
        title="OIT Native Win32 Shell (Zero-Tk)",
        on_close=shell_srv.stop,
    )
    win.navigate(shell_url)
    win.run()
