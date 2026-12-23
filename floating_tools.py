# -*- coding: utf-8 -*-
"""悬浮工具箱：全局快捷键呼出选择面板、内置小工具（如计时器）与纯网页悬浮窗、拖拽定尺寸。"""

from __future__ import annotations

import ctypes
import sys
import threading
import time
import tkinter as tk
from dataclasses import dataclass
from typing import Callable
from urllib.parse import urlsplit

import config
from config import COLORS
from i18n import tr

IS_WINDOWS = sys.platform == "win32"

WIDTH_MIN, WIDTH_MAX = 260, 2400
HEIGHT_MIN, HEIGHT_MAX = 260, 1600


@dataclass(frozen=True)
class FloatingTool:
    id: str
    name: str
    url: str = ""
    desc: str = ""
    extra_domains: tuple[str, ...] = ()
    kind: str = "web"      # "web" | "builtin"
    badge: str = ""


FLOATING_TOOLS: list[FloatingTool] = [
    FloatingTool(
        id="timer",
        name="计时器",
        desc="悬浮小工具 · 正/倒计时、放缩、右键设置与自启动",
        kind="builtin",
        badge="小工具",
    ),
    FloatingTool(
        id="punctuator",
        name="中文标点与错别字检查",
        url="https://zh.punctuator.org/",
        desc="在线中文标点修正与错别字检查",
        kind="web",
        badge="网页",
    ),
]


def floating_tool_domains(tools: list[FloatingTool] | None = None) -> set[str]:
    """提取悬浮窗工具列表中的所有域名（供网络代理白名单放行）。"""
    domains: set[str] = set()
    for tool in (FLOATING_TOOLS if tools is None else tools):
        if getattr(tool, "kind", "web") != "web":
            continue
        host = (urlsplit(str(tool.url or "")).hostname or "").strip().lower().strip(".")
        if host:
            domains.add(host)
        for extra in getattr(tool, "extra_domains", ()) or ():
            eh = str(extra or "").strip().lower().strip(".")
            if eh:
                domains.add(eh)
    return domains


# ────────────────────────── 快捷键解析与边沿检测 ──────────────────────────

_MODIFIER_ALIASES: dict[str, str] = {
    "ctrl": "Ctrl",
    "control": "Ctrl",
    "ctl": "Ctrl",
    "alt": "Alt",
    "menu": "Alt",
    "shift": "Shift",
    "shft": "Shift",
    "win": "Win",
    "windows": "Win",
    "meta": "Win",
    "super": "Win",
}

_MODIFIER_ORDER = ("Ctrl", "Alt", "Shift", "Win")

_MODIFIER_VKS: dict[str, tuple[int, ...]] = {
    "Ctrl": (0x11, 0xA2, 0xA3),   # VK_CONTROL, LCONTROL, RCONTROL
    "Alt": (0x12, 0xA4, 0xA5),    # VK_MENU, LMENU, RMENU
    "Shift": (0x10, 0xA0, 0xA1),  # VK_SHIFT, LSHIFT, RSHIFT
    "Win": (0x5B, 0x5C),          # VK_LWIN, VK_RWIN
}

_SPECIAL_KEYS: dict[str, tuple[int, str]] = {
    "space": (0x20, "Space"),
    "tab": (0x09, "Tab"),
    "enter": (0x0D, "Enter"),
    "return": (0x0D, "Enter"),
    "esc": (0x1B, "Esc"),
    "escape": (0x1B, "Esc"),
    "backspace": (0x08, "Backspace"),
    "back": (0x08, "Backspace"),
    "delete": (0x2E, "Delete"),
    "del": (0x2E, "Delete"),
    "insert": (0x2D, "Insert"),
    "ins": (0x2D, "Insert"),
    "home": (0x24, "Home"),
    "end": (0x23, "End"),
    "pageup": (0x21, "PageUp"),
    "pgup": (0x21, "PageUp"),
    "pagedown": (0x22, "PageDown"),
    "pgdn": (0x22, "PageDown"),
    "up": (0x26, "Up"),
    "down": (0x28, "Down"),
    "left": (0x25, "Left"),
    "right": (0x27, "Right"),
    "`": (0xC0, "`"),
    "~": (0xC0, "`"),
    "grave": (0xC0, "`"),
    "-": (0xBD, "-"),
    "=": (0xBB, "="),
    "[": (0xDB, "["),
    "]": (0xDD, "]"),
    "\\": (0xDC, "\\"),
    ";": (0xBA, ";"),
    "'": (0xDE, "'"),
    ",": (0xBC, ","),
    ".": (0xBE, "."),
    "/": (0xBF, "/"),
}

for _ch in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
    _SPECIAL_KEYS[_ch.lower()] = (ord(_ch), _ch)
