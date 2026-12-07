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
    background: #243d33; color: #fffdf3;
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
  @media (max-width: 820px) {
    .workspace-shell { grid-template-columns: 1fr; width: calc(100% - 1.5rem); gap: 1rem; }
    .sidebar { max-height: 11rem; }
    .grid-2, .rec-grid { grid-template-columns: 1fr; }
  }
</style>
</head>
<body>
<div class="app">
  <header class="site-header">
    <div class="site-header-brand">
      <strong>OIT</strong>
      <span class="divider">/</span>
      <span id="headerCourseLabel">长期课程</span>
    </div>
    <div class="site-header-right">
      <span class="pill" id="stageBadge">音乐素养 · Stage 0</span>
    </div>
  </header>

  <div class="workspace-shell">
    <nav class="sidebar" aria-label="课程与工具导航">
      <h2>学习与配置</h2>
      <button class="nav-item" data-view="overview" id="navViewOverview"><span class="nav-code">ALL</span>学习总览</button>
      <button class="nav-item" data-view="external" id="navViewExternal"><span class="nav-code">Q&A</span>外部题目</button>
      <button class="nav-item" data-view="teacher" id="navViewTeacher"><span class="nav-code">AI</span>授课教师</button>
      <button class="nav-item" data-view="style" id="navViewStyle"><span class="nav-code">STY</span>教师风格</button>
      <button class="nav-item" data-view="models" id="navViewModels"><span class="nav-code">MDL</span>模型配置</button>
      <button class="nav-item" data-view="modules" id="navViewModules"><span class="nav-code">EXT</span>课程管理</button>
      <h2>课程目录</h2>
      <div id="courseNavList"></div>
    </nav>

    <div class="content-col">
      <div class="topbar" id="courseTopbar">
        <div class="brand">
          <div class="brand-title" id="activeCourseTitle">音乐素养</div>
          <div class="subj-switch" id="subjSwitch">
            <button class="subj-btn active" data-course="music">音乐素养</button>
            <button class="subj-btn" data-course="literature">文学素养</button>
            <button class="subj-btn" data-course="english">英语素养</button>
          </div>
          <div class="tabs" id="navTabs">
            <button class="tab active" data-tab="today">今日</button>
            <button class="tab" data-tab="teacher">教师对话</button>
            <button class="tab" data-tab="outline">大纲</button>
            <button class="tab" data-tab="archive">档案</button>
          </div>
        </div>
        <div class="midi-bar" id="midiBar">
          <span class="dot" id="midiDot"></span>
          <span id="midiStatusText">MIDI 未连接</span>
          <select class="select" id="midiSelect"></select>
          <button class="btn" id="btnMidiReconnect">重连</button>
          <button class="btn" id="btnPianoSamples" title="下载真钢琴采样音源">钢琴音源</button>
        </div>
        <div class="midi-bar" id="litBookBar" style="display:none">
          <span class="pill pill-accent" id="litActiveBookPill">自由阅读</span>
        </div>
        <div class="midi-bar" id="engStatusBar" style="display:none">
          <span class="pill pill-accent" id="engPlacementPill">尚未摸底</span>
          <button class="btn" id="btnEngRetake">重新摸底</button>
        </div>
      </div>

      <div class="main" id="mainArea"></div>
    </div>
  </div>
</div>

<div class="modal-bg" id="handinModal">
  <div class="modal-card">
    <div class="card-hdr">
      <div class="card-title">今日交卷 · 检验预览</div>
      <button class="btn" id="btnCloseModal">关闭</button>
    </div>
    <pre class="report-pre" id="handinPreviewText"></pre>
    <details class="lit-details" id="handinEphemeralBox" style="display:none">
      <summary id="handinEphemeralSummary">查看临时贴入的原文参考（仅本轮人设点评可见，不写入长期聊天记录）</summary>
      <pre class="report-pre" id="handinEphemeralText" style="margin-top:8px;max-height:200px;overflow-y:auto"></pre>
    </details>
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
let currentView = 'course'; // 'course' | 'teacher' | 'style' | 'models' | 'modules'
let teacherBusy = false;
let teacherError = '';
let teacherStatus = '';
let modelEditor = null; // null | 'new' | profileObj
let modelDiscovered = [];
let modelMsg = '';
let modelErr = '';
let styleMsg = '';
let teacherSearchQuery = '';
let teacherSearchHits = null;
let activeExtProblem = null;
let extBusy = false;
let extErr = '';
let oepStatusMsg = '';
const teacherJobCallbacks = new Map();
let outlineStage = null;
let workspace = null; // null | {mode:'theory'|'performance', ...}
let activeMidiKeys = new Set();
let flashKeys = new Map(); // midi -> 'ok'|'err'
let audioCtx = null;
const pianoSampleCache = new Map();    // midi -> AudioBuffer
const pianoSampleLoading = new Map();  // midi -> Promise<AudioBuffer|null>
const activeVoices = new Map();        // midi -> {stop: fn}

const $ = (id) => document.getElementById(id);
function esc(s) {
  return String(s == null ? '' : s)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}
let teacherAttachedContext = ''; // 隐式随提问传给教师的当前题面/知识点背景，不自动填充输入框
let pausedWorkspace = null; // 切去问教师时暂存当前练习/草稿，不丢进度
let immersiveMode = null; // null | { kind: 'teach'|'practice', subject: 'oep'|'physics', moduleId, title, refText, messages: [], busy: false, error: '' }

const _TEX_SYM = {
  alpha:'α', beta:'β', gamma:'γ', delta:'δ', epsilon:'ϵ', varepsilon:'ε', zeta:'ζ', eta:'η',
  theta:'θ', vartheta:'ϑ', iota:'ι', kappa:'κ', lambda:'λ', mu:'μ', nu:'ν', xi:'ξ',
  pi:'π', varpi:'ϖ', rho:'ρ', varrho:'ϱ', sigma:'σ', varsigma:'ς', tau:'τ', upsilon:'υ',
  phi:'φ', varphi:'ϕ', chi:'χ', psi:'ψ', omega:'ω',
  Gamma:'Γ', Delta:'Δ', Theta:'Θ', Lambda:'Λ', Xi:'Ξ', Pi:'Π', Sigma:'Σ', Upsilon:'Υ', Phi:'Φ', Psi:'Ψ', Omega:'Ω',
  le:' ≤ ', leq:' ≤ ', leqslant:' ≤ ', ge:' ≥ ', geq:' ≥ ', geqslant:' ≥ ',
  neq:' ≠ ', ne:' ≠ ', approx:' ≈ ', equiv:' ≡ ', sim:' ∼ ', simeq:' ≃ ', cong:' ≅ ',
  propto:' ∝ ', ll:' ≪ ', gg:' ≫ ', doteq:' ≐ ', asymp:' ≍ ',
  prec:' ≺ ', succ:' ≻ ', preceq:' ⪯ ', succeq:' ⪰ ', models:' ⊨ ', vdash:' ⊢ ', dashv:' ⊣ ',
  perp:' ⊥ ', parallel:' ∥ ', nparallel:' ∦ ', mid:' | ', nmid:' ∤ ',
  in:' ∈ ', notin:' ∉ ', ni:' ∋ ', subset:' ⊂ ', supset:' ⊃ ', subseteq:' ⊆ ', supseteq:' ⊇ ',
  subsetneq:' ⊊ ', supsetneq:' ⊋ ', nsubseteq:' ⊈ ', cup:' ∪ ', cap:' ∩ ', bigcup:'⋃', bigcap:'⋂',
  setminus:' ∖ ', emptyset:'∅', varnothing:'∅',
  forall:'∀', exists:'∃', nexists:'∄', neg:'¬', lnot:'¬', land:' ∧ ', wedge:' ∧ ', lor:' ∨ ', vee:' ∨ ',
  implies:' ⇒ ', iff:' ⇔ ', because:'∵', therefore:'∴', top:'⊤', bot:'⊥',
  times:' × ', div:' ÷ ', cdot:'·', cdots:'⋯', ldots:'…', vdots:'⋮', ddots:'⋱', dots:'…',
  pm:'±', mp:'∓', ast:'*', star:'⋆', circ:'°', bullet:'•',
  oplus:'⊕', otimes:'⊗', odot:'⊙', ominus:'⊖', oslash:'⊘', dagger:'†', ddagger:'‡',
  triangle:'△', bigtriangleup:'△', triangledown:'▽', angle:'∠', measuredangle:'∡', degree:'°',
  infty:'∞', partial:'∂', nabla:'∇', aleph:'ℵ', hbar:'ℏ', ell:'ℓ', wp:'℘', Re:'ℜ', Im:'ℑ',
  prime:'′', backprime:'‵', surd:'√',
  sum:'∑', prod:'∏', coprod:'∐', int:'∫', iint:'∬', iiint:'∭', oint:'∮',
  bigoplus:'⨁', bigotimes:'⨂', bigsqcup:'⨆', bigvee:'⋁', bigwedge:'⋀',
  to:' → ', rightarrow:' → ', gets:' ← ', leftarrow:' ← ', leftrightarrow:' ↔ ',
  Rightarrow:' ⇒ ', Leftarrow:' ⇐ ', Leftrightarrow:' ⇔ ',
  mapsto:' ↦ ', longmapsto:' ⟼ ', longrightarrow:' ⟶ ', longleftarrow:' ⟵ ', longleftrightarrow:' ⟷ ',
  Longrightarrow:' ⟹ ', Longleftarrow:' ⟸ ', Longleftrightarrow:' ⟺ ',
  uparrow:'↑', downarrow:'↓', updownarrow:'↕', Uparrow:'⇑', Downarrow:'⇓',
  nearrow:'↗', searrow:'↘', swarrow:'↙', nwarrow:'↖',
  rightleftharpoons:' ⇌ ', leftrightharpoons:' ⇌ ',
  hookrightarrow:' ↪ ', hookleftarrow:' ↩ ', rightharpoonup:' ⇀ ', rightharpoondown:' ⇁ ',
  langle:'⟨', rangle:'⟩', lfloor:'⌊', rfloor:'⌋', lceil:'⌈', rceil:'⌉',
  lvert:'|', rvert:'|', lVert:'‖', rVert:'‖', Vert:'‖', backslash:'\\',
  quad:'\u2003', qquad:'\u2003\u2003', enspace:'\u2002', thinspace:'\u2009',
};
const _TEX_OPS = new Set([
  'sin','cos','tan','cot','sec','csc','arcsin','arccos','arctan',
  'sinh','cosh','tanh','coth','ln','lg','log','exp','lim','limsup','liminf',
  'max','min','sup','inf','arg','det','dim','gcd','hom','ker','Pr','deg','mod','bmod','pmod'
]);
const _TEX_BB = { R:'ℝ', Z:'ℤ', N:'ℕ', Q:'ℚ', C:'ℂ', P:'ℙ', E:'𝔼', F:'𝔽', H:'ℍ' };
const _TEX_NOOP = new Set([
  'displaystyle','textstyle','scriptstyle','scriptscriptstyle',
  'limits','nolimits','notag','nonumber','allowbreak'
]);
const _TEX_SIZE = new Set([
  'left','right','middle','big','Big','bigg','Bigg',
  'bigl','bigr','bigm','Bigl','Bigr','Bigm','biggl','biggr','biggm','Biggl','Biggr','Biggm'
]);

function _prettyTex(tex) {
  const src = String(tex || '').trim();
  if (!src) return '';

  const skipWs = (p) => { while (p < src.length && /\s/.test(src[p])) p++; return p; };

  const readGroup = (p) => {
    p = skipWs(src[p] === '{' ? p : p);
    if (src[p] !== '{') return null;
    let depth = 1, i = p + 1;
    while (i < src.length && depth > 0) {
      if (src[i] === '\\' && i + 1 < src.length) { i += 2; continue; }
      if (src[i] === '{') depth++;
      else if (src[i] === '}') depth--;
      i++;
    }
    return { raw: src.slice(p + 1, depth === 0 ? i - 1 : i), pos: i };
  };

  const readBracket = (p) => {
    p = skipWs(p);
    if (src[p] !== '[') return null;
    let depth = 0, i = p + 1;
    while (i < src.length) {
      if (src[i] === '\\' && i + 1 < src.length) { i += 2; continue; }
      if (src[i] === '{') depth++;
      else if (src[i] === '}' && depth > 0) depth--;
      else if (src[i] === ']' && depth === 0) return { raw: src.slice(p + 1, i), pos: i + 1 };
      i++;
    }
    return null;
  };

  const readArg = (p) => {
    p = skipWs(p);
    if (p >= src.length) return { raw: '', pos: p };
    if (src[p] === '{') return readGroup(p);
    if (src[p] === '\\') {
      let j = p + 1;
      if (j < src.length && /[A-Za-z]/.test(src[j])) {
        while (j < src.length && /[A-Za-z]/.test(src[j])) j++;
        return { raw: src.slice(p, j), pos: j };
      }
      return { raw: src.slice(p, Math.min(p + 2, src.length)), pos: Math.min(p + 2, src.length) };
    }
    return { raw: src[p], pos: p + 1 };
  };

  const renderCe = (raw) => {
    let s = String(raw || '').trim();
    const parts = [];
    let i = 0;
    while (i < s.length) {
      if (s.slice(i, i + 3) === '<=>') { parts.push(' ⇌ '); i += 3; continue; }
      if (s.slice(i, i + 2) === '->') { parts.push(' → '); i += 2; continue; }
      if (s.slice(i, i + 2) === '<-') { parts.push(' ← '); i += 2; continue; }
      if (s[i] === '^') {
        i++;
        let sup = '';
        if (s[i] === '{') {
          let d = 1, k = i + 1;
          while (k < s.length && d > 0) { if (s[k] === '{') d++; else if (s[k] === '}') d--; k++; }
          sup = s.slice(i + 1, d === 0 ? k - 1 : k);
          i = k;
        } else {
          while (i < s.length && /[0-9+\-]/.test(s[i])) { sup += s[i]; i++; }
        }
        parts.push('<sup>' + esc(sup) + '</sup>');
        continue;
      }
      if (/[A-Za-z)\]]/.test(s[i])) {
        let ch = esc(s[i]); i++;
        let digits = '';
        while (i < s.length && /[0-9]/.test(s[i])) { digits += s[i]; i++; }
        parts.push(ch + (digits ? '<sub>' + esc(digits) + '</sub>' : ''));
        continue;
      }
      if (s[i] === '{' || s[i] === '}') { i++; continue; }
      parts.push(esc(s[i]));
      i++;
    }
    return '<span class="math-rm">' + parts.join('') + '</span>';
  };

  const splitTopLevel = (body, delim) => {
    const out = [];
    let cur = '', depth = 0, envDepth = 0, i = 0;
    while (i < body.length) {
      if (body[i] === '\\') {
        if (body.startsWith('\\begin{', i)) { envDepth++; cur += '\\begin{'; i += 7; continue; }
        if (body.startsWith('\\end{', i)) { if (envDepth > 0) envDepth--; cur += '\\end{'; i += 5; continue; }
        if (delim === '\\\\' && depth === 0 && envDepth === 0 && body[i + 1] === '\\') {
          out.push(cur); cur = ''; i += 2;
          // 跳过可选行距 [..]
          const m = body.slice(i).match(/^\s*\[[^\]]*\]/);
          if (m) i += m[0].length;
          continue;
        }
        cur += body.slice(i, i + 2);
        i += 2;
        continue;
      }
      if (body[i] === '{') depth++;
      else if (body[i] === '}' && depth > 0) depth--;
      if (delim === '&' && depth === 0 && envDepth === 0 && body[i] === '&') {
        out.push(cur); cur = ''; i++; continue;
      }
      cur += body[i];
      i++;
    }
    out.push(cur);
    return out;
  };

  const renderEnv = (env, body) => {
    let b = body;
    if (env === 'array') {
      const m = b.match(/^\s*\{[^{}]*\}/);
      if (m) b = b.slice(m[0].length);
    }
    const rawRows = splitTopLevel(b, '\\\\').map(r => r.replace(/\\hline\b|\\cline\{[^{}]*\}/g, '').trim());
    // 去掉末尾空行
    while (rawRows.length > 1 && !rawRows[rawRows.length - 1]) rawRows.pop();
    const rowsHtml = rawRows.map(row => {
      const cells = splitTopLevel(row, '&').map(c => '<td class="math-cell">' + _prettyTex(c) + '</td>');
      return '<tr>' + cells.join('') + '</tr>';
    }).join('');
    if (env === 'cases' || env === 'dcases') {
      return '<span class="math-cases"><span class="math-brace">{</span><table class="math-table">' + rowsHtml + '</table></span>';
    }
    if (env === 'rcases') {
      return '<span class="math-cases"><table class="math-table">' + rowsHtml + '</table><span class="math-brace">}</span></span>';
    }
    const matDelim = { pmatrix:['(',')'], bmatrix:['[',']'], Bmatrix:['{','}'], vmatrix:['|','|'], Vmatrix:['‖','‖'] };
    if (matDelim[env]) {
      const [l, r] = matDelim[env];
      return '<span class="math-matrix"><span class="math-delim">' + l + '</span><table class="math-table">' + rowsHtml + '</table><span class="math-delim">' + r + '</span></span>';
    }
    if (env === 'matrix' || env === 'smallmatrix' || env === 'array') {
      return '<span class="math-matrix"><table class="math-table">' + rowsHtml + '</table></span>';
    }
    if (env === 'gathered' || env === 'gather' || env === 'gather*' || env === 'multline' || env === 'multline*') {
      return '<table class="math-gathered">' + rowsHtml + '</table>';
    }
    return '<table class="math-aligned">' + rowsHtml + '</table>';
  };

  const parseSeq = (p, stopOnBrace) => {
    let chunks = [];
    let infix = null; // { kind: 'over'|'choose', left: ... }
    while (p < src.length) {
      if (stopOnBrace && src[p] === '}') { p++; break; }
      if (/\s/.test(src[p])) {
        p = skipWs(p);
        if (chunks.length && !chunks[chunks.length - 1].endsWith(' ')) chunks.push(' ');
        continue;
      }
      let atom = '';
      if (src[p] === '{') {
        const g = readGroup(p);
        p = g.pos;
        atom = _prettyTex(g.raw);
      } else if (src[p] === '\\') {
        let j = p + 1;
        if (j >= src.length) { p++; continue; }
        if (src[j] === '\\') { atom = '<br/>'; p = j + 1; }
        else if (!/[A-Za-z]/.test(src[j])) {
          const ch = src[j];
          p = j + 1;
          if (ch === ',' || ch === ';' || ch === ':' || ch === ' ') atom = ' ';
          else if (ch === '!') atom = '';
          else if (ch === '|') atom = '‖';
          else atom = esc(ch);
        } else {
          while (j < src.length && /[A-Za-z*]/.test(src[j])) j++;
          const cmd = src.slice(p + 1, j);
          p = j;
          if (cmd === 'over' || cmd === 'choose') {
            infix = { kind: cmd, left: chunks.join('') };
            chunks = [];
            continue;
          }
          if (_TEX_NOOP.has(cmd)) continue;
          if (cmd === 'tag' || cmd === 'label' || cmd === 'hspace' || cmd === 'vspace' || cmd === 'kern' || cmd === 'mkern') {
            if (src[skipWs(p)] === '{') p = readGroup(skipWs(p)).pos;
            continue;
          }
          if (_TEX_SIZE.has(cmd)) {
            const q = skipWs(p);
            if (src[q] === '.') p = q + 1;
            continue;
          }
          if (cmd === 'begin') {
            const eg = readGroup(skipWs(p));
            if (eg) {
              p = eg.pos;
              const env = eg.raw.trim();
              let depth = 1, k = p;
              while (k < src.length && depth > 0) {
                if (src.startsWith('\\begin{', k)) { depth++; k += 7; continue; }
                if (src.startsWith('\\end{', k)) {
                  const endG = readGroup(k + 4);
                  if (endG && endG.raw.trim() === env && depth === 1) {
                    atom = renderEnv(env, src.slice(p, k));
                    p = endG.pos;
                    depth = 0;
                    break;
                  }
                  if (endG) { depth--; k = endG.pos; continue; }
                }
                k++;
              }
              if (depth > 0) { atom = renderEnv(env, src.slice(p)); p = src.length; }
            }
          } else if (cmd === 'frac' || cmd === 'dfrac' || cmd === 'tfrac' || cmd === 'cfrac') {
            const a1 = readArg(p); p = a1.pos;
            const a2 = readArg(p); p = a2.pos;
            atom = '<span class="math-frac"><span class="math-num">' + _prettyTex(a1.raw) + '</span><span class="math-den">' + _prettyTex(a2.raw) + '</span></span>';
          } else if (cmd === 'binom' || cmd === 'dbinom' || cmd === 'tbinom') {
            const a1 = readArg(p); p = a1.pos;
            const a2 = readArg(p); p = a2.pos;
            atom = '<span class="math-matrix"><span class="math-delim">(</span><span class="math-frac"><span class="math-num" style="border-bottom:none">' + _prettyTex(a1.raw) + '</span><span class="math-den">' + _prettyTex(a2.raw) + '</span></span><span class="math-delim">)</span></span>';
          } else if (cmd === 'sqrt') {
            const opt = readBracket(p);
            if (opt) p = opt.pos;
            const a1 = readArg(p); p = a1.pos;
            atom = '<span class="math-sqrt">' +
              (opt ? '<sup class="math-root-n">' + _prettyTex(opt.raw) + '</sup>' : '') +
              '<span class="math-rad">√</span><span class="math-rad-body">' + _prettyTex(a1.raw) + '</span></span>';
          } else if (cmd === 'overset' || cmd === 'stackrel') {
            const a1 = readArg(p); p = a1.pos;
            const a2 = readArg(p); p = a2.pos;
            atom = '<span class="math-over"><span>' + _prettyTex(a1.raw) + '</span><span>' + _prettyTex(a2.raw) + '</span></span>';
          } else if (cmd === 'underset') {
            const a1 = readArg(p); p = a1.pos;
            const a2 = readArg(p); p = a2.pos;
            atom = '<span class="math-under"><span>' + _prettyTex(a2.raw) + '</span><span>' + _prettyTex(a1.raw) + '</span></span>';
          } else if (cmd === 'xrightarrow' || cmd === 'xleftarrow' || cmd === 'xRightarrow' || cmd === 'xLeftarrow' || cmd === 'xleftrightarrow' || cmd === 'xrightleftharpoons') {
            const opt = readBracket(p);
            if (opt) p = opt.pos;
            const a1 = readArg(p); p = a1.pos;
            const arrowMap = { xrightarrow:'→', xleftarrow:'←', xRightarrow:'⇒', xLeftarrow:'⇐', xleftrightarrow:'↔', xrightleftharpoons:'⇌' };
            atom = '<span class="math-over"><span>' + _prettyTex(a1.raw) + '</span><span>' + (arrowMap[cmd] || '→') + '</span></span>';
          } else if (cmd === 'overline' || cmd === 'bar') {
            const a1 = readArg(p); p = a1.pos;
            atom = '<span style="text-decoration:overline">' + _prettyTex(a1.raw) + '</span>';
          } else if (cmd === 'underline') {
            const a1 = readArg(p); p = a1.pos;
            atom = '<span style="text-decoration:underline">' + _prettyTex(a1.raw) + '</span>';
          } else if (cmd === 'vec' || cmd === 'overrightarrow') {
            const a1 = readArg(p); p = a1.pos;
            atom = '<span class="math-over"><span>→</span><span>' + _prettyTex(a1.raw) + '</span></span>';
          } else if (cmd === 'overleftarrow') {
            const a1 = readArg(p); p = a1.pos;
            atom = '<span class="math-over"><span>←</span><span>' + _prettyTex(a1.raw) + '</span></span>';
          } else if (cmd === 'overleftrightarrow') {
            const a1 = readArg(p); p = a1.pos;
            atom = '<span class="math-over"><span>↔</span><span>' + _prettyTex(a1.raw) + '</span></span>';
          } else if (cmd === 'hat' || cmd === 'widehat') {
            const a1 = readArg(p); p = a1.pos;
            atom = '<span class="math-over"><span>^</span><span>' + _prettyTex(a1.raw) + '</span></span>';
          } else if (cmd === 'tilde' || cmd === 'widetilde') {
            const a1 = readArg(p); p = a1.pos;
            atom = '<span class="math-over"><span>~</span><span>' + _prettyTex(a1.raw) + '</span></span>';
          } else if (cmd === 'dot') {
            const a1 = readArg(p); p = a1.pos;
            atom = '<span class="math-over"><span>˙</span><span>' + _prettyTex(a1.raw) + '</span></span>';
          } else if (cmd === 'ddot') {
            const a1 = readArg(p); p = a1.pos;
            atom = '<span class="math-over"><span>¨</span><span>' + _prettyTex(a1.raw) + '</span></span>';
          } else if (cmd === 'boxed') {
            const a1 = readArg(p); p = a1.pos;
            atom = '<span class="math-boxed">' + _prettyTex(a1.raw) + '</span>';
          } else if (cmd === 'cancel' || cmd === 'bcancel' || cmd === 'xcancel') {
            const a1 = readArg(p); p = a1.pos;
            atom = '<span class="math-cancel">' + _prettyTex(a1.raw) + '</span>';
          } else if (cmd === 'overbrace' || cmd === 'underbrace') {
            const a1 = readArg(p); p = a1.pos;
            atom = _prettyTex(a1.raw);
          } else if (cmd === 'phantom' || cmd === 'hphantom' || cmd === 'vphantom') {
            const a1 = readArg(p); p = a1.pos;
            atom = '<span style="visibility:hidden">' + _prettyTex(a1.raw) + '</span>';
          } else if (cmd === 'text' || cmd === 'textrm' || cmd === 'textsf' || cmd === 'mathrm' || cmd === 'rm' || cmd === 'operatorname') {
            const a1 = readArg(p); p = a1.pos;
            atom = '<span class="math-rm">' + esc(a1.raw) + '</span>';
          } else if (cmd === 'textbf' || cmd === 'mathbf' || cmd === 'bf' || cmd === 'boldsymbol' || cmd === 'bm') {
            const a1 = readArg(p); p = a1.pos;
            atom = '<span class="math-bf">' + _prettyTex(a1.raw) + '</span>';
          } else if (cmd === 'textit' || cmd === 'mathit' || cmd === 'it') {
            const a1 = readArg(p); p = a1.pos;
            atom = '<span class="math-it">' + _prettyTex(a1.raw) + '</span>';
          } else if (cmd === 'texttt' || cmd === 'mathtt') {
            const a1 = readArg(p); p = a1.pos;
            atom = '<span class="math-tt">' + esc(a1.raw) + '</span>';
          } else if (cmd === 'mathcal' || cmd === 'mathscr' || cmd === 'mathfrak') {
            const a1 = readArg(p); p = a1.pos;
            atom = '<span class="math-cal">' + _prettyTex(a1.raw) + '</span>';
          } else if (cmd === 'mathbb') {
            const a1 = readArg(p); p = a1.pos;
            const mapped = a1.raw.trim().split('').map(c => _TEX_BB[c] || esc(c)).join('');
            atom = '<span class="math-bb">' + mapped + '</span>';
          } else if (cmd === 'color') {
            const a1 = readArg(p); p = a1.pos;
            continue;
          } else if (cmd === 'textcolor') {
            const a1 = readArg(p); p = a1.pos;
            const a2 = readArg(p); p = a2.pos;
            const col = /^[A-Za-z0-9#(),.\s-]+$/.test(a1.raw) ? a1.raw.trim() : 'inherit';
            atom = '<span style="color:' + esc(col) + '">' + _prettyTex(a2.raw) + '</span>';
          } else if (cmd === 'ce') {
            const a1 = readArg(p); p = a1.pos;
            atom = renderCe(a1.raw);
          } else if (_TEX_OPS.has(cmd)) {
            atom = '<span class="math-op">' + cmd + '</span>';
          } else if (_TEX_SYM[cmd] !== undefined) {
            atom = _TEX_SYM[cmd];
          } else {
            atom = esc(cmd);
          }
        }
      } else if (src[p] === '~') {
        atom = ' '; p++;
      } else if (src[p] === '^' || src[p] === '_') {
        atom = '';
      } else {
        atom = esc(src[p]);
        p++;
      }

      // 收集紧随其后的上标、下标与撇号（支持 x_0^2 / x^2_0 / f'(x)）
      const sups = [], subs = [];
      while (true) {
        const q = skipWs(p);
        if (src[q] === "'") {
          let pr = '';
          let k = q;
          while (src[k] === "'") { pr += '′'; k++; }
          sups.push(pr);
          p = k;
        } else if (src[q] === '^') {
          const a = readArg(q + 1);
          sups.push(_prettyTex(a.raw));
          p = a.pos;
        } else if (src[q] === '_') {
          const a = readArg(q + 1);
          subs.push(_prettyTex(a.raw));
          p = a.pos;
        } else {
          break;
        }
      }
      if (sups.length && subs.length) {
        atom += '<span class="math-subsup"><span>' + sups.join('') + '</span><span>' + subs.join('') + '</span></span>';
      } else if (sups.length) {
        atom += '<sup>' + sups.join('') + '</sup>';
      } else if (subs.length) {
        atom += '<sub>' + subs.join('') + '</sub>';
      }
      if (atom) chunks.push(atom);
    }
    const body = chunks.join('');
    if (infix) {
      if (infix.kind === 'over') {
        return '<span class="math-frac"><span class="math-num">' + infix.left + '</span><span class="math-den">' + body + '</span></span>';
      }
      return '<span class="math-matrix"><span class="math-delim">(</span><span class="math-frac"><span class="math-num" style="border-bottom:none">' + infix.left + '</span><span class="math-den">' + body + '</span></span><span class="math-delim">)</span></span>';
    }
    return body;
  };

  return parseSeq(0, false).replace(/ {2,}/g, ' ').trim();
}

const _MATH_ENVS = new Set([
  'cases','dcases','rcases','aligned','align','align*','eqnarray','eqnarray*',
  'split','gathered','gather','gather*','multline','multline*','equation','equation*',
  'matrix','pmatrix','bmatrix','Bmatrix','vmatrix','Vmatrix','smallmatrix','array'
]);

