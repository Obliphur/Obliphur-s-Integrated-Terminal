# -*- coding: utf-8 -*-
"""OIT 统一单 WebView2 SPA 外壳（搭配 win32_shell.py 使用，零 Tkinter）。

将 OIT 的侧边栏导航与所有已 Web 化的子页面（课程、沟通、知识库、房间、计时、日志、设置、合约、日历、统计等）
整合进同一个原生 Win32 窗口内的单个 WebView2 实例：
- 左侧固定为原生风格导航栏，右侧为全尺寸 iframe/路由视图；
- 通过统一 `LocalWebServer` 暴露 `/api/state`（导航项、主题、当前路由）与 `/api/action`（切页、重排）；
- 支持 `register_page(key, label, url_or_provider)` 动态挂载现有各页面的本地 Web 服务 URL，
  实现「单 WebView2 实例 + 0ms 切页 + 零 Tk 事件循环」的完整 SPA 架构。
"""

from __future__ import annotations

import json
import threading
from typing import Any, Callable

from pages.webview2_host import LocalWebServer

_SHELL_HTML = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>OIT</title>
<style>
  :root {
    --bg: #f5f4ed;
    --bg-card: #fffef9;
    --border: #d8ded0;
    --text: #1f302b;
    --text-dim: #526459;
    --accent: #243d33;
    --on-accent: #fffdf3;
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body { width: 100%; height: 100%; overflow: hidden; background: var(--bg); color: var(--text); font-family: "Segoe UI", "Microsoft YaHei UI", sans-serif; }
  .app-shell { display: flex; width: 100%; height: 100%; }
  .sidebar {
    width: 176px; flex: 0 0 176px; background: var(--bg-card);
    border-right: 1px solid var(--border); display: flex; flex-direction: column;
    padding: 12px 10px; gap: 4px; overflow-y: auto; user-select: none;
  }
  .brand { font-size: 13px; font-weight: 700; letter-spacing: 0.08em; color: var(--accent); padding: 6px 10px 10px; }
  .nav-btn {
    border: 0; background: transparent; color: var(--text); text-align: left;
    padding: 9px 12px; border-radius: 8px; cursor: pointer; font-size: 13.5px;
    transition: background 120ms ease, color 120ms ease;
  }
  .nav-btn:hover { background: rgba(36, 61, 51, 0.08); }
  .nav-btn.active { background: var(--accent); color: var(--on-accent); font-weight: 600; }
  .divider { height: 1px; background: var(--border); margin: 6px 6px; }
  .stage { flex: 1 1 auto; position: relative; background: var(--bg); overflow: hidden; }
  .page-frame { position: absolute; inset: 0; width: 100%; height: 100%; border: 0; display: none; background: var(--bg); }
  .page-frame.active { display: block; }
  .empty-state {
    position: absolute; inset: 0; display: flex; flex-direction: column;
    align-items: center; justify-content: center; gap: 10px; color: var(--text-dim); font-size: 14px;
  }
</style>
</head>
<body>
<div class="app-shell">
  <aside class="sidebar">
    <div class="brand">OIT · NATIVE SHELL</div>
    <div id="navList"></div>
  </aside>
  <main class="stage" id="stage">
    <div class="empty-state" id="emptyState">正在加载页面…</div>
  </main>
</div>
<script>
const TOKEN = __TOKEN__;
let state = { pages: [], current: '', order: [] };
const mountedFrames = new Map();

async function apiPost(payload) {
  const res = await fetch('/api/action?token=' + encodeURIComponent(TOKEN), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload || {})
  });
  return await res.json();
}

function renderNav() {
  const box = document.getElementById('navList');
  box.innerHTML = '';
  const byKey = new Map((state.pages || []).map(p => [p.key, p]));
  const order = (state.order && state.order.length) ? state.order : (state.pages || []).map(p => p.key);
  for (const key of order) {
    if (key === '__divider__') {
      const d = document.createElement('div');
      d.className = 'divider';
      box.appendChild(d);
      continue;
    }
    const p = byKey.get(key);
    if (!p) continue;
    const btn = document.createElement('button');
    btn.className = 'nav-btn' + (state.current === p.key ? ' active' : '');
    btn.textContent = p.label || p.key;
    btn.onclick = () => selectPage(p.key);
    box.appendChild(btn);
  }
}

