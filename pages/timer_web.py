# -*- coding: utf-8 -*-
"""⏱ Focus Timer 原生 WebView2 页面（与沟通页同款本地 HTTP + SSE 架构，零 Tk 残留）。"""

import json
import urllib.parse
from typing import Callable

import config
from config import COLORS
from i18n import tr
from .webview2_host import LocalWebServer, WebHostBase, call_on_ui


class _StateProxy:
    """轻量状态代理：替代旧 Tk 控件接收 app_timer / app_break / app_daily 的更新并自动推送到 WebView2。"""

    def __init__(self, on_change: Callable[[], None], **initial):
        self._on_change = on_change
        self._props: dict = dict(initial)
        self._manager: str = initial.pop("_manager", "")
        self._items: dict[int, dict] = {}
        self._next_item = 1

    def configure(self, **kw):
        changed = False
        for k, v in kw.items():
            if self._props.get(k) != v:
                self._props[k] = v
                changed = True
        if changed:
            self._on_change()

    config = configure

    def cget(self, key: str):
        return self._props.get(key, "")

    def __getitem__(self, key: str):
        return self.cget(key)

    def __setitem__(self, key: str, value):
        self.configure(**{key: value})

    def winfo_exists(self) -> bool:
        return True

    def winfo_manager(self) -> str:
        return self._manager

    def winfo_ismapped(self) -> bool:
        return bool(self._manager)

    def pack(self, **_kw):
        if self._manager != "pack":
            self._manager = "pack"
            self._on_change()

    def pack_forget(self):
        if self._manager:
            self._manager = ""
            self._on_change()

    def place(self, **_kw):
        if self._manager != "place":
            self._manager = "place"
            self._on_change()

    def place_forget(self):
        if self._manager:
            self._manager = ""
            self._on_change()

    def lift(self):
        return

    def bind(self, *_args, **_kw):
        return ""

    # Canvas 兼容接口（供 _set_dot 使用）
    def create_oval(self, *_args, **kw) -> int:
        iid = self._next_item
        self._next_item += 1
        self._items[iid] = dict(kw)
        self._on_change()
        return iid

    def itemconfig(self, iid: int, **kw):
        item = self._items.setdefault(iid, {})
        changed = False
        for k, v in kw.items():
            if item.get(k) != v:
                item[k] = v
                changed = True
        if changed:
            self._on_change()

    def item_prop(self, iid: int, key: str, default=""):
        return (self._items.get(iid) or {}).get(key, default)

    @property
    def disabled(self) -> bool:
        st = str(self._props.get("state") or "")
        return st == "disabled"


