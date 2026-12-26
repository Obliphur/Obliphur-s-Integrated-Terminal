# -*- coding: utf-8 -*-
"""长期课程高考六科连续微课轨道、断点续学与沉浸开课逻辑。"""

JS_LESSON_TRACK = r"""const _LESSON_LABEL_MAP = {
  oep: '高考数学',
  physics: '高考物理',
  chinese: '高考语文',
  chemistry: '高考化学',
  biology: '高考生物',
  gaokao_english: '高考英语',
};

function _lessonKindLabel(kind) {
  if (kind === 'memory') return '必背';
  if (kind === 'technique') return '模型/技巧';
  return '概念';
}

function _buildLessonRefMarkdown(curMod, lesson, lessons, prevLesson) {
  const parts = [];
  parts.push('**所属模块**：' + (curMod.id || '') + ' ' + (curMod.name || ''));
  if (curMod.scope) parts.push('**考查范围**：' + curMod.scope);
  parts.push('**本节定位**：第 ' + (lesson.index || 1) + ' / ' + (lesson.total || lessons.length || 1) + ' 节 · [' + _lessonKindLabel(lesson.kind) + '] ' + (lesson.title || ''));
  if (lesson.goal) parts.push('**学习目标**：' + lesson.goal);
  if (lesson.summary && lesson.summary !== lesson.title) parts.push('**本节核心内容**：\n' + lesson.summary);
  if (lesson.pitfall) parts.push('**高频易错边界**：' + lesson.pitfall);
  if (prevLesson) {
    parts.push('**上一节衔接**：第 ' + prevLesson.index + ' 节《' + prevLesson.title + '》' + (prevLesson.note ? ('\n' + prevLesson.note) : ''));
  }
  return parts.join('\n\n');
}

let _openLessonSeq = 0;
let lessonTrackError = '';
async function openImmersiveLesson(subjectKey, moduleId, lessonId, opts) {
  const seq = ++_openLessonSeq;
  const options = opts || {};
  const sub = (state && state[subjectKey]) || {};
  const modules = sub.modules || [];
  const modId = moduleId || sub.selected_module || sub.active_module_id || '';
  const curMod = options.curMod || sub.active_module || modules.find(x => x.id === modId) || { id: modId, name: modId, scope: '' };
  let track = sub.course_track || {};
  let lessons = Array.isArray(track.lessons) ? track.lessons : [];
  let targetId = lessonId || track.next_lesson_id || track.current_lesson_id || (lessons[0] && lessons[0].id) || '';
  if (!targetId) return;

  lessonTrackError = '';
  try {
    const r = await postAction({ type: 'lesson_start', subject: subjectKey, module_id: modId, lesson_id: targetId });
    if (seq !== _openLessonSeq) return;
    if (!r || !r.ok) {
      const msg = (r && r.error) || '课时已更新，请刷新课程状态后重试。';
      lessonTrackError = msg;
      if (immersiveMode) { immersiveMode.error = msg; renderImmersiveOverlay(); }
      else renderMain();
      return;
    }
    if (r[subjectKey]) state[subjectKey] = r[subjectKey];
    if (r.course_track) track = r.course_track;
    lessons = Array.isArray(track.lessons) ? track.lessons : lessons;
  } catch (e) {
    if (seq !== _openLessonSeq) return;
    const msg = '开始课时失败：' + String((e && e.message) || e);
    lessonTrackError = msg;
    if (immersiveMode) { immersiveMode.error = msg; renderImmersiveOverlay(); }
    else renderMain();
    return;
  }
  if (seq !== _openLessonSeq) return;

  const idx = Math.max(0, lessons.findIndex(x => x.id === targetId));
  const lesson = lessons[idx];
  if (!lesson) return;
  const prevLesson = idx > 0 ? lessons[idx - 1] : null;
  const nextLesson = (idx + 1 < lessons.length) ? lessons[idx + 1] : null;
  const subjLabel = sub.label || _LESSON_LABEL_MAP[subjectKey] || subjectKey;
  const refMd = _buildLessonRefMarkdown(curMod, lesson, lessons, prevLesson);
  const initMsgs = [];
  if (lesson.status === 'done' && lesson.note) {
    initMsgs.push({
      role: 'ai',
      text: '本节此前已完成，左栏保留了你的板书笔记。可直接针对易错点追问，或让老师重新串讲与抽测！',
    });
  }

  immersiveMode = {
    kind: 'lesson',
    subject: subjectKey,
    moduleId: modId,
    curMod: curMod,
    lessonId: lesson.id,
    lesson: lesson,
    lessons: lessons,
    track: track,
    prevLesson: prevLesson,
    nextLesson: nextLesson,
    lessonPassed: lesson.status === 'done',
    noteDraft: lesson.note || '',
    noteStatus: '',
    wrongLogged: false,
    title: subjLabel + ' · ' + modId + ' · 第 ' + lesson.index + '/' + lesson.total + ' 节《' + lesson.title + '》',
    refText: refMd,
    sentRefKey: null,
    messages: initMsgs,
    busy: false,
    error: '',
  };
  renderImmersiveOverlay();

  if (options.autoStart !== false) {
    const startAsk = lesson.status === 'done'
      ? ('请带我快速复习第 ' + lesson.index + ' 节《' + lesson.title + '》的核心脉络与高频坑点，并出 1 道微检验抽查我是否真的记牢。')
      : ('老师你好，现在开始第 ' + lesson.index + ' 节《' + lesson.title + '》！请先承接上一节简要导入，再清晰讲透本节核心内容与易错边界，最后给我 1–2 道当堂微检验。');
    _sendImmersiveMessage(startAsk);
  }
}

function _moduleBtnInner(m, track) {
  const mp = track && track.modules_progress && track.modules_progress[m.id];
  let tag = '';
  if (mp && mp.total > 0) {
    tag = '<span class="mod-prog-tag">' + (mp.done >= mp.total ? '✓' : (mp.done + '/' + mp.total)) + '</span>';
  }
  return esc(m.id + ' ' + m.name) + tag;
}

function _renderGaokaoCourseTrackCard(subjectKey, obj, curMod, opts) {
  const track = (obj && obj.course_track) || {};
  const lessons = Array.isArray(track.lessons) ? track.lessons : [];
  const total = Number(track.total || lessons.length || 0);
  const completed = Number(track.completed || 0);
  const pct = total > 0 ? Math.round(completed * 100 / total) : 0;
  const nextId = track.next_lesson_id || track.current_lesson_id || (lessons[0] && lessons[0].id) || '';
  const nextLesson = lessons.find(x => x.id === nextId) || lessons[0] || null;
  const genBtnId = (opts && opts.genBtnId) || ('btnGenCourse_' + subjectKey);
  const genLabel = (opts && opts.genBtnLabel) || (track.has_ai_lessons ? 'AI 刷新本章课表' : 'AI 生成本章课表');
  const subtitle = (opts && opts.subtitle) || '按章节大纲由浅入深连续推进：承接上节 → 分段精讲 → 当堂微检验 → 沉淀笔记。';

  let primaryBtnHtml = '';
  if (!total) {
    primaryBtnHtml = '<button class="btn btn-primary" id="' + esc(genBtnId + '_start') + '">生成本章连续课表并开课</button>';
  } else if (track.all_done) {
    primaryBtnHtml = '<button class="btn btn-ok" data-track-practice="' + esc(subjectKey) + '">本章学完 · 去沉浸刷题巩固</button>';
  } else if (nextLesson) {
    const verb = (nextLesson.status === 'in_progress' || completed > 0) ? '继续上课' : '开始上课';
    primaryBtnHtml = '<button class="btn btn-primary" data-track-open="' + esc(nextLesson.id) + '">' + verb + '：第 ' + nextLesson.index + ' 节</button>';
  }

  let html = (lessonTrackError ? '<div class="err-banner" role="alert">' + esc(lessonTrackError) + '</div>' : '') + '<div class="card">' +
    '<div class="card-hdr">' +
      '<div>' +
        '<div class="card-title">本章连续微课（已完成 ' + completed + '/' + total + ' 节）</div>' +
        '<div class="dim">' + esc(subtitle) + '</div>' +
      '</div>' +
      '<div class="row">' +
        (['oep','physics','chemistry','biology'].includes(subjectKey)
          ? '<button class="btn" data-track-visual>' + ({oep:'函数与切线',physics:'运动图像',chemistry:'化学平衡',biology:'稳态反馈'})[subjectKey] + '</button>' : '') +
        '<button class="btn" id="' + esc(genBtnId) + '">' + esc(genLabel) + '</button>' +
      '</div>' +
    '</div>';

  const needFwUpdate = !!(track.suggest_framework_update || (obj && obj.suggest_framework_update));
  if (needFwUpdate) {
    html += '<div class="rpt-notice-banner row" style="gap:8px;align-items:center">' +
      '<span style="flex:1">课程内容已更新，建议前往「学习报告 → 素养画像」更新本学科素养体系。</span>' +
      '<button class="btn" type="button" data-track-open-profile="' + esc(subjectKey) + '">前往更新</button>' +
    '</div>';
  }
  // 顶部断点续学卡
  html += '<div class="lesson-resume-bar">' +
    '<div style="flex:1;min-width:220px;display:flex;flex-direction:column;gap:5px">' +
      '<div class="row" style="gap:6px">' +
        '<span class="pill pill-accent">' + esc(curMod.id + ' · ' + pct + '%') + '</span>' +
        '<strong style="font-size:13.5px">' +
          (!total
            ? '尚未生成本章连续课表'
            : (track.all_done
                ? '本章全部 ' + total + ' 节微课已完成，可进入沉浸刷题或复习任意课时笔记！'
                : ('当前断点：第 ' + nextLesson.index + '/' + total + ' 节《' + nextLesson.title + '》'))) +
        '</strong>' +
      '</div>' +
      (nextLesson && !track.all_done && nextLesson.goal ? '<div class="dim" style="font-size:12.5px">本节目标：' + esc(nextLesson.goal) + '</div>' : '') +
      '<div class="bar-track" style="margin-top:2px"><div class="bar-fill" style="width:' + pct + '%"></div></div>' +
    '</div>' +
    '<div class="row">' + primaryBtnHtml + '</div>' +
  '</div>';

  if (!total) {
    html += '<div class="dim">点击「生成本章连续课表并开课」，系统将沿用本模块原有大纲，自动编排前置概念、核心模型与易错边界为连续课时。</div>';
  } else {
    if (!track.has_ai_lessons) {
      html += '<div class="dim" style="font-size:12.5px">当前已自动载入本章必背防坑课时；点击右上角「' + esc(genLabel) + '」即可补全完整前置概念与核心模型微课！</div>';
    }
    html += '<div class="lesson-track">';
    lessons.forEach(ls => {
      const isDone = ls.status === 'done';
      const isActive = (!isDone && ls.id === nextId) || ls.status === 'in_progress';
      const cls = 'lesson-item' + (isDone ? ' done' : (isActive ? ' active' : ''));
      const nodeMark = isDone ? '✓' : (isActive ? '●' : '');
      const statusBadge = isDone
        ? '<span class="badge badge-pass">已完成</span>'
        : (ls.status === 'in_progress'
            ? '<span class="badge badge-excellent">学习中</span>'
            : '<span class="badge">未开始</span>');
      const kindBadge = '<span class="badge">' + esc(_lessonKindLabel(ls.kind)) + '</span>';
      const actionLabel = isDone ? '复习重听' : (ls.status === 'in_progress' ? '继续上课' : '开始上课');
      const hasDetail = (ls.kind !== 'memory' && ls.summary && ls.summary !== ls.title) || ls.pitfall;

      html += '<div class="' + cls + '">' +
        '<span class="lesson-node">' + nodeMark + '</span>' +
        '<div class="lesson-row-top">' +
          '<div class="lesson-row-main">' +
            '<span class="lesson-index-tag">第 ' + ls.index + ' 节</span>' +
            kindBadge + statusBadge +
            '<span class="lesson-title-text">' + esc(ls.title) + '</span>' +
          '</div>' +
          '<div class="lesson-row-actions">' +
            '<button class="btn btn-sm ' + (isActive ? 'btn-primary' : '') + '" data-track-open="' + esc(ls.id) + '">' + actionLabel + '</button>' +
            '<button class="btn btn-sm" data-track-studio="' + esc(ls.id) + '">工坊</button>' +
            '<button class="btn btn-sm btn-ghost" title="重置课时状态时保留已掌握条目与笔记" data-track-toggle="' + esc(ls.id) + '" data-track-done="' + (isDone ? '1' : '0') + '">' +
              (isDone ? '重置' : '标为完成') +
            '</button>' +
          '</div>' +
        '</div>' +
        (ls.goal ? '<div class="dim" style="font-size:12.5px">' + esc(ls.goal) + '</div>' : '');

      const drawers = [];
      if (hasDetail) {
        drawers.push(
          '<details class="gk-details-inline">' +
            '<summary>要点与易错边界</summary>' +
            '<div class="gk-details-body">' +
              (ls.kind !== 'memory' && ls.summary && ls.summary !== ls.title
                ? '<div class="dim lesson-summary">' + renderSimpleMd(ls.summary) + '</div>' : '') +
              (ls.pitfall
                ? '<div class="dim" style="color:var(--err)">易错边界：' + renderSimpleMd(ls.pitfall) + '</div>' : '') +
            '</div>' +
          '</details>'
        );
      }

      if (ls.kind === 'memory' && Array.isArray(ls.items) && ls.items.length) {
        const memDoneCnt = ls.items.filter(x => x.memorized).length;
        drawers.push(
          '<details class="gk-details-inline"' + (isActive ? ' open' : '') + '>' +
            '<summary>核心必背（已勾 ' + memDoneCnt + '/' + ls.items.length + '）</summary>' +
            '<div class="gk-details-body">' +
            ls.items.map(it =>
              '<div class="row" style="padding:4px 0;border-top:1px solid var(--border);align-items:flex-start">' +
                '<input type="checkbox" data-track-mem="' + esc(it.id) + '" ' + (it.memorized ? 'checked' : '') + ' style="cursor:pointer;margin-top:3px" />' +
                '<div style="flex:1;font-size:12.5px;line-height:1.55;' + (it.memorized ? 'opacity:0.7' : '') + '">' + renderSimpleMd(it.summary || it.title || '') + '</div>' +
              '</div>'
            ).join('') +
            '</div></details>'
        );
      }

      if (ls.note) {
        drawers.push(
          '<details class="gk-details-inline">' +
            '<summary>查看本节板书笔记</summary>' +
            '<div class="gk-details-body dim">' + renderSimpleMd(ls.note) + '</div>' +
          '</details>'
        );
      }

      if (drawers.length) html += '<div class="lesson-meta-toggles">' + drawers.join('') + '</div>';
      html += '</div>';
    });
    html += '</div>';
  }
  html += '</div>';
  return html;
}

function _bindGaokaoCourseTrack(area, subjectKey, obj, curMod, opts) {
  const sel = curMod.id;
  const genBtnId = (opts && opts.genBtnId) || ('btnGenCourse_' + subjectKey);
  const runGen = (opts && opts.onGenerate) || null;
  if (runGen) {
    const b1 = $(genBtnId);
    if (b1) b1.onclick = () => runGen(false);
    const b2 = $(genBtnId + '_start');
    if (b2) b2.onclick = () => runGen(true);
  }
  area.querySelectorAll('[data-track-open-profile]').forEach(btn => {
    btn.onclick = () => {
      if (typeof reportState === 'object' && reportState) {
        reportState.courseId = btn.getAttribute('data-track-open-profile') || subjectKey;
        reportState.tab = 'profile';
        reportState.chapterId = '';
        reportState.selectedDimId = '';
        reportState.profileData = null;
      }
      currentView = 'report';
      if (typeof renderTopMidi === 'function') renderTopMidi();
      renderMain();
    };
  });
  area.querySelectorAll('[data-track-visual]').forEach(btn => {
    btn.onclick = () => openLessonVisual(subjectKey, curMod);
  });
  area.querySelectorAll('[data-track-studio]').forEach(btn => {
    btn.onclick = () => {
      const lesson = obj.course_track.lessons.find(ls => ls.id === btn.dataset.trackStudio);
      if (lesson) openLessonStudio(subjectKey, sel, lesson);
    };
  });
  area.querySelectorAll('[data-track-open]').forEach(btn => {
    btn.onclick = () => {
      const lid = btn.getAttribute('data-track-open') || '';
      openImmersiveLesson(subjectKey, sel, lid, { curMod, autoStart: true });
    };
  });
  area.querySelectorAll('[data-track-practice]').forEach(btn => {
    btn.onclick = () => openImmersivePractice(subjectKey, sel, curMod, true);
  });
  area.querySelectorAll('[data-track-toggle]').forEach(btn => {
    btn.onclick = async () => {
      const lid = btn.getAttribute('data-track-toggle') || '';
      const wasDone = btn.getAttribute('data-track-done') === '1';
      const r = await postAction({
        type: wasDone ? 'lesson_reset' : 'lesson_complete',
        subject: subjectKey,
        module_id: sel,
        lesson_id: lid,
        passed_by: 'manual',
      });
      if (r && r[subjectKey]) state[subjectKey] = r[subjectKey];
      renderMain();
    };
  });
  const memAction = opts && opts.memToggleAction;
  const memField = (opts && opts.memToggleField) || 'item_id';
  if (memAction) {
    area.querySelectorAll('[data-track-mem]').forEach(chk => {
      chk.onchange = async () => {
        const payload = { type: memAction };
        payload[memField] = chk.getAttribute('data-track-mem');
        const r = await postAction(payload);
        if (r && r[subjectKey]) state[subjectKey] = r[subjectKey];
        renderMain();
      };
    });
  }
}
"""
