# -*- coding: utf-8 -*-
"""悬浮计时器小工具：极简卡片 / 精简胶囊双形态，支持正/倒计时、自由缩放、右键设置与结束音效。"""

from __future__ import annotations

import ctypes
import json
import math
import os
import re
import sys
import time
import tkinter as tk
from dataclasses import dataclass
from tkinter import font as tkfont
from typing import Callable

import config
from config import COLORS
from i18n import tr

IS_WINDOWS = sys.platform == "win32"

SCALE_MIN, SCALE_MAX = 0.65, 2.2
SCALE_PRESETS = (0.65, 0.8, 1.0, 1.25, 1.5, 1.75, 2.0)
OPACITY_PRESETS = (1.0, 0.92, 0.82, 0.70, 0.58)
COUNTDOWN_PRESETS: tuple[tuple[str, int], ...] = (
    ("1 分钟", 60),
    ("3 分钟", 3 * 60),
    ("5 分钟", 5 * 60),
    ("10 分钟", 10 * 60),
    ("15 分钟", 15 * 60),
    ("25 分钟（番茄）", 25 * 60),
    ("30 分钟", 30 * 60),
    ("45 分钟", 45 * 60),
    ("60 分钟", 60 * 60),
)
COUNTDOWN_CHIPS: tuple[tuple[str, int], ...] = (
    ("1m", 60),
    ("5m", 300),
    ("10m", 600),
    ("15m", 900),
    ("25m", 1500),
    ("45m", 2700),
    ("60m", 3600),
)
MAX_COUNTDOWN_SEC = 99 * 3600 + 59 * 60 + 59

DEFAULT_PREFS: dict = {
    "mode": "countdown",          # "countdown" | "stopwatch"
    "countdown_sec": 25 * 60,
    "scale": 1.0,
    "opacity": 0.96,
    "topmost": True,
    "compact": False,
    "auto_hide_controls": False,
    "locked": False,
    "show_ms": False,
    "show_progress": True,
    "overtime": False,
    "flash_on_end": True,
    "sound_repeat": False,
    "label": "",
    "x": None,
    "y": None,
}

_FONT_CACHE: dict[str, str] = {}


# ────────────────────────── 纯逻辑：时间解析、格式化与状态机 ──────────────────────────

def clamp_scale(scale: float) -> float:
    try:
        val = float(scale)
    except (TypeError, ValueError):
        val = 1.0
    if not math.isfinite(val):
        val = 1.0
    return round(max(SCALE_MIN, min(SCALE_MAX, val)), 2)


def clamp_opacity(opacity: float) -> float:
    try:
        val = float(opacity)
    except (TypeError, ValueError):
        val = 0.96
    if not math.isfinite(val):
        val = 0.96
    return round(max(0.45, min(1.0, val)), 2)


def clamp_countdown(seconds: int | float) -> int:
    try:
        val = int(round(float(seconds)))
    except (TypeError, ValueError):
        val = 25 * 60
    return max(1, min(MAX_COUNTDOWN_SEC, val))


def parse_duration_text(text: str) -> int | None:
    """解析时长字符串：支持纯数字(分钟)、1h30m/90s/15m、MM:SS、HH:MM:SS。"""
    raw = str(text or "").strip().lower().replace("：", ":")
    if not raw:
        return None

    # HH:MM:SS 或 MM:SS
    if ":" in raw:
        parts = [p.strip() for p in raw.split(":")]
        if len(parts) not in (2, 3) or not all(p.isdigit() for p in parts):
            return None
        nums = [int(p) for p in parts]
        if len(nums) == 2:
            m, s = nums
            if s >= 60 and m > 0:
                return None
            total = m * 60 + s
        else:
            h, m, s = nums
            if m >= 60 or s >= 60:
                return None
            total = h * 3600 + m * 60 + s
        return total if 1 <= total <= MAX_COUNTDOWN_SEC else None

    # 带单位：1h 30m 20s / 1.5h / 90s / 25m
    unit_matches = list(re.finditer(r"(\d+(?:\.\d+)?)\s*(h|hr|hrs|hour|hours|时|小时|m|min|mins|分|分钟|s|sec|secs|秒)", raw))
    if unit_matches and "".join(m.group(0) for m in unit_matches).replace(" ", "") == raw.replace(" ", ""):
        total_f = 0.0
        for m in unit_matches:
            num = float(m.group(1))
            unit = m.group(2)
            if unit in ("h", "hr", "hrs", "hour", "hours", "时", "小时"):
                total_f += num * 3600.0
            elif unit in ("m", "min", "mins", "分", "分钟"):
                total_f += num * 60.0
            else:
                total_f += num
        total = int(round(total_f))
        return total if 1 <= total <= MAX_COUNTDOWN_SEC else None

    # 纯数字（视为分钟，支持小数如 0.5 -> 30 秒）
    try:
        mins = float(raw)
    except ValueError:
        return None
    if not math.isfinite(mins) or mins <= 0:
        return None
    total = int(round(mins * 60.0))
    return total if 1 <= total <= MAX_COUNTDOWN_SEC else None


def format_duration_brief(seconds: int) -> str:
    """简短描述设定时长（如 25 分钟 / 01:30 / 1 小时 15 分）。"""
    sec = max(1, int(seconds))
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    if h and m and not s:
        return f"{h} 小时 {m} 分"
    if h and not m and not s:
        return f"{h} 小时"
    if not h and m and not s:
        return f"{m} 分钟"
    if h:
        return f"{h:02d}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


def format_time_text(seconds: float, show_ms: bool = False, prefix: str = "") -> str:
    """等宽友好的时间文本：MM:SS 或 HH:MM:SS，可选十分之一秒。"""
    val = max(0.0, float(seconds))
    if show_ms:
        tenths_total = int(math.floor(val * 10.0 + 1e-6))
        sec_total, tenths = divmod(tenths_total, 10)
    else:
        sec_total = int(math.ceil(val - 1e-6)) if prefix == "" and val > 0 and val != int(val) else int(math.floor(val + 1e-6))
        tenths = 0
    h, rem = divmod(sec_total, 3600)
    m, s = divmod(rem, 60)
    core = f"{h:02d}:{m:02d}:{s:02d}" if h > 0 else f"{m:02d}:{s:02d}"
    if show_ms:
        core = f"{core}.{tenths}"
    return f"{prefix}{core}"


@dataclass
class TimerSnapshot:
    mode: str
    running: bool
    paused: bool
    finished: bool
    overtime_active: bool
    just_finished: bool
    display_s: float
    elapsed_s: float
    progress: float       # 0.0 ~ 1.0
    prefix: str           # "" 或 "+"