class TimerPage(WebHostBase):
    """独立计时器页面控制器（零 Tkinter，供统一 WebView2 外壳挂载）。"""

    def __init__(self, master, app):
        super().__init__(master)
        self.app = app
        self._visible = False
        self._web_server: LocalWebServer | None = None
        self._notify_job = None
        self._init_proxies()
        self._build_webview()

    def _init_proxies(self):
        app = self.app
        cb = self._schedule_notify
        app.dot_canvas = _StateProxy(cb)
        app.dot_id = app.dot_canvas.create_oval(1, 1, 11, 11, fill=COLORS["text_dim"], outline="")
        app.lbl_status = _StateProxy(cb, text=tr("准备就绪"), fg=COLORS["text_dim"])
        app.lbl_time = _StateProxy(cb, text="0.00 min")
        app.lbl_sub = _StateProxy(cb, text=app._idle_sub_text())
        app.lbl_today = _StateProxy(cb, text=tr("今日: {h:.1f} h").format(h=0.0))
        app.lbl_peers = _StateProxy(cb, text="", fg=COLORS["text_dim"])
        app.btn_action = _StateProxy(cb, text=tr("▶  开始专注"), state="!disabled", _manager="pack")
        app.btn_break = _StateProxy(cb, text=tr("☕  开始休息"), state="disabled", _manager="pack")
        app.btn_pause = _StateProxy(cb, text=tr("⏸  暂停专注"), state="disabled", _manager="pack")
        app.btn_sleep = _StateProxy(cb, text=tr("😴  睡眠"), state="!disabled", _manager="pack")
        app.btn_prestart = _StateProxy(cb, text=tr("⏩  提前启动"), state="!disabled", _manager="")
        app.btn_outing = _StateProxy(cb, text=tr("🚪  外出"), state="!disabled", _manager="pack")
        app.lbl_bonus = _StateProxy(cb, text="", _manager="")
        app._bonus_show(app._bonus_idle_text())
        app._sync_timer_buttons()
        app._sync_bonus_button()
        app._set_dot(COLORS["text_dim"])

    def _build_webview(self):
        self._web_server = LocalWebServer(
            html_provider=lambda tok: _TIMER_HTML.replace("__TOKEN__", json.dumps(tok)).replace("__TOKEN_RAW__", urllib.parse.quote(tok)),
            get_state=lambda: self._call_on_ui(self._build_web_state),
            handle_action=lambda body: self._call_on_ui(lambda: self._handle_web_action(body)),
            thread_name="oit-timer-web",
        )

    def _schedule_notify(self):
        if self._destroyed or self._web_server is None:
            return
        if self._notify_job is not None:
            return
        try:
            self._notify_job = self.after(16, self._flush_notify)
        except Exception:
            self._notify_job = None

    def _flush_notify(self):
        self._notify_job = None
        if not self._destroyed and self._web_server is not None:
            self._web_server.notify("update")

    def show(self):
        self._visible = True
        if self._web_server is not None:
            self._web_server.start()
            self._web_server.notify("update")

    def hide(self):
        self._visible = False

    def destroy(self):
        if self._destroyed:
            return
        self._destroyed = True
        self._visible = False
        if self._notify_job:
            try:
                self.after_cancel(self._notify_job)
            except Exception:
                pass
            self._notify_job = None
        if self._web_server is not None:
            try:
                self._web_server.stop()
            except Exception:
                pass
        super().destroy()

    def _on_destroy(self, _event=None):
        self.destroy()

    def _call_on_ui(self, fn):
        return call_on_ui(self, self, fn)

    def _build_web_state(self) -> dict:
        app = self.app
        dot_color = app.dot_canvas.item_prop(app.dot_id, "fill", COLORS["text_dim"])
        peers_fg = str(app.lbl_peers.cget("fg") or COLORS["text_dim"])
        outing = app.behavior.active()
        is_running = app.state == config.RUNNING
        is_break = app.state == config.ON_BREAK
        is_ready_break = app.state == config.READY_BREAK
        is_paused = is_running and getattr(app, "_pause_mono", None) is not None
        is_idle = outing is None and not is_running and not is_break and not is_ready_break
        break_locked = bool(app._break_locked()) if is_break else False
        status_txt = str(app.lbl_status.cget("text") or "")
        peers_warn = peers_fg == COLORS.get("warn")
        if "超时" in status_txt or "超额" in status_txt or dot_color == COLORS.get("danger"):
            phase = "over"
        elif peers_warn or "警告" in status_txt or dot_color == COLORS.get("warn") and not is_break:
            phase = "warn"
        elif outing is not None:
            phase = "free"
        elif is_break or is_ready_break:
            phase = "break"
        elif is_paused:
            phase = "idle"
        elif is_running:
            phase = "study"
        else:
            phase = "idle"
        return {
            "colors": config.web_theme_payload("timer"),
            "title": tr("⏱  Focus Timer"),
            "phase": phase,
            "dot_color": dot_color,
            "status": str(app.lbl_status.cget("text") or ""),
            "time_text": str(app.lbl_time.cget("text") or "0.00 min"),
            "sub_text": str(app.lbl_sub.cget("text") or ""),
            "today_text": str(app.lbl_today.cget("text") or ""),
            "peers_text": str(app.lbl_peers.cget("text") or ""),
            "peers_warn": peers_fg == COLORS.get("warn"),
            "bonus": {
                "visible": bool(app.lbl_bonus.winfo_manager() == "place"),
                "text": str(app.lbl_bonus.cget("text") or ""),
            },
            "primary": ("btnOuting" if outing is not None else "btnBreak" if is_break
                        else "btnPause" if is_running and getattr(app, "_pause_mono", None) is not None
                        else "btnAction"),
            "buttons": {
                "action": {
                    "text": str(app.btn_action.cget("text") or ""),
                    "disabled": app.btn_action.disabled,
                    "visible": outing is None and (is_running or is_ready_break or is_idle or (is_break and not break_locked)),
                },
                "break": {
                    "text": tr("■  结束休息") if is_break else str(app.btn_break.cget("text") or ""),
                    "disabled": app.btn_break.disabled,
                    "visible": outing is None and ((is_break and not break_locked) or (is_idle and app.break_carry > 0)),
                },
                "pause": {
                    "text": str(app.btn_pause.cget("text") or ""),
                    "disabled": app.btn_pause.disabled,
                    "visible": outing is None and is_running,
                },
                "sleep": {
                    "text": str(app.btn_sleep.cget("text") or ""),
                    "disabled": app.btn_sleep.disabled,
                    "visible": is_idle and not app.contract.active,
                },
                "prestart": {
                    "text": str(app.btn_prestart.cget("text") or ""),
                    "disabled": app.btn_prestart.disabled,
                    "visible": app.btn_prestart.winfo_ismapped() and is_running,
                },
                "outing": {
                    "text": str(app.btn_outing.cget("text") or ""),
                    "disabled": app.btn_outing.disabled,
                    "visible": outing is not None or is_idle,
                },
            },
        }

    def _handle_web_action(self, body: dict) -> dict:
        atype = str(body.get("type") or "")
        app = self.app
        mapping = {
            "action": app.on_action,
            "break": app.on_break_button,
            "pause": app.toggle_focus_pause,
            "sleep": app._sleep_click,
            "prestart": app._prestart_click,
            "outing": app._outing_click,
            "bonus": app._on_bonus_click,
        }
        fn = mapping.get(atype)
        if fn is None:
            return {"ok": False, "error": f"unknown_action:{atype}"}
        self.after(0, fn)
        return {"ok": True}


