# -*- coding: utf-8 -*-
"""长期课程页面 HTML 主体骨架与弹窗。"""

COURSE_BODY_HTML = r"""<body>
<div class="app">
  <header class="site-header">
    <div class="site-header-brand">
      <button class="btn header-btn" id="btnCourseExit" type="button" title="返回上一页">← 返回</button>
      <button class="btn header-btn" id="btnCourseSidebar" type="button" title="显示或隐藏 OIT 侧边栏">☰ 侧边栏</button>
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
      <div class="tool-nav">
        <button class="nav-item" data-view="overview" id="navViewOverview"><span class="nav-code">ALL</span>学习总览</button>
        <button class="nav-item" data-view="report" id="navViewReport"><span class="nav-code">RPT</span>学习报告</button>
        <button class="nav-item" data-view="staged" id="navViewStaged"><span class="nav-code">STG</span>暂存题目</button>
        <button class="nav-item" data-view="external" id="navViewExternal"><span class="nav-code">Q&A</span>外部题目</button>
        <button class="nav-item" data-view="teacher" id="navViewTeacher"><span class="nav-code">AI</span>授课教师</button>
        <button class="nav-item" data-view="style" id="navViewStyle"><span class="nav-code">STY</span>教师风格</button>
        <button class="nav-item" data-view="models" id="navViewModels"><span class="nav-code">MDL</span>模型配置</button>
        <button class="nav-item" data-view="modules" id="navViewModules"><span class="nav-code">EXT</span>课程管理</button>
      </div>
      <h2>课程目录</h2>
      <div id="courseNavList" aria-label="课程目录"></div>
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
            <button class="tab" data-tab="stage0">Stage 0 试学</button>
            <button class="tab" data-tab="classical" hidden>文言文精读</button>
            <button class="tab" data-tab="practice" hidden>专项练题</button>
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
          <button class="btn" id="btnPianoMute" aria-pressed="false">钢琴音效：开</button>
          <button class="btn" id="btnPianoSamples" title="下载真钢琴采样音源">钢琴音源</button>
        </div>
        <div class="midi-bar" id="litBookBar" style="display:none">
          <span class="pill pill-accent" id="litActiveBookPill">自由阅读</span>
        </div>
        <div class="midi-bar" id="engStatusBar" style="display:none">
          <span class="pill pill-accent" id="engPlacementPill">尚未摸底</span>
          <button class="btn" id="btnEngRetake">重新摸底</button>
        </div>
        <div class="midi-bar" id="gaokaoStatusBar" style="display:none">
          <span class="pill pill-accent" id="gaokaoActiveModPill">当前模块</span>
          <button class="btn" id="btnGaokaoSwitchMod" type="button">切换章节</button>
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

"""
