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

function renderExternalView(area) {
  const list = (state && state.external_problems) || [];
  let html = '';
  if (extErr) html += '<div class="err-banner">' + esc(extErr) + '</div>';
  html += '<div class="card"><div class="card-title">导入外部题目（跨学科连续问答）</div>' +
    '<div class="dim">粘贴任意学科的题干文字或上传题目图片，由统一主教师围绕原题连续解答与追问。</div>' +
    '<div class="grid-2">' +
      '<input class="input" id="extTitleInput" placeholder="题目标题（选填）" />' +
      '<input class="input" id="extImageInput" type="file" accept="image/png,image/jpeg,image/webp" />' +
    '</div>' +
    '<textarea class="textarea" id="extContentInput" rows="3" placeholder="粘贴题目文字、条件或你的初步思路…"></textarea>' +
    '<div class="row"><div class="spacer"></div><button class="btn btn-primary" id="btnAddExtProb" ' + (extBusy ? 'disabled' : '') + '>导入题目</button></div></div>';

  if (list.length) {
    html += '<div class="card"><div class="card-title">已导入题目（' + list.length + '）</div><div class="row">';
    list.forEach(item => {
      const isAct = activeExtProblem && activeExtProblem.id === item.id;
      html += '<button class="btn ' + (isAct ? 'btn-primary' : '') + '" data-open-ext="' + esc(item.id) + '">' +
        esc(item.title) + ' (' + (item.turns || 0) + ')</button>';
    });
    html += '</div></div>';
  }

  let p = null;
  if (activeExtProblem) {
    p = activeExtProblem;
    html += '<div class="card"><div class="card-hdr"><div class="card-title">' + esc(p.title) + '</div>' +
      '<button class="btn btn-err" id="btnDelExtProb">删除题目</button></div>' +
      (p.content ? '<div class="exchange-prompt">' + esc(p.content) + '</div>' : '') +
      (p.image ? '<img src="' + esc(p.image) + '" style="max-width:100%;max-height:360px;object-fit:contain;border:1px solid var(--border);border-radius:6px" />' : '') +
      '<div class="exchange-box">' +
      (p.history || []).map((h, idx) =>
        '<div><div class="exchange-meta"><strong>你</strong><span>' + esc(h.created_at || '') + '</span></div>' +
        '<div class="exchange-prompt">' + esc(h.prompt || '') + '</div>' +
        '<div class="exchange-meta" style="margin-top:6px"><strong>主教师</strong><span>' + esc(h.model || '') + '</span></div>' +
        '<div class="exchange-reply" data-ext-reply-idx="' + idx + '">' + renderSimpleMd(h.reply || '') + '</div></div>'
      ).join('') +
      '</div>' +
      '<textarea class="textarea" id="extAskInput" rows="3" placeholder="向主教师提问（可要求轻提示、关键突破口或完整解析）…"></textarea>' +
      '<div class="row"><div class="spacer"></div><button class="btn btn-primary" id="btnSendExtAsk" ' + (extBusy ? 'disabled' : '') + '>' +
      (extBusy ? '教师思考中…' : '发送提问') + '</button></div></div>';
  }
  area.innerHTML = html;
  if (p && typeof OitVisual !== 'undefined' && typeof OitVisual.message === 'function') {
    (p.history || []).forEach((h, idx) => {
      const el = area.querySelector('[data-ext-reply-idx="' + idx + '"]');
      if (el) {
        el.innerHTML = '';
        OitVisual.message(el, h.reply || '', renderSimpleMd);
      }
    });
  }

  $('btnAddExtProb').onclick = async () => {
    const addBtn = $('btnAddExtProb');
    if (addBtn && addBtn.disabled) return;
    if (addBtn) addBtn.disabled = true;
    extErr = '';
    const title = ($('extTitleInput').value || '').trim();
    const content = ($('extContentInput').value || '').trim();
    const file = $('extImageInput').files && $('extImageInput').files[0];
    let imageData = '';
    if (file) {
      if (file.size > 4 * 1024 * 1024) { extErr = '图片不能超过 4 MiB。'; renderMain(); return; }
      imageData = await new Promise((resolve) => {
        const rd = new FileReader();
        rd.onload = () => resolve(String(rd.result || ''));
        rd.onerror = () => resolve('');
        rd.readAsDataURL(file);
      });
    }
    const r = await postAction({ type: 'ext_add_problem', title, content, image: imageData });
    if (r && r.ok) { clearFormDrafts(['extTitleInput', 'extContentInput']); activeExtProblem = r.problem; await fetchState(); }
    else { extErr = (r && r.error) || '导入失败'; renderMain(); }
  };
  document.querySelectorAll('[data-open-ext]').forEach(btn => {
    btn.onclick = async () => {
      extErr = '';
      const r = await postAction({ type: 'ext_get_problem', id: btn.getAttribute('data-open-ext') });
      if (r && r.ok) { activeExtProblem = r.problem; renderMain(); }
    };
  });
  if ($('btnDelExtProb') && activeExtProblem) {
    $('btnDelExtProb').onclick = async () => {
      const r = await postAction({ type: 'ext_remove_problem', id: activeExtProblem.id });
      if (r && r.ok) { activeExtProblem = null; await fetchState(); }
    };
  }
  if ($('btnSendExtAsk') && activeExtProblem) {
    $('btnSendExtAsk').onclick = async () => {
      const prompt = ($('extAskInput').value || '').trim();
      if (!prompt || extBusy) return;
      const pid = activeExtProblem.id;
      extBusy = true; extErr = ''; renderMain();
      const r = await postAction({ type: 'ext_ask_problem', id: pid, prompt });
      if (!r || !r.ok) {
        extBusy = false; extErr = (r && r.error) || '提问失败'; renderMain();
        const inp = $('extAskInput');
        if (inp && !inp.value) inp.value = prompt;
        return;
      }
      clearFormDrafts(['extAskInput']);
      const jid = r.job_id;
      const finish = async (res) => {
        extBusy = false;
        if (res && res.status === 'error') extErr = res.error || '模型调用失败';
        else if (res && res.problem && activeExtProblem && activeExtProblem.id === pid) activeExtProblem = res.problem;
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
  }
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
  if (!el || !el.closest || !el.closest('#mainArea') || workspace || immersiveMode) return;
  const key = _draftKeyFor(el);
  if (!key) return;
  if (el.value) formDrafts[key] = el.value;
  else delete formDrafts[key];
});

if ($('btnCourseExit')) $('btnCourseExit').onclick = async () => { await flushResume(); postAction({ type: 'course_exit_page' }); };
if ($('btnCourseSidebar')) $('btnCourseSidebar').onclick = () => postAction({ type: 'course_toggle_sidebar' });
fetchState();
connectSSE();
</script>
</body>
</html>
"""