function showFrame(key) {
  const stage = document.getElementById('stage');
  const empty = document.getElementById('emptyState');
  const p = (state.pages || []).find(x => x.key === key);
  for (const [k, fr] of mountedFrames.entries()) {
    fr.classList.toggle('active', k === key);
  }
  if (!p || !p.url) {
    empty.style.display = 'flex';
    empty.textContent = p ? (p.label + '（未挂载 URL）') : '暂无可用页面';
    return;
  }
  empty.style.display = 'none';
  let fr = mountedFrames.get(key);
  if (!fr) {
    fr = document.createElement('iframe');
    fr.className = 'page-frame active';
    fr.src = p.url;
    stage.appendChild(fr);
    mountedFrames.set(key, fr);
  } else {
    fr.classList.add('active');
  }
}

async function selectPage(key) {
  const r = await apiPost({ type: 'select_page', key });
  if (r && r.ok) {
    state.current = r.current || key;
    if (r.url) {
      const p = (state.pages || []).find(x => x.key === key);
      if (p) p.url = r.url;
    }
    renderNav();
    showFrame(state.current);
  }
}

async function fetchState() {
  const res = await fetch('/api/state?token=' + encodeURIComponent(TOKEN));
  const j = await res.json();
  if (j && j.ok && j.state) {
    state = j.state;
    renderNav();
    if (state.current) showFrame(state.current);
  }
}

const es = new EventSource('/api/events?token=' + encodeURIComponent(TOKEN));
es.addEventListener('update', () => fetchState());
fetchState();
</script>
</body>
</html>
"""


class UnifiedWebShellServer:
    """统一 SPA 外壳的本地 HTTP + SSE 服务（零 Tkinter 依赖）。"""

    def __init__(self, *, order: list[str] | None = None):
        self._lock = threading.RLock()
        self._pages: dict[str, dict[str, Any]] = {}
        self._url_providers: dict[str, Callable[[], str]] = {}
        self._order: list[str] = list(order or [])
        self._current: str = ""
        self._server = LocalWebServer(
            html_provider=lambda tok: _SHELL_HTML.replace("__TOKEN__", json.dumps(tok)),
            get_state=self.get_state,
            handle_action=self.handle_action,
            thread_name="oit-unified-shell",
        )

    def register_page(
        self,
        key: str,
        label: str,
        *,
        url: str = "",
        url_provider: Callable[[], str] | None = None,
    ):
        """注册一个子页面路由；支持静态 URL 或首次切页时懒启动的 url_provider。"""
        k = str(key or "").strip()
        if not k:
            return
        with self._lock:
            self._pages[k] = {"key": k, "label": str(label or k), "url": str(url or "")}
            if callable(url_provider):
                self._url_providers[k] = url_provider
            if k not in self._order:
                self._order.append(k)
            if not self._current:
                self._current = k

    def _resolve_url(self, key: str) -> str:
        with self._lock:
            page = self._pages.get(key)
            if not page:
                return ""
            if page.get("url"):
                return str(page["url"])
            prov = self._url_providers.get(key)
        if callable(prov):
            url = str(prov() or "")
            with self._lock:
                if key in self._pages:
                    self._pages[key]["url"] = url
            return url
        return ""

    def get_state(self) -> dict[str, Any]:
        with self._lock:
            cur = self._current
            pages = [dict(v) for v in self._pages.values()]
            order = list(self._order)
        if cur:
            url = self._resolve_url(cur)
            for p in pages:
                if p["key"] == cur:
                    p["url"] = url
        return {"pages": pages, "current": cur, "order": order}

    def handle_action(self, body: dict[str, Any]) -> dict[str, Any]:
        atype = str((body or {}).get("type") or "")
        if atype == "select_page":
            key = str(body.get("key") or "").strip()
            with self._lock:
                if key not in self._pages:
                    return {"ok": False, "error": f"unknown page: {key}"}
                self._current = key
            url = self._resolve_url(key)
            return {"ok": True, "current": key, "url": url}
        return {"ok": False, "error": f"unknown action: {atype}"}

    def start(self) -> str:
        return self._server.start()

    def stop(self):
        self._server.stop()

    def notify(self):
        self._server.notify("update")


def launch_native_shell(app_or_pages: dict[str, tuple[str, Callable[[], str]]], *, title: str = "OIT", order: list[str] | None = None):
    """用原生 Win32WebViewWindow + 单 WebView2 SPA 外壳直接拉起页面集合（零 Tkinter）。"""
    from win32_shell import Win32WebViewWindow

    shell_srv = UnifiedWebShellServer(order=order)
    for key, (label, provider) in app_or_pages.items():
        if callable(provider):
            shell_srv.register_page(key, label, url_provider=provider)
        else:
            shell_srv.register_page(key, label, url=str(provider or ""))
    shell_url = shell_srv.start()
    win = Win32WebViewWindow(title=title, on_close=shell_srv.stop)
    win.navigate(shell_url)
    win.run()