function renderSimpleMd(text) {
  let s = String(text == null ? '' : text).replace(/\r\n?/g, '\n');
  const blocks = [];
  const inlines = [];
  const stashBlock = (htmlStr) => {
    const idx = blocks.length;
    blocks.push(htmlStr);
    return '\u0000BLOCK' + idx + '\u0000';
  };
  const stashInline = (htmlStr) => {
    const idx = inlines.length;
    inlines.push(htmlStr);
    return '\u0000INLINE' + idx + '\u0000';
  };

  // 1. 先保护 fenced 代码块与行内代码，防止其中的 $ 被误当成公式
  s = s.replace(/```([\s\S]*?)```/g, (_, code) =>
    stashBlock('<pre class="report-pre" style="margin:6px 0"><code>' + esc(code.trim()) + '</code></pre>')
  );
  s = s.replace(/`([^`\n]+)`/g, (_, code) =>
    stashInline('<code style="background:#e3eadc;padding:1px 4px;border-radius:3px">' + esc(code) + '</code>')
  );

  // 2. 逐字符扫描提取公式与转义 \$，避免 esc() 提前破坏 < > & '
  let out = '';
  let i = 0;
  const ESC_DOLLAR = '\u0000DOLLAR\u0000';
  while (i < s.length) {
    if (s[i] === '\\') {
      if (s[i + 1] === '$') {
        out += ESC_DOLLAR;
        i += 2;
        continue;
      }
      if (s[i + 1] === '[') {
        const end = s.indexOf('\\]', i + 2);
        if (end !== -1) {
          out += stashBlock('<div class="math-block">' + _prettyTex(s.slice(i + 2, end)) + '</div>');
          i = end + 2;
          continue;
        }
      }
      if (s[i + 1] === '(') {
        let j = i + 2, end = -1;
        while (j < s.length) {
          if (s[j] === '\n' && s[j + 1] === '\n') break;
          if (s[j] === '\\' && s[j + 1] === ')') { end = j; break; }
          j++;
        }
        if (end !== -1) {
          out += stashInline('<span class="math-inline">' + _prettyTex(s.slice(i + 2, end)) + '</span>');
          i = end + 2;
          continue;
        }
      }
      if (s.startsWith('\\begin{', i)) {
        const m = s.slice(i).match(/^\\begin\{([A-Za-z*]+)\}/);
        if (m && _MATH_ENVS.has(m[1])) {
          const env = m[1];
          let depth = 1, k = i + m[0].length, endIdx = -1;
          while (k < s.length) {
            if (s.startsWith('\\begin{', k)) {
              const bm = s.slice(k).match(/^\\begin\{([A-Za-z*]+)\}/);
              if (bm) { depth++; k += bm[0].length; continue; }
            }
            if (s.startsWith('\\end{', k)) {
              const em = s.slice(k).match(/^\\end\{([A-Za-z*]+)\}/);
              if (em) {
                depth--;
                if (depth === 0 && em[1] === env) { endIdx = k + em[0].length; break; }
                k += em[0].length;
                continue;
              }
            }
            k++;
          }
          if (endIdx !== -1) {
            out += stashBlock('<div class="math-block">' + _prettyTex(s.slice(i, endIdx)) + '</div>');
            i = endIdx;
            continue;
          }
        }
      }
      out += s[i];
      i++;
      continue;
    }
    if (s[i] === '$') {
      if (s[i + 1] === '$') {
        let j = i + 2, end = -1;
        while (j < s.length) {
          if (s[j] === '\\' && j + 1 < s.length) { j += 2; continue; }
          if (s[j] === '$' && s[j + 1] === '$') { end = j; break; }
          j++;
        }
        if (end !== -1) {
          out += stashBlock('<div class="math-block">' + _prettyTex(s.slice(i + 2, end)) + '</div>');
          i = end + 2;
          continue;
        }
      } else {
        let j = i + 1, end = -1;
        while (j < s.length) {
          if (s[j] === '\\' && j + 1 < s.length) { j += 2; continue; }
          if (s[j] === '\n' && s[j + 1] === '\n') break;
          if (s[j] === '$') { end = j; break; }
          j++;
        }
        if (end !== -1 && end > i + 1) {
          out += stashInline('<span class="math-inline">' + _prettyTex(s.slice(i + 1, end)) + '</span>');
          i = end + 1;
          continue;
        }
      }
    }
    out += s[i];
    i++;
  }

  // 3. 对剩余纯文本转义并做轻量 Markdown 排版
  s = esc(out).split(ESC_DOLLAR).join('$');
  // 兜底渲染未加 $ 包裹的裸上下标（如 B_a、a_{n+1}、x^2），避开多字母下划线标识符
  s = s.replace(/([A-Za-z0-9\)\]])\^\{([^{}]+)\}/g, '$1<sup>$2</sup>');
  s = s.replace(/([A-Za-z0-9\)\]])\^([0-9a-zA-Z+-])(?![0-9a-zA-Z])/g, '$1<sup>$2</sup>');
  s = s.replace(/([A-Za-z0-9\)\]])_\{([^{}]+)\}/g, '$1<sub>$2</sub>');
  s = s.replace(/([A-Za-z0-9\)\]])_([0-9a-zA-Z])(?![0-9a-zA-Z_])/g, '$1<sub>$2</sub>');
  s = s.replace(/\*\*([^*\n]+)\*\*/g, '<strong>$1</strong>');
  s = s.replace(/^####\s+(.+)$/gm, '<div style="font-weight:700;margin:5px 0 2px">$1</div>');
  s = s.replace(/^###\s+(.+)$/gm, '<div style="font-weight:700;margin:6px 0 2px">$1</div>');
  s = s.replace(/^##\s+(.+)$/gm, '<div style="font-weight:750;font-size:1.05em;margin:8px 0 3px">$1</div>');
  s = s.replace(/^#\s+(.+)$/gm, '<div style="font-weight:800;font-size:1.1em;margin:8px 0 4px">$1</div>');
  s = s.replace(/^[-*]\s+(.+)$/gm, '<div style="padding-left:12px">• $1</div>');
  // 块级公式/代码块前后紧邻的单个换行不额外插 <br/>
  s = s.replace(/\n(\u0000BLOCK\d+\u0000)/g, '$1');
  s = s.replace(/(\u0000BLOCK\d+\u0000)\n/g, '$1');
  s = s.replace(/\n/g, '<br/>');
  s = s.replace(/\u0000BLOCK(\d+)\u0000/g, (_, idx) => blocks[Number(idx)] || '');
  s = s.replace(/\u0000INLINE(\d+)\u0000/g, (_, idx) => inlines[Number(idx)] || '');
  return s;
}
function askTeacherWithContext(courseId, contextNote) {
  if (workspace) pausedWorkspace = workspace;
  workspace = null;
  stopPerfTimers();
  currentView = 'course';
  currentTab = 'teacher';
  teacherAttachedContext = String(contextNote || '').trim();
  document.querySelectorAll('#navTabs .tab').forEach(b => b.classList.toggle('active', b.getAttribute('data-tab') === 'teacher'));
  renderTopMidi();
  renderMain();
  const box = $('teacherPromptInput');
  if (box) box.focus();
}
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

function nearestSampleMidi(midi) {
  const ps = state && state.piano_samples;
  const avail = (ps && Array.isArray(ps.sample_midis) && ps.sample_midis.length) ? ps.sample_midis : [];
  if (!avail.length) return null;
  let best = avail[0];
  let bestDiff = Math.abs(midi - best);
  for (let i = 1; i < avail.length; i++) {
    const d = Math.abs(midi - avail[i]);
    if (d < bestDiff) { best = avail[i]; bestDiff = d; }
  }
  return best;
}

function loadPianoSample(sampleMidi) {
  if (pianoSampleCache.has(sampleMidi)) return Promise.resolve(pianoSampleCache.get(sampleMidi));
  if (pianoSampleLoading.has(sampleMidi)) return pianoSampleLoading.get(sampleMidi);
  const p = fetch('/piano/' + sampleMidi + '.mp3?token=' + encodeURIComponent(TOKEN))
    .then(r => { if (!r.ok) throw new Error('missing'); return r.arrayBuffer(); })
    .then(buf => ensureAudio().decodeAudioData(buf))
    .then(audioBuf => { pianoSampleCache.set(sampleMidi, audioBuf); return audioBuf; })
    .catch(() => null)
    .finally(() => pianoSampleLoading.delete(sampleMidi));
  pianoSampleLoading.set(sampleMidi, p);
  return p;
}

function preloadPianoSamples() {
  const ps = state && state.piano_samples;
  if (!ps || !ps.sample_midis || !ps.sample_midis.length) return;
  ps.sample_midis.forEach(m => {
    if (m >= 45 && m <= 84 && !pianoSampleCache.has(m)) loadPianoSample(m);
  });
}

function _playSynthPiano(midi, startTime, durSec, vel) {
  const ctx = ensureAudio();
  const freq = 440 * Math.pow(2, (midi - 69) / 12);
  const master = ctx.createGain();
  const filter = ctx.createBiquadFilter();
  filter.type = 'lowpass';
  filter.frequency.setValueAtTime(Math.min(11000, freq * (4.5 + vel * 5.0)), startTime);
  filter.frequency.exponentialRampToValueAtTime(Math.max(420, freq * 1.8), startTime + Math.max(0.4, durSec || 1.2));
  filter.Q.value = 0.8;

  const amp = 0.28 * Math.max(0.18, Math.min(1.0, vel));
  master.gain.setValueAtTime(0.0001, startTime);
  master.gain.linearRampToValueAtTime(amp, startTime + 0.006);
  const tail = durSec > 0 ? Math.max(0.22, durSec) : 2.6;
  master.gain.exponentialRampToValueAtTime(0.0008, startTime + tail);

  filter.connect(master);
  master.connect(ctx.destination);

  // 多泛音钢琴弦组 + 微失谐泛音，比单三角波更接近真实钢琴音色
  const partials = [
    {ratio: 1, type: 'triangle', gain: 1.0, detune: 0},
    {ratio: 2, type: 'sine', gain: 0.45, detune: 1.2},
    {ratio: 3, type: 'sine', gain: 0.22, detune: -1.5},
    {ratio: 4, type: 'sine', gain: 0.11, detune: 2.0},
    {ratio: 5, type: 'sine', gain: 0.05, detune: -2.0},
  ];
  const oscs = [];
  partials.forEach(p => {
    if (freq * p.ratio > 14000) return;
    const osc = ctx.createOscillator();
    const g = ctx.createGain();
    osc.type = p.type;
    osc.frequency.setValueAtTime(freq * p.ratio, startTime);
    osc.detune.setValueAtTime(p.detune, startTime);
    g.gain.setValueAtTime(p.gain, startTime);
    osc.connect(g);
    g.connect(filter);
    osc.start(startTime);
    osc.stop(startTime + tail + 0.05);
    oscs.push(osc);
  });
  return {
    stop(releaseTime) {
      try {
        const t = Math.max(ctx.currentTime, releaseTime || ctx.currentTime);
        master.gain.cancelScheduledValues(t);
        master.gain.setValueAtTime(Math.max(0.0008, master.gain.value || amp * 0.4), t);
        master.gain.exponentialRampToValueAtTime(0.0001, t + 0.22);
        oscs.forEach(o => { try { o.stop(t + 0.25); } catch (_) {} });
      } catch (_) {}
    }
  };
}

function _playSamplePiano(midi, sampleBuf, sampleMidi, startTime, durSec, vel) {
  const ctx = ensureAudio();
  const src = ctx.createBufferSource();
  src.buffer = sampleBuf;
  src.playbackRate.setValueAtTime(Math.pow(2, (midi - sampleMidi) / 12), startTime);
  const gain = ctx.createGain();
  const amp = 0.85 * Math.max(0.18, Math.min(1.0, vel));
  gain.gain.setValueAtTime(amp, startTime);
  if (durSec > 0) {
    gain.gain.setValueAtTime(amp, startTime + Math.max(0.08, durSec * 0.85));
    gain.gain.exponentialRampToValueAtTime(0.0008, startTime + Math.max(0.18, durSec + 0.22));
  }
  src.connect(gain);
  gain.connect(ctx.destination);
  src.start(startTime);
  if (durSec > 0) src.stop(startTime + Math.max(0.22, durSec + 0.26));
  return {
    stop(releaseTime) {
      try {
        const t = Math.max(ctx.currentTime, releaseTime || ctx.currentTime);
        gain.gain.cancelScheduledValues(t);
        gain.gain.setValueAtTime(Math.max(0.0008, gain.gain.value || amp), t);
        gain.gain.exponentialRampToValueAtTime(0.0001, t + 0.22);
        src.stop(t + 0.25);
      } catch (_) {}
    }
  };
}

function pianoNoteOn(midi, velocity = 0.8) {
  try {
    pianoNoteOff(midi);
    const ctx = ensureAudio();
    const t0 = ctx.currentTime;
    const vel = Math.max(0.15, Math.min(1.0, velocity > 1 ? velocity / 127 : velocity));
    const sm = nearestSampleMidi(midi);
    if (sm !== null && pianoSampleCache.has(sm)) {
      const voice = _playSamplePiano(midi, pianoSampleCache.get(sm), sm, t0, 0, vel);
      activeVoices.set(midi, voice);
      return;
    }
    if (sm !== null) loadPianoSample(sm);
    const voice = _playSynthPiano(midi, t0, 0, vel);
    activeVoices.set(midi, voice);
  } catch (_) {}
}

function pianoNoteOff(midi) {
  const voice = activeVoices.get(midi);
  if (!voice) return;
  activeVoices.delete(midi);
  try { voice.stop(); } catch (_) {}
}

function playTone(midi, durSec = 0.45, delaySec = 0, velocity = 0.78) {
  try {
    const ctx = ensureAudio();
    const t0 = ctx.currentTime + delaySec;
    const vel = Math.max(0.15, Math.min(1.0, velocity > 1 ? velocity / 127 : velocity));
    const sm = nearestSampleMidi(midi);
    if (sm !== null && pianoSampleCache.has(sm)) {
      _playSamplePiano(midi, pianoSampleCache.get(sm), sm, t0, Math.max(0.12, durSec), vel);
      return;
    }
    if (sm !== null) {
      loadPianoSample(sm);
    }
    _playSynthPiano(midi, t0, Math.max(0.12, durSec), vel);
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
function sendAction(type, payload) {
  return postAction(Object.assign({ type }, payload || {}));
}
async function fetchState() {
  try {
    const res = await fetch('/api/state?token=' + encodeURIComponent(TOKEN));
    const j = await res.json();
    if (j && j.ok) {
      state = j.state;
      applyTheme(state.theme || {});
      renderTopMidi();
      // 沉浸模式下不要被后台 SSE update 反复整页重建 DOM，否则输入法/打字会频繁卡顿掉字
      if (!workspace && !immersiveMode) {
        renderMain();
      } else if (immersiveMode && immersiveMode.kind === 'practice') {
        const subObj = state && state[immersiveMode.subject];
        const srvEx = subObj && subObj.current_exercise;
        const localEx = immersiveMode.currentExercise;
        const sameEx = !!(srvEx && (
          (localEx && localEx.id && srvEx.id === localEx.id) ||
          (!localEx && subObj.selected_module === immersiveMode.moduleId)
        ));
        let needRender = false;
        if (sameEx && srvEx.teacher_confirmed && !immersiveMode.teacherConfirmed) {
          immersiveMode.teacherConfirmed = true;
          if (localEx) localEx.teacher_confirmed = true;
          else immersiveMode.currentExercise = srvEx;
          needRender = true;
        }
        if (!immersiveMode.genBusy && subObj && Array.isArray(subObj.exercise_queue)) {
          const oldLen = Array.isArray(immersiveMode.queue) ? immersiveMode.queue.length : 0;
          if (subObj.exercise_queue.length !== oldLen && subObj.selected_module === immersiveMode.moduleId) {
            immersiveMode.queue = subObj.exercise_queue.slice();
            needRender = true;
          }
        }
        if (needRender) renderImmersiveOverlay();
      }
    }
  } catch (_) {}
}
function applyTheme(_t) {
  // 长期课程页面统一采用 OEP 暖纸深森绿排版风格，不再被暗色主题覆盖
}

function renderSidebarNav() {
  if (!state) return;
  const ac = state.active_course || 'music';
  document.querySelectorAll('.sidebar .nav-item[data-view]').forEach(btn => {
    const v = btn.getAttribute('data-view');
    const isAct = (currentView === v);
    btn.classList.toggle('active', isAct);
    if (isAct) btn.setAttribute('aria-current', 'page');
    else btn.removeAttribute('aria-current');
  });
  const list = $('courseNavList');
  if (!list) return;
  const catalog = state.courses_catalog || [];
  list.innerHTML = '';
  catalog.forEach(item => {
    if (!item.enabled) return;
    const btn = document.createElement('button');
    btn.className = 'nav-item' + (currentView === 'course' && ac === item.id ? ' active' : '');
    if (currentView === 'course' && ac === item.id) btn.setAttribute('aria-current', 'page');
    btn.innerHTML =
      '<span class="nav-code">' + esc(item.short_label || item.id.toUpperCase()) + '</span>' +
      '<span>' + esc(item.name) + '</span>';
    btn.onclick = async () => {
      workspace = null;
      stopPerfTimers();
      currentView = 'course';
      if (item.id !== ac) {
        await postAction({type: 'set_active_course', course: item.id});
      }
      await fetchState();
    };
    list.appendChild(btn);
  });
}

function renderTopMidi() {
  if (!state) return;
  renderSidebarNav();
  const ac = state.active_course || 'music';
  const catalog = state.courses_catalog || [];
  const activeDesc = catalog.find(x => x.id === ac);
  if ($('headerCourseLabel')) {
    const viewLabels = {
      overview: '跨学科学习总览',
      external: '外部题目问答',
      teacher: '授课教师',
      style: '教师风格',
      models: '模型配置',
      modules: '课程管理',
    };
    $('headerCourseLabel').textContent = currentView === 'course'
      ? (activeDesc ? activeDesc.name : '长期课程')
      : (viewLabels[currentView] || '长期课程');
  }
  if ($('courseTopbar')) {
    $('courseTopbar').style.display = (currentView === 'course') ? 'flex' : 'none';
  }
  if ($('activeCourseTitle') && activeDesc) {
    $('activeCourseTitle').textContent = activeDesc.name;
  }
  const GAOKAO_SUBJS = ['oep', 'physics', 'chinese', 'chemistry', 'biology', 'gaokao_english'];
  if ($('navTabs')) {
    $('navTabs').style.display = GAOKAO_SUBJS.includes(ac) ? 'none' : 'flex';
  }
  document.querySelectorAll('#subjSwitch .subj-btn').forEach(b => {
    b.classList.toggle('active', b.getAttribute('data-course') === ac);
  });
  if ($('midiBar')) $('midiBar').style.display = (currentView === 'course' && ac === 'music') ? 'flex' : 'none';
  if ($('litBookBar')) $('litBookBar').style.display = (currentView === 'course' && ac === 'literature') ? 'flex' : 'none';
  if ($('engStatusBar')) $('engStatusBar').style.display = (currentView === 'course' && ac === 'english') ? 'flex' : 'none';

  const gaokaoMeta = {
    oep: ['高考数学', 'M01'],
    physics: ['高考物理', 'P03'],
    chinese: ['高考语文', 'C03'],
    chemistry: ['高考化学', 'H01'],
    biology: ['高考生物', 'B01'],
    gaokao_english: ['高考英语', 'E01'],
  };
  if (gaokaoMeta[ac]) {
    const sub = state[ac] || {};
    const [lbl, defMod] = gaokaoMeta[ac];
    if ($('stageBadge')) $('stageBadge').textContent = lbl + ' · ' + (sub.selected_module || defMod);
    return;
  }

  if (ac === 'literature') {
    const ls = state.lit_snapshot || {};
    if ($('stageBadge')) $('stageBadge').textContent = '文学素养 · Stage ' + (ls.stage || 0);
    const shelf = ls.bookshelf || [];
    const ab = shelf.find(b => b.id === ls.active_book_id) || shelf[0];
    if ($('litActiveBookPill')) {
      $('litActiveBookPill').textContent = ab ? ('📖 《' + ab.title + '》') : '📖 自选阅读（未添加书目）';
    }
    return;
  }

  if (ac === 'english') {
    const es = state.eng_snapshot || {};
    const stages = (state.eng_meta && state.eng_meta.stages) || [];
    const curSt = es.stage || 0;
    const stInfo = stages.find(s => s.stage === curSt) || {};
    if ($('stageBadge')) $('stageBadge').textContent = '英语素养 · Stage ' + curSt + (stInfo.cefr ? (' (' + stInfo.cefr + ')') : '');
    const pl = es.placement || {};
    if ($('engPlacementPill')) {
      $('engPlacementPill').textContent = pl.done ? ('摸底定级：Stage ' + pl.stage + ' · ' + pl.score + '分') : '尚未摸底定级';
    }
    return;
  }

  const snap = state.snapshot || {};
  if ($('stageBadge')) $('stageBadge').textContent = '音乐素养 · Stage ' + (snap.stage || 0);
  const ps = state.piano_samples || {};
  const psBtn = $('btnPianoSamples');
  if (psBtn) {
    if (ps.installed) {
      psBtn.textContent = '🎹 真钢琴音源已就绪';
      psBtn.classList.add('btn-ok');
      psBtn.disabled = false;
      preloadPianoSamples();
    } else if (ps.downloading) {
      psBtn.textContent = '⬇ 下载中 ' + (ps.progress || 0) + '%';
      psBtn.classList.remove('btn-ok');
      psBtn.disabled = true;
    } else {
      psBtn.textContent = ps.error ? '🎹 重试下载钢琴音源' : '🎹 下载真钢琴音源';
      psBtn.classList.remove('btn-ok');
      psBtn.disabled = false;
    }
  }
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
  if (currentView === 'overview') { renderOverviewView(area); return; }
  if (currentView === 'external') { renderExternalView(area); return; }
  if (currentView === 'teacher') { renderTeacherView(area, null); return; }
  if (currentView === 'style') { renderStyleView(area); return; }
  if (currentView === 'models') { renderModelsView(area); return; }
  if (currentView === 'modules') { renderModulesView(area); return; }
  if (workspace) {
    if (workspace.mode === 'theory') renderTheoryWorkspace(area);
    else if (workspace.mode === 'literature') renderLitWorkspace(area);
    else if (workspace.mode === 'eng_placement') renderEngPlacementWorkspace(area);
    else if (workspace.mode === 'eng_drill') renderEngDrillWorkspace(area);
    else if (workspace.mode === 'eng_writing') renderEngWritingWorkspace(area);
    else renderPerfWorkspace(area);
    return;
  }
  const ac = state.active_course || 'music';
  if (immersiveMode) { renderImmersiveOverlay(); return; }
  const oldOv = document.getElementById('immersiveOverlayRoot');
  if (oldOv) oldOv.remove();
  if (currentTab === 'teacher') { renderTeacherView(area, ac); return; }
  if (ac === 'oep') { renderScienceModuleView(area, ac); _bindBasicModeToggles(area); return; }
  if (ac === 'physics') { renderPhysicsModuleView(area); _bindBasicModeToggles(area); return; }
  if (ac === 'chinese') { renderChineseModuleView(area); _bindBasicModeToggles(area); return; }
  if (ac === 'chemistry') { renderChemistryModuleView(area); _bindBasicModeToggles(area); return; }
  if (ac === 'biology') { renderBiologyModuleView(area); _bindBasicModeToggles(area); return; }
  if (ac === 'gaokao_english') { renderGaokaoEnglishModuleView(area); _bindBasicModeToggles(area); return; }
  if (ac === 'literature') {
    if (currentTab === 'today') renderLitToday(area);
    else if (currentTab === 'outline') renderLitOutline(area);
    else renderLitArchive(area);
    return;
  }
  if (ac === 'english') {
    if (currentTab === 'today') renderEngToday(area);
    else if (currentTab === 'outline') renderEngOutline(area);
    else renderEngArchive(area);
    return;
  }
  if (ac !== 'music') {
    renderCustomCourseView(area, ac);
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

let handinCourse = 'music';

async function openHandinPreview(course = 'music') {
  handinCourse = course;
  const actMap = {music: 'preview_daily_report', literature: 'lit_preview_daily_report', english: 'eng_preview_daily_report'};
  const res = await postAction({type: actMap[course] || 'preview_daily_report'});
  if (!res.ok) return;
  $('handinPreviewText').textContent = res.prompt || '';
  const eBox = $('handinEphemeralBox');
  if ((course === 'literature' || course === 'english') && res.ephemeral_context) {
    eBox.style.display = 'block';
    eBox.open = false;
    $('handinEphemeralSummary').textContent = `查看临时贴入的原文参考（约 ${res.ephemeral_context.length} 字 · 仅本轮人设点评可见，不写入长期聊天记录）`;
    $('handinEphemeralText').textContent = res.ephemeral_context;
  } else {
    eBox.style.display = 'none';
    $('handinEphemeralText').textContent = '';
  }
  $('handinModal').classList.add('open');
}
$('btnCloseModal').onclick = $('btnCancelHandin').onclick = () => $('handinModal').classList.remove('open');
$('btnConfirmHandin').onclick = async () => {
  $('handinModal').classList.remove('open');
  const subMap = {music: 'submit_daily_report', literature: 'lit_submit_daily_report', english: 'eng_submit_daily_report'};
  const res = await postAction({type: subMap[handinCourse] || 'submit_daily_report'});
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
    let down = false;
    k.onmousedown = () => { down = true; pianoNoteOn(m, 0.82); onDown(m); };
    k.onmouseup = () => { if (down) { down = false; pianoNoteOff(m); onUp && onUp(m); } };
    k.onmouseleave = () => { if (down) { down = false; pianoNoteOff(m); onUp && onUp(m); } };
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
    autoPhases: new Set(sess.auto_generated_phases || ['drills', 'quiz']),
    idx: 0,
    drillResults: [],
    lastDrillResults: null,
    quizResults: [],
    lastQuizResults: null,
    loopPractice: false,
    loopCount: 0,
    replays: 0,
    itemMissed: false,
    _advancing: false,
    autoPlayTimer: null,
    itemStartedAt: performance.now(),
    chordHeld: new Set(),
    rhythmTaps: [],
    melodyBuffer: [],
    feedback: '',
    summary: null,
  };
  renderMain();
}

function isTheoryEarItem(item) {
  if (!item) return false;
  return ['ear_direction', 'ear_step_skip', 'ear_interval', 'ear_choice', 'ear_rhythm_tap', 'ear_melody_playback'].includes(item.kind);
}

function clearTheoryAutoPlay() {
  if (workspace && workspace.autoPlayTimer) {
    clearTimeout(workspace.autoPlayTimer);
    workspace.autoPlayTimer = null;
  }
}

function playTheoryItemAudio(item, isManualReplay = false) {
  if (!item || !workspace || workspace.mode !== 'theory') return;
  if (isManualReplay) workspace.replays += 1;
  if (['ear_direction', 'ear_step_skip', 'ear_interval', 'ear_choice'].includes(item.kind)) {
    (item.target.play || []).forEach((stepItem, i) => {
      if (Array.isArray(stepItem)) {
        stepItem.forEach(m => playTone(m, 0.75, i * 0.75));
      } else {
        playTone(stepItem, 0.5, i * 0.55);
      }
    });
  } else if (item.kind === 'ear_rhythm_tap') {
    const step = 60 / (item.target.bpm || 66);
    (item.target.beats || []).forEach(b => playClick(b === 0, b * step));
  } else if (item.kind === 'ear_melody_playback') {
    (item.target.play || []).forEach((m, i) => playTone(m, 0.45, i * 0.5));
  }
  if (isManualReplay) renderMain();
}

function scheduleTheoryAutoPlay() {
  clearTheoryAutoPlay();
  const w = workspace;
  if (!w || w.mode !== 'theory' || (w.phase !== 'drills' && w.phase !== 'quiz')) return;
  const item = currentTheoryItem();
  if (!isTheoryEarItem(item)) return;
  const expectPhase = w.phase;
  const expectIdx = w.idx;
  const expectId = item.id;
  w.autoPlayTimer = setTimeout(() => {
    if (!workspace || workspace.mode !== 'theory') return;
    if (workspace.phase !== expectPhase || workspace.idx !== expectIdx) return;
    const cur = currentTheoryItem();
    if (!cur || cur.id !== expectId) return;
    playTheoryItemAudio(cur, false);
  }, 300);
}

function currentTheoryItem() {
  if (!workspace || workspace.mode !== 'theory') return null;
  const list = workspace.phase === 'quiz' ? workspace.quiz : workspace.drills;
  return list[workspace.idx] || null;
}

function renderTheoryWorkspace(area) {
  const w = workspace;
  const item = currentTheoryItem();
  const isAutoPhase = w.autoPhases && w.autoPhases.has(w.phase);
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
          <div class="card-title">${w.phase==='quiz'?'限时小测':'交互练习'} (${w.idx+1} / ${list.length})${w.loopPractice && w.loopCount > 0 ? ` · 第 ${w.loopCount + 1} 轮` : ''}</div>
          <div class="row">
            <span class="pill">${item.hint || ''}</span>
            <button class="btn" id="btnAskTheoryTeacher">带题问教师</button>
          </div>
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

  const canAdvanceAfterLoop = isAutoPhase && w.loopPractice && w.loopCount >= 1;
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
      ${isAutoPhase ? `<button class="btn ${w.loopPractice ? 'btn-ok' : ''}" id="btnToggleTheoryLoop">${w.loopPractice ? '🔁 循环练习: 开' : '🔁 循环练习: 关'}</button>` : ''}
      ${canAdvanceAfterLoop ? `<button class="btn btn-primary" id="btnFinishTheoryLoop">${w.phase === 'drills' ? '进入下一阶段 →' : '结束循环并结算 →'}</button>` : ''}
      <button class="btn" id="btnRerollTheory">🎲 换一组新题</button>
    </div>
    ${body}
  `;

  $('btnExitWs').onclick = () => { clearTheoryAutoPlay(); workspace = null; fetchState(); };
  if ($('btnToggleTheoryLoop')) $('btnToggleTheoryLoop').onclick = () => {
    w.loopPractice = !w.loopPractice;
    renderMain();
  };
  if ($('btnFinishTheoryLoop')) $('btnFinishTheoryLoop').onclick = async () => {
    clearTheoryAutoPlay();
    if (w.phase === 'drills') {
      w.phase = 'quiz'; w.idx = 0; w.loopCount = 0; w.replays = 0; w.itemMissed = false; w.feedback = '';
      w.itemStartedAt = performance.now();
      renderMain();
      scheduleTheoryAutoPlay();
    } else {
      await finishTheoryWithLastResults();
    }
  };
  $('btnRerollTheory').onclick = async () => {
    clearTheoryAutoPlay();
    await startTheory(w.unitId, 'lesson');
    if (workspace && workspace.mode === 'theory') {
      workspace.phase = 'drills'; workspace.idx = 0; workspace.itemStartedAt = performance.now();
      renderMain();
      scheduleTheoryAutoPlay();
    }
  };
  if ($('btnAskTheoryTeacher') && item) {
    $('btnAskTheoryTeacher').onclick = () => {
      askTeacherWithContext('music', '我在音乐乐理单元 ' + (w.unitId || '') + ' 做这道题时不太确定，请先给轻提示：\n题目：' + (item.prompt || '') + (item.hint ? ('\n提示：' + item.hint) : ''));
    };
  }
  if ($('btnGoDrills')) $('btnGoDrills').onclick = () => {
    w.phase = 'drills'; w.idx = 0; w.loopCount = 0; w.replays = 0; w.itemMissed = false; w.feedback = '';
    w.itemStartedAt = performance.now();
    renderMain();
    scheduleTheoryAutoPlay();
  };
  if ($('btnBackToday')) $('btnBackToday').onclick = () => { clearTheoryAutoPlay(); workspace = null; fetchState(); };
  if ($('btnPlayEar')) $('btnPlayEar').onclick = () => playTheoryItemAudio(item, true);
  document.querySelectorAll('.ear-choice').forEach(btn => {
    btn.onclick = () => recordTheoryAnswer(btn.getAttribute('data-val') === item.target.answer);
  });
  if ($('btnPlayRhythm')) $('btnPlayRhythm').onclick = () => playTheoryItemAudio(item, true);
  if ($('btnSubmitRhythm')) $('btnSubmitRhythm').onclick = async () => {
    const r = await postAction({type: 'grade_rhythm_tap', beats: item.target.beats, tapped_ms: w.rhythmTaps, bpm: item.target.bpm});
    recordTheoryAnswer(Boolean(r && r.passed));
  };
  if ($('btnPlayMelody')) $('btnPlayMelody').onclick = () => playTheoryItemAudio(item, true);
  if ($('btnClearMelody')) $('btnClearMelody').onclick = () => { w.melodyBuffer = []; renderMain(); };
  bindVirtualPiano((m) => handleTheoryMidi(m, true), (m) => handleTheoryMidi(m, false));
}

async function finishTheoryWithLastResults() {
  const w = workspace;
  if (!w || w.mode !== 'theory') return;
  const finalResults = [
    ...(w.lastDrillResults || w.drillResults || []),
    ...(w.lastQuizResults || w.quizResults || []),
  ];
  const res = await postAction({type: 'finish_theory_session', unit_id: w.unitId, results: finalResults});
  w.phase = 'done';
  w.summary = res.result || null;
  renderMain();
}

async function handleTheoryMidi(midi, isOn) {
  if (isOn) activeMidiKeys.add(midi); else activeMidiKeys.delete(midi);
  const item = currentTheoryItem();
  if (!item || !isOn || (workspace && workspace._advancing)) { renderMain(); return; }

  if (item.kind === 'note_name_to_key' || item.kind === 'staff_to_key') {
    const target = item.target.midis[0];
    const ok = midi === target;
    flashKeys.set(midi, ok ? 'ok' : 'err');
    recordTheoryAnswer(ok, ok ? '✓ 正确' : `✗ 按成了 ${midiName(midi)}，正确是 ${midiName(target)}，请重按`);
  } else if (item.kind === 'chord_to_keys') {
    workspace.chordHeld.add(midi);
    const need = item.target.midis;
    if (need.every(x => workspace.chordHeld.has(x))) {
      need.forEach(x => flashKeys.set(x, 'ok'));
      recordTheoryAnswer(true, '✓ 和弦按奏正确');
    } else if (!need.includes(midi)) {
      flashKeys.set(midi, 'err');
      recordTheoryAnswer(false, `✗ 包含和弦外音 ${midiName(midi)}，请重新按奏`);
    } else {
      renderMain();
    }
  } else if (item.kind === 'ear_rhythm_tap') {
    workspace.rhythmTaps.push(performance.now());
    if (workspace.rhythmTaps.length >= item.target.beats.length) {
      const r = await postAction({type: 'grade_rhythm_tap', beats: item.target.beats, tapped_ms: workspace.rhythmTaps, bpm: item.target.bpm});
      recordTheoryAnswer(Boolean(r && r.passed), (r && r.passed) ? '✓ 节奏准确' : '✗ 节奏偏差较大，请重敲一次');
    } else {
      renderMain();
    }
  } else if (item.kind === 'ear_melody_playback') {
    workspace.melodyBuffer.push(midi);
    if (workspace.melodyBuffer.length >= item.target.play.length) {
      const r = await postAction({type: 'grade_melody_playback', expected: item.target.play, played: workspace.melodyBuffer});
      recordTheoryAnswer(Boolean(r && r.passed), (r && r.passed) ? '✓ 旋律模弹正确' : '✗ 音高顺序有误，请重弹一次');
    } else {
      renderMain();
    }
  }
}