for _d in "0123456789":
    _SPECIAL_KEYS[_d] = (ord(_d), _d)
for _fn in range(1, 25):
    _SPECIAL_KEYS[f"f{_fn}"] = (0x6F + _fn, f"F{_fn}")


def _parse_hotkey_tokens(text: str) -> tuple[frozenset[str], tuple[tuple[int, str], ...]] | None:
    raw = str(text or "").strip()
    if not raw:
        return None
    parts = [p.strip() for p in raw.split("+") if p.strip()]
    if len(parts) < 2:
        return None

    mods: set[str] = set()
    keys: list[tuple[int, str]] = []
    seen_vks: set[int] = set()
    for token in parts:
        low = token.lower()
        mod = _MODIFIER_ALIASES.get(low)
        if mod:
            mods.add(mod)
            continue
        spec = _SPECIAL_KEYS.get(low)
        if spec is None:
            return None
        vk, canon = spec
        if vk not in seen_vks:
            seen_vks.add(vk)
            keys.append((vk, canon))

    if not mods or not keys:
        return None
    return frozenset(mods), tuple(keys)


def parse_hotkey(text: str) -> tuple[frozenset[str], tuple[int, ...]] | None:
    """解析快捷键字符串（如 'Ctrl+X+C'），至少需要 1 个修饰键和 1 个常规键。"""
    parsed = _parse_hotkey_tokens(text)
    if parsed is None:
        return None
    mods, keys = parsed
    return mods, tuple(vk for vk, _ in keys)


def normalize_hotkey(text: str) -> str | None:
    """规范化快捷键显示格式（如 'ctrl+x+c' -> 'Ctrl+X+C'）；非法返回 None。"""
    parsed = _parse_hotkey_tokens(text)
    if parsed is None:
        return None
    mods, keys = parsed
    mod_parts = [m for m in _MODIFIER_ORDER if m in mods]
    key_parts = [canon for _, canon in keys]
    return "+".join(mod_parts + key_parts)


class HotkeyEdgeDetector:
    """纯状态机：只在组合键从非触发态进入完整按下态的上升沿触发一次。"""

    def __init__(self, spec: tuple[frozenset[str], tuple[int, ...]] | None):
        self._mods, self._vks = spec if spec is not None else (frozenset(), ())
        self._latched = False

    def set_spec(self, spec: tuple[frozenset[str], tuple[int, ...]] | None):
        self._mods, self._vks = spec if spec is not None else (frozenset(), ())
        self._latched = False

    def update(self, pressed_vks: set[int] | frozenset[int]) -> bool:
        if not self._mods or not self._vks:
            self._latched = False
            return False

        # 判断各修饰键当前是否按下
        active_mods: set[str] = set()
        for mod, vks in _MODIFIER_VKS.items():
            if any(vk in pressed_vks for vk in vks):
                active_mods.add(mod)

        all_keys_down = all(vk in pressed_vks for vk in self._vks)
        if not all_keys_down or not self._mods.issubset(active_mods):
            self._latched = False
            return False

        # 额外按下了未声明的修饰键时不触发（例如按 Ctrl+Shift+X+C 不应触发 Ctrl+X+C）
        if active_mods != self._mods:
            return False

        if self._latched:
            return False
        self._latched = True
        return True


