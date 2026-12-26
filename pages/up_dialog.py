# -*- coding: utf-8 -*-
"""站点条目下的 UP 主白名单弹窗（零 Tkinter，基于 pages.web_modal）。"""

from __future__ import annotations

import json
import threading

import toast
from i18n import tr
from netproxy.rules import WHITE_UPS, up_site
from . import web_modal

_HTML = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<title>UP 主白名单</title>
<style>
  :root { __VARS__ }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body { height: 100%; background: var(--bg); color: var(--text);
    font-family: "Microsoft YaHei UI", "Segoe UI", system-ui, sans-serif; font-size: 13.5px; }
  body { display: flex; flex-direction: column; padding: 16px 18px; gap: 10px; }
  .head { font-size: 15px; font-weight: 700; }
  .list { flex: 1; overflow-y: auto; border: 1px solid var(--border); border-radius: 10px; background: var(--card); padding: 6px; }
  .item { display: flex; align-items: center; gap: 8px; padding: 7px 10px; border-radius: 8px; }
  .item:hover { background: rgba(128,128,128,.08); }
  .item span { flex: 1; }
  .row { display: flex; gap: 8px; }
  input[type=text] { flex: 1; border: 1px solid var(--border); background: var(--card); color: var(--text);
    border-radius: 8px; padding: 7px 10px; font: inherit; outline: none; }
  button { border: 1px solid var(--border); background: var(--card); color: var(--text);
    border-radius: 8px; padding: 7px 14px; font: inherit; cursor: pointer; }
  button.primary { background: var(--accent-fill); border-color: var(--accent-fill); color: var(--on-accent); font-weight: 600; }
  .foot { display: flex; justify-content: space-between; gap: 8px; }
</style>
</head>
<body>
  <div id="head" class="head"></div>
  <div id="list" class="list"></div>
  <div class="row">
    <input id="inp" type="text" placeholder="粘贴 UP 主主页链接或 UID" />
    <button class="primary" id="addBtn">添加</button>
  </div>
  <div class="foot">
    <button id="delBtn">删除选中</button>
    <button id="closeBtn">关闭</button>
  </div>
<script>
const TOKEN = __TOKEN__;
const picked = new Set();
async function post(body) {
  const r = await fetch('/api/action?token=' + encodeURIComponent(TOKEN), {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)
  });
  return r.json();
}
function render(s) {
  document.getElementById('head').textContent = s.title || '';
  const box = document.getElementById('list');
  box.replaceChildren();
  if (!s.rows.length) {
    const e = document.createElement('div');
    e.style.cssText = 'padding:16px;color:var(--dim);text-align:center';
    e.textContent = '暂无 UP 主白名单条目';
    box.appendChild(e);
    return;
  }
  for (const r of s.rows) {
    const lab = document.createElement('label'); lab.className = 'item';
    const cb = document.createElement('input'); cb.type = 'checkbox';
    cb.checked = picked.has(r.uid);
    cb.onchange = () => { cb.checked ? picked.add(r.uid) : picked.delete(r.uid); };
    const sp = document.createElement('span'); sp.textContent = r.label;
    lab.append(cb, sp); box.appendChild(lab);
  }
}
async function fetchState() {
  const r = await fetch('/api/state?token=' + encodeURIComponent(TOKEN));
  const j = await r.json();
  if (j && j.ok) render(j.state);
}
async function add() {
  const inp = document.getElementById('inp');
  const v = inp.value.trim();
  if (!v) return;
  const r = await post({ type: 'add', text: v });
  if (r && r.clear) inp.value = '';
  fetchState();
}
document.getElementById('addBtn').onclick = add;
document.getElementById('inp').onkeydown = (e) => { if (e.key === 'Enter') add(); };
document.getElementById('delBtn').onclick = async () => {
  await post({ type: 'remove', uids: Array.from(picked) });
  picked.clear();
  fetchState();
};
document.getElementById('closeBtn').onclick = () => post({ type: 'close' });
fetchState();
setInterval(fetchState, 1200);
</script>
</body>
</html>
"""


def open_ups(_parent, rules, resolver, rule: str, toast_status, on_changed=None):
    """打开站点条目对应的 UP 主白名单窗口。"""
    site = up_site(rule)
    if not site:
        return
    key = WHITE_UPS
    title = f"{rule} · {tr('UP 主白名单')}"
    fetching: set[str] = set()

    def _label(uid: str) -> str:
        name = resolver.name(uid)
        return f"{name}  ({uid})" if name else uid

    def _build() -> list[dict]:
        uids = rules.up_items(key, site)
        pend = {(p["op"], p["item"]): p for p in rules.pending if p["list"] == key}
        rows = []
        todo = []
        for uid in uids:
            p = pend.get(("remove", f"{site}/{uid}"))
            lab = _label(uid)
            if p:
                lab += "    " + tr("将于 {at} 删除").format(at=f"{p['apply_at']:%m-%d %H:%M}")
            rows.append({"uid": uid, "label": lab})
            if not resolver.name(uid) and uid not in fetching:
                todo.append(uid)
        for (op, item), p in pend.items():
            if op == "add" and item.startswith(site + "/"):
                uid = item[len(site) + 1:]
                lab = _label(uid) + "    " + tr("将于 {at} 加入").format(at=f"{p['apply_at']:%m-%d %H:%M}")
                rows.append({"uid": uid, "label": lab})
                if not resolver.name(uid) and uid not in fetching:
                    todo.append(uid)
        if todo:
            fetching.update(todo)
            threading.Thread(
                target=lambda: [resolver.fetch_name(u) for u in todo],
                daemon=True,
                name="oit-up-names",
            ).start()
        return rows

    def _action(body: dict, ctrl: dict) -> dict:
        t = str(body.get("type") or "")
        if t == "add":
            text = str(body.get("text") or "").strip()
            if not text:
                return {"ok": True, "clear": False}
            status, item = rules.add(key, text)
            toast_status(status, key, item)
            if callable(on_changed):
                on_changed()
            return {"ok": True, "clear": status in ("applied", "staged", "cancelled")}
        if t == "remove":
            picks = [str(u) for u in (body.get("uids") or []) if u]
            if not picks:
                toast.info(tr("先在列表里选中要删除的项。"))
                return {"ok": True}
            statuses = [rules.remove(key, f"{site}/{uid}")[0] for uid in picks]
            for st in ("staged", "applied", "cancelled"):
                if st in statuses:
                    toast_status(st, key, f"{site}/{picks[-1]}" if len(picks) == 1 else None)
                    break
            else:
                toast_status(statuses[-1])
            if callable(on_changed):
                on_changed()
            return {"ok": True}
        if t == "close":
            ctrl["close"]()
            return {"ok": True}
        return {"ok": False}

    web_modal.open_custom_window(
        title=title,
        html_provider=lambda tok: _HTML.replace("__VARS__", web_modal.theme_css_vars()).replace("__TOKEN__", json.dumps(tok)),
        get_state=lambda: {"title": title, "rows": _build()},
        handle_action=_action,
        width=500,
        height=460,
        block=False,
        thread_name="oit-up-dlg",
    )
