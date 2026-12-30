# -*- coding: utf-8 -*-
"""OIT 统一单 WebView2 SPA 外壳（搭配 win32_shell.py 使用，零 Tkinter）。

将 OIT 的侧边栏导航与所有已 Web 化的子页面（课程、沟通、房间、计时、日志、设置、合约、日历、统计等）
整合进同一个原生 Win32 窗口内的单个 WebView2 实例：
- 左侧固定为原生风格导航栏，右侧为全尺寸 iframe/路由视图；
- 通过统一 `LocalWebServer` 暴露 `/api/state`（导航项、主题、当前路由）与 `/api/action`（切页、重排）；
- 支持 `register_page(key, label, url_or_provider)` 动态挂载现有各页面的本地 Web 服务 URL，
  实现「单 WebView2 实例 + 0ms 切页 + 零 Tk 事件循环」的完整 SPA 架构。
"""

from __future__ import annotations

import json
import threading
import urllib.parse
from typing import Any, Callable

from pages.webview2_host import LocalWebServer

from themes import THEMES
from themes.serene_web import CSS as SERENE_CSS, SVG_ICONS

_SHELL_HTML = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>OIT</title>
<style>
  @font-face { font-family: "OITUnifont"; src: url("/fonts/unifont.ttf?token=__TOKEN_RAW__") format("truetype"); font-display: swap; }
  html[data-pixel="1"], html[data-pixel="1"] body, html[data-pixel="1"] button {
    font-family: "OITUnifont", "Unifont", monospace !important;
    -webkit-font-smoothing: none;
  }
  :root {
    /* 与课程页统一的暖纸深森绿外壳变量（支持暗色主题与都市之意主题自动切换） */
    --bg: #f5f4ed;
    --bg-card: #fffef9;
    --bg-sub: #f7f7f1;
    --bg-hover: #e3eadc;
    --bg-active: #e3eadc;
    --border: #d8ded0;
    --border-strong: #829384;
    --text: #1f302b;
    --text-dim: #526459;
    --text-strong: #1f302b;
    --accent: #365344;
    --accent-fill: #243d33;
    --on-accent: #fffdf3;
    --nav-active-fg: #243d33;
    --brand-sub: #6b7d70;
  }
  @media (prefers-color-scheme: dark) {
    :root:not([data-theme="light"]) {
      --bg: #161817;
      --bg-card: #1d201e;
      --bg-sub: #222624;
      --bg-hover: rgba(255, 255, 255, 0.08);
      --bg-active: rgba(104, 182, 132, 0.16);
      --border: #2e3430;
      --border-strong: #556159;
      --text: #e6ebe7;
      --text-dim: #9ba89f;
      --text-strong: #ffffff;
      --accent: #68b684;
      --accent-fill: #243d33;
      --on-accent: #f3f7f4;
      --nav-active-fg: #d7efe0;
      --brand-sub: #7f8f84;
    }
  }
  html[data-theme="dark"] {
    color-scheme: dark;
    --bg: #161817;
    --bg-card: #1d201e;
    --bg-sub: #222624;
    --bg-hover: rgba(255, 255, 255, 0.08);
    --bg-active: rgba(104, 182, 132, 0.16);
    --border: #2e3430;
    --border-strong: #556159;
    --text: #e6ebe7;
    --text-dim: #9ba89f;
    --text-strong: #ffffff;
    --accent: #68b684;
    --accent-fill: #243d33;
    --on-accent: #f3f7f4;
    --nav-active-fg: #d7efe0;
    --brand-sub: #7f8f84;
  }
  html[data-theme="dark"][data-theme-name="urban_will"] {
    --bg: #020809;
    --bg-card: #061113;
    --bg-sub: #0a191c;
    --bg-hover: #0e282c;
    --bg-active: #0d2c31;
    --border: #193b40;
    --border-strong: #2d6870;
    --text: #e8f7f6;
    --text-dim: #86aba7;
    --text-strong: #ffffff;
    --accent: #a5f3ff;
    --accent-fill: #062226;
    --on-accent: #a5f3ff;
    --nav-active-fg: #a5f3ff;
    --brand-sub: #5b8783;
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body {
    width: 100%; height: 100%; overflow: hidden;
    background: var(--bg); color: var(--text);
    font-family: "Inter", "Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI", system-ui, sans-serif;
    font-size: 14px;
    -webkit-font-smoothing: antialiased;
  }
  .app-shell { display: flex; width: 100%; height: 100%; }
  .sidebar {
    width: 204px; flex: 0 0 204px; background: var(--bg-card);
    border-right: 1px solid var(--border);
    display: flex; flex-direction: column;
    padding: 16px 12px 14px; gap: 4px;
    overflow-y: auto; overflow-x: hidden; user-select: none;
    transition: width 200ms cubic-bezier(.22, .61, .36, 1),
                flex-basis 200ms cubic-bezier(.22, .61, .36, 1),
                padding 200ms cubic-bezier(.22, .61, .36, 1);
  }
  .brand {
    display: flex; align-items: center; gap: 10px;
    padding: 4px 10px 14px; margin-bottom: 6px;
    border-bottom: 1px solid var(--border);
  }
  .brand-emblem { display: none; width: 22px; height: 22px; flex: none; color: var(--accent); }
  .brand-text { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
  .brand-mark {
    font-size: 15px; font-weight: 800; letter-spacing: 0.14em;
    color: var(--accent-fill); line-height: 1.2;
  }
  html[data-theme="dark"] .brand-mark { color: var(--accent); }
  @media (prefers-color-scheme: dark) {
    :root:not([data-theme="light"]) .brand-mark { color: var(--accent); }
  }
  .brand-sub {
    font-size: 10.5px; font-weight: 600; letter-spacing: 0.16em;
    color: var(--brand-sub); text-transform: uppercase;
  }
  #navList { display: flex; flex-direction: column; gap: 3px; }
  .nav-btn {
    position: relative;
    width: 100%; border: 1px solid transparent; background: transparent;
    color: var(--text); text-align: left; font-family: inherit;
    padding: 8.5px 12px 8.5px 14px; border-radius: 8px;
    cursor: pointer; font-size: 13.5px; font-weight: 500; line-height: 1.35;
    letter-spacing: 0.01em;
    transition: background 140ms ease, color 140ms ease, border-color 140ms ease;
  }
  .nav-btn::before {
    content: ""; position: absolute; left: 4px; top: 50%;
    width: 3px; height: 0; border-radius: 999px;
    background: var(--accent);
    transform: translateY(-50%);
    transition: height 150ms ease, opacity 150ms ease;
    opacity: 0;
  }
  .nav-btn:hover { background: var(--bg-hover); color: var(--text-strong); }
  .nav-btn:focus-visible { outline: 2px solid var(--accent); outline-offset: -2px; }
  .nav-btn.active {
    background: var(--bg-active); color: var(--nav-active-fg);
    border-color: var(--border); font-weight: 650;
  }
  .nav-btn.active::before { height: 16px; opacity: 1; }
  .nav-btn.dimmed { opacity: 0.48; }
  .nav-btn.dimmed:hover, .nav-btn.dimmed.active { opacity: 1; }
  .divider { height: 1px; background: var(--border); margin: 8px 10px; opacity: 0.85; }
  .stage { flex: 1 1 auto; position: relative; background: var(--bg); overflow: hidden; }
  .page-frame { position: absolute; inset: 0; width: 100%; height: 100%; border: 0; display: none; background: var(--bg); }
  .page-frame.active { display: block; }
  .empty-state {
    position: absolute; inset: 0; display: flex; flex-direction: column;
    align-items: center; justify-content: center; gap: 10px;
    color: var(--text-dim); font-size: 13.5px; letter-spacing: 0.02em;
  }
  .toast-stack {
    position: fixed; right: 18px; bottom: 18px; z-index: 60;
    display: flex; flex-direction: column; gap: 8px;
    max-width: min(360px, 84vw); pointer-events: none;
  }
  .toast-card {
    pointer-events: auto; cursor: pointer;
    background: var(--bg-card); color: var(--text);
    border: 1px solid var(--border); border-left: 3px solid var(--accent);
    border-radius: 10px; padding: 10px 14px; font-size: 13px; line-height: 1.45;
    box-shadow: 0 10px 26px rgba(0, 0, 0, 0.2);
    white-space: pre-wrap; overflow-wrap: anywhere;
  }
  .toast-card.success { border-left-color: #2e8b57; }
  .toast-card.warn { border-left-color: #d97706; }
  .toast-card.error { border-left-color: #dc2626; }
  .modal-backdrop {
    position: fixed; inset: 0; z-index: 80; display: none;
    align-items: center; justify-content: center;
    background: rgba(0, 0, 0, 0.42); backdrop-filter: blur(2px);
    padding: 18px;
  }
  .modal-backdrop.open { display: flex; }
  .modal-box {
    width: min(460px, 94vw); background: var(--bg-card); color: var(--text);
    border: 1px solid var(--border); border-radius: 14px;
    padding: 20px 22px; box-shadow: 0 18px 42px rgba(0, 0, 0, 0.32);
    display: flex; flex-direction: column; gap: 12px;
  }
  .modal-title { font-size: 16px; font-weight: 700; }
  .modal-body { font-size: 13.5px; line-height: 1.55; white-space: pre-wrap; overflow-wrap: anywhere; }
  .modal-hint { font-size: 12px; color: var(--text-dim); white-space: pre-wrap; }
  .modal-options { display: flex; flex-direction: column; gap: 6px; padding-top: 2px; }
  .modal-opt { display: flex; align-items: center; gap: 8px; font-size: 13px; cursor: pointer; }
  .modal-input {
    width: 100%; padding: 8px 10px; border-radius: 8px;
    border: 1px solid var(--border); background: var(--bg); color: var(--text);
    font: inherit; font-size: 13.5px; outline: none;
  }
  .modal-input:focus { border-color: var(--accent); }
  .modal-actions { display: flex; justify-content: flex-end; gap: 8px; flex-wrap: wrap; }
  .modal-btn {
    border: 1px solid var(--border); background: var(--bg); color: var(--text);
    padding: 7px 14px; border-radius: 8px; cursor: pointer; font: inherit; font-size: 13px;
  }
  .modal-btn.primary { background: var(--accent-fill); border-color: var(--accent-fill); color: var(--on-accent); font-weight: 600; }
  .modal-btn.danger { background: #dc2626; border-color: #dc2626; color: #fff; font-weight: 600; }
  .app-shell[data-nav="hide"] .sidebar { display:none }
  #navMode, #navRestore { background:var(--bg-card); color:var(--text); border:1px solid var(--border); border-radius:8px; padding:6px; cursor:pointer }
  #navMode { width:100%; margin-bottom:8px }
  #navRestore { display:none; position:absolute; left:0; top:48%; z-index:5 }
  .app-shell[data-nav="hide"]:not(.immersed) #navRestore { display:block }
  .app-shell[data-nav="rail"] .sidebar { width:56px; flex-basis:56px; padding:10px 5px }
  .app-shell[data-nav="rail"] .brand { display:none }
  .app-shell[data-nav="rail"] .nav-btn { padding:11px 0; text-align:center; justify-content:center }
  .app-shell[data-nav="rail"] #navMode { padding:6px 0; font-size:12px }
  .sleep-cover {
    position: fixed; inset: 0; z-index: 95; display: none;
    flex-direction: column; align-items: center; justify-content: center; gap: 18px;
    background: var(--bg); color: var(--text);
  }
  .sleep-cover.open { display: flex; }
  .sleep-cover img { width: 128px; height: 128px; object-fit: contain; }
  .sleep-info { font-size: 14px; color: var(--text-dim); }
  .sleep-wake {
    border: 0; background: var(--accent-fill); color: var(--on-accent);
    padding: 10px 28px; border-radius: 10px; font: inherit; font-size: 14.5px; font-weight: 700;
    cursor: pointer;
  }
""" + SERENE_CSS + r"""
  html[data-theme-name^="serene"] {
    --bg-sub:var(--bg); --accent-fill:var(--accent); --brand-sub:var(--text-dim);
    --border-strong:var(--text-dim); --nav-active-fg:var(--accent);
    --bg-hover:color-mix(in srgb,var(--accent) 6%,var(--bg-card));
    --bg-active:color-mix(in srgb,var(--accent) 11%,var(--bg-card));
  }
  html[data-theme-name^="serene"] .nav-btn { display:flex; align-items:center; gap:10px; border-radius:var(--r-sm); padding: 9px 12px 9px 14px; }
  html[data-theme-name^="serene"] .nav-btn.active { border-color:transparent; }
  html[data-theme-name^="serene"] .nav-btn::before { left: 2px; width: 3px; border-radius: var(--r-pill); }
  html[data-theme-name^="serene"] .nav-btn.active::before { height: 18px; }
  html[data-theme-name^="serene"] .sidebar { border-right-color: var(--hairline); padding: var(--sp-4) var(--sp-3); }
  html[data-theme-name^="serene"] .brand { border-bottom-color: transparent; padding: var(--sp-1) var(--sp-2) var(--sp-3); margin-bottom: var(--sp-1); }
  html[data-theme-name^="serene"] .brand-emblem { display: block; }
  html[data-theme-name^="serene"] .brand-mark { color: var(--text-strong); letter-spacing: .24em; font-weight: 700; font-size: 14px; }
  html[data-theme-name^="serene"] .divider { background: transparent; height: 0; margin: var(--sp-3) 0; }
  html[data-theme-name^="serene"] .app-shell[data-nav="rail"] .sidebar { width: 60px; flex-basis: 60px; padding: var(--sp-3) 6px; }
  html[data-theme-name^="serene"] .app-shell[data-nav="rail"] .nav-btn { padding: 10px 0; }
  html[data-theme-name^="serene"] .app-shell[data-nav="rail"] .nav-btn::before { left: 0; }
  .nav-btn svg { width:18px; height:18px; flex:none; fill:none; stroke:currentColor; stroke-width:1.75; stroke-linejoin:round; stroke-linecap:round; }
  html[data-theme-name^="serene"] .modal-backdrop { backdrop-filter:blur(6px); background: color-mix(in srgb, var(--text-strong) 26%, transparent); }
  html[data-theme-name^="serene"] .modal-backdrop.open .modal-box { animation: oitModalIn var(--dur-mid) var(--ease-calm); }
  @keyframes oitModalIn { from { opacity: 0; transform: translateY(8px) scale(.985); } to { opacity: 1; transform: translateY(0) scale(1); } }
  @keyframes oitToastIn { from { opacity: 0; transform: translateX(12px); } to { opacity: 1; transform: translateX(0); } }
  @keyframes oitToastBar { from { transform: scaleX(1); } to { transform: scaleX(0); } }
  html[data-theme-name^="serene"] .toast-card {
    position: relative; overflow: hidden; padding: var(--sp-3) var(--sp-4) calc(var(--sp-3) + 2px);
    border-radius: var(--r-sm); border-color: var(--hairline);
    animation: oitToastIn var(--dur-mid) var(--ease-calm);
  }
  .toast-bar { display: none; }
  html[data-theme-name^="serene"] .toast-bar {
    display: block; position: absolute; left: 0; right: 0; bottom: 0; height: 2px;
    background: var(--accent); opacity: .55; transform-origin: left center;
    animation: oitToastBar var(--toast-ms, 4200ms) linear forwards;
  }
  html[data-theme-name^="serene"] .toast-card.success .toast-bar { background: #2e8b57; }
  html[data-theme-name^="serene"] .toast-card.warn .toast-bar { background: #d97706; }
  html[data-theme-name^="serene"] .toast-card.error .toast-bar { background: #dc2626; }
  html[data-theme-name^="serene"] .toast-card:hover .toast-bar { animation-play-state: paused; }
  html[data-theme-name^="serene"] :is(#navMode, #navRestore, .modal-input, .modal-btn, .sleep-wake) { border-radius:var(--r-sm); }
  html[data-theme-name^="serene"] #navMode { border-color: var(--hairline); background: var(--bg); font-size: 12.5px; color: var(--text-dim); padding: 6px var(--sp-2); }
  html[data-theme-name^="serene"] #navRestore { border-color: var(--hairline); box-shadow: var(--lift); padding: 10px 6px; border-left: 0; border-radius: 0 var(--r-sm) var(--r-sm) 0; }
  html[data-theme-name^="serene"] .modal-box { padding: var(--sp-5) var(--sp-6); gap: var(--sp-4); border-radius: var(--r-md); }
  html[data-theme-name^="serene"] .modal-title { padding-bottom: var(--sp-3); border-bottom: 1px solid var(--hairline); font-size: 16.5px; }
  html[data-theme-name^="serene"] .modal-body { line-height: 1.65; color: var(--text); }
  html[data-theme-name^="serene"] .modal-actions { padding-top: var(--sp-3); border-top: 1px solid var(--hairline); gap: var(--sp-2); }
  html[data-theme-name^="serene"] .modal-btn { min-height: 36px; padding: var(--sp-2) var(--sp-4); border-color: var(--edge); background: var(--bg-card); }
  html[data-theme-name^="serene"] .modal-btn:hover { background: var(--wash-soft); }
  html[data-theme-name^="serene"] .modal-btn.primary:hover { filter: brightness(1.06); background: var(--accent-fill); }
  html[data-theme-name^="serene"] .modal-btn.danger:hover { filter: brightness(1.06); background: #dc2626; }
  html[data-theme-name^="serene"] .empty-state { color: var(--text-dim); }
  .empty-art { display: none; }
  html[data-theme-name^="serene"] .empty-art { display: block; width: 52px; height: 52px; color: color-mix(in srgb, var(--accent) 44%, var(--text-dim)); opacity: .78; }
</style>
</head>
<body>
<div class="app-shell">
  <aside class="sidebar">
    <div class="brand">
      <svg class="brand-emblem" viewBox="0 0 24 24" aria-hidden="true">
        <rect x="2.5" y="2.5" width="19" height="19" rx="6" fill="none" stroke="currentColor" stroke-width="1.6" opacity=".42"/>
        <circle cx="12" cy="12" r="5" fill="none" stroke="currentColor" stroke-width="1.75"/>
        <path d="M12 4.5V6.5 M12 17.5V19.5 M4.5 12H6.5 M17.5 12H19.5" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" opacity=".68"/>
      </svg>
      <div class="brand-text">
        <span class="brand-mark">OIT</span>
      </div>
    </div>
    <select id="navMode" aria-label="本页侧边栏" title="本页侧边栏">
      <option value="auto">自动</option><option value="wide">展开</option>
      <option value="rail">紧凑</option><option value="hide">隐藏</option>
    </select>
    <div id="navList"></div>
  </aside>
  <button id="navRestore" title="展开侧边栏" aria-label="展开侧边栏"><svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 6L15 12L9 18"/></svg></button>
  <main class="stage" id="stage">
    <div class="empty-state" id="emptyState">
      <svg class="empty-art" viewBox="0 0 56 56" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
        <rect x="8" y="10" width="40" height="36" rx="8" opacity=".45"/>
        <path d="M16 20H40 M16 28H32 M16 36H26" opacity=".65"/>
        <circle cx="40" cy="36" r="5" opacity=".8"/>
      </svg>
      <span id="emptyText">正在加载页面…</span>
    </div>
  </main>
</div>
<div id="toastStack" class="toast-stack"></div>
<div id="modalBackdrop" class="modal-backdrop">
  <div class="modal-box" role="dialog" aria-modal="true">
    <div id="modalTitle" class="modal-title"></div>
    <div id="modalBody" class="modal-body"></div>
    <div id="modalHint" class="modal-hint"></div>
    <div id="modalOptions" class="modal-options"></div>
    <input id="modalInput" class="modal-input" type="text" style="display:none" />
    <div id="modalActions" class="modal-actions"></div>
  </div>
</div>
<div id="sleepCover" class="sleep-cover">
  <div id="sleepInfo" class="sleep-info"></div>
  <img id="sleepIcon" style="display:none" alt="" />
  <button id="sleepWakeBtn" class="sleep-wake">起床</button>
</div>
<script>
const TOKEN = __TOKEN__;
let state = { pages: [], current: '', order: [], toasts: [], modal: null, theme: {} };
const mountedFrames = new Map();
const seenToasts = new Set();

async function apiPost(payload) {
  const res = await fetch('/api/action?token=' + encodeURIComponent(TOKEN), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload || {})
  });
  return await res.json();
}

const navPaths = __SVG_ICONS__;
function applyTheme(t) {
  if (!t) return;
  const root = document.documentElement;
  for (const key of ['bg','bg_card','accent','text','text_dim','text_strong','border','on_accent']) {
    const prop = '--' + key.replaceAll('_','-');
    if (t.colors) root.style.setProperty(prop,t.colors[key]);
    else root.style.removeProperty(prop);
  }
  document.documentElement.setAttribute('data-theme', t.dark ? 'dark' : 'light');
  document.documentElement.setAttribute('data-theme-name', t.name || '');
  document.documentElement.setAttribute('data-pixel', t.pixel ? '1' : '0');
}

function renderToasts(list) {
  const stack = document.getElementById('toastStack');
  for (const t of list || []) {
    if (seenToasts.has(t.id)) continue;
    seenToasts.add(t.id);
    const el = document.createElement('div');
    el.className = 'toast-card ' + (t.kind || 'info');
    const ms = Math.max(1200, Number(t.timeout || 4200));
    el.style.setProperty('--toast-ms', ms + 'ms');
    const txt = document.createElement('div');
    txt.textContent = t.text || '';
    const bar = document.createElement('div');
    bar.className = 'toast-bar';
    el.append(txt, bar);
    let timer = null;
    const drop = () => {
      if (timer) { clearTimeout(timer); timer = null; }
      el.remove();
      apiPost({ type: 'toast_dismiss', id: t.id }).catch(() => {});
    };
    el.onclick = drop;
    stack.appendChild(el);
    timer = setTimeout(drop, ms);
  }
}

let lastModalId = null;

function renderModal(modal) {
  const wrap = document.getElementById('modalBackdrop');
  if (!modal) {
    wrap.classList.remove('open');
    lastModalId = null;
    return;
  }
  const isNew = lastModalId !== modal.id;
  lastModalId = modal.id;
  document.getElementById('modalTitle').textContent = modal.title || '提示';
  document.getElementById('modalBody').textContent = modal.message || '';
  const hint = document.getElementById('modalHint');
  hint.textContent = modal.hint || '';
  hint.style.display = modal.hint ? 'block' : 'none';
  const optBox = document.getElementById('modalOptions');
  const inp = document.getElementById('modalInput');
  if (isNew) {
    optBox.replaceChildren();
    for (const opt of modal.options || []) {
      const lab = document.createElement('label');
      lab.className = 'modal-opt';
      const cb = document.createElement('input');
      cb.type = 'checkbox';
      cb.dataset.key = opt.key;
      cb.checked = !!opt.checked;
      const span = document.createElement('span');
      span.textContent = opt.label || opt.key;
      lab.append(cb, span);
      optBox.appendChild(lab);
    }
    if (modal.input) {
      inp.style.display = 'block';
      inp.value = modal.input.value || '';
      inp.maxLength = modal.input.limit || 64;
      inp.placeholder = modal.input.placeholder || '';
      setTimeout(() => inp.focus(), 20);
    } else {
      inp.style.display = 'none';
      inp.value = '';
    }
  }
  optBox.style.display = (modal.options && modal.options.length) ? 'flex' : 'none';
  const actions = document.getElementById('modalActions');
  actions.replaceChildren();
  const collectPayload = () => {
    const opts = {};
    optBox.querySelectorAll('input[type="checkbox"]').forEach(cb => { opts[cb.dataset.key] = !!cb.checked; });
    return { options: opts, value: inp.style.display !== 'none' ? inp.value : '' };
  };
  for (const btn of modal.buttons || []) {
    const el = document.createElement('button');
    el.className = 'modal-btn' + (btn.danger ? ' danger' : (btn.primary ? ' primary' : ''));
    el.textContent = btn.label || '';
    el.onclick = async () => {
      const extra = collectPayload();
      await apiPost({ type: 'modal_reply', id: modal.id, action: btn.action, options: extra.options, value: extra.value });
      fetchState();
    };
    actions.appendChild(el);
  }
  inp.onkeydown = async (ev) => {
    if (ev.key === 'Enter' && modal.input) {
      const extra = collectPayload();
      await apiPost({ type: 'modal_reply', id: modal.id, action: 'ok', options: extra.options, value: extra.value });
      fetchState();
    } else if (ev.key === 'Escape' && modal.input) {
      await apiPost({ type: 'modal_reply', id: modal.id, action: 'cancel' });
      fetchState();
    }
  };
  wrap.classList.add('open');
}

const shell = document.querySelector('.app-shell');
const navMode = document.getElementById('navMode');
// 仅在当前页面临时隐藏侧栏，不覆盖各页已保存的展开、紧凑或隐藏偏好。
const immersedPages = new Set(['prescript']);
function setNavMode(mode) {
  const key = state.current;
  if (!key) return;
  (state.nav_modes ||= {})[key] = mode;
  renderNav();
  apiPost({type:'nav_mode', key, mode});
}
navMode.onchange = () => setNavMode(navMode.value);
document.getElementById('navRestore').onclick = () => setNavMode(innerWidth < 950 ? 'rail' : 'wide');
window.addEventListener('message', e => {
  const key = e.data?.type === 'room_focus' ? 'room' : 'course';
  const frame = mountedFrames.get(key);
  if (!frame || e.source !== frame.contentWindow || e.origin !== new URL(frame.src).origin) return;
  if (e.data?.type === key + '_focus') {
    if (e.data.active) immersedPages.add(key);
    else immersedPages.delete(key);
    renderNav();
  } else if (e.data?.type === 'course_nav' && state.current === 'course') {
    setNavMode(shell.dataset.nav === 'hide' ? (innerWidth < 950 ? 'rail' : 'wide') : 'hide');
  }
});
window.addEventListener('resize', () => { if (state.current) renderNav(); });
function restoreRoomView() {
  if (!immersedPages.delete('room')) return;
  const frame = mountedFrames.get('room');
  frame.contentWindow.postMessage({type:'room_restore'}, new URL(frame.src).origin);
}
// 外壳弹窗消失后，焦点可能还在父窗口。
window.addEventListener('keydown', e => {
  if (e.key === 'Escape' && !e.isComposing && immersedPages.has('room') && !state.modal && !state.sleep?.visible) {
    restoreRoomView();
    renderNav();
  }
});
function renderNav() {
  const key = state.current;
  if (key !== 'room') restoreRoomView();
  const immersed = immersedPages.has(key);
  shell.classList.toggle('immersed', immersed);
  navMode.value = state.nav_modes?.[key] || 'auto';
  const auto = state.fullscreen ? 'hide' :
    innerWidth < 650 ? 'hide' : innerWidth < 950 || ['stats','comm'].includes(key) ? 'rail' : 'wide';
  shell.dataset.nav = immersed ? 'hide' :
    (navMode.value && navMode.value !== 'auto' ? navMode.value : auto);
  const box = document.getElementById('navList');
  box.innerHTML = '';
  const byKey = new Map((state.pages || []).map(p => [p.key, p]));
  const order = (state.order && state.order.length) ? state.order : (state.pages || []).map(p => p.key);
  const divIdx = order.indexOf('__divider__');
  order.forEach((key, idx) => {
    if (key === '__divider__') {
      const d = document.createElement('div');
      d.className = 'divider';
      box.appendChild(d);
      return;
    }
    const p = byKey.get(key);
    if (!p) return;
    const btn = document.createElement('button');
    const dimmed = divIdx >= 0 && idx > divIdx;
    btn.className = 'nav-btn' + (dimmed ? ' dimmed' : '') + (state.current === p.key ? ' active' : '');
    btn.title = p.label || p.key;
    btn.setAttribute('aria-label', btn.title);
    const shortLabel = {timer:'计时',net:'联网',log:'记录',stats:'统计',contract:'合约',course:'课程',settings:'设置',comm:'沟通'};
    btn.textContent = shell.dataset.nav === 'rail' ? (shortLabel[key] || btn.title.slice(0, 2)) : btn.title;
    if (state.theme?.colors && navPaths[key]) {
      const svg = document.createElementNS('http://www.w3.org/2000/svg','svg');
      svg.setAttribute('viewBox','0 0 24 24');
      svg.setAttribute('aria-hidden','true');
      const path = document.createElementNS(svg.namespaceURI,'path');
      path.setAttribute('d',navPaths[key]);
      svg.appendChild(path);
      if (shell.dataset.nav === 'rail') btn.textContent = '';
      btn.prepend(svg);
    }
    btn.onclick = () => selectPage(p.key);
    box.appendChild(btn);
  });
}

function showFrame(key) {
  const stage = document.getElementById('stage');
  const empty = document.getElementById('emptyState');
  const p = (state.pages || []).find(x => x.key === key);
  for (const [k, fr] of mountedFrames.entries()) {
    fr.classList.toggle('active', k === key);
  }
  if (!p || !p.url) {
    empty.style.display = 'flex';
    const et = document.getElementById('emptyText');
    if (et) et.textContent = p ? (p.label + '（未挂载 URL）') : '暂无可用页面';
    return;
  }
  empty.style.display = 'none';
  let fr = mountedFrames.get(key);
  if (!fr) {
    fr = document.createElement('iframe');
    fr.className = 'page-frame active';
    fr.src = p.url;
    stage.appendChild(fr);
    mountedFrames.set(key, fr);
  } else {
    fr.classList.add('active');
  }
}

async function selectPage(key) {
  const r = await apiPost({ type: 'select_page', key });
  if (r && r.ok) {
    state.current = r.current || key;
    if (r.url) {
      const p = (state.pages || []).find(x => x.key === key);
      if (p) p.url = r.url;
    }
    renderNav();
    showFrame(state.current);
  }
}

function renderSleep(sl) {
  const wrap = document.getElementById('sleepCover');
  if (!sl || !sl.visible) {
    wrap.classList.remove('open');
    return;
  }
  document.getElementById('sleepInfo').textContent = sl.info || '';
  const icon = document.getElementById('sleepIcon');
  if (sl.icon) {
    icon.src = sl.icon;
    icon.style.display = 'block';
  } else {
    icon.style.display = 'none';
  }
  document.getElementById('sleepWakeBtn').textContent = sl.button || '起床';
  wrap.classList.add('open');
}
document.getElementById('sleepWakeBtn').onclick = () => apiPost({ type: 'sleep_wake' });

async function fetchState() {
  const res = await fetch('/api/state?token=' + encodeURIComponent(TOKEN));
  const j = await res.json();
  if (j && j.ok && j.state) {
    state = j.state;
    applyTheme(state.theme);

    renderNav();
    renderToasts(state.toasts);
    renderModal(state.modal);
    renderSleep(state.sleep);
    if (state.current) showFrame(state.current);
  }
}

const es = new EventSource('/api/events?token=' + encodeURIComponent(TOKEN));
es.addEventListener('update', () => fetchState());
fetchState();
</script>
</body>
</html>
"""


class UnifiedWebShellServer:
    """统一 SPA 外壳的本地 HTTP + SSE 服务（零 Tkinter 依赖）。"""

    def __init__(self, *, order: list[str] | None = None, on_select_page=None, on_reorder=None, on_sleep_wake=None,
                 nav_modes=None, on_nav_mode=None, on_notification=None):
        self._lock = threading.RLock()
        self._pages: dict[str, dict[str, Any]] = {}
        self._url_providers: dict[str, Callable[[], str]] = {}
        self._order: list[str] = list(order or [])
        self._current: str = ""
        self._fullscreen: bool = False
        self._sleep: dict[str, Any] = {"visible": False, "info": "", "icon": "", "button": "起床"}
        self._on_select_page = on_select_page
        self._on_reorder = on_reorder
        self._nav_modes = dict(nav_modes) if isinstance(nav_modes, dict) else {}
        self._on_nav_mode = on_nav_mode
        self._on_sleep_wake = on_sleep_wake
        self._on_notification = on_notification
        self._theme: dict[str, Any] = {"dark": False, "name": "", "pixel": False}
        self._toasts: list[dict[str, Any]] = []
        self._next_id = 1
        self._modals: list[dict[str, Any]] = []
        self._modal_events: dict[int, tuple[threading.Event, dict[str, Any]]] = {}
        self._modal_callbacks: dict[int, dict[str, Callable[[], Any] | None]] = {}
        self._server = LocalWebServer(
            html_provider=lambda tok: (
                _SHELL_HTML.replace("__TOKEN__", json.dumps(tok))
                .replace("__TOKEN_RAW__", urllib.parse.quote(tok))
                .replace("__SVG_ICONS__", json.dumps(SVG_ICONS, ensure_ascii=False))
            ),
            get_state=self.get_state,
            handle_action=self.handle_action,
            thread_name="oit-unified-shell",
        )

    def set_theme(self, *, dark: bool = False, name: str = "", pixel: bool = False):
        with self._lock:
            self._theme = {"dark": bool(dark), "name": str(name or ""), "pixel": bool(pixel)}
            if name in ("serene", "serene_dark"):
                self._theme["colors"] = THEMES[name]["colors"]
        self.notify()

    def set_current(self, key: str, *, fullscreen: bool = False):
        with self._lock:
            if key in self._pages:
                self._current = key
            self._fullscreen = bool(fullscreen)
        self.notify()

    def set_label(self, key: str, label: str):
        with self._lock:
            if key in self._pages:
                self._pages[key]["label"] = str(label)
        self.notify()

    def set_order(self, order: list[str]):
        with self._lock:
            self._order = list(order or [])
        self.notify()

    def set_sleep_cover(self, visible: bool, *, info: str = "", icon: str = "", button: str = "起床"):
        with self._lock:
            self._sleep = {"visible": bool(visible), "info": str(info or ""), "icon": str(icon or ""), "button": str(button or "起床")}
        self.notify()

    def _alert(self, title, text, kind="info"):
        self.notify()
        if self._on_notification:
            try:
                self._on_notification(title, text, kind)
            except Exception:
                # 通知区不可用也不能阻断原弹窗的回执。
                pass

    def push_toast(self, text: str, kind: str = "info", timeout: int | None = None):
        default_ms = {"warn": 6500, "error": 9000}.get(kind, 4200)
        with self._lock:
            if any(t["kind"] == kind and t["text"] == text for t in self._toasts):
                return
            tid = self._next_id
            self._next_id += 1
            self._toasts.append({
                "id": tid,
                "text": str(text),
                "kind": str(kind or "info"),
                "timeout": int(timeout if timeout is not None else default_ms),
            })
            if len(self._toasts) > 6:
                del self._toasts[:-6]
        self._alert({"warn": "提醒", "error": "错误"}.get(kind, ""), text, kind)

    def ask_modal(self, message: str, title: str = "提示", ok_text: str | None = None,
                  cancel_text: str | None = None, danger: bool = False, timeout: float = 120.0,
                  *, on_reply: Callable[[bool], None] | None = None) -> bool | int:
        """回调版只返回弹窗编号；HTTP 回执线程负责投递，不阻塞窗口消息循环。"""
        ev = threading.Event()
        result: dict[str, Any] = {"action": "cancel"}
        with self._lock:
            mid = self._next_id
            self._next_id += 1
            self._modals.append({
                "id": mid,
                "title": str(title or "提示"),
                "message": str(message or ""),
                "hint": "",
                "buttons": [
                    {"label": str(cancel_text or "取消"), "action": "cancel", "primary": False, "danger": False},
                    {"label": str(ok_text or "确定"), "action": "ok", "primary": not danger, "danger": bool(danger)},
                ],
            })
            if on_reply is None:
                self._modal_events[mid] = (ev, result)
            else:
                self._modal_callbacks[mid] = {"on_input": lambda action, _: on_reply(action == "ok")}
        self._alert(title, "请返回应用确认", "warn")
        if on_reply is not None:
            return mid
        ev.wait(timeout=max(1.0, float(timeout)))
        with self._lock:
            self._modals = [m for m in self._modals if m["id"] != mid]
            self._modal_events.pop(mid, None)
        self.notify()
        return result.get("action") == "ok"

    def push_notice(self, title: str, message: str, buttons=None, options=None, on_options=None, hint=None):
        btns = []
        cbs: dict[str, Callable[[], Any] | None] = {}
        for idx, spec in enumerate(buttons or [("确定", None, True)]):
            label, cb = spec[0], spec[1]
            primary = bool(spec[2]) if len(spec) > 2 else False
            action = f"b{idx}"
            btns.append({"label": str(label), "action": action, "primary": primary, "danger": False})
            cbs[action] = cb
        opt_items = [
            {"key": str(k), "label": str(text), "checked": bool(default)}
            for k, text, default in (options or [])
        ]
        with self._lock:
            mid = self._next_id
            self._next_id += 1
            self._modals.append({
                "id": mid,
                "title": str(title or "提示"),
                "message": str(message or ""),
                "hint": str(hint or ""),
                "options": opt_items,
                "buttons": btns,
            })
            self._modal_callbacks[mid] = {"cbs": cbs, "on_options": on_options}
        self._alert(title, "有一条待处理的提醒，请返回应用查看", "warn")
        return mid

    def prompt_name_modal(self, title: str, message: str, on_done, limit: int = 24):
        def _finish(action: str, value: str):
            name = str(value or "").strip()[: max(1, int(limit or 24))] if action == "ok" else ""
            if callable(on_done):
                on_done(name)

        with self._lock:
            mid = self._next_id
            self._next_id += 1
            self._modals.append({
                "id": mid,
                "title": str(title or "输入"),
                "message": str(message or ""),
                "hint": "",
                "input": {"value": "", "limit": int(limit or 24)},
                "buttons": [
                    {"label": "取消", "action": "cancel", "primary": False, "danger": False},
                    {"label": "确定", "action": "ok", "primary": True, "danger": False},
                ],
            })
            self._modal_callbacks[mid] = {"on_input": _finish}
        self._alert(title, "请返回应用填写")
        return mid

    def attach_toast_sink(self):
        import toast
        toast.set_web_sink(
            toast_fn=self.push_toast,
            ask_fn=self.ask_modal,
            notice_fn=self.push_notice,
            prompt_fn=self.prompt_name_modal,
        )

    def detach_toast_sink(self):
        import toast
        toast.set_web_sink()

    def register_page(
        self,
        key: str,
        label: str,
        *,
        url: str = "",
        url_provider: Callable[[], str] | None = None,
    ):
        """注册一个子页面路由；支持静态 URL 或首次切页时懒启动的 url_provider。"""
        k = str(key or "").strip()
        if not k:
            return
        with self._lock:
            self._pages[k] = {"key": k, "label": str(label or k), "url": str(url or "")}
            if callable(url_provider):
                self._url_providers[k] = url_provider
            if k not in self._order:
                self._order.append(k)
            if not self._current:
                self._current = k

    def _resolve_url(self, key: str) -> str:
        with self._lock:
            page = self._pages.get(key)
            if not page:
                return ""
            if page.get("url"):
                return str(page["url"])
            prov = self._url_providers.get(key)
        if callable(prov):
            url = str(prov() or "")
            with self._lock:
                if key in self._pages:
                    self._pages[key]["url"] = url
            return url
        return ""

    def get_state(self) -> dict[str, Any]:
        with self._lock:
            cur = self._current
            pages = [dict(v) for v in self._pages.values()]
            order = list(self._order)
            toasts = list(self._toasts)
            modal = dict(self._modals[0]) if self._modals else None
            theme = dict(self._theme)
            fullscreen = self._fullscreen
            nav_modes = dict(self._nav_modes)
            sleep = dict(self._sleep)
        if cur:
            url = self._resolve_url(cur)
            for p in pages:
                if p["key"] == cur:
                    p["url"] = url
        return {"nav_modes": nav_modes, "pages": pages, "current": cur, "order": order, "toasts": toasts, "modal": modal, "theme": theme, "fullscreen": fullscreen, "sleep": sleep}

    def handle_action(self, body: dict[str, Any]) -> dict[str, Any]:
        atype = str((body or {}).get("type") or "")
        if atype == "nav_mode":
            key, mode = str(body.get("key")), str(body.get("mode"))
            with self._lock:
                if key not in self._pages or mode not in ("auto", "wide", "rail", "hide"):
                    return {"ok": False}
                self._nav_modes[key] = mode
            if self._on_nav_mode:
                self._on_nav_mode(key, mode)
            return {"ok": True}
        if atype == "sleep_wake":
            if callable(self._on_sleep_wake):
                self._on_sleep_wake()
            return {"ok": True}
        if atype == "select_page":
            key = str(body.get("key") or "").strip()
            with self._lock:
                if key not in self._pages:
                    return {"ok": False, "error": f"unknown page: {key}"}
                self._current = key
            if callable(self._on_select_page):
                self._on_select_page(key)
            url = self._resolve_url(key)
            return {"ok": True, "current": key, "url": url}
        if atype == "toast_dismiss":
            tid = int(body.get("id") or 0)
            with self._lock:
                self._toasts = [t for t in self._toasts if t["id"] != tid]
            return {"ok": True}
        if atype == "modal_reply":
            mid = int(body.get("id") or 0)
            action = str(body.get("action") or "cancel")
            opts = body.get("options") if isinstance(body.get("options"), dict) else {}
            val = str(body.get("value") or "")
            cb = None
            on_opts = None
            on_input = None
            with self._lock:
                ev_pair = self._modal_events.pop(mid, None)
                meta = self._modal_callbacks.pop(mid, None)
                self._modals = [m for m in self._modals if m["id"] != mid]
            if ev_pair is not None:
                ev, result = ev_pair
                result["action"] = action
                ev.set()
            elif isinstance(meta, dict):
                if "on_input" in meta:
                    on_input = meta.get("on_input")
                else:
                    cbs = meta.get("cbs") or {}
                    cb = cbs.get(action)
                    on_opts = meta.get("on_options") if action != "cancel" else None
            if callable(on_opts) and opts:
                on_opts({str(k): bool(v) for k, v in opts.items()})
            if callable(on_input):
                on_input(action, val)
            if callable(cb):
                cb()
            self.notify()
            return {"ok": True}
        return {"ok": False, "error": f"unknown action: {atype}"}

    def start(self) -> str:
        return self._server.start()

    def stop(self):
        with self._lock:
            for ev, result in self._modal_events.values():
                result["action"] = "cancel"
                ev.set()
            self._modal_events.clear()
            self._modal_callbacks.clear()
            self._modals.clear()
        self.detach_toast_sink()
        self._server.stop()

    def notify(self):
        self._server.notify("update")


def launch_native_shell(app_or_pages: dict[str, tuple[str, Callable[[], str]]], *, title: str = "OIT", order: list[str] | None = None):
    """用原生 Win32WebViewWindow + 单 WebView2 SPA 外壳直接拉起页面集合（零 Tkinter）。"""
    from win32_shell import Win32WebViewWindow

    shell_srv = UnifiedWebShellServer(order=order)
    for key, (label, provider) in app_or_pages.items():
        if callable(provider):
            shell_srv.register_page(key, label, url_provider=provider)
        else:
            shell_srv.register_page(key, label, url=str(provider or ""))
    shell_url = shell_srv.start()
    win = Win32WebViewWindow(title=title, on_close=shell_srv.stop)
    win.navigate(shell_url)
    win.run()
