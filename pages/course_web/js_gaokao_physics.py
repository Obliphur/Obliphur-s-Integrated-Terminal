"""高考物理模块视图。"""

JS_PHYSICS = r"""let physStatusMsg = '';
function renderPhysicsModuleView(area) {
  const phy = (state && state.physics) || {};
  const modules = phy.modules || [];
  const sel = phy.selected_module || 'P03';
  const curMod = modules.find(m => m.id === sel) || { id: sel, name: '牛顿运动定律与典型模型', scope: '' };
  const ex = phy.current_exercise;
  const physSubmitKey = ex ? ('phys:' + ex.id) : '';
  const physSubmitting = !!(physSubmitKey && gaokaoSubmitBusy.has(physSubmitKey));
  const stats = phy.stats || {};
  const tab = _gaokaoEffectiveTab('physics');
  const runGen = async (autoOpen) => {
    physStatusMsg = '正在依据课标与教研要点编排本章物理连续课表…'; renderMain();
    const r = await postAction({ type: 'phys_generate_index', module_id: sel, use_ai: true });
    const genMsg = (r && r.ok) ? '本章物理连续课表已更新。' : ('生成失败：' + ((r && r.error) || '未知错误'));
    await fetchState();
    if (!_gaokaoIndexStillCurrent('physics', sel)) return;
    physStatusMsg = genMsg;
    renderMain();
    if (autoOpen && r && r.ok) {
      const firstId = state.physics && state.physics.course_track && state.physics.course_track.next_lesson_id;
      if (firstId) openImmersiveLesson('physics', sel, firstId, { curMod, autoStart: true });
    }
  };
  const trackOpts = {
    genBtnId: 'btnPhysGenIdxAI',
    subtitle: '概念规律、经典物理模型与必背二级结论口诀自动编排为连续微课，支持推导验证与防坑微检验。',
  };

  let html = '';
  if (tab === 'outline') {
    html = _renderGaokaoOutlineHtml({ subjectKey: 'physics', sub: phy, curMod, modules, modAttr: 'data-phys-mod', statusMsg: physStatusMsg, trackOpts });
  } else if (tab === 'archive') {
    html = _renderGaokaoArchiveHtml({ subjectKey: 'physics', sub: phy, curMod });
  } else if (tab === 'practice') {
    html = (physStatusMsg ? '<div class="ok-banner">' + esc(physStatusMsg) + '</div>' : '') +
      _acWrongRetryBannerHtml('physics', ex) +
      '<div class="card">' +
        '<div class="card-hdr">' +
          '<div><div class="card-title">双轴自适应练习 · ' + esc(curMod.id + ' ' + curMod.name) + '</div>' +
          '<div class="dim">支持模型识别、受力/能量/动量方程与过程评估。</div></div>' +
          '<div class="row">' +
            '<span class="pill">本模块作答 ' + (stats.module_correct || 0) + '/' + (stats.module_attempts || 0) + '</span>' +
            '<button class="btn" id="btnPhysAskTeacher">问教师</button>' +
            '<button class="btn btn-primary" id="btnPhysEnterPractice">进入沉浸刷题</button>' +
          '</div>' +
        '</div>' +
        '<div class="gk-ctrl-bar">' +
          '<div class="gk-ctrl-group">' + _basicModeCtrlHtml('physics', phy) + targetGuideButton + '</div>' +
          '<div class="gk-ctrl-group">' + promptField(sel) + '<button class="btn btn-primary" id="btnPhysGenExAI">AI 出题</button></div>' +
        '</div>';
    if (!ex) {
      html += '<div class="gk-empty">本模块还没有题目，点击右上角「AI 出题」开始单题精练，或点「进入沉浸刷题」。</div>';
    } else {
      const exView = _acMergePendingExercise('physics', ex);
      html += renderQuestionMediaHtml(ex) + promptBadge(ex) + '<div class="exchange-prompt"><strong>题干</strong>（难度 ' + ex.difficulty + ' · 创新度 ' + ex.novelty + (ex.disputed ? ' · 已标记异议' : '') + '）\n' + renderSimpleMd(ex.stem || '') + '</div>' +
        _gaokaoChoiceOptionsHtml(ex) +
        renderAnswerComposerHtml({
          subjKey: 'physics', ex: exView,
          noteInputId: 'physAnsInput', procInputId: 'physProcInput',
          submitBtnId: 'btnPhysSubmitEx', askBtnId: 'btnPhysAskEx', disputeBtnId: 'btnPhysDispute',
          notePlaceholder: '补充说明或终答，选填',
          procPlaceholder: '仅在需要补充模型识别/受力/能量方程时填写…',
          submitted: !!ex.submitted, submitting: physSubmitting,
          askLabel: '带题问教师',
        });
      if (ex.submitted) {
        html += '<div class="' + (ex.is_correct ? 'ok-banner' : 'err-banner') + '">' +
          (ex.is_correct ? '答案正确！' : ('答案不匹配，参考答案：' + renderSimpleMd(ex.expected_answer || ''))) + '</div>';
        if (ex.solution) html += '<div class="exchange-reply"><strong>参考解析</strong>\n' + renderSimpleMd(ex.solution) + '</div>';
        if (ex.process_feedback) html += '<div class="exchange-reply"><strong>过程评估</strong>\n' + renderSimpleMd(ex.process_feedback) + '</div>';
      }
    }
    html += '</div>';
  } else {
    html = _renderGaokaoTodayHtml({
      subjectKey: 'physics', sub: phy, curMod,
      statusMsg: physStatusMsg,
      enterPracticeId: 'btnPhysEnterPractice',
      askTeacherId: 'btnPhysAskTeacher',
      practiceDesc: '覆盖物理模型识别、受力与能量动量方程及临界判断，支持过程评估与沉浸刷题。',
    });
  }

  area.innerHTML = html;
  _bindGaokaoTabActions(area, 'physics', curMod, runGen);
  if (tab === 'practice') {
    bindPracticeDrafts(ex, 'physAnsInput', 'physProcInput');
    bindAnswerComposer(area, {
      subjKey: 'physics', ex, noteInputId: 'physAnsInput', submitBtnId: 'btnPhysSubmitEx',
      onStatus: msg => { physStatusMsg = msg; },
      onSubmit: extra => { if ($('btnPhysSubmitEx')) $('btnPhysSubmitEx')._acExtra = extra; $('btnPhysSubmitEx')?.click(); },
    });
  }
  _bindGaokaoWrongBook(area, 'physics', phy);

  area.querySelectorAll('[data-phys-mod]').forEach(btn => {
    btn.onclick = async () => {
      physStatusMsg = '';
      await postAction({ type: 'phys_select_module', module_id: btn.getAttribute('data-phys-mod') });
      await fetchState();
    };
  });
  if ($('btnPhysEnterPractice')) $('btnPhysEnterPractice').onclick = () => openImmersivePractice('physics', sel, curMod, true);
  if ($('btnPhysAskTeacher')) $('btnPhysAskTeacher').onclick = () => {
    askTeacherWithContext('physics', '我正在复习高考物理 ' + curMod.id + '「' + curMod.name + '」（' + curMod.scope + '），请帮我梳理核心物理模型、临界条件与高频易错点。');
  };
  if (tab === 'outline') {
    _bindGaokaoCourseTrack(area, 'physics', phy, curMod, {
      genBtnId: 'btnPhysGenIdxAI',
      memToggleAction: 'phys_toggle_memorized',
      memToggleField: 'entry_id',
      onGenerate: runGen,
    });
  }
  if ($('btnPhysGenExAI')) $('btnPhysGenExAI').onclick = async () => {
    physStatusMsg = '正在出题…'; renderMain();
    const r = await postAction({
      type: 'phys_generate_exercise',
      module_id: sel,
      use_ai: true,
    });
    physStatusMsg = (r && r.ok) ? '' : ('出题失败：' + ((r && r.error) || '未知错误'));
    await fetchState();
  };
  if ($('btnPhysSubmitEx') && ex) {
    $('btnPhysSubmitEx').onclick = async () => {
      if (!_gaokaoBeginSubmit(physSubmitKey)) return;
      const ans = ($('physAnsInput') && $('physAnsInput').value) || '';
      const proc = ($('physProcInput') && $('physProcInput').value) || '';
      const pages = _acGetPages('physics', ex.id);
      const extra = $('btnPhysSubmitEx')._acExtra || {};
      $('btnPhysSubmitEx')._acExtra = null;
      if (!ans.trim() && !pages.length) {
        _gaokaoEndSubmit(physSubmitKey);
        physStatusMsg = '请先上传作答图片或填写补充文字';
        renderMain();
        return;
      }
      physStatusMsg = '正在阅卷评估…';
      renderMain();
      let ok = false;
      try {
        const media = _acBuildSubmitPayload('physics', ex, ans, proc);
        const r = await postAction(Object.assign({
          type: 'phys_submit_exercise',
          exercise_id: ex.id,
          module_id: sel,
          answer: ans,
          process: proc,
        }, media, extra));
        if (r && r.ok) {
          ok = true;
          const isPending = !!(r.exercise && (r.exercise.needs_rescan || r.exercise.needs_user_confirm || ['UNREADABLE', 'CONFLICT', 'QUESTION_INVALID'].includes(String(r.exercise.verdict || r.exercise.grading_verdict || '').toUpperCase())));
          if (isPending) {
            acPendingExerciseMap.set(_acDraftKey('physics', ex.id), {
              needs_rescan: !!r.exercise.needs_rescan,
              rescan_reason: r.exercise.rescan_reason || '',
              needs_user_confirm: !!r.exercise.needs_user_confirm,
              verdict: r.exercise.verdict || r.exercise.grading_verdict || '',
              transcription: r.exercise.transcription || '',
              transcription_diff: r.exercise.transcription_diff || '',
              conflict_detail: r.exercise.conflict_detail || '',
              invalid_reason: r.exercise.invalid_reason || '',
              process_feedback: r.exercise.process_feedback || '',
              user_image_refs: r.exercise.user_image_refs || r.exercise.first_image_refs || r.exercise.image_refs || [],
            });
            if (r.physics) state.physics = r.physics;
            physStatusMsg = r.exercise.needs_rescan ? '图片需重拍' : (r.exercise.needs_user_confirm ? '请核对识别转写' : (r.exercise.process_feedback || '请根据提示处理后再提交'));
            renderMain();
          } else {
            _acClearPages('physics', ex.id);
            physStatusMsg = '';
            if (r.physics) {
              state.physics = r.physics;
              renderMain();
            } else {
              await fetchState();
            }
          }
        } else {
          physStatusMsg = (r && r.error) || '提交失败';
        }
      } catch (err) {
        physStatusMsg = (err && err.message) || '提交失败';
      } finally {
        _gaokaoEndSubmit(physSubmitKey);
        if (!ok) renderMain();
      }
    };
  }
  if ($('btnPhysAskEx') && ex) {
    $('btnPhysAskEx').onclick = () => {
      askTeacherWithContext(
        'physics',
        '我在做高考物理 ' + curMod.id + ' 这道题，请先帮我做模型识别并给轻提示：\n题干：' + questionContext(ex) + '\n我的思路：' + ($('physProcInput').value || '（暂无）'),
        { exerciseId: ex.id, moduleId: sel, questionImageRefs: ex.question_image_refs || [] },
      );
    };
  }
  if ($('btnPhysDispute')) {
    $('btnPhysDispute').onclick = async () => {
      const r = await postAction({ type: 'phys_dispute_exercise', module_id: sel, exercise_id: ex.id });
      if (r && r.ok) { physStatusMsg = '已标记题目异议并从统计中排除。'; await fetchState(); }
    };
  }
}

"""
