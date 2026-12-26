# -*- coding: utf-8 -*-
"""音色合成弹窗（零 Tkinter：提示词设计或上传录音克隆，试听后应用到父配置）。"""

from __future__ import annotations

import copy
import json
import shutil
import threading

import ai_voice
import ai_voice_design
import tempstore
import win32_dialogs
from i18n import tr
from . import web_modal

_HTML = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<title>音色合成</title>
<style>
  :root { __VARS__ }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body { height: 100%; background: var(--bg); color: var(--text);
    font-family: "Microsoft YaHei UI", "Segoe UI", system-ui, sans-serif; font-size: 13.5px; }
  body { display: flex; flex-direction: column; padding: 16px 18px; gap: 10px; }
  .scroll { flex: 1; overflow-y: auto; display: flex; flex-direction: column; gap: 10px; padding-right: 4px; }
  label.lbl { font-size: 12.5px; color: var(--dim); font-weight: 600; display: block; margin-bottom: 3px; }
  .modes { display: flex; gap: 16px; }
  input[type=text], textarea {
    width: 100%; border: 1px solid var(--border); background: var(--card); color: var(--text);
    border-radius: 8px; padding: 7px 10px; font: inherit; outline: none;
  }
  textarea { min-height: 70px; resize: vertical; }
  .row { display: flex; gap: 8px; align-items: center; }
  .status { font-size: 12.5px; color: var(--dim); min-height: 18px; white-space: pre-wrap; }
  .foot { display: flex; justify-content: space-between; gap: 8px; padding-top: 8px; border-top: 1px solid var(--border); }
  .grp { display: flex; gap: 8px; }
  button { border: 1px solid var(--border); background: var(--card); color: var(--text);
    border-radius: 8px; padding: 7px 14px; font: inherit; cursor: pointer; }
  button.primary { background: var(--accent-fill); border-color: var(--accent-fill); color: var(--on-accent); font-weight: 600; }
  button:disabled { opacity: 0.45; cursor: not-allowed; }
</style>
</head>
<body>
  <div class="scroll">
    <div class="modes">
      <label><input type="radio" name="mode" value="prompt" checked /> 提示词模式</label>
      <label><input type="radio" name="mode" value="clone" /> 克隆模式</label>
    </div>
    <div id="promptBox">
      <label class="lbl">声音描述</label>
      <textarea id="desc" placeholder="描述音色、语速、情绪质感…"></textarea>
    </div>
    <div id="cloneBox" style="display:none">
      <label class="lbl">录音文件（10 秒至 5 分钟，最大 20 MB）</label>
      <div class="row">
        <button id="pickBtn">选择录音</button>
        <span id="fileName" style="font-size:12.5px;color:var(--dim);overflow:hidden;text-overflow:ellipsis"></span>
      </div>
      <div style="margin-top:8px">
        <label class="lbl">已有文件 ID（file_id，可代替上传）</label>
        <input id="fileId" type="text" />
      </div>
    </div>
    <div>
      <label class="lbl">新音色 ID（可留空）</label>
      <input id="reqId" type="text" />
    </div>
    <div>
      <label class="lbl">试听文本（最多 500 字）</label>
      <textarea id="words">你好，这是我的声音。</textarea>
    </div>
    <div>
      <label class="lbl">生成的音色 ID（voice_id）</label>
      <input id="result" type="text" readonly />
    </div>
    <div id="status" class="status"></div>
  </div>
  <div class="foot">
    <div class="grp">
      <button id="genBtn">合成音色</button>
      <button id="playBtn" disabled>试听</button>
    </div>
    <div class="grp">
      <button id="closeBtn">关闭</button>
      <button class="primary" id="useBtn" disabled>使用此音色</button>
    </div>
  </div>
