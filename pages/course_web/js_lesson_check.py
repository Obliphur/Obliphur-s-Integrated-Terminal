"""课时检验使用单独的模态层，作答时不展示教师、板书或往次反馈。"""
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
function openLessonCheck(subject, moduleId, lesson, startMode) {
  let m = lesson.mastery || {}, busy = false, draft = '', answerImage = '', abandoning = false;
  const dialog = document.createElement('dialog');
  dialog.className = 'lesson-check';
  dialog.setAttribute('aria-label', '课时检验');
  document.body.appendChild(dialog);
  dialog.oncancel = e => { if (busy) e.preventDefault(); };
  dialog.onclose = () => dialog.remove();
  function button(action, text, value='', primary=false) {
    return '<button class="btn' + (primary ? ' btn-primary' : '') + '" data-check="' + action + '" data-value="' + value + '">' + text + '</button>';
  }
  function draw() {
    const a = m.active, recent = (m.history || []).slice().reverse();
    let html = '<div class="row"><strong style="flex:1">' + esc(lesson.title) + '</strong>' +
      '<span class="badge">' + masteryLevels[m.level || 0] + '</span>' + button('close','关闭') + '</div>';
    if (a) {
      html += '<strong>' + checkModes[a.mode] + (a.mode === 'practice' ? ' · L' + a.hints.length : ' · 无提示') + '</strong>' +
        '<div>' + renderSimpleMd(a.stem) + '</div>' + a.hints.map((h,i) => '<div class="card">L' + (i+1) + '　' + renderSimpleMd(h) + '</div>').join('') +
        '<textarea aria-label="答案与思路" rows="6" maxlength="8000" placeholder="写下答案和推理过程…"></textarea>' +
        '<div class="row"><input type="file" hidden accept="image/png,image/jpeg,image/webp,image/gif" data-check-image />' +
        button('attach',answerImage ? '更换图片' : '附作答图片') +
        (answerImage ? '<img alt="作答图片" style="max-width:150px;max-height:110px" data-preview>' + button('remove_image','移除图片') : '') +
        '</div><div class="row">' +
        button('submit','提交作答','',true);
      if (a.mode === 'practice' && a.hints.length < 5) {
        const n = a.hints.length;
        html += button('hint','L' + (n+1) + ' · ' + ['提醒条件','指出知识点','提示方法','关键步骤','完整解析'][n]);
      }
      html += button('discard','放弃本题') + '</div>';
    } else {
      html += '<div class="row">' + button('start','独立检验','test',true) + button('start','辅助练习','practice');
      if (m.source) html += button('start','错题变式','variant');
      if (checkDue(m)) html += button('start','延迟复验','review',true);
      html += '</div>';
      if (m.due) html += '<div>复验日期　' + esc(m.due) + (checkDue(m) ? ' · 已到期' : '') + '</div>';
      if (recent.length) {
        const last = recent[0];
        html += '<strong>' + checkModes[last.mode] + (last.passed ? ' · 通过' : ' · 待订正') + ' · L' + last.hint + '</strong>' +
          '<details><summary>上次题目</summary>' + renderSimpleMd(m.last) + '</details><div>' + renderSimpleMd(m.feedback) + '</div>';
      }
      if (m.source) {
        html += '<details><summary>最近错题</summary>' + renderSimpleMd(m.source) + '</details><div class="row">错因 ' +
          '<select aria-label="错因">' + checkCauses.map(c => '<option' + (c === m.cause ? ' selected' : '') + '>' + c + '</option>').join('') +
          '</select>' + button('correct','修正错因') + '</div>' + (m.detail ? '<div>' + esc(m.detail) + '</div>' : '');
      }
      if (recent.length) html += '<details><summary>最近 ' + recent.length + ' 次作答</summary>' + recent.map(r =>
        '<div>' + esc(r.day) + '　' + checkModes[r.mode] + '　L' + r.hint + '　' + (r.passed ? '通过' : esc(r.cause)) + '</div>').join('') + '</details>';
    }
    dialog.innerHTML = html + '<div role="status"></div>';
    const input = dialog.querySelector('textarea');
    if (a && answerImage) dialog.querySelector('[data-preview]').src = answerImage;
    if (input) { input.value = draft; input.focus(); }
  }
  function setBusy(value) {
    busy = value;
    dialog.querySelectorAll('button, input, textarea, select').forEach(el => el.disabled = value);
  }
  function attach(file) {
    if (!file || busy || !m.active) return;
    const status = dialog.querySelector('[role=status]');
    if (file.size > 4 * 1024 * 1024) { status.textContent = '作答图片不能超过 4 MiB'; return; }
    if (!['image/png','image/jpeg','image/webp','image/gif'].includes(file.type)) {
      status.textContent = '仅支持 PNG / JPG / WEBP / GIF 图片'; return;
    }
    setBusy(true);
    status.textContent = '正在读取图片…';
    const reader = new FileReader();
    reader.onloadend = () => {
      setBusy(false);
      if (!reader.result) { status.textContent = '图片读取失败'; return; }
      draft = dialog.querySelector('textarea').value;
      answerImage = reader.result;
      draw();
    };
    reader.readAsDataURL(file);
  }
  dialog.onchange = e => {
    if (!e.target.matches('[data-check-image]')) return;
    attach(e.target.files[0]);
    e.target.value = '';
  };
  dialog.onpaste = e => {
    const file = Array.from(e.clipboardData?.files || []).find(f => f.type.startsWith('image/'));
    if (file && m.active) { e.preventDefault(); attach(file); }
  };
  dialog.onclick = async e => {
    const btn = e.target.closest('[data-check]');
    if (!btn || busy) return;
    const action = btn.dataset.check;
    if (action === 'attach') { dialog.querySelector('[data-check-image]').click(); return; }
    if (action === 'close') { dialog.close(); return; }
    if (action === 'discard' && !abandoning) {
      abandoning = true;
      btn.textContent = '确认放弃';
      return;
    }
    abandoning = false;
    const input = dialog.querySelector('textarea');
    if (input) draft = input.value;
    if (action === 'remove_image') { answerImage = ''; draw(); return; }
    const status = dialog.querySelector('[role=status]');
    if (action === 'submit' && !draft.trim() && !answerImage) { status.textContent = '请填写答案或附上作答图片'; return; }
    const value = action === 'correct' ? dialog.querySelector('select').value :
      (action === 'submit' || action === 'hint' ? draft : btn.dataset.value);
    setBusy(true);
    status.textContent = ({start:'出题中…',submit:'批改中…',hint:'准备提示中…'})[action] || '保存中…';
    try {
      const r = await postAction({type:'lesson_check', subject, module_id:moduleId, lesson_id:lesson.id, action, value,
        ...(action === 'submit' && answerImage ? {image_data_url:answerImage} : {}), rev:m.rev || 0});
      if (!r.ok) { status.textContent = r.error || '请求失败'; return; }
      m = r.mastery;
      if (action !== 'hint') { draft = ''; answerImage = ''; }
      state[subject] = r[subject];
      renderMain();
      draw();
    } finally {
      setBusy(false);
    }
  };
  draw();
  dialog.showModal();
  if (!m.active && startMode && Object.hasOwn(checkModes, startMode)) {
    dialog.querySelector('[data-check="start"][data-value="' + startMode + '"]')?.click();
  }
}
""".replace('__CAUSES__', json.dumps(CAUSES, ensure_ascii=False))
