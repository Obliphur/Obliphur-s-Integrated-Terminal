# -*- coding: utf-8 -*-
"""提前启动选择弹窗（零 Tkinter，基于 pages.web_modal）。"""

from __future__ import annotations

import json
import os
from typing import Callable

import prestart
import toast
import win32_dialogs
from i18n import tr
from . import web_modal

_HTML = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<title>提前启动</title>
<style>
  :root { __VARS__ }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body { height: 100%; background: var(--bg); color: var(--text);
    font-family: "Microsoft YaHei UI", "Segoe UI", system-ui, sans-serif; font-size: 13.5px; }
  body { display: flex; flex-direction: column; padding: 16px 18px; gap: 10px; }
  .head { font-size: 16px; font-weight: 700; }
  .toolbar { display: flex; gap: 8px; align-items: center; }
  .toolbar input { flex: 1; border: 1px solid var(--border); background: var(--card); color: var(--text);
    border-radius: 8px; padding: 7px 10px; font: inherit; font-size: 13px; outline: none; }
  .list { flex: 1; overflow-y: auto; border: 1px solid var(--border); border-radius: 10px;
    background: var(--card); padding: 6px; display: flex; flex-direction: column; gap: 4px; }
  .row { display: flex; align-items: center; gap: 8px; padding: 8px 10px; border-radius: 8px;
    border: 1px solid var(--border); cursor: pointer; user-select: none; }
  .row.on { background: var(--accent-fill); border-color: var(--accent-fill); color: var(--on-accent); }
  .row .name { flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .row .rm { border: 0; background: transparent; color: inherit; font-weight: 700; cursor: pointer;
    padding: 2px 8px; border-radius: 6px; opacity: 0.72; }
  .row .rm:hover { opacity: 1; background: rgba(220,38,38,.2); }
  .empty { padding: 18px; color: var(--dim); text-align: center; }
  .foot { display: flex; align-items: center; gap: 8px; }
  .count { flex: 1; color: var(--dim); font-size: 12.5px; }
  button.btn { border: 1px solid var(--border); background: var(--card); color: var(--text);
    border-radius: 8px; padding: 7px 14px; font: inherit; font-size: 13px; cursor: pointer; }
  button.primary { background: var(--accent-fill); border-color: var(--accent-fill); color: var(--on-accent); font-weight: 600; }
  button:disabled { opacity: 0.45; cursor: not-allowed; }
</style>
</head>
<body>
  <div class="head">提前启动</div>
  <div class="toolbar">
    <input id="q" type="text" placeholder="搜索程序名或 exe…" />
    <button class="btn" id="browseBtn">选择程序…</button>
  </div>
  <div id="list" class="list"></div>
  <div class="foot">
    <span id="count" class="count"></span>
    <button class="btn" id="cancelBtn">取消</button>
    <button class="btn primary" id="okBtn" disabled>确定</button>
  </div>
<script>
const TOKEN = __TOKEN__;
let st = { shown: [], picked: [], limit: 2, query: '' };
async function post(body) {
  const r = await fetch('/api/action?token=' + encodeURIComponent(TOKEN), {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)
  });
  return r.json();
}
function render(s) {
  st = s;
  const q = document.getElementById('q');
  if (document.activeElement !== q && q.value !== (s.query || '')) q.value = s.query || '';
  const list = document.getElementById('list');
  list.replaceChildren();
  if (!s.shown.length) {
    const e = document.createElement('div');
    e.className = 'empty'; e.textContent = '没有匹配的程序。';
    list.appendChild(e);
  } else {
    for (const a of s.shown) {
      const on = s.picked.includes(a.exe);
      const row = document.createElement('div');
      row.className = 'row' + (on ? ' on' : '');
      row.onclick = async () => { await post({ type: 'toggle', exe: a.exe }); fetchState(); };
      const sp = document.createElement('span');
      sp.className = 'name';
      sp.textContent = (on ? '✓ ' : '') + a.name + ' (' + a.exe + ')' + (a.running ? ' · 正在运行' : '');
      const rm = document.createElement('button');
      rm.className = 'rm'; rm.textContent = '✕';
      rm.onclick = async (ev) => {
        ev.stopPropagation();
        await post({ type: 'remove', exe: a.exe, name: a.name });
        fetchState();
      };
      row.append(sp, rm);
      list.appendChild(row);
    }
  }
  document.getElementById('count').textContent = '已选 ' + s.picked.length + '/' + s.limit;
  document.getElementById('okBtn').disabled = !s.picked.length;
}
async function fetchState() {
  const r = await fetch('/api/state?token=' + encodeURIComponent(TOKEN));
  const j = await r.json();
  if (j && j.ok) render(j.state);
}
document.getElementById('q').oninput = async (ev) => {
  await post({ type: 'filter', query: ev.target.value });
  fetchState();
};
document.getElementById('browseBtn').onclick = async () => { await post({ type: 'browse' }); fetchState(); };
document.getElementById('cancelBtn').onclick = () => post({ type: 'cancel' });
document.getElementById('okBtn').onclick = () => post({ type: 'ok' });
fetchState();
</script>
</body>
</html>
"""


class PrestartDialog:
    """提前启动程序清单选择窗（零 Tk；保留 toggle / remove / add_item / close 方法）。"""

    def __init__(self, master, apps, on_done: Callable | None = None, limit: int = 2, store=None, *, open_window: bool = True):
        self.master = master
        self.apps = [dict(a) for a in (apps or [])]
        self.on_done = on_done
        self.store = store
        self.limit = max(1, int(limit))
        self.query = ""
        self.shown: list[dict] = []
        self.picked: list[str] = []
        self._ctrl = None
        self._closed = False
        self._filter("")
        if open_window:
            self._ctrl = web_modal.open_custom_window(
                title=tr("提前启动"),
                html_provider=lambda tok: _HTML.replace("__VARS__", web_modal.theme_css_vars()).replace("__TOKEN__", json.dumps(tok)),
                get_state=self._state,
                handle_action=self._action,
                width=580,
                height=480,
                topmost=True,
                on_close=self._mark_closed,
                thread_name="oit-prestart-dlg",
            )

    def _mark_closed(self):
        self._closed = True

    def winfo_exists(self) -> bool:
        return not self._closed

    def lift(self):
        win = (self._ctrl or {}).get("win")
        if win is not None:
            win.lift()

    def _filter(self, text: str):
        self.query = str(text or "")
        q = self.query.strip().lower()
        self.shown = [
            a for a in self.apps
            if not q or q in str(a.get("name") or "").lower() or q in str(a.get("exe") or "").lower()
        ]
        valid = {a["exe"] for a in self.apps}
        self.picked = [e for e in self.picked if e in valid]

    def _selected(self) -> list[dict]:
        by = {a["exe"]: a for a in self.apps}
        return [by[e] for e in self.picked if e in by]

    def toggle(self, exe: str):
        """选中 / 取消选中；超出上限时释放最早选中的项。"""
        if exe in self.picked:
            self.picked.remove(exe)
        else:
            self.picked.append(exe)
            if len(self.picked) > self.limit:
                self.picked.pop(0)
        self._notify()

    def remove(self, exe: str):
        """从清单中移除程序。"""
        self.apps = [a for a in self.apps if a["exe"] != exe]
        if self.store is not None:
            self.store.remove(exe)
        if exe in self.picked:
            self.picked.remove(exe)
        self._filter(self.query)
        self._notify()

    def add_item(self, item: dict):
        """添加新程序到清单；已在清单中则直接选中。"""
        exe = str(item.get("exe") or "")
        if not exe:
            return
        if any(a["exe"] == exe for a in self.apps):
            if exe not in self.picked:
                self.toggle(exe)
            return
        self.apps.append(dict(item))
        if self.store is not None:
            self.store.add(item)
        self._filter("")
        self._notify()

    def _notify(self):
        if self._ctrl and callable(self._ctrl.get("notify")):
            self._ctrl["notify"]()

    def _state(self) -> dict:
        return {"shown": self.shown, "picked": list(self.picked), "limit": self.limit, "query": self.query}

    def _browse(self):
        path = win32_dialogs.open_file(
            title=tr("选择程序"),
            filetypes=[(tr("程序"), "*.exe"), (tr("快捷方式"), "*.lnk"), (tr("所有文件"), "*.*")],
            parent=self.master,
        )
        if not path:
            return
        item = prestart.program_from_path(path)
        if item is None:
            win32_dialogs.msg_warn(
                tr("这个文件不能提前启动: {p}", p=os.path.basename(path)),
                title=tr("无法添加"),
                parent=self.master,
            )
            return
        self.add_item(item)

    def _action(self, body: dict, ctrl: dict) -> dict:
        t = str(body.get("type") or "")
        if t == "filter":
            self._filter(body.get("query") or "")
            return {"ok": True}
        if t == "toggle":
            self.toggle(str(body.get("exe") or ""))
            return {"ok": True}
        if t == "remove":
            exe = str(body.get("exe") or "")
            name = str(body.get("name") or exe)
            if toast.ask(tr("确定从提前启动清单中移除「{name}」吗？").format(name=name),
                         title=tr("移除程序"), ok_text=tr("移除"), danger=True):
                self.remove(exe)
            return {"ok": True}
        if t == "browse":
            self._browse()
            return {"ok": True}
        if t == "ok":
            sel = self._selected()
            if sel:
                self.close()
                if callable(self.on_done):
                    self.on_done(sel)
            return {"ok": True}
        if t == "cancel":
            self.close()
            return {"ok": True}
        return {"ok": False}

    def _ok(self):
        sel = self._selected()
        if not sel:
            return
        self.close()
        if callable(self.on_done):
            self.on_done(sel)

    def close(self):
        self._closed = True
        if self._ctrl and callable(self._ctrl.get("close")):
            self._ctrl["close"]()

    destroy = close
