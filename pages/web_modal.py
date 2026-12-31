# -*- coding: utf-8 -*-
"""通用零 Tkinter HTML 弹窗与独立小窗引擎（基于 Win32WebViewWindow + LocalWebServer）。

供各类独立弹窗（AI 模型、人设、语音、头像、提前启动、外出、更新、闹钟响铃、MIDI 录制等）复用。
"""

from __future__ import annotations

import json
import mimetypes
import os
import threading
import urllib.parse
from typing import Any, Callable

import config
from pages.webview2_host import LocalWebServer
from themes.serene_web import CSS as SERENE_CSS


def theme_root_attrs() -> str:
    """为独立弹窗 HTML 根节点生成主题与像素字体属性。"""
    import html
    name = html.escape(str(config.page_theme_name(None) or config.THEME or ""), quote=True)
    info = config.page_theme_colors(None)
    dark = "dark" if info["dark"] else "light"
    pixel = "1" if info["pixel"] else "0"
    return f'data-theme="{dark}" data-theme-name="{name}" data-pixel="{pixel}"'


def theme_css_vars() -> str:
    """按当前 `config.COLORS` 生成统一 CSS 变量块。"""
    c = config.COLORS
    dark = "true" if config.THEME_DARK else "false"
    bg = str(c.get("bg", "#f5f4ed"))
    card = str(c.get("bg_card", "#fffef9"))
    border = str(c.get("border", "#d8ded0"))
    if border.lower() in (bg.lower(), card.lower()):
        border = str(c.get("focus") or ("#2a3535" if config.THEME_DARK else "#cbd5e1"))
    on_accent = str(c.get("on_accent_fill") or c.get("on_accent") or "#fffdf3")
    return (
        f"--bg:{bg};"
        f"--card:{card};"
        f"--sub:{c.get('bg_sub', card)};"
        f"--text:{c.get('text', '#1f302b')};"
        f"--dim:{c.get('text_dim', '#526459')};"
        f"--border:{border};"
        f"--accent:{c.get('accent', '#365344')};"
        f"--accent-fill:{c.get('accent_fill', c.get('accent', '#243d33'))};"
        f"--on-accent:{on_accent};"
        f"--danger:{c.get('danger', '#dc2626')};"
        f"--warn:{c.get('warn', '#d97706')};"
        f"--success:{c.get('success', '#2e8b57')};"
        f"--is-dark:{dark};"
    )


