# -*- coding: utf-8 -*-
"""人设简介查看与 AI 创建人设弹窗（零 Tkinter，基于 pages.web_modal）。"""

from __future__ import annotations

import json
import threading

import ai_assist
from comm import comm_author
from i18n import tr
from . import web_modal

_PROFILE_HTML = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<title>人设简介</title>
<style>
  :root { __VARS__ }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body { height: 100%; background: var(--bg); color: var(--text);
    font-family: "Microsoft YaHei UI", "Segoe UI", system-ui, sans-serif; font-size: 13.5px; }
  body { display: flex; flex-direction: column; padding: 18px 20px; gap: 12px; }
  .txt { flex: 1; overflow-y: auto; background: var(--card); border: 1px solid var(--border);
    border-radius: 10px; padding: 14px; line-height: 1.6; white-space: pre-wrap; }
  .foot { display: flex; justify-content: flex-end; }
  button { border: 1px solid var(--border); background: var(--accent-fill); color: var(--on-accent);
    border-radius: 8px; padding: 7px 16px; font: inherit; font-weight: 600; cursor: pointer; }
</style>
</head>
<body>
  <div id="txt" class="txt"></div>
  <div class="foot"><button id="closeBtn">关闭</button></div>
<script>
const TOKEN = __TOKEN__;
fetch('/api/state?token=' + encodeURIComponent(TOKEN)).then(r => r.json()).then(j => {
  if (j && j.ok) document.getElementById('txt').textContent = j.state.text || '';
});
document.getElementById('closeBtn').onclick = () => fetch('/api/action?token=' + encodeURIComponent(TOKEN), {
  method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({ type: 'close' })
});
</script>
</body>
</html>
"""


def open_profile(_parent, text: str):
    web_modal.open_custom_window(
        title=tr("人设简介"),
        html_provider=lambda tok: _PROFILE_HTML.replace("__VARS__", web_modal.theme_css_vars()).replace("__TOKEN__", json.dumps(tok)),
        get_state=lambda: {"text": text or tr("当前人设还没有简介。")},
        handle_action=lambda b, c: (c["close"](), {"ok": True})[1] if b.get("type") == "close" else {"ok": True},
        width=600,
        height=360,
        block=False,
        thread_name="oit-profile-dlg",
    )


_CREATE_HTML = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<title>创建人设</title>
<style>
  :root { __VARS__ }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body { height: 100%; background: var(--bg); color: var(--text);
    font-family: "Microsoft YaHei UI", "Segoe UI", system-ui, sans-serif; font-size: 13.5px; }
  body { display: flex; flex-direction: column; padding: 16px 18px; gap: 10px; }
  .scroll { flex: 1; overflow-y: auto; display: flex; flex-direction: column; gap: 10px; padding-right: 4px; }
  label.lbl { font-size: 12.5px; color: var(--dim); font-weight: 600; display: block; margin-bottom: 3px; }
  input[type=text], textarea {
    width: 100%; border: 1px solid var(--border); background: var(--card); color: var(--text);
    border-radius: 8px; padding: 7px 10px; font: inherit; outline: none;
  }
  textarea { min-height: 90px; resize: vertical; }
  .card { background: var(--card); border: 1px solid var(--border); border-radius: 10px; padding: 12px; display: flex; flex-direction: column; gap: 6px; }
  .row { display: flex; gap: 14px; align-items: center; }
  .tabs { display: flex; gap: 6px; flex-wrap: wrap; }
  .tab { padding: 5px 10px; border: 1px solid var(--border); background: var(--card); border-radius: 7px; cursor: pointer; font-size: 12.5px; }
  .tab.active { background: var(--accent-fill); border-color: var(--accent-fill); color: var(--on-accent); font-weight: 600; }
  .status { font-size: 12.5px; color: var(--dim); white-space: pre-wrap; min-height: 18px; }
  .foot { display: flex; justify-content: flex-end; gap: 8px; padding-top: 8px; border-top: 1px solid var(--border); }
  button { border: 1px solid var(--border); background: var(--card); color: var(--text);
    border-radius: 8px; padding: 7px 14px; font: inherit; cursor: pointer; }
  button.primary { background: var(--accent-fill); border-color: var(--accent-fill); color: var(--on-accent); font-weight: 600; }
  button:disabled { opacity: 0.45; cursor: not-allowed; }
</style>
</head>
<body>
  <div id="phase1" class="scroll">
    <div><label class="lbl">人设名称</label><input id="name" type="text" /></div>
    <div class="row">
      <label><input type="radio" name="mode" value="detailed" checked /> 详细（面面俱到）</label>
      <label><input type="radio" name="mode" value="brief" /> 简略（基础人设 + 轻范例）</label>
    </div>
    <div class="card">
      <label class="lbl">亲密动作最高开放程度</label>
      <div id="intTitle" style="font-weight:700;color:var(--accent)"></div>
      <input id="intScale" type="range" min="0" max="0" step="1" value="0" />
      <div id="intDesc" class="status"></div>
      <div id="intFit" class="status"></div>
      <label id="consentWrap" style="display:flex;gap:8px;align-items:center;margin-top:4px">
        <input id="consent" type="checkbox" /> <span id="consentLbl"></span>
      </label>
    </div>
    <div><label class="lbl">创作要求</label><textarea id="req"></textarea></div>
    <div><label class="lbl">人设简介（可手写，留空由 AI 生成）</label><textarea id="manual" style="min-height:64px"></textarea></div>
  </div>
  <div id="phase2" class="scroll" style="display:none">
    <div id="tabs" class="tabs"></div>
    <textarea id="editor" style="flex:1;min-height:260px;font-family:Consolas,monospace;font-size:12.5px"></textarea>
    <div class="row">
      <textarea id="revIn" style="min-height:54px;flex:1" placeholder="输入修改意见，让 AI 调整…"></textarea>
      <button id="revBtn">发送修改</button>
    </div>
  </div>
  <div id="status" class="status"></div>
  <div class="foot">
    <button id="cancelBtn">取消</button>
    <button class="primary" id="submitBtn">生成草稿</button>
  </div>
<script>
const TOKEN = __TOKEN__;
const FILE_KEYS = [
  ['persona','主人设 (.txt)'], ['background','背景 (_background.txt)'],
  ['example','范例 (_example.txt)'], ['templates','模板 (_templates.json)'],
  ['profile','简介 (_profile.txt)'], ['wardrobe','衣柜 (_wardrobe.txt)'],
];
let st = null, curTab = 'persona', draft = {};
async function post(body) {
  const r = await fetch('/api/action?token=' + encodeURIComponent(TOKEN), {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)
  });
  return r.json();
}
function syncIntimacy() {
  if (!st || !st.levels) return;
  const idx = Number(document.getElementById('intScale').value || 0);
  const info = st.levels[idx] || st.levels[0];
  document.getElementById('intTitle').textContent = info.title;
  document.getElementById('intDesc').textContent = info.desc;
  document.getElementById('intFit').textContent = info.fit;
  const cb = document.getElementById('consent');
  cb.disabled = !info.allow_consent;
  if (!info.allow_consent) cb.checked = false;
}
function renderTabs() {
  const box = document.getElementById('tabs'); box.replaceChildren();
  FILE_KEYS.forEach(([k, label]) => {
    const b = document.createElement('button');
    b.className = 'tab' + (k === curTab ? ' active' : '');
    b.textContent = label;
    b.onclick = () => {
      draft[curTab] = document.getElementById('editor').value;
      curTab = k;
      document.getElementById('editor').value = draft[k] || '';
      renderTabs();
    };
    box.appendChild(b);
  });
}
function render(s) {
  st = s;
  const sc = document.getElementById('intScale');
  if (sc.max !== String((s.levels || []).length - 1)) {
    sc.max = String(Math.max(0, (s.levels || []).length - 1));
    sc.value = String(s.default_level_idx || 0);
    document.getElementById('consentLbl').textContent = s.consent_label || '';
  }
  syncIntimacy();
  document.getElementById('status').textContent = s.status || '';
  const p2 = s.phase === 2;
  document.getElementById('phase1').style.display = p2 ? 'none' : 'flex';
  document.getElementById('phase2').style.display = p2 ? 'flex' : 'none';
  if (p2 && s.draft && (!draft._ver || draft._ver !== s.draft_ver)) {
    draft = { ...s.draft, _ver: s.draft_ver };
    document.getElementById('editor').value = draft[curTab] || '';
    renderTabs();
  }
  const sub = document.getElementById('submitBtn');
  sub.textContent = p2 ? '确定保存' : '生成草稿';
  sub.disabled = !!s.busy;
  document.getElementById('revBtn').disabled = !!s.busy;
}
async function fetchState() {
  const r = await fetch('/api/state?token=' + encodeURIComponent(TOKEN));
  const j = await r.json();
  if (j && j.ok) render(j.state);
}
document.getElementById('intScale').oninput = syncIntimacy;
document.getElementById('cancelBtn').onclick = () => post({ type: 'cancel' });
document.getElementById('revBtn').onclick = async () => {
  draft[curTab] = document.getElementById('editor').value;
  await post({ type: 'revise', draft, instruction: document.getElementById('revIn').value });
  fetchState();
};
document.getElementById('submitBtn').onclick = async () => {
  if (st && st.phase === 2) {
    draft[curTab] = document.getElementById('editor').value;
    await post({ type: 'save', draft });
  } else {
    const mode = document.querySelector('input[name="mode"]:checked').value;
    await post({
      type: 'generate',
      name: document.getElementById('name').value,
      mode,
      level_idx: Number(document.getElementById('intScale').value || 0),
      consent: document.getElementById('consent').checked,
      req: document.getElementById('req').value,
      manual: document.getElementById('manual').value,
    });
  }
  fetchState();
};
fetchState();
setInterval(fetchState, 600);
</script>
</body>
</html>
"""


