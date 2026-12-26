# -*- coding: utf-8 -*-
"""📝 整点记录本地 WebView2 前端（与沟通页同款纯本地单页风格，支持离线运行）。"""

from themes.serene_web import CSS as SERENE_CSS

_HOUR_LOG_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>OIT 整点记录</title>
<style>
  @font-face { font-family: "OITUnifont"; src: url("/fonts/unifont.ttf?token=__TOKEN_RAW__") format("truetype"); font-display: swap; }
  html[data-pixel="1"], html[data-pixel="1"] body, html[data-pixel="1"] button, html[data-pixel="1"] input, html[data-pixel="1"] select, html[data-pixel="1"] textarea {
    font-family: "OITUnifont", "Unifont", monospace !important;
    -webkit-font-smoothing: none;
  }
  :root {
    /* 默认采用暖纸深森绿中性色板；运行时由 applyColors(s.colors) 动态覆写适配所有主题 */
    --bg: #f5f4ed;
    --bg-card: #fffef9;
    --border: #d8ded0;
    --text: #1f302b;
    --text-dim: #526459;
    --accent: #365344;
    --accent-hover: #243d33;
    --success: #2e6b43;
    --surface-soft: color-mix(in srgb, var(--text) 3.5%, var(--bg-card));
    --line-soft: color-mix(in srgb, var(--border) 72%, var(--text) 14%);
    --card-border: color-mix(in srgb, var(--border) 82%, var(--text) 10%);
    --accent-soft: color-mix(in srgb, var(--accent) 10%, transparent);
    --accent-line: color-mix(in srgb, var(--accent) 34%, transparent);
    --accent-ring: color-mix(in srgb, var(--accent) 20%, transparent);
    --success-soft: color-mix(in srgb, var(--success) 12%, transparent);
    --success-line: color-mix(in srgb, var(--success) 34%, transparent);
    --shadow-card: 0 6px 24px color-mix(in srgb, var(--text) 5%, transparent), 0 1px 2px color-mix(in srgb, var(--text) 3%, transparent);
    color-scheme: light;
  }
  :root[data-theme="dark"] {
    color-scheme: dark;
    --surface-soft: color-mix(in srgb, var(--text) 5.5%, var(--bg-card));
    --line-soft: color-mix(in srgb, var(--border) 75%, var(--text) 18%);
    --card-border: color-mix(in srgb, var(--border) 72%, var(--text) 16%);
    --accent-soft: color-mix(in srgb, var(--accent) 13%, transparent);
    --accent-line: color-mix(in srgb, var(--accent) 38%, transparent);
    --accent-ring: color-mix(in srgb, var(--accent) 24%, transparent);
    --success-soft: color-mix(in srgb, var(--success) 16%, transparent);
    --success-line: color-mix(in srgb, var(--success) 38%, transparent);
    --shadow-card: none;
  }
  * { box-sizing: border-box; }
  html, body {
    margin: 0; padding: 0; width: 100%; height: 100%;
    overflow: hidden;
    background: var(--bg);
    color: var(--text);
    font-family: "Inter", "Microsoft YaHei UI", "Segoe UI", system-ui, -apple-system, sans-serif;
    font-size: 13.5px;
    user-select: none;
    -webkit-font-smoothing: antialiased;
  }
  .app {
    display: flex; flex-direction: column;
    width: 100%; height: 100%;
    padding: clamp(18px, 3vh, 26px) clamp(20px, 4vw, 38px) clamp(14px, 2.4vh, 22px);
    gap: 12px;
    max-width: 1080px;
    margin: 0 auto;
  }
  .hdr {
    display: flex; align-items: center; justify-content: space-between; gap: 12px;
    padding-bottom: 12px;
    border-bottom: 1px solid var(--line-soft);
    flex-shrink: 0;
  }
  .hdr-left {
    display: flex; align-items: baseline; gap: 12px; flex-wrap: wrap; min-width: 0;
  }
  .hdr-title {
    font-size: 18px; font-weight: 700; letter-spacing: -0.01em;
    color: var(--text);
  }
  .hdr-right {
    display: flex; align-items: center; gap: 10px; flex-shrink: 0;
  }
  .state-text {
    display: inline-flex; align-items: center;
    padding: 4px 11px;
    border-radius: 999px;
    font-size: 12px; font-weight: 600;
    background: var(--surface-soft);
    border: 1px solid var(--line-soft);
    white-space: nowrap;
  }
  .state-text.on {
    background: var(--success-soft);
    border-color: var(--success-line);
  }
  .btn {
    appearance: none;
    border: 1px solid var(--card-border);
    background: var(--bg-card);
    color: var(--text);
    padding: 5px 13px;
    border-radius: 9px;
    font-size: 12.5px; font-weight: 500;
    cursor: pointer; font-family: inherit;
    transition: background .14s, border-color .14s, transform .08s;
  }
  .btn:hover { border-color: var(--accent-line); background: var(--surface-soft); }
  .btn:active { transform: translateY(1px); }
  .date-line {
    color: var(--accent); font-weight: 600; font-size: 13px;
    letter-spacing: 0.01em;
    padding: 0;
  }
  .list-card {
    flex: 1; min-height: 0;
    border: 1px solid var(--card-border);
    border-radius: 16px;
    background: var(--bg-card);
    overflow-y: auto;
    padding: 12px 14px;
    display: flex; flex-direction: column; gap: 5px;
    box-shadow: var(--shadow-card);
    scrollbar-gutter: stable;
  }
  .row .summary { display:none; }
  .row.compact .cells { display:none; }
  .row.compact .summary { display:block; flex:1; min-width:0; overflow:hidden; text-overflow:ellipsis;
    white-space:nowrap; text-align:left; cursor:pointer; padding:5px 8px; color:var(--text);
    border:none; background:transparent; font:inherit; }
  .row {
    display: flex; align-items: center; gap: 14px;
    padding: 5px 10px;
    border-radius: 11px;
    border: 1px solid transparent;
    transition: background .14s, border-color .14s, opacity .14s;
  }
  .row:hover {
    background: var(--surface-soft);
  }
  .row.is-now {
    background: var(--accent-soft);
    border-color: var(--accent-line);
    padding: 7px 10px;
  }
  .row.is-now:hover {
    background: var(--accent-soft);
  }
  .row.is-muted {
    opacity: 0.68;
  }
  .row.is-auto {
    background: var(--surface-soft);
    border-color: transparent;
    padding: 6px 10px;
  }
  .row.is-auto .row-label {
    color: var(--text-dim);
    font-weight: 500;
  }
  .auto-pill {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    font-size: 13px;
    color: var(--text-dim);
    font-weight: 500;
  }
  .auto-span {
    font-size: 11.5px;
    padding: 1px 8px;
    border-radius: 999px;
    border: 1px solid var(--line-soft);
    color: var(--text-dim);
    opacity: 0.85;
  }
  .row.is-muted:hover,
  .row.is-muted:focus-within {
    opacity: 1;
  }
  .row-label {
    width: 148px; flex-shrink: 0;
    font-weight: 550; font-size: 13px;
    color: var(--text-dim);
    white-space: nowrap;
    font-variant-numeric: tabular-nums;
    letter-spacing: 0.01em;
  }
  .err-banner {
    display: none;
    padding: 8px 13px;
    border-radius: 10px;
    border: 1px solid #ef4444;
    background: color-mix(in srgb, #ef4444 12%, transparent);
    color: #ef4444;
    font-size: 12.5px;
    cursor: pointer;
    flex-shrink: 0;
  }
  .err-banner.show { display: block; }
  :root[data-theme="dark"] .err-banner { color: #fca5a5; }
  .row-label.accent {
    color: var(--accent);
    font-weight: 700;
  }
  .row-label.active {
    color: var(--text);
    font-weight: 600;
  }
  .cells {
    flex: 1; min-width: 0;
    display: flex; gap: 8px;
  }
  .cell-input {
    flex: 1; min-width: 0;
    background: var(--bg);
    color: var(--text);
    border: 1px solid var(--line-soft);
    border-radius: 9px;
    padding: 7px 12px;
    font-size: 13.5px; line-height: 1.4;
    font-family: inherit;
    outline: none; user-select: text;
    transition: border-color .14s, background .14s, box-shadow .14s;
  }
  .cell-input:hover:not(:disabled) {
    border-color: var(--accent-line);
  }
  .cell-input:focus {
    background: var(--bg-card);
    border-color: var(--accent);
    box-shadow: 0 0 0 3px var(--accent-ring);
  }
  .cell-input.wait {
    border-color: var(--accent);
    background: var(--bg-card);
    box-shadow: 0 0 0 2px var(--accent-ring);
  }
  .cell-input:disabled {
    background: var(--surface-soft);
    border-color: transparent;
    color: var(--text-dim);
    cursor: default;
  }
  .row.is-now .cell-input:disabled {
    background: color-mix(in srgb, var(--bg-card) 72%, transparent);
    border-color: var(--accent-line);
    color: var(--text);
    opacity: 0.85;
  }
  @media (max-width: 640px) {
    .app { padding: 14px 14px 12px; gap: 10px; }
    .row { gap: 8px; padding: 4px 6px; }
    .row.is-now { padding: 6px; }
    .row-label { width: 112px; font-size: 12.5px; }
    .list-card { padding: 8px; border-radius: 12px; }
  }
""" + SERENE_CSS + r"""
/* ── P2 · 私人手账风格：极细纵向时间轴 + 当前时段柔底 + 自动/手动权重分层 ── */
html[data-theme-name^="serene"] .list-card {
  position: relative;
  padding: var(--sp-4) var(--sp-5);
  gap: 2px;
  border-radius: var(--r-md);
}
html[data-theme-name^="serene"] .row {
  position: relative;
  border-radius: var(--r-sm);
  padding: 6px var(--sp-3) 6px 26px;
  border-color: transparent;
}
html[data-theme-name^="serene"] .row::before {
  content: "";
  position: absolute;
  left: 9px;
  top: 0;
  bottom: 0;
  width: 1px;
  background: var(--hairline);
}
html[data-theme-name^="serene"] .row:first-child::before { top: 50%; }
html[data-theme-name^="serene"] .row:last-child::before { bottom: 50%; }
html[data-theme-name^="serene"] .row::after {
  content: "";
  position: absolute;
  left: 6px;
  top: 50%;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  transform: translateY(-50%);
  background: var(--bg-card);
  border: 1.5px solid color-mix(in srgb, var(--accent) 48%, var(--border));
  transition: transform var(--dur-fast) var(--ease-calm), background var(--dur-fast) var(--ease-calm);
}
html[data-theme-name^="serene"] .row.is-now {
  background: var(--wash);
  box-shadow: inset 3px 0 var(--accent);
  border-color: transparent;
  padding: var(--sp-2) var(--sp-3) var(--sp-2) 26px;
}
html[data-theme-name^="serene"] .row.is-now::after {
  background: var(--accent);
  border-color: var(--accent);
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--accent) 18%, transparent);
}
html[data-theme-name^="serene"] .row.is-auto:not(.is-now) {
  background: transparent;
  opacity: .74;
}
html[data-theme-name^="serene"] .row.is-auto:not(.is-now)::after {
  width: 5px;
  height: 5px;
  left: 7px;
  border-color: var(--border);
  background: var(--bg);
}
html[data-theme-name^="serene"] .row.is-auto:not(.is-now) .row-label {
  color: var(--text-dim);
  font-weight: 450;
}
html[data-theme-name^="serene"] .row-label {
  font-weight: 600;
  width: 136px;
  font-variant-numeric: tabular-nums;
}
html[data-theme-name^="serene"] .cell-input {
  border-radius: var(--r-sm);
  border-color: var(--hairline);
}
html[data-theme-name^="serene"] .auto-span {
  border-radius: var(--r-pill);
  border-color: var(--hairline);
}
html[data-theme-name^="serene"] .hdr-title { display: inline-flex; align-items: center; gap: 8px; }
html[data-theme-name^="serene"] #btnSettings { display: inline-flex; align-items: center; gap: 6px; border-radius: var(--r-sm); }
html[data-theme-name^="serene"] .err-banner { border-radius: var(--r-sm); }
</style>
</head>
<body>
<div class="app">
  <div class="hdr">
    <div class="hdr-left">
      <div id="title" class="hdr-title">📝 整点记录</div>
      <div id="dateLine" class="date-line"></div>
    </div>
    <div class="hdr-right">
      <div id="stateText" class="state-text"></div>
      <button id="btnSettings" class="btn">⚙ 设置</button>
    </div>
  </div>
  <div id="errBanner" class="err-banner"></div>
  <div id="listCard" class="list-card"></div>
