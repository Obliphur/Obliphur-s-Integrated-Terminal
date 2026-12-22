"""六科训练面板；已提交内容由课时存档维护，未提交内容仅在本次对话框内保留。"""
JS_LESSON_STUDIO = r"""
function openLessonStudio(subject, moduleId, lesson, initialSection) {
  const names = {teach:'反向授课', repair:'纠错挑战', prep:'前置补习'};
  if (['chinese','gaokao_english'].includes(subject)) names.writing = '多稿修改';
  let section = names[initialSection] ? initialSection : (names.writing ? 'writing' : 'teach');
  let studio = lesson.studio || {}, busy = false, confirming = false;
  const pending = {};
  const dialog = document.createElement('dialog');
  dialog.className = 'lesson-check lesson-studio';
  dialog.setAttribute('aria-label', '学习工坊');
  document.body.appendChild(dialog);
  dialog.oncancel = e => { if (busy) e.preventDefault(); };
  dialog.onclose = () => dialog.remove();
  const button = (key, label, active=false) => '<button class="btn' + (active ? ' btn-primary' : '') + '" data-studio="' + key + '">' + label + '</button>';
  const quote = s => '<div class="studio-quote">' + esc(s) + '</div>';
  const history = (label, content) => '<details><summary>' + label + '</summary>' + content + '</details>';
  const input = (label, limit) => '<label>' + label + '<textarea data-field="text" maxlength="' + limit + '" rows="' + (limit > 3000 ? 10 : 4) + '"></textarea></label>';
  function draw() {
    const current = studio[section] || {};
    let html = '<div class="row"><strong style="flex:1">' + esc(lesson.title) + '</strong>' + button('close','关闭') + '</div>' +
      '<div class="row">' + Object.keys(names).map(k => button(k, names[k], section === k)).join('') + '</div>';
    let submit = '', start = '', initial = '';
    if (section === 'writing' || section === 'teach') {
      const writing = section === 'writing';
      const rows = current.drafts || current.turns || [];
      const last = rows[rows.length-1];
      const label = i => '第 ' + (i+1) + (writing ? ' 稿' : ' 轮');
      if (writing) {
        html += current.topic ? history('写作题目',quote(current.topic)) :
          '<label>题目与写作要求<textarea data-field="topic" rows="2" maxlength="1000"></textarea></label>';
      } else if (!last) html += '<strong>这节课你来讲，我来听。</strong>' + quote(lesson.goal || lesson.title);
      if (last) {
        html += rows.slice(0,-1).map((row,i) => history(label(i), quote(row.text) + renderSimpleMd(row.feedback))).join('');
        html += history(label(rows.length-1) + ' · 原文', quote(last.text)) +
          '<div class="card">' + renderSimpleMd(last.feedback) + '</div>';
        if (writing) initial = last.text;
      }
      if (rows.length < (writing ? 5 : 6)) {
        html += input(writing ? label(rows.length) + ' / 5' : label(rows.length) + ' / 6 · 你的讲解', writing ? 6000 : 3000);
        submit = writing ? (last ? '对比上一稿' : '提交初稿') : '听听学生怎么说';
      } else html += '<strong>本次' + names[section] + '已结束</strong>';
    } else {
      const prep = section === 'prep';
      if (!studio[section]) {
        if (prep) {
          html += '<label>先测哪一个前置点？<select data-field="focus">' + (lesson.prep_options || []).map(s =>
            '<option>' + esc(s) + '</option>').join('') + '<option value="">由 AI 选择</option></select></label>';
          start = '开始诊断';
        } else {
          html += '<strong>找出解答中最先出错的一步，说明理由，再改正它。</strong>';
          start = '生成含错解答';
        }
      } else {
        if (prep) html += '<strong>' + esc(current.focus) + '</strong>' +
          (current.outcome ? '<div>诊断结论　' + esc(({confirmed:'确认候选错因',ruled_out:'排除候选错因',inconclusive:'证据不足'})[current.outcome] || '待确认') + '</div>' : '');
        if (current.feedback) {
          html += history('上次作答', (prep ? renderSimpleMd(current.previous) : '') + quote(current.text)) +
            '<strong>' + (current.passed ? '通过' : (prep ? '补习' : '再试一次')) + '</strong><div>' + renderSimpleMd(current.feedback) + '</div>';
        }
        if (!current.passed) {
          html += '<div class="card">' + renderSimpleMd(current.question) + '</div>' + input(prep ? '答案与思路' : '错在哪里？怎样改？', 3000);
          submit = prep ? (current.feedback ? '提交复测' : '提交诊断') : '提交纠错';
        } else if (!prep) html += history('回看含错解答',renderSimpleMd(current.question));
      }
    }
    html += '<div class="row">' + (submit ? button('submit',submit,true) : '') + (start ? button('start',start,true) : '') +
      (studio[section] ? button('reset','重新开始') : '') + '</div><div role="status"></div>';
    dialog.innerHTML = html;
    dialog.querySelectorAll('[data-field]').forEach(el => {
      const key = el.dataset.field;
      el.value = pending[section]?.[key] ?? (key === 'text' ? initial : el.value);
    });
    dialog.scrollTop = 0;
  }
  dialog.onclick = async e => {
    const btn = e.target.closest('[data-studio]');
    if (!btn || busy) return;
    const action = btn.dataset.studio;
    if (action === 'close') { dialog.close(); return; }
    const fields = {};
    dialog.querySelectorAll('[data-field]').forEach(el => { fields[el.dataset.field] = el.value; });
    pending[section] = fields;
    if (names[action]) { section = action; confirming = false; draw(); return; }
    const status = dialog.querySelector('[role=status]');
    if (action === 'cancelReset') { confirming = false; draw(); return; }
    if (action === 'reset' && !confirming) {
      confirming = true;
      btn.textContent = '确认清除本节「' + names[section] + '」记录';
      if (!dialog.querySelector('[data-studio="cancelReset"]')) {
        const cancelBtn = document.createElement('button');
        cancelBtn.className = 'btn';
        cancelBtn.type = 'button';
        cancelBtn.dataset.studio = 'cancelReset';
        cancelBtn.textContent = '取消';
        btn.parentNode.insertBefore(cancelBtn, btn.nextSibling);
      }
      return;
    }
    if (action === 'submit') { confirming = false; }
    if (action === 'submit' && (!fields.text.trim() || (fields.topic != null && !fields.topic.trim()))) {
      status.textContent = '请先填写完整'; return;
    }
    busy = true;
    const controls = dialog.querySelectorAll('button,textarea,select');
    controls.forEach(el => el.disabled = true);
    status.textContent = action === 'reset' ? '正在重置…' : '正在准备反馈…';
    try {
      const r = await postAction({type:'lesson_studio',subject,module_id:moduleId,lesson_id:lesson.id,
        section, action, rev:studio.rev || 0, ...fields});
      if (!r.ok) { status.textContent = r.error || '请重试'; return; }
      studio = r.studio;
      confirming = false;
      delete pending[section];
      state[subject] = r[subject];
      renderMain();
      draw();
    } finally {
      busy = false;
      controls.forEach(el => el.disabled = false);
    }
  };
  draw();
  dialog.showModal();
}
"""
