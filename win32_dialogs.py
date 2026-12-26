# -*- coding: utf-8 -*-
"""原生 Win32 文件与目录选择对话框（纯标准库 ctypes，零 Tkinter 依赖）。"""

from __future__ import annotations

import ctypes
import os
import sys
from pathlib import Path

IS_WINDOWS = sys.platform == "win32"

if IS_WINDOWS:
    from ctypes import wintypes

    _OFN_OVERWRITEPROMPT = 0x00000002
    _OFN_NOCHANGEDIR = 0x00000008
    _OFN_PATHMUSTEXIST = 0x00000800
    _OFN_FILEMUSTEXIST = 0x00001000
    _OFN_EXPLORER = 0x00080000

    _BIF_RETURNONLYFSDIRS = 0x00000001
    _BIF_NEWDIALOGSTYLE = 0x00000040
    _BFFM_INITIALIZED = 1
    _BFFM_SETSELECTIONW = 0x0400 + 103

    _BFFCALLBACK = ctypes.WINFUNCTYPE(ctypes.c_int, wintypes.HWND, wintypes.UINT, wintypes.LPARAM, wintypes.LPARAM)

    class _OPENFILENAMEW(ctypes.Structure):
        _fields_ = [
            ("lStructSize", wintypes.DWORD),
            ("hwndOwner", wintypes.HWND),
            ("hInstance", wintypes.HINSTANCE),
            ("lpstrFilter", wintypes.LPCWSTR),
            ("lpstrCustomFilter", wintypes.LPWSTR),
            ("nMaxCustFilter", wintypes.DWORD),
            ("nFilterIndex", wintypes.DWORD),
            ("lpstrFile", wintypes.LPWSTR),
            ("nMaxFile", wintypes.DWORD),
            ("lpstrFileTitle", wintypes.LPWSTR),
            ("nMaxFileTitle", wintypes.DWORD),
            ("lpstrInitialDir", wintypes.LPCWSTR),
            ("lpstrTitle", wintypes.LPCWSTR),
            ("Flags", wintypes.DWORD),
            ("nFileOffset", wintypes.WORD),
            ("nFileExtension", wintypes.WORD),
            ("lpstrDefExt", wintypes.LPCWSTR),
            ("lCustData", wintypes.LPARAM),
            ("lpfnHook", ctypes.c_void_p),
            ("lpTemplateName", wintypes.LPCWSTR),
            ("pvReserved", ctypes.c_void_p),
            ("dwReserved", wintypes.DWORD),
            ("FlagsEx", wintypes.DWORD),
        ]

    class _BROWSEINFOW(ctypes.Structure):
        _fields_ = [
            ("hwndOwner", wintypes.HWND),
            ("pidlRoot", ctypes.c_void_p),
            ("pszDisplayName", wintypes.LPWSTR),
            ("lpszTitle", wintypes.LPCWSTR),
            ("ulFlags", wintypes.UINT),
            ("lpfn", _BFFCALLBACK),
            ("lParam", wintypes.LPARAM),
            ("iImage", ctypes.c_int),
        ]


def _build_filter(filetypes) -> str:
    """将 [(描述, '*.wav *.mp3'), ...] 转换为 Win32 双 NUL 结尾过滤串。"""
    parts = []
    for label, pattern in filetypes or [("所有文件", "*.*")]:
        pat = ";".join(p.strip() for p in str(pattern).split() if p.strip()) or "*.*"
        parts.append(f"{label}\0{pat}")
    return "\0".join(parts) + "\0\0"


def _hwnd(parent) -> int:
    if isinstance(parent, int):
        return parent
    fn = getattr(parent, "winfo_id", None)
    if callable(fn):
        try:
            return int(fn())
        except Exception:
            return 0
    return 0


def open_file(*, title: str = "", filetypes=None, initialdir: str = "", parent=None) -> str:
    """打开原生文件选择框，取消返回空字符串。"""
    if not IS_WINDOWS:
        return ""
    buf = ctypes.create_unicode_buffer(32768)
    ofn = _OPENFILENAMEW()
    ofn.lStructSize = ctypes.sizeof(_OPENFILENAMEW)
    ofn.hwndOwner = _hwnd(parent)
    flt = _build_filter(filetypes)
    ofn.lpstrFilter = flt
    ofn.nFilterIndex = 1
    ofn.lpstrFile = ctypes.cast(buf, wintypes.LPWSTR)
    ofn.nMaxFile = len(buf)
    ofn.lpstrInitialDir = initialdir or None
    ofn.lpstrTitle = title or None
    ofn.Flags = _OFN_EXPLORER | _OFN_FILEMUSTEXIST | _OFN_PATHMUSTEXIST | _OFN_NOCHANGEDIR
    ok = ctypes.windll.comdlg32.GetOpenFileNameW(ctypes.byref(ofn))
    return buf.value if ok else ""