class FloatingTimerEngine:
    """纯时间状态机（使用单调时钟，便于确定性自检）。"""

    def __init__(
        self,
        mode: str = "countdown",
        countdown_sec: int = 25 * 60,
        overtime: bool = False,
        clock: Callable[[], float] = time.monotonic,
    ):
        self._clock = clock
        self.mode = mode if mode in ("countdown", "stopwatch") else "countdown"
        self.countdown_sec = clamp_countdown(countdown_sec)
        self.overtime = bool(overtime)

        self.running = False
        self.finished = False
        self._accum_s = 0.0
        self._started_at: float | None = None
        self._finish_notified = False

    def _raw_elapsed(self) -> float:
        if self.running and self._started_at is not None:
            return max(0.0, self._accum_s + (self._clock() - self._started_at))
        return max(0.0, self._accum_s)

    def start(self):
        if self.running:
            return
        if self.mode == "countdown" and self.finished and not self.overtime:
            self.reset()
        self._started_at = self._clock()
        self.running = True

    def pause(self):
        if not self.running:
            return
        self._accum_s = self._raw_elapsed()
        self._started_at = None
        self.running = False

    def toggle(self):
        if self.running:
            self.pause()
        else:
            self.start()

    def reset(self):
        self.running = False
        self.finished = False
        self._accum_s = 0.0
        self._started_at = None
        self._finish_notified = False

    def set_mode(self, mode: str):
        new_mode = mode if mode in ("countdown", "stopwatch") else "countdown"
        if new_mode == self.mode:
            return
        self.mode = new_mode
        self.reset()

    def set_countdown(self, seconds: int | float, *, auto_switch: bool = False):
        self.countdown_sec = clamp_countdown(seconds)
        if auto_switch:
            self.mode = "countdown"
        self.reset()

    def set_overtime(self, enabled: bool):
        enabled = bool(enabled)
        if self.overtime == enabled:
            return
        self.overtime = enabled
        if not enabled and self.mode == "countdown" and self.finished and self.running:
            self._accum_s = float(self.countdown_sec)
            self._started_at = None
            self.running = False

    def adjust_countdown(self, delta_seconds: int):
        """在倒计时未开始或已暂停时增减时长。"""
        if self.mode != "countdown":
            return
        if not self.running and self._accum_s <= 0.0 and not self.finished:
            self.countdown_sec = clamp_countdown(self.countdown_sec + delta_seconds)
        elif not self.running:
            # 暂停态下调整当前剩余时间
            elapsed = self._accum_s
            new_rem = max(1, min(MAX_COUNTDOWN_SEC, int(round(self.countdown_sec - elapsed)) + delta_seconds))
            self.countdown_sec = clamp_countdown(new_rem)
            self._accum_s = 0.0
            self.finished = False
            self._finish_notified = False

    def sample(self) -> TimerSnapshot:
        elapsed = self._raw_elapsed()
        just_finished = False
        overtime_active = False
        prefix = ""

        if self.mode == "countdown":
            remaining = float(self.countdown_sec) - elapsed
            if remaining <= 0.0:
                if not self.finished:
                    self.finished = True
                if not self._finish_notified:
                    self._finish_notified = True
                    just_finished = True
                if self.overtime:
                    overtime_active = True
                    display_s = abs(remaining)
                    progress = 0.0
                    prefix = "+"
                else:
                    if self.running:
                        self._accum_s = float(self.countdown_sec)
                        self._started_at = None
                        self.running = False
                    elapsed = float(self.countdown_sec)
                    display_s = 0.0
                    progress = 0.0
            else:
                display_s = remaining
                progress = max(0.0, min(1.0, remaining / float(self.countdown_sec)))
        else:
            display_s = elapsed
            progress = (elapsed % 60.0) / 60.0

        paused = (not self.running) and (not self.finished) and (self._accum_s > 0.0)
        return TimerSnapshot(
            mode=self.mode,
            running=self.running,
            paused=paused,
            finished=self.finished,
            overtime_active=overtime_active,
            just_finished=just_finished,
            display_s=display_s,
            elapsed_s=elapsed,
            progress=progress,
            prefix=prefix,
        )


# ────────────────────────── 偏好持久化 ──────────────────────────

def load_timer_prefs(path: str | None) -> dict:
    prefs = dict(DEFAULT_PREFS)
    if not path or not os.path.isfile(path):
        return prefs
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        if not isinstance(raw, dict):
            return prefs
        if raw.get("mode") in ("countdown", "stopwatch"):
            prefs["mode"] = raw["mode"]
        if "countdown_sec" in raw:
            prefs["countdown_sec"] = clamp_countdown(raw["countdown_sec"])
        if "scale" in raw:
            prefs["scale"] = clamp_scale(raw["scale"])
        if "opacity" in raw:
            prefs["opacity"] = clamp_opacity(raw["opacity"])
        for bkey in ("topmost", "compact", "auto_hide_controls", "locked",
                     "show_ms", "show_progress", "overtime", "flash_on_end", "sound_repeat"):
            if bkey in raw:
                prefs[bkey] = bool(raw[bkey])
        if isinstance(raw.get("label"), str):
            prefs["label"] = raw["label"].strip()[:24]
        for ckey in ("x", "y"):
            val = raw.get(ckey)
            if isinstance(val, (int, float)) and math.isfinite(val):
                prefs[ckey] = int(val)
    except Exception:
        pass
    return prefs


def save_timer_prefs(path: str | None, prefs: dict) -> bool:
    if not path:
        return False
    try:
        parent = os.path.dirname(os.path.abspath(path))
        if parent:
            os.makedirs(parent, exist_ok=True)
        tmp = f"{path}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(prefs, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
        return True
    except Exception:
        return False


# ────────────────────────── 色彩与 Win32 外观工具 ──────────────────────────

def _hex_to_rgb(color: str, fallback: tuple[int, int, int] = (128, 128, 128)) -> tuple[int, int, int]:
    s = str(color or "").strip().lstrip("#")
    if len(s) == 3:
        s = "".join(ch * 2 for ch in s)
    if len(s) != 6:
        return fallback
    try:
        return int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)
    except ValueError:
        return fallback


def _rgb_to_hex(rgb: tuple[int, int, int]) -> str:
    r, g, b = (max(0, min(255, int(round(c)))) for c in rgb)
    return f"#{r:02x}{g:02x}{b:02x}"


def _mix_hex(c1: str, c2: str, t: float) -> str:
    t = max(0.0, min(1.0, float(t)))
    r1, g1, b1 = _hex_to_rgb(c1)
    r2, g2, b2 = _hex_to_rgb(c2)
    return _rgb_to_hex((r1 + (r2 - r1) * t, g1 + (g2 - g1) * t, b1 + (b2 - b1) * t))


def _is_dark(color: str) -> bool:
    r, g, b = _hex_to_rgb(color, (255, 255, 255))
    return (0.299 * r + 0.587 * g + 0.114 * b) < 128


def _display_font_family(root: tk.Misc) -> str:
    if getattr(config, "THEME_PIXEL", False):
        return config.FONT_MONO
    cached = _FONT_CACHE.get("mono")
    if cached:
        return cached
    try:
        avail = {f.lower(): f for f in tkfont.families(root)}
        for candidate in ("Cascadia Mono", "JetBrains Mono", "Consolas", "SF Mono", "DejaVu Sans Mono", "Courier New"):
            if candidate.lower() in avail:
                _FONT_CACHE["mono"] = avail[candidate.lower()]
                return _FONT_CACHE["mono"]
    except Exception:
        pass
    _FONT_CACHE["mono"] = config.FONT_MONO
    return _FONT_CACHE["mono"]


def _ui_font_family() -> str:
    return config.FONT_FAMILY


def _apply_dwm_round_and_border(win: tk.Toplevel, border_hex: str | None = None):
    """在 Windows 11 上启用原生圆角与柔和阴影；其他系统静默回退。"""
    if not IS_WINDOWS:
        return
    try:
        win.update_idletasks()
        hwnd = int(win.winfo_id())
        user32 = ctypes.windll.user32
        root_hwnd = user32.GetAncestor(hwnd, 2) or user32.GetParent(hwnd) or hwnd
        dwmapi = ctypes.windll.dwmapi
        # DWMWA_WINDOW_CORNER_PREFERENCE = 33, DWMWCP_ROUND = 2
        pref = ctypes.c_int(2)
        dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(root_hwnd), 33, ctypes.byref(pref), ctypes.sizeof(pref))
        if border_hex:
            r, g, b = _hex_to_rgb(border_hex)
            colorref = ctypes.c_uint32(r | (g << 8) | (b << 16))
            # DWMWA_BORDER_COLOR = 34
            dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(root_hwnd), 34, ctypes.byref(colorref), ctypes.sizeof(colorref))
    except Exception:
        pass


def _virtual_screen_bounds(win: tk.Misc) -> tuple[int, int, int, int]:
    if IS_WINDOWS:
        try:
            u32 = ctypes.windll.user32
            left = int(u32.GetSystemMetrics(76))   # SM_XVIRTUALSCREEN
            top = int(u32.GetSystemMetrics(77))    # SM_YVIRTUALSCREEN
            width = int(u32.GetSystemMetrics(78))  # SM_CXVIRTUALSCREEN
            height = int(u32.GetSystemMetrics(79)) # SM_CYVIRTUALSCREEN
            if width > 0 and height > 0:
                return left, top, left + width, top + height
        except Exception:
            pass
    return 0, 0, int(win.winfo_screenwidth()), int(win.winfo_screenheight())


def _active_work_area(win: tk.Misc) -> tuple[int, int, int, int]:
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
            pt = wintypes.POINT()
            if u32.GetCursorPos(ctypes.byref(pt)):
                hmon = u32.MonitorFromPoint(pt, 2)
                if hmon:
                    info = _MONITORINFO()
                    info.cbSize = ctypes.sizeof(_MONITORINFO)
                    if u32.GetMonitorInfoW(hmon, ctypes.byref(info)):
                        rc = info.rcWork
                        if rc.right > rc.left and rc.bottom > rc.top:
                            return int(rc.left), int(rc.top), int(rc.right), int(rc.bottom)
        except Exception:
            pass
    return 0, 0, int(win.winfo_screenwidth()), int(win.winfo_screenheight())


def _clamp_position(win: tk.Misc, x: int, y: int, w: int, h: int) -> tuple[int, int]:
    vl, vt, vr, vb = _virtual_screen_bounds(win)
    nx = max(vl, min(vr - max(40, w), int(x)))
    ny = max(vt, min(vb - max(32, h), int(y)))
    return nx, ny


