"""旧版课时检验收尾与统一训练状态栏/会话管理逻辑。"""

JS_LESSON_CHECK = r"""
const checkModes = {practice:'辅助练习', test:'独立检验', variant:'错题变式', review:'延迟复验'};
function checkButton(action, text, value='', primary=false) {
  return '<button class="btn' + (primary ? ' btn-primary' : '') + '" data-check="' + action + '" data-value="' + value + '">' + text + '</button>';
}
function checkHeader(m) {
  const a = m.mastery && m.mastery.active;
  return a
    ? '<span>收尾旧检验：' + (checkModes[a.mode] || '旧检验') + (a.mode === 'practice' ? ' · L' + (a.hints ? a.hints.length : 0) : ' · 无提示') + '</span>' +
      checkButton('discard', m.abandoning ? '确认放弃' : '放弃本题')
    : '<span>旧版课时检验已停用</span>';
}
function checkContent(m) {
  const mastery = m.mastery || {}, a = mastery.active;
  let html = m.status ? '<div role="status" class="im-bubble ai">' + esc(m.status) + '</div>' : '';
  if (a) {
    if (a.mode === 'practice') {
      const hints = Array.isArray(a.hints) ? a.hints : [];
      html += hints.map((h,i) => '<div class="im-bubble ai">L' + (i+1) + '　' + renderSimpleMd(h) + '</div>').join('');
      if (hints.length < 5) {
        const n = hints.length;
        html += '<div>' + checkButton('hint','L' + (n+1) + ' · ' + ['提醒条件','指出知识点','提示方法','关键步骤','完整解析'][n]) + '</div>';
      }
    }
    return html;
  }
  return html + '<div class="im-bubble ai">' +
    '<div>旧版课时检验已停用，请使用沉浸式刷题。</div>' +
    '<div class="row" style="margin-top:8px">' +
      '<button class="btn btn-primary" type="button" data-check-unified>前往沉浸式刷题</button>' +
    '</div>' +
  '</div>';
}
async function runLessonCheck(m, action, value='') {
  if (immersiveMode !== m || m.busy || m.cameraBusy || m.imageReading) return;
  if (!m.mastery || !m.mastery.active) return;
  if (!['hint', 'submit', 'discard'].includes(action)) return;
  if (action === 'discard' && !m.abandoning) {
    m.abandoning = true;
    renderImmersiveOverlay();
    return;
  }
  m.abandoning = false;
  m.busy = true;
  m.error = '';
  if (typeof pauseTrainingSpan === 'function') pauseTrainingSpan();
  m.status = ({submit:'批改中…',hint:'准备提示中…'})[action] || '保存中…';
  renderImmersiveOverlay();
  try {
    const r = await postAction({type:'lesson_check', subject:m.subject, module_id:m.moduleId, lesson_id:m.lessonId,
      action, value, ...(action === 'submit' && m.pendingImages?.length ? {image_data_url:m.pendingImages} : {}), rev:m.mastery.rev || 0,
      ...(m.trainingSession && m.trainingSession.id ? {session_id: m.trainingSession.id} : {})});
    if (immersiveMode !== m) return;
    if (!r.ok) { m.error = r.error || '请求失败'; return; }
    const oldRev = m.mastery.rev;
    m.mastery = r.mastery;
    if (r[m.subject]) state[m.subject] = r[m.subject];
    if (action !== 'hint') {
      m.pendingImages = [];
      m.draftText = m.cameraPreview = '';
      m.cameraOpen = false;
      const input = document.getElementById('imChatInput');
      if (input) input.value = '';
    }
    if (m.mastery.active) await saveImmersiveResume(m, true);
    else if (oldRev) await retireImmersiveResume(m.subject, oldRev);
  } finally {
    m.busy = false;
    m.status = '';
    if (typeof resumeTrainingSpan === 'function') resumeTrainingSpan();
    if (immersiveMode === m) {
      renderImmersiveOverlay();
      (document.getElementById('imChatInput') || document.getElementById('btnImExit'))?.focus();
    }
  }
}
function closeLessonCheck() {
  document.querySelector('.app').inert = false;
  document.getElementById('imImgLightbox')?.remove();
  renderMain();
}
function bindLessonCheck(root, m, inpEl, exit, locked) {
  root.setAttribute('role', 'dialog');
  root.setAttribute('aria-modal', 'true');
  root.setAttribute('aria-label', '旧版课时检验已停用');
  document.querySelector('.app').inert = true;
  root.onkeydown = e => {
    if (e.key === 'Escape' && !e.isComposing) { e.preventDefault(); exit(); }
  };
  root.querySelectorAll('[data-check]').forEach(btn => {
    btn.onclick = () => {
      const action = btn.dataset.check;
      const value = action === 'hint' ? inpEl.value : btn.dataset.value;
      runLessonCheck(m, action, value);
    };
  });
  const goUnified = typeof root.querySelector === 'function' ? root.querySelector('[data-check-unified]') : null;
  if (goUnified) {
    goUnified.onclick = () => {
      const courseId = m.subject;
      const chapterId = m.moduleId;
      exit();
      if (typeof openUnifiedTraining === 'function') {
        openUnifiedTraining({ course_id: courseId, chapter_id: chapterId });
      }
    };
  }
  if (locked) root.querySelectorAll('button, textarea, select, input').forEach(el => el.disabled = true);
}
function openLessonCheck(subject, moduleId, lesson, startMode, explicitResume = null) {
  if (immersiveMode) return;
  const mastery = (lesson && lesson.mastery) || {};
  immersiveMode = {kind:'check', subject, moduleId, lessonId:lesson.id, title:lesson.title,
    mastery, ctrlEnterSend:true, trainingMode: startMode === 'practice' ? 'practice' : 'independent', _spanStartMs: Date.now()};
  const row = explicitResume || state.resume?.[subject];
  if (mastery.active && row?.kind === 'check' && row.module_id === moduleId && row.lesson_id === lesson.id &&
      row.id === String(immersiveMode.mastery.rev)) {
    Object.assign(immersiveMode, {draftText:row.draft, savedResumeDraft:row.draft, savedResumeId:row.id});
    resumeClock = Math.max(resumeClock, row.ts);
  }
  if (mastery.active) saveImmersiveResume(immersiveMode, true);
  renderImmersiveOverlay();
  (document.getElementById('imChatInput') || document.getElementById('btnImExit'))?.focus();
}
function _ensureTrainingSpanRunning() {
  const m = immersiveMode;
  if (!m || !m.trainingSession || !m.trainingSession.id || document.hidden || m.busy || m.genBusy) return;
  if (!m._spanStartMs) m._spanStartMs = Date.now();
}
function pauseTrainingSpan() {
  const m = immersiveMode;
  if (!m || !m.trainingSession || !m.trainingSession.id || !m._spanStartMs) return;
  const s = m._spanStartMs, e = Date.now();
  m._spanStartMs = 0;
  if (e > s + 200) postAction({ type: 'training_session_span', session_id: m.trainingSession.id, start_ms: s, end_ms: e }).catch(() => {});
}
function resumeTrainingSpan() { _ensureTrainingSpanRunning(); }
function _isIndependentCurrentQuestion(m) {
  if (!m || m.currentConvertedToPractice || m.currentExercise?.converted_to_practice) return false;
  const mode = m.currentExercise?.effective_mode || m.trainingDecision?.effective_mode;
  if (mode) return mode !== 'practice';
  return m.trainingMode === 'independent';
}
function _currentModeBadgeMeta(m) {
  if (!m) return null;
  if (m.currentConvertedToPractice || m.currentExercise?.converted_to_practice) return { label: '辅助练习（本题已转练）', cls: 'is-practice' };
  const dec = m.trainingDecision;
  const mode = m.currentExercise?.effective_mode;
  if (mode && mode !== dec?.effective_mode) {
    const label = {test:'独立检验', practice:'辅助练习', review:'延迟复验', variant:'错因变式'}[mode];
    if (label) return { label, cls: mode === 'practice' ? 'is-practice' : (mode === 'review' ? 'is-review' : 'is-indep') };
  }
  if (dec && dec.display_mode_label) {
    const em = dec.effective_mode || 'test';
    return { label: dec.display_mode_label, cls: em === 'practice' ? 'is-practice' : (em === 'review' ? 'is-review' : 'is-indep') };
  }
  if (m.trainingMode === 'practice') return { label: '辅助练习', cls: 'is-practice' };
  if (m.trainingMode === 'independent') return { label: '独立检验', cls: 'is-indep' };
  return null;
}
function _checkUnifiedHintConvert(session, q, img) {
  if (session.kind === 'practice' && !session.detached && isPendingPractice(session.currentExercise) &&
      !session.teacherConfirmed && _isIndependentCurrentQuestion(session) &&
      /轻提示|给个提示|提示一下|思路卡住|卡住了|没思路|怎么下手|下一步|讲讲更简解法/.test(String(q || ''))) {
    session.pendingHintConvert = { text: q, images: img, questionId: session.currentExercise?.id };
    renderImmersiveOverlay();
    return true;
  }
  return false;
}
function _buildUnifiedBarHtml(m) {
  const badge = _currentModeBadgeMeta(m);
  return '<div class="im-unified-bar">' +
    (badge ? '<span class="im-mode-badge ' + badge.cls + '">' + esc(badge.label) + '</span>' : '') +
    '<select class="select" id="imUnifiedMode" style="padding:2px 6px;font-size:12px">' +
      [['smart', '智能混合'], ['practice', '辅助练习'], ['independent', '独立检验']].map(([k, l]) =>
        '<option value="' + k + '"' + ((m.trainingMode || 'smart') === k ? ' selected' : '') + '>' + l + '</option>').join('') +
    '</select>' +
    '<select class="select" id="imUnifiedQType" style="padding:2px 6px;font-size:12px">' +
      [['auto', '自动题型'], ['normal', '普通(1项)'], ['composite', '综合(3项)'], ['extended', '扩展(5项)']].map(([k, l]) =>
        '<option value="' + k + '"' + ((m.trainingQuestionType || 'auto') === k ? ' selected' : '') + '>' + l + '</option>').join('') +
    '</select>' +
    (m.trainingDecision && m.trainingDecision.target_ability_name ? '<span class="pill">目标：' + esc(m.trainingDecision.target_ability_name) + '</span>' : '') +
    (m.trainingDecision && m.trainingDecision.stop ? '<span class="pill rpt-pill-warn">' + esc(m.trainingDecision.reason || '已达到上限') + '</span>' : '') +
  '</div>';
}
function _buildHintConvertBanner(m) {
  if (!m.pendingHintConvert) return '';
  return '<div class="im-convert-box" role="alertdialog">' +
    '<div>当前为独立检验题，查看提示后仅本题转为辅助练习（后续题目仍保持独立检验/复验安排）。</div>' +
    '<div class="row" style="gap:8px"><div class="spacer"></div>' +
      '<button class="btn" type="button" id="btnImCancelConvert">继续独立作答</button>' +
      '<button class="btn btn-primary" type="button" id="btnImConfirmConvert">确认转练并获取提示</button>' +
    '</div></div>';
}
function _bindUnifiedBarEvents(m) {
  const umSel = document.getElementById('imUnifiedMode');
  if (umSel) umSel.onchange = () => {
    m.trainingMode = umSel.value || 'smart';
    if (m.trainingSession) m.trainingSession.mode = m.trainingMode;
    renderImmersiveOverlay();
  };
  const uqSel = document.getElementById('imUnifiedQType');
  if (uqSel) uqSel.onchange = () => {
    m.trainingQuestionType = uqSel.value || 'auto';
    if (m.trainingSession) m.trainingSession.question_type = m.trainingQuestionType;
  };
  const bc = document.getElementById('btnImCancelConvert');
  if (bc) bc.onclick = () => { if (!m.advancing) { m.pendingHintConvert = null; renderImmersiveOverlay(); } };
  const bf = document.getElementById('btnImConfirmConvert');
  if (bf) bf.onclick = async () => {
    const pending = m.pendingHintConvert;
    if (!pending || m.advancing || m.busy || immersiveMode !== m) return;
    const sid = m.trainingSession?.id, qid = pending.questionId;
    if (!qid || qid !== m.currentExercise?.id) {
      m.error = '当前题目已变化，请重新请求提示。';
      m.pendingHintConvert = null;
      renderImmersiveOverlay();
      return;
    }
    m.advancing = true;
    let r;
    try {
      r = await postAction({ type: 'training_session_convert_practice', session_id: sid, question_id: qid,
        course_id: m.subject, module_id: m.moduleId });
    } catch (err) {
      r = { ok: false, error: String(err.message || err) };
    } finally {
      m.advancing = false;
    }
    if (immersiveMode !== m || m.trainingSession?.id !== sid || m.currentExercise?.id !== qid) return;
    if (!r?.ok) {
      m.error = r?.error || '转练失败，请重试。';
      renderImmersiveOverlay();
      return;
    }
    // 仅本题转练，不改用于生成后续题目的训练决策。
    m.currentConvertedToPractice = true;
    if (!sid) m.currentExercise.converted_to_practice = true;
    if (sid && r.session) m.trainingSession = r.session;
    m.error = '';
    m.pendingHintConvert = null;
    renderImmersiveOverlay();
    _sendImmersiveMessage(pending.text, pending.images || []);
  };
}
function _onUnifiedNextQuestion(m) {
  if (m.trainingSession && m.trainingSession.id) {
    const nextQid = String((m.currentExercise && m.currentExercise.id) || '');
    postAction({ type: 'training_session_next', session_id: m.trainingSession.id, question_id: nextQid }).then(nr => {
      if (immersiveMode !== m || String(m.currentExercise?.id || '') !== nextQid) return;
      if (!nr?.ok) { m.error = nr?.error || '训练会话更新失败，请重新进入。'; }
      else {
        if (nr.session) m.trainingSession = nr.session;
        if (nr.decision) m.trainingDecision = nr.decision;
        if (nr.session?.converted_question_ids?.includes(nextQid)) m.currentConvertedToPractice = true;
      }
      renderImmersiveOverlay();
    }).catch(err => {
      if (immersiveMode !== m || String(m.currentExercise?.id || '') !== nextQid) return;
      m.error = String(err.message || err);
      renderImmersiveOverlay();
    });
  }
}
function _finishUnifiedTrainingOnExit(m) {
  pauseTrainingSpan();
  if (m.trainingSession && m.trainingSession.id) {
    postAction({ type: 'training_session_finish', session_id: m.trainingSession.id, ended_at_ms: Date.now() }).catch(() => {});
  }
}
function _buildAssessmentPlanBadge(m, ex) {
  const ap = (ex && ex.assessment_plan) || (m && m.trainingDecision && m.trainingDecision.assessment_plan) || null;
  if (!ap) return '';
  const parts = Array.isArray(ap) ? ap : (Array.isArray(ap.parts) ? ap.parts : []);
  const n = parts.length || (ap.part_count || ap.total_parts || 0);
  const abs = Array.isArray(ap.target_ability_names) ? ap.target_ability_names
    : (Array.isArray(ap.target_abilities) ? ap.target_abilities.map(x => typeof x === 'string' ? x : (x && (x.name || x.ability_name || x.id) || '')).filter(Boolean)
    : Array.from(new Set(parts.map(p => p && (p.ability_name || p.ability_id)).filter(Boolean))));
  const bits = [];
  if (n > 0) bits.push(n + ' 项');
  if (abs.length) bits.push(abs.slice(0, 3).join(' / '));
  return bits.length ? '<span class="pill" style="font-size:11.5px">评估：' + esc(bits.join(' · ')) + '</span>' : '';
}
function _buildTrainingGenPayload(m) {
  if (!m) return {};
  const dec = m.trainingDecision || {};
  const out = {
    session_id: (m.trainingSession && m.trainingSession.id) || '',
    target_ability_id: dec.target_ability_id || '',
    question_type: m.trainingQuestionType || 'auto',
    effective_mode: m.trainingMode === 'practice' ? 'practice' :
      (m.trainingMode === 'independent' ? 'test' : (dec.effective_mode || 'test')),
  };
  if (dec.difficulty_target !== undefined && dec.difficulty_target !== null) out.difficulty = dec.difficulty_target;
  if (dec.novelty_target !== undefined && dec.novelty_target !== null) out.novelty = dec.novelty_target;
  return out;
}
async function openUnifiedTraining(cfg) {
  const c = cfg || {};
  const cid = String(c.course_id || (state && state.active_course) || 'oep');
  const scope = c.scope || 'chapter', ids = Array.isArray(c.scope_ids) ? c.scope_ids : [];
  const requested = c.chapter_id || (['chapter','chapters','diagnosis'].includes(scope) && ids.length === 1 ? ids[0] : '');
  const r = await postAction({
    type: 'training_session_start', course_id: cid, chapter_id: requested, mode: c.mode || 'smart', scope,
    scope_ids: ids, question_type: c.question_type || 'auto',
    difficulty_range: c.difficulty_range || [20, 80], novelty_range: c.novelty_range || [20, 80],
    budget_questions: c.budget_questions || 0, budget_minutes: c.budget_minutes || 0,
  });
  if (!r?.ok || !r.session) { window.alert(r?.error || '启动训练失败，请重试。'); return; }
  if (immersiveMode) return;
  const ses = r.session, dec = r.decision;
  if (r.practice) state[cid] = r.practice;
  const chapter = r.practice?.selected_module || r.practice?.active_module_id || ses.current_question?.chapter_id ||
    requested || dec?.chapter_id || state[cid]?.selected_module || state[cid]?.active_module_id || 'M01';
  await openImmersivePractice(cid, chapter, null, false, null, ses);
  if (immersiveMode) {
    Object.assign(immersiveMode, {
      trainingSession: ses, trainingDecision: dec, trainingMode: (ses && ses.mode) || c.mode || 'smart',
      trainingQuestionType: (ses && ses.question_type) || c.question_type || 'auto',
      currentConvertedToPractice: false, pendingHintConvert: null, _spanStartMs: Date.now(),
    });
    renderImmersiveOverlay();
  }
}
"""
