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
  :root { __VARS__ }
  * { box-sizing: border-box; margin: 0; padding: 0; user-select: none; }
  html, body { height: 100%; overflow: hidden; background: var(--card); color: var(--text);
    font-family: "Microsoft YaHei UI", "Segoe UI", system-ui, sans-serif; }
  body { display: flex; flex-direction: column; border: 1px solid var(--border); border-radius: 12px; padding: 10px 12px; gap: 6px; }
  body.compact { padding: 6px 10px; flex-direction: row; align-items: center; gap: 8px; }
  .hdr { display: flex; align-items: center; gap: 6px; font-size: 12px; color: var(--dim); cursor: move; }
  .dot { width: 8px; height: 8px; border-radius: 50%; background: var(--accent); flex-shrink: 0; }
  .dot.run { background: #2e8b57; }
  .dot.done { background: #dc2626; }
  .hdr .sp { flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .icon-btn { border: 0; background: transparent; color: var(--dim); cursor: pointer; font-size: 13px; padding: 1px 5px; border-radius: 5px; }
  .icon-btn:hover { color: var(--text); background: rgba(128,128,128,.16); }
  .time { font-size: 38px; font-weight: 700; text-align: center; letter-spacing: .02em;
    font-variant-numeric: tabular-nums; line-height: 1.1; cursor: pointer; }
  body.compact .time { font-size: 20px; flex: 1; text-align: left; }
  .prog { height: 3px; background: rgba(128,128,128,.22); border-radius: 99px; overflow: hidden; }
  body.compact .prog, body.compact .hdr, body.compact .dock, body.compact .chips { display: none; }
  .prog-fill { height: 100%; background: var(--accent); width: 100%; transition: width 120ms linear; }
  .dock { display: flex; gap: 6px; }
  .dock button { flex: 1; border: 1px solid var(--border); background: var(--bg); color: var(--text);
    border-radius: 7px; padding: 5px 6px; font: inherit; font-size: 12px; cursor: pointer; }
  .dock button.primary { background: var(--accent-fill); border-color: var(--accent-fill); color: var(--on-accent); font-weight: 600; }
  .chips { display: flex; gap: 4px; flex-wrap: wrap; justify-content: center; }
  .chip { border: 1px solid var(--border); background: transparent; color: var(--dim);
    border-radius: 99px; padding: 2px 7px; font-size: 11px; cursor: pointer; }
  .chip:hover { color: var(--text); border-color: var(--accent); }
  .compact-btns { display: none; gap: 2px; }
  body.compact .compact-btns { display: flex; }
  .flash { animation: blink 600ms infinite alternate; }
  @keyframes blink { from { border-color: var(--border); } to { border-color: #dc2626; } }
</style>
</head>
<body>
  <div class="hdr" id="dragHdr">
    <span id="dot" class="dot"></span>
    <span id="modeLbl" class="sp">倒计时</span>
    <button class="icon-btn" id="compactBtn" title="精简">▫</button>
    <button class="icon-btn" id="closeBtn" title="关闭">×</button>
  </div>
  <div id="time" class="time">25:00</div>
  <div id="cBtns" class="compact-btns">
    <button class="icon-btn" id="cToggle">▶</button>
    <button class="icon-btn" id="cExpand">□</button>
    <button class="icon-btn" id="cClose">×</button>
  </div>
  <div class="prog"><div id="progFill" class="prog-fill"></div></div>
  <div class="dock">
    <button class="primary" id="toggleBtn">开始</button>
    <button id="resetBtn">重置</button>
    <button id="modeBtn">正计时</button>
    <button id="topBtn">置顶</button>
  </div>
  <div class="chips" id="chips"></div>
<script>
const TOKEN = __TOKEN__;
let dragging = false, sx = 0, sy = 0;
async function post(b) {
  await fetch('/api/action?token=' + encodeURIComponent(TOKEN), {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(b)
  });
}
function render(s) {
  document.body.classList.toggle('compact', !!s.compact);
  document.body.classList.toggle('flash', !!s.flashing);
  const dot = document.getElementById('dot');
  dot.className = 'dot' + (s.finished ? ' done' : (s.running ? ' run' : ''));
  document.getElementById('modeLbl').textContent = (s.label ? s.label + ' · ' : '') + (s.mode === 'countdown' ? '倒计时' : '正计时');
  document.getElementById('time').textContent = s.time_text || '00:00';
  document.getElementById('progFill').style.width = Math.max(0, Math.min(100, (s.progress || 0) * 100)) + '%';
  document.getElementById('toggleBtn').textContent = s.running ? '暂停' : '开始';
  document.getElementById('cToggle').textContent = s.running ? '⏸' : '▶';
  document.getElementById('modeBtn').textContent = s.mode === 'countdown' ? '正计时' : '倒计时';
  document.getElementById('topBtn').textContent = s.topmost ? '取消置顶' : '置顶';
  const chips = document.getElementById('chips');
  if (!chips.childElementCount) {
    for (const [lab, sec] of (s.chips || [])) {
      const b = document.createElement('button'); b.className = 'chip'; b.textContent = lab;
      b.onclick = () => post({ type: 'preset', sec });
      chips.appendChild(b);
    }
  }
}
async function poll() {
  try {
    const j = await (await fetch('/api/state?token=' + encodeURIComponent(TOKEN))).json();
    if (j && j.ok) render(j.state);
  } catch (_) {}
}
const hdr = document.getElementById('dragHdr');
hdr.onpointerdown = (e) => {
  if (e.target.tagName === 'BUTTON') return;
  dragging = true; sx = e.screenX; sy = e.screenY; hdr.setPointerCapture(e.pointerId);
};
hdr.onpointermove = (e) => {
  if (!dragging) return;
  const dx = e.screenX - sx, dy = e.screenY - sy;
  if (dx || dy) { sx = e.screenX; sy = e.screenY; post({ type: 'move_by', dx, dy }); }
};
hdr.onpointerup = () => { dragging = false; };
document.getElementById('time').onclick = () => post({ type: 'toggle' });
document.getElementById('toggleBtn').onclick = () => post({ type: 'toggle' });
document.getElementById('cToggle').onclick = () => post({ type: 'toggle' });
document.getElementById('resetBtn').onclick = () => post({ type: 'reset' });
document.getElementById('modeBtn').onclick = () => post({ type: 'switch_mode' });
document.getElementById('topBtn').onclick = () => post({ type: 'toggle_topmost' });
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
            html_provider=lambda tok: _TIMER_HTML.replace("__VARS__", web_modal.theme_css_vars()).replace("__TOKEN__", json.dumps(tok)),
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
            min_width=150,
            min_height=46,
            on_close=self._finish_close,
            thread_name="oit-floating-timer",
        )

    def _resolve_prefs_path(self) -> str | None:
        base = self._data_dir() if callable(self._data_dir) else self._data_dir
        if not base:
            return None
        return os.path.join(str(base), "floating_timer.json")

    def _target_size(self) -> tuple[int, int]:
        s = clamp_scale(self.prefs.get("scale", 1.0))
        if self.prefs.get("compact"):
            return int(round(190 * s)), int(round(52 * s))
        return int(round(290 * s)), int(round(186 * s))

    def _save(self):
        win = (self._ctrl or {}).get("win")
        if win is not None and not self._closed:
            self.prefs["x"] = win.winfo_x()
            self.prefs["y"] = win.winfo_y()
        save_timer_prefs(self._prefs_path, self.prefs)

    def _state(self) -> dict:
        snap = self.engine.sample()
        if snap.just_finished:
            self._flashing = bool(self.prefs.get("flash_on_end", True))
            try:
                if self._settings is not None and hasattr(self._settings, "play_chime"):
                    self._settings.play_chime()
            except Exception:
                pass
        if not snap.finished:
            self._flashing = False
        return {
            "mode": snap.mode,
            "running": snap.running,
            "finished": snap.finished,
            "flashing": self._flashing,
            "progress": snap.progress,
            "time_text": format_time_text(snap.display_s, show_ms=bool(self.prefs.get("show_ms")), prefix=snap.prefix),
            "label": self.prefs.get("label", ""),
            "compact": bool(self.prefs.get("compact")),
            "topmost": bool(self.prefs.get("topmost", True)),
            "chips": list(COUNTDOWN_CHIPS),
        }

    def _action(self, body: dict, ctrl: dict) -> dict:
        t = str(body.get("type") or "")
        win = ctrl.get("win")
        if t == "toggle":
            self.engine.toggle()
        elif t == "reset":
            self.engine.reset()
            self._flashing = False
        elif t == "switch_mode":
            nm = "stopwatch" if self.engine.mode == "countdown" else "countdown"
            self.engine.set_mode(nm)
            self.prefs["mode"] = nm
            self._save()
        elif t == "preset":
            sec = clamp_countdown(body.get("sec") or 1500)
            self.engine.set_countdown(sec, auto_switch=True)
            self.prefs["mode"] = "countdown"
            self.prefs["countdown_sec"] = sec
            self._save()
        elif t == "toggle_topmost":
            self.prefs["topmost"] = not bool(self.prefs.get("topmost", True))
            if win is not None:
                win.set_topmost(self.prefs["topmost"])
            self._save()
        elif t == "toggle_compact":
            self.prefs["compact"] = not bool(self.prefs.get("compact"))
            if win is not None:
                w, h = self._target_size()
                win.move_to(win.winfo_x(), win.winfo_y(), w, h)
            self._save()
        elif t == "move_by":
            if win is not None and not self.prefs.get("locked"):
                dx = int(round(float(body.get("dx") or 0)))
                dy = int(round(float(body.get("dy") or 0)))
                win.move_to(win.winfo_x() + dx, win.winfo_y() + dy)
        elif t == "close":
            self.close()
        return {"ok": True}

    def apply_theme(self):
        if self._ctrl and callable(self._ctrl.get("notify")):
            self._ctrl["notify"]()

    def bring_to_front(self):
        win = (self._ctrl or {}).get("win")
        if win is not None:
            win.deiconify()
            win.lift()

    def _finish_close(self):
        if self._closed:
            return
        self._save()
        self._closed = True
        if callable(self._on_closed):
            self._on_closed("timer")

    def close(self):
        if self._closed:
            return
        self._finish_close()
        if self._ctrl and callable(self._ctrl.get("close")):
            self._ctrl["close"]()