class GlobalHotkeyWatcher:
    """全局快捷键监听器：单主键组合优先使用 RegisterHotKey 消费按键，多主键或注册失败回退轮询。"""

    _HOTKEY_ID = 1
    _WM_HOTKEY = 0x0312
    _PM_REMOVE = 0x0001
    _MOD_FLAGS = {
        "Alt": 0x0001,
        "Ctrl": 0x0002,
        "Shift": 0x0004,
        "Win": 0x0008,
    }
    _MOD_NOREPEAT = 0x4000

    def __init__(self, root: tk.Misc, hotkey: str, on_trigger: Callable[[], None], poll_ms: int = 35):
        self._root = root
        self._on_trigger = on_trigger
        self._poll_s = max(0.015, float(poll_ms) / 1000.0)
        self._lock = threading.Lock()
        self._spec = parse_hotkey(hotkey)
        self._spec_version = 1
        self._detector = HotkeyEdgeDetector(self._spec)
        self._watch_vks: tuple[int, ...] = self._collect_watch_vks()
        self._paused = False
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    @staticmethod
    def _collect_watch_vks() -> tuple[int, ...]:
        vks: set[int] = set()
        for mod_vks in _MODIFIER_VKS.values():
            vks.update(mod_vks)
        return tuple(sorted(vks))

    def set_hotkey(self, hotkey: str):
        spec = parse_hotkey(hotkey)
        with self._lock:
            self._spec = spec
            self._spec_version += 1
            self._detector.set_spec(spec)
            extra = set(self._collect_watch_vks())
            if spec is not None:
                extra.update(spec[1])
            self._watch_vks = tuple(sorted(extra))

    def set_paused(self, paused: bool):
        with self._lock:
            self._paused = bool(paused)
            if self._paused:
                self._detector._latched = False

    def start(self):
        if not IS_WINDOWS:
            return
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self.set_hotkey_vks_sync()
        self._thread = threading.Thread(target=self._loop, name="oit-floating-hotkey", daemon=True)
        self._thread.start()

    def set_hotkey_vks_sync(self):
        with self._lock:
            vks = set(self._collect_watch_vks())
            vks.update(self._detector._vks)
            self._watch_vks = tuple(sorted(vks))

    def stop(self):
        self._stop_event.set()
        t = self._thread
        self._thread = None
        if t is not None and t.is_alive():
            t.join(timeout=0.3)

    @classmethod
    def _single_key_register_args(cls, spec: tuple[frozenset[str], tuple[int, ...]] | None) -> tuple[int, int] | None:
        if spec is None:
            return None
        mods, vks = spec
        if not mods or len(vks) != 1:
            return None
        flags = 0
        for mod in mods:
            flag = cls._MOD_FLAGS.get(mod)
            if not flag:
                return None
            flags |= flag
        return flags | cls._MOD_NOREPEAT, int(vks[0])

    def _loop(self):
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        get_key = user32.GetAsyncKeyState
        reg_hk = user32.RegisterHotKey
        reg_hk.argtypes = (wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT)
        reg_hk.restype = wintypes.BOOL
        unreg_hk = user32.UnregisterHotKey
        unreg_hk.argtypes = (wintypes.HWND, ctypes.c_int)
        unreg_hk.restype = wintypes.BOOL
        peek_msg = user32.PeekMessageW
        peek_msg.argtypes = (ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT, wintypes.UINT)
        peek_msg.restype = wintypes.BOOL

        msg = wintypes.MSG()
        registered = False
        applied_version = -1

        try:
            while not self._stop_event.is_set():
                with self._lock:
                    paused = self._paused
                    vks = self._watch_vks
                    detector = self._detector
                    spec = self._spec
                    version = self._spec_version

                if version != applied_version:
                    if registered:
                        try:
                            unreg_hk(None, self._HOTKEY_ID)
                        except Exception:
                            pass
                        registered = False
                    reg_args = self._single_key_register_args(spec)
                    if reg_args is not None:
                        try:
                            registered = bool(reg_hk(None, self._HOTKEY_ID, reg_args[0], reg_args[1]))
                        except Exception:
                            registered = False
                    applied_version = version

                if registered:
                    triggered = False
                    while peek_msg(ctypes.byref(msg), None, self._WM_HOTKEY, self._WM_HOTKEY, self._PM_REMOVE):
                        if msg.wParam == self._HOTKEY_ID and not paused:
                            triggered = True
                    if triggered:
                        try:
                            self._root.after(0, self._on_trigger)
                        except tk.TclError:
                            break
                elif not paused and vks:
                    pressed = {vk for vk in vks if get_key(vk) & 0x8000}
                    if detector.update(pressed):
                        try:
                            self._root.after(0, self._on_trigger)
                        except tk.TclError:
                            break
                time.sleep(self._poll_s)
        finally:
            if registered:
                try:
                    unreg_hk(None, self._HOTKEY_ID)
                except Exception:
                    pass


# ────────────────────────── Win32 窗口样式工具 ──────────────────────────

def _top_hwnd(win: tk.Misc) -> int:
    try:
        hwnd = int(win.winfo_id())
        if IS_WINDOWS and hwnd:
            user32 = ctypes.windll.user32
            root_hwnd = user32.GetAncestor(hwnd, 2)  # GA_ROOT = 2
            if root_hwnd:
                return int(root_hwnd)
            parent = user32.GetParent(hwnd)
            if parent:
                return int(parent)
        return hwnd
    except Exception:
        return 0


def style_close_only_resizable(win: tk.Toplevel, allow_minimize: bool = False):
    """保留标题栏、关闭按钮与边框拖拽调整大小，按需保留最小化按钮，去掉最大化按钮。"""
    win.update_idletasks()
    if not IS_WINDOWS:
        return
    try:
        hwnd = _top_hwnd(win)
        if not hwnd:
            return
        user32 = ctypes.windll.user32
        GWL_STYLE = -16
        WS_MAXIMIZEBOX = 0x00010000
        WS_MINIMIZEBOX = 0x00020000
        WS_THICKFRAME = 0x00040000
        WS_SYSMENU = 0x00080000
        WS_CAPTION = 0x00C00000
        SWP_NOSIZE = 0x0001
        SWP_NOMOVE = 0x0002
        SWP_NOZORDER = 0x0004
        SWP_NOACTIVATE = 0x0010
        SWP_FRAMECHANGED = 0x0020

        style = user32.GetWindowLongW(hwnd, GWL_STYLE)
        keep_flags = WS_CAPTION | WS_SYSMENU | WS_THICKFRAME
        strip_flags = WS_MAXIMIZEBOX
        if allow_minimize:
            keep_flags |= WS_MINIMIZEBOX
        else:
            strip_flags |= WS_MINIMIZEBOX
        style = (style | keep_flags) & ~strip_flags
        user32.SetWindowLongW(hwnd, GWL_STYLE, style)
        user32.SetWindowPos(
            hwnd, 0, 0, 0, 0, 0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED,
        )
    except Exception:
        pass


