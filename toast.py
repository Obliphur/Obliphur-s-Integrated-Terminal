# -*- coding: utf-8 -*-
"""全局提示与轻弹窗总线（零 Tkinter 依赖，统一路由到 UnifiedWebShell 或 Win32 MessageBoxW）。"""

from __future__ import annotations

import sys

import config
from i18n import tr

_RUNTIME = {
    "root": None,
    "recording": None,
    "fog": None,          # () -> bool: 黑雾中时普通提示一律显示为 [???] (违规 error 与词条 clear 不遮)
    "web_toast": None,    # (text, kind, timeout) -> None
    "web_ask": None,      # (message, title, ok_text, cancel_text, danger) -> bool
    "web_notice": None,   # (title, message, buttons, options, on_options, hint) -> id
    "web_prompt": None,   # (title, message, on_done, limit) -> id
}


def set_web_sink(*, toast_fn=None, ask_fn=None, notice_fn=None, prompt_fn=None):
    """注册零 Tkinter 宿主（如 Win32WebViewWindow / UnifiedWebShell）的消息与弹窗接收器。"""
    _RUNTIME["web_toast"] = toast_fn
    _RUNTIME["web_ask"] = ask_fn
    _RUNTIME["web_notice"] = notice_fn
    _RUNTIME["web_prompt"] = prompt_fn


FOG_TEXT = "[???]"
MAX_QUEUE = 8
KIND_STYLE = {
    "info": ("accent", 4200),
    "success": ("success", 4200),
    "warn": ("warn", 6500),
    "error": ("danger", 9000),
}
MAX_VISIBLE = 3
TOAST_W = 380
PAD = 18
GAP = 8


def font_of(size_key: str, bold: bool = False):
    return config.font(size_key, bold)


def set_fog(fn):
    """注入"现在是不是黑雾"的判断 (黑雾: 合约期间看不到各种提示, MECHANICS 18.3)."""
    _RUNTIME["fog"] = fn


def _fogged() -> bool:
    fn = _RUNTIME["fog"]
    try:
        return bool(fn and fn())
    except Exception:
        return False


def bind_root(root):
    _RUNTIME["root"] = root


def _root():
    return _RUNTIME["root"]


def _work_area(ref_widget=None) -> tuple[int, int, int, int]:
    """获取参考窗口（或光标）所在显示器的工作区 (left, top, right, bottom)，扣除任务栏。"""
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes

            class _MONITORINFO(ctypes.Structure):
                _fields_ = [
                    ("cbSize", wintypes.DWORD),
                    ("rcMonitor", wintypes.RECT),
                    ("rcWork", wintypes.RECT),
                    ("dwFlags", wintypes.DWORD),
                ]

            u32 = ctypes.windll.user32
            hmon = None
            if ref_widget is not None:
                try:
                    hwnd = ref_widget if isinstance(ref_widget, int) else int(ref_widget.winfo_id())
                    if hwnd:
                        u32.GetAncestor.argtypes = (wintypes.HWND, wintypes.UINT)
                        u32.GetAncestor.restype = wintypes.HWND
                        root_hwnd = u32.GetAncestor(hwnd, 2) or hwnd
                        u32.IsIconic.argtypes = (wintypes.HWND,)
                        u32.IsIconic.restype = wintypes.BOOL
                        if not u32.IsIconic(root_hwnd):
                            u32.MonitorFromWindow.argtypes = (wintypes.HWND, wintypes.DWORD)
                            u32.MonitorFromWindow.restype = wintypes.HMONITOR
                            hmon = u32.MonitorFromWindow(root_hwnd, 2)
                except Exception:
                    hmon = None
            if not hmon:
                pt = wintypes.POINT()
                u32.GetCursorPos.argtypes = (ctypes.POINTER(wintypes.POINT),)
                u32.GetCursorPos.restype = wintypes.BOOL
                if u32.GetCursorPos(ctypes.byref(pt)):
                    u32.MonitorFromPoint.argtypes = (wintypes.POINT, wintypes.DWORD)
                    u32.MonitorFromPoint.restype = wintypes.HMONITOR
                    hmon = u32.MonitorFromPoint(pt, 2)
            if hmon:
                info = _MONITORINFO()
                info.cbSize = ctypes.sizeof(_MONITORINFO)
                u32.GetMonitorInfoW.argtypes = (wintypes.HMONITOR, ctypes.POINTER(_MONITORINFO))
                u32.GetMonitorInfoW.restype = wintypes.BOOL
                if u32.GetMonitorInfoW(hmon, ctypes.byref(info)):
                    rc = info.rcWork
                    if rc.right > rc.left and rc.bottom > rc.top:
                        return int(rc.left), int(rc.top), int(rc.right), int(rc.bottom)
            rect = wintypes.RECT()
            if u32.SystemParametersInfoW(48, 0, ctypes.byref(rect), 0):
                if rect.right > rect.left and rect.bottom > rect.top:
                    return int(rect.left), int(rect.top), int(rect.right), int(rect.bottom)
        except Exception:
            pass
    w_ref = ref_widget or _root()
    if w_ref is not None:
        try:
            return 0, 0, int(w_ref.winfo_screenwidth()), int(w_ref.winfo_screenheight())
        except Exception:
            pass
    return 0, 0, 1920, 1080


