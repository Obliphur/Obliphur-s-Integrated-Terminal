# -*- coding: utf-8 -*-
"""AI 配置管理与规则页 AI 名单建议弹窗（零 Tkinter，基于 pages.web_modal）。"""

from __future__ import annotations

import json
import os
import threading
from urllib.parse import urlsplit

import ai_assist
import config
import context_collect
import toast
from i18n import tr
from netproxy import BLACK_APPS, BLACK_DOMAINS, WHITE_APPS, WHITE_DOMAINS
from . import web_modal

_DAYS = context_collect.HISTORY_WINDOWS
_LEVELS = dict(zip(("auto", "default", "minimal", "low", "medium", "high", "xhigh", "max"),
                   ("自动", "服务商默认", "极低", "低", "中", "高", "极高", "最高")))
_QUALITIES = dict(zip(("auto", "economy", "standard", "high", "original"),
                      ("自动", "节省", "标准", "高清", "原图")))


def _provider_label(key: str) -> str:
    return tr(ai_assist.PROVIDERS.get(key, {}).get("label") or key)


def _host(url: str) -> str:
    try:
        return urlsplit(url).netloc or url
    except ValueError:
        return url


_MODEL_HTML = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<title>AI 模型设置</title>
<style>
  :root { __VARS__ }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body { height: 100%; background: var(--bg); color: var(--text);
    font-family: "Microsoft YaHei UI", "Segoe UI", system-ui, sans-serif; font-size: 13px; }
  body { display: flex; flex-direction: column; padding: 14px 16px; gap: 10px; }
  .top { display: flex; gap: 8px; align-items: stretch; height: 120px; }
  .list { flex: 1; overflow-y: auto; border: 1px solid var(--border); border-radius: 9px; background: var(--card); padding: 4px; }
  .item { padding: 6px 10px; border-radius: 6px; cursor: pointer; }
  .item.active { background: var(--accent-fill); color: var(--on-accent); font-weight: 600; }
  .side { display: flex; flex-direction: column; gap: 6px; width: 88px; }
  .scroll { flex: 1; overflow-y: auto; display: flex; flex-direction: column; gap: 8px; padding-right: 4px; }
  .grid2 { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
  label.lbl { font-size: 12px; color: var(--dim); font-weight: 600; display: block; margin-bottom: 2px; }
  input, select {
    width: 100%; border: 1px solid var(--border); background: var(--card); color: var(--text);
    border-radius: 7px; padding: 6px 9px; font: inherit; outline: none;
  }
  input:disabled, select:disabled { opacity: 0.55; }
  .row { display: flex; gap: 8px; align-items: center; }
  .note { font-size: 12px; color: var(--dim); white-space: pre-wrap; }
  .foot { display: flex; justify-content: space-between; gap: 8px; padding-top: 8px; border-top: 1px solid var(--border); }
  .grp { display: flex; gap: 8px; }
  button { border: 1px solid var(--border); background: var(--card); color: var(--text);
    border-radius: 8px; padding: 6px 12px; font: inherit; cursor: pointer; }
  button.primary { background: var(--accent-fill); border-color: var(--accent-fill); color: var(--on-accent); font-weight: 600; }
  button:disabled { opacity: 0.45; cursor: not-allowed; }
</style>
</head>
<body>
  <div class="row" style="justify-content:space-between">
    <span id="defLbl" class="note"></span>
    <button id="helpBtn">帮助</button>
  </div>
  <div class="top">
    <div id="list" class="list"></div>
    <div class="side">
      <button id="addBtn">新建</button>
      <button id="delBtn">删除</button>
    </div>
  </div>
  <div class="scroll">
    <div class="grid2">
      <div><label class="lbl">名称</label><input id="f_name" type="text" /></div>
      <div><label class="lbl">预设</label><select id="f_preset"></select></div>
    </div>
    <div><label class="lbl">Base URL</label><input id="f_url" type="text" /></div>
    <div class="grid2">
      <div><label class="lbl">模型类型</label><select id="f_family"></select></div>
      <div><label class="lbl">接口协议</label><select id="f_protocol"></select></div>
    </div>
    <div>
      <label class="lbl">型号</label>
      <div class="row">
        <input id="f_model" list="modelList" type="text" style="flex:1" />
        <datalist id="modelList"></datalist>
        <button id="fetchBtn" type="button" style="white-space:nowrap">获取模型列表</button>
      </div>
      <div id="fetchStatus" class="note" style="margin-top:4px;display:none"></div>
      <select id="f_model_pick" style="margin-top:6px;display:none"></select>
    </div>
    <div class="grid2">
      <div><label class="lbl">推理强度</label><select id="f_effort"></select></div>
      <div><label class="lbl">图片质量</label><select id="f_quality"></select></div>
    </div>
    <div>
      <label class="lbl">上下文窗口（Token，留空自动识别）</label>
      <input id="f_window" type="number" min="4000" max="2000000" step="1" placeholder="自动：1000000（默认 1M）" />
    </div>
    <div>
      <label class="lbl">模型建议</label>
      <input id="f_model_note" type="text" maxlength="240" placeholder="适合的分工与用途（可选，最多 240 字）" />
    </div>
    <label style="display:flex;gap:8px;align-items:center"><input id="f_strict" type="checkbox" style="width:auto" /> 课程严格模式（禁止推理降级）</label>
    <div id="keyWrap">
      <label class="lbl">API Key</label>
      <input id="f_key" type="password" />
      <label style="display:flex;gap:6px;align-items:center;margin-top:4px;font-size:12px">
        <input id="showKey" type="checkbox" style="width:auto" /> 显示 Key
      </label>
    </div>
    <div id="note" class="note"></div>
    <button id="diagBtn" style="display:none;align-self:flex-start">模型请求诊断</button>
  </div>
  <div class="foot">
    <button id="usageBtn">用量日志</button>
    <div class="grp">
      <button id="cancelBtn">取消</button>
      <button class="primary" id="saveBtn">保存</button>
    </div>
  </div>
<script>
const TOKEN = __TOKEN__;
let curCid = '', loadedOnce = false, fetchPoll = null, curModelWindows = {}, curWindowHint = '';
let curDetectedModel = '', curDetectedSource = '', curDetectedWindow = 0;
const SOURCE_LABELS = { api: '接口探测', detected: '已探测', inferred: '模型识别', default: '默认 1M' };
function inferClientWindow(model) {
  const raw = String(model || '').trim().toLowerCase().replace(/^(?:models|openai|anthropic|google)\//, '');
  const m = raw.includes('/') ? raw.slice(raw.lastIndexOf('/') + 1) : raw;
  if (!m) return null;
  if (m.includes('gpt-3.5')) return 16385;
  if (m.includes('gpt-4-32k') || m.includes('moonshot-v1-32k')) return 32768;
  if (m.includes('moonshot-v1-8k')) return 8192;
  if (/(?:gemini(?![-.]1\.0)(?!.*pro-vision)|helium|neon|carbon|hydrogen|gpt-4\.1|gpt-5\.4|qwen-long|llama-4|claude[-_ ]?(?:opus|sonnet|haiku)[-_ ]?(?:4[-_.][6-9]|[5-9])|claude[-_ ]?(?:fable|mythos))/.test(m)) return 1000000;
  if (/gpt-6\.[1-9][-.]?(?:sol|terra)/.test(m)) return 500000;
  if (/(?:(?:gpt-6(?:\.\d+)?|gpt-5\.6)[-.]?(?:astra|luna|sol)|gpt-reserve|codex-auto-review)/.test(m)) return 272000;
  if (/gpt-5(?:\.[1-3])?(?:$|[-_.](?!.*(?:astra|luna|sol|codex)))/.test(m)) return 400000;
  if (/(?:kimi[-_.]?k2|qwen[-_.]?3)/.test(m)) return 262144;
  if (/grok[-_.]?4/.test(m)) return 256000;
  if (/(?:claude|sonnet|opus|haiku|(?:^|[-_.])(?:o1|o3|o4)(?:$|[-_.]))/.test(m)) return 200000;
  if (/(?:gpt-4o|gpt-4-turbo|deepseek|qwen|glm-4|moonshot|llama-3\.[123]|mistral|grok)/.test(m)) return 128000;
  if (/(?:^|[-_.])gpt-4(?:$|[-_.](?!o|\d|turbo))/.test(m)) return 8192;
  return null;
}
function updateWindowPlaceholder(model) {
  const el = document.getElementById('f_window');
  const m = String(model || '').trim();
  const short = m.includes('/') ? m.slice(m.lastIndexOf('/') + 1) : m;
  const cached = curModelWindows[m] || curModelWindows[short];
  if (cached) {
    el.placeholder = `自动：${cached}（接口探测）`;
    return;
  }
  if (m && m === curDetectedModel && (curDetectedSource === 'api' || curDetectedSource === 'detected') && curDetectedWindow) {
    el.placeholder = `自动：${curDetectedWindow}（${SOURCE_LABELS[curDetectedSource] || '已探测'}）`;
    return;
  }
  const inf = inferClientWindow(m);
  if (inf) {
    el.placeholder = `自动：${inf}（模型识别）`;
    return;
  }
  el.placeholder = curWindowHint || '自动：1000000（默认 1M）';
}
async function post(body) {
  const r = await fetch('/api/action?token=' + encodeURIComponent(TOKEN), {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)
  });
  return r.json();
}
function fillSelect(el, items, val) {
  el.replaceChildren();
  (items || []).forEach(([k, label]) => {
    const o = document.createElement('option');
    o.value = k; o.textContent = label;
    if (k === val) o.selected = true;
    el.appendChild(o);
  });
}
function formVals() {
  return {
    name: document.getElementById('f_name').value,
    preset: document.getElementById('f_preset').value,
    base_url: document.getElementById('f_url').value,
    family: document.getElementById('f_family').value,
    protocol: document.getElementById('f_protocol').value,
    model: document.getElementById('f_model').value,
    effort: document.getElementById('f_effort').value,
    image_quality: document.getElementById('f_quality').value,
    context_window_tokens: document.getElementById('f_window').value.trim(),
    model_note: document.getElementById('f_model_note').value.trim(),
    strict_course: document.getElementById('f_strict').checked ? 'on' : 'off',
    api_key: document.getElementById('f_key').value,
  };
}
function render(s, forceForm) {
  curCid = s.cid;
  document.getElementById('defLbl').textContent = s.default_label || '';
  const list = document.getElementById('list'); list.replaceChildren();
  (s.configs || []).forEach(c => {
    const d = document.createElement('div');
    d.className = 'item' + (c.id === s.cid ? ' active' : '');
    d.textContent = c.label;
    d.onclick = async () => { await post({ type: 'select', cid: c.id, form: formVals() }); fetchState(true); };
    list.appendChild(d);
  });
  const p = s.profile || {};
  curModelWindows = s.model_windows || {};
  curDetectedModel = String(p.model || '').trim();
  curDetectedSource = s.detected_source || '';
  curDetectedWindow = s.detected_window || 0;
  const srcLabel = SOURCE_LABELS[s.detected_source] || '默认 1M';
  curWindowHint = s.detected_window ? `自动：${s.detected_window}（${srcLabel}）` : '自动：1000000（默认 1M）';
  if (!loadedOnce || forceForm) {
    loadedOnce = true;
    document.getElementById('f_name').value = s.name || '';
    fillSelect(document.getElementById('f_preset'), s.presets, p.provider);
    fillSelect(document.getElementById('f_family'), s.families, p.family);
    fillSelect(document.getElementById('f_protocol'), s.protocols, p.protocol);
    fillSelect(document.getElementById('f_effort'), s.efforts, p.effort || 'auto');
    fillSelect(document.getElementById('f_quality'), s.qualities, p.image_quality || 'auto');
    document.getElementById('f_url').value = p.base_url || '';
    document.getElementById('f_model').value = p.model || '';
    document.getElementById('f_window').value = p.context_window_tokens || '';
    document.getElementById('f_model_note').value = p.model_note || '';
    document.getElementById('f_strict').checked = p.strict_course === 'on';
    document.getElementById('f_key').value = p.api_key || '';
  }
  updateWindowPlaceholder(document.getElementById('f_model').value);
  const dl = document.getElementById('modelList'); dl.replaceChildren();
  const picker = document.getElementById('f_model_pick');
  const allMs = s.models || [];
  const fetchedMs = s.fetched_models || [];
  allMs.forEach(m => { const o = document.createElement('option'); o.value = m; dl.appendChild(o); });
  // 当已从服务商实时取到列表时，下拉框只展示令牌真正可用的模型，避免混入失效的旧型号
  const pickList = fetchedMs.length > 0 ? fetchedMs : allMs;
  if (pickList.length > 0 && (fetchedMs.length > 0 || !document.getElementById('f_model').value)) {
    const curModel = document.getElementById('f_model').value;
    picker.replaceChildren();
    const ph = document.createElement('option');
    ph.value = ''; ph.textContent = fetchedMs.length > 0 ? `从可用列表中选择（共 ${fetchedMs.length} 个）…` : `选择预设模型（共 ${pickList.length} 个）…`;
    picker.appendChild(ph);
    pickList.forEach(m => {
      const o = document.createElement('option');
      o.value = m; o.textContent = m;
      if (m === curModel) o.selected = true;
      picker.appendChild(o);
    });
    picker.style.display = 'block';
  } else {
    picker.style.display = 'none';
  }
  const fBtn = document.getElementById('fetchBtn');
  const fSt = document.getElementById('fetchStatus');
  fBtn.disabled = !!s.fetching;
  fBtn.textContent = s.fetching ? '获取中…' : '获取模型列表';
  if (s.fetch_msg) {
    fSt.textContent = s.fetch_msg;
    fSt.style.color = s.fetch_err ? 'var(--danger)' : (s.fetching ? 'var(--dim)' : 'var(--accent)');
    fSt.style.display = 'block';
  } else {
    fSt.style.display = 'none';
  }
  if (s.fetching && !fetchPoll) {
    fetchPoll = setInterval(() => fetchState(false), 300);
  } else if (!s.fetching && fetchPoll) {
    clearInterval(fetchPoll);
    fetchPoll = null;
  }
  document.getElementById('f_url').disabled = !s.url_editable;
  document.getElementById('f_family').disabled = !s.is_custom;
  document.getElementById('f_protocol').disabled = !s.is_custom;
  document.getElementById('keyWrap').style.display = s.is_cli ? 'none' : 'block';
  document.getElementById('note').textContent = s.note || '';
  document.getElementById('diagBtn').style.display = s.dev_mode ? 'inline-block' : 'none';
}
async function fetchState(forceForm) {
  const r = await fetch('/api/state?token=' + encodeURIComponent(TOKEN));
  const j = await r.json();
  if (j && j.ok) render(j.state, forceForm);
}
document.getElementById('showKey').onchange = (e) => {
  document.getElementById('f_key').type = e.target.checked ? 'text' : 'password';
};
document.getElementById('f_preset').onchange = async () => {
  await post({ type: 'preset', form: formVals() }); fetchState(true);
};
document.getElementById('f_family').onchange = async () => {
  await post({ type: 'family', form: formVals() }); fetchState(true);
};
document.getElementById('addBtn').onclick = async () => { await post({ type: 'add', form: formVals() }); fetchState(true); };
document.getElementById('delBtn').onclick = async () => { await post({ type: 'remove' }); fetchState(true); };
document.getElementById('f_model').addEventListener('input', (e) => {
  document.getElementById('f_window').value = '';
  updateWindowPlaceholder(e.target.value);
});
document.getElementById('f_model_pick').onchange = (e) => {
  if (e.target.value) {
    document.getElementById('f_model').value = e.target.value;
    document.getElementById('f_window').value = '';
    updateWindowPlaceholder(e.target.value);
  }
};
document.getElementById('fetchBtn').onclick = async () => {
  const fBtn = document.getElementById('fetchBtn');
  const fSt = document.getElementById('fetchStatus');
  fBtn.disabled = true; fBtn.textContent = '获取中…';
  fSt.textContent = '正在获取模型列表…'; fSt.style.color = 'var(--dim)'; fSt.style.display = 'block';
  await post({ type: 'fetch', form: formVals() });
  await fetchState(false);
};
document.getElementById('helpBtn').onclick = () => post({ type: 'help' });
document.getElementById('usageBtn').onclick = () => post({ type: 'usage' });
document.getElementById('diagBtn').onclick = () => post({ type: 'diag' });
document.getElementById('cancelBtn').onclick = () => post({ type: 'cancel' });
document.getElementById('saveBtn').onclick = () => post({ type: 'save', form: formVals() });
fetchState(true);
</script>
</body>
</html>
"""


_USAGE_HTML = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<title>AI 用量日志</title>
<style>
  :root { __VARS__ }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body { height: 100%; background: var(--bg); color: var(--text);
    font-family: "Microsoft YaHei UI", "Segoe UI", system-ui, sans-serif; font-size: 13px; }
  body { display: flex; flex-direction: column; padding: 14px 16px; gap: 10px; }
  .bar { display: flex; gap: 6px; flex-wrap: wrap; align-items: center; }
  pre { flex: 1; overflow: auto; background: var(--card); border: 1px solid var(--border);
    border-radius: 9px; padding: 12px; font-family: Consolas, monospace; font-size: 12px; white-space: pre; }
  .foot { display: flex; justify-content: space-between; gap: 8px; }
  button, select { border: 1px solid var(--border); background: var(--card); color: var(--text);
    border-radius: 7px; padding: 6px 12px; font: inherit; cursor: pointer; }
  button.primary { background: var(--accent-fill); border-color: var(--accent-fill); color: var(--on-accent); font-weight: 600; }
</style>
</head>
<body>
  <div class="bar">
    <select id="source" aria-label="来源">
      <option value="oit">OIT</option><option value="orchestra">Orchestra</option>
      <option value="unknown">历史未分类</option><option value="all">全部来源</option>
    </select>
    <select id="category" aria-label="业务范围">
      <option value="all">总用量</option><option value="comm">沟通（含记忆）</option>
      <option value="memory">记忆</option><option value="course">课程（含刷题）</option>
      <option value="teaching">教学</option><option value="practice">刷题</option>
      <option value="background">后台</option>
    </select>
    <span style="width:10px"></span>
    <button data-win="7d">近 7 天</button>
    <button data-win="30d">近 30 天</button>
    <button data-win="cycle">当前周期</button>
  </div>
  <pre id="txt"></pre>
  <div class="foot">
    <div class="bar">
      <button id="refreshBtn">刷新</button>
      <button id="dirBtn">打开目录</button>
      <button id="clearBtn">清空</button>
    </div>
    <button class="primary" id="closeBtn">关闭</button>
  </div>
<script>
const TOKEN = __TOKEN__;
const source = document.getElementById('source'), category = document.getElementById('category');
let win = '7d', seq = 0;
async function load() {
  const request = ++seq;
  category.disabled = source.value === 'orchestra';
  if (category.disabled) category.value = 'all';
  document.querySelectorAll('[data-win]').forEach(b => b.classList.toggle('primary', b.dataset.win === win));
  const r = await fetch('/api/action?token=' + encodeURIComponent(TOKEN), {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({ type: 'report', origin:source.value, cat:category.value, win })
  });
  const j = await r.json();
  if (request === seq && j && j.ok) document.getElementById('txt').textContent = j.text || '';
}
source.onchange = category.onchange = load;
document.querySelectorAll('[data-win]').forEach(b => b.onclick = () => { win = b.dataset.win; load(); });
document.getElementById('refreshBtn').onclick = load;
document.getElementById('dirBtn').onclick = () => fetch('/api/action?token=' + encodeURIComponent(TOKEN), {
  method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({ type: 'open_dir' })
});
document.getElementById('clearBtn').onclick = async () => {
  const origin = source.value, cat = category.value;
  const scope = source.selectedOptions[0].text + ' · ' + category.selectedOptions[0].text;
  if (!confirm('清空“' + scope + '”的全部历史用量记录？')) return;
  const response = await fetch('/api/action?token=' + encodeURIComponent(TOKEN), {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({ type: 'clear', origin, cat })
  });
  if (!(await response.json()).ok) alert('清空失败');
  load();
};
document.getElementById('closeBtn').onclick = () => fetch('/api/action?token=' + encodeURIComponent(TOKEN), {
  method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({ type: 'close' })
});
load();
</script>
</body>
</html>
"""


def _open_usage_log():
    from ai_assist import usage_log

    def _action(body: dict, ctrl: dict) -> dict:
        t = str(body.get("type") or "")
        origin = str(body.get("origin") or "oit")
        cat = str(body.get("cat") or "all")
        if t == "report":
            win = str(body.get("win") or "7d")
            if win == "cycle":
                txt = usage_log.format_report(category=cat, origin=origin, cycle=True)
            elif win == "30d":
                txt = usage_log.format_report(days=30, category=cat, origin=origin)
            else:
                txt = usage_log.format_report(days=7, category=cat, origin=origin)
            return {"ok": True, "text": txt}
        if t == "open_dir":
            d = os.path.dirname(usage_log.log_path())
            os.makedirs(d, exist_ok=True)
            try:
                os.startfile(d)
            except OSError:
                pass
            return {"ok": True}
        if t == "clear":
            return {"ok": usage_log.clear(origin=origin, category=cat)}
        if t == "close":
            ctrl["close"]()
            return {"ok": True}
        return {"ok": False}

    web_modal.open_custom_window(
        title=tr("AI 用量日志"),
        html_provider=lambda tok: _USAGE_HTML.replace("__VARS__", web_modal.theme_css_vars()).replace("__TOKEN__", json.dumps(tok)),
        get_state=lambda: {},
        handle_action=_action,
        width=820,
        height=540,
        block=False,
        thread_name="oit-usage-log",
    )


def _open_diagnostics():
    from ai_assist.request_policy import recent

    def _action(body: dict, ctrl: dict) -> dict:
        t = str(body.get("type") or "")
        if t == "report":
            return {"ok": True, "text": recent(False)}
        if t == "clear":
            return {"ok": True, "text": recent(True)}
        if t == "close":
            ctrl["close"]()
            return {"ok": True}
        return {"ok": False}

    web_modal.open_custom_window(
        title=tr("模型请求诊断"),
        html_provider=lambda tok: _USAGE_HTML.replace("__VARS__", web_modal.theme_css_vars()).replace("__TOKEN__", json.dumps(tok)),
        get_state=lambda: {},
        handle_action=_action,
        width=860,
        height=500,
        block=False,
        thread_name="oit-model-diag",
    )


def open_model_settings(_parent, cfg: "ai_assist.AIConfig") -> bool:
    """API 与 CLI 订阅模型配置窗口（最多 MAX_CONFIGS 份）。保存成功返回 True。"""
    cli_enabled = ai_assist.cli_subscription_enabled()
    preset_keys = [k for k in ai_assist.PROVIDER_ORDER if cli_enabled or k not in ai_assist.CLI_PROVIDERS]
    ids0 = [c["id"] for c in cfg.configs()]
    cur_cid = cfg.config_for("") if cfg.config_for("") in ids0 else (ids0[0] if ids0 else "")
    st = {
        "cid": cur_cid, "saved": False, "models": [],
        "fetching": False, "fetch_msg": "", "fetch_err": False,
        "last_name": cfg.config_name(cur_cid) if cur_cid else "",
    }

    def _parse_window(raw) -> tuple[bool, int | None]:
        if raw is None:
            return True, None
        s = str(raw).strip()
        if not s:
            return True, None
        if not s.isdigit():
            return False, None
        val = int(s)
        if 4000 <= val <= 2000000:
            return True, val
        return False, None

    def _store(form: dict) -> bool:
        cid = st["cid"]
        if not cid or not isinstance(form, dict):
            return True
        name = str(form.get("name") or "").strip()
        if name:
            st["last_name"] = name
            if name != cfg.config_name(cid):
                cfg.rename_config(cid, name)
        preset = str(form.get("preset") or "custom")
        model = str(form.get("model") or "").strip()
        fields = dict(
            preset=preset,
            base_url=str(form.get("base_url") or ""),
            model=model,
            api_key=str(form.get("api_key") or ""),
            family=str(form.get("family") or "other"),
            protocol=str(form.get("protocol") or ""),
            strict_course=str(form.get("strict_course") or "off"),
            effort=str(form.get("effort") or "auto"),
            image_quality=str(form.get("image_quality") or "auto"),
            model_note=str(form.get("model_note") or "").strip()[:240],
        )
        ok_win, win_val = True, None
        if "context_window_tokens" in form:
            ok_win, win_val = _parse_window(form.get("context_window_tokens"))
            if ok_win:
                fields["context_window_tokens"] = win_val
        cfg.set_profile(cid, **fields)
        if model:
            prof_now = cfg.profile(cid)
            detected = ai_assist.model_context_window(prof_now, model)
            if detected is not None:
                cfg.set_profile(cid, detected_context_window=detected, detected_context_window_model=model)
        return ok_win

    def _state() -> dict:
        ids = [c["id"] for c in cfg.configs()]
        if st["cid"] not in ids and ids:
            st["cid"] = ids[0]
        prof = cfg.profile(st["cid"])
        preset = prof.get("provider") or "custom"
        is_cli = preset in ai_assist.CLI_PROVIDERS
        is_custom = preset == "custom"
        note = (
            tr("使用本机 {name} 的订阅登录状态；留作「订阅模型」则沿用 CLI 默认。").format(name=_provider_label(preset))
            if is_cli
            else ((tr("已填入 {name} 的官方地址。\n").format(name=_provider_label(preset)) if not is_custom else "")
                  + tr("API Key 加密保存在本机，只会发给上面填的 Base URL。"))
        )
        models = list(dict.fromkeys(list(st["models"]) + list(ai_assist.models_for(prof))))
        auto_prof = dict(prof)
        auto_prof.pop("context_window_tokens", None)
        det_win, det_src = ai_assist.describe_context_window(auto_prof)
        return {
            "cid": st["cid"],
            "name": cfg.config_name(st["cid"]),
            "default_label": tr("默认配置: {name}").format(name=cfg.config_name()),
            "configs": [
                {"id": cid, "label": cfg.config_name(cid) + (tr(" (默认)") if cid == cfg.provider else "")}
                for cid in ids
            ],
            "profile": prof,
            "detected_window": det_win,
            "detected_source": det_src,
            "model_windows": ai_assist.cached_model_windows(prof),
            "presets": [(k, _provider_label(k)) for k in preset_keys],
            "families": [(f, tr(ai_assist.FAMILY_LABELS[f])) for f in ai_assist.FAMILIES],
            "protocols": [(p, p) for p in ai_assist.PROTOCOLS],
            "efforts": list(_LEVELS.items()),
            "qualities": list(_QUALITIES.items()),
            "models": models,
            "fetched_models": list(st["models"]),
            "fetching": bool(st["fetching"]),
            "fetch_msg": str(st["fetch_msg"] or ""),
            "fetch_err": bool(st["fetch_err"]),
            "is_cli": is_cli,
            "is_custom": is_custom,
            "url_editable": is_custom,
            "note": note,
            "dev_mode": config.dev_mode_enabled(),
        }

    def _action(body: dict, ctrl: dict) -> dict:
        t = str(body.get("type") or "")
        form = body.get("form") if isinstance(body.get("form"), dict) else {}
        if t == "select":
            _store(form)
            st["cid"] = str(body.get("cid") or st["cid"])
            st["models"] = []
            st["fetch_msg"] = ""
            st["fetch_err"] = False
            return {"ok": True}
        if t == "preset":
            preset = str(form.get("preset") or "custom")
            dp = ai_assist.default_profile(preset)
            cfg.set_profile(
                st["cid"], preset=preset, base_url=dp["base_url"], model=dp["model"],
                api_key=form.get("api_key") or "", family=dp["family"],
                command=dp.get("command", ""),
                protocol="cli" if preset in ai_assist.CLI_PROVIDERS else ai_assist.FAMILY_PROTOCOL[dp["family"]],
                strict_course=dp.get("strict_course", "off"), effort=dp.get("effort", "auto"),
                image_quality=dp.get("image_quality", "auto"),
                model_note=str(form.get("model_note") or "").strip()[:240],
                context_window_tokens=None, detected_context_window=None, detected_context_window_model="",
            )
            st["models"] = []
            st["fetch_msg"] = ""
            st["fetch_err"] = False
            return {"ok": True}
        if t == "family":
            fam = str(form.get("family") or "other")
            cfg.set_profile(st["cid"], preset=str(form.get("preset") or "custom"), family=fam,
                            protocol=ai_assist.FAMILY_PROTOCOL.get(fam, "openai"))
            return {"ok": True}
        if t == "add":
            _store(form)
            cid = cfg.add_config(tr("配置 {n}").format(n=len(cfg.order) + 1))
            if not cid:
                toast.info(tr("最多只能有 {n} 个配置。").format(n=ai_assist.MAX_CONFIGS))
            else:
                st["cid"] = cid
                st["models"] = []
                st["fetch_msg"] = ""
                st["fetch_err"] = False
            return {"ok": True}
        if t == "remove":
            if not cfg.remove_config(st["cid"]):
                toast.info(tr("至少要留一个配置。"))
            else:
                ids = [c["id"] for c in cfg.configs()]
                st["cid"] = ids[0] if ids else ""
                st["models"] = []
                st["fetch_msg"] = ""
                st["fetch_err"] = False
            return {"ok": True}
        if t == "fetch":
            if st["fetching"]:
                return {"ok": True}
            _store(form)
            prof = dict(cfg.profile(st["cid"]))
            st["fetching"] = True
            st["fetch_err"] = False
            st["fetch_msg"] = tr("正在获取模型列表…")

            def _work():
                try:
                    ms = ai_assist.list_models(prof)
                    st["models"] = list(ms or [])
                    cur_m = str(prof.get("model") or "").strip()
                    det_win = ai_assist.model_context_window(prof, cur_m) if cur_m else None
                    if det_win is not None:
                        cfg.set_profile(st["cid"], detected_context_window=det_win, detected_context_window_model=cur_m)
                    if cur_m and st["models"] and cur_m not in st["models"]:
                        st["fetch_err"] = True
                        st["fetch_msg"] = tr(
                            "已获取 {n} 个可用模型；当前填写的「{cur}」不在此令牌列表中，请从下方下拉框切换。"
                        ).format(n=len(st["models"]), cur=cur_m)
                    else:
                        st["fetch_err"] = False
                        win_tip = tr("（当前模型上下文窗口：{w}）").format(w=det_win) if det_win is not None else ""
                        st["fetch_msg"] = tr("已获取 {n} 个模型，可从下方下拉框直接选择。").format(n=len(st["models"])) + win_tip
                except ai_assist.AIError as e:
                    st["fetch_err"] = True
                    st["fetch_msg"] = tr(e.message)
                except Exception as e:
                    st["fetch_err"] = True
                    st["fetch_msg"] = tr("获取失败：{err}").format(err=f"{type(e).__name__}: {e}")
                finally:
                    st["fetching"] = False
                if callable(ctrl.get("notify")):
                    ctrl["notify"]()

            threading.Thread(target=_work, daemon=True).start()
            return {"ok": True}
        if t == "help":
            from .voice_dialogs import open_help
            threading.Thread(target=lambda: open_help(None), daemon=True).start()
            return {"ok": True}
        if t == "usage":
            _open_usage_log()
            return {"ok": True}
        if t == "diag":
            _open_diagnostics()
            return {"ok": True}
        if t == "save":
            if not _store(form):
                toast.warn(tr("上下文窗口须为 4000 至 2000000 之间的整数（留空为自动识别）。"))
                return {"ok": True}
            name = str(form.get("name") or "").strip()
            if not name:
                toast.warn(tr("名称不能为空。"))
                return {"ok": True}
            if not cfg.rename_config(st["cid"], name):
                toast.warn(tr("这个名称已经有了。"))
                return {"ok": True}
            if cfg.save():
                from ai_assist.request_policy import reset_capabilities
                reset_capabilities(st['cid'])
                st["saved"] = True
                toast.success(tr("已保存。"))
                ctrl["close"]()
            else:
                toast.error(tr("保存失败，请检查应用数据目录的写入权限。"))
            return {"ok": True}
        if t == "cancel":
            ctrl["close"]()
            return {"ok": True}
        return {"ok": False}

    if not getattr(cfg, "model_help_seen", False):
        cfg.model_help_seen = True
        cfg.save()
        from .voice_dialogs import open_help
        threading.Thread(target=lambda: open_help(None), daemon=True).start()

    web_modal.open_custom_window(
        title=tr("AI 模型设置"),
        html_provider=lambda tok: _MODEL_HTML.replace("__VARS__", web_modal.theme_css_vars()).replace("__TOKEN__", json.dumps(tok)),
        get_state=_state,
        handle_action=_action,
        width=640,
        height=750,
        block=True,
        thread_name="oit-model-cfg-dlg",
    )
    return bool(st["saved"])


def open_task_model_settings(_parent, cfg: "ai_assist.AIConfig", role: str, title: str):
    """选择聊天主模型或某项任务使用的 AI 配置。"""
    options = list(cfg.configs())
    if role != "main":
        options = [{"id": "", "name": tr("跟随默认模型")}] + options
    selected_id = cfg.config_for("") if role == "main" else cfg.task_assign.get(role, "")
    vals = web_modal.run_form_modal(
        title=tr(title),
        fields=[{
            "key": "cid",
            "label": tr("模型配置"),
            "type": "select",
            "value": selected_id if any(o["id"] == selected_id for o in options) else options[0]["id"],
            "options": [(o["id"], o["name"]) for o in options],
        }],
        ok_text=tr("保存"),
        width=440,
        height=310,
    )
    if not vals:
        return
    cid = str(vals.get("cid") or "")
    if role == "main":
        if cfg.set_active(cid):
            cfg.assign.clear()
    else:
        cfg.assign_task(role, cid)
    if not cfg.save():
        toast.error(tr("保存失败，请检查应用数据目录的写入权限。"))


_SUGGEST_HTML = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<title>AI 建议</title>
<style>
  :root { __VARS__ }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body { height: 100%; background: var(--bg); color: var(--text);
    font-family: "Microsoft YaHei UI", "Segoe UI", system-ui, sans-serif; font-size: 13px; }
  body { display: flex; flex-direction: column; padding: 16px 18px; gap: 10px; }
  .scroll { flex: 1; overflow-y: auto; display: flex; flex-direction: column; gap: 10px; }
  label { font-size: 12.5px; color: var(--dim); }
  .row { display: flex; gap: 8px; align-items: center; }
  input[type=text], select, textarea {
    width: 100%; border: 1px solid var(--border); background: var(--card); color: var(--text);
    border-radius: 8px; padding: 7px 10px; font: inherit; outline: none;
  }
  textarea { flex: 1; min-height: 280px; resize: none; }
  .item { display: flex; gap: 8px; align-items: flex-start; padding: 6px 8px; border-radius: 6px; }
  .item:hover { background: rgba(128,128,128,.08); }
  .foot { display: flex; justify-content: flex-end; gap: 8px; padding-top: 8px; border-top: 1px solid var(--border); }
  button { border: 1px solid var(--border); background: var(--card); color: var(--text);
    border-radius: 8px; padding: 7px 14px; font: inherit; cursor: pointer; }
  button.primary { background: var(--accent-fill); border-color: var(--accent-fill); color: var(--on-accent); font-weight: 600; }
</style>
</head>
<body>
  <div id="body" class="scroll"></div>
  <div id="foot" class="foot"></div>
<script>
const TOKEN = __TOKEN__;
let picked = new Set();
async function post(b) {
  const r = await fetch('/api/action?token=' + encodeURIComponent(TOKEN), {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(b)
  });
  return r.json();
}
function render(s) {
  const body = document.getElementById('body');
  const foot = document.getElementById('foot');
  body.replaceChildren(); foot.replaceChildren();
  const mkBtn = (label, cls, fn) => {
    const b = document.createElement('button');
    b.textContent = label; if (cls) b.className = cls; b.onclick = fn; foot.appendChild(b);
  };
  if (s.step === 'busy') {
    const d = document.createElement('div'); d.style.padding = '36px'; d.style.textAlign = 'center';
    d.textContent = s.busy_text || '处理中…'; body.appendChild(d);
    mkBtn('取消', '', () => post({ type: 'cancel' }));
    return;
  }
  if (s.step === 'consent') {
    body.innerHTML = `<div style="white-space:pre-wrap;line-height:1.6;color:var(--dim)">${s.info}</div>
      <div><label>发送给</label><div>${s.target}</div></div>
      <div><label>模型</label><input id="c_model" type="text" value="${s.model || ''}" /></div>
      <label class="row"><input id="c_apps" type="checkbox" style="width:auto" checked /> 已安装的应用（名称 + exe 名）</label>
      <div class="row"><label class="row" style="flex:1"><input id="c_hist" type="checkbox" style="width:auto" checked /> 浏览器常访问网站（仅域名与次数）</label>
        <select id="c_days" style="width:90px">${(s.days || []).map(d => `<option value="${d}" ${d===s.default_days?'selected':''}>${d} 天</option>`).join('')}</select></div>
      <div><label>补充说明（可选）</label><input id="c_goal" type="text" /></div>`;
    mkBtn('取消', '', () => post({ type: 'cancel' }));
    mkBtn('采集并预览', 'primary', async () => {
      await post({
        type: 'collect',
        model: document.getElementById('c_model').value,
        want_apps: document.getElementById('c_apps').checked,
        want_hist: document.getElementById('c_hist').checked,
        days: Number(document.getElementById('c_days').value || 90),
        goal: document.getElementById('c_goal').value,
      });
      fetchState();
    });
    return;
  }
  if (s.step === 'preview') {
    const lbl = document.createElement('label'); lbl.textContent = '将要发送的全部内容，可直接编辑：';
    const ta = document.createElement('textarea'); ta.id = 'p_text'; ta.value = s.text || '';
    body.append(lbl, ta);
    mkBtn('取消', '', () => post({ type: 'cancel' }));
    mkBtn('返回', '', async () => { await post({ type: 'back', text: ta.value }); fetchState(); });
    mkBtn('发送', 'primary', async () => { await post({ type: 'send', text: ta.value }); fetchState(); });
    return;
  }
  if (s.step === 'result') {
    const items = s.items || [];
    if (!items.length) {
      const d = document.createElement('div'); d.style.padding = '30px'; d.textContent = '模型没有给出可采纳的条目。';
      body.appendChild(d);
      mkBtn('关闭', '', () => post({ type: 'cancel' }));
      mkBtn('返回修改', 'primary', async () => { await post({ type: 'back_preview' }); fetchState(); });
      return;
    }
    picked = new Set(items.map((_, i) => i));
    items.forEach((it, i) => {
      const lab = document.createElement('label'); lab.className = 'item';
      const cb = document.createElement('input'); cb.type = 'checkbox'; cb.checked = true; cb.style.width = 'auto';
      cb.onchange = () => { cb.checked ? picked.add(i) : picked.delete(i); };
      const sp = document.createElement('span'); sp.textContent = it.label;
      lab.append(cb, sp); body.appendChild(lab);
    });
    mkBtn('取消', '', () => post({ type: 'cancel' }));
    mkBtn('加入名单', 'primary', () => post({ type: 'adopt', indices: Array.from(picked) }));
  }
}
async function fetchState() {
  const r = await fetch('/api/state?token=' + encodeURIComponent(TOKEN));
  const j = await r.json();
  if (j && j.ok) render(j.state);
}
fetchState();
</script>
</body>
</html>
"""


def open_suggest(_parent, cfg: "ai_assist.AIConfig", rules, mode: str, on_done=None):
    """三步 AI 名单建议弹窗（同意 → 预览 → 勾选采纳）。"""
    black = mode != ai_assist.MODE_WHITELIST
    prof = dict(cfg.profile())
    try:
        ai_assist.check_profile(prof)
    except ai_assist.AIError as e:
        toast.warn(tr(e.message) + " —— " + tr("请先配置聊天主模型。"))
        return
    provider = cfg.config_name(cfg.provider)
    st = {
        "step": "consent", "busy_text": "", "model": prof["model"],
        "text": "", "items": [], "goal": "",
    }
    info_text = (
        "· 只读取你勾选的内容，点「发送」后才联网。\n"
        "· 浏览器记录只取域名和访问次数。\n"
        "· 发送前可以在预览里删改。\n"
        "· 只发给下面这家服务商，本程序不保存。"
    )

    def _state() -> dict:
        target = f"{provider} · {st['model']} · {_host(prof['base_url'])}"
        return {
            "step": st["step"],
            "busy_text": st["busy_text"],
            "info": info_text,
            "target": target,
            "model": st["model"],
            "days": list(_DAYS),
            "default_days": _DAYS[1],
            "text": st["text"],
            "items": [
                {"label": f"{it['item']}" + ("" if black else (f" — {it['reason']}" if it.get("reason") else ""))}
                for _k, it in st["items"]
            ],
        }

    def _action(body: dict, ctrl: dict) -> dict:
        t = str(body.get("type") or "")
        if t == "cancel":
            ctrl["close"]()
            return {"ok": True}
        if t == "collect":
            want_a = bool(body.get("want_apps"))
            want_h = bool(body.get("want_hist"))
            if not want_a and not want_h:
                toast.info(tr("至少勾选一项。"))
                return {"ok": True}
            m = str(body.get("model") or "").strip()
            if m:
                st["model"] = m
            days = int(body.get("days") or 90)
            goal = str(body.get("goal") or "").strip()
            st["step"] = "busy"
            st["busy_text"] = tr("正在读取本机信息…")

            def _work():
                try:
                    res = context_collect.collect_context(want_apps=want_a, want_history=want_h, days=days)
                    txt = str(res.get("text") or "")
                    if not txt.strip():
                        toast.info(tr("没有读到可用的内容。"))
                        st["step"] = "consent"
                    else:
                        if goal:
                            txt += f"\n\n【补充说明】\n{goal}"
                        st["text"] = txt
                        st["step"] = "preview"
                except Exception:
                    toast.error(tr("读取失败。"))
                    st["step"] = "consent"
                if callable(ctrl.get("notify")):
                    ctrl["notify"]()

            threading.Thread(target=_work, daemon=True).start()
            return {"ok": True}
        if t == "back":
            st["text"] = str(body.get("text") or "")
            st["step"] = "consent"
            return {"ok": True}
        if t == "back_preview":
            st["step"] = "preview"
            return {"ok": True}
        if t == "send":
            txt = str(body.get("text") or "").strip()
            if not txt:
                toast.info(tr("内容是空的。"))
                return {"ok": True}
            if len(txt) > ai_assist.MAX_CONTEXT_CHARS:
                toast.warn(tr("内容太长了，请删减到 {n} 字以内。").format(n=ai_assist.MAX_CONTEXT_CHARS))
                return {"ok": True}
            st["text"] = txt
            st["step"] = "busy"
            st["busy_text"] = tr("正在请求 {p}…").format(p=provider)
            send_prof = dict(prof, model=st["model"])
            known_d, known_a = ai_assist.extract_known(txt)

            def _send():
                try:
                    res = ai_assist.suggest(send_prof, mode, txt, known_d, known_a)
                    dkey, akey = (BLACK_DOMAINS, BLACK_APPS) if black else (WHITE_DOMAINS, WHITE_APPS)
                    st["items"] = [(dkey, e) for e in res["domains"]] + [(akey, e) for e in res["apps"]]
                    st["step"] = "result"
                except ai_assist.AIError as e:
                    toast.error(tr(e.message))
                    st["step"] = "preview"
                except Exception:
                    toast.error(tr("请求失败。"))
                    st["step"] = "preview"
                if callable(ctrl.get("notify")):
                    ctrl["notify"]()

            threading.Thread(target=_send, daemon=True).start()
            return {"ok": True}
        if t == "adopt":
            idxs = [int(i) for i in (body.get("indices") or []) if 0 <= int(i) < len(st["items"])]
            if not idxs:
                toast.info(tr("没有选中任何条目。"))
                return {"ok": True}
            statuses = [rules.add(st["items"][i][0], st["items"][i][1]["item"])[0] for i in idxs]
            if "staged" in statuses:
                toast.info(tr("已提交，48 小时后生效。"))
            elif "applied" in statuses:
                toast.success(tr("已加入名单。"))
            else:
                toast.info(tr("没有新增项。"))
            if callable(on_done):
                on_done()
            ctrl["close"]()
            return {"ok": True}
        return {"ok": False}

    web_modal.open_custom_window(
        title=tr("AI 建议 · 黑名单") if black else tr("AI 建议 · 白名单"),
        html_provider=lambda tok: _SUGGEST_HTML.replace("__VARS__", web_modal.theme_css_vars()).replace("__TOKEN__", json.dumps(tok)),
        get_state=_state,
        handle_action=_action,
        width=620,
        height=560,
        block=False,
        thread_name="oit-ai-suggest",
    )
