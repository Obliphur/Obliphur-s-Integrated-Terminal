"""高考物理模块视图。"""

JS_PHYSICS = r"""let physStatusMsg = '';
function renderPhysicsModuleView(area) {
  const phy = (state && state.physics) || {};
  const modules = phy.modules || [];
  const sel = phy.selected_module || 'P03';
  const curMod = modules.find(m => m.id === sel) || { id: sel, name: '牛顿运动定律与典型模型', scope: '' };
  const idx = phy.current_index;
  const entries = (idx && idx.entries) || [];
  const memEntries = entries.filter(e => e.kind === 'memory');
  const ktEntries = entries.filter(e => e.kind !== 'memory');
  const memSet = new Set(phy.memorized_ids || []);
  const ex = phy.current_exercise;
  const physSubmitKey = ex ? ('phys:' + ex.id) : '';
  const physSubmitting = !!(physSubmitKey && gaokaoSubmitBusy.has(physSubmitKey));
  const stats = phy.stats || {};

  let html = '<div class="card">' +
    '<div class="card-hdr">' +
      '<div><div class="card-title">' + esc(curMod.id + ' · ' + curMod.name) + '</div>' +
      '<div class="dim">' + esc(curMod.scope || '') + '</div></div>' +
      '<div class="row">' +
        '<span class="pill">本模块作答 ' + (stats.module_correct || 0) + '/' + (stats.module_attempts || 0) + '</span>' +
        promptField(sel) + '<button class="btn btn-primary" id="btnPhysEnterPractice">进入沉浸刷题</button>' + targetGuideButton +
        '<button class="btn" id="btnPhysAskTeacher">进入授课教师对话</button>' +
      '</div>' +
    '</div>' +
    '<div class="row" style="gap:4px">' +
      modules.map(m =>
        '<button class="btn ' + (m.id === sel ? 'btn-primary' : '') + '" style="padding:3px 8px;font-size:12px" data-phys-mod="' + esc(m.id) + '">' + _moduleBtnInner(m, phy.course_track) + '</button>'
      ).join('') +
    '</div>' +
    (physStatusMsg ? '<div class="ok-banner">' + esc(physStatusMsg) + '</div>' : '') +
  '</div>';

  // 物理连续微课流（概念规律 + 典型模型 + 必背二级结论打包课）
  html += _renderGaokaoCourseTrackCard('physics', phy, curMod, {
    genBtnId: 'btnPhysGenIdxAI',
    subtitle: '概念规律、经典物理模型与必背二级结论口诀自动编排为连续微课，支持推导验证与防坑微检验。',
  });

  // 双轴自适应练习与过程评估
  html += '<div class="card"><div class="card-hdr"><div class="card-title">双轴自适应练习（难度 / 创新度）</div>' +
    '<div class="row">' +
      _basicModeCtrlHtml('physics', phy) +
      '<button class="btn btn-primary" id="btnPhysGenExAI">AI 出题</button>' +
    '</div></div>';

  if (!ex) {
    html += '<div class="dim">点击「AI 出题」开始本模块训练。</div>';
  } else {
    if (ex.diagram_svg) {
      html += '<div style="margin:8px 0;overflow-x:auto">' + ex.diagram_svg + '</div>';
    }
    html += promptBadge(ex) + '<div class="exchange-prompt"><strong>题干</strong>（难度 ' + ex.difficulty + ' · 创新度 ' + ex.novelty + (ex.disputed ? ' · 已标记异议' : '') + '）\n' + renderSimpleMd(ex.stem || '') + '</div>' +
      _gaokaoChoiceOptionsHtml(ex);
    html += '<div class="grid-2">' +
      '<input class="input" id="physAnsInput" value="' + esc(ex.user_answer || '') + '" placeholder="输入最终答案…" />' +
      '<div class="row"><button class="btn btn-primary" id="btnPhysSubmitEx"' + ((ex.submitted || physSubmitting) ? ' disabled' : '') + '>' + (ex.submitted ? '已完成阅卷' : (physSubmitting ? '正在阅卷…' : '提交答案')) + '</button>' +
      '<button class="btn" id="btnPhysAskEx">带题问教师</button>' +
      (!ex.disputed ? '<button class="btn btn-err" id="btnPhysDispute">标记题目异议</button>' : '') + '</div>' +
    '</div>';
    html += '<textarea class="textarea" id="physProcInput" rows="3" placeholder="选填：写下模型识别、受力/能量/动量方程与临界判断，提交后可获得过程评估…">' + esc(ex.user_process || '') + '</textarea>';
    if (ex.submitted) {
      html += '<div class="' + (ex.is_correct ? 'ok-banner' : 'err-banner') + '">' +
        (ex.is_correct ? '答案正确！' : ('答案不匹配，参考答案：' + renderSimpleMd(ex.expected_answer || ''))) + '</div>';
      if (ex.solution) html += '<div class="exchange-reply"><strong>参考解析</strong>\n' + renderSimpleMd(ex.solution) + '</div>';
      if (ex.process_feedback) html += '<div class="exchange-reply"><strong>过程评估</strong>\n' + renderSimpleMd(ex.process_feedback) + '</div>';
    }
  }
  html += '</div>';
  html += _gaokaoWrongBookHtml('physics', phy);
  area.innerHTML = html;
  bindPracticeDrafts(ex, 'physAnsInput', 'physProcInput');
  _bindGaokaoWrongBook(area, 'physics', phy);

  document.querySelectorAll('[data-phys-mod]').forEach(btn => {
    btn.onclick = async () => {
      physStatusMsg = '';
      await postAction({ type: 'phys_select_module', module_id: btn.getAttribute('data-phys-mod') });
      await fetchState();
    };
  });
  if ($('btnPhysEnterPractice')) $('btnPhysEnterPractice').onclick = () => openImmersivePractice('physics', sel, curMod, true);
  $('btnPhysAskTeacher').onclick = () => {
    askTeacherWithContext('physics', '我正在复习高考物理 ' + curMod.id + '「' + curMod.name + '」（' + curMod.scope + '），请帮我梳理核心物理模型、临界条件与高频易错点。');
  };
  _bindGaokaoCourseTrack(area, 'physics', phy, curMod, {
    genBtnId: 'btnPhysGenIdxAI',
    memToggleAction: 'phys_toggle_memorized',
    memToggleField: 'entry_id',
    onGenerate: async (autoOpen) => {
      physStatusMsg = '正在依据课标与教研要点编排本章物理连续课表…'; renderMain();
      const r = await postAction({ type: 'phys_generate_index', module_id: sel, use_ai: true });
      physStatusMsg = (r && r.ok) ? '本章物理连续课表已更新。' : ('生成失败：' + ((r && r.error) || '未知错误'));
      await fetchState();
      if (autoOpen && r && r.ok) {
        const firstId = state.physics && state.physics.course_track && state.physics.course_track.next_lesson_id;
        if (firstId) openImmersiveLesson('physics', sel, firstId, { curMod, autoStart: true });
      }
    },
  });
  $('btnPhysGenExAI').onclick = async () => {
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
      if (!ans.trim()) {
        _gaokaoEndSubmit(physSubmitKey);
        physStatusMsg = '请先输入答案';
        renderMain();
        return;
      }
      physStatusMsg = '正在阅卷评估…';
      renderMain();
      let ok = false;
      try {
        const r = await postAction({
          type: 'phys_submit_exercise',
          exercise_id: ex.id,
          module_id: sel,
          answer: ans,
          process: proc,
        });
        if (r && r.ok) {
          ok = true;
          physStatusMsg = '';
          await fetchState();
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
      askTeacherWithContext('physics', '我在做高考物理 ' + curMod.id + ' 这道题，请先帮我做模型识别并给轻提示：\n题干：' + questionContext(ex) + '\n我的思路：' + ($('physProcInput').value || '（暂无）'));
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
