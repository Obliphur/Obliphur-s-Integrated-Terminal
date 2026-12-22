# -*- coding: utf-8 -*-
"""长期课程沉浸式精讲覆盖层与消息流逻辑。"""

JS_IMMERSIVE = r"""function _sendImmersiveMessage(promptText, imageData) {
  if (!immersiveMode || immersiveMode.kind === 'check' || immersiveMode.busy || immersiveMode.advancing) return;
  let practiceAxes = null;
  const session = immersiveMode;
  const q = String(promptText || '').trim();
  const img = Array.isArray(imageData) ? imageData : (imageData ? [imageData] : []);
  if (session.imageReading || session.cameraBusy || (!q && !img.length)) return;
  if (typeof _checkUnifiedHintConvert === 'function' && _checkUnifiedHintConvert(session, q, img)) return;
  session._bypassHintConvert = false;
  if (typeof pauseTrainingSpan === 'function') pauseTrainingSpan();
  immersiveMode.busy = true;
  immersiveMode.error = '';
  immersiveMode.draftText = '';
  immersiveMode.pendingImages = [];
  const outgoing = { role: 'user', text: q || '（已附上作答/草稿截图）', images: img };
  immersiveMode.messages.push(outgoing);
  const restoreImages = () => {
    if (!img.length) return;
    const index = session.messages.indexOf(outgoing);
    if (index < 0) return;
    session.messages.splice(index, 1);
    session.pendingImages = img.concat(session.pendingImages || []);
    const input = document.getElementById('imChatInput');
    if (input && !input.value) input.value = session.draftText = q;
  };
  renderImmersiveOverlay();

  let ctxPrefix = '';
  let pendingRefKey = null;
  const jobKind = immersiveMode.kind;
  const jobSubject = immersiveMode.subject;
  const jobModuleId = immersiveMode.moduleId;
  const jobLessonId = jobKind === 'lesson' ? String(immersiveMode.lessonId || '') : '';
  let jobExId = '';
  if (jobKind === 'practice') {
    const subObj = (state && state[jobSubject]) || {};
    const curEx = immersiveMode.currentExercise || subObj.current_exercise || (Array.isArray(subObj.exercises) && subObj.exercises[0]) || null;
    jobExId = (curEx && curEx.id) ? String(curEx.id) : '';
    if (curEx) practiceAxes = [curEx.difficulty, curEx.novelty];
    const stemText = (curEx && questionContext(curEx)) || immersiveMode.refText || '';
    const refKey = (curEx && curEx.id) ? ('id:' + curEx.id) : ('stem:' + stemText);
    const needFullCtx = !!(stemText && immersiveMode.sentRefKey !== refKey);
    const studentText = q || '请查看我附上的手写草稿/作答图片并点评。';
    const guide =
      '\n\n（若学生给出了最终答案或完整推导，请直接明确判断对错、点评过程并指出卡点；若学生只是求助或卡住，请先给轻提示，不要直接剧透最终答案。' +
      '当且仅当你确认学生已经真正做对/掌握本题、可以进入下一题时，请在回复最末尾单独加上标记 [NEXT_READY]。）';
    if (needFullCtx) {
      pendingRefKey = refKey;
      ctxPrefix = '【当前题目】\n' + stemText +
        '\n\n【学生提问/作答】\n' + studentText + guide;
    } else {
      ctxPrefix = studentText + guide;
    }
  } else if (jobKind === 'lesson') {
    const lsn = immersiveMode.lesson || {};
    const prevL = immersiveMode.prevLesson;
    const allLs = Array.isArray(immersiveMode.lessons) ? immersiveMode.lessons : [];
    const outlineStr = allLs.map(x =>
      '第' + x.index + '节 [' + _lessonKindLabel(x.kind) + '] ' + x.title + (x.id === jobLessonId ? '（当前节）' : (x.status === 'done' ? '（已学）' : ''))
    ).join('\n');
    const lessonKey = 'lesson:' + jobModuleId + ':' + jobLessonId;
    const needLessonCtx = (immersiveMode.sentRefKey !== lessonKey);
    const studentText = q || '请查看我附上的图片或草稿。';
    const lessonGuide =
      '\n\n（【连续微课授课规范】请保持 5–8 分钟轻快节奏，不要一次倾倒过长教科书：\n' +
      '1. 若为开讲：先用 1–2 句自然衔接上一节，再分段讲透本节核心概念/模型/必背条目与易错边界（数学/化学公式请用标准 LaTeX），最后立刻给出 1–2 道极轻量的当堂微检验（概念辨析、一步关键推导或口头复述），等待学生作答；\n' +
      '2. 若学生在回答微检验或追问：明确判断对错并纠正卡点；\n' +
      '3. 当且仅当你确认学生已真正掌握本节微检验、可以通关进入下一节时：在回复末尾附上 2–4 条精炼板书结论，包裹在 [LESSON_NOTE]...[/LESSON_NOTE] 中，并在最末尾单独输出标记 [LESSON_PASS]。）';
    if (needLessonCtx) {
      pendingRefKey = lessonKey;
      const compGuide = lsn.competency_teaching_guidance || (immersiveMode.track && immersiveMode.track.competency_teaching_guidance) || '';
      ctxPrefix =
        '【连续微课上下文】\n' +
        '学科模块：' + (immersiveMode.title || '') + '\n' +
        (compGuide ? '本学科素养教学策略：' + compGuide + '\n' : '') +
        '学习目标：' + (lsn.goal || '') + '\n' +
        (lsn.summary ? ('本节要点：\n' + lsn.summary + '\n') : '') +
        (lsn.pitfall ? ('易错边界：' + lsn.pitfall + '\n') : '') +
        (prevL ? ('上一节衔接：第' + prevL.index + '节《' + prevL.title + '》' + (prevL.note ? ('，板书要点：' + prevL.note) : '') + '\n') : '本节为本章第 1 节。\n') +
        '本章课表：\n' + outlineStr +
        '\n\n【学生发言】\n' + studentText + lessonGuide;
    } else {
      ctxPrefix = studentText + lessonGuide;
    }
  } else {
    const teachKey = (immersiveMode.title || '') + '\n' + (immersiveMode.refText || '');
    const needTeachCtx = !!(immersiveMode.refText && immersiveMode.sentRefKey !== teachKey);
    const studentText = q || '请看我附上的图片。';
    if (needTeachCtx) {
      pendingRefKey = teachKey;
      ctxPrefix = '【当前精讲条目：' + (immersiveMode.title || '') + '】\n' + (immersiveMode.refText || '') + '\n\n【学生提问】\n' + studentText;
    } else {
      ctxPrefix = studentText;
    }
  }

  const isSameImmersiveContext = () => {
    if (immersiveMode !== session) return false;
    if (immersiveMode.kind !== jobKind || immersiveMode.subject !== jobSubject || immersiveMode.moduleId !== jobModuleId) {
      return false;
    }
    if (jobKind === 'lesson' && jobLessonId && String(immersiveMode.lessonId || '') !== jobLessonId) {
      return false;
    }
    if (jobKind === 'practice' && jobExId) {
      const curNow = immersiveMode.currentExercise || (state && state[jobSubject] && state[jobSubject].current_exercise) || null;
      const curExId = (curNow && curNow.id) ? String(curNow.id) : '';
      if (curExId && curExId !== jobExId) return false;
    }
    return true;
  };

  postAction({
    type: 'ai_teacher_ask', practice_axes: practiceAxes,
    course: jobSubject,
    unit: jobModuleId,
    prompt: ctxPrefix,
    image: img,
    practice_mode: jobKind === 'practice',
    lesson_mode: jobKind === 'lesson',
    lesson_id: jobLessonId,
    exercise_id: jobExId,
    detached_resume: jobKind === 'practice' && !!immersiveMode.detached,
  }).then(r => {
    if (!r || !r.ok) {
      if (isSameImmersiveContext()) {
        immersiveMode.busy = false;
        restoreImages();
        immersiveMode.error = (r && r.error) || '发送失败，请先在「模型配置」中设置授课教师模型。';
        renderImmersiveOverlay();
      }
      return;
    }
    const jid = r.job_id;
    let finished = false;
    const finish = (res) => {
      if (finished) return;
      finished = true;
      const rawReply = (res && res.exchange && res.exchange.reply) || (res && res.reply) || '（无回复内容）';
      const isConfirmed = !!(res && res.teacher_confirmed);
      const sameCtx = isSameImmersiveContext();
      if (jobKind === 'practice' && isConfirmed && !(res && res.status === 'error')) {
        const subSt = state && state[jobSubject];
        if (subSt && subSt.current_exercise && (!jobExId || String(subSt.current_exercise.id || '') === jobExId)) {
          subSt.current_exercise.teacher_confirmed = true;
        }
        if (!sameCtx) {
          fetchState();
        }
      }
      if (!sameCtx) return;
      immersiveMode.busy = false;
      resumeTrainingSpan();
      if (res && res.status === 'error') {
        restoreImages();
        immersiveMode.error = res.error || '模型调用失败';
      } else {
        if (pendingRefKey !== null) {
          immersiveMode.sentRefKey = pendingRefKey;
        }
        const reply = rawReply
          .replace(/\[LESSON_NOTE\][\s\S]*?\[\/LESSON_NOTE\]/gi, '')
          .replace(/\[LESSON_PASS\]/gi, '')
          .replace(/\[NEXT_READY\]/gi, '')
          .trim();
        immersiveMode.messages.push({ role: 'ai', text: reply });
        if (jobKind === 'lesson' && res) {
          if (res.lesson_note) {
            immersiveMode.noteDraft = res.lesson_note;
            immersiveMode.noteStatus = '已自动沉淀教师板书笔记';
            if (immersiveMode.lesson) immersiveMode.lesson.note = res.lesson_note;
          }
          if (res.lesson_passed) {
            immersiveMode.lessonPassed = true;
            if (immersiveMode.lesson) immersiveMode.lesson.status = 'done';
            if (Array.isArray(immersiveMode.lessons)) {
              const curRow = immersiveMode.lessons.find(x => x.id === jobLessonId);
              if (curRow) {
                curRow.status = 'done';
                if (res.lesson_note) curRow.note = res.lesson_note;
              }
            }
            const nxt = immersiveMode.nextLesson;
            immersiveMode.messages.push({
              role: 'ai',
              text: nxt
                ? ('本节微检验已通关！板书笔记已自动保存到左栏，点击右上角即可无缝进入第 ' + nxt.index + ' 节《' + nxt.title + '》。')
                : '恭喜！本章所有连续微课已全部通关，点击右上角即可直接进入沉浸刷题巩固！',
            });
            fetchState();
          }
        }
        if (jobKind === 'practice' && isConfirmed) {
          immersiveMode.teacherConfirmed = true;
          retireImmersiveResume(jobSubject, jobExId);
          if (immersiveMode.currentExercise) {
            immersiveMode.currentExercise.teacher_confirmed = true;
          }
          if (Array.isArray(immersiveMode.queue) && immersiveMode.queue.length > 0) {
            immersiveMode.messages.push({
              role: 'ai',
              text: '教师已确认本题完成！点击右上角「下一题」即可进入下一题（待练队列剩余 ' + immersiveMode.queue.length + ' 题）。',
            });
          } else {
            immersiveMode.messages.push({
              role: 'ai',
              text: immersiveMode.detached ? '教师已确认本题完成。可返回本机练习。' : '教师已确认本题完成！可在右上角设置数量并点击「AI 生成题目」继续刷题。',
            });
          }
        }
      }
      renderImmersiveOverlay();
    };
    teacherJobCallbacks.set(jid, finish);
    const poll = async () => {
      if (!teacherJobCallbacks.has(jid)) return;
      try {
        const st = await postAction({ type: 'ai_teacher_job_status', job_id: jid });
        if (st && !st.ok) {
          teacherJobCallbacks.delete(jid);
          finish({ status: 'error', error: st.error || '查询教师任务状态失败' });
        } else if (st && st.ok && st.status && st.status !== 'running') {
          teacherJobCallbacks.delete(jid);
          finish(st);
        } else {
          setTimeout(poll, 1200);
        }
      } catch (e) {
        teacherJobCallbacks.delete(jid);
        finish({ status: 'error', error: '网络轮询异常：' + String(e) });
      }
    };
    setTimeout(poll, 1500);
  }).catch(e => {
    if (isSameImmersiveContext()) {
      immersiveMode.busy = false;
      restoreImages();
      immersiveMode.error = '发送请求异常：' + String(e);
      renderImmersiveOverlay();
    }
  });
}

function renderImmersiveOverlay() {
  if (!immersiveMode) return;
  // 重绘前先保留输入框草稿与光标位置，避免后台出题/状态刷新清掉用户正在写的内容
  const prevNote = document.getElementById('imLessonNoteInput');
  if (prevNote && immersiveMode && immersiveMode.kind === 'lesson') {
    immersiveMode.noteDraft = prevNote.value;
  }
  const prevInp = document.getElementById('imChatInput');
  const hadFocus = !!(prevInp && document.activeElement === prevInp);
  const prevSelStart = prevInp ? prevInp.selectionStart : null;
  const prevSelEnd = prevInp ? prevInp.selectionEnd : null;
  if (prevInp) immersiveMode.draftText = prevInp.value;

  let root = document.getElementById('immersiveOverlayRoot');
  if (!root) {
    root = document.createElement('div');
    root.id = 'immersiveOverlayRoot';
    root.className = 'immersive-overlay';
    document.body.appendChild(root);
  }
  const m = immersiveMode;
  const sub = (state && state[m.subject]) || {};
  const isCheck = m.kind === 'check';
  const active = isCheck && m.mastery.active;
  const locked = (isCheck && m.busy) || m.cameraBusy || m.imageReading;
  const ex = isCheck ? null : m.currentExercise || sub.current_exercise || (Array.isArray(sub.exercises) && sub.exercises[0]) || null;
  const isPractice = (m.kind === 'practice');
  const isLesson = (m.kind === 'lesson');
  const sendOnCtrlEnter = !!m.ctrlEnterSend;

  const symMap = {
    chemistry: ['⇌', '→', '↑', '↓', 'ΔH', '₂', '₃', '₄', '⁺', '⁻', '·', 'mol/L'],
    biology: ['→', '⁺', '⁻', '₂', 'O₂', 'CO₂', 'ATP', 'DNA'],
    chinese: ['“”', '《》', '——', '①', '②', '③'],
    gaokao_english: ['—', '“”', '①', '②', '③'],
  };
  const chapExprs = (!isCheck && sub.current_index && Array.isArray(sub.current_index.expressions) && sub.current_index.expressions.length)
    ? sub.current_index.expressions
    : null;
  const syms = chapExprs || symMap[m.subject] || ['√', '²', '³', '±', '≤', '≥', '≠', 'π', 'θ', '∞', '∈', '⊆', '∪', '∩', '→'];
  const quickPrompts = isCheck ? [] : isPractice
    ? ['给个轻提示', '检查我这一步', '思路卡住了', '讲讲更简解法']
    : (isLesson
        ? ['开始微检验', '再举个直观例子', '这里没懂，慢一点', '帮我总结本节板书']
        : ['举个例题', '这部分易错点是什么', '帮我画个记忆框架']);

  const curInputH = Number(m.inputHeight || 0);
  const composerHtml =
    '<div style="border-top:1px solid var(--border);background:var(--bg-card);padding:0 10px 8px;display:flex;flex-direction:column;gap:6px">' +
      '<div id="imInputResizer" title="上下拖动调整输入框高度" style="height:10px;cursor:ns-resize;display:flex;align-items:center;justify-content:center;user-select:none">' +
        '<div style="width:42px;height:3px;border-radius:99px;background:var(--border)"></div>' +
      '</div>' +
      '<div class="row" style="gap:4px;flex-wrap:wrap">' +
        quickPrompts.map(t => '<button class="btn" type="button" style="padding:2px 8px;font-size:11.5px" data-im-quick="' + esc(t) + '">' + esc(t) + '</button>').join('') +
        '<span style="width:1px;height:14px;background:var(--border);margin:0 2px"></span>' +
        syms.map(s => '<button class="btn" type="button" style="padding:1px 6px;font-size:12px" data-im-sym="' + esc(s) + '">' + esc(s) + '</button>').join('') +
      '</div>' +
      (m.pendingImages?.length
        ? '<div style="display:flex;gap:8px;overflow-x:auto;padding:4px">' +
          m.pendingImages.map((src, i) =>
            '<div style="flex:none;text-align:center"><img data-im-preview="' + i + '" src="' + esc(src) +
            '" title="点击查看大图" style="display:block;height:64px;max-width:130px;object-fit:contain;cursor:zoom-in" />' +
            '<button class="btn" type="button" data-im-remove="' + i + '" style="padding:2px 6px;font-size:12px">移除 ' + (i+1) + '</button></div>'
          ).join('') + '</div>'
        : '') +
      (m.cameraOpen
        ? '<div style="background:var(--bg-sub);padding:8px 10px;border-radius:6px;border:1px solid var(--border);display:flex;flex-direction:column;gap:6px">' +
            '<div class="row" style="gap:6px;flex-wrap:wrap">' +
              '<span style="font-size:12px;font-weight:600">摄像头</span>' +
              '<select class="select" id="imCameraSelect" style="flex:1;min-width:160px;padding:3px 6px;font-size:12px">' +
                ((m.cameraDevices && m.cameraDevices.length)
                  ? m.cameraDevices.map(d => '<option value="' + esc(d.id) + '" ' + (d.id === m.selectedCamera ? 'selected' : '') + '>' + esc(d.name) + '</option>').join('')
                  : '<option value="">默认摄像头</option>') +
              '</select>' +
              '<button class="btn" type="button" id="btnImCamRefresh" style="padding:2px 8px;font-size:12px">刷新</button>' +
              '<button class="btn btn-primary" type="button" id="btnImCamShot" ' + (m.cameraBusy ? 'disabled' : '') + ' style="padding:2px 10px;font-size:12px">' + (m.cameraBusy ? '拍照中…' : '立即拍照') + '</button>' +
              '<button class="btn" type="button" id="btnImCamClose" style="padding:2px 8px;font-size:12px">收起</button>' +
            '</div>' +
            (m.cameraPreview
              ? '<div class="row" style="gap:8px;align-items:center">' +
                  '<img id="imCamPreviewImg" src="' + esc(m.cameraPreview) + '" title="点击查看大图预览" style="max-height:150px;max-width:240px;border-radius:6px;border:1px solid var(--border);cursor:zoom-in" />' +
                  '<div style="display:flex;flex-direction:column;gap:5px">' +
                    '<button class="btn" type="button" id="btnImCamPreview" style="padding:3px 10px;font-size:12px">查看大图</button>' +
                    '<button class="btn btn-primary" type="button" id="btnImCamUse" style="padding:3px 10px;font-size:12px">使用这张照片</button>' +
                    '<button class="btn" type="button" id="btnImCamRetake" style="padding:3px 10px;font-size:12px">重拍</button>' +
                  '</div>' +
                '</div>'
              : '<div class="dim" style="font-size:12px">选择摄像头后点「立即拍照」，拍完可在此预览确认后再发送。</div>') +
          '</div>'
        : '') +
      '<div class="row" style="align-items:flex-end;gap:8px">' +
        '<textarea class="textarea" id="imChatInput" rows="2" placeholder="' +
          (sendOnCtrlEnter ? '输入答案/推导，支持 Ctrl+V 贴图（Ctrl+Enter 发送，Enter 换行）…' : '输入答案/推导，支持 Ctrl+V 贴图（Enter 发送，Shift+Enter 换行）…') +
          '" ' + (isCheck ? 'maxlength="8000" aria-label="答案与思路"' : '') + ' style="flex:1;margin:0;min-height:48px;max-height:55vh;resize:vertical;overflow-y:auto' + (curInputH ? (';height:' + curInputH + 'px') : '') + '"></textarea>' +
        '<div style="display:flex;flex-direction:column;gap:4px;align-items:stretch">' +
          '<button class="btn btn-primary" type="button" id="btnImSend" ' + (locked || m.busy ? 'disabled' : '') + '>' + (isCheck ? '提交作答' : '发送') + '</button>' +
          '<div class="row" style="gap:4px">' +
            '<input type="file" id="imImgFile" multiple accept="image/*" style="display:none" />' +
            '<button class="btn" type="button" id="btnImPickImg" title="上传手写草稿/题目截图" style="padding:2px 7px;font-size:11.5px">贴图</button>' +
            '<button class="btn" type="button" id="btnImCamera" title="选择摄像头并拍照" style="padding:2px 7px;font-size:11.5px">拍照</button>' +
            '<label style="display:inline-flex;align-items:center;gap:3px;font-size:11px;color:var(--text-dim);cursor:pointer;white-space:nowrap" title="勾选后按 Enter 换行，Ctrl+Enter 发送">' +
              '<input type="checkbox" id="chkImCtrlEnter" ' + (sendOnCtrlEnter ? 'checked' : '') + ' />Ctrl+↵' +
            '</label>' +
          '</div>' +
        '</div>' +
      '</div>' +
    '</div>';

  let headerRight = isCheck ? checkHeader(m) : '';
  if (isPractice && !m.detached) {
    if (!Array.isArray(m.queue)) m.queue = [];
    const qCnt = m.queue.length;
    const batchVal = Number(m.batchCount || 1);
    headerRight =
      _basicModeCtrlHtml(m.subject, sub, m.moduleId) + promptField(m.moduleId) +
      (m.currentExercise && m.currentExercise.stem
        ? '<button class="btn" id="btnImSkipQuestion" ' + (m.busy || m.genBusy || m.advancing ? 'disabled' : '') + '>暂存并跳过</button>'
        : '') +
      (m.teacherConfirmed && qCnt > 0
        ? '<button class="btn btn-ok" id="btnImNextQuestion">下一题</button>'
        : '') +
      '<span style="font-size:12.5px">生成数量</span>' +
      '<input class="input" id="imBatchCount" type="number" min="1" max="10" value="' + batchVal + '" style="width:54px" />' +
      '<button class="btn btn-primary" id="btnImNextAI" ' + (m.genBusy ? 'disabled' : '') + '>' +
        (m.genBusy ? ('生成中…') : ('AI 生成题目' + (qCnt ? '（待练 ' + qCnt + '）' : ''))) +
      '</button>';
  } else if (isLesson) {
    const nxtL = m.nextLesson;
    headerRight =
      '<button class="btn" id="btnImLessonWrong" title="将本节微检验卡点记入错题本安排次日复刷">' + (m.wrongLogged ? '已记错题本' : '记入错题本') + '</button>' +
      '<button class="btn" id="btnImLessonToggleDone" title="手动标记本节完成或取消完成">' +
        (m.lessonPassed ? '已完成（标记未完成）' : '手动完成课时') +
      '</button>' +
      (nxtL
        ? '<button class="btn ' + (m.lessonPassed ? 'btn-ok' : 'btn-primary') + '" id="btnImNextLesson">下一节 → 第 ' + nxtL.index + ' 节</button>'
        : '<button class="btn btn-ok" id="btnImLessonToPractice">本章学完 → 去刷题巩固</button>');
  }

  const msgHtml = (m.messages || []).map(msg =>
    '<div class="im-bubble ' + (msg.role === 'user' ? 'user' : 'ai') + '">' +
    (msg.images || (msg.image ? [msg.image] : [])).map(src =>
      '<img src="' + esc(src) + '" style="max-width:100%;max-height:180px;border-radius:6px;margin:0 4px 6px 0" />').join('') +
    renderSimpleMd(msg.text) +
    '</div>'
  ).join('') + (m.busy ? '<div class="im-bubble ai">授课教师正在思考…</div>' : '');

  let bodyHtml = '';
  if (isPractice || isCheck) {
    // 刷题与检验共用题卡和输入栏。
    const exMeta = ex
      ? ((ex.difficulty != null && ex.novelty != null)
          ? ('（难度 ' + ex.difficulty + ' · 创新度 ' + ex.novelty + '）')
          : (ex.difficulty != null ? ('（难度 ' + ex.difficulty + '）') : ''))
      : '';
    const typeLabels = { choice: '选择题', fill_blank: '填空题', open_ended: '解答题' };
    const typeBadge = ex ? '<span class="badge">' + esc(typeLabels[ex.question_type] || typeLabels.open_ended) + '</span>' : '';
    const apBadge = isPractice && typeof _buildAssessmentPlanBadge === 'function' ? _buildAssessmentPlanBadge(m, ex) : '';
    const choiceOptions = ex && ex.question_type === 'choice' && Array.isArray(ex.options)
      ? '<div style="margin-top:8px;display:grid;gap:5px">' + ex.options.map(option =>
          '<div class="dim"><strong>' + esc(option.label || '') + '.</strong> ' + renderSimpleMd(option.text || '') + '</div>'
        ).join('') + '</div>'
      : '';
    bodyHtml = '<div class="immersive-stack">' +
      (isCheck && !active ? '' : '<div class="card" style="flex-shrink:0;max-height:42vh;overflow-y:auto">' +
        '<div class="card-hdr">' +
          '<div class="card-title">' + esc(m.title) + exMeta + ' ' + typeBadge + (apBadge ? ' ' + apBadge : '') + '</div>' +
          '<div class="row">' +
            (ex && ex.solution ? '<details class="lit-details" style="margin:0"><summary>参考解析</summary><div style="margin-top:6px;line-height:1.7">' + renderSimpleMd(ex.solution) + '</div></details>' : '') +
            (ex && !ex.disputed && !m.detached ? '<button class="btn btn-err" id="btnImDispute">标记异议</button>' : '') +
          '</div>' +
        '</div>' +
        (ex && ex.diagram_svg ? '<div style="margin:6px 0;overflow-x:auto">' + ex.diagram_svg + '</div>' : '') +
        promptBadge(ex) + '<div style="line-height:1.75;user-select:text">' + renderSimpleMd(active ? active.stem : (ex && ex.stem) || m.refText || '暂无题目，点击右上角生成。') + '</div>' + choiceOptions +
      '</div>') +
      (m.error ? '<div class="err-banner">' + esc(m.error) + '</div>' : '') +
      '<div class="im-chat-col" style="flex:1">' +
        '<div class="im-messages" id="imMessagesBox">' + (isCheck ? checkContent(m) : msgHtml || '<div class="dim">直接在下方发你的最终答案、推导过程，或 Ctrl+V 粘贴手写草稿；授课教师会自动结合参考解析帮你判断对错并点评思路。</div>') + '</div>' +
        (isCheck && !active ? '' : composerHtml) +
      '</div>' +
    '</div>';
  } else if (isLesson) {
    // 连续微课模式：左侧章节课表轨道 + 当前节资料 + 持久板书笔记，右侧沉浸互动课堂
    const allLs = Array.isArray(m.lessons) ? m.lessons : [];
    const curL = m.lesson || {};
    const railHtml = '<div class="lesson-rail">' +
      allLs.map(ls => {
        const isCur = ls.id === m.lessonId;
        const isDone = ls.status === 'done';
        const mark = isDone ? '✓' : (isCur ? '●' : String(ls.index));
        return '<button type="button" class="lesson-rail-item ' + (isCur ? 'current' : '') + (isDone ? ' done' : '') + '" data-im-jump-lesson="' + esc(ls.id) + '">' +
          '<span style="min-width:16px;text-align:center">' + esc(mark) + '</span>' +
          '<span style="flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">第 ' + ls.index + ' 节 · ' + esc(ls.title) + '</span>' +
        '</button>';
      }).join('') +
    '</div>';
    const memBox = (curL.kind === 'memory' && Array.isArray(curL.items) && curL.items.length)
      ? '<div style="margin-top:8px;padding:8px;border-radius:6px;background:var(--bg-sub);border:1px solid var(--border)">' +
          '<div style="font-size:12px;font-weight:700;margin-bottom:4px">本节必背条目（' + curL.items.length + ' 条）</div>' +
          curL.items.map((it, i) => '<div style="font-size:12.5px;line-height:1.55;padding:3px 0;border-top:' + (i ? '1px solid var(--border)' : 'none') + '">' + renderSimpleMd(it.summary || it.title || '') + '</div>').join('') +
        '</div>'
      : '';
    bodyHtml = '<div class="immersive-split">' +
      '<div class="card" style="overflow-y:auto">' +
        '<div class="card-hdr"><div class="card-title" style="font-size:0.95rem">本章连续课表（' + allLs.filter(x => x.status === 'done').length + '/' + allLs.length + '）</div></div>' +
        railHtml +
        '<div style="border-top:1px solid var(--border);padding-top:8px">' +
          '<div class="row" style="gap:6px;margin-bottom:4px">' +
            '<span class="badge ' + (m.lessonPassed ? 'badge-pass' : '') + '">' + esc(_lessonKindLabel(curL.kind)) + '</span>' +
            '<strong style="font-size:13.5px">' + esc(curL.title || '') + '</strong>' +
          '</div>' +
          (curL.goal ? '<div class="dim" style="font-size:12.5px"><strong>学习目标：</strong>' + esc(curL.goal) + '</div>' : '') +
          (curL.summary && curL.kind !== 'memory' && curL.summary !== curL.title ? '<div class="dim" style="font-size:12.5px;margin-top:4px">' + renderSimpleMd(curL.summary) + '</div>' : '') +
          (curL.pitfall ? '<div class="dim" style="font-size:12px;margin-top:4px;color:var(--err)"><strong>易错边界：</strong>' + renderSimpleMd(curL.pitfall) + '</div>' : '') +
          memBox +
        '</div>' +
        '<div class="lesson-note-box">' +
          '<div class="row"><strong style="font-size:12.5px">本节板书笔记</strong><div class="spacer"></div>' +
            '<button class="btn" type="button" id="btnImSaveNote" style="padding:2px 8px;font-size:11.5px">保存笔记</button>' +
          '</div>' +
          '<textarea class="textarea" id="imLessonNoteInput" rows="4" placeholder="通关时教师会自动提炼核心板书到这里，也可随时手动补充你的理解…">' + esc(m.noteDraft || '') + '</textarea>' +
          (m.noteStatus ? '<div class="dim" style="font-size:11.5px;color:var(--ok)">' + esc(m.noteStatus) + '</div>' : '') +
        '</div>' +
      '</div>' +
      '<div class="im-chat-col">' +
        (m.error ? '<div class="err-banner" style="margin:10px">' + esc(m.error) + '</div>' : '') +
        '<div class="im-messages" id="imMessagesBox">' + (msgHtml || '<div class="dim">正在为你开启本节微课，稍候教师将承接上一节要点开讲…</div>') + '</div>' +
        composerHtml +
      '</div>' +
    '</div>';
  } else {
    // 知识精讲模式：左侧基础资料 + 右侧 IM 聊天框
    bodyHtml = '<div class="immersive-split">' +
      '<div class="card" style="overflow-y:auto">' +
        '<div class="card-title">' + esc(m.title) + '</div>' +
        '<div class="dim" style="line-height:1.75;user-select:text">' + renderSimpleMd(m.refText || '') + '</div>' +
      '</div>' +
      '<div class="im-chat-col">' +
        (m.error ? '<div class="err-banner" style="margin:10px">' + esc(m.error) + '</div>' : '') +
        '<div class="im-messages" id="imMessagesBox">' + (msgHtml || '<div class="dim">正在准备本条目精讲，或直接在下方追问。</div>') + '</div>' +
        composerHtml +
      '</div>' +
    '</div>';
  }

  const unifiedBarHtml = isPractice && typeof _buildUnifiedBarHtml === 'function' ? _buildUnifiedBarHtml(m) : '';
  const hintConvertBanner = isPractice && typeof _buildHintConvertBanner === 'function' ? _buildHintConvertBanner(m) : '';
  root.innerHTML =
    '<div class="immersive-header">' +
      '<button class="btn" id="btnImExit">← 退出</button>' +
      '<strong style="font-size:15px">' + esc(m.title) + '</strong>' +
      '<div class="spacer"></div>' + headerRight +
    '</div>' + unifiedBarHtml + hintConvertBanner + bodyHtml;

  const box = document.getElementById('imMessagesBox');
  if (box && (!isCheck || active)) box.scrollTop = box.scrollHeight;

  const appendImage = src => {
    const images = m.pendingImages ||= [];
    // 课程请求上限 32 MiB，为题干、文字和 JSON 留出空间。
    if (images.reduce((n, item) => n + item.length, src.length) > 31 * 1024 * 1024) {
      m.error = '图片总大小超限，请压缩或移除部分图片后再添加';
      return false;
    }
    images.push(src);
    return true;
  };
  const readImages = async files => {
    if (!files.length || immersiveMode !== m || locked || m.busy || m.advancing) return;
    m.imageReading = true;
    m.error = '';
    renderImmersiveOverlay();
    try {
      for (const file of files) {
        if (file.size > 4 * 1024 * 1024) { m.error = '单张图片不能超过 4 MiB'; continue; }
        if (!['image/png','image/jpeg','image/webp','image/gif'].includes(file.type)) {
          m.error = '仅支持 PNG / JPG / WEBP / GIF 图片'; continue;
        }
        const src = await new Promise(resolve => {
          const reader = new FileReader();
          reader.onloadend = () => resolve(reader.result);
          reader.readAsDataURL(file);
        });
        if (immersiveMode !== m) return;
        if (src) appendImage(src);
        else m.error = '图片读取失败';
      }
    } catch { m.error = '图片读取失败'; }
    finally {
      m.imageReading = false;
      if (immersiveMode === m) renderImmersiveOverlay();
    }
  };

  const inpEl = document.getElementById('imChatInput');
  const autoResize = () => {
    if (!inpEl || m.inputHeight) return;
    inpEl.style.height = 'auto';
    inpEl.style.height = Math.min(Math.max(48, inpEl.scrollHeight), Math.round(window.innerHeight * 0.32)) + 'px';
  };
  const resizer = document.getElementById('imInputResizer');
  if (resizer && inpEl) {
    resizer.onmousedown = (ev) => {
      ev.preventDefault();
      const startY = ev.clientY;
      const startH = inpEl.getBoundingClientRect().height;
      const maxH = Math.round(window.innerHeight * 0.55);
      const onMove = (me) => {
        const nextH = Math.max(48, Math.min(maxH, Math.round(startH + (startY - me.clientY))));
        m.inputHeight = nextH;
        inpEl.style.height = nextH + 'px';
      };
      const onUp = () => {
        window.removeEventListener('mousemove', onMove);
        window.removeEventListener('mouseup', onUp);
      };
      window.addEventListener('mousemove', onMove);
      window.addEventListener('mouseup', onUp);
    };
  }
  if (inpEl) {
    inpEl.value = m.draftText || '';
    if (hadFocus) {
      inpEl.focus();
      if (prevSelStart !== null && prevSelEnd !== null) {
        try { inpEl.setSelectionRange(prevSelStart, prevSelEnd); } catch (_) {}
      }
    }
    inpEl.oninput = () => {
      m.draftText = inpEl.value;
      saveImmersiveResume(m);
      autoResize();
    };
    autoResize();
    inpEl.onpaste = (e) => {
      const items = (e.clipboardData && e.clipboardData.items) || [];
      const files = Array.from(items).filter(it => it.type?.startsWith('image/')).map(it => it.getAsFile()).filter(Boolean);
      if (files.length) { e.preventDefault(); readImages(files); }
    };
  }

  const exit = () => {
    if (locked) return;
    if (typeof _finishUnifiedTrainingOnExit === 'function') _finishUnifiedTrainingOnExit(m);
    const saved = flushResume();
    immersiveMode = null;
    const ov = document.getElementById('immersiveOverlayRoot');
    if (ov) ov.remove();
    if (isCheck) closeLessonCheck();
    saved.then(() => fetchState());
  };
  if (typeof _bindUnifiedBarEvents === 'function') _bindUnifiedBarEvents(m);
  document.getElementById('btnImExit').onclick = exit;
  if (isCheck) bindLessonCheck(root, m, inpEl, exit, locked);
  const sendNow = () => {
    if (locked || m.busy || m.advancing) return;
    const inp = document.getElementById('imChatInput');
    const val = inp ? inp.value.trim() : '';
    const img = m.pendingImages || [];
    if (isCheck) {
      if (!val && !img.length) { m.error = '请填写答案或附上作答图片'; renderImmersiveOverlay(); return; }
      runLessonCheck(m, 'submit', val);
      return;
    }
    if (!val && !img.length) return;
    flushResume();
    if (inp) inp.value = '';
    _sendImmersiveMessage(val, img);
  };
  const btnSend = document.getElementById('btnImSend');
  if (btnSend) btnSend.onclick = sendNow;
  if (inpEl) {
    inpEl.onkeydown = (e) => {
      if (e.isComposing || e.keyCode === 229) return;
      if (m.ctrlEnterSend) {
        if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); sendNow(); }
      } else {
        if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); sendNow(); }
      }
    };
  }
  const chkCtrl = document.getElementById('chkImCtrlEnter');
  if (chkCtrl) {
    chkCtrl.onchange = () => {
      m.ctrlEnterSend = !!chkCtrl.checked;
      renderImmersiveOverlay();
    };
  }
  const btnPickImg = document.getElementById('btnImPickImg');
  const fileImg = document.getElementById('imImgFile');
  if (btnPickImg && fileImg) {
    btnPickImg.onclick = () => fileImg.click();
    fileImg.onchange = () => {
      const files = Array.from(fileImg.files || []);
      fileImg.value = '';
      readImages(files);
    };
  }
  const openImgPreviewModal = (src) => {
    if (!src) return;
    let pv = document.getElementById('imImgLightbox');
    if (pv) pv.remove();
    pv = document.createElement('div');
    pv.id = 'imImgLightbox';
    pv.style.cssText = 'position:fixed;inset:0;z-index:10050;background:rgba(15,24,20,0.78);display:flex;align-items:center;justify-content:center;padding:24px;cursor:zoom-out';
    pv.innerHTML = '<img src="' + esc(src) + '" style="max-width:92vw;max-height:88vh;border-radius:8px;box-shadow:0 8px 32px rgba(0,0,0,0.45);background:#fff" />';
    pv.onclick = () => pv.remove();
    document.body.appendChild(pv);
  };
  root.querySelectorAll('[data-im-preview]').forEach(el => {
    el.onclick = () => openImgPreviewModal(m.pendingImages[Number(el.dataset.imPreview)]);
  });
  root.querySelectorAll('[data-im-remove]').forEach(el => {
    el.onclick = () => {
      if (locked) return;
      m.pendingImages.splice(Number(el.dataset.imRemove), 1);
      renderImmersiveOverlay();
    };
  });
  const loadCameraDevices = async () => {
    try {
      const r = await postAction({ type: 'camera_devices' });
      if (r && r.ok && Array.isArray(r.devices)) {
        m.cameraDevices = r.devices;
        if (!m.selectedCamera && r.devices.length) m.selectedCamera = r.devices[0].id;
      }
    } catch (_) {}
    renderImmersiveOverlay();
  };
  const btnCamera = document.getElementById('btnImCamera');
  if (btnCamera) {
    btnCamera.onclick = async () => {
      m.cameraOpen = !m.cameraOpen;
      if (m.cameraOpen && (!m.cameraDevices || !m.cameraDevices.length)) {
        renderImmersiveOverlay();
        await loadCameraDevices();
      } else {
        renderImmersiveOverlay();
      }
    };
  }
  const camSel = document.getElementById('imCameraSelect');
  if (camSel) {
    camSel.onchange = () => { m.selectedCamera = camSel.value; };
  }
  const btnCamRefresh = document.getElementById('btnImCamRefresh');
  if (btnCamRefresh) btnCamRefresh.onclick = () => loadCameraDevices();
  const btnCamClose = document.getElementById('btnImCamClose');
  if (btnCamClose) btnCamClose.onclick = () => { m.cameraOpen = false; renderImmersiveOverlay(); };
  const doCameraShot = async () => {
    if (locked || m.busy || m.advancing) return;
    m.cameraBusy = true; m.error = ''; renderImmersiveOverlay();
    try {
      const r = await postAction({ type: 'camera_capture', camera: m.selectedCamera || '' });
      if (r && r.ok && r.image) {
        m.cameraPreview = r.image;
      } else {
        m.error = (r && r.error) || '拍照失败，请检查摄像头权限或切换设备。';
      }
    } catch (e) {
      m.error = '拍照请求异常：' + String((e && e.message) || e);
    }
    m.cameraBusy = false;
    renderImmersiveOverlay();
  };
  const btnCamShot = document.getElementById('btnImCamShot');
  if (btnCamShot) btnCamShot.onclick = doCameraShot;
  const btnCamRetake = document.getElementById('btnImCamRetake');
  if (btnCamRetake) btnCamRetake.onclick = doCameraShot;
  const camPreviewImg = document.getElementById('imCamPreviewImg');
  if (camPreviewImg) camPreviewImg.onclick = () => openImgPreviewModal(m.cameraPreview);
  const btnCamPreview = document.getElementById('btnImCamPreview');
  if (btnCamPreview) btnCamPreview.onclick = () => openImgPreviewModal(m.cameraPreview);
  const btnCamUse = document.getElementById('btnImCamUse');
  if (btnCamUse) {
    btnCamUse.onclick = () => {
      if (locked || m.busy || !m.cameraPreview || m.advancing) return;
      if (!appendImage(m.cameraPreview)) { renderImmersiveOverlay(); return; }
      m.cameraPreview = '';
      m.cameraOpen = false;
      renderImmersiveOverlay();
    };
  }
  root.querySelectorAll('[data-im-quick]').forEach(btn => {
    btn.onclick = () => {
      const q = btn.getAttribute('data-im-quick') || '';
      if (q) _sendImmersiveMessage(q, m.pendingImages || []);
    };
  });
  root.querySelectorAll('[data-im-sym]').forEach(btn => {
    btn.onclick = () => {
      if (!inpEl) return;
      const sym = btn.getAttribute('data-im-sym') || '';
      const s = inpEl.selectionStart || 0;
      const e = inpEl.selectionEnd || 0;
      const next = inpEl.value.slice(0, s) + sym + inpEl.value.slice(e);
      if (isCheck && next.length > 8000) return;
      inpEl.value = next;
      m.draftText = inpEl.value;
      saveImmersiveResume(m);
      const pos = s + sym.length;
      inpEl.focus();
      try { inpEl.setSelectionRange(pos, pos); } catch (_) {}
    };
  });

  if (isLesson) {
    const noteInp = document.getElementById('imLessonNoteInput');
    if (noteInp) {
      noteInp.oninput = () => { m.noteDraft = noteInp.value; };
    }
    const btnSaveNote = document.getElementById('btnImSaveNote');
    if (btnSaveNote) {
      btnSaveNote.onclick = async () => {
        if (btnSaveNote.disabled) return;
        btnSaveNote.disabled = true;
        const text = (noteInp ? noteInp.value : m.noteDraft) || '';
        const r = await postAction({
          type: 'lesson_save_note', subject: m.subject, module_id: m.moduleId, lesson_id: m.lessonId, note: text,
        });
        if (immersiveMode !== m) return;
        if (r && r.ok) {
          if (r[m.subject]) state[m.subject] = r[m.subject];
          m.noteDraft = text;
          m.noteStatus = '笔记已保存';
          if (m.lesson) m.lesson.note = text;
        } else {
          m.error = (r && r.error) || '保存笔记失败';
        }
        renderImmersiveOverlay();
      };
    }
    const btnToggleDone = document.getElementById('btnImLessonToggleDone');
    if (btnToggleDone) {
      btnToggleDone.onclick = async () => {
        if (btnToggleDone.disabled) return;
        btnToggleDone.disabled = true;
        const actionType = m.lessonPassed ? 'lesson_reset' : 'lesson_complete';
        const r = await postAction({
          type: actionType, subject: m.subject, module_id: m.moduleId, lesson_id: m.lessonId,
          passed_by: 'manual', note: (noteInp ? noteInp.value : m.noteDraft) || '',
        });
        if (immersiveMode !== m) return;
        if (r && r.ok) {
          if (r[m.subject]) state[m.subject] = r[m.subject];
          m.lessonPassed = !m.lessonPassed;
          if (m.lesson) m.lesson.status = m.lessonPassed ? 'done' : 'todo';
          if (Array.isArray(m.lessons)) {
            const curRow = m.lessons.find(x => x.id === m.lessonId);
            if (curRow) curRow.status = m.lessonPassed ? 'done' : 'todo';
          }
          renderImmersiveOverlay();
        } else {
          m.error = (r && r.error) || '更新课时状态失败';
          renderImmersiveOverlay();
        }
      };
    }
    const btnWrong = document.getElementById('btnImLessonWrong');
    if (btnWrong) {
      if (m.wrongLogged) btnWrong.disabled = true;
      btnWrong.onclick = async () => {
        if (m.wrongLogged || btnWrong.disabled) return;
        btnWrong.disabled = true;
        const lastAi = [...(m.messages || [])].reverse().find(x => x.role === 'ai');
        const detail = lastAi ? String(lastAi.text || '').slice(0, 400) : '';
        const r = await postAction({
          type: 'lesson_record_wrong', subject: m.subject, module_id: m.moduleId, lesson_id: m.lessonId,
          title: (m.lesson && m.lesson.title) || m.lessonId, detail,
        });
        if (immersiveMode !== m) return;
        if (r && r.ok) {
          if (r[m.subject]) state[m.subject] = r[m.subject];
          m.wrongLogged = true;
          renderImmersiveOverlay();
        } else {
          m.error = (r && r.error) || '记入错题本失败';
          renderImmersiveOverlay();
        }
      };
    }
    const btnNextL = document.getElementById('btnImNextLesson');
    if (btnNextL && m.nextLesson) {
      btnNextL.onclick = () => {
        if (m.busy) { m.error = '授课教师正在回复，请稍候再切换课时。'; renderImmersiveOverlay(); return; }
        openImmersiveLesson(m.subject, m.moduleId, m.nextLesson.id, { curMod: m.curMod, autoStart: true });
      };
    }
    const btnToPrac = document.getElementById('btnImLessonToPractice');
    if (btnToPrac) {
      btnToPrac.onclick = () => {
        if (m.busy) { m.error = '授课教师正在回复，请稍候再切换。'; renderImmersiveOverlay(); return; }
        const subj = m.subject, mid = m.moduleId, cm = m.curMod;
        immersiveMode = null;
        const ov = document.getElementById('immersiveOverlayRoot');
        if (ov) ov.remove();
        openImmersivePractice(subj, mid, cm, true);
      };
    }
    root.querySelectorAll('[data-im-jump-lesson]').forEach(btn => {
      btn.onclick = () => {
        if (m.busy) { m.error = '授课教师正在回复，请稍候再切换课时。'; renderImmersiveOverlay(); return; }
        const targetId = btn.getAttribute('data-im-jump-lesson') || '';
        if (targetId && targetId !== m.lessonId) {
          openImmersiveLesson(m.subject, m.moduleId, targetId, { curMod: m.curMod, autoStart: true });
        }
      };
    });
  }

  if (isPractice && !m.detached) {
    _bindBasicModeToggles(root);
    const btnSkipQ = document.getElementById('btnImSkipQuestion');
    if (btnSkipQ) {
      btnSkipQ.onclick = async () => {
        if (locked || m.genBusy || m.busy || m.advancing) return;
        m.advancing = true;
        btnSkipQ.disabled = true;
        let r;
        try {
          r = await postAction({ type: 'practice_stage_exercise', subject: m.subject, module_id: m.moduleId, exercise_id: m.currentExercise && m.currentExercise.id });
        } catch (err) {
          m.error = String(err.message || err);
        }
        m.advancing = false;
        if (immersiveMode !== m) return;
        if (!r || !r.ok) {
          m.error = m.error || (r && r.error) || '暂存失败，请重试。';
          renderImmersiveOverlay();
          return;
        }
        if (r[m.subject]) state[m.subject] = r[m.subject];
        m.queue = (r[m.subject] && r[m.subject].exercise_queue) || [];
        m.currentExercise = r.exercise || null;
        m.teacherConfirmed = false;
        m.sentRefKey = null;
        m.refText = (m.currentExercise && m.currentExercise.stem) || '';
        m.draftText = '';
        m.pendingImages = [];
        m.cameraPreview = '';
        m.messages.push({ role: 'ai', text: '这题已暂存，之后可在「暂存题目」页面取消暂存并立即加入题目池。建议把难度调低一些，再继续练习。' });
        renderImmersiveOverlay();
      };
    }
    const btnNextQ = document.getElementById('btnImNextQuestion');
    if (btnNextQ) {
      btnNextQ.onclick = async () => {
        if (locked || m.genBusy || m.busy || m.advancing) return;
        if (!Array.isArray(m.queue) || !m.queue.length) return;
        m.advancing = true;
        m.error = '';
        btnNextQ.disabled = true;
        let r;
        try {
          r = await postAction({
            type: 'practice_next_exercise', subject: m.subject, module_id: m.moduleId,
            exercise_id: m.currentExercise && m.currentExercise.id,
          });
        } catch (err) {
          m.error = String(err.message || err);
        } finally {
          m.advancing = false;
        }
        if (immersiveMode !== m) { fetchState(); return; }
        if (!r || !r.ok || !r.exercise) {
          m.error = m.error || (r && r.error) || state.practice_changed;
          if (r && r[m.subject]) {
            state[m.subject] = r[m.subject];
            m.queue = r[m.subject].exercise_queue || [];
          }
          renderImmersiveOverlay();
          return;
        }
        state[m.subject] = r[m.subject];
        m.queue = r[m.subject].exercise_queue.slice();
        const nextEx = r.exercise;
        const draft = document.getElementById('imChatInput');
        if (draft) draft.value = '';
        m.draftText = '';
        m.pendingImages = [];
        m.cameraPreview = '';
        m.currentExercise = nextEx;
        m.questionNumber = (m.questionNumber || 1) + 1;
        saveImmersiveResume(m, true);
        m.refText = (nextEx && nextEx.stem) || '';
        m.teacherConfirmed = false;
        m.sentRefKey = null;
        if (typeof _onUnifiedNextQuestion === 'function') _onUnifiedNextQuestion(m);
        m.messages.push({
          role: 'ai',
          text: '已进入下一题（待练队列剩余 ' + m.queue.length + ' 题）。',
        });
        renderImmersiveOverlay();
      };
    }
    const cntInp = document.getElementById('imBatchCount');
    if (cntInp) {
      cntInp.onchange = () => {
        m.batchCount = Math.max(1, Math.min(10, parseInt(cntInp.value || '1', 10) || 1));
        cntInp.value = String(m.batchCount);
      };
    }
    document.getElementById('btnImNextAI').onclick = async () => {
      // 旧 DOM 上的点击事件可能在重绘前再次触发，避免并发请求交错写入题目状态。
      if (locked || m.genBusy || m.busy || m.advancing) return;
      const cnt = Math.max(1, Math.min(10, parseInt((document.getElementById('imBatchCount') && document.getElementById('imBatchCount').value) || '1', 10) || 1));
      m.batchCount = cnt;
      const prompt = questionPrompts.get(m.moduleId) || '';
      if (!Array.isArray(m.queue)) m.queue = [];
      const curExNow = m.currentExercise || (state && state[m.subject] && state[m.subject].current_exercise) || null;
      const hadCurrent = !!(curExNow && curExNow.stem);
      const genActionMap = {
        oep: 'oep_generate_exercise',
        physics: 'phys_generate_exercise',
        chinese: 'chn_generate_exercise',
        chemistry: 'chem_generate_exercise',
        biology: 'bio_generate_exercise',
        gaokao_english: 'gke_generate_exercise',
      };
      const actType = genActionMap[m.subject] || 'oep_generate_exercise';
      pauseTrainingSpan();
      m.genBusy = true; m.error = ''; renderImmersiveOverlay();
      let okCnt = 0;
      let fallbackCnt = 0;
      let lastAiErr = '';
      const trainingPayload = typeof _buildTrainingGenPayload === 'function' ? _buildTrainingGenPayload(m) : {};
      for (let i = 0; i < cnt; i++) {
        let r = null;
        try {
          r = await postAction({
            type: actType, question_prompt: prompt,
            subject: m.subject,
            module_id: m.moduleId,
            use_ai: true,
            keep_current: !!(hadCurrent || okCnt > 0),
            ...trainingPayload,
          });
        } catch (e) {
          m.error = '生成请求失败：' + String((e && e.message) || e);
          break;
        }
        if (immersiveMode !== m) { fetchState(); return; }
        const newEx = (r && r.exercise) || (r && r[m.subject] && r[m.subject].current_exercise) || null;
        if (r && r.ok && newEx) {
          if (++okCnt === 1) clearPrompt(m.moduleId, prompt);
          if (newEx.source && newEx.source !== 'ai') {
            fallbackCnt++;
            if (newEx.ai_error) lastAiErr = String(newEx.ai_error);
          }
          if (r[m.subject]) state[m.subject] = r[m.subject];
          if (!hadCurrent && okCnt === 1) {
            m.currentExercise = newEx;
            m.questionNumber = 1;
            saveImmersiveResume(m, true);
            m.refText = newEx.stem || '';
          } else if (r[m.subject] && Array.isArray(r[m.subject].exercise_queue)) {
            m.queue = r[m.subject].exercise_queue.slice();
          } else {
            m.queue.push(newEx);
          }
        } else {
          m.error = (r && r.error) || ('第 ' + (i + 1) + ' 题生成失败');
          break;
        }
      }
      m.genBusy = false;
      resumeTrainingSpan();
      if (okCnt > 0 && hadCurrent) {
        m.messages.push({
          role: 'ai',
          text: '已按当前难度/创新度生成 ' + okCnt + ' 道新题并加入待练队列（共 ' + m.queue.length + ' 题）' +
            (fallbackCnt > 0 ? '（其中 ' + fallbackCnt + ' 题已自动降级为本地题库' + (lastAiErr ? '：' + lastAiErr : '') + '）' : '') +
            '，当前题目由授课教师确认完成后可在右上角点击「下一题」进入。',
        });
      } else if (fallbackCnt > 0 && !m.error) {
        m.error = '提示：出题未能调用模型（' + (lastAiErr || '请检查「模型与上下文」中的出题模型配置') + '），已自动降级为本地题库。';
      }
      renderImmersiveOverlay();
    };
    const btnDisp = document.getElementById('btnImDispute');
    if (btnDisp) {
      btnDisp.onclick = async () => {
        if (btnDisp.disabled) return;
        btnDisp.disabled = true;
        const dispActionMap = {
          oep: 'oep_dispute_exercise',
          physics: 'phys_dispute_exercise',
          chinese: 'chn_dispute_exercise',
          chemistry: 'chem_dispute_exercise',
          biology: 'bio_dispute_exercise',
          gaokao_english: 'gke_dispute_exercise',
        };
        try {
          const r = await postAction({ type: dispActionMap[m.subject] || 'oep_dispute_exercise', subject: m.subject, module_id: m.moduleId, exercise_id: m.currentExercise && m.currentExercise.id });
          if (r && r.ok) {
            if (r.oep) state.oep = r.oep;
            if (r.physics) state.physics = r.physics;
            if (r.chinese) state.chinese = r.chinese;
            if (r.chemistry) state.chemistry = r.chemistry;
            if (r.biology) state.biology = r.biology;
            if (r.gaokao_english) state.gaokao_english = r.gaokao_english;
            const nextCur = (state[m.subject] && (state[m.subject].current_exercise || (Array.isArray(state[m.subject].exercises) && state[m.subject].exercises[0]))) || r.exercise;
            if (nextCur) m.currentExercise = nextCur;
          } else {
            m.error = (r && r.error) || '标记异议失败，请稍后重试。';
          }
        } catch (err) {
          m.error = '标记异议失败：' + String((err && err.message) || err);
        } finally {
          renderImmersiveOverlay();
        }
      };
    }
  }
}

"""