def _center_pos(width: int, height: int) -> tuple[int, int]:
    try:
        import toast
        l, t, r, b = toast._work_area()
        return l + max(0, (r - l - width) // 2), t + max(0, (b - t - height) // 3)
    except Exception:
        return 200, 120


def open_custom_window(
    title: str,
    html_provider: Callable[[str], str],
    get_state: Callable[[], dict[str, Any]],
    handle_action: Callable[[dict[str, Any], Any], dict[str, Any]],
    *,
    width: int = 560,
    height: int = 520,
    topmost: bool = False,
    frameless: bool = False,
    resizable: bool = True,
    tool_window: bool = False,
    no_activate: bool = False,
    alpha: float | None = None,
    x: int | None = None,
    y: int | None = None,
    extra_get: Callable[[str], tuple[int, bytes, str] | None] | None = None,
    on_close: Callable[[], None] | None = None,
    block: bool = False,
    thread_name: str = "oit-web-modal",
    min_width: int = 240,
    min_height: int = 120,
    bg_hex: str = "",
    use_system_proxy: bool = False,
    allow_context_menu: bool | None = None,
    maximized: bool = False,
):
    """在独立 STA 线程启动原生 Win32WebViewWindow + LocalWebServer；返回控制器句柄。"""
    from win32_shell import Win32WebViewWindow

    ctrl: dict[str, Any] = {"win": None, "server": None, "closed": False}

    def _close():
        if ctrl["closed"]:
            return
        ctrl["closed"] = True
        win = ctrl.get("win")
        srv = ctrl.get("server")
        # 先投递销毁窗口消息，避免在 HTTP 处理线程里同步调用 srv.shutdown() 阻塞/卡死关闭流程
        if win is not None:
            try:
                win.destroy()
            except Exception:
                pass
        if srv is not None:
            threading.Thread(target=lambda s=srv: _safe_stop_server(s), daemon=True).start()
        if callable(on_close):
            try:
                on_close()
            except Exception:
                pass

    def _safe_stop_server(srv):
        try:
            srv.stop()
        except Exception:
            pass

    def _notify():
        srv = ctrl.get("server")
        if srv is not None:
            srv.notify("update")

    ctrl["close"] = _close
    ctrl["notify"] = _notify

    if x is None or y is None:
        cx, cy = _center_pos(width, height)
        if x is None:
            x = cx
        if y is None:
            y = cy

    done = threading.Event()

    def _runner():
        srv = LocalWebServer(
            html_provider=html_provider,
            get_state=get_state,
            handle_action=lambda body: handle_action(body, ctrl),
            thread_name=f"{thread_name}-srv",
            extra_get=extra_get,
        )
        ctrl["server"] = srv
        url = srv.start()
        win = Win32WebViewWindow(
            title=title,
            width=width,
            height=height,
            x=x,
            y=y,
            topmost=topmost,
            frameless=frameless,
            resizable=resizable,
            tool_window=tool_window,
            no_activate=no_activate,
            alpha=alpha,
            min_width=min_width,
            min_height=min_height,
            bg_hex=bg_hex or config.COLORS.get("bg", "#12161f"),
            use_system_proxy=use_system_proxy,
            allow_context_menu=allow_context_menu,
            maximized=maximized,
            on_close=lambda: _close(),
        )
        ctrl["win"] = win
        win.navigate(url)
        try:
            win.run()
        finally:
            _close()
            srv.stop()
            ctrl["closed"] = True
            done.set()

    if block and threading.current_thread() is threading.main_thread():
        _runner()
        return ctrl
    t = threading.Thread(target=_runner, daemon=True, name=thread_name)
    t.start()
    ctrl["thread"] = t
    ctrl["done"] = done
    if block:
        done.wait()
    return ctrl


_FORM_HTML = r"""<!doctype html>
<html lang="zh-CN" __ATTRS__>
<head>
<meta charset="utf-8" />
<title>OIT</title>
<style>
  :root { __VARS__ }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body { height: 100%; background: var(--bg); color: var(--text);
    font-family: "Inter", "Microsoft YaHei UI", "Segoe UI", system-ui, sans-serif; font-size: 13.5px; }
  body { display: flex; flex-direction: column; padding: 18px 20px; gap: 12px; }
  .head { font-size: 16px; font-weight: 700; flex-shrink: 0; }
  .msg { font-size: 13px; color: var(--dim); line-height: 1.5; white-space: pre-wrap; flex-shrink: 0; }
  .fields { display: flex; flex-direction: column; gap: 10px; overflow-y: auto; flex: 1 1 auto; min-height: 44px; padding-right: 4px; }
  .field { display: flex; flex-direction: column; gap: 4px; flex-shrink: 0; }
  .field label { font-size: 12.5px; color: var(--dim); font-weight: 600; }
  .field input[type=text], .field input[type=password], .field input[type=number],
  .field select, .field textarea {
    width: 100%; border: 1px solid var(--border); background: var(--card); color: var(--text);
    border-radius: 8px; padding: 7px 10px; font: inherit; font-size: 13px; outline: none;
    flex-shrink: 0;
  }
  .field input[type=text], .field input[type=password], .field input[type=number], .field select {
    min-height: 36px;
  }
  .field textarea { min-height: 76px; resize: vertical; }
  .field input:focus, .field select:focus, .field textarea:focus { border-color: var(--accent); }
  .check { display: flex; align-items: center; gap: 8px; cursor: pointer; font-size: 13px; flex-shrink: 0; }
  .err { color: var(--danger); font-size: 12.5px; min-height: 16px; flex-shrink: 0; }
  .err:empty { display: none; }
  .actions { display: flex; justify-content: flex-end; gap: 8px; padding-top: 6px; border-top: 1px solid var(--border); flex-shrink: 0; }
  button {
    border: 1px solid var(--border); background: var(--card); color: var(--text);
    border-radius: 8px; padding: 7px 16px; font: inherit; font-size: 13px; cursor: pointer;
  }
  button.primary { background: var(--accent-fill); border-color: var(--accent-fill); color: var(--on-accent); font-weight: 600; }
  button.danger { background: var(--danger); border-color: var(--danger); color: #fff; font-weight: 600; }
""" + SERENE_CSS + r"""
  html[data-theme-name^="serene"] { --bg-card: var(--card); --text-dim: var(--dim); --text-strong: var(--text); }
  html[data-theme-name^="serene"] body { padding: var(--sp-5) var(--sp-6); gap: var(--sp-4); }
  html[data-theme-name^="serene"] .head { font-size: 17px; padding-bottom: var(--sp-3); border-bottom: 1px solid var(--hairline); }
  html[data-theme-name^="serene"] .fields { gap: var(--sp-3); }
  html[data-theme-name^="serene"] .field { gap: var(--sp-1); }
  html[data-theme-name^="serene"] .actions { gap: var(--sp-2); padding-top: var(--sp-3); border-top-color: var(--hairline); }
  html[data-theme-name^="serene"] button { padding: var(--sp-2) var(--sp-4); min-height: 36px; border-color: var(--edge); }
</style>
</head>
<body>
  <div id="head" class="head"></div>
  <div id="msg" class="msg" style="display:none"></div>
  <div id="fields" class="fields"></div>
  <div id="err" class="err"></div>
  <div id="actions" class="actions"></div>
<script>
const TOKEN = __TOKEN__;
let spec = null;

async function post(body) {
  const r = await fetch('/api/action?token=' + encodeURIComponent(TOKEN), {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)
  });
  return r.json();
}

function collect() {
  const out = {};
  for (const f of (spec.fields || [])) {
    const el = document.getElementById('f_' + f.key);
    if (!el) continue;
    if (f.type === 'checkbox') out[f.key] = !!el.checked;
    else if (f.type === 'number') out[f.key] = el.value === '' ? '' : Number(el.value);
    else out[f.key] = el.value;
  }
  return out;
}

function render(s) {
  spec = s;
  document.getElementById('head').textContent = s.title || '';
  const msg = document.getElementById('msg');
  msg.textContent = s.message || '';
  msg.style.display = s.message ? 'block' : 'none';
  const box = document.getElementById('fields');
  box.replaceChildren();
  for (const f of (s.fields || [])) {
    const wrap = document.createElement('div');
    wrap.className = 'field';
    if (f.type === 'checkbox') {
      const lab = document.createElement('label');
      lab.className = 'check';
      const cb = document.createElement('input');
      cb.type = 'checkbox'; cb.id = 'f_' + f.key; cb.checked = !!f.value;
      const sp = document.createElement('span'); sp.textContent = f.label || f.key;
      lab.append(cb, sp); wrap.appendChild(lab);
    } else if (f.type === 'note') {
      const div = document.createElement('div');
      div.className = 'msg'; div.textContent = f.label || f.value || '';
      wrap.appendChild(div);
    } else {
      const lab = document.createElement('label'); lab.textContent = f.label || f.key;
      wrap.appendChild(lab);
      let el;
      if (f.type === 'select') {
        el = document.createElement('select');
        for (const opt of (f.options || [])) {
          const o = document.createElement('option');
          o.value = Array.isArray(opt) ? opt[0] : opt;
          o.textContent = Array.isArray(opt) ? opt[1] : opt;
          if (String(o.value) === String(f.value ?? '')) o.selected = true;
          el.appendChild(o);
        }
      } else if (f.type === 'textarea') {
        el = document.createElement('textarea');
        el.value = f.value ?? '';
        if (f.placeholder) el.placeholder = f.placeholder;
      } else {
        el = document.createElement('input');
        el.type = f.type || 'text';
        el.value = f.value ?? '';
        if (f.placeholder) el.placeholder = f.placeholder;
        if (f.maxlength) el.maxLength = f.maxlength;
        if (f.min !== undefined) el.min = f.min;
        if (f.max !== undefined) el.max = f.max;
      }
      el.id = 'f_' + f.key;
      wrap.appendChild(el);
    }
    box.appendChild(wrap);
  }
  const acts = document.getElementById('actions');
  acts.replaceChildren();
  for (const b of (s.buttons || [])) {
    const btn = document.createElement('button');
    btn.textContent = b.label;
    if (b.primary) btn.className = 'primary';
    if (b.danger) btn.className = 'danger';
    btn.onclick = async () => {
      const res = await post({ type: 'submit', action: b.action, values: collect() });
      if (!res.ok) {
        document.getElementById('err').textContent = res.error || '输入有误';
      }
    };
    acts.appendChild(btn);
  }
  const first = box.querySelector('input,select,textarea');
  if (first) setTimeout(() => first.focus(), 20);
}

fetch('/api/state?token=' + encodeURIComponent(TOKEN)).then(r => r.json()).then(j => {
  if (j && j.ok) render(j.state);
});
</script>
</body>
</html>
"""


def run_form_modal(
    title: str,
    fields: list[dict[str, Any]],
    *,
    message: str = "",
    ok_text: str = "确定",
    cancel_text: str = "取消",
    danger: bool = False,
    width: int = 480,
    height: int = 380,
    topmost: bool = True,
    validate: Callable[[dict[str, Any]], str] | None = None,
    block: bool = True,
    on_done: Callable[[dict[str, Any] | None], None] | None = None,
) -> dict[str, Any] | None:
    """打开通用表单弹窗；确定返回字段字典，取消返回 None。"""
    result: dict[str, Any] = {"values": None}

    def _html(tok: str) -> str:
        return (
            _FORM_HTML.replace("__ATTRS__", theme_root_attrs())
            .replace("__VARS__", theme_css_vars())
            .replace("__TOKEN__", json.dumps(tok))
        )

    def _state() -> dict[str, Any]:
        buttons = []
        if cancel_text:
            buttons.append({"label": cancel_text, "action": "cancel"})
        buttons.append({"label": ok_text, "action": "ok", "primary": not danger, "danger": danger})
        return {"title": title, "message": message, "fields": fields, "buttons": buttons}

    def _action(body: dict[str, Any], ctrl: dict[str, Any]) -> dict[str, Any]:
        act = str(body.get("action") or "cancel")
        if act == "cancel":
            result["values"] = None
            ctrl["close"]()
            return {"ok": True}
        vals = body.get("values") if isinstance(body.get("values"), dict) else {}
        if callable(validate):
            err = str(validate(vals) or "")
            if err:
                return {"ok": False, "error": err}
        result["values"] = vals
        ctrl["close"]()
        return {"ok": True}

    def _closed():
        if callable(on_done):
            on_done(result["values"])

    open_custom_window(
        title=title,
        html_provider=_html,
        get_state=_state,
        handle_action=_action,
        width=width,
        height=height,
        topmost=topmost,
        resizable=True,
        on_close=_closed,
        block=block,
        thread_name="oit-form-modal",
    )
    return result["values"] if block else None


def prompt_text_async(title: str, message: str, on_done: Callable[[str], None], *, limit: int = 24):
    """非阻塞单行文本输入窗。"""
    return run_form_modal(
        title=title,
        message=message,
        fields=[{"key": "text", "label": "", "type": "text", "value": "", "maxlength": limit}],
        validate=lambda v: "" if str(v.get("text") or "").strip() else "请输入内容",
        width=420,
        height=280,
        block=False,
        on_done=lambda v: on_done(str((v or {}).get("text") or "").strip()[:limit] if v else ""),
    )


_IMAGE_HTML = r"""<!doctype html>
<html lang="zh-CN" __ATTRS__>
<head>
<meta charset="utf-8" />
<title>图片预览</title>
<style>
  :root { __VARS__ }
  html, body { margin: 0; height: 100%; background: var(--bg); color: var(--text);
    display: flex; align-items: center; justify-content: center; overflow: hidden; }
  img { max-width: 96vw; max-height: 94vh; object-fit: contain; border-radius: 10px;
    box-shadow: 0 12px 32px rgba(0,0,0,.28); }
""" + SERENE_CSS + r"""
  html[data-theme-name^="serene"] img { border-radius: var(--r-md); box-shadow: var(--lift-float); }
</style>
</head>
<body>
  <img src="/image?token=__TOKEN_RAW__" alt="preview" />
</body>
</html>
"""


def show_image_modal(image_path: str, title: str = "图片预览"):
    """在零 Tkinter 原生 WebView2 窗口中预览本地图片。"""
    p = str(image_path or "")
    if not p or not os.path.isfile(p):
        return None
    ctype = mimetypes.guess_type(p)[0] or "image/png"

    def _extra(path: str):
        if path.split("?", 1)[0] == "/image":
            with open(p, "rb") as f:
                return 200, f.read(), ctype
        return None

    return open_custom_window(
        title=title,
        html_provider=lambda tok: _IMAGE_HTML.replace("__ATTRS__", theme_root_attrs()).replace("__VARS__", theme_css_vars()).replace(
            "__TOKEN_RAW__", urllib.parse.quote(tok)
        ),
        get_state=lambda: {"path": p},
        handle_action=lambda _b, _c: {"ok": True},
        extra_get=_extra,
        width=680,
        height=640,
        resizable=True,
        thread_name="oit-img-preview",
    )
