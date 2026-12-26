# -*- coding: utf-8 -*-
"""文件通道（零 Tkinter，基于 win32_dialogs + pages.web_modal）。"""

from __future__ import annotations

import json
import os
import threading

import toast
import win32_dialogs
from i18n import tr
from . import web_modal


def fmt_size(n: int) -> str:
    n = float(n)
    for unit in ("B", "KB", "MB"):
        if n < 1024:
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.2f} GB"


_WHY = {
    "old": "对方的 OIT 版本太旧，收不了文件。",
    "size": "文件太大（最多 1 GB）。",
    "unpaired": "已经不是绑定的设备了。",
    "unsupported": "对方收不了文件。",
    "busy": "对方正忙，稍后再试。",
}

_HTML = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<title>文件通道</title>
<style>
  :root { __VARS__ }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body { height: 100%; background: var(--bg); color: var(--text);
    font-family: "Microsoft YaHei UI", "Segoe UI", system-ui, sans-serif; font-size: 13.5px; }
  body { display: flex; flex-direction: column; padding: 18px 20px; gap: 12px; }
  .head { font-size: 16px; font-weight: 700; }
  label { font-size: 12.5px; color: var(--dim); }
  select { width: 100%; border: 1px solid var(--border); background: var(--card); color: var(--text);
    border-radius: 8px; padding: 7px 10px; font: inherit; }
  .row { display: flex; align-items: center; gap: 8px; }
  .path { flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .foot { margin-top: auto; display: flex; justify-content: flex-end; gap: 8px; }
  button { border: 1px solid var(--border); background: var(--card); color: var(--text);
    border-radius: 8px; padding: 7px 14px; font: inherit; cursor: pointer; }
  button.primary { background: var(--accent-fill); border-color: var(--accent-fill); color: var(--on-accent); font-weight: 600; }
  button:disabled { opacity: 0.45; cursor: not-allowed; }
</style>
</head>
<body>
  <div class="head">文件通道</div>
  <div>
    <label>发给</label>
    <select id="who"></select>
  </div>
  <div>
    <label>文件 / 图片</label>
    <div class="row" style="margin-top:4px">
      <div id="path" class="path">还没有选择</div>
      <button id="pickBtn">选择文件…</button>
    </div>
  </div>
  <div class="foot">
    <button id="closeBtn">关闭</button>
    <button class="primary" id="sendBtn">发送</button>
  </div>
<script>
const TOKEN = __TOKEN__;
let lastPeers = '';
async function post(body) {
  const r = await fetch('/api/action?token=' + encodeURIComponent(TOKEN), {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)
  });
  return r.json();
}
function render(s) {
  const sig = JSON.stringify(s.peers || []);
  if (sig !== lastPeers) {
    lastPeers = sig;
    const sel = document.getElementById('who');
    sel.replaceChildren();
    (s.peers || []).forEach((p, i) => {
      const o = document.createElement('option');
      o.value = String(i); o.textContent = p.label;
      sel.appendChild(o);
    });
  }
  document.getElementById('path').textContent = s.file_label || '还没有选择';
  document.getElementById('sendBtn').disabled = !!s.sending || !s.file_path;
}
async function fetchState() {
  const r = await fetch('/api/state?token=' + encodeURIComponent(TOKEN));
  const j = await r.json();
  if (j && j.ok) render(j.state);
}
document.getElementById('pickBtn').onclick = async () => { await post({ type: 'pick' }); fetchState(); };
document.getElementById('sendBtn').onclick = async () => {
  await post({ type: 'send', index: Number(document.getElementById('who').value || 0) });
  fetchState();
};
document.getElementById('closeBtn').onclick = () => post({ type: 'close' });
fetchState();
</script>
</body>
</html>
"""


class FileChannel:
    """发送对话框与接收文件提示（零 Tkinter）。"""

    def __init__(self, app):
        self.app = app
        self._ctrl = None

    def open(self):
        sync = self.app.sync
        peers = sync.peers()
        if not peers:
            toast.info(tr("还没有绑定的设备（设置 → 基本设置 → 设备同步）。"))
            return
        if self._ctrl and not self._ctrl.get("closed"):
            win = self._ctrl.get("win")
            if win is not None:
                win.lift()
            return
        online = {d["id"]: d for d in sync.device_states()}
        ids = list(peers)
        peer_rows = []
        for pid in ids:
            st = online.get(pid) or {}
            name = str(peers[pid].get("name") or st.get("name") or "?")
            peer_rows.append({"id": pid, "name": name, "label": name + ("" if st.get("online") else " · 离线")})
        state = {"path": "", "label": "还没有选择", "sending": False}

        def _action(body: dict, ctrl: dict) -> dict:
            t = str(body.get("type") or "")
            if t == "pick":
                p = win32_dialogs.open_file(title=tr("选择要发送的文件"), parent=getattr(self.app, "root", None))
                if p and os.path.isfile(p):
                    state["path"] = p
                    state["label"] = f"{os.path.basename(p)} ({fmt_size(os.path.getsize(p))})"
                return {"ok": True}
            if t == "send":
                p = state["path"]
                if not p or not os.path.isfile(p):
                    toast.warn(tr("先选择一个文件。"))
                    return {"ok": True}
                idx = max(0, min(len(peer_rows) - 1, int(body.get("index") or 0)))
                pid, name = peer_rows[idx]["id"], peer_rows[idx]["name"]
                state["sending"] = True

                def _run():
                    self._send(pid, name, p)
                    state["sending"] = False
                    if callable(ctrl.get("notify")):
                        ctrl["notify"]()

                threading.Thread(target=_run, daemon=True).start()
                return {"ok": True}
            if t == "close":
                ctrl["close"]()
                return {"ok": True}
            return {"ok": False}

        self._ctrl = web_modal.open_custom_window(
            title=tr("文件通道"),
            html_provider=lambda tok: _HTML.replace("__VARS__", web_modal.theme_css_vars()).replace("__TOKEN__", json.dumps(tok)),
            get_state=lambda: {"peers": peer_rows, "file_path": state["path"], "file_label": state["label"], "sending": state["sending"]},
            handle_action=_action,
            width=440,
            height=260,
            resizable=False,
            thread_name="oit-file-channel",
        )

    def _send(self, pid: str, name: str, path: str):
        try:
            why = self.app.sync.send_file(pid, path)
            err = ""
        except Exception as e:
            why, err = "error", str(e) or type(e).__name__

        def done():
            if why == "sent":
                toast.success(tr("已发给 {who}: {name}，等对方接收。", who=name, name=os.path.basename(path)))
            elif why == "error":
                toast.warn(tr("发送失败: {e}", e=err))
            else:
                toast.warn(tr(_WHY.get(why, "对方没有接收。")))

        self.app._on_main(done)

    def offered(self, pid: str, who: str, o: dict) -> str:
        msg = tr("{who} 发来文件: {name} ({size})", who=who, name=o["name"], size=fmt_size(o["size"]))
        toast.notice(tr("收到文件"), msg, [
            (tr("保存…"), lambda: self._save(pid, who, o), True),
            (tr("拒绝"), None, False),
        ])
        return ""

    def _save(self, pid: str, who: str, o: dict):
        ext = os.path.splitext(o["name"])[1]
        dest = win32_dialogs.save_file(
            title=tr("保存 {who} 发来的文件", who=who),
            initialfile=o["name"],
            defaultextension=ext,
            filetypes=[(ext or "*", "*" + ext), ("*", "*")] if ext else [("*", "*")],
            parent=getattr(self.app, "root", None),
        )
        if not dest:
            return
        toast.info(tr("正在接收 {name}…", name=o["name"]))

        def run():
            try:
                self.app.sync.fetch_file(pid, o, dest)
                err = ""
            except Exception as e:
                err = str(e) or type(e).__name__
            self.app._on_main(
                lambda: toast.warn(tr("接收失败: {e}", e=err)) if err
                else toast.success(tr("已保存: {path}", path=dest))
            )

        threading.Thread(target=run, daemon=True).start()

    def delivered(self, who: str, name: str):
        toast.success(tr("{who} 已收到 {name}。", who=who, name=name))
