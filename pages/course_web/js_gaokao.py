# -*- coding: utf-8 -*-
"""长期课程高考六科（数/理/化/生/语/英）模块视图与基础模式控件。"""

JS_GAOKAO = r"""async function openImmersivePractice(subjectKey, moduleId, curMod, autoGen) {
  const labelMap = {
    oep: '高考数学',
    physics: '高考物理',
    chinese: '高考语文',
    chemistry: '高考化学',
    biology: '高考生物',
    gaokao_english: '高考英语',
  };
  const genActionMap = {
    oep: 'oep_generate_exercise',
    physics: 'phys_generate_exercise',
    chinese: 'chn_generate_exercise',
    chemistry: 'chem_generate_exercise',
    biology: 'bio_generate_exercise',
    gaokao_english: 'gke_generate_exercise',
  };
  const setStatus = (msg) => {
    if (subjectKey === 'oep') oepStatusMsg = msg;
    else if (subjectKey === 'physics') physStatusMsg = msg;
    else if (subjectKey === 'chinese') chnStatusMsg = msg;
    else if (subjectKey === 'chemistry') chemStatusMsg = msg;
    else if (subjectKey === 'biology') bioStatusMsg = msg;
    else if (subjectKey === 'gaokao_english') gkeStatusMsg = msg;
  };
  const getSub = () => (state && state[subjectKey]) || {};
  const pickEx = (s) => (s && (s.current_exercise || (Array.isArray(s.exercises) && s.exercises[0]))) || null;
  let curEx = pickEx(getSub());
  let genErr = '';
  if (!curEx && autoGen) {
    setStatus('正在生成首道题目…'); renderMain();
    const r = await postAction({
      type: genActionMap[subjectKey] || 'oep_generate_exercise',
      subject: subjectKey,
      module_id: moduleId,
      use_ai: true,
    });
    if (r && r.ok) {
      setStatus('');
      if (r[subjectKey]) state[subjectKey] = r[subjectKey];
      if (r.oep) state.oep = r.oep;
      if (r.physics) state.physics = r.physics;
      curEx = r.exercise || pickEx(getSub());
    } else {
      genErr = '出题失败：' + ((r && r.error) || '未知错误');
      setStatus(genErr);
    }
  }
  const subObj = getSub();
  const subjLabel = subObj.label || labelMap[subjectKey] || subjectKey;
  const modId = (curMod && curMod.id) || moduleId || subObj.selected_module || subObj.active_module_id || '';
  const modName = (curMod && curMod.name) || '';
  const curQueue = Array.isArray(subObj.exercise_queue) ? subObj.exercise_queue.slice() : [];
  const confirmed = !!(curEx && curEx.teacher_confirmed);
  const initMsgs = [];
  if (confirmed) {
    initMsgs.push({
      role: 'ai',
      text: curQueue.length > 0
        ? '教师已确认本题完成！点击右上角「下一题」即可进入下一题（待练队列剩余 ' + curQueue.length + ' 题）。'
        : '教师已确认本题完成！可在右上角设置数量并点击「AI 生成题目」继续刷题。',
    });
  }
  immersiveMode = {
    kind: 'practice',
    subject: subjectKey,
    moduleId: modId,
    title: subjLabel + ' · ' + modId + (modName ? (' ' + modName) : '') + ' · 刷题',
    refText: (curEx && curEx.stem) || '',
    currentExercise: curEx,
    queue: curQueue,
    sentRefKey: null,
    teacherConfirmed: confirmed,
    messages: initMsgs,
    busy: false,
    error: genErr,
  };
  renderImmersiveOverlay();
}

function renderScienceModuleView(area, subjectKey) {
  const sub = (state && state[subjectKey]) || {};
  const modules = sub.modules || [];
  const defaultMod = subjectKey === 'physics' ? 'P01' : 'M01';
  const sel = sub.selected_module || defaultMod;
  const curMod = modules.find(m => m.id === sel) || modules[0] || { id: sel, name: '模块', scope: '' };
  const idx = sub.current_index;
  const ex = sub.current_exercise;
  const stats = sub.stats || {};
  const subjLabel = sub.label || (subjectKey === 'physics' ? '高考物理' : '高考数学');

  let html = '<div class="card">' +
    '<div class="card-hdr">' +
      '<div><div class="card-title">' + esc(curMod.id + ' · ' + curMod.name) + '</div>' +
      '<div class="dim">' + esc(curMod.scope || '') + '</div></div>' +
      '<div class="row">' +
        '<span class="pill">本模块作答 ' + (stats.module_correct || 0) + '/' + (stats.module_attempts || 0) + '</span>' +
        '<button class="btn btn-primary" id="btnEnterPractice">进入沉浸刷题</button>' +
      '</div>' +
    '</div>' +
    '<div class="row" style="gap:4px">' +
      modules.map(m =>
        '<button class="btn ' + (m.id === sel ? 'btn-primary' : '') + '" style="padding:3px 8px;font-size:12px" data-oep-mod="' + esc(m.id) + '">' + esc(m.id + ' ' + m.name) + '</button>'
      ).join('') +
    '</div>' +
    (oepStatusMsg ? '<div class="ok-banner">' + esc(oepStatusMsg) + '</div>' : '') +
  '</div>';

  // 按章知识与技巧索引
  html += '<div class="card"><div class="card-hdr"><div class="card-title">本章知识与技巧索引</div>' +
    '<div class="row">' +
      '<button class="btn btn-primary" id="btnOepGenIdxAI">AI 生成本章索引</button>' +
    '</div></div>';
  if (!idx || !(idx.entries || []).length) {
    html += '<div class="dim">尚未生成本章索引，可点击上方按钮按章生成。</div>';
  } else {
    html += '<div class="dim">版本：' + esc(idx.version || '') + ' · 来源：' + (idx.source === 'ai' ? 'AI' : '本地') + '</div>';
    (idx.entries || []).forEach(e => {
      html += '<div class="row" style="padding:6px 0;border-top:1px solid var(--border)">' +
        '<span class="badge">' + (e.kind === 'technique' ? '技巧' : '知识') + '</span>' +
        '<span>' + esc(e.name) + '</span>' +
        '<div class="spacer"></div>' +
        '<button class="btn" style="padding:3px 9px;font-size:12px" data-oep-teach="' + esc(e.name) + '">请教师精讲</button>' +
      '</div>';
    });
  }
  html += '</div>';
  area.innerHTML = html;

  const openPractice = (autoGen) => openImmersivePractice(subjectKey, sel, curMod, autoGen);

  document.querySelectorAll('[data-oep-mod]').forEach(btn => {
    btn.onclick = async () => {
      oepStatusMsg = '';
      await postAction({ type: 'oep_select_module', subject: subjectKey, module_id: btn.getAttribute('data-oep-mod') });
      await fetchState();
    };
  });
  $('btnEnterPractice').onclick = () => openPractice(true);
  $('btnOepGenIdxAI').onclick = async () => {
    oepStatusMsg = '正在生成本章索引…'; renderMain();
    const r = await postAction({ type: 'oep_generate_index', subject: subjectKey, module_id: sel, use_ai: true });
    oepStatusMsg = (r && r.ok) ? '本章索引已更新。' : ('生成失败：' + ((r && r.error) || '未知错误'));
    await fetchState();
  };
  document.querySelectorAll('[data-oep-teach]').forEach(btn => {
    btn.onclick = () => {
      const name = btn.getAttribute('data-oep-teach');
      const entriesText = (idx && idx.entries ? idx.entries.map(x => '- [' + (x.kind === 'technique' ? '技巧' : '知识') + '] ' + x.name).join('\n') : '');
      immersiveMode = {
        kind: 'teach',
        subject: subjectKey,
        moduleId: sel,
        title: subjLabel + ' · ' + curMod.id + ' · ' + name,
        refText: '**所属模块**：' + curMod.id + ' ' + curMod.name + '\n\n**考查范围**：' + (curMod.scope || '') + '\n\n**本章知识与技巧脉络**：\n' + entriesText,
        messages: [],
        busy: false,
        error: '',
      };
      renderImmersiveOverlay();
      _sendImmersiveMessage('请系统讲解「' + name + '」的核心概念、常见题型、思维触发点与易错点，并给一道典型例题。');
    };
  });
}

function _basicModeCtrlHtml(subjKey, obj, modId) {
  const on = !!(obj && obj.basic_mode);
  const mid = modId || (obj && (obj.selected_module || obj.active_module_id)) || '';
  const mt = (obj && obj.module_targets && mid && obj.module_targets[mid]) ? obj.module_targets[mid] : null;
  const baseD = (mt && mt.difficulty_target != null) ? mt.difficulty_target : ((obj && obj.difficulty_target) ?? 25);
  const baseN = (mt && mt.novelty_target != null) ? mt.novelty_target : ((obj && obj.novelty_target) ?? 20);
  const d = on ? Math.min(35, baseD) : baseD;
  const n = on ? Math.min(25, baseN) : baseN;
  const maxD = on ? 35 : 100;
  const maxN = on ? 25 : 100;
  return '<label class="row" style="gap:4px;cursor:pointer;font-size:12.5px" title="开启后难度上限 35、创新度上限 25，着重巩固必背基础清单；关闭后恢复原有进度">' +
    '<input type="checkbox" data-basic-mode-subj="' + esc(subjKey) + '" ' + (on ? 'checked' : '') + ' />' +
    '<span>基础模式</span></label>' +
    '<span class="pill" style="display:inline-flex;align-items:center;gap:6px;flex-wrap:wrap">' +
      '<label style="display:inline-flex;align-items:center;gap:4px;cursor:pointer">难度' +
        '<input type="range" min="0" max="' + maxD + '" step="5" value="' + d + '" style="width:72px" ' +
          'data-target-axis="difficulty" data-target-subj="' + esc(subjKey) + '" data-target-mod="' + esc(mid) + '" />' +
        '<span data-target-val="difficulty" style="min-width:22px;text-align:right">' + d + '</span>' +
      '</label>' +
      '<span style="opacity:.45">·</span>' +
      '<label style="display:inline-flex;align-items:center;gap:4px;cursor:pointer">创新度' +
        '<input type="range" min="0" max="' + maxN + '" step="5" value="' + n + '" style="width:72px" ' +
          'data-target-axis="novelty" data-target-subj="' + esc(subjKey) + '" data-target-mod="' + esc(mid) + '" />' +
        '<span data-target-val="novelty" style="min-width:22px;text-align:right">' + n + '</span>' +
      '</label>' +
      (on ? '<span style="font-size:11px;opacity:.75">（基础上限）</span>' : '') +
    '</span>';
}
function _bindBasicModeToggles(rootEl) {
  const root = rootEl || document;
  root.querySelectorAll('[data-basic-mode-subj]').forEach(chk => {
    chk.addEventListener('change', async () => {
      const subj = chk.getAttribute('data-basic-mode-subj');
      const r = await postAction({ type: 'set_basic_mode', subject: subj, enabled: !!chk.checked });
      if (r && r.ok) {
        if (r[subj]) state[subj] = r[subj];
        if (immersiveMode) renderImmersiveOverlay();
        else renderMain();
      }
    });
  });
  root.querySelectorAll('[data-target-axis]').forEach(inp => {
    const valSpan = inp.parentElement && inp.parentElement.querySelector('[data-target-val]');
    inp.addEventListener('input', () => {
      if (valSpan) valSpan.textContent = inp.value;
    });
    inp.addEventListener('change', async () => {
      const subj = inp.getAttribute('data-target-subj');
      const mid = inp.getAttribute('data-target-mod') || '';
      const axis = inp.getAttribute('data-target-axis');
      const val = parseInt(inp.value, 10);
      if (Number.isNaN(val)) return;
      const payload = { type: 'set_module_targets', subject: subj, module_id: mid };
      payload[axis] = val;
      const r = await postAction(payload);
      if (r && r.ok) {
        if (r[subj]) state[subj] = r[subj];
        if (immersiveMode) renderImmersiveOverlay();
        else renderMain();
      }
    });
  });
}

let gkeStatusMsg = '';
function renderGaokaoEnglishModuleView(area) {
  const gke = (state && state.gaokao_english) || {};
  const modules = gke.modules || [];
  const sel = gke.active_module_id || 'E03';
  const curMod = gke.active_module || modules.find(m => m.id === sel) || { id: sel, name: '语法填空', scope: '' };
  const items = gke.index_items || [];
  const memEntries = items.filter(e => e.kind === 'memory');
  const ktEntries = items.filter(e => e.kind !== 'memory');
  const memSet = new Set(gke.memorized_ids || []);
  const exercises = gke.exercises || [];
  const ex = exercises[0] || null;
  const masteredCnt = memEntries.filter(e => memSet.has(e.id)).length;

  let html = '<div class="card">' +
    '<div class="card-hdr">' +
      '<div><div class="card-title">' + esc(curMod.id + ' · ' + curMod.name) + '</div>' +
      '<div class="dim">' + esc(curMod.scope || '') + '</div></div>' +
      '<div class="row">' +
        '<button class="btn btn-primary" id="btnGkeEnterPractice">进入沉浸刷题</button>' +
        '<button class="btn" id="btnGkeAskTeacher">进入授课教师对话</button>' +
      '</div>' +
    '</div>' +
    '<div class="row" style="gap:4px">' +
      modules.map(m =>
        '<button class="btn ' + (m.id === sel ? 'btn-primary' : '') + '" style="padding:3px 8px;font-size:12px" data-gke-mod="' + esc(m.id) + '">' + esc(m.id + ' ' + m.name) + '</button>'
      ).join('') +
    '</div>' +
    (gkeStatusMsg ? '<div class="ok-banner">' + esc(gkeStatusMsg) + '</div>' : '') +
  '</div>';

  html += '<div class="card"><div class="card-hdr">' +
    '<div><div class="card-title">必背高频表达与避坑铁律（已掌握 ' + masteredCnt + '/' + memEntries.length + '）</div>' +
    '<div class="dim">勾选标记已掌握，随时可向授课教师追问同义替换与长难句拆解。</div></div>' +
    '<div class="row"><button class="btn btn-primary" id="btnGkeGenIdx">AI 生成/刷新本题型技巧索引</button></div></div>';
  memEntries.forEach(e => {
    const done = memSet.has(e.id);
    html += '<div class="row" style="padding:6px 0;border-top:1px solid var(--border)">' +
      '<input type="checkbox" data-gke-mem="' + esc(e.id) + '" ' + (done ? 'checked' : '') + ' style="cursor:pointer" />' +
      '<span class="badge ' + (done ? 'badge-pass' : '') + '">必背</span>' +
      '<div style="flex:1;line-height:1.55">' + renderSimpleMd(e.summary || '') + '</div>' +
    '</div>';
  });
  if (ktEntries.length) {
    html += '<div style="margin-top:10px;border-top:1px solid var(--border);padding-top:8px">';
    ktEntries.forEach(e => {
      html += '<div style="padding:5px 0"><strong>[' + (e.kind === 'technique' ? '技巧' : '考点') + '] ' + esc(e.title || '') + '</strong>：' + renderSimpleMd(e.summary || '') +
        (e.pitfall ? '<div class="dim" style="font-size:12px">易错：' + renderSimpleMd(e.pitfall) + '</div>' : '') + '</div>';
    });
    html += '</div>';
  }
  html += '</div>';

  html += '<div class="card"><div class="card-hdr">' +
    '<div><div class="card-title">新高考英语专项训练</div>' +
    '<div class="dim">覆盖阅读七选五、完形、语法填空、应用文（15分）与读后续写（25分），按新高考五档标准阅卷润色。</div></div>' +
    '<div class="row">' +
      _basicModeCtrlHtml('gaokao_english', gke) +
      '<button class="btn btn-primary" id="btnGkeGenStd">生成自适应题目</button>' +
    '</div></div>';

  if (ex) {
    html += '<div class="exchange-prompt" style="margin-top:6px">' + renderSimpleMd(ex.stem || '') + '</div>' +
      '<textarea id="gkeAnswerInput" class="lit-input" rows="5" placeholder="在此写下你的答案或英文作文...">' + esc(ex.user_answer || '') + '</textarea>' +
      '<div class="row" style="margin-top:8px">' +
        '<button class="btn btn-primary" id="btnGkeSubmit">提交五档阅卷</button>' +
        '<button class="btn" id="btnGkeAskEx">带本题去问授课教师</button>' +
      '</div>';
    if (ex.process_feedback) {
      html += '<div class="exchange-reply" style="margin-top:8px"><strong>阅卷与润色反馈</strong>\n' + renderSimpleMd(ex.process_feedback) + '</div>';
    }
    if (ex.solution) {
      html += '<details class="lit-details" style="margin-top:8px"><summary>查看参考解析 / 高分范文</summary><div style="margin-top:6px;line-height:1.7">' + renderSimpleMd(ex.solution) + '</div></details>';
    }
  } else {
    html += '<div class="dim" style="padding:10px 0">本题型还没有题目，点击右上角「生成真题标准题」开始练习。</div>';
  }
  html += '</div>';

  area.innerHTML = html;

  area.querySelectorAll('[data-gke-mod]').forEach(btn => {
    btn.addEventListener('click', () => {
      gkeStatusMsg = '';
      sendAction('gke_select_module', { module_id: btn.getAttribute('data-gke-mod') }).then(r => {
        if (r && r.gaokao_english) { state.gaokao_english = r.gaokao_english; renderMain(); }
      });
    });
  });
  area.querySelectorAll('[data-gke-mem]').forEach(chk => {
    chk.addEventListener('change', () => {
      sendAction('gke_toggle_memorized', { item_id: chk.getAttribute('data-gke-mem') }).then(r => {
        if (r && r.gaokao_english) { state.gaokao_english = r.gaokao_english; renderMain(); }
      });
    });
  });
  if ($('btnGkeEnterPractice')) $('btnGkeEnterPractice').addEventListener('click', () => openImmersivePractice('gaokao_english', sel, curMod, true));
  if ($('btnGkeAskTeacher')) $('btnGkeAskTeacher').addEventListener('click', () => askTeacherWithContext('gaokao_english', '当前学习高考英语题型：' + curMod.id + ' ' + curMod.name + '（' + (curMod.scope || '') + '）'));
  if ($('btnGkeGenIdx')) $('btnGkeGenIdx').addEventListener('click', () => {
    gkeStatusMsg = '正在生成本题型考点与技巧索引...'; renderMain();
    sendAction('gke_generate_index', { module_id: sel }).then(r => {
      gkeStatusMsg = (r && r.ok) ? ('已更新索引（' + ((r.index && r.index.model) || 'local') + '）') : '索引生成失败';
      if (r && r.gaokao_english) state.gaokao_english = r.gaokao_english;
      renderMain();
    });
  });
  const genEx = (difficulty) => {
    gkeStatusMsg = '正在命制新高考英语专项题...'; renderMain();
    sendAction('gke_generate_exercise', { module_id: sel, difficulty }).then(r => {
      gkeStatusMsg = (r && r.ok) ? ('已生成题目（' + ((r.exercise && r.exercise.model) || 'local') + '）') : '题目生成失败';
      if (r && r.gaokao_english) state.gaokao_english = r.gaokao_english;
      renderMain();
    });
  };
  if ($('btnGkeGenBasic')) $('btnGkeGenBasic').addEventListener('click', () => genEx('basic'));
  if ($('btnGkeGenStd')) $('btnGkeGenStd').addEventListener('click', () => genEx('standard'));
  if ($('btnGkeGenHard')) $('btnGkeGenHard').addEventListener('click', () => genEx('challenge'));
  if ($('btnGkeSubmit') && ex) $('btnGkeSubmit').addEventListener('click', () => {
    const ans = ($('gkeAnswerInput') && $('gkeAnswerInput').value) || '';
    if (!ans.trim()) { gkeStatusMsg = '请先输入作答内容'; renderMain(); return; }
    gkeStatusMsg = '正在按新高考五档标准阅卷...'; renderMain();
    sendAction('gke_submit_attempt', { module_id: sel, exercise_id: ex.id, user_answer: ans }).then(r => {
      gkeStatusMsg = (r && r.ok) ? '阅卷完成' : ((r && r.error) || '提交失败');
      if (r && r.gaokao_english) state.gaokao_english = r.gaokao_english;
      renderMain();
    });
  });
  if ($('btnGkeAskEx') && ex) $('btnGkeAskEx').addEventListener('click', () => {
    askTeacherWithContext('gaokao_english', '正在讨论高考英语 ' + curMod.id + ' 题目：\n' + (ex.stem || ''));
  });
}

let bioStatusMsg = '';
function renderBiologyModuleView(area) {
  const bio = (state && state.biology) || {};
  const modules = bio.modules || [];
  const sel = bio.active_module_id || 'B04';
  const curMod = bio.active_module || modules.find(m => m.id === sel) || { id: sel, name: '遗传规律与分子电泳定位', scope: '' };
  const items = bio.index_items || [];
  const memEntries = items.filter(e => e.kind === 'memory');
  const ktEntries = items.filter(e => e.kind !== 'memory');
  const memSet = new Set(bio.memorized_ids || []);
  const exercises = bio.exercises || [];
  const ex = exercises[0] || null;
  const masteredCnt = memEntries.filter(e => memSet.has(e.id)).length;

  let html = '<div class="card">' +
    '<div class="card-hdr">' +
      '<div><div class="card-title">' + esc(curMod.id + ' · ' + curMod.name) + '</div>' +
      '<div class="dim">' + esc(curMod.scope || '') + '</div></div>' +
      '<div class="row">' +
        '<button class="btn btn-primary" id="btnBioEnterPractice">进入沉浸刷题</button>' +
        '<button class="btn" id="btnBioAskTeacher">进入授课教师对话</button>' +
      '</div>' +
    '</div>' +
    '<div class="row" style="gap:4px">' +
      modules.map(m =>
        '<button class="btn ' + (m.id === sel ? 'btn-primary' : '') + '" style="padding:3px 8px;font-size:12px" data-bio-mod="' + esc(m.id) + '">' + esc(m.id + ' ' + m.name) + '</button>'
      ).join('') +
    '</div>' +
    (bioStatusMsg ? '<div class="ok-banner">' + esc(bioStatusMsg) + '</div>' : '') +
  '</div>';

  html += '<div class="card"><div class="card-hdr">' +
    '<div><div class="card-title">必背长句表述与概念边界（已背熟 ' + masteredCnt + '/' + memEntries.length + '）</div>' +
    '<div class="dim">2026 新高考生物核心失分点：长句因果链与专业术语边界。</div></div>' +
    '<div class="row"><button class="btn btn-primary" id="btnBioGenIdx">AI 生成/刷新本章知识索引</button></div></div>';
  memEntries.forEach(e => {
    const done = memSet.has(e.id);
    html += '<div class="row" style="padding:6px 0;border-top:1px solid var(--border)">' +
      '<input type="checkbox" data-bio-mem="' + esc(e.id) + '" ' + (done ? 'checked' : '') + ' style="cursor:pointer" />' +
      '<span class="badge ' + (done ? 'badge-pass' : '') + '">必背</span>' +
      '<div style="flex:1;line-height:1.55">' + renderSimpleMd(e.summary || '') + '</div>' +
    '</div>';
  });
  if (ktEntries.length) {
    html += '<div style="margin-top:10px;border-top:1px solid var(--border);padding-top:8px">';
    ktEntries.forEach(e => {
      html += '<div style="padding:5px 0"><strong>[' + (e.kind === 'technique' ? '模型' : '概念') + '] ' + esc(e.title || '') + '</strong>：' + renderSimpleMd(e.summary || '') +
        (e.pitfall ? '<div class="dim" style="font-size:12px">易错：' + renderSimpleMd(e.pitfall) + '</div>' : '') + '</div>';
    });
    html += '</div>';
  }
  html += '</div>';

  html += '<div class="card"><div class="card-hdr">' +
    '<div><div class="card-title">高考生物情境大题训练（电泳 / 系谱 / 对照柱状 / 光合曲线）</div>' +
    '<div class="dim">配图统一走结构化高保真图表，聚焦实验探究与长句因果链阅卷。</div></div>' +
    '<div class="row">' +
      _basicModeCtrlHtml('biology', bio) +
      '<button class="btn btn-primary" id="btnBioGenStd">生成自适应大题</button>' +
    '</div></div>';

  if (ex) {
    if (ex.diagram_svg) {
      html += '<div style="margin:8px 0;overflow-x:auto">' + ex.diagram_svg + '</div>';
    }
    html += '<div class="exchange-prompt" style="margin-top:6px">' + renderSimpleMd(ex.stem || '') + '</div>' +
      '<textarea id="bioAnswerInput" class="lit-input" rows="4" placeholder="在此分小问写下你的答案与长句因果推理...">' + esc(ex.user_answer || '') + '</textarea>' +
      '<div class="row" style="margin-top:8px">' +
        '<button class="btn btn-primary" id="btnBioSubmit">提交因果链阅卷</button>' +
        '<button class="btn" id="btnBioAskEx">带本题去问授课教师</button>' +
      '</div>';
    if (ex.process_feedback) {
      html += '<div class="exchange-reply" style="margin-top:8px"><strong>阅卷反馈</strong>\n' + renderSimpleMd(ex.process_feedback) + '</div>';
    }
    if (ex.solution) {
      html += '<details class="lit-details" style="margin-top:8px"><summary>查看参考解析与采分关键词</summary><div style="margin-top:6px;line-height:1.7">' + renderSimpleMd(ex.solution) + '</div></details>';
    }
  } else {
    html += '<div class="dim" style="padding:10px 0">本模块还没有题目，点击右上角「生成标准大题」开始练题。</div>';
  }
  html += '</div>';

  area.innerHTML = html;

  area.querySelectorAll('[data-bio-mod]').forEach(btn => {
    btn.addEventListener('click', () => {
      bioStatusMsg = '';
      sendAction('bio_select_module', { module_id: btn.getAttribute('data-bio-mod') }).then(r => {
        if (r && r.biology) { state.biology = r.biology; renderMain(); }
      });
    });
  });
  area.querySelectorAll('[data-bio-mem]').forEach(chk => {
    chk.addEventListener('change', () => {
      sendAction('bio_toggle_memorized', { item_id: chk.getAttribute('data-bio-mem') }).then(r => {
        if (r && r.biology) { state.biology = r.biology; renderMain(); }
      });
    });
  });
  if ($('btnBioEnterPractice')) $('btnBioEnterPractice').addEventListener('click', () => openImmersivePractice('biology', sel, curMod, true));
  if ($('btnBioAskTeacher')) $('btnBioAskTeacher').addEventListener('click', () => askTeacherWithContext('biology', '当前学习高考生物模块：' + curMod.id + ' ' + curMod.name + '（' + (curMod.scope || '') + '）'));
  if ($('btnBioGenIdx')) $('btnBioGenIdx').addEventListener('click', () => {
    bioStatusMsg = '正在生成本章知识与长句表达索引...'; renderMain();
    sendAction('bio_generate_index', { module_id: sel }).then(r => {
      bioStatusMsg = (r && r.ok) ? ('已更新索引（' + ((r.index && r.index.model) || 'local') + '）') : '索引生成失败';
      if (r && r.biology) state.biology = r.biology;
      renderMain();
    });
  });
  const genEx = (difficulty) => {
    bioStatusMsg = '正在命制高考生物大题...'; renderMain();
    sendAction('bio_generate_exercise', { module_id: sel, difficulty }).then(r => {
      bioStatusMsg = (r && r.ok) ? ('已生成大题（' + ((r.exercise && r.exercise.model) || 'local') + '）') : '大题生成失败';
      if (r && r.biology) state.biology = r.biology;
      renderMain();
    });
  };
  if ($('btnBioGenBasic')) $('btnBioGenBasic').addEventListener('click', () => genEx('basic'));
  if ($('btnBioGenStd')) $('btnBioGenStd').addEventListener('click', () => genEx('standard'));
  if ($('btnBioGenHard')) $('btnBioGenHard').addEventListener('click', () => genEx('challenge'));
  if ($('btnBioSubmit') && ex) $('btnBioSubmit').addEventListener('click', () => {
    const ans = ($('bioAnswerInput') && $('bioAnswerInput').value) || '';
    if (!ans.trim()) { bioStatusMsg = '请先输入作答内容'; renderMain(); return; }
    bioStatusMsg = '正在进行因果链阅卷...'; renderMain();
    sendAction('bio_submit_attempt', { module_id: sel, exercise_id: ex.id, user_answer: ans }).then(r => {
      bioStatusMsg = (r && r.ok) ? '阅卷完成' : ((r && r.error) || '提交失败');
      if (r && r.biology) state.biology = r.biology;
      renderMain();
    });
  });
  if ($('btnBioAskEx') && ex) $('btnBioAskEx').addEventListener('click', () => {
    askTeacherWithContext('biology', '正在讨论高考生物 ' + curMod.id + ' 题目：\n' + (ex.stem || ''));
  });
}

let chemStatusMsg = '';
function renderChemistryModuleView(area) {
  const chem = (state && state.chemistry) || {};
  const modules = chem.modules || [];
  const sel = chem.active_module_id || 'H06';
  const curMod = chem.active_module || modules.find(m => m.id === sel) || { id: sel, name: '化学反应速率与化学平衡', scope: '' };
  const items = chem.index_items || [];
  const memEntries = items.filter(e => e.kind === 'memory');
  const ktEntries = items.filter(e => e.kind !== 'memory');
  const memSet = new Set(chem.memorized_ids || []);
  const exercises = chem.exercises || [];
  const ex = exercises[0] || null;
  const masteredCnt = memEntries.filter(e => memSet.has(e.id)).length;

  let html = '<div class="card">' +
    '<div class="card-hdr">' +
      '<div><div class="card-title">' + esc(curMod.id + ' · ' + curMod.name) + '</div>' +
      '<div class="dim">' + esc(curMod.scope || '') + '</div></div>' +
      '<div class="row">' +
        '<button class="btn btn-primary" id="btnChemEnterPractice">进入沉浸刷题</button>' +
        '<button class="btn" id="btnChemAskTeacher">进入授课教师对话</button>' +
      '</div>' +
    '</div>' +
    '<div class="row" style="gap:4px">' +
      modules.map(m =>
        '<button class="btn ' + (m.id === sel ? 'btn-primary' : '') + '" style="padding:3px 8px;font-size:12px" data-chem-mod="' + esc(m.id) + '">' + esc(m.id + ' ' + m.name) + '</button>'
      ).join('') +
    '</div>' +
    (chemStatusMsg ? '<div class="ok-banner">' + esc(chemStatusMsg) + '</div>' : '') +
  '</div>';

  html += '<div class="card"><div class="card-hdr">' +
    '<div><div class="card-title">必背核心规律与高频坑点（已背熟 ' + masteredCnt + '/' + memEntries.length + '）</div>' +
    '<div class="dim">勾选标记已掌握，也可一键让授课教师举反例或深入拆解。</div></div>' +
    '<div class="row"><button class="btn btn-primary" id="btnChemGenIdx">AI 生成/刷新本章知识索引</button></div></div>';
  memEntries.forEach(e => {
    const done = memSet.has(e.id);
    html += '<div class="row" style="padding:6px 0;border-top:1px solid var(--border)">' +
      '<input type="checkbox" data-chem-mem="' + esc(e.id) + '" ' + (done ? 'checked' : '') + ' style="cursor:pointer" />' +
      '<span class="badge ' + (done ? 'badge-pass' : '') + '">必背</span>' +
      '<div style="flex:1;line-height:1.55">' + renderSimpleMd(e.summary || '') + '</div>' +
    '</div>';
  });
  if (ktEntries.length) {
    html += '<div style="margin-top:10px;border-top:1px solid var(--border);padding-top:8px">';
    ktEntries.forEach(e => {
      html += '<div style="padding:5px 0"><strong>[' + (e.kind === 'technique' ? '模型' : '知识') + '] ' + esc(e.title || '') + '</strong>：' + renderSimpleMd(e.summary || '') +
        (e.pitfall ? '<div class="dim" style="font-size:12px">易错：' + renderSimpleMd(e.pitfall) + '</div>' : '') + '</div>';
    });
    html += '</div>';
  }
  html += '</div>';

  html += '<div class="card"><div class="card-hdr">' +
    '<div><div class="card-title">高考化学综合大题训练</div>' +
    '<div class="dim">支持按 2026 新高考标准命制平衡综合大题、有机推断/逆合成大题并逐问阅卷。</div></div>' +
    '<div class="row">' +
      _basicModeCtrlHtml('chemistry', chem) +
      '<button class="btn btn-primary" id="btnChemGenStd">生成自适应大题</button>' +
    '</div></div>';

  if (ex) {
    if (ex.diagram_svg) {
      html += '<div style="margin:8px 0;overflow-x:auto">' + ex.diagram_svg + '</div>';
    }
    html += '<div class="exchange-prompt" style="margin-top:6px">' + renderSimpleMd(ex.stem || '') + '</div>' +
      '<textarea id="chemAnswerInput" class="lit-input" rows="4" placeholder="在此分小问写下你的解答过程与结果...">' + esc(ex.user_answer || '') + '</textarea>' +
      '<div class="row" style="margin-top:8px">' +
        '<button class="btn btn-primary" id="btnChemSubmit">提交逐问阅卷</button>' +
        '<button class="btn" id="btnChemAskEx">带本题去问授课教师</button>' +
      '</div>';
    if (ex.process_feedback) {
      html += '<div class="exchange-reply" style="margin-top:8px"><strong>阅卷反馈</strong>\n' + renderSimpleMd(ex.process_feedback) + '</div>';
    }
    if (ex.solution) {
      html += '<details class="lit-details" style="margin-top:8px"><summary>查看参考解析与采分点</summary><div style="margin-top:6px;line-height:1.7">' + renderSimpleMd(ex.solution) + '</div></details>';
    }
  } else {
    html += '<div class="dim" style="padding:10px 0">本模块还没有题目，点击右上角「生成标准大题」开始练题。</div>';
  }
  html += '</div>';

  area.innerHTML = html;

  area.querySelectorAll('[data-chem-mod]').forEach(btn => {
    btn.addEventListener('click', () => {
      chemStatusMsg = '';
      sendAction('chem_select_module', { module_id: btn.getAttribute('data-chem-mod') }).then(r => {
        if (r && r.chemistry) { state.chemistry = r.chemistry; renderMain(); }
      });
    });
  });
  area.querySelectorAll('[data-chem-mem]').forEach(chk => {
    chk.addEventListener('change', () => {
      sendAction('chem_toggle_memorized', { item_id: chk.getAttribute('data-chem-mem') }).then(r => {
        if (r && r.chemistry) { state.chemistry = r.chemistry; renderMain(); }
      });
    });
  });
  const btnChemPrac = $('btnChemEnterPractice');
  if (btnChemPrac) btnChemPrac.addEventListener('click', () => openImmersivePractice('chemistry', sel, curMod, true));
  const btnAsk = $('btnChemAskTeacher');
  if (btnAsk) btnAsk.addEventListener('click', () => askTeacherWithContext('chemistry', '当前学习高考化学模块：' + curMod.id + ' ' + curMod.name + '（' + (curMod.scope || '') + '）'));
  const btnIdx = $('btnChemGenIdx');
  if (btnIdx) btnIdx.addEventListener('click', () => {
    chemStatusMsg = '正在生成本章知识与解题模型索引...'; renderMain();
    sendAction('chem_generate_index', { module_id: sel }).then(r => {
      chemStatusMsg = (r && r.ok) ? ('已更新索引（' + ((r.index && r.index.model) || 'local') + '）') : '索引生成失败';
      if (r && r.chemistry) state.chemistry = r.chemistry;
      renderMain();
    });
  });
  const genEx = (difficulty) => {
    chemStatusMsg = '正在命制高考化学大题...'; renderMain();
    sendAction('chem_generate_exercise', { module_id: sel, difficulty }).then(r => {
      chemStatusMsg = (r && r.ok) ? ('已生成大题（' + ((r.exercise && r.exercise.model) || 'local') + '）') : '大题生成失败';
      if (r && r.chemistry) state.chemistry = r.chemistry;
      renderMain();
    });
  };
  if ($('btnChemGenBasic')) $('btnChemGenBasic').addEventListener('click', () => genEx('basic'));
  if ($('btnChemGenStd')) $('btnChemGenStd').addEventListener('click', () => genEx('standard'));
  if ($('btnChemGenHard')) $('btnChemGenHard').addEventListener('click', () => genEx('challenge'));
  if ($('btnChemSubmit') && ex) $('btnChemSubmit').addEventListener('click', () => {
    const ans = ($('chemAnswerInput') && $('chemAnswerInput').value) || '';
    if (!ans.trim()) { chemStatusMsg = '请先输入作答内容'; renderMain(); return; }
    chemStatusMsg = '正在逐问批改...'; renderMain();
    sendAction('chem_submit_attempt', { module_id: sel, exercise_id: ex.id, user_answer: ans }).then(r => {
      chemStatusMsg = (r && r.ok) ? '阅卷完成' : ((r && r.error) || '提交失败');
      if (r && r.chemistry) state.chemistry = r.chemistry;
      renderMain();
    });
  });
  if ($('btnChemAskEx') && ex) $('btnChemAskEx').addEventListener('click', () => {
    askTeacherWithContext('chemistry', '正在讨论高考化学 ' + curMod.id + ' 题目：\n' + (ex.stem || ''));
  });
}

let physStatusMsg = '';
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
  const stats = phy.stats || {};

  let html = '<div class="card">' +
    '<div class="card-hdr">' +
      '<div><div class="card-title">' + esc(curMod.id + ' · ' + curMod.name) + '</div>' +
      '<div class="dim">' + esc(curMod.scope || '') + '</div></div>' +
      '<div class="row">' +
        '<span class="pill">本模块作答 ' + (stats.module_correct || 0) + '/' + (stats.module_attempts || 0) + '</span>' +
        '<button class="btn btn-primary" id="btnPhysEnterPractice">进入沉浸刷题</button>' +
        '<button class="btn" id="btnPhysAskTeacher">进入授课教师对话</button>' +
      '</div>' +
    '</div>' +
    '<div class="row" style="gap:4px">' +
      modules.map(m =>
        '<button class="btn ' + (m.id === sel ? 'btn-primary' : '') + '" style="padding:3px 8px;font-size:12px" data-phys-mod="' + esc(m.id) + '">' + esc(m.id + ' ' + m.name) + '</button>'
      ).join('') +
    '</div>' +
    (physStatusMsg ? '<div class="ok-banner">' + esc(physStatusMsg) + '</div>' : '') +
  '</div>';

  // 必背二级结论 / 临界条件 / 口诀背诵清单（物理高频痛点）
  const masteredCnt = memEntries.filter(e => memSet.has(e.id)).length;
  html += '<div class="card"><div class="card-hdr">' +
    '<div><div class="card-title">必背二级结论与临界口诀（已背熟 ' + masteredCnt + '/' + memEntries.length + '）</div>' +
    '<div class="dim">考场秒杀结论与易错边界，勾选标记已背熟，也可以一键让教师出反例或推导验证。</div></div>' +
    '<div class="row">' +
      '<button class="btn btn-primary" id="btnPhysGenIdxAI">AI 生成本章索引与必背</button>' +
    '</div></div>';
  memEntries.forEach(e => {
    const done = memSet.has(e.id);
    html += '<div class="row" style="padding:6px 0;border-top:1px solid var(--border)">' +
      '<input type="checkbox" data-phys-mem="' + esc(e.id) + '" ' + (done ? 'checked' : '') + ' style="cursor:pointer" />' +
      '<span class="badge ' + (done ? 'badge-pass' : '') + '">必背</span>' +
      '<span style="flex:1;' + (done ? 'opacity:0.75' : '') + '">' + esc(e.name) + '</span>' +
      '<button class="btn" style="padding:2px 8px;font-size:12px" data-phys-teach="' + esc(e.name) + '">推导/防坑</button>' +
    '</div>';
  });
  html += '</div>';

  // 基础概念与模型方法索引
  html += '<details class="card lit-details" open>' +
    '<summary>本章基础知识与模型方法（' + ktEntries.length + ' 条 · 来源：' + esc((idx && idx.source) || 'preset') + '）</summary>' +
    '<div style="margin-top:8px">' +
    ktEntries.map(e =>
      '<div class="row" style="padding:5px 0;border-top:1px solid var(--border)">' +
        '<span class="badge">' + (e.kind === 'technique' ? '技巧' : '知识') + '</span>' +
        '<span>' + esc(e.name) + '</span>' +
        '<div class="spacer"></div>' +
        '<button class="btn" style="padding:2px 8px;font-size:12px" data-phys-teach="' + esc(e.name) + '">请教师精讲</button>' +
      '</div>'
    ).join('') +
    '</div></details>';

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
    html += '<div class="exchange-prompt"><strong>题干</strong>（难度 ' + ex.difficulty + ' · 创新度 ' + ex.novelty + (ex.disputed ? ' · 已标记异议' : '') + '）\n' + renderSimpleMd(ex.stem || '') + '</div>';
    html += '<div class="grid-2">' +
      '<input class="input" id="physAnsInput" value="' + esc(ex.user_answer || '') + '" placeholder="输入最终答案…" />' +
      '<div class="row"><button class="btn btn-primary" id="btnPhysSubmitEx">提交答案</button>' +
      '<button class="btn" id="btnPhysAskEx">带题问教师</button>' +
      (!ex.disputed ? '<button class="btn btn-err" id="btnPhysDispute">标记题目异议</button>' : '') + '</div>' +
    '</div>';
    html += '<textarea class="textarea" id="physProcInput" rows="3" placeholder="选填：写下模型识别、受力/能量/动量方程与临界判断，提交后可获得过程评估…">' + esc(ex.user_process || '') + '</textarea>';
    if (ex.submitted) {
      html += '<div class="' + (ex.is_correct ? 'ok-banner' : 'err-banner') + '">' +
        (ex.is_correct ? '答案正确！' : ('答案不匹配，参考答案：' + esc(ex.expected_answer || ''))) + '</div>';
      if (ex.solution) html += '<div class="exchange-reply"><strong>参考解析</strong>\n' + renderSimpleMd(ex.solution) + '</div>';
      if (ex.process_feedback) html += '<div class="exchange-reply"><strong>过程评估</strong>\n' + renderSimpleMd(ex.process_feedback) + '</div>';
    }
  }
  html += '</div>';
  area.innerHTML = html;

  document.querySelectorAll('[data-phys-mod]').forEach(btn => {
    btn.onclick = async () => {
      physStatusMsg = '';
      await postAction({ type: 'phys_select_module', module_id: btn.getAttribute('data-phys-mod') });
      await fetchState();
    };
  });
  document.querySelectorAll('[data-phys-mem]').forEach(chk => {
    chk.onchange = async () => {
      await postAction({ type: 'phys_toggle_memorized', entry_id: chk.getAttribute('data-phys-mem') });
      await fetchState();
    };
  });
  if ($('btnPhysEnterPractice')) $('btnPhysEnterPractice').onclick = () => openImmersivePractice('physics', sel, curMod, true);
  $('btnPhysAskTeacher').onclick = () => {
    askTeacherWithContext('physics', '我正在复习高考物理 ' + curMod.id + '「' + curMod.name + '」（' + curMod.scope + '），请帮我梳理核心物理模型、临界条件与高频易错点。');
  };
  $('btnPhysGenIdxAI').onclick = async () => {
    physStatusMsg = '正在依据课标与教研要点生成本章索引与必背清单…'; renderMain();
    const r = await postAction({ type: 'phys_generate_index', module_id: sel, use_ai: true });
    physStatusMsg = (r && r.ok) ? '本章物理索引与必背清单已更新。' : ('生成失败：' + ((r && r.error) || '未知错误'));
    await fetchState();
  };
  document.querySelectorAll('[data-phys-teach]').forEach(btn => {
    btn.onclick = () => {
      const name = btn.getAttribute('data-phys-teach');
      askTeacherWithContext('physics', '请针对高考物理 ' + curMod.id + ' 的这条内容「' + name + '」给出简洁推导、适用边界（什么情况下会失效）以及一道经典防坑例题。');
    };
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
  if ($('btnPhysSubmitEx')) {
    $('btnPhysSubmitEx').onclick = async () => {
      const r = await postAction({
        type: 'phys_submit_exercise',
        module_id: sel,
        answer: $('physAnsInput').value || '',
        process: $('physProcInput').value || '',
      });
      if (r && r.ok) await fetchState();
      else { physStatusMsg = (r && r.error) || '提交失败'; renderMain(); }
    };
  }
  if ($('btnPhysAskEx') && ex) {
    $('btnPhysAskEx').onclick = () => {
      askTeacherWithContext('physics', '我在做高考物理 ' + curMod.id + ' 这道题，请先帮我做模型识别并给轻提示：\n题干：' + (ex.stem || '') + '\n我的思路：' + ($('physProcInput').value || '（暂无）'));
    };
  }
  if ($('btnPhysDispute')) {
    $('btnPhysDispute').onclick = async () => {
      const r = await postAction({ type: 'phys_dispute_exercise', module_id: sel });
      if (r && r.ok) { physStatusMsg = '已标记题目异议并从统计中排除。'; await fetchState(); }
    };
  }
}

let chnMode = 'classical'; // 'classical' (课内文言文精读左右分栏) | 'module' (C01-C06 模块与练题)
let chnActiveNote = null;  // { term, meaning }
let chnStatusMsg = '';
let chnChatBusy = false;
let chnChatErr = '';

function _highlightClassicalParagraph(para, notes) {
  const keys = Object.keys(notes || {}).sort((a, b) => b.length - a.length);
  if (!keys.length) return esc(para);
  let out = '';
  let i = 0;
  while (i < para.length) {
    let matched = null;
    for (let k = 0; k < keys.length; k++) {
      const term = keys[k];
      if (para.startsWith(term, i)) { matched = term; break; }
    }
    if (matched) {
      out += '<span data-cls-term="' + esc(matched) + '" style="border-bottom:1.5px dashed #365344;background:#e3eadc;padding:0 2px;border-radius:3px;cursor:pointer;font-weight:600">' + esc(matched) + '</span>';
      i += matched.length;
    } else {
      out += esc(para[i]);
      i += 1;
    }
  }
  return out;
}

function renderChineseModuleView(area) {
  const chn = (state && state.chinese) || {};
  const modules = chn.modules || [];
  const sel = chn.selected_module || 'C03';
  const curMod = modules.find(m => m.id === sel) || { id: sel, name: '文言文阅读与教考衔接', scope: '' };
  const clsList = chn.classical_list || [];
  const curCls = chn.current_classical || { id: 'quanxue', title: '劝学（节选）', author: '荀子', paragraphs: [], notes: {} };
  const ctx = (state && state.ai_context) || {};
  const chnExchanges = (ctx.exchanges || []).filter(e => e.course === 'chinese').slice(-16);

  let html = '<div class="card"><div class="card-hdr">' +
    '<div><div class="card-title">高考语文 · ' + (chnMode === 'classical' ? '课内文言文精读' : esc(curMod.id + ' ' + curMod.name)) + '</div>' +
    '<div class="dim">' + (chnMode === 'classical' ? '左侧点击高亮实词/虚词/句式查看简易注释，右侧与授课教师实时讨论概念与教考衔接。' : esc(curMod.scope || '')) + '</div></div>' +
    '<div class="row">' +
      '<button class="btn btn-primary" id="btnChnEnterPractice">进入沉浸刷题</button>' +
      '<button class="btn ' + (chnMode === 'classical' ? 'btn-primary' : '') + '" id="btnChnModeClassical">课内文言文精读</button>' +
      '<button class="btn ' + (chnMode === 'module' ? 'btn-primary' : '') + '" id="btnChnModeModule">高考板块与练题</button>' +
    '</div></div>' +
    (chnStatusMsg ? '<div class="ok-banner">' + esc(chnStatusMsg) + '</div>' : '') +
  '</div>';

  if (chnMode === 'classical') {
    // 左原文+可点注释，右教师聊天讨论
    html += '<div class="grid-2" style="align-items:start">';

    // 左栏：课内文言文原文 + 简易注释框
    html += '<div class="card">' +
      '<div class="row" style="gap:4px">' +
        clsList.map(item =>
          '<button class="btn ' + (item.id === curCls.id ? 'btn-primary' : '') + '" style="padding:3px 8px;font-size:12px" data-cls-pick="' + esc(item.id) + '">' + esc(item.title) + '</button>'
        ).join('') +
      '</div>' +
      '<div style="border-top:1px solid var(--border);padding-top:8px">' +
        '<div style="font-size:16px;font-weight:700">' + esc(curCls.title) + ' <span class="dim" style="font-weight:400">· ' + esc(curCls.author || '') + '（' + esc(curCls.source || '') + '）</span></div>' +
        '<div style="margin-top:10px;display:flex;flex-direction:column;gap:10px;font-size:15px;line-height:2.0;user-select:text">' +
          (curCls.paragraphs || []).map(p => '<p style="margin:0;text-indent:2em">' + _highlightClassicalParagraph(p, curCls.notes || {}) + '</p>').join('') +
        '</div>' +
      '</div>' +
      '<div style="margin-top:8px;padding:10px 12px;border-radius:0.45rem;background:var(--bg-sub);border:1px solid var(--border)">' +
        (chnActiveNote
          ? '<div><strong>【' + esc(chnActiveNote.term) + '】</strong> ' + esc(chnActiveNote.meaning) + '</div>'
          : '<div class="dim">点击上方原文中带下划线高亮的字词，即可在此查看简易注释。</div>') +
      '</div>' +
    '</div>';

    // 右栏：与授课教师实时讨论当前篇目与概念
    html += '<div class="card">' +
      '<div class="card-hdr"><div class="card-title">与授课教师讨论 · ' + esc(curCls.title) + '</div><span class="badge">共享上下文</span></div>' +
      (chnChatErr ? '<div class="err-banner">' + esc(chnChatErr) + '</div>' : '') +
      '<div class="exchange-box" style="max-height:46vh;overflow-y:auto;padding-right:4px">' +
        (chnExchanges.length
          ? chnExchanges.map(ex =>
              '<div><div class="exchange-meta"><strong>你</strong><span>' + esc(ex.created_at || '') + '</span></div>' +
              '<div class="exchange-prompt">' + esc(ex.prompt || '') + '</div>' +
              '<div class="exchange-meta" style="margin-top:6px"><strong>授课教师</strong></div>' +
              '<div class="exchange-reply">' + renderSimpleMd(ex.reply || '') + '</div></div>'
            ).join('')
          : '<div class="dim">可以直接向教师提问：比如某句的特殊句式、实词古今异义、作者论证逻辑或高考如何迁移考查。</div>') +
      '</div>' +
      '<textarea class="textarea" id="chnClassicChatInput" rows="3" placeholder="输入你想和教师讨论的字词、句式或思想概念…"></textarea>' +
      '<div class="row"><span class="hint-gray">自动关联当前篇目《' + esc(curCls.title) + '》原文</span><div class="spacer"></div>' +
      '<button class="btn btn-primary" id="btnChnClassicSend" ' + (chnChatBusy ? 'disabled' : '') + '>' + (chnChatBusy ? '教师思考中…' : '发送讨论') + '</button></div>' +
    '</div>';

    html += '</div>';
    area.innerHTML = html;

    if ($('btnChnEnterPractice')) $('btnChnEnterPractice').onclick = () => openImmersivePractice('chinese', sel, curMod, true);
    $('btnChnModeClassical').onclick = () => { chnMode = 'classical'; renderMain(); };
    $('btnChnModeModule').onclick = () => { chnMode = 'module'; renderMain(); };
    document.querySelectorAll('[data-cls-pick]').forEach(btn => {
      btn.onclick = async () => {
        chnActiveNote = null;
        await postAction({ type: 'chn_select_classical', text_id: btn.getAttribute('data-cls-pick') });
        await fetchState();
      };
    });
    document.querySelectorAll('[data-cls-term]').forEach(el => {
      el.onclick = () => {
        const term = el.getAttribute('data-cls-term');
        chnActiveNote = { term, meaning: (curCls.notes || {})[term] || '' };
        renderMain();
      };
    });
    $('btnChnClassicSend').onclick = async () => {
      const prompt = ($('chnClassicChatInput').value || '').trim();
      if (!prompt || chnChatBusy) return;
      chnChatBusy = true; chnChatErr = ''; renderMain();
      const unitInfo = '正在精读课内文言文《' + curCls.title + '》（' + (curCls.author || '') + '）。原文：' + (curCls.paragraphs || []).join('');
      const r = await postAction({ type: 'ai_teacher_ask', course: 'chinese', prompt, unit: curCls.id, unit_info: unitInfo });
      if (!r || !r.ok) { chnChatBusy = false; chnChatErr = (r && r.error) || '提问失败'; renderMain(); return; }
      const jid = r.job_id;
      const finish = async (res) => {
        chnChatBusy = false;
        if (res && res.status === 'error') chnChatErr = res.error || '模型调用失败';
        await fetchState();
      };
      teacherJobCallbacks.set(jid, finish);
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
    return;
  }

  // 高考板块与练题模式（C01–C06）
  const idx = chn.current_index;
  const ex = chn.current_exercise;
  const stats = chn.stats || {};
  html += '<div class="card"><div class="row" style="gap:4px">' +
    modules.map(m =>
      '<button class="btn ' + (m.id === sel ? 'btn-primary' : '') + '" style="padding:3px 8px;font-size:12px" data-chn-mod="' + esc(m.id) + '">' + esc(m.id + ' ' + m.name) + '</button>'
    ).join('') +
    '<div class="spacer"></div><span class="pill">本模块作答 ' + (stats.module_correct || 0) + '/' + (stats.module_attempts || 0) + '</span>' +
  '</div></div>';

  html += '<div class="card"><div class="card-hdr"><div class="card-title">本章知识与素养技巧</div>' +
    '<div class="row">' +
    '<button class="btn btn-primary" id="btnChnGenIdxAI">AI 生成本章索引</button></div></div>';
  ((idx && idx.entries) || []).forEach(e => {
    html += '<div class="row" style="padding:5px 0;border-top:1px solid var(--border)">' +
      '<span class="badge">' + (e.kind === 'technique' ? '技巧' : '知识') + '</span>' +
      '<span>' + esc(e.name) + '</span><div class="spacer"></div>' +
      '<button class="btn" style="padding:2px 8px;font-size:12px" data-chn-teach="' + esc(e.name) + '">请教师精讲</button></div>';
  });
  html += '</div>';

  html += '<div class="card"><div class="card-hdr"><div class="card-title">双轴情境练题</div>' +
    '<div class="row">' + _basicModeCtrlHtml('chinese', chn) +
    '<button class="btn btn-primary" id="btnChnGenExAI">AI 出情境题</button></div></div>';
  if (!ex) {
    html += '<div class="dim">点击上方按钮开始本模块练习。</div>';
  } else {
    html += '<div class="exchange-prompt"><strong>题干</strong>\n' + esc(ex.stem || '') + '</div>' +
      '<div class="grid-2"><input class="input" id="chnAnsInput" value="' + esc(ex.user_answer || '') + '" placeholder="输入你的核心答案…" />' +
      '<div class="row"><button class="btn btn-primary" id="btnChnSubmitEx">提交答案</button>' +
      '<button class="btn" id="btnChnAskEx">带题问教师</button>' +
      (!ex.disputed ? '<button class="btn btn-err" id="btnChnDispute">标记异议</button>' : '') + '</div></div>' +
      '<textarea class="textarea" id="chnProcInput" rows="3" placeholder="选填：写下你的审题与文本依据分析，提交后可获得过程评估…">' + esc(ex.user_process || '') + '</textarea>';
    if (ex.submitted) {
      html += '<div class="' + (ex.is_correct ? 'ok-banner' : 'err-banner') + '">' +
        (ex.is_correct ? '要点命中！' : ('参考答案：' + esc(ex.expected_answer || ''))) + '</div>';
      if (ex.solution) html += '<div class="exchange-reply"><strong>参考解析</strong>\n' + renderSimpleMd(ex.solution) + '</div>';
      if (ex.process_feedback) html += '<div class="exchange-reply"><strong>过程评估</strong>\n' + renderSimpleMd(ex.process_feedback) + '</div>';
    }
  }
  html += '</div>';
  area.innerHTML = html;

  if ($('btnChnEnterPractice')) $('btnChnEnterPractice').onclick = () => openImmersivePractice('chinese', sel, curMod, true);
  $('btnChnModeClassical').onclick = () => { chnMode = 'classical'; renderMain(); };
  $('btnChnModeModule').onclick = () => { chnMode = 'module'; renderMain(); };
  document.querySelectorAll('[data-chn-mod]').forEach(btn => {
    btn.onclick = async () => { chnStatusMsg = ''; await postAction({ type: 'chn_select_module', module_id: btn.getAttribute('data-chn-mod') }); await fetchState(); };
  });
  $('btnChnGenIdxAI').onclick = async () => { chnStatusMsg = '正在生成本章索引…'; renderMain(); const r = await postAction({ type: 'chn_generate_index', module_id: sel, use_ai: true }); chnStatusMsg = (r && !r.ok) ? ('生成失败：' + (r.error || '')) : ''; await fetchState(); };
  document.querySelectorAll('[data-chn-teach]').forEach(btn => {
    btn.onclick = () => askTeacherWithContext('chinese', '高考语文 ' + curMod.id + ' 知识点：' + btn.getAttribute('data-chn-teach'));
  });
  $('btnChnGenExAI').onclick = async () => { chnStatusMsg = '正在出题…'; renderMain(); const r = await postAction({ type: 'chn_generate_exercise', module_id: sel, use_ai: true }); chnStatusMsg = (r && !r.ok) ? ('出题失败：' + (r.error || '未知错误')) : ''; await fetchState(); };
  if ($('btnChnSubmitEx')) $('btnChnSubmitEx').onclick = async () => { await postAction({ type: 'chn_submit_exercise', module_id: sel, answer: $('chnAnsInput').value || '', process: $('chnProcInput').value || '' }); await fetchState(); };
  if ($('btnChnAskEx') && ex) $('btnChnAskEx').onclick = () => askTeacherWithContext('chinese', '高考语文 ' + curMod.id + ' 题目：' + (ex.stem || ''));
  if ($('btnChnDispute')) $('btnChnDispute').onclick = async () => { await postAction({ type: 'chn_dispute_exercise', module_id: sel }); await fetchState(); };
}

"""