def create_persona(_parent, comm):
    levels = [
        {
            "level": item.level,
            "title": tr(item.title),
            "desc": tr(item.description),
            "fit": tr(item.model_fit),
            "allow_consent": item.level in comm_author.CONSENT_MODE_LEVELS,
        }
        for item in comm_author.INTIMACY_LEVELS
    ]
    st = {
        "phase": 1, "busy": False, "status": "", "draft": None, "draft_ver": 0,
        "saved": None, "title": "", "mode": "detailed", "level": comm_author.DEFAULT_INTIMACY_LEVEL,
        "consent": False, "model": None,
    }
    lock = threading.Lock()

    def _draft_dict(d) -> dict:
        return {
            "persona": d.persona, "background": d.background, "example": d.example,
            "templates": d.templates, "profile": d.profile, "wardrobe": d.wardrobe,
        }

    def _state() -> dict:
        with lock:
            return {
                "phase": st["phase"], "busy": st["busy"], "status": st["status"],
                "draft": st["draft"], "draft_ver": st["draft_ver"],
                "levels": levels,
                "default_level_idx": comm_author.intimacy_level_index(comm_author.DEFAULT_INTIMACY_LEVEL),
                "consent_label": tr(comm_author.CONSENT_MODE_LABEL),
            }

    def _action(body: dict, ctrl: dict) -> dict:
        t = str(body.get("type") or "")
        if t == "cancel":
            ctrl["close"]()
            return {"ok": True}
        if t == "generate":
            title = str(body.get("name") or "").strip()
            req = str(body.get("req") or "").strip()
            manual = str(body.get("manual") or "")
            mode = str(body.get("mode") or "detailed")
            idx = max(0, min(len(comm_author.INTIMACY_LEVELS) - 1, int(body.get("level_idx") or 0)))
            lvl = comm_author.INTIMACY_LEVELS[idx].level
            consent = bool(body.get("consent")) and lvl in comm_author.CONSENT_MODE_LEVELS
            try:
                comm_author.all_file_names(comm.personas, title)
                if not req:
                    raise ValueError("请填写创作要求。")
                model = comm.ai.profile()
                ai_assist.check_profile(model)
            except (OSError, ValueError, ai_assist.AIError) as exc:
                with lock:
                    st["status"] = tr(str(exc))
                return {"ok": True}
            with lock:
                st.update(busy=True, status=tr("正在生成人设文件…"), title=title, mode=mode,
                          level=lvl, consent=consent, model=model)

            def _work():
                try:
                    d = comm_author.generate(
                        model, title, req, manual, mode=mode, folder=comm.personas,
                        intimacy_level=lvl, consent_mode=consent,
                    )
                    with lock:
                        st.update(busy=False, phase=2, draft=_draft_dict(d), draft_ver=st["draft_ver"] + 1,
                                  status=tr("可直接编辑或输入意见让 AI 修改，满意后点击「确定保存」。"))
                except (OSError, ValueError, ai_assist.AIError) as exc:
                    with lock:
                        st.update(busy=False, status=tr(str(exc)))
                if callable(ctrl.get("notify")):
                    ctrl["notify"]()

            threading.Thread(target=_work, daemon=True).start()
            return {"ok": True}
        if t == "revise":
            raw = body.get("draft") if isinstance(body.get("draft"), dict) else {}
            instr = str(body.get("instruction") or "").strip()
            if not instr:
                return {"ok": True}
            cur_d = comm_author.Draft(
                persona=str(raw.get("persona") or ""), templates=str(raw.get("templates") or ""),
                profile=str(raw.get("profile") or ""), background=str(raw.get("background") or ""),
                example=str(raw.get("example") or ""), wardrobe=str(raw.get("wardrobe") or ""),
            )
            with lock:
                if st["busy"]:
                    return {"ok": True}
                st.update(busy=True, status=tr("正在按要求修改人设文件…"))
                model, title, mode, lvl, consent = st["model"], st["title"], st["mode"], st["level"], st["consent"]

            def _rwork():
                try:
                    upd = comm_author.revise(
                        model, title, cur_d, instr, mode=mode, folder=comm.personas,
                        intimacy_level=lvl, consent_mode=consent,
                    )
                    with lock:
                        st.update(busy=False, draft=_draft_dict(upd), draft_ver=st["draft_ver"] + 1,
                                  status=tr("已按要求更新，可继续修改或点击「确定保存」。"))
                except (OSError, ValueError, ai_assist.AIError) as exc:
                    with lock:
                        st.update(busy=False, status=tr(str(exc)))
                if callable(ctrl.get("notify")):
                    ctrl["notify"]()

            threading.Thread(target=_rwork, daemon=True).start()
            return {"ok": True}
        if t == "save":
            raw = body.get("draft") if isinstance(body.get("draft"), dict) else {}
            cur_d = comm_author.Draft(
                persona=str(raw.get("persona") or ""), templates=str(raw.get("templates") or ""),
                profile=str(raw.get("profile") or ""), background=str(raw.get("background") or ""),
                example=str(raw.get("example") or ""), wardrobe=str(raw.get("wardrobe") or ""),
            )
            try:
                saved = comm_author.save(comm.personas, st["title"], cur_d)
            except (OSError, ValueError) as exc:
                with lock:
                    st["status"] = tr(str(exc) or "保存失败。")
                return {"ok": True}
            with lock:
                st["saved"] = saved
            ctrl["close"]()
            return {"ok": True}
        return {"ok": False}

    web_modal.open_custom_window(
        title=tr("创建人设"),
        html_provider=lambda tok: _CREATE_HTML.replace("__VARS__", web_modal.theme_css_vars()).replace("__TOKEN__", json.dumps(tok)),
        get_state=_state,
        handle_action=_action,
        width=760,
        height=680,
        block=True,
        thread_name="oit-persona-create",
    )
    return st["saved"]
