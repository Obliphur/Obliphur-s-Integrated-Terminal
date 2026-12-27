# -*- coding: utf-8 -*-
"""长期课程总览、外部题目、自定义课程、键盘演奏映射与 SSE 启动引导。"""

JS_BOOTSTRAP = r"""window.addEventListener('pagehide', () => flushResume(true));
window.addEventListener('blur', () => flushResume());
function renderOverviewView(area) {
  const mus = (state && state.snapshot) || {};
  const lit = (state && state.lit_snapshot) || {};
  const eng = (state && state.eng_snapshot) || {};
  const trgs = (state && state.triggers) || [];
  const ctx = (state && state.ai_context) || {};
  const dueExprs = (state && state.due_expressions_count) || 0;
  const catalog = (state && state.courses_catalog) || [];

  const enabledCount = catalog.filter(c => c.enabled).length;
  const cards = catalog.slice().sort((a, b) => Number(!!b.enabled) - Number(!!a.enabled)).map(c => {
    const cid = c.id;
    const enabled = !!c.enabled;
    const active = enabled && cid === state.active_course;
    const resume = enabled && !stalePracticeResume(state[cid], state.resume?.[cid]) && state.resume?.[cid];
    const subject = { music: mus, literature: lit, english: eng }[cid];
    let progress = '';
    let details = '';
    if (subject) {
      progress = '阶段 ' + (subject.stage || 0);
      details = '今日 ' + (subject.today_sessions || []).length + ' 课次 · ' + (
        cid === 'music' ? '待巩固 ' + (mus.weak_items || []).length + ' 项' :
        cid === 'literature' ? '书架 ' + (lit.bookshelf || []).length + ' 本' :
        '待复习 ' + dueExprs + ' 条');
    } else {
      const sub = state[cid] || {};
      const stats = sub.stats || {};
      progress = sub.selected_module || sub.active_module_id || '';
      details = '错题 ' + (stats.wrong_book_count || 0) + ' 道 · 到期 ' + (stats.wrong_book_due || 0) + ' 道';
    }
    return '<section class="card overview-course' + (active ? ' is-current' : '') + '">' +
      '<div class="card-hdr"><strong class="card-title">' + esc(c.name || cid) + '</strong>' +
      (enabled && !progress ? '' : '<span class="pill">' + (enabled ? esc(progress) : '未启用') + '</span>') + '</div>' +
      (enabled ? '<div class="dim">' + esc(details) + '</div>' : '') +
      (resume ? '<button class="btn btn-primary" data-resume="' + esc(cid) + '">继续' + esc(c.name || cid) +
        ' · ' + (resume.kind === 'check' ? '课时检验' : '第 ' + Number(resume.number) + ' 题') + '</button>' : '') +
      '<button class="btn' + (active && !resume ? ' btn-primary' : '') + '" ' + (enabled ? 'data-jump-course' : 'data-enable-course') +
      '="' + esc(cid) + '">' + (active && !resume ? '继续学习' : enabled ? '进入课程' : '去启用') + '</button></section>';
  }).join('');
  area.innerHTML = '<div class="card-hdr"><div class="row"><h2 class="brand-title">学习总览</h2>' +
    '<span class="pill">已启用 ' + enabledCount + ' / ' + catalog.length + '</span></div>' +
    '<button class="btn" id="btnExportArchive">导出学习档案 (JSON)</button></div>' +
    '<div class="overview-grid">' + cards + '</div>' +
    '<div class="row"><span class="pill">教师对话 ' + esc(ctx.total_exchanges || 0) + ' 轮</span>' +
      '<span class="pill">实时记忆 ' + (ctx.live_memories || []).length + ' 条</span>' +
      '<span class="pill">思维触发点 ' + trgs.length + ' 条</span></div>';

  area.querySelectorAll('[data-resume]').forEach(btn => {
    btn.onclick = () => openCourseResume(btn.dataset.resume, state.resume[btn.dataset.resume]);
  });
  document.querySelectorAll('[data-jump-course]').forEach(btn => {
    btn.onclick = async () => {
      currentView = 'course';
      currentTab = 'today';
      await postAction({ type: 'set_active_course', course: btn.getAttribute('data-jump-course') });
      await fetchState();
    };
  });
  document.querySelectorAll('[data-enable-course]').forEach(btn => {
    btn.onclick = () => {
      currentView = 'modules';
      renderTopMidi(); renderMain();
    };
  });
  $('btnExportArchive').onclick = async () => {
    const r = await postAction({ type: 'export_course_archive' });
    if (r && r.ok && r.archive) {
      const blob = new Blob([JSON.stringify(r.archive, null, 2)], { type: 'application/json;charset=utf-8' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = 'oit-course-archive-' + new Date().toISOString().slice(0, 10) + '.json';
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    }
  };
}

function renderCustomCourseView(area, cid) {
  const desc = ((state && state.courses_catalog) || []).find(x => x.id === cid) || { name: cid, description: '' };
  area.innerHTML = '<div class="card"><div class="card-title">' + esc(desc.name) + '</div>' +
    '<div class="dim">' + esc(desc.description || '该科目通过课程注册表挂载，可直接切换至「教师对话」使用统一主教师。') + '</div></div>';
}

document.querySelectorAll('.sidebar .nav-item[data-view]').forEach(btn => {
  btn.onclick = () => {
    stopPerfTimers();
    if (typeof stopEnglishAudio === 'function') stopEnglishAudio();
    workspace = null;
    currentView = btn.getAttribute('data-view');
    renderTopMidi();
    renderMain();
  };
});

document.querySelectorAll('#subjSwitch .subj-btn').forEach(btn => {
  btn.onclick = async () => {
    const cid = btn.getAttribute('data-course');
    stopPerfTimers();
    if (typeof stopEnglishAudio === 'function') stopEnglishAudio();
    workspace = null;
    await postAction({type: 'set_active_course', course: cid});
    await fetchState();
  };
});

document.querySelectorAll('#navTabs .tab').forEach(btn => {
  btn.onclick = () => {
    stopPerfTimers();
    if (typeof stopEnglishAudio === 'function') stopEnglishAudio();
    workspace = null;
    currentTab = btn.getAttribute('data-tab');
    if (state && state.active_course === 'chinese') {
      if (currentTab === 'classical') chnMode = 'classical';
      else if (currentTab === 'practice') chnMode = 'module';
    }
    document.querySelectorAll('#navTabs .tab').forEach(b => b.classList.toggle('active', b === btn));
    renderMain();
  };
});
if ($('btnGaokaoSwitchMod')) {
  $('btnGaokaoSwitchMod').onclick = () => {
    stopPerfTimers();
    workspace = null;
    currentTab = 'outline';
    renderTopMidi();
    renderMain();
  };
}
$('btnMidiReconnect').onclick = async () => {
  await postAction({type: 'reconnect_midi', device_key: $('midiSelect').value});
  await fetchState();
};
$('btnPianoMute').onclick = () => {
  pianoMuted = !pianoMuted;
  if (pianoOutput) {
    pianoOutput.gain.setTargetAtTime(pianoMuted ? 0 : 1, audioCtx.currentTime, 0.01);
  }
  if (pianoMuted) {
    for (const midi of activeVoices.keys()) pianoNoteOff(midi);
  }
  $('btnPianoMute').textContent = pianoMuted ? '钢琴音效：关' : '钢琴音效：开';
  $('btnPianoMute').setAttribute('aria-pressed', pianoMuted ? 'true' : 'false');
};
$('midiSelect').onchange = async () => {
  await postAction({type: 'reconnect_midi', device_key: $('midiSelect').value});
  await fetchState();
};
if ($('btnPianoSamples')) {
  $('btnPianoSamples').onclick = async () => {
    const ps = state && state.piano_samples;
    if (ps && ps.installed) { preloadPianoSamples(); return; }
    await postAction({type: 'install_piano_samples'});
    await fetchState();
  };
}
if ($('btnEngRetake')) {
  $('btnEngRetake').onclick = () => startEngPlacement();
}
// 电脑键盘演奏映射（A-K 对应 C4-C5 白键，W/E/T/Y/U 对应黑键，支持和弦）与英语听写 Ctrl+R 重播
const PC_PIANO_MAP = {
  KeyA: 60, KeyW: 61, KeyS: 62, KeyE: 63, KeyD: 64, KeyF: 65, KeyT: 66,
  KeyG: 67, KeyY: 68, KeyH: 69, KeyU: 70, KeyJ: 71, KeyK: 72, KeyO: 73, KeyL: 74,
};
const pcHeldKeys = new Set();
document.addEventListener('keydown', (e) => {
  const tag = (e.target && e.target.tagName) ? e.target.tagName.toUpperCase() : '';
  const inInput = (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT');
  if (e.ctrlKey && !e.shiftKey && !e.altKey && (e.key === 'r' || e.key === 'R')) {
    if (workspace && workspace.mode === 'eng_drill') {
      e.preventDefault();
      const actEl = document.activeElement;
      const qid = (actEl && actEl.id && actEl.id.startsWith('dict_')) ? actEl.id.slice(5) : null;
      const btn = qid ? document.querySelector('[data-play-dict="' + qid + '"]') : document.querySelector('[data-play-dict]');
      if (btn) (btn.closest('.eng-player')?.querySelector('[data-eng="replay"]') || btn).click();
      return;
    }
  }
  if (inInput) return;
  if (e.ctrlKey || e.metaKey || e.altKey || e.isComposing) return;
  if (e.code === 'Space' && workspace && workspace.mode === 'performance' && workspace.prepLeft > 0) {
    e.preventDefault();
    startActualRec();
    return;
  }
  if (typeof handleStage0Midi === 'function' && (!workspace || workspace.mode === 'stage0')) {
    const midi = PC_PIANO_MAP[e.code];
    if (midi !== undefined && !pcHeldKeys.has(e.code)) {
      pcHeldKeys.add(e.code);
      if (handleStage0Midi(midi, true)) { pianoNoteOn(midi, 96); return; }
      pcHeldKeys.delete(e.code);
    }
  }
  if (workspace && (workspace.mode === 'theory' || workspace.mode === 'performance')) {
    const midi = PC_PIANO_MAP[e.code];
    if (midi !== undefined && !pcHeldKeys.has(e.code)) {
      pcHeldKeys.add(e.code);
      pianoNoteOn(midi, 96);
      if (workspace.mode === 'theory') handleTheoryMidi(midi, true);
      else handlePerfMidi(midi, true);
    }
  }
});
document.addEventListener('keyup', (e) => {
  if (!pcHeldKeys.has(e.code)) return;
  pcHeldKeys.delete(e.code);
  const midi = PC_PIANO_MAP[e.code];
  if (midi !== undefined) {
    if (typeof handleStage0Midi === 'function' && handleStage0Midi(midi, false)) { pianoNoteOff(midi); return; }
    pianoNoteOff(midi);
    if (workspace && workspace.mode === 'theory') handleTheoryMidi(midi, false);
    else if (workspace && workspace.mode === 'performance') handlePerfMidi(midi, false);
  }
});
function releaseAllPianoKeys() {
  for (const code of pcHeldKeys) {
    const midi = PC_PIANO_MAP[code];
    if (midi !== undefined) {
      pianoNoteOff(midi);
      if (workspace && workspace.mode === 'theory') handleTheoryMidi(midi, false);
      else if (workspace && workspace.mode === 'performance') handlePerfMidi(midi, false);
    }
  }
  for (const midi of activeVoices.keys()) pianoNoteOff(midi);
  pcHeldKeys.clear();
}
window.addEventListener('blur', () => {
  releaseAllPianoKeys();
  if (typeof pauseTrainingSpan === 'function') pauseTrainingSpan();
});
window.addEventListener('focus', () => {
  if (typeof resumeTrainingSpan === 'function') resumeTrainingSpan();
});
document.addEventListener('visibilitychange', () => {
  if (document.hidden) {
    flushResume();
    releaseAllPianoKeys();
    stopPerfTimers();
    if (typeof pauseTrainingSpan === 'function') pauseTrainingSpan();
    if (typeof stopEnglishAudio === 'function') stopEnglishAudio();
  } else {
    if (typeof resumeTrainingSpan === 'function') resumeTrainingSpan();
  }
});

let es = null;
function connectSSE() {
  if (es) { try { es.close(); } catch (_) {} }
  es = new EventSource('/api/events?token=' + encodeURIComponent(TOKEN));
  window.oitMotion?.bind(es);
  es.addEventListener('update', () => fetchState({fromSse: true}));
  es.addEventListener('lit_job', (ev) => {
    try {
      const d = JSON.parse(ev.data || '{}');
      const cb = d.job_id && litJobCallbacks.get(d.job_id);
      if (cb) {
        litJobCallbacks.delete(d.job_id);
        cb(d);
      }
    } catch (_) {}
  });
  es.addEventListener('eng_job', (ev) => {
    try {
      const d = JSON.parse(ev.data || '{}');
      const cb = d.job_id && engJobCallbacks.get(d.job_id);
      if (cb) {
        engJobCallbacks.delete(d.job_id);
        cb(d);
      }
    } catch (_) {}
  });
  es.addEventListener('teacher_job', (ev) => {
    try {
      const d = JSON.parse(ev.data || '{}');
      const cb = d.job_id && teacherJobCallbacks.get(d.job_id);
      if (cb) {
        teacherJobCallbacks.delete(d.job_id);
        cb(d);
      }
    } catch (_) {}
  });
  es.addEventListener('midi', (ev) => {
    try {
      const d = JSON.parse(ev.data || '{}');
      const kind = d.status & 0xF0;
      const isOn = (kind === 0x90 && d.value > 0);
      const isOff = (kind === 0x80 || (kind === 0x90 && d.value === 0));
      if (!isOn && !isOff) return;
      if (isOn) pianoNoteOn(d.key, d.value || 96);
      else pianoNoteOff(d.key);
      if (typeof handleStage0Midi === 'function' && (!workspace) && handleStage0Midi(d.key, isOn)) return;
      if (workspace && workspace.mode === 'theory') handleTheoryMidi(d.key, isOn);
      else if (workspace && workspace.mode === 'performance') handlePerfMidi(d.key, isOn);
    } catch (_) {}
  });
  es.onerror = () => { try { es.close(); } catch (_) {} setTimeout(connectSSE, 1500); };
}

document.addEventListener('input', (e) => {
  const el = e.target;
  if (!el || !el.closest || !el.closest('#mainArea, #teacherOverlay') || workspace || immersiveMode) return;
  const key = _draftKeyFor(el);
  if (!key) return;
  if (el.value) formDrafts[key] = el.value;
  else delete formDrafts[key];
});

if ($('btnCourseExit')) $('btnCourseExit').onclick = async () => { await flushResume(); postAction({ type: 'course_exit_page' }); };
if ($('btnCourseSidebar')) $('btnCourseSidebar').onclick = () => {
  if (parent !== window) parent.postMessage({type:'course_nav'}, '*');
  else postAction({ type:'course_toggle_sidebar' });
};
fetchState();
connectSSE();
</script>
</body>
</html>
"""
