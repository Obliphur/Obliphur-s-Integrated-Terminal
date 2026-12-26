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

    def _callback(hwnd, msg, _lparam, _data):
        if msg == _BFFM_INITIALIZED and init_buf is not None:
            ctypes.windll.user32.SendMessageW(hwnd, _BFFM_SETSELECTIONW, 1, ctypes.addressof(init_buf))
        return 0

    cb = _BFFCALLBACK(_callback)
    display = ctypes.create_unicode_buffer(260)
    bi = _BROWSEINFOW()
    bi.hwndOwner = _hwnd(parent)
    bi.pszDisplayName = ctypes.cast(display, wintypes.LPWSTR)
    bi.lpszTitle = title or None
    bi.ulFlags = _BIF_RETURNONLYFSDIRS | _BIF_NEWDIALOGSTYLE
    bi.lpfn = cb

    pidl = ctypes.windll.shell32.SHBrowseForFolderW(ctypes.byref(bi))
    if not pidl:
        return ""
    try:
        out = ctypes.create_unicode_buffer(32768)
        ok = ctypes.windll.shell32.SHGetPathFromIDListW(pidl, out)
        return str(Path(out.value)) if ok and out.value else ""
    finally:
        ctypes.windll.ole32.CoTaskMemFree(pidl)
