# -*- coding: utf-8 -*-
"""网络规则管理弹窗（零 Tkinter，基于 pages.web_modal）。"""

from __future__ import annotations

import json

import config
import toast
import win32_dialogs
from i18n import tr
from netproxy import BLACK_APPS, BLACK_DOMAINS, WHITE_APPS, WHITE_DOMAINS
from netproxy.rules import up_site
from . import ai_dialogs, up_dialog, web_modal

_HTML = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<title>规则</title>
<style>
  :root { __VARS__ }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body { height: 100%; background: var(--bg); color: var(--text);
    font-family: "Microsoft YaHei UI", "Segoe UI", system-ui, sans-serif; font-size: 13px; }
  body { display: flex; flex-direction: column; padding: 14px 16px; gap: 10px; }
  .bar { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
  .grid { flex: 1; display: grid; grid-template-columns: 1fr 1fr; gap: 12px; min-height: 0; }
  .panel { background: var(--card); border: 1px solid var(--border); border-radius: 10px;
    padding: 10px; display: flex; flex-direction: column; gap: 8px; min-height: 0; }
  .ptitle { font-weight: 700; font-size: 13.5px; }
  .list { flex: 1; overflow-y: auto; border: 1px solid var(--border); border-radius: 7px; padding: 4px; background: var(--bg); }
  .row { display: flex; align-items: center; gap: 6px; padding: 5px 7px; border-radius: 6px; }
  .row:hover { background: rgba(128,128,128,.08); }
  .row span { flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .add { display: flex; gap: 6px; }
  input[type=text] { flex: 1; border: 1px solid var(--border); background: var(--bg); color: var(--text);
    border-radius: 7px; padding: 6px 9px; font: inherit; outline: none; }
  button { border: 1px solid var(--border); background: var(--card); color: var(--text);
    border-radius: 7px; padding: 6px 11px; font: inherit; font-size: 12.5px; cursor: pointer; }
  button.primary { background: var(--accent-fill); border-color: var(--accent-fill); color: var(--on-accent); font-weight: 600; }
  .pend { font-size: 12px; color: var(--dim); max-height: 82px; overflow-y: auto; }
</style>
</head>
<body>
  <div class="bar">
    <button id="mBlack">黑名单模式</button>
    <button id="mWhite">白名单模式</button>
    <button id="aiBtn">AI 建议</button>
    <button id="cancelPendBtn" style="margin-left:auto">撤销待生效修改</button>
  </div>
  <div id="pend" class="pend"></div>
  <div class="grid">
    <div class="panel">
      <div id="domTitle" class="ptitle">网站</div>
      <div id="domList" class="list"></div>
      <div class="add"><input id="domIn" type="text" placeholder="输入域名…" /><button class="primary" id="domAdd">添加</button></div>
      <div class="bar"><button id="domDel">删除选中</button><button id="upsBtn">UP 主白名单</button></div>
    </div>
    <div class="panel">
      <div id="appTitle" class="ptitle">应用</div>
      <div id="appList" class="list"></div>
      <div class="add"><input id="appIn" type="text" placeholder="输入进程名 (如 app.exe)" /><button class="primary" id="appAdd">添加</button></div>
      <div class="bar"><button id="appPick">浏览…</button><button id="appDel">删除选中</button></div>
    </div>
  </div>
<script>
const TOKEN = __TOKEN__;
const picked = { dom: new Set(), app: new Set() };
async function post(b) {
  const r = await fetch('/api/action?token=' + encodeURIComponent(TOKEN), {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(b)
  });
  return r.json();
}
function fillList(boxId, items, bucket) {
  const box = document.getElementById(boxId); box.replaceChildren();
  for (const it of (items || [])) {
    const lab = document.createElement('label'); lab.className = 'row';
    const cb = document.createElement('input'); cb.type = 'checkbox'; cb.checked = picked[bucket].has(it.item);
    cb.onchange = () => { cb.checked ? picked[bucket].add(it.item) : picked[bucket].delete(it.item); };
    const sp = document.createElement('span'); sp.textContent = it.label;
    lab.append(cb, sp); box.appendChild(lab);
  }
}
function render(s) {
  const blk = s.mode !== 'whitelist';
  document.getElementById('mBlack').classList.toggle('primary', blk);
  document.getElementById('mWhite').classList.toggle('primary', !blk);
  document.getElementById('domTitle').textContent = blk ? '黑名单网站' : '白名单网站';
  document.getElementById('appTitle').textContent = blk ? '黑名单应用' : '白名单应用';
  fillList('domList', s.domains, 'dom');
  fillList('appList', s.apps, 'app');
  document.getElementById('pend').textContent = s.pending_text || '';
}
async function load() {
  const j = await (await fetch('/api/state?token=' + encodeURIComponent(TOKEN))).json();
  if (j && j.ok) render(j.state);
}
document.getElementById('mBlack').onclick = async () => { await post({ type: 'mode', mode: 'blacklist' }); load(); };
document.getElementById('mWhite').onclick = async () => { await post({ type: 'mode', mode: 'whitelist' }); load(); };
document.getElementById('aiBtn').onclick = () => post({ type: 'ai' });
document.getElementById('cancelPendBtn').onclick = async () => { await post({ type: 'cancel_pending' }); load(); };
document.getElementById('domAdd').onclick = async () => {
  const v = document.getElementById('domIn').value.trim(); if (!v) return;
  await post({ type: 'add', kind: 'dom', item: v }); document.getElementById('domIn').value = ''; load();
};
document.getElementById('appAdd').onclick = async () => {
  const v = document.getElementById('appIn').value.trim(); if (!v) return;
  await post({ type: 'add', kind: 'app', item: v }); document.getElementById('appIn').value = ''; load();
};
document.getElementById('appPick').onclick = async () => { await post({ type: 'pick_app' }); load(); };
document.getElementById('domDel').onclick = async () => {
  await post({ type: 'remove', kind: 'dom', items: Array.from(picked.dom) }); picked.dom.clear(); load();
};
document.getElementById('appDel').onclick = async () => {
  await post({ type: 'remove', kind: 'app', items: Array.from(picked.app) }); picked.app.clear(); load();
};
document.getElementById('upsBtn').onclick = () => post({ type: 'ups', items: Array.from(picked.dom) });
load();
</script>
</body>
</html>
"""


def open_rules_window(proxy, *, settings=None, sync=None, on_changed=None, on_close=None):
    """打开零 Tkinter 的网络规则编辑窗口。"""
    rules = proxy.rules

    def _toast_status(status: str, key=None, item=None):
        if status == "applied":
            toast.success(tr("已生效。"))
        elif status == "staged":
            toast.info(tr("已提交，冷静期后生效。"))
        elif status == "cancelled":
            toast.info(tr("已撤销。"))
        elif status == "exists":
            toast.info(tr("已在名单中。"))
        elif status:
            toast.warn(tr(status))

    def _mode() -> str:
        if settings is not None:
            return str(settings.effective("FILTER_MODE") or getattr(config, "FILTER_MODE", "blacklist"))
        return str(getattr(config, "FILTER_MODE", "blacklist"))

    def _state() -> dict:
        m = _mode()
        dkey, akey = (WHITE_DOMAINS, WHITE_APPS) if m == "whitelist" else (BLACK_DOMAINS, BLACK_APPS)
        pend = rules.pending or []
        def _rows(k):
            out = []
            for it in rules.items(k):
                tag = " (待删除)" if any(p["list"] == k and p["op"] == "remove" and p["item"] == it for p in pend) else ""
                out.append({"item": it, "label": it + tag})
            for p in pend:
                if p["list"] == k and p["op"] == "add":
                    out.append({"item": p["item"], "label": f"⏳ {p['item']} (将于 {p['apply_at']:%m-%d %H:%M} 加入)"})
            return out
        pt = f"待生效修改：{len(pend)} 项" if pend else ""
        return {"mode": m, "domains": _rows(dkey), "apps": _rows(akey), "pending_text": pt}

    def _action(body: dict, ctrl: dict) -> dict:
        t = str(body.get("type") or "")
        m = _mode()
        dkey, akey = (WHITE_DOMAINS, WHITE_APPS) if m == "whitelist" else (BLACK_DOMAINS, BLACK_APPS)
        if t == "mode":
            nm = str(body.get("mode") or "blacklist")
            if settings is not None:
                settings.set("FILTER_MODE", nm)
            if callable(on_changed):
                on_changed()
            return {"ok": True}
        if t == "add":
            k = akey if body.get("kind") == "app" else dkey
            st, it = rules.add(k, str(body.get("item") or "").strip())
            _toast_status(st, k, it)
            if callable(on_changed):
                on_changed()
            return {"ok": True}
        if t == "remove":
            k = akey if body.get("kind") == "app" else dkey
            for it in (body.get("items") or []):
                rules.remove(k, str(it))
            if callable(on_changed):
                on_changed()
            return {"ok": True}
        if t == "pick_app":
            fp = win32_dialogs.open_file(title=tr("选择程序"), filetypes=[(tr("程序"), "*.exe"), (tr("所有文件"), "*.*")])
            if fp:
                import os
                st, it = rules.add(akey, os.path.basename(fp))
                _toast_status(st, akey, it)
                if callable(on_changed):
                    on_changed()
            return {"ok": True}
        if t == "ups":
            picks = [str(x) for x in (body.get("items") or [])]
            target = next((x for x in picks if up_site(x)), "")
            if not target:
                toast.info(tr("请先勾选一个支持 UP 主白名单的站点（如 bilibili.com）。"))
                return {"ok": True}
            up_dialog.open_ups(None, rules, proxy.up, target, _toast_status, on_changed=on_changed)
            return {"ok": True}
        if t == "ai":
            import ai_assist
            cfg = ai_assist.AIConfig(proxy.data_dir)
            ai_dialogs.open_suggest(None, cfg, rules, m, on_done=on_changed)
            return {"ok": True}
        if t == "cancel_pending":
            rules.cancel_pending()
            toast.info(tr("已撤销待生效修改。"))
            if callable(on_changed):
                on_changed()
            return {"ok": True}
        if t == "close":
            ctrl["close"]()
            return {"ok": True}
        return {"ok": False}

    return web_modal.open_custom_window(
        title=tr("规则"),
        html_provider=lambda tok: _HTML.replace("__VARS__", web_modal.theme_css_vars()).replace("__TOKEN__", json.dumps(tok)),
        get_state=_state,
        handle_action=_action,
        width=920,
        height=640,
        on_close=on_close,
        thread_name="oit-rules-win",
    )
