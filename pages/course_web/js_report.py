# -*- coding: utf-8 -*-
"""学习报告前端视图（学习概况 / 素养画像 / 教师评语 / 历史报告）。"""

JS_REPORT = r"""
const _RPT_TABS = [['overview', '学习概况'], ['profile', '素养画像'], ['commentary', '教师评语'], ['history', '历史报告']];
const _RPT_PRESETS = [['session', '本次训练'], ['today', '今日'], ['7d', '最近 7 天'], ['30d', '最近 30 天'], ['custom', '自定义区间']];
const _RPT_TYPE_LABELS = { session: '本次训练', daily: '日报', weekly: '周报', monthly: '月报', custom: '自定义区间' };
const _RPT_MODE_LABELS = { smart: '智能混合', practice: '辅助练习', independent: '独立检验', test: '独立检验', variant: '错因变式', review: '延迟复验' };
const _RPT_LEVEL_RANK = { I: 1, II: 2, III: 3, IV: 4, V: 5, 'Ⅰ': 1, 'Ⅱ': 2, 'Ⅲ': 3, 'Ⅳ': 4, 'Ⅴ': 5 };

function _rptCourseName(cid) {
  if (!cid || cid === 'all') return '全部学科';
  const found = ((state && state.courses_catalog) || []).find(c => c.id === cid);
  return (found && found.name) || cid;
}
function _rptFmtDuration(ms, missing) {
  if (missing) return '记录缺失';
  const n = Number(ms || 0);
  if (!n || n <= 0) return '0 分钟';
  const m = Math.round(n / 60000);
  if (m < 1) return Math.max(1, Math.round(n / 1000)) + ' 秒';
  const h = Math.floor(m / 60);
  return h > 0 ? (h + ' 小时 ' + (m % 60) + ' 分') : (m + ' 分钟');
}
function _rptFmtPct(rate, fallback = '暂无') {
  return (rate === null || rate === undefined || isNaN(Number(rate))) ? fallback : (Number(rate) * 100).toFixed(1) + '%';
}
function _rptFmtDayTime(ms) {
  const n = Number(ms || 0);
  if (!n || n <= 0) return '未测';
  const d = new Date(n), p = x => String(x).padStart(2, '0');
  return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate()) + ' ' + p(d.getHours()) + ':' + p(d.getMinutes());
}
function _rptDateOffset(days) {
  const d = new Date(); d.setDate(d.getDate() + (days || 0));
  const p = x => String(x).padStart(2, '0');
  return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate());
}
function _rptEnsureDefaultDates() {
  if (!reportState.endDay) reportState.endDay = _rptDateOffset(0);
  if (!reportState.startDay) reportState.startDay = _rptDateOffset(-6);
}
function _rptPresetForType(t) { return ({ daily: 'today', weekly: '7d', monthly: '30d', session: 'session', custom: 'custom' })[t] || '7d'; }
function _rptTypeForPreset(p) { return ({ today: 'daily', '7d': 'weekly', '30d': 'monthly', session: 'session', custom: 'custom' })[p] || 'weekly'; }
function _rptRerender() { if (currentView === 'report' && !immersiveMode && $('mainArea')) _renderReportBody($('mainArea')); }
function _rptStatusPill(s) {
  const cls = s === '已确认' ? 'rpt-pill-ok' : (s === '有失误记录' ? 'rpt-pill-err' : (s === '待复验' ? 'rpt-pill-warn' : ''));
  return '<span class="pill ' + cls + '">' + esc(s || '待测') + '</span>';
}
function _rptParseRange(txt, fb) {
  const m = String(txt || '').match(/(\d+)\s*[-–~至,，]\s*(\d+)/);
  if (!m) return fb;
  const a = Math.max(0, Math.min(100, parseInt(m[1], 10))), b = Math.max(0, Math.min(100, parseInt(m[2], 10)));
  return [Math.min(a, b), Math.max(a, b)];
}
let _rptActiveSeq = 0, _rptDrillSeq = 0;
function _rptQuerySig() {
  const rs = reportState || {};
  return [rs.tab || '', rs.courseId || '', rs.preset || '', rs.startDay || '', rs.endDay || '', rs.sessionId || '', rs.chapterId || '',
    rs.histCourseId || '', rs.histReportType || '', rs.histStartDay || '', rs.histEndDay || ''].join('|');
}
function _rptLoadSig(kind) {
  const rs = reportState || {};
  if (kind === 'history') {
    return [rs.tab || '', rs.histCourseId || '', rs.histReportType || '', rs.histStartDay || '', rs.histEndDay || ''].join('|');
  }
  if (kind === 'profile') {
    return [rs.tab || '', rs.courseId || '', rs.preset || '', rs.startDay || '', rs.endDay || '', rs.sessionId || '', rs.chapterId || ''].join('|');
  }
  return [rs.tab || '', rs.courseId || '', rs.preset || '', rs.startDay || '', rs.endDay || '', rs.sessionId || ''].join('|');
}

function _rptSyncSessions(sessions, period) {
  reportState.sessions = Array.isArray(sessions) ? sessions : [];
  if (reportState.preset !== 'session') return;
  reportState.sessionId = period?.session_id || '';
  reportState.startDay = period?.start_day || reportState.startDay;
  reportState.endDay = period?.end_day || reportState.endDay;
}
async function _rptLoadOverview() {
  _rptEnsureDefaultDates();
  const seq = _rptActiveSeq;
  const sig = _rptLoadSig('overview');
  const r = await postAction({
    type: 'report_get_overview', course_id: reportState.courseId, preset: reportState.preset,
    start_day: reportState.startDay, end_day: reportState.endDay,
    session_id: reportState.preset === 'session' ? reportState.sessionId : '',
  });
  if (seq !== _rptActiveSeq || sig !== _rptLoadSig('overview')) return;
  if (r && r.ok) {
    reportState.overviewData = r;
    _rptSyncSessions(r.sessions, r.overview?.period);
  } else reportState.error = (r && r.error) || '加载学习概况失败';
}
async function _rptLoadProfile() {
  _rptEnsureDefaultDates();
  const seq = _rptActiveSeq;
  const sig = _rptLoadSig('profile');
  const r = await postAction({
    type: 'report_get_profile', course_id: reportState.courseId, preset: reportState.preset,
    start_day: reportState.startDay, end_day: reportState.endDay,
    session_id: reportState.preset === 'session' ? reportState.sessionId : '', chapter_id: reportState.chapterId,
  });
  if (seq !== _rptActiveSeq || sig !== _rptLoadSig('profile')) return;
  if (r && r.ok) {
    reportState.profileData = r;
    _rptSyncSessions(r.sessions, r.period);
    const dims = (r.profile && r.profile.dimensions) || [];
    if (reportState.selectedDimId && !dims.some(d => d.id === reportState.selectedDimId)) reportState.selectedDimId = '';
  } else reportState.error = (r && r.error) || '加载素养画像失败';
}
async function _rptLoadHistory() {
  const seq = _rptActiveSeq;
  const sig = _rptLoadSig('history');
  const r = await postAction({
    type: 'report_list_history', course_id: reportState.histCourseId || 'all',
    report_type: reportState.histReportType || '', start_day: reportState.histStartDay || '', end_day: reportState.histEndDay || '',
  });
  if (seq !== _rptActiveSeq || sig !== _rptLoadSig('history')) return;
  if (r && r.ok) reportState.historyList = r.reports || [];
  else reportState.error = (r && r.error) || '加载历史报告失败';
}
async function _rptRefreshActiveTab() {
  const seq = ++_rptActiveSeq;
  reportState.busy = true; reportState.error = ''; _rptRerender();
  try {
    if (reportState.tab === 'overview') await _rptLoadOverview();
    else if (reportState.tab === 'profile') await _rptLoadProfile();
    else if (reportState.tab === 'commentary') await Promise.all([_rptLoadOverview(), _rptLoadHistory()]);
    else await _rptLoadHistory();
  } finally { if (seq === _rptActiveSeq) { reportState.busy = false; _rptRerender(); } }
}
async function _rptOpenDrilldown(title, questionIds, evidenceIds, day = '') {
  const seq = ++_rptDrillSeq, sig = _rptQuerySig();
  const r = await postAction({
    type: 'report_get_drilldown', course_id: reportState.courseId,
    question_ids: questionIds || [], evidence_ids: evidenceIds || [],
    preset: reportState.preset, session_id: reportState.preset === 'session' ? reportState.sessionId : '',
    start_day: day, end_day: day,
  });
  if (seq !== _rptDrillSeq || sig !== _rptQuerySig()) return;
  if (r && r.ok) reportState.drilldown = { title: title || '作答证据明细', evidence: r.evidence || [], sessions: r.sessions || {}, editingId: '' };
  else reportState.error = (r && r.error) || '读取明细失败';
  _rptRerender();
}
function renderReportView(area) {
  _rptEnsureDefaultDates();
  const hasAny = (reportState.tab === 'overview' && reportState.overviewData) || (reportState.tab === 'profile' && reportState.profileData) ||
    (reportState.tab === 'commentary' && reportState.overviewData) || (reportState.tab === 'history' && reportState.historyList.length);
  _renderReportBody(area);
  if (!hasAny && !reportState.busy) _rptRefreshActiveTab();
}

function _rptBuildFilterBarHtml() {
  const cat = (state && state.courses_catalog) || [];
  const sessions = reportState.sessions || [];
  const subjectOpts = '<option value="all"' + (reportState.courseId === 'all' ? ' selected' : '') + '>全部学科</option>' +
    cat.map(c => '<option value="' + esc(c.id) + '"' + (reportState.courseId === c.id ? ' selected' : '') + '>' + esc(c.name || c.id) + '</option>').join('');
  const presetBtns = _RPT_PRESETS.map(([k, lbl]) =>
    '<button type="button" class="tab' + (reportState.preset === k ? ' active' : '') + '" data-rpt-preset="' + k + '" style="padding:0.28rem 0.68rem;font-size:12px">' + lbl + '</button>').join('');
  const sessionPicker = reportState.preset === 'session'
    ? '<select class="select" id="rptSessionSelect" style="max-width:260px">' +
      (sessions.length ? sessions.map(s => '<option value="' + esc(s.id) + '"' + (reportState.sessionId === s.id ? ' selected' : '') + '>' +
        esc(_rptCourseName(s.course_id) + ' · ' + (_RPT_MODE_LABELS[s.mode] || s.mode) + ' · ' + _rptFmtDayTime(s.started_at)) + '</option>').join('')
        : '<option value="">暂无训练场次</option>') + '</select>' : '';
  const customDates = reportState.preset === 'custom'
    ? '<div class="gk-ctrl-group"><input class="input" type="date" id="rptStartDay" value="' + esc(reportState.startDay) + '" />' +
      '<span class="dim">至</span><input class="input" type="date" id="rptEndDay" value="' + esc(reportState.endDay) + '" />' +
      '<button class="btn btn-sm" type="button" id="btnRptApplyDates">应用</button></div>' : '';
  const tabsHtml = _RPT_TABS.map(([k, lbl]) => '<button type="button" class="tab' + (reportState.tab === k ? ' active' : '') + '" data-rpt-tab="' + k + '">' + lbl + '</button>').join('');
  return '<div class="rpt-topbar">' +
    '<div class="row" style="justify-content:space-between;gap:10px">' +
      '<div class="tabs rpt-tabs" style="margin-top:0">' + tabsHtml + '</div>' +
      '<button class="btn btn-sm btn-ghost" type="button" id="btnRptRefresh"' + (reportState.busy ? ' disabled' : '') + '>刷新</button>' +
    '</div>' +
    '<div class="gk-ctrl-bar">' +
      '<div class="gk-ctrl-group"><select class="select" id="rptCourseSelect" aria-label="选择学科" style="min-width:130px">' + subjectOpts + '</select>' +
      '<div class="tabs" style="padding:2px">' + presetBtns + '</div></div>' +
      (sessionPicker || customDates ? '<div class="gk-ctrl-group">' + sessionPicker + customDates + '</div>' : '') +
    '</div></div>';
}

function _rptBuildOverviewHtml() {
  const data = reportState.overviewData;
  if (!data || !data.overview) return '<div class="card"><div class="dim">' + (reportState.busy ? '正在统计…' : '暂无统计数据') + '</div></div>';
  const ov = data.overview, cmp = ov.comparison || {};
  const ppFmt = v => (v === null || v === undefined ? '—' : ((v > 0 ? '+' : '') + Number(v).toFixed(1) + ' pp'));
  const topCards = '<div class="rpt-metric-grid">' +
    '<div class="card rpt-metric-card"><div class="rpt-metric-label">有效训练时长</div><div class="rpt-metric-val' + (ov.duration_missing ? ' is-warn' : '') + '">' + esc(_rptFmtDuration(ov.active_duration_ms, ov.duration_missing)) + '</div>' +
      '<div class="rpt-metric-sub">' + esc(cmp.active_duration_delta_ms && !ov.duration_missing ? ('较上期 ' + (cmp.active_duration_delta_ms > 0 ? '+' : '') + Math.round(cmp.active_duration_delta_ms / 60000) + ' 分钟') : (ov.period ? (ov.period.start_day + ' 至 ' + ov.period.end_day) : '')) + '</div></div>' +
    '<div class="card rpt-metric-card"><div class="rpt-metric-label">完成题数</div><div class="rpt-metric-val">' + esc(ov.completed_questions || 0) + '</div>' +
      '<div class="rpt-metric-sub">较上期 ' + esc((cmp.completed_questions_delta > 0 ? '+' : '') + (cmp.completed_questions_delta || 0)) + ' 题</div></div>' +
    '<div class="card rpt-metric-card"><div class="rpt-metric-label">独立分项通过率</div><div class="rpt-metric-val' + (ov.independent_part_rate === null ? ' is-dim' : '') + '">' + esc(ov.independent_part_rate_display || '暂无独立检验') + '</div>' +
      '<div class="rpt-metric-sub">' + esc(ov.independent_part_total > 0 ? (ov.independent_part_passed + '/' + ov.independent_part_total + ' 项 · ' + ppFmt(cmp.independent_part_rate_pp)) : '本期无独立检验') + '</div></div>' +
    '<div class="card rpt-metric-card"><div class="rpt-metric-label">提示使用率</div><div class="rpt-metric-val">' + esc(_rptFmtPct(ov.hint_usage_rate, '0.0%')) + '</div>' +
      '<div class="rpt-metric-sub">' + esc((ov.hint_used_questions || 0) + ' 题使用提示 · ' + ppFmt(cmp.hint_usage_rate_pp)) + '</div></div></div>';
  const secondaryLine = '<div class="card rpt-secondary-bar">' +
    '<span>延迟复验通过率：<strong>' + esc(ov.review_part_rate_display || '暂无延迟复验') + '</strong>' + (ov.review_part_total > 0 ? ('（' + ov.review_part_passed + '/' + ov.review_part_total + ' 项）') : '') + '</span>' +
    '<span>独立完成：<strong>' + esc(ov.independent_questions || 0) + '</strong> 题</span>' +
    '<span>辅助练习：<strong>' + esc(ov.assisted_questions || 0) + '</strong> 题</span>' +
    (cmp.composition_shifted ? '<span class="pill rpt-pill-warn">' + esc(cmp.neutral_notice || '两期题量构成差异较大，仅展示原始数据') + '</span>' : '') + '</div>';
  const subjRows = Object.entries(ov.by_subject_duration || {}).sort((a, b) => b[1] - a[1]);
  const maxDur = subjRows.length ? Math.max(...subjRows.map(x => x[1]), 1) : 1;
  const subjHtml = subjRows.length ? subjRows.map(([cid, ms]) =>
    '<button type="button" class="rpt-bar-row" data-rpt-jump-subj="' + esc(cid) + '"><span class="rpt-bar-name">' + esc(_rptCourseName(cid)) + '</span>' +
    '<span class="rpt-bar-track"><span class="rpt-bar-fill" style="width:' + Math.max(4, Math.round(ms / maxDur * 100)) + '%"></span></span>' +
    '<span class="rpt-bar-val">' + esc(_rptFmtDuration(ms, false)) + '</span></button>').join('') : '<div class="dim">暂无时长记录</div>';
  const daily = ov.daily_volume || [], maxDayCnt = daily.length ? Math.max(...daily.map(d => d.count), 1) : 1;
  const dailyHtml = daily.length ? '<div class="rpt-daily-chart">' + daily.map(d =>
    '<button type="button" class="rpt-daily-col" data-rpt-drill-day="' + esc(d.day) + '" data-rpt-drill-title="' + esc(d.day + ' 完成题目') + '" data-rpt-drill-q="' + esc(JSON.stringify(d.question_ids || [])) + '">' +
    '<span class="rpt-daily-num">' + esc(d.count) + '</span><span class="rpt-daily-bar-wrap"><span class="rpt-daily-bar" style="height:' + Math.max(8, Math.round(d.count / maxDayCnt * 100)) + '%"></span></span>' +
    '<span class="rpt-daily-day">' + esc(String(d.day || '').slice(5)) + '</span></button>').join('') + '</div>' : '<div class="dim">暂无作答记录</div>';
  const renderBuckets = (list, prefix) => {
    if (!list || !list.length) return '<div class="dim">暂无数据</div>';
    const mx = Math.max(...list.map(b => b.count), 1);
    return list.map(b => '<button type="button" class="rpt-bar-row" data-rpt-drill-title="' + esc(prefix + ' ' + b.bucket) + '" data-rpt-drill-q="' + esc(JSON.stringify(b.question_ids || [])) + '" data-rpt-drill-e="' + esc(JSON.stringify(b.evidence_ids || [])) + '">' +
      '<span class="rpt-bar-name">' + esc(b.bucket) + '</span><span class="rpt-bar-track"><span class="rpt-bar-fill is-accent" style="width:' + Math.max(6, Math.round(b.count / mx * 100)) + '%"></span></span>' +
      '<span class="rpt-bar-val">' + esc(b.count) + ' 题</span></button>').join('');
  };
  const causes = ov.common_causes || [];
  const causesHtml = causes.length ? causes.slice(0, 10).map(c =>
    '<button type="button" class="rpt-cause-item" data-rpt-drill-title="' + esc('错因：' + c.cause) + '" data-rpt-drill-q="' + esc(JSON.stringify(c.question_ids || [])) + '" data-rpt-drill-e="' + esc(JSON.stringify(c.evidence_ids || [])) + '">' +
    '<span>' + esc(c.cause) + '</span><span class="pill rpt-pill-err">' + esc(c.count) + ' 项</span></button>').join('') : '<div class="dim">本期无失误记录</div>';
  const te = (ov.analytics && ov.analytics.teaching_effect) || null;
  let teHtml = '';
  if (te) {
    const teRows = Array.isArray(te.rows) ? te.rows : [];
    const teTable = teRows.length
      ? '<table class="table" style="width:100%;margin-top:8px;font-size:12.5px"><thead><tr><th>教学策略</th><th>有效题目</th><th>独立通过率</th><th>综合得分</th></tr></thead><tbody>' +
        teRows.map(r => '<tr><td>' + esc(r.label || r.strategy_id) + '</td><td>' + esc(r.samples || 0) + '</td><td>' +
          esc(_rptFmtPct(r.independent_pass_rate, '—')) + '</td><td>' + esc(r.score_display || '样本不足') + '</td></tr>').join('') +
        '</tbody></table>'
      : '<div class="dim" style="margin-top:6px">暂未积累足够的可归因教学记录。</div>';
    const adj = te.last_adjustment;
    const adjLine = adj ? ('<div class="dim" style="margin-top:6px">最近调整：' + esc(adj.reason || '') + '</div>') : '';
    const unv = Array.isArray(te.unverified_candidates) && te.unverified_candidates.length
      ? ('<div class="dim" style="margin-top:6px">待验证候选：' + esc(te.unverified_candidates.map(x => x.label).join('、')) + '</div>')
      : '';
    const ktList = Array.isArray(te.by_knowledge_type) && te.by_knowledge_type.length
      ? ('<div class="dim" style="margin-top:6px">分类型偏好：' + esc(te.by_knowledge_type.map(x => x.knowledge_type + ' → ' + x.preferred_label).join('；')) + '</div>')
      : '';
    const devDiag = (state && state.dev_mode && te.diagnostics)
      ? ('<details class="lit-details" style="margin-top:10px"><summary>开发者诊断</summary><pre class="report-pre" style="margin-top:6px">' +
        esc(JSON.stringify({ adaptive_enabled: te.adaptive_enabled, level: te.level, actionable: te.actionable, ...te.diagnostics }, null, 2)) +
        '</pre></details>')
      : '';
    const summaryText = te.headline ? ('教学效果 · ' + te.headline) : '教学效果';
    teHtml = '<section class="card"><details class="lit-details"><summary>' + esc(summaryText) + '</summary>' +
      '<div class="dim" style="margin-top:8px">当前采用：' + esc(te.current_label || '默认策略') + '</div>' +
      teTable + adjLine + ktList + unv + devDiag + '</details></section>';
  }
  return topCards + secondaryLine +
    '<div class="grid-2"><section class="card"><div class="card-title">每日题量</div>' + dailyHtml + '</section><section class="card"><div class="card-title">各学科有效时长</div><div class="rpt-bar-list">' + subjHtml + '</div></section></div>' +
    '<div class="grid-2"><section class="card"><div class="card-title">难度分布</div><div class="rpt-bar-list">' + renderBuckets(ov.difficulty_distribution, '难度') + '</div></section><section class="card"><div class="card-title">创新度分布</div><div class="rpt-bar-list">' + renderBuckets(ov.novelty_distribution, '创新度') + '</div></section></div>' +
    '<section class="card"><div class="card-title">常见错因</div><div class="rpt-cause-list">' + causesHtml + '</div></section>' +
    teHtml;
}

function _rptBuildRadarSvg(dims, startDims, targetRank) {
  const n = dims.length, size = 384, cx = 192, cy = 192, rMax = 120;
  const pt = (i, val, limit = 5) => { const a = (-Math.PI / 2) + (2 * Math.PI * i / n), rr = (Math.max(0, Math.min(limit, val)) / 5) * rMax; return [cx + Math.cos(a) * rr, cy + Math.sin(a) * rr]; };
  let grid = '';
  for (let lv = 1; lv <= 5; lv++) grid += '<polygon points="' + dims.map((_, i) => pt(i, lv).map(v => v.toFixed(1)).join(',')).join(' ') + '" fill="none" stroke="var(--border)" stroke-width="1" />';
  const axes = dims.map((d, i) => {
    const [ex, ey] = pt(i, 5), [lx, ly] = pt(i, 5.96, 6), has = d.score !== null && d.score !== undefined;
    const title = (d.name || d.id || '') + (has ? '' : ' (缺测)');
    const lines = title.match(/.{1,7}/gu) || [''];
    const text = lines.map((line, j) => '<tspan x="' + lx.toFixed(1) + '" dy="' +
      (j ? 14 : -7 * (lines.length - 1)) + '">' + esc(line) + '</tspan>').join('');
    return '<line x1="' + cx + '" y1="' + cy + '" x2="' + ex.toFixed(1) + '" y2="' + ey.toFixed(1) + '" stroke="var(--border)" stroke-width="1" />' +
      '<text x="' + lx.toFixed(1) + '" y="' + ly.toFixed(1) + '" text-anchor="middle" dominant-baseline="middle" fill="' + (has ? 'var(--text)' : 'var(--text-dim)') + '" font-size="11.5" font-weight="' + (has ? '600' : '400') + '">' + text + '</text>';
  }).join('');
  // 按连续非空顶点分段绘制折线，绝不将待测(null)连接至原点 0
  const buildSegs = vals => {
    const segs = []; let cur = [];
    for (let i = 0; i < n; i++) {
      if (vals[i] !== null && vals[i] !== undefined) cur.push(pt(i, vals[i]));
      else if (cur.length) { segs.push(cur); cur = []; }
    }
    if (cur.length) segs.push(cur);
    // 首尾也是相邻轴，缺测时仅合并连续的两端。
    if (segs.length > 1 && vals[0] != null && vals[n - 1] != null) {
      segs[0] = segs.pop().concat(segs[0]);
    }
    if (vals.every(v => v !== null && v !== undefined) && segs.length === 1 && n >= 3) {
      return { d: 'M ' + segs[0].map(p => p[0].toFixed(1) + ' ' + p[1].toFixed(1)).join(' L ') + ' Z', closed: true };
    }
    return { d: segs.filter(s => s.length >= 2).map(s => 'M ' + s.map(p => p[0].toFixed(1) + ' ' + p[1].toFixed(1)).join(' L ')).join(' '), closed: false };
  };
  let targetLayer = '';
  if (reportState.showTarget && targetRank > 0) {
    targetLayer = '<polygon points="' + dims.map((_, i) => pt(i, targetRank).map(v => v.toFixed(1)).join(',')).join(' ') + '" fill="none" stroke="#b8891f" stroke-width="2" stroke-dasharray="6 4" />';
  }
  let baseLayer = '';
  if (reportState.showBaseline && Array.isArray(startDims)) {
    const sMap = new Map(startDims.map(d => [d.id, d.score])), sVals = dims.map(d => (sMap.has(d.id) ? sMap.get(d.id) : null)), sp = buildSegs(sVals);
    if (sp.d) baseLayer = '<path d="' + sp.d + '" fill="none" stroke="#829384" stroke-width="2" stroke-dasharray="5 4" />';
    sVals.forEach((v, i) => { if (v !== null && v !== undefined) { const [x, y] = pt(i, v); baseLayer += '<circle cx="' + x.toFixed(1) + '" cy="' + y.toFixed(1) + '" r="3" fill="#829384" />'; } });
  }
  const endVals = dims.map(d => (d.score === undefined ? null : d.score)), ep = buildSegs(endVals);
  let endLayer = ep.d ? '<path d="' + ep.d + '" fill="' + (ep.closed ? 'color-mix(in srgb,var(--subject,var(--accent)) 16%,transparent)' : 'none') + '" stroke="var(--subject,var(--accent))" stroke-width="2.4" stroke-linejoin="round" />' : '';
  endVals.forEach((v, i) => { if (v !== null && v !== undefined) { const [x, y] = pt(i, v); endLayer += '<circle cx="' + x.toFixed(1) + '" cy="' + y.toFixed(1) + '" r="4.2" fill="var(--subject,var(--accent))" stroke="var(--bg-card)" stroke-width="1.5" />'; } });
  return '<svg class="rpt-radar-svg" viewBox="0 0 ' + size + ' ' + size + '" width="100%" style="max-width:420px">' + grid + axes + targetLayer + baseLayer + endLayer + '</svg>';
}

function _rptBuildProfileHtml() {
  const data = reportState.profileData;
  if (!data || !data.profile) return '<div class="card"><div class="dim">' + (reportState.busy ? '正在生成画像…' : '暂无素养画像数据') + '</div></div>';
  const prof = data.profile;
  if (reportState.courseId === 'all') {
    const subjects = prof.subjects || [];
    if (!subjects.length) return '<div class="card"><div class="dim">暂无已建档学科，请切换至具体学科生成素养体系。</div></div>';
    return '<div class="overview-grid">' + subjects.map(s => {
      const pending = Math.max(0, (s.total_abilities || 0) - (s.measured_abilities || 0));
      const focus = (s.dimensions || []).filter(d => d.status === '有失误记录' || d.status === '待复验').map(d => d.name).slice(0, 3);
      return '<button type="button" class="card rpt-subject-card" data-rpt-jump-subj="' + esc(s.course_id) + '">' +
        '<div class="card-hdr"><strong class="card-title">' + esc(_rptCourseName(s.course_id)) + '</strong>' +
        (s.framework_status === 'pending' ? '<span class="pill rpt-pill-warn">待生成</span>' : '<span class="pill">框架 v' + esc(s.framework_version || 1) + '</span>') + '</div>' +
        '<div class="rpt-kv-row"><span>已测子能力：<strong>' + esc(s.measured_abilities || 0) + '/' + esc(s.total_abilities || 0) + '</strong></span><span>待测：<strong>' + esc(pending) + '</strong></span></div>' +
        '<div class="rpt-kv-row"><span>有效维度：' + esc(s.valid_axes_count || 0) + '</span><span>覆盖率：' + esc(Math.round((s.coverage_ratio || 0) * 100)) + '%</span></div>' +
        (focus.length ? '<div class="row" style="flex-wrap:wrap">' + focus.map(n => '<span class="pill rpt-pill-warn">' + esc(n) + '</span>').join('') + '</div>' : '') + '</button>';
    }).join('') + '</div>';
  }
  const fw = data.framework || null, fwDims = (fw && Array.isArray(fw.dimensions)) ? fw.dimensions : [];
  const isPending = data.framework_status === 'pending' || prof.framework_status === 'pending' || !fw || !fwDims.length;
  if (isPending) {
    return '<section class="card" style="display:flex;flex-direction:column;gap:10px;align-items:flex-start">' +
      '<div class="card-title">素养体系待生成</div>' +
      '<div class="dim">当前学科尚未生成素养体系框架，暂不展示能力维度与雷达图。</div>' +
      '<div class="row" style="flex-wrap:wrap;gap:8px">' +
        '<button class="btn btn-primary" type="button" id="btnRptFwAi"' + (reportState.busy ? ' disabled' : '') + '>' + (reportState.busy ? '生成中…' : '生成素养体系') + '</button>' +
        '<button class="btn" type="button" id="btnRptMigrateLegacy"' + (reportState.busy ? ' disabled' : '') + '>' + (data.has_legacy_archive ? '更新旧记录归档' : '归档旧记录') + '</button>' +
      '</div></section>';
  }
  const dims = prof.dimensions || [];
  const startDims = (prof.start_snapshot && prof.start_snapshot.dimensions) || [], chapters = data.chapters || [];
  const chTarget = data.chapter_target || null, targetRank = chTarget ? (_RPT_LEVEL_RANK[String(chTarget.target_level || '').toUpperCase()] || 3) : 3;
  const chSelect = '<select class="select" id="rptChapterSelect" style="min-width:150px"><option value=""' + (!reportState.chapterId ? ' selected' : '') + '>全部章节</option>' +
    chapters.map(c => '<option value="' + esc(c.id) + '"' + (reportState.chapterId === c.id ? ' selected' : '') + '>' + esc(c.id + ' ' + c.name) + '</option>').join('') + '</select>';
  const controls = '<div class="gk-ctrl-bar" style="margin-bottom:10px">' +
    '<div class="gk-ctrl-group">' + chSelect +
      '<label class="rpt-chk"><input type="checkbox" id="rptToggleBase"' + (reportState.showBaseline ? ' checked' : '') + ' />灰色虚线（期初）</label>' +
      '<label class="rpt-chk"><input type="checkbox" id="rptToggleTarget"' + (reportState.showTarget ? ' checked' : '') + ' />金色虚线（目标）</label>' +
      '<span class="pill">框架 v' + esc(fw.version || 1) + '</span></div>' +
    '<div class="gk-ctrl-group">' +
      '<button class="btn btn-sm" type="button" id="btnRptDiagModal">全面诊断</button>' +
      '<button class="btn btn-sm btn-primary" type="button" id="btnRptFwAi">更新素养体系</button>' +
      '<button class="btn btn-sm btn-ghost" type="button" id="btnRptMigrateLegacy">' + (data.has_legacy_archive ? '更新旧记录归档' : '归档旧记录') + '</button></div></div>';
  const chartPanel = prof.use_list_fallback
    ? '<section class="card"><div class="card-title">能力维度（有效轴不足 3 项，列表展示）</div><div class="rpt-dim-list">' + dims.map(d =>
        '<button type="button" class="rpt-dim-row' + (reportState.selectedDimId === d.id ? ' is-selected' : '') + '" data-rpt-dim="' + esc(d.id) + '">' +
        '<strong>' + esc(d.name) + '</strong><span>' + esc(d.display_level || '待测') + '</span>' + _rptStatusPill(d.status) + '<span>覆盖 ' + esc(d.measured_count + '/' + d.total_count) + '</span></button>').join('') + '</div></section>'
    : '<section class="card rpt-radar-card"><div class="card-title">素养维度雷达</div>' + _rptBuildRadarSvg(dims, startDims, targetRank) +
      '<div class="rpt-legend"><span><i class="rpt-leg-solid"></i>期末估计</span><span><i class="rpt-leg-dash-grey"></i>灰色虚线（期初）</span><span><i class="rpt-leg-dash-gold"></i>金色虚线（目标 ' + esc(chTarget ? chTarget.target_level : 'III') + '）</span></div></section>';
  const dimCards = '<section class="card"><div class="card-title">维度明细</div><div class="rpt-dim-grid">' + dims.map(d =>
    '<button type="button" class="rpt-dim-card' + (reportState.selectedDimId === d.id ? ' is-selected' : '') + '" data-rpt-dim="' + esc(d.id) + '">' +
    '<div class="card-hdr"><strong>' + esc(d.name) + '</strong>' + _rptStatusPill(d.status) + '</div><div class="rpt-dim-level">' + esc(d.display_level || '待测') + '</div>' +
    '<div class="rpt-kv-row"><span>覆盖 ' + esc(d.measured_count + '/' + d.total_count) + '</span><span>占比 ' + esc(Math.round((d.coverage_ratio || 0) * 100)) + '%</span></div></button>').join('') + '</div></section>';
  let dimDetail = '';
  const selDim = dims.find(d => d.id === reportState.selectedDimId);
  if (selDim) {
    const fwDim = fwDims.find(d => d.id === selDim.id) || {}, abMap = prof.abilities || {};
    const _fmtRichField = (label, val) => {
      const items = Array.isArray(val) ? val.filter(x => x && String(x).trim()) : (val && String(val).trim() ? [String(val).trim()] : []);
      return items.length ? '<div class="rpt-crit-line"><strong>' + esc(label) + '：</strong>' + esc(items.join('；')) + '</div>' : '';
    };
    const subs = (fwDim.sub_abilities || []).map(ab => {
      const st = abMap[ab.id] || {}, crit = ab.criteria || {};
      const richHtml = _fmtRichField('可观测行为', ab.observable_behaviors) +
        _fmtRichField('评估方式', ab.assessment_methods) +
        _fmtRichField('典型误区', ab.typical_mistakes);
      return '<div class="rpt-sub-ab"><div class="card-hdr"><strong>' + esc(ab.name) + '</strong><div class="row" style="gap:6px"><span>' + esc(st.display_level || '待测') + '</span>' + _rptStatusPill(st.status || '待测') + '</div></div>' +
        '<div class="rpt-kv-row"><span>样本 ' + esc(st.sample_size || 0) + ' 题</span><span>最近 ' + esc(_rptFmtDayTime(st.last_tested_at)) + '</span>' + (st.recent_cause ? ('<span class="rpt-text-err">近因：' + esc(st.recent_cause) + '</span>') : '') + '</div>' +
        '<details class="lit-details" style="margin:4px 0"><summary>等级标准（Ⅰ–Ⅴ）</summary>' + ['I', 'II', 'III', 'IV', 'V'].map(k => '<div class="rpt-crit-line"><strong>' + k + '</strong> ' + esc(crit[k] || '') + '</div>').join('') + richHtml + '</details>' +
        '<div class="row" style="flex-wrap:wrap;gap:6px"><button class="btn" type="button" data-rpt-train-ab="' + esc(ab.id) + '" data-rpt-train-mode="practice">针对性训练</button>' +
        '<button class="btn btn-primary" type="button" data-rpt-train-ab="' + esc(ab.id) + '" data-rpt-train-mode="independent">独立检验</button>' +
        ((st.representative_evidence_ids || []).length ? '<button class="btn" type="button" data-rpt-drill-title="' + esc(ab.name + ' 证据') + '" data-rpt-drill-e="' + esc(JSON.stringify(st.representative_evidence_ids)) + '">查看证据 (' + st.representative_evidence_ids.length + ')</button>' : '') + '</div></div>';
    }).join('');
    dimDetail = '<section class="card"><div class="card-hdr"><div class="card-title">' + esc(selDim.name) + ' · 子能力下钻</div><button class="btn" type="button" id="btnRptCloseDim">收起</button></div>' + subs + '</section>';
  }
  return controls + '<div class="grid-2">' + chartPanel + dimCards + '</div>' + dimDetail;
}

function _rptBuildCommentaryHtml() {
  const ov = (reportState.overviewData && reportState.overviewData.overview) || {}, validCnt = Number(ov.completed_questions || 0);
  const startDay = (ov.period && ov.period.start_day) || reportState.startDay, endDay = (ov.period && ov.period.end_day) || reportState.endDay;
  const sesId = reportState.commentaryType === 'session' ? reportState.sessionId : '';
  const match = (reportState.historyList || []).find(r => r.course_id === reportState.courseId && r.report_type === reportState.commentaryType && r.start_day === startDay && r.end_day === endDay && String(r.session_id || '') === String(sesId || ''));
  const rep = reportState.activeReport || match || null, tc = (rep && rep.teacher_commentary) || {}, rec = (rep && rep.recommended_training) || null;
  const cfgCard = '<section class="card"><div class="card-hdr"><div class="card-title">生成教师评语</div>' + (match ? '<span class="pill rpt-pill-ok">已有存档报告</span>' : '<span class="pill">尚未生成</span>') + '</div>' +
    '<div class="row" style="flex-wrap:wrap;gap:10px"><select class="select" id="rptCommentaryType">' + Object.entries(_RPT_TYPE_LABELS).map(([k, l]) => '<option value="' + k + '"' + (reportState.commentaryType === k ? ' selected' : '') + '>' + l + '</option>').join('') + '</select>' +
    '<input class="input" id="rptFocusInput" style="flex:1;min-width:200px" placeholder="关注问题（选填）" value="' + esc(reportState.focusQuestion || '') + '" /></div>' +
    '<div class="rpt-preview-box"><span>学科：<strong>' + esc(_rptCourseName(reportState.courseId)) + '</strong></span><span>区间：<strong>' + esc(startDay + ' 至 ' + endDay) + '</strong></span><span>有效题数：<strong>' + esc(validCnt) + ' 题</strong></span><span>已有报告：<strong>' + (match ? '是' : '否') + '</strong></span></div>' +
    '<div class="row"><div class="spacer"></div><button class="btn btn-primary" type="button" id="btnRptGenCommentary"' + (reportState.busy || validCnt <= 0 ? ' disabled' : '') + '>' + (reportState.busy ? '生成中…' : (match ? '重新生成' : '生成评语')) + '</button></div></section>';
  if (!rep) return cfgCard + '<section class="card"><div class="dim">暂无评语，点击上方按钮按需生成。</div></section>';
  const cited = rep.cited_evidence_ids || [];
  return cfgCard + '<section class="card"><div class="card-hdr"><div class="card-title">' + esc(_rptCourseName(rep.course_id) + ' · ' + (_RPT_TYPE_LABELS[rep.report_type] || rep.report_type)) + '</div>' +
    '<div class="row" style="gap:6px">' + (rep.stale_by_regrade ? '<span class="pill rpt-pill-warn">相关作答已更正</span>' : '') + '<span class="pill">' + esc(_rptFmtDayTime(rep.created_at)) + '</span></div></div>' +
    '<div class="rpt-commentary-grid"><div class="rpt-c-block"><h4>可核对的进步</h4><div>' + renderSimpleMd(tc.progress || '暂无记录') + '</div></div>' +
    '<div class="rpt-c-block"><h4>仍存在的问题</h4><div>' + renderSimpleMd(tc.issues || '暂无记录') + '</div></div>' +
    '<div class="rpt-c-block"><h4>训练建议</h4><div>' + renderSimpleMd(tc.suggestion || '暂无记录') + '</div></div></div>' +
    (cited.length ? '<div class="row" style="flex-wrap:wrap;gap:6px"><span class="dim">引用证据：</span>' + cited.map((eid, i) => '<button type="button" class="btn rpt-cite-btn" data-rpt-drill-title="' + esc('引用证据 #' + (i + 1)) + '" data-rpt-drill-e="' + esc(JSON.stringify([eid])) + '">#' + (i + 1) + '</button>').join('') + '</div>' : '') +
    (rec ? '<div class="row" style="margin-top:8px"><div class="spacer"></div><button class="btn btn-primary" type="button" id="btnRptApplyRec">按建议训练</button></div>' : '') + '</section>';
}

function _rptBuildHistoryHtml() {
  const cat = (state && state.courses_catalog) || [];
  const filterBar = '<div class="gk-ctrl-bar" style="margin-bottom:10px">' +
    '<div class="gk-ctrl-group">' +
      '<select class="select" id="rptHistCourse"><option value="all"' + (reportState.histCourseId === 'all' ? ' selected' : '') + '>全部学科</option>' +
      cat.map(c => '<option value="' + esc(c.id) + '"' + (reportState.histCourseId === c.id ? ' selected' : '') + '>' + esc(c.name || c.id) + '</option>').join('') + '</select>' +
      '<select class="select" id="rptHistType"><option value=""' + (!reportState.histReportType ? ' selected' : '') + '>全部类型</option>' +
      Object.entries(_RPT_TYPE_LABELS).map(([k, l]) => '<option value="' + k + '"' + (reportState.histReportType === k ? ' selected' : '') + '>' + l + '</option>').join('') + '</select>' +
      '<input class="input" type="date" id="rptHistStart" value="' + esc(reportState.histStartDay || '') + '" /><span class="dim">至</span><input class="input" type="date" id="rptHistEnd" value="' + esc(reportState.histEndDay || '') + '" />' +
      '<button class="btn btn-sm" type="button" id="btnRptHistFilter">筛选</button></div>' +
    '<div class="gk-ctrl-group">' +
      '<button class="btn btn-sm btn-primary" type="button" id="btnRptCompare"' + (reportState.compareIds.length !== 2 ? ' disabled' : '') + '>对比已选 (' + reportState.compareIds.length + '/2)</button></div></div>';
  let cmpHtml = '';
  if (reportState.compareResult && reportState.compareResult.comparison) {
    const c = reportState.compareResult.comparison, fd = (v, u) => (v === null || v === undefined ? '—' : ((v > 0 ? '+' : '') + v + u));
    cmpHtml = '<section class="card rpt-compare-panel"><div class="card-hdr"><div class="card-title">本地报告对比</div><button class="btn" type="button" id="btnRptCloseCompare">关闭对比</button></div>' +
      '<div class="rpt-metric-grid"><div class="rpt-mini-stat"><span>题量差值</span><strong>' + esc(fd(c.completed_questions_delta, ' 题')) + '</strong></div>' +
      '<div class="rpt-mini-stat"><span>独立通过率</span><strong>' + esc(fd(c.independent_part_rate_pp, ' pp')) + '</strong></div>' +
      '<div class="rpt-mini-stat"><span>提示使用率</span><strong>' + esc(fd(c.hint_usage_rate_pp, ' pp')) + '</strong></div>' +
      '<div class="rpt-mini-stat"><span>时长差值</span><strong>' + esc(fd(Math.round((c.active_duration_delta_ms || 0) / 60000), ' 分')) + '</strong></div></div>' +
      '<div class="grid-2"><div class="rpt-c-block"><h4>报告 A ' + (c.stale_a ? '<span class="pill rpt-pill-warn">相关作答已更正</span>' : '') + '</h4><div>' + esc(c.commentary_a || '无评语') + '</div></div>' +
      '<div class="rpt-c-block"><h4>报告 B ' + (c.stale_b ? '<span class="pill rpt-pill-warn">相关作答已更正</span>' : '') + '</h4><div>' + esc(c.commentary_b || '无评语') + '</div></div></div></section>';
  }
  const list = reportState.historyList || [];
  const cards = list.length ? list.map(rep => {
    const snap = rep.stats_snapshot || {}, tc = rep.teacher_commentary || {}, checked = reportState.compareIds.includes(rep.id);
    const fwVer = rep.framework_version && typeof rep.framework_version === 'object' ? Object.entries(rep.framework_version).map(([k, v]) => k + ':v' + v).join(' ') : '';
    return '<section class="card rpt-history-card' + (checked ? ' is-selected' : '') + '"><div class="card-hdr">' +
      '<label class="rpt-chk"><input type="checkbox" data-rpt-cmp-id="' + esc(rep.id) + '"' + (checked ? ' checked' : '') + ' /><strong>' + esc(_rptCourseName(rep.course_id) + ' · ' + (_RPT_TYPE_LABELS[rep.report_type] || rep.report_type)) + '</strong></label>' +
      '<div class="row" style="gap:6px">' + (rep.stale_by_regrade ? '<span class="pill rpt-pill-warn">相关作答已更正</span>' : '') + (fwVer ? '<span class="pill">' + esc(fwVer) + '</span>' : '') + '<span class="pill">' + esc(_rptFmtDayTime(rep.created_at)) + '</span></div></div>' +
      '<div class="rpt-kv-row"><span>区间：' + esc((rep.start_day || '') + ' 至 ' + (rep.end_day || '')) + '</span><span>完成：' + esc(snap.completed_questions || 0) + ' 题</span><span>独立通过率：' + esc(snap.independent_part_rate_display || '暂无独立检验') + '</span><span>时长：' + esc(_rptFmtDuration(snap.active_duration_ms, snap.duration_missing)) + '</span></div>' +
      '<div class="rpt-history-preview">' + esc(String(tc.issues || tc.progress || tc.full_text || '暂无评语').slice(0, 180)) + '</div>' +
      '<div class="row"><div class="spacer"></div><button class="btn" type="button" data-rpt-open-rep="' + esc(rep.id) + '">查看完整评语</button></div></section>';
  }).join('') : '<section class="card"><div class="dim">暂无历史报告</div></section>';
  return filterBar + cmpHtml + cards;
}

function _rptBuildOverlaysHtml() {
  let out = '';
  const dd = reportState.drilldown;
  if (dd) {
    const rows = (dd.evidence || []).map(ev => {
      const ed = dd.editingId === ev.id;
      return '<div class="rpt-ev-row' + (ev.voided ? ' is-voided' : '') + '"><div class="card-hdr"><strong>' + esc(_rptCourseName(ev.course_id) + ' · ' + (ev.chapter_id || '') + ' · ' + (ev.ability_id || '')) + '</strong>' +
        '<div class="row" style="gap:6px"><span class="pill">' + esc(_RPT_MODE_LABELS[ev.effective_mode] || ev.effective_mode || 'test') + '</span>' +
        '<span class="pill ' + (ev.voided ? '' : (ev.passed ? 'rpt-pill-ok' : 'rpt-pill-err')) + '">' + (ev.voided ? '已作废' : (ev.passed ? '通过' : '未通过')) + '</span><span class="pill">rev ' + esc(ev.rev || 1) + '</span>' +
        '<button class="btn" type="button" data-rpt-edit-ev="' + esc(ev.id) + '">' + (ed ? '取消' : '重判') + '</button></div></div>' +
        '<div class="rpt-kv-row"><span>日期：' + esc(ev.submitted_day || '') + '</span><span>难度 ' + esc(ev.difficulty ?? 50) + ' / 创新 ' + esc(ev.novelty ?? 40) + '</span>' + (ev.cause ? '<span>错因：' + esc(ev.cause) + '</span>' : '') + '</div>' +
        (ev.evidence_text ? '<div class="rpt-ev-text">' + esc(ev.evidence_text) + '</div>' : '') +
        (ed ? '<div class="rpt-regrade-form"><div class="row" style="flex-wrap:wrap;gap:8px"><label class="rpt-chk"><input type="checkbox" id="rgPassed"' + (ev.passed ? ' checked' : '') + ' />通过</label>' +
          '<label class="rpt-chk"><input type="checkbox" id="rgVoided"' + (ev.voided ? ' checked' : '') + ' />作废</label><input class="input" id="rgCause" style="flex:1;min-width:140px" placeholder="错因" value="' + esc(ev.cause || '') + '" /></div>' +
          '<textarea class="textarea" id="rgText" rows="2" placeholder="判定依据">' + esc(ev.evidence_text || '') + '</textarea>' +
          '<div class="row"><div class="spacer"></div><button class="btn btn-primary" type="button" data-rpt-save-ev="' + esc(ev.id) + '">保存重判</button></div></div>' : '') + '</div>';
    }).join('');
    out += '<div class="rpt-drawer-bg"><div class="rpt-drawer"><div class="card-hdr"><div class="card-title">' + esc(dd.title || '证据明细') + '（' + (dd.evidence || []).length + '）</div><button class="btn" type="button" id="btnRptCloseDrawer">关闭</button></div><div class="rpt-drawer-body">' + (rows || '<div class="dim">无匹配记录</div>') + '</div></div></div>';
  }
  const dm = reportState.diagnosisModal;
  if (dm) {
    out += '<div class="rpt-modal-bg"><div class="modal-card"><div class="card-hdr"><div class="card-title">全面诊断预算</div><button class="btn" type="button" id="btnRptDiagClose">关闭</button></div>' +
      '<div class="grid-2"><label class="rpt-field"><span>题量上限</span><input class="input" type="number" id="rptDiagQ" min="1" max="50" value="' + esc(dm.budgetQuestions) + '" /></label>' +
      '<label class="rpt-field"><span>时长上限（分钟）</span><input class="input" type="number" id="rptDiagM" min="5" max="120" value="' + esc(dm.budgetMinutes) + '" /></label></div>' +
      '<div class="row"><div class="spacer"></div><button class="btn" type="button" id="btnRptDiagCancel">取消</button><button class="btn btn-primary" type="button" id="btnRptDiagStart">开始诊断</button></div></div></div>';
  }
  const rm = reportState.applyRecModal;
  if (rm) {
    out += '<div class="rpt-modal-bg"><div class="modal-card"><div class="card-hdr"><div class="card-title">确认训练参数</div><button class="btn" type="button" id="btnRptRecClose">关闭</button></div>' +
      '<div class="grid-2"><label class="rpt-field"><span>学科</span><input class="input" id="rptRecCourse" value="' + esc(rm.course_id || reportState.courseId) + '" /></label>' +
      '<label class="rpt-field"><span>模式</span><select class="select" id="rptRecMode">' + ['smart', 'practice', 'independent'].map(k => '<option value="' + k + '"' + (rm.mode === k ? ' selected' : '') + '>' + _RPT_MODE_LABELS[k] + '</option>').join('') + '</select></label>' +
      '<label class="rpt-field"><span>范围</span><select class="select" id="rptRecScope">' + [['ability', '子能力'], ['chapter', '章节'], ['subject', '全科']].map(([k, l]) => '<option value="' + k + '"' + (rm.scope === k ? ' selected' : '') + '>' + l + '</option>').join('') + '</select></label>' +
      '<label class="rpt-field"><span>目标 ID（逗号分隔）</span><input class="input" id="rptRecIds" value="' + esc((rm.scope_ids || rm.ability_ids || []).join(',')) + '" /></label>' +
      '<label class="rpt-field"><span>难度区间</span><input class="input" id="rptRecDiff" value="' + esc((rm.difficulty_range || [30, 70]).join('-')) + '" /></label>' +
      '<label class="rpt-field"><span>创新度区间</span><input class="input" id="rptRecNov" value="' + esc((rm.novelty_range || [20, 60]).join('-')) + '" /></label></div>' +
      (rm.reason ? '<div class="dim">' + esc(rm.reason) + '</div>' : '') +
      '<div class="row"><div class="spacer"></div><button class="btn" type="button" id="btnRptRecCancel">取消</button><button class="btn btn-primary" type="button" id="btnRptRecStart">开始训练</button></div></div></div>';
  }
  return out;
}

function _renderReportBody(area) {
  area.dataset.subject = reportState.courseId || '';
  const content = reportState.tab === 'overview' ? _rptBuildOverviewHtml() : (reportState.tab === 'profile' ? _rptBuildProfileHtml() : (reportState.tab === 'commentary' ? _rptBuildCommentaryHtml() : _rptBuildHistoryHtml()));
  area.innerHTML = _rptBuildFilterBarHtml() + (reportState.error ? '<div class="err-banner">' + esc(reportState.error) + '</div>' : '') +
    (reportState.notice ? '<div class="rpt-notice-banner">' + esc(reportState.notice) + '</div>' : '') + content + _rptBuildOverlaysHtml();
  _bindReportEvents(area);
}

function _bindReportEvents(area) {
  const on = (id, ev, fn) => { const el = $(id); if (el) el[ev] = fn; };
  const switchCourse = cid => {
    Object.assign(reportState, { courseId: cid || 'all', chapterId: '', selectedDimId: '', sessionId: '',
      sessions: [], overviewData: null, profileData: null, activeReport: null, drilldown: null });
    _rptRefreshActiveTab();
  };
  on('rptCourseSelect', 'onchange', () => switchCourse($('rptCourseSelect').value));
  area.querySelectorAll('[data-rpt-preset]').forEach(b => b.onclick = () => { reportState.preset = b.dataset.rptPreset || '7d'; reportState.commentaryType = _rptTypeForPreset(reportState.preset); reportState.activeReport = null; reportState.drilldown = null; _rptRefreshActiveTab(); });
  area.querySelectorAll('[data-rpt-tab]').forEach(b => b.onclick = () => { reportState.tab = b.dataset.rptTab || 'overview'; reportState.notice = ''; _rptRefreshActiveTab(); });
  on('btnRptRefresh', 'onclick', () => _rptRefreshActiveTab());
  on('rptSessionSelect', 'onchange', () => { reportState.sessionId = $('rptSessionSelect').value || ''; reportState.activeReport = null; reportState.drilldown = null; _rptRefreshActiveTab(); });
  on('btnRptApplyDates', 'onclick', () => { reportState.startDay = ($('rptStartDay') && $('rptStartDay').value) || reportState.startDay; reportState.endDay = ($('rptEndDay') && $('rptEndDay').value) || reportState.endDay; _rptRefreshActiveTab(); });
  area.querySelectorAll('[data-rpt-jump-subj]').forEach(el => el.onclick = () => switchCourse(el.dataset.rptJumpSubj));
  area.querySelectorAll('[data-rpt-drill-q],[data-rpt-drill-e]').forEach(el => el.onclick = () => {
    let q = [], e = []; try { q = JSON.parse(el.dataset.rptDrillQ || '[]'); } catch (_) {} try { e = JSON.parse(el.dataset.rptDrillE || '[]'); } catch (_) {}
    _rptOpenDrilldown(el.dataset.rptDrillTitle || '作答明细', q, e, el.dataset.rptDrillDay || '');
  });
  on('rptChapterSelect', 'onchange', () => { reportState.chapterId = $('rptChapterSelect').value || ''; _rptRefreshActiveTab(); });
  on('rptToggleBase', 'onchange', () => { reportState.showBaseline = !!$('rptToggleBase').checked; _rptRerender(); });
  on('rptToggleTarget', 'onchange', () => { reportState.showTarget = !!$('rptToggleTarget').checked; _rptRerender(); });
  area.querySelectorAll('[data-rpt-dim]').forEach(b => b.onclick = () => { const id = b.dataset.rptDim || ''; reportState.selectedDimId = reportState.selectedDimId === id ? '' : id; _rptRerender(); });
  on('btnRptCloseDim', 'onclick', () => { reportState.selectedDimId = ''; _rptRerender(); });
  area.querySelectorAll('[data-rpt-train-ab]').forEach(b => b.onclick = () => {
    if (typeof openUnifiedTraining === 'function') openUnifiedTraining({ course_id: reportState.courseId === 'all' ? 'oep' : reportState.courseId, mode: b.dataset.rptTrainMode || 'smart', scope: 'ability', scope_ids: b.dataset.rptTrainAb ? [b.dataset.rptTrainAb] : [], chapter_id: reportState.chapterId || '' });
  });
  on('btnRptDiagModal', 'onclick', () => { reportState.diagnosisModal = { budgetQuestions: 8, budgetMinutes: 20 }; _rptRerender(); });
  on('btnRptDiagClose', 'onclick', () => { reportState.diagnosisModal = null; _rptRerender(); });
  on('btnRptDiagCancel', 'onclick', () => { reportState.diagnosisModal = null; _rptRerender(); });
  on('btnRptDiagStart', 'onclick', () => {
    const bq = Math.max(1, parseInt(($('rptDiagQ') && $('rptDiagQ').value) || '8', 10) || 8), bm = Math.max(5, parseInt(($('rptDiagM') && $('rptDiagM').value) || '20', 10) || 20);
    reportState.diagnosisModal = null; _rptRerender();
    if (typeof openUnifiedTraining === 'function') openUnifiedTraining({ course_id: reportState.courseId === 'all' ? 'oep' : reportState.courseId, mode: 'independent', scope: 'diagnosis', scope_ids: reportState.chapterId ? [reportState.chapterId] : [], budget_questions: bq, budget_minutes: bm });
  });
  const fwAct = async (type, extra, okMsg) => {
    const sig = _rptQuerySig();
    const seq = ++_rptActiveSeq;
    reportState.busy = true; reportState.error = ''; reportState.notice = ''; _rptRerender();
    const r = await postAction({ type, course_id: reportState.courseId, ...extra });
    if (sig !== _rptQuerySig() || seq !== _rptActiveSeq) return;
    reportState.busy = false;
    if (r && r.ok) { reportState.notice = okMsg; await _rptLoadProfile(); } else reportState.error = (r && r.error) || '操作失败';
    _rptRerender();
  };
  on('btnRptFwAi', 'onclick', () => {
    const d = reportState.profileData || {};
    const fw = d.framework || null;
    const isPending = d.framework_status === 'pending' || (d.profile && d.profile.framework_status === 'pending') || !fw || !Array.isArray(fw.dimensions) || !fw.dimensions.length;
    fwAct('report_generate_framework', { use_ai: true }, isPending ? '素养体系已生成（1 次模型请求）' : '素养体系已更新（1 次模型请求）');
  });
  on('btnRptMigrateLegacy', 'onclick', () => fwAct('report_migrate_legacy', {}, '旧版课时记录已只读归档'));
  on('rptCommentaryType', 'onchange', () => { reportState.commentaryType = $('rptCommentaryType').value || 'weekly'; reportState.preset = _rptPresetForType(reportState.commentaryType); reportState.activeReport = null; _rptRefreshActiveTab(); });
  on('rptFocusInput', 'oninput', () => { reportState.focusQuestion = $('rptFocusInput').value; });
  on('btnRptGenCommentary', 'onclick', async () => {
    const ov = (reportState.overviewData && reportState.overviewData.overview) || {};
    const sDay = (ov.period && ov.period.start_day) || reportState.startDay, eDay = (ov.period && ov.period.end_day) || reportState.endDay;
    const sesId = reportState.commentaryType === 'session' ? reportState.sessionId : '';
    const courseId = reportState.courseId, reportType = reportState.commentaryType, focusQuestion = reportState.focusQuestion || '';
    const hasEx = (reportState.historyList || []).some(r => r.course_id === reportState.courseId && r.report_type === reportState.commentaryType && r.start_day === sDay && r.end_day === eDay && String(r.session_id || '') === String(sesId || ''));
    const sig = _rptQuerySig();
    const seq = ++_rptActiveSeq;
    reportState.busy = true; reportState.error = ''; reportState.notice = ''; _rptRerender();
    const r = await postAction({ type: 'report_generate_commentary', course_id: courseId, report_type: reportType, start_day: sDay, end_day: eDay, session_id: sesId, focus_question: focusQuestion, force_regenerate: hasEx });
    if (sig !== _rptQuerySig() || seq !== _rptActiveSeq) return;
    reportState.busy = false;
    if (r && r.ok && r.report) { reportState.activeReport = r.report; reportState.notice = r.reused ? '已复用现有报告（0 次请求）' : '评语已生成（1 次请求）'; await _rptLoadHistory(); }
    else reportState.error = (r && r.error) || '生成评语失败';
    _rptRerender();
  });
  on('btnRptApplyRec', 'onclick', () => {
    const ov = (reportState.overviewData && reportState.overviewData.overview) || {};
    const sDay = (ov.period && ov.period.start_day) || reportState.startDay, eDay = (ov.period && ov.period.end_day) || reportState.endDay;
    const rep = reportState.activeReport || (reportState.historyList || []).find(r => r.course_id === reportState.courseId && r.report_type === reportState.commentaryType && r.start_day === sDay && r.end_day === eDay);
    if (rep && rep.recommended_training) { reportState.applyRecModal = { ...rep.recommended_training }; _rptRerender(); }
  });
  on('btnRptRecClose', 'onclick', () => { reportState.applyRecModal = null; _rptRerender(); });
  on('btnRptRecCancel', 'onclick', () => { reportState.applyRecModal = null; _rptRerender(); });
  on('btnRptRecStart', 'onclick', () => {
    const cid = ($('rptRecCourse') && $('rptRecCourse').value.trim()) || (reportState.courseId === 'all' ? 'oep' : reportState.courseId);
    const ids = (($('rptRecIds') && $('rptRecIds').value) || '').split(/[,，\s]+/).map(s => s.trim()).filter(Boolean);
    const cfg = { course_id: cid, mode: ($('rptRecMode') && $('rptRecMode').value) || 'smart', scope: ($('rptRecScope') && $('rptRecScope').value) || 'ability', scope_ids: ids, difficulty_range: _rptParseRange($('rptRecDiff') && $('rptRecDiff').value, [30, 70]), novelty_range: _rptParseRange($('rptRecNov') && $('rptRecNov').value, [20, 60]) };
    reportState.applyRecModal = null; _rptRerender();
    if (typeof openUnifiedTraining === 'function') openUnifiedTraining(cfg);
  });
  on('btnRptHistFilter', 'onclick', () => { reportState.histCourseId = ($('rptHistCourse') && $('rptHistCourse').value) || 'all'; reportState.histReportType = ($('rptHistType') && $('rptHistType').value) || ''; reportState.histStartDay = ($('rptHistStart') && $('rptHistStart').value) || ''; reportState.histEndDay = ($('rptHistEnd') && $('rptHistEnd').value) || ''; _rptRefreshActiveTab(); });
  area.querySelectorAll('[data-rpt-cmp-id]').forEach(chk => chk.onchange = () => {
    const id = chk.dataset.rptCmpId;
    if (chk.checked) { if (!reportState.compareIds.includes(id)) { if (reportState.compareIds.length >= 2) reportState.compareIds.shift(); reportState.compareIds.push(id); } }
    else reportState.compareIds = reportState.compareIds.filter(x => x !== id);
    _rptRerender();
  });
  on('btnRptCompare', 'onclick', async () => {
    if (reportState.compareIds.length !== 2) return;
    const pair = reportState.compareIds.slice(0, 2);
    const r = await postAction({ type: 'report_compare', report_id_a: pair[0], report_id_b: pair[1] });
    if (reportState.compareIds.length !== 2 || reportState.compareIds[0] !== pair[0] || reportState.compareIds[1] !== pair[1]) return;
    if (r && r.ok) reportState.compareResult = r; else reportState.error = (r && r.error) || '对比失败';
    _rptRerender();
  });
  on('btnRptCloseCompare', 'onclick', () => { reportState.compareResult = null; _rptRerender(); });
  area.querySelectorAll('[data-rpt-open-rep]').forEach(b => b.onclick = () => {
    const rep = (reportState.historyList || []).find(x => x.id === b.dataset.rptOpenRep);
    if (rep) {
      const kind = rep.report_type || 'weekly';
      Object.assign(reportState, { activeReport: rep, tab: 'commentary', courseId: rep.course_id || reportState.courseId,
        commentaryType: kind, preset: _rptPresetForType(kind), sessionId: rep.session_id || '', sessions: [],
        startDay: rep.start_day, endDay: rep.end_day, overviewData: null, profileData: null, drilldown: null });
      _rptRefreshActiveTab();
    }
  });
  on('btnRptCloseDrawer', 'onclick', () => { _rptDrillSeq++; reportState.drilldown = null; _rptRerender(); });
  area.querySelectorAll('[data-rpt-edit-ev]').forEach(b => b.onclick = () => { if (reportState.drilldown) { const id = b.dataset.rptEditEv || ''; reportState.drilldown.editingId = reportState.drilldown.editingId === id ? '' : id; _rptRerender(); } });
  area.querySelectorAll('[data-rpt-save-ev]').forEach(b => b.onclick = async () => {
    const eid = b.dataset.rptSaveEv || '';
    const dd = reportState.drilldown;
    const r = await postAction({ type: 'report_regrade_evidence', evidence_id: eid, passed: !!($('rgPassed') && $('rgPassed').checked), voided: !!($('rgVoided') && $('rgVoided').checked), cause: ($('rgCause') && $('rgCause').value) || '', evidence_text: ($('rgText') && $('rgText').value) || '' });
    if (reportState.drilldown !== dd) return;
    if (r && r.ok && r.evidence && reportState.drilldown) {
      const i = reportState.drilldown.evidence.findIndex(e => e.id === eid); if (i >= 0) reportState.drilldown.evidence[i] = r.evidence;
      reportState.drilldown.editingId = '';
      reportState.notice = '已保存重判' + ((r.stale_report_ids && r.stale_report_ids.length) ? ('，' + r.stale_report_ids.length + ' 份关联报告已标记为「相关作答已更正」') : '');
      if (reportState.tab === 'overview') await _rptLoadOverview(); else if (reportState.tab === 'profile') await _rptLoadProfile(); else if (reportState.tab === 'history') await _rptLoadHistory();
    } else reportState.error = (r && r.error) || '重判失败';
    _rptRerender();
  });
}
"""
