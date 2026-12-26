# -*- coding: utf-8 -*-
"""AI 配置帮助与语音设置弹窗（零 Tkinter，基于 pages.web_modal）。"""

from __future__ import annotations

import copy
import json
import threading
import uuid
import webbrowser

import ai_voice
import toast
from i18n import tr
from . import web_modal
from .voice_design import open_voice_design

MODEL_HELP = "1. 先注册一个提供 AI 服务的网站，充值后创建 API Key（相当于调用 AI 的密码）。\n2. 点「新建」，名称随便写，方便自己认出。用中转站就选「自定义」，Base URL 照网站的 API 文档复制。\n3. 按网站说明选择模型类型和接口协议；不确定时先用网站的 OpenAI 兼容协议。\n4. 点「获取模型列表」选择网站支持的模型，或复制网站给的模型名称。\n5. 把 API Key 粘贴进来并保存。之后在「设置 → 模型」里选择聊天主模型；规则页的 AI 建议使用该主模型。"
MODEL_CLI_HELP = "6. 可以使用对应工具接入订阅额度：选择 Claude Code、Codex 或 Antigravity 预设后，OIT 会调用本机已安装并登录的对应 CLI，使用该工具自己的订阅额度，不需要填写 API Key。\n7. OIT 使用工具的默认模型：CLI 配置中的「订阅模型」表示沿用工具当前默认模型；OIT 不会替换它。模型栏也可以手动填写模型 ID，保存后会在 CLI 支持时传入指定模型。\n8. 如何切换 Claude Code/Codex/Antigravity CLI 的默认模型：先在对应 CLI 的终端命令或官方配置中切换默认模型；也可以在这里的「型号」栏直接填写模型 ID 并保存。若该 CLI 不支持 --model 参数，只能使用 CLI 自己的切换方式。"
VOICE_HELP = "1. 打开 MiniMax 平台，注册并开通语音服务，创建 API Key。\n2. 点「新建」，模板选 MiniMax，选择一个语音模型。HD 音质更好，Turbo 更快；费用以平台为准。\n3. 从平台的音色列表复制音色 ID；这是 voice_id，不是文件编号 file_id。尚无音色时，点「音色合成」，用提示词描述声音，或上传录音进行克隆。自定义音色需要当前 API 账号拥有使用权限。\n4. 粘贴 MiniMax 的 API Key。国内账号用国内 API 地址，国际账号用国际地址，不要填写平台网页地址。\n5. 保存后回到「设置 → 额外功能」，为当前聊天对象选择这份语音配置。开启语音后，新消息会立即生成语音，点消息框左下角贴边的播放图标。语音文件与已听状态会在绑定设备间同步。\nClaudia 默认配置只给 Claudia 使用，音色已填好；仍需填写有权使用该音色的 API Key。"

_HELP_HTML = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<title>帮助</title>
<style>
  :root { __VARS__ }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body { height: 100%; background: var(--bg); color: var(--text);
    font-family: "Microsoft YaHei UI", "Segoe UI", system-ui, sans-serif; font-size: 13.5px; }
  body { display: flex; flex-direction: column; padding: 18px 20px; gap: 12px; }
  .txt { flex: 1; overflow-y: auto; line-height: 1.65; white-space: pre-wrap; }
  .foot { display: flex; justify-content: space-between; align-items: center; }
  button { border: 1px solid var(--border); background: var(--card); color: var(--text);
    border-radius: 8px; padding: 7px 16px; font: inherit; cursor: pointer; }
  button.primary { background: var(--accent-fill); border-color: var(--accent-fill); color: var(--on-accent); font-weight: 600; }
</style>
</head>
<body>
  <div id="txt" class="txt"></div>
  <div class="foot">
    <button id="linkBtn" style="display:none">https://platform.minimax.cn</button>
    <button class="primary" id="closeBtn">关闭</button>
  </div>