</div>
<script>
const TOKEN = __TOKEN__;
const $ = id => document.getElementById(id);
let pendingScrollSeq = -1;
let errTimer = null;

function isDarkHex(hex) {
  if (typeof hex !== 'string') return false;
  let h = hex.trim().replace('#', '');
  if (h.length === 3) h = h.split('').map(ch => ch + ch).join('');
  if (h.length !== 6) return false;
  const r = parseInt(h.slice(0, 2), 16);
  const g = parseInt(h.slice(2, 4), 16);
  const b = parseInt(h.slice(4, 6), 16);
  if (Number.isNaN(r) || Number.isNaN(g) || Number.isNaN(b)) return false;
  return (0.299 * r + 0.587 * g + 0.114 * b) < 128;
}

function showError(msg) {
  const el = $('errBanner');
  if (!el) return;
  el.textContent = msg || '提交失败，请重试';
  el.classList.add('show');
  if (errTimer) clearTimeout(errTimer);
  errTimer = setTimeout(() => {
    el.classList.remove('show');
    errTimer = null;
  }, 4500);
}

function clearError() {
  const el = $('errBanner');
  if (!el) return;
  el.classList.remove('show');
  if (errTimer) {
    clearTimeout(errTimer);
    errTimer = null;
  }
}

$('errBanner').onclick = clearError;