<script>
const TOKEN = __TOKEN__;
async function post(body) {
  const r = await fetch('/api/action?token=' + encodeURIComponent(TOKEN), {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)
  });
  return r.json();
}
function curMode() {
  const el = document.querySelector('input[name="mode"]:checked');
  return el ? el.value : 'prompt';
}
function syncMode() {
  const m = curMode();
  document.getElementById('promptBox').style.display = m === 'prompt' ? 'block' : 'none';
  document.getElementById('cloneBox').style.display = m === 'clone' ? 'block' : 'none';
}
document.querySelectorAll('input[name="mode"]').forEach(r => r.onchange = syncMode);
function render(s) {
  document.getElementById('fileName').textContent = s.file || '';
  if (s.file_id && !document.getElementById('fileId').matches(':focus')) document.getElementById('fileId').value = s.file_id;
  document.getElementById('result').value = s.voice_id || '';
  document.getElementById('status').textContent = s.status || '';
  document.getElementById('genBtn').disabled = !!s.busy;
  document.getElementById('playBtn').disabled = !!s.busy || !s.has_audio;
  document.getElementById('useBtn').disabled = !!s.busy || !s.voice_id;
}
async function fetchState() {
  const r = await fetch('/api/state?token=' + encodeURIComponent(TOKEN));
  const j = await r.json();
  if (j && j.ok) render(j.state);
}
document.getElementById('pickBtn').onclick = async () => { await post({ type: 'pick' }); fetchState(); };
document.getElementById('genBtn').onclick = async () => {
  await post({
    type: 'generate',
    mode: curMode(),
    desc: document.getElementById('desc').value,
    file_id: document.getElementById('fileId').value,
    req_id: document.getElementById('reqId').value,
    words: document.getElementById('words').value,
  });
  fetchState();
};
document.getElementById('playBtn').onclick = async () => { await post({ type: 'play' }); fetchState(); };
document.getElementById('useBtn').onclick = () => post({ type: 'use' });
document.getElementById('closeBtn').onclick = () => post({ type: 'close' });
fetchState();
setInterval(fetchState, 400);
</script>
</body>
</html>
"""


def open_voice_design(_parent, profile, apply, play_allowed=lambda: True):
    """打开音色合成弹窗，点击「使用此音色」时回调 apply(voice_id)。"""
    preview_dir = tempstore.mkdtemp("misc", prefix="voice_preview_")
    preview = ai_voice.Voice(preview_dir)
    preview.play_allowed = play_allowed
    state = {
        "busy": False, "audio": b"", "profile": None, "file": "",
        "file_id": "", "voice_id": "", "words": "", "status": "",
    }
    lock = threading.Lock()

    def _get_state() -> dict:
        with lock:
            if not preview.play_allowed() and preview.play_state in ("loading", "playing"):
                preview.stop()
                state["status"] = tr("仅可在空闲或休息期间播放语音。")
            if preview.play_state == "failed":
                state["status"] = tr(preview.error)
                preview.play_state = "idle"
            return {
                "busy": state["busy"],
                "file": state["file"],
                "file_id": state["file_id"],
                "voice_id": state["voice_id"],
                "has_audio": state["profile"] is not None,
                "status": state["status"],
            }

    def _action(body: dict, ctrl: dict) -> dict:
        t = str(body.get("type") or "")
        if t == "pick":
            p = win32_dialogs.open_file(title=tr("选择录音"), filetypes=[(tr("录音文件"), "*.mp3 *.m4a *.wav")])
            if p:
                with lock:
                    state["file"] = p
                    state["file_id"] = ""
            return {"ok": True}
        if t == "generate":
            with lock:
                if state["busy"]:
                    return {"ok": True}
                words = str(body.get("words") or "")
                if not words.strip() or len(words) > 500:
                    state["status"] = tr("请填写不超过 500 字的试听文本。")
                    return {"ok": True}
                p = copy.deepcopy(profile)
                chosen_mode = str(body.get("mode") or "prompt")
                desc = str(body.get("desc") or "")
                fid = str(body.get("file_id") or "")
                vid = str(body.get("req_id") or "")
                path = state["file"]
                state["busy"] = True
                state["status"] = tr("正在合成音色…")

            def work():
                try:
                    uploaded = ai_voice_design.upload(p, path) if chosen_mode == "clone" and not fid and path else fid
                    created_id, audio = ai_voice_design.create(p, chosen_mode, desc, uploaded, vid, words)
                    with lock:
                        preview.clear("preview")
                        p.update(id="preview", voice_id=created_id)
                        state.update(busy=False, voice_id=created_id, file_id=uploaded,
                                     audio=audio, profile=p, words=words, status=tr("音色已创建，可试听或使用。"))
                except Exception as e:
                    err = str(e).replace(p.get("api_key") or "\0", "***") if isinstance(e, ValueError) else tr("音色合成失败，请检查网络和配置。")
                    with lock:
                        state["busy"] = False
                        state["status"] = err
                if callable(ctrl.get("notify")):
                    ctrl["notify"]()

            threading.Thread(target=work, name="oit-voice-design", daemon=True).start()
            return {"ok": True}
        if t == "play":
            if not preview.play_allowed():
                with lock:
                    state["status"] = tr("仅可在空闲或休息期间播放语音。")
                return {"ok": True}
            with lock:
                if not state["profile"]:
                    return {"ok": True}
                prof_snap = dict(state["profile"])
                audio = state["audio"]
                vid = state["voice_id"]
                words = state["words"]
            preview.stop()
            preview.data.update(enabled=True, profiles=[prof_snap], assign={"preview": "preview"})
            preview.generate = lambda _p, w: audio or ai_voice.synthesize(_p, w)
            preview.play("preview", {"role": "ai", "uid": vid, "text": words})
            return {"ok": True}
        if t == "use":
            with lock:
                vid = state["voice_id"]
            if vid:
                apply(vid)
                ctrl["close"]()
            return {"ok": True}
        if t == "close":
            ctrl["close"]()
            return {"ok": True}
        return {"ok": False}

    def _cleanup():
        try:
            preview.close()
        finally:
            shutil.rmtree(preview_dir, ignore_errors=True)

    web_modal.open_custom_window(
        title=tr("音色合成"),
        html_provider=lambda tok: _HTML.replace("__VARS__", web_modal.theme_css_vars()).replace("__TOKEN__", json.dumps(tok)),
        get_state=_get_state,
        handle_action=_action,
        width=600,
        height=640,
        on_close=_cleanup,
        block=True,
        thread_name="oit-voice-design-dlg",
    )
