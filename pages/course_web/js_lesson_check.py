"""课时检验复用沉浸式刷题外壳，同时保留独立出题、批改与进度记录。"""
from course.lesson_mastery import CAUSES
import json

JS_LESSON_CHECK = r"""
const checkModes = {practice:'辅助练习', test:'独立检验', variant:'错题变式', review:'延迟复验'};
const checkCauses = __CAUSES__;
const masteryLevels = {0:'未验证', 3:'辅助运用', 4:'独立运用', 5:'灵活运用', 6:'稳定掌握'};
function checkDue(m) {
  const d = new Date();
  const today = [d.getFullYear(), String(d.getMonth()+1).padStart(2,'0'), String(d.getDate()).padStart(2,'0')].join('-');
  return !!m.due && m.due <= today;
}
function masteryLabel(m) {
  m = m || {};
  const action = m.active ? '继续' + checkModes[m.active.mode] : (checkDue(m) ? '复验到期' : '课时检验');
  return action + ' · ' + masteryLevels[m.level || 0];
}
function checkButton(action, text, value='', primary=false) {
  return '<button class="btn' + (primary ? ' btn-primary' : '') + '" data-check="' + action + '" data-value="' + value + '">' + text + '</button>';
}
function checkHeader(m) {
  const a = m.mastery.active;
  return a
    ? '<span>' + checkModes[a.mode] + (a.mode === 'practice' ? ' · L' + a.hints.length : ' · 无提示') + '</span>' +
      checkButton('discard', m.abandoning ? '确认放弃' : '放弃本题')
    : '<span>' + masteryLevels[m.mastery.level || 0] + '</span>';
}
function checkContent(m) {
  const mastery = m.mastery, a = mastery.active;
  let html = m.status ? '<div role="status" class="im-bubble ai">' + esc(m.status) + '</div>' : '';
  if (a) {
    if (a.mode === 'practice') {
      html += a.hints.map((h,i) => '<div class="im-bubble ai">L' + (i+1) + '　' + renderSimpleMd(h) + '</div>').join('');
      if (a.hints.length < 5) {
        const n = a.hints.length;
        html += '<div>' + checkButton('hint','L' + (n+1) + ' · ' + ['提醒条件','指出知识点','提示方法','关键步骤','完整解析'][n]) + '</div>';
      }
    }
    return html;
  }
  if (m.chooseTest) {
    return html + '<strong>选择独立检验题型</strong><div class="row" style="flex-wrap:wrap">' +
      checkButton('type','普通题 · 1 项','test',true) + checkButton('type','综合题 · 3 项','test3') +
      checkButton('type','更长题 · 5 项','test5') + checkButton('cancelType','返回') + '</div>';
  }
  const history = mastery.history || [];
  const heads = new Map(history.filter(r => r.part === 1).map(r => [r.session, r]));
  const recent = history.slice().reverse();
  html += '<div class="row" style="flex-wrap:wrap">' + checkButton('start','独立检验','test',true) + checkButton('start','辅助练习','practice');
  if (mastery.source) html += checkButton('start','错题变式','variant');
  if (checkDue(mastery)) html += checkButton('start','延迟复验','review',true);
  html += '</div>';
  if (mastery.due) html += '<div>复验日期　' + esc(mastery.due) + (checkDue(mastery) ? ' · 已到期' : '') + '</div>';
  if (recent.length) {
    const last = recent[0];
    html += '<div class="im-bubble ai"><strong>' + checkModes[last.mode] + (mastery.feedback?.startsWith('分项结果') ? '' : last.passed ? ' · 通过' : ' · 待订正') + ' · L' + last.hint + '</strong>' +
      '<details><summary>上次题目</summary>' + renderSimpleMd(mastery.last) + '</details>' + renderSimpleMd(mastery.feedback) + '</div>';
  }
  if (mastery.source) {
    html += '<details><summary>最近错题</summary>' + renderSimpleMd(mastery.source) + '</details><div class="row" style="flex-wrap:wrap">错因 ' +
      '<select aria-label="错因">' + checkCauses.map(c => '<option' + (c === mastery.cause ? ' selected' : '') + '>' + c + '</option>').join('') +
      '</select>' + checkButton('correct','修正错因') + '</div>' + (mastery.detail ? '<div>' + esc(mastery.detail) + '</div>' : '');
  }
  if (recent.length) html += '<details><summary>最近 ' + recent.length + ' 项作答</summary>' + recent.map(r => {
    const head = heads.get(r.session);
    if (head && Array.isArray(r.shared)) {
      r = { ...r };
      for (const field of ['stem', 'answer']) if (r.shared.includes(field)) r[field] = head[field];
    }
    const key = esc((r.session || '') + ':' + (r.part || 1));
    let review = '<span>　复核状态：' + esc(r.review_state || '未复核') + '</span>';
    if (r.review_state === '争议中') review += '<div class="row" style="flex-wrap:wrap">' +
      checkButton('review','维持原判',key + '|uphold') + checkButton('review','改判通过',key + '|pass') +
      checkButton('review','改判未通过',key + '|fail') + checkButton('review','题目作废',key + '|void') + '</div>';
    else if (r.review_state !== '已作废') review += checkButton('dispute','冻结争议',key);
    return '<div><strong>' + esc(r.day) + '　' + checkModes[r.mode] + '　' + esc(r.point || '') + '　' +
      (r.passed ? '通过' : esc(r.excluded || r.cause)) + '</strong>' + review +
      (r.stem ? '<details><summary>题目与作答证据</summary><div>' + renderSimpleMd(r.stem) + '</div><div>' + esc(r.answer || '') + '</div></details>' : '') + '</div>';
  }).join('') + '</details>';
  return html;
}
async function runLessonCheck(m, action, value='') {
  if (action === 'review') {
    const [target, decision] = value.split('|');
    action = decision === 'pass' ? 'review_pass' : decision === 'fail' ? 'review_fail' : decision === 'void' ? 'void_question' : 'uphold';
    value = target + (decision === 'fail' ? '|待确认' : '');
  }
  if (immersiveMode !== m || m.busy || m.cameraBusy || m.imageReading) return;
  if ((action === 'start' && value === 'test') || action === 'cancelType') {
    m.chooseTest = action === 'start';
    renderImmersiveOverlay();
    document.querySelector(m.chooseTest ? '[data-check="type"]' : '[data-check="start"]')?.focus();
    return;
  }
  if (action === 'type') {
    m.chooseTest = false;
    action = 'start';
  }
  if (action === 'discard' && !m.abandoning) {
    m.abandoning = true;
    renderImmersiveOverlay();
    return;
  }
  m.abandoning = false;
  m.busy = true;
  m.error = '';
  m.status = ({start:'出题中…',submit:'批改中…',hint:'准备提示中…'})[action] || '保存中…';
  renderImmersiveOverlay();
  try {
    const r = await postAction({type:'lesson_check', subject:m.subject, module_id:m.moduleId, lesson_id:m.lessonId,
      action, value, ...(action === 'submit' && m.pendingImages?.length ? {image_data_url:m.pendingImages} : {}), rev:m.mastery.rev || 0});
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
  root.setAttribute('aria-label', '课时检验');
  document.querySelector('.app').inert = true;
  root.onkeydown = e => {
    if (e.key === 'Escape' && !e.isComposing) { e.preventDefault(); exit(); }
  };
  root.querySelectorAll('[data-check]').forEach(btn => {
    btn.onclick = () => {
      const action = btn.dataset.check;
      const value = action === 'correct' ? root.querySelector('select[aria-label="错因"]').value :
        action === 'hint' ? inpEl.value : btn.dataset.value;
      runLessonCheck(m, action, value);
    };
  });
  if (locked) root.querySelectorAll('button, textarea, select, input').forEach(el => el.disabled = true);
}
function openLessonCheck(subject, moduleId, lesson, startMode, explicitResume = null) {
  if (immersiveMode) return;
  immersiveMode = {kind:'check', subject, moduleId, lessonId:lesson.id, title:lesson.title,
    mastery:lesson.mastery || {}, ctrlEnterSend:true};
  const row = explicitResume || state.resume?.[subject];
  if (row?.kind === 'check' && row.module_id === moduleId && row.lesson_id === lesson.id &&
      row.id === String(immersiveMode.mastery.rev)) {
    Object.assign(immersiveMode, {draftText:row.draft, savedResumeDraft:row.draft, savedResumeId:row.id});
    resumeClock = Math.max(resumeClock, row.ts);
  }
  saveImmersiveResume(immersiveMode, true);
  renderImmersiveOverlay();
  if (!immersiveMode.mastery.active && Object.hasOwn(checkModes, startMode)) {
    document.querySelector('#immersiveOverlayRoot [data-check="start"][data-value="' + startMode + '"]')?.click();
  } else {
    (document.getElementById('imChatInput') || document.getElementById('btnImExit'))?.focus();
  }
}
""".replace('__CAUSES__', json.dumps(CAUSES, ensure_ascii=False))