from themes.serene_web import CSS as SERENE_CSS

_TIMER_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>OIT Timer</title>
<style>
  @font-face { font-family: "OITUnifont"; src: url("/fonts/unifont.ttf?token=__TOKEN_RAW__") format("truetype"); font-display: swap; }
  html[data-pixel="1"], html[data-pixel="1"] body, html[data-pixel="1"] button, html[data-pixel="1"] input, html[data-pixel="1"] select, html[data-pixel="1"] textarea {
    font-family: "OITUnifont", "Unifont", monospace !important;
    -webkit-font-smoothing: none;
  }
  :root {
    /* 默认采用暖纸深森绿中性色板；运行时由 applyColors(s.colors) 动态覆写适配所有主题 */
    --bg: #f5f4ed;
    --bg-card: #fffef9;
    --border: #d8ded0;
    --text: #1f302b;
    --text-dim: #526459;
    --accent: #365344;
    --accent-hover: #243d33;
    --accent-fill: #243d33;
    --on-accent-fill: #fffdf3;
    --warn: #9a6b1d;
    --danger: #a63a2a;
    --success: #2e6b43;
    --surface-soft: color-mix(in srgb, var(--text) 4%, var(--bg-card));
    --line-soft: color-mix(in srgb, var(--border) 72%, var(--text) 14%);
    --card-border: color-mix(in srgb, var(--border) 82%, var(--text) 10%);
    --accent-soft: color-mix(in srgb, var(--accent) 11%, transparent);
    --accent-line: color-mix(in srgb, var(--accent) 32%, transparent);
    --shadow-card: 0 8px 28px color-mix(in srgb, var(--text) 6%, transparent), 0 1px 2px color-mix(in srgb, var(--text) 4%, transparent);
    --shadow-btn: 0 6px 18px color-mix(in srgb, var(--accent-fill) 24%, transparent);
    color-scheme: light;
  }
  :root[data-theme="dark"] {
    color-scheme: dark;
    --surface-soft: color-mix(in srgb, var(--text) 6%, var(--bg-card));
    --line-soft: color-mix(in srgb, var(--border) 75%, var(--text) 18%);
    --card-border: color-mix(in srgb, var(--border) 72%, var(--text) 16%);
    --accent-soft: color-mix(in srgb, var(--accent) 14%, transparent);
    --accent-line: color-mix(in srgb, var(--accent) 36%, transparent);
    --shadow-card: none;
    --shadow-btn: none;
  }
  * { box-sizing: border-box; }
  html, body {
    margin: 0; padding: 0; width: 100%; height: 100%;
    overflow: hidden;
    background: var(--bg);
    color: var(--text);
    font-family: "Inter", "Microsoft YaHei UI", "Segoe UI", system-ui, -apple-system, sans-serif;
    font-size: 13.5px;
    user-select: none;
    -webkit-font-smoothing: antialiased;
  }
  .app {
    display: flex; flex-direction: column;
    width: 100%; height: 100%;
    padding: clamp(18px, 3vh, 28px) clamp(22px, 4vw, 40px) clamp(16px, 2.5vh, 24px);
    gap: 0;
  }
  .hdr {
    display: flex; align-items: center; justify-content: space-between;
    min-height: 36px;
    padding-bottom: 12px;
    border-bottom: 1px solid var(--line-soft);
    flex-shrink: 0;
  }
  .hdr-title {
    font-size: 15px; font-weight: 650; letter-spacing: 0.02em;
    color: var(--text);
  }
  .bonus-btn {
    background: transparent;
    border: 1px solid transparent;
    color: var(--text-dim); opacity: 0.72;
    font-size: 12px; cursor: pointer; font-family: inherit;
    padding: 5px 10px; border-radius: 999px;
    transition: opacity .15s, background .15s, border-color .15s, color .15s;
  }
  .bonus-btn:hover {
    opacity: 1;
    color: var(--text);
    background: var(--surface-soft);
    border-color: var(--line-soft);
  }
  .stage {
    flex: 1; min-height: 0;
    display: flex; flex-direction: column;
    align-items: center; justify-content: safe center; overflow-y:auto;
    gap: clamp(18px, 3vh, 26px);
    padding: 12px 0;
  }
  .card {
    width: min(100%, 540px);
    background: var(--bg-card);
    border: 1px solid var(--card-border);
    border-radius: 20px;
    padding: clamp(26px, 4.5vh, 40px) clamp(24px, 4vw, 40px) clamp(22px, 3.5vh, 30px);
    display: flex; flex-direction: column; align-items: center; text-align: center;
    gap: 10px;
    box-shadow: var(--shadow-card);
  }
  .status-row {
    display: inline-flex; align-items: center; gap: 8px;
    padding: 5px 14px;
    border-radius: 999px;
    background: var(--surface-soft);
    border: 1px solid var(--line-soft);
    font-size: 12.5px; font-weight: 550; letter-spacing: 0.02em;
    color: var(--text-dim);
    min-height: 28px;
  }
  .status-dot {
    width: 8px; height: 8px; border-radius: 50%; flex-shrink: 0;
    transition: background .2s, box-shadow .2s;
  }
  .big-time {
    font-size: clamp(44px, 7.5vw, 66px);
    font-weight: 600;
    line-height: 1.08;
    letter-spacing: -0.025em;
    font-variant-numeric: tabular-nums;
    color: var(--text);
    margin: 6px 0 2px;
  }
  .sub-text {
    color: var(--text-dim); font-size: 13.5px; line-height: 1.6;
    white-space: pre-wrap; min-height: 21px;
    max-width: 42ch;
  }
  .meta-stack {
    width: 100%;
    display: flex; flex-direction: column; align-items: center; gap: 8px;
    margin-top: 8px;
    padding-top: 14px;
    border-top: 1px solid var(--line-soft);
  }
  .stats-row {
    display: flex; align-items: center; justify-content: center; gap: 16px;
  }
  .today-text {
    display: inline-flex; align-items: center;
    padding: 3px 12px;
    border-radius: 999px;
    background: var(--accent-soft);
    border: 1px solid var(--accent-line);
    color: var(--accent);
    font-weight: 600; font-size: 12.5px;
    font-variant-numeric: tabular-nums;
  }
  .peers-text {
    width: 100%;
    color: var(--text-dim); font-size: 12px; line-height: 1.55;
    white-space: pre-wrap;
    padding: 6px 12px;
    border-radius: 10px;
    background: var(--surface-soft);
    border: 1px solid var(--line-soft);
  }
  .peers-text.warn {
    color: var(--warn);
    border-color: color-mix(in srgb, var(--warn) 38%, transparent);
    background: color-mix(in srgb, var(--warn) 10%, transparent);
  }
  .stage > * { flex-shrink:0; }
  .btn-area {
    width: min(100%, 540px);
    display: flex; flex-direction: column; align-items: center; gap: 12px;
  }
  .btn-row {
    display: flex; flex-wrap: wrap; align-items: center; justify-content: center; gap: 10px;
  }
  #btnMore { padding:6px 14px; font-size:14px; }
  #moreActions:not(.hidden) { display:flex; justify-content:center; flex-wrap:wrap; gap:8px; }
  .btn-row-secondary {
    gap: 8px;
  }
  .btn {
    appearance: none;
    border: 1px solid var(--card-border);
    background: var(--bg-card);
    color: var(--text);
    padding: 9px 18px;
    border-radius: 12px;
    font-size: 13.5px; font-weight: 500;
    font-family: inherit; cursor: pointer;
    transition: background .14s, border-color .14s, color .14s, transform .08s, box-shadow .14s;
    white-space: nowrap;
  }
  .btn:hover:not(:disabled) {
    border-color: var(--accent-line);
    background: var(--surface-soft);
  }
  .btn:active:not(:disabled) { transform: translateY(1px); }
  .btn:focus-visible {
    outline: none;
    box-shadow: 0 0 0 3px var(--accent-soft);
    border-color: var(--accent);
  }
  .btn:disabled { opacity: 0.38; cursor: not-allowed; }
  .btn-accent {
    background: var(--accent-fill);
    color: var(--on-accent-fill);
    border-color: var(--accent-fill);
    padding: 10px 26px;
    font-size: 14px; font-weight: 650;
    box-shadow: var(--shadow-btn);
  }
  .btn-accent:hover:not(:disabled) {
    background: var(--accent-fill);
    border-color: var(--accent-fill);
    filter: brightness(1.07);
  }
  .btn-subtle {
    background: transparent;
    border-color: transparent;
    color: var(--text-dim);
    padding: 6px 13px;
    border-radius: 10px;
    font-size: 12.5px;
  }
  .btn-subtle:hover:not(:disabled) {
    color: var(--text);
    background: var(--surface-soft);
    border-color: var(--line-soft);
  }
  .flavor {
    color: var(--text-dim); opacity: 0.68;
    font-size: 12px; line-height: 1.6;
    text-align: center;
    max-width: 56ch;
    margin: 0 auto;
    padding-top: 8px;
    flex-shrink: 0;
  }
  .hidden { display: none !important; }
  .web-toast {
    position: fixed; left: 50%; bottom: 18px;
    transform: translateX(-50%) translateY(8px);
    background: var(--bg-card); color: var(--text);
    border: 1px solid var(--warn); border-radius: 10px;
    padding: 8px 14px; font-size: 12.5px;
    box-shadow: 0 10px 28px rgba(0, 0, 0, 0.22);
    opacity: 0; pointer-events: none;
    transition: opacity .18s, transform .18s;
    z-index: 99; max-width: 86%; text-align: center;
  }
  .web-toast.show { opacity: 1; transform: translateX(-50%) translateY(0); }
  @media (max-height: 500px) {
    .card { padding: 18px 22px 16px; gap: 6px; border-radius: 16px; }
    .stage { gap: 12px; padding: 6px 0; }
    .big-time { font-size: clamp(36px, 8vw, 52px); margin: 2px 0; }
    .meta-stack { margin-top: 4px; padding-top: 10px; }
    .flavor { padding-top: 4px; font-size: 11.5px; }
  }