function applyColors(c) {
  if (!c) return;
  const r = document.documentElement.style;
  r.setProperty('--bg', c.bg);
  r.setProperty('--bg-card', c.bg_card);
  r.setProperty('--border', c.border);
  r.setProperty('--text', c.text);
  r.setProperty('--text-dim', c.text_dim);
  r.setProperty('--accent', c.accent);
  r.setProperty('--accent-hover', c.accent_hover || c.accent);
  r.setProperty('--success', c.success || '#2e6b43');
  document.documentElement.dataset.themeName = c.name || "";
  document.documentElement.setAttribute('data-theme', (typeof c.dark === 'boolean' ? c.dark : isDarkHex(c.bg)) ? 'dark' : 'light');
  document.documentElement.setAttribute('data-pixel', c.pixel ? '1' : '0');
}

async function postAction(payload) {
  try {
    const res = await fetch('/api/action?token=' + encodeURIComponent(TOKEN), {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(payload)
    });
    if (!res.ok) {
      showError('提交失败（状态码 ' + res.status + '），请重试');
      return null;
    }
    const j = await res.json();
    if (j && j.state) render(j.state);
    if (j && j.ok === false && !j.cancelled) {
      showError('提交失败：' + (j.error || '请重试'));
    } else if (j && j.ok) {
      clearError();
    }
    return j;
  } catch (_) {
    showError('提交失败：无法连接到本地服务，请重试');
    return null;
  }
}