<script>
const TOKEN = __TOKEN__;
async function post(body) {
  await fetch('/api/action?token=' + encodeURIComponent(TOKEN), {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)
  });
}
fetch('/api/state?token=' + encodeURIComponent(TOKEN)).then(r => r.json()).then(j => {
  if (j && j.ok) {
    document.getElementById('txt').textContent = j.state.text || '';
    if (j.state.url) document.getElementById('linkBtn').style.display = 'inline-block';
  }
});
document.getElementById('linkBtn').onclick = () => post({ type: 'open_url' });
document.getElementById('closeBtn').onclick = () => post({ type: 'close' });
</script>
</body>
</html>
"""


def open_help(_parent, voice: bool = False):
    text = tr(VOICE_HELP) if voice else tr(MODEL_HELP) + "\n\n" + tr(MODEL_CLI_HELP)
    url = "https://platform.minimax.cn" if voice else ""

    def _action(body: dict, ctrl: dict) -> dict:
        t = str(body.get("type") or "")
        if t == "open_url" and url:
            webbrowser.open(url)
        elif t == "close":
            ctrl["close"]()
        return {"ok": True}

    web_modal.open_custom_window(
        title=tr("帮助"),
        html_provider=lambda tok: _HELP_HTML.replace("__VARS__", web_modal.theme_css_vars()).replace("__TOKEN__", json.dumps(tok)),
        get_state=lambda: {"text": text, "url": url},
        handle_action=_action,
        width=580,
        height=520,
        block=True,
        thread_name="oit-help-dlg",
    )


_VOICE_HTML = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<title>AI 语音配置</title>
<style>
  :root { __VARS__ }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body { height: 100%; background: var(--bg); color: var(--text);
    font-family: "Microsoft YaHei UI", "Segoe UI", system-ui, sans-serif; font-size: 13.5px; }
  body { display: flex; flex-direction: column; padding: 16px 18px; gap: 10px; }
  .top { display: flex; gap: 8px; align-items: center; }
  .top select { flex: 1; }
  .scroll { flex: 1; overflow-y: auto; display: flex; flex-direction: column; gap: 9px; padding-right: 4px; }
  label { font-size: 12.5px; color: var(--dim); font-weight: 600; display: block; margin-bottom: 3px; }
  input, select {
    width: 100%; border: 1px solid var(--border); background: var(--card); color: var(--text);
    border-radius: 8px; padding: 7px 10px; font: inherit; outline: none;
  }
  .row { display: flex; gap: 8px; align-items: center; }
  .status { font-size: 12px; color: var(--dim); }
  .foot { display: flex; justify-content: space-between; gap: 8px; padding-top: 8px; border-top: 1px solid var(--border); }
  .grp { display: flex; gap: 8px; }
  button { border: 1px solid var(--border); background: var(--card); color: var(--text);
    border-radius: 8px; padding: 7px 14px; font: inherit; cursor: pointer; }
  button.primary { background: var(--accent-fill); border-color: var(--accent-fill); color: var(--on-accent); font-weight: 600; }
  button:disabled { opacity: 0.45; cursor: not-allowed; }
</style>
</head>
<body>
  <div class="top">
    <select id="pick"></select>
    <button id="helpBtn">帮助</button>
  </div>
  <div class="scroll">
    <div><label>名称</label><input id="f_name" type="text" /></div>
    <div><label>模板</label><select id="f_template"><option value="minimax">minimax</option></select></div>
    <div>
      <label>型号</label>
      <div class="row">
        <input id="f_model" list="modelOpts" type="text" />
        <datalist id="modelOpts"></datalist>
        <button id="fetchBtn">获取模型</button>
      </div>
      <div id="modelStatus" class="status"></div>
    </div>
    <div>
      <label>音色 ID</label>
      <div class="row">
        <input id="f_voice_id" type="text" />
        <button id="designBtn">音色合成</button>
      </div>
    </div>
    <div><label>语音 API 地址</label><input id="f_url" list="urlOpts" type="text" /><datalist id="urlOpts"></datalist></div>
    <div><label>API Key</label><input id="f_api_key" type="password" /></div>
  </div>
  <div class="foot">
    <div class="grp">
      <button id="addBtn">新建</button>
      <button id="delBtn">删除</button>
    </div>
    <div class="grp">
      <button id="cancelBtn">取消</button>
      <button class="primary" id="saveBtn">保存</button>
    </div>
  </div>
<script>
const TOKEN = __TOKEN__;
let curIdx = 0;
async function post(body) {
  const r = await fetch('/api/action?token=' + encodeURIComponent(TOKEN), {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)
  });
  return r.json();
}
function curForm() {
  return {
    name: document.getElementById('f_name').value,
    template: document.getElementById('f_template').value,
    model: document.getElementById('f_model').value,
    voice_id: document.getElementById('f_voice_id').value,
    url: document.getElementById('f_url').value,
    api_key: document.getElementById('f_api_key').value,
  };
}
function render(s) {
  curIdx = s.index;
  const pick = document.getElementById('pick');
  pick.replaceChildren();
  (s.items || []).forEach((label, i) => {
    const o = document.createElement('option');
    o.value = String(i); o.textContent = label;
    if (i === s.index) o.selected = true;
    pick.appendChild(o);
  });
  const p = s.current || {};
  ['name','template','model','voice_id','url','api_key'].forEach(k => {
    const el = document.getElementById('f_' + k);
    if (el && document.activeElement !== el) el.value = p[k] || '';
  });
  const dl = document.getElementById('modelOpts'); dl.replaceChildren();
  (s.models || []).forEach(m => { const o = document.createElement('option'); o.value = m; dl.appendChild(o); });
  const ul = document.getElementById('urlOpts'); ul.replaceChildren();
  (s.urls || []).forEach(u => { const o = document.createElement('option'); o.value = u; ul.appendChild(o); });
  document.getElementById('modelStatus').textContent = s.model_status || '';
  document.getElementById('delBtn').disabled = !!s.is_claudia;
}
async function fetchState() {
  const r = await fetch('/api/state?token=' + encodeURIComponent(TOKEN));
  const j = await r.json();
  if (j && j.ok) render(j.state);
}
document.getElementById('pick').onchange = async (e) => {
  await post({ type: 'select', index: Number(e.target.value), form: curForm() }); fetchState();
};
document.getElementById('addBtn').onclick = async () => { await post({ type: 'add', form: curForm() }); fetchState(); };
document.getElementById('delBtn').onclick = async () => { await post({ type: 'remove' }); fetchState(); };
document.getElementById('fetchBtn').onclick = async () => { await post({ type: 'fetch_models', form: curForm() }); fetchState(); };
document.getElementById('designBtn').onclick = async () => { await post({ type: 'design', form: curForm() }); fetchState(); };
document.getElementById('helpBtn').onclick = () => post({ type: 'help' });
document.getElementById('saveBtn').onclick = () => post({ type: 'save', form: curForm() });
document.getElementById('cancelBtn').onclick = () => post({ type: 'cancel' });
fetchState();
</script>
</body>
</html>
"""


