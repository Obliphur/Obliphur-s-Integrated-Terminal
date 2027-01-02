# -*- coding: utf-8 -*-
"""长期课程前端样式与头部定义。"""

from themes.serene_web import CSS as SERENE_CSS

COURSE_HEAD_CSS = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>OIT 长期课程</title>
<style>
  @font-face { font-family: "OITUnifont"; src: url("/fonts/unifont.ttf?token=__TOKEN_RAW__") format("truetype"); font-display: swap; }
  html[data-pixel="1"], html[data-pixel="1"] body, html[data-pixel="1"] button, html[data-pixel="1"] input, html[data-pixel="1"] select, html[data-pixel="1"] textarea, html[data-pixel="1"] summary, html[data-pixel="1"] .math-inline, html[data-pixel="1"] .math-block, html[data-pixel="1"] .cls-body {
    font-family: "OITUnifont", "Unifont", monospace !important;
    -webkit-font-smoothing: none;
  }
  :root {
    /* OEP 统一视觉体系：暖纸底 + 深森绿主色 + 柔边卡片（深色/都市之意由 applyTheme 动态覆写全部语义变量） */
    --bg: #f5f4ed;
    --bg-card: #fffef9;
    --bg-sub: #f7f7f1;
    --bg-hover: #e3eadc;
    --bg-prompt: #eff2e9;
    --bg-reply: #f7f6ef;
    --bg-badge: #eff0e9;
    --bg-pill: #e3eadc;
    --bg-pill-accent: #e3eadc;
    --border: #d8ded0;
    --border-strong: #829384;
    --text: #1f302b;
    --text-dim: #526459;
    --text-strong: #1f302b;
    --accent: #365344;
    --accent-fill: #243d33;
    --on-accent-fill: #fffdf3;
    --btn-bg: #fffef9;
    --btn-fg: #365344;
    --btn-border: #365344;
    --btn-primary-bg: #365344;
    --btn-primary-fg: #fffdf3;
    --btn-primary-border: #365344;
    --btn-primary-hover: #243d33;
    --header-bg: #243d33;
    --header-fg: #fffdf3;
    --header-divider: #b6ccae;
    --header-btn-bg: rgba(255,253,243,0.12);
    --header-btn-hover: rgba(255,253,243,0.22);
    --header-btn-border: rgba(255,253,243,0.38);
    --nav-active-fg: #243d33;
    --nav-code-fg: #4d6254;
    --pill-fg: #243d33;
    --pill-border: #c7d5c0;
    --math-fg: #1b362b;
    --math-bg: #eff2e9;
    --ok: #294c34;
    --ok-bg: #dcebdd;
    --ok-border: #9ec5a3;
    --warn: #72531c;
    --warn-bg: #f5ead2;
    --err: #882d21;
    --err-bg: #f8e4dc;
    --err-border: #e6baa8;
    --node-idle: #94a398;
    --node-done-bg: #2e7d4b;
    --node-done-fg: #fffdf3;
  }
  * { box-sizing: border-box; }
  html, body {
    margin: 0; padding: 0; width: 100%; height: 100%;
    overflow: hidden;
    background: var(--bg); color: var(--text);
    font-family: "Inter", "Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI", system-ui, sans-serif;
    font-size: 14px;
    user-select: none;
    -webkit-font-smoothing: antialiased;
  }
  .app { display: flex; flex-direction: column; width: 100%; height: 100%; padding: 0; gap: 0; }
  /* OEP 顶栏 */
  .site-header {
    background: var(--header-bg); color: var(--header-fg);
    border-bottom: 1px solid var(--border);
    padding: 0.72rem max(2.2vw, 1.25rem);
    display: flex; align-items: center; justify-content: space-between; gap: 12px;
    flex-shrink: 0;
  }
  .site-header-brand { display: flex; align-items: center; gap: 8px; font-size: 14.5px; }
  .site-header-brand strong { font-weight: 800; letter-spacing: .06em; }
  .site-header .divider { margin: 0 .2rem; color: var(--header-divider); }
  .site-header .header-btn {
    padding: 0.28rem 0.65rem; font-size: 12.5px;
    background: var(--header-btn-bg); color: var(--header-fg); border-color: var(--header-btn-border);
  }
  .site-header .header-btn:hover:not(:disabled) { background: var(--header-btn-hover); }
  .site-header-right { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
  /* OEP 双栏工作区：左侧固定导航 + 右侧内容区 */
  .workspace-shell {
    flex: 1; min-height: 0;
    display: grid; grid-template-columns: clamp(12rem, 17vw, 15rem) minmax(0, 1fr);
    grid-template-rows: minmax(0, 1fr); gap: clamp(1rem, 2vw, 2rem);
    width: min(100% - 2.2rem, 100rem);
    margin: 1.15rem auto 0;
    padding-bottom: 1.15rem;
  }
  .sidebar {
    min-width: 0; overflow-y: auto; padding-right: .75rem; border-right: 1px solid var(--border);
    display: flex; flex-direction: column; gap: 2px;
  }
  .tool-nav, #courseNavList { display: grid; gap: 2px; }
  .tool-nav { border-top:1px solid var(--border); margin-top:.6rem; padding-top:.4rem; }
  #courseSettings summary::after { content:"▸"; margin-left:auto; }
  #courseSettings[open] summary::after { content:"▾"; }
  #courseSettings button { padding-left:1.5rem; }
  .sidebar h2 {
    margin: 1rem 0 0.45rem; font-size: 0.92rem; font-weight: 700;
    color: var(--text-dim); letter-spacing: 0.02em;
  }
  .sidebar h2:first-child { margin-top: 0; }
  .nav-item {
    width: 100%; background: transparent; border: 1px solid transparent; color: var(--text);
    text-align: left; padding: 0.52rem 0.72rem; border-radius: 0.45rem;
    cursor: pointer; font-family: inherit; font-size: 13.5px;
    display: flex; align-items: center; gap: 0.55rem;
    transition: background .12s;
  }
  .nav-item:hover { background: var(--bg-hover); }
  .nav-item.active, .nav-item[aria-current="page"] {
    background: var(--bg-hover); color: var(--nav-active-fg); border-color: var(--border); font-weight: 650;
  }
  .nav-code { font-size: 0.76rem; color: var(--nav-code-fg); font-weight: 700; min-width: 2.1rem; }
  .nav-badge {
    margin-left: auto; font-size: 0.72rem; padding: 1px 6px; border-radius: 999px;
    background: var(--bg-badge); color: var(--text-dim); border: 1px solid var(--border);
  }
  .content-col {
    position: relative; min-width: 0; min-height: 0; display: flex; flex-direction: column; gap: 10px;
  }
  .topbar {
    display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap;
    border-bottom: 1px solid var(--border); padding-bottom: 12px; flex-shrink: 0;
  }
  .brand { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
  .brand-title { font-size: 1.5rem; font-weight: 780; letter-spacing: -0.015em; color: var(--text-strong); }
  .pill {
    font-size: 12px; padding: 3px 10px; border-radius: 999px;
    background: var(--bg-pill); border: 1px solid var(--border); color: var(--pill-fg);
    display: inline-flex; align-items: center; gap: 4px;
  }
  .pill-accent { color: var(--pill-fg); border-color: var(--pill-border); background: var(--bg-pill-accent); font-weight: 650; }
  .site-header .pill { background: var(--header-btn-bg); border-color: var(--header-btn-border); color: var(--header-fg); }
  .tabs {
    display: inline-flex; gap: 4px; flex-wrap: wrap;
    padding: 3px; border-radius: 0.6rem;
    background: var(--bg-sub); border: 1px solid var(--border);
  }
  .tab {
    background: transparent; border: 1px solid transparent; color: var(--text-dim);
    padding: 0.38rem 0.85rem; border-radius: 0.42rem; cursor: pointer; font-family: inherit; font-size: 13px;
    font-weight: 500; transition: background .14s, color .14s, border-color .14s;
  }
  .tab:hover { background: var(--bg-hover); color: var(--text); }
  .tab.active {
    background: var(--btn-primary-bg); border-color: var(--btn-primary-border);
    color: var(--btn-primary-fg); font-weight: 650;
  }
  .tab[hidden] { display: none !important; }
  .midi-bar { display: flex; align-items: center; gap: 6px; font-size: 12px; flex-wrap: wrap; }
  .dot { width: 8px; height: 8px; border-radius: 50%; background: var(--node-idle); display: inline-block; }
  .dot.on { background: var(--ok); box-shadow: 0 0 6px var(--ok); }
  .select, .input {
    background: var(--bg-card); color: var(--text); border: 1px solid var(--border-strong);
    border-radius: 0.35rem; padding: 0.38rem 0.55rem; font-family: inherit; font-size: 12.5px; outline: none;
  }
  .btn {
    appearance: none; border: 1px solid var(--btn-border); background: var(--btn-bg); color: var(--btn-fg);
    padding: 0.44rem 0.82rem; border-radius: 0.45rem; font-size: 12.5px; cursor: pointer; font-family: inherit;
    transition: border-color .12s, background .12s;
  }
  .btn:hover:not(:disabled) { background: var(--bg-hover); }
  .btn:disabled { opacity: 0.48; cursor: not-allowed; }
  .btn-primary { background: var(--btn-primary-bg); border-color: var(--btn-primary-border); color: var(--btn-primary-fg); font-weight: 600; }
  .btn-primary:hover:not(:disabled) { background: var(--btn-primary-hover); border-color: var(--btn-primary-border); }
  .btn-ok { background: var(--ok-bg); border-color: var(--ok-border); color: var(--ok); font-weight: 600; }
  .btn-err { background: var(--err-bg); border-color: var(--err-border); color: var(--err); font-weight: 600; }
  .main { flex: 1; min-height: 0; overflow-y: auto; padding-right: 6px; display: flex; flex-direction: column; gap: 14px; }
  .main { container-type: inline-size; scrollbar-gutter: stable; }
  .main > * { min-width: 0; flex-shrink: 0; }
  .main .card, .grid-2 > *, .card-hdr > *, .row > *, .midi-bar > * { min-width: 0; max-width: 100%; }
  .main .card-title, .main .dim { overflow-wrap: anywhere; }
  .main h2.brand-title { margin: 0; }
  .grid-2 { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; }
  .card {
    background: var(--bg-card); border: 1px solid var(--border); border-radius: 0.8rem;
    padding: 1.2rem 1.35rem; display: flex; flex-direction: column; gap: 12px;
    box-shadow: 0 1px 2px rgba(24, 36, 30, 0.04);
  }
  html[data-theme="dark"] .card { box-shadow: none; }
  .card-hdr { display: flex; align-items: flex-start; justify-content: space-between; gap: 10px; flex-wrap: wrap; }
  .card-title { font-size: 1.05rem; font-weight: 720; color: var(--text-strong); letter-spacing: -0.005em; }
  .btn-ghost {
    background: transparent; border-color: transparent; color: var(--text-dim); padding: 0.34rem 0.6rem;
  }
  .btn-ghost:hover:not(:disabled) { background: var(--bg-hover); color: var(--text); border-color: var(--border); }
  .btn-sm { padding: 0.28rem 0.68rem; font-size: 12px; border-radius: 0.38rem; }
  .dim { color: var(--text-dim); font-size: 13px; line-height: 1.6; }
  .hint-gray { color: var(--text-dim); font-size: 12px; opacity: 0.9; }
  .badge {
    display: inline-flex; align-items: center; padding: 2px 8px; border-radius: 999px;
    font-size: 11.5px; font-weight: 600; border: 1px solid var(--border); background: var(--bg-badge); color: var(--text-dim);
  }
  .badge-pass { color: var(--ok); border-color: var(--ok-border); background: var(--ok-bg); }
  .badge-excellent { color: var(--pill-fg); border-color: var(--pill-border); background: var(--bg-pill-accent); }
  .badge-fail { color: var(--err); border-color: var(--err-border); background: var(--err-bg); }
  .row { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
  .target-guide {
    width: min(900px, 92vw); max-height: 85vh; padding: 0 18px 16px;
    background: var(--bg-card); color: var(--text); border: 1px solid var(--border); border-radius: 14px;
  }
  .target-guide::backdrop { background: rgba(0,0,0,.35); }
  .target-guide form { position: sticky; top: 0; padding: 12px 0; background: var(--bg-card); border-bottom: 1px solid var(--border); }
  .target-columns { display: grid; grid-template-columns: repeat(auto-fit,minmax(min(320px,100%),1fr)); gap: 18px; }
  .target-columns h3 { margin: 12px 0 4px; color: var(--accent); }
  .target-columns section > div { padding: 8px 10px; line-height: 1.6; border-radius: 8px; }
  .target-columns [aria-current] { background: var(--bg-pill-accent); box-shadow: inset 3px 0 var(--accent); }
  .spacer { flex: 1; }
  .phase-bar { display: flex; gap: 6px; align-items: center; flex-wrap: wrap; }
  .phase-step {
    padding: 4px 10px; border-radius: 0.35rem; font-size: 12px;
    background: var(--bg-sub); border: 1px solid var(--border); color: var(--text-dim);
  }
  .phase-step.active { border-color: var(--accent); color: var(--pill-fg); background: var(--bg-pill-accent); font-weight: 600; }
  .phase-step.done { border-color: var(--ok-border); color: var(--ok); background: var(--ok-bg); }
  .staff-box {
    background: #ffffff; color: #111827; border-radius: 0.5rem; padding: 10px 14px;
    border: 1px solid var(--border); overflow-x: auto;
  }
  .piano-wrap {
    position: relative; height: 116px; background: var(--bg-sub); border: 1px solid var(--border);
    border-radius: 0.5rem; padding: 6px; display: flex; overflow: hidden;
  }
  .wk {
    flex: 1; height: 100%; background: #fffef9; border: 1px solid #94a398; border-radius: 0 0 4px 4px;
    position: relative; cursor: pointer; display: flex; align-items: flex-end; justify-content: center;
    padding-bottom: 4px; font-size: 10px; color: #47554d; transition: background .08s;
  }
  .wk:hover { background: #e3eadc; }
  .wk.active { background: #b6ccae; color: #1f302b; font-weight: 700; }
  .wk.ok { background: #86efac; color: #064e3b; }
  .wk.err { background: #fca5a5; color: #7f1d1d; }
  .bk {
    position: absolute; top: 6px; height: 62%; width: 2.3%; background: #1e2422;
    border: 1px solid #101413; border-radius: 0 0 3px 3px; z-index: 3; cursor: pointer;
    transform: translateX(-50%);
  }
  .bk:hover { background: #313b38; }
  .bk.active { background: #5a826c; }
  .bk.ok { background: #10b981; }
  .bk.err { background: #dc2626; }
  .bar-track { height: 8px; border-radius: 999px; background: var(--bg-sub); overflow: hidden; border: 1px solid var(--border); }
  .bar-fill { height: 100%; background: var(--accent); transition: width .25s; }
  .modal-bg {
    position: fixed; inset: 0; background: rgba(31,48,43,0.48); display: none;
    align-items: center; justify-content: center; z-index: 50; padding: 20px;
  }
  .modal-bg.open { display: flex; }
  .modal-card {
    background: var(--bg-card); border: 1px solid var(--border); border-radius: 0.7rem;
    width: min(560px, 100%); max-height: 85vh; overflow-y: auto; padding: 18px;
    display: flex; flex-direction: column; gap: 12px;
  }
  pre.report-pre {
    margin: 0; white-space: pre-wrap; font-family: inherit; font-size: 13px; line-height: 1.65;
    background: var(--bg-sub); border: 1px solid var(--border); border-radius: 0.45rem; padding: 10px 12px;
  }
  .subj-switch { display: none; }
  .textarea {
    width: 100%; background: var(--bg-card); color: var(--text); border: 1px solid var(--border-strong);
    border-radius: 0.35rem; padding: 9px 11px; font-family: inherit; font-size: 13.5px; line-height: 1.6;
    resize: vertical; outline: none; user-select: text; -webkit-user-select: text;
  }
  .textarea:focus, .input:focus, .select:focus { border-color: var(--accent); outline: 2px solid rgba(176,110,45,0.35); }
  html[data-theme="dark"] { color-scheme: dark; }
  select option { background: var(--bg-card); color: var(--text); }
  .input::placeholder, .textarea::placeholder { color: var(--text-dim); opacity: 0.85; }
  .input, input, textarea { user-select: text; -webkit-user-select: text; }
  .book-item {
    display: flex; align-items: center; justify-content: space-between; gap: 8px;
    padding: 8px 10px; border-radius: 0.45rem; border: 1px solid var(--border); background: var(--bg-sub);
    cursor: pointer; transition: border-color .12s, background .12s;
  }
  .book-item:hover { border-color: var(--accent); background: var(--bg-hover); }
  .book-item.active { border-color: var(--accent); background: var(--bg-hover); }
  .rec-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
  .rec-card {
    background: var(--bg-sub); border: 1px solid var(--border); border-radius: 0.45rem;
    padding: 10px 12px; display: flex; flex-direction: column; gap: 6px;
  }
  details.lit-details {
    background: var(--bg-sub); border: 1px solid var(--border); border-radius: 0.45rem; padding: 8px 10px;
  }
  details.lit-details summary { cursor: pointer; font-size: 13px; color: var(--pill-fg); font-weight: 650; }
  /* OEP 风格对话与配置组件 */
  .exchange-box { display: flex; flex-direction: column; gap: 8px; }
  .exchange-prompt {
    background: var(--bg-prompt); color: var(--text); border: 1px solid var(--border); border-radius: 0.4rem; padding: 0.75rem 0.9rem;
    white-space: pre-wrap; overflow-wrap: anywhere; line-height: 1.7; user-select: text;
  }
  .exchange-reply {
    background: var(--bg-reply); color: var(--text); border: 1px solid var(--border); border-radius: 0.4rem; padding: 0.75rem 0.9rem;
    white-space: pre-wrap; overflow-wrap: anywhere; line-height: 1.7; user-select: text;
  }
  .exchange-meta { font-size: 11.5px; color: var(--text-dim); margin-bottom: 4px; display: flex; gap: 8px; }
  .exchange-user-imgs { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 6px; }
  .exchange-user-imgs img {
    height: 76px; width: auto; max-width: 140px; object-fit: cover; border-radius: 6px;
    border: 1px solid var(--border); background: #fff; cursor: zoom-in; transition: transform .14s ease;
  }
  .exchange-user-imgs img:hover { transform: scale(1.03); }
  #teacherThread { position:relative; flex:1; min-height:0; display:flex; }
  #teacherMessages { min-width:0; }
  #teacherMessages .im-bubble { flex:none; }
  #teacherContext { padding:0 1rem .6rem; }
  #teacherOverlay .teacher-search { padding:8px 12px; border-bottom:1px solid var(--border); flex-wrap:wrap; }
  #teacherOverlay .teacher-composer { margin:0; border:0; border-top:1px solid var(--border); border-radius:0; max-height:42vh; overflow:auto; }
  #teacherOverlay.is-dragover .teacher-composer { outline:2px dashed var(--btn-primary-bg); outline-offset:-3px; }
  .teacher-composer {
    margin-top: 8px; display: flex; flex-direction: column; gap: 8px;
    padding: 10px; border: 1px solid var(--border); border-radius: 0.65rem;
    background: var(--bg-sub); transition: border-color .15s ease, background .15s ease;
  }
  .teacher-composer.is-dragover {
    border: 1.5px dashed var(--btn-primary-bg); background: var(--bg-hover);
  }
  .teacher-img-strip { display: flex; flex-wrap: wrap; gap: 8px; }
  .teacher-img-chip {
    position: relative; width: 60px; height: 60px; border-radius: 8px;
    overflow: visible; border: 1px solid var(--border); background: #fff;
  }
  .teacher-img-chip img {
    width: 100%; height: 100%; object-fit: cover; border-radius: 7px; cursor: zoom-in; display: block;
  }
  .teacher-img-del {
    position: absolute; top: -6px; right: -6px; width: 18px; height: 18px;
    border-radius: 50%; border: 1px solid var(--border); background: var(--bg-card);
    color: var(--text); font-size: 11px; line-height: 1; cursor: pointer;
    display: flex; align-items: center; justify-content: center; padding: 0;
    box-shadow: 0 2px 6px rgba(0,0,0,0.12);
  }
  .teacher-img-del:hover { background: var(--err-bg); color: var(--err); border-color: var(--err-border); }
  .teacher-scroll-fab {
    position: absolute; right: 22px; bottom: 18px; z-index: 30;
    display: inline-flex; align-items: center; gap: 6px;
    padding: 7px 14px; border-radius: 999px;
    background: color-mix(in srgb, var(--bg-card) 92%, var(--btn-primary-bg) 8%);
    border: 1px solid var(--border-strong);
    color: var(--text-strong); font-family: inherit; font-size: 12.5px; font-weight: 600;
    cursor: pointer; backdrop-filter: blur(10px);
    box-shadow: 0 6px 18px rgba(24, 42, 34, 0.14);
    opacity: 0; transform: translateY(10px) scale(0.95); pointer-events: none;
    transition: opacity .18s ease, transform .18s ease, border-color .15s ease, box-shadow .15s ease;
  }
  .teacher-scroll-fab.is-visible {
    opacity: 1; transform: translateY(0) scale(1); pointer-events: auto;
  }
  .teacher-scroll-fab:hover {
    transform: translateY(-2px) scale(1.01);
    border-color: var(--btn-primary-bg);
    box-shadow: 0 8px 22px rgba(24, 42, 34, 0.2);
  }
  .teacher-scroll-fab.has-unread {
    border-color: var(--btn-primary-bg);
    color: var(--btn-primary-bg);
  }
  .teacher-scroll-dot {
    width: 7px; height: 7px; border-radius: 50%; background: var(--btn-primary-bg);
    display: none; flex-shrink: 0;
  }
  .teacher-scroll-fab.has-unread .teacher-scroll-dot { display: inline-block; }
  .err-banner {
    color: var(--err); background: var(--err-bg); border: 1px solid var(--err-border);
    border-radius: 0.45rem; padding: 0.65rem 0.85rem; font-size: 13px;
  }
  .ok-banner {
    color: var(--ok); background: var(--ok-bg); border: 1px solid var(--ok-border);
    border-radius: 0.45rem; padding: 0.65rem 0.85rem; font-size: 13px;
  }
  .oep-frame {
    width: 100%; height: 68vh; min-height: 460px; border: 1px solid var(--border);
    border-radius: 0.55rem; background: var(--bg);
  }
  /* 沉浸式覆盖工作区 */
  .immersive-overlay {
    position: fixed; inset: 0; z-index: 40;
    background: var(--bg); color: var(--text);
    display: flex; flex-direction: column; overflow: auto;
  }
  .immersive-overlay > .err-banner { flex:none; max-height:4rem; overflow:auto; overflow-wrap:anywhere; }
  .immersive-overlay > .im-convert-box { flex:none; }
  .im-options { flex:none; max-height:30vh; overflow:auto; border-bottom:1px solid var(--border); }
  .im-options summary, .im-feedback summary { cursor:pointer; padding:.4rem .8rem; font-size:13px; }
  .im-options .row { padding:.4rem .8rem; flex-wrap:wrap; }
  .im-feedback { margin:.4rem 0; }
  .immersive-header {
    background: var(--header-bg); color: var(--header-fg);
    border-bottom: 1px solid var(--border);
    padding: 0.65rem 1.1rem; display: flex; align-items: center; gap: 10px; flex-wrap: wrap;
    flex-shrink: 0;
  }
  .immersive-header .btn { border-color: var(--header-btn-border); background: var(--header-btn-bg); color: var(--header-fg); }
  .immersive-header .btn:hover:not(:disabled) { background: var(--header-btn-hover); }
  .immersive-header .btn-primary { background: var(--btn-primary-bg); color: var(--btn-primary-fg); border-color: var(--btn-primary-border); }
  .immersive-header .btn-ok { background: var(--ok-bg); color: var(--ok); border-color: var(--ok-border); }
  .immersive-split {
    flex: 1; min-height: 0; display: grid; grid-template-columns: minmax(18rem, 36%) minmax(0, 1fr);
    gap: 14px; padding: 14px; overflow: hidden;
  }
  /* 极矮窗口由覆盖层整体滚动；普通窗口仅题面、消息、工具及答案各自滚动。 */
  .immersive-stack {
    flex:1; min-height:340px; display:flex; flex-direction:column;
    padding:10px; max-width:114rem; width:100%; margin:0 auto;
  }
  .immersive-stack .im-question {
    flex:none; min-width:0; height:clamp(100px,var(--question-height,48%),calc(100% - 216px));
    overflow:auto; overflow-wrap:anywhere; scrollbar-gutter:stable; user-select:text;
  }
  .im-question > *, .im-messages > * { flex:none; min-width:0; }
  .im-question .im-choices { grid-template-columns:minmax(0,1fr); }
  .im-question .q-diagram svg { display:block; margin-inline:auto; }
  .q-media-list { display:flex; flex-wrap:wrap; justify-content:center; gap:10px; margin:8px 0; }
  .q-media-list figure { margin:0; min-width:0; max-width:100%; }
  .q-media-list img { display:block; margin:auto; width:auto; height:auto; max-width:100%; max-height:clamp(240px,54vh,660px);
    border-radius:8px; border:1px solid var(--border); background:#fff; cursor:zoom-in; }
  .im-divider { flex:0 0 14px; display:grid; place-items:center; cursor:ns-resize;
    touch-action:none; user-select:none; outline-offset:-2px; }
  .im-divider::before { content:''; width:48px; height:4px; border-radius:8px; background:var(--border-strong); }
  .im-divider:is(:hover,:active,:focus-visible)::before { background:var(--accent); }
  @media (min-width:980px) {
    .immersive-stack { flex-direction:row; min-height:222px; }
    .immersive-stack .im-question { height:auto; width:clamp(340px,var(--question-width,54%),calc(100% - 394px)); }
    #imQuestionResizer { cursor:ew-resize; }
    #imQuestionResizer::before { width:4px; height:48px; }
  }
  .im-chat-col {
    min-height:202px; min-width:0; display: flex; flex-direction: column;
    background: var(--bg-card); border: 1px solid var(--border); border-radius: 0.7rem;
    overflow: hidden;
  }
  .im-composer { flex:none; display:flex; flex-direction:column; gap:6px; min-height:108px;
    max-height:calc(100% - 78px); padding:0 10px 8px; background:var(--bg-card); }
  .im-tools { flex:0 1 auto; min-height:30px; max-height:24vh; overflow:auto; }
  .im-tools > * + * { margin-top:6px; }
  .im-answer { display:flex; align-items:stretch; gap:8px; flex:1 1 var(--answer-height,64px); min-height:64px; }
  .im-answer .textarea { flex:1; min-width:0; min-height:0; margin:0; resize:none; overflow-y:auto; }
  .im-answer > div { width:min(154px,48%); justify-content:flex-end; }
  .im-messages {
    flex: 1; min-height: 0; overflow-y: auto; padding: 14px;
    display: flex; flex-direction: column; gap: 10px;
  }
  .im-bubble {
    max-width: 86%; padding: 0.72rem 0.95rem; border-radius: 0.7rem;
    line-height: 1.7; overflow-wrap: anywhere; user-select: text;
  }
  .im-bubble.user { align-self: flex-end; background: var(--btn-primary-bg); color: var(--btn-primary-fg); border: 1px solid var(--btn-primary-border); border-bottom-right-radius: 0.2rem; }
  .im-bubble.ai { align-self: flex-start; background: var(--bg-reply); border: 1px solid var(--border); color: var(--text); border-bottom-left-radius: 0.2rem; }
  .im-input-bar {
    border-top: 1px solid var(--border); padding: 10px 12px; background: var(--bg-sub);
    display: flex; gap: 8px; align-items: flex-end; flex-shrink: 0;
  }
  .math-inline { font-family: "Cambria Math", "Times New Roman", serif; font-size: 1.04em; color: var(--math-fg); padding: 0 2px; }
  .math-block {
    font-family: "Cambria Math", "Times New Roman", serif; font-size: 1.08em; color: var(--math-fg);
    background: var(--math-bg); border-left: 3px solid var(--accent); padding: 8px 12px; margin: 6px 0; border-radius: 4px;
    overflow-x: auto; max-width: 100%;
  }
  .im-bubble.user .math-inline { color: var(--btn-primary-fg); }
  .im-bubble.user .math-block {
    color: var(--btn-primary-fg); background: rgba(255, 255, 255, 0.08); border-left-color: var(--btn-primary-fg);
  }
  .math-frac { display: inline-flex; flex-direction: column; align-items: center; vertical-align: middle; margin: 0 2px; line-height: 1.15; font-size: 0.92em; }
  .math-frac .math-num { border-bottom: 1px solid currentColor; padding: 0 3px 1px; }
  .math-frac .math-den { padding: 1px 3px 0; }
  .math-sqrt { display: inline-flex; align-items: stretch; vertical-align: middle; margin: 0 1px; }
  .math-root-n { font-size: 0.65em; line-height: 1; align-self: flex-start; margin-right: -2px; padding-top: 1px; }
  .math-rad { font-size: 1.08em; line-height: 1; padding-right: 1px; }
  .math-rad-body { border-top: 1px solid currentColor; padding: 0 3px 0 2px; display: inline-block; }
  .math-subsup { display: inline-flex; flex-direction: column; align-items: flex-start; vertical-align: middle; line-height: 1.05; font-size: 0.72em; margin: 0 1px; }
  .math-over { display: inline-flex; flex-direction: column; align-items: center; vertical-align: middle; line-height: 1.05; margin: 0 1px; }
  .math-over > :first-child { font-size: 0.72em; }
  .math-under { display: inline-flex; flex-direction: column; align-items: center; vertical-align: middle; line-height: 1.05; margin: 0 1px; }
  .math-under > :last-child { font-size: 0.72em; }
  .math-boxed { display: inline-block; border: 1px solid currentColor; padding: 1px 5px; border-radius: 2px; margin: 0 2px; }
  .math-cancel { text-decoration: line-through; }
  .math-cases { display: inline-flex; align-items: center; vertical-align: middle; gap: 3px; margin: 2px 2px; }
  .math-brace { font-size: 1.9em; line-height: 1; font-weight: 300; transform: scaleY(1.15); }
  .math-matrix { display: inline-flex; align-items: center; vertical-align: middle; gap: 2px; margin: 2px 3px; }
  .math-delim { font-size: 1.55em; line-height: 1; font-weight: 300; }
  .math-aligned, .math-gathered { display: inline-table; border-collapse: collapse; vertical-align: middle; margin: 2px 0; }
  .math-table { display: inline-table; border-collapse: collapse; vertical-align: middle; }
  .math-table tr, .math-aligned tr, .math-gathered tr { border: none; }
  .math-cell { padding: 1px 6px; text-align: left; vertical-align: middle; white-space: nowrap; }
  .math-matrix .math-cell { text-align: center; padding: 1px 5px; }
  .math-gathered .math-cell { text-align: center; }
  .math-op { font-style: normal; margin: 0 2px; }
  .math-rm { font-style: normal; font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif; }
  .math-bf { font-weight: 700; font-style: normal; }
  .math-it { font-style: italic; }
  .math-cal { font-family: "Segoe Script", "Brush Script MT", cursive, serif; }
  .math-bb { font-weight: 600; font-style: normal; }
  .math-tt { font-family: Consolas, "Courier New", monospace; font-size: 0.92em; }
  /* 连续微课轨道与沉浸课堂侧栏 */
  .mod-prog-tag {
    display: inline-block; margin-left: 4px; padding: 0 5px; border-radius: 999px;
    font-size: 10.5px; background: var(--bg-badge); color: inherit; opacity: 0.9;
  }
  .btn-primary .mod-prog-tag { background: rgba(255,255,255,0.16); color: var(--btn-primary-fg); }
  .lesson-resume-bar {
    display: flex; align-items: center; gap: 12px; flex-wrap: wrap;
    padding: 12px 14px; border-radius: 0.6rem;
    background: var(--bg-sub); border: 1px solid var(--border-strong);
  }
  .lesson-studio .studio-quote { white-space: pre-wrap; padding: 12px; background: var(--bg-sub); border-radius: 8px; }
  .lesson-studio textarea, .lesson-studio select { display: block; width: 100%; margin-top: 6px; }
  .lesson-studio summary { cursor: pointer; color: var(--accent); }
  .lesson-track {
    position: relative; display: flex; flex-direction: column; gap: 10px;
    padding-left: 24px; margin-top: 4px;
  }
  .lesson-track::before {
    content: ""; position: absolute; left: 8px; top: 18px; bottom: 18px;
    width: 2px; background: var(--border);
  }
  .lesson-item {
    position: relative; padding: 12px 14px; border-radius: 0.65rem;
    border: 1px solid var(--border); background: var(--bg-card);
    display: flex; flex-direction: column; gap: 8px; transition: border-color .15s, background .15s;
  }
  .lesson-item:hover { border-color: var(--border-strong); }
  .lesson-item.active { border-color: var(--accent); background: var(--bg-prompt); }
  .lesson-item.done { border-color: var(--ok-border); background: var(--bg-sub); }
  .lesson-item.done .lesson-title-text { color: var(--text-dim); }
  .lesson-row-top {
    display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap;
  }
  .lesson-row-main {
    display: flex; align-items: center; gap: 7px; flex-wrap: wrap; flex: 1; min-width: 210px;
  }
  .lesson-title-text { font-size: 14px; font-weight: 680; color: var(--text-strong); line-height: 1.4; }
  .lesson-row-actions { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; flex-shrink: 0; }
  .lesson-index-tag { font-size: 12px; font-weight: 700; color: var(--text-dim); font-variant-numeric: tabular-nums; }
  .lesson-meta-toggles { display: flex; flex-direction: column; gap: 6px; }
  .lesson-node {
    position: absolute; left: -23px; top: 17px; width: 15px; height: 15px;
    border-radius: 50%; border: 2px solid var(--node-idle); background: var(--bg-card);
    display: flex; align-items: center; justify-content: center; font-size: 9px; font-weight: 700;
  }
  .lesson-item.active .lesson-node { border-color: var(--btn-primary-border); background: var(--btn-primary-bg); color: var(--btn-primary-fg); }
  .lesson-item.done .lesson-node { border-color: var(--node-done-bg); background: var(--node-done-bg); color: var(--node-done-fg); }
  /* 高考分标签页专用组件（与素养页保持统一的留白与单焦节奏） */
  .gk-hero {
    display: flex; align-items: center; justify-content: space-between; gap: 16px; flex-wrap: wrap;
    padding: 1.25rem 1.4rem; border-radius: 0.85rem;
    background: var(--bg-card); border: 1px solid var(--border);
    box-shadow: inset 4px 0 0 var(--accent);
  }
  .gk-hero-info { flex: 1; min-width: 240px; display: flex; flex-direction: column; gap: 6px; }
  .gk-hero-title { font-size: 1.22rem; font-weight: 780; color: var(--text-strong); letter-spacing: -0.01em; }
  .gk-hero-actions { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
  .gk-action-card { justify-content: space-between; min-height: 152px; }
  .gk-action-card .gk-card-foot { margin-top: auto; padding-top: 4px; display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
  .gk-notice-strip {
    display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap;
    padding: 10px 14px; border-radius: 0.7rem;
    background: var(--bg-sub); border: 1px solid var(--border);
  }
  .gk-notice-strip.is-due { border-color: var(--accent); background: var(--bg-prompt); }
  .gk-stat-grid {
    display: grid; gap: 12px; grid-template-columns: repeat(auto-fit, minmax(min(100%, 10rem), 1fr));
  }
  .gk-stat-card {
    padding: 14px 16px; border-radius: 0.75rem;
    background: var(--bg-card); border: 1px solid var(--border);
    display: flex; flex-direction: column; gap: 4px;
  }
  .gk-stat-label { font-size: 12px; color: var(--text-dim); font-weight: 600; }
  .gk-stat-val { font-size: 1.45rem; font-weight: 800; color: var(--text-strong); font-variant-numeric: tabular-nums; line-height: 1.2; }
  .gk-stat-val.is-accent { color: var(--accent); }
  .gk-mod-grid {
    display: grid; gap: 8px; grid-template-columns: repeat(auto-fill, minmax(min(100%, 11.5rem), 1fr));
  }
  .gk-mod-card {
    appearance: none; font-family: inherit; text-align: left; cursor: pointer;
    padding: 10px 12px; border-radius: 0.65rem;
    border: 1px solid var(--border); background: var(--bg-sub); color: var(--text);
    display: flex; flex-direction: column; gap: 6px;
    transition: border-color .14s, background .14s;
  }
  .gk-mod-card:hover { border-color: var(--border-strong); background: var(--bg-hover); }
  .gk-mod-card.active {
    border-color: var(--btn-primary-border); background: var(--btn-primary-bg); color: var(--btn-primary-fg);
  }
  .gk-mod-card-top { display: flex; align-items: center; justify-content: space-between; gap: 6px; width: 100%; }
  .gk-mod-code { font-size: 11.5px; font-weight: 800; letter-spacing: .04em; opacity: .82; }
  .gk-mod-name { font-size: 13px; font-weight: 650; line-height: 1.35; overflow-wrap: anywhere; }
  .gk-mod-prog { height: 4px; width: 100%; border-radius: 999px; background: rgba(128,128,128,0.18); overflow: hidden; margin-top: auto; }
  .gk-mod-card.active .gk-mod-prog { background: rgba(255,255,255,0.22); }
  .gk-mod-prog > span { display: block; height: 100%; border-radius: 999px; background: var(--accent); }
  .gk-mod-card.active .gk-mod-prog > span { background: currentColor; }
  .gk-ctrl-bar {
    display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap;
    padding: 10px 12px; border-radius: 0.65rem;
    background: var(--bg-sub); border: 1px solid var(--border);
  }
  .gk-ctrl-group { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
  .gk-wb-item {
    padding: 11px 13px; border-radius: 0.65rem;
    background: var(--bg-sub); border: 1px solid var(--border);
    display: flex; flex-direction: column; gap: 8px;
  }
  .gk-wb-item.is-due { border-color: var(--accent); background: var(--bg-prompt); }
  .gk-empty {
    padding: 28px 16px; text-align: center; border-radius: 0.65rem;
    background: var(--bg-sub); border: 1px dashed var(--border-strong);
    color: var(--text-dim); font-size: 13px; line-height: 1.6;
  }
  .gk-slider-pill {
    display: inline-flex; align-items: center; gap: 8px; flex-wrap: wrap;
    padding: 4px 11px; border-radius: 999px;
    background: var(--bg-card); border: 1px solid var(--border); font-size: 12px; color: var(--text);
  }
  .gk-slider-pill label { display: inline-flex; align-items: center; gap: 5px; }
  .gk-slider-pill input[type="range"] { width: 68px; accent-color: var(--accent); }
  .gk-details-inline {
    background: var(--bg-sub); border: 1px solid var(--border); border-radius: 0.5rem;
    padding: 7px 10px; font-size: 12.5px;
  }
  .gk-details-inline summary { cursor: pointer; font-weight: 600; color: var(--pill-fg); }
  .gk-details-body { margin-top: 6px; line-height: 1.65; display: flex; flex-direction: column; gap: 5px; }
  .gk-filter-row { display: inline-flex; gap: 4px; padding: 2px; border-radius: 0.45rem; background: var(--bg-sub); border: 1px solid var(--border); }
  .gk-filter-btn {
    appearance: none; border: 0; background: transparent; color: var(--text-dim);
    padding: 4px 10px; border-radius: 0.35rem; font-family: inherit; font-size: 12px; cursor: pointer;
  }
  .gk-filter-btn.active { background: var(--btn-primary-bg); color: var(--btn-primary-fg); font-weight: 600; }
  .lesson-rail { display: flex; flex-direction: column; gap: 4px; margin-bottom: 10px; }
  .lesson-rail-item {
    display: flex; align-items: center; gap: 6px; padding: 5px 8px; border-radius: 0.4rem;
    border: 1px solid var(--border); background: var(--bg-sub); color: var(--text);
    cursor: pointer; font-size: 12px; text-align: left; font-family: inherit;
  }
  .lesson-rail-item:hover { background: var(--bg-hover); border-color: var(--border-strong); }
  .lesson-rail-item.current { background: var(--btn-primary-bg); border-color: var(--btn-primary-border); color: var(--btn-primary-fg); font-weight: 600; }
  .lesson-rail-item.done:not(.current) { border-color: var(--ok-border); }
  .lesson-note-box {
    margin-top: 10px; padding-top: 10px; border-top: 1px solid var(--border);
    display: flex; flex-direction: column; gap: 6px;
  }
  .overview-grid, .cls-grid {
    display: grid; gap: 12px; grid-template-columns: repeat(auto-fit, minmax(min(100%, 19rem), 1fr));
  }
  .overview-course { gap: 1rem; }
  .overview-course .btn { margin-top: auto; }
  .overview-course.is-current { border-color: var(--accent); background: var(--bg-prompt); }
  .cls-grid { grid-template-columns: repeat(auto-fit, minmax(min(100%, 13rem), 1fr)); gap: 8px; }
  .cls-pick { text-align: left; display: grid; gap: .4rem; padding: .75rem 1rem; overflow-wrap: anywhere; }
  .cls-pick:not(.btn-primary) { border-color: var(--border); background: var(--bg-sub); }
  .cls-pick:not(.btn-primary):hover:not(:disabled) { border-color: var(--accent); background: var(--bg-hover); }
  .cls-pick strong { font-size: 1.05rem; }
  .cls-workspace { display: grid; grid-template-columns: minmax(0, 1.75fr) minmax(20rem, 1fr); align-items: start; gap: 12px; }
  .cls-article { padding: clamp(1.2rem, 3vw, 2.5rem); overflow-wrap: anywhere; user-select: text; }
  .cls-article h2 { margin: 0; font-size: 1.5rem; }
  .cls-source { color: var(--text-dim); border-bottom: 1px solid var(--border); padding-bottom: 1rem; }
  .cls-source-link { color: var(--accent); text-decoration: underline; text-underline-offset: 2px; overflow-wrap: anywhere; }
  .cls-body { font: 1.25rem/2.1 "Songti SC", "SimSun", serif; letter-spacing: .025em; }
  .cls-body p { text-indent: 2em; margin: .55em 0; }
  .cls-term {
    appearance: none; border: none; padding: 0; background: none; cursor: pointer; color: inherit;
    font: inherit; letter-spacing: inherit; text-decoration: underline dashed var(--accent); text-underline-offset: .3em;
  }
  .cls-term:hover, .cls-term[aria-pressed=true] { background: var(--bg-hover); color: var(--nav-active-fg); }
  .cls-note { position: sticky; bottom: .5rem; background: var(--bg-prompt); border: 1px solid var(--border);
    border-left: 3px solid var(--accent); border-radius: .5rem; padding: .85rem; line-height: 1.7; max-height: 35vh; overflow-y: auto; }
  .cls-discussion { position: sticky; top: 0; }
  .cls-discussion .exchange-box { max-height: 36vh; overflow-y: auto; overflow-wrap: anywhere; }
  @container (max-width: 54rem) {
    .main .grid-2, .main .rec-grid, .cls-workspace { grid-template-columns: minmax(0, 1fr); }
    .cls-discussion { position: static; }
  }
  /* 学习报告与统一训练 */
  .rpt-topbar { display: flex; flex-direction: column; gap: 8px; margin-bottom: 10px; }
  .rpt-filter-row { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
  .rpt-seg-group { display: inline-flex; gap: 4px; flex-wrap: wrap; }
  .rpt-seg-btn { padding: 0.34rem 0.72rem; font-size: 12.5px; }
  .rpt-tabs { margin-top: 2px; }
  .rpt-notice-banner {
    padding: 8px 12px; border-radius: 0.45rem; border: 1px solid var(--ok-border);
    background: var(--ok-bg); color: var(--ok); font-size: 13px; margin-bottom: 8px;
  }
  .rpt-metric-grid {
    display: grid; gap: 10px; grid-template-columns: repeat(auto-fit, minmax(min(100%, 11.5rem), 1fr));
    margin-bottom: 10px;
  }
  .rpt-metric-card { gap: 4px; padding: 14px 16px; }
  .rpt-metric-label { font-size: 12.5px; color: var(--text-dim); font-weight: 600; }
  .rpt-metric-val { font-size: 1.55rem; font-weight: 800; color: var(--text-strong); line-height: 1.25; }
  .rpt-metric-val.is-warn { color: var(--warn); font-size: 1.25rem; }
  .rpt-metric-val.is-dim { color: var(--text-dim); font-size: 1.2rem; }
  .rpt-metric-sub { font-size: 12px; color: var(--text-dim); }
  .rpt-secondary-bar {
    display: flex; align-items: center; gap: 14px; flex-wrap: wrap;
    padding: 10px 14px; margin-bottom: 10px; font-size: 13px;
  }
  .rpt-bar-list { display: flex; flex-direction: column; gap: 8px; margin-top: 6px; }
  .rpt-bar-row {
    appearance: none; border: 1px solid transparent; background: transparent; color: var(--text);
    width: 100%; display: grid; grid-template-columns: 5.5rem minmax(0, 1fr) 4.8rem;
    align-items: center; gap: 8px; padding: 5px 6px; border-radius: 0.4rem;
    cursor: pointer; font-family: inherit; font-size: 13px; text-align: left;
  }
  .rpt-bar-row:hover { background: var(--bg-hover); border-color: var(--border); }
  .rpt-bar-name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .rpt-bar-track { height: 10px; border-radius: 999px; background: var(--bg-sub); border: 1px solid var(--border); overflow: hidden; }
  .rpt-bar-fill { display: block; height: 100%; border-radius: 999px; background: var(--border-strong); }
  .rpt-bar-fill.is-accent { background: var(--accent); }
  .rpt-bar-val { text-align: right; color: var(--text-dim); font-variant-numeric: tabular-nums; }
  .rpt-daily-chart {
    display: flex; align-items: flex-end; gap: 8px; height: 150px; padding: 10px 4px 0; overflow-x: auto;
  }
  .rpt-daily-col {
    appearance: none; border: 1px solid transparent; background: transparent; color: var(--text);
    flex: 1 0 36px; height: 100%; display: flex; flex-direction: column; align-items: center;
    justify-content: flex-end; gap: 4px; padding: 4px 2px; border-radius: 0.4rem; cursor: pointer; font-family: inherit;
  }
  .rpt-daily-col:hover { background: var(--bg-hover); }
  .rpt-daily-num { font-size: 11px; color: var(--text-dim); font-variant-numeric: tabular-nums; }
  .rpt-daily-bar-wrap { width: 100%; flex: 1; display: flex; align-items: flex-end; justify-content: center; }
  .rpt-daily-bar { width: 68%; min-height: 4px; border-radius: 4px 4px 0 0; background: var(--accent); }
  .rpt-daily-day { font-size: 11px; color: var(--text-dim); }
  .rpt-cause-list { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 6px; }
  .rpt-cause-item {
    appearance: none; border: 1px solid var(--border); background: var(--bg-sub); color: var(--text);
    display: inline-flex; align-items: center; gap: 8px; padding: 6px 10px; border-radius: 0.45rem;
    cursor: pointer; font-family: inherit; font-size: 13px;
  }
  .rpt-cause-item:hover { background: var(--bg-hover); border-color: var(--border-strong); }
  .rpt-pill-ok { background: var(--ok-bg); color: var(--ok); border-color: var(--ok-border); }
  .rpt-pill-warn { background: var(--warn-bg); color: var(--warn); border-color: #d9be83; }
  .rpt-pill-err { background: var(--err-bg); color: var(--err); border-color: var(--err-border); }
  .rpt-text-err { color: var(--err); }
  .rpt-kv-row { display: flex; flex-wrap: wrap; gap: 12px; font-size: 12.5px; color: var(--text-dim); }
  .rpt-subject-card { text-align: left; cursor: pointer; font-family: inherit; gap: 8px; }
  .rpt-subject-card:hover { border-color: var(--accent); background: var(--bg-hover); }
  .rpt-profile-bar { padding: 10px 14px; margin-bottom: 10px; }
  .rpt-chk { display: inline-flex; align-items: center; gap: 5px; font-size: 13px; cursor: pointer; user-select: none; }
  .rpt-radar-card { align-items: center; }
  .rpt-radar-svg { display: block; margin: 0 auto; }
  .rpt-legend { display: flex; flex-wrap: wrap; justify-content: center; gap: 14px; font-size: 12px; color: var(--text-dim); }
  .rpt-legend span { display: inline-flex; align-items: center; gap: 6px; }
  .rpt-leg-solid { width: 18px; height: 2.5px; background: var(--accent); display: inline-block; }
  .rpt-leg-dash-grey { width: 18px; height: 0; border-top: 2px dashed #829384; display: inline-block; }
  .rpt-leg-dash-gold { width: 18px; height: 0; border-top: 2px dashed #b8891f; display: inline-block; }
  .rpt-dim-grid { display: grid; gap: 8px; grid-template-columns: repeat(auto-fit, minmax(min(100%, 11rem), 1fr)); }
  .rpt-dim-card, .rpt-dim-row {
    appearance: none; border: 1px solid var(--border); background: var(--bg-sub); color: var(--text);
    padding: 10px 12px; border-radius: 0.45rem; cursor: pointer; font-family: inherit; text-align: left;
    display: flex; flex-direction: column; gap: 6px;
  }
  .rpt-dim-row { flex-direction: row; align-items: center; justify-content: space-between; gap: 10px; }
  .rpt-dim-list { display: flex; flex-direction: column; gap: 6px; }
  .rpt-dim-card:hover, .rpt-dim-row:hover { background: var(--bg-hover); border-color: var(--border-strong); }
  .rpt-dim-card.is-selected, .rpt-dim-row.is-selected { border-color: var(--accent); background: var(--bg-prompt); }
  .rpt-dim-level { font-size: 1.25rem; font-weight: 700; color: var(--text-strong); }
  .rpt-sub-ab {
    border: 1px solid var(--border); background: var(--bg-sub); border-radius: 0.45rem;
    padding: 10px 12px; display: flex; flex-direction: column; gap: 6px; margin-bottom: 8px;
  }
  .rpt-crit-line { font-size: 12.5px; line-height: 1.5; padding: 2px 0; }
  .rpt-preview-box {
    display: flex; flex-wrap: wrap; gap: 14px; padding: 10px 12px; border-radius: 0.45rem;
    background: var(--bg-sub); border: 1px solid var(--border); font-size: 13px;
  }
  .rpt-commentary-grid { display: grid; gap: 10px; grid-template-columns: repeat(auto-fit, minmax(min(100%, 15rem), 1fr)); }
  .rpt-c-block {
    padding: 10px 12px; border-radius: 0.45rem; background: var(--bg-sub); border: 1px solid var(--border);
    line-height: 1.65; user-select: text;
  }
  .rpt-c-block h4 { margin: 0 0 6px; font-size: 13.5px; color: var(--accent); }
  .rpt-cite-btn { padding: 2px 7px; font-size: 11.5px; }
  .rpt-history-card { gap: 8px; margin-bottom: 10px; }
  .rpt-history-card.is-selected { border-color: var(--accent); background: var(--bg-prompt); }
  .rpt-history-preview { font-size: 13px; color: var(--text-dim); line-height: 1.55; user-select: text; }
  .rpt-compare-panel { margin-bottom: 10px; border-color: var(--accent); }
  .rpt-mini-stat {
    padding: 10px 12px; border-radius: 0.45rem; background: var(--bg-sub); border: 1px solid var(--border);
    display: flex; flex-direction: column; gap: 2px; font-size: 12.5px; color: var(--text-dim);
  }
  .rpt-mini-stat strong { font-size: 1.15rem; color: var(--text-strong); }
  .rpt-drawer-bg, .rpt-modal-bg {
    position: fixed; inset: 0; z-index: 9800; background: rgba(15, 24, 20, 0.45);
    display: flex; align-items: center; justify-content: center; padding: 20px;
  }
  .rpt-drawer-bg { justify-content: flex-end; padding: 0; }
  .rpt-drawer {
    width: min(560px, 95vw); height: 100%; background: var(--bg-card); border-left: 1px solid var(--border);
    padding: 18px; display: flex; flex-direction: column; gap: 10px; overflow-y: auto;
  }
  .rpt-drawer-body { display: flex; flex-direction: column; gap: 8px; }
  .rpt-ev-row {
    border: 1px solid var(--border); border-radius: 0.45rem; padding: 10px 12px;
    background: var(--bg-sub); display: flex; flex-direction: column; gap: 6px;
  }
  .rpt-ev-row.is-voided { opacity: 0.6; }
  .rpt-ev-text { font-size: 12.5px; line-height: 1.5; user-select: text; }
  .rpt-regrade-form {
    border-top: 1px solid var(--border); padding-top: 8px; display: flex; flex-direction: column; gap: 6px;
  }
  .rpt-field { display: flex; flex-direction: column; gap: 4px; font-size: 12.5px; color: var(--text-dim); }
  .im-unified-bar {
    display: flex; align-items: center; gap: 8px; flex-wrap: wrap;
    padding: 6px 12px; border-bottom: 1px solid var(--border); background: var(--bg-sub); font-size: 12.5px;
  }
  .im-mode-badge {
    padding: 2px 8px; border-radius: 999px; font-size: 12px; font-weight: 700;
    border: 1px solid var(--border-strong); background: var(--bg-pill); color: var(--pill-fg);
  }
  .im-mode-badge.is-indep { background: var(--bg-prompt); border-color: var(--accent); color: var(--accent); }
  .im-mode-badge.is-practice { background: var(--ok-bg); border-color: var(--ok-border); color: var(--ok); }
  .im-mode-badge.is-review { background: var(--warn-bg); border-color: #d9be83; color: var(--warn); }
  .im-convert-box {
    margin: 8px 12px 0; padding: 10px 12px; border-radius: 0.45rem;
    border: 1px solid #d9be83; background: var(--warn-bg); color: var(--warn);
    display: flex; flex-direction: column; gap: 8px; font-size: 13px;
  }
  /* 传图为主作答区（AnswerComposer）与批注对比 */
  .ac-wrap { display: flex; flex-direction: column; gap: 8px; margin-top: 8px; }
  .ac-dropzone {
    border: 1.5px dashed var(--border-strong); border-radius: 0.65rem;
    background: var(--bg-sub); padding: 14px 12px; min-height: 92px;
    display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 8px;
    transition: border-color .15s, background .15s; cursor: pointer;
  }
  .ac-dropzone.is-drag { border-color: var(--accent); background: var(--bg-hover); }
  .ac-dropzone.has-pages { align-items: stretch; padding: 10px; cursor: default; }
  .ac-drop-hint { font-size: 13px; color: var(--text-dim); text-align: center; }
  .ac-drop-actions { display: flex; gap: 6px; flex-wrap: wrap; justify-content: center; }
  .ac-pages { display: flex; gap: 8px; flex-wrap: wrap; align-items: flex-start; }
  .ac-page {
    position: relative; width: 92px; border: 1px solid var(--border); border-radius: 0.45rem;
    background: var(--bg-card); padding: 4px; display: flex; flex-direction: column; gap: 4px;
  }
  .ac-page:focus { outline: 2px solid var(--accent); outline-offset: 1px; }
  .ac-page img { width: 100%; height: 74px; object-fit: cover; border-radius: 0.3rem; cursor: zoom-in; background: #fff; }
  .ac-page-badge {
    position: absolute; top: 6px; left: 6px; padding: 1px 5px; border-radius: 4px;
    background: rgba(36, 61, 51, 0.85); color: #fffdf3; font-size: 10.5px; font-weight: 700;
  }
  .ac-page-ops { display: flex; justify-content: space-between; gap: 2px; }
  .ac-page-ops button { padding: 1px 5px; font-size: 11px; min-width: 0; }
  .ac-page-add {
    width: 74px; height: 104px; border: 1.5px dashed var(--border-strong); border-radius: 0.45rem;
    background: transparent; color: var(--text-dim); font-size: 12px; cursor: pointer;
    display: flex; align-items: center; justify-content: center;
  }
  .ac-page-add:hover { border-color: var(--accent); color: var(--accent); background: var(--bg-hover); }
  .ac-note-row { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
  .ac-note-row .input { flex: 1; min-width: 180px; }
  .ac-alert {
    border-radius: 0.5rem; padding: 9px 12px; display: flex; flex-direction: column; gap: 6px;
    font-size: 13px; border: 1px solid #d9be83; background: var(--warn-bg); color: var(--warn);
  }
  .ac-alert.is-err { border-color: var(--err-border); background: var(--err-bg); color: var(--err); }
  .ac-confirm-ta { width: 100%; min-height: 64px; }
  .ac-badge-row { display: flex; gap: 6px; flex-wrap: wrap; align-items: center; margin-top: 6px; }
  .ac-badge-ok { background: var(--ok-bg); color: var(--ok); border-color: var(--ok-border); }
  .ac-badge-warn { background: var(--warn-bg); color: var(--warn); border-color: #d9be83; }
  .ac-badge-err { background: var(--err-bg); color: var(--err); border-color: var(--err-border); }
  .ac-result-media { display: flex; flex-direction: column; gap: 8px; margin-top: 8px; }
  .ac-annot-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 10px; }
  .ac-annot-box {
    position: relative; border: 1px solid var(--border); border-radius: 0.5rem;
    overflow: hidden; background: var(--bg-card); display: inline-block; max-width: 100%;
  }
  .ac-annot-box img { display: block; width: 100%; height: auto; max-height: 360px; object-fit: contain; background: #fff; }
  .ac-annot-overlay { position: absolute; inset: 0; pointer-events: none; width: 100%; height: 100%; }
  .ac-annot-overlay svg { width: 100%; height: 100%; display: block; }
  .ac-wb-thumbs { display: flex; gap: 6px; flex-wrap: wrap; align-items: center; margin-top: 4px; }
  .ac-wb-thumb {
    width: 48px; height: 48px; object-fit: cover; border-radius: 4px;
    border: 1px solid var(--border); cursor: zoom-in; background: #fff;
  }
  .ac-triple-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(160px, 1fr)); gap: 8px; margin-top: 8px; }
  .ac-triple-card { border: 1px solid var(--border); border-radius: 0.45rem; padding: 6px; background: var(--bg-card); }
  .ac-triple-card img { width: 100%; max-height: 180px; object-fit: contain; border-radius: 4px; background: #fff; }
  .im-drop-active { outline: 2.5px dashed var(--accent); outline-offset: -6px; background: rgba(54, 83, 68, 0.06); }
  .im-soft-warn {
    padding: 6px 10px; border-radius: 0.4rem; font-size: 12px;
    border: 1px solid #d9be83; background: var(--warn-bg); color: var(--warn);
  }
  .im-cam-panel {
    background: var(--bg-sub); padding: 10px 12px; border-radius: 0.5rem;
    border: 1px solid var(--border); display: flex; flex-direction: column; gap: 8px;
  }
  .im-cam-preview {
    display: flex; gap: 12px; align-items: stretch; flex-wrap: wrap;
    background: var(--bg-card); border: 1px solid var(--border);
    border-radius: 0.5rem; padding: 10px;
  }
  .im-cam-preview-frame {
    position: relative; width: 240px; max-width: 100%; height: 156px;
    border-radius: 0.42rem; border: 1px solid var(--border);
    background: var(--bg-sub); overflow: hidden; cursor: zoom-in;
    display: flex; align-items: center; justify-content: center; flex: 0 1 240px;
    transition: border-color 0.15s ease;
  }
  .im-cam-preview-frame:hover { border-color: var(--accent); }
  .im-cam-preview-frame img {
    width: 100%; height: 100%; object-fit: contain; display: block;
  }
  .im-cam-preview-frame.is-error { cursor: default; }
  .im-cam-preview-frame.is-error img { display: none; }
  .im-cam-preview-empty {
    font-size: 12px; color: var(--text-dim); padding: 8px 12px; text-align: center;
  }
  .im-cam-preview-actions {
    display: flex; flex-direction: column; justify-content: center; gap: 6px;
    min-width: 118px;
  }
  .im-cam-preview-actions .btn { width: 100%; justify-content: center; }
  .im-viewer {
    position:fixed; inset:0; z-index:10050; display:grid; place-items:center;
    background:rgba(15,24,20,.82); cursor:zoom-out;
  }
  .im-viewer-panel {
    display:flex; flex-direction:column; gap:8px; padding:10px; width:94vw; height:92vh;
    background:var(--bg-card); border-radius:10px; cursor:default;
  }
  .im-viewer-bar { display:flex; justify-content:flex-end; }
  .im-viewer-stage { position:relative; flex:1; min-height:0; overflow:auto; background:#202622; border-radius:6px; }
  .im-viewer-content { display:grid; place-items:center; width:max-content; height:max-content; min-width:100%; min-height:100%; }
  .im-viewer-content img { display:none; max-width:none; max-height:none; }
  .im-viewer-status { position:absolute; inset:0; display:grid; place-items:center; color:#fff; }
  .im-editor-panel {
    background: var(--bg-card); border: 1px solid var(--border); border-radius: 0.65rem;
    padding: 12px; max-width: 94vw; max-height: 92vh; min-width: min(360px, 90vw);
    display: flex; flex-direction: column; gap: 10px; cursor: default;
    box-shadow: 0 16px 40px rgba(15, 24, 20, 0.32);
  }
  .im-editor-stage {
    position: relative; display: flex; align-items: center; justify-content: center;
    background: #1a211e; border-radius: 0.45rem; overflow: hidden;
    min-width: min(320px, 84vw); min-height: 220px; max-height: 68vh; padding: 8px;
  }
  .im-editor-stage canvas { max-width: 86vw; max-height: 66vh; display: block; cursor: crosshair; }
  .im-editor-status {
    color: #d8e2dc; font-size: 13px; padding: 24px 18px; text-align: center;
  }
  .im-editor-status.is-error { color: #f2c0b8; }
  .im-editor-bar { display: flex; gap: 6px; flex-wrap: wrap; align-items: center; justify-content: space-between; }
  @media (max-width: 820px) {
    .workspace-shell { grid-template-columns: minmax(0, 1fr); grid-template-rows: auto minmax(0, 1fr);
      width: calc(100% - 1.5rem); gap: .65rem; margin-top: .5rem; padding-bottom: .5rem; }
    .sidebar { border: 0; padding: 0; overflow: visible; }
    .sidebar h2, .nav-code { display: none; }
    .tool-nav, #courseNavList { display: flex; overflow-x: auto; }
    #courseSettings[open], #courseSettings[open]::details-content { display:flex; align-items:center; }
    .tool-nav { margin:0; padding:0; flex-shrink:0; max-height:28vh; overflow:auto; }
    .sidebar .nav-item { width: auto; padding: .45rem .65rem; white-space: nowrap; flex-shrink: 0; }
    .grid-2, .rec-grid { grid-template-columns: minmax(0, 1fr); }
    .immersive-split { grid-template-columns: 1fr; overflow-y: auto; }
    .site-header { padding: .55rem .75rem; flex-wrap: wrap; }
    .main { scrollbar-gutter: auto; padding: 0; }
    .brand-title { font-size: 1.2rem; }
    .topbar { gap: .5rem; padding-bottom: .5rem; }
  }
  @media (max-width: 580px), (max-height: 550px) {
    .site-header-right, .site-header-brand strong, .site-header-brand .divider { display: none; }
    .site-header-brand { flex-wrap: wrap; }
    .content-col { overflow-y: auto; }
    .content-col .main { flex: none; overflow: visible; }
    .card { padding: 1rem; }
    .midi-bar .select { max-width: 12rem; }
  }
""" + SERENE_CSS + r"""
html[data-theme-name^="serene"] :is(.exchange-prompt,.exchange-reply,.im-bubble) { line-height:1.8; }
html[data-theme-name^="serene"] .exchange-reply { max-width:46em; border-color:transparent; }
html[data-theme-name^="serene"] .exchange-prompt { border:0; border-inline-start:3px solid var(--accent); }
html[data-theme-name^="serene"] .im-bubble.ai { max-width:min(100%,46em); box-shadow:var(--lift); }
html[data-theme-name^="serene"] .im-bubble img { max-width:100%; height:auto; }
html[data-theme-name^="serene"] .nav-item.active { background:var(--wash); box-shadow:inset 3px 0 var(--accent); }

  /* 教材、题面与讲评共享阅读宽度。像素主题保留原有排版。 */
  .lesson-heading { font-size:13.5px; }
  .lesson-summary { margin-top:4px; color:var(--text-dim); font-size:12.5px; }
  html[data-theme-name^="serene"] [data-subject] { --subject:var(--accent); }
  html[data-theme-name^="serene"] [data-subject="oep"] { --subject:light-dark(#315d84,#99c7ef); }
  html[data-theme-name^="serene"] [data-subject="physics"] { --subject:light-dark(#5057a0,#b5baff); }
  html[data-theme-name^="serene"] [data-subject="chemistry"] { --subject:light-dark(#146d70,#7dd2cb); }
  html[data-theme-name^="serene"] [data-subject="biology"] { --subject:light-dark(#386d4c,#91d4a7); }
  html[data-theme-name^="serene"] :is([data-subject="chinese"],[data-subject="literature"]) { --subject:light-dark(#913f55,#f1a6ba); }
  html[data-theme-name^="serene"] :is([data-subject="english"],[data-subject="gaokao_english"]) { --subject:light-dark(#895320,#efbf88); }
  html[data-theme-name^="serene"] [data-subject="music"] { --subject:light-dark(#70538d,#d1afea); }
  html[data-theme-name^="serene"] :is(.lesson-heading,.lesson-index-tag,.lesson-item.active .lesson-title-text,.im-question .card-title) {
    color:var(--subject); font-weight:650; letter-spacing:.025em;
  }
  html[data-theme-name^="serene"] .lesson-item .lesson-summary { max-width:44em; }
  html[data-theme-name^="serene"] .lesson-heading { font-size:1.08rem; line-height:1.55; }
  html[data-theme-name^="serene"] .lesson-summary { font-size:.96rem; color:var(--text); margin:10px 0; line-height:1.85; }
  html[data-theme-name^="serene"] :is(.lesson-item.active,.lesson-rail-item.current,.gk-mod-card.active) {
    color:var(--subject); background:color-mix(in srgb,var(--subject) 9%,var(--bg-card));
    border-color:color-mix(in srgb,var(--subject) 34%,var(--border)); box-shadow:inset 3px 0 var(--subject);
  }
  html[data-theme-name^="serene"] :is(.exchange-reply,.im-bubble.ai,.studio-quote,.im-stem,pre.report-pre) {
    max-width:min(100%,44em); line-height:1.85; overflow-wrap:anywhere; text-wrap:pretty;
  }
  html[data-theme-name^="serene"] :is(.im-chat-col,.im-messages,.im-bubble,.im-question,.exchange-reply) { min-width:0; }
  html[data-theme-name^="serene"] .im-question {
    padding:clamp(14px,2vw,26px); border-top:3px solid var(--subject); scrollbar-gutter:stable;
  }
  html[data-theme-name^="serene"] .im-question > :is(.im-stem,.im-choices,.q-media-list,.q-diagram,.card-hdr) {
    width:min(100%,46rem); margin-inline:auto; align-self:center;
  }
  html[data-theme-name^="serene"] .im-stem { font-size:1.075rem; }
  html[data-theme-name^="serene"] .im-choices .dim {
    padding:6px 10px; background:var(--bg); border-radius:6px; color:var(--text); font-size:1rem; line-height:1.7;
  }
  html[data-theme-name^="serene"] .im-choices strong:first-child { color:var(--subject); }
  html[data-theme-name^="serene"] .q-media-list { justify-content:center; }
  html[data-theme-name^="serene"] .q-media-list figcaption { text-align:center; line-height:1.55; }
  html[data-theme-name^="serene"] .q-diagram svg { display:block; margin:auto; }
  html[data-theme-name^="serene"] .math-block {
    display:block; padding:12px 16px; margin:12px 0; border-radius:6px; line-height:1.55;
    border-left-width:2px; white-space:nowrap; overflow-x:auto; box-sizing:border-box;
  }
  html[data-theme-name^="serene"] .im-bubble.ai.im-review {
    border-inline-start:3px solid var(--subject); border-radius:6px 16px 16px 6px;
    background:color-mix(in srgb,var(--subject) 5%,var(--bg-card)); box-shadow:none;
  }
  html[data-theme-name^="serene"] .im-feedback summary { padding:2px 0; color:var(--subject); font-weight:600; }
  html[data-theme-name^="serene"] .im-feedback[open] summary { margin-bottom:10px; padding-bottom:8px; border-bottom:1px solid var(--border); }
  html[data-theme-name^="serene"] .rpt-metric-val { font-variant-numeric:tabular-nums; font-weight:650; letter-spacing:-.02em; }
  html[data-theme-name^="serene"] .rpt-metric-card { border-top:2px solid color-mix(in srgb,var(--subject) 55%,var(--border)); }
  html[data-theme-name^="serene"] .rpt-leg-solid { background:var(--subject); }
  html[data-theme-name^="serene"] .rpt-radar-svg polygon:nth-of-type(odd):not([stroke-dasharray]) { fill:color-mix(in srgb,var(--subject) 2%,transparent); }

  /* ── P3 · 数字教材质感（树状目录 / 纤细进度条 / 引用定义色条 / 纸面题卡 / 悬浮输入栏 / 切题淡入） ── */
  .lesson-rail-prog { display:none; }
  html[data-theme-name^="serene"] .lesson-rail-prog {
    display:block; width:100%; height:4px; border-radius:var(--r-pill);
    background:color-mix(in srgb, var(--border) 62%, transparent); overflow:hidden; margin:4px 0 12px;
  }
  html[data-theme-name^="serene"] .lesson-rail-prog i {
    display:block; height:100%; border-radius:var(--r-pill); background:var(--subject);
    transition:width 320ms var(--ease-calm);
  }
  html[data-theme-name^="serene"] .lesson-rail {
    position:relative; padding-left:16px; gap:4px;
  }
  html[data-theme-name^="serene"] .lesson-rail::before {
    content:""; position:absolute; left:5px; top:10px; bottom:10px; width:1px; background:var(--hairline);
  }
  html[data-theme-name^="serene"] .lesson-rail-item {
    position:relative; border-radius:var(--r-sm); border-color:transparent; background:transparent;
    transition:background var(--dur-fast) var(--ease-calm), color var(--dur-fast) var(--ease-calm);
  }
  html[data-theme-name^="serene"] .lesson-rail-item::before {
    content:""; position:absolute; left:-11px; top:50%; width:10px; height:1px; background:var(--hairline);
  }
  html[data-theme-name^="serene"] .lesson-rail-item::after {
    content:""; position:absolute; left:-14px; top:50%; width:5px; height:5px; border-radius:50%;
    transform:translateY(-50%); background:var(--bg-card); border:1.5px solid var(--border);
  }
  html[data-theme-name^="serene"] .lesson-rail-item.done::after {
    background:var(--subject); border-color:var(--subject); opacity:.65;
  }
  html[data-theme-name^="serene"] .lesson-rail-item.current::after {
    background:var(--subject); border-color:var(--subject);
    box-shadow:0 0 0 3px color-mix(in srgb, var(--subject) 18%, transparent);
  }
  html[data-theme-name^="serene"] :is(blockquote, .studio-quote, .lesson-note-box) {
    border:0; border-inline-start:3px solid var(--subject); border-radius:0 var(--r-sm) var(--r-sm) 0;
    background:color-mix(in srgb, var(--subject) 5%, var(--bg-card)); padding:10px 14px;
  }
  html[data-theme-name^="serene"] :is(.exchange-reply, .im-stem) p { margin:0.65em 0; }
  html[data-theme-name^="serene"] :is(.progress-track, .gk-progress, .course-progress) {
    height:5px; border-radius:var(--r-pill); overflow:hidden;
  }
  html[data-theme-name^="serene"] :is(.progress-fill, .gk-progress-fill) {
    border-radius:var(--r-pill); background:var(--subject);
  }
  html[data-theme-name^="serene"] .im-question {
    background:var(--paper); border-radius:var(--r-md); border:1px solid var(--hairline);
    border-top:2px solid var(--subject); box-shadow:var(--lift);
  }
  html[data-theme-name^="serene"] .im-q-num {
    display:inline-flex; align-items:center; justify-content:center;
    font-variant-numeric:tabular-nums; font-size:0.78rem; font-weight:650; letter-spacing:.04em;
    color:var(--subject); background:color-mix(in srgb, var(--subject) 11%, var(--bg-card));
    padding:2px 8px; border-radius:var(--r-xs); margin-right:6px;
  }
  html[data-theme-name^="serene"] .im-messages {
    background:var(--bg); padding:16px clamp(12px, 2vw, 24px);
  }
  html[data-theme-name^="serene"] .im-bubble.user {
    border-radius:var(--r-md) var(--r-xs) var(--r-md) var(--r-md);
  }
  html[data-theme-name^="serene"] .im-bubble.ai {
    border-radius:var(--r-xs) var(--r-md) var(--r-md) var(--r-md);
    border-color:var(--hairline); background:var(--bg-card); box-shadow:none;
  }
  html[data-theme-name^="serene"] .im-bubble.ai.im-review {
    border-inline-start:3px solid var(--subject);
    border-radius:0 var(--r-md) var(--r-md) 0;
  }
  html[data-theme-name^="serene"] .badge-pass {
    background:color-mix(in srgb, var(--ok, #35735f) 11%, var(--bg-card));
    color:var(--ok, #35735f); border:1px solid color-mix(in srgb, var(--ok, #35735f) 28%, transparent);
    border-radius:var(--r-xs);
  }
  html[data-theme-name^="serene"] .im-input-bar {
    margin:8px clamp(10px, 2vw, 20px) 12px;
    padding:10px 12px;
    background:var(--bg-card);
    border:1px solid var(--edge);
    border-radius:var(--r-md);
    box-shadow:var(--lift-float);
  }
  html[data-theme-name^="serene"] .immersive-header {
    border-bottom-color:var(--hairline); background:var(--bg-card);
  }
  html[data-theme-name^="serene"] :is(.btn, .select, .input, .textarea, .gk-mod-card, .lesson-item) {
    border-radius:var(--r-sm);
  }
  html[data-theme-name^="serene"] :is(.badge, .nav-code, .im-mode-badge) {
    border-radius:var(--r-xs);
  }
  html[data-theme-name^="serene"] .card { border-radius:var(--r-md); }
  html[data-theme-name^="serene"] .nav-item { border-radius:var(--r-sm); }
  @keyframes oitQuestionIn {
    from { opacity:.0; transform:translateY(4px); }
    to { opacity:1; transform:translateY(0); }
  }
  html[data-theme-name^="serene"] .im-question.is-entering {
    animation:oitQuestionIn 190ms var(--ease-calm);
  }
</style>
</head>
"""