async function recordTheoryAnswer(correct, msg = '') {
  const w = workspace;
  const item = currentTheoryItem();
  if (!item || w._advancing) return;

  // 按错不视为完成，停留在当前题等待修正；同时标记本题曾出错以保真实首答准确率
  if (!correct) {
    w.itemMissed = true;
    w.feedback = msg || '✗ 按错了，再试一次';
    w.chordHeld = new Set();
    w.rhythmTaps = [];
    w.melodyBuffer = [];
    renderMain();
    setTimeout(() => {
      if (!workspace || workspace.mode !== 'theory' || workspace._advancing) return;
      flashKeys.clear();
      renderMain();
    }, 600);
    return;
  }

  w._advancing = true;
  const phaseBuf = w.phase === 'quiz' ? w.quizResults : w.drillResults;
  phaseBuf.push({
    id: item.id, kind: item.kind, prompt: item.prompt, target: item.target,
    is_core_staff: Boolean(item.is_core_staff), correct: !w.itemMissed,
    response_ms: performance.now() - w.itemStartedAt, replays: w.replays,
  });
  w.feedback = w.itemMissed ? '✓ 修正通过' : (msg || '✓ 正确');
  renderMain();
  setTimeout(async () => {
    if (!workspace || workspace.mode !== 'theory') return;
    flashKeys.clear();
    w._advancing = false;
    w.feedback = '';
    w.replays = 0;
    w.itemMissed = false;
    w.chordHeld = new Set();
    w.rhythmTaps = [];
    w.melodyBuffer = [];
    w.idx += 1;
    const list = w.phase === 'quiz' ? w.quiz : w.drills;
    if (w.idx >= list.length) {
      if (w.phase === 'drills') {
        w.lastDrillResults = w.drillResults.slice();
      } else {
        w.lastQuizResults = w.quizResults.slice();
      }
      if (w.loopPractice && w.autoPhases && w.autoPhases.has(w.phase)) {
        // 开启循环练习：本轮不进入下一阶段，保留最后一次结果并从头重新生成本阶段
        w.loopCount += 1;
        const rr = await postAction({type: 'reroll_theory_phase', unit_id: w.unitId, phase: w.phase});
        if (!workspace || workspace.mode !== 'theory') return;
        if (rr && rr.ok && Array.isArray(rr.items) && rr.items.length) {
          if (w.phase === 'quiz') w.quiz = rr.items;
          else w.drills = rr.items;
        }
        if (w.phase === 'quiz') w.quizResults = [];
        else w.drillResults = [];
        w.idx = 0;
        w.feedback = `✓ 第 ${w.loopCount} 轮完成，已重新开始（总分按最后一次判定）`;
        w.itemStartedAt = performance.now();
        renderMain();
        scheduleTheoryAutoPlay();
        return;
      }
      if (w.phase === 'drills') {
        w.phase = 'quiz'; w.idx = 0; w.loopCount = 0; w.itemStartedAt = performance.now();
        renderMain();
        scheduleTheoryAutoPlay();
        return;
      } else {
        await finishTheoryWithLastResults();
        return;
      }
    } else {
      w.itemStartedAt = performance.now();
      renderMain();
      scheduleTheoryAutoPlay();
    }
  }, 700);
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
    loopPractice: false,
    loopCount: 0,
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
    loopPractice: false,
    loopCount: 0,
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
      <button class="btn" id="btnAskPerfTeacher">问授课教师</button>
      <button class="btn" id="btnExitPerf">← 退出练琴</button>
      <div class="phase-bar">
        ${w.exercises.map((e, i) => `
          <button class="phase-step ${i===w.exIdx?'active':''} ${w.takeResults[i] && w.takeResults[i].grade!=='fail'?'done':''}" onclick="switchPerfEx(${i})">
            ${i+1}. ${e.title}
          </button>
        `).join('')}
      </div>
      <div class="spacer"></div>
      ${ex.auto_generated ? `<button class="btn ${w.loopPractice?'btn-ok':''}" id="btnTogglePerfLoop">${w.loopPractice ? '🔁 循环练习: 开' : '🔁 循环练习: 关'}</button>` : ''}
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
          <button class="btn" data-slow-step="0.6" title="慢练拆解 60%">60%</button>
          <button class="btn" data-slow-step="0.8" title="提速巩固 80%">80%</button>
          <button class="btn" data-slow-step="1.0" title="原速检验 100%">100%</button>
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

  if ($('btnAskPerfTeacher')) {
    $('btnAskPerfTeacher').onclick = () => {
      const ex = (workspace && workspace.session && workspace.session.exercises && workspace.session.exercises[workspace.exIdx]) || {};
      askTeacherWithContext('music', '我在音乐演奏单元 ' + (workspace.unitId || '') + ' 练习「' + (ex.title || '当前曲目') + '」时遇到卡点，请给我练琴拆解建议和轻提示。');
    };
  }
  $('btnExitPerf').onclick = () => { stopPerfTimers(); workspace = null; fetchState(); };
  if ($('btnTogglePerfLoop')) $('btnTogglePerfLoop').onclick = () => {
    w.loopPractice = !w.loopPractice;
    renderMain();
  };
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
  document.querySelectorAll('[data-slow-step]').forEach(btn => {
    btn.onclick = () => {
      w.bpmRatio = Number(btn.getAttribute('data-slow-step')) || 1.0;
      renderMain();
    };
  });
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
  workspace.lastResult = workspace.takeResults[i] || null;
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
    w.takeResults[w.exIdx] = res.result;
    if (w.loopPractice && ex.auto_generated) {
      w.loopCount = (w.loopCount || 0) + 1;
      const rr = await postAction({type: 'new_sight_reading', unit_id: w.unitId});
      if (workspace && workspace.mode === 'performance' && rr && rr.ok && rr.exercise) {
        w.exercises[w.exIdx] = rr.exercise;
        initPerfFollower();
      }
    }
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

// ---------------- 文学素养视图与交互 ----------------
let litOutlineStage = null;
let litAddOpen = false;
let litRecLoading = false;
let litCoreadBooks = null;
let litJobCallbacks = new Map();

function escHtml(s) {
  return String(s || '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}

function litGenreLabel(gid) {
  const genres = (state.lit_meta && state.lit_meta.genres) || [];
  const hit = genres.find(g => g.id === gid);
  return hit ? hit.label : '自由不限';
}

function litPollJob(jobId, onDone) {
  litJobCallbacks.set(jobId, onDone);
  const timer = setInterval(async () => {
    if (!litJobCallbacks.has(jobId)) { clearInterval(timer); return; }
    const res = await postAction({type: 'lit_job_status', job_id: jobId});
    if (res && res.ok && res.status === 'done') {
      clearInterval(timer);
      const cb = litJobCallbacks.get(jobId);
      litJobCallbacks.delete(jobId);
      if (cb) cb(res);
    }
  }, 1200);
}

function renderLitToday(area) {
  const ls = state.lit_snapshot || {};
  const meta = state.lit_meta || {};
  const genres = meta.genres || [];
  const units = meta.units || [];
  const stages = meta.stages || [];
  const curStage = ls.stage || 0;
  const stMeta = stages.find(s => s.stage === curStage) || stages[0] || {};
  const shelf = ls.bookshelf || [];
  const activeBook = shelf.find(b => b.id === ls.active_book_id) || shelf[0] || null;
  const rTrack = (ls.tracks && ls.tracks.reading) || {unlocked_units: ['0.1'], unit_best_scores: {}};
  const unlocked = new Set(rTrack.unlocked_units || ['0.1']);
  const recs = ls.recommendations || [];
  const rAvg = ls.rubric_avg || {};
  const dimLabels = meta.dim_labels || {comprehension:'文本抓准度', evidence:'原文证据力', craft:'技法与结构眼力', reflection:'独立思辨与输出'};
  const dims = meta.dims || ['comprehension', 'evidence', 'craft', 'reflection'];
  const todaySes = ls.today_sessions || [];
  const weakItems = ls.weak_items || [];
  const latestInsp = ls.latest_inspected;

  const genreOpts = genres.map(g =>
    `<option value="${g.id}" ${g.id === (ls.preferred_genre || 'free') ? 'selected' : ''}>${escHtml(g.label)}</option>`
  ).join('');

  const unitOpts = stages.map(st => {
    const grp = units.filter(u => u.stage === st.stage).map(u => {
      const ok = unlocked.has(u.id);
      const best = (rTrack.unit_best_scores || {})[u.id];
      const tag = best ? ` [${best.score}分]` : (ok ? '' : ' [未解锁]');
      return `<option value="${u.id}" ${ok ? '' : 'disabled'}>${u.id} ${escHtml(u.title)}${tag}</option>`;
    }).join('');
    return `<optgroup label="Stage ${st.stage}">${grp}</optgroup>`;
  }).join('');

  const shelfHtml = shelf.length ? shelf.map(b => {
    const isAct = activeBook && b.id === activeBook.id;
    return `
      <div class="book-item ${isAct ? 'active' : ''}" data-select-book="${escHtml(b.id)}">
        <div>
          <div style="font-weight:600">《${escHtml(b.title)}》 <span class="dim">${escHtml(b.author || '')}</span></div>
          <div class="hint-gray">${escHtml(litGenreLabel(b.genre))}${b.current_chapter ? ' · ' + escHtml(b.current_chapter) : ''} · 已练 ${b.sessions_count || 0} 次</div>
        </div>
        <div class="row">
          ${isAct ? '<span class="badge badge-pass">在读</span>' : ''}
          <button class="btn" data-remove-book="${escHtml(b.id)}" style="padding:3px 8px;font-size:11.5px">移除</button>
        </div>
      </div>`;
  }).join('') : '<div class="dim">书架还是空的——加一本你正在读的书（纪实、非虚构、奇幻、小说都可以），或者先让系统按偏好给你推荐。</div>';

  const addFormHtml = litAddOpen ? `
    <div style="padding:10px;border:1px dashed var(--border);border-radius:8px;display:flex;flex-direction:column;gap:8px;background:var(--bg-sub)">
      <div class="row">
        <input class="input" id="litNewTitle" placeholder="书名（必填，如：江城 / 地海巫师 / 万历十五年）" style="flex:2;min-width:180px" />
        <input class="input" id="litNewAuthor" placeholder="作者（选填）" style="flex:1;min-width:110px" />
      </div>
      <div class="row">
        <select class="select" id="litNewGenre">${genres.map(g => `<option value="${g.id}" ${g.id === (ls.preferred_genre || 'free') ? 'selected' : ''}>${escHtml(g.label)}</option>`).join('')}</select>
        <input class="input" id="litNewChapter" placeholder="当前章节/页码（选填）" style="flex:1" />
        <button class="btn btn-primary" id="btnLitSaveBook">加入书架</button>
        <button class="btn" id="btnLitCancelAdd">取消</button>
      </div>
    </div>` : '';

  const recHtml = (litRecLoading || recs.length) ? `
    <div class="card">
      <div class="card-hdr">
        <div>
          <div class="card-title">✨ 基于书架的系统推荐书目 ${ls.recommendations_source === 'ai' ? '<span class="badge badge-excellent">AI 策展</span>' : (recs.length ? '<span class="badge">本地策展</span>' : '')}</div>
          <div class="hint-gray">结合你的在读书架、偏好方向与当前 Stage ${curStage} 阶段生成${curStage >= 3 ? '（含跨体裁对照位）' : ''}</div>
        </div>
        <button class="btn" id="btnLitRecRefresh" ${litRecLoading ? 'disabled' : ''}>${litRecLoading ? '推荐生成中…' : '换一批推荐'}</button>
      </div>
      ${litRecLoading ? '<div class="dim">正在分析你的书架与 Stage 阶段，挑选延伸书目…</div>' : `
        <div class="rec-grid">
          ${recs.map((r, idx) => `
            <div class="rec-card">
              <div class="row" style="justify-content:space-between">
                <strong>《${escHtml(r.title)}》</strong>
                <div class="row">
                  <span class="pill">${escHtml(r.genre_label || litGenreLabel(r.genre))}</span>
                  ${r.is_contrast ? '<span class="badge badge-excellent">跨体裁对照</span>' : ''}
                </div>
              </div>
              <div class="hint-gray">${escHtml(r.author || '')}</div>
              <div class="dim">${escHtml(r.reason || '')}</div>
              <div class="hint-gray">契合点：${escHtml(r.why_fit || '')}</div>
              <div class="hint-gray">观察提示：${escHtml(r.lens_tip || '')}</div>
              <div class="row" style="margin-top:4px">
                <button class="btn btn-primary" data-adopt-rec="${idx}" style="padding:4px 10px;font-size:12px">+ 加入书架并开读</button>
              </div>
            </div>
          `).join('')}
        </div>`}
    </div>` : '';

  const canExam = !!ls.can_exam;
  area.innerHTML = `
    <div class="card">
      <div class="card-hdr">
        <div>
          <div class="card-title">📚 自由书架与题材方向</div>
          <div class="dim">${escHtml(stMeta.freedom_policy || '')}</div>
        </div>
        <div class="row">
          <span class="dim">偏好方向</span>
          <select class="select" id="litPrefGenre">${genreOpts}</select>
          <button class="btn" id="btnLitAddToggle">+ 添加书籍</button>
          ${state.coread_ready ? '<button class="btn" id="btnLitImportCoread">从共读导入</button>' : ''}
          <button class="btn btn-primary" id="btnLitRecommend" ${litRecLoading ? 'disabled' : ''}>✨ 根据书架推荐书目</button>
        </div>
      </div>
      ${addFormHtml}
      <div style="display:flex;flex-direction:column;gap:6px">${shelfHtml}</div>
    </div>

    ${recHtml}

    <div class="grid-2">
      <div class="card">
        <div class="card-hdr">
          <div class="card-title">📖 今日细读练习（10–15 分钟）</div>
          <span class="pill">Stage ${curStage}</span>
        </div>
        <div class="dim">${activeBook ? `当前在读：<strong>《${escHtml(activeBook.title)}》</strong>（${escHtml(litGenreLabel(activeBook.genre))}）` : '当前未选书目，将按「' + escHtml(litGenreLabel(ls.preferred_genre || 'free')) + '」方向提问'}</div>
        <div class="row">
          <select class="select" id="litUnitSelect" style="flex:1">${unitOpts}</select>
          <button class="btn btn-primary" id="btnStartLitLesson">开始今日细读</button>
        </div>
        <div class="row">
          <button class="btn ${canExam ? 'btn-ok' : ''}" id="btnStartLitExam" ${canExam ? '' : 'disabled'}>Stage ${curStage} 结业考核（${canExam ? '已解锁' : '需先通过 ' + curStage + '.4'}）</button>
        </div>
      </div>

      <div class="card">
        <div class="card-hdr">
          <div class="card-title">🧭 四维能力画像（每维 25 分）</div>
          <span class="pill">${state.has_ai ? 'AI + 硬锚点双层评定' : '本地硬锚点评定'}</span>
        </div>
        ${dims.map(d => {
          const v = Number(rAvg[d] || 0);
          return `
            <div>
              <div class="row" style="justify-content:space-between;font-size:12px">
                <span>${escHtml(dimLabels[d] || d)}</span>
                <span>${v} / 25</span>
              </div>
              <div class="bar-track" style="margin-top:4px"><div class="bar-fill" style="width:${Math.min(100, v * 4)}%"></div></div>
            </div>`;
        }).join('')}
      </div>
    </div>

    <div class="grid-2">
      <div class="card">
        <div class="card-hdr">
          <div class="card-title">📬 今日交卷（附原文临时参考）</div>
          <span class="pill">今日已完成 ${todaySes.length} 次</span>
        </div>
        <div class="dim">${todaySes.length ? todaySes.map(s => {
          const bk = (s.meta && s.meta.book_title) ? `《${escHtml(s.meta.book_title)}》` : '自选书目';
          return `${bk}（${s.unit}）：${s.score} 分 ${gradeBadge(s.grade)}`;
        }).join('<br/>') : '今天还没有提交过文学细读。'}</div>
        <div class="row">
          <button class="btn btn-primary" id="btnLitHandin" ${todaySes.length ? '' : 'disabled'}>预览并交卷给当前人设</button>
        </div>
        ${latestInsp ? `
          <div style="border-top:1px solid var(--border);padding-top:8px">
            <div class="hint-gray">最近检验回复（${escHtml(latestInsp.persona || '人设')} · ${escHtml(latestInsp.date || '')}）</div>
            <div style="margin-top:4px;line-height:1.55">${escHtml(latestInsp.inspection_reply || '')}</div>
          </div>` : ''}
      </div>

      <div class="card">
        <div class="card-hdr">
          <div class="card-title">📌 短板追踪（${weakItems.length}）</div>
        </div>
        <div style="display:flex;flex-direction:column;gap:6px">
          ${weakItems.length ? weakItems.slice(0, 5).map(w => `
            <div class="row" style="justify-content:space-between;background:var(--bg-sub);padding:6px 9px;border-radius:7px;border:1px solid var(--border)">
              <span class="dim" style="flex:1">${escHtml(w.prompt)}（${w.wrong_count || 1}次）</span>
              <button class="btn" data-clear-lit-weak="${escHtml(w.id)}" style="padding:2px 8px;font-size:11.5px">已巩固</button>
            </div>`).join('') : '<div class="dim">暂无待巩固短板，保持细读与原文引证。</div>'}
        </div>
      </div>
    </div>
  `;

  // 绑定事件
  const bestDefault = units.filter(u => unlocked.has(u.id)).slice(-1)[0];
  if (bestDefault && $('litUnitSelect')) $('litUnitSelect').value = bestDefault.id;

  $('litPrefGenre').onchange = async () => {
    await postAction({type: 'lit_set_preferred_genre', genre: $('litPrefGenre').value});
    await fetchState();
  };
  $('btnLitAddToggle').onclick = () => { litAddOpen = !litAddOpen; renderMain(); };
  if ($('btnLitCancelAdd')) $('btnLitCancelAdd').onclick = () => { litAddOpen = false; renderMain(); };
  if ($('btnLitSaveBook')) $('btnLitSaveBook').onclick = async () => {
    const title = ($('litNewTitle').value || '').trim();
    if (!title) return;
    await postAction({
      type: 'lit_add_book',
      title,
      author: ($('litNewAuthor').value || '').trim(),
      genre: $('litNewGenre').value,
      current_chapter: ($('litNewChapter').value || '').trim(),
    });
    litAddOpen = false;
    await fetchState();
  };
  if ($('btnLitImportCoread')) $('btnLitImportCoread').onclick = async () => {
    const res = await postAction({type: 'lit_list_coread_books'});
    if (!res || !res.ok || !(res.books || []).length) return;
    const first = res.books[0];
    await postAction({
      type: 'lit_add_book',
      title: first.title,
      author: '',
      genre: ls.preferred_genre || 'free',
      coread_book_id: first.id,
    });
    await fetchState();
  };

  area.querySelectorAll('[data-select-book]').forEach(el => {
    el.onclick = async (ev) => {
      if (ev.target && ev.target.hasAttribute('data-remove-book')) return;
      await postAction({type: 'lit_select_book', book_id: el.getAttribute('data-select-book')});
      await fetchState();
    };
  });
  area.querySelectorAll('[data-remove-book]').forEach(btn => {
    btn.onclick = async (ev) => {
      ev.stopPropagation();
      await postAction({type: 'lit_remove_book', book_id: btn.getAttribute('data-remove-book')});
      await fetchState();
    };
  });

  const triggerRecommend = async (exclude = []) => {
    litRecLoading = true;
    renderMain();
    const res = await postAction({
      type: 'lit_recommend_books',
      preferred_genre: $('litPrefGenre') ? $('litPrefGenre').value : (ls.preferred_genre || 'free'),
      exclude_titles: exclude,
      use_ai: true,
    });
    if (res && res.ok && res.status === 'running' && res.job_id) {
      litPollJob(res.job_id, async () => { litRecLoading = false; await fetchState(); });
    } else {
      litRecLoading = false;
      await fetchState();
    }
  };
  $('btnLitRecommend').onclick = () => triggerRecommend([]);
  if ($('btnLitRecRefresh')) $('btnLitRecRefresh').onclick = () => triggerRecommend(recs.map(r => r.title));

  area.querySelectorAll('[data-adopt-rec]').forEach(btn => {
    btn.onclick = async () => {
      const r = recs[Number(btn.getAttribute('data-adopt-rec'))];
      if (!r) return;
      await postAction({type: 'lit_add_book', title: r.title, author: r.author || '', genre: r.genre || 'free', notes: r.lens_tip || ''});
      await fetchState();
    };
  });

  $('btnStartLitLesson').onclick = () => startLitWorkspace($('litUnitSelect').value, 'lesson');
  $('btnStartLitExam').onclick = () => startLitWorkspace(curStage + '.exam', 'exam');
  $('btnLitHandin').onclick = () => openHandinPreview('literature');
  area.querySelectorAll('[data-clear-lit-weak]').forEach(btn => {
    btn.onclick = async () => {
      await postAction({type: 'clear_weak_item', course: 'literature', id: btn.getAttribute('data-clear-lit-weak')});
      await fetchState();
    };
  });
}

async function startLitWorkspace(unitId, mode) {
  const res = await postAction({type: 'lit_start_session', unit_id: unitId, mode});
  if (!res || !res.ok) return;
  const sess = res.session;
  workspace = {
    mode: 'literature',
    session: sess,
    chapter: (sess.book && sess.book.current_chapter) || '',
    excerpt: '',
    quotesText: '',
    answers: (sess.questions || []).map(q => ({id: q.id, prompt: q.prompt, dim: q.dim, answer: ''})),
    review: '',
    submitting: false,
    result: null,
    revisionCount: 0,
    initialScore: null,
    prevResult: null,
    exemplar: null,
    exemplarLoading: false,
    seenExemplarReview: '',
  };
  renderMain();
}

function renderLitWorkspace(area) {
  const w = workspace;
  const s = w.session;
  const bk = s.book || {};
  const dimLabels = (state.lit_meta && state.lit_meta.dim_labels) || {comprehension:'文本抓准度', evidence:'原文证据力', craft:'技法与结构眼力', reflection:'独立思辨与输出'};

  if (w.result) {
    const r = w.result;
    const bd = r.breakdown || {};
    const gates = r.hard_gate_failed || [];
    const delta = (w.initialScore !== null) ? Math.round((Number(r.score || 0) - Number(w.initialScore)) * 10) / 10 : 0;
    const progPill = (w.revisionCount > 0 && w.initialScore !== null)
      ? `<span class="pill pill-accent">初稿 ${w.initialScore} → 第 ${w.revisionCount} 次修正 ${r.score}（${delta >= 0 ? '+' : ''}${delta}）</span>`
      : '';
    const ex = w.exemplar;
    const exCard = w.exemplarLoading ? `
      <div class="card" style="background:var(--bg-sub)">
        <div class="dim">正在针对你贴出的原文生成示范范例与修正步骤…</div>
      </div>` : (ex ? `
      <div class="card" style="background:var(--bg-sub);border-color:var(--accent)">
        <div class="card-hdr">
          <div class="card-title">📖 针对本段原文的修正示范范例</div>
          <span class="pill">${ex.source === 'ai' ? 'AI 示范' : '本地示范模板'}</span>
        </div>
        <div class="dim"><strong>诊断：</strong>${escHtml(ex.diagnosis || '')}</div>
        <div>
          <strong style="font-size:12.5px">建议修改步骤：</strong>
          <ul style="margin:4px 0 0 18px;padding:0;line-height:1.55" class="dim">
            ${(ex.revision_steps || []).map(st => `<li>${escHtml(st)}</li>`).join('')}
          </ul>
        </div>
        <div style="border-left:3px solid var(--accent);padding-left:10px">
          <div class="hint-gray">示范原句锚点：${escHtml(ex.exemplar_quote || '')}</div>
          <div style="margin-top:4px;line-height:1.6">${escHtml(ex.exemplar_review || '')}</div>
        </div>
        <div>
          <strong style="font-size:12.5px">为什么这样写有效：</strong>
          <ul style="margin:4px 0 0 18px;padding:0;line-height:1.55" class="dim">
            ${(ex.why_it_works || []).map(wt => `<li>${escHtml(wt)}</li>`).join('')}
          </ul>
        </div>
        <div class="hint-gray">提示：参考思路后请用自己的话修正，直接照抄范例会触发防抄袭提醒。</div>
      </div>` : '');

    area.innerHTML = `
      <div class="card">
        <div class="card-hdr">
          <div class="card-title">📊 文学细读评定结果 · ${escHtml(s.unit_id)} ${escHtml(s.title)}</div>
          <div class="row">
            ${progPill}
            <span class="pill">${r.evaluator === 'ai' ? 'AI 客观 Rubric' : '本地硬锚点评定'}</span>
            ${gradeBadge(r.grade)}
          </div>
        </div>
        <div class="row" style="gap:16px">
          <div style="font-size:28px;font-weight:700;color:var(--accent)">${r.score} <span class="dim" style="font-size:14px">/ 100</span></div>
          <div class="dim" style="flex:1">${escHtml(r.feedback || '')}</div>
        </div>
        ${gates.length ? `<div style="padding:8px 10px;border-radius:8px;border:1px solid var(--err);background:var(--err-bg);color:var(--err)">触发硬门槛：${gates.map(escHtml).join('；')}</div>` : ''}
        <div class="grid-2">
          ${['comprehension', 'evidence', 'craft', 'reflection'].map(d => {
            const v = Number(bd[d] || 0);
            return `
              <div style="background:var(--bg-sub);padding:10px;border-radius:8px;border:1px solid var(--border)">
                <div class="row" style="justify-content:space-between"><strong>${escHtml(dimLabels[d] || d)}</strong><span>${v} / 25</span></div>
                <div class="bar-track" style="margin-top:6px"><div class="bar-fill" style="width:${Math.min(100, v * 4)}%"></div></div>
              </div>`;
          }).join('')}
        </div>
        <div class="grid-2">
          <div><strong>亮点</strong><div class="dim">${(r.highlights || []).map(escHtml).join('<br/>') || '暂无'}</div></div>
          <div><strong>待强化</strong><div class="dim">${(r.weaknesses || []).map(escHtml).join('<br/>') || '暂无'}</div></div>
        </div>
        <div class="row">
          <button class="btn btn-primary" id="btnLitRevise">✏️ 基于原稿修正重交</button>
          <button class="btn" id="btnLitExemplar" ${w.exemplarLoading ? 'disabled' : ''}>📖 查看本段原文示范范例</button>
          <div class="spacer"></div>
          <button class="btn" id="btnLitBackToday">返回今日</button>
          <button class="btn btn-ok" id="btnLitGoHandin">预览并交卷（附原文临时参考）</button>
        </div>
      </div>
      ${exCard}`;

    $('btnLitRevise').onclick = () => {
      w.prevResult = w.result;
      w.result = null;
      w.revisionCount = (w.revisionCount || 0) + 1;
      renderMain();
    };
    $('btnLitExemplar').onclick = async () => {
      if (w.exemplarLoading) return;
      w.exemplarLoading = true;
      renderMain();
      const quotes = (w.quotesText || '').split(/\r?\n/).map(x => x.trim()).filter(Boolean);
      const payload = {
        unit_id: s.unit_id,
        lens: s.lens,
        genre: s.genre,
        book: s.book || {},
        excerpt: w.excerpt,
        quotes,
        answers: w.answers,
        review: w.review,
      };
      const res = await postAction({type: 'lit_generate_exemplar', payload, grade_result: r, use_ai: true});
      if (res && res.ok && res.status === 'running' && res.job_id) {
        litPollJob(res.job_id, (done) => {
          w.exemplarLoading = false;
          w.exemplar = done.exemplar || null;
          if (w.exemplar && w.exemplar.exemplar_review) w.seenExemplarReview = w.exemplar.exemplar_review;
          renderMain();
        });
      } else if (res && res.ok) {
        w.exemplarLoading = false;
        w.exemplar = res.exemplar || null;
        if (w.exemplar && w.exemplar.exemplar_review) w.seenExemplarReview = w.exemplar.exemplar_review;
        renderMain();
      } else {
        w.exemplarLoading = false;
        renderMain();
      }
    };
    $('btnLitBackToday').onclick = async () => { workspace = null; await fetchState(); };
    $('btnLitGoHandin').onclick = async () => { workspace = null; await fetchState(); openHandinPreview('literature'); };
    return;
  }

  const stEx = s.stage_exemplar || null;
  const stExHtml = stEx ? `
    <details class="lit-details">
      <summary>💡 动笔前看一眼高分范例（Stage ${s.stage} · ${escHtml(stEx.genre_tag || '')}）</summary>
      <div style="margin-top:8px;display:flex;flex-direction:column;gap:6px">
        <div class="hint-gray">示范短段：${escHtml(stEx.sample_excerpt || '')}</div>
        <div class="dim"><span style="color:var(--err)">薄弱写法（易扣分）：</span>${escHtml(stEx.weak_example || '')}</div>
        <div class="dim"><span style="color:var(--ok)">优秀写法（带原句锚定）：</span>${escHtml(stEx.strong_review || '')}</div>
        <div class="hint-gray">${(stEx.why_strong || []).map(escHtml).join(' | ')}</div>
      </div>
    </details>` : '';

  const revBanner = w.prevResult ? `
    <div class="card" style="border-color:var(--warn);background:var(--warn-bg)">
      <div class="card-hdr">
        <div class="card-title">✏️ 正在进行第 ${w.revisionCount} 次修正打磨（上轮 ${w.prevResult.score} 分）</div>
        <span class="pill">原稿已保留，可直接修改后重交</span>
      </div>
      ${(w.prevResult.hard_gate_failed || []).length ? `<div class="dim" style="color:var(--err)">先修硬门槛：${w.prevResult.hard_gate_failed.map(escHtml).join('；')}</div>` : ''}
      ${(w.prevResult.weaknesses || []).length ? `<div class="dim">优先补强：${w.prevResult.weaknesses.map(escHtml).join('；')}</div>` : ''}
      <div class="hint-gray">${escHtml(w.prevResult.feedback || '')}</div>
    </div>` : '';

  area.innerHTML = `
    <div class="card">
      <div class="card-hdr">
        <div>
          <div class="card-title">📖 ${escHtml(s.unit_id)} ${escHtml(s.title)} <span class="pill">${escHtml(s.lens)}</span></div>
          <div class="dim">目标：${escHtml(s.objective)} · 方向：${escHtml(s.genre_label)}（${escHtml(s.genre_focus_hint || '')}）</div>
      ${(s.genre_scaffold && s.genre_scaffold.length) ? `<div class="row" style="margin-top:4px"><span class="hint-gray">本类体裁观察脚手架：</span>${s.genre_scaffold.map(sc => `<span class="pill">${escHtml(sc)}</span>`).join('')}</div>` : ''}
      ${s.weak_gate_prompt ? `<div class="err-banner" style="margin-top:6px">${escHtml(s.weak_gate_prompt)}</div>` : ''}
      ${s.contrast_prompt ? `<div class="ok-banner" style="margin-top:6px">${escHtml(s.contrast_prompt)}</div>` : ''}
        </div>
        <button class="btn" id="btnAskLitTeacher">带题问教师</button>
        <button class="btn" id="btnLitExit">返回</button>
      </div>
      ${(s.weak_reminders || []).length ? `<div class="hint-gray">本次顺带留意短板：${s.weak_reminders.map(escHtml).join('；')}</div>` : ''}
      <div class="row">
        <span class="pill">在读：《${escHtml(bk.title || '自选书目')}》</span>
        <input class="input" id="wsLitChapter" value="${escHtml(w.chapter)}" placeholder="章节/页码（如 第三章 p.42）" style="width:220px" />
        ${(state.coread_ready && bk.coread_book_id) ? `
          <input class="input" id="wsCoreadPage" type="number" min="1" value="1" style="width:76px" />
          <button class="btn" id="btnFetchCoreadPage">拉取共读页原文</button>` : ''}
      </div>
      ${stExHtml}
    </div>
    ${revBanner}

    <div class="card">
      <div class="card-hdr">
        <div class="card-title">1. 贴入本次原文节选</div>
        <span class="hint-gray" id="wsExcerptCount">${w.excerpt.length} 字（至少 50 字；提交时仅作临时上下文给人设核对）</span>
      </div>
      <textarea class="textarea" id="wsLitExcerpt" rows="6" placeholder="把你刚读完的一段原文贴在这里（支持 100–2000 字片段）…">${escHtml(w.excerpt)}</textarea>
      <div class="card-hdr" style="margin-top:4px">
        <div class="card-title" style="font-size:13.5px">摘录 1–3 句原文关键句（每行一句，必须可在上方原文中找到）</div>
      </div>
      <textarea class="textarea" id="wsLitQuotes" rows="3" placeholder="每行摘一句你判断最关键的原话…">${escHtml(w.quotesText)}</textarea>
    </div>

    <div class="card">
      <div class="card-title">2. 细读问答（结合方向切口）</div>
      ${(s.questions || []).map((q, idx) => `
        <div style="display:flex;flex-direction:column;gap:4px">
          <div><strong>Q${idx + 1}. ${escHtml(q.prompt)}</strong> <span class="hint-gray">（${escHtml(q.hint || '')}）</span></div>
          <textarea class="textarea" data-lit-ans="${idx}" rows="3" placeholder="结合原文细节作答…">${escHtml((w.answers[idx] && w.answers[idx].answer) || '')}</textarea>
        </div>`).join('')}
    </div>

    <div class="card">
      <div class="card-hdr">
        <div class="card-title">3. 微短评输出</div>
        <span class="hint-gray" id="wsReviewCount">${w.review.length} / 建议不少于 ${s.min_review_chars || 80} 字</span>
      </div>
      <div class="dim">${escHtml(s.review_prompt || '')}</div>
      <textarea class="textarea" id="wsLitReview" rows="4" placeholder="写下你的微短评…">${escHtml(w.review)}</textarea>
      <div class="row">
        <button class="btn btn-primary" id="btnLitSubmit" ${w.submitting ? 'disabled' : ''}>${w.submitting ? '正在评定（硬锚点 + Rubric）…' : '提交客观评定'}</button>
      </div>
    </div>
  `;

  if ($('btnAskLitTeacher')) {
    $('btnAskLitTeacher').onclick = () => {
      const s = workspace.session || {};
      const exc = (workspace.excerpt || '').slice(0, 260);
      askTeacherWithContext('literature', '我在文学素养 ' + (s.unit_id || '') + '（' + (s.lens || '') + '）细读下面这段原文时拿不准分析切入点，请先给轻提示：\n' + (exc || '（尚未粘贴原文）'));
    };
  }
  $('btnLitExit').onclick = () => { workspace = null; renderMain(); };
  $('wsLitChapter').oninput = () => { w.chapter = $('wsLitChapter').value; };
  $('wsLitExcerpt').oninput = () => {
    w.excerpt = $('wsLitExcerpt').value;
    if ($('wsExcerptCount')) $('wsExcerptCount').textContent = `${w.excerpt.trim().length} 字（至少 50 字；提交时仅作临时上下文给人设核对）`;
  };
  $('wsLitQuotes').oninput = () => { w.quotesText = $('wsLitQuotes').value; };
  area.querySelectorAll('[data-lit-ans]').forEach(ta => {
    ta.oninput = () => {
      const i = Number(ta.getAttribute('data-lit-ans'));
      if (w.answers[i]) w.answers[i].answer = ta.value;
    };
  });
  $('wsLitReview').oninput = () => {
    w.review = $('wsLitReview').value;
    if ($('wsReviewCount')) $('wsReviewCount').textContent = `${w.review.trim().length} / 建议不少于 ${s.min_review_chars || 80} 字`;
  };
  if ($('btnFetchCoreadPage')) $('btnFetchCoreadPage').onclick = async () => {
    const pg = Number($('wsCoreadPage').value || 1);
    const res = await postAction({type: 'lit_fetch_coread_page', book_id: bk.coread_book_id, page: pg});
    if (res && res.ok && res.text) {
      w.excerpt = res.text.slice(0, 3500);
      renderMain();
    }
  };
  $('btnLitSubmit').onclick = async () => {
    if (w.submitting) return;
    w.submitting = true;
    renderMain();
    const quotes = (w.quotesText || '').split(/\r?\n/).map(x => x.trim()).filter(Boolean);
    const payload = {
      unit_id: s.unit_id,
      mode: s.mode,
      lens: s.lens,
      genre: s.genre,
      min_review_chars: s.min_review_chars,
      book: s.book || {},
      chapter: w.chapter,
      excerpt: w.excerpt,
      quotes,
      answers: w.answers,
      review: w.review,
      reference_exemplar: w.seenExemplarReview || '',
      revision_count: w.revisionCount || 0,
      initial_score: w.initialScore,
      prev_score: w.prevResult ? w.prevResult.score : null,
    };
    const res = await postAction({type: 'lit_submit_session', payload, use_ai: true});
    if (res && res.ok && res.status === 'running' && res.job_id) {
      litPollJob(res.job_id, (done) => {
        w.submitting = false;
        w.result = done.result;
        if (w.initialScore === null && w.result) w.initialScore = w.result.score;
        renderMain();
      });
    } else if (res && res.ok) {
      w.submitting = false;
      w.result = res.result;
      if (w.initialScore === null && w.result) w.initialScore = w.result.score;
      renderMain();
    } else {
      w.submitting = false;
      renderMain();
    }
  };
}

function renderLitOutline(area) {
  const ls = state.lit_snapshot || {};
  const meta = state.lit_meta || {};
  const stages = meta.stages || [];
  const units = meta.units || [];
  const exams = meta.exams || [];
  const rTrack = (ls.tracks && ls.tracks.reading) || {unlocked_units: ['0.1'], unit_best_scores: {}};
  const unlocked = new Set(rTrack.unlocked_units || ['0.1']);
  if (litOutlineStage === null) litOutlineStage = ls.stage || 0;
  const st = stages.find(x => x.stage === litOutlineStage) || stages[0] || {};
  const stUnits = units.filter(u => u.stage === litOutlineStage);
  const stExam = exams.find(e => e.stage === litOutlineStage) || {};
  const canExam = !!((ls.can_exam_by_stage || {})[String(litOutlineStage)]);

  area.innerHTML = `
    <div class="card">
      <div class="row">
        ${stages.map(s => `<button class="btn ${s.stage === litOutlineStage ? 'btn-primary' : ''}" data-lit-st="${s.stage}">Stage ${s.stage}</button>`).join('')}
      </div>
      <div style="margin-top:4px">
        <div class="card-title">${escHtml(st.title || '')}</div>
        <div class="dim">${escHtml(st.freedom_policy || '')}</div>
        <div class="hint-gray">阶段目标：${escHtml(st.goal || '')}</div>
      </div>
    </div>
    <div class="grid-2">
      ${stUnits.map(u => {
        const ok = unlocked.has(u.id);
        const best = (rTrack.unit_best_scores || {})[u.id];
        return `
          <div class="card">
            <div class="card-hdr">
              <div class="card-title">${u.id} ${escHtml(u.title)}</div>
              <span class="pill">${escHtml(u.lens)}</span>
            </div>
            <div class="dim">${escHtml(u.objective)}</div>
            <div class="row" style="justify-content:space-between">
              ${best ? gradeBadge(best.grade) + ` <span class="dim">${best.score} 分</span>` : `<span class="hint-gray">${ok ? '已解锁' : '未解锁'}</span>`}
              <button class="btn btn-primary" data-lit-go="${u.id}" ${ok ? '' : 'disabled'}>开始练习</button>
            </div>
          </div>`;
      }).join('')}
    </div>
    <div class="card">
      <div class="card-hdr">
        <div class="card-title">${escHtml(stExam.title || '')}</div>
        <button class="btn ${canExam ? 'btn-ok' : ''}" id="btnLitOutlineExam" ${canExam ? '' : 'disabled'}>参加考核</button>
      </div>
      <div class="dim">${escHtml(stExam.goal || '')}</div>
    </div>
  `;
  area.querySelectorAll('[data-lit-st]').forEach(b => {
    b.onclick = () => { litOutlineStage = Number(b.getAttribute('data-lit-st')); renderMain(); };
  });
  area.querySelectorAll('[data-lit-go]').forEach(b => {
    b.onclick = () => startLitWorkspace(b.getAttribute('data-lit-go'), 'lesson');
  });
  if ($('btnLitOutlineExam')) $('btnLitOutlineExam').onclick = () => startLitWorkspace(litOutlineStage + '.exam', 'exam');
}

function renderLitArchive(area) {
  const ls = state.lit_snapshot || {};
  const sessions = ls.recent_sessions || [];
  const reports = ls.reports || [];
  area.innerHTML = `
    <div class="grid-2">
      <div class="card">
        <div class="card-title">📝 最近文学细读记录（${sessions.length}）</div>
        <div style="display:flex;flex-direction:column;gap:8px">
          ${sessions.length ? sessions.map(s => {
            const m = s.meta || {};
            return `
              <div style="background:var(--bg-sub);padding:9px 11px;border-radius:8px;border:1px solid var(--border)">
                <div class="row" style="justify-content:space-between">
                  <strong>${m.book_title ? '《' + escHtml(m.book_title) + '》' : '自选书目'} · ${escHtml(s.unit)}</strong>
                  <span>${s.score} 分 ${gradeBadge(s.grade)}</span>
                </div>
                <div class="hint-gray">${escHtml(s.date)} · ${escHtml(litGenreLabel(m.genre || 'free'))} · ${m.evaluator === 'ai' ? 'AI评定' : '本地评定'}${m.revision_count > 0 ? ` · 含 ${m.revision_count} 次修正` : ''}</div>
                ${m.feedback ? `<div class="dim" style="margin-top:4px">${escHtml(m.feedback)}</div>` : ''}
              </div>`;
          }).join('') : '<div class="dim">还没有文学细读记录。</div>'}
        </div>
      </div>
      <div class="card">
        <div class="card-title">📬 每日交卷与人设检验档案（${reports.length}）</div>
        <div style="display:flex;flex-direction:column;gap:8px">
          ${reports.length ? reports.map(r => `
            <div style="background:var(--bg-sub);padding:9px 11px;border-radius:8px;border:1px solid var(--border)">
              <div class="row" style="justify-content:space-between">
                <strong>${escHtml(r.date)} · ${r.overall_score} 分</strong>
                ${gradeBadge(r.overall_grade)}
              </div>
              <div class="dim" style="margin-top:4px">${escHtml(r.summary_text || '')}</div>
              ${r.inspection_reply ? `<div style="margin-top:6px;padding-top:6px;border-top:1px dashed var(--border)"><strong>${escHtml(r.persona || '人设')}：</strong>${escHtml(r.inspection_reply)}</div>` : '<div class="hint-gray" style="margin-top:4px">等待人设点评</div>'}
            </div>`).join('') : '<div class="dim">还没有文学交卷记录。</div>'}
        </div>
      </div>
    </div>`;
}

// ---------------- 英语素养 Stage 0–4（摸底 + 听读写双轨 + 表达库） ----------------
let engJobCallbacks = new Map();
let engOutlineStage = null;
let engAddExprOpen = false;
let engSpeechAccent = 'en-US';
let engSpeechRate = 1.0;
let engAudioSrc = null;

function stopEnglishAudio() {
  if (engAudioSrc) {
    try { engAudioSrc.stop(); } catch (_) {}
    try { engAudioSrc.disconnect(); } catch (_) {}
    engAudioSrc = null;
  }
  try {
    if (window.speechSynthesis) window.speechSynthesis.cancel();
  } catch (_) {}
}

async function speakEnglish(text, lang, rate) {
  const clean = String(text || '').trim();
  if (!clean) return;
  const targetLang = lang || engSpeechAccent || 'en-US';
  const targetRate = Number(rate || engSpeechRate || 1.0);
  stopEnglishAudio();
  try {
    const res = await postAction({type: 'eng_speak', text: clean, lang: targetLang, rate: targetRate});
    if (res && res.ok && res.audio_b64) {
      const ctx = ensureAudio();
      if (ctx.state === 'suspended') {
        try { await ctx.resume(); } catch (_) {}
      }
      const bin = atob(res.audio_b64);
      const buf = new Uint8Array(bin.length);
      for (let i = 0; i < bin.length; i++) buf[i] = bin.charCodeAt(i);
      const audioBuf = await ctx.decodeAudioData(buf.buffer);
      const src = ctx.createBufferSource();
      src.buffer = audioBuf;
      src.connect(ctx.destination);
      src.onended = () => { if (engAudioSrc === src) engAudioSrc = null; };
      engAudioSrc = src;
      src.start(0);
      return;
    }
  } catch (_) {}
  // 后端 SAPI 不可用时的兜底：延迟避开 Chromium 同步 cancel()+speak() 取消 bug
  try {
    if (!window.speechSynthesis) return;
    setTimeout(() => {
      try {
        const u = new SpeechSynthesisUtterance(clean);
        u.lang = targetLang;
        u.rate = targetRate;
        const voices = window.speechSynthesis.getVoices ? window.speechSynthesis.getVoices() : [];
        const match = voices.find(v => (v.lang || '').toLowerCase() === targetLang.toLowerCase())
          || voices.find(v => (v.lang || '').toLowerCase().startsWith('en'));
        if (match) u.voice = match;
        window.speechSynthesis.speak(u);
      } catch (_) {}
    }, 60);
  } catch (_) {}
}

function engPollJob(jobId, onDone) {
  engJobCallbacks.set(jobId, onDone);
  const timer = setInterval(async () => {
    if (!engJobCallbacks.has(jobId)) { clearInterval(timer); return; }
    const res = await postAction({type: 'eng_job_status', job_id: jobId});
    if (res && res.ok && res.status === 'done') {
      clearInterval(timer);
      const cb = engJobCallbacks.get(jobId);
      engJobCallbacks.delete(jobId);
      if (cb) cb(res);
    }
  }, 1200);
}

function engCountWords(text) {
  const m = String(text || '').match(/[A-Za-z]+(?:'[A-Za-z]+)?/g);
  return m ? m.length : 0;
}

async function startEngPlacement() {
  const res = await postAction({type: 'eng_start_placement'});
  if (!res || !res.ok) return;
  workspace = {mode: 'eng_placement', session: res.session, answers: {}, result: null};
  renderMain();
}

async function startEngDrill(unitId, mode = 'lesson', keepLoop = false) {
  const res = await postAction({type: 'eng_start_drill', unit_id: unitId, mode});
  if (!res || !res.ok) return;
  const prevLoop = keepLoop && workspace ? Boolean(workspace.loopPractice) : false;
  const prevCount = keepLoop && workspace ? Number(workspace.loopCount || 0) : 0;
  workspace = {
    mode: 'eng_drill',
    session: res.session,
    answers: {},
    result: null,
    savedExprs: new Set(),
    loopPractice: prevLoop,
    loopCount: prevCount,
    lastSubmission: null,
  };
  renderMain();
}

async function startEngWriting(unitId, mode = 'lesson') {
  const res = await postAction({type: 'eng_start_writing', unit_id: unitId, mode});
  if (!res || !res.ok) return;
  workspace = {
    mode: 'eng_writing',
    session: res.session,
    draft: '',
    result: null,
    submitting: false,
    exemplar: null,
    exemplarSource: '',
    exemplarLoading: false,
    revisionCount: 0,
    initialScore: null,
    prevScore: null,
    isRevising: false,
  };
  renderMain();
}

function renderEngToday(area) {
  const es = state.eng_snapshot || {};
  const meta = state.eng_meta || {};
  const stages = meta.stages || [];
  const units = meta.units || [];
  const curStage = es.stage || 0;
  const stMeta = stages.find(s => s.stage === curStage) || stages[0] || {};
  const pl = es.placement || {};
  const dTrack = (es.tracks && es.tracks.drill) || {unlocked_units:['0.1'], unit_best_scores:{}};
  const wTrack = (es.tracks && es.tracks.writing) || {unlocked_units:['0.1'], unit_best_scores:{}};
  const dCur = dTrack.unlocked_units[dTrack.unlocked_units.length - 1] || '0.1';
  const wCur = wTrack.unlocked_units[wTrack.unlocked_units.length - 1] || '0.1';
  const dMeta = units.find(u => u.id === dCur) || units[0] || {};
  const wMeta = units.find(u => u.id === wCur) || units[0] || {};
  const canExam = !!es.can_exam;
  const todaySess = es.today_sessions || [];
  const exprBank = es.expression_bank || [];
  const latestInsp = es.latest_inspected;

  area.innerHTML = `
    <div class="grid">
      ${!pl.done ? `
        <div class="card" style="grid-column:1 / -1;border-color:var(--accent)">
          <div class="card-hdr">
            <div class="card-title">🧭 先花 2 分钟做个摸底定级？</div>
            <span class="pill pill-accent">10 题 · 覆盖 Stage 0–4</span>
          </div>
          <div class="dim">英语基础因人而异，做完 10 题摸底会自动定位最适合你的起始 Stage（并解锁前置单元），也可以直接从 Stage 0 起步。</div>
          <div class="row" style="margin-top:4px">
            <button class="btn btn-primary" id="btnEngStartPlacement">开始 2 分钟摸底测试</button>
          </div>
        </div>
      ` : ''}

      <div class="card" style="grid-column:1 / -1">
        <div class="card-hdr">
          <div class="card-title">${escHtml(stMeta.title || ('Stage ' + curStage))}</div>
          <span class="pill pill-accent">${escHtml(stMeta.cefr || '')}</span>
        </div>
        <div class="dim">${escHtml(stMeta.goal || '')}</div>
      </div>

      <div class="card">
        <div class="card-hdr">
          <div class="card-title">🎧 轨 A · 语感与听写特训</div>
          <span class="pill">${escHtml(dCur)}</span>
        </div>
        <div class="dim">${escHtml(dMeta.title || '')} — ${escHtml(dMeta.drill_focus || dMeta.focus || '')}</div>
        <div class="row">
          <button class="btn btn-primary" id="btnEngStartDrill">开始本单元特训</button>
          <span class="dim">含搭配/Chinglish/语域 + 逐词听写</span>
        </div>
      </div>

      <div class="card">
        <div class="card-hdr">
          <div class="card-title">✍️ 轨 B · 真实语境写作 + 修正</div>
          <span class="pill">${escHtml(wCur)}</span>
        </div>
        <div class="dim">${escHtml(wMeta.title || '')} — ${escHtml(wMeta.writing_focus || wMeta.focus || '')}</div>
        <div class="row">
          <button class="btn btn-primary" id="btnEngStartWriting">开始本单元写作</button>
          <span class="dim">四维评分 + 翻译腔对照 + 双档范例</span>
        </div>
      </div>

      <div class="card">
        <div class="card-hdr">
          <div class="card-title">🏅 Stage ${curStage} 阶段考核与交卷</div>
          ${canExam ? '<span class="pill pill-accent">已具备考核资格</span>' : '<span class="pill">需先通过 ' + curStage + '.4 双轨</span>'}
        </div>
        <div class="row">
          <button class="btn ${canExam ? 'btn-primary' : ''}" id="btnEngExamDrill" ${canExam ? '' : 'disabled'}>阶段考 · 语感听写</button>
          <button class="btn ${canExam ? 'btn-primary' : ''}" id="btnEngExamWrite" ${canExam ? '' : 'disabled'}>阶段考 · 写作验收</button>
        </div>
        <div class="row" style="margin-top:4px;padding-top:8px;border-top:1px solid var(--border)">
          <span class="dim">今日已完成 ${todaySess.length} 次练习</span>
          <div class="spacer"></div>
          <button class="btn btn-primary" id="btnEngHandin" ${todaySess.length ? '' : 'disabled'}>提交今日英语日报给当前人设</button>
        </div>
      </div>

      <div class="card">
        <div class="card-hdr">
          <div class="card-title">🗂️ 表达库预览 (${exprBank.length})</div>
          <button class="btn" id="btnEngGoArchive">查看全部</button>
        </div>
        ${exprBank.length ? exprBank.slice(0, 3).map(e => `
          <div style="background:var(--bg-sub);padding:7px 9px;border-radius:7px;border:1px solid var(--border)">
            <div style="font-weight:600;color:var(--accent)">${escHtml(e.phrase)}</div>
            <div class="dim">${e.before ? escHtml(e.before) + ' → ' : ''}${escHtml(e.after || e.note || '')}</div>
          </div>
        `).join('') : '<div class="dim">做题或改错时可把地道搭配一键存入表达库。</div>'}
      </div>

      ${latestInsp ? `
        <div class="card" style="grid-column:1 / -1">
          <div class="card-hdr">
            <div class="card-title">💬 最近一次人设英语点评（${escHtml(latestInsp.date)} · ${escHtml(latestInsp.persona || '人设')}）</div>
            ${gradeBadge(latestInsp.overall_grade)}
          </div>
          <div style="white-space:pre-wrap;line-height:1.55">${escHtml(latestInsp.inspection_reply)}</div>
        </div>
      ` : ''}
    </div>
  `;

  if ($('btnEngStartPlacement')) $('btnEngStartPlacement').onclick = () => startEngPlacement();
  $('btnEngStartDrill').onclick = () => startEngDrill(dCur, 'lesson');
  $('btnEngStartWriting').onclick = () => startEngWriting(wCur, 'lesson');
  $('btnEngExamDrill').onclick = () => startEngDrill(curStage + '.exam', 'exam');
  $('btnEngExamWrite').onclick = () => startEngWriting(curStage + '.exam', 'exam');
  $('btnEngHandin').onclick = () => openHandinPreview('english');
  $('btnEngGoArchive').onclick = () => {
    currentTab = 'archive';
    document.querySelectorAll('#navTabs .tab').forEach(b => b.classList.toggle('active', b.getAttribute('data-tab') === 'archive'));
    renderMain();
  };
}

function renderEngPlacementWorkspace(area) {
  const s = workspace.session;
  const qs = s.questions || [];
  const res = workspace.result;

  area.innerHTML = `
    <div class="card">
      <div class="card-hdr">
        <div class="card-title">${escHtml(s.title)}</div>
        <button class="btn" id="btnEngPlBack">返回</button>
      </div>
      <div class="dim">${escHtml(s.subtitle || '')}</div>
      ${res ? `
        <div style="background:var(--bg-sub);border:1px solid var(--accent);border-radius:10px;padding:12px 14px;display:flex;flex-direction:column;gap:8px">
          <div style="font-size:15px;font-weight:600;color:var(--accent)">${escHtml(res.summary)}</div>
          <div class="row">
            ${[0,1,2,3,4].map(st => `<span class="pill">Stage ${st}: ${(res.stage_scores || {})[String(st)] || 0}/2</span>`).join('')}
          </div>
          <div class="row">
            <button class="btn btn-primary" id="btnEngPlFinish">按 Stage ${res.recommended_stage} 进入课程</button>
          </div>
        </div>
      ` : ''}
      <div style="display:flex;flex-direction:column;gap:12px;margin-top:6px">
        ${qs.map((q, idx) => {
          const dItem = res && (res.details || []).find(d => d.id === q.id);
          return `
            <div style="background:var(--bg-sub);padding:10px 12px;border-radius:8px;border:1px solid ${dItem ? (dItem.correct ? 'var(--ok)' : 'var(--err)') : 'var(--border)'}">
              <div style="font-weight:600;margin-bottom:6px">${idx + 1}. <span class="pill">Stage ${q.stage}</span> ${escHtml(q.prompt)}</div>
              <div style="display:flex;flex-direction:column;gap:5px">
                ${(q.options || []).map((opt, oi) => {
                  const checked = String(workspace.answers[q.id]) === String(oi);
                  return `
                    <label style="display:flex;align-items:center;gap:8px;cursor:pointer;font-size:13px">
                      <input type="radio" name="pl_${q.id}" value="${oi}" ${checked ? 'checked' : ''} ${res ? 'disabled' : ''} />
                      <span>${escHtml(opt)}</span>
                      ${dItem && dItem.expected === oi ? '<span class="pill" style="color:var(--ok)">正确答案</span>' : ''}
                    </label>`;
                }).join('')}
              </div>
              ${dItem ? `<div class="dim" style="margin-top:6px">${escHtml(dItem.explanation)}</div>` : ''}
            </div>`;
        }).join('')}
      </div>
      ${!res ? `
        <div class="row" style="margin-top:10px">
          <div class="spacer"></div>
          <button class="btn btn-primary" id="btnEngPlSubmit">提交摸底并定级</button>
        </div>` : ''}
    </div>
  `;

  $('btnEngPlBack').onclick = () => { workspace = null; renderMain(); };
  if ($('btnEngPlFinish')) $('btnEngPlFinish').onclick = async () => { workspace = null; await fetchState(); };
  qs.forEach(q => {
    document.querySelectorAll(`input[name="pl_${q.id}"]`).forEach(inp => {
      inp.onchange = () => { workspace.answers[q.id] = Number(inp.value); };
    });
  });
  if ($('btnEngPlSubmit')) {
    $('btnEngPlSubmit').onclick = async () => {
      const out = await postAction({type: 'eng_submit_placement', answers: workspace.answers});
      if (out && out.ok) {
        workspace.result = out.result;
        await fetchState();
        renderMain();
      }
    };
  }
}

function renderWordDiffHtml(wordDiff) {
  return (wordDiff || []).map(w => {
    if (w.status === 'ok') return `<span style="color:var(--ok);margin-right:4px">${escHtml(w.word)}</span>`;
    if (w.status === 'wrong') return `<span style="color:var(--err);text-decoration:line-through;margin-right:2px">${escHtml(w.word)}</span><span style="color:var(--warn);margin-right:4px">(${escHtml(w.expected)})</span>`;
    if (w.status === 'missing') return `<span style="color:var(--warn);border-bottom:1px dashed var(--warn);margin-right:4px">[漏:${escHtml(w.expected)}]</span>`;
    return `<span style="color:var(--text-dim);text-decoration:line-through;margin-right:4px">${escHtml(w.word)}</span>`;
  }).join('');
}

function renderEngDrillWorkspace(area) {
  const s = workspace.session;
  const qs = s.questions || [];
  const res = workspace.result;

  area.innerHTML = `
    <div class="card">
      <div class="card-hdr">
        <div class="card-title">🎧 ${escHtml(s.title)}</div>
        <div class="row">
          <select class="select" id="engAccentSel">
            <option value="en-US" ${engSpeechAccent==='en-US'?'selected':''}>美音 en-US</option>
            <option value="en-GB" ${engSpeechAccent==='en-GB'?'selected':''}>英音 en-GB</option>
          </select>
          <select class="select" id="engRateSel">
            <option value="0.8" ${engSpeechRate===0.8?'selected':''}>0.8x 慢速</option>
            <option value="1" ${engSpeechRate===1.0?'selected':''}>1.0x 正常</option>
            <option value="1.2" ${engSpeechRate===1.2?'selected':''}>1.2x 较快</option>
          </select>
          ${s.auto_generated ? `<button class="btn ${workspace.loopPractice?'btn-ok':''}" id="btnEngDrillLoop">${workspace.loopPractice ? '🔁 循环练习: 开' : '🔁 循环练习: 关'}</button>` : ''}
          <button class="btn" id="btnEngDrillBack">返回</button>
        </div>
      </div>
      <div class="dim">${escHtml(s.focus || '')}</div>

      ${res ? `
        <div style="background:var(--bg-sub);padding:11px 13px;border-radius:9px;border:1px solid var(--border);display:flex;flex-direction:column;gap:6px">
          <div class="row">
            <strong style="font-size:16px">${res.score} 分</strong>
            ${gradeBadge(res.grade)}
            <span class="pill">语感 ${res.breakdown.sense_accuracy}%</span>
            <span class="pill">听写 ${res.breakdown.dictation_accuracy} 分</span>
          </div>
          ${(res.hard_gate_failed || []).length ? `<div style="color:var(--err);font-size:12.5px">硬门槛未过：${escHtml(res.hard_gate_failed.join('；'))}</div>` : ''}
        </div>
      ` : ''}

      <div style="display:flex;flex-direction:column;gap:12px;margin-top:6px">
        ${qs.map((q, idx) => {
          const itemRes = res && (res.item_results || []).find(r => r.id === q.id);
          const expr = q.expression;
          const exprSaved = workspace.savedExprs && workspace.savedExprs.has(q.id);
          if (q.qtype === 'dictation') {
            return `
              <div style="background:var(--bg-sub);padding:10px 12px;border-radius:8px;border:1px solid ${itemRes ? (itemRes.correct ? 'var(--ok)' : 'var(--err)') : 'var(--border)'}">
                <div class="row" style="margin-bottom:6px">
                  <strong>${idx + 1}. 听写题</strong>
                  <button class="btn btn-primary" data-play-dict="${escHtml(q.id)}">🔊 播放朗读</button>
                  <span class="dim">中文提示：${escHtml(q.hint_zh || '')}</span>
                </div>
                <input class="input" style="width:100%" id="dict_${escHtml(q.id)}" placeholder="听完在这里输入你听到的英文句子…" value="${escHtml(workspace.answers[q.id] || '')}" ${res ? 'disabled' : ''} />
                ${itemRes ? `
                  <div style="margin-top:8px;font-size:13px">
                    <div>逐词比对：${renderWordDiffHtml(itemRes.word_diff)}</div>
                    <div class="dim" style="margin-top:4px">原句：${escHtml(itemRes.target)}</div>
                  </div>` : ''}
                ${res && expr ? `
                  <div class="row" style="margin-top:6px">
                    <span class="pill">${escHtml(expr.phrase)}</span>
                    <button class="btn" data-save-expr="${escHtml(q.id)}" ${exprSaved ? 'disabled' : ''}>${exprSaved ? '已入表达库' : '+ 存入表达库'}</button>
                  </div>` : ''}
              </div>`;
          }
          return `
            <div style="background:var(--bg-sub);padding:10px 12px;border-radius:8px;border:1px solid ${itemRes ? (itemRes.correct ? 'var(--ok)' : 'var(--err)') : 'var(--border)'}">
              <div style="font-weight:600;margin-bottom:6px">${idx + 1}. <span class="pill">${escHtml(q.kind || '')}</span> ${escHtml(q.prompt)}</div>
              <div style="display:flex;flex-direction:column;gap:5px">
                ${(q.options || []).map((opt, oi) => {
                  const checked = String(workspace.answers[q.id]) === String(oi);
                  return `
                    <label style="display:flex;align-items:center;gap:8px;cursor:pointer;font-size:13px">
                      <input type="radio" name="dr_${q.id}" value="${oi}" ${checked ? 'checked' : ''} ${res ? 'disabled' : ''} />
                      <span>${escHtml(opt)}</span>
                      ${itemRes && itemRes.expected === oi ? '<span class="pill" style="color:var(--ok)">正确</span>' : ''}
                    </label>`;
                }).join('')}
              </div>
              ${itemRes ? `<div class="dim" style="margin-top:6px">${escHtml(itemRes.explanation)}</div>` : ''}
              ${res && expr ? `
                <div class="row" style="margin-top:6px">
                  <span class="pill">${escHtml(expr.phrase)}</span>
                  <button class="btn" data-save-expr="${escHtml(q.id)}" ${exprSaved ? 'disabled' : ''}>${exprSaved ? '已入表达库' : '+ 存入表达库'}</button>
                </div>` : ''}
            </div>`;
        }).join('')}
      </div>

      <div class="row" style="margin-top:10px">
        <div class="spacer"></div>
        ${res ? (workspace.loopPractice ? `<button class="btn" id="btnEngDrillNextRound">🔁 再练一轮</button><button class="btn btn-primary" id="btnEngDrillDone">结束循环并记入最终成绩</button>` : `<button class="btn btn-primary" id="btnEngDrillDone">完成返回</button>`) : `<button class="btn btn-primary" id="btnEngDrillSubmit">提交批改</button>`}
      </div>
    </div>
  `;

  $('btnEngDrillBack').onclick = () => { workspace = null; renderMain(); };
  if ($('btnEngDrillLoop')) $('btnEngDrillLoop').onclick = () => {
    workspace.loopPractice = !workspace.loopPractice;
    renderMain();
  };
  $('engAccentSel').onchange = () => { engSpeechAccent = $('engAccentSel').value; };
  $('engRateSel').onchange = () => { engSpeechRate = Number($('engRateSel').value || 1.0); };
  document.querySelectorAll('[data-play-dict]').forEach(btn => {
    btn.onclick = () => {
      const qid = btn.getAttribute('data-play-dict');
      const q = qs.find(x => x.id === qid);
      if (q && q.sentence) speakEnglish(q.sentence, engSpeechAccent, engSpeechRate);
    };
  });
  qs.forEach(q => {
    if (q.qtype === 'dictation') {
      const inp = $('dict_' + q.id);
      if (inp) inp.oninput = () => { workspace.answers[q.id] = inp.value; };
    } else {
      document.querySelectorAll(`input[name="dr_${q.id}"]`).forEach(inp => {
        inp.onchange = () => { workspace.answers[q.id] = Number(inp.value); };
      });
    }
  });
  document.querySelectorAll('[data-save-expr]').forEach(btn => {
    btn.onclick = async () => {
      const qid = btn.getAttribute('data-save-expr');
      const q = qs.find(x => x.id === qid);
      if (!q || !q.expression) return;
      const ex = q.expression;
      const r = await postAction({
        type: 'eng_add_expression',
        phrase: ex.phrase || '',
        note: ex.note || '',
        before: ex.before || '',
        after: ex.after || '',
        unit: s.unit || '',
      });
      if (r && r.ok) {
        workspace.savedExprs.add(qid);
        await fetchState();
        renderMain();
      }
    };
  });
  if ($('btnEngDrillSubmit')) {
    $('btnEngDrillSubmit').onclick = async () => {
      const recordNow = !(workspace.loopPractice && s.auto_generated);
      const out = await postAction({type: 'eng_submit_drill', session: s, answers: workspace.answers, record: recordNow});
      if (out && out.ok) {
        workspace.result = out.result;
        workspace.lastSubmission = recordNow ? null : {session: s, answers: {...workspace.answers}};
        if (recordNow) await fetchState();
        renderMain();
      }
    };
  }
  if ($('btnEngDrillNextRound')) {
    $('btnEngDrillNextRound').onclick = async () => {
      workspace.loopCount = (workspace.loopCount || 0) + 1;
      await startEngDrill(s.unit || '0.1', s.mode || 'lesson', true);
    };
  }
  if ($('btnEngDrillDone')) {
    $('btnEngDrillDone').onclick = async () => {
      if (workspace.lastSubmission) {
        await postAction({
          type: 'eng_submit_drill',
          session: workspace.lastSubmission.session,
          answers: workspace.lastSubmission.answers,
          record: true,
        });
        await fetchState();
      }
      workspace = null;
      renderMain();
    };
  }
}

function renderEngWritingWorkspace(area) {
  const s = workspace.session;
  const t = s.task || {};
  const stEx = s.stage_exemplar || {};
  const res = workspace.result;
  const ex = workspace.exemplar;
  const wc = engCountWords(workspace.draft);
  const minW = Number(s.min_words || 35);

  area.innerHTML = `
    <div class="card">
      <div class="card-hdr">
        <div class="card-title">✍️ ${escHtml(s.unit_title || s.unit)} · ${escHtml(t.title || '')}</div>
        <div class="row">
          ${workspace.revisionCount > 0 ? `<span class="pill pill-accent">修正第 ${workspace.revisionCount} 版</span>` : ''}
          <button class="btn" id="btnAskEngTeacher">带题问教师</button>
          <button class="btn" id="btnEngWriteBack">返回</button>
        </div>
      </div>

      <div style="background:var(--bg-sub);padding:10px 12px;border-radius:8px;border:1px solid var(--border);display:flex;flex-direction:column;gap:6px">
        <div><strong>场景说明：</strong>${escHtml(t.scenario_zh || '')}</div>
        ${t.source_excerpt ? `<div style="padding:7px 9px;border-left:3px solid var(--accent);background:#eff2e9;font-size:12.5px">${escHtml(t.source_excerpt)}</div>` : ''}
        <div><strong>英文任务：</strong>${escHtml(t.prompt_en || '')}</div>
        ${(s.srs_review_expressions && s.srs_review_expressions.length) ? `<div class="ok-banner" style="margin-top:4px">🔁 表达库到期回流（用到自动升级复习间隔）：${s.srs_review_expressions.map(x => `<strong>${escHtml(x.phrase)}</strong>`).join(' · ')}</div>` : ''}
        ${s.rewrite_warmup ? `<details class="lit-details" style="margin-top:4px"><summary>✍️ 写作前热身：去翻译腔一句改写</summary><div style="margin-top:6px;display:flex;flex-direction:column;gap:4px"><div style="color:var(--err)">原句（Chinglish）：${escHtml(s.rewrite_warmup.bad)}</div><div class="hint-gray">提示：${escHtml(s.rewrite_warmup.hint)}</div><div style="color:var(--ok)">参考改写：${escHtml(s.rewrite_warmup.ref)}</div></div></details>` : ''}
        <div class="row">
          ${(t.required_points || []).map(p => `<span class="pill">要点：${escHtml(p)}</span>`).join('')}
        </div>
        <div class="row">
          <span class="dim">推荐搭配：</span>
          ${(t.target_expressions || []).map(e => `<span class="pill pill-accent">${escHtml(e)}</span>`).join('')}
        </div>
      </div>

      ${stEx.weak_example ? `
        <details class="lit-details">
          <summary>展开参考：${escHtml(stEx.title || '翻译腔 vs 地道表达对照')}</summary>
          <div style="margin-top:8px;display:flex;flex-direction:column;gap:6px;font-size:12.5px">
            <div style="color:var(--err)"><strong>常见翻译腔：</strong>${escHtml(stEx.weak_example)}</div>
            <div style="color:var(--ok)"><strong>地道改写：</strong>${escHtml(stEx.strong_example)}</div>
            <div class="dim">${(stEx.key_shifts || []).map(k => '• ' + escHtml(k)).join('<br/>')}</div>
          </div>
        </details>` : ''}

      <div>
        <div class="row" style="margin-bottom:5px">
          <strong>你的英文作答</strong>
          <div class="spacer"></div>
          <span class="pill ${wc >= minW ? '' : 'pill-accent'}" id="engWordCounter">${wc} / 至少 ${minW} 词</span>
        </div>
        <textarea class="textarea" id="engDraftBox" rows="7" placeholder="Write your English response here..." ${workspace.submitting ? 'disabled' : ''}>${escHtml(workspace.draft)}</textarea>
      </div>

      <div class="row">
        <div class="spacer"></div>
        <button class="btn btn-primary" id="btnEngWriteSubmit" ${workspace.submitting ? 'disabled' : ''}>
          ${workspace.submitting ? '正在批改…' : (workspace.isRevising ? '提交修正版' : '提交批改')}
        </button>
      </div>

      ${res ? `
        <div style="background:var(--bg-sub);padding:12px 14px;border-radius:10px;border:1px solid var(--border);display:flex;flex-direction:column;gap:8px">
          <div class="row">
            <strong style="font-size:17px">${res.score} 分</strong>
            ${gradeBadge(res.grade)}
            <span class="pill">${res.evaluator === 'ai' ? 'AI 精细批改' : '本地规则评估'}</span>
            ${workspace.initialScore !== null && workspace.revisionCount > 0 ? `<span class="pill pill-accent">初稿 ${workspace.initialScore} → 当前 ${res.score}</span>` : ''}
          </div>
          <div class="row">
            ${Object.entries(res.breakdown || {}).map(([k, v]) => {
              const lbl = (state.eng_meta && state.eng_meta.dim_labels && state.eng_meta.dim_labels[k]) || k;
              return `<span class="pill">${escHtml(lbl)} ${v}/25</span>`;
            }).join('')}
          </div>
          ${(res.hard_gate_failed || []).length ? `<div style="color:var(--err);font-size:12.5px">硬门槛未过：${escHtml(res.hard_gate_failed.join('；'))}</div>` : ''}
          <div>${escHtml(res.feedback || '')}</div>
          ${(res.chinglish_notes || []).length ? `
            <div style="border-top:1px dashed var(--border);padding-top:8px;display:flex;flex-direction:column;gap:5px">
              <strong>🔍 翻译腔 / 表达升级对照（Before → After）</strong>
              ${res.chinglish_notes.map(n => `
                <div style="font-size:12.5px;padding:6px 8px;background:var(--bg-card);border-radius:6px;border:1px solid var(--border)">
                  <span style="color:var(--err)">${escHtml(n.before)}</span> → <span style="color:var(--ok)">${escHtml(n.after)}</span>
                  <div class="dim">${escHtml(n.reason || '')}</div>
                </div>`).join('')}
            </div>` : ''}
          <div class="row" style="margin-top:4px">
            <button class="btn btn-primary" id="btnEngRevise">✏️ 基于原稿修正重交</button>
            <button class="btn" id="btnEngExemplar" ${workspace.exemplarLoading ? 'disabled' : ''}>${workspace.exemplarLoading ? '生成范例中…' : '📖 查看双档示范范例'}</button>
            <div class="spacer"></div>
            <button class="btn" id="btnEngWriteDone">返回课程主页</button>
          </div>
        </div>
      ` : ''}

      ${ex ? `
        <div style="background:var(--bg-sub);padding:12px 14px;border-radius:10px;border:1px solid var(--accent);display:flex;flex-direction:column;gap:8px">
          <div class="row">
            <strong>📖 同场景双档示范范例</strong>
            <span class="pill">${workspace.exemplarSource === 'ai' ? 'AI 生成' : '内置范例'}</span>
          </div>
          <div style="padding:8px 10px;border-radius:7px;background:var(--bg-card);border:1px solid var(--border)">
            <div style="font-weight:600;color:var(--accent);margin-bottom:4px">自然日常版（稳妥过关参考）</div>
            <div style="line-height:1.55">${escHtml(ex.natural)}</div>
          </div>
          <div style="padding:8px 10px;border-radius:7px;background:var(--bg-card);border:1px solid var(--border)">
            <div style="font-weight:600;color:var(--ok);margin-bottom:4px">进阶凝练版（高阶语感参考）</div>
            <div style="line-height:1.55">${escHtml(ex.advanced)}</div>
          </div>
          ${(ex.rewrite_tips || []).length ? `<div class="dim">${ex.rewrite_tips.map(tip => '• ' + escHtml(tip)).join('<br/>')}</div>` : ''}
        </div>
      ` : ''}
    </div>
  `;

  if ($('btnAskEngTeacher')) {
    $('btnAskEngTeacher').onclick = () => {
      const s = workspace.session || {};
      const t = s.task || {};
      const draft = (workspace.draft || '').slice(0, 320);
      askTeacherWithContext('english', '我在英语写作 ' + (s.unit || '') + '（' + (t.title || '') + '）遇到表达卡点，请帮我指出翻译腔并先给修改提示：\n题目：' + (t.prompt_en || '') + '\n我的草稿：' + (draft || '（尚未起草）'));
    };
  }
  $('btnEngWriteBack').onclick = () => { workspace = null; renderMain(); };
  $('engDraftBox').oninput = () => {
    workspace.draft = $('engDraftBox').value;
    const c = engCountWords(workspace.draft);
    if ($('engWordCounter')) $('engWordCounter').textContent = `${c} / 至少 ${minW} 词`;
  };

  $('btnEngWriteSubmit').onclick = async () => {
    workspace.submitting = true;
    renderMain();
    const payload = {
      unit: s.unit,
      stage: s.stage,
      mode: s.mode,
      min_words: minW,
      scenario_zh: t.scenario_zh || '',
      source_excerpt: t.source_excerpt || '',
      prompt_en: t.prompt_en || '',
      required_points: t.required_points || [],
      target_expressions: t.target_expressions || [],
      srs_review_expressions: s.srs_review_expressions || [],
      keywords: t.keywords || [],
      task: t,
      draft: workspace.draft,
      revision_count: workspace.isRevising ? workspace.revisionCount : 0,
      initial_score: workspace.initialScore,
      prev_score: workspace.prevScore,
    };
    const out = await postAction({type: 'eng_submit_writing', payload, use_ai: true});
    const finishGrade = async (doneRes) => {
      workspace.submitting = false;
      workspace.isRevising = false;
      workspace.result = doneRes.result;
      if (workspace.initialScore === null) workspace.initialScore = doneRes.result.score;
      workspace.prevScore = doneRes.result.score;
      await fetchState();
      renderMain();
    };
    if (out && out.ok && out.status === 'done') {
      await finishGrade(out);
    } else if (out && out.ok && out.status === 'running' && out.job_id) {
      engPollJob(out.job_id, finishGrade);
    } else {
      workspace.submitting = false;
      renderMain();
    }
  };

  if ($('btnEngRevise')) {
    $('btnEngRevise').onclick = () => {
      workspace.revisionCount += 1;
      workspace.isRevising = true;
      renderMain();
      if ($('engDraftBox')) $('engDraftBox').focus();
    };
  }
  if ($('btnEngExemplar')) {
    $('btnEngExemplar').onclick = async () => {
      workspace.exemplarLoading = true;
      renderMain();
      const payload = {
        unit: s.unit,
        scenario_zh: t.scenario_zh || '',
        prompt_en: t.prompt_en || '',
        min_words: minW,
        task: t,
        draft: workspace.draft,
      };
      const out = await postAction({type: 'eng_generate_exemplar', payload, grade_result: res || {}, use_ai: true});
      const finishEx = (doneRes) => {
        workspace.exemplarLoading = false;
        workspace.exemplar = doneRes.exemplar;
        workspace.exemplarSource = doneRes.source || 'local';
        renderMain();
      };
      if (out && out.ok && out.status === 'done') finishEx(out);
      else if (out && out.ok && out.status === 'running' && out.job_id) engPollJob(out.job_id, finishEx);
      else { workspace.exemplarLoading = false; renderMain(); }
    };
  }
  if ($('btnEngWriteDone')) $('btnEngWriteDone').onclick = () => { workspace = null; renderMain(); };
}

function renderEngOutline(area) {
  const es = state.eng_snapshot || {};
  const meta = state.eng_meta || {};
  const stages = meta.stages || [];
  const units = meta.units || [];
  const curStage = es.stage || 0;
  if (engOutlineStage === null) engOutlineStage = curStage;
  const dTrack = (es.tracks && es.tracks.drill) || {unlocked_units:['0.1'], unit_best_scores:{}};
  const wTrack = (es.tracks && es.tracks.writing) || {unlocked_units:['0.1'], unit_best_scores:{}};
  const dUnlocked = new Set(dTrack.unlocked_units || ['0.1']);
  const wUnlocked = new Set(wTrack.unlocked_units || ['0.1']);
  const stUnits = units.filter(u => u.stage === engOutlineStage);
  const stMeta = stages.find(s => s.stage === engOutlineStage) || stages[0] || {};
  const canEx = !!(es.can_exam_by_stage && es.can_exam_by_stage[String(engOutlineStage)]);

  area.innerHTML = `
    <div class="card">
      <div class="card-hdr">
        <div class="card-title">🗺️ 英语素养 Stage 0–4 全阶段大纲</div>
      </div>
      <div class="row">
        ${stages.map(s => `<button class="btn ${s.stage === engOutlineStage ? 'btn-primary' : ''}" data-eng-stage="${s.stage}">Stage ${s.stage} (${escHtml(s.cefr)})</button>`).join('')}
      </div>
      <div class="dim" style="margin-top:6px">${escHtml(stMeta.title || '')} — ${escHtml(stMeta.goal || '')}</div>
      <div style="display:flex;flex-direction:column;gap:8px;margin-top:8px">
        ${stUnits.map(u => {
          const db = (dTrack.unit_best_scores || {})[u.id];
          const wb = (wTrack.unit_best_scores || {})[u.id];
          return `
            <div class="unit-row" style="padding:9px 11px;border:1px solid var(--border);border-radius:8px;background:var(--bg-sub)">
              <div class="row">
                <strong>${escHtml(u.title)}</strong>
                <div class="spacer"></div>
                <span class="pill">语感听写：${db ? (db.score + '分') : '未完成'}</span>
                <button class="btn" data-eng-drill="${escHtml(u.id)}" ${dUnlocked.has(u.id) ? '' : 'disabled'}>练听写</button>
                <span class="pill">写作：${wb ? (wb.score + '分') : '未完成'}</span>
                <button class="btn" data-eng-write="${escHtml(u.id)}" ${wUnlocked.has(u.id) ? '' : 'disabled'}>练写作</button>
              </div>
              <div class="dim" style="margin-top:4px">${escHtml(u.focus || '')}</div>
            </div>`;
        }).join('')}
      </div>
      <div class="row" style="margin-top:8px">
        <button class="btn ${canEx ? 'btn-primary' : ''}" id="btnEngOutExD" ${canEx ? '' : 'disabled'}>Stage ${engOutlineStage} 阶段考 · 语感听写</button>
        <button class="btn ${canEx ? 'btn-primary' : ''}" id="btnEngOutExW" ${canEx ? '' : 'disabled'}>Stage ${engOutlineStage} 阶段考 · 写作</button>
      </div>
    </div>
  `;

  document.querySelectorAll('[data-eng-stage]').forEach(b => {
    b.onclick = () => { engOutlineStage = Number(b.getAttribute('data-eng-stage')); renderMain(); };
  });
  document.querySelectorAll('[data-eng-drill]').forEach(b => {
    b.onclick = () => startEngDrill(b.getAttribute('data-eng-drill'), 'lesson');
  });
  document.querySelectorAll('[data-eng-write]').forEach(b => {
    b.onclick = () => startEngWriting(b.getAttribute('data-eng-write'), 'lesson');
  });
  $('btnEngOutExD').onclick = () => startEngDrill(engOutlineStage + '.exam', 'exam');
  $('btnEngOutExW').onclick = () => startEngWriting(engOutlineStage + '.exam', 'exam');
}

function renderEngArchive(area) {
  const es = state.eng_snapshot || {};
  const exprs = es.expression_bank || [];
  const weaks = es.weak_items || [];
  const sess = es.recent_sessions || [];
  const reps = es.reports || [];

  area.innerHTML = `
    <div class="grid">
      <div class="card">
        <div class="card-hdr">
          <div class="card-title">🗂️ 地道表达库 (${exprs.length})</div>
          <button class="btn" id="btnEngToggleAddExpr">${engAddExprOpen ? '收起' : '+ 手动添加'}</button>
        </div>
        ${engAddExprOpen ? `
          <div style="display:flex;flex-direction:column;gap:6px;padding:8px;background:var(--bg-sub);border-radius:8px;border:1px solid var(--border)">
            <input class="input" id="engNewPhrase" placeholder="地道英文表达（如：bear the brunt）" />
            <input class="input" id="engNewNote" placeholder="中文备注或替换说明（如：替代 suffer the most）" />
            <div class="row"><div class="spacer"></div><button class="btn btn-primary" id="btnEngSaveExpr">保存</button></div>
          </div>` : ''}
        <div style="display:flex;flex-direction:column;gap:6px;max-height:260px;overflow-y:auto">
          ${exprs.length ? exprs.map(e => `
            <div class="row" style="padding:7px 9px;background:var(--bg-sub);border:1px solid var(--border);border-radius:7px">
              <div style="flex:1">
                <strong style="color:var(--accent)">${escHtml(e.phrase)}</strong>
                <div class="dim">${e.before ? escHtml(e.before) + ' → ' : ''}${escHtml(e.after || e.note || '')}</div>
              </div>
              <button class="btn" data-del-expr="${escHtml(e.id)}">移除</button>
            </div>`).join('') : '<div class="dim">暂无收藏表达。</div>'}
        </div>
      </div>

      <div class="card">
        <div class="card-hdr"><div class="card-title">🎯 错题短板池 (${weaks.length})</div></div>
        <div style="display:flex;flex-direction:column;gap:6px;max-height:260px;overflow-y:auto">
          ${weaks.length ? weaks.map(w => `
            <div class="row" style="padding:7px 9px;background:var(--bg-sub);border:1px solid var(--border);border-radius:7px">
              <div style="flex:1">
                <div>${escHtml(w.prompt)}</div>
                <div class="dim">参考：${escHtml(w.target)} · 错 ${w.wrong_count} 次</div>
              </div>
              <button class="btn" data-clear-eng-wk="${escHtml(w.id)}">已掌握</button>
            </div>`).join('') : '<div class="dim">暂无英语错题短板。</div>'}
        </div>
      </div>

      <div class="card">
        <div class="card-hdr"><div class="card-title">📝 最近练习记录 (${sess.length})</div></div>
        <div style="display:flex;flex-direction:column;gap:6px;max-height:240px;overflow-y:auto">
          ${sess.length ? sess.map(s => {
            const rc = s.meta && Number(s.meta.revision_count || 0);
            return `
              <div class="row" style="padding:7px 9px;background:var(--bg-sub);border:1px solid var(--border);border-radius:7px">
                <span>${escHtml(s.date)} · ${s.track === 'drill' ? '语感听写' : '写作'} ${escHtml(s.unit)}</span>
                ${rc > 0 ? `<span class="pill pill-accent">修正 ${rc} 次</span>` : ''}
                <div class="spacer"></div>
                <strong>${s.score} 分</strong>
                ${gradeBadge(s.grade)}
              </div>`;
          }).join('') : '<div class="dim">还没有英语练习记录。</div>'}
        </div>
      </div>

      <div class="card">
        <div class="card-hdr"><div class="card-title">💬 日报与人设点评 (${reps.length})</div></div>
        <div style="display:flex;flex-direction:column;gap:8px;max-height:240px;overflow-y:auto">
          ${reps.length ? reps.map(r => `
            <div style="background:var(--bg-sub);padding:9px 11px;border-radius:8px;border:1px solid var(--border)">
              <div class="row" style="justify-content:space-between">
                <strong>${escHtml(r.date)} · ${r.overall_score} 分</strong>
                ${gradeBadge(r.overall_grade)}
              </div>
              <div class="dim" style="margin-top:4px">${escHtml(r.summary_text || '')}</div>
              ${r.inspection_reply ? `<div style="margin-top:6px;padding-top:6px;border-top:1px dashed var(--border)"><strong>${escHtml(r.persona || '人设')}：</strong>${escHtml(r.inspection_reply)}</div>` : '<div class="hint-gray" style="margin-top:4px">等待人设点评</div>'}
            </div>`).join('') : '<div class="dim">还没有英语交卷日报。</div>'}
        </div>
      </div>
    </div>
  `;

  $('btnEngToggleAddExpr').onclick = () => { engAddExprOpen = !engAddExprOpen; renderMain(); };
  if ($('btnEngSaveExpr')) {
    $('btnEngSaveExpr').onclick = async () => {
      const phrase = ($('engNewPhrase').value || '').trim();
      const note = ($('engNewNote').value || '').trim();
      if (!phrase) return;
      const r = await postAction({type: 'eng_add_expression', phrase, note});
      if (r && r.ok) { engAddExprOpen = false; await fetchState(); }
    };
  }
  document.querySelectorAll('[data-del-expr]').forEach(b => {
    b.onclick = async () => { await postAction({type: 'eng_remove_expression', id: b.getAttribute('data-del-expr')}); await fetchState(); };
  });
  document.querySelectorAll('[data-clear-eng-wk]').forEach(b => {
    b.onclick = async () => { await postAction({type: 'clear_weak_item', course: 'english', id: b.getAttribute('data-clear-eng-wk')}); await fetchState(); };
  });
}

// ---- OEP 风格统一授课教师、教师风格、模型配置、OEP 衍生模块与新科目视图 ----

function _courseLabelById(cid) {
  const cat = (state && state.courses_catalog) || [];
  const hit = cat.find(x => x.id === cid);
  return hit ? hit.name : cid;
}

function renderTeacherView(area, scopedCourse) {
  const ctx = (state && state.ai_context) || {};
  const activeCourse = scopedCourse || (state && state.active_course) || 'music';
  const allEx = ctx.exchanges || [];
  const shown = allEx.filter(e => !activeCourse || e.course === activeCourse);
  const mems = ctx.live_memories || [];

  let html = '';
  if (!scopedCourse) {
    html += '<div class="card"><div class="card-hdr"><div class="card-title">授课教师 · ' + esc(_courseLabelById(activeCourse)) + '</div>' +
      '<span class="badge badge-excellent">本学科上下文占用 ' + (ctx.usage_pct || 0) + '%</span></div>' +
      '<div class="dim">当前展示「' + esc(_courseLabelById(activeCourse)) + '」学科教师的独立对话上下文与摘要；切到其他学科时会自动切换到对应学科教师上下文。</div></div>';
  }
  if (pausedWorkspace) {
    html += '<div class="ok-banner row"><span>已为你暂存刚才的练习与草稿，问完教师可随时继续。</span><div class="spacer"></div>' +
      '<button class="btn btn-primary" id="btnResumePausedWs">返回继续练习</button></div>';
  }
  if (teacherAttachedContext) {
    html += '<div class="ok-banner row"><span>已自动关联当前题目/知识点上下文，直接输入你的问题即可（不会覆盖输入框）。</span><div class="spacer"></div>' +
      '<button class="btn" id="btnClearAttachedCtx">清除关联</button></div>';
  }
  if (teacherError) html += '<div class="err-banner">' + esc(teacherError) + '</div>';
  if (teacherStatus) html += '<div class="ok-banner">' + esc(teacherStatus) + '</div>';

  // 上下文压缩与实时记忆折叠面板（百分比触发，默认开启）
  html += '<details class="card lit-details">' +
    '<summary>上下文压缩与实时记忆（当前占用 ' + (ctx.usage_pct || 0) + '% · 触发线 ' + (ctx.compress_ratio_pct || 75) + '% · 实时记忆 ' + mems.length + ' 条）</summary>' +
    '<div style="margin-top:10px;display:flex;flex-direction:column;gap:10px">' +
      '<div class="row">' +
        '<label style="display:inline-flex;align-items:center;gap:6px;cursor:pointer"><input type="checkbox" id="ctxAutoCompress" ' + (ctx.auto_compress !== false ? 'checked' : '') + ' /> 自动压缩</label>' +
        '<span class="dim">触发比例：</span>' +
        '<input class="input" id="ctxRatioPct" type="number" min="20" max="95" value="' + (ctx.compress_ratio_pct || 75) + '" style="width:76px" />' +
        '<span class="dim">%</span>' +
        '<button class="btn" id="btnSaveCtxCfg">保存设置</button>' +
        '<button class="btn btn-primary" id="btnManualCompress">手动压缩</button>' +
      '</div>' +
      (ctx.summary ? '<div class="dim"><strong>历史摘要：</strong><pre class="report-pre" style="margin-top:4px">' + esc(ctx.summary) + '</pre></div>' : '<div class="dim">尚无历史压缩摘要。</div>') +
      '<div><div class="dim" style="margin-bottom:6px"><strong>实时记忆</strong>（未完成事项、待巩固点）</div>' +
      (mems.length ? mems.map(m =>
        '<div class="row" style="margin-bottom:4px"><span class="badge">#' + m.id + '</span><span>' + esc(m.body) + '</span>' +
        '<div class="spacer"></div><button class="btn" data-del-mem="' + m.id + '">移除</button></div>'
      ).join('') : '<div class="hint-gray">暂无实时记忆条目。</div>') +
      '<div class="row" style="margin-top:6px"><input class="input" id="newLiveMemInput" placeholder="新增实时记忆…" style="flex:1;min-width:200px" />' +
      '<button class="btn" id="btnAddLiveMem">添加记忆</button></div></div>' +
    '</div></details>';

  // 对话记录区（按当前学科教师隔离）
  const displayList = teacherSearchHits !== null ? teacherSearchHits : shown;
  html += '<div class="card"><div class="card-hdr"><div class="card-title">' +
    '本学科对话 · ' + esc(_courseLabelById(activeCourse)) +
    '</div><div class="row">' +
    '<input class="input" id="teacherSearchInput" value="' + esc(teacherSearchQuery) + '" placeholder="搜索历史对话关键词…" style="width:180px" />' +
    '<button class="btn" id="btnSearchExchanges">检索</button>' +
    (teacherSearchHits !== null ? '<button class="btn" id="btnClearSearch">清除</button>' : '') +
    '<span class="dim">共 ' + displayList.length + ' 轮</span></div></div>';
  if (!displayList.length) {
    html += '<div class="dim">' + (teacherSearchHits !== null ? '未找到匹配的历史对话。' : '还没有对话记录。可以在下方直接向授课教师提问，要求讲解概念、拆解错题或给轻提示。') + '</div>';
  } else {
    html += '<div class="exchange-box">';
    displayList.forEach(ex => {
      html += '<div>' +
        '<div class="exchange-meta"><strong>你</strong><span>' + esc(_courseLabelById(ex.course)) + '</span><span>' + esc(ex.created_at || '') + '</span></div>' +
        '<div class="exchange-prompt">' + esc(ex.prompt || '') + '</div>' +
        '<div class="exchange-meta" style="margin-top:6px"><strong>授课教师</strong><span>' + esc(ex.model || '') + '</span>' +
        '<div class="spacer"></div>' +
        '<button class="btn" style="padding:2px 7px;font-size:11.5px" data-save-ex-mem="' + ex.id + '">+ 存为实时记忆</button></div>' +
        '<div class="exchange-reply">' + renderSimpleMd(ex.reply || '') + '</div>' +
      '</div>';
    });
    html += '</div>';
  }
  html += '<div style="margin-top:8px;display:flex;flex-direction:column;gap:8px">' +
    '<textarea class="textarea" id="teacherPromptInput" rows="3" placeholder="输入问题、思路、卡点或希望教师精讲的知识点…"></textarea>' +
    '<div class="row"><span class="hint-gray">按当前「模型配置 → 授课教师」与「教师风格」作答，并写入跨学科统一上下文。</span>' +
    '<div class="spacer"></div><button class="btn btn-primary" id="btnSendTeacher" ' + (teacherBusy ? 'disabled' : '') + '>' +
    (teacherBusy ? '教师思考中…' : '发送提问') + '</button></div></div></div>';

  area.innerHTML = html;

  if ($('btnResumePausedWs')) {
    $('btnResumePausedWs').onclick = () => {
      workspace = pausedWorkspace;
      pausedWorkspace = null;
      currentView = 'course';
      renderTopMidi();
      renderMain();
    };
  }
  if ($('btnClearAttachedCtx')) {
    $('btnClearAttachedCtx').onclick = () => { teacherAttachedContext = ''; renderMain(); };
  }
  $('btnSaveCtxCfg').onclick = async () => {
    teacherError = ''; teacherStatus = '';
    const r = await postAction({
      type: 'ai_save_context_settings',
      auto_compress: $('ctxAutoCompress').checked,
      compress_ratio_pct: Number($('ctxRatioPct').value || 75),
    });
    if (r && r.ok) { teacherStatus = '上下文设置已保存。'; await fetchState(); }
    else { teacherError = (r && r.error) || '保存失败'; renderMain(); }
  };
  $('btnManualCompress').onclick = async () => {
    teacherError = ''; teacherStatus = '';
    const r = await postAction({ type: 'ai_compress_context', course: activeCourse });
    if (r && r.ok) {
      teacherStatus = r.compressed ? '历史摘要已更新，原始对话仍可查阅。' : '目前没有足够可压缩的历史对话。';
      await fetchState();
    } else { teacherError = (r && r.error) || '压缩失败'; renderMain(); }
  };
  $('btnAddLiveMem').onclick = async () => {
    const val = ($('newLiveMemInput').value || '').trim();
    if (!val) return;
    const r = await postAction({ type: 'ai_edit_live_memory', body: val, active: true });
    if (r && r.ok) await fetchState();
    else { teacherError = (r && r.error) || '添加失败'; renderMain(); }
  };
  document.querySelectorAll('[data-del-mem]').forEach(btn => {
    btn.onclick = async () => {
      const r = await postAction({ type: 'ai_edit_live_memory', memory_id: Number(btn.getAttribute('data-del-mem')), active: false });
      if (r && r.ok) await fetchState();
    };
  });
  if ($('btnAddTrigger')) {
    $('btnAddTrigger').onclick = async () => {
      const cue = ($('newTrgCue').value || '').trim();
      const strategy = ($('newTrgStrategy').value || '').trim();
      if (!cue || !strategy) return;
      const r = await postAction({ type: 'add_trigger', course: activeCourse, cue, strategy });
      if (r && r.ok) await fetchState();
    };
  }
  document.querySelectorAll('[data-del-trg]').forEach(btn => {
    btn.onclick = async () => {
      const r = await postAction({ type: 'remove_trigger', id: btn.getAttribute('data-del-trg') });
      if (r && r.ok) await fetchState();
    };
  });
  if ($('btnSearchExchanges')) {
    $('btnSearchExchanges').onclick = async () => {
      teacherSearchQuery = ($('teacherSearchInput').value || '').trim();
      const r = await postAction({ type: 'ai_search_exchanges', query: teacherSearchQuery, course: activeCourse });
      if (r && r.ok) { teacherSearchHits = r.hits || []; renderMain(); }
    };
  }
  if ($('btnClearSearch')) {
    $('btnClearSearch').onclick = () => { teacherSearchQuery = ''; teacherSearchHits = null; renderMain(); };
  }
  document.querySelectorAll('[data-save-ex-mem]').forEach(btn => {
    btn.onclick = async () => {
      const eid = Number(btn.getAttribute('data-save-ex-mem'));
      const hit = displayList.find(x => x.id === eid);
      if (!hit) return;
      const snippet = (hit.prompt || '').slice(0, 60) + ' → ' + (hit.reply || '').replace(/\s+/g, ' ').slice(0, 140);
      const r = await postAction({ type: 'ai_edit_live_memory', body: snippet, active: true });
      if (r && r.ok) { teacherStatus = '已存入实时记忆。'; await fetchState(); }
    };
  });
  document.querySelectorAll('[data-save-ex-trg]').forEach(btn => {
    btn.onclick = async () => {
      const eid = Number(btn.getAttribute('data-save-ex-trg'));
      const hit = displayList.find(x => x.id === eid);
      if (!hit) return;
      const r = await postAction({
        type: 'add_trigger',
        course: hit.course || activeCourse,
        cue: (hit.prompt || '').slice(0, 120),
        strategy: (hit.reply || '').replace(/\s+/g, ' ').slice(0, 220),
      });
      if (r && r.ok) { teacherStatus = '已提炼并存入 Trigger 档案。'; await fetchState(); }
    };
  });
  $('btnSendTeacher').onclick = async () => {
    const prompt = ($('teacherPromptInput').value || '').trim();
    if (!prompt || teacherBusy) return;
    teacherBusy = true; teacherError = ''; teacherStatus = '';
    const attached = teacherAttachedContext;
    teacherAttachedContext = '';
    renderMain();
    const r = await postAction({ type: 'ai_teacher_ask', course: activeCourse, prompt, unit_info: attached });
    if (!r || !r.ok) {
      teacherBusy = false;
      teacherError = (r && r.error) || '提问失败';
      renderMain();
      return;
    }
    const jid = r.job_id;
    const finish = async (res) => {
      teacherBusy = false;
      if (res && res.status === 'error') teacherError = res.error || '模型调用失败';
      await fetchState();
    };
    teacherJobCallbacks.set(jid, finish);
    // 兜底轮询，防止 SSE 漏收
    const poll = async () => {
      if (!teacherJobCallbacks.has(jid)) return;
      try {
        const st = await postAction({ type: 'ai_teacher_job_status', job_id: jid });
        if (!st || !st.ok) {
          teacherJobCallbacks.delete(jid);
          await finish({ status: 'error', error: (st && st.error) || '轮询任务状态失败' });
          return;
        }
        if (st.status && st.status !== 'running') {
          teacherJobCallbacks.delete(jid);
          await finish(st);
          return;
        }
      } catch (e) {
        teacherJobCallbacks.delete(jid);
        await finish({ status: 'error', error: '网络异常：' + String((e && e.message) || e) });
        return;
      }
      setTimeout(poll, 1200);
    };
    setTimeout(poll, 1500);
  };
}

let styleCourseScope = ''; // '' 表示全局默认，或具体学科 id

function renderStyleView(area) {
  const st = (state && state.teacher_style) || {};
  const byCourse = st.by_course || {};
  const presets = st.presets || [];
  const activePreset = st.preset || 'custom';
  const presetMeta = presets.find(p => p.id === activePreset) || st.preset_meta || {};
  const isLockedPreset = !!(presetMeta && presetMeta.locked_style);
  const catalog = (state && state.courses_catalog) || [];
  if (styleCourseScope && !catalog.some(c => c.id === styleCourseScope)) styleCourseScope = '';
  const curVal = styleCourseScope ? (byCourse[styleCourseScope] || '') : (st.custom || '');
  const curObj = catalog.find(c => c.id === styleCourseScope);
  const byCourseLocked = (presetMeta && presetMeta.by_course_locked) || {};
  const shownBaseline = (isLockedPreset && styleCourseScope && byCourseLocked[styleCourseScope])
    ? byCourseLocked[styleCourseScope]
    : (st.default || '');

  let presetHtml = '';
  if (presets.length) {
    presetHtml = '<div class="row" style="gap:6px;flex-wrap:wrap">' +
      presets.map(p =>
        '<button class="btn ' + (activePreset === p.id ? 'btn-primary' : '') + '" data-style-preset="' + esc(p.id) + '">' +
        esc(p.name) + '</button>'
      ).join('') +
      '</div>' +
      (presetMeta.summary ? '<div class="dim">' + esc(presetMeta.summary) + '</div>' : '');
  }

  let html = '<div class="card">' +
    '<div class="card-title">授课教师风格预设</div>' +
    '<div class="dim">选择通用授课预设（部分预设为各科配备了固定的专属风格基线）；下方的补充框可用于给出微调建议。</div>' +
    presetHtml +
    '<div class="card-title" style="margin-top:12px">' + (isLockedPreset ? '补充建议与微调（按学科可选）' : '授课教师风格（按学科单独配置）') + '</div>' +
    '<div class="dim">' + (isLockedPreset
      ? '当前预设的基础风格已固定，你可以在此写下对授课节奏、详略或关注点的补充建议；某学科留空时沿用通用补充建议。'
      : '可为每门学科分别设定不同的讲课语气、详略与推导风格；某学科留空时自动沿用「通用默认风格」。') + '</div>' +
    '<div class="row" style="gap:6px">' +
      '<button class="btn ' + (!styleCourseScope ? 'btn-primary' : '') + '" data-style-scope="">通用默认</button>' +
      catalog.map(c =>
        '<button class="btn ' + (styleCourseScope === c.id ? 'btn-primary' : '') + '" data-style-scope="' + esc(c.id) + '">' +
        esc(c.name) + (byCourse[c.id] ? ' · 已定制' : '') + '</button>'
      ).join('') +
    '</div>' +
    (styleMsg ? '<div class="ok-banner">' + esc(styleMsg) + '</div>' : '') +
    '<div class="dim"><strong>当前编辑：</strong>' + esc(curObj ? curObj.name : (isLockedPreset ? '通用补充建议' : '通用默认风格')) + '</div>' +
    '<div class="dim"><strong>' + (isLockedPreset ? '当前学科预设基线：' : '系统基线：') + '</strong>' + esc(shownBaseline) + '</div>' +
    '<textarea class="textarea" id="teacherStyleInput" rows="5" placeholder="' + (isLockedPreset
      ? '例如：讲完题后多留一点让我自己复述的时间，或者节奏放慢一些…'
      : '例如：先给直觉图像再给严谨推导，语气克制，每次只给一个小提示…') + '">' + esc(curVal) + '</textarea>' +
    '<div class="row"><button class="btn btn-primary" id="btnSaveStyle">' + (isLockedPreset ? '保存补充建议' : '保存当前学科风格') + '</button>' +
    '<button class="btn" id="btnResetStyle">' + (styleCourseScope ? '清除本学科定制（沿用通用）' : (isLockedPreset ? '清空补充建议' : '恢复系统默认')) + '</button></div>' +
    '</div>';
  area.innerHTML = html;

  document.querySelectorAll('[data-style-preset]').forEach(btn => {
    btn.onclick = async () => {
      const pid = btn.getAttribute('data-style-preset') || 'custom';
      const r = await postAction({
        type: 'ai_save_teacher_style',
        preset: pid,
        course: styleCourseScope,
        custom: $('teacherStyleInput').value || '',
      });
      if (r && r.ok) {
        const chosen = presets.find(p => p.id === pid);
        styleMsg = '已切换教师预设为「' + (chosen ? chosen.name : pid) + '」。';
        await fetchState();
      }
    };
  });
  document.querySelectorAll('[data-style-scope]').forEach(btn => {
    btn.onclick = () => {
      styleCourseScope = btn.getAttribute('data-style-scope') || '';
      styleMsg = '';
      renderMain();
    };
  });
  $('btnSaveStyle').onclick = async () => {
    const r = await postAction({
      type: 'ai_save_teacher_style',
      preset: activePreset,
      course: styleCourseScope,
      custom: $('teacherStyleInput').value || '',
    });
    if (r && r.ok) { styleMsg = (curObj ? ('「' + curObj.name + '」') : '通用默认') + '教师风格已保存。'; await fetchState(); }
  };
  $('btnResetStyle').onclick = async () => {
    const r = await postAction({
      type: 'ai_save_teacher_style',
      preset: activePreset,
      course: styleCourseScope,
      custom: '',
    });
    if (r && r.ok) { styleMsg = styleCourseScope ? '已清除本学科定制，将沿用通用风格。' : '已恢复默认设置。'; await fetchState(); }
  };
}

function renderModelsView(area) {
  const cfg = (state && state.ai_models) || { profiles: [], main: null, roles: {}, role_labels: {} };
  const profiles = cfg.profiles || [];
  const mainProf = profiles.find(p => p.id === cfg.main);
  const roleLabels = cfg.role_labels || { teacher: '授课教师', generator: '命题与知识索引', verifier: '独立验证', evaluator: '过程评估', compressor: '记忆压缩' };

  let html = '';
  if (modelErr) html += '<div class="err-banner">' + esc(modelErr) + '</div>';
  if (modelMsg) html += '<div class="ok-banner">' + esc(modelMsg) + '</div>';

  html += '<div class="card"><div class="card-hdr">' +
    '<div><div class="card-title">模型配置（沿用 OIT 全局配置）</div>' +
    '<div class="dim">API 密钥与模型档案统一在 OIT「设置 → 沟通」中维护，此处直接复用并按课程角色分配。</div></div>' +
    '<button class="btn btn-primary" id="btnOpenOitSettings">前往 OIT 设置管理密钥</button></div>';
  if (!profiles.length) {
    html += '<div class="dim">尚未在 OIT 全局设置中配置可用模型，请点击右上角前往「设置」添加。</div>';
  } else {
    profiles.forEach(p => {
      html += '<div class="row" style="padding:7px 0;border-top:1px solid var(--border)">' +
        '<div><strong>' + esc(p.label) + (p.id === cfg.main ? '（OIT 默认）' : '') + '</strong>' +
        '<div class="dim">' + esc(p.model || '未填模型') + ' · ' + esc(p.protocol || '') + '</div></div>' +
        '<div class="spacer"></div>' +
        '<span class="badge ' + (p.has_key ? 'badge-pass' : '') + '">' + (p.has_key ? '已就绪' : '未填密钥') + '</span>' +
      '</div>';
    });
  }
  html += '</div>';

  html += '<div class="card"><div class="card-title">课程角色模型分配</div>' +
    '<div class="grid-2">';
  Object.keys(roleLabels).forEach(rk => {
    const cur = (cfg.roles || {})[rk] || '';
    html += '<div><div class="dim">' + esc(roleLabels[rk]) + '</div>' +
      '<select class="select" data-assign-role="' + esc(rk) + '" style="width:100%" ' + (!profiles.length ? 'disabled' : '') + '>' +
      '<option value="">' + (mainProf ? ('跟随 OIT 默认（' + esc(mainProf.label) + '）') : '跟随 OIT 默认') + '</option>' +
      profiles.map(p => '<option value="' + esc(p.id) + '"' + (cur === p.id ? ' selected' : '') + '>' + esc(p.label) + '</option>').join('') +
      '</select></div>';
  });
  html += '</div></div>';
  area.innerHTML = html;

  if ($('btnOpenOitSettings')) {
    $('btnOpenOitSettings').onclick = async () => {
      await postAction({ type: 'open_oit_ai_settings' });
    };
  }
  document.querySelectorAll('[data-assign-role]').forEach(sel => {
    sel.onchange = async () => {
      const r = await postAction({ type: 'ai_assign_role', role: sel.getAttribute('data-assign-role'), profile_id: sel.value || null });
      if (r && r.ok) { modelMsg = '角色分配已保存。'; await fetchState(); }
      else { modelErr = (r && r.error) || '保存失败'; renderMain(); }
    };
  });
}

function renderModulesView(area) {
  const catalog = (state && state.courses_catalog) || [];
  let html = '<div class="card">' +
    '<div class="card-title">课程管理</div>' +
    '<div class="dim">统一管理左侧「课程目录」中显示的全部学科；所有学科共享同一授课教师、模型配置与跨学科上下文。</div>' +
    (oepStatusMsg ? '<div class="ok-banner">' + esc(oepStatusMsg) + '</div>' : '');
  catalog.forEach(c => {
    html += '<div class="row" style="padding:10px 0;border-top:1px solid var(--border)">' +
      '<span class="badge">' + esc(c.short_label || c.id) + '</span>' +
      '<div style="flex:1;min-width:200px"><strong>' + esc(c.name) + '</strong>' +
      '<div class="dim">' + esc(c.description || '') + '</div></div>' +
      '<label style="display:inline-flex;align-items:center;gap:6px;cursor:pointer">' +
        '<input type="checkbox" data-toggle-course="' + esc(c.id) + '" ' + (c.enabled ? 'checked' : '') + ' />' +
        '<span>' + (c.enabled ? '已启用' : '未启用') + '</span>' +
      '</label>' +
    '</div>';
  });
  html += '</div>';
  area.innerHTML = html;

  document.querySelectorAll('[data-toggle-course]').forEach(chk => {
    chk.onchange = async () => {
      const cid = chk.getAttribute('data-toggle-course');
      const r = await postAction({ type: 'set_course_enabled', course: cid, enabled: chk.checked });
      if (r && r.ok) {
        oepStatusMsg = '课程目录已更新。';
        await fetchState();
      } else {
        oepStatusMsg = (r && r.error) || '更新失败';
        await fetchState();
      }
    };
  });
}

function _sendImmersiveMessage(promptText, imageData) {
  if (!immersiveMode || immersiveMode.busy) return;
  const q = String(promptText || '').trim();
  const img = String(imageData || '').trim();
  if (!q && !img) return;
  immersiveMode.busy = true;
  immersiveMode.error = '';
  immersiveMode.draftText = '';
  immersiveMode.pendingImage = '';
  immersiveMode.messages.push({ role: 'user', text: q || '（已附上作答/草稿截图）', image: img });
  renderImmersiveOverlay();

  let ctxPrefix = '';
  let pendingRefKey = null;
  const jobKind = immersiveMode.kind;
  const jobSubject = immersiveMode.subject;
  const jobModuleId = immersiveMode.moduleId;
  let jobExId = '';
  if (jobKind === 'practice') {
    const subObj = (state && state[jobSubject]) || {};
    const curEx = immersiveMode.currentExercise || subObj.current_exercise || null;
    jobExId = (curEx && curEx.id) ? String(curEx.id) : '';
    const stemText = (curEx && curEx.stem) || immersiveMode.refText || '';
    const refKey = (curEx && curEx.id) ? ('id:' + curEx.id) : ('stem:' + stemText);
    const needFullCtx = !!(stemText && immersiveMode.sentRefKey !== refKey);
    const studentText = q || '请查看我附上的手写草稿/作答图片并点评。';
    const guide =
      '\n\n（若学生给出了最终答案或完整推导，请直接明确判断对错、点评过程并指出卡点；若学生只是求助或卡住，请先给轻提示，不要直接剧透最终答案。' +
      '当且仅当你确认学生已经真正做对/掌握本题、可以进入下一题时，请在回复最末尾单独加上标记 [NEXT_READY]。）';
    if (needFullCtx) {
      pendingRefKey = refKey;
      const ansRef = curEx && curEx.expected_answer ? ('\n【参考答案（仅供教师核对，学生未索要时不要直接剧透）】' + curEx.expected_answer) : '';
      const solRef = curEx && curEx.solution ? ('\n【参考解析（仅供教师核对）】' + curEx.solution) : '';
      ctxPrefix = '【当前题目】\n' + stemText + ansRef + solRef +
        '\n\n【学生提问/作答】\n' + studentText + guide;
    } else {
      ctxPrefix = studentText + guide;
    }
  } else {
    const teachKey = (immersiveMode.title || '') + '\n' + (immersiveMode.refText || '');
    const needTeachCtx = !!(immersiveMode.refText && immersiveMode.sentRefKey !== teachKey);
    const studentText = q || '请看我附上的图片。';
    if (needTeachCtx) {
      pendingRefKey = teachKey;
      ctxPrefix = '【当前精讲条目：' + (immersiveMode.title || '') + '】\n' + (immersiveMode.refText || '') + '\n\n【学生提问】\n' + studentText;
    } else {
      ctxPrefix = studentText;
    }
  }

  const isSameImmersiveContext = () => {
    if (!immersiveMode) return false;
    if (immersiveMode.kind !== jobKind || immersiveMode.subject !== jobSubject || immersiveMode.moduleId !== jobModuleId) {
      return false;
    }
    if (jobKind === 'practice' && jobExId) {
      const curNow = immersiveMode.currentExercise || (state && state[jobSubject] && state[jobSubject].current_exercise) || null;
      const curExId = (curNow && curNow.id) ? String(curNow.id) : '';
      if (curExId && curExId !== jobExId) return false;
    }
    return true;
  };

  postAction({
    type: 'ai_teacher_ask',
    course: jobSubject,
    unit: jobModuleId,
    prompt: ctxPrefix,
    image: img,
    practice_mode: jobKind === 'practice',
    exercise_id: jobExId,
  }).then(r => {
    if (!r || !r.ok) {
      if (isSameImmersiveContext()) {
        immersiveMode.busy = false;
        immersiveMode.error = (r && r.error) || '发送失败，请先在「模型配置」中设置授课教师模型。';
        renderImmersiveOverlay();
      }
      return;
    }
    const jid = r.job_id;
    const finish = (res) => {
      const rawReply = (res && res.exchange && res.exchange.reply) || (res && res.reply) || '（无回复内容）';
      const isConfirmed = !!(res && res.teacher_confirmed) || /\[NEXT_READY\]/i.test(rawReply);
      const sameCtx = isSameImmersiveContext();
      if (jobKind === 'practice' && isConfirmed && !(res && res.status === 'error')) {
        const subSt = state && state[jobSubject];
        if (subSt && subSt.current_exercise && (!jobExId || String(subSt.current_exercise.id || '') === jobExId)) {
          subSt.current_exercise.teacher_confirmed = true;
        }
        if (!sameCtx) {
          fetchState();
        }
      }
      if (!sameCtx) return;
      immersiveMode.busy = false;
      if (res && res.status === 'error') {
        immersiveMode.error = res.error || '模型调用失败';
      } else {
        if (pendingRefKey !== null) {
          immersiveMode.sentRefKey = pendingRefKey;
        }
        const reply = rawReply.replace(/\[NEXT_READY\]/gi, '').trim();
        immersiveMode.messages.push({ role: 'ai', text: reply });
        if (jobKind === 'practice' && isConfirmed) {
          immersiveMode.teacherConfirmed = true;
          if (immersiveMode.currentExercise) {
            immersiveMode.currentExercise.teacher_confirmed = true;
          }
          if (Array.isArray(immersiveMode.queue) && immersiveMode.queue.length > 0) {
            immersiveMode.messages.push({
              role: 'ai',
              text: '教师已确认本题完成！点击右上角「下一题」即可进入下一题（待练队列剩余 ' + immersiveMode.queue.length + ' 题）。',
            });
          } else {
            immersiveMode.messages.push({
              role: 'ai',
              text: '教师已确认本题完成！可在右上角设置数量并点击「AI 生成题目」继续刷题。',
            });
          }
        }
      }
      renderImmersiveOverlay();
    };
    teacherJobCallbacks.set(jid, finish);
    const poll = async () => {
      if (!teacherJobCallbacks.has(jid)) return;
      try {
        const st = await postAction({ type: 'ai_teacher_job_status', job_id: jid });
        if (st && !st.ok) {
          teacherJobCallbacks.delete(jid);
          finish({ status: 'error', error: st.error || '查询教师任务状态失败' });
        } else if (st && st.ok && st.status && st.status !== 'running') {
          teacherJobCallbacks.delete(jid);
          finish(st);
        } else {
          setTimeout(poll, 1200);
        }
      } catch (e) {
        teacherJobCallbacks.delete(jid);
        finish({ status: 'error', error: '网络轮询异常：' + String(e) });
      }
    };
    setTimeout(poll, 1500);
  }).catch(e => {
    if (isSameImmersiveContext()) {
      immersiveMode.busy = false;
      immersiveMode.error = '发送请求异常：' + String(e);
      renderImmersiveOverlay();
    }
  });
}

function renderImmersiveOverlay() {
  if (!immersiveMode) return;
  // 重绘前先保留输入框草稿与光标位置，避免后台出题/状态刷新清掉用户正在写的内容
  const prevInp = document.getElementById('imChatInput');
  const hadFocus = !!(prevInp && document.activeElement === prevInp);
  const prevSelStart = prevInp ? prevInp.selectionStart : null;
  const prevSelEnd = prevInp ? prevInp.selectionEnd : null;
  if (prevInp) immersiveMode.draftText = prevInp.value;

  let root = document.getElementById('immersiveOverlayRoot');
  if (!root) {
    root = document.createElement('div');
    root.id = 'immersiveOverlayRoot';
    root.className = 'immersive-overlay';
    document.body.appendChild(root);
  }
  const m = immersiveMode;
  const sub = (state && state[m.subject]) || {};
  const ex = m.currentExercise || sub.current_exercise;
  const isPractice = (m.kind === 'practice');
  const sendOnCtrlEnter = !!m.ctrlEnterSend;

  const symMap = {
    chemistry: ['⇌', '→', '↑', '↓', 'ΔH', '₂', '₃', '₄', '⁺', '⁻', '·', 'mol/L'],
    biology: ['→', '⁺', '⁻', '₂', 'O₂', 'CO₂', 'ATP', 'DNA'],
    chinese: ['“”', '《》', '——', '①', '②', '③'],
    gaokao_english: ['—', '“”', '①', '②', '③'],
  };
  const chapExprs = (sub.current_index && Array.isArray(sub.current_index.expressions) && sub.current_index.expressions.length)
    ? sub.current_index.expressions
    : null;
  const syms = chapExprs || symMap[m.subject] || ['√', '²', '³', '±', '≤', '≥', '≠', 'π', 'θ', '∞', '∈', '⊆', '∪', '∩', '→'];
  const quickPrompts = isPractice
    ? ['给个轻提示', '检查我这一步', '思路卡住了', '讲讲更简解法']
    : ['举个例题', '这部分易错点是什么', '帮我画个记忆框架'];

  const curInputH = Number(m.inputHeight || 0);
  const composerHtml =
    '<div style="border-top:1px solid var(--border);background:var(--bg-card);padding:0 10px 8px;display:flex;flex-direction:column;gap:6px">' +
      '<div id="imInputResizer" title="上下拖动调整输入框高度" style="height:10px;cursor:ns-resize;display:flex;align-items:center;justify-content:center;user-select:none">' +
        '<div style="width:42px;height:3px;border-radius:99px;background:var(--border)"></div>' +
      '</div>' +
      '<div class="row" style="gap:4px;flex-wrap:wrap">' +
        quickPrompts.map(t => '<button class="btn" type="button" style="padding:2px 8px;font-size:11.5px" data-im-quick="' + esc(t) + '">' + esc(t) + '</button>').join('') +
        '<span style="width:1px;height:14px;background:var(--border);margin:0 2px"></span>' +
        syms.map(s => '<button class="btn" type="button" style="padding:1px 6px;font-size:12px" data-im-sym="' + esc(s) + '">' + esc(s) + '</button>').join('') +
      '</div>' +
      (m.pendingImage
        ? '<div class="row" style="gap:8px;align-items:center;background:var(--bg-sub);padding:5px 8px;border-radius:6px;border:1px solid var(--border)">' +
            '<img id="imPendingThumb" src="' + m.pendingImage + '" title="点击查看大图预览" style="max-height:72px;max-width:160px;border-radius:4px;border:1px solid var(--border);cursor:zoom-in" />' +
            '<span class="dim" style="font-size:12px">已附草稿/作答照片（点击缩略图可放大预览，随消息一起发给教师）</span>' +
            '<div class="spacer"></div>' +
            '<button class="btn" type="button" id="btnImPreviewImg" style="padding:2px 8px;font-size:12px">预览</button>' +
            '<button class="btn" type="button" id="btnImClearImg" style="padding:2px 8px;font-size:12px">移除</button>' +
          '</div>'
        : '') +
      (m.cameraOpen
        ? '<div style="background:var(--bg-sub);padding:8px 10px;border-radius:6px;border:1px solid var(--border);display:flex;flex-direction:column;gap:6px">' +
            '<div class="row" style="gap:6px;flex-wrap:wrap">' +
              '<span style="font-size:12px;font-weight:600">摄像头</span>' +
              '<select class="select" id="imCameraSelect" style="flex:1;min-width:160px;padding:3px 6px;font-size:12px">' +
                ((m.cameraDevices && m.cameraDevices.length)
                  ? m.cameraDevices.map(d => '<option value="' + esc(d.id) + '" ' + (d.id === m.selectedCamera ? 'selected' : '') + '>' + esc(d.name) + '</option>').join('')
                  : '<option value="">默认摄像头</option>') +
              '</select>' +
              '<button class="btn" type="button" id="btnImCamRefresh" style="padding:2px 8px;font-size:12px">刷新</button>' +
              '<button class="btn btn-primary" type="button" id="btnImCamShot" ' + (m.cameraBusy ? 'disabled' : '') + ' style="padding:2px 10px;font-size:12px">' + (m.cameraBusy ? '拍照中…' : '立即拍照') + '</button>' +
              '<button class="btn" type="button" id="btnImCamClose" style="padding:2px 8px;font-size:12px">收起</button>' +
            '</div>' +
            (m.cameraPreview
              ? '<div class="row" style="gap:8px;align-items:center">' +
                  '<img id="imCamPreviewImg" src="' + m.cameraPreview + '" title="点击查看大图预览" style="max-height:150px;max-width:240px;border-radius:6px;border:1px solid var(--border);cursor:zoom-in" />' +
                  '<div style="display:flex;flex-direction:column;gap:5px">' +
                    '<button class="btn" type="button" id="btnImCamPreview" style="padding:3px 10px;font-size:12px">查看大图</button>' +
                    '<button class="btn btn-primary" type="button" id="btnImCamUse" style="padding:3px 10px;font-size:12px">使用这张照片</button>' +
                    '<button class="btn" type="button" id="btnImCamRetake" style="padding:3px 10px;font-size:12px">重拍</button>' +
                  '</div>' +
                '</div>'
              : '<div class="dim" style="font-size:12px">选择摄像头后点「立即拍照」，拍完可在此预览确认后再发送。</div>') +
          '</div>'
        : '') +
      '<div class="row" style="align-items:flex-end;gap:8px">' +
        '<textarea class="textarea" id="imChatInput" rows="2" placeholder="' +
          (sendOnCtrlEnter ? '输入答案/推导，支持 Ctrl+V 贴图（Ctrl+Enter 发送，Enter 换行）…' : '输入答案/推导，支持 Ctrl+V 贴图（Enter 发送，Shift+Enter 换行）…') +
          '" style="flex:1;margin:0;min-height:48px;max-height:55vh;resize:vertical;overflow-y:auto' + (curInputH ? (';height:' + curInputH + 'px') : '') + '"></textarea>' +
        '<div style="display:flex;flex-direction:column;gap:4px;align-items:stretch">' +
          '<button class="btn btn-primary" type="button" id="btnImSend" ' + (m.busy ? 'disabled' : '') + '>发送</button>' +
          '<div class="row" style="gap:4px">' +
            '<input type="file" id="imImgFile" accept="image/*" style="display:none" />' +
            '<button class="btn" type="button" id="btnImPickImg" title="上传手写草稿/题目截图" style="padding:2px 7px;font-size:11.5px">贴图</button>' +
            '<button class="btn" type="button" id="btnImCamera" title="选择摄像头并拍照" style="padding:2px 7px;font-size:11.5px">拍照</button>' +
            '<label style="display:inline-flex;align-items:center;gap:3px;font-size:11px;color:var(--text-dim);cursor:pointer;white-space:nowrap" title="勾选后按 Enter 换行，Ctrl+Enter 发送">' +
              '<input type="checkbox" id="chkImCtrlEnter" ' + (sendOnCtrlEnter ? 'checked' : '') + ' />Ctrl+↵' +
            '</label>' +
          '</div>' +
        '</div>' +
      '</div>' +
    '</div>';

  let headerRight = '';
  if (isPractice) {
    if (!Array.isArray(m.queue)) m.queue = [];
    const qCnt = m.queue.length;
    const batchVal = Number(m.batchCount || 1);
    headerRight =
      _basicModeCtrlHtml(m.subject, sub, m.moduleId) +
      (m.teacherConfirmed && qCnt > 0
        ? '<button class="btn btn-ok" id="btnImNextQuestion">下一题</button>'
        : '') +
      '<span style="font-size:12.5px">生成数量</span>' +
      '<input class="input" id="imBatchCount" type="number" min="1" max="10" value="' + batchVal + '" style="width:54px" />' +
      '<button class="btn btn-primary" id="btnImNextAI" ' + (m.genBusy ? 'disabled' : '') + '>' +
        (m.genBusy ? ('生成中…') : ('AI 生成题目' + (qCnt ? '（待练 ' + qCnt + '）' : ''))) +
      '</button>';
  }

  const msgHtml = (m.messages || []).map(msg =>
    '<div class="im-bubble ' + (msg.role === 'user' ? 'user' : 'ai') + '">' +
    (msg.image ? '<div style="margin-bottom:6px"><img src="' + msg.image + '" style="max-width:260px;max-height:180px;border-radius:6px;border:1px solid var(--border)" /></div>' : '') +
    renderSimpleMd(msg.text) +
    '</div>'
  ).join('') + (m.busy ? '<div class="im-bubble ai">授课教师正在思考…</div>' : '');

  let bodyHtml = '';
  if (isPractice) {
    // 刷题模式：上方题目卡片 + 下方 IM 聊天流
    bodyHtml = '<div class="immersive-stack">' +
      '<div class="card" style="flex-shrink:0;max-height:42vh;overflow-y:auto">' +
        '<div class="card-hdr">' +
          '<div class="card-title">' + esc(m.title) + (ex ? ('（难度 ' + ex.difficulty + ' · 创新度 ' + ex.novelty + '）') : '') + '</div>' +
          '<div class="row">' +
            (ex && ex.solution ? '<details class="lit-details" style="margin:0"><summary>参考解析</summary><div style="margin-top:6px;line-height:1.7">' + renderSimpleMd(ex.solution) + '</div></details>' : '') +
            (ex && !ex.disputed ? '<button class="btn btn-err" id="btnImDispute">标记异议</button>' : '') +
          '</div>' +
        '</div>' +
        '<div style="line-height:1.75;user-select:text">' + renderSimpleMd((ex && ex.stem) || m.refText || '暂无题目，点击右上角生成。') + '</div>' +
      '</div>' +
      (m.error ? '<div class="err-banner">' + esc(m.error) + '</div>' : '') +
      '<div class="im-chat-col" style="flex:1">' +
        '<div class="im-messages" id="imMessagesBox">' + (msgHtml || '<div class="dim">直接在下方发你的最终答案、推导过程，或 Ctrl+V 粘贴手写草稿；授课教师会自动结合参考解析帮你判断对错并点评思路。</div>') + '</div>' +
        composerHtml +
      '</div>' +
    '</div>';
  } else {
    // 知识精讲模式：左侧基础资料 + 右侧 IM 聊天框
    bodyHtml = '<div class="immersive-split">' +
      '<div class="card" style="overflow-y:auto">' +
        '<div class="card-title">' + esc(m.title) + '</div>' +
        '<div class="dim" style="line-height:1.75;user-select:text">' + renderSimpleMd(m.refText || '') + '</div>' +
      '</div>' +
      '<div class="im-chat-col">' +
        (m.error ? '<div class="err-banner" style="margin:10px">' + esc(m.error) + '</div>' : '') +
        '<div class="im-messages" id="imMessagesBox">' + (msgHtml || '<div class="dim">正在准备本条目精讲，或直接在下方追问。</div>') + '</div>' +
        composerHtml +
      '</div>' +
    '</div>';
  }

  root.innerHTML =
    '<div class="immersive-header">' +
      '<button class="btn" id="btnImExit">← 退出</button>' +
      '<strong style="font-size:15px">' + esc(m.title) + '</strong>' +
      '<div class="spacer"></div>' + headerRight +
    '</div>' + bodyHtml;

  const box = document.getElementById('imMessagesBox');
  if (box) box.scrollTop = box.scrollHeight;

  const inpEl = document.getElementById('imChatInput');
  const autoResize = () => {
    if (!inpEl || m.inputHeight) return;
    inpEl.style.height = 'auto';
    inpEl.style.height = Math.min(Math.max(48, inpEl.scrollHeight), Math.round(window.innerHeight * 0.32)) + 'px';
  };
  const resizer = document.getElementById('imInputResizer');
  if (resizer && inpEl) {
    resizer.onmousedown = (ev) => {
      ev.preventDefault();
      const startY = ev.clientY;
      const startH = inpEl.getBoundingClientRect().height;
      const maxH = Math.round(window.innerHeight * 0.55);
      const onMove = (me) => {
        const nextH = Math.max(48, Math.min(maxH, Math.round(startH + (startY - me.clientY))));
        m.inputHeight = nextH;
        inpEl.style.height = nextH + 'px';
      };
      const onUp = () => {
        window.removeEventListener('mousemove', onMove);
        window.removeEventListener('mouseup', onUp);
      };
      window.addEventListener('mousemove', onMove);
      window.addEventListener('mouseup', onUp);
    };
  }
  if (inpEl) {
    inpEl.value = m.draftText || '';
    if (hadFocus) {
      inpEl.focus();
      if (prevSelStart !== null && prevSelEnd !== null) {
        try { inpEl.setSelectionRange(prevSelStart, prevSelEnd); } catch (_) {}
      }
    }
    inpEl.oninput = () => {
      m.draftText = inpEl.value;
    };
    inpEl.onpaste = (e) => {
      const items = (e.clipboardData && e.clipboardData.items) || [];
      for (const it of items) {
        if (it.type && it.type.startsWith('image/')) {
          const f = it.getAsFile();
          if (f) {
            e.preventDefault();
            if (f.size > 4 * 1024 * 1024) { m.error = '粘贴的图片不能超过 4 MiB。'; renderImmersiveOverlay(); return; }
            const rd = new FileReader();
            rd.onload = () => { m.pendingImage = String(rd.result || ''); renderImmersiveOverlay(); };
            rd.readAsDataURL(f);
            return;
          }
        }
      }
    };
  }

  document.getElementById('btnImExit').onclick = () => {
    immersiveMode = null;
    const ov = document.getElementById('immersiveOverlayRoot');
    if (ov) ov.remove();
    fetchState();
  };
  const sendNow = () => {
    const inp = document.getElementById('imChatInput');
    const val = inp ? inp.value.trim() : '';
    const img = m.pendingImage || '';
    if (!val && !img) return;
    if (inp) inp.value = '';
    _sendImmersiveMessage(val, img);
  };
  document.getElementById('btnImSend').onclick = sendNow;
  if (inpEl) {
    inpEl.onkeydown = (e) => {
      if (m.ctrlEnterSend) {
        if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); sendNow(); }
      } else {
        if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); sendNow(); }
      }
    };
  }
  const chkCtrl = document.getElementById('chkImCtrlEnter');
  if (chkCtrl) {
    chkCtrl.onchange = () => {
      m.ctrlEnterSend = !!chkCtrl.checked;
      renderImmersiveOverlay();
    };
  }
  const btnPickImg = document.getElementById('btnImPickImg');
  const fileImg = document.getElementById('imImgFile');
  if (btnPickImg && fileImg) {
    btnPickImg.onclick = () => fileImg.click();
    fileImg.onchange = () => {
      const f = fileImg.files && fileImg.files[0];
      if (!f) return;
      if (f.size > 4 * 1024 * 1024) { m.error = '图片不能超过 4 MiB。'; renderImmersiveOverlay(); return; }
      const rd = new FileReader();
      rd.onload = () => { m.pendingImage = String(rd.result || ''); renderImmersiveOverlay(); };
      rd.readAsDataURL(f);
    };
  }
  const btnClearImg = document.getElementById('btnImClearImg');
  if (btnClearImg) {
    btnClearImg.onclick = () => { m.pendingImage = ''; renderImmersiveOverlay(); };
  }
  const openImgPreviewModal = (src) => {
    if (!src) return;
    let pv = document.getElementById('imImgLightbox');
    if (pv) pv.remove();
    pv = document.createElement('div');
    pv.id = 'imImgLightbox';
    pv.style.cssText = 'position:fixed;inset:0;z-index:10050;background:rgba(15,24,20,0.78);display:flex;align-items:center;justify-content:center;padding:24px;cursor:zoom-out';
    pv.innerHTML = '<img src="' + src + '" style="max-width:92vw;max-height:88vh;border-radius:8px;box-shadow:0 8px 32px rgba(0,0,0,0.45);background:#fff" />';
    pv.onclick = () => pv.remove();
    document.body.appendChild(pv);
  };
  const btnPrevImg = document.getElementById('btnImPreviewImg');
  if (btnPrevImg) btnPrevImg.onclick = () => openImgPreviewModal(m.pendingImage);
  const thumbImg = document.getElementById('imPendingThumb');
  if (thumbImg) thumbImg.onclick = () => openImgPreviewModal(m.pendingImage);

  const loadCameraDevices = async () => {
    try {
      const r = await postAction({ type: 'camera_devices' });
      if (r && r.ok && Array.isArray(r.devices)) {
        m.cameraDevices = r.devices;
        if (!m.selectedCamera && r.devices.length) m.selectedCamera = r.devices[0].id;
      }
    } catch (_) {}
    renderImmersiveOverlay();
  };
  const btnCamera = document.getElementById('btnImCamera');
  if (btnCamera) {
    btnCamera.onclick = async () => {
      m.cameraOpen = !m.cameraOpen;
      if (m.cameraOpen && (!m.cameraDevices || !m.cameraDevices.length)) {
        renderImmersiveOverlay();
        await loadCameraDevices();
      } else {
        renderImmersiveOverlay();
      }
    };
  }
  const camSel = document.getElementById('imCameraSelect');
  if (camSel) {
    camSel.onchange = () => { m.selectedCamera = camSel.value; };
  }
  const btnCamRefresh = document.getElementById('btnImCamRefresh');
  if (btnCamRefresh) btnCamRefresh.onclick = () => loadCameraDevices();
  const btnCamClose = document.getElementById('btnImCamClose');
  if (btnCamClose) btnCamClose.onclick = () => { m.cameraOpen = false; renderImmersiveOverlay(); };
  const doCameraShot = async () => {
    m.cameraBusy = true; m.error = ''; renderImmersiveOverlay();
    try {
      const r = await postAction({ type: 'camera_capture', camera: m.selectedCamera || '' });
      if (r && r.ok && r.image) {
        m.cameraPreview = r.image;
      } else {
        m.error = (r && r.error) || '拍照失败，请检查摄像头权限或切换设备。';
      }
    } catch (e) {
      m.error = '拍照请求异常：' + String((e && e.message) || e);
    }
    m.cameraBusy = false;
    renderImmersiveOverlay();
  };
  const btnCamShot = document.getElementById('btnImCamShot');
  if (btnCamShot) btnCamShot.onclick = doCameraShot;
  const btnCamRetake = document.getElementById('btnImCamRetake');
  if (btnCamRetake) btnCamRetake.onclick = doCameraShot;
  const camPreviewImg = document.getElementById('imCamPreviewImg');
  if (camPreviewImg) camPreviewImg.onclick = () => openImgPreviewModal(m.cameraPreview);
  const btnCamPreview = document.getElementById('btnImCamPreview');
  if (btnCamPreview) btnCamPreview.onclick = () => openImgPreviewModal(m.cameraPreview);
  const btnCamUse = document.getElementById('btnImCamUse');
  if (btnCamUse) {
    btnCamUse.onclick = () => {
      if (m.cameraPreview) m.pendingImage = m.cameraPreview;
      m.cameraPreview = '';
      m.cameraOpen = false;
      renderImmersiveOverlay();
    };
  }
  root.querySelectorAll('[data-im-quick]').forEach(btn => {
    btn.onclick = () => {
      const q = btn.getAttribute('data-im-quick') || '';
      if (q) _sendImmersiveMessage(q, m.pendingImage || '');
    };
  });
  root.querySelectorAll('[data-im-sym]').forEach(btn => {
    btn.onclick = () => {
      if (!inpEl) return;
      const sym = btn.getAttribute('data-im-sym') || '';
      const s = inpEl.selectionStart || 0;
      const e = inpEl.selectionEnd || 0;
      inpEl.value = inpEl.value.slice(0, s) + sym + inpEl.value.slice(e);
      m.draftText = inpEl.value;
      const pos = s + sym.length;
      inpEl.focus();
      try { inpEl.setSelectionRange(pos, pos); } catch (_) {}
    };
  });

  if (isPractice) {
    _bindBasicModeToggles(root);
    const btnNextQ = document.getElementById('btnImNextQuestion');
    if (btnNextQ) {
      btnNextQ.onclick = async () => {
        if (!Array.isArray(m.queue) || !m.queue.length) return;
        let nextEx = null;
        try {
          const r = await postAction({ type: 'practice_next_exercise', subject: m.subject, module_id: m.moduleId });
          if (r && r.ok) {
            if (r[m.subject]) {
              state[m.subject] = r[m.subject];
              if (Array.isArray(r[m.subject].exercise_queue)) {
                m.queue = r[m.subject].exercise_queue.slice();
              }
            }
            nextEx = r.exercise || (state[m.subject] && state[m.subject].current_exercise) || null;
          }
        } catch (_) {}
        if (!nextEx) {
          nextEx = m.queue.shift();
          if (state && state[m.subject]) {
            state[m.subject].current_exercise = nextEx;
          }
        }
        m.currentExercise = nextEx;
        m.refText = (nextEx && nextEx.stem) || '';
        m.teacherConfirmed = false;
        m.sentRefKey = null;
        m.messages.push({
          role: 'ai',
          text: '已进入下一题（待练队列剩余 ' + m.queue.length + ' 题）。',
        });
        renderImmersiveOverlay();
      };
    }
    const cntInp = document.getElementById('imBatchCount');
    if (cntInp) {
      cntInp.onchange = () => {
        m.batchCount = Math.max(1, Math.min(10, parseInt(cntInp.value || '1', 10) || 1));
        cntInp.value = String(m.batchCount);
      };
    }
    document.getElementById('btnImNextAI').onclick = async () => {
      const cnt = Math.max(1, Math.min(10, parseInt((document.getElementById('imBatchCount') && document.getElementById('imBatchCount').value) || '1', 10) || 1));
      m.batchCount = cnt;
      if (!Array.isArray(m.queue)) m.queue = [];
      const curExNow = m.currentExercise || (state && state[m.subject] && state[m.subject].current_exercise) || null;
      const hadCurrent = !!(curExNow && curExNow.stem);
      const savedCurrent = hadCurrent ? curExNow : null;
      const genActionMap = {
        oep: 'oep_generate_exercise',
        physics: 'phys_generate_exercise',
        chinese: 'chn_generate_exercise',
        chemistry: 'chem_generate_exercise',
        biology: 'bio_generate_exercise',
        gaokao_english: 'gke_generate_exercise',
      };
      const actType = genActionMap[m.subject] || 'oep_generate_exercise';
      m.genBusy = true; m.error = ''; renderImmersiveOverlay();
      let okCnt = 0;
      let fallbackCnt = 0;
      let lastAiErr = '';
      for (let i = 0; i < cnt; i++) {
        let r = null;
        try {
          r = await postAction({
            type: actType,
            subject: m.subject,
            module_id: m.moduleId,
            use_ai: true,
            keep_current: !!(hadCurrent || okCnt > 0),
          });
        } catch (e) {
          m.error = '生成请求失败：' + String((e && e.message) || e);
          break;
        }
        const newEx = (r && r.exercise) || (r && r[m.subject] && r[m.subject].current_exercise) || null;
        if (r && r.ok && newEx) {
          okCnt++;
          if (newEx.source && newEx.source !== 'ai') {
            fallbackCnt++;
            if (newEx.ai_error) lastAiErr = String(newEx.ai_error);
          }
          if (r.oep) state.oep = r.oep;
          if (r.physics) state.physics = r.physics;
          if (r.chinese) state.chinese = r.chinese;
          if (r.chemistry) state.chemistry = r.chemistry;
          if (r.biology) state.biology = r.biology;
          if (r.gaokao_english) state.gaokao_english = r.gaokao_english;
          if (!hadCurrent && okCnt === 1) {
            m.currentExercise = newEx;
            m.refText = newEx.stem || '';
          } else if (r[m.subject] && Array.isArray(r[m.subject].exercise_queue)) {
            m.queue = r[m.subject].exercise_queue.slice();
          } else {
            m.queue.push(newEx);
          }
        } else {
          m.error = (r && r.error) || ('第 ' + (i + 1) + ' 题生成失败');
          break;
        }
      }
      // 若原本已有正在做的题，保持当前题不被立刻顶掉，等教师确认后点击右上角「下一题」进入
      if (hadCurrent && savedCurrent && state && state[m.subject]) {
        m.currentExercise = savedCurrent;
        state[m.subject].current_exercise = savedCurrent;
      }
      m.genBusy = false;
      if (okCnt > 0 && hadCurrent) {
        m.messages.push({
          role: 'ai',
          text: '已按当前难度/创新度生成 ' + okCnt + ' 道新题并加入待练队列（共 ' + m.queue.length + ' 题）' +
            (fallbackCnt > 0 ? '（其中 ' + fallbackCnt + ' 题已自动降级为本地题库' + (lastAiErr ? '：' + lastAiErr : '') + '）' : '') +
            '，当前题目由授课教师确认完成后可在右上角点击「下一题」进入。',
        });
      } else if (fallbackCnt > 0 && !m.error) {
        m.error = '提示：出题未能调用模型（' + (lastAiErr || '请检查「模型与上下文」中的出题模型配置') + '），已自动降级为本地题库。';
      }
      renderImmersiveOverlay();
    };
    const btnDisp = document.getElementById('btnImDispute');
    if (btnDisp) {
      btnDisp.onclick = async () => {
        const r = await postAction({ type: 'oep_dispute_exercise', subject: m.subject, module_id: m.moduleId });
        if (r && r.ok) {
          if (r.oep) state.oep = r.oep;
          if (r.physics) state.physics = r.physics;
          if (state[m.subject] && state[m.subject].current_exercise) {
            m.currentExercise = state[m.subject].current_exercise;
          }
          renderImmersiveOverlay();
        }
      };
    }
  }
}

function renderScienceModuleView(area, subjectKey) {
  const sub = (state && state[subjectKey]) || {};
  const modules = sub.modules || [];
  const defaultMod = subjectKey === 'physics' ? 'P01' : 'M01';
  const sel = sub.selected_module || defaultMod;
  const curMod = modules.find(m => m.id === sel) || modules[0] || { id: sel, name: '模块', scope: '' };
  const idx = sub.current_index;
  const ex = sub.current_exercise;
  const stats = sub.stats || {};
  const subjLabel = sub.label || (subjectKey === 'physics' ? '高考物理' : '高考数学');

  let html = '<div class="card">' +
    '<div class="card-hdr">' +
      '<div><div class="card-title">' + esc(curMod.id + ' · ' + curMod.name) + '</div>' +
      '<div class="dim">' + esc(curMod.scope || '') + '</div></div>' +
      '<div class="row">' +
        '<span class="pill">本模块作答 ' + (stats.module_correct || 0) + '/' + (stats.module_attempts || 0) + '</span>' +
        '<button class="btn btn-primary" id="btnEnterPractice">进入沉浸刷题</button>' +
      '</div>' +
    '</div>' +
    '<div class="row" style="gap:4px">' +
      modules.map(m =>
        '<button class="btn ' + (m.id === sel ? 'btn-primary' : '') + '" style="padding:3px 8px;font-size:12px" data-oep-mod="' + esc(m.id) + '">' + esc(m.id + ' ' + m.name) + '</button>'
      ).join('') +
    '</div>' +
    (oepStatusMsg ? '<div class="ok-banner">' + esc(oepStatusMsg) + '</div>' : '') +
  '</div>';

  // 按章知识与技巧索引
  html += '<div class="card"><div class="card-hdr"><div class="card-title">本章知识与技巧索引</div>' +
    '<div class="row">' +
      '<button class="btn btn-primary" id="btnOepGenIdxAI">AI 生成本章索引</button>' +
    '</div></div>';
  if (!idx || !(idx.entries || []).length) {
    html += '<div class="dim">尚未生成本章索引，可点击上方按钮按章生成。</div>';
  } else {
    html += '<div class="dim">版本：' + esc(idx.version || '') + ' · 来源：' + (idx.source === 'ai' ? 'AI' : '本地') + '</div>';
    (idx.entries || []).forEach(e => {
      html += '<div class="row" style="padding:6px 0;border-top:1px solid var(--border)">' +
        '<span class="badge">' + (e.kind === 'technique' ? '技巧' : '知识') + '</span>' +
        '<span>' + esc(e.name) + '</span>' +
        '<div class="spacer"></div>' +
        '<button class="btn" style="padding:3px 9px;font-size:12px" data-oep-teach="' + esc(e.name) + '">请教师精讲</button>' +
      '</div>';
    });
  }
  html += '</div>';
  area.innerHTML = html;

  const openPractice = async (autoGen) => {
    let curEx = (state && state[subjectKey] && state[subjectKey].current_exercise) || null;
    if (!curEx && autoGen) {
      oepStatusMsg = '正在生成首道题目…'; renderMain();
      const r = await postAction({
        type: 'oep_generate_exercise',
        subject: subjectKey,
        module_id: sel,
        use_ai: true,
      });
      oepStatusMsg = (r && r.ok) ? '' : ('出题失败：' + ((r && r.error) || '未知错误'));
      if (r && r.ok) {
        if (r.oep) state.oep = r.oep;
        if (r.physics) state.physics = r.physics;
        curEx = r.exercise;
      }
    }
    const subObj = (state && state[subjectKey]) || {};
    const curQueue = Array.isArray(subObj.exercise_queue) ? subObj.exercise_queue.slice() : [];
    const confirmed = !!(curEx && curEx.teacher_confirmed);
    const initMsgs = [];
    if (confirmed) {
      initMsgs.push({
        role: 'ai',
        text: curQueue.length > 0
          ? '教师已确认本题完成！点击右上角「下一题」即可进入下一题（待练队列剩余 ' + curQueue.length + ' 题）。'
          : '教师已确认本题完成！可在右上角设置数量并点击「AI 生成题目」继续刷题。',
      });
    }
    immersiveMode = {
      kind: 'practice',
      subject: subjectKey,
      moduleId: sel,
      title: subjLabel + ' · ' + curMod.id + ' ' + curMod.name + ' · 刷题',
      refText: (curEx && curEx.stem) || '',
      currentExercise: curEx,
      queue: curQueue,
      sentRefKey: null,
      teacherConfirmed: confirmed,
      messages: initMsgs,
      busy: false,
      error: '',
    };
    renderImmersiveOverlay();
  };

  document.querySelectorAll('[data-oep-mod]').forEach(btn => {
    btn.onclick = async () => {
      oepStatusMsg = '';
      await postAction({ type: 'oep_select_module', subject: subjectKey, module_id: btn.getAttribute('data-oep-mod') });
      await fetchState();
    };
  });
  $('btnEnterPractice').onclick = () => openPractice(true);
  $('btnOepGenIdxAI').onclick = async () => {
    oepStatusMsg = '正在生成本章索引…'; renderMain();
    const r = await postAction({ type: 'oep_generate_index', subject: subjectKey, module_id: sel, use_ai: true });
    oepStatusMsg = (r && r.ok) ? '本章索引已更新。' : ('生成失败：' + ((r && r.error) || '未知错误'));
    await fetchState();
  };
  document.querySelectorAll('[data-oep-teach]').forEach(btn => {
    btn.onclick = () => {
      const name = btn.getAttribute('data-oep-teach');
      const entriesText = (idx && idx.entries ? idx.entries.map(x => '- [' + (x.kind === 'technique' ? '技巧' : '知识') + '] ' + x.name).join('\n') : '');
      immersiveMode = {
        kind: 'teach',
        subject: subjectKey,
        moduleId: sel,
        title: subjLabel + ' · ' + curMod.id + ' · ' + name,
        refText: '**所属模块**：' + curMod.id + ' ' + curMod.name + '\n\n**考查范围**：' + (curMod.scope || '') + '\n\n**本章知识与技巧脉络**：\n' + entriesText,
        messages: [],
        busy: false,
        error: '',
      };
      renderImmersiveOverlay();
      _sendImmersiveMessage('请系统讲解「' + name + '」的核心概念、常见题型、思维触发点与易错点，并给一道典型例题。');
    };
  });
}

function _basicModeCtrlHtml(subjKey, obj, modId) {
  const on = !!(obj && obj.basic_mode);
  const mid = modId || (obj && (obj.selected_module || obj.active_module_id)) || '';
  const mt = (obj && obj.module_targets && mid && obj.module_targets[mid]) ? obj.module_targets[mid] : null;
  const baseD = (mt && mt.difficulty_target != null) ? mt.difficulty_target : ((obj && obj.difficulty_target) ?? 25);
  const baseN = (mt && mt.novelty_target != null) ? mt.novelty_target : ((obj && obj.novelty_target) ?? 20);
  const d = on ? Math.min(35, baseD) : baseD;
  const n = on ? Math.min(25, baseN) : baseN;
  const maxD = on ? 35 : 100;
  const maxN = on ? 25 : 100;
  return '<label class="row" style="gap:4px;cursor:pointer;font-size:12.5px" title="开启后难度上限 35、创新度上限 25，着重巩固必背基础清单；关闭后恢复原有进度">' +
    '<input type="checkbox" data-basic-mode-subj="' + esc(subjKey) + '" ' + (on ? 'checked' : '') + ' />' +
    '<span>基础模式</span></label>' +
    '<span class="pill" style="display:inline-flex;align-items:center;gap:6px;flex-wrap:wrap">' +
      '<label style="display:inline-flex;align-items:center;gap:4px;cursor:pointer">难度' +
        '<input type="range" min="0" max="' + maxD + '" step="5" value="' + d + '" style="width:72px" ' +
          'data-target-axis="difficulty" data-target-subj="' + esc(subjKey) + '" data-target-mod="' + esc(mid) + '" />' +
        '<span data-target-val="difficulty" style="min-width:22px;text-align:right">' + d + '</span>' +
      '</label>' +
      '<span style="opacity:.45">·</span>' +
      '<label style="display:inline-flex;align-items:center;gap:4px;cursor:pointer">创新度' +
        '<input type="range" min="0" max="' + maxN + '" step="5" value="' + n + '" style="width:72px" ' +
          'data-target-axis="novelty" data-target-subj="' + esc(subjKey) + '" data-target-mod="' + esc(mid) + '" />' +
        '<span data-target-val="novelty" style="min-width:22px;text-align:right">' + n + '</span>' +
      '</label>' +
      (on ? '<span style="font-size:11px;opacity:.75">（基础上限）</span>' : '') +
    '</span>';
}
function _bindBasicModeToggles(rootEl) {
  const root = rootEl || document;
  root.querySelectorAll('[data-basic-mode-subj]').forEach(chk => {
    chk.addEventListener('change', async () => {
      const subj = chk.getAttribute('data-basic-mode-subj');
      const r = await postAction({ type: 'set_basic_mode', subject: subj, enabled: !!chk.checked });
      if (r && r.ok) {
        if (r[subj]) state[subj] = r[subj];
        if (immersiveMode) renderImmersiveOverlay();
        else renderMain();
      }
    });
  });
  root.querySelectorAll('[data-target-axis]').forEach(inp => {
    const valSpan = inp.parentElement && inp.parentElement.querySelector('[data-target-val]');
    inp.addEventListener('input', () => {
      if (valSpan) valSpan.textContent = inp.value;
    });
    inp.addEventListener('change', async () => {
      const subj = inp.getAttribute('data-target-subj');
      const mid = inp.getAttribute('data-target-mod') || '';
      const axis = inp.getAttribute('data-target-axis');
      const val = parseInt(inp.value, 10);
      if (Number.isNaN(val)) return;
      const payload = { type: 'set_module_targets', subject: subj, module_id: mid };
      payload[axis] = val;
      const r = await postAction(payload);
      if (r && r.ok) {
        if (r[subj]) state[subj] = r[subj];
        if (immersiveMode) renderImmersiveOverlay();
        else renderMain();
      }
    });
  });
}

let gkeStatusMsg = '';
function renderGaokaoEnglishModuleView(area) {
  const gke = (state && state.gaokao_english) || {};
  const modules = gke.modules || [];
  const sel = gke.active_module_id || 'E03';
  const curMod = gke.active_module || modules.find(m => m.id === sel) || { id: sel, name: '语法填空', scope: '' };
  const items = gke.index_items || [];
  const memEntries = items.filter(e => e.kind === 'memory');
  const ktEntries = items.filter(e => e.kind !== 'memory');
  const memSet = new Set(gke.memorized_ids || []);
  const exercises = gke.exercises || [];
  const ex = exercises[0] || null;
  const masteredCnt = memEntries.filter(e => memSet.has(e.id)).length;

  let html = '<div class="card">' +
    '<div class="card-hdr">' +
      '<div><div class="card-title">' + esc(curMod.id + ' · ' + curMod.name) + '</div>' +
      '<div class="dim">' + esc(curMod.scope || '') + '</div></div>' +
      '<div class="row">' +
        '<button class="btn" id="btnGkeAskTeacher">进入授课教师对话</button>' +
      '</div>' +
    '</div>' +
    '<div class="row" style="gap:4px">' +
      modules.map(m =>
        '<button class="btn ' + (m.id === sel ? 'btn-primary' : '') + '" style="padding:3px 8px;font-size:12px" data-gke-mod="' + esc(m.id) + '">' + esc(m.id + ' ' + m.name) + '</button>'
      ).join('') +
    '</div>' +
    (gkeStatusMsg ? '<div class="ok-banner">' + esc(gkeStatusMsg) + '</div>' : '') +
  '</div>';

  html += '<div class="card"><div class="card-hdr">' +
    '<div><div class="card-title">必背高频表达与避坑铁律（已掌握 ' + masteredCnt + '/' + memEntries.length + '）</div>' +
    '<div class="dim">勾选标记已掌握，随时可向授课教师追问同义替换与长难句拆解。</div></div>' +
    '<div class="row"><button class="btn btn-primary" id="btnGkeGenIdx">AI 生成/刷新本题型技巧索引</button></div></div>';
  memEntries.forEach(e => {
    const done = memSet.has(e.id);
    html += '<div class="row" style="padding:6px 0;border-top:1px solid var(--border)">' +
      '<input type="checkbox" data-gke-mem="' + esc(e.id) + '" ' + (done ? 'checked' : '') + ' style="cursor:pointer" />' +
      '<span class="badge ' + (done ? 'badge-pass' : '') + '">必背</span>' +
      '<div style="flex:1;line-height:1.55">' + renderSimpleMd(e.summary || '') + '</div>' +
    '</div>';
  });
  if (ktEntries.length) {
    html += '<div style="margin-top:10px;border-top:1px solid var(--border);padding-top:8px">';
    ktEntries.forEach(e => {
      html += '<div style="padding:5px 0"><strong>[' + (e.kind === 'technique' ? '技巧' : '考点') + '] ' + esc(e.title || '') + '</strong>：' + renderSimpleMd(e.summary || '') +
        (e.pitfall ? '<div class="dim" style="font-size:12px">易错：' + renderSimpleMd(e.pitfall) + '</div>' : '') + '</div>';
    });
    html += '</div>';
  }
  html += '</div>';

  html += '<div class="card"><div class="card-hdr">' +
    '<div><div class="card-title">新高考英语专项训练</div>' +
    '<div class="dim">覆盖阅读七选五、完形、语法填空、应用文（15分）与读后续写（25分），按新高考五档标准阅卷润色。</div></div>' +
    '<div class="row">' +
      _basicModeCtrlHtml('gaokao_english', gke) +
      '<button class="btn btn-primary" id="btnGkeGenStd">生成自适应题目</button>' +
    '</div></div>';

  if (ex) {
    html += '<div class="exchange-prompt" style="margin-top:6px">' + renderSimpleMd(ex.stem || '') + '</div>' +
      '<textarea id="gkeAnswerInput" class="lit-input" rows="5" placeholder="在此写下你的答案或英文作文...">' + esc(ex.user_answer || '') + '</textarea>' +
      '<div class="row" style="margin-top:8px">' +
        '<button class="btn btn-primary" id="btnGkeSubmit">提交五档阅卷</button>' +
        '<button class="btn" id="btnGkeAskEx">带本题去问授课教师</button>' +
      '</div>';
    if (ex.process_feedback) {
      html += '<div class="exchange-reply" style="margin-top:8px"><strong>阅卷与润色反馈</strong>\n' + renderSimpleMd(ex.process_feedback) + '</div>';
    }
    if (ex.solution) {
      html += '<details class="lit-details" style="margin-top:8px"><summary>查看参考解析 / 高分范文</summary><div style="margin-top:6px;line-height:1.7">' + renderSimpleMd(ex.solution) + '</div></details>';
    }
  } else {
    html += '<div class="dim" style="padding:10px 0">本题型还没有题目，点击右上角「生成真题标准题」开始练习。</div>';
  }
  html += '</div>';

  area.innerHTML = html;

  area.querySelectorAll('[data-gke-mod]').forEach(btn => {
    btn.addEventListener('click', () => {
      gkeStatusMsg = '';
      sendAction('gke_select_module', { module_id: btn.getAttribute('data-gke-mod') }).then(r => {
        if (r && r.gaokao_english) { state.gaokao_english = r.gaokao_english; renderMain(); }
      });
    });
  });
  area.querySelectorAll('[data-gke-mem]').forEach(chk => {
    chk.addEventListener('change', () => {
      sendAction('gke_toggle_memorized', { item_id: chk.getAttribute('data-gke-mem') }).then(r => {
        if (r && r.gaokao_english) { state.gaokao_english = r.gaokao_english; renderMain(); }
      });
    });
  });
  if ($('btnGkeAskTeacher')) $('btnGkeAskTeacher').addEventListener('click', () => askTeacherWithContext('gaokao_english', '当前学习高考英语题型：' + curMod.id + ' ' + curMod.name + '（' + (curMod.scope || '') + '）'));
  if ($('btnGkeGenIdx')) $('btnGkeGenIdx').addEventListener('click', () => {
    gkeStatusMsg = '正在生成本题型考点与技巧索引...'; renderMain();
    sendAction('gke_generate_index', { module_id: sel }).then(r => {
      gkeStatusMsg = (r && r.ok) ? ('已更新索引（' + ((r.index && r.index.model) || 'local') + '）') : '索引生成失败';
      if (r && r.gaokao_english) state.gaokao_english = r.gaokao_english;
      renderMain();
    });
  });
  const genEx = (difficulty) => {
    gkeStatusMsg = '正在命制新高考英语专项题...'; renderMain();
    sendAction('gke_generate_exercise', { module_id: sel, difficulty }).then(r => {
      gkeStatusMsg = (r && r.ok) ? ('已生成题目（' + ((r.exercise && r.exercise.model) || 'local') + '）') : '题目生成失败';
      if (r && r.gaokao_english) state.gaokao_english = r.gaokao_english;
      renderMain();
    });
  };
  if ($('btnGkeGenBasic')) $('btnGkeGenBasic').addEventListener('click', () => genEx('basic'));
  if ($('btnGkeGenStd')) $('btnGkeGenStd').addEventListener('click', () => genEx('standard'));
  if ($('btnGkeGenHard')) $('btnGkeGenHard').addEventListener('click', () => genEx('challenge'));
  if ($('btnGkeSubmit') && ex) $('btnGkeSubmit').addEventListener('click', () => {
    const ans = ($('gkeAnswerInput') && $('gkeAnswerInput').value) || '';
    if (!ans.trim()) { gkeStatusMsg = '请先输入作答内容'; renderMain(); return; }
    gkeStatusMsg = '正在按新高考五档标准阅卷...'; renderMain();
    sendAction('gke_submit_attempt', { module_id: sel, exercise_id: ex.id, user_answer: ans }).then(r => {
      gkeStatusMsg = (r && r.ok) ? '阅卷完成' : ((r && r.error) || '提交失败');
      if (r && r.gaokao_english) state.gaokao_english = r.gaokao_english;
      renderMain();
    });
  });
  if ($('btnGkeAskEx') && ex) $('btnGkeAskEx').addEventListener('click', () => {
    askTeacherWithContext('gaokao_english', '正在讨论高考英语 ' + curMod.id + ' 题目：\n' + (ex.stem || ''));
  });
}

let bioStatusMsg = '';
function renderBiologyModuleView(area) {
  const bio = (state && state.biology) || {};
  const modules = bio.modules || [];
  const sel = bio.active_module_id || 'B04';
  const curMod = bio.active_module || modules.find(m => m.id === sel) || { id: sel, name: '遗传规律与分子电泳定位', scope: '' };
  const items = bio.index_items || [];
  const memEntries = items.filter(e => e.kind === 'memory');
  const ktEntries = items.filter(e => e.kind !== 'memory');
  const memSet = new Set(bio.memorized_ids || []);
  const exercises = bio.exercises || [];
  const ex = exercises[0] || null;
  const masteredCnt = memEntries.filter(e => memSet.has(e.id)).length;

  let html = '<div class="card">' +
    '<div class="card-hdr">' +
      '<div><div class="card-title">' + esc(curMod.id + ' · ' + curMod.name) + '</div>' +
      '<div class="dim">' + esc(curMod.scope || '') + '</div></div>' +
      '<div class="row">' +
        '<button class="btn" id="btnBioAskTeacher">进入授课教师对话</button>' +
      '</div>' +
    '</div>' +
    '<div class="row" style="gap:4px">' +
      modules.map(m =>
        '<button class="btn ' + (m.id === sel ? 'btn-primary' : '') + '" style="padding:3px 8px;font-size:12px" data-bio-mod="' + esc(m.id) + '">' + esc(m.id + ' ' + m.name) + '</button>'
      ).join('') +
    '</div>' +
    (bioStatusMsg ? '<div class="ok-banner">' + esc(bioStatusMsg) + '</div>' : '') +
  '</div>';

  html += '<div class="card"><div class="card-hdr">' +
    '<div><div class="card-title">必背长句表述与概念边界（已背熟 ' + masteredCnt + '/' + memEntries.length + '）</div>' +
    '<div class="dim">2026 新高考生物核心失分点：长句因果链与专业术语边界。</div></div>' +
    '<div class="row"><button class="btn btn-primary" id="btnBioGenIdx">AI 生成/刷新本章知识索引</button></div></div>';
  memEntries.forEach(e => {
    const done = memSet.has(e.id);
    html += '<div class="row" style="padding:6px 0;border-top:1px solid var(--border)">' +
      '<input type="checkbox" data-bio-mem="' + esc(e.id) + '" ' + (done ? 'checked' : '') + ' style="cursor:pointer" />' +
      '<span class="badge ' + (done ? 'badge-pass' : '') + '">必背</span>' +
      '<div style="flex:1;line-height:1.55">' + renderSimpleMd(e.summary || '') + '</div>' +
    '</div>';
  });
  if (ktEntries.length) {
    html += '<div style="margin-top:10px;border-top:1px solid var(--border);padding-top:8px">';
    ktEntries.forEach(e => {
      html += '<div style="padding:5px 0"><strong>[' + (e.kind === 'technique' ? '模型' : '概念') + '] ' + esc(e.title || '') + '</strong>：' + renderSimpleMd(e.summary || '') +
        (e.pitfall ? '<div class="dim" style="font-size:12px">易错：' + renderSimpleMd(e.pitfall) + '</div>' : '') + '</div>';
    });
    html += '</div>';
  }
  html += '</div>';

  html += '<div class="card"><div class="card-hdr">' +
    '<div><div class="card-title">高考生物情境大题训练（电泳 / 系谱 / 对照柱状 / 光合曲线）</div>' +
    '<div class="dim">配图统一走结构化高保真图表，聚焦实验探究与长句因果链阅卷。</div></div>' +
    '<div class="row">' +
      _basicModeCtrlHtml('biology', bio) +
      '<button class="btn btn-primary" id="btnBioGenStd">生成自适应大题</button>' +
    '</div></div>';

  if (ex) {
    if (ex.diagram_svg) {
      html += '<div style="margin:8px 0;overflow-x:auto">' + ex.diagram_svg + '</div>';
    }
    html += '<div class="exchange-prompt" style="margin-top:6px">' + renderSimpleMd(ex.stem || '') + '</div>' +
      '<textarea id="bioAnswerInput" class="lit-input" rows="4" placeholder="在此分小问写下你的答案与长句因果推理...">' + esc(ex.user_answer || '') + '</textarea>' +
      '<div class="row" style="margin-top:8px">' +
        '<button class="btn btn-primary" id="btnBioSubmit">提交因果链阅卷</button>' +
        '<button class="btn" id="btnBioAskEx">带本题去问授课教师</button>' +
      '</div>';
    if (ex.process_feedback) {
      html += '<div class="exchange-reply" style="margin-top:8px"><strong>阅卷反馈</strong>\n' + renderSimpleMd(ex.process_feedback) + '</div>';
    }
    if (ex.solution) {
      html += '<details class="lit-details" style="margin-top:8px"><summary>查看参考解析与采分关键词</summary><div style="margin-top:6px;line-height:1.7">' + renderSimpleMd(ex.solution) + '</div></details>';
    }
  } else {
    html += '<div class="dim" style="padding:10px 0">本模块还没有题目，点击右上角「生成标准大题」开始练题。</div>';
  }
  html += '</div>';

  area.innerHTML = html;

  area.querySelectorAll('[data-bio-mod]').forEach(btn => {
    btn.addEventListener('click', () => {
      bioStatusMsg = '';
      sendAction('bio_select_module', { module_id: btn.getAttribute('data-bio-mod') }).then(r => {
        if (r && r.biology) { state.biology = r.biology; renderMain(); }
      });
    });
  });
  area.querySelectorAll('[data-bio-mem]').forEach(chk => {
    chk.addEventListener('change', () => {
      sendAction('bio_toggle_memorized', { item_id: chk.getAttribute('data-bio-mem') }).then(r => {
        if (r && r.biology) { state.biology = r.biology; renderMain(); }
      });
    });
  });
  if ($('btnBioAskTeacher')) $('btnBioAskTeacher').addEventListener('click', () => askTeacherWithContext('biology', '当前学习高考生物模块：' + curMod.id + ' ' + curMod.name + '（' + (curMod.scope || '') + '）'));
  if ($('btnBioGenIdx')) $('btnBioGenIdx').addEventListener('click', () => {
    bioStatusMsg = '正在生成本章知识与长句表达索引...'; renderMain();
    sendAction('bio_generate_index', { module_id: sel }).then(r => {
      bioStatusMsg = (r && r.ok) ? ('已更新索引（' + ((r.index && r.index.model) || 'local') + '）') : '索引生成失败';
      if (r && r.biology) state.biology = r.biology;
      renderMain();
    });
  });
  const genEx = (difficulty) => {
    bioStatusMsg = '正在命制高考生物大题...'; renderMain();
    sendAction('bio_generate_exercise', { module_id: sel, difficulty }).then(r => {
      bioStatusMsg = (r && r.ok) ? ('已生成大题（' + ((r.exercise && r.exercise.model) || 'local') + '）') : '大题生成失败';
      if (r && r.biology) state.biology = r.biology;
      renderMain();
    });
  };
  if ($('btnBioGenBasic')) $('btnBioGenBasic').addEventListener('click', () => genEx('basic'));
  if ($('btnBioGenStd')) $('btnBioGenStd').addEventListener('click', () => genEx('standard'));
  if ($('btnBioGenHard')) $('btnBioGenHard').addEventListener('click', () => genEx('challenge'));
  if ($('btnBioSubmit') && ex) $('btnBioSubmit').addEventListener('click', () => {
    const ans = ($('bioAnswerInput') && $('bioAnswerInput').value) || '';
    if (!ans.trim()) { bioStatusMsg = '请先输入作答内容'; renderMain(); return; }
    bioStatusMsg = '正在进行因果链阅卷...'; renderMain();
    sendAction('bio_submit_attempt', { module_id: sel, exercise_id: ex.id, user_answer: ans }).then(r => {
      bioStatusMsg = (r && r.ok) ? '阅卷完成' : ((r && r.error) || '提交失败');
      if (r && r.biology) state.biology = r.biology;
      renderMain();
    });
  });
  if ($('btnBioAskEx') && ex) $('btnBioAskEx').addEventListener('click', () => {
    askTeacherWithContext('biology', '正在讨论高考生物 ' + curMod.id + ' 题目：\n' + (ex.stem || ''));
  });
}

let chemStatusMsg = '';
function renderChemistryModuleView(area) {
  const chem = (state && state.chemistry) || {};
  const modules = chem.modules || [];
  const sel = chem.active_module_id || 'H06';
  const curMod = chem.active_module || modules.find(m => m.id === sel) || { id: sel, name: '化学反应速率与化学平衡', scope: '' };
  const items = chem.index_items || [];
  const memEntries = items.filter(e => e.kind === 'memory');
  const ktEntries = items.filter(e => e.kind !== 'memory');
  const memSet = new Set(chem.memorized_ids || []);
  const exercises = chem.exercises || [];
  const ex = exercises[0] || null;
  const masteredCnt = memEntries.filter(e => memSet.has(e.id)).length;

  let html = '<div class="card">' +
    '<div class="card-hdr">' +
      '<div><div class="card-title">' + esc(curMod.id + ' · ' + curMod.name) + '</div>' +
      '<div class="dim">' + esc(curMod.scope || '') + '</div></div>' +
      '<div class="row">' +
        '<button class="btn" id="btnChemAskTeacher">进入授课教师对话</button>' +
      '</div>' +
    '</div>' +
    '<div class="row" style="gap:4px">' +
      modules.map(m =>
        '<button class="btn ' + (m.id === sel ? 'btn-primary' : '') + '" style="padding:3px 8px;font-size:12px" data-chem-mod="' + esc(m.id) + '">' + esc(m.id + ' ' + m.name) + '</button>'
      ).join('') +
    '</div>' +
    (chemStatusMsg ? '<div class="ok-banner">' + esc(chemStatusMsg) + '</div>' : '') +
  '</div>';

  html += '<div class="card"><div class="card-hdr">' +
    '<div><div class="card-title">必背核心规律与高频坑点（已背熟 ' + masteredCnt + '/' + memEntries.length + '）</div>' +
    '<div class="dim">勾选标记已掌握，也可一键让授课教师举反例或深入拆解。</div></div>' +
    '<div class="row"><button class="btn btn-primary" id="btnChemGenIdx">AI 生成/刷新本章知识索引</button></div></div>';
  memEntries.forEach(e => {
    const done = memSet.has(e.id);
    html += '<div class="row" style="padding:6px 0;border-top:1px solid var(--border)">' +
      '<input type="checkbox" data-chem-mem="' + esc(e.id) + '" ' + (done ? 'checked' : '') + ' style="cursor:pointer" />' +
      '<span class="badge ' + (done ? 'badge-pass' : '') + '">必背</span>' +
      '<div style="flex:1;line-height:1.55">' + renderSimpleMd(e.summary || '') + '</div>' +
    '</div>';
  });
  if (ktEntries.length) {
    html += '<div style="margin-top:10px;border-top:1px solid var(--border);padding-top:8px">';
    ktEntries.forEach(e => {
      html += '<div style="padding:5px 0"><strong>[' + (e.kind === 'technique' ? '模型' : '知识') + '] ' + esc(e.title || '') + '</strong>：' + renderSimpleMd(e.summary || '') +
        (e.pitfall ? '<div class="dim" style="font-size:12px">易错：' + renderSimpleMd(e.pitfall) + '</div>' : '') + '</div>';
    });
    html += '</div>';
  }
  html += '</div>';

  html += '<div class="card"><div class="card-hdr">' +
    '<div><div class="card-title">高考化学综合大题训练</div>' +
    '<div class="dim">支持按 2026 新高考标准命制平衡综合大题、有机推断/逆合成大题并逐问阅卷。</div></div>' +
    '<div class="row">' +
      _basicModeCtrlHtml('chemistry', chem) +
      '<button class="btn btn-primary" id="btnChemGenStd">生成自适应大题</button>' +
    '</div></div>';

  if (ex) {
    if (ex.diagram_svg) {
      html += '<div style="margin:8px 0;overflow-x:auto">' + ex.diagram_svg + '</div>';
    }
    html += '<div class="exchange-prompt" style="margin-top:6px">' + renderSimpleMd(ex.stem || '') + '</div>' +
      '<textarea id="chemAnswerInput" class="lit-input" rows="4" placeholder="在此分小问写下你的解答过程与结果...">' + esc(ex.user_answer || '') + '</textarea>' +
      '<div class="row" style="margin-top:8px">' +
        '<button class="btn btn-primary" id="btnChemSubmit">提交逐问阅卷</button>' +
        '<button class="btn" id="btnChemAskEx">带本题去问授课教师</button>' +
      '</div>';
    if (ex.process_feedback) {
      html += '<div class="exchange-reply" style="margin-top:8px"><strong>阅卷反馈</strong>\n' + renderSimpleMd(ex.process_feedback) + '</div>';
    }
    if (ex.solution) {
      html += '<details class="lit-details" style="margin-top:8px"><summary>查看参考解析与采分点</summary><div style="margin-top:6px;line-height:1.7">' + renderSimpleMd(ex.solution) + '</div></details>';
    }
  } else {
    html += '<div class="dim" style="padding:10px 0">本模块还没有题目，点击右上角「生成标准大题」开始练题。</div>';
  }
  html += '</div>';

  area.innerHTML = html;

  area.querySelectorAll('[data-chem-mod]').forEach(btn => {
    btn.addEventListener('click', () => {
      chemStatusMsg = '';
      sendAction('chem_select_module', { module_id: btn.getAttribute('data-chem-mod') }).then(r => {
        if (r && r.chemistry) { state.chemistry = r.chemistry; renderMain(); }
      });
    });
  });
  area.querySelectorAll('[data-chem-mem]').forEach(chk => {
    chk.addEventListener('change', () => {
      sendAction('chem_toggle_memorized', { item_id: chk.getAttribute('data-chem-mem') }).then(r => {
        if (r && r.chemistry) { state.chemistry = r.chemistry; renderMain(); }
      });
    });
  });
  const btnAsk = $('btnChemAskTeacher');
  if (btnAsk) btnAsk.addEventListener('click', () => askTeacherWithContext('chemistry', '当前学习高考化学模块：' + curMod.id + ' ' + curMod.name + '（' + (curMod.scope || '') + '）'));
  const btnIdx = $('btnChemGenIdx');
  if (btnIdx) btnIdx.addEventListener('click', () => {
    chemStatusMsg = '正在生成本章知识与解题模型索引...'; renderMain();
    sendAction('chem_generate_index', { module_id: sel }).then(r => {
      chemStatusMsg = (r && r.ok) ? ('已更新索引（' + ((r.index && r.index.model) || 'local') + '）') : '索引生成失败';
      if (r && r.chemistry) state.chemistry = r.chemistry;
      renderMain();
    });
  });
  const genEx = (difficulty) => {
    chemStatusMsg = '正在命制高考化学大题...'; renderMain();
    sendAction('chem_generate_exercise', { module_id: sel, difficulty }).then(r => {
      chemStatusMsg = (r && r.ok) ? ('已生成大题（' + ((r.exercise && r.exercise.model) || 'local') + '）') : '大题生成失败';
      if (r && r.chemistry) state.chemistry = r.chemistry;
      renderMain();
    });
  };
  if ($('btnChemGenBasic')) $('btnChemGenBasic').addEventListener('click', () => genEx('basic'));
  if ($('btnChemGenStd')) $('btnChemGenStd').addEventListener('click', () => genEx('standard'));
  if ($('btnChemGenHard')) $('btnChemGenHard').addEventListener('click', () => genEx('challenge'));
  if ($('btnChemSubmit') && ex) $('btnChemSubmit').addEventListener('click', () => {
    const ans = ($('chemAnswerInput') && $('chemAnswerInput').value) || '';
    if (!ans.trim()) { chemStatusMsg = '请先输入作答内容'; renderMain(); return; }
    chemStatusMsg = '正在逐问批改...'; renderMain();
    sendAction('chem_submit_attempt', { module_id: sel, exercise_id: ex.id, user_answer: ans }).then(r => {
      chemStatusMsg = (r && r.ok) ? '阅卷完成' : ((r && r.error) || '提交失败');
      if (r && r.chemistry) state.chemistry = r.chemistry;
      renderMain();
    });
  });
  if ($('btnChemAskEx') && ex) $('btnChemAskEx').addEventListener('click', () => {
    askTeacherWithContext('chemistry', '正在讨论高考化学 ' + curMod.id + ' 题目：\n' + (ex.stem || ''));
  });
}

let physStatusMsg = '';
function renderPhysicsModuleView(area) {
  const phy = (state && state.physics) || {};
  const modules = phy.modules || [];
  const sel = phy.selected_module || 'P03';
  const curMod = modules.find(m => m.id === sel) || { id: sel, name: '牛顿运动定律与典型模型', scope: '' };
  const idx = phy.current_index;
  const entries = (idx && idx.entries) || [];
  const memEntries = entries.filter(e => e.kind === 'memory');
  const ktEntries = entries.filter(e => e.kind !== 'memory');
  const memSet = new Set(phy.memorized_ids || []);
  const ex = phy.current_exercise;
  const stats = phy.stats || {};

  let html = '<div class="card">' +
    '<div class="card-hdr">' +
      '<div><div class="card-title">' + esc(curMod.id + ' · ' + curMod.name) + '</div>' +
      '<div class="dim">' + esc(curMod.scope || '') + '</div></div>' +
      '<div class="row">' +
        '<span class="pill">本模块作答 ' + (stats.module_correct || 0) + '/' + (stats.module_attempts || 0) + '</span>' +
        '<button class="btn" id="btnPhysAskTeacher">进入授课教师对话</button>' +
      '</div>' +
    '</div>' +
    '<div class="row" style="gap:4px">' +
      modules.map(m =>
        '<button class="btn ' + (m.id === sel ? 'btn-primary' : '') + '" style="padding:3px 8px;font-size:12px" data-phys-mod="' + esc(m.id) + '">' + esc(m.id + ' ' + m.name) + '</button>'
      ).join('') +
    '</div>' +
    (physStatusMsg ? '<div class="ok-banner">' + esc(physStatusMsg) + '</div>' : '') +
  '</div>';

  // 必背二级结论 / 临界条件 / 口诀背诵清单（物理高频痛点）
  const masteredCnt = memEntries.filter(e => memSet.has(e.id)).length;
  html += '<div class="card"><div class="card-hdr">' +
    '<div><div class="card-title">必背二级结论与临界口诀（已背熟 ' + masteredCnt + '/' + memEntries.length + '）</div>' +
    '<div class="dim">考场秒杀结论与易错边界，勾选标记已背熟，也可以一键让教师出反例或推导验证。</div></div>' +
    '<div class="row">' +
      '<button class="btn btn-primary" id="btnPhysGenIdxAI">AI 生成本章索引与必背</button>' +
    '</div></div>';
  memEntries.forEach(e => {
    const done = memSet.has(e.id);
    html += '<div class="row" style="padding:6px 0;border-top:1px solid var(--border)">' +
      '<input type="checkbox" data-phys-mem="' + esc(e.id) + '" ' + (done ? 'checked' : '') + ' style="cursor:pointer" />' +
      '<span class="badge ' + (done ? 'badge-pass' : '') + '">必背</span>' +
      '<span style="flex:1;' + (done ? 'opacity:0.75' : '') + '">' + esc(e.name) + '</span>' +
      '<button class="btn" style="padding:2px 8px;font-size:12px" data-phys-teach="' + esc(e.name) + '">推导/防坑</button>' +
    '</div>';
  });
  html += '</div>';

  // 基础概念与模型方法索引
  html += '<details class="card lit-details" open>' +
    '<summary>本章基础知识与模型方法（' + ktEntries.length + ' 条 · 来源：' + esc((idx && idx.source) || 'preset') + '）</summary>' +
    '<div style="margin-top:8px">' +
    ktEntries.map(e =>
      '<div class="row" style="padding:5px 0;border-top:1px solid var(--border)">' +
        '<span class="badge">' + (e.kind === 'technique' ? '技巧' : '知识') + '</span>' +
        '<span>' + esc(e.name) + '</span>' +
        '<div class="spacer"></div>' +
        '<button class="btn" style="padding:2px 8px;font-size:12px" data-phys-teach="' + esc(e.name) + '">请教师精讲</button>' +
      '</div>'
    ).join('') +
    '</div></details>';

  // 双轴自适应练习与过程评估
  html += '<div class="card"><div class="card-hdr"><div class="card-title">双轴自适应练习（难度 / 创新度）</div>' +
    '<div class="row">' +
      _basicModeCtrlHtml('physics', phy) +
      '<button class="btn btn-primary" id="btnPhysGenExAI">AI 出题</button>' +
    '</div></div>';

  if (!ex) {
    html += '<div class="dim">点击「AI 出题」开始本模块训练。</div>';
  } else {
    if (ex.diagram_svg) {
      html += '<div style="margin:8px 0;overflow-x:auto">' + ex.diagram_svg + '</div>';
    }
    html += '<div class="exchange-prompt"><strong>题干</strong>（难度 ' + ex.difficulty + ' · 创新度 ' + ex.novelty + (ex.disputed ? ' · 已标记异议' : '') + '）\n' + renderSimpleMd(ex.stem || '') + '</div>';
    html += '<div class="grid-2">' +
      '<input class="input" id="physAnsInput" value="' + esc(ex.user_answer || '') + '" placeholder="输入最终答案…" />' +
      '<div class="row"><button class="btn btn-primary" id="btnPhysSubmitEx">提交答案</button>' +
      '<button class="btn" id="btnPhysAskEx">带题问教师</button>' +
      (!ex.disputed ? '<button class="btn btn-err" id="btnPhysDispute">标记题目异议</button>' : '') + '</div>' +
    '</div>';
    html += '<textarea class="textarea" id="physProcInput" rows="3" placeholder="选填：写下模型识别、受力/能量/动量方程与临界判断，提交后可获得过程评估…">' + esc(ex.user_process || '') + '</textarea>';
    if (ex.submitted) {
      html += '<div class="' + (ex.is_correct ? 'ok-banner' : 'err-banner') + '">' +
        (ex.is_correct ? '答案正确！' : ('答案不匹配，参考答案：' + esc(ex.expected_answer || ''))) + '</div>';
      if (ex.solution) html += '<div class="exchange-reply"><strong>参考解析</strong>\n' + renderSimpleMd(ex.solution) + '</div>';
      if (ex.process_feedback) html += '<div class="exchange-reply"><strong>过程评估</strong>\n' + renderSimpleMd(ex.process_feedback) + '</div>';
    }
  }
  html += '</div>';
  area.innerHTML = html;

  document.querySelectorAll('[data-phys-mod]').forEach(btn => {
    btn.onclick = async () => {
      physStatusMsg = '';
      await postAction({ type: 'phys_select_module', module_id: btn.getAttribute('data-phys-mod') });
      await fetchState();
    };
  });
  document.querySelectorAll('[data-phys-mem]').forEach(chk => {
    chk.onchange = async () => {
      await postAction({ type: 'phys_toggle_memorized', entry_id: chk.getAttribute('data-phys-mem') });
      await fetchState();
    };
  });
  $('btnPhysAskTeacher').onclick = () => {
    askTeacherWithContext('physics', '我正在复习高考物理 ' + curMod.id + '「' + curMod.name + '」（' + curMod.scope + '），请帮我梳理核心物理模型、临界条件与高频易错点。');
  };
  $('btnPhysGenIdxAI').onclick = async () => {
    physStatusMsg = '正在依据课标与教研要点生成本章索引与必背清单…'; renderMain();
    const r = await postAction({ type: 'phys_generate_index', module_id: sel, use_ai: true });
    physStatusMsg = (r && r.ok) ? '本章物理索引与必背清单已更新。' : ('生成失败：' + ((r && r.error) || '未知错误'));
    await fetchState();
  };
  document.querySelectorAll('[data-phys-teach]').forEach(btn => {
    btn.onclick = () => {
      const name = btn.getAttribute('data-phys-teach');
      askTeacherWithContext('physics', '请针对高考物理 ' + curMod.id + ' 的这条内容「' + name + '」给出简洁推导、适用边界（什么情况下会失效）以及一道经典防坑例题。');
    };
  });
  $('btnPhysGenExAI').onclick = async () => {
    physStatusMsg = '正在出题…'; renderMain();
    const r = await postAction({
      type: 'phys_generate_exercise',
      module_id: sel,
      use_ai: true,
    });
    physStatusMsg = (r && r.ok) ? '' : ('出题失败：' + ((r && r.error) || '未知错误'));
    await fetchState();
  };
  if ($('btnPhysSubmitEx')) {
    $('btnPhysSubmitEx').onclick = async () => {
      const r = await postAction({
        type: 'phys_submit_exercise',
        module_id: sel,
        answer: $('physAnsInput').value || '',
        process: $('physProcInput').value || '',
      });
      if (r && r.ok) await fetchState();
      else { physStatusMsg = (r && r.error) || '提交失败'; renderMain(); }
    };
  }
  if ($('btnPhysAskEx') && ex) {
    $('btnPhysAskEx').onclick = () => {
      askTeacherWithContext('physics', '我在做高考物理 ' + curMod.id + ' 这道题，请先帮我做模型识别并给轻提示：\n题干：' + (ex.stem || '') + '\n我的思路：' + ($('physProcInput').value || '（暂无）'));
    };
  }
  if ($('btnPhysDispute')) {
    $('btnPhysDispute').onclick = async () => {
      const r = await postAction({ type: 'phys_dispute_exercise', module_id: sel });
      if (r && r.ok) { physStatusMsg = '已标记题目异议并从统计中排除。'; await fetchState(); }
    };
  }
}

let chnMode = 'classical'; // 'classical' (课内文言文精读左右分栏) | 'module' (C01-C06 模块与练题)
let chnActiveNote = null;  // { term, meaning }
let chnStatusMsg = '';
let chnChatBusy = false;
let chnChatErr = '';

function _highlightClassicalParagraph(para, notes) {
  const keys = Object.keys(notes || {}).sort((a, b) => b.length - a.length);
  if (!keys.length) return esc(para);
  let out = '';
  let i = 0;
  while (i < para.length) {
    let matched = null;
    for (let k = 0; k < keys.length; k++) {
      const term = keys[k];
      if (para.startsWith(term, i)) { matched = term; break; }
    }
    if (matched) {
      out += '<span data-cls-term="' + esc(matched) + '" style="border-bottom:1.5px dashed #365344;background:#e3eadc;padding:0 2px;border-radius:3px;cursor:pointer;font-weight:600">' + esc(matched) + '</span>';
      i += matched.length;
    } else {
      out += esc(para[i]);
      i += 1;
    }
  }
  return out;
}

function renderChineseModuleView(area) {
  const chn = (state && state.chinese) || {};
  const modules = chn.modules || [];
  const sel = chn.selected_module || 'C03';
  const curMod = modules.find(m => m.id === sel) || { id: sel, name: '文言文阅读与教考衔接', scope: '' };
  const clsList = chn.classical_list || [];
  const curCls = chn.current_classical || { id: 'quanxue', title: '劝学（节选）', author: '荀子', paragraphs: [], notes: {} };
  const ctx = (state && state.ai_context) || {};
  const chnExchanges = (ctx.exchanges || []).filter(e => e.course === 'chinese').slice(-16);

  let html = '<div class="card"><div class="card-hdr">' +
    '<div><div class="card-title">高考语文 · ' + (chnMode === 'classical' ? '课内文言文精读' : esc(curMod.id + ' ' + curMod.name)) + '</div>' +
    '<div class="dim">' + (chnMode === 'classical' ? '左侧点击高亮实词/虚词/句式查看简易注释，右侧与授课教师实时讨论概念与教考衔接。' : esc(curMod.scope || '')) + '</div></div>' +
    '<div class="row">' +
      '<button class="btn ' + (chnMode === 'classical' ? 'btn-primary' : '') + '" id="btnChnModeClassical">课内文言文精读</button>' +
      '<button class="btn ' + (chnMode === 'module' ? 'btn-primary' : '') + '" id="btnChnModeModule">高考板块与练题</button>' +
    '</div></div>' +
    (chnStatusMsg ? '<div class="ok-banner">' + esc(chnStatusMsg) + '</div>' : '') +
  '</div>';

  if (chnMode === 'classical') {
    // 左原文+可点注释，右教师聊天讨论
    html += '<div class="grid-2" style="align-items:start">';

    // 左栏：课内文言文原文 + 简易注释框
    html += '<div class="card">' +
      '<div class="row" style="gap:4px">' +
        clsList.map(item =>
          '<button class="btn ' + (item.id === curCls.id ? 'btn-primary' : '') + '" style="padding:3px 8px;font-size:12px" data-cls-pick="' + esc(item.id) + '">' + esc(item.title) + '</button>'
        ).join('') +
      '</div>' +
      '<div style="border-top:1px solid var(--border);padding-top:8px">' +
        '<div style="font-size:16px;font-weight:700">' + esc(curCls.title) + ' <span class="dim" style="font-weight:400">· ' + esc(curCls.author || '') + '（' + esc(curCls.source || '') + '）</span></div>' +
        '<div style="margin-top:10px;display:flex;flex-direction:column;gap:10px;font-size:15px;line-height:2.0;user-select:text">' +
          (curCls.paragraphs || []).map(p => '<p style="margin:0;text-indent:2em">' + _highlightClassicalParagraph(p, curCls.notes || {}) + '</p>').join('') +
        '</div>' +
      '</div>' +
      '<div style="margin-top:8px;padding:10px 12px;border-radius:0.45rem;background:var(--bg-sub);border:1px solid var(--border)">' +
        (chnActiveNote
          ? '<div><strong>【' + esc(chnActiveNote.term) + '】</strong> ' + esc(chnActiveNote.meaning) + '</div>'
          : '<div class="dim">点击上方原文中带下划线高亮的字词，即可在此查看简易注释。</div>') +
      '</div>' +
    '</div>';

    // 右栏：与授课教师实时讨论当前篇目与概念
    html += '<div class="card">' +
      '<div class="card-hdr"><div class="card-title">与授课教师讨论 · ' + esc(curCls.title) + '</div><span class="badge">共享上下文</span></div>' +
      (chnChatErr ? '<div class="err-banner">' + esc(chnChatErr) + '</div>' : '') +
      '<div class="exchange-box" style="max-height:46vh;overflow-y:auto;padding-right:4px">' +
        (chnExchanges.length
          ? chnExchanges.map(ex =>
              '<div><div class="exchange-meta"><strong>你</strong><span>' + esc(ex.created_at || '') + '</span></div>' +
              '<div class="exchange-prompt">' + esc(ex.prompt || '') + '</div>' +
              '<div class="exchange-meta" style="margin-top:6px"><strong>授课教师</strong></div>' +
              '<div class="exchange-reply">' + renderSimpleMd(ex.reply || '') + '</div></div>'
            ).join('')
          : '<div class="dim">可以直接向教师提问：比如某句的特殊句式、实词古今异义、作者论证逻辑或高考如何迁移考查。</div>') +
      '</div>' +
      '<textarea class="textarea" id="chnClassicChatInput" rows="3" placeholder="输入你想和教师讨论的字词、句式或思想概念…"></textarea>' +
      '<div class="row"><span class="hint-gray">自动关联当前篇目《' + esc(curCls.title) + '》原文</span><div class="spacer"></div>' +
      '<button class="btn btn-primary" id="btnChnClassicSend" ' + (chnChatBusy ? 'disabled' : '') + '>' + (chnChatBusy ? '教师思考中…' : '发送讨论') + '</button></div>' +
    '</div>';

    html += '</div>';
    area.innerHTML = html;

    $('btnChnModeClassical').onclick = () => { chnMode = 'classical'; renderMain(); };
    $('btnChnModeModule').onclick = () => { chnMode = 'module'; renderMain(); };
    document.querySelectorAll('[data-cls-pick]').forEach(btn => {
      btn.onclick = async () => {
        chnActiveNote = null;
        await postAction({ type: 'chn_select_classical', text_id: btn.getAttribute('data-cls-pick') });
        await fetchState();
      };
    });
    document.querySelectorAll('[data-cls-term]').forEach(el => {
      el.onclick = () => {
        const term = el.getAttribute('data-cls-term');
        chnActiveNote = { term, meaning: (curCls.notes || {})[term] || '' };
        renderMain();
      };
    });
    $('btnChnClassicSend').onclick = async () => {
      const prompt = ($('chnClassicChatInput').value || '').trim();
      if (!prompt || chnChatBusy) return;
      chnChatBusy = true; chnChatErr = ''; renderMain();
      const unitInfo = '正在精读课内文言文《' + curCls.title + '》（' + (curCls.author || '') + '）。原文：' + (curCls.paragraphs || []).join('');
      const r = await postAction({ type: 'ai_teacher_ask', course: 'chinese', prompt, unit: curCls.id, unit_info: unitInfo });
      if (!r || !r.ok) { chnChatBusy = false; chnChatErr = (r && r.error) || '提问失败'; renderMain(); return; }
      const jid = r.job_id;
      const finish = async (res) => {
        chnChatBusy = false;
        if (res && res.status === 'error') chnChatErr = res.error || '模型调用失败';
        await fetchState();
      };
      teacherJobCallbacks.set(jid, finish);
      const poll = async () => {
        if (!teacherJobCallbacks.has(jid)) return;
        try {
          const st = await postAction({ type: 'ai_teacher_job_status', job_id: jid });
          if (!st || !st.ok) {
            teacherJobCallbacks.delete(jid);
            await finish({ status: 'error', error: (st && st.error) || '轮询任务状态失败' });
            return;
          }
          if (st.status && st.status !== 'running') {
            teacherJobCallbacks.delete(jid);
            await finish(st);
            return;
          }
        } catch (e) {
          teacherJobCallbacks.delete(jid);
          await finish({ status: 'error', error: '网络异常：' + String((e && e.message) || e) });
          return;
        }
        setTimeout(poll, 1200);
      };
      setTimeout(poll, 1500);
    };
    return;
  }

  // 高考板块与练题模式（C01–C06）
  const idx = chn.current_index;
  const ex = chn.current_exercise;
  const stats = chn.stats || {};
  html += '<div class="card"><div class="row" style="gap:4px">' +
    modules.map(m =>
      '<button class="btn ' + (m.id === sel ? 'btn-primary' : '') + '" style="padding:3px 8px;font-size:12px" data-chn-mod="' + esc(m.id) + '">' + esc(m.id + ' ' + m.name) + '</button>'
    ).join('') +
    '<div class="spacer"></div><span class="pill">本模块作答 ' + (stats.module_correct || 0) + '/' + (stats.module_attempts || 0) + '</span>' +
  '</div></div>';

  html += '<div class="card"><div class="card-hdr"><div class="card-title">本章知识与素养技巧</div>' +
    '<div class="row">' +
    '<button class="btn btn-primary" id="btnChnGenIdxAI">AI 生成本章索引</button></div></div>';
  ((idx && idx.entries) || []).forEach(e => {
    html += '<div class="row" style="padding:5px 0;border-top:1px solid var(--border)">' +
      '<span class="badge">' + (e.kind === 'technique' ? '技巧' : '知识') + '</span>' +
      '<span>' + esc(e.name) + '</span><div class="spacer"></div>' +
      '<button class="btn" style="padding:2px 8px;font-size:12px" data-chn-teach="' + esc(e.name) + '">请教师精讲</button></div>';
  });
  html += '</div>';

  html += '<div class="card"><div class="card-hdr"><div class="card-title">双轴情境练题</div>' +
    '<div class="row">' + _basicModeCtrlHtml('chinese', chn) +
    '<button class="btn btn-primary" id="btnChnGenExAI">AI 出情境题</button></div></div>';
  if (!ex) {
    html += '<div class="dim">点击上方按钮开始本模块练习。</div>';
  } else {
    html += '<div class="exchange-prompt"><strong>题干</strong>\n' + esc(ex.stem || '') + '</div>' +
      '<div class="grid-2"><input class="input" id="chnAnsInput" value="' + esc(ex.user_answer || '') + '" placeholder="输入你的核心答案…" />' +
      '<div class="row"><button class="btn btn-primary" id="btnChnSubmitEx">提交答案</button>' +
      '<button class="btn" id="btnChnAskEx">带题问教师</button>' +
      (!ex.disputed ? '<button class="btn btn-err" id="btnChnDispute">标记异议</button>' : '') + '</div></div>' +
      '<textarea class="textarea" id="chnProcInput" rows="3" placeholder="选填：写下你的审题与文本依据分析，提交后可获得过程评估…">' + esc(ex.user_process || '') + '</textarea>';
    if (ex.submitted) {
      html += '<div class="' + (ex.is_correct ? 'ok-banner' : 'err-banner') + '">' +
        (ex.is_correct ? '要点命中！' : ('参考答案：' + esc(ex.expected_answer || ''))) + '</div>';
      if (ex.solution) html += '<div class="exchange-reply"><strong>参考解析</strong>\n' + renderSimpleMd(ex.solution) + '</div>';
      if (ex.process_feedback) html += '<div class="exchange-reply"><strong>过程评估</strong>\n' + renderSimpleMd(ex.process_feedback) + '</div>';
    }
  }
  html += '</div>';
  area.innerHTML = html;

  $('btnChnModeClassical').onclick = () => { chnMode = 'classical'; renderMain(); };
  $('btnChnModeModule').onclick = () => { chnMode = 'module'; renderMain(); };
  document.querySelectorAll('[data-chn-mod]').forEach(btn => {
    btn.onclick = async () => { chnStatusMsg = ''; await postAction({ type: 'chn_select_module', module_id: btn.getAttribute('data-chn-mod') }); await fetchState(); };
  });
  $('btnChnGenIdxAI').onclick = async () => { chnStatusMsg = '正在生成本章索引…'; renderMain(); const r = await postAction({ type: 'chn_generate_index', module_id: sel, use_ai: true }); chnStatusMsg = (r && !r.ok) ? ('生成失败：' + (r.error || '')) : ''; await fetchState(); };
  document.querySelectorAll('[data-chn-teach]').forEach(btn => {
    btn.onclick = () => askTeacherWithContext('chinese', '高考语文 ' + curMod.id + ' 知识点：' + btn.getAttribute('data-chn-teach'));
  });
  $('btnChnGenExAI').onclick = async () => { chnStatusMsg = '正在出题…'; renderMain(); const r = await postAction({ type: 'chn_generate_exercise', module_id: sel, use_ai: true }); chnStatusMsg = (r && !r.ok) ? ('出题失败：' + (r.error || '未知错误')) : ''; await fetchState(); };
  if ($('btnChnSubmitEx')) $('btnChnSubmitEx').onclick = async () => { await postAction({ type: 'chn_submit_exercise', module_id: sel, answer: $('chnAnsInput').value || '', process: $('chnProcInput').value || '' }); await fetchState(); };
  if ($('btnChnAskEx') && ex) $('btnChnAskEx').onclick = () => askTeacherWithContext('chinese', '高考语文 ' + curMod.id + ' 题目：' + (ex.stem || ''));
  if ($('btnChnDispute')) $('btnChnDispute').onclick = async () => { await postAction({ type: 'chn_dispute_exercise', module_id: sel }); await fetchState(); };
}

function renderOverviewView(area) {
  const mus = (state && state.snapshot) || {};
  const lit = (state && state.lit_snapshot) || {};
  const eng = (state && state.eng_snapshot) || {};
  const oep = (state && state.oep) || {};
  const trgs = (state && state.triggers) || [];
  const ctx = (state && state.ai_context) || {};
  const dueExprs = (state && state.due_expressions_count) || 0;

  let html = '<div class="card"><div class="card-hdr">' +
    '<div><div class="card-title">跨学科学习总览</div><div class="dim">一屏查看全部学科进度、待复习表达、短板与思维触发点。</div></div>' +
    '<button class="btn btn-primary" id="btnExportArchive">导出学习档案 (JSON)</button></div>' +
    '<div class="grid-2">' +
      '<div class="rec-card"><strong>🎹 音乐素养 · Stage ' + (mus.stage || 0) + '</strong>' +
        '<div class="dim">今日课次：' + (mus.today_sessions || []).length + ' · 待巩固短板：' + (mus.weak_items || []).length + '</div>' +
        '<button class="btn" data-jump-course="music">进入音乐素养</button></div>' +
      '<div class="rec-card"><strong>📚 文学素养 · Stage ' + (lit.stage || 0) + '</strong>' +
        '<div class="dim">今日课次：' + (lit.today_sessions || []).length + ' · 书架书目：' + (lit.bookshelf || []).length + '</div>' +
        '<button class="btn" data-jump-course="literature">进入文学素养</button></div>' +
      '<div class="rec-card"><strong>🔤 英语素养 · Stage ' + (eng.stage || 0) + '</strong>' +
        '<div class="dim">今日课次：' + (eng.today_sessions || []).length + ' · 到期 SRS 表达：' + dueExprs + '</div>' +
        '<button class="btn" data-jump-course="english">进入英语素养</button></div>' +
      '<div class="rec-card"><strong>📐 高考数学</strong>' +
        '<div class="dim">当前模块：' + esc(oep.selected_module || 'M09') + ' · 状态：' + (oep.enabled ? '已启用' : '未启用') + '</div>' +
        '<button class="btn" id="btnJumpOep">' + (oep.enabled ? '进入高考数学' : '去启用高考数学') + '</button></div>' +
    '</div>' +
    '<div class="row" style="margin-top:4px">' +
      '<span class="pill">统一教师对话：' + (ctx.total_exchanges || 0) + ' 轮</span>' +
      '<span class="pill">实时记忆：' + (ctx.live_memories || []).length + ' 条</span>' +
      '<span class="pill">Trigger 档案：' + trgs.length + ' 条</span>' +
    '</div></div>';
  area.innerHTML = html;

  document.querySelectorAll('[data-jump-course]').forEach(btn => {
    btn.onclick = async () => {
      currentView = 'course';
      currentTab = 'today';
      await postAction({ type: 'set_active_course', course: btn.getAttribute('data-jump-course') });
      await fetchState();
    };
  });
  $('btnJumpOep').onclick = async () => {
    if (oep.enabled) {
      currentView = 'course';
      await postAction({ type: 'set_active_course', course: 'oep' });
      await fetchState();
    } else {
      currentView = 'modules';
      renderTopMidi(); renderMain();
    }
  };
  $('btnExportArchive').onclick = async () => {
    const r = await postAction({ type: 'export_course_archive' });
    if (r && r.ok && r.archive) {
      const blob = new Blob([JSON.stringify(r.archive, null, 2)], { type: 'application/json;charset=utf-8' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = 'oit-course-archive-' + new Date().toISOString().slice(0, 10) + '.json';
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    }
  };
}

function renderExternalView(area) {
  const list = (state && state.external_problems) || [];
  let html = '';
  if (extErr) html += '<div class="err-banner">' + esc(extErr) + '</div>';
  html += '<div class="card"><div class="card-title">导入外部题目（跨学科连续问答）</div>' +
    '<div class="dim">粘贴任意学科的题干文字或上传题目图片，由统一授课教师围绕原题连续解答与追问。</div>' +
    '<div class="grid-2">' +
      '<input class="input" id="extTitleInput" placeholder="题目标题（选填）" />' +
      '<input class="input" id="extImageInput" type="file" accept="image/png,image/jpeg,image/webp" />' +
    '</div>' +
    '<textarea class="textarea" id="extContentInput" rows="3" placeholder="粘贴题目文字、条件或你的初步思路…"></textarea>' +
    '<div class="row"><div class="spacer"></div><button class="btn btn-primary" id="btnAddExtProb" ' + (extBusy ? 'disabled' : '') + '>导入题目</button></div></div>';

  if (list.length) {
    html += '<div class="card"><div class="card-title">已导入题目（' + list.length + '）</div><div class="row">';
    list.forEach(item => {
      const isAct = activeExtProblem && activeExtProblem.id === item.id;
      html += '<button class="btn ' + (isAct ? 'btn-primary' : '') + '" data-open-ext="' + esc(item.id) + '">' +
        esc(item.title) + ' (' + (item.turns || 0) + ')</button>';
    });
    html += '</div></div>';
  }

  if (activeExtProblem) {
    const p = activeExtProblem;
    html += '<div class="card"><div class="card-hdr"><div class="card-title">' + esc(p.title) + '</div>' +
      '<button class="btn btn-err" id="btnDelExtProb">删除题目</button></div>' +
      (p.content ? '<div class="exchange-prompt">' + esc(p.content) + '</div>' : '') +
      (p.image ? '<img src="' + esc(p.image) + '" style="max-width:100%;max-height:360px;object-fit:contain;border:1px solid var(--border);border-radius:6px" />' : '') +
      '<div class="exchange-box">' +
      (p.history || []).map(h =>
        '<div><div class="exchange-meta"><strong>你</strong><span>' + esc(h.created_at || '') + '</span></div>' +
        '<div class="exchange-prompt">' + esc(h.prompt || '') + '</div>' +
        '<div class="exchange-meta" style="margin-top:6px"><strong>授课教师</strong><span>' + esc(h.model || '') + '</span></div>' +
        '<div class="exchange-reply">' + renderSimpleMd(h.reply || '') + '</div></div>'
      ).join('') +
      '</div>' +
      '<textarea class="textarea" id="extAskInput" rows="3" placeholder="向授课教师提问（可要求轻提示、关键突破口或完整解析）…"></textarea>' +
      '<div class="row"><div class="spacer"></div><button class="btn btn-primary" id="btnSendExtAsk" ' + (extBusy ? 'disabled' : '') + '>' +
      (extBusy ? '教师思考中…' : '发送提问') + '</button></div></div>';
  }
  area.innerHTML = html;

  $('btnAddExtProb').onclick = async () => {
    extErr = '';
    const title = ($('extTitleInput').value || '').trim();
    const content = ($('extContentInput').value || '').trim();
    const file = $('extImageInput').files && $('extImageInput').files[0];
    let imageData = '';
    if (file) {
      if (file.size > 4 * 1024 * 1024) { extErr = '图片不能超过 4 MiB。'; renderMain(); return; }
      imageData = await new Promise((resolve) => {
        const rd = new FileReader();
        rd.onload = () => resolve(String(rd.result || ''));
        rd.onerror = () => resolve('');
        rd.readAsDataURL(file);
      });
    }
    const r = await postAction({ type: 'ext_add_problem', title, content, image: imageData });
    if (r && r.ok) { activeExtProblem = r.problem; await fetchState(); }
    else { extErr = (r && r.error) || '导入失败'; renderMain(); }
  };
  document.querySelectorAll('[data-open-ext]').forEach(btn => {
    btn.onclick = async () => {
      extErr = '';
      const r = await postAction({ type: 'ext_get_problem', id: btn.getAttribute('data-open-ext') });
      if (r && r.ok) { activeExtProblem = r.problem; renderMain(); }
    };
  });
  if ($('btnDelExtProb') && activeExtProblem) {
    $('btnDelExtProb').onclick = async () => {
      const r = await postAction({ type: 'ext_remove_problem', id: activeExtProblem.id });
      if (r && r.ok) { activeExtProblem = null; await fetchState(); }
    };
  }
  if ($('btnSendExtAsk') && activeExtProblem) {
    $('btnSendExtAsk').onclick = async () => {
      const prompt = ($('extAskInput').value || '').trim();
      if (!prompt || extBusy) return;
      extBusy = true; extErr = ''; renderMain();
      const r = await postAction({ type: 'ext_ask_problem', id: activeExtProblem.id, prompt });
      if (!r || !r.ok) { extBusy = false; extErr = (r && r.error) || '提问失败'; renderMain(); return; }
      const jid = r.job_id;
      const finish = async (res) => {
        extBusy = false;
        if (res && res.status === 'error') extErr = res.error || '模型调用失败';
        else if (res && res.problem) activeExtProblem = res.problem;
        await fetchState();
      };
      teacherJobCallbacks.set(jid, finish);
      const poll = async () => {
        if (!teacherJobCallbacks.has(jid)) return;
        try {
          const st = await postAction({ type: 'ai_teacher_job_status', job_id: jid });
          if (!st || !st.ok) {
            teacherJobCallbacks.delete(jid);
            await finish({ status: 'error', error: (st && st.error) || '轮询任务状态失败' });
            return;
          }
          if (st.status && st.status !== 'running') {
            teacherJobCallbacks.delete(jid);
            await finish(st);
            return;
          }
        } catch (e) {
          teacherJobCallbacks.delete(jid);
          await finish({ status: 'error', error: '网络异常：' + String((e && e.message) || e) });
          return;
        }
        setTimeout(poll, 1200);
      };
      setTimeout(poll, 1500);
    };
  }
}

function renderCustomCourseView(area, cid) {
  const desc = ((state && state.courses_catalog) || []).find(x => x.id === cid) || { name: cid, description: '' };
  area.innerHTML = '<div class="card"><div class="card-title">' + esc(desc.name) + '</div>' +
    '<div class="dim">' + esc(desc.description || '该科目通过课程注册表挂载，可直接切换至「教师对话」使用统一授课教师。') + '</div></div>';
}

document.querySelectorAll('.sidebar .nav-item[data-view]').forEach(btn => {
  btn.onclick = () => {
    workspace = null;
    stopPerfTimers();
    currentView = btn.getAttribute('data-view');
    renderTopMidi();
    renderMain();
  };
});

document.querySelectorAll('#subjSwitch .subj-btn').forEach(btn => {
  btn.onclick = async () => {
    const cid = btn.getAttribute('data-course');
    workspace = null;
    stopPerfTimers();
    await postAction({type: 'set_active_course', course: cid});
    await fetchState();
  };
});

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
if ($('btnPianoSamples')) {
  $('btnPianoSamples').onclick = async () => {
    const ps = state && state.piano_samples;
    if (ps && ps.installed) { preloadPianoSamples(); return; }
    await postAction({type: 'install_piano_samples'});
    await fetchState();
  };
}
if ($('btnEngRetake')) {
  $('btnEngRetake').onclick = () => startEngPlacement();
}
// 电脑键盘演奏映射（A-K 对应 C4-C5 白键，W/E/T/Y/U 对应黑键，支持和弦）与英语听写 Ctrl+R 重播
const PC_PIANO_MAP = {
  KeyA: 60, KeyW: 61, KeyS: 62, KeyE: 63, KeyD: 64, KeyF: 65, KeyT: 66,
  KeyG: 67, KeyY: 68, KeyH: 69, KeyU: 70, KeyJ: 71, KeyK: 72, KeyO: 73, KeyL: 74,
};
const pcHeldKeys = new Set();
document.addEventListener('keydown', (e) => {
  const tag = (e.target && e.target.tagName) ? e.target.tagName.toUpperCase() : '';
  const inInput = (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT');
  if (e.ctrlKey && !e.shiftKey && !e.altKey && (e.key === 'r' || e.key === 'R')) {
    if (workspace && workspace.mode === 'eng_drill') {
      e.preventDefault();
      const actEl = document.activeElement;
      const qid = (actEl && actEl.id && actEl.id.startsWith('dict_')) ? actEl.id.slice(5) : null;
      const btn = qid ? document.querySelector('[data-play-dict="' + qid + '"]') : document.querySelector('[data-play-dict]');
      if (btn) btn.click();
      return;
    }
  }
  if (inInput) return;
  if (e.code === 'Space' && workspace && workspace.mode === 'performance' && workspace.prepLeft > 0) {
    e.preventDefault();
    startActualRec();
    return;
  }
  if (workspace && (workspace.mode === 'theory' || workspace.mode === 'performance')) {
    const midi = PC_PIANO_MAP[e.code];
    if (midi !== undefined && !pcHeldKeys.has(e.code)) {
      pcHeldKeys.add(e.code);
      pianoNoteOn(midi, 96);
      if (workspace.mode === 'theory') handleTheoryMidi(midi, true);
      else handlePerfMidi(midi, true);
    }
  }
});
document.addEventListener('keyup', (e) => {
  if (!pcHeldKeys.has(e.code)) return;
  pcHeldKeys.delete(e.code);
  const midi = PC_PIANO_MAP[e.code];
  if (midi !== undefined) {
    pianoNoteOff(midi);
    if (workspace && workspace.mode === 'theory') handleTheoryMidi(midi, false);
    else if (workspace && workspace.mode === 'performance') handlePerfMidi(midi, false);
  }
});

let es = null;
function connectSSE() {
  if (es) { try { es.close(); } catch (_) {} }
  es = new EventSource('/api/events?token=' + encodeURIComponent(TOKEN));
  es.addEventListener('update', () => fetchState());
  es.addEventListener('lit_job', (ev) => {
    try {
      const d = JSON.parse(ev.data || '{}');
      const cb = d.job_id && litJobCallbacks.get(d.job_id);
      if (cb) {
        litJobCallbacks.delete(d.job_id);
        cb(d);
      }
    } catch (_) {}
  });
  es.addEventListener('eng_job', (ev) => {
    try {
      const d = JSON.parse(ev.data || '{}');
      const cb = d.job_id && engJobCallbacks.get(d.job_id);
      if (cb) {
        engJobCallbacks.delete(d.job_id);
        cb(d);
      }
    } catch (_) {}
  });
  es.addEventListener('teacher_job', (ev) => {
    try {
      const d = JSON.parse(ev.data || '{}');
      const cb = d.job_id && teacherJobCallbacks.get(d.job_id);
      if (cb) {
        teacherJobCallbacks.delete(d.job_id);
        cb(d);
      }
    } catch (_) {}
  });
  es.addEventListener('midi', (ev) => {
    try {
      const d = JSON.parse(ev.data || '{}');
      const kind = d.status & 0xF0;
      const isOn = (kind === 0x90 && d.value > 0);
      const isOff = (kind === 0x80 || (kind === 0x90 && d.value === 0));
      if (!isOn && !isOff) return;
      if (isOn) pianoNoteOn(d.key, d.value || 96);
      else pianoNoteOff(d.key);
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