def save_file(*, title: str = "", initialfile: str = "", defaultextension: str = "",
              filetypes=None, initialdir: str = "", parent=None) -> str:
    """打开原生保存文件框，取消返回空字符串。"""
    if not IS_WINDOWS:
        return ""
    buf = ctypes.create_unicode_buffer(32768)
    if initialfile:
        buf.value = str(initialfile)
    ofn = _OPENFILENAMEW()
    ofn.lStructSize = ctypes.sizeof(_OPENFILENAMEW)
    ofn.hwndOwner = _hwnd(parent)
    flt = _build_filter(filetypes)
    ofn.lpstrFilter = flt
    ofn.nFilterIndex = 1
    ofn.lpstrFile = ctypes.cast(buf, wintypes.LPWSTR)
    ofn.nMaxFile = len(buf)
    ofn.lpstrInitialDir = initialdir or None
    ofn.lpstrTitle = title or None
    ofn.lpstrDefExt = (defaultextension or "").lstrip(".") or None
    ofn.Flags = _OFN_EXPLORER | _OFN_OVERWRITEPROMPT | _OFN_PATHMUSTEXIST | _OFN_NOCHANGEDIR
    ok = ctypes.windll.comdlg32.GetSaveFileNameW(ctypes.byref(ofn))
    return buf.value if ok else ""


def pick_directory(*, title: str = "", initialdir: str = "", parent=None) -> str:
    """打开原生目录选择框，取消返回空字符串。"""
    if not IS_WINDOWS:
        return ""
    init = os.path.normpath(initialdir) if initialdir and os.path.isdir(initialdir) else ""
    init_buf = ctypes.create_unicode_buffer(init) if init else None
    u32 = ctypes.WinDLL("user32")
    u32.SendMessageW.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
    u32.SendMessageW.restype = ctypes.c_ssize_t
    sh32 = ctypes.WinDLL("shell32")
    sh32.SHBrowseForFolderW.argtypes = (ctypes.POINTER(_BROWSEINFOW),)
    sh32.SHBrowseForFolderW.restype = ctypes.c_void_p
    sh32.SHGetPathFromIDListW.argtypes = (ctypes.c_void_p, wintypes.LPWSTR)
    sh32.SHGetPathFromIDListW.restype = wintypes.BOOL
    ole32 = ctypes.WinDLL("ole32")
    ole32.CoTaskMemFree.argtypes = (ctypes.c_void_p,)
    ole32.CoTaskMemFree.restype = None

    def _callback(hwnd, msg, _lparam, _data):
        if msg == _BFFM_INITIALIZED and init_buf is not None:
            u32.SendMessageW(hwnd, _BFFM_SETSELECTIONW, 1, ctypes.addressof(init_buf))
        return 0

    cb = _BFFCALLBACK(_callback)
    display = ctypes.create_unicode_buffer(260)
    bi = _BROWSEINFOW()
    bi.hwndOwner = _hwnd(parent)
    bi.pszDisplayName = ctypes.cast(display, wintypes.LPWSTR)
    bi.lpszTitle = title or None
    bi.ulFlags = _BIF_RETURNONLYFSDIRS | _BIF_NEWDIALOGSTYLE
    bi.lpfn = cb

    pidl = sh32.SHBrowseForFolderW(ctypes.byref(bi))
    if not pidl:
        return ""
    try:
        out = ctypes.create_unicode_buffer(32768)
        ok = sh32.SHGetPathFromIDListW(pidl, out)
        return str(Path(out.value)) if ok and out.value else ""
    finally:
        ole32.CoTaskMemFree(pidl)


def _msg_box(text: str, title: str, flags: int, parent=None) -> int:
    if not IS_WINDOWS:
        return 0
    return int(ctypes.windll.user32.MessageBoxW(_hwnd(parent), str(text), str(title or "OIT"), int(flags)))


def msg_info(text: str, title: str = "OIT", parent=None):
    """原生 Win32 信息提示框（零 Tkinter）。"""
    _msg_box(text, title, 0x00000040, parent)  # MB_OK | MB_ICONINFORMATION


def msg_warn(text: str, title: str = "OIT", parent=None):
    """原生 Win32 警告提示框（零 Tkinter）。"""
    _msg_box(text, title, 0x00000030, parent)  # MB_OK | MB_ICONWARNING


def msg_error(text: str, title: str = "OIT", parent=None):
    """原生 Win32 错误提示框（零 Tkinter）。"""
    _msg_box(text, title, 0x00000010, parent)  # MB_OK | MB_ICONERROR


def msg_confirm(text: str, title: str = "OIT", *, danger: bool = False, parent=None) -> bool:
    """原生 Win32 是/否确认框（零 Tkinter）。危险操作默认选中「否」。"""
    flags = 0x00000004 | (0x00000030 if danger else 0x00000020)  # MB_YESNO | ICON
    if danger:
        flags |= 0x00000100  # MB_DEFBUTTON2
    return _msg_box(text, title, flags, parent) == 6  # IDYES
