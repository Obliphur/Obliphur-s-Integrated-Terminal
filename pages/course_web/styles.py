# -*- coding: utf-8 -*-
"""长期课程前端样式与头部定义。"""

COURSE_HEAD_CSS = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>OIT 长期课程</title>
<style>
  :root {
    /* OEP 统一视觉体系：暖纸底 + 深森绿主色 + 柔边卡片 */
    --bg: #f5f4ed;
    --bg-card: #fffef9;
    --bg-sub: #f7f7f1;
    --bg-hover: #e3eadc;
    --border: #d8ded0;
    --border-strong: #829384;
    --text: #1f302b;
    --text-dim: #526459;
    --accent: #365344;
    --accent-fill: #243d33;
    --on-accent-fill: #fffdf3;
    --ok: #294c34;
    --ok-bg: #dcebdd;
    --warn: #72531c;
    --warn-bg: #f5ead2;
    --err: #882d21;
    --err-bg: #f8e4dc;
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
    background: var(--accent-fill); color: var(--on-accent-fill);
    padding: 0.85rem max(2.2vw, 1.25rem);
    display: flex; align-items: center; justify-content: space-between; gap: 12px;
    flex-shrink: 0;
  }
  .site-header-brand { display: flex; align-items: center; gap: 6px; font-size: 14.5px; }
  .site-header-brand strong { font-weight: 800; letter-spacing: .06em; }
  .site-header .divider { margin: 0 .35rem; color: #b6ccae; }
  .site-header-right { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
  /* OEP 双栏工作区：左侧固定导航 + 右侧内容区 */
  .workspace-shell {
    flex: 1; min-height: 0;
    display: grid; grid-template-columns: minmax(12.5rem, 15.5rem) minmax(0, 1fr);
    gap: 1.75rem;
    width: min(100% - 2.2rem, 78rem);
    margin: 1.15rem auto 0;
    padding-bottom: 1.15rem;
  }
  .sidebar {
    overflow-y: auto; padding-right: 4px;
    display: flex; flex-direction: column; gap: 2px;
  }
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
    background: var(--bg-hover); color: #243d33; font-weight: 650;
  }
  .nav-code { font-size: 0.76rem; color: #4d6254; font-weight: 700; min-width: 2.1rem; }
  .nav-badge {
    margin-left: auto; font-size: 0.72rem; padding: 1px 6px; border-radius: 999px;
    background: #eff0e9; color: #526459;
  }
  .content-col {
    min-width: 0; min-height: 0; display: flex; flex-direction: column; gap: 10px;
  }
  .topbar {
    display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap;
    border-bottom: 1px solid var(--border); padding-bottom: 10px; flex-shrink: 0;
  }
  .brand { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
  .brand-title { font-size: 1.55rem; font-weight: 750; letter-spacing: -0.01em; color: var(--text); }
  .pill {
    font-size: 12px; padding: 3px 9px; border-radius: 999px;
    background: #e3eadc; border: 1px solid var(--border); color: #243d33;
  }
  .pill-accent { color: #243d33; border-color: #c7d5c0; background: #e3eadc; font-weight: 600; }
  .site-header .pill { background: rgba(255,253,243,0.14); border-color: rgba(255,253,243,0.28); color: #fffdf3; }
  .tabs { display: flex; gap: 6px; flex-wrap: wrap; }
  .tab {
    background: var(--bg-card); border: 1px solid var(--border); color: var(--text);
    padding: 0.42rem 0.82rem; border-radius: 0.45rem; cursor: pointer; font-family: inherit; font-size: 13px;
  }
  .tab:hover { background: var(--bg-hover); border-color: var(--border-strong); }
  .tab.active { background: #365344; border-color: #365344; color: #fffdf3; font-weight: 600; }
  .midi-bar { display: flex; align-items: center; gap: 6px; font-size: 12px; flex-wrap: wrap; }
  .dot { width: 8px; height: 8px; border-radius: 50%; background: #94a398; display: inline-block; }
  .dot.on { background: #2e7d4b; box-shadow: 0 0 6px rgba(46,125,75,0.55); }
  .select, .input {
    background: var(--bg-card); color: var(--text); border: 1px solid var(--border-strong);
    border-radius: 0.35rem; padding: 0.38rem 0.55rem; font-family: inherit; font-size: 12.5px; outline: none;
  }
  .btn {
    appearance: none; border: 1px solid #365344; background: var(--bg-card); color: #365344;
    padding: 0.44rem 0.82rem; border-radius: 0.45rem; font-size: 12.5px; cursor: pointer; font-family: inherit;
    transition: border-color .12s, background .12s;
  }
  .btn:hover:not(:disabled) { background: var(--bg-hover); }
  .btn:disabled { opacity: 0.48; cursor: not-allowed; }
  .btn-primary { background: #365344; border-color: #365344; color: #fffdf3; font-weight: 600; }
  .btn-primary:hover:not(:disabled) { background: #243d33; border-color: #243d33; }
  .btn-ok { background: var(--ok-bg); border-color: #9ec5a3; color: var(--ok); font-weight: 600; }
  .btn-err { background: var(--err-bg); border-color: #e6baa8; color: var(--err); font-weight: 600; }
  .main { flex: 1; min-height: 0; overflow-y: auto; padding-right: 4px; display: flex; flex-direction: column; gap: 12px; }
  .grid-2 { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
  .card {
    background: var(--bg-card); border: 1px solid var(--border); border-radius: 0.7rem;
    padding: 1.1rem 1.2rem; display: flex; flex-direction: column; gap: 10px;
  }
  .card-hdr { display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; }
  .card-title { font-size: 1.05rem; font-weight: 700; color: var(--text); }
  .dim { color: var(--text-dim); font-size: 13px; line-height: 1.6; }
  .hint-gray { color: var(--text-dim); font-size: 12px; opacity: 0.9; }
  .badge {
    display: inline-flex; align-items: center; padding: 2px 8px; border-radius: 999px;
    font-size: 11.5px; font-weight: 600; border: 1px solid var(--border); background: #eff0e9; color: #526459;
  }
  .badge-pass { color: var(--ok); border-color: #b7d3ba; background: var(--ok-bg); }
  .badge-excellent { color: #243d33; border-color: #a9c4a6; background: #e3eadc; }
  .badge-fail { color: var(--err); border-color: #e6baa8; background: var(--err-bg); }
  .row { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
  .spacer { flex: 1; }
  .phase-bar { display: flex; gap: 6px; align-items: center; flex-wrap: wrap; }
  .phase-step {
    padding: 4px 10px; border-radius: 0.35rem; font-size: 12px;
    background: var(--bg-sub); border: 1px solid var(--border); color: var(--text-dim);
  }
  .phase-step.active { border-color: #365344; color: #243d33; background: #e3eadc; font-weight: 600; }
  .phase-step.done { border-color: #9ec5a3; color: var(--ok); background: var(--ok-bg); }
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
    position: absolute; top: 6px; height: 62%; width: 2.3%; background: #243d33;
    border: 1px solid #162620; border-radius: 0 0 3px 3px; z-index: 3; cursor: pointer;
    transform: translateX(-50%);
  }
  .bk:hover { background: #365344; }
  .bk.active { background: #5a826c; }
  .bk.ok { background: #10b981; }
  .bk.err { background: #dc2626; }
  .bar-track { height: 8px; border-radius: 999px; background: var(--bg-sub); overflow: hidden; border: 1px solid var(--border); }
  .bar-fill { height: 100%; background: #365344; transition: width .25s; }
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
  .textarea:focus, .input:focus, .select:focus { border-color: #365344; outline: 2px solid rgba(176,110,45,0.35); }
  .input, input, textarea { user-select: text; -webkit-user-select: text; }
  .book-item {
    display: flex; align-items: center; justify-content: space-between; gap: 8px;
    padding: 8px 10px; border-radius: 0.45rem; border: 1px solid var(--border); background: var(--bg-sub);
    cursor: pointer; transition: border-color .12s, background .12s;
  }
  .book-item:hover { border-color: #365344; background: var(--bg-hover); }
  .book-item.active { border-color: #365344; background: var(--bg-hover); }
  .rec-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
  .rec-card {
    background: var(--bg-sub); border: 1px solid var(--border); border-radius: 0.45rem;
    padding: 10px 12px; display: flex; flex-direction: column; gap: 6px;
  }
  details.lit-details {
    background: var(--bg-sub); border: 1px solid var(--border); border-radius: 0.45rem; padding: 8px 10px;
  }
  details.lit-details summary { cursor: pointer; font-size: 13px; color: #243d33; font-weight: 650; }
  /* OEP 风格对话与配置组件 */
  .exchange-box { display: flex; flex-direction: column; gap: 8px; }
  .exchange-prompt {
    background: #eff2e9; border-radius: 0.4rem; padding: 0.75rem 0.9rem;
    white-space: pre-wrap; overflow-wrap: anywhere; line-height: 1.7; user-select: text;
  }
  .exchange-reply {
    background: #f7f6ef; border: 1px solid var(--border); border-radius: 0.4rem; padding: 0.75rem 0.9rem;
    white-space: pre-wrap; overflow-wrap: anywhere; line-height: 1.7; user-select: text;
  }
  .exchange-meta { font-size: 11.5px; color: var(--text-dim); margin-bottom: 4px; display: flex; gap: 8px; }
  .err-banner {
    color: var(--err); background: #fff2e9; border: 1px solid #e6baa8;
    border-radius: 0.45rem; padding: 0.65rem 0.85rem; font-size: 13px;
  }
  .ok-banner {
    color: var(--ok); background: #e8f1e6; border: 1px solid #cbdcc9;
    border-radius: 0.45rem; padding: 0.65rem 0.85rem; font-size: 13px;
  }
  .oep-frame {
    width: 100%; height: 68vh; min-height: 460px; border: 1px solid var(--border);
    border-radius: 0.55rem; background: #f5f4ed;
  }
  /* 沉浸式覆盖工作区（覆盖 OIT 左侧边栏，左上角退出） */
  .immersive-overlay {
    position: fixed; inset: 0; z-index: 40;
    background: var(--bg); color: var(--text);
    display: flex; flex-direction: column;
  }
  .immersive-header {
    background: #243d33; color: #fffdf3;
    padding: 0.65rem 1.1rem; display: flex; align-items: center; gap: 10px; flex-wrap: wrap;
    flex-shrink: 0;
  }
  .immersive-header .btn { border-color: rgba(255,253,243,0.45); background: rgba(255,253,243,0.12); color: #fffdf3; }
  .immersive-header .btn:hover:not(:disabled) { background: rgba(255,253,243,0.22); }
  .immersive-header .btn-primary { background: #fffdf3; color: #243d33; border-color: #fffdf3; }
  .immersive-split {
    flex: 1; min-height: 0; display: grid; grid-template-columns: minmax(18rem, 36%) minmax(0, 1fr);
    gap: 14px; padding: 14px; overflow: hidden;
  }
  .immersive-stack {
    flex: 1; min-height: 0; display: flex; flex-direction: column; gap: 12px;
    padding: 14px; max-width: 68rem; width: 100%; margin: 0 auto; overflow: hidden;
  }
  .im-chat-col {
    min-height: 0; display: flex; flex-direction: column;
    background: var(--bg-card); border: 1px solid var(--border); border-radius: 0.7rem;
    overflow: hidden;
  }
  .im-messages {
    flex: 1; min-height: 0; overflow-y: auto; padding: 14px;
    display: flex; flex-direction: column; gap: 10px;
  }
  .im-bubble {
    max-width: 86%; padding: 0.72rem 0.95rem; border-radius: 0.7rem;
    line-height: 1.7; overflow-wrap: anywhere; user-select: text;
  }
  .im-bubble.user { align-self: flex-end; background: #243d33; color: #fffdf3; border-bottom-right-radius: 0.2rem; }
  .im-bubble.ai { align-self: flex-start; background: #f7f6ef; border: 1px solid var(--border); color: var(--text); border-bottom-left-radius: 0.2rem; }
  .im-input-bar {
    border-top: 1px solid var(--border); padding: 10px 12px; background: var(--bg-sub);
    display: flex; gap: 8px; align-items: flex-end; flex-shrink: 0;
  }
  .math-inline { font-family: "Cambria Math", "Times New Roman", serif; font-size: 1.04em; color: #1b362b; padding: 0 2px; }
  .math-block {
    font-family: "Cambria Math", "Times New Roman", serif; font-size: 1.08em; color: #1b362b;
    background: #eff2e9; border-left: 3px solid #365344; padding: 8px 12px; margin: 6px 0; border-radius: 4px;
    overflow-x: auto; max-width: 100%;
  }
  .im-bubble.user .math-inline { color: #fffdf3; }
  .im-bubble.user .math-block {
    color: #fffdf3; background: rgba(255, 253, 243, 0.12); border-left-color: rgba(255, 253, 243, 0.55);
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
    font-size: 10.5px; background: rgba(54,83,68,0.12); color: inherit; opacity: 0.88;
  }
  .btn-primary .mod-prog-tag { background: rgba(255,253,243,0.22); color: #fffdf3; }
  .lesson-resume-bar {
    display: flex; align-items: center; gap: 12px; flex-wrap: wrap;
    padding: 12px 14px; border-radius: 0.6rem;
    background: var(--bg-sub); border: 1px solid var(--border-strong);
  }
  .lesson-track {
    position: relative; display: flex; flex-direction: column; gap: 8px;
    padding-left: 22px; margin-top: 6px;
  }
  .lesson-track::before {
    content: ""; position: absolute; left: 8px; top: 14px; bottom: 14px;
    width: 2px; background: var(--border-strong);
  }
  .lesson-item {
    position: relative; padding: 10px 12px; border-radius: 0.55rem;
    border: 1px solid var(--border); background: var(--bg-card);
    display: flex; flex-direction: column; gap: 6px; transition: border-color .15s, background .15s;
  }
  .lesson-item.active { border-color: #365344; background: var(--bg-hover); }
  .lesson-item.done { border-color: #b7d3ba; }
  .lesson-node {
    position: absolute; left: -21px; top: 14px; width: 14px; height: 14px;
    border-radius: 50%; border: 2px solid #94a398; background: var(--bg-card);
    display: flex; align-items: center; justify-content: center; font-size: 9px; font-weight: 700;
  }
  .lesson-item.active .lesson-node { border-color: #365344; background: #365344; color: #fffdf3; }
  .lesson-item.done .lesson-node { border-color: #2e7d4b; background: #2e7d4b; color: #fffdf3; }
  .lesson-rail { display: flex; flex-direction: column; gap: 4px; margin-bottom: 10px; }
  .lesson-rail-item {
    display: flex; align-items: center; gap: 6px; padding: 5px 8px; border-radius: 0.4rem;
    border: 1px solid var(--border); background: var(--bg-sub); color: var(--text);
    cursor: pointer; font-size: 12px; text-align: left; font-family: inherit;
  }
  .lesson-rail-item:hover { background: var(--bg-hover); border-color: var(--border-strong); }
  .lesson-rail-item.current { background: #365344; border-color: #365344; color: #fffdf3; font-weight: 600; }
  .lesson-rail-item.done:not(.current) { border-color: #b7d3ba; }
  .lesson-note-box {
    margin-top: 10px; padding-top: 10px; border-top: 1px solid var(--border);
    display: flex; flex-direction: column; gap: 6px;
  }
  @media (max-width: 820px) {
    .workspace-shell { grid-template-columns: 1fr; width: calc(100% - 1.5rem); gap: 1rem; }
    .sidebar { max-height: 11rem; }
    .grid-2, .rec-grid { grid-template-columns: 1fr; }
  }
</style>
</head>
"""