""" + SERENE_CSS + r"""
/* ── P2 · 计时界面 6 档低饱和状态环境色（雾蓝/鼠尾草绿/淡紫/银灰/琥珀/暗红） ── */
html[data-theme-name="serene"] { --amb-study:#5d7eb0; --amb-break:#5b8c72; --amb-free:#7d6ca3; --amb-idle:#8d98a6; --amb-warn:#b88437; --amb-over:#9a444c; }
html[data-theme-name="serene_dark"] { --amb-study:#8aa8d6; --amb-break:#8ec2a6; --amb-free:#b5a4d8; --amb-idle:#909aa8; --amb-warn:#d9b06e; --amb-over:#d68890; }
html[data-theme-name^="serene"] { --ambient: var(--amb-idle); }
html[data-theme-name^="serene"][data-phase="study"] { --ambient: var(--amb-study); }
html[data-theme-name^="serene"][data-phase="break"] { --ambient: var(--amb-break); }
html[data-theme-name^="serene"][data-phase="free"] { --ambient: var(--amb-free); }
html[data-theme-name^="serene"][data-phase="idle"] { --ambient: var(--amb-idle); }
html[data-theme-name^="serene"][data-phase="warn"] { --ambient: var(--amb-warn); }
html[data-theme-name^="serene"][data-phase="over"] { --ambient: var(--amb-over); }
html[data-theme-name^="serene"] .stage {
  background: radial-gradient(ellipse 68% 58% at 50% 42%, color-mix(in srgb, var(--ambient) 11%, transparent), transparent 72%);
  transition: background 480ms var(--ease-calm);
}
html[data-theme-name^="serene"] .card {
  border-radius: var(--r-lg);
  border-color: color-mix(in srgb, var(--ambient) 16%, var(--hairline));
  padding: clamp(32px, 5.5vh, 48px) clamp(28px, 4.5vw, 48px) clamp(24px, 4vh, 36px);
  gap: var(--sp-3);
}
html[data-theme-name^="serene"] .big-time {
  font-size: clamp(48px, 8.2vw, 72px);
  font-weight: 560;
  letter-spacing: -.03em;
  line-height: 1.12;
  color: var(--text-strong);
  font-variant-numeric: tabular-nums;
}
html[data-theme-name^="serene"] .status-row {
  cursor: pointer;
  user-select: none;
  border-color: var(--hairline);
  background: color-mix(in srgb, var(--ambient) 8%, var(--bg-card));
  color: var(--text);
  padding: 5px var(--sp-3);
  border-radius: var(--r-pill);
  transition: background var(--dur-mid) var(--ease-calm), border-color var(--dur-mid) var(--ease-calm);
}
html[data-theme-name^="serene"] .status-dot {
  background: var(--ambient) !important;
  box-shadow: 0 0 0 4px color-mix(in srgb, var(--ambient) 15%, transparent);
}
@keyframes oitBreath {
  0%, 100% { box-shadow: 0 0 0 3px color-mix(in srgb, var(--ambient) 14%, transparent); opacity: .88; }
  50% { box-shadow: 0 0 0 8px color-mix(in srgb, var(--ambient) 6%, transparent); opacity: 1; }
}
html[data-theme-name^="serene"]:not([data-breath="off"]) .status-dot {
  animation: oitBreath 3.4s ease-in-out infinite;
}
html[data-theme-name^="serene"] .meta-stack { border-top-color: var(--hairline); padding-top: var(--sp-4); margin-top: var(--sp-3); }
html[data-theme-name^="serene"] .today-text {
  background: var(--wash-soft); border-color: var(--hairline); color: var(--text);
  font-variant-numeric: tabular-nums; letter-spacing: .01em; padding: var(--sp-1) var(--sp-3);
}
html[data-theme-name^="serene"] .peers-text { border-radius: var(--r-sm); border-color: var(--hairline); font-variant-numeric: tabular-nums; }
html[data-theme-name^="serene"] .btn { border-radius: var(--r-sm); border-color: var(--hairline); }
html[data-theme-name^="serene"] .btn-accent {
  background: var(--accent-fill); border-color: var(--accent-fill);
  padding: 11px 28px; box-shadow: 0 6px 18px -8px color-mix(in srgb, var(--accent) 55%, transparent);
}
html[data-theme-name^="serene"] .btn-subtle { color: var(--text-dim); opacity: .82; }
html[data-theme-name^="serene"] .flavor { letter-spacing: .06em; padding: var(--sp-4) 0 var(--sp-1); line-height: 1.75; }
html[data-theme-name^="serene"] .web-toast { border-radius: var(--r-sm); box-shadow: var(--lift-float); }
</style>
</head>
<body>
<div class="app">
  <div class="hdr">
    <div id="title" class="hdr-title">⏱ Focus Timer</div>
    <button id="btnBonus" class="bonus-btn hidden"></button>
  </div>

  <div class="stage">
    <div class="card">
      <div class="status-row">
        <span id="dot" class="status-dot"></span>
        <span id="status"></span>
      </div>
      <div id="timeText" class="big-time">0.00 min</div>
      <div id="subText" class="sub-text"></div>
      <div class="meta-stack">
        <div class="stats-row">
          <div id="todayText" class="today-text"></div>
        </div>
        <div id="peersText" class="peers-text hidden"></div>
      </div>
    </div>

    <div class="btn-area">
      <div class="btn-row">
        <button id="btnAction" class="btn btn-accent"></button>
        <button id="btnBreak" class="btn"></button>
        <button id="btnPause" class="btn"></button>
      </div>
      <div class="btn-row btn-row-secondary">
        <button id="btnMore" class="btn btn-subtle" aria-controls="moreActions" aria-expanded="false">更多 ▾</button>
        <div id="moreActions" class="hidden">
        <button id="btnSleep" class="btn btn-subtle"></button>
        <button id="btnPrestart" class="btn btn-subtle hidden"></button>
        </div>
        <button id="btnOuting" class="btn btn-subtle"></button>
      </div>
    </div>
  </div>

  <div id="webToast" class="web-toast"></div>
</div>
<script>
const TOKEN = __TOKEN__;
const $ = id => document.getElementById(id);

function isDarkHex(hex) {
  if (typeof hex !== 'string') return false;
  let h = hex.trim().replace('#', '');
  if (h.length === 3) h = h.split('').map(ch => ch + ch).join('');
  if (h.length !== 6) return false;
  const r = parseInt(h.slice(0, 2), 16);
  const g = parseInt(h.slice(2, 4), 16);
  const b = parseInt(h.slice(4, 6), 16);
  if (Number.isNaN(r) || Number.isNaN(g) || Number.isNaN(b)) return false;
  return (0.299 * r + 0.587 * g + 0.114 * b) < 128;
}

function applyColors(c) {
  if (!c) return;
  const r = document.documentElement.style;
  r.setProperty('--bg', c.bg);
  r.setProperty('--bg-card', c.bg_card);
  r.setProperty('--border', c.border);
  r.setProperty('--text', c.text);
  r.setProperty('--text-dim', c.text_dim);
  r.setProperty('--accent', c.accent);
  r.setProperty('--accent-hover', c.accent_hover || c.accent);
  r.setProperty('--accent-fill', c.accent_fill || c.accent);
  r.setProperty('--on-accent-fill', c.on_accent_fill || '#ffffff');
  r.setProperty('--warn', c.warn || '#9a6b1d');
  r.setProperty('--danger', c.danger || '#a63a2a');
  r.setProperty('--success', c.success || '#2e6b43');
  document.documentElement.dataset.themeName = c.name || "";
  document.documentElement.setAttribute('data-theme', (typeof c.dark === 'boolean' ? c.dark : isDarkHex(c.bg)) ? 'dark' : 'light');
  document.documentElement.setAttribute('data-pixel', c.pixel ? '1' : '0');
}

const TIMER_ICO = '<svg class="oit-ico" viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" style="margin-right:8px"><path d="M9 2H15 M12 2V5 M19 6L17.5 7.5 M20 13A8 8 0 1 1 4 13A8 8 0 1 1 20 13 M12 13L15 10"/></svg>';
try {
  if (localStorage.getItem('oitBreathOff') === '1') document.documentElement.dataset.breath = 'off';
} catch (_) {}
const statusRowEl = document.querySelector('.status-row');
if (statusRowEl) {
  statusRowEl.title = '点击切换状态呼吸效果';
  statusRowEl.onclick = () => {
    const off = document.documentElement.dataset.breath === 'off';
    if (off) delete document.documentElement.dataset.breath;
    else document.documentElement.dataset.breath = 'off';
    try { localStorage.setItem('oitBreathOff', off ? '0' : '1'); } catch (_) {}
  };
}

function render(s) {
  if (!s) return;
  applyColors(s.colors);
  const serene = (s.colors?.name || '').startsWith('serene');
  const titleText = s.title || '';
  if (serene) {
    $('title').innerHTML = TIMER_ICO + titleText.replace(/^[^\u4e00-\u9fa5A-Za-z0-9]+/, '').trim();
  } else {
    $('title').textContent = titleText;
  }
  document.documentElement.dataset.phase = s.phase || 'idle';
  if (!serene) document.documentElement.style.setProperty('--ambient', s.dot_color || 'var(--accent)');
  $('dot').style.background = s.dot_color || 'var(--text-dim)';
  $('status').textContent = s.status || '';
  $('timeText').textContent = s.time_text || '';
  $('subText').textContent = s.sub_text || '';
  $('todayText').textContent = s.today_text || '';
  const peers = $('peersText');
  if (s.peers_text) {
    peers.textContent = s.peers_text;
    peers.classList.remove('hidden');
    peers.classList.toggle('warn', !!s.peers_warn);
  } else {
    peers.classList.add('hidden');
  }
  const bonus = $('btnBonus');
  if (s.bonus && s.bonus.visible) {
    bonus.textContent = s.bonus.text || '';
    bonus.classList.remove('hidden');
  } else {
    bonus.classList.add('hidden');
  }
  const b = s.buttons || {};
  const setBtn = (id, info) => {
    const el = $(id);
    if (!info) return;
    el.textContent = info.text || '';
    el.disabled = !!info.disabled;
    if ('visible' in info) el.classList.toggle('hidden', !info.visible);
  };
  setBtn('btnAction', b.action);
  setBtn('btnBreak', b.break);
  setBtn('btnPause', b.pause);
  setBtn('btnSleep', b.sleep);
  setBtn('btnPrestart', b.prestart);
  setBtn('btnOuting', b.outing);
  const primary = s.primary;
  const more = $('btnMore'), actions = $('moreActions'), outing = $('btnOuting');
  const target = primary === 'btnOuting' ? $('btnAction').parentElement : actions;
  if (outing.parentElement !== target) target.append(outing);
  outing.classList.toggle('btn-subtle', primary !== 'btnOuting');
  for (const id of ['btnAction','btnPause','btnBreak','btnOuting']) {
    $(id).classList.toggle('btn-accent', id === primary);
    $(id).style.order = id === primary ? '-1' : '';
  }
  const available = !!actions.querySelector('button:not(.hidden)');
  if (more.dataset.phase !== primary || !available) {
    more.dataset.phase = primary;
    toggleMore(false);
  }
  more.parentElement.classList.toggle('hidden', !available);
}

function toggleMore(open) {
  $('moreActions').classList.toggle('hidden', !open);
  $('btnMore').setAttribute('aria-expanded', String(open));
  $('btnMore').textContent = open ? '收起 ▴' : '更多 ▾';
}

async function fetchState() {
  try {
    const res = await fetch('/api/state?token=' + encodeURIComponent(TOKEN));
    const j = await res.json();
    if (j && j.ok) render(j.state);
  } catch (_) {}
}

let toastTimer = null;
function showWebToast(msg) {
  const el = $('webToast');
  if (!el || !msg) return;
  el.textContent = msg;
  el.classList.add('show');
  if (toastTimer) clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.classList.remove('show'); }, 2800);
}

