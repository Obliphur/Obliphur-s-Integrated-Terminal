# -*- coding: utf-8 -*-
"""悬浮计时器小工具：极简卡片 / 精简胶囊双形态，支持正/倒计时、自由缩放、右键设置与结束音效。"""

from __future__ import annotations

import ctypes
import json
import math
import os
import re
import sys
import threading
import time
import urllib.parse
from dataclasses import dataclass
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



_TIMER_HTML = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<title>悬浮计时器</title>
<style>
  @font-face {
    font-family: "OITUnifont";
    src: url("/fonts/unifont.ttf?token=__TOKEN_RAW__") format("truetype");
    font-display: swap;
  }
  :root { __VARS__ --mono: "Cascadia Mono", "JetBrains Mono", "Consolas", "SF Mono", "DejaVu Sans Mono", monospace; }
  html[data-pixel="1"], html[data-pixel="1"] body, html[data-pixel="1"] button, html[data-pixel="1"] .time {
    font-family: "OITUnifont", "Unifont", monospace !important;
    -webkit-font-smoothing: none;
    font-smooth: never;
  }
  * { box-sizing: border-box; margin: 0; padding: 0; user-select: none; }
  html, body {
    height: 100%; overflow: hidden; background: var(--card); color: var(--text);
    font-family: "Microsoft YaHei UI", "Segoe UI", system-ui, sans-serif;
  }
  body {
    display: flex; flex-direction: column; justify-content: space-between;
    border: 1.5px solid var(--border); border-radius: 10px;
    padding: calc(10px * var(--sc, 1)) calc(14px * var(--sc, 1));
    gap: calc(4px * var(--sc, 1)); cursor: grab;
    transition: border-color 140ms ease;
  }
  body.locked { cursor: default; }
  body.dragging { cursor: grabbing; }
  body.running { border-color: color-mix(in srgb, var(--accent) 55%, var(--border)); }
  body.paused, body.warn-state { border-color: color-mix(in srgb, var(--warn) 65%, var(--border)); }
  body.finished { border-color: color-mix(in srgb, var(--danger) 80%, var(--border)); }
  body.flash { animation: blink 420ms infinite alternate; }
  @keyframes blink { from { border-color: var(--border); } to { border-color: var(--danger); } }

  body.compact {
    padding: calc(7px * var(--sc, 1)) calc(12px * var(--sc, 1));
    gap: calc(5px * var(--sc, 1));
    justify-content: center;
  }
  body.compact .hdr, body.compact .dock { display: none; }
  body.hide-dock .dock { display: none; }
  body.hide-prog .prog { display: none; }

  .hdr {
    display: flex; align-items: center; gap: calc(5px * var(--sc, 1));
    font-size: calc(11.5px * var(--sc, 1)); color: var(--dim); line-height: 1.2;
  }
  .dot {
    width: calc(7px * var(--sc, 1)); height: calc(7px * var(--sc, 1));
    border-radius: 50%; background: var(--dim); flex-shrink: 0;
    transition: background-color 140ms ease, box-shadow 140ms ease;
  }
  .dot.run { background: var(--accent); box-shadow: 0 0 6px color-mix(in srgb, var(--accent) 55%, transparent); }
  .dot.warn { background: var(--warn); box-shadow: 0 0 6px color-mix(in srgb, var(--warn) 55%, transparent); }
  .dot.done { background: var(--danger); box-shadow: 0 0 6px color-mix(in srgb, var(--danger) 60%, transparent); }
  .c-dot { display: none; }
  body.compact .c-dot {
    display: inline-block;
    width: calc(8px * var(--sc, 1)); height: calc(8px * var(--sc, 1));
  }

  .mode-lbl { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .note-lbl { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; opacity: 0.82; flex: 1; }
  .lock-lbl { color: var(--warn); font-size: calc(11px * var(--sc, 1)); display: none; cursor: pointer; }
  body.locked .lock-lbl { display: inline-flex; align-items: center; }
  .hdr-right { display: flex; align-items: center; gap: 2px; margin-left: auto; flex-shrink: 0; }
  .icon-btn {
    border: 0; background: transparent; color: var(--dim); cursor: pointer;
    font: inherit; font-size: calc(13px * var(--sc, 1)); line-height: 1;
    padding: calc(2px * var(--sc, 1)) calc(5px * var(--sc, 1)); border-radius: 5px;
  }
  .icon-btn:hover { color: var(--text); background: rgba(128,128,128,.16); }
  .icon-btn.danger:hover { color: var(--danger); }

  .main { display: flex; align-items: center; gap: calc(7px * var(--sc, 1)); min-width: 0; flex: 1; }
  .time {
    flex: 1; text-align: center; cursor: pointer; min-width: 0;
    font-family: var(--mono);
    font-size: calc(var(--time-px, 38px) * var(--sc, 1));
    font-weight: 700; letter-spacing: 0.02em; line-height: 1.08;
    font-variant-numeric: tabular-nums;
    color: var(--text);
    white-space: nowrap;
  }
  body.paused .time { opacity: 0.88; }
  body.finished .time { color: var(--danger); }
  body.compact .time {
    text-align: left;
    font-size: calc(var(--ctime-px, 23px) * var(--sc, 1));
  }

  .c-actions { display: none; align-items: center; gap: 2px; flex-shrink: 0; }
  body.compact:hover .c-actions { display: flex; }

  .prog {
    height: max(2px, calc(3px * var(--sc, 1)));
    background: color-mix(in srgb, var(--border) 72%, transparent);
    border-radius: 99px; overflow: hidden; flex-shrink: 0;
  }
  body.compact .prog { height: max(2px, calc(2.5px * var(--sc, 1))); }
  .prog-fill {
    height: 100%; width: 100%; border-radius: 99px;
    background: var(--dim); transition: width 120ms linear, background-color 140ms ease;
  }
  .prog-fill.run { background: var(--accent); }
  .prog-fill.warn { background: var(--warn); }
  .prog-fill.done { background: var(--danger); }

  .dock { display: flex; align-items: center; gap: calc(6px * var(--sc, 1)); margin-top: calc(4px * var(--sc, 1)); flex-shrink: 0; }
  .dock button {
    border: 1px solid transparent;
    background: color-mix(in srgb, var(--card) 92%, var(--text));
    color: var(--dim); border-radius: 6px; cursor: pointer;
    font: inherit; font-size: calc(11.5px * var(--sc, 1));
    padding: calc(4px * var(--sc, 1)) calc(8px * var(--sc, 1));
    line-height: 1.25; white-space: nowrap;
  }
  .dock button:hover {
    background: color-mix(in srgb, var(--card) 84%, var(--text));
    color: var(--text);
  }
  .dock button.primary {
    flex: 1; font-weight: 600;
    background: color-mix(in srgb, var(--card) 80%, var(--accent));
    color: var(--accent);
  }
  .dock button.primary:hover {
    background: color-mix(in srgb, var(--card) 70%, var(--accent));
  }
  html[data-theme="dark"] .dock button.primary {
    color: color-mix(in srgb, var(--accent) 82%, #ffffff);
  }
  .dock button.menu-btn { padding: calc(4px * var(--sc, 1)) calc(7px * var(--sc, 1)); }
</style>
</head>
<body>
  <div class="hdr" id="dragHdr">
    <span id="dot" class="dot"></span>
    <span id="modeLbl" class="mode-lbl">倒计时</span>
    <span id="noteLbl" class="note-lbl"></span>
    <span class="hdr-right">
      <button class="icon-btn lock-lbl" id="unlockBtn" title="点击解锁位置">🔒</button>
      <button class="icon-btn" id="compactBtn" title="精简胶囊模式">▫</button>
      <button class="icon-btn danger" id="closeBtn" title="关闭">×</button>
    </span>
  </div>
  <div class="main">
    <span id="cDot" class="dot c-dot"></span>
    <div id="time" class="time">25:00</div>
    <span class="c-actions">
      <button class="icon-btn" id="cToggle" title="开始/暂停">▶</button>
      <button class="icon-btn" id="cExpand" title="展开">□</button>
      <button class="icon-btn danger" id="cClose" title="关闭">×</button>
    </span>
  </div>
  <div class="prog"><div id="progFill" class="prog-fill"></div></div>
  <div class="dock">
    <button class="primary" id="toggleBtn">开始</button>
    <button id="resetBtn">重置</button>
    <button id="modeBtn">正计时</button>
    <button class="menu-btn" id="menuBtn" title="设置与选项">···</button>
  </div>
<script>
const TOKEN = __TOKEN__;
let dragging = false, moved = false, sx = 0, sy = 0, hovered = false;
async function post(b) {
  try {
    await fetch('/api/action?token=' + encodeURIComponent(TOKEN), {
      method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(b)
    });
  } catch (_) {}
}
function applyColors(colors, pixel) {
  const root = document.documentElement;
  if (colors) {
    root.dataset.theme = colors.dark ? 'dark' : 'light';
    const map = {
      bg: '--bg', bg_card: '--card', text: '--text', text_dim: '--dim',
      border: '--border', accent: '--accent', accent_fill: '--accent-fill',
      on_accent: '--on-accent', warn: '--warn', danger: '--danger', success: '--success',
    };
    for (const [k, v] of Object.entries(map)) {
      if (colors[k]) root.style.setProperty(v, colors[k]);
    }
  }
  root.dataset.pixel = pixel ? '1' : '0';
}
function render(s) {
  applyColors(s.colors, s.pixel);
  const root = document.documentElement;
  const sc = Number(s.scale || 1);
  root.style.setProperty('--sc', String(sc));
  const txt = s.time_text || '00:00';
  const hasHours = txt.replace(/^[+-]/, '').split(':').length >= 3;
  const hasMs = txt.includes('.');
  root.style.setProperty('--time-px', hasHours ? '28px' : (hasMs ? '31px' : '38px'));
  root.style.setProperty('--ctime-px', hasHours ? '19px' : (hasMs ? '20px' : '23px'));

  const isWarn = !!(s.paused || (s.running && s.mode === 'countdown' && (s.low_time || s.progress <= 0.15)));
  const dotCls = s.finished ? 'done' : (isWarn ? 'warn' : (s.running ? 'run' : ''));
  document.body.classList.toggle('compact', !!s.compact);
  document.body.classList.toggle('locked', !!s.locked);
  document.body.classList.toggle('running', !!(s.running && !s.finished && !isWarn));
  document.body.classList.toggle('paused', !!s.paused);
  document.body.classList.toggle('warn-state', !!(s.running && !s.finished && isWarn));
  document.body.classList.toggle('finished', !!s.finished);
  document.body.classList.toggle('flash', !!s.flashing);
  document.body.classList.toggle('hide-prog', !s.show_progress);
  document.body.classList.toggle('hide-dock', !!(s.auto_hide_controls && !hovered && !s.compact));

  document.getElementById('dot').className = 'dot ' + dotCls;
  document.getElementById('cDot').className = 'dot c-dot ' + dotCls;
  document.getElementById('modeLbl').textContent = s.mode_title || '倒计时';
  document.getElementById('noteLbl').textContent = s.label ? ('· ' + s.label) : '';
  document.getElementById('time').textContent = txt;

  const fill = document.getElementById('progFill');
  fill.className = 'prog-fill ' + dotCls;
  const pct = s.overtime_active ? 100 : Math.max(0, Math.min(100, (s.progress || 0) * 100));
  fill.style.width = pct + '%';

  document.getElementById('toggleBtn').textContent = s.running ? '暂停' : (s.finished && !s.overtime_active ? '重新开始' : (s.paused ? '继续' : '开始'));
  document.getElementById('cToggle').textContent = s.running ? '❚❚' : (s.finished && !s.overtime_active ? '↻' : '▶');
  document.getElementById('modeBtn').textContent = s.mode === 'countdown' ? '正计时' : '倒计时';
}
async function poll() {
  try {
    const j = await (await fetch('/api/state?token=' + encodeURIComponent(TOKEN))).json();
    if (j && j.ok) render(j.state);
  } catch (_) {}
}
document.body.addEventListener('pointerenter', () => { hovered = true; poll(); });
document.body.addEventListener('pointerleave', () => { hovered = false; poll(); });
document.body.addEventListener('pointerdown', (e) => {
  if (e.button !== 0 || e.target.tagName === 'BUTTON') return;
  dragging = true; moved = false; sx = e.screenX; sy = e.screenY;
  document.body.classList.add('dragging');
  try { document.body.setPointerCapture(e.pointerId); } catch (_) {}
});
document.body.addEventListener('pointermove', (e) => {
  if (!dragging) return;
  const dx = e.screenX - sx, dy = e.screenY - sy;
  if (!moved && (Math.abs(dx) > 2 || Math.abs(dy) > 2)) moved = true;
  if (moved && (dx || dy)) { sx = e.screenX; sy = e.screenY; post({ type: 'move_by', dx, dy }); }
});
document.body.addEventListener('pointerup', () => {
  if (!dragging) return;
  dragging = false;
  document.body.classList.remove('dragging');
  if (moved) post({ type: 'save_pos' });
});
document.body.addEventListener('contextmenu', (e) => {
  e.preventDefault();
  post({ type: 'open_menu' });
});
document.body.addEventListener('wheel', (e) => {
  e.preventDefault();
  const step = e.deltaY < 0 ? 1 : -1;
  post({ type: 'wheel', step, ctrl: !!e.ctrlKey, shift: !!e.shiftKey });
}, { passive: false });
document.addEventListener('keydown', (e) => {
  if (e.code === 'Space') { e.preventDefault(); post({ type: 'toggle' }); }
  else if (e.key === 'r' || e.key === 'R') { post({ type: 'reset' }); }
  else if (e.key === 'Escape') { post({ type: 'stop_alert' }); }
});
document.getElementById('time').ondblclick = () => post({ type: 'toggle' });
document.getElementById('toggleBtn').onclick = () => post({ type: 'toggle' });
document.getElementById('cToggle').onclick = () => post({ type: 'toggle' });
document.getElementById('resetBtn').onclick = () => post({ type: 'reset' });
document.getElementById('modeBtn').onclick = () => post({ type: 'switch_mode' });
document.getElementById('menuBtn').onclick = () => post({ type: 'open_menu' });
document.getElementById('unlockBtn').onclick = () => post({ type: 'set_pref', key: 'locked', value: false });
document.getElementById('compactBtn').onclick = () => post({ type: 'toggle_compact' });
document.getElementById('cExpand').onclick = () => post({ type: 'toggle_compact' });
document.getElementById('closeBtn').onclick = () => post({ type: 'close' });
document.getElementById('cClose').onclick = () => post({ type: 'close' });
poll();
setInterval(poll, 160);
</script>
</body>
</html>
"""

_MENU_HTML = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<title>计时器设置</title>
<style>
  @font-face {
    font-family: "OITUnifont";
    src: url("/fonts/unifont.ttf?token=__TOKEN_RAW__") format("truetype");
    font-display: swap;
  }
  :root { __VARS__ }
  html[data-pixel="1"], html[data-pixel="1"] body, html[data-pixel="1"] button, html[data-pixel="1"] input {
    font-family: "OITUnifont", "Unifont", monospace !important;
    -webkit-font-smoothing: none;
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body {
    height: 100%; background: var(--bg); color: var(--text);
    font-family: "Microsoft YaHei UI", "Segoe UI", system-ui, sans-serif; font-size: 13px;
  }
  body { display: flex; flex-direction: column; padding: 14px 16px; gap: 10px; overflow-y: auto; }
  .sec { background: var(--card); border: 1px solid var(--border); border-radius: 10px; padding: 10px 12px; display: flex; flex-direction: column; gap: 8px; }
  .sec-t { font-size: 11.5px; color: var(--dim); font-weight: 700; letter-spacing: .04em; }
  .row { display: flex; gap: 6px; align-items: center; flex-wrap: wrap; }
  .row label { display: inline-flex; align-items: center; gap: 6px; cursor: pointer; width: 48%; font-size: 12.5px; }
  input[type=text] {
    flex: 1; min-width: 110px; border: 1px solid var(--border); background: var(--bg); color: var(--text);
    border-radius: 7px; padding: 5px 9px; font: inherit; outline: none;
  }
  button {
    border: 1px solid var(--border); background: var(--bg); color: var(--text);
    border-radius: 7px; padding: 5px 10px; font: inherit; font-size: 12px; cursor: pointer;
  }
  button:hover { border-color: var(--accent); }
  button.on, button.primary {
    background: var(--accent-fill); border-color: var(--accent-fill); color: var(--on-accent); font-weight: 600;
  }
  button.danger { color: var(--danger); }
  .foot { display: flex; justify-content: space-between; gap: 8px; }
</style>
</head>
<body>
  <div class="sec">
    <div class="sec-t">倒计时时长与备注</div>
    <div class="row">
      <input id="durInp" type="text" placeholder="如 25、15:30、1h30m、90s" />
      <button class="primary" id="durBtn">应用</button>
    </div>
    <div class="row" id="presets"></div>
    <div class="row">
      <input id="lblInp" type="text" maxlength="24" placeholder="备注标签（可选，留空不显示）" />
      <button id="lblBtn">保存</button>
    </div>
  </div>
  <div class="sec">
    <div class="sec-t">模式与提示</div>
    <div class="row">
      <button id="mCountdown">倒计时</button>
      <button id="mStopwatch">正计时</button>
    </div>
    <div class="row">
      <label><input type="checkbox" id="chkOvertime" /> 超时继续正计时</label>
      <label><input type="checkbox" id="chkMs" /> 显示十分之一秒</label>
      <label><input type="checkbox" id="chkFlash" /> 结束时闪烁边框</label>
      <label><input type="checkbox" id="chkRepeat" /> 结束音效重复 3 次</label>
    </div>
  </div>
  <div class="sec">
    <div class="sec-t">外观与放缩</div>
    <div class="row">
      <label><input type="checkbox" id="chkCompact" /> 精简胶囊模式</label>
      <label><input type="checkbox" id="chkAutoHide" /> 自动隐藏控制栏</label>
      <label><input type="checkbox" id="chkProg" /> 显示进度细条</label>
    </div>
    <div class="row" id="scaleRow"></div>
    <div class="row" id="opRow"></div>
  </div>
  <div class="sec">
    <div class="sec-t">窗口与启动</div>
    <div class="row">
      <label><input type="checkbox" id="chkTop" /> 始终置顶</label>
      <label><input type="checkbox" id="chkLock" /> 锁定位置</label>
      <label><input type="checkbox" id="chkAutoStart" /> 打开 OIT 时自启动</label>
    </div>
    <div class="row">
      <button data-snap="top_left">左上</button>
      <button data-snap="top_right">右上</button>
      <button data-snap="bottom_left">左下</button>
      <button data-snap="bottom_right">右下</button>
      <button data-snap="center">居中</button>
    </div>
  </div>
  <div class="foot">
    <button id="soundBtn">倒计时音效设置…</button>
    <div style="display:flex;gap:6px">
      <button class="danger" id="closeTimerBtn">关闭计时器</button>
      <button class="primary" id="doneBtn">完成</button>
    </div>
  </div>
<script>
const TOKEN = __TOKEN__;
async function post(b) {
  const r = await fetch('/api/action?token=' + encodeURIComponent(TOKEN), {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(b)
  });
  return r.json();
}
function render(s) {
  document.documentElement.dataset.pixel = s.pixel ? '1' : '0';
  document.getElementById('mCountdown').classList.toggle('on', s.mode === 'countdown');
  document.getElementById('mStopwatch').classList.toggle('on', s.mode === 'stopwatch');
  document.getElementById('chkOvertime').checked = !!s.overtime;
  document.getElementById('chkMs').checked = !!s.show_ms;
  document.getElementById('chkFlash').checked = !!s.flash_on_end;
  document.getElementById('chkRepeat').checked = !!s.sound_repeat;
  document.getElementById('chkCompact').checked = !!s.compact;
  document.getElementById('chkAutoHide').checked = !!s.auto_hide_controls;
  document.getElementById('chkProg').checked = !!s.show_progress;
  document.getElementById('chkTop').checked = !!s.topmost;
  document.getElementById('chkLock').checked = !!s.locked;
  document.getElementById('chkAutoStart').checked = !!s.autostart;
  const lbl = document.getElementById('lblInp');
  if (document.activeElement !== lbl) lbl.value = s.label || '';
  const presets = document.getElementById('presets');
  presets.replaceChildren();
  for (const [name, sec] of (s.presets || [])) {
    const b = document.createElement('button'); b.textContent = name;
    if (s.mode === 'countdown' && s.countdown_sec === sec) b.className = 'on';
    b.onclick = async () => { await post({ type: 'preset', sec }); load(); };
    presets.appendChild(b);
  }
  const sr = document.getElementById('scaleRow'); sr.replaceChildren();
  const st = document.createElement('span'); st.style.color = 'var(--dim)'; st.textContent = '缩放'; sr.appendChild(st);
  for (const sc of (s.scales || [])) {
    const b = document.createElement('button'); b.textContent = Math.round(sc * 100) + '%';
    if (Math.abs((s.scale || 1) - sc) < 0.03) b.className = 'on';
    b.onclick = async () => { await post({ type: 'set_scale', scale: sc }); load(); };
    sr.appendChild(b);
  }
  const op = document.getElementById('opRow'); op.replaceChildren();
  const ot = document.createElement('span'); ot.style.color = 'var(--dim)'; ot.textContent = '透明'; op.appendChild(ot);
  for (const v of (s.opacities || [])) {
    const b = document.createElement('button'); b.textContent = Math.round(v * 100) + '%';
    if (Math.abs((s.opacity || 0.96) - v) < 0.04) b.className = 'on';
    b.onclick = async () => { await post({ type: 'set_opacity', opacity: v }); load(); };
    op.appendChild(b);
  }
  document.getElementById('soundBtn').textContent = s.has_sound_settings ? '倒计时音效设置…' : '试听结束音效';
}
async function load() {
  const j = await (await fetch('/api/state?token=' + encodeURIComponent(TOKEN))).json();
  if (j && j.ok) render(j.state);
}
const bindChk = (id, key) => {
  document.getElementById(id).onchange = async (e) => {
    await post({ type: 'set_pref', key, value: !!e.target.checked });
    load();
  };
};
bindChk('chkOvertime', 'overtime');
bindChk('chkMs', 'show_ms');
bindChk('chkFlash', 'flash_on_end');
bindChk('chkRepeat', 'sound_repeat');
bindChk('chkCompact', 'compact');
bindChk('chkAutoHide', 'auto_hide_controls');
bindChk('chkProg', 'show_progress');
bindChk('chkTop', 'topmost');
bindChk('chkLock', 'locked');
document.getElementById('chkAutoStart').onchange = async (e) => {
  await post({ type: 'set_autostart', value: !!e.target.checked });
  load();
};
document.getElementById('mCountdown').onclick = async () => { await post({ type: 'set_mode', mode: 'countdown' }); load(); };
document.getElementById('mStopwatch').onclick = async () => { await post({ type: 'set_mode', mode: 'stopwatch' }); load(); };
document.getElementById('durBtn').onclick = async () => {
  await post({ type: 'set_duration_text', text: document.getElementById('durInp').value });
  document.getElementById('durInp').value = '';
  load();
};
document.getElementById('lblBtn').onclick = async () => {
  await post({ type: 'set_pref', key: 'label', value: document.getElementById('lblInp').value });
  load();
};
document.querySelectorAll('[data-snap]').forEach(b => {
  b.onclick = () => post({ type: 'snap', where: b.dataset.snap });
});
document.getElementById('soundBtn').onclick = () => post({ type: 'sound' });
document.getElementById('closeTimerBtn').onclick = () => post({ type: 'close_timer' });
document.getElementById('doneBtn').onclick = () => post({ type: 'close_menu' });
load();
</script>
</body>
</html>
"""


class FloatingTimerWindow:
    """零 Tkinter 无边框置顶悬浮计时器（基于 Win32WebViewWindow）。"""

    def __init__(
        self,
        root,
        settings=None,
        data_dir: Callable[[], str] | str | None = None,
        on_closed: Callable[[str], None] | None = None,
        on_open_sound_settings: Callable[[], None] | None = None,
    ):
        from pages import web_modal
        self._web_modal = web_modal
        self._root = root
        self._settings = settings
        self._data_dir = data_dir
        self._on_closed = on_closed
        self._on_open_sound_settings = on_open_sound_settings
        self._closed = False
        self._menu_ctrl = None
        self._repeat_timer = None
        self._repeat_left = 0
        self._prefs_path = self._resolve_prefs_path()
        self.prefs = load_timer_prefs(self._prefs_path)
        self.engine = FloatingTimerEngine(
            mode=self.prefs["mode"],
            countdown_sec=self.prefs["countdown_sec"],
            overtime=self.prefs["overtime"],
        )
        self._flashing = False
        w, h = self._target_size()
        self._ctrl = web_modal.open_custom_window(
            title=tr("悬浮计时器"),
            html_provider=lambda tok: (
                _TIMER_HTML
                .replace("__VARS__", web_modal.theme_css_vars())
                .replace("__TOKEN__", json.dumps(tok))
                .replace("__TOKEN_RAW__", urllib.parse.quote(tok))
            ),
            get_state=self._state,
            handle_action=self._action,
            width=w,
            height=h,
            x=self.prefs.get("x"),
            y=self.prefs.get("y"),
            topmost=bool(self.prefs.get("topmost", True)),
            frameless=True,
            tool_window=True,
            resizable=True,
            alpha=float(self.prefs.get("opacity", 0.96)),
            min_width=132,
            min_height=42,
            on_close=self._finish_close,
            thread_name="oit-floating-timer",
        )

    def _resolve_data_dir(self) -> str:
        base = self._data_dir() if callable(self._data_dir) else self._data_dir
        return str(base) if base else config.app_data_dir()

    def _resolve_prefs_path(self) -> str | None:
        base = self._data_dir() if callable(self._data_dir) else self._data_dir
        if not base:
            return None
        return os.path.join(str(base), "floating_timer.json")

    def _has_hours(self) -> bool:
        return self.engine.countdown_sec >= 3600 or self.engine._raw_elapsed() >= 3600

    def _target_size(self) -> tuple[int, int]:
        s = clamp_scale(self.prefs.get("scale", 1.0))
        has_h = self._has_hours()
        show_ms = bool(self.prefs.get("show_ms"))
        show_prog = bool(self.prefs.get("show_progress", True))
        if self.prefs.get("compact"):
            bw = 216 if has_h else (220 if show_ms else 188)
            bh = 52 if show_prog else 44
            return max(132, int(round(bw * s))), max(42, int(round(bh * s)))
        bw = 290 if has_h else (294 if show_ms else 264)
        bh = 138 if show_prog else 130
        if self.prefs.get("auto_hide_controls"):
            bh -= 28
        return max(180, int(round(bw * s))), max(86, int(round(bh * s)))

    def _relayout(self):
        win = (self._ctrl or {}).get("win")
        if win is not None and not self._closed:
            w, h = self._target_size()
            cx = win.winfo_x() + win.winfo_width() // 2
            cy = win.winfo_y() + win.winfo_height() // 2
            win.move_to(cx - w // 2, cy - h // 2, w, h)

    def _save(self):
        win = (self._ctrl or {}).get("win")
        if win is not None and not self._closed:
            self.prefs["x"] = win.winfo_x()
            self.prefs["y"] = win.winfo_y()
        save_timer_prefs(self._prefs_path, self.prefs)

    def _trigger_sound(self):
        try:
            import sound_effects
            sound_effects.play("FLOATING_TIMER_SOUND", self._resolve_data_dir())
        except Exception:
            pass

    def _stop_alert(self):
        self._flashing = False
        self._repeat_left = 0
        if self._repeat_timer is not None:
            try:
                self._repeat_timer.cancel()
            except Exception:
                pass
            self._repeat_timer = None

    def _schedule_repeat(self):
        if self._closed or self._repeat_left <= 0 or not self.engine.finished:
            self._repeat_timer = None
            return
        def _tick():
            self._repeat_timer = None
            if self._closed or self._repeat_left <= 0 or not self.engine.finished:
                return
            self._repeat_left -= 1
            self._trigger_sound()
            if self._repeat_left > 0:
                self._schedule_repeat()
        t = threading.Timer(2.2, _tick)
        t.daemon = True
        self._repeat_timer = t
        t.start()

    def _is_autostart(self) -> bool:
        try:
            return bool(int(self._settings.value("FLOATING_TIMER_AUTOSTART") or 0)) if self._settings else False
        except Exception:
            return False

    def _set_autostart(self, enabled: bool):
        if self._settings is not None:
            try:
                self._settings.stage("FLOATING_TIMER_AUTOSTART", 1 if enabled else 0)
            except Exception:
                pass

    def _snap_to(self, where: str):
        win = (self._ctrl or {}).get("win")
        if win is None or self._closed:
            return
        sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
        w, h = self._target_size()
        pad = 24
        pos = {
            "top_left": (pad, pad),
            "top_right": (sw - w - pad, pad),
            "bottom_left": (pad, sh - h - pad - 48),
            "bottom_right": (sw - w - pad, sh - h - pad - 48),
            "center": ((sw - w) // 2, (sh - h) // 2),
        }.get(where)
        if pos:
            win.move_to(pos[0], pos[1], w, h)
            self._save()

    def _open_menu(self):
        cur = self._menu_ctrl
        if cur and not cur.get("closed"):
            mw = cur.get("win")
            if mw is not None:
                mw.deiconify()
                mw.lift()
            return

        def _menu_state() -> dict:
            return {
                "pixel": bool(getattr(config, "THEME_PIXEL", False)),
                "mode": self.engine.mode,
                "countdown_sec": self.engine.countdown_sec,
                "overtime": bool(self.prefs.get("overtime")),
                "show_ms": bool(self.prefs.get("show_ms")),
                "flash_on_end": bool(self.prefs.get("flash_on_end", True)),
                "sound_repeat": bool(self.prefs.get("sound_repeat")),
                "compact": bool(self.prefs.get("compact")),
                "auto_hide_controls": bool(self.prefs.get("auto_hide_controls")),
                "show_progress": bool(self.prefs.get("show_progress", True)),
                "topmost": bool(self.prefs.get("topmost", True)),
                "locked": bool(self.prefs.get("locked")),
                "autostart": self._is_autostart(),
                "label": str(self.prefs.get("label") or ""),
                "scale": float(self.prefs.get("scale", 1.0)),
                "opacity": float(self.prefs.get("opacity", 0.96)),
                "presets": [[tr(n), s] for n, s in COUNTDOWN_PRESETS],
                "scales": list(SCALE_PRESETS),
                "opacities": list(OPACITY_PRESETS),
                "has_sound_settings": callable(self._on_open_sound_settings),
            }

        def _menu_action(body: dict, mctrl: dict) -> dict:
            t = str(body.get("type") or "")
            if t == "close_menu":
                mctrl["close"]()
                return {"ok": True}
            if t == "close_timer":
                mctrl["close"]()
                self.close()
                return {"ok": True}
            if t == "sound":
                if callable(self._on_open_sound_settings):
                    mctrl["close"]()
                    self._on_open_sound_settings()
                else:
                    self._trigger_sound()
                return {"ok": True}
            if t == "set_autostart":
                self._set_autostart(bool(body.get("value")))
                return {"ok": True}
            return self._action(body, self._ctrl or mctrl)

        self._menu_ctrl = self._web_modal.open_custom_window(
            title=tr("计时器设置"),
            html_provider=lambda tok: (
                _MENU_HTML
                .replace("__VARS__", self._web_modal.theme_css_vars())
                .replace("__TOKEN__", json.dumps(tok))
                .replace("__TOKEN_RAW__", urllib.parse.quote(tok))
            ),
            get_state=_menu_state,
            handle_action=_menu_action,
            width=430,
            height=540,
            topmost=True,
            resizable=False,
            on_close=lambda: setattr(self, "_menu_ctrl", None),
            thread_name="oit-floating-timer-menu",
        )

    def _state(self) -> dict:
        snap = self.engine.sample()
        if snap.just_finished:
            self._trigger_sound()
            if self.prefs.get("sound_repeat"):
                self._repeat_left = 2
                self._schedule_repeat()
            self._flashing = bool(self.prefs.get("flash_on_end", True))
        if not snap.finished:
            self._flashing = False
        mode_title = tr("倒计时") if snap.mode == "countdown" else tr("正计时")
        if snap.finished and snap.overtime_active:
            mode_title = tr("已超时")
        elif snap.finished:
            mode_title = tr("时间到")
        elif snap.paused:
            mode_title = f"{mode_title} · {tr('暂停')}"
        return {
            "colors": {**COLORS, "dark": bool(config.THEME_DARK)},
            "pixel": bool(getattr(config, "THEME_PIXEL", False)),
            "scale": clamp_scale(self.prefs.get("scale", 1.0)),
            "mode": snap.mode,
            "mode_title": mode_title,
            "running": snap.running,
            "paused": snap.paused,
            "finished": snap.finished,
            "overtime_active": snap.overtime_active,
            "low_time": snap.mode == "countdown" and snap.display_s <= 10.0,
            "flashing": self._flashing,
            "progress": snap.progress,
            "time_text": format_time_text(snap.display_s, show_ms=bool(self.prefs.get("show_ms")), prefix=snap.prefix),
            "label": str(self.prefs.get("label") or "").strip(),
            "compact": bool(self.prefs.get("compact")),
            "locked": bool(self.prefs.get("locked")),
            "show_progress": bool(self.prefs.get("show_progress", True)),
            "auto_hide_controls": bool(self.prefs.get("auto_hide_controls")),
            "topmost": bool(self.prefs.get("topmost", True)),
        }

    def _set_pref(self, key: str, value):
        if key == "topmost":
            self.prefs["topmost"] = bool(value)
            win = (self._ctrl or {}).get("win")
            if win is not None:
                win.set_topmost(self.prefs["topmost"])
        elif key == "overtime":
            self.prefs["overtime"] = bool(value)
            self.engine.set_overtime(self.prefs["overtime"])
        elif key == "flash_on_end":
            self.prefs["flash_on_end"] = bool(value)
            if not value:
                self._flashing = False
        elif key == "sound_repeat":
            self.prefs["sound_repeat"] = bool(value)
            if not value:
                self._repeat_left = 0
        elif key == "label":
            self.prefs["label"] = str(value or "").strip()[:24]
        elif key in ("compact", "auto_hide_controls", "show_progress", "show_ms", "locked"):
            self.prefs[key] = bool(value)
            if key in ("compact", "auto_hide_controls", "show_progress", "show_ms"):
                self._relayout()
        self._save()

    def _action(self, body: dict, ctrl: dict) -> dict:
        t = str(body.get("type") or "")
        win = ctrl.get("win")
        if t == "stop_alert":
            self._stop_alert()
        elif t == "toggle":
            self._stop_alert()
            self.engine.toggle()
        elif t == "reset":
            self._stop_alert()
            self.engine.reset()
        elif t == "switch_mode":
            self._stop_alert()
            nm = "stopwatch" if self.engine.mode == "countdown" else "countdown"
            self.engine.set_mode(nm)
            self.prefs["mode"] = nm
            self._relayout()
            self._save()
        elif t == "set_mode":
            self._stop_alert()
            nm = "stopwatch" if body.get("mode") == "stopwatch" else "countdown"
            self.engine.set_mode(nm)
            self.prefs["mode"] = nm
            self._relayout()
            self._save()
        elif t == "preset":
            self._stop_alert()
            sec = clamp_countdown(body.get("sec") or 1500)
            self.engine.set_countdown(sec, auto_switch=True)
            self.prefs["mode"] = "countdown"
            self.prefs["countdown_sec"] = sec
            self._relayout()
            self._save()
        elif t == "set_duration_text":
            sec = parse_duration_text(body.get("text") or "")
            if sec is not None:
                self._stop_alert()
                self.engine.set_countdown(sec, auto_switch=True)
                self.prefs["mode"] = "countdown"
                self.prefs["countdown_sec"] = sec
                self._relayout()
                self._save()
        elif t == "set_pref":
            self._set_pref(str(body.get("key") or ""), body.get("value"))
        elif t == "set_scale":
            self.prefs["scale"] = clamp_scale(body.get("scale") or 1.0)
            self._relayout()
            self._save()
        elif t == "set_opacity":
            self.prefs["opacity"] = clamp_opacity(body.get("opacity") or 0.96)
            if win is not None:
                win.set_alpha(self.prefs["opacity"])
            self._save()
        elif t == "toggle_topmost":
            self._set_pref("topmost", not bool(self.prefs.get("topmost", True)))
        elif t == "toggle_compact":
            self._set_pref("compact", not bool(self.prefs.get("compact")))
        elif t == "wheel":
            step = 1 if int(body.get("step") or 0) > 0 else -1
            if body.get("ctrl"):
                self.prefs["scale"] = clamp_scale(float(self.prefs.get("scale", 1.0)) + step * 0.1)
                self._relayout()
                self._save()
            elif self.engine.mode == "countdown" and not self.engine.running:
                self.engine.adjust_countdown(step * (10 if body.get("shift") else 60))
                self.prefs["countdown_sec"] = self.engine.countdown_sec
                self._relayout()
                self._save()
        elif t == "snap":
            self._snap_to(str(body.get("where") or ""))
        elif t == "open_menu":
            self._open_menu()
        elif t == "move_by":
            if win is not None and not self.prefs.get("locked"):
                dx = int(round(float(body.get("dx") or 0)))
                dy = int(round(float(body.get("dy") or 0)))
                win.move_to(win.winfo_x() + dx, win.winfo_y() + dy)
        elif t == "save_pos":
            self._save()
        elif t == "close":
            self.close()
        return {"ok": True}

    def apply_theme(self):
        if self._ctrl and callable(self._ctrl.get("notify")):
            self._ctrl["notify"]()
        if self._menu_ctrl and callable(self._menu_ctrl.get("notify")):
            self._menu_ctrl["notify"]()

    def bring_to_front(self):
        win = (self._ctrl or {}).get("win")
        if win is not None:
            win.deiconify()
            win.lift()

    def _finish_close(self):
        if self._closed:
            return
        self._stop_alert()
        self._save()
        self._closed = True
        if self._menu_ctrl and callable(self._menu_ctrl.get("close")):
            try:
                self._menu_ctrl["close"]()
            except Exception:
                pass
        if callable(self._on_closed):
            self._on_closed("timer")

    def close(self):
        if self._closed:
            return
        self._finish_close()
        if self._ctrl and callable(self._ctrl.get("close")):
            self._ctrl["close"]()
