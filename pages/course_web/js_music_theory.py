# -*- coding: utf-8 -*-
"""长期课程 SVG 五线谱、虚拟钢琴与乐理练耳工作台。"""

JS_MUSIC_THEORY = r"""// ---------------- SVG 五线谱渲染 ----------------
const DIATONIC_MAP = {0:0, 1:0, 2:1, 3:2, 4:2, 5:3, 6:3, 7:4, 8:5, 9:5, 10:6, 11:6};
const SHARP_PCS = new Set([1, 6]); // C#, F#
const FLAT_PCS = new Set([3, 8, 10]); // Eb, Ab, Bb
const LETTER_STEP = {C:0, D:1, E:2, F:3, G:4, A:5, B:6};

function parseNoteSpelling(n) {
  if (n && n.spelling) {
    const m = String(n.spelling).trim().match(/^([A-Ga-g])([#b♯♭♮]?)(-?\d)$/);
    if (m) {
      const oct = parseInt(m[3], 10);
      const step = oct * 7 + LETTER_STEP[m[1].toUpperCase()];
      const accRaw = m[2];
      const acc = accRaw === '#' || accRaw === '♯' ? '#' : (accRaw === 'b' || accRaw === '♭' ? 'b' : (accRaw === '♮' ? 'nat' : ''));
      return {step, acc};
    }
  }
  const midi = Number(n.midi || 60);
  const oct = Math.floor(midi / 12) - 1;
  const pc = ((midi % 12) + 12) % 12;
  const acc = SHARP_PCS.has(pc) ? '#' : (FLAT_PCS.has(pc) ? 'b' : '');
  return {step: oct * 7 + DIATONIC_MAP[pc], acc};
}

function midiToStep(m) {
  const oct = Math.floor(m / 12) - 1;
  return oct * 7 + DIATONIC_MAP[((m % 12) + 12) % 12];
}
const STAFF_X_START = 76;
const STAFF_NOTE_SPACING = 36;

function beatsPerMeasureFromSig(timeSig) {
  const parts = String(timeSig || '4/4').split('/');
  const num = parseInt(parts[0] || '4', 10);
  const den = parseInt(parts[1] || '4', 10);
  if (!num || !den) return 4;
  return num * (4 / den);
}

function renderSingleStaff(notes, clef, width, xStart, noteSpacing, noteResults, timeSig = '4/4') {
  const yMid = 62; // B4 for treble, D3 for bass
  const refStep = clef === 'bass' ? midiToStep(50) : midiToStep(71); // D3=50, B4=71
  const stepH = 5;
  const bpm = beatsPerMeasureFromSig(timeSig);
  const sigParts = String(timeSig || '4/4').split('/');
  const sigTop = sigParts[0] || '4';
  const sigBot = sigParts[1] || '4';
  let svg = '';
  for (let i = -2; i <= 2; i++) {
    const y = yMid + i * 10;
    svg += `<line x1="18" y1="${y}" x2="${width-12}" y2="${y}" stroke="#334155" stroke-width="1.1"/>`;
  }
  svg += `<text x="22" y="${yMid + 8}" font-size="28" fill="#0f172a" font-family="serif">${clef==='bass'?'𝄢':'𝄞'}</text>`;
  svg += `<text x="48" y="${yMid - 4}" font-size="14" font-weight="700" text-anchor="middle" fill="#0f172a" font-family="serif">${sigTop}</text>`;
  svg += `<text x="48" y="${yMid + 14}" font-size="14" font-weight="700" text-anchor="middle" fill="#0f172a" font-family="serif">${sigBot}</text>`;
  const barAcc = {};
  notes.forEach((n, idx) => {
    const beatVal = n.beat !== undefined ? n.beat : idx;
    const x = xStart + beatVal * noteSpacing;
    const dur = n.dur || 1;
    if (n.rest) {
      if (dur >= 4) svg += `<rect x="${x-5}" y="${yMid-10}" width="10" height="4.5" fill="#0f172a"/>`;
      else if (dur >= 2) svg += `<rect x="${x-5}" y="${yMid-4.5}" width="10" height="4.5" fill="#0f172a"/>`;
      else if (dur >= 1) svg += `<text x="${x}" y="${yMid+8}" font-size="22" text-anchor="middle" fill="#0f172a" font-family="serif">𝄽</text>`;
      else svg += `<text x="${x}" y="${yMid+6}" font-size="18" text-anchor="middle" fill="#0f172a" font-family="serif">𝄾</text>`;
      return;
    }
    const barIdx = Math.floor(beatVal / bpm);
    const {step, acc} = parseNoteSpelling(n);
    const y = yMid - (step - refStep) * stepH;
    // 加线
    for (let ls = refStep + 6; ls <= step; ls += 2) {
      const ly = yMid - (ls - refStep) * stepH;
      svg += `<line x1="${x-10}" y1="${ly}" x2="${x+10}" y2="${ly}" stroke="#334155" stroke-width="1.1"/>`;
    }
    for (let ls = refStep - 6; ls >= step; ls -= 2) {
      const ly = yMid - (ls - refStep) * stepH;
      svg += `<line x1="${x-10}" y1="${ly}" x2="${x+10}" y2="${ly}" stroke="#334155" stroke-width="1.1"/>`;
    }
    const stateKey = `${barIdx}:${step}`;
    const prevAcc = barAcc[stateKey] || '';
    if (acc === '#' && prevAcc !== '#') {
      svg += `<text x="${x-16}" y="${y+4}" font-size="13" fill="#0f172a">♯</text>`;
      barAcc[stateKey] = '#';
    } else if (acc === 'b' && prevAcc !== 'b') {
      svg += `<text x="${x-16}" y="${y+4}" font-size="13" fill="#0f172a">♭</text>`;
      barAcc[stateKey] = 'b';
    } else if ((acc === 'nat' || acc === '') && (prevAcc === '#' || prevAcc === 'b')) {
      svg += `<text x="${x-16}" y="${y+4}" font-size="13" fill="#0f172a">♮</text>`;
      barAcc[stateKey] = '';
    }

    let fill = '#0f172a';
    if (noteResults && noteResults[idx]) fill = noteResults[idx].ok ? '#059669' : '#dc2626';
    const hollow = dur >= 2;
    svg += `<ellipse class="notehead" data-beat="${beatVal}" cx="${x}" cy="${y}" rx="6.5" ry="4.5" fill="${hollow?'#ffffff':fill}" stroke="${fill}" stroke-width="1.8" transform="rotate(-15 ${x} ${y})"/>`;
    if (Math.abs(dur - 1.5) < 0.01 || Math.abs(dur - 3.0) < 0.01 || Math.abs(dur - 0.75) < 0.01) {
      svg += `<circle cx="${x+10}" cy="${y-1.5}" r="2" fill="${fill}"/>`;
    }
    if (dur < 4) {
      const stemUp = step <= refStep;
      const sx = stemUp ? x + 5.5 : x - 5.5;
      const sy2 = stemUp ? y - 24 : y + 24;
      svg += `<line x1="${sx}" y1="${y}" x2="${sx}" y2="${sy2}" stroke="${fill}" stroke-width="1.5"/>`;
      if (dur <= 0.5) {
        svg += `<path d="M${sx} ${sy2} Q${sx+8} ${sy2+8} ${sx+4} ${sy2+15}" stroke="${fill}" stroke-width="1.6" fill="none"/>`;
      }
    }
    if (n.staccato) {
      svg += `<circle cx="${x}" cy="${step <= refStep ? y + 10 : y - 10}" r="1.8" fill="${fill}"/>`;
    }
    if (n.dyn) {
      svg += `<text x="${x}" y="${yMid + 40}" font-size="11" font-style="italic" font-weight="700" text-anchor="middle" fill="#334155" font-family="serif">${n.dyn}</text>`;
    }
    if (n.finger) {
      svg += `<text x="${x-3}" y="${y-14}" font-size="10" fill="#475569">${n.finger}</text>`;
    }
  });
  return svg;
}

function renderStaffSVG(notes, clef, noteResults = null, activeBeat = null, timeSig = '4/4', startMeasure = 1) {
  const maxBeat = notes.reduce((a, n) => Math.max(a, (n.beat || 0) + (n.dur || 1)), Math.max(4, notes.length));
  const noteSpacing = STAFF_NOTE_SPACING;
  const xStart = STAFF_X_START;
  const width = Math.max(460, xStart + maxBeat * noteSpacing + 30);
  const bpm = beatsPerMeasureFromSig(timeSig);
  const numBars = Math.max(1, Math.ceil(maxBeat / bpm));
  const isGrand = clef === 'grand';
  const height = isGrand ? 216 : 122;
  const yTop = isGrand ? 42 : 42;
  const yBot = isGrand ? 178 : 82;

  let barsSvg = '';
  for (let m = 0; m < numBars; m++) {
    const bx = xStart + m * bpm * noteSpacing - 12;
    if (m > 0) {
      barsSvg += `<line x1="${bx}" y1="${yTop}" x2="${bx}" y2="${yBot}" stroke="#94a3b8" stroke-width="1"/>`;
    }
    barsSvg += `<text x="${Math.max(54, bx + 4)}" y="16" font-size="10.5" fill="#64748b" font-weight="600">${startMeasure + m}</text>`;
  }

  const hasHead = activeBeat !== null && activeBeat !== undefined;
  const hx = hasHead ? (xStart + activeBeat * noteSpacing) : xStart;
  const playheadSvg = `<line id="playheadLine" x1="${hx}" y1="20" x2="${hx}" y2="${height - 10}" stroke="#2563eb" stroke-width="2.2" stroke-dasharray="4 2" style="display:${hasHead?'inline':'none'}"/>`;

  if (isGrand) {
    const rh = notes.filter(n => (n.hand ? n.hand === 'R' : n.midi >= 60));
    const lh = notes.filter(n => (n.hand ? n.hand === 'L' : n.midi < 60));
    return `<svg width="${width}" height="216" viewBox="0 0 ${width} 216">
      <line x1="16" y1="42" x2="16" y2="176" stroke="#0f172a" stroke-width="2.5"/>
      ${barsSvg}
      <g>${renderSingleStaff(rh, 'treble', width, xStart, noteSpacing, null, timeSig)}</g>
      <g transform="translate(0, 96)">${renderSingleStaff(lh, 'bass', width, xStart, noteSpacing, null, timeSig)}</g>
      ${playheadSvg}
    </svg>`;
  }
  return `<svg width="${width}" height="122" viewBox="0 0 ${width} 122">${barsSvg}${renderSingleStaff(notes, clef || 'treble', width, xStart, noteSpacing, noteResults, timeSig)}${playheadSvg}</svg>`;
}

function renderVirtualPiano() {
  const wHtml = WHITE_NOTES.map(m => {
    const cls = ['wk', activeMidiKeys.has(m)?'active':'', flashKeys.get(m)||''].filter(Boolean).join(' ');
    return `<div class="${cls}" data-midi="${m}">${m%12===0 ? midiName(m) : ''}</div>`;
  }).join('');
  const totalW = WHITE_NOTES.length;
  const bHtml = BLACK_NOTES.map(b => {
    const leftPct = ((b.afterIdx + 1) / totalW) * 100;
    const cls = ['bk', activeMidiKeys.has(b.midi)?'active':'', flashKeys.get(b.midi)||''].filter(Boolean).join(' ');
    return `<div class="${cls}" style="left:${leftPct.toFixed(2)}%" data-midi="${b.midi}"></div>`;
  }).join('');
  return `<div class="piano-wrap" id="virtualPiano">${wHtml}${bHtml}</div>`;
}

function bindVirtualPiano(onDown, onUp) {
  const el = $('virtualPiano');
  if (!el) return;
  el.querySelectorAll('[data-midi]').forEach(k => {
    const m = parseInt(k.getAttribute('data-midi'), 10);
    let down = false;
    k.onmousedown = () => { down = true; pianoNoteOn(m, 0.82); onDown(m); };
    k.onmouseup = () => { if (down) { down = false; pianoNoteOff(m); onUp && onUp(m); } };
    k.onmouseleave = () => { if (down) { down = false; pianoNoteOff(m); onUp && onUp(m); } };
  });
}

// ---------------- 轨道 1：乐理与练耳工作台 ----------------
async function startTheory(unitId, mode, practiceMode = 'similar') {
  const res = await postAction({type: 'start_theory', unit_id: unitId, mode, practice_mode: practiceMode});
  if (!res || !res.ok) { alert((res && res.error) || '暂时无法启动乐理练习，请重试。'); return; }
  const sess = res.session;
  workspace = {
    mode: 'theory', unitId,
    phase: 'concepts', // concepts | drills | quiz | done
    concepts: sess.concept_cards || [],
    drills: sess.drills || [],
    quiz: sess.quiz || [],
    autoPhases: new Set(sess.auto_generated_phases || ['drills', 'quiz']),
    idx: 0,
    drillResults: [],
    lastDrillResults: null,
    quizResults: [],
    lastQuizResults: null,
    loopPractice: false,
    loopCount: 0,
    replays: 0,
    itemMissed: false,
    _advancing: false,
    autoPlayTimer: null,
    itemStartedAt: performance.now(),
    chordHeld: new Set(),
    rhythmTaps: [],
    melodyBuffer: [],
    feedback: '',
    summary: null,
  };
  renderMain();
}

function isTheoryEarItem(item) {
  if (!item) return false;
  return ['ear_direction', 'ear_step_skip', 'ear_interval', 'ear_choice', 'ear_rhythm_tap', 'ear_melody_playback'].includes(item.kind);
}

function clearTheoryAutoPlay() {
  if (workspace && workspace.autoPlayTimer) {
    clearTimeout(workspace.autoPlayTimer);
    workspace.autoPlayTimer = null;
  }
}

function playTheoryItemAudio(item, isManualReplay = false) {
  if (!item || !workspace || workspace.mode !== 'theory') return;
  if (isManualReplay) workspace.replays += 1;
  if (['ear_direction', 'ear_step_skip', 'ear_interval', 'ear_choice'].includes(item.kind)) {
    (item.target.play || []).forEach((stepItem, i) => {
      if (Array.isArray(stepItem)) {
        stepItem.forEach(m => playTone(m, 0.75, i * 0.75));
      } else {
        playTone(stepItem, 0.5, i * 0.55);
      }
    });
  } else if (item.kind === 'ear_rhythm_tap') {
    const step = 60 / (item.target.bpm || 66);
    (item.target.beats || []).forEach(b => playClick(b === 0, b * step));
  } else if (item.kind === 'ear_melody_playback') {
    (item.target.play || []).forEach((m, i) => playTone(m, 0.45, i * 0.5));
  }
  if (isManualReplay) renderMain();
}

function scheduleTheoryAutoPlay() {
  clearTheoryAutoPlay();
  const w = workspace;
  if (!w || w.mode !== 'theory' || (w.phase !== 'drills' && w.phase !== 'quiz')) return;
  const item = currentTheoryItem();
  if (!isTheoryEarItem(item)) return;
  const expectPhase = w.phase;
  const expectIdx = w.idx;
  const expectId = item.id;
  w.autoPlayTimer = setTimeout(() => {
    if (!workspace || workspace.mode !== 'theory') return;
    if (workspace.phase !== expectPhase || workspace.idx !== expectIdx) return;
    const cur = currentTheoryItem();
    if (!cur || cur.id !== expectId) return;
    playTheoryItemAudio(cur, false);
  }, 300);
}

function currentTheoryItem() {
  if (!workspace || workspace.mode !== 'theory') return null;
  const list = workspace.phase === 'quiz' ? workspace.quiz : workspace.drills;
  return list[workspace.idx] || null;
}

function renderTheoryWorkspace(area) {
  const w = workspace;
  const item = currentTheoryItem();
  const isAutoPhase = w.autoPhases && w.autoPhases.has(w.phase);
  const phaseStep = (p, label) => `<div class="phase-step ${w.phase===p?'active':''}">${label}</div>`;
  let body = '';

  if (w.phase === 'concepts') {
    body = w.concepts.map(c => `
      <div class="card"><div class="card-title">${c.title}</div><div class="dim">${c.body}</div></div>
    `).join('') + `
      <div class="row"><div class="spacer"></div><button class="btn btn-primary" id="btnGoDrills">进入交互练习 (${w.drills.length} 题)</button></div>
    `;
  } else if (w.phase === 'done' && w.summary) {
    const s = w.summary;
    body = `
      <div class="card">
        <div class="card-hdr">
          <div class="card-title">乐理与练耳 · 本次结算</div>
          ${gradeBadge(s.grade)}
        </div>
        <div style="font-size:28px;font-weight:700">${s.score} 分</div>
        <div class="dim">正确率得分：${s.breakdown.accuracy} / 70 · 流畅度得分：${s.breakdown.fluency} / 30</div>
        ${s.hard_gate_failed.length ? `<div style="color:var(--err)">触发硬门槛：${s.hard_gate_failed.join('；')}</div>` : ''}
        <div class="dim">亮点：${(s.highlights||[]).join('；') || '—'}</div>
        <div class="dim">短板：${(s.weaknesses||[]).join('；') || '无'}</div>
        <div class="row"><div class="spacer"></div><button class="btn btn-primary" id="btnBackToday">返回今日大厅</button></div>
      </div>
    `;
  } else if (item) {
    const list = w.phase === 'quiz' ? w.quiz : w.drills;
    const isStaff = item.kind === 'staff_to_key';
    const isEarChoice = ['ear_direction', 'ear_step_skip', 'ear_interval', 'ear_choice'].includes(item.kind);
    const isRhythm = item.kind === 'ear_rhythm_tap';
    const isMelody = item.kind === 'ear_melody_playback';

    body = `
      <div class="card">
        <div class="card-hdr">
          <div class="card-title">${w.phase==='quiz'?'限时小测':'交互练习'} (${w.idx+1} / ${list.length})${w.loopPractice && w.loopCount > 0 ? ` · 第 ${w.loopCount + 1} 轮` : ''}</div>
          <div class="row">
            <span class="pill">${item.hint || ''}</span>
            <button class="btn" id="btnAskTheoryTeacher">带题问教师</button>
          </div>
        </div>
        <div style="font-size:16px;font-weight:600">${item.prompt}</div>
        ${isStaff ? `<div class="staff-box">${renderStaffSVG([{midi:item.target.midis[0], beat:0, dur:1}], item.clef || 'treble')}</div>` : ''}
        ${isEarChoice ? `
          <div class="row">
            <button class="btn btn-primary" id="btnPlayEar">🔊 播放音频 (已重听 ${w.replays} 次)</button>
            ${(item.target.choices||[]).map(c => `<button class="btn ear-choice" data-val="${c.value}">${c.label}</button>`).join('')}
          </div>
        ` : ''}
        ${isRhythm ? `
          <div class="row">
            <button class="btn btn-primary" id="btnPlayRhythm">🔊 听示范节奏 (已重听 ${w.replays} 次)</button>
            <span class="pill">已敲击：${w.rhythmTaps.length} / ${item.target.beats.length} 下（敲任意琴键）</span>
            <button class="btn" id="btnSubmitRhythm">提交节奏</button>
          </div>
        ` : ''}
        ${isMelody ? `
          <div class="row">
            <button class="btn btn-primary" id="btnPlayMelody">🔊 听示范旋律 (已重听 ${w.replays} 次)</button>
            <span class="pill">已弹：${w.melodyBuffer.map(midiName).join(' → ') || '等待琴键输入'}</span>
            <button class="btn" id="btnClearMelody">重弹</button>
          </div>
        ` : ''}
        ${w.feedback ? `<div style="font-weight:600;color:${w.feedback.startsWith('✓')?'var(--ok)':'var(--err)'}">${w.feedback}</div>` : ''}
        ${renderVirtualPiano()}
      </div>
    `;
  }

  const canAdvanceAfterLoop = isAutoPhase && w.loopPractice && w.loopCount >= 1;
  area.innerHTML = `
    <div class="row">
      <button class="btn" id="btnExitWs">← 退出练习</button>
      <div class="phase-bar">
        ${phaseStep('concepts', '1. 概念卡片')}
        ${phaseStep('drills', '2. 交互练习')}
        ${phaseStep('quiz', '3. 限时小测')}
        ${phaseStep('done', '4. 结算')}
      </div>
      <div class="spacer"></div>
      ${state.stage0_trial_only ? '<span class="pill pill-accent">试学循环（不计正式成绩）</span>' : ''}
      ${isAutoPhase ? `<button class="btn ${w.loopPractice ? 'btn-ok' : ''}" id="btnToggleTheoryLoop">${w.loopPractice ? '🔁 循环练习: 开' : '🔁 循环练习: 关'}</button>` : ''}
      ${canAdvanceAfterLoop ? `<button class="btn btn-primary" id="btnFinishTheoryLoop">${w.phase === 'drills' ? '进入下一阶段 →' : '结束循环并结算 →'}</button>` : ''}
      <button class="btn" id="btnRerollTheory">🎲 换一组新题</button>
    </div>
    ${body}
    ${reviewSlot(w.lastReview)}
  `;
  bindPerformanceReview(area, w.lastReview);

  $('btnExitWs').onclick = () => { clearTheoryAutoPlay(); workspace = null; fetchState(); };
  if ($('btnToggleTheoryLoop')) $('btnToggleTheoryLoop').onclick = () => {
    w.loopPractice = !w.loopPractice;
    renderMain();
  };
  if ($('btnFinishTheoryLoop')) $('btnFinishTheoryLoop').onclick = async () => {
    clearTheoryAutoPlay();
    if (w.phase === 'drills') {
      w.phase = 'quiz'; w.idx = 0; w.loopCount = 0; w.replays = 0; w.itemMissed = false; w.feedback = '';
      w.itemStartedAt = performance.now();
      renderMain();
      scheduleTheoryAutoPlay();
    } else {
      await finishTheoryWithLastResults();
    }
  };
  $('btnRerollTheory').onclick = async () => {
    clearTheoryAutoPlay();
    await startTheory(w.unitId, 'lesson');
    if (workspace && workspace.mode === 'theory') {
      workspace.phase = 'drills'; workspace.idx = 0; workspace.itemStartedAt = performance.now();
      renderMain();
      scheduleTheoryAutoPlay();
    }
  };
  if ($('btnAskTheoryTeacher') && item) {
    $('btnAskTheoryTeacher').onclick = () => {
      askTeacherWithContext('music', '我在音乐乐理单元 ' + (w.unitId || '') + ' 做这道题时不太确定，请先给轻提示：\n题目：' + (item.prompt || '') + (item.hint ? ('\n提示：' + item.hint) : ''));
    };
  }
  if ($('btnGoDrills')) $('btnGoDrills').onclick = () => {
    w.phase = 'drills'; w.idx = 0; w.loopCount = 0; w.replays = 0; w.itemMissed = false; w.feedback = '';
    w.itemStartedAt = performance.now();
    renderMain();
    scheduleTheoryAutoPlay();
  };
  if ($('btnBackToday')) $('btnBackToday').onclick = () => { clearTheoryAutoPlay(); workspace = null; fetchState(); };
  if ($('btnPlayEar')) $('btnPlayEar').onclick = () => playTheoryItemAudio(item, true);
  document.querySelectorAll('.ear-choice').forEach(btn => {
    btn.onclick = () => recordTheoryAnswer(btn.getAttribute('data-val') === item.target.answer);
  });
  if ($('btnPlayRhythm')) $('btnPlayRhythm').onclick = () => playTheoryItemAudio(item, true);
  if ($('btnSubmitRhythm')) $('btnSubmitRhythm').onclick = async () => {
    w.lastReview = drillReview(item.target, [], w.rhythmTaps);
    const r = await postAction({type: 'grade_rhythm_tap', beats: item.target.beats, tapped_ms: w.rhythmTaps, bpm: item.target.bpm});
    recordTheoryAnswer(Boolean(r && r.passed));
  };
  if ($('btnPlayMelody')) $('btnPlayMelody').onclick = () => playTheoryItemAudio(item, true);
  if ($('btnClearMelody')) $('btnClearMelody').onclick = () => { w.melodyBuffer = []; renderMain(); };
  bindVirtualPiano((m) => handleTheoryMidi(m, true), (m) => handleTheoryMidi(m, false));
}

async function finishTheoryWithLastResults() {
  const w = workspace;
  if (!w || w.mode !== 'theory') return;
  const finalResults = [
    ...(w.lastDrillResults || w.drillResults || []),
    ...(w.lastQuizResults || w.quizResults || []),
  ];
  const res = await postPracticeResult(w, {type: 'finish_theory_session', unit_id: w.unitId, results: finalResults});
  w.phase = 'done';
  w.summary = res.result || null;
  renderMain();
}

async function handleTheoryMidi(midi, isOn) {
  if (isOn) activeMidiKeys.add(midi); else activeMidiKeys.delete(midi);
  const item = currentTheoryItem();
  if (!item || !isOn || (workspace && workspace._advancing)) { renderMain(); return; }

  if (item.kind === 'note_name_to_key' || item.kind === 'staff_to_key') {
    const target = item.target.midis[0];
    workspace.lastReview = drillReview(item.target, [midi], []);
    const ok = midi === target;
    flashKeys.set(midi, ok ? 'ok' : 'err');
    recordTheoryAnswer(ok, ok ? '✓ 正确' : `✗ 按成了 ${midiName(midi)}，正确是 ${midiName(target)}，请重按`);
  } else if (item.kind === 'chord_to_keys') {
    workspace.chordHeld.add(midi);
    const need = item.target.midis;
    workspace.lastReview = drillReview(item.target, [...workspace.chordHeld], [], true);
    if (need.every(x => workspace.chordHeld.has(x))) {
      need.forEach(x => flashKeys.set(x, 'ok'));
      recordTheoryAnswer(true, '✓ 和弦按奏正确');
    } else if (!need.includes(midi)) {
      flashKeys.set(midi, 'err');
      recordTheoryAnswer(false, `✗ 包含和弦外音 ${midiName(midi)}，请重新按奏`);
    } else {
      renderMain();
    }
  } else if (item.kind === 'ear_rhythm_tap') {
    workspace.rhythmTaps.push(performance.now());
    if (workspace.rhythmTaps.length >= item.target.beats.length) {
      workspace.lastReview = drillReview(item.target, [], workspace.rhythmTaps);
      const r = await postAction({type: 'grade_rhythm_tap', beats: item.target.beats, tapped_ms: workspace.rhythmTaps, bpm: item.target.bpm});
      recordTheoryAnswer(Boolean(r && r.passed), (r && r.passed) ? '✓ 节奏准确' : '✗ 节奏偏差较大，请重敲一次');
    } else {
      renderMain();
    }
  } else if (item.kind === 'ear_melody_playback') {
    workspace.melodyBuffer.push(midi);
    if (workspace.melodyBuffer.length >= item.target.play.length) {
      workspace.lastReview = drillReview(item.target, workspace.melodyBuffer, []);
      const r = await postAction({type: 'grade_melody_playback', expected: item.target.play, played: workspace.melodyBuffer});
      recordTheoryAnswer(Boolean(r && r.passed), (r && r.passed) ? '✓ 旋律模弹正确' : '✗ 音高顺序有误，请重弹一次');
    } else {
      renderMain();
    }
  }
}

async function recordTheoryAnswer(correct, msg = '') {
  const w = workspace;
  const item = currentTheoryItem();
  if (!item || w._advancing) return;

  // 按错不视为完成，停留在当前题等待修正；同时标记本题曾出错以保真实首答准确率
  if (!correct) {
    w.itemMissed = true;
    w.feedback = msg || '✗ 按错了，再试一次';
    w.chordHeld = new Set();
    w.rhythmTaps = [];
    w.melodyBuffer = [];
    renderMain();
    setTimeout(() => {
      if (!workspace || workspace.mode !== 'theory' || workspace._advancing) return;
      flashKeys.clear();
      renderMain();
    }, 600);
    return;
  }

  w._advancing = true;
  const phaseBuf = w.phase === 'quiz' ? w.quizResults : w.drillResults;
  phaseBuf.push({
    id: item.id, kind: item.kind, prompt: item.prompt, target: item.target,
    weak_item_id: item.weak_item_id || '',
    is_core_staff: Boolean(item.is_core_staff), correct: !w.itemMissed,
    response_ms: performance.now() - w.itemStartedAt, replays: w.replays,
  });
  w.feedback = w.itemMissed ? '✓ 修正通过' : (msg || '✓ 正确');
  renderMain();
  setTimeout(async () => {
    if (!workspace || workspace !== w || workspace.mode !== 'theory') return;
    flashKeys.clear();
    w._advancing = false;
    w.feedback = '';
    w.replays = 0;
    w.itemMissed = false;
    w.chordHeld = new Set();
    w.rhythmTaps = [];
    w.melodyBuffer = [];
    w.idx += 1;
    const list = w.phase === 'quiz' ? w.quiz : w.drills;
    if (w.idx >= list.length) {
      if (w.phase === 'drills') {
        w.lastDrillResults = w.drillResults.slice();
      } else {
        w.lastQuizResults = w.quizResults.slice();
      }
      if (w.loopPractice && w.autoPhases && w.autoPhases.has(w.phase)) {
        // 开启循环练习：本轮不进入下一阶段，保留最后一次结果并从头重新生成本阶段
        w.loopCount += 1;
        const rr = await postAction({type: 'reroll_theory_phase', unit_id: w.unitId, phase: w.phase});
        if (!workspace || workspace.mode !== 'theory') return;
        if (rr && rr.ok && Array.isArray(rr.items) && rr.items.length) {
          if (w.phase === 'quiz') w.quiz = rr.items;
          else w.drills = rr.items;
        }
        if (w.phase === 'quiz') w.quizResults = [];
        else w.drillResults = [];
        w.idx = 0;
        w.feedback = `✓ 第 ${w.loopCount} 轮完成，已重新开始（总分按最后一次判定）`;
        w.itemStartedAt = performance.now();
        renderMain();
        scheduleTheoryAutoPlay();
        return;
      }
      if (w.phase === 'drills') {
        w.phase = 'quiz'; w.idx = 0; w.loopCount = 0; w.itemStartedAt = performance.now();
        renderMain();
        scheduleTheoryAutoPlay();
        return;
      } else {
        await finishTheoryWithLastResults();
        return;
      }
    } else {
      w.itemStartedAt = performance.now();
      renderMain();
      scheduleTheoryAutoPlay();
    }
  }, 700);
}

"""