# ────────────────────────── 精简弹窗：设定时长 & 备注 ──────────────────────────

class _MiniPopup:
    """轻量级主题化输入浮窗（用于设定倒计时时长或编辑备注）。"""

    def __init__(self, parent: tk.Misc, title: str, width: int = 290):
        self._closed = False
        bg = COLORS["bg_card"]
        border = COLORS["border"]
        self.win = tk.Toplevel(parent)
        self.win.withdraw()
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.configure(bg=border)

        self.body = tk.Frame(self.win, bg=bg, padx=14, pady=12)
        self.body.pack(fill="both", expand=True, padx=1, pady=1)

        hdr = tk.Frame(self.body, bg=bg)
        hdr.pack(fill="x", pady=(0, 8))
        tk.Label(
            hdr, text=title, bg=bg, fg=COLORS["text"],
            font=config.font("body", bold=True),
        ).pack(side="left")
        close_btn = tk.Label(
            hdr, text="×", bg=bg, fg=COLORS["text_dim"],
            font=config.font("body", bold=True), cursor="hand2", padx=4,
        )
        close_btn.pack(side="right")
        close_btn.bind("<Button-1>", lambda _e: self.close())
        close_btn.bind("<Enter>", lambda _e: close_btn.configure(fg=COLORS["text"]))
        close_btn.bind("<Leave>", lambda _e: close_btn.configure(fg=COLORS["text_dim"]))

        self._width = width
        self.win.bind("<Escape>", lambda _e: self.close())
        self.win.protocol("WM_DELETE_WINDOW", self.close)

    def show_near(self, anchor: tk.Misc):
        self.win.update_idletasks()
        w = max(self._width, self.win.winfo_reqwidth())
        h = self.win.winfo_reqheight()
        try:
            ax = anchor.winfo_rootx() + anchor.winfo_width() // 2
            ay = anchor.winfo_rooty() + anchor.winfo_height() + 8
        except tk.TclError:
            ax, ay = 400, 300
        vl, vt, vr, vb = _virtual_screen_bounds(self.win)
        x = max(vl + 8, min(vr - w - 8, ax - w // 2))
        y = ay
        if y + h > vb - 8:
            try:
                y = max(vt + 8, anchor.winfo_rooty() - h - 8)
            except tk.TclError:
                y = max(vt + 8, vb - h - 8)
        self.win.geometry(f"{w}x{h}{x:+d}{y:+d}")
        self.win.deiconify()
        _apply_dwm_round_and_border(self.win, COLORS["border"])
        try:
            self.win.lift()
            self.win.focus_force()
        except tk.TclError:
            pass

    def close(self):
        if self._closed:
            return
        self._closed = True
        try:
            self.win.destroy()
        except tk.TclError:
            pass


# ────────────────────────── 主窗口：悬浮计时器 ──────────────────────────

class FloatingTimerWindow:
    """无边框桌面悬浮计时器：标准卡片 / 精简胶囊、缩放、透明、置顶、锁定与右键菜单。"""

    def __init__(
        self,
        root: tk.Tk,
        settings=None,
        data_dir: Callable[[], str] | str | None = None,
        state_path: str | None = None,
        on_closed: Callable[[str], None] | None = None,
        on_open_sound_settings: Callable[[], None] | None = None,
        on_play_sound: Callable[[], None] | None = None,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.root = root
        self.settings = settings
        self._data_dir_arg = data_dir
        self._state_path = state_path if state_path is not None else self._default_state_path()
        self._on_closed = on_closed
        self._on_open_sound_settings = on_open_sound_settings
        self._on_play_sound = on_play_sound

        self.prefs = load_timer_prefs(self._state_path)
        self.engine = FloatingTimerEngine(
            mode=self.prefs["mode"],
            countdown_sec=self.prefs["countdown_sec"],
            overtime=self.prefs["overtime"],
            clock=clock,
        )

        self._closed = False
        self._hovered = False
        self._drag_origin: tuple[int, int, int, int] | None = None
        self._dragged = False
        self._flash_phase = 0
        self._flash_job = None
        self._tick_job = None
        self._repeat_job = None
        self._repeat_left = 0
        self._popup: _MiniPopup | None = None
        self._menu: tk.Menu | None = None
        self._palette: dict[str, str] = {}
        self._win_w = 252
        self._win_h = 124
        self._last_border_color = ""
        self._last_time_text = ""

        self.win = tk.Toplevel(root)
        self.win.withdraw()
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", bool(self.prefs["topmost"]))
        self.win.attributes("-alpha", float(self.prefs["opacity"]))
        self.win.protocol("WM_DELETE_WINDOW", self.close)

        # 底层容器（带 1px 精致外框）
        self._outer = tk.Frame(self.win, bd=0, highlightthickness=1)
        self._outer.pack(fill="both", expand=True)

        self._card = tk.Frame(self._outer, bd=0)
        self._card.pack(fill="both", expand=True)

        self._build_contents()
        self._apply_palette()
        self._apply_layout(preserve_anchor=False)
        self._restore_initial_position()
        self._render_tick()

        self.win.deiconify()
        _apply_dwm_round_and_border(self.win, self._palette["border"])
        try:
            self.win.lift()
        except tk.TclError:
            pass

        self._bind_global_events()
        self._schedule_tick()

    def _default_state_path(self) -> str:
        d = self._resolve_data_dir()
        return os.path.join(d, "floating_timer.json") if d else ""

    def _resolve_data_dir(self) -> str:
        arg = self._data_dir_arg
        if callable(arg):
            try:
                val = arg()
                if val:
                    return str(val)
            except Exception:
                pass
        elif isinstance(arg, str) and arg:
            return arg
        try:
            return config.app_data_dir()
        except Exception:
            return ""

    # ── 主题色板计算 ──

    def _compute_palette(self) -> dict[str, str]:
        bg = COLORS.get("bg_card", COLORS.get("bg", "#ffffff"))
        base_bg = COLORS.get("bg", bg)
        border = COLORS.get("border", "#e2e8f0")
        text = COLORS.get("text", "#1e293b")
        text_strong = COLORS.get("text_strong", text)
        text_dim = COLORS.get("text_dim", "#64748b")
        accent = COLORS.get("accent", "#2563eb")
        accent_fill = COLORS.get("accent_fill", accent)
        on_accent = COLORS.get("on_accent_fill", COLORS.get("on_accent", "#ffffff"))
        warn = COLORS.get("warn", "#d97706")
        danger = COLORS.get("danger", "#dc2626")
        success = COLORS.get("success", "#16a34a")
        dark = _is_dark(bg)

        surface = bg if dark else _mix_hex(bg, base_bg, 0.35)
        btn_bg = _mix_hex(surface, text, 0.06 if not dark else 0.09)
        btn_hover = _mix_hex(surface, text, 0.13 if not dark else 0.17)
        primary_bg = _mix_hex(surface, accent, 0.14 if not dark else 0.24)
        primary_hover = _mix_hex(surface, accent, 0.22 if not dark else 0.34)
        track = _mix_hex(surface, border, 0.72) if not dark else _mix_hex(surface, text, 0.12)
        border_run = _mix_hex(border, accent, 0.45)
        border_warn = _mix_hex(border, warn, 0.55)
        border_danger = _mix_hex(border, danger, 0.75)

        return {
            "surface": surface,
            "border": border,
            "border_run": border_run,
            "border_warn": border_warn,
            "border_danger": border_danger,
            "text": text,
            "text_strong": text_strong,
            "text_dim": text_dim,
            "accent": accent,
            "accent_fill": accent_fill,
            "on_accent": on_accent,
            "warn": warn,
            "danger": danger,
            "success": success,
            "track": track,
            "btn_bg": btn_bg,
            "btn_hover": btn_hover,
            "primary_bg": primary_bg,
            "primary_hover": primary_hover,
            "primary_fg": accent if not dark else _mix_hex(accent, "#ffffff", 0.35),
        }

    # ── UI 构建与布局 ──

    def _build_contents(self):
        # 顶栏（仅标准模式显示）
        self._header = tk.Frame(self._card, bd=0)
        self._dot_cv = tk.Canvas(self._header, width=10, height=10, bd=0, highlightthickness=0)
        self._dot_id = self._dot_cv.create_oval(2, 2, 8, 8, outline="")
        self._mode_lbl = tk.Label(self._header, text="", bd=0, cursor="fleur")
        self._note_lbl = tk.Label(self._header, text="", bd=0, cursor="fleur")

        self._hdr_right = tk.Frame(self._header, bd=0)
        self._lock_lbl = tk.Label(self._hdr_right, text="", bd=0, padx=3, cursor="hand2")
        self._compact_btn = tk.Label(self._hdr_right, text="▫", bd=0, padx=4, cursor="hand2")
        self._close_btn = tk.Label(self._hdr_right, text="×", bd=0, padx=4, cursor="hand2")

        self._dot_cv.pack(side="left", padx=(0, 5))
        self._mode_lbl.pack(side="left")
        self._note_lbl.pack(side="left", padx=(5, 0))
        self._hdr_right.pack(side="right")
        self._lock_lbl.pack(side="left")
        self._compact_btn.pack(side="left")
        self._close_btn.pack(side="left")

        # 主时间区（标准 & 精简共用，切换布局时重新 pack）
        self._main = tk.Frame(self._card, bd=0)
        self._c_dot_cv = tk.Canvas(self._main, width=10, height=10, bd=0, highlightthickness=0)
        self._c_dot_id = self._c_dot_cv.create_oval(2, 2, 8, 8, outline="")
        self._time_lbl = tk.Label(self._main, text="25:00", bd=0, cursor="hand2")
        self._c_actions = tk.Frame(self._main, bd=0)
        self._c_toggle_btn = tk.Label(self._c_actions, text="▶", bd=0, padx=4, cursor="hand2")
        self._c_expand_btn = tk.Label(self._c_actions, text="□", bd=0, padx=4, cursor="hand2")
        self._c_close_btn = tk.Label(self._c_actions, text="×", bd=0, padx=4, cursor="hand2")
        self._c_toggle_btn.pack(side="left")
        self._c_expand_btn.pack(side="left")
        self._c_close_btn.pack(side="left")

        # 进度细条（Canvas 绘制圆润细线）
        self._prog_cv = tk.Canvas(self._card, height=3, bd=0, highlightthickness=0)
        self._prog_track_id = self._prog_cv.create_rectangle(0, 0, 1, 3, width=0)
        self._prog_fill_id = self._prog_cv.create_rectangle(0, 0, 1, 3, width=0)

        # 底部控制栏（仅标准模式显示）
        self._dock = tk.Frame(self._card, bd=0)
        self._btn_toggle = tk.Label(self._dock, text="", bd=0, cursor="hand2", anchor="center")
        self._btn_reset = tk.Label(self._dock, text="", bd=0, cursor="hand2", anchor="center")
        self._btn_mode = tk.Label(self._dock, text="", bd=0, cursor="hand2", anchor="center")
        self._btn_menu = tk.Label(self._dock, text="···", bd=0, cursor="hand2", anchor="center")

        self._btn_toggle.pack(side="left", fill="x", expand=True)
        self._btn_reset.pack(side="left")
        self._btn_mode.pack(side="left")
        self._btn_menu.pack(side="left")

        # ── 按钮交互绑定 ──
        self._bind_hover_button(self._compact_btn, self._toggle_compact, kind="ghost")
        self._bind_hover_button(self._close_btn, self.close, kind="danger_ghost")
        self._bind_hover_button(self._lock_lbl, lambda: self._set_pref("locked", False), kind="ghost")
        self._bind_hover_button(self._c_toggle_btn, self.toggle_start_pause, kind="ghost")
        self._bind_hover_button(self._c_expand_btn, self._toggle_compact, kind="ghost")
        self._bind_hover_button(self._c_close_btn, self.close, kind="danger_ghost")

        self._bind_hover_button(self._btn_toggle, self.toggle_start_pause, kind="primary")
        self._bind_hover_button(self._btn_reset, self.reset_timer, kind="pill")
        self._bind_hover_button(self._btn_mode, self._quick_switch_mode, kind="pill")
        self._bind_hover_button(self._btn_menu, self._open_context_menu_from_btn, kind="pill")

        # 可拖拽区域
        for w in (self._card, self._header, self._dot_cv, self._mode_lbl, self._note_lbl,
                  self._main, self._c_dot_cv, self._prog_cv, self._dock):
            w.bind("<ButtonPress-1>", self._on_drag_start)
            w.bind("<B1-Motion>", self._on_drag_motion)
            w.bind("<ButtonRelease-1>", self._on_drag_end)

        # 时间标签：单击仅记录拖动起点；松开且未拖动时若双击则启停
        self._time_lbl.bind("<ButtonPress-1>", self._on_drag_start)
        self._time_lbl.bind("<B1-Motion>", self._on_drag_motion)
        self._time_lbl.bind("<ButtonRelease-1>", self._on_drag_end)
        self._time_lbl.bind("<Double-Button-1>", self._on_time_double_click)

        # 滚轮调整时长 / Ctrl+滚轮缩放
        for w in (self.win, self._card, self._time_lbl, self._main, self._header):
            w.bind("<MouseWheel>", self._on_wheel)

    def _bind_hover_button(self, widget: tk.Label, command: Callable[[], None], kind: str = "pill"):
        def on_enter(_e=None):
            p = self._palette
            if not p:
                return
            if kind == "primary":
                widget.configure(bg=p["primary_hover"], fg=p["primary_fg"])
            elif kind == "pill":
                widget.configure(bg=p["btn_hover"], fg=p["text_strong"])
            elif kind == "danger_ghost":
                widget.configure(fg=p["danger"])
            else:
                widget.configure(fg=p["text_strong"])

        def on_leave(_e=None):
            self._paint_button_rest(widget, kind)

        def on_click(_e=None):
            self._stop_flash_and_repeat()
            command()
            return "break"

        widget.bind("<Enter>", on_enter)
        widget.bind("<Leave>", on_leave)
        widget.bind("<Button-1>", on_click)

    def _paint_button_rest(self, widget: tk.Label, kind: str):
        p = self._palette
        if not p:
            return
        if kind == "primary":
            widget.configure(bg=p["primary_bg"], fg=p["primary_fg"])
        elif kind == "pill":
            widget.configure(bg=p["btn_bg"], fg=p["text_dim"])
        else:
            widget.configure(bg=p["surface"], fg=p["text_dim"])

    def _apply_palette(self):
        p = self._compute_palette()
        self._palette = p
        s = p["surface"]

        self._outer.configure(bg=s, highlightbackground=p["border"], highlightcolor=p["border"])
        self._card.configure(bg=s)
        for fr in (self._header, self._hdr_right, self._main, self._c_actions, self._dock):
            fr.configure(bg=s)
        for cv in (self._dot_cv, self._c_dot_cv, self._prog_cv):
            cv.configure(bg=s)
        self._prog_cv.itemconfigure(self._prog_track_id, fill=p["track"])
        self._mode_lbl.configure(bg=s, fg=p["text_dim"])
        self._note_lbl.configure(bg=s, fg=p["text_dim"])
        self._lock_lbl.configure(bg=s, fg=p["warn"])
        self._time_lbl.configure(bg=s, fg=p["text_strong"])

        self._paint_button_rest(self._compact_btn, "ghost")
        self._paint_button_rest(self._close_btn, "danger_ghost")
        self._paint_button_rest(self._c_toggle_btn, "ghost")
        self._paint_button_rest(self._c_expand_btn, "ghost")
        self._paint_button_rest(self._c_close_btn, "danger_ghost")
        self._paint_button_rest(self._btn_toggle, "primary")
        self._paint_button_rest(self._btn_reset, "pill")
        self._paint_button_rest(self._btn_mode, "pill")
        self._paint_button_rest(self._btn_menu, "pill")
        self._last_border_color = p["border"]

    def apply_theme(self):
        """主题变化后立即刷新悬浮计时器配色与字体。"""
        if self._closed:
            return
        try:
            self._apply_palette()
            self._apply_layout(preserve_anchor=True)
            self._render_tick(force=True)
            _apply_dwm_round_and_border(self.win, self._last_border_color)
        except tk.TclError:
            pass

    def _scaled(self, px: float) -> int:
        return max(1, int(round(px * float(self.prefs["scale"]))))

    def _apply_layout(self, preserve_anchor: bool = True):
        sc = float(self.prefs["scale"])
        compact = bool(self.prefs["compact"])
        show_prog = bool(self.prefs["show_progress"])
        hide_dock = bool(self.prefs["auto_hide_controls"]) and not self._hovered and not compact
        show_ms = bool(self.prefs["show_ms"])

        old_cx = old_cy = None
        if preserve_anchor:
            try:
                old_cx = self.win.winfo_x() + self._win_w // 2
                old_cy = self.win.winfo_y() + self._win_h // 2
            except tk.TclError:
                pass

        mono_fam = _display_font_family(self.win)
        ui_fam = _ui_font_family()
        has_hours = (self.engine.countdown_sec >= 3600) or (self.engine._raw_elapsed() >= 3600)

        # 清空旧 pack，按当前形态重排
        for w in (self._header, self._main, self._prog_cv, self._dock,
                  self._c_dot_cv, self._time_lbl, self._c_actions):
            w.pack_forget()

        if compact:
            pad_x = self._scaled(12)
            pad_y = self._scaled(7)
            time_pt = max(12, int(round((15 if has_hours else (16 if show_ms else 19)) * sc)))
            tiny_pt = max(8, int(round(10 * sc)))

            self._card.configure(padx=pad_x, pady=pad_y)
            self._main.pack(fill="both", expand=True)
            dot_sz = max(8, self._scaled(10))
            self._c_dot_cv.configure(width=dot_sz, height=dot_sz)
            self._c_dot_cv.coords(self._c_dot_id, 1, 1, dot_sz - 2, dot_sz - 2)
            self._c_dot_cv.pack(side="left", padx=(0, self._scaled(6)))

            self._time_lbl.configure(font=(mono_fam, time_pt, "bold"), anchor="w")
            self._time_lbl.pack(side="left", fill="x", expand=True)

            for btn in (self._c_toggle_btn, self._c_expand_btn, self._c_close_btn):
                btn.configure(font=(ui_fam, tiny_pt), padx=self._scaled(3))
            if self._hovered:
                self._c_actions.pack(side="right", padx=(self._scaled(4), 0))

            if show_prog:
                ph = max(2, self._scaled(2.5))
                self._prog_cv.configure(height=ph)
                self._prog_cv.pack(fill="x", side="bottom", pady=(self._scaled(5), 0))

            base_w = 178 if has_hours else (182 if show_ms else 156)
            if self._hovered:
                base_w += 48
            self._win_w = max(120, self._scaled(base_w))
            self._win_h = max(36, self._scaled(48 if show_prog else 42))
        else:
            pad_x = self._scaled(14)
            pad_y = self._scaled(10)
            hdr_pt = max(8, int(round(8.5 * sc)))
            icon_pt = max(9, int(round(10.5 * sc)))
            time_pt = max(16, int(round((22 if has_hours else (24 if show_ms else 29)) * sc)))
            btn_pt = max(8, int(round(8.5 * sc)))

            self._card.configure(padx=pad_x, pady=pad_y)
            self._header.pack(fill="x")
            dot_sz = max(8, self._scaled(10))
            self._dot_cv.configure(width=dot_sz, height=dot_sz)
            self._dot_cv.coords(self._dot_id, 1, 1, dot_sz - 2, dot_sz - 2)
            self._mode_lbl.configure(font=(ui_fam, hdr_pt))
            self._note_lbl.configure(font=(ui_fam, hdr_pt))
            self._lock_lbl.configure(font=(ui_fam, hdr_pt))
            self._compact_btn.configure(font=(ui_fam, icon_pt))
            self._close_btn.configure(font=(ui_fam, icon_pt))

            self._update_header_visibility()

            self._main.pack(fill="both", expand=True, pady=(self._scaled(2), self._scaled(4)))
            self._time_lbl.configure(font=(mono_fam, time_pt, "bold"), anchor="center")
            self._time_lbl.pack(fill="both", expand=True)

            if show_prog:
                ph = max(2, self._scaled(3))
                self._prog_cv.configure(height=ph)
                self._prog_cv.pack(fill="x", pady=(0, self._scaled(8 if not hide_dock else 2)))

            if not hide_dock:
                btn_py = self._scaled(3.5)
                gap = self._scaled(6)
                self._btn_toggle.configure(font=(ui_fam, btn_pt, "bold"), padx=self._scaled(8), pady=btn_py)
                self._btn_reset.configure(font=(ui_fam, btn_pt), padx=self._scaled(9), pady=btn_py)
                self._btn_mode.configure(font=(ui_fam, btn_pt), padx=self._scaled(8), pady=btn_py)
                self._btn_menu.configure(font=(ui_fam, btn_pt, "bold"), padx=self._scaled(7), pady=btn_py)

                self._btn_reset.pack_configure(padx=(gap, 0))
                self._btn_mode.pack_configure(padx=(gap, 0))
                self._btn_menu.pack_configure(padx=(gap, 0))
                self._dock.pack(fill="x")

            base_w = 266 if (has_hours or show_ms) else 252
            base_h = 104 if hide_dock else 132
            if not show_prog:
                base_h -= 8
            self._win_w = max(180, self._scaled(base_w))
            self._win_h = max(72, self._scaled(base_h))

        if preserve_anchor and old_cx is not None and old_cy is not None:
            nx, ny = _clamp_position(self.win, old_cx - self._win_w // 2, old_cy - self._win_h // 2, self._win_w, self._win_h)
            self.win.geometry(f"{self._win_w}x{self._win_h}{nx:+d}{ny:+d}")
        else:
            self.win.geometry(f"{self._win_w}x{self._win_h}")
        self._redraw_progress(self.engine.sample())

    def _update_header_visibility(self):
        self._lock_lbl.configure(text=tr("锁定") if self.prefs["locked"] else "")
        show_icons = self._hovered or not self.prefs["auto_hide_controls"]
        if show_icons:
            self._compact_btn.configure(text="▫")
            self._close_btn.configure(text="×")
        else:
            self._compact_btn.configure(text="")
            self._close_btn.configure(text="")

    def _restore_initial_position(self):
        x = self.prefs.get("x")
        y = self.prefs.get("y")
        if x is None or y is None:
            left, top, right, bottom = _active_work_area(self.win)
            x = right - self._win_w - 36
            y = top + 56
        nx, ny = _clamp_position(self.win, int(x), int(y), self._win_w, self._win_h)
        self.win.geometry(f"{self._win_w}x{self._win_h}{nx:+d}{ny:+d}")
        self.prefs["x"], self.prefs["y"] = nx, ny

    # ── 事件绑定与交互 ──

    def _bind_global_events(self):
        self.win.bind("<Enter>", self._on_enter)
        self.win.bind("<Leave>", self._on_leave)
        self.win.bind("<Button-3>", self._on_right_click)
        self.win.bind("<space>", self._on_space)
        self.win.bind("r", self._on_key_reset)
        self.win.bind("R", self._on_key_reset)
        # 确保子控件右键也能打开设置菜单
        self._bind_context_recursive(self._card)

    def _bind_context_recursive(self, widget: tk.Misc):
        try:
            widget.bind("<Button-3>", self._on_right_click)
        except tk.TclError:
            pass
        for child in widget.winfo_children():
            self._bind_context_recursive(child)

    def _on_enter(self, _event=None):
        if self._closed or self._hovered:
            return
        self._hovered = True
        if self.prefs["compact"] or self.prefs["auto_hide_controls"]:
            self._apply_layout(preserve_anchor=True)
        else:
            self._update_header_visibility()

    def _on_leave(self, _event=None):
        if self._closed or not self._hovered:
            return
        try:
            px, py = self.win.winfo_pointerxy()
            wx, wy = self.win.winfo_rootx(), self.win.winfo_rooty()
            ww, wh = self.win.winfo_width(), self.win.winfo_height()
            if wx <= px < wx + ww and wy <= py < wy + wh:
                return
        except tk.TclError:
            return
        self._hovered = False
        if self.prefs["compact"] or self.prefs["auto_hide_controls"]:
            self._apply_layout(preserve_anchor=True)
        else:
            self._update_header_visibility()

    def _on_drag_start(self, event):
        if self.prefs["locked"]:
            return
        self._drag_origin = (event.x_root, event.y_root, self.win.winfo_x(), self.win.winfo_y())
        self._dragged = False
        self._stop_flash_and_repeat()
        try:
            self.win.focus_set()
        except tk.TclError:
            pass

    def _on_drag_motion(self, event):
        if self.prefs["locked"] or self._drag_origin is None:
            return
        sx, sy, wx, wy = self._drag_origin
        dx, dy = event.x_root - sx, event.y_root - sy
        if not self._dragged and (abs(dx) > 3 or abs(dy) > 3):
            self._dragged = True
        if self._dragged:
            nx, ny = _clamp_position(self.win, wx + dx, wy + dy, self._win_w, self._win_h)
            self.win.geometry(f"+{nx}+{ny}")

    def _on_drag_end(self, _event):
        if self._drag_origin is None:
            return
        moved = self._dragged
        self._drag_origin = None
        self._dragged = False
        if moved:
            try:
                self.prefs["x"] = int(self.win.winfo_x())
                self.prefs["y"] = int(self.win.winfo_y())
                self._persist_prefs()
            except tk.TclError:
                pass

    def _on_time_double_click(self, _event=None):
        self._stop_flash_and_repeat()
        self.toggle_start_pause()
        return "break"

    def _on_space(self, _event=None):
        if self._popup is not None and not self._popup._closed:
            return None
        self._stop_flash_and_repeat()
        self.toggle_start_pause()
        return "break"

    def _on_key_reset(self, _event=None):
        if self._popup is not None and not self._popup._closed:
            return None
        self._stop_flash_and_repeat()
        self.reset_timer()
        return "break"

    def _on_wheel(self, event):
        delta = getattr(event, "delta", 0)
        if not delta:
            return
        step = 1 if delta > 0 else -1
        state = int(getattr(event, "state", 0))
        # Ctrl + 滚轮：放缩
        if state & 0x0004:
            self._step_scale(step * 0.1)
            return "break"
        # 倒计时且未运行时：滚轮调时长（Shift 调 10 秒，普通调 1 分钟）
        if self.engine.mode == "countdown" and not self.engine.running:
            amount = 10 if (state & 0x0001) else 60
            self.engine.adjust_countdown(step * amount)
            self.prefs["countdown_sec"] = self.engine.countdown_sec
            self._persist_prefs()
            self._render_tick(force=True)
            return "break"

    # ── 计时器控制动作 ──

    def toggle_start_pause(self):
        self._stop_flash_and_repeat()
        self.engine.toggle()
        self._render_tick(force=True)

    def reset_timer(self):
        self._stop_flash_and_repeat()
        self.engine.reset()
        self._render_tick(force=True)

    def set_mode(self, mode: str):
        self._stop_flash_and_repeat()
        self.engine.set_mode(mode)
        self.prefs["mode"] = self.engine.mode
        self._persist_prefs()
        self._apply_layout(preserve_anchor=True)
        self._render_tick(force=True)

    def _quick_switch_mode(self):
        next_mode = "stopwatch" if self.engine.mode == "countdown" else "countdown"
        self.set_mode(next_mode)

    def set_countdown(self, seconds: int, *, auto_switch: bool = True):
        self._stop_flash_and_repeat()
        self.engine.set_countdown(seconds, auto_switch=auto_switch)
        self.prefs["countdown_sec"] = self.engine.countdown_sec
        self.prefs["mode"] = self.engine.mode
        self._persist_prefs()
        self._apply_layout(preserve_anchor=True)
        self._render_tick(force=True)

    def _toggle_compact(self):
        self._set_pref("compact", not bool(self.prefs["compact"]), relayout=True)

    def _step_scale(self, delta: float):
        self._set_scale(float(self.prefs["scale"]) + delta)

    def _set_scale(self, scale: float):
        val = clamp_scale(scale)
        if abs(val - float(self.prefs["scale"])) < 1e-6:
            return
        self._set_pref("scale", val, relayout=True)

    def _set_opacity(self, opacity: float):
        val = clamp_opacity(opacity)
        self.prefs["opacity"] = val
        try:
            self.win.attributes("-alpha", val)
        except tk.TclError:
            pass
        self._persist_prefs()

    def _set_pref(self, key: str, value, *, relayout: bool = False):
        self.prefs[key] = value
        if key == "topmost":
            try:
                self.win.attributes("-topmost", bool(value))
            except tk.TclError:
                pass
        elif key == "overtime":
            self.engine.set_overtime(bool(value))
        elif key == "flash_on_end" and not value:
            self._stop_flash()
        elif key == "sound_repeat" and not value:
            self._stop_repeat()
        self._persist_prefs()
        if relayout:
            self._apply_layout(preserve_anchor=True)
        else:
            self._update_header_visibility()
        self._render_tick(force=True)

    def _snap_to(self, where: str):
        left, top, right, bottom = _active_work_area(self.win)
        margin = 24
        if where == "top_left":
            x, y = left + margin, top + margin
        elif where == "top_right":
            x, y = right - self._win_w - margin, top + margin
        elif where == "bottom_left":
            x, y = left + margin, bottom - self._win_h - margin
        elif where == "bottom_right":
            x, y = right - self._win_w - margin, bottom - self._win_h - margin
        else:  # center
            x = left + (right - left - self._win_w) // 2
            y = top + (bottom - top - self._win_h) // 2
        nx, ny = _clamp_position(self.win, x, y, self._win_w, self._win_h)
        self.win.geometry(f"+{nx}+{ny}")
        self.prefs["x"], self.prefs["y"] = nx, ny
        self._persist_prefs()

    def _is_autostart_enabled(self) -> bool:
        if self.settings is not None:
            try:
                return bool(int(self.settings.value("FLOATING_TIMER_AUTOSTART") or 0))
            except (TypeError, ValueError):
                return bool(self.settings.value("FLOATING_TIMER_AUTOSTART"))
        return bool(getattr(config, "FLOATING_TIMER_AUTOSTART", 0))

    def _toggle_autostart(self):
        new_val = 0 if self._is_autostart_enabled() else 1
        if self.settings is not None:
            try:
                self.settings.stage("FLOATING_TIMER_AUTOSTART", new_val)
            except Exception:
                pass
        else:
            config.FLOATING_TIMER_AUTOSTART = new_val

    def _persist_prefs(self):
        save_timer_prefs(self._state_path, self.prefs)

    # ── 刷新循环与结束提醒 ──

    def _schedule_tick(self):
        if self._closed:
            return
        interval = 80 if (self.prefs["show_ms"] and self.engine.running) else 150
        try:
            self._tick_job = self.win.after(interval, self._on_tick)
        except tk.TclError:
            self._tick_job = None

    def _on_tick(self):
        self._tick_job = None
        if self._closed:
            return
        self._render_tick()
        self._schedule_tick()

    def _render_tick(self, force: bool = False):
        snap = self.engine.sample()
        p = self._palette

        # 若跨越了 1 小时边界，自动微调布局防止截断
        text = format_time_text(snap.display_s, show_ms=bool(self.prefs["show_ms"]), prefix=snap.prefix)
        if not force and len(text) != len(self._last_time_text) and self._last_time_text:
            self._apply_layout(preserve_anchor=True)
        self._last_time_text = text

        # 状态配色
        if snap.finished:
            state_color = p["danger"]
            border_color = p["border_danger"]
            time_color = p["danger"]
        elif snap.running:
            if snap.mode == "countdown" and (snap.display_s <= 10 or snap.progress <= 0.15):
                state_color = p["warn"]
                border_color = p["border_warn"]
                time_color = p["text_strong"]
            else:
                state_color = p["accent"]
                border_color = p["border_run"]
                time_color = p["text_strong"]
        elif snap.paused:
            state_color = p["warn"]
            border_color = p["border_warn"]
            time_color = p["text"]
        else:
            state_color = p["text_dim"]
            border_color = p["border"]
            time_color = p["text_strong"]

        try:
            self._time_lbl.configure(text=text, fg=time_color)
            self._dot_cv.itemconfigure(self._dot_id, fill=state_color)
            self._c_dot_cv.itemconfigure(self._c_dot_id, fill=state_color)

            mode_title = tr("倒计时") if snap.mode == "countdown" else tr("正计时")
            if snap.finished and snap.overtime_active:
                mode_title = tr("已超时")
            elif snap.finished:
                mode_title = tr("时间到")
            elif snap.paused:
                mode_title = f"{mode_title} · {tr('暂停')}"
            self._mode_lbl.configure(text=mode_title)

            note = str(self.prefs.get("label") or "").strip()
            self._note_lbl.configure(text=f"· {note}" if note else "")

            if snap.running:
                self._btn_toggle.configure(text=tr("暂停"))
                self._c_toggle_btn.configure(text="❚❚")
            elif snap.finished and not snap.overtime_active:
                self._btn_toggle.configure(text=tr("重新开始"))
                self._c_toggle_btn.configure(text="↻")
            elif snap.paused:
                self._btn_toggle.configure(text=tr("继续"))
                self._c_toggle_btn.configure(text="▶")
            else:
                self._btn_toggle.configure(text=tr("开始"))
                self._c_toggle_btn.configure(text="▶")

            self._btn_reset.configure(text=tr("重置"))
            self._btn_mode.configure(text=tr("正计时") if snap.mode == "countdown" else tr("倒计时"))

            # 非闪烁态下更新边框色
            if self._flash_job is None and border_color != self._last_border_color:
                self._outer.configure(highlightbackground=border_color, highlightcolor=border_color)
                self._last_border_color = border_color

            self._redraw_progress(snap, bar_color=state_color)
        except tk.TclError:
            return

        if snap.just_finished:
            self._on_countdown_finished()

    def _redraw_progress(self, snap: TimerSnapshot, bar_color: str | None = None):
        if not self.prefs["show_progress"]:
            return
        try:
            w = max(20, int(self._prog_cv.winfo_width()))
            h = max(2, int(self._prog_cv.winfo_height()))
            if w <= 20:
                w = max(20, self._win_w - self._scaled(28))
            self._prog_cv.coords(self._prog_track_id, 0, 0, w, h)
            color = bar_color or self._palette.get("accent", "#2563eb")
            if snap.finished and snap.overtime_active:
                # 超时状态下整条进度条保持轻柔警示色
                self._prog_cv.coords(self._prog_fill_id, 0, 0, w, h)
                self._prog_cv.itemconfigure(self._prog_fill_id, fill=self._palette["danger"])
            else:
                fill_w = int(round(w * max(0.0, min(1.0, snap.progress))))
                self._prog_cv.coords(self._prog_fill_id, 0, 0, fill_w, h)
                self._prog_cv.itemconfigure(self._prog_fill_id, fill=color)
        except tk.TclError:
            pass

    def _on_countdown_finished(self):
        self._trigger_sound()
        if self.prefs["sound_repeat"]:
            self._repeat_left = 2
            self._schedule_repeat()
        if self.prefs["flash_on_end"]:
            self._start_flash()
        try:
            import toast
            note = str(self.prefs.get("label") or "").strip()
            msg = tr("「{note}」倒计时已结束", note=note) if note else tr("倒计时已结束")
            toast.notice(tr("⏱  计时器"), msg)
        except Exception:
            pass

    def _trigger_sound(self):
        if callable(self._on_play_sound):
            try:
                self._on_play_sound()
            except Exception:
                pass
            return
        try:
            import sound_effects
            sound_effects.play("FLOATING_TIMER_SOUND", self._resolve_data_dir())
        except Exception:
            pass

    def _schedule_repeat(self):
        if self._closed or self._repeat_left <= 0:
            self._repeat_job = None
            return
        try:
            self._repeat_job = self.win.after(2200, self._on_repeat_sound)
        except tk.TclError:
            self._repeat_job = None

    def _on_repeat_sound(self):
        self._repeat_job = None
        if self._closed or self._repeat_left <= 0 or not self.engine.finished:
            return
        self._repeat_left -= 1
        self._trigger_sound()
        if self._repeat_left > 0:
            self._schedule_repeat()

    def _start_flash(self):
        self._stop_flash()
        self._flash_phase = 0
        self._step_flash()

    def _step_flash(self):
        if self._closed or not self.engine.finished or not self.prefs["flash_on_end"]:
            self._flash_job = None
            return
        p = self._palette
        hi = (self._flash_phase % 2 == 0)
        color = p["danger"] if hi else p["border"]
        try:
            self._outer.configure(highlightbackground=color, highlightcolor=color)
            self._last_border_color = color
        except tk.TclError:
            self._flash_job = None
            return
        self._flash_phase += 1
        if self._flash_phase >= 24:
            self._flash_job = None
            return
        try:
            self._flash_job = self.win.after(420, self._step_flash)
        except tk.TclError:
            self._flash_job = None

    def _stop_flash(self):
        if self._flash_job is not None:
            try:
                self.win.after_cancel(self._flash_job)
            except tk.TclError:
                pass
            self._flash_job = None

    def _stop_repeat(self):
        self._repeat_left = 0
        if self._repeat_job is not None:
            try:
                self.win.after_cancel(self._repeat_job)
            except tk.TclError:
                pass
            self._repeat_job = None

    def _stop_flash_and_repeat(self):
        self._stop_flash()
        self._stop_repeat()

    # ── 右键菜单 ──

    def _make_menu(self, parent: tk.Misc) -> tk.Menu:
        p = self._palette
        return tk.Menu(
            parent,
            tearoff=0,
            bg=p["surface"],
            fg=p["text"],
            activebackground=p["accent_fill"],
            activeforeground=p["on_accent"],
            disabledforeground=p["text_dim"],
            bd=1,
            relief="flat",
            font=config.font("body"),
        )

    def build_context_menu(self) -> tk.Menu:
        """构建右键设置菜单（返回 tk.Menu，便于自检校验条目完整度）。"""
        menu = self._make_menu(self.win)
        snap = self.engine.sample()

        start_lbl = tr("暂停") if snap.running else (tr("继续") if snap.paused else tr("开始"))
        menu.add_command(label=f"{start_lbl}   (Space)", command=self.toggle_start_pause)
        menu.add_command(label=f"{tr('重置')}   (R)", command=self.reset_timer)
        menu.add_command(label=tr("设定倒计时时长…"), command=self.open_duration_dialog)

        # 预设时长子菜单
        preset_menu = self._make_menu(menu)
        for label, sec in COUNTDOWN_PRESETS:
            mark = "● " if (self.engine.mode == "countdown" and self.engine.countdown_sec == sec) else "   "
            preset_menu.add_command(
                label=f"{mark}{tr(label)}",
                command=lambda s=sec: self.set_countdown(s, auto_switch=True),
            )
        preset_menu.add_separator()
        preset_menu.add_command(label=tr("自定义时长…"), command=self.open_duration_dialog)
        menu.add_cascade(label=tr("预设时长"), menu=preset_menu)

        menu.add_command(label=tr("编辑备注标签…"), command=self.open_label_dialog)
        menu.add_separator()

        # 计时模式子菜单
        mode_menu = self._make_menu(menu)
        cd_mark = "● " if self.engine.mode == "countdown" else "○ "
        sw_mark = "● " if self.engine.mode == "stopwatch" else "○ "
        mode_menu.add_command(label=f"{cd_mark}{tr('倒计时')}", command=lambda: self.set_mode("countdown"))
        mode_menu.add_command(label=f"{sw_mark}{tr('正计时')}", command=lambda: self.set_mode("stopwatch"))
        mode_menu.add_separator()
        mode_menu.add_command(
            label=f"{'✓ ' if self.prefs['overtime'] else '    '}{tr('倒计时结束后继续正计时')}",
            command=lambda: self._set_pref("overtime", not self.prefs["overtime"]),
        )
        mode_menu.add_command(
            label=f"{'✓ ' if self.prefs['show_ms'] else '    '}{tr('显示十分之一秒')}",
            command=lambda: self._set_pref("show_ms", not self.prefs["show_ms"], relayout=True),
        )
        mode_menu.add_command(
            label=f"{'✓ ' if self.prefs['flash_on_end'] else '    '}{tr('结束时闪烁边框')}",
            command=lambda: self._set_pref("flash_on_end", not self.prefs["flash_on_end"]),
        )
        mode_menu.add_command(
            label=f"{'✓ ' if self.prefs['sound_repeat'] else '    '}{tr('结束音效重复 3 次')}",
            command=lambda: self._set_pref("sound_repeat", not self.prefs["sound_repeat"]),
        )
        menu.add_cascade(label=tr("计时模式"), menu=mode_menu)

        # 外观与缩放子菜单
        look_menu = self._make_menu(menu)
        look_menu.add_command(
            label=f"{'✓ ' if self.prefs['compact'] else '    '}{tr('精简胶囊模式')}",
            command=self._toggle_compact,
        )
        look_menu.add_command(
            label=f"{'✓ ' if self.prefs['auto_hide_controls'] else '    '}{tr('自动隐藏控制栏')}",
            command=lambda: self._set_pref("auto_hide_controls", not self.prefs["auto_hide_controls"], relayout=True),
        )
        look_menu.add_command(
            label=f"{'✓ ' if self.prefs['show_progress'] else '    '}{tr('显示进度细条')}",
            command=lambda: self._set_pref("show_progress", not self.prefs["show_progress"], relayout=True),
        )
        look_menu.add_separator()

        scale_menu = self._make_menu(look_menu)
        cur_scale = float(self.prefs["scale"])
        for sc in SCALE_PRESETS:
            mark = "● " if abs(cur_scale - sc) < 0.03 else "   "
            scale_menu.add_command(
                label=f"{mark}{int(round(sc * 100))}%",
                command=lambda v=sc: self._set_scale(v),
            )
        scale_menu.add_separator()
        scale_menu.add_command(label=tr("放大 +10%"), command=lambda: self._step_scale(0.1))
        scale_menu.add_command(label=tr("缩小 -10%"), command=lambda: self._step_scale(-0.1))
        scale_menu.add_command(label=tr("恢复 100%"), command=lambda: self._set_scale(1.0))
        look_menu.add_cascade(label=f"{tr('放缩比例')} ({int(round(cur_scale * 100))}%)", menu=scale_menu)

        op_menu = self._make_menu(look_menu)
        cur_op = float(self.prefs["opacity"])
        for op in OPACITY_PRESETS:
            mark = "● " if abs(cur_op - op) < 0.04 else "   "
            op_menu.add_command(
                label=f"{mark}{int(round(op * 100))}%",
                command=lambda v=op: self._set_opacity(v),
            )
        look_menu.add_cascade(label=f"{tr('不透明度')} ({int(round(cur_op * 100))}%)", menu=op_menu)
        menu.add_cascade(label=tr("外观与放缩"), menu=look_menu)

        # 窗口与自启动子菜单
        win_menu = self._make_menu(menu)
        win_menu.add_command(
            label=f"{'✓ ' if self.prefs['topmost'] else '    '}{tr('始终置顶')}",
            command=lambda: self._set_pref("topmost", not self.prefs["topmost"]),
        )
        win_menu.add_command(
            label=f"{'✓ ' if self.prefs['locked'] else '    '}{tr('锁定位置（防误拖）')}",
            command=lambda: self._set_pref("locked", not self.prefs["locked"]),
        )
        autostart = self._is_autostart_enabled()
        win_menu.add_command(
            label=f"{'✓ ' if autostart else '    '}{tr('打开 OIT 时自启动计时器')}",
            command=self._toggle_autostart,
        )
        win_menu.add_separator()
        snap_menu = self._make_menu(win_menu)
        for key, text in (
            ("top_left", "左上角"),
            ("top_right", "右上角"),
            ("bottom_left", "左下角"),
            ("bottom_right", "右下角"),
            ("center", "屏幕居中"),
        ):
            snap_menu.add_command(label=tr(text), command=lambda w=key: self._snap_to(w))
        win_menu.add_cascade(label=tr("快速贴角"), menu=snap_menu)
        menu.add_cascade(label=tr("窗口与启动"), menu=win_menu)

        # 快捷项：自启动 & 音效设置
        if callable(self._on_open_sound_settings):
            menu.add_command(label=tr("倒计时结束音效设置…"), command=self._on_open_sound_settings)
        else:
            menu.add_command(label=tr("试听结束音效"), command=self._trigger_sound)

        menu.add_separator()
        menu.add_command(label=tr("关闭计时器"), command=self.close)
        return menu

    def _on_right_click(self, event):
        self._stop_flash_and_repeat()
        self._popup_menu_at(event.x_root, event.y_root)
        return "break"

    def _open_context_menu_from_btn(self):
        try:
            x = self._btn_menu.winfo_rootx()
            y = self._btn_menu.winfo_rooty() + self._btn_menu.winfo_height() + 4
        except tk.TclError:
            x, y = self.win.winfo_rootx() + 40, self.win.winfo_rooty() + 40
        self._popup_menu_at(x, y)

    def _popup_menu_at(self, x: int, y: int):
        if self._menu is not None:
            try:
                self._menu.destroy()
            except tk.TclError:
                pass
        self._menu = self.build_context_menu()
        try:
            self._menu.tk_popup(int(x), int(y))
        finally:
            try:
                self._menu.grab_release()
            except tk.TclError:
                pass

    # ── 时长 / 备注弹窗 ──

    def _close_popup(self):
        if self._popup is not None:
            self._popup.close()
            self._popup = None

    def open_duration_dialog(self):
        self._close_popup()
        pop = _MiniPopup(self.win, tr("设定倒计时时长"), width=306)
        self._popup = pop
        bg = COLORS["bg_card"]
        p = self._palette

        var = tk.StringVar(value=format_time_text(self.engine.countdown_sec, show_ms=False))
        entry = tk.Entry(
            pop.body,
            textvariable=var,
            bg=COLORS["bg"],
            fg=COLORS["text"],
            insertbackground=COLORS["text"],
            relief="solid",
            bd=1,
            font=(_display_font_family(pop.win), 13, "bold"),
            justify="center",
        )
        entry.pack(fill="x", ipady=5)

        err_lbl = tk.Label(pop.body, text="", bg=bg, fg=p["danger"], font=config.font("small"))
        err_lbl.pack(fill="x", pady=(4, 4))

        chips = tk.Frame(pop.body, bg=bg)
        chips.pack(fill="x", pady=(0, 8))
        for idx, (label, sec) in enumerate(COUNTDOWN_CHIPS):
            chip = tk.Label(
                chips,
                text=label,
                bg=p["btn_bg"],
                fg=p["text"],
                font=config.font("small"),
                padx=7,
                pady=3,
                cursor="hand2",
            )
            chip.grid(row=0, column=idx, padx=2, sticky="ew")
            chips.grid_columnconfigure(idx, weight=1)
            chip.bind("<Enter>", lambda _e, c=chip: c.configure(bg=p["primary_hover"], fg=p["primary_fg"]))
            chip.bind("<Leave>", lambda _e, c=chip: c.configure(bg=p["btn_bg"], fg=p["text"]))
            chip.bind("<Button-1>", lambda _e, s=sec: (self.set_countdown(s, auto_switch=True), pop.close()))

        def confirm(_e=None):
            parsed = parse_duration_text(var.get())
            if parsed is None:
                err_lbl.configure(text=tr("请输入如 25、15:30、1:00:00 或 90s"))
                return
            self.set_countdown(parsed, auto_switch=True)
            pop.close()

        btns = tk.Frame(pop.body, bg=bg)
        btns.pack(fill="x")
        ok_btn = tk.Label(
            btns, text=tr("确定"), bg=p["accent_fill"], fg=p["on_accent"],
            font=config.font("body", bold=True), padx=14, pady=5, cursor="hand2",
        )
        ok_btn.pack(side="right")
        ok_btn.bind("<Button-1>", confirm)
        cancel_btn = tk.Label(
            btns, text=tr("取消"), bg=p["btn_bg"], fg=p["text"],
            font=config.font("body"), padx=12, pady=5, cursor="hand2",
        )
        cancel_btn.pack(side="right", padx=(0, 6))
        cancel_btn.bind("<Button-1>", lambda _e: pop.close())

        entry.bind("<Return>", confirm)
        entry.bind("<KP_Enter>", confirm)
        pop.show_near(self.win)
        entry.focus_set()
        entry.select_range(0, "end")

    def open_label_dialog(self):
        self._close_popup()
        pop = _MiniPopup(self.win, tr("编辑备注标签"), width=280)
        self._popup = pop
        bg = COLORS["bg_card"]
        p = self._palette

        var = tk.StringVar(value=str(self.prefs.get("label") or ""))
        entry = tk.Entry(
            pop.body,
            textvariable=var,
            bg=COLORS["bg"],
            fg=COLORS["text"],
            insertbackground=COLORS["text"],
            relief="solid",
            bd=1,
            font=config.font("body"),
        )
        entry.pack(fill="x", ipady=4, pady=(0, 10))

        def confirm(_e=None):
            self._set_pref("label", var.get().strip()[:24])
            pop.close()

        btns = tk.Frame(pop.body, bg=bg)
        btns.pack(fill="x")
        ok_btn = tk.Label(
            btns, text=tr("保存"), bg=p["accent_fill"], fg=p["on_accent"],
            font=config.font("body", bold=True), padx=14, pady=5, cursor="hand2",
        )
        ok_btn.pack(side="right")
        ok_btn.bind("<Button-1>", confirm)
        clr_btn = tk.Label(
            btns, text=tr("清空"), bg=p["btn_bg"], fg=p["text"],
            font=config.font("body"), padx=12, pady=5, cursor="hand2",
        )
        clr_btn.pack(side="right", padx=(0, 6))
        clr_btn.bind("<Button-1>", lambda _e: (self._set_pref("label", ""), pop.close()))

        entry.bind("<Return>", confirm)
        entry.bind("<KP_Enter>", confirm)
        pop.show_near(self.win)
        entry.focus_set()
        entry.select_range(0, "end")

    # ── 置前与关闭 ──

    def bring_to_front(self):
        if self._closed:
            return
        try:
            self.win.deiconify()
            self.win.attributes("-topmost", bool(self.prefs["topmost"]))
            self.win.lift()
        except tk.TclError:
            pass

    def close(self):
        if self._closed:
            return
        self._closed = True
        self._stop_flash_and_repeat()
        self._close_popup()
        if self._tick_job is not None:
            try:
                self.win.after_cancel(self._tick_job)
            except tk.TclError:
                pass
            self._tick_job = None
        if self._menu is not None:
            try:
                self._menu.destroy()
            except tk.TclError:
                pass
            self._menu = None
        try:
            self.prefs["x"] = int(self.win.winfo_x())
            self.prefs["y"] = int(self.win.winfo_y())
        except tk.TclError:
            pass
        self._persist_prefs()
        try:
            self.win.destroy()
        except tk.TclError:
            pass
        if callable(self._on_closed):
            self._on_closed("timer")