def _clamp_to_work_area(x: int, y: int, w: int, h: int, ref_widget=None) -> tuple[int, int]:
    """将窗口坐标钳制在所在显示器的工作区内。"""
    left, top, right, bottom = _work_area(ref_widget)
    x = max(left, min(int(x), max(left, right - int(w))))
    y = max(top, min(int(y), max(top, bottom - int(h))))
    return x, y


def _record(text: str, kind: str):
    if _RUNTIME["recording"] is not None:
        _RUNTIME["recording"].append((kind, text))


def toast(text, kind: str = "info", timeout=None, clear: bool = False):
    """发送一条非阻塞提示；clear 为 True 时黑雾也不遮挡。"""
    text = str(text)
    _record(text, kind)
    if kind != "error" and not clear and _fogged():
        text = FOG_TEXT
    fn = _RUNTIME["web_toast"]
    if fn is not None:
        try:
            fn(text, kind, timeout)
            return None
        except Exception:
            pass
    return None


def info(text, timeout=None, clear=False):
    return toast(text, "info", timeout, clear)


def success(text, timeout=None, clear=False):
    return toast(text, "success", timeout, clear)


def warn(text, timeout=None, clear=False):
    return toast(text, "warn", timeout, clear)


def error(text, timeout=None):
    return toast(text, "error", timeout)


def ask(message, title: str = None, ok_text: str = None,
        cancel_text: str = None, danger: bool = False) -> bool:
    title = title or tr("提示")
    _record(f"[ask] {title}: {message}", "ask")
    fn = _RUNTIME["web_ask"]
    if fn is not None:
        try:
            return bool(fn(message, title, ok_text, cancel_text, danger))
        except Exception:
            return False
    root = _root()
    if root is None:
        return False
    import win32_dialogs
    return win32_dialogs.msg_confirm(message, title=title, danger=danger, parent=root)


def notice(title: str, message: str, buttons=None, options=None, on_options=None, hint=None):
    """弹出只能手动关闭的提醒窗（零 Tk）。"""
    _record(f"[notice] {title}: {message}" + (f"\n{hint}" if hint else ""), "notice")
    fn = _RUNTIME["web_notice"]
    if fn is not None:
        try:
            return fn(title, message, buttons, options, on_options, hint)
        except Exception:
            return None
    root = _root()
    if root is None:
        return None
    import win32_dialogs
    body = f"{message}\n{hint}" if hint else str(message)
    win32_dialogs.msg_info(body, title=title, parent=root)
    return None


def prompt_name(title: str, message: str, on_done, limit: int = 24):
    """弹出单行文本输入窗（优先走 UnifiedWebShell 内联模态，否则退回独立 WebModal）。"""
    _record(f"[name] {title}: {message}", "notice")
    fn = _RUNTIME["web_prompt"]
    if fn is not None:
        try:
            return fn(title, message, on_done, limit)
        except Exception:
            return None
    try:
        from pages.web_modal import prompt_text_async
        return prompt_text_async(title, message, on_done, limit=limit)
    except Exception:
        return None


def start_recording():
    _RUNTIME["recording"] = []
    return _RUNTIME["recording"]


def stop_recording():
    out = _RUNTIME["recording"] or []
    _RUNTIME["recording"] = None
    return out


def messages():
    return list(_RUNTIME["recording"] or [])


def close_all():
    return None


showinfo = info
showwarning = warn
showerror = error
