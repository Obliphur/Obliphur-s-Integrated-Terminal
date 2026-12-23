"""六科训练面板；已提交内容由课时存档维护，未提交内容仅在本次对话框内保留。"""
JS_LESSON_STUDIO = r"""
function openLessonStudio(subject, moduleId, lesson, initialSection) {
  const names = {teach:'反向授课', repair:'纠错挑战', prep:'前置补习'};
  if (['chinese','gaokao_english'].includes(subject)) names.writing = '多稿修改';
  let section = names[initialSection] ? initialSection : (names.writing ? 'writing' : 'teach');
  let studio = lesson.studio || {}, busy = false, confirming = false;
  const pending = {}, pendingImages = {};
  const dialog = document.createElement('dialog');
  dialog.className = 'lesson-check lesson-studio';
  dialog.setAttribute('aria-label', '学习工坊');
  document.body.appendChild(dialog);
  dialog.oncancel = e => { if (busy) e.preventDefault(); };
  dialog.onclose = () => dialog.remove();
  const _getImgs = (sec) => (pendingImages[sec] ||= []);
  const _refToUrl = (r) => {
    if (!r) return '';
    const withToken = (u) => {
      if (!u) return '';
      if (u.startsWith('data:') || u.startsWith('blob:') || u.startsWith('http://') || u.startsWith('https://')) return u;
      if (typeof TOKEN === 'undefined' || !TOKEN || u.includes('token=')) return u;
      return u + (u.includes('?') ? '&' : '?') + 'token=' + encodeURIComponent(TOKEN);
    };
    if (typeof r === 'string') {
      const s = r.trim();
      if (!s) return '';
      if (s.startsWith('data:') || s.startsWith('blob:') || s.startsWith('http://') || s.startsWith('https://') || s.startsWith('/')) {
        return withToken(s);
      }
      return withToken('/api/course_media/' + s + '?variant=thumb');
    }
    const u = r.thumb_url || r.orig_url || (r.sha256 ? ('/api/course_media/' + r.sha256 + '?variant=thumb') : (r.id ? ('/api/course_media/' + r.id + '?variant=thumb') : ''));
    return withToken(u);
  };
  const _renderRowImgs = (row) => {
    const refs = row && Array.isArray(row.image_refs) ? row.image_refs : [];
    if (!refs.length) return '';
    return '<div class="row" style="gap:6px;flex-wrap:wrap;margin:6px 0">' +
      refs.map((r, idx) => '<img src="' + esc(_refToUrl(r)) + '" alt="附图 ' + (idx + 1) + '" style="max-width:120px;max-height:90px;border-radius:6px;border:1px solid var(--border)" />').join('') +
      '</div>';
  };
  const _uploadFile = async (file) => {
    if (!file) throw new Error('未选择图片');
    if (file.size > 20 * 1024 * 1024) throw new Error('单张图片不能超过 20 MiB');
    const dataUrl = await new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onloadend = () => resolve(typeof reader.result === 'string' ? reader.result : '');
      reader.onerror = () => reject(new Error('图片读取失败'));
      reader.readAsDataURL(file);
    });
    if (!dataUrl) throw new Error('图片读取失败');
    try {
      const r = await postAction({ type: 'course_media_upload', data_url: dataUrl, meta: { name: String(file.name || '').slice(0, 80), size: file.size || 0, type: String(file.type || 'image/jpeg') } });
      if (r && r.ok && r.image_ref) {
        return { ref: r.image_ref, thumbUrl: _refToUrl(r.thumb_url || r.image_ref), dataUrl };
      }
    } catch (_) {}
    return { ref: null, thumbUrl: dataUrl, dataUrl };
  };
  const _addFiles = async (files) => {
    if (!files || !files.length || busy) return;
    busy = true;
    try {
      const list = _getImgs(section);
      const status = dialog.querySelector('[role=status]');
      if (status) status.textContent = '正在上传图片…';
      for (const f of files) {
        if (list.length >= 6) break;
        try { list.push(await _uploadFile(f)); } catch (err) { if (status) status.textContent = String((err && err.message) || err); }
      }
      // 上传期间禁止提交，顺手保留用户已经输入的字段，重绘不丢草稿。
      const snap = {};
      dialog.querySelectorAll('[data-field]').forEach(el => { snap[el.dataset.field] = el.value; });
      pending[section] = snap;
    } finally {
      busy = false;
      if (dialog.isConnected) draw();
    }
  };
  const _imgPickerHtml = () => {
    const imgs = _getImgs(section);
    return '<div class="studio-img-box" style="display:flex;flex-direction:column;gap:6px">' +
      (imgs.length
        ? '<div class="row" style="gap:6px;flex-wrap:wrap">' +
          imgs.map((it, i) =>
            '<div style="position:relative;display:inline-block">' +
              '<img src="' + esc(it.thumbUrl || it.dataUrl || '') + '" alt="待提交图片 ' + (i + 1) + '" style="width:72px;height:72px;object-fit:cover;border-radius:6px;border:1px solid var(--border)" />' +
              '<button type="button" class="btn btn-err" data-studio-rm-img="' + i + '" style="position:absolute;top:2px;right:2px;padding:0 5px;font-size:11px;line-height:1.4">×</button>' +
            '</div>'
          ).join('') + '</div>'
        : '') +
      '<div class="row" style="gap:6px;align-items:center">' +
        '<input type="file" multiple accept="image/*" data-studio-file="1" style="display:none" />' +
        '<button type="button" class="btn btn-sm" data-studio="pick-img">上传图片</button>' +
        '<span class="dim" style="font-size:12px">支持粘贴截图（Ctrl+V），最多 6 张</span>' +
      '</div>' +
    '</div>';
  };
  const button = (key, label, active=false) => '<button class="btn' + (active ? ' btn-primary' : '') + '" data-studio="' + key + '">' + label + '</button>';
  const quote = s => '<div class="studio-quote">' + esc(s) + '</div>';
  const history = (label, content) => '<details><summary>' + label + '</summary>' + content + '</details>';
  const input = (label, limit) => '<label>' + label + '<textarea data-field="text" maxlength="' + limit + '" rows="' + (limit > 3000 ? 10 : 4) + '"></textarea></label>' + _imgPickerHtml();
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
        html += rows.slice(0,-1).map((row,i) => history(label(i), _renderRowImgs(row) + quote(row.text) + renderSimpleMd(row.feedback))).join('');
        html += history(label(rows.length-1) + ' · 原文', _renderRowImgs(last) + quote(last.text)) +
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
          html += history('上次作答', (prep ? renderSimpleMd(current.previous) : '') + _renderRowImgs(current) + quote(current.text)) +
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
    const fileInp = dialog.querySelector('[data-studio-file]');
    if (fileInp) {
      fileInp.onchange = () => {
        const files = Array.from(fileInp.files || []);
        fileInp.value = '';
        _addFiles(files);
      };
    }
    dialog.scrollTop = 0;
  }
  dialog.addEventListener('paste', e => {
    if (busy) return;
    const items = (e.clipboardData && e.clipboardData.items) || [];
    const files = Array.from(items).filter(it => it.type && it.type.startsWith('image/')).map(it => it.getAsFile()).filter(Boolean);
    if (files.length) {
      e.preventDefault();
      _addFiles(files);
    }
  });
  dialog.onclick = async e => {
    const rmImgBtn = e.target.closest('[data-studio-rm-img]');
    if (rmImgBtn && !busy) {
      const idx = Number(rmImgBtn.dataset.studioRmImg);
      _getImgs(section).splice(idx, 1);
      draw();
      return;
    }
    const btn = e.target.closest('[data-studio]');
    if (!btn || busy) return;
    const action = btn.dataset.studio;
    if (action === 'close') { dialog.close(); return; }
    if (action === 'pick-img') {
      const fileInp = dialog.querySelector('[data-studio-file]');
      if (fileInp) fileInp.click();
      return;
    }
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
    const curImgs = _getImgs(section);
    if (action === 'submit') {
      if ((fields.topic != null && !fields.topic.trim()) || (!(fields.text || '').trim() && !curImgs.length)) {
        status.textContent = '请先填写内容或上传图片'; return;
      }
    }
    busy = true;
    const controls = dialog.querySelectorAll('button,textarea,select');
    controls.forEach(el => el.disabled = true);
    status.textContent = action === 'reset' ? '正在重置…' : '正在准备反馈…';
    try {
      const payload = {type:'lesson_studio',subject,module_id:moduleId,lesson_id:lesson.id,
        section, action, rev:studio.rev || 0, ...fields};
      if (action === 'submit' && curImgs.length) {
        const refs = curImgs.map(it => it.ref).filter(Boolean);
        if (refs.length) payload.image_refs = refs;
        const fallbackData = curImgs.find(it => !it.ref && it.dataUrl);
        if (fallbackData) payload.image_data_url = fallbackData.dataUrl;
      }
      const r = await postAction(payload);
      if (!dialog.isConnected) return;
      if (!r.ok) { status.textContent = r.error || '请重试'; return; }
      studio = r.studio;
      confirming = false;
      delete pending[section];
      delete pendingImages[section];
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