const LOG_ICO = '<svg class="oit-ico" viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 4H18Q20 4 20 6V19Q20 21 18 21H6Q4 21 4 19V6Q4 4 6 4 M8 2V6 M16 2V6 M8 11H16 M8 15H13"/></svg>';
const SET_ICO = '<svg class="oit-ico" viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 7H6 M10 7H21 M3 17H14 M18 17H21 M10 7A2 2 0 1 1 6 7A2 2 0 1 1 10 7 M18 17A2 2 0 1 1 14 17A2 2 0 1 1 18 17"/></svg>';
function render(s) {
  if (!s) return;
  applyColors(s.colors);
  const serene = (s.colors?.name || '').startsWith('serene');
  const rawTitle = s.title || '整点记录';
  const rawSet = s.settings_label || '设置';
  if (serene) {
    $('title').innerHTML = LOG_ICO + '<span>' + rawTitle.replace(/^[^\u4e00-\u9fa5A-Za-z0-9]+/, '').trim() + '</span>';
    $('btnSettings').innerHTML = SET_ICO + '<span>' + rawSet.replace(/^[^\u4e00-\u9fa5A-Za-z0-9]+/, '').trim() + '</span>';
  } else {
    $('title').textContent = rawTitle;
    $('btnSettings').textContent = rawSet;
  }
  const st = $('stateText');
  st.textContent = s.state_text || '';
  st.style.color = s.enabled ? 'var(--success)' : 'var(--text-dim)';
  st.classList.toggle('on', !!s.enabled);
  $('dateLine').textContent = s.date_text || '';

  const activeEl = document.activeElement;
  const activeKey = (activeEl && activeEl.dataset && activeEl.dataset.cellKey) ? activeEl.dataset.cellKey : '';
  const list = $('listCard');
  const rows = s.rows || [];
  const nextKeys = new Set(rows.map(r => (r.merged ? 'm:' : 's:') + String(r.h) + ':' + (r.span || 1)));
  list.querySelectorAll('.row').forEach(r => {
    if (!nextKeys.has(r.dataset.key)) r.remove();
  });
  const existing = new Map();
  list.querySelectorAll('.row').forEach(r => existing.set(r.dataset.key, r));
  let prevEl = null;

  rows.forEach(rowData => {
    const h = String(rowData.h);
    const key = (rowData.merged ? 'm:' : 's:') + h + ':' + (rowData.span || 1);
    let rowEl = existing.get(key);
    if (!rowEl) {
      rowEl = document.createElement('div');
      rowEl.className = 'row';
      rowEl.dataset.row = h;
      rowEl.dataset.key = key;
      const lbl = document.createElement('div');
      lbl.className = 'row-label';
      const cells = document.createElement('div');
      cells.className = 'cells';
      rowEl.appendChild(lbl);
      const summary = document.createElement('button');
      summary.className = 'summary';
      summary.onclick = () => {
        rowEl.classList.remove('compact');
        rowEl.dataset.expanded = '1';
        cells.querySelector('input:not(:disabled)')?.focus();
      };
      rowEl.appendChild(summary);
      rowEl.appendChild(cells);
      list.appendChild(rowEl);
    }
    rowEl.dataset.hours = (rowData.hours || [rowData.h]).join(',');
    if (prevEl) {
      if (prevEl.nextSibling !== rowEl) list.insertBefore(rowEl, prevEl.nextSibling);
    } else if (list.firstChild !== rowEl) {
      list.insertBefore(rowEl, list.firstChild);
    }
    prevEl = rowEl;

    const lbl = rowEl.firstChild;
    lbl.textContent = rowData.label || '';
    lbl.className = 'row-label' + (rowData.label_tone ? ' ' + rowData.label_tone : '');
    const isNow = rowData.label_tone === 'accent';
    const isAuto = !!rowData.merged || !!rowData.auto_single;
    rowEl.classList.toggle('is-now', isNow);
    rowEl.classList.toggle('is-auto', isAuto && !isNow);
    rowEl.classList.toggle('is-muted', !isNow && rowData.label_tone !== 'active');

    const cellsEl = rowEl.lastChild;
    const items = rowData.cells || [];
    const complete = !isNow && !isAuto && items.length && items.every(c => !c.wait && (c.text || '').trim());
    if (rowEl.dataset.day !== s.date_text || !complete) delete rowEl.dataset.expanded;
    rowEl.dataset.day = s.date_text;
    const summary = rowEl.querySelector('.summary');
    summary.textContent = complete ? items.map(c => c.text).join('  ·  ') : '';
    summary.title = summary.textContent;
    rowEl.classList.toggle('compact', !!complete && !rowEl.dataset.expanded && !rowEl.contains(activeEl));
    if (isAuto && !isNow) {
      cellsEl.replaceChildren();
      const pill = document.createElement('div');
      pill.className = 'auto-pill';
      const txt = document.createElement('span');
      txt.textContent = rowData.auto_text || '';
      pill.appendChild(txt);
      if (rowData.merged && rowData.span >= 2) {
        const spanEl = document.createElement('span');
        spanEl.className = 'auto-span';
        spanEl.textContent = rowData.span + ' 小时';
        pill.appendChild(spanEl);
      }
      cellsEl.appendChild(pill);
      return;
    }
    if (cellsEl.querySelector('.auto-pill')) cellsEl.replaceChildren();
    const cells = rowData.cells || [];
    while (cellsEl.children.length > cells.length) {
      cellsEl.removeChild(cellsEl.lastChild);
    }
    cells.forEach((cell, idx) => {
      let inp = cellsEl.children[idx];
      const cellKey = `${rowData.h}:${cell.i}`;
      if (!inp) {
        inp = document.createElement('input');
        inp.type = 'text';
        inp.className = 'cell-input';
        inp.dataset.h = String(rowData.h);
        inp.dataset.i = String(cell.i);
        inp.dataset.cellKey = cellKey;
        inp.addEventListener('keydown', async (e) => {
          if (e.key === 'Enter') {
            e.preventDefault();
            const curH = Number(inp.dataset.h);
            const curI = Number(inp.dataset.i);
            inp.dataset.skipBlur = '1';
            const res = await postAction({type: 'commit', h: curH, i: curI, text: inp.value, enter: true});
            if (res && res.ok !== false) {
              inp.blur();
            } else {
              delete inp.dataset.skipBlur;
            }
          }
        });
        inp.addEventListener('blur', () => {
          if (inp.dataset.skipBlur === '1') {
            delete inp.dataset.skipBlur;
            return;
          }
          if (inp.disabled) return;
          const curH = Number(inp.dataset.h);
          const curI = Number(inp.dataset.i);
          postAction({type: 'commit', h: curH, i: curI, text: inp.value, enter: false});
        });
        cellsEl.appendChild(inp);
      }
      inp.dataset.h = String(rowData.h);
      inp.dataset.i = String(cell.i);
      inp.dataset.cellKey = cellKey;
      inp.disabled = !!cell.disabled;
      inp.classList.toggle('wait', !!cell.wait);
      if (activeKey !== cellKey && inp.value !== (cell.text || '')) {
        inp.value = cell.text || '';
      }
    });
  });

  if (typeof s.scroll_seq === 'number' && s.scroll_seq !== pendingScrollSeq) {
    pendingScrollSeq = s.scroll_seq;
    const sr = String(s.scroll_row);
    const targetRow = [...list.querySelectorAll('.row')].find(r => (r.dataset.hours || r.dataset.row).split(',').includes(sr));
    if (targetRow) {
      targetRow.scrollIntoView({block: 'center', behavior: 'auto'});
    }
    if (s.focus_cell) {
      const targetInp = list.querySelector(`input[data-cell-key="${s.focus_cell}"]`);
      if (targetInp && !targetInp.disabled) {
        targetInp.closest('.row').classList.remove('compact');
        setTimeout(() => targetInp.focus(), 30);
      }
    }
  }
}

async function fetchState() {
  try {
    const res = await fetch('/api/state?token=' + encodeURIComponent(TOKEN));
    const j = await res.json();
    if (j && j.ok) render(j.state);
  } catch (_) {}
}

$('btnSettings').onclick = () => postAction({type: 'open_settings'});

let es = null;
function connectSSE() {
  if (es) { try { es.close(); } catch (_) {} }
  es = new EventSource('/api/events?token=' + encodeURIComponent(TOKEN));
  window.oitMotion?.bind(es);
  es.addEventListener('update', () => fetchState());
  es.onerror = () => {
    try { es.close(); } catch (_) {}
    setTimeout(connectSSE, 1500);
  };
}

fetchState();
connectSSE();
</script>
</body>
</html>
"""
