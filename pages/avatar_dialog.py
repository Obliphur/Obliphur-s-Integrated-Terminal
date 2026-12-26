# -*- coding: utf-8 -*-
"""选头像与方形裁剪弹窗（零 Tkinter，基于 win32_dialogs + pages.web_modal）。"""

from __future__ import annotations

import json
import mimetypes
import os
import urllib.parse

import avatar
import toast
import win32_dialogs
from i18n import tr
from . import web_modal

OUT_PX = 256
ZOOM_MAX = 0.1

_HTML = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<title>截取头像</title>
<style>
  :root { __VARS__ }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body { height: 100%; background: var(--bg); color: var(--text);
    font-family: "Microsoft YaHei UI", "Segoe UI", system-ui, sans-serif; font-size: 13px; }
  body { display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 12px; padding: 16px; }
  canvas { border: 1px solid var(--border); border-radius: 10px; background: var(--card); cursor: grab; touch-action: none; }
  canvas:active { cursor: grabbing; }
  .ctrl { width: 380px; display: flex; align-items: center; gap: 10px; }
  input[type=range] { flex: 1; }
  .acts { width: 380px; display: flex; justify-content: flex-end; gap: 8px; }
  button { border: 1px solid var(--border); background: var(--card); color: var(--text);
    border-radius: 8px; padding: 7px 16px; font: inherit; cursor: pointer; }
  button.primary { background: var(--accent-fill); border-color: var(--accent-fill); color: var(--on-accent); font-weight: 600; }
</style>
</head>
<body>
  <canvas id="cv" width="380" height="380"></canvas>
  <div class="ctrl">
    <span>缩放</span>
    <input id="zoom" type="range" min="0" max="100" value="0" />
  </div>
  <div class="acts">
    <button id="cancelBtn">取消</button>
    <button class="primary" id="okBtn">确定</button>
  </div>
<script>
const TOKEN = __TOKEN__;
const S = 380;
const ZOOM_MAX = 0.1;
const cv = document.getElementById('cv');
const ctx = cv.getContext('2d');
const img = new Image();
let cx = 0, cy = 0, z = 0, drag = null;

function side() { return Math.min(img.naturalWidth || 1, img.naturalHeight || 1) * Math.pow(ZOOM_MAX, z); }
function draw() {
  if (!img.naturalWidth) return;
  const s = side();
  cx = Math.min(Math.max(cx, s / 2), img.naturalWidth - s / 2);
  cy = Math.min(Math.max(cy, s / 2), img.naturalHeight - s / 2);
  ctx.clearRect(0, 0, S, S);
  ctx.drawImage(img, cx - s / 2, cy - s / 2, s, s, 0, 0, S, S);
  ctx.strokeStyle = '#ffffff';
  ctx.lineWidth = 2;
  ctx.strokeRect(1, 1, S - 2, S - 2);
}
img.onload = () => { cx = img.naturalWidth / 2; cy = img.naturalHeight / 2; draw(); };
img.src = '/src?token=' + encodeURIComponent(TOKEN);

cv.onpointerdown = (e) => { drag = [e.clientX, e.clientY]; cv.setPointerCapture(e.pointerId); };
cv.onpointermove = (e) => {
  if (!drag || !img.naturalWidth) return;
  const k = side() / S;
  cx -= (e.clientX - drag[0]) * k;
  cy -= (e.clientY - drag[1]) * k;
  drag = [e.clientX, e.clientY];
  draw();
};
cv.onpointerup = () => { drag = null; };
cv.onwheel = (e) => {
  e.preventDefault();
  z = Math.min(1, Math.max(0, z + (e.deltaY < 0 ? 0.05 : -0.05)));
  document.getElementById('zoom').value = String(Math.round(z * 100));
  draw();
};
document.getElementById('zoom').oninput = (e) => { z = Number(e.target.value) / 100; draw(); };
document.getElementById('cancelBtn').onclick = () => post({ type: 'cancel' });
document.getElementById('okBtn').onclick = () => post({ type: 'save', cx, cy, crop: side() });
async function post(body) {
  await fetch('/api/action?token=' + encodeURIComponent(TOKEN), {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)
  });
}
</script>
</body>
</html>
"""


def pick_avatar(parent, dest: str) -> bool:
    """选图并截取正方形 PNG 存到 dest，保存成功返回 True。"""
    path = win32_dialogs.open_file(
        title=tr("选择头像"),
        filetypes=[(tr("图片"), "*.png *.jpg *.jpeg *.bmp *.gif *.tif *.tiff"), (tr("所有文件"), "*.*")],
        parent=parent,
    )
    if not path:
        return False
    try:
        w, h = avatar.image_size(path)
    except OSError:
        toast.warn(tr("打不开这张图片。"))
        return False
    ctype = mimetypes.guess_type(path)[0] or "image/png"
    res = {"ok": False}

    def _extra(req_path: str):
        if req_path.split("?", 1)[0] == "/src":
            with open(path, "rb") as f:
                return 200, f.read(), ctype
        return None

    def _action(body: dict, ctrl: dict) -> dict:
        t = str(body.get("type") or "")
        if t == "cancel":
            ctrl["close"]()
            return {"ok": True}
        if t == "save":
            cx = float(body.get("cx") or (w / 2))
            cy = float(body.get("cy") or (h / 2))
            crop = max(16.0, float(body.get("crop") or min(w, h)))
            try:
                avatar.render(path, dest, cx, cy, crop, OUT_PX, circle=False)
                avatar.render_full(path, avatar.full_path(dest), 4096)
            except OSError:
                toast.warn(tr("保存头像失败。"))
                return {"ok": False}
            res["ok"] = True
            ctrl["close"]()
            return {"ok": True}
        return {"ok": False}

    web_modal.open_custom_window(
        title=tr("截取头像"),
        html_provider=lambda tok: _HTML.replace("__VARS__", web_modal.theme_css_vars()).replace("__TOKEN__", json.dumps(tok)),
        get_state=lambda: {"w": w, "h": h},
        handle_action=_action,
        extra_get=_extra,
        width=440,
        height=510,
        resizable=False,
        topmost=True,
        block=True,
        thread_name="oit-avatar-crop",
    )
    return bool(res["ok"])