async function sendAction(type) {
  try {
    const resp = await fetch('/api/action?token=' + encodeURIComponent(TOKEN), {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({type})
    });
    let data = null;
    try { data = await resp.json(); } catch (_) {}
    if (!resp.ok || (data && data.ok === false)) {
      const err = data && data.error ? ('操作失败: ' + data.error) : '操作未生效，请稍后重试';
      showWebToast(err);
    }
  } catch (_) {
    showWebToast('无法连接计时器服务，请稍后重试');
  }
}

$('btnAction').onclick = () => sendAction('action');
$('btnBreak').onclick = () => sendAction('break');
$('btnMore').onclick = () => toggleMore($('moreActions').classList.contains('hidden'));
$('btnPause').onclick = () => sendAction('pause');
$('btnSleep').onclick = () => sendAction('sleep');
$('btnPrestart').onclick = () => sendAction('prestart');
$('btnOuting').onclick = () => sendAction('outing');
$('btnBonus').onclick = () => sendAction('bonus');

let es = null;
function connectSSE() {
  if (es) { try { es.close(); } catch (_) {} }
  es = new EventSource('/api/events?token=' + encodeURIComponent(TOKEN));
  window.oitMotion?.bind(es);
  es.addEventListener('update', () => fetchState());
  es.onerror = () => {
    try { es.close(); } catch (_) {}
    setTimeout(connectSSE, 1500);
  };
}

fetchState();
connectSSE();
</script>
</body>
</html>
"""
