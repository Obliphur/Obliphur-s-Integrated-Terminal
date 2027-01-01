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
let stage0PracticeMode = 'similar';
let stage0LitTaskType = 'auto';
let stage0LitCustomExcerpt = '';
let stage0MusicTaskType = 'sight_reading';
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
  stage0Lab.review = null;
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

let _s0AudioCtx = null;
function _s0GetAudioCtx() {
  const AudioCtx = window.AudioContext || window.webkitAudioContext;
  if (!AudioCtx) return null;
  if (!_s0AudioCtx || _s0AudioCtx.state === 'closed') {
    _s0AudioCtx = new AudioCtx();
  }
  if (_s0AudioCtx.state === 'suspended' && typeof _s0AudioCtx.resume === 'function') {
    _s0AudioCtx.resume().catch(() => {});
  }
  return _s0AudioCtx;
}

function _s0PlayNotes(notes, bpm = 72) {
  if (!Array.isArray(notes) || !notes.length) return;
  try {
    const ctx = _s0GetAudioCtx();
    if (!ctx) return;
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

function finishStage0Take(task) {
  const lab = stage0Lab, params = task.auto_check.params || {};
  if (lab.review) return;
  const score = task.media?.payload;
  if (lab.mode === 'midi_take') {
    lab.review = reviewTake({...params, practice_bpm:lab.recordingBpm}, lab.events);
  } else if (lab.mode === 'melody_playback' && score?.notes?.length) {
    lab.review = reviewTake(score, lab.events);
  } else {
    lab.review = drillReview(params, lab.playedMidis, lab.rhythmTaps);
    if (lab.review && score?.time_sig) lab.review.exercise.time_sig = score.time_sig;
  }
}

function handleStage0Midi(midi, isOn) {
  if (stage0View !== 'lesson' || !stage0Lab.recording) return false;
  if (stage0Lab.mode === 'midi_take' || stage0Lab.mode === 'melody_playback') {
    stage0Lab.events.push({type: isOn ? 'on' : 'off', midi, ts_ms: performance.now()});
    if (isOn && stage0Lab.mode === 'melody_playback') stage0Lab.playedMidis.push(midi);
    _s0UpdateLabStatus();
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

function _s0BindUnitInfo(button, panel) {
  // 只切换详情，保留播放器和作答区域的 DOM。
  function sync() {
    panel.style.display = stage0InfoOpen ? '' : 'none';
    button.textContent = stage0InfoOpen ? '收起详情' : '单元详情';
    button.setAttribute('aria-expanded', String(stage0InfoOpen));
  }
  button.onclick = () => { stage0InfoOpen = !stage0InfoOpen; sync(); };
  sync();
}

function _s0ShowMaterial(item) {
  const payload = item.media?.type === 'tts' && item.media.payload;
  return item.material && !(payload?.hide_text && payload.text && item.material.includes(payload.text.trim()));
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
    return `<div class="staff-box" style="margin:4px 0;overflow-x:auto">
      ${renderStaffSVG(notes, clef, null, null, timeSig, 1)}
      <div class="row" style="margin-top:8px;flex-wrap:wrap">
        <button type="button" class="btn btn-sm" data-s0-play-notes="${enc}" data-s0-bpm="${bpm}" style="background:#fffef9;color:#243d33;border-color:#829384">试听示范（${bpm} BPM）</button>
        ${p.caption ? `<span style="font-size:12px;color:#526459">${escHtml(p.caption)}</span>` : ''}
      </div>
    </div>`;
  }
  if (media.type === 'tts' && p.text) {
    return englishPlayerMarkup();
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
        <button type="button" class="btn btn-sm ${isThisRec ? 'btn-err' : 'btn-primary'}" id="s0-lab-rec" data-lab-engine="midi_take">${isThisRec ? '停止并判分' : '连接乐器开始录制'}</button>
        <button type="button" class="btn btn-sm ${stage0Lab.bpmRatio === 0.6 ? 'pill-accent' : ''}" data-lab-speed="0.6">60%</button>
        <button type="button" class="btn btn-sm ${stage0Lab.bpmRatio === 0.8 ? 'pill-accent' : ''}" data-lab-speed="0.8">80%</button>
        <button type="button" class="btn btn-sm ${stage0Lab.bpmRatio === 1.0 ? 'pill-accent' : ''}" data-lab-speed="1.0">100%</button>
        <button type="button" class="btn btn-sm ${stage0Lab.metroOn ? 'btn-ok' : ''}" id="s0-lab-metro">节拍器 ${curBpm} BPM</button>
        <button type="button" class="btn btn-sm btn-ghost" style="border-color:var(--border)" id="s0-lab-piano-toggle">${stage0Lab.pianoOpen ? '收起琴键' : '虚拟琴键'}</button>
      </div>`;
  } else if (eng === 'melody_playback') {
    controls = `
      <div class="row" style="flex-wrap:wrap;gap:6px">
        <button type="button" class="btn btn-sm ${isThisRec ? 'btn-err' : 'btn-primary'}" id="s0-lab-rec" data-lab-engine="melody_playback">${isThisRec ? '停止采集' : '开始弹奏采集'}</button>
        <button type="button" class="btn btn-sm" id="s0-lab-submit" data-lab-engine="melody_playback">核对旋律</button>
        <button type="button" class="btn btn-sm btn-ghost" style="border-color:var(--border)" id="s0-lab-clear">重弹</button>
        <button type="button" class="btn btn-sm btn-ghost" style="border-color:var(--border)" id="s0-lab-piano-toggle">${stage0Lab.pianoOpen ? '收起琴键' : '虚拟琴键'}</button>
      </div>`;
  } else {
    const targetLen = (params.beats || []).length;
    controls = `
      <div class="row" style="flex-wrap:wrap;gap:6px">
        <button type="button" class="btn btn-sm ${isThisRec ? 'btn-err' : 'btn-primary'}" id="s0-lab-rec" data-lab-engine="rhythm_tap">${isThisRec ? '停止敲击' : '开始节奏敲击'}</button>
        ${isThisRec ? '<button type="button" class="btn btn-sm btn-ok" id="s0-lab-tap">敲一拍</button>' : ''}
        <button type="button" class="btn btn-sm" id="s0-lab-submit" data-lab-engine="rhythm_tap">核对节奏（目标 ${targetLen} 拍）</button>
        <button type="button" class="btn btn-sm btn-ghost" style="border-color:var(--border)" id="s0-lab-clear">重敲</button>
      </div>`;
  }

  return `<div style="margin:4px 0;padding:12px 14px;border-radius:0.7rem;background:var(--bg-sub);border:1px solid var(--border);display:flex;flex-direction:column;gap:8px">
    <div class="row" style="justify-content:space-between;flex-wrap:wrap">
      <strong style="font-size:13px;color:var(--text-strong)">${eng === 'midi_take' ? '实弹录制与 MIDI 判分' : (eng === 'melody_playback' ? '实弹旋律采集' : '节奏拍击采集')}</strong>
      <span class="pill ${midiState.connected ? 'pill-accent' : ''}">${midiLabel}</span>
    </div>
    ${controls}
    <div class="hint-gray" id="s0-lab-status">${isThisRec ? '请直接在 MIDI 乐器或键盘上演奏…' : '点击上方按钮即可开始用真实乐器练习。'}</div>
    <div id="s0-lab-piano" ${stage0Lab.pianoOpen ? '' : 'hidden'}>${typeof renderVirtualPiano === 'function' ? renderVirtualPiano() : ''}</div>
    <div id="s0-lab-result">${stage0Lab.taskId === task.id ? stage0Lab.lastResultHtml : ''}</div>
    ${stage0Lab.taskId === task.id ? reviewSlot(stage0Lab.review) : ''}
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
  return `<button type="button" class="btn btn-sm" data-s0-check="${escHtml(task.id)}" data-s0-unit="${escHtml(unitId)}" data-s0-course="${escHtml(courseId)}">${labels[eng] || '即时自查'}</button>`;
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
  const modes = [
    ['similar', '同类'],
    ['variant', '变式'],
    ['targeted_weak', '补弱'],
    ['stretch', '拔高'],
    ['mixed', '综合'],
    ['delayed_novel', '陌生复测'],
  ];
  const modeBar = `<div class="row" style="flex-wrap:wrap;gap:6px;margin-bottom:8px">
    <span class="hint-gray">模式：</span>
    ${modes.map(([id, lbl]) => `<button type="button" class="btn btn-sm ${stage0PracticeMode === id ? 'btn-primary' : 'btn-ghost'}" style="border-color:var(--border)" data-s0-pmode="${id}">${lbl}</button>`).join('')}
  </div>`;
  if (courseId === 'music') {
    const reps = (state.repertoire || []).filter(r => Number(r.stage || 0) === 0);
    return `<div style="display:flex;flex-direction:column;gap:12px">
      ${modeBar}
      <div class="gk-ctrl-bar">
        <div class="gk-ctrl-group">
          <button class="btn btn-sm btn-primary" data-s0-launch="music_perf">连接乐器视奏与实弹</button>
          <button class="btn btn-sm" data-s0-launch="music_perf_ai">AI 设计新谱并实弹</button>
          <button class="btn btn-sm" data-s0-launch="music_theory">乐理与练耳循环练习</button>
        </div>
        <span class="hint-gray">试学不计正式成绩</span>
      </div>
      ${reps.length ? `<div style="display:flex;flex-direction:column;gap:8px">
        <div class="gk-stat-label">Stage 0 启蒙曲库</div>
        <div class="row" style="gap:6px">
          ${reps.map(r => `<button class="btn btn-sm btn-ghost" style="border-color:var(--border);background:var(--bg-sub)" data-s0-fun="${escHtml(r.id)}">${escHtml(r.title_zh || r.title)}</button>`).join('')}
        </div>
      </div>` : ''}
    </div>`;
  }
  if (courseId === 'english') {
    return `<div style="display:flex;flex-direction:column;gap:8px">${modeBar}<div class="gk-ctrl-bar">
      <div class="gk-ctrl-group">
        <button class="btn btn-sm btn-primary" data-s0-launch="eng_drill">特训循环刷题</button>
        <button class="btn btn-sm" data-s0-launch="eng_drill_ai">AI 生成新特训</button>
      </div>
      <div class="gk-ctrl-group">
        <button class="btn btn-sm" data-s0-launch="eng_writing">写作循环练习</button>
        <button class="btn btn-sm btn-ghost" style="border-color:var(--border);background:var(--bg-card)" data-s0-launch="eng_writing_ai">AI 生成新写作题</button>
      </div>
    </div></div>`;
  }
  const litTypes = [['auto','自动'],['close_reading','细读'],['paired_comparison','对照'],['imitation_rewrite','仿写'],['short_critique','短评']];
  return `<div style="display:flex;flex-direction:column;gap:8px">${modeBar}
    <div class="row" style="flex-wrap:wrap;gap:6px">
      <span class="hint-gray">题型：</span>
      ${litTypes.map(([id, lbl]) => `<button type="button" class="btn btn-sm ${stage0LitTaskType === id ? 'pill-accent' : 'btn-ghost'}" style="border-color:var(--border)" data-s0-ltype="${id}">${lbl}</button>`).join('')}
    </div>
    <div class="gk-ctrl-bar">
    <div class="gk-ctrl-group">
      <button class="btn btn-sm btn-primary" data-s0-launch="lit_session">阅读拆解循环练习</button>
      <button class="btn btn-sm" data-s0-launch="lit_session_ai">AI 生成新选段练习</button>
    </div>
    <span class="hint-gray">试学不计正式成绩</span>
  </div></div>`;
}

function _s0BindPracticeButtons(area, courseId, unitId) {
  area.querySelectorAll('[data-s0-pmode]').forEach(btn => {
    btn.onclick = () => { stage0PracticeMode = btn.getAttribute('data-s0-pmode') || 'similar'; renderMain(); };
  });
  area.querySelectorAll('[data-s0-ltype]').forEach(btn => {
    btn.onclick = () => { stage0LitTaskType = btn.getAttribute('data-s0-ltype') || 'auto'; renderMain(); };
  });
  area.querySelectorAll('[data-s0-launch]').forEach(btn => {
    btn.onclick = () => {
      const act = btn.getAttribute('data-s0-launch');
      const pm = stage0PracticeMode || 'similar';
      if (act === 'music_perf' && typeof startPerf === 'function') startPerf(unitId, 'lesson', pm, false, stage0MusicTaskType);
      else if (act === 'music_perf_ai' && typeof startPerf === 'function') startPerf(unitId, 'lesson', pm, true, stage0MusicTaskType);
      else if (act === 'music_theory' && typeof startTheory === 'function') startTheory(unitId, 'lesson', pm);
      else if (act === 'eng_drill' && typeof startEngDrill === 'function') startEngDrill(unitId, 'lesson', true, false, pm, 'auto');
      else if (act === 'eng_drill_ai' && typeof startEngDrill === 'function') startEngDrill(unitId, 'lesson', true, true, pm, 'auto');
      else if (act === 'eng_writing' && typeof startEngWriting === 'function') startEngWriting(unitId, 'lesson', false, pm);
      else if (act === 'eng_writing_ai' && typeof startEngWriting === 'function') startEngWriting(unitId, 'lesson', true, pm);
      else if (act === 'lit_session' && typeof startLitWorkspace === 'function') startLitWorkspace(unitId, 'lesson', false, pm, stage0LitTaskType, stage0LitCustomExcerpt);
      else if (act === 'lit_session_ai' && typeof startLitWorkspace === 'function') startLitWorkspace(unitId, 'lesson', true, pm, stage0LitTaskType, stage0LitCustomExcerpt);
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
    const rawTotal = Number(summary.independent_total || 0);
    const totalCount = Math.max(1, rawTotal);
    const pct = Math.min(100, Math.round(doneCount / totalCount * 100));
    const retestDone = Number(summary.retest_units_done || 0);
    const unitsTotal = Number(summary.units_total || units.length);
    const suggested = (state && state.adaptive_teaching === false) ? '' : state.stage0_next?.[courseId];
    const firstUnitId = units.some(u => u.unit_id === suggested) ? suggested :
      (stage0Lesson.unit_id && (stage0Lesson.unit_id !== '0.exam' || examReady) ? stage0Lesson.unit_id : units[0]?.unit_id || '0.1');
    const metrics = (state.stage0_trial_metrics || {})[courseId] || {};
    const firText = metrics.first_independent_rate !== null && metrics.first_independent_rate !== undefined
      ? `${Math.round(metrics.first_independent_rate * 100)}%` : '—';
    const novelText = metrics.novel_transfer_avg_score !== null && metrics.novel_transfer_avg_score !== undefined
      ? `${metrics.novel_transfer_avg_score}` : '—';
    const ratioText = metrics.actual_vs_estimated_ratio !== null && metrics.actual_vs_estimated_ratio !== undefined
      ? `${metrics.actual_vs_estimated_ratio}x` : '—';
    const cardHtml = (u, locked = false, isExam = false) => {
      const ids = u.independent_ids || [];
      const done = ids.filter(id => saved[id] && (saved[id].submitted_at || saved[id].updated_at)).length;
      const doneAll = ids.length > 0 && done === ids.length;
      const unitPct = ids.length > 0 ? Math.min(100, Math.round(done / ids.length * 100)) : 0;
      const statusText = locked ? '待解锁' : (doneAll ? '已完成' : (done > 0 ? `${done}/${ids.length}` : '未开始'));
      const statusStyle = doneAll
        ? 'color:var(--ok);font-weight:700'
        : (locked ? 'opacity:0.65' : (done > 0 ? 'color:var(--accent);font-weight:700' : 'opacity:0.75'));
      const cardStyle = locked
        ? 'opacity:0.55;cursor:not-allowed;min-height:112px;padding:14px 15px;gap:8px'
        : (doneAll
            ? 'min-height:112px;padding:14px 15px;gap:8px;background:var(--bg-card);border-color:var(--ok-border)'
            : (isExam
                ? 'min-height:112px;padding:14px 15px;gap:8px;background:var(--bg-prompt);border-color:var(--accent)'
                : 'min-height:112px;padding:14px 15px;gap:8px;background:var(--bg-card)'));
      const metaText = isExam ? (locked ? '完成全部独立题后开放' : '综合检验已就绪') : '';
      return `<button type="button" class="gk-mod-card" data-s0-enter="${escHtml(u.unit_id)}" ${locked ? 'disabled' : ''} style="${cardStyle}">
        <div class="gk-mod-card-top">
          <span class="gk-mod-code" style="color:${isExam && !locked ? 'var(--accent)' : 'var(--nav-code-fg)'}">${escHtml(u.unit_id)}</span>
          <span style="font-size:11.5px;${statusStyle}">${escHtml(statusText)}</span>
        </div>
        <div class="gk-mod-name" style="font-size:13.5px;line-height:1.45;color:var(--text-strong)">${escHtml(isExam ? '综合检验' : (u.title || ''))}</div>
        <div style="margin-top:auto;display:flex;flex-direction:column;gap:6px;width:100%">
          ${metaText ? `<span class="hint-gray" style="font-size:11.5px">${escHtml(metaText)}</span>` : ''}
          ${ids.length > 0 ? `<div class="gk-mod-prog" style="margin-top:0"><span style="width:${unitPct}%;background:${doneAll ? 'var(--ok)' : 'var(--accent)'}"></span></div>` : ''}
        </div>
      </button>`;
    };

    area.innerHTML = `
      <div class="gk-hero">
        <div class="gk-hero-info">
          <div class="row" style="gap:8px">
            <span class="pill pill-accent">Stage 0</span>
            <span class="gk-hero-title">${courseName} · 试学</span>
          </div>
          <div class="dim">先完成单元独立题，再解锁延后复测与综合检验。</div>
          <div class="bar-track" style="max-width:420px;margin-top:4px"><div class="bar-fill" style="width:${pct}%"></div></div>
        </div>
        <div class="gk-hero-actions">
          <span class="pill">${pct}% 进度</span>
          <button type="button" class="btn btn-primary" data-s0-enter="${escHtml(firstUnitId)}">继续学习 ${escHtml(firstUnitId)}</button>
        </div>
      </div>
      <div class="gk-stat-grid">
        <div class="gk-stat-card">
          <span class="gk-stat-label">独立题进度</span>
          <span class="gk-stat-val is-accent">${doneCount}<span style="font-size:0.9rem;font-weight:600;color:var(--text-dim)"> / ${rawTotal}</span></span>
        </div>
        <div class="gk-stat-card">
          <span class="gk-stat-label">延后复测</span>
          <span class="gk-stat-val">${retestDone}<span style="font-size:0.9rem;font-weight:600;color:var(--text-dim)"> / ${unitsTotal}</span></span>
        </div>
        <div class="gk-stat-card">
          <span class="gk-stat-label">综合检验</span>
          <span class="gk-stat-val" style="font-size:1.12rem;padding-top:4px;color:${examReady ? 'var(--ok)' : 'var(--text-dim)'}">${examReady ? '已解锁' : '待解锁'}</span>
        </div>
        <div class="gk-stat-card">
          <span class="gk-stat-label">首次独立率 / 迁移 / 耗时比</span>
          <span class="gk-stat-val" style="font-size:0.95rem;padding-top:6px">${firText} · ${novelText} · ${ratioText}</span>
        </div>
      </div>
      <div class="card" style="gap:10px">
        <div class="card-hdr" style="align-items:center">
          <div class="card-title" style="font-size:0.96rem">循环练习与生成</div>
          <span class="hint-gray">随时加练，不计入正式成绩</span>
        </div>
        ${_s0RenderPracticeButtons(courseId, firstUnitId)}
      </div>
      <div class="card" style="gap:12px">
        <div class="card-hdr" style="align-items:center">
          <div class="card-title" style="font-size:0.96rem">单元目录</div>
          <span class="hint-gray">${units.length} 个基础单元${exam ? ' + 1 个综合检验' : ''}</span>
        </div>
        <div class="gk-mod-grid" style="grid-template-columns:repeat(auto-fill,minmax(min(100%,14.5rem),1fr));gap:10px">
          ${units.map(u => cardHtml(u, false, false)).join('')}
          ${exam ? cardHtml(exam, !examReady, true) : ''}
        </div>
      </div>`;

    _s0BindPracticeButtons(area, courseId, firstUnitId);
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

  let speechMedia;
  let bodyHtml = '';
  if (stage0Step === 'learn') {
    const slide = learnSlides[stage0SubIdx] || {};
    speechMedia = slide.data?.media;
    if (slide.type === 'concept') {
      const c = slide.data;
      bodyHtml = `<div class="card" style="padding:1.4rem 1.55rem;gap:14px">
        <div class="card-hdr" style="align-items:center">
          <div class="card-title" style="font-size:1.12rem">${escHtml(c.title || '')}</div>
          <span class="pill">概念 ${stage0SubIdx + 1} / ${learnSlides.length}</span>
        </div>
        <div class="dim" style="white-space:pre-wrap;line-height:1.85;font-size:14px;color:var(--text);max-width:74ch">${escHtml(c.body || '')}</div>
        ${_s0RenderMedia(c.media, `cb-${stage0SubIdx}`)}
      </div>`;
    } else if (slide.type === 'demo') {
      const d = slide.data;
      const cit = _s0FormatCitation(d.source_citation);
      bodyHtml = `<div class="card" style="padding:1.4rem 1.55rem;gap:14px">
        <div class="card-hdr" style="align-items:center">
          <div class="card-title" style="font-size:1.12rem">看示范</div>
          <span class="pill">示范 ${stage0SubIdx + 1} / ${learnSlides.length}</span>
        </div>
        ${_s0ShowMaterial(d) ? `<div data-speech-material style="padding:14px 16px;border-radius:0.65rem;background:var(--bg-prompt);border:1px solid var(--border);border-left:3px solid var(--accent);white-space:pre-wrap;line-height:1.85;font-size:14px;color:var(--text)">${escHtml(d.material)}</div>` : ''}
        ${_s0RenderMedia(d.media, 'demo')}
        ${d.steps ? `<div style="padding-top:4px;white-space:pre-wrap;line-height:1.8;font-size:13.5px;color:var(--text-dim);max-width:74ch">${escHtml(d.steps)}</div>` : ''}
        ${d.pitfall ? `<details class="gk-details-inline"><summary>常见误区</summary><div class="gk-details-body dim">${escHtml(d.pitfall)}</div></details>` : ''}
        ${cit ? `<div class="hint-gray" style="padding-top:6px;border-top:1px solid var(--border)">出处：${escHtml(cit)}</div>` : ''}
      </div>`;
    } else if (slide.type === 'contrast') {
      const ec = slide.data;
      bodyHtml = `<div class="card" style="padding:1.4rem 1.55rem;gap:14px">
        <div class="card-hdr" style="align-items:center">
          <div class="card-title" style="font-size:1.12rem">${escHtml(ec.title || '弱例 vs 强例对照')}</div>
          <span class="pill pill-accent">对照</span>
        </div>
        <div class="grid-2" style="gap:14px;align-items:stretch">
          <div style="padding:14px 16px;border-radius:0.7rem;background:var(--bg-sub);border:1px solid var(--border);border-top:3px solid var(--border-strong);display:flex;flex-direction:column;gap:8px">
            <div class="row" style="justify-content:space-between;gap:6px">
              <span style="font-size:12px;font-weight:700;color:var(--text-dim);letter-spacing:0.02em">常见弱例</span>
              <span class="badge">待改进</span>
            </div>
            <div style="white-space:pre-wrap;line-height:1.8;font-size:13.5px;color:var(--text-dim)">${escHtml(ec.weak)}</div>
          </div>
          <div style="padding:14px 16px;border-radius:0.7rem;background:var(--bg-prompt);border:1px solid var(--ok-border);border-top:3px solid var(--ok);display:flex;flex-direction:column;gap:8px">
            <div class="row" style="justify-content:space-between;gap:6px">
              <span style="font-size:12px;font-weight:700;color:var(--ok);letter-spacing:0.02em">达标强例</span>
              <span class="badge badge-pass">参考标准</span>
            </div>
            <div style="white-space:pre-wrap;line-height:1.8;font-size:13.5px;color:var(--text)">${escHtml(ec.strong)}</div>
          </div>
        </div>
        ${(ec.shifts || []).length ? `<div style="padding:12px 14px;border-radius:0.65rem;background:var(--bg-sub);border:1px solid var(--border);display:flex;flex-direction:column;gap:6px">
          <span class="gk-stat-label">关键跃迁</span>
          <div class="dim" style="line-height:1.7">${ec.shifts.map(s => `• ${escHtml(s)}`).join('<br>')}</div>
        </div>` : ''}
      </div>`;
    }
  } else if (stage0Step === 'extra') {
    bodyHtml = `<div class="card" style="padding:1.35rem 1.5rem;gap:12px">
      <div class="card-hdr" style="align-items:center">
        <div class="card-title">循环练习与拓展</div>
        <span class="hint-gray">试学不计正式成绩</span>
      </div>
      <div class="dim">可反复刷新或让 AI 生成全新题目，巩固本单元核心方法。</div>
      ${_s0RenderPracticeButtons(courseId, activeId)}
    </div>
    ${((lesson.daily_collection || []).length || (lesson.practice || []).length) ? `<details class="card gk-details-inline" style="padding:12px 16px;background:var(--bg-card)">
      <summary style="font-weight:650;color:var(--text-strong);font-size:13.5px">日常积累与情境实践</summary>
      <div class="gk-details-body" style="margin-top:10px;gap:10px">
        ${(lesson.daily_collection || []).length ? `<div><div class="gk-stat-label" style="margin-bottom:4px">日常积累</div>${lesson.daily_collection.map((x, i) => `<div class="dim" style="margin-top:4px;line-height:1.7">${i + 1}. ${escHtml(x)}</div>`).join('')}</div>` : ''}
        ${(lesson.practice || []).length ? `<div><div class="gk-stat-label" style="margin-bottom:4px">设备 / 情境实践</div>${lesson.practice.map((x, i) => `<div class="dim" style="margin-top:4px;line-height:1.7">${i + 1}. ${escHtml(x)}</div>`).join('')}</div>` : ''}
      </div>
    </details>` : ''}`;
  } else {
    const arr = stage0Step === 'guided' ? (lesson.guided_practice || [])
      : stage0Step === 'independent' ? (lesson.independent_tasks || [])
      : (lesson.delayed_retests || []);
    const task = arr[stage0SubIdx];
    speechMedia = task?.media;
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

      bodyHtml = `<div class="card" id="s0-card-${escHtml(task.id)}" style="padding:1.35rem 1.5rem;gap:12px">
        <div class="card-hdr" style="align-items:center">
          <div class="card-title" style="font-size:1.08rem">${stepObj.label} ${stage0SubIdx + 1} / ${arr.length}</div>
          <span class="pill ${refOpened || hasSaved ? 'pill-accent' : ''}" id="s0-badge-${escHtml(task.id)}">${refOpened ? '已看参考' : (hasSaved ? '已保存' : '待作答')}</span>
        </div>
        ${cd ? `<div class="gk-notice-strip ${cd.ready ? 'is-due' : ''}" style="padding:8px 12px"><span class="dim" style="color:${cd.ready ? 'var(--accent)' : 'var(--text-dim)'};font-weight:${cd.ready ? '600' : '400'}">${escHtml(cd.text)}</span></div>` : ''}
        ${_s0ShowMaterial(task) ? `<div data-speech-material style="padding:13px 15px;border-radius:0.65rem;background:var(--bg-prompt);border:1px solid var(--border);border-left:3px solid var(--accent);white-space:pre-wrap;line-height:1.8;font-size:13.5px;color:var(--text)">${escHtml(task.material)}</div>` : ''}
        ${_s0RenderMedia(task.media, task.id)}
        <div style="font-weight:650;font-size:14px;line-height:1.65;color:var(--text-strong)">${escHtml(task.prompt || '')}</div>
        ${Array.isArray(task.options) ? `<div style="padding:10px 14px;border-radius:0.6rem;background:var(--bg-sub);border:1px solid var(--border);line-height:1.85;font-size:13.5px;color:var(--text)">${task.options.map((op, oi) => `<div><strong style="color:var(--accent);margin-right:6px">${String.fromCharCode(65 + oi)}.</strong>${escHtml(op)}</div>`).join('')}</div>` : ''}
        ${stage0Step === 'guided' && (task.hint_1 || task.hint_2) ? `<div style="display:flex;flex-direction:column;gap:8px">
          <div class="row" style="gap:6px">
            ${task.hint_1 ? `<button class="btn btn-sm btn-ghost" style="border-color:var(--border);background:var(--bg-sub)" data-s0-hint="${escHtml(task.id)}:1">${h1Open ? '收起提示一' : '看提示一'}</button>` : ''}
            ${task.hint_2 ? `<button class="btn btn-sm btn-ghost" style="border-color:var(--border);background:var(--bg-sub)" data-s0-hint="${escHtml(task.id)}:2">${h2Open ? '收起提示二' : '看提示二'}</button>` : ''}
          </div>
          ${h1Open ? `<div class="gk-notice-strip" style="padding:9px 12px"><span class="dim"><strong>提示一：</strong>${escHtml(task.hint_1)}</span></div>` : ''}
          ${h2Open ? `<div class="gk-notice-strip" style="padding:9px 12px"><span class="dim"><strong>提示二：</strong>${escHtml(task.hint_2)}</span></div>` : ''}
        </div>` : ''}
        ${_s0RenderInstrumentLab(task, courseId, activeId)}
        <textarea class="textarea" rows="${stage0Step === 'guided' ? 3 : 5}" id="s0-answer-${escHtml(task.id)}" placeholder="${stage0Step === 'guided' ? '写下你的尝试' : '写下你的答案、判断或练习笔记'}">${escHtml(val)}</textarea>
        <div class="gk-ctrl-bar" style="padding:9px 12px">
          <div class="gk-ctrl-group">
            <button class="btn btn-sm btn-primary" data-stage0-save="${escHtml(task.id)}" data-stage0-unit="${escHtml(activeId)}">保存作答</button>
            ${_s0RenderAutoCheckBtn(task, courseId, activeId)}
            <button class="btn btn-sm" id="s0-guide-btn-${escHtml(task.id)}" data-stage0-guide="${escHtml(task.id)}" ${hasSaved ? '' : 'disabled'}>${hasSaved ? '参考要点' : '保存后可看参考'}</button>
          </div>
          <span class="hint-gray" id="s0-meta-${escHtml(task.id)}">${hasSaved ? `已保存${(savedRow.history || []).length ? `（修订 ${savedRow.history.length} 次）` : ''}` : '尚未保存'}</span>
        </div>
        <div id="s0-check-out-${escHtml(task.id)}"></div>
        <div id="s0-guide-${escHtml(task.id)}" style="padding:12px 14px;border-radius:0.65rem;background:var(--bg-prompt);border:1px solid var(--border);border-left:3px solid var(--accent);white-space:pre-wrap;line-height:1.75;font-size:13.5px;color:var(--text)" hidden>${hasSaved ? escHtml(guideText) : ''}</div>
        ${(rub.pass || rub.excellent || (task.criteria || []).length) ? `<details class="gk-details-inline"><summary>自查标准与评分量表</summary>
          <div class="gk-details-body">
            ${(task.criteria || []).length ? `<div class="dim"><strong>要点：</strong>${task.criteria.map(escHtml).join(' · ')}</div>` : ''}
            ${rub.pass ? `<div class="dim"><strong>合格线：</strong>${escHtml(rub.pass)}</div>` : ''}
            ${rub.excellent ? `<div class="dim"><strong>优秀锚点：</strong>${escHtml(rub.excellent)}</div>` : ''}
          </div>
        </details>` : ''}
      </div>`;
    }
  }

  const infoPanel = `<div id="s0-unit-info" class="card" style="background:var(--bg-sub);padding:14px 16px;gap:8px">
    ${lesson.objective ? `<div class="dim" style="color:var(--text)"><strong>单元目标：</strong>${escHtml(lesson.objective)}</div>` : ''}
    ${lesson.benchmark_ref ? `<div class="hint-gray"><strong>对标：</strong>${escHtml(lesson.benchmark_ref)}</div>` : ''}
    ${lesson.entry_check ? `<div class="hint-gray"><strong>前置自测：</strong>${escHtml(lesson.entry_check.prompt || '')}</div>` : ''}
    ${(lesson.sources || []).length ? `<div class="hint-gray"><strong>来源：</strong>${lesson.sources.map(x => escHtml([x.citation, x.note].filter(Boolean).join('：'))).join('；')}</div>` : ''}
  </div>`;

  const stepIndex = steps.findIndex(s => s.id === stage0Step);
  const canGoPrev = stage0SubIdx > 0 || stepIndex > 0;
  const canGoNext = stage0SubIdx + 1 < curItemsLen || stepIndex + 1 < steps.length;

  area.innerHTML = `
    <div class="gk-hero" style="padding:1rem 1.25rem">
      <div class="gk-hero-info" style="gap:4px">
        <div class="row" style="gap:8px">
          <button type="button" class="btn btn-sm btn-ghost" id="s0-back-catalog" style="border-color:var(--border)">← 目录</button>
          <span class="pill pill-accent">${escHtml(activeId)}</span>
          <span class="gk-hero-title" style="font-size:1.08rem">${escHtml(lesson.title || '')}</span>
          ${lesson.estimated_minutes ? `<span class="hint-gray">约 ${lesson.estimated_minutes}m</span>` : ''}
        </div>
      </div>
      <div class="gk-hero-actions">
        <button type="button" class="btn btn-sm btn-ghost" id="s0-toggle-info" aria-controls="s0-unit-info" style="border-color:var(--border)">单元详情</button>
        <button type="button" class="btn btn-sm" id="s0-prev-unit" ${prevUnitId ? '' : 'disabled'} title="上一单元">‹</button>
        <button type="button" class="btn btn-sm" id="s0-next-unit" ${(!nextUnitId || nextUnitLocked) ? 'disabled' : ''} title="下一单元">›</button>
      </div>
    </div>
    ${infoPanel}
    <div class="row" style="justify-content:space-between;align-items:center;gap:10px">
      <div class="tabs">
        ${steps.map(s => `<button type="button" class="tab ${s.id === stage0Step ? 'active' : ''}" data-s0-step="${s.id}">${s.label}${s.count > 1 ? ` <span style="opacity:0.75;font-size:11.5px;margin-left:2px">${s.count}</span>` : ''}</button>`).join('')}
      </div>
      <span class="hint-gray">${stepObj.label}${curItemsLen > 1 ? ` · 第 ${stage0SubIdx + 1} / ${curItemsLen} 页` : ''}</span>
    </div>
    ${bodyHtml}
    <div class="gk-ctrl-bar" style="padding:10px 14px;background:var(--bg-card)">
      <button type="button" class="btn btn-sm" id="s0-prev-page" ${canGoPrev ? '' : 'disabled'}>← 上一页</button>
      <span class="hint-gray">${stepObj.label}${curItemsLen > 1 ? ` · ${stage0SubIdx + 1} / ${curItemsLen}` : ''}</span>
      ${canGoNext
        ? '<button type="button" class="btn btn-sm btn-primary" id="s0-next-page">下一页 →</button>'
        : (nextUnitId && !nextUnitLocked
            ? `<button type="button" class="btn btn-sm btn-primary" id="s0-go-next-unit">下一单元（${escHtml(nextUnitId)}）→</button>`
            : '<button type="button" class="btn btn-sm" id="s0-finish-unit">返回目录</button>')}
    </div>`;

  // ---- 绑定导航与翻页事件 ----
  const goBackCatalog = () => { _s0CaptureDrafts(area); _s0StopLabTimers(); stage0Lab.recording = false; stage0View = 'catalog'; renderMain(); };
  document.getElementById('s0-back-catalog').onclick = goBackCatalog;
  if (document.getElementById('s0-finish-unit')) document.getElementById('s0-finish-unit').onclick = goBackCatalog;
  _s0BindUnitInfo(document.getElementById('s0-toggle-info'), document.getElementById('s0-unit-info'));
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
  bindPerformanceReview(area, stage0Lab.review);
  const speechRoot = area.querySelector('.eng-player');
  if (speechRoot && speechMedia?.type === 'tts') {
    const payload = speechMedia.payload;
    bindEnglishPlayers([{root:speechRoot, text:payload.text, hidden:!!payload.hide_text,
      material:area.querySelector('[data-speech-material]')}], courseId + '/' + activeId);
  }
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
        stage0Lab.lastResultHtml = '';
        stage0Lab.review = null;
        stage0Lab.recordingBpm = Math.round(Math.max(40, Number(task.auto_check.params?.bpm || 60)) * stage0Lab.bpmRatio);
        stage0Lab.events = [];
        stage0Lab.playedMidis = [];
        stage0Lab.rhythmTaps = [];
        stage0Lab.rhythmDurs = [];
        stage0Lab.rhythmDownMap = {};
        if (labEngine === 'midi_take' && stage0Lab.metroOn) {
          const bpm = stage0Lab.recordingBpm;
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
        finishStage0Take(task);
        if (labEngine === 'midi_take') {
          const res = await postAction({
            type: 'stage0_auto_check', course: courseId, unit_id: activeId, task_id: task.id,
            answer: '', recorded_events: stage0Lab.events,
          });
          if (stage0Lab.taskId === task.id && stage0Lab.activeCourseId === courseId && stage0Lab.activeUnitId === activeId) {
            stage0Lab.lastResultHtml = _s0FormatCheckResult(res);
          }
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
    stage0Lab.events = []; stage0Lab.playedMidis = []; stage0Lab.rhythmTaps = []; stage0Lab.rhythmDurs = []; stage0Lab.rhythmDownMap = {};
    stage0Lab.lastResultHtml = ''; stage0Lab.review = null;
    _s0CaptureDrafts(area); renderMain();
  };
  const labSubmitBtn = document.getElementById('s0-lab-submit');
  if (labSubmitBtn) labSubmitBtn.onclick = async () => {
    const task = stage0Lab.activeTask;
    if (!task) return;
    _s0StopLabTimers(); stage0Lab.recording = false;
    finishStage0Take(task);
    const eng = labSubmitBtn.getAttribute('data-lab-engine');
    const body = {type: 'stage0_auto_check', course: courseId, unit_id: activeId, task_id: task.id, answer: ''};
    if (eng === 'melody_playback') body.played_midis = stage0Lab.playedMidis;
    if (eng === 'rhythm_tap') { body.tapped_ms = stage0Lab.rhythmTaps; body.tapped_durs_ms = stage0Lab.rhythmDurs; }
    const res = await postAction(body);
    if (stage0Lab.taskId === task.id && stage0Lab.activeCourseId === courseId && stage0Lab.activeUnitId === activeId) {
      stage0Lab.lastResultHtml = _s0FormatCheckResult(res);
    }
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