def bring_to_front(win: tk.Toplevel, topmost: bool | None = None):
    """温和将窗口提到前台并聚焦，不暴力附加前台线程队列或强改置顶状态。"""
    try:
        win.deiconify()
        win.update_idletasks()
        if topmost is not None:
            win.attributes("-topmost", bool(topmost))
        win.lift()
    except tk.TclError:
        return
    if IS_WINDOWS:
        try:
            user32 = ctypes.windll.user32
            hwnd = _top_hwnd(win)
            if hwnd:
                SW_RESTORE = 9
                SW_SHOW = 5
                user32.ShowWindow(hwnd, SW_RESTORE if user32.IsIconic(hwnd) else SW_SHOW)
                user32.BringWindowToTop(hwnd)
                user32.SetForegroundWindow(hwnd)
        except Exception:
            pass
    try:
        win.focus_set()
    except tk.TclError:
        pass


def _clamp_size(width: int, height: int) -> tuple[int, int]:
    w = max(WIDTH_MIN, min(WIDTH_MAX, int(width)))
    h = max(HEIGHT_MIN, min(HEIGHT_MAX, int(height)))
    return w, h


def _active_monitor_work_area(win: tk.Misc, ref_widget: tk.Misc | None = None) -> tuple[int, int, int, int]:
    """返回当前光标或参考窗口所在显示器的工作区 (left, top, right, bottom)；失败时回退主屏。"""
    if IS_WINDOWS:
        try:
            from ctypes import wintypes

            class _MONITORINFO(ctypes.Structure):
                _fields_ = [
                    ("cbSize", wintypes.DWORD),
                    ("rcMonitor", wintypes.RECT),
                    ("rcWork", wintypes.RECT),
                    ("dwFlags", wintypes.DWORD),
                ]

            u32 = ctypes.windll.user32
            get_cursor_pos = u32.GetCursorPos
            get_cursor_pos.argtypes = (ctypes.POINTER(wintypes.POINT),)
            get_cursor_pos.restype = wintypes.BOOL
            monitor_from_point = u32.MonitorFromPoint
            monitor_from_point.argtypes = (wintypes.POINT, wintypes.DWORD)
            monitor_from_point.restype = wintypes.HMONITOR
            get_monitor_info = u32.GetMonitorInfoW
            get_monitor_info.argtypes = (wintypes.HMONITOR, ctypes.POINTER(_MONITORINFO))
            get_monitor_info.restype = wintypes.BOOL

            pt = wintypes.POINT()
            use_point = bool(get_cursor_pos(ctypes.byref(pt)))
            if not use_point and ref_widget is not None:
                try:
                    pt.x = int(ref_widget.winfo_rootx() + ref_widget.winfo_width() // 2)
                    pt.y = int(ref_widget.winfo_rooty() + ref_widget.winfo_height() // 2)
                    use_point = True
                except Exception:
                    pass
            if use_point:
                hmon = monitor_from_point(pt, 2)  # MONITOR_DEFAULTTONEAREST
                if hmon:
                    info = _MONITORINFO()
                    info.cbSize = ctypes.sizeof(_MONITORINFO)
                    if get_monitor_info(hmon, ctypes.byref(info)):
                        rc = info.rcWork
                        if rc.right > rc.left and rc.bottom > rc.top:
                            return int(rc.left), int(rc.top), int(rc.right), int(rc.bottom)
        except Exception:
            pass
    return 0, 0, win.winfo_screenwidth(), win.winfo_screenheight()


def _center_geometry(win: tk.Misc, w: int, h: int, ref_widget: tk.Misc | None = None, y_ratio: float | None = None) -> str:
    left, top, right, bottom = _active_monitor_work_area(win, ref_widget)
    mw, mh = max(1, right - left), max(1, bottom - top)
    x = left + max(0, (mw - w) // 2)
    y = top + max(0, (mh - h) // 2) if y_ratio is None else top + max(0, int(mh * y_ratio))
    if y + h > bottom:
        y = max(top, bottom - h)
    return f"{w}x{h}{x:+d}{y:+d}"


# ────────────────────────── 选择面板 / 悬浮窗 / 尺寸校准 ──────────────────────────

class FloatingToolPicker:
    """全局快捷键呼出的悬浮工具选择面板：鼠标左键或方向键选择，左键 / Enter 打开。"""

    def __init__(
        self,
        root: tk.Tk,
        tools: list[FloatingTool],
        on_select: Callable[[FloatingTool], None],
        on_closed: Callable[[], None] | None = None,
    ):
        self._root = root
        self._tools = list(tools)
        self._on_select = on_select
        self._on_closed = on_closed
        self._idx = 0
        self._closed = False
        self._activating = False
        self._opened_at = time.monotonic()
        self._focus_out_job = None
        self._rows: list[tuple[tk.Frame, tk.Frame, tk.Label, tk.Label, tk.Label]] = []

        self.win = tk.Toplevel(root)
        self.win.withdraw()
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.configure(bg=COLORS["border"])

        panel = tk.Frame(self.win, bg=COLORS["bg_card"], padx=14, pady=12)
        panel.pack(fill="both", expand=True, padx=1, pady=1)

        hdr = tk.Frame(panel, bg=COLORS["bg_card"])
        hdr.pack(fill="x", pady=(0, 8))
        tk.Label(
            hdr, text=tr("悬浮工具箱"), bg=COLORS["bg_card"], fg=COLORS["text"],
            font=config.font("body", bold=True),
        ).pack(side="left")
        tk.Label(
            hdr, text=tr("↑↓ 选择 · 左键 / Enter 打开 · Esc 关闭"),
            bg=COLORS["bg_card"], fg=COLORS["text_dim"], font=config.font("small"),
        ).pack(side="right")

        list_box = tk.Frame(panel, bg=COLORS["bg_card"])
        list_box.pack(fill="both", expand=True)

        for idx, tool in enumerate(self._tools):
            row = tk.Frame(list_box, bg=COLORS["bg"], padx=10, pady=8, cursor="hand2")
            row.pack(fill="x", pady=3)
            title_row = tk.Frame(row, bg=COLORS["bg"])
            title_row.pack(fill="x")
            lbl_name = tk.Label(
                title_row, text=tr(tool.name), bg=COLORS["bg"], fg=COLORS["text"],
                font=config.font("body", bold=True), anchor="w",
            )
            lbl_name.pack(side="left")
            badge_text = tool.badge or ("小工具" if tool.kind == "builtin" else "网页")
            lbl_badge = tk.Label(
                title_row, text=tr(badge_text),
                bg=COLORS["bg_card"], fg=COLORS["text_dim"],
                font=config.font("small"), padx=6, pady=1,
            )
            lbl_badge.pack(side="right")
            if tool.kind == "builtin" or not tool.url:
                sub_text = tr(tool.desc) if tool.desc else tr("内置小工具")
            elif tool.desc:
                sub_text = f"{tr(tool.desc)}  ·  {tool.url}"
            else:
                sub_text = tool.url
            lbl_sub = tk.Label(
                row, text=sub_text,
                bg=COLORS["bg"], fg=COLORS["text_dim"], font=config.font("small"), anchor="w",
            )
            lbl_sub.pack(fill="x", pady=(2, 0))
            for w in (row, title_row, lbl_name, lbl_badge, lbl_sub):
                w.bind("<Enter>", lambda _e, i=idx: self._select(i))
                w.bind("<Button-1>", lambda _e, i=idx: self._on_click(i))
            self._rows.append((row, title_row, lbl_name, lbl_badge, lbl_sub))

        self._render_selection()

        self.win.update_idletasks()
        req_w = max(420, self.win.winfo_reqwidth())
        req_h = max(120, self.win.winfo_reqheight())
        self.win.geometry(_center_geometry(self.win, req_w, req_h, self._root, y_ratio=0.28))

        self.win.bind("<Up>", self._on_up)
        self.win.bind("<Down>", self._on_down)
        self.win.bind("<Return>", self._on_enter)
        self.win.bind("<KP_Enter>", self._on_enter)
        self.win.bind("<Escape>", lambda _e: self.close())
        self.win.bind("<FocusOut>", self._on_focus_out)
        self.win.protocol("WM_DELETE_WINDOW", self.close)

        bring_to_front(self.win)
        try:
            self.win.after(25, lambda: (not self._closed) and self.win.winfo_exists() and self.win.focus_force())
        except tk.TclError:
            pass

    def _select(self, idx: int):
        if not self._tools:
            return
        self._idx = idx % len(self._tools)
        self._render_selection()

    def _render_selection(self):
        sel_bg = COLORS.get("accent_fill", COLORS["accent"])
        sel_fg = COLORS.get("on_accent_fill", COLORS["on_accent"])
        norm_bg = COLORS["bg"]
        for i, (row, title_row, lbl_name, lbl_badge, lbl_sub) in enumerate(self._rows):
            if i == self._idx:
                row.configure(bg=sel_bg)
                title_row.configure(bg=sel_bg)
                lbl_name.configure(bg=sel_bg, fg=sel_fg)
                lbl_badge.configure(bg=sel_bg, fg=sel_fg)
                lbl_sub.configure(bg=sel_bg, fg=sel_fg)
            else:
                row.configure(bg=norm_bg)
                title_row.configure(bg=norm_bg)
                lbl_name.configure(bg=norm_bg, fg=COLORS["text"])
                lbl_badge.configure(bg=COLORS["bg_card"], fg=COLORS["text_dim"])
                lbl_sub.configure(bg=norm_bg, fg=COLORS["text_dim"])

    def _on_up(self, _event=None):
        if self._tools:
            self._select(self._idx - 1)
        return "break"

    def _on_down(self, _event=None):
        if self._tools:
            self._select(self._idx + 1)
        return "break"

    def _on_enter(self, _event=None):
        if self._tools:
            self._activate(self._idx)
        return "break"

    def _on_click(self, idx: int):
        self._activating = True
        self._select(idx)
        self._activate(idx)
        return "break"

    def _on_focus_out(self, _event=None):
        if self._closed or self._activating:
            return
        # 刚打开 180ms 内可能因 Win32 焦点切换产生瞬态 FocusOut，忽略以免闪退
        if time.monotonic() - self._opened_at < 0.18:
            return
        if self._focus_out_job is not None:
            try:
                self.win.after_cancel(self._focus_out_job)
            except tk.TclError:
                pass
            self._focus_out_job = None
        try:
            self._focus_out_job = self.win.after(150, self._check_focus_out)
        except tk.TclError:
            pass

    def _check_focus_out(self):
        self._focus_out_job = None
        if self._closed or self._activating:
            return
        try:
            focused = self.win.focus_get()
            if focused is not None and focused.winfo_toplevel() is self.win:
                return
            # 鼠标指针仍在面板内且左键按下时，等待 <Button-1> 激活完成，避免被失焦提前关闭
            px, py = self.win.winfo_pointerxy()
            wx, wy = self.win.winfo_rootx(), self.win.winfo_rooty()
            ww, wh = self.win.winfo_width(), self.win.winfo_height()
            if wx <= px <= wx + ww and wy <= py <= wy + wh:
                if IS_WINDOWS and (ctypes.windll.user32.GetAsyncKeyState(0x01) & 0x8000):
                    self._focus_out_job = self.win.after(80, self._check_focus_out)
                    return
        except tk.TclError:
            pass
        self.close()

    def _activate(self, idx: int):
        if self._closed or not (0 <= idx < len(self._tools)):
            return
        self._activating = True
        tool = self._tools[idx]
        self.close()
        self._on_select(tool)

    def close(self):
        if self._closed:
            return
        self._closed = True
        if self._focus_out_job is not None:
            try:
                self.win.after_cancel(self._focus_out_job)
            except tk.TclError:
                pass
            self._focus_out_job = None
        try:
            self.win.destroy()
        except tk.TclError:
            pass
        if callable(self._on_closed):
            self._on_closed()


class FloatingWebWindow:
    """网页悬浮窗：支持置顶切换、最小化、Esc 关闭与外网右键菜单。"""

    def __init__(
        self,
        root: tk.Tk,
        tool: FloatingTool,
        width: int,
        height: int,
        on_closed: Callable[[str], None] | None = None,
    ):
        from pages.webview2_host import WebView2Host, is_webview2_available

        self.tool = tool
        self._on_closed = on_closed
        self._closed = False
        self._topmost = True
        self._host: WebView2Host | None = None

        w, h = _clamp_size(width, height)
        self.win = tk.Toplevel(root)
        self.win.title(tr(tool.name))
        self.win.resizable(True, True)
        self.win.minsize(WIDTH_MIN, HEIGHT_MIN)
        self.win.configure(bg=COLORS["bg"])

        self.win.geometry(_center_geometry(self.win, w, h, root))
        style_close_only_resizable(self.win, allow_minimize=True)
        self.win.attributes("-topmost", True)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.bind("<Escape>", lambda _e: self.close())

        top_bar = tk.Frame(self.win, bg=COLORS["bg_card"])
        top_bar.pack(side="top", fill="x")
        self._pin_btn = tk.Label(
            top_bar, text=tr("取消置顶"), bg=COLORS["bg_card"], fg=COLORS["text_dim"],
            font=config.font("small"), cursor="hand2", padx=10, pady=4,
        )
        self._pin_btn.pack(side="right")
        self._pin_btn.bind("<Button-1>", lambda _e: self.toggle_topmost())
        self._pin_btn.bind("<Enter>", lambda _e: self._pin_btn.configure(bg=COLORS["border"], fg=COLORS["text"]))
        self._pin_btn.bind("<Leave>", lambda _e: self._pin_btn.configure(bg=COLORS["bg_card"], fg=COLORS["text_dim"]))
        tk.Frame(self.win, bg=COLORS["border"], height=1).pack(side="top", fill="x")

        if is_webview2_available():
            self._host = WebView2Host(
                self.win,
                bg=COLORS["bg"],
                use_system_proxy=True,
                allow_context_menu=True,
                on_error=self._on_web_error,
            )
            self._host.pack(fill="both", expand=True)
            self._host.set_visible(True)
            self._host.start(tool.url)
        else:
            tk.Label(
                self.win,
                text=tr("未检测到 Microsoft Edge WebView2 Runtime，无法加载网页。"),
                bg=COLORS["bg"], fg=COLORS["text_dim"], font=config.font("body"),
                wraplength=max(200, w - 32), justify="center",
            ).pack(expand=True, padx=16, pady=16)

        bring_to_front(self.win, topmost=self._topmost)

    def toggle_topmost(self):
        if self._closed:
            return
        self._topmost = not self._topmost
        try:
            self.win.attributes("-topmost", self._topmost)
            self._pin_btn.configure(text=tr("取消置顶") if self._topmost else tr("置顶"))
        except tk.TclError:
            pass

    def _on_web_error(self, msg: str):
        if self._closed:
            return
        try:
            if self._host is not None:
                self._host.pack_forget()
            tk.Label(
                self.win, text=msg, bg=COLORS["bg"], fg=COLORS["text_dim"],
                font=config.font("body"), wraplength=320, justify="center",
            ).pack(expand=True, padx=16, pady=16)
        except tk.TclError:
            pass

    def bring_to_front(self):
        if not self._closed:
            bring_to_front(self.win, topmost=self._topmost)

    def close(self):
        if self._closed:
            return
        self._closed = True
        if self._host is not None:
            try:
                self._host.close()
            except Exception:
                pass
            self._host = None
        try:
            self.win.destroy()
        except tk.TclError:
            pass
        if callable(self._on_closed):
            self._on_closed(self.tool.id)


class FloatingSizeDialog:
    """通过打开窗口 -> 鼠标拖边缘调整 -> 关闭自动保存来修改悬浮窗默认尺寸。"""

    def __init__(
        self,
        root: tk.Tk,
        width: int,
        height: int,
        on_save: Callable[[int, int], None],
        on_closed: Callable[[], None] | None = None,
    ):
        self._on_save = on_save
        self._on_closed = on_closed
        self._closed = False
        w, h = _clamp_size(width, height)
        self._cur_size = (w, h)

        self.win = tk.Toplevel(root)
        self.win.title(tr("调整悬浮窗默认大小"))
        self.win.resizable(True, True)
        self.win.minsize(WIDTH_MIN, HEIGHT_MIN)
        self.win.configure(bg=COLORS["bg"])

        self.win.geometry(_center_geometry(self.win, w, h, root))
        style_close_only_resizable(self.win)
        self.win.attributes("-topmost", True)
        self.win.protocol("WM_DELETE_WINDOW", self.close)

        box = tk.Frame(self.win, bg=COLORS["bg"])
        box.pack(expand=True, padx=20, pady=20)
        self._lbl_size = tk.Label(
            box, text=f"{w} × {h} px", bg=COLORS["bg"], fg=COLORS["text"],
            font=config.font("h1", bold=True),
        )
        self._lbl_size.pack(pady=(0, 8))
        tk.Label(
            box,
            text=tr("拖动窗口边缘调整默认大小，关闭窗口后自动保存。"),
            bg=COLORS["bg"], fg=COLORS["text_dim"], font=config.font("body"),
            justify="center", wraplength=240,
        ).pack()

        self.win.bind("<Configure>", self._on_configure)
        bring_to_front(self.win)

    def _on_configure(self, event=None):
        if self._closed or (event is not None and event.widget is not self.win):
            return
        try:
            w = int(self.win.winfo_width())
            h = int(self.win.winfo_height())
            if w > 1 and h > 1:
                self._cur_size = _clamp_size(w, h)
                self._lbl_size.configure(text=f"{self._cur_size[0]} × {self._cur_size[1]} px")
        except tk.TclError:
            pass

    def close(self):
        if self._closed:
            return
        self._closed = True
        try:
            w = int(self.win.winfo_width())
            h = int(self.win.winfo_height())
            if w > 1 and h > 1:
                self._cur_size = _clamp_size(w, h)
        except tk.TclError:
            pass
        final_w, final_h = self._cur_size
        try:
            self.win.destroy()
        except tk.TclError:
            pass
        try:
            self._on_save(final_w, final_h)
        finally:
            if callable(self._on_closed):
                self._on_closed()


class FloatingToolManager:
    """统一管理全局快捷键、选择面板、已打开的内置小工具 / 网页悬浮窗以及默认尺寸校准窗口。"""

    def __init__(
        self,
        root: tk.Tk,
        settings,
        tools: list[FloatingTool] | None = None,
        data_dir: Callable[[], str] | str | None = None,
        on_open_sound_settings: Callable[[], None] | None = None,
    ):
        self.root = root
        self.settings = settings
        self.tools = list(tools) if tools is not None else list(FLOATING_TOOLS)
        self._data_dir = data_dir
        self._on_open_sound_settings = on_open_sound_settings
        self._picker: FloatingToolPicker | None = None
        self._windows: dict[str, object] = {}
        self._size_dialog: FloatingSizeDialog | None = None
        self._watcher = GlobalHotkeyWatcher(
            root,
            str(settings.value("FLOATING_HOTKEY") or config.FLOATING_HOTKEY),
            self.open_picker,
        )

    def start(self):
        self._watcher.start()

    def maybe_autostart_tools(self):
        """按设置自动启动内置小工具（例如打开 OIT 时自启动计时器）。"""
        try:
            enabled = bool(int(self.settings.value("FLOATING_TIMER_AUTOSTART") or 0))
        except (TypeError, ValueError):
            enabled = bool(self.settings.value("FLOATING_TIMER_AUTOSTART"))
        if enabled:
            self.open_tool("timer")

    def apply_theme(self):
        for win in list(self._windows.values()):
            fn = getattr(win, "apply_theme", None)
            if callable(fn):
                try:
                    fn()
                except Exception:
                    pass

    def reload_hotkey(self):
        self._watcher.set_hotkey(str(self.settings.value("FLOATING_HOTKEY") or config.FLOATING_HOTKEY))

    def set_hotkey_paused(self, paused: bool):
        self._watcher.set_paused(paused)

    def open_picker(self):
        if self._picker is not None and not self._picker._closed:
            bring_to_front(self._picker.win)
            return
        self._picker = FloatingToolPicker(
            self.root,
            self.tools,
            on_select=lambda tool: self.open_tool(tool.id),
            on_closed=self._on_picker_closed,
        )

    def _on_picker_closed(self):
        self._picker = None

    def open_tool(self, tool_id: str):
        existing = self._windows.get(tool_id)
        if existing is not None and not existing._closed:
            existing.bring_to_front()
            return existing
        tool = next((t for t in self.tools if t.id == tool_id), None)
        if tool is None:
            return None
        if tool.id == "timer" and tool.kind == "builtin":
            from floating_timer import FloatingTimerWindow
            win = FloatingTimerWindow(
                self.root,
                settings=self.settings,
                data_dir=self._data_dir,
                on_closed=self._on_tool_closed,
                on_open_sound_settings=self._on_open_sound_settings,
            )
            self._windows[tool.id] = win
            return win
        if tool.kind != "web" or not tool.url:
            return None
        w = int(self.settings.value("FLOATING_WIDTH") or config.FLOATING_WIDTH)
        h = int(self.settings.value("FLOATING_HEIGHT") or config.FLOATING_HEIGHT)
        win = FloatingWebWindow(self.root, tool, w, h, on_closed=self._on_tool_closed)
        self._windows[tool.id] = win
        return win

    def _on_tool_closed(self, tool_id: str):
        self._windows.pop(tool_id, None)

    def open_size_calibrator(self, on_saved: Callable[[int, int], None] | None = None):
        if self._size_dialog is not None and not self._size_dialog._closed:
            bring_to_front(self._size_dialog.win)
            return
        w = int(self.settings.value("FLOATING_WIDTH") or config.FLOATING_WIDTH)
        h = int(self.settings.value("FLOATING_HEIGHT") or config.FLOATING_HEIGHT)

        def save_size(new_w: int, new_h: int):
            self.settings.stage("FLOATING_WIDTH", int(new_w))
            self.settings.stage("FLOATING_HEIGHT", int(new_h))
            if callable(on_saved):
                on_saved(new_w, new_h)

        self._size_dialog = FloatingSizeDialog(
            self.root, w, h, on_save=save_size,
            on_closed=lambda: setattr(self, "_size_dialog", None),
        )

    def stop(self):
        self._watcher.stop()
        if self._picker is not None:
            self._picker.close()
        if self._size_dialog is not None:
            self._size_dialog.close()
        for win in list(self._windows.values()):
            win.close()
        self._windows.clear()
