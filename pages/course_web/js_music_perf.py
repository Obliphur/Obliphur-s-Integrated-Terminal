# -*- coding: utf-8 -*-
"""长期课程跟谱器、自动翻页、演奏视奏工作台与 MIDI 处理。"""

JS_MUSIC_PERF = r"""// ---------------- 轨道 2：演奏与视奏工作台 ----------------
// 每遍单独持有录制快照；不把原始事件或模型输出写进交卷数据。
const performanceReviews = new WeakMap();
let reviewSerial = 0;
function reviewTake(exercise, events) {
  if (!exercise.notes?.length || !events.some(e => e.type === 'on')) return null;
  return {id: ++reviewSerial, exercise, events: events.slice(), busy: false, text: '', error: ''};
}

function drillReview(target, pitches, taps, chord = false) {
  const rhythm = !!target.beats;
  const notes = (target.beats || target.play || target.midis || []).map((v, i) =>
    ({beat: rhythm ? v : (chord ? 0 : i), midi: rhythm ? 60 : v}));
  const events = (rhythm ? taps : pitches).map((v, i) =>
    ({type: 'on', midi: rhythm ? 60 : v, ts_ms: rhythm ? v : i}));
  return reviewTake({notes, bpm: target.bpm || 66, review_mode: rhythm ? 'rhythm' : 'pitch'}, events);
}

function reviewSlot(take) {
  return take ? `<div data-review="${take.id}"></div>` : '';
}

function bindPerformanceReview(area, take) {
  if (!take) return;
  const box = area.querySelector(`[data-review="${take.id}"]`);
  if (!box) return;
  box.innerHTML = take.text ? `<div style="white-space:pre-wrap;overflow-wrap:anywhere"><strong>演奏评判</strong><br>${esc(take.text)}</div>`
    : `<button type="button" class="btn btn-sm" ${take.busy ? 'disabled' : ''}>${take.busy ? '评判中…' : '演奏评判'}</button>
       ${take.error ? `<span style="color:var(--err)">${esc(take.error)}</span>` : ''}`;
  if (take.busy || take.text) return;
  box.querySelector('button').onclick = async () => {
    if (take.busy || take.text) return;
    take.busy = true;
    take.error = '';
    bindPerformanceReview(area, take);
    const res = await postAction({type:'ai_performance_review', exercise:take.exercise, events:take.events});
    take.busy = false;
    if (res?.ok && res.review) take.text = res.review;
    else take.error = res?.error || '评判失败，请重试。';
    bindPerformanceReview(area, take);
  };
}

function savedRecDelayMode() {
  try {
    return localStorage.getItem('oit_course_rec_delay') || 'auto';
  } catch (_) {
    return 'auto';
  }
}

function saveRecDelayMode(val) {
  try { localStorage.setItem('oit_course_rec_delay', val); } catch (_) {}
}

function savedAutoPageTurn() {
  try {
    const v = localStorage.getItem('oit_course_auto_turn');
    return v === null ? true : v === '1';
  } catch (_) {
    return true;
  }
}

function saveAutoPageTurn(on) {
  try { localStorage.setItem('oit_course_auto_turn', on ? '1' : '0'); } catch (_) {}
}

function createScoreFollower(notes, timeSig = '4/4', startMeasure = 1) {
  const sorted = (notes || []).slice().sort((a, b) => (a.beat || 0) - (b.beat || 0));
  const groups = [];
  sorted.forEach(n => {
    const b = Number(n.beat || 0);
    const last = groups[groups.length - 1];
    if (last && Math.abs(b - last.beat) <= 0.05) {
      if (!last.midis.includes(n.midi)) last.midis.push(n.midi);
    } else {
      groups.push({beat: b, midis: [n.midi]});
    }
  });
  const bpm = beatsPerMeasureFromSig(timeSig);
  let cursor = 0;
  let matchedInGroup = new Set();
  let pendingJump = null;
  let hasLocked = false;

  function advanceTo(idx) {
    cursor = Math.min(groups.length, idx);
    matchedInGroup = new Set();
    pendingJump = null;
    hasLocked = true;
  }

  return {
    reset() {
      cursor = 0;
      matchedInGroup = new Set();
      pendingJump = null;
      hasLocked = false;
    },
    hasLocked() { return hasLocked; },
    currentBeat() {
      if (!groups.length) return 0;
      if (cursor >= groups.length) return groups[groups.length - 1].beat;
      return groups[cursor].beat;
    },
    currentMeasure() {
      return startMeasure + Math.floor(this.currentBeat() / bpm);
    },
    progressPct() {
      if (!groups.length) return 0;
      return Math.min(100, Math.round((cursor / groups.length) * 100));
    },
    isDone() {
      return groups.length > 0 && cursor >= groups.length;
    },
    onNoteOn(midi) {
      if (!groups.length || cursor >= groups.length) {
        return {matched: false, done: this.isDone(), beat: this.currentBeat()};
      }
      const cur = groups[cursor];
      if (cur.midis.includes(midi)) {
        matchedInGroup.add(midi);
        hasLocked = true;
        const need = cur.midis.length <= 1 ? 1 : Math.ceil(cur.midis.length * 0.6);
        if (matchedInGroup.size >= need) {
          advanceTo(cursor + 1);
        }
        return {matched: true, done: this.isDone(), beat: this.currentBeat()};
      }
      // 容错 1 步跳音恢复
      if (cursor + 1 < groups.length && groups[cursor + 1].midis.includes(midi)) {
        advanceTo(cursor + 2);
        return {matched: true, done: this.isDone(), beat: this.currentBeat()};
      }
      // 两音确认的前瞻恢复，避免单次按错导致误翻页
      if (pendingJump !== null && pendingJump < groups.length && groups[pendingJump].midis.includes(midi)) {
        advanceTo(pendingJump + 1);
        return {matched: true, done: this.isDone(), beat: this.currentBeat()};
      }
      pendingJump = null;
      for (let look = cursor + 2; look <= Math.min(groups.length - 2, cursor + 4); look++) {
        if (groups[look].midis.includes(midi)) {
          pendingJump = look + 1;
          break;
        }
      }
      return {matched: false, done: this.isDone(), beat: this.currentBeat()};
    },
  };
}

function initPerfFollower() {
  const w = workspace;
  if (!w || w.mode !== 'performance') return;
  const ex = currentPerfEx();
  if (!ex) return;
  w.follower = createScoreFollower(ex.notes, ex.time_sig, w.startMeasure || 1);
  w.followBeat = 0;
}

function scrollStaffToBeat(beat, force = false) {
  const w = workspace;
  const box = $('staffBox');
  if (!w || !box) return;
  if (!w.autoPageTurn && !force) return;
  const maxScroll = box.scrollWidth - box.clientWidth;
  if (maxScroll <= 0) return;
  const px = STAFF_X_START + Number(beat || 0) * STAFF_NOTE_SPACING;
  const rel = px - box.scrollLeft;
  if (force || rel > box.clientWidth * 0.62 || rel < 24) {
    const target = Math.max(0, Math.min(maxScroll, px - box.clientWidth * 0.25));
    box.scrollTo({left: target, behavior: force ? 'auto' : 'smooth'});
  }
}

function updatePerfLiveUI() {
  const w = workspace;
  if (!w || w.mode !== 'performance') return;
  // 1. 虚拟键盘高亮
  const vp = $('virtualPiano');
  if (vp) {
    vp.querySelectorAll('[data-midi]').forEach(k => {
      const m = parseInt(k.getAttribute('data-midi'), 10);
      k.classList.toggle('active', activeMidiKeys.has(m));
    });
  }
  // 2. 光标位置（优先跟谱识别位置，未锁定时回退节拍器游标）
  const locked = w.follower && w.follower.hasLocked();
  const beat = locked ? w.followBeat : w.activeBeat;
  const line = $('playheadLine');
  if (line) {
    if (beat !== null && beat !== undefined) {
      const hx = STAFF_X_START + Number(beat) * STAFF_NOTE_SPACING;
      line.setAttribute('x1', hx);
      line.setAttribute('x2', hx);
      line.style.display = 'inline';
    } else {
      line.style.display = 'none';
    }
  }
  // 3. 已弹过音符的轻量进度标记
  const box = $('staffBox');
  if (box && locked) {
    box.querySelectorAll('ellipse.notehead[data-beat]').forEach(el => {
      const nb = parseFloat(el.getAttribute('data-beat') || '0');
      el.style.opacity = nb < Number(beat || 0) ? '0.45' : '1';
    });
  }
  // 4. 状态徽标与录音计数
  const pill = $('followStatusPill');
  if (pill && w.follower) {
    pill.textContent = locked
      ? `跟谱中 · 第 ${w.follower.currentMeasure()} 小节 (${w.follower.progressPct()}%)`
      : '等待琴键跟谱…';
  }
  const stopBtn = $('btnStopRec');
  if (stopBtn && w.recording) {
    stopBtn.textContent = `⏹ 停止并评分（已录 ${w.recordedEvents.filter(x => x.type === 'on').length} 音）`;
  }
  if (beat !== null && beat !== undefined) {
    scrollStaffToBeat(beat, false);
  }
}

function effectiveDelaySec(ex, mode) {
  if (mode === 'auto') {
    if (ex && ex.kind === 'sight_reading') return Math.max(0, Number(ex.prep_sec || 30));
    return 3;
  }
  const n = parseInt(mode, 10);
  return isNaN(n) ? 3 : Math.max(0, n);
}

async function startFunPiece(pieceId, startMeasure = 1, keepPrefs = false) {
  stopPerfTimers();
  const prevBpm = keepPrefs && workspace ? workspace.bpmRatio : 0.8;
  const prevMetro = keepPrefs && workspace ? workspace.metronomeOn : true;
  const prevTurn = keepPrefs && workspace ? workspace.autoPageTurn : savedAutoPageTurn();
  const prevDelay = keepPrefs && workspace ? workspace.recDelayMode : savedRecDelayMode();
  const res = await postAction({type: 'start_fun_piece', piece_id: pieceId, start_measure: startMeasure, num_measures: 8});
  if (!res || !res.ok) { alert((res && res.error) || '暂时无法打开该曲目，请重试。'); return; }
  const sess = res.session;
  workspace = {
    mode: 'performance', unitId: pieceId, sessMode: 'fun',
    pieceId,
    startMeasure: sess.start_measure || 1,
    totalMeasures: sess.total_measures || 8,
    exercises: sess.exercises || [],
    exIdx: 0,
    bpmRatio: prevBpm,
    metronomeOn: prevMetro,
    autoPageTurn: prevTurn,
    recDelayMode: prevDelay,
    recording: false,
    recordedEvents: [],
    prepLeft: 0,
    prepTimer: null,
    metroTimer: null,
    activeBeat: null,
    followBeat: 0,
    follower: null,
    lastResult: null,
    takeResults: {},
    loopPractice: false,
    loopCount: 0,
  };
  initPerfFollower();
  renderMain();
}

async function startPerf(unitId, mode, practiceMode = 'similar', forceAi = false, taskType = 'sight_reading') {
  const res = await postAction({type: 'start_performance', unit_id: unitId, mode, practice_mode: practiceMode, force_ai: forceAi, task_type: taskType});
  if (!res || !res.ok) { alert((res && res.error) || '暂时无法启动演奏练习，请重试。'); return; }
  const sess = res.session;
  workspace = {
    mode: 'performance', unitId, sessMode: mode,
    exercises: sess.exercises || [],
    exIdx: 0,
    bpmRatio: 1.0,
    metronomeOn: true,
    autoPageTurn: savedAutoPageTurn(),
    recDelayMode: savedRecDelayMode(),
    recording: false,
    recordedEvents: [],
    prepLeft: 0,
    prepTimer: null,
    metroTimer: null,
    activeBeat: null,
    followBeat: 0,
    follower: null,
    lastResult: null,
    takeResults: {},
    loopPractice: false,
    loopCount: 0,
  };
  initPerfFollower();
  renderMain();
}

function currentPerfEx() {
  return (workspace && workspace.exercises && workspace.exercises[workspace.exIdx]) || null;
}

let _perfDemoTimers = [];
function stopPerfDemo() {
  _perfDemoTimers.forEach(t => clearTimeout(t));
  _perfDemoTimers = [];
}
function stopPerfTimers() {
  stopPerfDemo();
  if (!workspace) return;
  if (workspace.prepTimer) { clearInterval(workspace.prepTimer); workspace.prepTimer = null; }
  if (workspace.metroTimer) { clearInterval(workspace.metroTimer); workspace.metroTimer = null; }
}

function renderPerfWorkspace(area) {
  const w = workspace;
  const ex = currentPerfEx();
  if (!ex) return;
  const curBpm = Math.round((ex.target_bpm || 60) * w.bpmRatio);
  const res = w.lastResult;
  const take = res && performanceReviews.get(res);

  area.innerHTML = `
    <div class="row">
      <button class="btn" id="btnAskPerfTeacher">问主教师</button>
      <button class="btn" id="btnExitPerf">← 退出练琴</button>
      <div class="phase-bar">
        ${w.exercises.map((e, i) => `
          <button class="phase-step ${i===w.exIdx?'active':''} ${w.takeResults[i] && w.takeResults[i].grade!=='fail'?'done':''}" onclick="switchPerfEx(${i})">
            ${i+1}. ${e.title}
          </button>
        `).join('')}
      </div>
      <div class="spacer"></div>
      ${state.stage0_trial_only ? '<span class="pill pill-accent">试学模式（不计正式成绩）</span>' : ''}
      ${ex.auto_generated ? `<button class="btn ${w.loopPractice?'btn-ok':''}" id="btnTogglePerfLoop">${w.loopPractice ? '🔁 循环练习: 开' : '🔁 循环练习: 关'}</button>` : ''}
      <button class="btn btn-primary" id="btnFinishPerf">完成本次演奏课</button>
    </div>

    <div class="card">
      <div class="card-hdr">
        <div class="row" style="gap:8px;align-items:center">
          <div class="card-title">${ex.title}</div>
          <span class="pill">${ex.time_sig} · 目标 ${ex.target_bpm} BPM</span>
          ${w.sessMode === 'fun' ? '<span class="pill pill-accent">娱乐模式</span>' : ''}
        </div>
        <div class="gk-ctrl-group">
          ${ex.kind === 'sight_reading' ? '<button class="btn btn-sm" id="btnNewSR">🎲 换一首新视奏</button>' : ''}
          ${w.sessMode === 'fun' ? `
            <button class="btn btn-sm" id="btnPrevSeg" ${(w.startMeasure || 1) <= 1 ? 'disabled' : ''}>⬅ 上一段</button>
            <button class="btn btn-sm" id="btnNextSeg" ${(w.startMeasure || 1) + 8 > (w.totalMeasures || 8) ? 'disabled' : ''}>下一段 ➡</button>
          ` : ''}
          <button class="btn btn-sm" id="btnResetFollow">↺ 回到开头</button>
          <button class="btn btn-sm btn-primary" id="btnDemoPlay">▶ 示范试听</button>
        </div>
      </div>
      <div class="gk-ctrl-bar">
        <div class="gk-ctrl-group">
          <label class="dim" style="display:inline-flex;align-items:center;gap:6px">速度 ${Math.round(w.bpmRatio*100)}% (${curBpm} BPM)
            <input type="range" min="${w.sessMode==='fun'?50:60}" max="100" step="5" value="${Math.round(w.bpmRatio*100)}" id="bpmSlider" style="width:110px;accent-color:var(--accent)"/>
          </label>
          <button class="btn btn-sm ${Math.round(w.bpmRatio*100)===60?'btn-primary':''}" data-slow-step="0.6" title="慢练拆解 60%">60%</button>
          <button class="btn btn-sm ${Math.round(w.bpmRatio*100)===80?'btn-primary':''}" data-slow-step="0.8" title="提速巩固 80%">80%</button>
          <button class="btn btn-sm ${Math.round(w.bpmRatio*100)===100?'btn-primary':''}" data-slow-step="1.0" title="原速检验 100%">100%</button>
        </div>
        <div class="gk-ctrl-group">
          <button class="btn btn-sm ${w.metronomeOn?'btn-ok':''}" id="btnToggleMetro">${w.metronomeOn?'节拍器: 开':'节拍器: 关'}</button>
          <button class="btn btn-sm ${w.autoPageTurn?'btn-ok':''}" id="btnAutoTurn">${w.autoPageTurn?'📖 自动翻页: 开':'📖 自动翻页: 关'}</button>
        </div>
      </div>
      <div class="row">
        <div class="dim">${ex.tips}</div>
        <div class="spacer"></div>
        <span class="pill" id="followStatusPill">${w.follower && w.follower.hasLocked() ? `跟谱中 · 第 ${w.follower.currentMeasure()} 小节 (${w.follower.progressPct()}%)` : '等待琴键跟谱…'}</span>
      </div>
      <div class="staff-box" id="staffBox">${renderStaffSVG(ex.notes, ex.clef, res && (!take || take.exercise.notes === ex.notes) ? res.note_results : null, (w.follower && w.follower.hasLocked()) ? w.followBeat : w.activeBeat, ex.time_sig, w.startMeasure || 1)}</div>
      <div class="row">
        <select class="select" id="recDelaySelect" ${(w.recording || w.prepLeft > 0) ? 'disabled' : ''}>
          <option value="auto" ${w.recDelayMode==='auto'?'selected':''}>延时: 自动(视奏${ex.prep_sec||30}s/其他3s)</option>
          <option value="0" ${w.recDelayMode==='0'?'selected':''}>无延时（立即开始）</option>
          <option value="3" ${w.recDelayMode==='3'?'selected':''}>延时 3 秒</option>
          <option value="5" ${w.recDelayMode==='5'?'selected':''}>延时 5 秒</option>
          <option value="10" ${w.recDelayMode==='10'?'selected':''}>延时 10 秒</option>
          <option value="15" ${w.recDelayMode==='15'?'selected':''}>延时 15 秒</option>
          <option value="30" ${w.recDelayMode==='30'?'selected':''}>延时 30 秒</option>
        </select>
        ${w.prepLeft > 0 ? `
          <span class="pill pill-accent">准备倒计时：${w.prepLeft}s（按空格或高音区立即开弹）</span>
          <button class="btn" id="btnCancelPrep">⏹ 取消倒计时</button>
        ` : ''}
        ${w.recording ? `<button class="btn btn-err" id="btnStopRec">⏹ 停止并评分（已录 ${w.recordedEvents.filter(x=>x.type==='on').length} 音）</button>`
                      : (w.prepLeft > 0 ? '' : `<button class="btn btn-primary" id="btnStartRec">⏺ 开始录制（${effectiveDelaySec(ex, w.recDelayMode) > 0 ? effectiveDelaySec(ex, w.recDelayMode) + 's 后开始' : '立即开始'}）</button>`)}
        ${w.recording ? '<span class="pill pill-accent">正在监听 MIDI 琴键 / 虚拟键盘…</span>' : ''}
      </div>
      ${renderVirtualPiano()}
    </div>

    ${res ? `
      <div class="card">
        <div class="card-hdr">
          <div class="card-title">本遍评分结果</div>
          ${gradeBadge(res.grade)}
        </div>
        <div class="row">
          <div style="font-size:26px;font-weight:700">${res.score} 分</div>
          <span class="pill">实际速度 ${res.achieved_bpm} BPM (${Math.round(res.speed_ratio*100)}%)</span>
          ${res.red_measures.length ? `<span class="badge badge-fail">标红小节：${res.red_measures.join(', ')}</span>` : ''}
        </div>
        <div class="dim">音准 ${res.breakdown.pitch}/40 · 节奏稳度 ${res.breakdown.rhythm}/45 · 时值与触键 ${res.breakdown.touch}/15</div>
        ${res.hard_gate_failed.length ? `<div style="color:var(--err)">触发硬门槛：${res.hard_gate_failed.join('；')}</div>` : ''}
        <div class="dim">亮点：${(res.highlights||[]).join('；') || '—'}</div>
        <div class="dim">改进点：${(res.weaknesses||[]).join('；') || '无'}</div>
        ${reviewSlot(take)}
      </div>
    ` : ''}
  `;

  bindPerformanceReview(area, take);
  if ($('btnAskPerfTeacher')) {
    $('btnAskPerfTeacher').onclick = () => {
      const ex = (workspace && Array.isArray(workspace.exercises) && workspace.exercises[workspace.exIdx]) || {};
      askTeacherWithContext('music', '我在音乐演奏单元 ' + (workspace.unitId || '') + ' 练习「' + (ex.title || '当前曲目') + '」时遇到卡点，请给我练琴拆解建议和轻提示。');
    };
  }
  $('btnExitPerf').onclick = () => { stopPerfTimers(); workspace = null; fetchState(); };
  if ($('btnTogglePerfLoop')) $('btnTogglePerfLoop').onclick = () => {
    w.loopPractice = !w.loopPractice;
    renderMain();
  };
  if ($('btnNewSR')) $('btnNewSR').onclick = async () => {
    stopPerfTimers();
    w.recording = false; w.prepLeft = 0; w.lastResult = null;
    delete w.takeResults[w.exIdx];
    const r = await postAction({type: 'new_sight_reading', unit_id: w.unitId});
    if (r && r.ok && r.exercise) {
      w.exercises[w.exIdx] = r.exercise;
      initPerfFollower();
      renderMain();
    }
  };
  if ($('btnPrevSeg')) $('btnPrevSeg').onclick = () => startFunPiece(w.pieceId, Math.max(1, (w.startMeasure || 1) - 8), true);
  if ($('btnNextSeg')) $('btnNextSeg').onclick = () => startFunPiece(w.pieceId, (w.startMeasure || 1) + 8, true);
  document.querySelectorAll('[data-slow-step]').forEach(btn => {
    btn.onclick = () => {
      w.bpmRatio = Number(btn.getAttribute('data-slow-step')) || 1.0;
      renderMain();
    };
  });
  $('bpmSlider').oninput = (e) => { w.bpmRatio = parseInt(e.target.value, 10) / 100; renderMain(); };
  $('btnToggleMetro').onclick = () => { w.metronomeOn = !w.metronomeOn; renderMain(); };
  $('btnAutoTurn').onclick = () => { w.autoPageTurn = !w.autoPageTurn; saveAutoPageTurn(w.autoPageTurn); renderMain(); };
  $('btnResetFollow').onclick = () => {
    if (w.follower) w.follower.reset();
    w.followBeat = 0;
    w.activeBeat = null;
    renderMain();
    scrollStaffToBeat(0, true);
  };
  $('btnDemoPlay').onclick = () => {
    stopPerfDemo();
    const beatSec = 60 / curBpm;
    ex.notes.forEach(n => {
      const delayMs = Math.max(0, Math.round(n.beat * beatSec * 1000));
      const t = setTimeout(() => {
        playTone(n.midi, n.dur * beatSec * 0.9, 0);
      }, delayMs);
      _perfDemoTimers.push(t);
    });
  };
  if ($('recDelaySelect')) $('recDelaySelect').onchange = (e) => {
    w.recDelayMode = e.target.value;
    saveRecDelayMode(w.recDelayMode);
    renderMain();
  };
  if ($('btnCancelPrep')) $('btnCancelPrep').onclick = () => {
    stopPerfTimers();
    w.prepLeft = 0;
    renderMain();
  };
  if ($('btnStartRec')) $('btnStartRec').onclick = beginPerfRecording;
  if ($('btnStopRec')) $('btnStopRec').onclick = stopAndGradePerf;
  $('btnFinishPerf').onclick = async () => {
    if (w._finishing) return;
    w._finishing = true;
    const btn = $('btnFinishPerf');
    if (btn) btn.disabled = true;
    stopPerfTimers();
    await postPracticeResult(w, {
      type: 'finish_performance_session',
      unit_id: w.unitId,
      mode: w.sessMode,
      take_results: Object.values(w.takeResults),
    });
    workspace = null;
    await fetchState();
  };
  bindVirtualPiano((m) => handlePerfMidi(m, true), (m) => handlePerfMidi(m, false));
}

function switchPerfEx(i) {
  stopPerfTimers();
  workspace.exIdx = i;
  workspace.recording = false;
  workspace.prepLeft = 0;
  workspace.activeBeat = null;
  workspace.lastResult = workspace.takeResults[i] || null;
  initPerfFollower();
  renderMain();
}

function beginPerfRecording() {
  const w = workspace;
  const ex = currentPerfEx();
  stopPerfTimers();
  w.lastResult = null;
  w.recordedEvents = [];
  const delaySec = effectiveDelaySec(ex, w.recDelayMode);
  if (delaySec > 0) {
    w.prepLeft = delaySec;
    if (w.metronomeOn && w.prepLeft <= 3) playClick(false);
    w.prepTimer = setInterval(() => {
      w.prepLeft -= 1;
      if (w.prepLeft <= 0) {
        startActualRec();
      } else {
        if (w.metronomeOn && w.prepLeft <= 3) playClick(false);
        renderMain();
      }
    }, 1000);
    renderMain();
  } else {
    startActualRec();
  }
}

function startActualRec() {
  const w = workspace;
  const ex = currentPerfEx();
  stopPerfTimers();
  w.prepLeft = 0;
  w.recording = true;
  w.activeBeat = 0;
  if (w.follower) w.follower.reset();
  w.followBeat = 0;
  const curBpm = Math.round((ex.target_bpm || 60) * w.bpmRatio);
  w.recordingBpm = curBpm;
  const beatMs = 60000 / curBpm;
  if (w.metronomeOn) playClick(true);
  w.metroTimer = setInterval(() => {
    w.activeBeat = (w.activeBeat || 0) + 1;
    if (w.metronomeOn) playClick(w.activeBeat % 4 === 0);
    updatePerfLiveUI();
  }, beatMs);
  renderMain();
}

async function stopAndGradePerf() {
  const w = workspace;
  if (!w?.recording) return;
  const ex = currentPerfEx(), index = w.exIdx, events = w.recordedEvents;
  const take = reviewTake({...ex, practice_bpm:w.recordingBpm}, events);
  stopPerfTimers();
  w.recording = false;
  w.activeBeat = null;
  const res = await postAction({
    type: 'grade_performance_take',
    exercise: ex,
    events,
  });
  if (workspace !== w || w.exIdx !== index || ex !== currentPerfEx() || events !== w.recordedEvents) return;
  if (res && res.ok) {
    if (take) performanceReviews.set(res.result, take);
    w.lastResult = res.result;
    w.takeResults[w.exIdx] = res.result;
    if (w.loopPractice && ex.auto_generated) {
      w.loopCount = (w.loopCount || 0) + 1;
      const rr = await postAction({type: 'new_sight_reading', unit_id: w.unitId});
      if (workspace === w && index === w.exIdx && ex === currentPerfEx() && events === w.recordedEvents && rr?.ok && rr.exercise) {
        w.exercises[w.exIdx] = rr.exercise;
        initPerfFollower();
      }
    }
  }
  renderMain();
}

function handlePerfMidi(midi, isOn) {
  if (isOn) activeMidiKeys.add(midi); else activeMidiKeys.delete(midi);
  const w = workspace;
  if (w && w.prepLeft > 0 && isOn && midi >= 79) {
    startActualRec();
    return;
  }
  if (w && w.recording) {
    w.recordedEvents.push({type: isOn ? 'on' : 'off', midi, ts_ms: performance.now()});
  }
  if (w && isOn && w.follower) {
    const res = w.follower.onNoteOn(midi);
    w.followBeat = res.beat;
    updatePerfLiveUI();
    if (w.sessMode === 'fun' && w.autoPageTurn && !w.recording && res.done && ((w.startMeasure || 1) + 8 <= (w.totalMeasures || 8))) {
      setTimeout(() => {
        if (workspace === w && !w.recording) {
          startFunPiece(w.pieceId, (w.startMeasure || 1) + 8, true);
        }
      }, 350);
    }
    return;
  }
  updatePerfLiveUI();
}

"""
