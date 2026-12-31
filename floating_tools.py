# -*- coding: utf-8 -*-
"""悬浮工具箱：全局快捷键呼出选择面板、内置小工具（如计时器）与纯网页悬浮窗、拖拽定尺寸。"""

from __future__ import annotations

import ctypes
import sys
import threading
import time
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
        id="orchestra",
        name="Orchestra",
        desc="打开工作流画布",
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

    def __init__(self, root, hotkey: str, on_trigger: Callable[[], None], poll_ms: int = 35):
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
                        except Exception:
                            break
                elif not paused and vks:
                    pressed = {vk for vk in vks if get_key(vk) & 0x8000}
                    if detector.update(pressed):
                        try:
                            self._root.after(0, self._on_trigger)
                        except Exception:
                            break
                time.sleep(self._poll_s)
        finally:
            if registered:
                try:
                    unreg_hk(None, self._HOTKEY_ID)
                except Exception:
                    pass




_PICKER_HTML = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<title>悬浮工具箱</title>
<style>
  @font-face {
    font-family: "OITUnifont";
    src: url("/fonts/unifont.ttf?token=__TOKEN_RAW__") format("truetype");
    font-display: swap;
  }
  :root { __VARS__ }
  html[data-pixel="1"], html[data-pixel="1"] body, html[data-pixel="1"] button {
    font-family: "OITUnifont", "Unifont", monospace !important;
    -webkit-font-smoothing: none;
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body { height: 100%; background: var(--card); color: var(--text);
    font-family: "Microsoft YaHei UI", "Segoe UI", system-ui, sans-serif; font-size: 13px; }
  body { display: flex; flex-direction: column; padding: 14px; gap: 8px; }
  .head { font-size: 14px; font-weight: 700; display: flex; justify-content: space-between; align-items: center; }
  .item { border: 1px solid var(--border); background: var(--bg); border-radius: 9px; padding: 10px 12px;
    cursor: pointer; display: flex; flex-direction: column; gap: 3px; }
  .item:hover { border-color: var(--accent); }
  .row { display: flex; justify-content: space-between; align-items: center; font-weight: 600; }
  .badge { font-size: 11px; color: var(--accent); border: 1px solid var(--border); border-radius: 99px; padding: 1px 7px; }
  .desc { font-size: 12px; color: var(--dim); }
  button.x { border: 0; background: transparent; color: var(--dim); cursor: pointer; font-size: 16px; }
</style>
</head>
<body>
  <div class="head"><span>悬浮工具箱</span><button class="x" id="xBtn">×</button></div>
  <div id="list" style="display:flex;flex-direction:column;gap:8px"></div>
<script>
const TOKEN = __TOKEN__;
async function post(b) {
  await fetch('/api/action?token=' + encodeURIComponent(TOKEN), {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(b)
  });
}
fetch('/api/state?token=' + encodeURIComponent(TOKEN)).then(r => r.json()).then(j => {
  if (!j || !j.ok) return;
  document.documentElement.dataset.pixel = j.state.pixel ? '1' : '0';
  const list = document.getElementById('list');
  for (const t of (j.state.tools || [])) {
    const d = document.createElement('div'); d.className = 'item';
    d.onclick = () => post({ type: 'pick', id: t.id });
    d.innerHTML = `<div class="row"><span>${t.name}</span><span class="badge">${t.badge || ''}</span></div><div class="desc">${t.desc || ''}</div>`;
    list.appendChild(d);
  }
});
document.getElementById('xBtn').onclick = () => post({ type: 'close' });
</script>
</body>
</html>
"""


class FloatingToolPicker:
    def __init__(self, _root, tools: list[FloatingTool], on_select: Callable[[FloatingTool], None],
                 on_closed: Callable[[], None] | None = None):
        from pages import web_modal
        import urllib.parse
        self._closed = False
        self._on_closed = on_closed
        self._tools = list(tools)
        def _action(body: dict, _ctrl: dict):
            t = str(body.get("type") or "")
            if t == "pick":
                tid = str(body.get("id") or "")
                tool = next((x for x in self._tools if x.id == tid), None)
                self.close()
                if tool is not None:
                    on_select(tool)
            elif t == "close":
                self.close()
            return {"ok": True}
        self._ctrl = web_modal.open_custom_window(
            title=tr("悬浮工具箱"),
            html_provider=lambda tok: (
                _PICKER_HTML
                .replace("__VARS__", web_modal.theme_css_vars())
                .replace("__TOKEN__", __import__("json").dumps(tok))
                .replace("__TOKEN_RAW__", urllib.parse.quote(tok))
            ),
            get_state=lambda: {
                "pixel": bool(getattr(config, "THEME_PIXEL", False)),
                "tools": [{"id": t.id, "name": t.name, "badge": t.badge, "desc": t.desc} for t in self._tools],
            },
            handle_action=_action,
            width=360,
            height=max(200, 90 + len(self._tools) * 76),
            topmost=True,
            resizable=False,
            on_close=self._finish_close,
            thread_name="oit-floating-picker",
        )

    def is_alive(self) -> bool:
        return not self._closed and not bool((self._ctrl or {}).get("closed"))

    def bring_to_front(self):
        win = (self._ctrl or {}).get("win")
        if win is not None:
            win.deiconify()
            win.lift()

    def _finish_close(self):
        if self._closed:
            return
        self._closed = True
        if callable(self._on_closed):
            self._on_closed()

    def close(self):
        if self._closed:
            return
        self._finish_close()
        if self._ctrl and callable(self._ctrl.get("close")):
            self._ctrl["close"]()


class FloatingWebWindow:
    """独立外网悬浮网页窗（原生 Win32WebViewWindow + 系统代理隔离 profile）。"""

    def __init__(self, _root, tool: FloatingTool, width: int, height: int,
                 on_closed: Callable[[str], None] | None = None):
        from win32_shell import Win32WebViewWindow
        self.tool = tool
        self._on_closed = on_closed
        self._closed = False
        self._win = None
        w = max(WIDTH_MIN, min(WIDTH_MAX, int(width)))
        h = max(HEIGHT_MIN, min(HEIGHT_MAX, int(height)))

        def _run():
            win = Win32WebViewWindow(
                title=tool.name,
                width=w,
                height=h,
                topmost=True,
                resizable=True,
                use_system_proxy=True,
                allow_context_menu=True,
                on_close=self._finish_close,
            )
            self._win = win
            win.navigate(tool.url)
            win.run()

        threading.Thread(target=_run, daemon=True, name=f"oit-float-{tool.id}").start()

    def apply_theme(self):
        if self._win is not None:
            self._win.apply_titlebar_theme()

    def bring_to_front(self):
        if self._win is not None:
            self._win.deiconify()
            self._win.lift()

    def _finish_close(self):
        if self._closed:
            return
        self._closed = True
        if callable(self._on_closed):
            self._on_closed(self.tool.id)

    def close(self):
        if self._closed:
            return
        self._finish_close()
        if self._win is not None:
            self._win.destroy()


class FloatingSizeDialog:
    def __init__(self, _root, width: int, height: int, on_save: Callable[[int, int], None],
                 on_closed: Callable[[], None] | None = None):
        from pages import web_modal
        self._closed = False
        self._on_closed = on_closed
        self._on_save = on_save
        self._ctrl = None

        def _done(vals: dict | None):
            self._closed = True
            if vals:
                nw = max(WIDTH_MIN, min(WIDTH_MAX, int(vals.get("w") or width)))
                nh = max(HEIGHT_MIN, min(HEIGHT_MAX, int(vals.get("h") or height)))
                self._on_save(nw, nh)
            if callable(self._on_closed):
                self._on_closed()

        web_modal.run_form_modal(
            title=tr("悬浮窗默认大小"),
            fields=[
                {"key": "w", "label": tr("默认宽度 ({a} ~ {b})", a=WIDTH_MIN, b=WIDTH_MAX), "type": "number", "value": int(width), "min": WIDTH_MIN, "max": WIDTH_MAX},
                {"key": "h", "label": tr("默认高度 ({a} ~ {b})", a=HEIGHT_MIN, b=HEIGHT_MAX), "type": "number", "value": int(height), "min": HEIGHT_MIN, "max": HEIGHT_MAX},
            ],
            ok_text=tr("保存"),
            width=360,
            height=290,
            topmost=True,
            block=False,
            on_done=_done,
        )

    def bring_to_front(self):
        return None

    def close(self):
        self._closed = True


class FloatingToolManager:
    """统一管理全局快捷键、选择面板、已打开的内置小工具 / 网页悬浮窗以及默认尺寸设置。"""

    def __init__(
        self,
        root,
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
        if self._picker is not None and self._picker.is_alive():
            self._picker.bring_to_front()
            return
        self._picker = FloatingToolPicker(
            self.root,
            self.tools,
            on_select=lambda tool: self.open_tool(tool.id),
            on_closed=lambda: setattr(self, "_picker", None),
        )

    def open_tool(self, tool_id: str):
        existing = self._windows.get(tool_id)
        if existing is not None and not existing._closed:
            existing.bring_to_front()
            return existing
        tool = next((t for t in self.tools if t.id == tool_id), None)
        if tool is None:
            return None
        if tool.id == "orchestra" and tool.kind == "builtin":
            # 独立进程负责单实例唤回与托盘生命周期，不作为网页浮窗管理。
            import subprocess
            from pathlib import Path
            from registration import pythonw_of
            home = Path(__file__).resolve().parent
            entry = home / "Orchestra.pyw"
            try:
                if not entry.is_file():
                    raise FileNotFoundError(str(entry))
                return subprocess.Popen([pythonw_of(sys.executable), str(entry)], cwd=home)
            except OSError as exc:
                from win32_dialogs import msg_error
                msg_error(f"无法启动 Orchestra：{exc}", "Orchestra", parent=self.root)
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
            self._size_dialog.bring_to_front()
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
