# -*- coding: utf-8 -*-
"""长期课程统一主教师、教师风格、模型配置与课程模块管理视图。"""

JS_TEACHER = r"""// ---- OEP 风格统一主教师、教师风格、模型配置、OEP 衍生模块与新科目视图 ----

function _courseLabelById(cid) {
  const cat = (state && state.courses_catalog) || [];
  const hit = cat.find(x => x.id === cid);
  return hit ? hit.name : cid;
}

let _lastTeacherCourse = '';
let teacherSending = null;

function _teacherScrollContainer() {
  return $('teacherMessages');
}

function _teacherDistFromBottom() {
  const sc = _teacherScrollContainer();
  if (!sc) return 0;
  return Math.max(0, sc.scrollHeight - sc.clientHeight - sc.scrollTop);
}

function _ensureTeacherScrollFab() {
  let btn = document.getElementById('teacherScrollBottomBtn');
  if (btn) return btn;
  const host = $('teacherThread');
  if (!host) return null;
  btn = document.createElement('button');
  btn.id = 'teacherScrollBottomBtn';
  btn.type = 'button';
  btn.className = 'teacher-scroll-fab';
  btn.setAttribute('aria-label', '快速回到底部');
  btn.innerHTML =
    '<span class="teacher-scroll-dot"></span>' +
    '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
      '<path d="M12 5v14"/><path d="m19 12-7 7-7-7"/>' +
    '</svg>' +
    '<span id="teacherScrollBottomLabel">回到底部</span>';
  btn.onclick = () => {
    const sc = _teacherScrollContainer();
    if (sc) sc.scrollTo({ top: sc.scrollHeight, behavior: 'smooth' });
    teacherScrollUnread = false;
    _syncTeacherScrollFab(true);
  };
  host.appendChild(btn);
  _teacherScrollContainer().onscroll = () => _syncTeacherScrollFab(true);
  return btn;
}

function _syncTeacherScrollFab(active) {
  const btn = active ? _ensureTeacherScrollFab() : document.getElementById('teacherScrollBottomBtn');
  if (!btn) return;
  if (!active) {
    teacherScrollUnread = false;
    btn.classList.remove('is-visible', 'has-unread');
    return;
  }
  const dist = _teacherDistFromBottom();
  if (dist <= 120) {
    teacherScrollUnread = false;
    btn.classList.remove('is-visible', 'has-unread');
  } else {
    btn.classList.add('is-visible');
    btn.classList.toggle('has-unread', !!teacherScrollUnread);
    const lbl = document.getElementById('teacherScrollBottomLabel');
    if (lbl) lbl.textContent = teacherScrollUnread ? '有新回复 · 回到底部' : '回到底部';
  }
}

function _scrollTeacherToBottom(force) {
  const sc = _teacherScrollContainer();
  if (!sc) return;
  if (force || _teacherDistFromBottom() <= 160) {
    requestAnimationFrame(() => sc.scrollTo({ top: sc.scrollHeight, behavior: 'smooth' }));
    teacherScrollUnread = false;
  } else {
    teacherScrollUnread = true;
  }
  _syncTeacherScrollFab(true);
}

function _teacherExchangeImgsHtml(ex) {
  const refs = Array.isArray(ex && ex.image_refs) ? ex.image_refs : [];
  const items = [];
  refs.forEach((ref, idx) => {
    const sha = String((ref && (ref.sha256 || ref.id)) || (typeof ref === 'string' ? ref : '')).trim();
    const rawThumb = (ref && typeof ref === 'object' && (ref.thumb_url || ref.orig_url))
      || (sha ? ('/api/course_media/' + sha + '?variant=thumb') : '');
    const rawOrig = (ref && typeof ref === 'object' && (ref.orig_url || ref.thumb_url))
      || (sha ? ('/api/course_media/' + sha + '?variant=orig') : rawThumb);
    if (!rawThumb) return;
    const src = typeof _mediaUrlWithToken === 'function' ? _mediaUrlWithToken(rawThumb) : rawThumb;
    const zoom = typeof _mediaUrlWithToken === 'function' ? _mediaUrlWithToken(rawOrig) : rawOrig;
    items.push('<img src="' + esc(src) + '" data-ac-zoom="' + esc(zoom) + '" alt="附件 ' + (idx + 1) + '" />');
  });
  if (!items.length && ex && ex.image) {
    items.push('<img src="' + esc(ex.image) + '" data-ac-zoom="' + esc(ex.image) + '" alt="附件" />');
  }
  return items.length ? ('<div class="exchange-user-imgs">' + items.join('') + '</div>') : '';
}

function renderTeacherView(main, scopedCourse) {
  let area = $('teacherOverlay');
  if (!area) {
    main.replaceChildren();
    area = document.createElement('div');
    area.id = 'teacherOverlay';
    area.className = 'immersive-overlay';
    document.body.appendChild(area);
    document.querySelector('.app').inert = true;
    parent.postMessage({type:'course_focus', active:true}, '*');
  }
  const old = _teacherScrollContainer();
  const top = old && old.scrollTop;
  const follow = !old || _teacherDistFromBottom() <= 160;
  const contextOpen = $('teacherContext') && !$('teacherContext').hidden;
  const ctx = (state && state.ai_context) || {};
  const activeCourse = scopedCourse || (state && state.active_course) || 'music';
  if (teacherAttachedCourse && teacherAttachedCourse !== activeCourse) {
    _clearTeacherAttachedContext();
  }
  if (_lastTeacherCourse && _lastTeacherCourse !== activeCourse) {
    clearFormDrafts(['teacherSearchInput', 'newLiveMemInput', 'ctxRatioPct']);
    teacherSearchHits = null;
    teacherSearchQuery = '';
    teacherPendingImages = [];
    teacherScrollUnread = false;
  }
  _lastTeacherCourse = activeCourse;
  const allEx = ctx.exchanges || [];
  const shown = allEx.filter(e => !activeCourse || e.course === activeCourse);
  const mems = ctx.live_memories || [];

  const draftKey = 'teacherPrompt:' + activeCourse;
  let html = '<div class="immersive-header"><strong>教师对话 · ' + esc(_courseLabelById(activeCourse)) +
    '</strong><div class="spacer"></div>' +
    '<button class="btn btn-sm" id="btnToggleContext" aria-controls="teacherContext">上下文 ' + (ctx.usage_pct || 0) + '%</button>' +
    '<button class="btn btn-sm" id="btnExitTeacherToCourse">返回课程</button></div>';
  if (pausedWorkspace) {
    html += '<div class="gk-notice-strip is-due"><span>已暂存刚才的练习与草稿</span>' +
      '<button class="btn btn-sm btn-primary" id="btnResumePausedWs">返回继续练习</button></div>';
  }
  if (teacherAttachedContext || teacherAttachedQuestionRefs.length) {
    const qThumbs = teacherAttachedQuestionRefs.map((ref, idx) => {
      const sha = String((ref && (ref.sha256 || ref.id)) || '').trim();
      const rawUrl = (ref && (ref.thumb_url || ref.orig_url)) || (sha ? ('/api/course_media/' + sha + '?variant=thumb') : '');
      const fullUrl = (ref && (ref.orig_url || ref.thumb_url)) || rawUrl;
      if (!rawUrl) return '';
      const src = typeof _mediaUrlWithToken === 'function' ? _mediaUrlWithToken(rawUrl) : rawUrl;
      const zoom = typeof _mediaUrlWithToken === 'function' ? _mediaUrlWithToken(fullUrl) : fullUrl;
      return '<img src="' + esc(src) + '" data-ac-zoom="' + esc(zoom) + '" alt="题目配图 ' + (idx + 1) + '" style="height:40px;width:auto;border-radius:4px;border:1px solid var(--border);cursor:zoom-in;background:#fff" />';
    }).filter(Boolean).join('');
    html += '<div class="gk-notice-strip is-due" style="flex-wrap:wrap;gap:8px"><span>已关联当前题目上下文' +
      (teacherAttachedQuestionRefs.length ? ('（含配图 ' + teacherAttachedQuestionRefs.length + ' 张）') : '') +
      '</span>' + qThumbs +
      '<button class="btn btn-sm" id="btnClearAttachedCtx">清除关联</button></div>';
  }
  if (teacherError) html += '<div class="err-banner">' + esc(teacherError) + '</div>';
  if (teacherStatus) html += '<div class="ok-banner">' + esc(teacherStatus) + '</div>';

  html += '<section class="im-options" id="teacherContext"' + (contextOpen ? '' : ' hidden') + '>' +
    '<div class="gk-details-body" style="gap:10px;padding-top:6px">' +
      '<div class="gk-ctrl-group">' +
        '<label style="display:inline-flex;align-items:center;gap:6px;cursor:pointer"><input type="checkbox" id="ctxAutoCompress" ' + (ctx.auto_compress !== false ? 'checked' : '') + ' /> 自动压缩</label>' +
        '<span class="dim">触发线</span>' +
        '<input class="input" id="ctxRatioPct" type="number" min="20" max="95" value="' + (ctx.compress_ratio_pct || 75) + '" style="width:72px" />' +
        '<span class="dim">%</span>' +
        '<button class="btn btn-sm" id="btnSaveCtxCfg">保存</button>' +
        '<button class="btn btn-sm btn-primary" id="btnManualCompress">手动压缩</button>' +
      '</div>' +
      (ctx.summary ? '<div class="gk-wb-item"><strong>历史摘要</strong><pre class="report-pre" style="margin:0">' + esc(ctx.summary) + '</pre></div>' : '<div class="dim">尚无压缩摘要</div>') +
      '<div style="display:flex;flex-direction:column;gap:6px">' +
        '<strong>实时记忆</strong>' +
        (mems.length ? mems.map(m =>
          '<div class="gk-notice-strip"><span><span class="badge">#' + m.id + '</span> ' + esc(m.body) + '</span>' +
          '<button class="btn btn-sm btn-ghost" data-del-mem="' + m.id + '">移除</button></div>'
        ).join('') : '<div class="dim">暂无实时记忆</div>') +
        '<div class="gk-ctrl-group">' +
          '<input class="input" id="newLiveMemInput" placeholder="新增实时记忆…" style="flex:1;min-width:180px" />' +
          '<button class="btn btn-sm" id="btnAddLiveMem">添加</button>' +
        '</div>' +
      '</div>' +
    '</div></section>';

  // 对话记录区（按当前学科教师隔离）
  const displayList = teacherSearchHits !== null ? teacherSearchHits : shown;
  html += '<div class="immersive-stack"><div class="im-chat-col" style="flex:1">' +
    '<div class="row teacher-search">' +
    '<input class="input" id="teacherSearchInput" value="' + esc(teacherSearchQuery) + '" placeholder="搜索关键词…" style="width:168px;padding:4px 8px;font-size:12.5px" />' +
    '<button class="btn btn-sm" id="btnSearchExchanges">检索</button>' +
    (teacherSearchHits !== null ? '<button class="btn btn-sm btn-ghost" id="btnClearSearch">清除</button>' : '') +
    '<span class="dim">' + displayList.length + ' 轮</span></div>' +
    '<div id="teacherThread"><div class="im-messages" id="teacherMessages">';
  if (!displayList.length && !teacherSending) {
    html += '<div class="gk-empty">' + (teacherSearchHits !== null ? '未找到匹配的历史对话' : '上传题目，或和老师聊聊') + '</div>';
  }
  const studentBubble = ex => '<div class="im-bubble user"><div style="white-space:pre-wrap">' +
    esc(ex.prompt || '') + '</div>' + _teacherExchangeImgsHtml(ex) + '</div>';
  displayList.forEach(ex => {
    html += studentBubble(ex) + '<div class="im-bubble ai"><div class="exchange-meta">' +
      '<span>' + esc(ex.created_at || '') + '</span><div class="spacer"></div>' +
      '<button class="btn btn-sm btn-ghost" data-save-ex-mem="' + ex.id + '">存为记忆</button></div>' +
      '<div class="teacher-reply"></div></div>';
  });
  if (teacherSending?.course === activeCourse && teacherSearchHits === null) {
    html += studentBubble(teacherSending) + '<div class="im-bubble ai">老师正在思考…</div>';
  }
  html += '</div></div>';
  const pendingThumbs = teacherPendingImages.map((img, idx) =>
    '<div class="teacher-img-chip">' +
      '<img src="' + esc(img.thumbUrl || img.dataUrl) + '" data-ac-zoom="' + esc(img.origUrl || img.dataUrl) + '" alt="待发送图片 ' + (idx + 1) + '" />' +
      '<button type="button" class="teacher-img-del" data-teacher-del-img="' + idx + '" title="移除图片">×</button>' +
    '</div>'
  ).join('');
  html += '<div class="teacher-composer" id="teacherComposerBox">' +
    (pendingThumbs ? '<div class="teacher-img-strip">' + pendingThumbs + '</div>' : '') +
    '<textarea class="textarea" id="teacherPromptInput" data-draft-key="' + esc(draftKey) + '" rows="2" placeholder="说点什么，或粘贴、拖入题目图片…（Ctrl+Enter 发送）"></textarea>' +
    '<div class="row" style="gap:8px;flex-wrap:wrap">' +
      '<input type="file" id="teacherImgInput" accept="image/png,image/jpeg,image/webp,image/gif,image/bmp" multiple hidden />' +
      '<button type="button" class="btn btn-sm" id="btnTeacherAddImg"' + (teacherUploading || teacherBusy || teacherPendingImages.length >= 6 ? ' disabled' : '') + '>' +
        (teacherUploading ? '上传中…' : ('上传图片' + (teacherPendingImages.length ? (' (' + teacherPendingImages.length + '/6)') : ''))) +
      '</button>' +
      (teacherPendingImages.length ? '<button type="button" class="btn btn-sm btn-ghost" id="btnTeacherClearImg">清空图片</button>' : '') +
      '<div class="spacer"></div>' +
      '<button class="btn btn-primary" id="btnSendTeacher" ' + ((teacherBusy || teacherUploading) ? 'disabled' : '') + '>' +
      (teacherBusy ? '思考中…' : '发送') + '</button>' +
    '</div></div></div></div>';

  area.innerHTML = html;
  const panel = $('teacherContext');
  const toggle = $('btnToggleContext');
  toggle.setAttribute('aria-expanded', String(!panel.hidden));
  toggle.onclick = () => {
    panel.hidden = !panel.hidden;
    toggle.setAttribute('aria-expanded', String(!panel.hidden));
  };
  $('teacherPromptInput').disabled = teacherBusy;
  restoreFormDrafts(area);
  _syncTeacherScrollFab(true);
  area.querySelectorAll('.teacher-reply').forEach((node,i) => {
    OitVisual.message(node, displayList[i].reply || '', (parent,text) =>
      parent.insertAdjacentHTML('beforeend', renderSimpleMd(text)));
  });

  const messages = _teacherScrollContainer();
  messages.scrollTop = follow ? messages.scrollHeight : top;
  _syncTeacherScrollFab(true);
  area.querySelectorAll('[data-ac-zoom]').forEach(img => {
    img.onclick = () => {
      if (typeof _openQuickZoom === 'function') _openQuickZoom(img.getAttribute('data-ac-zoom'));
    };
  });
  if ($('btnExitTeacherToCourse')) {
    $('btnExitTeacherToCourse').onclick = () => {
      currentView = 'course';
      currentTab = 'today';
      _clearTeacherAttachedContext();
      document.querySelectorAll('#navTabs .tab').forEach(b => b.classList.toggle('active', b.getAttribute('data-tab') === 'today'));
      renderTopMidi();
      renderMain();
    };
  }
  if ($('btnResumePausedWs')) {
    $('btnResumePausedWs').onclick = () => {
      workspace = pausedWorkspace;
      pausedWorkspace = null;
      currentView = 'course';
      currentTab = 'today';
      document.querySelectorAll('#navTabs .tab').forEach(b => b.classList.toggle('active', b.getAttribute('data-tab') === 'today'));
      renderTopMidi();
      renderMain();
    };
  }
  if ($('btnClearAttachedCtx')) {
    $('btnClearAttachedCtx').onclick = () => {
      _clearTeacherAttachedContext();
      renderMain();
    };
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
    const btn = $('btnManualCompress');
    if (btn && btn.disabled) return;
    if (btn) { btn.disabled = true; btn.textContent = '压缩中…'; }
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
    if (r && r.ok) { clearFormDrafts('newLiveMemInput'); await fetchState(); }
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
    $('btnClearSearch').onclick = () => { teacherSearchQuery = ''; teacherSearchHits = null; clearFormDrafts('teacherSearchInput'); renderMain(); };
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
  const addTeacherFiles = async (fileList) => {
    if (teacherBusy || teacherUploading) return;
    const files = Array.from(fileList || []).filter(f => f && String(f.type || '').startsWith('image/'));
    if (!files.length) return;
    const remain = 6 - teacherPendingImages.length;
    if (remain <= 0) { teacherError = '单次提问最多附带 6 张图片。'; renderMain(); return; }
    teacherError = '';
    teacherUploading = true;
    renderMain();
    try {
      for (const f of files.slice(0, remain)) {
        const up = await _uploadMediaFile(f);
        if (state.active_course !== activeCourse) return;
        teacherPendingImages.push(up);
      }
      if (files.length > remain) teacherError = '最多附带 6 张图片，已保留前 6 张。';
    } catch (err) {
      teacherError = (err && err.message) || '图片上传失败';
    } finally {
      teacherUploading = false;
      renderMain();
    }
  };
  if ($('btnTeacherAddImg') && $('teacherImgInput')) {
    $('btnTeacherAddImg').onclick = () => $('teacherImgInput').click();
    $('teacherImgInput').onchange = () => {
      const files = Array.from($('teacherImgInput').files);
      $('teacherImgInput').value = '';
      addTeacherFiles(files);
    };
  }
  if ($('btnTeacherClearImg')) {
    $('btnTeacherClearImg').onclick = () => {
      teacherPendingImages = [];
      renderMain();
    };
  }
  area.querySelectorAll('[data-teacher-del-img]').forEach(btn => {
    btn.onclick = () => {
      const idx = Number(btn.getAttribute('data-teacher-del-img'));
      if (!isNaN(idx)) teacherPendingImages.splice(idx, 1);
      renderMain();
    };
  });
  const composerBox = area;
  if (composerBox) {
    composerBox.ondragover = (e) => { e.preventDefault(); composerBox.classList.add('is-dragover'); };
    composerBox.ondragleave = () => composerBox.classList.remove('is-dragover');
    composerBox.ondrop = (e) => {
      e.preventDefault();
      composerBox.classList.remove('is-dragover');
      if (e.dataTransfer && e.dataTransfer.files) addTeacherFiles(e.dataTransfer.files);
    };
  }
  const promptEl = $('teacherPromptInput');
  if (promptEl) {
    promptEl.onpaste = (e) => {
      const items = (e.clipboardData && e.clipboardData.items) || [];
      const imgs = [];
      for (const it of items) {
        if (it.kind === 'file' && String(it.type || '').startsWith('image/')) {
          const f = it.getAsFile();
          if (f) imgs.push(f);
        }
      }
      if (imgs.length) { e.preventDefault(); addTeacherFiles(imgs); }
    };
    promptEl.onkeydown = (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key === 'Enter' && $('btnSendTeacher') && !$('btnSendTeacher').disabled) {
        e.preventDefault();
        $('btnSendTeacher').click();
      }
    };
  }

  $('btnSendTeacher').onclick = async () => {
    const prompt = ($('teacherPromptInput').value || '').trim();
    if ((!prompt && !teacherPendingImages.length) || teacherBusy || teacherUploading) return;

    const sentImgs = teacherPendingImages.slice();
    const sendRefs = sentImgs.map(x => x.ref).filter(Boolean);
    const sendFallbackUrls = sentImgs.filter(x => !x.ref && x.dataUrl).map(x => x.dataUrl);
    teacherSending = {course: activeCourse, prompt, image_refs: sentImgs.map(x => x.ref || {thumb_url:x.dataUrl})};
    teacherSearchQuery = '';
    teacherSearchHits = null;
    clearFormDrafts([draftKey, 'teacherSearchInput']);
    teacherPendingImages = [];
    teacherBusy = true; teacherError = ''; teacherStatus = '';
    const attached = teacherAttachedContext;
    const attachedExId = teacherAttachedExerciseId;
    const attachedModId = teacherAttachedModuleId;
    const attachedQRefs = teacherAttachedQuestionRefs.slice();
    const attachedCourse = teacherAttachedCourse;
    teacherAttachedContext = '';
    teacherAttachedExerciseId = '';
    teacherAttachedModuleId = '';
    teacherAttachedQuestionRefs = [];
    teacherAttachedCourse = '';
    renderMain();
    _scrollTeacherToBottom(true);
    const r = await postAction({
      type: 'ai_teacher_ask',
      course: activeCourse,
      prompt,
      unit_info: attached,
      unit: attachedModId,
      exercise_id: attachedExId,
      question_image_refs: attachedQRefs,
      image_refs: sendRefs,
      image: sendFallbackUrls,
    });
    if (!r || !r.ok) {
      teacherBusy = false;
      teacherSending = null;
      formDrafts[draftKey] = prompt;
      if (state.active_course !== activeCourse) { renderMain(); return; }
      teacherPendingImages = sentImgs;
      teacherAttachedContext = attached;
      teacherAttachedExerciseId = attachedExId;
      teacherAttachedModuleId = attachedModId;
      teacherAttachedQuestionRefs = attachedQRefs;
      teacherAttachedCourse = attachedCourse;
      teacherError = (r && r.error) || '提问失败';
      renderMain();
      const inp = $('teacherPromptInput');
      if (inp && !inp.value) inp.value = prompt;
      return;
    }
    const jid = r.job_id;
    const finish = async (res) => {
      teacherBusy = false;
      teacherSending = null;
      if (res && res.status === 'error') {
        teacherError = res.error || '模型调用失败';
        formDrafts[draftKey] = prompt;
        if (state.active_course === activeCourse) teacherPendingImages = sentImgs;
      }
      await fetchState();
      if (currentView === 'course' && currentTab === 'teacher') {
        _scrollTeacherToBottom(false);
      }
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
    '<div class="card-title">主教师风格预设</div>' +
    '<div class="dim">选择通用授课预设（部分预设为各科配备了固定的专属风格基线）；下方的补充框可用于给出微调建议。</div>' +
    presetHtml +
    '<div class="card-title" style="margin-top:12px">' + (isLockedPreset ? '补充建议与微调（按学科可选）' : '主教师风格（按学科单独配置）') + '</div>' +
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
  const defaultRoleLabels = {
    teacher: '主教师（负责讲授、批改与答疑）',
    generator: '出题模型（独立负责出题与知识索引）',
    verifier: '检验模型（完整解题、生成解析并修正题目，可选）',
    evaluator: '过程评估',
    compressor: '记忆压缩',
    vision_reader: '视觉读图（转写手写稿）',
    image_generator: '生图模型（题目配图，可选）',
  };
  const roleLabels = Object.assign({}, defaultRoleLabels, cfg.role_labels || {});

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
    const emptyLabel = rk === 'image_generator'
      ? '不启用（仅用内置图表与 SVG）'
      : (rk === 'verifier'
        ? '不设置（跳过题目检验，解析由出题模型生成）'
        : (mainProf ? ('跟随 OIT 默认（' + esc(mainProf.label) + '）') : '跟随 OIT 默认'));
    html += '<div><div class="dim">' + esc(roleLabels[rk]) + '</div>' +
      '<select class="select" data-assign-role="' + esc(rk) + '" style="width:100%" ' + (!profiles.length ? 'disabled' : '') + '>' +
      '<option value="">' + emptyLabel + '</option>' +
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
  const adaptiveOn = !(state && state.adaptive_teaching === false);
  let html = '<div class="card">' +
    '<div class="card-title">学习与配置</div>' +
    '<div class="row" style="padding:8px 0">' +
      '<div style="flex:1;min-width:200px"><strong>自适应教学</strong></div>' +
      '<label style="display:inline-flex;align-items:center;gap:6px;cursor:pointer">' +
        '<input type="checkbox" id="chkAdaptiveTeaching" ' + (adaptiveOn ? 'checked' : '') + ' />' +
        '<span>' + (adaptiveOn ? '已开启' : '已关闭') + '</span>' +
      '</label>' +
    '</div>' +
  '</div>' +
  '<div class="card">' +
    '<div class="card-title">课程管理</div>' +
    '<div class="dim">统一管理左侧「课程目录」中显示的全部学科；所有学科共享同一主教师、模型配置与跨学科上下文。</div>' +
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

  const chkAdaptive = document.getElementById('chkAdaptiveTeaching');
  if (chkAdaptive) {
    chkAdaptive.onchange = async () => {
      const r = await postAction({ type: 'set_adaptive_teaching', enabled: chkAdaptive.checked });
      if (r && r.ok) {
        oepStatusMsg = r.adaptive_teaching ? '自适应教学已开启。' : '自适应教学已关闭。';
      } else {
        oepStatusMsg = (r && r.error) || '更新失败';
      }
      await fetchState();
    };
  }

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

"""
