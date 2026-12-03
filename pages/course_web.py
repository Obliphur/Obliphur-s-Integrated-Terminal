# -*- coding: utf-8 -*-
"""🎓 长期课程本地 WebView2 前端（离线单页，纯 SVG 谱表 + 虚拟钢琴 + WebAudio + 实时 MIDI SSE）。"""

_COURSE_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>OIT 长期课程</title>
<style>
  :root {
    --bg: #0f131b;
    --bg-card: #171c28;
    --bg-sub: #121722;
    --border: #2a3346;
    --text: #e6edf7;
    --text-dim: #8b97ad;
    --accent: #67d5f7;
    --accent-fill: #2563eb;
    --on-accent-fill: #ffffff;
    --ok: #34d399;
    --warn: #fbbf24;
    --err: #f87171;
  }
  * { box-sizing: border-box; }
  html, body {
    margin: 0; padding: 0; width: 100%; height: 100%;
    overflow: hidden;
    background: var(--bg); color: var(--text);
    font-family: "Microsoft YaHei UI", "Segoe UI", system-ui, sans-serif;
    font-size: 13.5px;
    user-select: none;
    -webkit-font-smoothing: antialiased;
  }
  .app { display: flex; flex-direction: column; width: 100%; height: 100%; padding: 14px 20px; gap: 10px; }
  .topbar {
    display: flex; align-items: center; justify-content: space-between; gap: 12px;
    border-bottom: 1px solid var(--border); padding-bottom: 10px; flex-shrink: 0;
  }
  .brand { display: flex; align-items: center; gap: 10px; }
  .brand-title { font-size: 18px; font-weight: 700; }
  .pill {
    font-size: 12px; padding: 3px 9px; border-radius: 999px;
    background: var(--bg-card); border: 1px solid var(--border); color: var(--text-dim);
  }
  .pill-accent { color: var(--accent); border-color: var(--accent); }
  .tabs { display: flex; gap: 6px; }
  .tab {
    background: transparent; border: 1px solid transparent; color: var(--text-dim);
    padding: 6px 14px; border-radius: 8px; cursor: pointer; font-family: inherit; font-size: 13px;
  }
  .tab:hover { color: var(--text); background: rgba(127,127,127,0.08); }
  .tab.active { background: var(--bg-card); border-color: var(--border); color: var(--accent); font-weight: 600; }
  .midi-bar { display: flex; align-items: center; gap: 6px; font-size: 12px; }
  .dot { width: 8px; height: 8px; border-radius: 50%; background: var(--text-dim); display: inline-block; }
  .dot.on { background: var(--ok); box-shadow: 0 0 6px var(--ok); }
  .select, .input {
    background: var(--bg-card); color: var(--text); border: 1px solid var(--border);
    border-radius: 6px; padding: 4px 8px; font-family: inherit; font-size: 12px; outline: none;
  }
  .btn {
    appearance: none; border: 1px solid var(--border); background: var(--bg-card); color: var(--text);
    padding: 6px 12px; border-radius: 7px; font-size: 12.5px; cursor: pointer; font-family: inherit;
    transition: border-color .12s, background .12s;
  }
  .btn:hover:not(:disabled) { border-color: var(--accent); background: rgba(127,127,127,0.12); }
  .btn:disabled { opacity: 0.45; cursor: not-allowed; }
  .btn-primary { background: var(--accent-fill); border-color: var(--accent-fill); color: var(--on-accent-fill); font-weight: 600; }
  .btn-primary:hover:not(:disabled) { filter: brightness(1.08); }
  .btn-ok { background: rgba(52,211,153,0.16); border-color: var(--ok); color: var(--ok); font-weight: 600; }
  .btn-err { background: rgba(248,113,113,0.16); border-color: var(--err); color: var(--err); font-weight: 600; }
  .main { flex: 1; min-height: 0; overflow-y: auto; padding-right: 4px; display: flex; flex-direction: column; gap: 12px; }
  .grid-2 { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
  .card {
    background: var(--bg-card); border: 1px solid var(--border); border-radius: 10px;
    padding: 14px 16px; display: flex; flex-direction: column; gap: 10px;
  }
  .card-hdr { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
  .card-title { font-size: 15px; font-weight: 700; }
  .dim { color: var(--text-dim); font-size: 12.5px; line-height: 1.5; }
  .hint-gray { color: var(--text-dim); font-size: 11.5px; opacity: 0.85; }
  .badge {
    display: inline-flex; align-items: center; padding: 2px 8px; border-radius: 999px;
    font-size: 11.5px; font-weight: 600; border: 1px solid var(--border);
  }
  .badge-pass { color: var(--ok); border-color: var(--ok); background: rgba(52,211,153,0.1); }
  .badge-excellent { color: var(--accent); border-color: var(--accent); background: rgba(103,213,247,0.12); }
  .badge-fail { color: var(--err); border-color: var(--err); background: rgba(248,113,113,0.1); }
  .row { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
  .spacer { flex: 1; }
  .phase-bar { display: flex; gap: 6px; align-items: center; flex-wrap: wrap; }
  .phase-step {
    padding: 4px 10px; border-radius: 6px; font-size: 12px;
    background: var(--bg-sub); border: 1px solid var(--border); color: var(--text-dim);
  }
  .phase-step.active { border-color: var(--accent); color: var(--accent); font-weight: 600; }
  .phase-step.done { border-color: var(--ok); color: var(--ok); }
  .staff-box {
    background: #ffffff; color: #111827; border-radius: 8px; padding: 10px 14px;
    border: 1px solid var(--border); overflow-x: auto;
  }
  .piano-wrap {
    position: relative; height: 116px; background: var(--bg-sub); border: 1px solid var(--border);
    border-radius: 8px; padding: 6px; display: flex; overflow: hidden;
  }
  .wk {
    flex: 1; height: 100%; background: #f8fafc; border: 1px solid #94a3b8; border-radius: 0 0 4px 4px;
    position: relative; cursor: pointer; display: flex; align-items: flex-end; justify-content: center;
    padding-bottom: 4px; font-size: 10px; color: #475569; transition: background .08s;
  }
  .wk:hover { background: #e2e8f0; }
  .wk.active { background: #67d5f7; color: #0f172a; font-weight: 700; }
  .wk.ok { background: #34d399; color: #064e3b; }
  .wk.err { background: #f87171; color: #450a0a; }
  .bk {
    position: absolute; top: 6px; height: 62%; width: 2.3%; background: #1e293b;
    border: 1px solid #0f172a; border-radius: 0 0 3px 3px; z-index: 3; cursor: pointer;
    transform: translateX(-50%);
  }
  .bk:hover { background: #334155; }
  .bk.active { background: #38bdf8; }
  .bk.ok { background: #10b981; }
  .bk.err { background: #ef4444; }
  .bar-track { height: 8px; border-radius: 999px; background: var(--bg-sub); overflow: hidden; border: 1px solid var(--border); }
  .bar-fill { height: 100%; background: var(--accent); transition: width .25s; }
  .modal-bg {
    position: fixed; inset: 0; background: rgba(0,0,0,0.62); display: none;
    align-items: center; justify-content: center; z-index: 50; padding: 20px;
  }
  .modal-bg.open { display: flex; }
  .modal-card {
    background: var(--bg-card); border: 1px solid var(--border); border-radius: 12px;
    width: min(560px, 100%); max-height: 85vh; overflow-y: auto; padding: 18px;
    display: flex; flex-direction: column; gap: 12px;
  }
  pre.report-pre {
    margin: 0; white-space: pre-wrap; font-family: inherit; font-size: 12.5px; line-height: 1.55;
    background: var(--bg-sub); border: 1px solid var(--border); border-radius: 8px; padding: 10px 12px;
  }
</style>
</head>
<body>
<div class="app">
  <div class="topbar">
    <div class="brand">
      <div class="brand-title">🎓 长期课程</div>
      <span class="pill pill-accent" id="stageBadge">音乐素养 · Stage 0</span>
      <div class="tabs" id="navTabs">
        <button class="tab active" data-tab="today">今日</button>
        <button class="tab" data-tab="outline">大纲</button>
        <button class="tab" data-tab="archive">档案</button>
      </div>
    </div>
    <div class="midi-bar">
      <span class="dot" id="midiDot"></span>
      <span id="midiStatusText">MIDI 未连接</span>
      <select class="select" id="midiSelect"></select>
      <button class="btn" id="btnMidiReconnect">重连</button>
    </div>
  </div>

  <div class="main" id="mainArea"></div>
</div>

<div class="modal-bg" id="handinModal">
  <div class="modal-card">
    <div class="card-hdr">
      <div class="card-title">今日交卷 · 检验预览</div>
      <button class="btn" id="btnCloseModal">关闭</button>
    </div>
    <pre class="report-pre" id="handinPreviewText"></pre>
    <div class="row">
      <span class="dim">提交后将由当前人设（如 Claudia）检验点评，评语会独立存档回课程档案。</span>
      <div class="spacer"></div>
      <button class="btn" id="btnCancelHandin">取消</button>
      <button class="btn btn-primary" id="btnConfirmHandin">确认交卷</button>
    </div>
  </div>
</div>

<script>
const TOKEN = __TOKEN__;
let state = null;
let currentTab = 'today';
let outlineStage = null;
let workspace = null; // null | {mode:'theory'|'performance', ...}
let activeMidiKeys = new Set();
let flashKeys = new Map(); // midi -> 'ok'|'err'
let audioCtx = null;

const $ = (id) => document.getElementById(id);
const WHITE_NOTES = [48,50,52,53,55,57,59, 60,62,64,65,67,69,71, 72,74,76,77,79];
const BLACK_NOTES = [
  {midi:49, afterIdx:0}, {midi:51, afterIdx:1}, {midi:54, afterIdx:3}, {midi:56, afterIdx:4}, {midi:58, afterIdx:5},
  {midi:61, afterIdx:7}, {midi:63, afterIdx:8}, {midi:66, afterIdx:10}, {midi:68, afterIdx:11}, {midi:70, afterIdx:12},
  {midi:73, afterIdx:14}, {midi:75, afterIdx:15}, {midi:78, afterIdx:17}
];
const NOTE_LABELS = ['C','C#','D','Eb','E','F','F#','G','Ab','A','Bb','B'];
function midiName(m) { return NOTE_LABELS[m % 12] + (Math.floor(m / 12) - 1); }

function ensureAudio() {
  if (!audioCtx) audioCtx = new (window.AudioContext || window.webkitAudioContext)();
  if (audioCtx.state === 'suspended') audioCtx.resume();
  return audioCtx;
}
function playTone(midi, durSec = 0.45, delaySec = 0) {
  try {
    const ctx = ensureAudio();
    const t0 = ctx.currentTime + delaySec;
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = 'triangle';
    osc.frequency.setValueAtTime(440 * Math.pow(2, (midi - 69) / 12), t0);
    gain.gain.setValueAtTime(0.001, t0);
    gain.gain.exponentialRampToValueAtTime(0.24, t0 + 0.018);
    gain.gain.exponentialRampToValueAtTime(0.001, t0 + Math.max(0.12, durSec));
    osc.connect(gain); gain.connect(ctx.destination);
    osc.start(t0); osc.stop(t0 + Math.max(0.15, durSec + 0.03));
  } catch (_) {}
}
function playClick(accent = false, delaySec = 0) {
  try {
    const ctx = ensureAudio();
    const t0 = ctx.currentTime + delaySec;
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = 'sine';
    osc.frequency.setValueAtTime(accent ? 1200 : 840, t0);
    gain.gain.setValueAtTime(0.2, t0);
    gain.gain.exponentialRampToValueAtTime(0.001, t0 + 0.05);
    osc.connect(gain); gain.connect(ctx.destination);
    osc.start(t0); osc.stop(t0 + 0.06);
  } catch (_) {}
}

async function postAction(payload) {
  const res = await fetch('/api/action?token=' + encodeURIComponent(TOKEN), {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(payload || {})
  });
  return await res.json();
}
async function fetchState() {
  try {
    const res = await fetch('/api/state?token=' + encodeURIComponent(TOKEN));
    const j = await res.json();
    if (j && j.ok) {
      state = j.state;
      applyTheme(state.theme || {});
      renderTopMidi();
      if (!workspace) renderMain();
    }
  } catch (_) {}
}
function applyTheme(t) {
  const r = document.documentElement.style;
  if (t.bg) r.setProperty('--bg', t.bg);
  if (t.bg_card) r.setProperty('--bg-card', t.bg_card);
  if (t.border) r.setProperty('--border', t.border);
  if (t.text) r.setProperty('--text', t.text);
  if (t.text_dim) r.setProperty('--text-dim', t.text_dim);
  if (t.accent) r.setProperty('--accent', t.accent);
  if (t.accent_fill) r.setProperty('--accent-fill', t.accent_fill);
  if (t.on_accent_fill) r.setProperty('--on-accent-fill', t.on_accent_fill);
}

function renderTopMidi() {
  if (!state) return;
  const snap = state.snapshot || {};
  if ($('stageBadge')) $('stageBadge').textContent = '音乐素养 · Stage ' + (snap.stage || 0);
  const m = state.midi || {};
  $('midiDot').className = 'dot' + (m.connected ? ' on' : '');
  $('midiStatusText').textContent = m.connected ? ('MIDI 已连接: ' + (m.active_name || '')) : (m.error || 'MIDI 未连接（可用虚拟键盘）');
  const sel = $('midiSelect');
  const devs = m.devices || [];
  sel.innerHTML = '';
  if (!devs.length) {
    const opt = document.createElement('option');
    opt.value = ''; opt.textContent = '无可用 MIDI 设备';
    sel.appendChild(opt);
  } else {
    devs.forEach(d => {
      const opt = document.createElement('option');
      opt.value = d.key; opt.textContent = d.name;
      if (d.key === m.active_key) opt.selected = true;
      sel.appendChild(opt);
    });
  }
}

function gradeBadge(grade) {
  if (grade === 'excellent') return '<span class="badge badge-excellent">优秀</span>';
  if (grade === 'pass') return '<span class="badge badge-pass">合格</span>';
  return '<span class="badge badge-fail">未达标</span>';
}

function daysSince(iso) {
  if (!iso) return 0;
  const ms = Date.now() - Date.parse(iso);
  return isNaN(ms) ? 0 : Math.floor(ms / 86400000);
}

function renderMain() {
  if (!state) return;
  const area = $('mainArea');
  if (workspace) {
    if (workspace.mode === 'theory') renderTheoryWorkspace(area);
    else renderPerfWorkspace(area);
    return;
  }
  if (currentTab === 'today') renderToday(area);
  else if (currentTab === 'outline') renderOutline(area);
  else renderArchive(area);
}

function renderToday(area) {
  const snap = state.snapshot || {};
  const tracks = snap.tracks || {};
  const units = state.units || [];
  const tState = tracks.theory || {unlocked_units:['0.1'], unit_best_scores:{}};
  const pState = tracks.performance || {unlocked_units:['0.1'], unit_best_scores:{}};
  const tDays = daysSince(tState.last_practiced_at);
  const pDays = daysSince(pState.last_practiced_at);
  const tCur = tState.unlocked_units[tState.unlocked_units.length - 1] || '0.1';
  const pCur = pState.unlocked_units[pState.unlocked_units.length - 1] || '0.1';
  const todaySes = snap.today_sessions || [];
  const latestInsp = snap.latest_inspected;
  const weakItems = snap.weak_items || [];

  const stages = state.stages || [{stage:0, title:'Stage 0'}];
  const curStage = snap.stage || 0;
  const canExamCur = Boolean(snap.can_exam);
  const unitOpts = (unlocked, cur) => stages.map(st => {
    const sUnits = units.filter(u => (u.stage || 0) === st.stage);
    if (!sUnits.length) return '';
    const opts = sUnits.map(u => {
      const ok = unlocked.includes(u.id);
      return `<option value="${u.id}" ${u.id===cur?'selected':''} ${ok?'':'disabled'}>Unit ${u.id} · ${u.title}${ok?'':' (未解锁)'}</option>`;
    }).join('');
    return `<optgroup label="${st.title}">${opts}</optgroup>`;
  }).join('');

  area.innerHTML = `
    <div class="grid-2">
      <div class="card">
        <div class="card-hdr">
          <div class="card-title">🎼 乐理与练耳</div>
          <span class="pill">约 30 min · 题卡 + 琴键联动</span>
        </div>
        <div class="dim">概念卡片 → 交互按音/听辨 → 限时小测。合格线 75 分，优秀线 90 分。</div>
        ${tDays >= 4 ? `<div class="hint-gray">已有 ${tDays} 天未练习乐理与练耳，建议先做一次热身巩固。</div>` : ''}
        <div class="row">
          <select class="select" id="selTheoryUnit">${unitOpts(tState.unlocked_units, tCur)}</select>
          <div class="spacer"></div>
          <button class="btn btn-primary" id="btnStartTheory">开始练习</button>
        </div>
      </div>

      <div class="card">
        <div class="card-hdr">
          <div class="card-title">🎹 演奏与视奏</div>
          <span class="pill">约 30 min · 沉浸练琴台</span>
        </div>
        <div class="dim">热身 → 30秒读谱视奏 → 自由控速乐段打磨。实时 MIDI 判分（音准/稳度/时值）。</div>
        ${pDays >= 4 ? `<div class="hint-gray">已有 ${pDays} 天未上手演奏，回来先慢速热身即可。</div>` : ''}
        <div class="row">
          <select class="select" id="selPerfUnit">${unitOpts(pState.unlocked_units, pCur)}</select>
          <div class="spacer"></div>
          <button class="btn btn-primary" id="btnStartPerf">开始练琴</button>
        </div>
      </div>
    </div>

    <div class="card">
      <div class="card-hdr">
        <div class="card-title">📬 今日练习与交卷检验</div>
        <div class="row">
          <button class="btn" id="btnStartExam" ${canExamCur ? '' : 'disabled'}>${canExamCur ? `开启 Stage ${curStage} 结业大考` : `Stage ${curStage} 大考（需先通过 ${curStage}.1–${curStage}.4）`}</button>
          <button class="btn btn-primary" id="btnOpenHandin" ${todaySes.length ? '' : 'disabled'}>今日交卷（提交检验）</button>
        </div>
      </div>
      ${todaySes.length ? todaySes.map(s => `
        <div class="row" style="padding:6px 10px;background:var(--bg-sub);border-radius:7px;border:1px solid var(--border)">
          <strong>${s.track==='theory'?'乐理与练耳':'演奏与视奏'} · Unit ${s.unit}</strong>
          ${gradeBadge(s.grade)}
          <span>${s.score} 分</span>
          <span class="dim">${(s.highlights||[]).concat(s.weaknesses||[]).slice(0,2).join('；')}</span>
        </div>
      `).join('') : '<div class="dim">今天还没有已完成的课次。自选上方任意一条轨道开练，完成后即可合并交卷。</div>'}
    </div>

    <div class="card">
      <div class="card-hdr">
        <div class="card-title">🎵 阶段娱乐名曲 · 边玩边练</div>
        <span class="pill">Stage ${curStage} 真实古典名曲 · 轻松弹奏不计挂科</span>
      </div>
      <div class="grid-2">
        ${(state.repertoire || []).filter(r => r.stage === curStage).map(r => `
          <div style="padding:10px 12px;background:var(--bg-sub);border:1px solid var(--border);border-radius:8px;display:flex;flex-direction:column;gap:6px">
            <div class="row">
              <strong>${r.title_zh}</strong>
              <span class="pill">${r.simplify_label || r.simplify}</span>
            </div>
            <div class="dim">${r.composer} · ${r.tips}</div>
            <div class="row">
              <div class="spacer"></div>
              <button class="btn btn-primary" onclick="startFunPiece('${r.id}', 1)">弹着玩</button>
            </div>
          </div>
        `).join('')}
      </div>
    </div>

    <div class="card">
      <div class="card-hdr">
        <div class="card-title">📝 最近检验批注与今日热身重点</div>
        <span class="dim">${latestInsp ? (latestInsp.persona || '检验官') + ' · ' + (latestInsp.date || '') : '暂无检验记录'}</span>
      </div>
      <div class="dim">${latestInsp ? latestInsp.inspection_reply : '交卷后，当前人设对成绩单的点评会持久保存在这里（不随聊天记录清空而丢失）。'}</div>
      <div class="row">
        <span class="pill pill-accent">今日热身重点：${latestInsp ? latestInsp.top_weakness : (weakItems.length ? weakItems[0].prompt : '按当前单元节奏稳步推进')}</span>
      </div>
    </div>
  `;

  $('btnStartTheory').onclick = () => startTheory($('selTheoryUnit').value, 'lesson');
  $('btnStartPerf').onclick = () => startPerf($('selPerfUnit').value, 'lesson');
  $('btnStartExam').onclick = () => startPerf(`${curStage}.exam`, 'exam');
  $('btnOpenHandin').onclick = openHandinPreview;
}

function renderOutline(area) {
  const snap = state.snapshot || {};
  const stages = state.stages || [{stage:0, title:'Stage 0 · 启蒙坐标', summary:''}];
  const curStage = snap.stage || 0;
  if (outlineStage === null) outlineStage = curStage;
  const activeStageMeta = stages.find(s => s.stage === outlineStage) || stages[0];
  const tState = (snap.tracks || {}).theory || {unlocked_units:['0.1'], unit_best_scores:{}, exams_passed:[]};
  const pState = (snap.tracks || {}).performance || {unlocked_units:['0.1'], unit_best_scores:{}, exams_passed:[]};
  const units = (state.units || []).filter(u => (u.stage || 0) === outlineStage);
  const examMeta = (state.exams && state.exams[outlineStage]) || state.exam;
  const canExam = Boolean((snap.can_exam_by_stage || {})[String(outlineStage)]);
  const examPassed = (pState.exams_passed || []).includes(outlineStage);

  const stageTabs = `
    <div class="row">
      <div class="phase-bar">
        ${stages.map(s => `
          <button class="phase-step ${s.stage===outlineStage?'active':''} ${(pState.exams_passed||[]).includes(s.stage)?'done':''}" onclick="selectOutlineStage(${s.stage})">
            Stage ${s.stage}
          </button>
        `).join('')}
      </div>
      <span class="dim">${activeStageMeta.summary || ''}</span>
    </div>
  `;

  const unitCards = units.map(u => {
    const tOk = tState.unlocked_units.includes(u.id);
    const pOk = pState.unlocked_units.includes(u.id);
    const tb = tState.unit_best_scores[u.id];
    const pb = pState.unit_best_scores[u.id];
    return `
      <div class="card">
        <div class="card-hdr">
          <div class="card-title">Unit ${u.id} · ${u.title}</div>
          <span class="pill">目标速度 ${u.target_bpm} BPM</span>
        </div>
        <div class="dim">${u.summary}</div>
        <div class="row">
          <span>乐理最高：${tb ? tb.score + '分 ' + gradeBadge(tb.grade) : '未完成'}</span>
          <button class="btn" ${tOk?'':'disabled'} onclick="startTheory('${u.id}','lesson')">进入乐理</button>
          <span style="margin-left:12px">演奏最高：${pb ? pb.score + '分 ' + gradeBadge(pb.grade) : '未完成'}</span>
          <button class="btn" ${pOk?'':'disabled'} onclick="startPerf('${u.id}','lesson')">进入演奏</button>
        </div>
      </div>
    `;
  }).join('');

  const examCard = examMeta ? `
    <div class="card">
      <div class="card-hdr">
        <div class="card-title">🏆 ${examMeta.title}</div>
        ${examPassed ? '<span class="badge badge-excellent">已通过</span>' : `<span class="pill">${canExam ? '已解锁' : `需先通过 ${outlineStage}.1–${outlineStage}.4`}</span>`}
      </div>
      <div class="dim">${examMeta.summary}</div>
      <div class="row">
        <div class="spacer"></div>
        <button class="btn btn-primary" ${canExam?'':'disabled'} onclick="startPerf('${examMeta.id}','exam')">进入 Stage ${outlineStage} 结业大考</button>
      </div>
    </div>
  ` : '';

  const funCards = (state.repertoire || []).filter(r => r.stage === outlineStage);
  const funSection = funCards.length ? `
    <div class="card">
      <div class="card-hdr">
        <div class="card-title">🎵 Stage ${outlineStage} 娱乐名曲库</div>
        <span class="pill">内置公有领域经典乐谱</span>
      </div>
      <div class="grid-2">
        ${funCards.map(r => `
          <div style="padding:10px 12px;background:var(--bg-sub);border:1px solid var(--border);border-radius:8px;display:flex;flex-direction:column;gap:6px">
            <div class="row"><strong>${r.title_zh}</strong><span class="pill">${r.simplify_label || r.simplify}</span></div>
            <div class="dim">${r.composer} · ${r.tips}</div>
            <div class="row"><div class="spacer"></div><button class="btn" onclick="startFunPiece('${r.id}', 1)">弹着玩</button></div>
          </div>
        `).join('')}
      </div>
    </div>
  ` : '';

  area.innerHTML = stageTabs + unitCards + examCard + funSection;
}

function selectOutlineStage(st) {
  outlineStage = st;
  renderMain();
}

function renderArchive(area) {
  const snap = state.snapshot || {};
  const reports = snap.reports || [];
  const weakItems = snap.weak_items || [];
  area.innerHTML = `
    <div class="card">
      <div class="card-hdr"><div class="card-title">📚 历史交卷与检验档案</div></div>
      ${reports.length ? reports.map(r => `
        <div style="padding:10px;background:var(--bg-sub);border:1px solid var(--border);border-radius:8px;display:flex;flex-direction:column;gap:4px">
          <div class="row">
            <strong>${r.date}</strong>
            ${gradeBadge(r.overall_grade)}
            <span>${r.overall_score} 分</span>
            <span class="dim">${r.summary_text}</span>
          </div>
          <div class="dim">短板：${r.top_weakness}</div>
          ${r.inspection_reply ? `<div style="color:var(--accent);font-size:12.5px">批注（${r.persona || '检验'}）：${r.inspection_reply}</div>` : '<div class="hint-gray">等待检验回复同步…</div>'}
        </div>
      `).join('') : '<div class="dim">还没有提交过交卷日报。</div>'}
    </div>
    <div class="card">
      <div class="card-hdr"><div class="card-title">🎯 错题短板库 (${weakItems.length})</div></div>
      ${weakItems.length ? weakItems.map(w => `
        <div class="row" style="padding:6px 8px;background:var(--bg-sub);border:1px solid var(--border);border-radius:6px">
          <span>${w.prompt}</span>
          <span class="pill">错 ${w.wrong_count} 次</span>
          <div class="spacer"></div>
          <button class="btn" onclick="clearWeak('${w.id}')">已掌握移除</button>
        </div>
      `).join('') : '<div class="dim">暂无错题短板，保持得很好。</div>'}
    </div>
  `;
}

async function clearWeak(id) {
  await postAction({type: 'clear_weak_item', id});
  await fetchState();
}

async function openHandinPreview() {
  const res = await postAction({type: 'preview_daily_report'});
  if (!res.ok) return;
  $('handinPreviewText').textContent = res.prompt || '';
  $('handinModal').classList.add('open');
}
$('btnCloseModal').onclick = $('btnCancelHandin').onclick = () => $('handinModal').classList.remove('open');
$('btnConfirmHandin').onclick = async () => {
  $('handinModal').classList.remove('open');
  const res = await postAction({type: 'submit_daily_report'});
  if (res && res.ok) await fetchState();
};

// ---------------- SVG 五线谱渲染 ----------------
const DIATONIC_MAP = {0:0, 1:0, 2:1, 3:1, 4:2, 5:3, 6:3, 7:4, 8:4, 9:5, 10:5, 11:6};
const SHARP_PCS = new Set([1, 6]); // C#, F#
const FLAT_PCS = new Set([3, 8, 10]); // Eb, Ab, Bb

function midiToStep(m) {
  const oct = Math.floor(m / 12) - 1;
  return oct * 7 + DIATONIC_MAP[m % 12];
}
const STAFF_X_START = 76;
const STAFF_NOTE_SPACING = 36;

function beatsPerMeasureFromSig(timeSig) {
  const parts = String(timeSig || '4/4').split('/');
  const num = parseInt(parts[0] || '4', 10);
  const den = parseInt(parts[1] || '4', 10);
  if (!num || !den) return 4;
  return num * (4 / den);
}

function renderSingleStaff(notes, clef, width, xStart, noteSpacing, noteResults) {
  const yMid = 62; // B4 for treble, D3 for bass
  const refStep = clef === 'bass' ? midiToStep(50) : midiToStep(71); // D3=50, B4=71
  const stepH = 5;
  let svg = '';
  for (let i = -2; i <= 2; i++) {
    const y = yMid + i * 10;
    svg += `<line x1="18" y1="${y}" x2="${width-12}" y2="${y}" stroke="#334155" stroke-width="1.1"/>`;
  }
  svg += `<text x="22" y="${yMid + 8}" font-size="28" fill="#0f172a" font-family="serif">${clef==='bass'?'𝄢':'𝄞'}</text>`;
  notes.forEach((n, idx) => {
    const beatVal = n.beat !== undefined ? n.beat : idx;
    const x = xStart + beatVal * noteSpacing;
    const step = midiToStep(n.midi);
    const y = yMid - (step - refStep) * stepH;
    // 加线
    for (let ls = refStep + 6; ls <= step; ls += 2) {
      const ly = yMid - (ls - refStep) * stepH;
      svg += `<line x1="${x-10}" y1="${ly}" x2="${x+10}" y2="${ly}" stroke="#334155" stroke-width="1.1"/>`;
    }
    for (let ls = refStep - 6; ls >= step; ls -= 2) {
      const ly = yMid - (ls - refStep) * stepH;
      svg += `<line x1="${x-10}" y1="${ly}" x2="${x+10}" y2="${ly}" stroke="#334155" stroke-width="1.1"/>`;
    }
    const pc = n.midi % 12;
    if (SHARP_PCS.has(pc)) svg += `<text x="${x-16}" y="${y+4}" font-size="13" fill="#0f172a">#</text>`;
    else if (FLAT_PCS.has(pc)) svg += `<text x="${x-16}" y="${y+4}" font-size="13" fill="#0f172a">b</text>`;

    let fill = '#0f172a';
    if (noteResults && noteResults[idx]) fill = noteResults[idx].ok ? '#059669' : '#dc2626';
    const dur = n.dur || 1;
    const hollow = dur >= 2;
    svg += `<ellipse class="notehead" data-beat="${beatVal}" cx="${x}" cy="${y}" rx="6.5" ry="4.5" fill="${hollow?'#ffffff':fill}" stroke="${fill}" stroke-width="1.8" transform="rotate(-15 ${x} ${y})"/>`;
    if (dur < 4) {
      const stemUp = step <= refStep;
      const sx = stemUp ? x + 5.5 : x - 5.5;
      const sy2 = stemUp ? y - 24 : y + 24;
      svg += `<line x1="${sx}" y1="${y}" x2="${sx}" y2="${sy2}" stroke="${fill}" stroke-width="1.5"/>`;
      if (dur <= 0.5) {
        svg += `<path d="M${sx} ${sy2} Q${sx+8} ${sy2+8} ${sx+4} ${sy2+15}" stroke="${fill}" stroke-width="1.6" fill="none"/>`;
      }
    }
    if (n.finger) {
      svg += `<text x="${x-3}" y="${y-14}" font-size="10" fill="#475569">${n.finger}</text>`;
    }
  });
  return svg;
}

function renderStaffSVG(notes, clef, noteResults = null, activeBeat = null, timeSig = '4/4', startMeasure = 1) {
  const maxBeat = notes.reduce((a, n) => Math.max(a, (n.beat || 0) + (n.dur || 1)), Math.max(4, notes.length));
  const noteSpacing = STAFF_NOTE_SPACING;
  const xStart = STAFF_X_START;
  const width = Math.max(460, xStart + maxBeat * noteSpacing + 30);
  const bpm = beatsPerMeasureFromSig(timeSig);
  const numBars = Math.max(1, Math.ceil(maxBeat / bpm));
  const isGrand = clef === 'grand';
  const height = isGrand ? 216 : 122;
  const yTop = isGrand ? 42 : 42;
  const yBot = isGrand ? 178 : 82;

  let barsSvg = '';
  for (let m = 0; m < numBars; m++) {
    const bx = xStart + m * bpm * noteSpacing - 12;
    if (m > 0) {
      barsSvg += `<line x1="${bx}" y1="${yTop}" x2="${bx}" y2="${yBot}" stroke="#94a3b8" stroke-width="1"/>`;
    }
    barsSvg += `<text x="${Math.max(54, bx + 4)}" y="16" font-size="10.5" fill="#64748b" font-weight="600">${startMeasure + m}</text>`;
  }

  const hasHead = activeBeat !== null && activeBeat !== undefined;
  const hx = hasHead ? (xStart + activeBeat * noteSpacing) : xStart;
  const playheadSvg = `<line id="playheadLine" x1="${hx}" y1="20" x2="${hx}" y2="${height - 10}" stroke="#2563eb" stroke-width="2.2" stroke-dasharray="4 2" style="display:${hasHead?'inline':'none'}"/>`;

  if (isGrand) {
    const rh = notes.filter(n => (n.hand ? n.hand === 'R' : n.midi >= 60));
    const lh = notes.filter(n => (n.hand ? n.hand === 'L' : n.midi < 60));
    return `<svg width="${width}" height="216" viewBox="0 0 ${width} 216">
      <line x1="16" y1="42" x2="16" y2="176" stroke="#0f172a" stroke-width="2.5"/>
      ${barsSvg}
      <g>${renderSingleStaff(rh, 'treble', width, xStart, noteSpacing, null)}</g>
      <g transform="translate(0, 96)">${renderSingleStaff(lh, 'bass', width, xStart, noteSpacing, null)}</g>
      ${playheadSvg}
    </svg>`;
  }
  return `<svg width="${width}" height="122" viewBox="0 0 ${width} 122">${barsSvg}${renderSingleStaff(notes, clef || 'treble', width, xStart, noteSpacing, noteResults)}${playheadSvg}</svg>`;
}

function renderVirtualPiano() {
  const wHtml = WHITE_NOTES.map(m => {
    const cls = ['wk', activeMidiKeys.has(m)?'active':'', flashKeys.get(m)||''].filter(Boolean).join(' ');
    return `<div class="${cls}" data-midi="${m}">${m%12===0 ? midiName(m) : ''}</div>`;
  }).join('');
  const totalW = WHITE_NOTES.length;
  const bHtml = BLACK_NOTES.map(b => {
    const leftPct = ((b.afterIdx + 1) / totalW) * 100;
    const cls = ['bk', activeMidiKeys.has(b.midi)?'active':'', flashKeys.get(b.midi)||''].filter(Boolean).join(' ');
    return `<div class="${cls}" style="left:${leftPct.toFixed(2)}%" data-midi="${b.midi}"></div>`;
  }).join('');
  return `<div class="piano-wrap" id="virtualPiano">${wHtml}${bHtml}</div>`;
}

function bindVirtualPiano(onDown, onUp) {
  const el = $('virtualPiano');
  if (!el) return;
  el.querySelectorAll('[data-midi]').forEach(k => {
    const m = parseInt(k.getAttribute('data-midi'), 10);
    k.onmousedown = () => { playTone(m, 0.35); onDown(m); };
    k.onmouseup = () => onUp && onUp(m);
  });
}

// ---------------- 轨道 1：乐理与练耳工作台 ----------------
async function startTheory(unitId, mode) {
  const res = await postAction({type: 'start_theory', unit_id: unitId, mode});
  if (!res.ok) return;
  const sess = res.session;
  workspace = {
    mode: 'theory', unitId,
    phase: 'concepts', // concepts | drills | quiz | done
    concepts: sess.concept_cards || [],
    drills: sess.drills || [],
    quiz: sess.quiz || [],
    idx: 0,
    results: [],
    replays: 0,
    itemStartedAt: performance.now(),
    chordHeld: new Set(),
    rhythmTaps: [],
    melodyBuffer: [],
    feedback: '',
    summary: null,
  };
  renderMain();
}

function currentTheoryItem() {
  if (!workspace || workspace.mode !== 'theory') return null;
  const list = workspace.phase === 'quiz' ? workspace.quiz : workspace.drills;
  return list[workspace.idx] || null;
}

function renderTheoryWorkspace(area) {
  const w = workspace;
  const item = currentTheoryItem();
  const phaseStep = (p, label) => `<div class="phase-step ${w.phase===p?'active':''}">${label}</div>`;
  let body = '';

  if (w.phase === 'concepts') {
    body = w.concepts.map(c => `
      <div class="card"><div class="card-title">${c.title}</div><div class="dim">${c.body}</div></div>
    `).join('') + `
      <div class="row"><div class="spacer"></div><button class="btn btn-primary" id="btnGoDrills">进入交互练习 (${w.drills.length} 题)</button></div>
    `;
  } else if (w.phase === 'done' && w.summary) {
    const s = w.summary;
    body = `
      <div class="card">
        <div class="card-hdr">
          <div class="card-title">乐理与练耳 · 本次结算</div>
          ${gradeBadge(s.grade)}
        </div>
        <div style="font-size:28px;font-weight:700">${s.score} 分</div>
        <div class="dim">正确率得分：${s.breakdown.accuracy} / 70 · 流畅度得分：${s.breakdown.fluency} / 30</div>
        ${s.hard_gate_failed.length ? `<div style="color:var(--err)">触发硬门槛：${s.hard_gate_failed.join('；')}</div>` : ''}
        <div class="dim">亮点：${(s.highlights||[]).join('；') || '—'}</div>
        <div class="dim">短板：${(s.weaknesses||[]).join('；') || '无'}</div>
        <div class="row"><div class="spacer"></div><button class="btn btn-primary" id="btnBackToday">返回今日大厅</button></div>
      </div>
    `;
  } else if (item) {
    const list = w.phase === 'quiz' ? w.quiz : w.drills;
    const isStaff = item.kind === 'staff_to_key';
    const isEarChoice = ['ear_direction', 'ear_step_skip', 'ear_interval', 'ear_choice'].includes(item.kind);
    const isRhythm = item.kind === 'ear_rhythm_tap';
    const isMelody = item.kind === 'ear_melody_playback';

    body = `
      <div class="card">
        <div class="card-hdr">
          <div class="card-title">${w.phase==='quiz'?'限时小测':'交互练习'} (${w.idx+1} / ${list.length})</div>
          <span class="pill">${item.hint || ''}</span>
        </div>
        <div style="font-size:16px;font-weight:600">${item.prompt}</div>
        ${isStaff ? `<div class="staff-box">${renderStaffSVG([{midi:item.target.midis[0], beat:0, dur:1}], item.clef || 'treble')}</div>` : ''}
        ${isEarChoice ? `
          <div class="row">
            <button class="btn btn-primary" id="btnPlayEar">🔊 播放音频 (已重听 ${w.replays} 次)</button>
            ${(item.target.choices||[]).map(c => `<button class="btn ear-choice" data-val="${c.value}">${c.label}</button>`).join('')}
          </div>
        ` : ''}
        ${isRhythm ? `
          <div class="row">
            <button class="btn btn-primary" id="btnPlayRhythm">🔊 听示范节奏 (已重听 ${w.replays} 次)</button>
            <span class="pill">已敲击：${w.rhythmTaps.length} / ${item.target.beats.length} 下（敲任意琴键）</span>
            <button class="btn" id="btnSubmitRhythm">提交节奏</button>
          </div>
        ` : ''}
        ${isMelody ? `
          <div class="row">
            <button class="btn btn-primary" id="btnPlayMelody">🔊 听示范旋律 (已重听 ${w.replays} 次)</button>
            <span class="pill">已弹：${w.melodyBuffer.map(midiName).join(' → ') || '等待琴键输入'}</span>
            <button class="btn" id="btnClearMelody">重弹</button>
          </div>
        ` : ''}
        ${w.feedback ? `<div style="font-weight:600;color:${w.feedback.startsWith('✓')?'var(--ok)':'var(--err)'}">${w.feedback}</div>` : ''}
        ${renderVirtualPiano()}
      </div>
    `;
  }

  area.innerHTML = `
    <div class="row">
      <button class="btn" id="btnExitWs">← 退出练习</button>
      <div class="phase-bar">
        ${phaseStep('concepts', '1. 概念卡片')}
        ${phaseStep('drills', '2. 交互练习')}
        ${phaseStep('quiz', '3. 限时小测')}
        ${phaseStep('done', '4. 结算')}
      </div>
      <div class="spacer"></div>
      <button class="btn" id="btnRerollTheory">🎲 换一组新题</button>
    </div>
    ${body}
  `;

  $('btnExitWs').onclick = () => { workspace = null; fetchState(); };
  $('btnRerollTheory').onclick = async () => {
    await startTheory(w.unitId, 'lesson');
    if (workspace && workspace.mode === 'theory') {
      workspace.phase = 'drills'; workspace.idx = 0; workspace.itemStartedAt = performance.now();
      renderMain();
    }
  };
  if ($('btnGoDrills')) $('btnGoDrills').onclick = () => { w.phase = 'drills'; w.idx = 0; w.itemStartedAt = performance.now(); renderMain(); };
  if ($('btnBackToday')) $('btnBackToday').onclick = () => { workspace = null; fetchState(); };
  if ($('btnPlayEar')) $('btnPlayEar').onclick = () => {
    w.replays += 1;
    (item.target.play || []).forEach((stepItem, i) => {
      if (Array.isArray(stepItem)) {
        stepItem.forEach(m => playTone(m, 0.75, i * 0.75));
      } else {
        playTone(stepItem, 0.5, i * 0.55);
      }
    });
    renderMain();
  };
  document.querySelectorAll('.ear-choice').forEach(btn => {
    btn.onclick = () => recordTheoryAnswer(btn.getAttribute('data-val') === item.target.answer);
  });
  if ($('btnPlayRhythm')) $('btnPlayRhythm').onclick = () => {
    w.replays += 1;
    const step = 60 / (item.target.bpm || 66);
    (item.target.beats || []).forEach(b => playClick(b === 0, b * step));
    renderMain();
  };
  if ($('btnSubmitRhythm')) $('btnSubmitRhythm').onclick = async () => {
    const r = await postAction({type: 'grade_rhythm_tap', beats: item.target.beats, tapped_ms: w.rhythmTaps, bpm: item.target.bpm});
    recordTheoryAnswer(Boolean(r && r.passed));
  };
  if ($('btnPlayMelody')) $('btnPlayMelody').onclick = () => {
    w.replays += 1;
    (item.target.play || []).forEach((m, i) => playTone(m, 0.45, i * 0.5));
    renderMain();
  };
  if ($('btnClearMelody')) $('btnClearMelody').onclick = () => { w.melodyBuffer = []; renderMain(); };
  bindVirtualPiano((m) => handleTheoryMidi(m, true), (m) => handleTheoryMidi(m, false));
}

async function handleTheoryMidi(midi, isOn) {
  if (isOn) activeMidiKeys.add(midi); else activeMidiKeys.delete(midi);
  const item = currentTheoryItem();
  if (!item || !isOn) { renderMain(); return; }

  if (item.kind === 'note_name_to_key' || item.kind === 'staff_to_key') {
    const target = item.target.midis[0];
    const ok = midi === target;
    flashKeys.set(midi, ok ? 'ok' : 'err');
    recordTheoryAnswer(ok, ok ? '✓ 正确' : `✗ 按成了 ${midiName(midi)}，正确是 ${midiName(target)}`);
  } else if (item.kind === 'chord_to_keys') {
    workspace.chordHeld.add(midi);
    const need = item.target.midis;
    if (need.every(x => workspace.chordHeld.has(x))) {
      need.forEach(x => flashKeys.set(x, 'ok'));
      recordTheoryAnswer(true, '✓ 和弦按奏正确');
    } else if (!need.includes(midi)) {
      flashKeys.set(midi, 'err');
      recordTheoryAnswer(false, `✗ 包含和弦外音 ${midiName(midi)}`);
    } else {
      renderMain();
    }
  } else if (item.kind === 'ear_rhythm_tap') {
    workspace.rhythmTaps.push(performance.now());
    if (workspace.rhythmTaps.length >= item.target.beats.length) {
      const r = await postAction({type: 'grade_rhythm_tap', beats: item.target.beats, tapped_ms: workspace.rhythmTaps, bpm: item.target.bpm});
      recordTheoryAnswer(Boolean(r && r.passed));
    } else {
      renderMain();
    }
  } else if (item.kind === 'ear_melody_playback') {
    workspace.melodyBuffer.push(midi);
    if (workspace.melodyBuffer.length >= item.target.play.length) {
      const r = await postAction({type: 'grade_melody_playback', expected: item.target.play, played: workspace.melodyBuffer});
      recordTheoryAnswer(Boolean(r && r.passed));
    } else {
      renderMain();
    }
  }
}

async function recordTheoryAnswer(correct, msg = '') {
  const w = workspace;
  const item = currentTheoryItem();
  if (!item || w._advancing) return;
  w._advancing = true;
  w.results.push({
    id: item.id, kind: item.kind, prompt: item.prompt, target: item.target,
    is_core_staff: Boolean(item.is_core_staff), correct: Boolean(correct),
    response_ms: performance.now() - w.itemStartedAt, replays: w.replays,
  });
  w.feedback = msg || (correct ? '✓ 正确' : '✗ 再留意听辨一次');
  renderMain();
  setTimeout(async () => {
    flashKeys.clear();
    w._advancing = false;
    w.feedback = '';
    w.replays = 0;
    w.chordHeld = new Set();
    w.rhythmTaps = [];
    w.melodyBuffer = [];
    w.idx += 1;
    const list = w.phase === 'quiz' ? w.quiz : w.drills;
    if (w.idx >= list.length) {
      if (w.phase === 'drills') {
        w.phase = 'quiz'; w.idx = 0; w.itemStartedAt = performance.now();
      } else {
        const res = await postAction({type: 'finish_theory_session', unit_id: w.unitId, results: w.results});
        w.phase = 'done';
        w.summary = res.result || null;
      }
    } else {
      w.itemStartedAt = performance.now();
    }
    renderMain();
  }, 850);
}

// ---------------- 轨道 2：演奏与视奏工作台 ----------------
function savedRecDelayMode() {
  try {
    return localStorage.getItem('oit_course_rec_delay') || 'auto';
  } catch (_) {
    return 'auto';
  }
}

function saveRecDelayMode(val) {
  try { localStorage.setItem('oit_course_rec_delay', val); } catch (_) {}
}

function savedAutoPageTurn() {
  try {
    const v = localStorage.getItem('oit_course_auto_turn');
    return v === null ? true : v === '1';
  } catch (_) {
    return true;
  }
}

function saveAutoPageTurn(on) {
  try { localStorage.setItem('oit_course_auto_turn', on ? '1' : '0'); } catch (_) {}
}

function createScoreFollower(notes, timeSig = '4/4', startMeasure = 1) {
  const sorted = (notes || []).slice().sort((a, b) => (a.beat || 0) - (b.beat || 0));
  const groups = [];
  sorted.forEach(n => {
    const b = Number(n.beat || 0);
    const last = groups[groups.length - 1];
    if (last && Math.abs(b - last.beat) <= 0.05) {
      if (!last.midis.includes(n.midi)) last.midis.push(n.midi);
    } else {
      groups.push({beat: b, midis: [n.midi]});
    }
  });
  const bpm = beatsPerMeasureFromSig(timeSig);
  let cursor = 0;
  let matchedInGroup = new Set();
  let pendingJump = null;
  let hasLocked = false;

  function advanceTo(idx) {
    cursor = Math.min(groups.length, idx);
    matchedInGroup = new Set();
    pendingJump = null;
    hasLocked = true;
  }

  return {
    reset() {
      cursor = 0;
      matchedInGroup = new Set();
      pendingJump = null;
      hasLocked = false;
    },
    hasLocked() { return hasLocked; },
    currentBeat() {
      if (!groups.length) return 0;
      if (cursor >= groups.length) return groups[groups.length - 1].beat;
      return groups[cursor].beat;
    },
    currentMeasure() {
      return startMeasure + Math.floor(this.currentBeat() / bpm);
    },
    progressPct() {
      if (!groups.length) return 0;
      return Math.min(100, Math.round((cursor / groups.length) * 100));
    },
    isDone() {
      return groups.length > 0 && cursor >= groups.length;
    },
    onNoteOn(midi) {
      if (!groups.length || cursor >= groups.length) {
        return {matched: false, done: this.isDone(), beat: this.currentBeat()};
      }
      const cur = groups[cursor];
      if (cur.midis.includes(midi)) {
        matchedInGroup.add(midi);
        hasLocked = true;
        const need = cur.midis.length <= 1 ? 1 : Math.ceil(cur.midis.length * 0.6);
        if (matchedInGroup.size >= need) {
          advanceTo(cursor + 1);
        }
        return {matched: true, done: this.isDone(), beat: this.currentBeat()};
      }
      // 容错 1 步跳音恢复
      if (cursor + 1 < groups.length && groups[cursor + 1].midis.includes(midi)) {
        advanceTo(cursor + 2);
        return {matched: true, done: this.isDone(), beat: this.currentBeat()};
      }
      // 两音确认的前瞻恢复，避免单次按错导致误翻页
      if (pendingJump !== null && pendingJump < groups.length && groups[pendingJump].midis.includes(midi)) {
        advanceTo(pendingJump + 1);
        return {matched: true, done: this.isDone(), beat: this.currentBeat()};
      }
      pendingJump = null;
      for (let look = cursor + 2; look <= Math.min(groups.length - 2, cursor + 4); look++) {
        if (groups[look].midis.includes(midi)) {
          pendingJump = look + 1;
          break;
        }
      }
      return {matched: false, done: this.isDone(), beat: this.currentBeat()};
    },
  };
}

function initPerfFollower() {
  const w = workspace;
  if (!w || w.mode !== 'performance') return;
  const ex = currentPerfEx();
  if (!ex) return;
  w.follower = createScoreFollower(ex.notes, ex.time_sig, w.startMeasure || 1);
  w.followBeat = 0;
}

function scrollStaffToBeat(beat, force = false) {
  const w = workspace;
  const box = $('staffBox');
  if (!w || !box) return;
  if (!w.autoPageTurn && !force) return;
  const maxScroll = box.scrollWidth - box.clientWidth;
  if (maxScroll <= 0) return;
  const px = STAFF_X_START + Number(beat || 0) * STAFF_NOTE_SPACING;
  const rel = px - box.scrollLeft;
  if (force || rel > box.clientWidth * 0.62 || rel < 24) {
    const target = Math.max(0, Math.min(maxScroll, px - box.clientWidth * 0.25));
    box.scrollTo({left: target, behavior: force ? 'auto' : 'smooth'});
  }
}

function updatePerfLiveUI() {
  const w = workspace;
  if (!w || w.mode !== 'performance') return;
  // 1. 虚拟键盘高亮
  const vp = $('virtualPiano');
  if (vp) {
    vp.querySelectorAll('[data-midi]').forEach(k => {
      const m = parseInt(k.getAttribute('data-midi'), 10);
      k.classList.toggle('active', activeMidiKeys.has(m));
    });
  }
  // 2. 光标位置（优先跟谱识别位置，未锁定时回退节拍器游标）
  const locked = w.follower && w.follower.hasLocked();
  const beat = locked ? w.followBeat : w.activeBeat;
  const line = $('playheadLine');
  if (line) {
    if (beat !== null && beat !== undefined) {
      const hx = STAFF_X_START + Number(beat) * STAFF_NOTE_SPACING;
      line.setAttribute('x1', hx);
      line.setAttribute('x2', hx);
      line.style.display = 'inline';
    } else {
      line.style.display = 'none';
    }
  }
  // 3. 已弹过音符的轻量进度标记
  const box = $('staffBox');
  if (box && locked) {
    box.querySelectorAll('ellipse.notehead[data-beat]').forEach(el => {
      const nb = parseFloat(el.getAttribute('data-beat') || '0');
      el.style.opacity = nb < Number(beat || 0) ? '0.45' : '1';
    });
  }
  // 4. 状态徽标与录音计数
  const pill = $('followStatusPill');
  if (pill && w.follower) {
    pill.textContent = locked
      ? `跟谱中 · 第 ${w.follower.currentMeasure()} 小节 (${w.follower.progressPct()}%)`
      : '等待琴键跟谱…';
  }
  const stopBtn = $('btnStopRec');
  if (stopBtn && w.recording) {
    stopBtn.textContent = `⏹ 停止并评分（已录 ${w.recordedEvents.filter(x => x.type === 'on').length} 音）`;
  }
  if (beat !== null && beat !== undefined) {
    scrollStaffToBeat(beat, false);
  }
}

function effectiveDelaySec(ex, mode) {
  if (mode === 'auto') {
    if (ex && ex.kind === 'sight_reading') return Math.max(0, Number(ex.prep_sec || 30));
    return 3;
  }
  const n = parseInt(mode, 10);
  return isNaN(n) ? 3 : Math.max(0, n);
}

async function startFunPiece(pieceId, startMeasure = 1, keepPrefs = false) {
  stopPerfTimers();
  const prevBpm = keepPrefs && workspace ? workspace.bpmRatio : 0.8;
  const prevMetro = keepPrefs && workspace ? workspace.metronomeOn : true;
  const prevTurn = keepPrefs && workspace ? workspace.autoPageTurn : savedAutoPageTurn();
  const prevDelay = keepPrefs && workspace ? workspace.recDelayMode : savedRecDelayMode();
  const res = await postAction({type: 'start_fun_piece', piece_id: pieceId, start_measure: startMeasure, num_measures: 8});
  if (!res.ok) return;
  const sess = res.session;
  workspace = {
    mode: 'performance', unitId: pieceId, sessMode: 'fun',
    pieceId,
    startMeasure: sess.start_measure || 1,
    totalMeasures: sess.total_measures || 8,
    exercises: sess.exercises || [],
    exIdx: 0,
    bpmRatio: prevBpm,
    metronomeOn: prevMetro,
    autoPageTurn: prevTurn,
    recDelayMode: prevDelay,
    recording: false,
    recordedEvents: [],
    prepLeft: 0,
    prepTimer: null,
    metroTimer: null,
    activeBeat: null,
    followBeat: 0,
    follower: null,
    lastResult: null,
    takeResults: {},
  };
  initPerfFollower();
  renderMain();
}

async function startPerf(unitId, mode) {
  const res = await postAction({type: 'start_performance', unit_id: unitId, mode});
  if (!res.ok) return;
  const sess = res.session;
  workspace = {
    mode: 'performance', unitId, sessMode: mode,
    exercises: sess.exercises || [],
    exIdx: 0,
    bpmRatio: 1.0,
    metronomeOn: true,
    autoPageTurn: savedAutoPageTurn(),
    recDelayMode: savedRecDelayMode(),
    recording: false,
    recordedEvents: [],
    prepLeft: 0,
    prepTimer: null,
    metroTimer: null,
    activeBeat: null,
    followBeat: 0,
    follower: null,
    lastResult: null,
    takeResults: {},
  };
  initPerfFollower();
  renderMain();
}

function currentPerfEx() {
  return (workspace && workspace.exercises && workspace.exercises[workspace.exIdx]) || null;
}

function stopPerfTimers() {
  if (!workspace) return;
  if (workspace.prepTimer) { clearInterval(workspace.prepTimer); workspace.prepTimer = null; }
  if (workspace.metroTimer) { clearInterval(workspace.metroTimer); workspace.metroTimer = null; }
}

function renderPerfWorkspace(area) {
  const w = workspace;
  const ex = currentPerfEx();
  if (!ex) return;
  const curBpm = Math.round((ex.target_bpm || 60) * w.bpmRatio);
  const res = w.lastResult;

  area.innerHTML = `
    <div class="row">
      <button class="btn" id="btnExitPerf">← 退出练琴</button>
      <div class="phase-bar">
        ${w.exercises.map((e, i) => `
          <button class="phase-step ${i===w.exIdx?'active':''} ${w.takeResults[e.id] && w.takeResults[e.id].grade!=='fail'?'done':''}" onclick="switchPerfEx(${i})">
            ${i+1}. ${e.title}
          </button>
        `).join('')}
      </div>
      <div class="spacer"></div>
      <button class="btn btn-primary" id="btnFinishPerf">完成本次演奏课</button>
    </div>

    <div class="card">
      <div class="card-hdr">
        <div class="card-title">${ex.title} (${ex.time_sig} · 目标 ${ex.target_bpm} BPM)</div>
        <div class="row">
          ${w.sessMode === 'fun' ? '<span class="pill pill-accent">娱乐模式（轻松打卡，不影响晋级）</span>' : ''}
          ${ex.kind === 'sight_reading' ? '<button class="btn" id="btnNewSR">🎲 换一首新视奏</button>' : ''}
          ${w.sessMode === 'fun' ? `
            <button class="btn" id="btnPrevSeg" ${(w.startMeasure || 1) <= 1 ? 'disabled' : ''}>⬅ 上一段</button>
            <button class="btn" id="btnNextSeg" ${(w.startMeasure || 1) + 8 > (w.totalMeasures || 8) ? 'disabled' : ''}>下一段 ➡</button>
          ` : ''}
          <label class="dim">速度 ${Math.round(w.bpmRatio*100)}% (${curBpm} BPM)</label>
          <input type="range" min="${w.sessMode==='fun'?50:60}" max="100" step="5" value="${Math.round(w.bpmRatio*100)}" id="bpmSlider"/>
          <button class="btn" id="btnToggleMetro">${w.metronomeOn?'节拍器: 开':'节拍器: 关'}</button>
          <button class="btn ${w.autoPageTurn?'btn-ok':''}" id="btnAutoTurn">${w.autoPageTurn?'📖 自动翻页: 开':'📖 自动翻页: 关'}</button>
          <button class="btn" id="btnResetFollow">↺ 回到开头</button>
          <button class="btn" id="btnDemoPlay">▶ 示范试听</button>
        </div>
      </div>
      <div class="row">
        <div class="dim">${ex.tips}</div>
        <div class="spacer"></div>
        <span class="pill" id="followStatusPill">${w.follower && w.follower.hasLocked() ? `跟谱中 · 第 ${w.follower.currentMeasure()} 小节 (${w.follower.progressPct()}%)` : '等待琴键跟谱…'}</span>
      </div>
      <div class="staff-box" id="staffBox">${renderStaffSVG(ex.notes, ex.clef, res ? res.note_results : null, (w.follower && w.follower.hasLocked()) ? w.followBeat : w.activeBeat, ex.time_sig, w.startMeasure || 1)}</div>
      <div class="row">
        <select class="select" id="recDelaySelect" ${(w.recording || w.prepLeft > 0) ? 'disabled' : ''}>
          <option value="auto" ${w.recDelayMode==='auto'?'selected':''}>延时: 自动(视奏${ex.prep_sec||30}s/其他3s)</option>
          <option value="0" ${w.recDelayMode==='0'?'selected':''}>无延时（立即开始）</option>
          <option value="3" ${w.recDelayMode==='3'?'selected':''}>延时 3 秒</option>
          <option value="5" ${w.recDelayMode==='5'?'selected':''}>延时 5 秒</option>
          <option value="10" ${w.recDelayMode==='10'?'selected':''}>延时 10 秒</option>
          <option value="15" ${w.recDelayMode==='15'?'selected':''}>延时 15 秒</option>
          <option value="30" ${w.recDelayMode==='30'?'selected':''}>延时 30 秒</option>
        </select>
        ${w.prepLeft > 0 ? `
          <span class="pill pill-accent">准备倒计时：${w.prepLeft}s（按空格或高音区立即开弹）</span>
          <button class="btn" id="btnCancelPrep">⏹ 取消倒计时</button>
        ` : ''}
        ${w.recording ? `<button class="btn btn-err" id="btnStopRec">⏹ 停止并评分（已录 ${w.recordedEvents.filter(x=>x.type==='on').length} 音）</button>`
                      : (w.prepLeft > 0 ? '' : `<button class="btn btn-primary" id="btnStartRec">⏺ 开始录制（${effectiveDelaySec(ex, w.recDelayMode) > 0 ? effectiveDelaySec(ex, w.recDelayMode) + 's 后开始' : '立即开始'}）</button>`)}
        ${w.recording ? '<span class="pill pill-accent">正在监听 MIDI 琴键 / 虚拟键盘…</span>' : ''}
      </div>
      ${renderVirtualPiano()}
    </div>

    ${res ? `
      <div class="card">
        <div class="card-hdr">
          <div class="card-title">本遍评分结果</div>
          ${gradeBadge(res.grade)}
        </div>
        <div class="row">
          <div style="font-size:26px;font-weight:700">${res.score} 分</div>
          <span class="pill">实际速度 ${res.achieved_bpm} BPM (${Math.round(res.speed_ratio*100)}%)</span>
          ${res.red_measures.length ? `<span class="badge badge-fail">标红小节：${res.red_measures.join(', ')}</span>` : ''}
        </div>
        <div class="dim">音准 ${res.breakdown.pitch}/40 · 节奏稳度 ${res.breakdown.rhythm}/45 · 时值与触键 ${res.breakdown.touch}/15</div>
        ${res.hard_gate_failed.length ? `<div style="color:var(--err)">触发硬门槛：${res.hard_gate_failed.join('；')}</div>` : ''}
        <div class="dim">亮点：${(res.highlights||[]).join('；') || '—'}</div>
        <div class="dim">改进点：${(res.weaknesses||[]).join('；') || '无'}</div>
      </div>
    ` : ''}
  `;

  $('btnExitPerf').onclick = () => { stopPerfTimers(); workspace = null; fetchState(); };
  if ($('btnNewSR')) $('btnNewSR').onclick = async () => {
    stopPerfTimers();
    w.recording = false; w.prepLeft = 0; w.lastResult = null;
    const r = await postAction({type: 'new_sight_reading', unit_id: w.unitId});
    if (r && r.ok && r.exercise) {
      w.exercises[w.exIdx] = r.exercise;
      initPerfFollower();
      renderMain();
    }
  };
  if ($('btnPrevSeg')) $('btnPrevSeg').onclick = () => startFunPiece(w.pieceId, Math.max(1, (w.startMeasure || 1) - 8), true);
  if ($('btnNextSeg')) $('btnNextSeg').onclick = () => startFunPiece(w.pieceId, (w.startMeasure || 1) + 8, true);
  $('bpmSlider').oninput = (e) => { w.bpmRatio = parseInt(e.target.value, 10) / 100; renderMain(); };
  $('btnToggleMetro').onclick = () => { w.metronomeOn = !w.metronomeOn; renderMain(); };
  $('btnAutoTurn').onclick = () => { w.autoPageTurn = !w.autoPageTurn; saveAutoPageTurn(w.autoPageTurn); renderMain(); };
  $('btnResetFollow').onclick = () => {
    if (w.follower) w.follower.reset();
    w.followBeat = 0;
    w.activeBeat = null;
    renderMain();
    scrollStaffToBeat(0, true);
  };
  $('btnDemoPlay').onclick = () => {
    const beatSec = 60 / curBpm;
    ex.notes.forEach(n => playTone(n.midi, n.dur * beatSec * 0.9, n.beat * beatSec));
  };
  if ($('recDelaySelect')) $('recDelaySelect').onchange = (e) => {
    w.recDelayMode = e.target.value;
    saveRecDelayMode(w.recDelayMode);
    renderMain();
  };
  if ($('btnCancelPrep')) $('btnCancelPrep').onclick = () => {
    stopPerfTimers();
    w.prepLeft = 0;
    renderMain();
  };
  if ($('btnStartRec')) $('btnStartRec').onclick = beginPerfRecording;
  if ($('btnStopRec')) $('btnStopRec').onclick = stopAndGradePerf;
  $('btnFinishPerf').onclick = async () => {
    stopPerfTimers();
    await postAction({
      type: 'finish_performance_session',
      unit_id: w.unitId,
      mode: w.sessMode,
      take_results: Object.values(w.takeResults),
    });
    workspace = null;
    await fetchState();
  };
  bindVirtualPiano((m) => handlePerfMidi(m, true), (m) => handlePerfMidi(m, false));
}

function switchPerfEx(i) {
  stopPerfTimers();
  workspace.exIdx = i;
  workspace.recording = false;
  workspace.lastResult = workspace.takeResults[workspace.exercises[i].id] || null;
  initPerfFollower();
  renderMain();
}

function beginPerfRecording() {
  const w = workspace;
  const ex = currentPerfEx();
  stopPerfTimers();
  w.lastResult = null;
  w.recordedEvents = [];
  const delaySec = effectiveDelaySec(ex, w.recDelayMode);
  if (delaySec > 0) {
    w.prepLeft = delaySec;
    if (w.metronomeOn && w.prepLeft <= 3) playClick(false);
    w.prepTimer = setInterval(() => {
      w.prepLeft -= 1;
      if (w.prepLeft <= 0) {
        startActualRec();
      } else {
        if (w.metronomeOn && w.prepLeft <= 3) playClick(false);
        renderMain();
      }
    }, 1000);
    renderMain();
  } else {
    startActualRec();
  }
}

function startActualRec() {
  const w = workspace;
  const ex = currentPerfEx();
  stopPerfTimers();
  w.prepLeft = 0;
  w.recording = true;
  w.activeBeat = 0;
  if (w.follower) w.follower.reset();
  w.followBeat = 0;
  const curBpm = Math.round((ex.target_bpm || 60) * w.bpmRatio);
  const beatMs = 60000 / curBpm;
  if (w.metronomeOn) playClick(true);
  w.metroTimer = setInterval(() => {
    w.activeBeat = (w.activeBeat || 0) + 1;
    if (w.metronomeOn) playClick(w.activeBeat % 4 === 0);
    updatePerfLiveUI();
  }, beatMs);
  renderMain();
}

async function stopAndGradePerf() {
  const w = workspace;
  const ex = currentPerfEx();
  stopPerfTimers();
  w.recording = false;
  w.activeBeat = null;
  const res = await postAction({
    type: 'grade_performance_take',
    exercise: ex,
    events: w.recordedEvents,
  });
  if (res && res.ok) {
    w.lastResult = res.result;
    w.takeResults[ex.id] = res.result;
  }
  renderMain();
}

function handlePerfMidi(midi, isOn) {
  if (isOn) activeMidiKeys.add(midi); else activeMidiKeys.delete(midi);
  const w = workspace;
  if (w && w.prepLeft > 0 && isOn && midi >= 79) {
    startActualRec();
    return;
  }
  if (w && w.recording) {
    w.recordedEvents.push({type: isOn ? 'on' : 'off', midi, ts_ms: performance.now()});
  }
  if (w && isOn && w.follower) {
    const res = w.follower.onNoteOn(midi);
    w.followBeat = res.beat;
    updatePerfLiveUI();
    if (w.sessMode === 'fun' && w.autoPageTurn && !w.recording && res.done && ((w.startMeasure || 1) + 8 <= (w.totalMeasures || 8))) {
      setTimeout(() => {
        if (workspace === w && !w.recording) {
          startFunPiece(w.pieceId, (w.startMeasure || 1) + 8, true);
        }
      }, 350);
    }
    return;
  }
  updatePerfLiveUI();
}

document.querySelectorAll('#navTabs .tab').forEach(btn => {
  btn.onclick = () => {
    workspace = null;
    stopPerfTimers();
    currentTab = btn.getAttribute('data-tab');
    document.querySelectorAll('#navTabs .tab').forEach(b => b.classList.toggle('active', b === btn));
    renderMain();
  };
});
$('btnMidiReconnect').onclick = async () => {
  await postAction({type: 'reconnect_midi', device_key: $('midiSelect').value});
  await fetchState();
};
$('midiSelect').onchange = async () => {
  await postAction({type: 'reconnect_midi', device_key: $('midiSelect').value});
  await fetchState();
};
document.addEventListener('keydown', (e) => {
  if (e.code === 'Space' && workspace && workspace.mode === 'performance' && workspace.prepLeft > 0) {
    e.preventDefault();
    startActualRec();
  }
});

let es = null;
function connectSSE() {
  if (es) { try { es.close(); } catch (_) {} }
  es = new EventSource('/api/events?token=' + encodeURIComponent(TOKEN));
  es.addEventListener('update', () => fetchState());
  es.addEventListener('midi', (ev) => {
    try {
      const d = JSON.parse(ev.data || '{}');
      const kind = d.status & 0xF0;
      const isOn = (kind === 0x90 && d.value > 0);
      const isOff = (kind === 0x80 || (kind === 0x90 && d.value === 0));
      if (!isOn && !isOff) return;
      if (isOn) playTone(d.key, 0.35);
      if (workspace && workspace.mode === 'theory') handleTheoryMidi(d.key, isOn);
      else if (workspace && workspace.mode === 'performance') handlePerfMidi(d.key, isOn);
    } catch (_) {}
  });
  es.onerror = () => { try { es.close(); } catch (_) {} setTimeout(connectSSE, 1500); };
}

fetchState();
connectSSE();
</script>
</body>
</html>
"""
