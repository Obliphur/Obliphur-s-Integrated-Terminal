# -*- coding: utf-8 -*-
"""Stage 0 清爽分页工作台：单元目录 -> 独立单元页 + 逐页翻阅 + 真实 MIDI/键盘练习 + 三科循环/生成新练习。"""

JS_STAGE0 = r"""
let stage0Lesson = null;
let stage0Attempts = {};
let stage0Busy = false;
let stage0RequestSeq = 0;
let stage0Course = '';
let stage0View = 'catalog'; // 'catalog' | 'lesson'
let stage0Step = 'learn';   // 'learn' | 'guided' | 'independent' | 'retest' | 'extra'
let stage0SubIdx = 0;
let stage0InfoOpen = false;
let stage0Drafts = {};
let stage0RevealedHints = {};
let stage0Lab = {
  taskId: '',
  mode: 'idle',      // 'idle' | 'midi_take' | 'melody_playback' | 'rhythm_tap'
  recording: false,
  bpmRatio: 0.8,
  metroOn: true,
  metroTimer: null,
  events: [],
  playedMidis: [],
  rhythmTaps: [],
  rhythmDurs: [],
  rhythmDownMap: {},
  pianoOpen: false,
  lastResultHtml: '',
  activeTask: null,
  activeUnitId: '',
  activeCourseId: '',
};

function _s0StopLabTimers() {
  if (stage0Lab.metroTimer) {
    clearInterval(stage0Lab.metroTimer);
    stage0Lab.metroTimer = null;
  }
}

function _s0ResetLabForTask(taskId) {
  if (stage0Lab.taskId === taskId) return;
  _s0StopLabTimers();
  stage0Lab.taskId = taskId || '';
  stage0Lab.recording = false;
  stage0Lab.events = [];
  stage0Lab.playedMidis = [];
  stage0Lab.rhythmTaps = [];
  stage0Lab.rhythmDurs = [];
  stage0Lab.rhythmDownMap = {};
  stage0Lab.lastResultHtml = '';
  stage0Lab.mode = 'idle';
}

function _s0FormatCitation(cit) {
  if (!cit || typeof cit !== 'object') return '';
  const parts = [cit.author, cit.work ? `《${cit.work}》` : '', cit.edition].filter(Boolean);
  return parts.join(' · ') + (cit.note ? `（${cit.note}）` : '');
}

function _s0RetestCountdown(saved, indepIds) {
  if (!Array.isArray(indepIds) || !indepIds.length) return {ready: false, text: '完成本单元全部独立任务后开放'};
  const times = [];
  for (const id of indepIds) {
    const r = saved[id];
    const ts = r && (r.submitted_at || r.updated_at);
    if (!ts) return {ready: false, text: '请先完成本单元全部独立任务'};
    const ms = Date.parse(ts);
    if (Number.isNaN(ms)) return {ready: true, text: '可独立完成延后复测'};
    times.push(ms);
  }
  const dueMs = Math.max(...times) + 24 * 3600 * 1000;
  const rem = dueMs - Date.now();
  if (rem <= 0) return {ready: true, text: '已满 24 小时，可独立完成延后复测'};
  const hrs = Math.floor(rem / 3600000);
  const mins = Math.ceil((rem % 3600000) / 60000);
  return {ready: false, text: `冷却中 · 约剩 ${hrs} 小时 ${mins} 分钟`};
}

function _s0PlayNotes(notes, bpm = 72) {
  if (!Array.isArray(notes) || !notes.length) return;
  try {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    const ctx = new AudioCtx();
    const beatSec = 60 / Math.max(30, Number(bpm) || 72);
    const t0 = ctx.currentTime + 0.05;
    notes.forEach(n => {
      if (!n || n.rest) return;
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = 'triangle';
      osc.frequency.value = 440 * Math.pow(2, (Number(n.midi || 60) - 69) / 12);
      const start = t0 + Number(n.beat || 0) * beatSec;
      const dur = Math.max(0.12, Number(n.dur || 1) * beatSec * 0.92);
      gain.gain.setValueAtTime(0.0001, start);
      gain.gain.linearRampToValueAtTime(0.18, start + 0.015);
      gain.gain.exponentialRampToValueAtTime(0.0001, start + dur);
      osc.connect(gain); gain.connect(ctx.destination);
      osc.start(start); osc.stop(start + dur + 0.03);
    });
  } catch (e) { console.warn('stage0 audio failed', e); }
}

function _s0UpdateLabStatus() {
  const el = document.getElementById('s0-lab-status');
  if (!el) return;
  if (stage0Lab.mode === 'midi_take') {
    const cnt = stage0Lab.events.filter(x => x.type === 'on').length;
    el.textContent = stage0Lab.recording ? `录制中 · 已弹 ${cnt} 音` : `就绪 · 已录 ${cnt} 音`;
  } else if (stage0Lab.mode === 'melody_playback') {
    el.textContent = stage0Lab.playedMidis.length
      ? '已弹：' + stage0Lab.playedMidis.map(m => typeof midiName === 'function' ? midiName(m) : m).join(' → ')
      : '等待琴键输入…';
  } else if (stage0Lab.mode === 'rhythm_tap') {
    const tgt = ((stage0Lab.activeTask && stage0Lab.activeTask.auto_check && stage0Lab.activeTask.auto_check.params) || {}).beats || [];
    el.textContent = `已敲击 ${stage0Lab.rhythmTaps.length} / ${tgt.length} 下`;
  }
}

function handleStage0Midi(midi, isOn) {
  if (stage0View !== 'lesson' || !stage0Lab.recording) return false;
  if (stage0Lab.mode === 'midi_take') {
    stage0Lab.events.push({type: isOn ? 'on' : 'off', midi, ts_ms: performance.now()});
    _s0UpdateLabStatus();
    return true;
  }
  if (stage0Lab.mode === 'melody_playback') {
    if (isOn) {
      stage0Lab.playedMidis.push(midi);
      _s0UpdateLabStatus();
    }
    return true;
  }
  if (stage0Lab.mode === 'rhythm_tap') {
    const now = performance.now();
    if (isOn) {
      stage0Lab.rhythmDownMap[midi] = now;
      stage0Lab.rhythmTaps.push(now);
      _s0UpdateLabStatus();
    } else if (stage0Lab.rhythmDownMap[midi] !== undefined) {
      const dur = Math.max(40, now - stage0Lab.rhythmDownMap[midi]);
      stage0Lab.rhythmDurs.push(dur);
      delete stage0Lab.rhythmDownMap[midi];
    }
    return true;
  }
  return false;
}

function _s0RenderMedia(media, keyPrefix) {
  if (!media || !media.type || media.type === 'none') return '';
  const p = media.payload || {};
  if (media.type === 'staff' || media.type === 'midi_score') {
    const notes = Array.isArray(p.notes) ? p.notes : [];
    const clef = p.clef || 'treble';
    const timeSig = p.time_sig || '4/4';
    const bpm = Number(p.bpm || 68);
    if (!notes.length || typeof renderStaffSVG !== 'function') return '';
    const enc = escHtml(JSON.stringify(notes));
    return `<div class="s0-media-box" style="margin:10px 0;padding:10px;background:#fff;border-radius:10px;overflow-x:auto;border:1px solid var(--border)">
      ${renderStaffSVG(notes, clef, null, null, timeSig, 1)}
      <div class="row" style="margin-top:8px;flex-wrap:wrap">
        <button class="btn" data-s0-play-notes="${enc}" data-s0-bpm="${bpm}">▶ 试听示范（${bpm} BPM）</button>
        ${p.caption ? `<span class="hint-gray">${escHtml(p.caption)}</span>` : ''}
      </div>
    </div>`;
  }
  if (media.type === 'tts' && p.text) {
    const txt = escHtml(p.text);
    const lang = escHtml(p.lang || 'en-US');
    return `<div class="row" style="margin:8px 0;flex-wrap:wrap">
      <button class="btn" data-s0-tts="${txt}" data-s0-lang="${lang}" data-s0-rate="0.8">慢速 0.8x</button>
      <button class="btn" data-s0-tts="${txt}" data-s0-lang="${lang}" data-s0-rate="1.0">常速 1.0x</button>
      <button class="btn" data-s0-tts="${txt}" data-s0-lang="en-GB" data-s0-rate="0.95">英音</button>
      ${p.hide_text ? '<span class="hint-gray">听写原文已隐藏</span>' : ''}
    </div>`;
  }
  if (media.type === 'table' && Array.isArray(p.rows)) {
    return `<div style="overflow-x:auto;margin:10px 0"><table style="width:100%;border-collapse:collapse;font-size:13px">
      ${p.headers ? `<tr>${p.headers.map(h => `<th style="text-align:left;padding:6px 8px;border-bottom:1px solid var(--border)">${escHtml(h)}</th>`).join('')}</tr>` : ''}
      ${p.rows.map(r => `<tr>${r.map(c => `<td style="padding:6px 8px;border-bottom:1px solid var(--border-subtle, var(--border))">${escHtml(c)}</td>`).join('')}</tr>`).join('')}
    </table></div>`;
  }
  return '';
}

function _s0RenderInstrumentLab(task, courseId, unitId) {
  if (courseId !== 'music') return '';
  const chk = task.auto_check || {};
  const eng = chk.engine || 'none';
  if (!['midi_take', 'melody_playback', 'rhythm_tap'].includes(eng)) return '';
  const params = chk.params || {};
  const midiState = state.midi || {};
  const midiLabel = midiState.connected
    ? `MIDI 已连接：${escHtml(midiState.active_name || '乐器')}`
    : '未检测到 MIDI 乐器（可用电脑键 A–L 或展开虚拟琴键）';
  const isThisRec = stage0Lab.taskId === task.id && stage0Lab.recording;
  const baseBpm = Math.max(40, Number(params.bpm || 60));
  const curBpm = Math.round(baseBpm * stage0Lab.bpmRatio);

  let controls = '';
  if (eng === 'midi_take') {
    controls = `
      <div class="row" style="flex-wrap:wrap;gap:6px">
        <button class="btn ${isThisRec ? 'btn-err' : 'btn-primary'}" id="s0-lab-rec" data-lab-engine="midi_take">${isThisRec ? '⏹ 停止并判分' : '⏺ 连接乐器开始录制'}</button>
        <button class="btn" data-lab-speed="0.6">60%</button>
        <button class="btn" data-lab-speed="0.8">80%</button>
        <button class="btn" data-lab-speed="1.0">100%</button>
        <button class="btn ${stage0Lab.metroOn ? 'btn-ok' : ''}" id="s0-lab-metro">节拍器 ${curBpm} BPM</button>
        <button class="btn" id="s0-lab-piano-toggle">${stage0Lab.pianoOpen ? '收起琴键' : '虚拟琴键'}</button>
      </div>`;
  } else if (eng === 'melody_playback') {
    controls = `
      <div class="row" style="flex-wrap:wrap;gap:6px">
        <button class="btn ${isThisRec ? 'btn-err' : 'btn-primary'}" id="s0-lab-rec" data-lab-engine="melody_playback">${isThisRec ? '⏹ 停止采集' : '🎹 开始弹奏采集'}</button>
        <button class="btn" id="s0-lab-submit" data-lab-engine="melody_playback">核对旋律</button>
        <button class="btn" id="s0-lab-clear">重弹</button>
        <button class="btn" id="s0-lab-piano-toggle">${stage0Lab.pianoOpen ? '收起琴键' : '虚拟琴键'}</button>
      </div>`;
  } else {
    const targetLen = (params.beats || []).length;
    controls = `
      <div class="row" style="flex-wrap:wrap;gap:6px">
        <button class="btn ${isThisRec ? 'btn-err' : 'btn-primary'}" id="s0-lab-rec" data-lab-engine="rhythm_tap">${isThisRec ? '⏹ 停止敲击' : '🥁 开始节奏敲击'}</button>
        ${isThisRec ? '<button class="btn btn-ok" id="s0-lab-tap">敲一拍</button>' : ''}
        <button class="btn" id="s0-lab-submit" data-lab-engine="rhythm_tap">核对节奏（目标 ${targetLen} 拍）</button>
        <button class="btn" id="s0-lab-clear">重敲</button>
      </div>`;
  }

  return `<div style="margin:10px 0;padding:10px 12px;border-radius:10px;background:var(--bg-card);border:1px solid var(--border)">
    <div class="row" style="justify-content:space-between;flex-wrap:wrap;margin-bottom:6px">
      <strong style="font-size:13px">${eng === 'midi_take' ? '实弹录制与 MIDI 判分' : (eng === 'melody_playback' ? '实弹旋律采集' : '节奏拍击采集')}</strong>
      <span class="pill ${midiState.connected ? 'pill-accent' : ''}">${midiLabel}</span>
    </div>
    ${controls}
    <div class="hint-gray" id="s0-lab-status" style="margin-top:6px">${isThisRec ? '请直接在 MIDI 乐器或键盘上演奏…' : '点击上方按钮即可开始用真实乐器练习。'}</div>
    <div id="s0-lab-piano" ${stage0Lab.pianoOpen ? '' : 'hidden'} style="margin-top:8px">${typeof renderVirtualPiano === 'function' ? renderVirtualPiano() : ''}</div>
    <div id="s0-lab-result" style="margin-top:6px">${stage0Lab.taskId === task.id ? stage0Lab.lastResultHtml : ''}</div>
  </div>`;
}

function _s0RenderAutoCheckBtn(task, courseId, unitId) {
  const eng = (task.auto_check || {}).engine || 'none';
  if (['none', 'midi_take', 'melody_playback', 'rhythm_tap'].includes(eng)) return '';
  const labels = {
    quote_anchor: '原句锚点自查',
    word_diff: '听写逐词核对',
    writing_check: '词数与表达自查',
    choice: '核对选项',
  };
  return `<button class="btn" data-s0-check="${escHtml(task.id)}" data-s0-unit="${escHtml(unitId)}" data-s0-course="${escHtml(courseId)}">${labels[eng] || '即时自查'}</button>`;
}

function _s0FormatCheckResult(res) {
  if (!res || !res.ok) return '<span class="err-banner">自查暂不可用</span>';
  const eng = res.engine;
  if (eng === 'word_diff' && res.result) {
    const r = res.result;
    const diffHtml = typeof renderWordDiffHtml === 'function' ? renderWordDiffHtml(r.word_diff || []) : '';
    return `<div class="dim">得分：<b>${Number(r.score || 0).toFixed(1)}</b>（命中 ${r.matched || 0}/${r.total || 0} 词）</div>${diffHtml}`;
  }
  if (eng === 'writing_check') {
    const issues = res.chinglish_issues || [];
    const issueHtml = issues.length
      ? issues.map(it => `<div class="hint-gray" style="color:var(--warn)">• 「${escHtml(it.matched || it.pattern || '')}」：${escHtml(it.tip || it.message || '建议换更自然表达')}</div>`).join('')
      : '<div class="hint-gray" style="color:var(--accent)">未检出常见中式表达。</div>';
    return `<div class="dim">${escHtml(res.message || '')}</div>${issueHtml}`;
  }
  if (eng === 'quote_anchor') {
    const rows = (res.quotes || []).map(q =>
      `<div class="hint-gray">• 「${escHtml((q.quote || '').slice(0, 60))}」— ${q.anchored ? '已锚定' : '未匹配'}（${Math.round(Number(q.similarity || 0) * 100)}%）</div>`
    ).join('');
    return `<div class="dim">${escHtml(res.message || '')}</div>${rows}`;
  }
  if (eng === 'midi_take' && res.result) {
    const r = res.result;
    const bd = r.breakdown || {};
    const hls = (r.highlights || []).join('；');
    const wks = (r.weaknesses || []).join('；');
    return `<div style="padding:8px 10px;border-radius:8px;background:var(--bg-sub);border:1px solid ${r.grade === 'fail' ? 'var(--err)' : 'var(--ok)'}">
      <div class="row" style="gap:10px"><b>实弹得分 ${Number(r.score || 0).toFixed(1)}</b><span class="pill">音准 ${bd.pitch ?? 0}/40</span><span class="pill">节奏 ${bd.rhythm ?? 0}/45</span><span class="pill">触键 ${bd.touch ?? 0}/15</span></div>
      ${(r.red_measures || []).length ? `<div class="hint-gray" style="color:var(--err);margin-top:4px">需重练小节：${r.red_measures.join(', ')}</div>` : ''}
      ${hls ? `<div class="hint-gray" style="margin-top:4px">亮点：${escHtml(hls)}</div>` : ''}
      ${wks ? `<div class="hint-gray" style="color:var(--warn);margin-top:2px">改进：${escHtml(wks)}</div>` : ''}
      <div class="row" style="margin-top:6px"><button class="btn" id="s0-lab-fill-note">把本次实弹结果填入作答</button></div>
    </div>`;
  }
  if ((eng === 'melody_playback' || eng === 'rhythm_tap') && res.result) {
    const r = res.result;
    return `<div class="dim" style="color:${res.passed ? 'var(--ok)' : 'var(--warn)'}">${res.passed ? '通过' : '再试一次'}：${escHtml(r.message || r.summary || ('得分 ' + Number(r.score || 0).toFixed(1)))}</div>`;
  }
  return `<div class="dim">${res.passed ? '通过：' : '提示：'}${escHtml(res.message || '')}</div>`;
}

function _s0CaptureDrafts(area) {
  area.querySelectorAll('textarea[id^="s0-answer-"]').forEach(ta => {
    const tid = ta.id.replace('s0-answer-', '');
    stage0Drafts[tid] = ta.value;
  });
}

function _s0BuildLearnSlides(lesson) {
  const slides = [];
  (lesson.concept_brief || []).forEach((c, idx) => {
    slides.push({type: 'concept', title: c.title || `核心概念 ${idx + 1}`, data: c});
  });
  if (lesson.demo) {
    slides.push({type: 'demo', title: '看示范', data: lesson.demo});
  }
  const ec = lesson.exemplar_contrast || {};
  if (ec.weak && ec.strong) {
    slides.push({type: 'contrast', title: ec.title || '弱例 vs 强例对照', data: ec});
  }
  return slides;
}

function _s0StepList(lesson) {
  const list = [];
  const learnSlides = _s0BuildLearnSlides(lesson);
  if (learnSlides.length) list.push({id: 'learn', label: '学习', count: learnSlides.length});
  if ((lesson.guided_practice || []).length) list.push({id: 'guided', label: '跟练', count: lesson.guided_practice.length});
  if ((lesson.independent_tasks || []).length) list.push({id: 'independent', label: '独立', count: lesson.independent_tasks.length});
  if ((lesson.delayed_retests || []).length) list.push({id: 'retest', label: '复测', count: lesson.delayed_retests.length});
  list.push({id: 'extra', label: '拓展', count: 0});
  return list;
}

function _s0RenderPracticeButtons(courseId, unitId) {
  if (courseId === 'music') {
    const reps = (state.repertoire || []).filter(r => Number(r.stage || 0) === 0);
    return `<div style="display:flex;flex-direction:column;gap:10px">
      <div class="row" style="flex-wrap:wrap;gap:8px">
        <button class="btn btn-primary" data-s0-launch="music_perf">🎹 连接乐器视奏与实弹</button>
        <button class="btn" data-s0-launch="music_theory">🎼 乐理与练耳循环练习</button>
      </div>
      ${reps.length ? `<div>
        <div class="hint-gray" style="margin-bottom:6px">Stage 0 启蒙曲库（支持 MIDI 跟谱与慢练）</div>
        <div class="row" style="flex-wrap:wrap;gap:6px">
          ${reps.map(r => `<button class="btn" data-s0-fun="${escHtml(r.id)}">${escHtml(r.title_zh || r.title)}</button>`).join('')}
        </div>
      </div>` : ''}
    </div>`;
  }
  if (courseId === 'english') {
    return `<div class="row" style="flex-wrap:wrap;gap:8px">
      <button class="btn btn-primary" data-s0-launch="eng_drill">🔁 特训循环刷题</button>
      <button class="btn" data-s0-launch="eng_drill_ai">🎲 AI 生成新特训</button>
      <button class="btn" data-s0-launch="eng_writing">✍️ 写作循环练习</button>
      <button class="btn" data-s0-launch="eng_writing_ai">🎲 AI 生成新写作题</button>
    </div>`;
  }
  return `<div class="row" style="flex-wrap:wrap;gap:8px">
    <button class="btn btn-primary" data-s0-launch="lit_session">📖 阅读拆解循环练习</button>
    <button class="btn" data-s0-launch="lit_session_ai">🎲 AI 生成新选段练习</button>
  </div>`;
}

function _s0BindPracticeButtons(area, courseId, unitId) {
  area.querySelectorAll('[data-s0-launch]').forEach(btn => {
    btn.onclick = () => {
      const act = btn.getAttribute('data-s0-launch');
      if (act === 'music_perf' && typeof startPerf === 'function') startPerf(unitId, 'lesson');
      else if (act === 'music_theory' && typeof startTheory === 'function') startTheory(unitId, 'lesson');
      else if (act === 'eng_drill' && typeof startEngDrill === 'function') startEngDrill(unitId, 'lesson', true, false);
      else if (act === 'eng_drill_ai' && typeof startEngDrill === 'function') startEngDrill(unitId, 'lesson', true, true);
      else if (act === 'eng_writing' && typeof startEngWriting === 'function') startEngWriting(unitId, 'lesson', false);
      else if (act === 'eng_writing_ai' && typeof startEngWriting === 'function') startEngWriting(unitId, 'lesson', true);
      else if (act === 'lit_session' && typeof startLitWorkspace === 'function') startLitWorkspace(unitId, 'lesson', false);
      else if (act === 'lit_session_ai' && typeof startLitWorkspace === 'function') startLitWorkspace(unitId, 'lesson', true);
    };
  });
  area.querySelectorAll('[data-s0-fun]').forEach(btn => {
    btn.onclick = () => {
      if (typeof startFunPiece === 'function') startFunPiece(btn.getAttribute('data-s0-fun'), 1, false);
    };
  });
}

function renderStage0Trial(area, courseId) {
  if (stage0Course !== courseId) {
    _s0StopLabTimers();
    stage0Course = courseId;
    stage0View = 'catalog';
    stage0InfoOpen = false;
    stage0Step = 'learn';
    stage0SubIdx = 0;
  }
  if (!stage0Lesson || stage0Lesson.course !== courseId) {
    area.innerHTML = '<div class="card"><div class="dim">正在准备 Stage 0 内容…</div></div>';
    ensureStage0Lesson(courseId);
    return;
  }

  const courseName = {music:'音乐素养',literature:'文学素养',english:'英语素养'}[courseId] || courseId;
  const saved = stage0Attempts || {};
  const catalog = (state.stage0_catalog || {})[courseId] || {};
  const units = Array.isArray(catalog.units) ? catalog.units : [];
  const exam = catalog.exam;
  const summary = (state.stage0_trial_summary || {})[courseId] || {};
  const examReady = Boolean((state.stage0_trial_ready || {})[courseId] || summary.exam_ready);
  const allUnitIds = units.map(u => u.unit_id).concat(exam ? ['0.exam'] : []);

  // ---------------- 视图一：清爽单元目录页 ----------------
  if (stage0View === 'catalog') {
    const doneCount = Number(summary.independent_done || 0);
    const totalCount = Math.max(1, Number(summary.independent_total || 1));
    const pct = Math.min(100, Math.round(doneCount / totalCount * 100));
    const cardHtml = (u, locked = false, isExam = false) => {
      const ids = u.independent_ids || [];
      const done = ids.filter(id => saved[id] && (saved[id].submitted_at || saved[id].updated_at)).length;
      const doneAll = ids.length > 0 && done === ids.length;
      const statusText = locked ? '待解锁' : (doneAll ? '已完成' : (done > 0 ? `${done}/${ids.length}` : '未开始'));
      return `<button class="card" data-s0-enter="${escHtml(u.unit_id)}" ${locked ? 'disabled' : ''} style="text-align:left;cursor:${locked ? 'not-allowed' : 'pointer'};opacity:${locked ? '0.58' : '1'};padding:12px 14px;margin:0;border-color:${doneAll ? 'var(--ok)' : 'var(--border)'}">
        <div class="row" style="justify-content:space-between;margin-bottom:6px">
          <span style="font-weight:700;color:var(--accent)">${escHtml(u.unit_id)}</span>
          <span class="pill ${doneAll ? 'pill-accent' : ''}">${escHtml(statusText)}</span>
        </div>
        <div style="font-weight:600;line-height:1.4;min-height:36px">${escHtml(isExam ? '综合检验' : (u.title || ''))}</div>
        <div class="hint-gray" style="margin-top:6px">${u.estimated_minutes ? `约 ${u.estimated_minutes} 分钟` : (isExam ? '完成全部独立题后开放' : '')}</div>
      </button>`;
    };

    area.innerHTML = `
      <div class="card">
        <div class="card-hdr" style="margin-bottom:6px">
          <div class="card-title">${courseName} · Stage 0</div>
          <span class="pill">${doneCount} / ${summary.independent_total || 0} 独立题 · ${summary.retest_units_done || 0}/${summary.units_total || units.length} 复测</span>
        </div>
        <div class="bar-track" style="margin-bottom:10px"><div class="bar-fill" style="width:${pct}%"></div></div>
        <div class="hint-gray" style="margin-bottom:8px">循环练习 / 生成新练习（试学不计正式成绩）</div>
        ${_s0RenderPracticeButtons(courseId, stage0Lesson.unit_id || '0.1')}
      </div>
      <div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:10px;margin-top:10px">
        ${units.map(u => cardHtml(u, false, false)).join('')}
        ${exam ? cardHtml(exam, !examReady, true) : ''}
      </div>`;

    _s0BindPracticeButtons(area, courseId, stage0Lesson.unit_id || '0.1');
    area.querySelectorAll('[data-s0-enter]').forEach(btn => {
      btn.onclick = () => {
        stage0View = 'lesson';
        stage0Step = 'learn';
        stage0SubIdx = 0;
        stage0InfoOpen = false;
        loadStage0Lesson(courseId, btn.getAttribute('data-s0-enter'));
      };
    });
    return;
  }

  // ---------------- 视图二：独立单元分页工作台 ----------------
  const lesson = stage0Lesson;
  const activeId = lesson.unit_id;
  const indepIds = (lesson.independent_tasks || []).map(t => t.id);
  const unitPos = allUnitIds.indexOf(activeId);
  const prevUnitId = unitPos > 0 ? allUnitIds[unitPos - 1] : '';
  const nextUnitId = (unitPos >= 0 && unitPos + 1 < allUnitIds.length) ? allUnitIds[unitPos + 1] : '';
  const nextUnitLocked = nextUnitId === '0.exam' && !examReady;

  const steps = _s0StepList(lesson);
  if (!steps.some(s => s.id === stage0Step)) { stage0Step = steps[0].id; stage0SubIdx = 0; }
  const stepObj = steps.find(s => s.id === stage0Step);
  const learnSlides = _s0BuildLearnSlides(lesson);

  const curItemsLen = stage0Step === 'learn' ? learnSlides.length
    : stage0Step === 'guided' ? (lesson.guided_practice || []).length
    : stage0Step === 'independent' ? (lesson.independent_tasks || []).length
    : stage0Step === 'retest' ? (lesson.delayed_retests || []).length
    : 1;
  if (stage0SubIdx >= curItemsLen) stage0SubIdx = Math.max(0, curItemsLen - 1);
  if (stage0SubIdx < 0) stage0SubIdx = 0;

  let bodyHtml = '';
  if (stage0Step === 'learn') {
    const slide = learnSlides[stage0SubIdx] || {};
    if (slide.type === 'concept') {
      const c = slide.data;
      bodyHtml = `<div class="card">
        <div class="card-title">${escHtml(c.title || '')}</div>
        <div class="dim" style="white-space:pre-wrap;line-height:1.75;margin-top:8px">${escHtml(c.body || '')}</div>
        ${_s0RenderMedia(c.media, `cb-${stage0SubIdx}`)}
      </div>`;
    } else if (slide.type === 'demo') {
      const d = slide.data;
      const cit = _s0FormatCitation(d.source_citation);
      bodyHtml = `<div class="card">
        <div class="card-title">看示范</div>
        ${d.material ? `<div class="dim" style="white-space:pre-wrap;line-height:1.75;margin-top:8px">${escHtml(d.material)}</div>` : ''}
        ${_s0RenderMedia(d.media, 'demo')}
        ${d.steps ? `<div style="margin-top:10px;white-space:pre-wrap;line-height:1.7">${escHtml(d.steps)}</div>` : ''}
        ${d.pitfall ? `<details class="lit-details" style="margin-top:10px"><summary>常见误区</summary><div class="dim">${escHtml(d.pitfall)}</div></details>` : ''}
        ${cit ? `<div class="hint-gray" style="margin-top:8px">出处：${escHtml(cit)}</div>` : ''}
      </div>`;
    } else if (slide.type === 'contrast') {
      const ec = slide.data;
      bodyHtml = `<div class="card">
        <div class="card-title">${escHtml(ec.title || '弱例 vs 强例对照')}</div>
        <div class="grid-2" style="margin-top:10px">
          <div style="padding:10px;border-radius:8px;background:var(--bg-sub)"><div class="hint-gray">常见弱例</div><div class="dim" style="white-space:pre-wrap;margin-top:4px">${escHtml(ec.weak)}</div></div>
          <div style="padding:10px;border-radius:8px;background:var(--bg-sub)"><div class="hint-gray" style="color:var(--accent)">达标强例</div><div class="dim" style="white-space:pre-wrap;margin-top:4px">${escHtml(ec.strong)}</div></div>
        </div>
        ${(ec.shifts || []).length ? `<div class="hint-gray" style="margin-top:8px">${ec.shifts.map(s => `• ${escHtml(s)}`).join('<br>')}</div>` : ''}
      </div>`;
    }
  } else if (stage0Step === 'extra') {
    bodyHtml = `<div class="card">
      <div class="card-title">循环练习与拓展</div>
      <div class="hint-gray" style="margin:4px 0 10px">可反复刷新或让 AI 生成全新题目；试学练习不计入正式成绩。</div>
      ${_s0RenderPracticeButtons(courseId, activeId)}
    </div>
    ${((lesson.daily_collection || []).length || (lesson.practice || []).length) ? `<details class="card lit-details" style="padding:10px 14px">
      <summary style="font-weight:600">日常积累与情境实践</summary>
      ${(lesson.daily_collection || []).length ? `<div class="hint-gray" style="margin-top:8px">日常积累</div>${lesson.daily_collection.map((x, i) => `<div class="dim" style="margin-top:4px">${i + 1}. ${escHtml(x)}</div>`).join('')}` : ''}
      ${(lesson.practice || []).length ? `<div class="hint-gray" style="margin-top:10px">设备 / 情境实践</div>${lesson.practice.map((x, i) => `<div class="dim" style="margin-top:4px">${i + 1}. ${escHtml(x)}</div>`).join('')}` : ''}
    </details>` : ''}`;
  } else {
    const arr = stage0Step === 'guided' ? (lesson.guided_practice || [])
      : stage0Step === 'independent' ? (lesson.independent_tasks || [])
      : (lesson.delayed_retests || []);
    const task = arr[stage0SubIdx];
    if (task) {
      _s0ResetLabForTask(task.id);
      stage0Lab.activeTask = task;
      stage0Lab.activeUnitId = activeId;
      stage0Lab.activeCourseId = courseId;
      const savedRow = saved[task.id] || {};
      const val = stage0Drafts[task.id] !== undefined ? stage0Drafts[task.id] : (savedRow.answer || '');
      const hasSaved = Boolean(savedRow.submitted_at || savedRow.updated_at);
      const refOpened = Boolean(savedRow.reference_opened);
      const rub = task.rubric_levels || {};
      const isRetest = stage0Step === 'retest';
      const cd = isRetest ? _s0RetestCountdown(saved, indepIds) : null;
      const h1Open = Boolean(stage0RevealedHints[task.id + ':1']);
      const h2Open = Boolean(stage0RevealedHints[task.id + ':2']);
      const guideText = stage0Step === 'guided' ? (task.guidance || '') : (task.answer_guidance || '');

      bodyHtml = `<div class="card" id="s0-card-${escHtml(task.id)}">
        <div class="card-hdr">
          <div class="card-title">${stepObj.label} ${stage0SubIdx + 1} / ${arr.length}</div>
          <span class="pill" id="s0-badge-${escHtml(task.id)}">${refOpened ? '已看参考' : (hasSaved ? '已保存' : '待作答')}</span>
        </div>
        ${cd ? `<div class="pill ${cd.ready ? 'pill-accent' : ''}" style="margin:4px 0 8px">${escHtml(cd.text)}</div>` : ''}
        ${task.material ? `<div class="dim" style="white-space:pre-wrap;line-height:1.75;margin:6px 0">${escHtml(task.material)}</div>` : ''}
        ${_s0RenderMedia(task.media, task.id)}
        <div style="font-weight:600;line-height:1.55;margin:8px 0">${escHtml(task.prompt || '')}</div>
        ${Array.isArray(task.options) ? `<div class="dim" style="margin:4px 0 8px;line-height:1.65">${task.options.map((op, oi) => `${String.fromCharCode(65 + oi)}. ${escHtml(op)}`).join('<br>')}</div>` : ''}
        ${stage0Step === 'guided' && (task.hint_1 || task.hint_2) ? `<div class="row" style="flex-wrap:wrap;gap:6px;margin:6px 0">
          ${task.hint_1 ? `<button class="btn" data-s0-hint="${escHtml(task.id)}:1">${h1Open ? '收起提示一' : '看提示一'}</button>` : ''}
          ${task.hint_2 ? `<button class="btn" data-s0-hint="${escHtml(task.id)}:2">${h2Open ? '收起提示二' : '看提示二'}</button>` : ''}
        </div>
        ${h1Open ? `<div class="hint-gray" style="margin-bottom:4px">提示一：${escHtml(task.hint_1)}</div>` : ''}
        ${h2Open ? `<div class="hint-gray" style="margin-bottom:4px">提示二：${escHtml(task.hint_2)}</div>` : ''}` : ''}
        ${_s0RenderInstrumentLab(task, courseId, activeId)}
        <textarea class="textarea" rows="${stage0Step === 'guided' ? 3 : 5}" id="s0-answer-${escHtml(task.id)}" placeholder="${stage0Step === 'guided' ? '写下你的尝试' : '写下你的答案、判断或练习笔记'}">${escHtml(val)}</textarea>
        <div class="row" style="flex-wrap:wrap;gap:8px;margin-top:8px">
          <button class="btn btn-primary" data-stage0-save="${escHtml(task.id)}" data-stage0-unit="${escHtml(activeId)}">保存作答</button>
          ${_s0RenderAutoCheckBtn(task, courseId, activeId)}
          <button class="btn" id="s0-guide-btn-${escHtml(task.id)}" data-stage0-guide="${escHtml(task.id)}" ${hasSaved ? '' : 'disabled'}>${hasSaved ? '参考要点' : '保存后可看参考'}</button>
        </div>
        <div id="s0-check-out-${escHtml(task.id)}" style="margin-top:8px"></div>
        <div class="dim" id="s0-guide-${escHtml(task.id)}" style="margin-top:8px;white-space:pre-wrap;line-height:1.65" hidden>${hasSaved ? escHtml(guideText) : ''}</div>
        ${(rub.pass || rub.excellent || (task.criteria || []).length) ? `<details class="lit-details" style="margin-top:10px"><summary>自查标准与评分量表</summary>
          ${(task.criteria || []).length ? `<div class="hint-gray">要点：${task.criteria.map(escHtml).join(' · ')}</div>` : ''}
          ${rub.pass ? `<div class="hint-gray">合格线：${escHtml(rub.pass)}</div>` : ''}
          ${rub.excellent ? `<div class="hint-gray">优秀锚点：${escHtml(rub.excellent)}</div>` : ''}
        </details>` : ''}
        <div class="hint-gray" id="s0-meta-${escHtml(task.id)}" style="margin-top:6px">${hasSaved ? `已保存${(savedRow.history || []).length ? `（修订 ${savedRow.history.length} 次）` : ''}` : '尚未保存'}</div>
      </div>`;
    }
  }

  const infoPanel = stage0InfoOpen ? `<div class="card" style="background:var(--bg-sub)">
    ${lesson.objective ? `<div class="dim"><strong>单元目标：</strong>${escHtml(lesson.objective)}</div>` : ''}
    ${lesson.benchmark_ref ? `<div class="hint-gray" style="margin-top:6px">对标：${escHtml(lesson.benchmark_ref)}</div>` : ''}
    ${lesson.entry_check ? `<div class="hint-gray" style="margin-top:6px">前置自测：${escHtml(lesson.entry_check.prompt || '')}</div>` : ''}
    ${(lesson.sources || []).length ? `<div class="hint-gray" style="margin-top:6px">来源：${lesson.sources.map(x => escHtml([x.citation, x.note].filter(Boolean).join('：'))).join('；')}</div>` : ''}
  </div>` : '';

  const stepIndex = steps.findIndex(s => s.id === stage0Step);
  const canGoPrev = stage0SubIdx > 0 || stepIndex > 0;
  const canGoNext = stage0SubIdx + 1 < curItemsLen || stepIndex + 1 < steps.length;

  area.innerHTML = `
    <div class="row" style="justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:8px">
      <div class="row" style="gap:8px">
        <button class="btn" id="s0-back-catalog">← 目录</button>
        <strong style="font-size:15px">${escHtml(activeId)} · ${escHtml(lesson.title || '')}</strong>
        ${lesson.estimated_minutes ? `<span class="hint-gray">约 ${lesson.estimated_minutes}m</span>` : ''}
      </div>
      <div class="row" style="gap:6px">
        <button class="btn" id="s0-toggle-info">${stage0InfoOpen ? '收起详情' : '详情'}</button>
        <button class="btn" id="s0-prev-unit" ${prevUnitId ? '' : 'disabled'}>‹</button>
        <button class="btn" id="s0-next-unit" ${(!nextUnitId || nextUnitLocked) ? 'disabled' : ''}>›</button>
      </div>
    </div>
    ${infoPanel}
    <div class="row" style="flex-wrap:wrap;gap:6px;margin-bottom:10px">
      ${steps.map(s => `<button class="btn ${s.id === stage0Step ? 'btn-primary' : ''}" data-s0-step="${s.id}">${s.label}${s.count > 1 ? ` ${s.count}` : ''}</button>`).join('')}
    </div>
    ${bodyHtml}
    <div class="card" style="padding:10px 14px;margin-top:10px">
      <div class="row" style="justify-content:space-between;align-items:center">
        <button class="btn" id="s0-prev-page" ${canGoPrev ? '' : 'disabled'}>← 上一页</button>
        <span class="hint-gray">${stepObj.label}${curItemsLen > 1 ? ` · ${stage0SubIdx + 1} / ${curItemsLen}` : ''}</span>
        ${canGoNext
          ? '<button class="btn btn-primary" id="s0-next-page">下一页 →</button>'
          : (nextUnitId && !nextUnitLocked
              ? `<button class="btn btn-primary" id="s0-go-next-unit">下一单元（${escHtml(nextUnitId)}）→</button>`
              : '<button class="btn" id="s0-finish-unit">返回目录</button>')}
      </div>
    </div>`;

  // ---- 绑定导航与翻页事件 ----
  const goBackCatalog = () => { _s0CaptureDrafts(area); _s0StopLabTimers(); stage0Lab.recording = false; stage0View = 'catalog'; renderMain(); };
  document.getElementById('s0-back-catalog').onclick = goBackCatalog;
  if (document.getElementById('s0-finish-unit')) document.getElementById('s0-finish-unit').onclick = goBackCatalog;
  document.getElementById('s0-toggle-info').onclick = () => { _s0CaptureDrafts(area); stage0InfoOpen = !stage0InfoOpen; renderMain(); };
  if (prevUnitId) document.getElementById('s0-prev-unit').onclick = () => { _s0CaptureDrafts(area); _s0StopLabTimers(); stage0Step = 'learn'; stage0SubIdx = 0; loadStage0Lesson(courseId, prevUnitId); };
  const jumpNextUnit = () => { _s0CaptureDrafts(area); _s0StopLabTimers(); stage0Step = 'learn'; stage0SubIdx = 0; loadStage0Lesson(courseId, nextUnitId); };
  if (nextUnitId && !nextUnitLocked) {
    document.getElementById('s0-next-unit').onclick = jumpNextUnit;
    if (document.getElementById('s0-go-next-unit')) document.getElementById('s0-go-next-unit').onclick = jumpNextUnit;
  }
  area.querySelectorAll('[data-s0-step]').forEach(btn => {
    btn.onclick = () => { _s0CaptureDrafts(area); _s0StopLabTimers(); stage0Lab.recording = false; stage0Step = btn.getAttribute('data-s0-step'); stage0SubIdx = 0; renderMain(); };
  });
  document.getElementById('s0-prev-page').onclick = () => {
    _s0CaptureDrafts(area); _s0StopLabTimers(); stage0Lab.recording = false;
    if (stage0SubIdx > 0) stage0SubIdx -= 1;
    else if (stepIndex > 0) {
      stage0Step = steps[stepIndex - 1].id;
      stage0SubIdx = Math.max(0, steps[stepIndex - 1].count - 1);
    }
    renderMain();
    scrollCourseToTop();
  };
  if (document.getElementById('s0-next-page')) {
    document.getElementById('s0-next-page').onclick = () => {
      _s0CaptureDrafts(area); _s0StopLabTimers(); stage0Lab.recording = false;
      if (stage0SubIdx + 1 < curItemsLen) stage0SubIdx += 1;
      else if (stepIndex + 1 < steps.length) { stage0Step = steps[stepIndex + 1].id; stage0SubIdx = 0; }
      renderMain();
      scrollCourseToTop();
    };
  }
  area.querySelectorAll('[data-s0-hint]').forEach(btn => {
    btn.onclick = () => {
      _s0CaptureDrafts(area);
      const k = btn.getAttribute('data-s0-hint');
      stage0RevealedHints[k] = !stage0RevealedHints[k];
      renderMain();
    };
  });

  // ---- 媒介、TTS 与循环练习绑定 ----
  _s0BindPracticeButtons(area, courseId, activeId);
  area.querySelectorAll('[data-s0-tts]').forEach(btn => btn.onclick = () => {
    if (typeof speakEnglish === 'function') {
      speakEnglish(btn.getAttribute('data-s0-tts'), btn.getAttribute('data-s0-lang') || 'en-US', Number(btn.getAttribute('data-s0-rate') || 1.0));
    }
  });
  area.querySelectorAll('[data-s0-play-notes]').forEach(btn => btn.onclick = () => {
    try { _s0PlayNotes(JSON.parse(btn.getAttribute('data-s0-play-notes') || '[]'), Number(btn.getAttribute('data-s0-bpm') || 68)); } catch (e) {}
  });

  // ---- 乐器实操控件绑定（支持真实 MIDI 键盘 + 电脑键盘 A–L + 虚拟琴键） ----
  const labRecBtn = document.getElementById('s0-lab-rec');
  if (labRecBtn) {
    const labEngine = labRecBtn.getAttribute('data-lab-engine');
    labRecBtn.onclick = async () => {
      const task = stage0Lab.activeTask;
      if (!task) return;
      if (!stage0Lab.recording) {
        _s0StopLabTimers();
        stage0Lab.mode = labEngine;
        stage0Lab.recording = true;
        stage0Lab.events = [];
        stage0Lab.playedMidis = [];
        stage0Lab.rhythmTaps = [];
        stage0Lab.rhythmDurs = [];
        stage0Lab.rhythmDownMap = {};
        if (labEngine === 'midi_take' && stage0Lab.metroOn) {
          const bpm = Math.round(Math.max(40, Number(((task.auto_check || {}).params || {}).bpm || 60)) * stage0Lab.bpmRatio);
          let beatCount = 0;
          if (typeof playClick === 'function') playClick(true);
          stage0Lab.metroTimer = setInterval(() => {
            beatCount += 1;
            if (typeof playClick === 'function') playClick(beatCount % 4 === 0);
          }, 60000 / bpm);
        }
        renderMain();
      } else {
        _s0StopLabTimers();
        stage0Lab.recording = false;
        if (labEngine === 'midi_take') {
          const res = await postAction({
            type: 'stage0_auto_check', course: courseId, unit_id: activeId, task_id: task.id,
            answer: '', recorded_events: stage0Lab.events,
          });
          stage0Lab.lastResultHtml = _s0FormatCheckResult(res);
        }
        renderMain();
      }
    };
  }
  const bindFillNote = () => {
    const fillBtn = document.getElementById('s0-lab-fill-note');
    if (fillBtn && stage0Lab.activeTask) {
      fillBtn.onclick = () => {
        const ta = document.getElementById('s0-answer-' + stage0Lab.activeTask.id);
        const resBox = document.getElementById('s0-lab-result');
        const txt = resBox ? resBox.innerText.replace('把本次实弹结果填入作答', '').trim() : '已完成实弹练习。';
        if (ta) {
          ta.value = (ta.value ? ta.value + '\n' : '') + `[实弹记录] ${txt}`;
          stage0Drafts[stage0Lab.activeTask.id] = ta.value;
        }
      };
    }
  };
  bindFillNote();
  area.querySelectorAll('[data-lab-speed]').forEach(btn => {
    btn.onclick = () => { _s0CaptureDrafts(area); stage0Lab.bpmRatio = Number(btn.getAttribute('data-lab-speed') || 0.8); renderMain(); };
  });
  const metroBtn = document.getElementById('s0-lab-metro');
  if (metroBtn) metroBtn.onclick = () => { _s0CaptureDrafts(area); stage0Lab.metroOn = !stage0Lab.metroOn; renderMain(); };
  const pToggle = document.getElementById('s0-lab-piano-toggle');
  if (pToggle) pToggle.onclick = () => {
    _s0CaptureDrafts(area);
    stage0Lab.pianoOpen = !stage0Lab.pianoOpen;
    renderMain();
  };
  if (stage0Lab.pianoOpen && typeof bindVirtualPiano === 'function') {
    bindVirtualPiano(m => {
      _s0PlayNotes([{midi: m, beat: 0, dur: 0.7}], 100);
      handleStage0Midi(m, true);
    }, m => handleStage0Midi(m, false));
  }
  const labTapBtn = document.getElementById('s0-lab-tap');
  if (labTapBtn) labTapBtn.onclick = () => { handleStage0Midi(60, true); setTimeout(() => handleStage0Midi(60, false), 140); };
  const labClearBtn = document.getElementById('s0-lab-clear');
  if (labClearBtn) labClearBtn.onclick = () => {
    stage0Lab.playedMidis = []; stage0Lab.rhythmTaps = []; stage0Lab.rhythmDurs = []; stage0Lab.rhythmDownMap = {};
    stage0Lab.lastResultHtml = ''; _s0UpdateLabStatus();
    const rb = document.getElementById('s0-lab-result'); if (rb) rb.innerHTML = '';
  };
  const labSubmitBtn = document.getElementById('s0-lab-submit');
  if (labSubmitBtn) labSubmitBtn.onclick = async () => {
    const task = stage0Lab.activeTask;
    if (!task) return;
    _s0StopLabTimers(); stage0Lab.recording = false;
    const eng = labSubmitBtn.getAttribute('data-lab-engine');
    const body = {type: 'stage0_auto_check', course: courseId, unit_id: activeId, task_id: task.id, answer: ''};
    if (eng === 'melody_playback') body.played_midis = stage0Lab.playedMidis;
    if (eng === 'rhythm_tap') { body.tapped_ms = stage0Lab.rhythmTaps; body.tapped_durs_ms = stage0Lab.rhythmDurs; }
    const res = await postAction(body);
    stage0Lab.lastResultHtml = _s0FormatCheckResult(res);
    renderMain();
  };

  // ---- 自查、保存与参考要点 ----
  area.querySelectorAll('[data-s0-check]').forEach(btn => btn.onclick = async () => {
    const taskId = btn.getAttribute('data-s0-check');
    const unitId = btn.getAttribute('data-s0-unit');
    const answer = document.getElementById('s0-answer-' + taskId)?.value || '';
    const box = document.getElementById('s0-check-out-' + taskId);
    if (box) box.innerHTML = '<div class="hint-gray">正在自查…</div>';
    const res = await postAction({type: 'stage0_auto_check', course: courseId, unit_id: unitId, task_id: taskId, answer});
    if (box) box.innerHTML = _s0FormatCheckResult(res);
  });
  area.querySelectorAll('[data-stage0-save]').forEach(btn => btn.onclick = async () => {
    const taskId = btn.getAttribute('data-stage0-save');
    const unitId = btn.getAttribute('data-stage0-unit');
    const answer = document.getElementById('s0-answer-' + taskId)?.value || '';
    if (!answer.trim()) { alert('请先写下你的作答内容再保存。'); return; }
    if (stage0Busy) return;
    stage0Busy = true;
    btn.disabled = true;
    const out = await postAction({type:'stage0_save_attempt',course:courseId,unit_id:unitId,task_id:taskId,answer});
    stage0Busy = false;
    btn.disabled = false;
    if (out?.ok) {
      stage0Attempts[taskId] = out.attempt;
      delete stage0Drafts[taskId];
      if (out.summary) {
        state.stage0_trial_summary = state.stage0_trial_summary || {};
        state.stage0_trial_summary[courseId] = out.summary;
        state.stage0_trial_ready = state.stage0_trial_ready || {};
        state.stage0_trial_ready[courseId] = Boolean(out.summary.exam_ready);
      }
      const guideBtn = document.getElementById('s0-guide-btn-' + taskId);
      if (guideBtn) { guideBtn.disabled = false; guideBtn.textContent = '参考要点'; }
      const guideDiv = document.getElementById('s0-guide-' + taskId);
      if (guideDiv && out.answer_guidance !== undefined) guideDiv.textContent = out.answer_guidance || '';
      const badge = document.getElementById('s0-badge-' + taskId);
      if (badge) badge.textContent = out.attempt?.reference_opened ? '已看参考' : '已保存';
      const meta = document.getElementById('s0-meta-' + taskId);
      const revLen = (out.attempt?.history || []).length;
      if (meta) meta.textContent = `已保存${revLen ? `（修订 ${revLen} 次）` : ''}`;
    } else if (out?.error === 'retest_not_due') {
      alert('复测需要在独立任务首次提交满 24 小时后再做。');
    } else if (out?.error === 'retest_requires_independent') {
      alert('请先完成本单元的全部独立任务，再开始延后复测。');
    } else if (out?.error === 'stage0_exam_requires_independent') {
      alert('请先完成所有单元的独立任务，再尝试 0.exam 综合检验。');
    } else {
      alert('保存失败：' + (out?.error || '未知错误'));
    }
  });
  area.querySelectorAll('[data-stage0-guide]').forEach(btn => btn.onclick = async () => {
    const taskId = btn.getAttribute('data-stage0-guide');
    const marked = await postAction({type:'stage0_mark_reference', course:courseId, task_id:taskId});
    if (!marked?.ok) { alert('请先保存本道题的作答，再查看参考要点。'); return; }
    if (marked.attempt) stage0Attempts[taskId] = marked.attempt;
    const badge = document.getElementById('s0-badge-' + taskId);
    if (badge) badge.textContent = '已看参考';
    const target = document.getElementById('s0-guide-' + taskId);
    if (target) target.hidden = !target.hidden;
  });
}

// 键盘翻页与节奏敲击：Alt+← / Alt+→ 翻页；节奏录制时空格键敲拍
document.addEventListener('keydown', (e) => {
  if (stage0View !== 'lesson' || workspace) return;
  const tag = (e.target && e.target.tagName) ? e.target.tagName.toUpperCase() : '';
  if (e.code === 'Space' && !['INPUT', 'TEXTAREA', 'SELECT'].includes(tag) && stage0Lab.recording && stage0Lab.mode === 'rhythm_tap') {
    e.preventDefault();
    handleStage0Midi(60, true);
    return;
  }
  if (!e.altKey || e.ctrlKey || e.metaKey) return;
  if (e.key === 'ArrowLeft') { const b = document.getElementById('s0-prev-page'); if (b && !b.disabled) { e.preventDefault(); b.click(); } }
  else if (e.key === 'ArrowRight') { const b = document.getElementById('s0-next-page'); if (b && !b.disabled) { e.preventDefault(); b.click(); } }
});
document.addEventListener('keyup', (e) => {
  if (e.code === 'Space' && stage0Lab.recording && stage0Lab.mode === 'rhythm_tap') handleStage0Midi(60, false);
});

async function ensureStage0Lesson(courseId) {
  const id = ((state.stage0_catalog || {})[courseId] || {}).default_unit || '0.1';
  await loadStage0Lesson(courseId, id);
}
async function loadStage0Lesson(courseId, unitId) {
  const seq = ++stage0RequestSeq;
  stage0Busy = true;
  const out = await postAction({type:'stage0_get_lesson',course:courseId,unit_id:unitId});
  if (seq !== stage0RequestSeq) return;
  stage0Busy = false;
  if (out?.ok) { stage0Lesson = out.lesson; stage0Lesson.course = courseId; stage0Attempts = out.attempts || {}; renderMain(); }
  else { const area = $('mainArea'); if (area) area.innerHTML = '<div class="card"><div class="err-banner">试学材料暂时无法读取，请返回后重试。</div></div>'; }
}
"""