def open_voice_settings(_parent, comm) -> bool:
    voice = comm.voice
    profiles = copy.deepcopy(voice.data["profiles"])
    cur = {"idx": 0, "models": list(ai_voice.MODELS), "status": "", "saved": False}

    def _store(form: dict):
        if isinstance(form, dict):
            profiles[cur["idx"]].update({k: str(form.get(k) or "").strip() for k in ("name", "template", "model", "voice_id", "url", "api_key")})

    def _state() -> dict:
        p = profiles[cur["idx"]]
        return {
            "index": cur["idx"],
            "items": [tr("Claudia 默认（专用）") if x["id"] == ai_voice.CLAUDIA else x["name"] for x in profiles],
            "current": p,
            "models": list(dict.fromkeys([p.get("model", "")] + cur["models"])),
            "urls": [ai_voice.CN_URL, ai_voice.GLOBAL_URL],
            "model_status": cur["status"],
            "is_claudia": p["id"] == ai_voice.CLAUDIA,
        }

    def _action(body: dict, ctrl: dict) -> dict:
        t = str(body.get("type") or "")
        form = body.get("form") if isinstance(body.get("form"), dict) else {}
        if t == "select":
            _store(form)
            cur["idx"] = max(0, min(len(profiles) - 1, int(body.get("index") or 0)))
            cur["status"] = ""
            return {"ok": True}
        if t == "add":
            _store(form)
            profiles.append(ai_voice.profile(uuid.uuid4().hex, tr("新配置")))
            cur["idx"] = len(profiles) - 1
            return {"ok": True}
        if t == "remove":
            if profiles[cur["idx"]]["id"] != ai_voice.CLAUDIA:
                profiles.pop(cur["idx"])
                cur["idx"] = 0
            return {"ok": True}
        if t == "fetch_models":
            _store(form)
            snap = dict(profiles[cur["idx"]])
            cur["status"] = tr("正在获取语音模型…")

            def _work():
                try:
                    ms = ai_voice.list_models(snap)
                    cur["models"] = list(dict.fromkeys(ms + list(ai_voice.MODELS)))
                    cur["status"] = tr("已获取 MiniMax 官方语音模型")
                except Exception:
                    cur["status"] = tr("未能获取语音模型列表，仍可选择预设型号或手动填写。")
                if callable(ctrl.get("notify")):
                    ctrl["notify"]()

            threading.Thread(target=_work, daemon=True).start()
            return {"ok": True}
        if t == "design":
            _store(form)
            snap = dict(profiles[cur["idx"]])
            def _apply_vid(vid: str):
                profiles[cur["idx"]]["voice_id"] = vid
                if callable(ctrl.get("notify")):
                    ctrl["notify"]()
            threading.Thread(target=lambda: open_voice_design(None, snap, _apply_vid, voice.play_allowed), daemon=True).start()
            return {"ok": True}
        if t == "help":
            threading.Thread(target=lambda: open_help(None, True), daemon=True).start()
            return {"ok": True}
        if t == "save":
            _store(form)
            if any(not p["name"] for p in profiles):
                toast.warn(tr("请填写配置名称。"))
                return {"ok": True}
            voice.save(profiles=profiles)
            comm._changed()
            comm._push()
            cur["saved"] = True
            ctrl["close"]()
            return {"ok": True}
        if t == "cancel":
            ctrl["close"]()
            return {"ok": True}
        return {"ok": False}

    web_modal.open_custom_window(
        title=tr("AI 语音配置"),
        html_provider=lambda tok: _VOICE_HTML.replace("__VARS__", web_modal.theme_css_vars()).replace("__TOKEN__", json.dumps(tok)),
        get_state=_state,
        handle_action=_action,
        width=600,
        height=600,
        block=True,
        thread_name="oit-voice-cfg-dlg",
    )
    return bool(cur["saved"])
