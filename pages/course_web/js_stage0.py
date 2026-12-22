# -*- coding: utf-8 -*-
"""Stage 0 本地试学课程包工作台。"""

JS_STAGE0 = r"""
let stage0Lesson = null;
let stage0Attempts = {};
let stage0Busy = false;
let stage0RequestSeq = 0;
function renderStage0Trial(area, courseId) {
  if (!stage0Lesson || stage0Lesson.course !== courseId) {
    area.innerHTML = '<div class="card"><div class="card-title">🌱 正在准备 Stage 0 试学材料…</div></div>';
    ensureStage0Lesson(courseId);
    return;
  }
  const courseName = {music:'音乐素养',literature:'文学素养',english:'英语素养'}[courseId] || courseId;
  const lesson = stage0Lesson;
  const saved = stage0Attempts || {};
  const catalog = (state.stage0_catalog || {})[courseId] || {};
  const units = Array.isArray(catalog.units) ? catalog.units : [];
  const exam = catalog.exam;
  const examReady = Boolean((state.stage0_trial_ready || {})[courseId]);
  const activeId = lesson.unit_id;
  const taskHtml = (rows, label, retest = false) => (rows || []).map((task, i) => {
    const savedRow = saved[task.id] || {};
    const value = savedRow.answer || '';
    const canShowGuide = Boolean(savedRow.submitted_at || savedRow.updated_at);
    return `<div class="card" style="background:var(--bg-sub)">
      <div class="card-hdr"><div class="card-title">${escHtml(label)} ${i + 1} · ${escHtml(task.id)}</div><span class="pill">陌生材料</span></div>
      <div class="dim" style="white-space:pre-wrap">${escHtml(task.material || '')}</div>
      <div style="font-weight:600;margin:8px 0">${escHtml(task.prompt || '')}</div>
      ${(task.criteria || []).length ? `<div class="hint-gray">自查：${task.criteria.map(escHtml).join(' · ')}</div>` : ''}
      ${retest ? '<div class="pill pill-accent" style="margin:6px 0">延后复测：完成本单元全部独立题，且间隔 24 小时后才能保存</div>' : ''}
      <textarea class="textarea" rows="4" id="s0-answer-${escHtml(task.id)}" placeholder="写下推理、谱面判断或英文作答；键盘/设备不可用时可记录可观察步骤">${escHtml(value)}</textarea>
      <div class="row"><button class="btn btn-primary" data-stage0-save="${escHtml(task.id)}" data-stage0-unit="${escHtml(activeId)}">保存作答（不计正式成绩）</button>
      <button class="btn" data-stage0-guide="${escHtml(task.id)}" ${canShowGuide ? '' : 'disabled'}>${canShowGuide ? '查看参考要点' : '提交后可查看参考要点'}</button></div>
      <div class="dim" id="s0-guide-${escHtml(task.id)}" hidden>${canShowGuide ? escHtml(task.answer_guidance || '') : ''}</div>
      <div class="hint-gray">素材家族：${escHtml(task.material_family || '')} ·${value ? ' 已保存，可修改后重存' : ' 尚无作答记录'}</div>
    </div>`;
  }).join('');
  area.innerHTML = `
    <div class="card" style="border-color:var(--accent)">
      <div class="card-hdr"><div><div class="card-title">🌱 ${courseName} · Stage 0 试用</div><div class="dim">试用期间只开放 Stage 0。学习稿与正式成绩分开保存；参考要点默认收起。阶段考核先完成教学与练习后再尝试。</div></div><span class="pill pill-accent">${escHtml(stage0Lesson.version || '')}</span></div>
      <div class="row" style="flex-wrap:wrap">${units.map(u => `<button class="btn ${u.unit_id===activeId?'btn-primary':''}" data-stage0-unit="${escHtml(u.unit_id)}">${escHtml(u.unit_id)} · ${escHtml(u.title)}</button>`).join('')}
      ${exam ? `<button class="btn ${activeId==='0.exam'?'btn-primary':''}" data-stage0-unit="0.exam" ${examReady?'':'disabled'}>${examReady?'0.exam · 综合检验':'0.exam · 完成独立题后开放'}</button>` : ''}</div>
      <div class="hint-gray" style="margin-top:8px">已保存 ${Object.keys(saved).length} 份试学作答。正式练习和课程进度仍保存在各自原有记录中。</div>
    </div>
    <div class="card"><div class="card-hdr"><div><div class="card-title">${escHtml(lesson.title || '')}</div><div class="dim">${escHtml(lesson.objective || '')}</div></div><span class="pill">约 ${Number(lesson.estimated_minutes || 20)} 分钟</span></div>
      <div class="row">${(lesson.skill_ids || []).map(x => `<span class="pill">${escHtml(x)}</span>`).join('')}</div>
    </div>
    ${lesson.demo ? `<div class="card"><div class="card-title">1 · 看示范</div><div class="dim" style="white-space:pre-wrap;margin-top:6px">${escHtml(lesson.demo.material || '')}</div><div style="margin-top:8px;white-space:pre-wrap;line-height:1.6">${escHtml(lesson.demo.steps || '')}</div><details class="lit-details"><summary>常见误区</summary><div class="dim">${escHtml(lesson.demo.pitfall || '')}</div></details></div>` : ''}
    <div class="card"><div class="card-title">2 · 带提示练习</div>${(lesson.guided_practice || []).map((g,i) => { const savedRow=saved[g.id]||{}; const hasGuide=Boolean(savedRow.submitted_at||savedRow.updated_at); return `<details class="lit-details"><summary>${i+1}. ${escHtml(g.prompt || '')}</summary><div class="hint-gray">提示一：${escHtml(g.hint_1 || '')}</div><div class="hint-gray">提示二：${escHtml(g.hint_2 || '')}</div><textarea class="textarea" rows="2" id="s0-answer-${escHtml(g.id)}" placeholder="先按提示独立尝试">${escHtml(savedRow.answer||'')}</textarea><div class="row"><button class="btn btn-primary" data-stage0-save="${escHtml(g.id)}" data-stage0-unit="${escHtml(activeId)}">保存引导练习</button><button class="btn" data-stage0-guide="${escHtml(g.id)}" ${hasGuide?'':'disabled'}>查看反馈</button></div><div class="dim" id="s0-guide-${escHtml(g.id)}" hidden>${hasGuide?escHtml(g.guidance||''):''}</div></details>`; }).join('')}</div>
    <div class="card"><div class="card-title">3 · 独立迁移</div><div class="hint-gray">先独立作答，再决定是否打开参考要点。改写同一题不能替代不同素材家族的检验。</div>${taskHtml(lesson.independent_tasks, '独立任务')}</div>
    <div class="card"><div class="card-title">4 · 延后复测</div><div class="hint-gray">建议至少隔一天再做；如果刚看过答案，先换另一素材家族，不把即时重做当成保持证据。</div>${taskHtml(lesson.delayed_retests, '复测任务', true)}</div>
    <div class="grid-2"><div class="card"><div class="card-title">日常积累</div>${(lesson.daily_collection || []).map((x,i)=>`<div class="dim">${i+1}. ${escHtml(x)}</div>`).join('')}</div><div class="card"><div class="card-title">设备/情境实践</div>${(lesson.practice || []).map((x,i)=>`<div class="dim">${i+1}. ${escHtml(x)}</div>`).join('')}<div class="hint-gray">本地内容无需联网。音乐设备缺失时记录替代步骤；演奏能力不自动判为已测。</div></div></div>
    <div class="card"><div class="hint-gray">素材说明：${(lesson.sources || []).map(x=>escHtml(x.note || '')).join('；')}</div></div>`;
  area.querySelectorAll('[data-stage0-unit]').forEach(btn => btn.onclick = () => loadStage0Lesson(courseId, btn.getAttribute('data-stage0-unit')));
  area.querySelectorAll('[data-stage0-save]').forEach(btn => btn.onclick = async () => {
    const taskId = btn.getAttribute('data-stage0-save');
    const unitId = btn.getAttribute('data-stage0-unit');
    const answer = document.getElementById('s0-answer-' + taskId)?.value || '';
    if (!answer.trim() || stage0Busy) return;
    stage0Busy = true;
    btn.disabled = true;
    const out = await postAction({type:'stage0_save_attempt',course:courseId,unit_id:unitId,task_id:taskId,answer});
    stage0Busy = false;
    btn.disabled = false;
    if (out?.ok) { await loadStage0Lesson(courseId, unitId); }
    else if (out?.error === 'retest_not_due') alert('复测需要在独立任务提交满 24 小时后再做。');
    else if (out?.error === 'retest_requires_independent') alert('请先完成本单元的独立任务，再开始延后复测。');
  });
  area.querySelectorAll('[data-stage0-guide]').forEach(btn => btn.onclick = async () => {
    const taskId = btn.getAttribute('data-stage0-guide');
    const marked = await postAction({type:'stage0_mark_reference', course:courseId, task_id:taskId});
    if (!marked?.ok) return;
    const target = document.getElementById('s0-guide-' + taskId);
    if (target) target.hidden = !target.hidden;
  });
}
async function ensureStage0Lesson(courseId) {
  const id = ((state.stage0_catalog || {})[courseId] || {}).default_unit || '0.1';
  await loadStage0Lesson(courseId, id);
}
async function loadStage0Lesson(courseId, unitId) {
  const seq = ++stage0RequestSeq;
  stage0Busy = true;
  const out = await postAction({type:'stage0_get_lesson',course:courseId,unit_id:unitId});
  if (seq !== stage0RequestSeq) return;
  stage0Busy = false;
  if (out?.ok) { stage0Lesson = out.lesson; stage0Lesson.course = courseId; stage0Attempts = out.attempts || {}; renderMain(); }
  else { const area = $('mainArea'); if (area) area.innerHTML = '<div class="card"><div class="err-banner">试学材料暂时无法读取，请返回后重试。</div></div>'; }
}
"""
