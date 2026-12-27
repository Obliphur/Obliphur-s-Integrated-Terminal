# -*- coding: utf-8 -*-
"""长期课程钢琴 WebAudio 合成、后端通信、路由与音乐主页视图。"""

JS_APP_SHELL = r"""const WHITE_NOTES = [48,50,52,53,55,57,59, 60,62,64,65,67,69,71, 72,74,76,77,79];
const BLACK_NOTES = [
  {midi:49, afterIdx:0}, {midi:51, afterIdx:1}, {midi:54, afterIdx:3}, {midi:56, afterIdx:4}, {midi:58, afterIdx:5},
  {midi:61, afterIdx:7}, {midi:63, afterIdx:8}, {midi:66, afterIdx:10}, {midi:68, afterIdx:11}, {midi:70, afterIdx:12},
  {midi:73, afterIdx:14}, {midi:75, afterIdx:15}, {midi:78, afterIdx:17}
];
const NOTE_LABELS = ['C','C#','D','Eb','E','F','F#','G','Ab','A','Bb','B'];
function midiName(m) { return NOTE_LABELS[m % 12] + (Math.floor(m / 12) - 1); }

function ensureAudio() {
  if (!audioCtx) audioCtx = new (window.AudioContext || window.webkitAudioContext)();
  if (!pianoOutput) {
    pianoOutput = audioCtx.createGain();
    pianoOutput.gain.value = pianoMuted ? 0 : 1;
    pianoOutput.connect(audioCtx.destination);
  }
  if (audioCtx.state === 'suspended') audioCtx.resume();
  return audioCtx;
}

function nearestSampleMidi(midi) {
  const ps = state && state.piano_samples;
  const avail = (ps && Array.isArray(ps.sample_midis) && ps.sample_midis.length) ? ps.sample_midis : [];
  if (!avail.length) return null;
  let best = avail[0];
  let bestDiff = Math.abs(midi - best);
  for (let i = 1; i < avail.length; i++) {
    const d = Math.abs(midi - avail[i]);
    if (d < bestDiff) { best = avail[i]; bestDiff = d; }
  }
  return best;
}

function loadPianoSample(sampleMidi) {
  if (pianoSampleCache.has(sampleMidi)) return Promise.resolve(pianoSampleCache.get(sampleMidi));
  if (pianoSampleLoading.has(sampleMidi)) return pianoSampleLoading.get(sampleMidi);
  const p = fetch('/piano/' + sampleMidi + '.mp3?token=' + encodeURIComponent(TOKEN))
    .then(r => { if (!r.ok) throw new Error('missing'); return r.arrayBuffer(); })
    .then(buf => ensureAudio().decodeAudioData(buf))
    .then(audioBuf => { pianoSampleCache.set(sampleMidi, audioBuf); return audioBuf; })
    .catch(() => null)
    .finally(() => pianoSampleLoading.delete(sampleMidi));
  pianoSampleLoading.set(sampleMidi, p);
  return p;
}

function preloadPianoSamples() {
  const ps = state && state.piano_samples;
  if (!ps || !ps.sample_midis || !ps.sample_midis.length) return;
  ps.sample_midis.forEach(m => {
    if (m >= 45 && m <= 84 && !pianoSampleCache.has(m)) loadPianoSample(m);
  });
}

function _playSynthPiano(midi, startTime, durSec, vel) {
  const ctx = ensureAudio();
  const freq = 440 * Math.pow(2, (midi - 69) / 12);
  const master = ctx.createGain();
  const filter = ctx.createBiquadFilter();
  filter.type = 'lowpass';
  filter.frequency.setValueAtTime(Math.min(11000, freq * (4.5 + vel * 5.0)), startTime);
  filter.frequency.exponentialRampToValueAtTime(Math.max(420, freq * 1.8), startTime + Math.max(0.4, durSec || 1.2));
  filter.Q.value = 0.8;

  const amp = 0.28 * Math.max(0.18, Math.min(1.0, vel));
  master.gain.setValueAtTime(0.0001, startTime);
  master.gain.linearRampToValueAtTime(amp, startTime + 0.006);
  const tail = durSec > 0 ? Math.max(0.22, durSec) : null;
  if (tail !== null) master.gain.exponentialRampToValueAtTime(0.0008, startTime + tail);

  filter.connect(master);
  master.connect(pianoOutput);

  // 多泛音钢琴弦组 + 微失谐泛音，比单三角波更接近真实钢琴音色
  const partials = [
    {ratio: 1, type: 'triangle', gain: 1.0, detune: 0},
    {ratio: 2, type: 'sine', gain: 0.45, detune: 1.2},
    {ratio: 3, type: 'sine', gain: 0.22, detune: -1.5},
    {ratio: 4, type: 'sine', gain: 0.11, detune: 2.0},
    {ratio: 5, type: 'sine', gain: 0.05, detune: -2.0},
  ];
  const oscs = [];
  partials.forEach(p => {
    if (freq * p.ratio > 14000) return;
    const osc = ctx.createOscillator();
    const g = ctx.createGain();
    osc.type = p.type;
    osc.frequency.setValueAtTime(freq * p.ratio, startTime);
    osc.detune.setValueAtTime(p.detune, startTime);
    g.gain.setValueAtTime(p.gain, startTime);
    osc.connect(g);
    g.connect(filter);
    osc.start(startTime);
    if (tail !== null) osc.stop(startTime + tail + 0.05);
    oscs.push(osc);
  });
  return {
    stop(releaseTime) {
      try {
        const t = Math.max(ctx.currentTime, releaseTime || ctx.currentTime);
        master.gain.cancelScheduledValues(t);
        master.gain.setValueAtTime(Math.max(0.0008, master.gain.value || amp * 0.4), t);
        master.gain.exponentialRampToValueAtTime(0.0001, t + 0.22);
        oscs.forEach(o => { try { o.stop(t + 0.25); } catch (_) {} });
      } catch (_) {}
    }
  };
}

function _playSamplePiano(midi, sampleBuf, sampleMidi, startTime, durSec, vel) {
  const ctx = ensureAudio();
  const src = ctx.createBufferSource();
  src.buffer = sampleBuf;
  src.playbackRate.setValueAtTime(Math.pow(2, (midi - sampleMidi) / 12), startTime);
  const gain = ctx.createGain();
  const amp = 0.85 * Math.max(0.18, Math.min(1.0, vel));
  gain.gain.setValueAtTime(amp, startTime);
  if (durSec > 0) {
    gain.gain.setValueAtTime(amp, startTime + Math.max(0.08, durSec * 0.85));
    gain.gain.exponentialRampToValueAtTime(0.0008, startTime + Math.max(0.18, durSec + 0.22));
  }
  src.connect(gain);
  gain.connect(pianoOutput);
  src.start(startTime);
  if (durSec > 0) src.stop(startTime + Math.max(0.22, durSec + 0.26));
  return {
    stop(releaseTime) {
      try {
        const t = Math.max(ctx.currentTime, releaseTime || ctx.currentTime);
        gain.gain.cancelScheduledValues(t);
        gain.gain.setValueAtTime(Math.max(0.0008, gain.gain.value || amp), t);
        gain.gain.exponentialRampToValueAtTime(0.0001, t + 0.22);
        src.stop(t + 0.25);
      } catch (_) {}
    }
  };
}

function pianoNoteOn(midi, velocity = 0.8) {
  if (pianoMuted) return;
  try {
    pianoNoteOff(midi);
    const ctx = ensureAudio();
    const t0 = ctx.currentTime;
    const vel = Math.max(0.15, Math.min(1.0, velocity > 1 ? velocity / 127 : velocity));
    const sm = nearestSampleMidi(midi);
    if (sm !== null && pianoSampleCache.has(sm)) {
      const voice = _playSamplePiano(midi, pianoSampleCache.get(sm), sm, t0, 0, vel);
      activeVoices.set(midi, voice);
      return;
    }
    if (sm !== null) loadPianoSample(sm);
    const voice = _playSynthPiano(midi, t0, 0, vel);
    activeVoices.set(midi, voice);
  } catch (_) {}
}

function pianoNoteOff(midi) {
  const voice = activeVoices.get(midi);
  if (!voice) return;
  activeVoices.delete(midi);
  try { voice.stop(); } catch (_) {}
}

function playTone(midi, durSec = 0.45, delaySec = 0, velocity = 0.78) {
  if (pianoMuted) return;
  try {
    const ctx = ensureAudio();
    const t0 = ctx.currentTime + delaySec;
    const vel = Math.max(0.15, Math.min(1.0, velocity > 1 ? velocity / 127 : velocity));
    const sm = nearestSampleMidi(midi);
    if (sm !== null && pianoSampleCache.has(sm)) {
      _playSamplePiano(midi, pianoSampleCache.get(sm), sm, t0, Math.max(0.12, durSec), vel);
      return;
    }
    if (sm !== null) {
      loadPianoSample(sm);
    }
    _playSynthPiano(midi, t0, Math.max(0.12, durSec), vel);
  } catch (_) {}
}
function playClick(accent = false, delaySec = 0) {
  try {
    const ctx = ensureAudio();
    const t0 = ctx.currentTime + delaySec;
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = 'sine';
    osc.frequency.setValueAtTime(accent ? 1200 : 840, t0);
    gain.gain.setValueAtTime(0.2, t0);
    gain.gain.exponentialRampToValueAtTime(0.001, t0 + 0.05);
    osc.connect(gain); gain.connect(ctx.destination);
    osc.start(t0); osc.stop(t0 + 0.06);
  } catch (_) {}
}

const formDrafts = Object.create(null);
const _DRAFT_SKIP_TYPES = new Set(['file', 'checkbox', 'radio', 'range', 'hidden', 'button', 'submit', 'reset', 'color', 'image']);
// 这些输入框已由 practiceDrafts / chnDrafts 按题号或篇目隔离管理，不进全局 formDrafts 以免串台覆盖。
const _MANAGED_DRAFT_IDS = new Set([
  'gkeAnswerInput', 'bioAnswerInput', 'chemAnswerInput',
  'chnAnsInput', 'chnProcInput', 'physAnsInput', 'physProcInput',
  'oepAnsInput', 'oepProcInput', 'chnClassicChatInput',
]);
function _draftKeyFor(el) {
  if (!el || !el.tagName) return '';
  const tag = el.tagName.toUpperCase();
  if (tag !== 'TEXTAREA' && tag !== 'INPUT') return '';
  if (tag === 'INPUT' && _DRAFT_SKIP_TYPES.has(String(el.type || 'text').toLowerCase())) return '';
  if (el.id && _MANAGED_DRAFT_IDS.has(el.id)) return '';
  return el.getAttribute('data-draft-key') || el.id || '';
}
function clearFormDrafts(keys) {
  const list = Array.isArray(keys) ? keys : [keys];
  for (const k of list) {
    if (k) delete formDrafts[k];
  }
}
function restoreFormDrafts(area) {
  if (!area || workspace || immersiveMode) return;
  area.querySelectorAll('textarea, input').forEach(el => {
    const key = _draftKeyFor(el);
    if (!key || !Object.prototype.hasOwnProperty.call(formDrafts, key)) return;
    if (el.value !== formDrafts[key]) el.value = formDrafts[key];
  });
}
const _ACTION_DRAFT_KEYS = {
  ext_add_problem: ['extTitleInput', 'extContentInput'],
  ext_ask_problem: ['extAskInput'],
  eng_add_expression: ['engNewPhrase', 'engNewNote'],
  eng_save_expression: ['engNewPhrase', 'engNewNote'],
  lit_add_book: ['litNewTitle', 'litNewAuthor', 'litNewChapter'],
  chn_classic_ask: ['chnClassicChatInput'],
  teacher_ask: ['teacherInput'],
};
function _clearDraftsForAction(type) {
  if (!type) return;
  if (_ACTION_DRAFT_KEYS[type]) clearFormDrafts(_ACTION_DRAFT_KEYS[type]);
  if (/_(submit_exercise|submit_answer|grade_exercise|grade_answer|submit_attempt)$/.test(type) || type === 'training_submit_answer') {
    clearFormDrafts(['gkeAnswerInput', 'bioAnswerInput', 'chemAnswerInput', 'chnAnsInput', 'chnProcInput', 'physAnsInput', 'physProcInput', 'oepAnsInput', 'oepProcInput']);
  }
}

// 试学每轮共用一个提交 ID；新工作台或新修订版即使答案相同，也应另记一轮。
function postPracticeResult(w, body) {
  if (state.stage0_trial_only || body.record === false) {
    if (!w.practiceRoundId) w.practiceRoundId = globalThis.crypto?.randomUUID?.() ||
      (Date.now().toString(36) + '-' + Math.random().toString(36).slice(2));
    body.request_id = w.practiceRoundId + '-' + (w.revisionCount || 0);
  }
  return postAction(body);
}

const _actionInFlight = new Map();
function _actionDedupeKey(body) {
  const b = body || {};
  const type = String(b.type || '');
  const hasLarge = !!(
    b.image_data_url || b.prev_image_data_url || b.data_url || b.bytes_b64 ||
    (Array.isArray(b.image) && b.image.length) ||
    (typeof b.image === 'string' && b.image.length > 512) ||
    (Array.isArray(b.images) && b.images.length) ||
    (Array.isArray(b.image_refs) && b.image_refs.length) ||
    (b.resume && Array.isArray(b.resume.draft_images) && b.resume.draft_images.length)
  );
  if (!hasLarge) {
    try { return JSON.stringify(b); } catch (_) { return type; }
  }
  const imgs = [];
  if (Array.isArray(b.image_refs)) {
    b.image_refs.forEach(r => imgs.push(typeof r === 'string' ? r : String((r && (r.sha256 || r.id)) || '')));
  }
  if (Array.isArray(b.images)) {
    b.images.forEach(x => imgs.push(typeof x === 'string' ? ('len:' + x.length + ':' + x.slice(-16)) : String((x && (x.sha256 || x.id)) || '')));
  }
  if (Array.isArray(b.image)) {
    b.image.forEach(x => imgs.push(typeof x === 'string' ? ('len:' + x.length + ':' + x.slice(-16)) : String((x && (x.sha256 || x.id)) || '')));
  } else if (typeof b.image === 'string' && b.image) {
    imgs.push('len:' + b.image.length + ':' + b.image.slice(-16));
  }
  if (typeof b.image_data_url === 'string' && b.image_data_url) {
    imgs.push('idu:' + b.image_data_url.length + ':' + b.image_data_url.slice(-16));
  }
  if (typeof b.data_url === 'string' && b.data_url) {
    imgs.push('du:' + b.data_url.length + ':' + b.data_url.slice(-16));
  }
  if (typeof b.bytes_b64 === 'string' && b.bytes_b64) {
    imgs.push('b64:' + b.bytes_b64.length + ':' + b.bytes_b64.slice(-16));
  }
  imgs.sort();
  const txt = String(b.prompt || b.answer || b.user_answer || b.process || b.confirmed_transcription || '');
  return [
    type,
    String(b.subject || b.course || ''),
    String(b.module_id || b.unit || ''),
    String(b.exercise_id || b.lesson_id || ''),
    imgs.join(','),
    't' + txt.length + ':' + txt.slice(0, 40),
  ].join('|');
}
async function postAction(payload, signal) {
  const body = payload || {};
  const single = /_generate_exercise$/.test(body.type || '') && body.question_prompt == null;
  if (single) body.question_prompt = questionPrompts.get(body.module_id) || '';
  const key = signal || _actionDedupeKey(body);
  if (_actionInFlight.has(key)) return _actionInFlight.get(key);
  const request = (async () => {
    try {
      const res = await fetch('/api/action?token=' + encodeURIComponent(TOKEN), {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(body), signal
      });
      const result = await res.json();
      if (single && result && result.ok) clearPrompt(body.module_id, body.question_prompt);
      if (result && result.ok && body.type) _clearDraftsForAction(body.type);
      return result || {ok: false, error: '返回数据为空'};
    } catch (err) {
      return {ok: false, error: (err && err.message) ? String(err.message) : '请求失败，请重试'};
    }
  })();
  _actionInFlight.set(key, request);
  try {
    return await request;
  } finally {
    if (_actionInFlight.get(key) === request) _actionInFlight.delete(key);
  }
}
function sendAction(type, payload) {
  return postAction(Object.assign({ type }, payload || {}));
}
let staticMeta = null;
async function ensureStaticMeta() {
  if (staticMeta) return staticMeta;
  try {
    const res = await fetch('/api/meta?token=' + encodeURIComponent(TOKEN));
    const j = await res.json();
    if (j && j.ok && j.meta) staticMeta = j.meta;
  } catch (_) {}
  return staticMeta || {};
}
let _fetchStateSeq = 0;
async function fetchState(opts) {
  const seq = ++_fetchStateSeq;
  try {
    const [meta, res] = await Promise.all([
      ensureStaticMeta(),
      fetch('/api/state?token=' + encodeURIComponent(TOKEN)),
    ]);
    const j = await res.json();
    if (seq !== _fetchStateSeq) return;
    if (j && j.ok) {
      state = Object.assign({}, meta || {}, j.state || {});
      applyTheme(state.theme || {});
      renderTopMidi();
      // 沉浸模式或用户正在输入框打字时（由后台 SSE 触发的刷新）不要整页重建 DOM，否则会吞掉草稿和焦点
      const ae = document.activeElement;
      const typingInForm = !!(opts && opts.fromSse && ae && (ae.tagName === 'TEXTAREA' || ae.tagName === 'INPUT') && ae.closest && ae.closest('#mainArea, #teacherOverlay'));
      if (!workspace && !immersiveMode && !typingInForm) {
        renderMain();
      } else if (immersiveMode && immersiveMode.kind === 'practice') {
        const subObj = state && state[immersiveMode.subject];
        const srvMod = subObj && (subObj.selected_module || subObj.active_module_id);
        const srvEx = practiceCurrent(subObj);
        const localEx = immersiveMode.currentExercise;
        const sameEx = !!(srvEx && localEx?.id && srvEx.id === localEx.id);
        let needRender = false;
        if (sameEx && srvEx.teacher_confirmed && !immersiveMode.teacherConfirmed) {
          immersiveMode.teacherConfirmed = true;
          localEx.teacher_confirmed = true;
          needRender = true;
        }
        if (!immersiveMode.detached && !immersiveMode.genBusy && (!immersiveMode.trainingSession || sameEx) &&
            subObj && Array.isArray(subObj.exercise_queue)) {
          const oldLen = Array.isArray(immersiveMode.queue) ? immersiveMode.queue.length : 0;
          if (subObj.exercise_queue.length !== oldLen && srvMod === immersiveMode.moduleId) {
            immersiveMode.queue = subObj.exercise_queue.slice();
            needRender = true;
          }
        }
        if (needRender) renderImmersiveOverlay();
      }
    }
  } catch (_) {}
}
function _hexLum(hex) {
  const m = /^#?([0-9a-f]{6})$/i.exec(String(hex || '').trim());
  if (!m) return 1;
  const n = parseInt(m[1], 16);
  const r = (n >> 16) & 255, g = (n >> 8) & 255, b = n & 255;
  return (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255;
}
function applyTheme(t) {
  if (!t || !t.bg) return;
  const root = document.documentElement;
  const isDark = (typeof t.dark === 'boolean') ? t.dark : (_hexLum(t.bg) < 0.42);
  const themeName = String(t.name || '').toLowerCase();
  const isUrban = themeName === 'urban_will' || (isDark && t.seamless && _hexLum(t.bg) < 0.03);
  root.dataset.theme = isDark ? 'dark' : 'light';
  root.dataset.themeName = themeName;
  root.dataset.pixel = (t.pixel || isUrban) ? '1' : '0';
  function finishSerene() {
    if (!themeName.startsWith('serene')) return;
    const wash = 'var(--wash)';
    const vars = {
      'bg-sub': t.bg, 'bg-hover': wash, 'bg-prompt': wash, 'bg-reply': t.bg_card,
      'bg-badge': wash, 'bg-pill': wash, 'bg-pill-accent': wash,
      'border': t.border, 'border-strong': 'var(--edge)',
      'btn-bg': t.bg_card, 'btn-fg': t.accent, 'btn-border': 'var(--edge)',
      'btn-primary-bg': t.accent, 'btn-primary-fg': t.on_accent_fill,
      'btn-primary-border': t.accent, 'btn-primary-hover': t.accent_hover,
      'header-bg': t.bg_card, 'header-fg': t.text_strong, 'header-divider': t.border,
      'header-btn-bg': t.bg, 'header-btn-hover': wash, 'header-btn-border': t.border,
      'nav-active-fg': t.accent, 'nav-code-fg': t.text_dim, 'pill-fg': t.text,
      'pill-border': t.border, 'math-fg': t.text_strong, 'math-bg': wash,
      'node-idle': t.text_dim, 'node-done-bg': t.success,
      'node-done-fg': isDark ? t.bg : t.bg_card,
    };
    for (const [key,value] of Object.entries(vars)) root.style.setProperty('--'+key,value);
  }
  if (!isDark) {
    // 浅色模式保留暖纸深森绿基调，并温和同步主背景/卡片/边框变量
    root.style.setProperty('--bg', t.bg || '#f5f4ed');
    root.style.setProperty('--bg-card', t.bg_card || '#fffef9');
    root.style.setProperty('--bg-sub', '#f7f7f1');
    root.style.setProperty('--bg-hover', '#e3eadc');
    root.style.setProperty('--bg-prompt', '#eff2e9');
    root.style.setProperty('--bg-reply', '#f7f6ef');
    root.style.setProperty('--bg-badge', '#eff0e9');
    root.style.setProperty('--bg-pill', '#e3eadc');
    root.style.setProperty('--bg-pill-accent', '#e3eadc');
    root.style.setProperty('--border', t.border || '#d8ded0');
    root.style.setProperty('--border-strong', '#829384');
    root.style.setProperty('--text', t.text || '#1f302b');
    root.style.setProperty('--text-dim', t.text_dim || '#526459');
    root.style.setProperty('--text-strong', t.text_strong || t.text || '#1f302b');
    root.style.setProperty('--accent', t.accent || '#365344');
    root.style.setProperty('--accent-fill', t.accent_fill || '#243d33');
    root.style.setProperty('--on-accent-fill', t.on_accent_fill || '#fffdf3');
    root.style.setProperty('--btn-bg', t.bg_card || '#fffef9');
    root.style.setProperty('--btn-fg', '#365344');
    root.style.setProperty('--btn-border', '#365344');
    root.style.setProperty('--btn-primary-bg', '#365344');
    root.style.setProperty('--btn-primary-fg', '#fffdf3');
    root.style.setProperty('--btn-primary-border', '#365344');
    root.style.setProperty('--btn-primary-hover', '#243d33');
    root.style.setProperty('--header-bg', t.accent_fill || '#243d33');
    root.style.setProperty('--header-fg', t.on_accent_fill || '#fffdf3');
    root.style.setProperty('--header-divider', '#b6ccae');
    root.style.setProperty('--header-btn-bg', 'rgba(255,253,243,0.12)');
    root.style.setProperty('--header-btn-hover', 'rgba(255,253,243,0.22)');
    root.style.setProperty('--header-btn-border', 'rgba(255,253,243,0.38)');
    root.style.setProperty('--nav-active-fg', '#243d33');
    root.style.setProperty('--nav-code-fg', '#4d6254');
    root.style.setProperty('--pill-fg', '#243d33');
    root.style.setProperty('--pill-border', '#c7d5c0');
    root.style.setProperty('--math-fg', '#1b362b');
    root.style.setProperty('--math-bg', '#eff2e9');
    root.style.setProperty('--ok', '#294c34');
    root.style.setProperty('--ok-bg', '#dcebdd');
    root.style.setProperty('--ok-border', '#9ec5a3');
    root.style.setProperty('--warn', '#72531c');
    root.style.setProperty('--warn-bg', '#f5ead2');
    root.style.setProperty('--err', '#882d21');
    root.style.setProperty('--err-bg', '#f8e4dc');
    root.style.setProperty('--err-border', '#e6baa8');
    root.style.setProperty('--node-idle', '#94a398');
    root.style.setProperty('--node-done-bg', '#2e7d4b');
    root.style.setProperty('--node-done-fg', '#fffdf3');
    finishSerene();
    return;
  }
  // 深色模式（含「都市之意」全黑无缝主题）：确保卡片、按钮、对话气泡、公式与边框全部具备清晰对比度
  const sameCard = String(t.bg_card || '').toLowerCase() === String(t.bg || '').toLowerCase();
  const darkBorderLow = _hexLum(t.border) < 0.06 || String(t.border || '').toLowerCase() === String(t.bg || '').toLowerCase();
  const accent = t.accent || (isUrban ? '#A5F3FF' : '#68b684');
  const accentFill = t.accent_fill || (isUrban ? '#062226' : accent);
  const onAccentFill = t.on_accent_fill || (isUrban ? '#A5F3FF' : (t.on_accent || '#ffffff'));
  const cardBg = (sameCard && isUrban) ? '#061113' : (sameCard ? '#161b20' : (t.bg_card || '#1c2127'));
  const subBg = isUrban ? '#0a191c' : '#222422';
  const hoverBg = isUrban ? '#0e282c' : 'rgba(255,255,255,0.09)';
  const borderCol = darkBorderLow ? (isUrban ? '#193b40' : '#3a4048') : (t.border || '#2e3742');
  const borderStrong = isUrban ? '#2d6870' : (t.text_dim || '#6c7a89');
  const textCol = t.text || '#E8F7F6';
  const dimCol = isUrban ? '#86ABA7' : (t.text_dim || '#a3a199');
  const okCol = t.success || '#7EE0B8';
  const warnCol = t.warn || '#E7C082';
  const errCol = t.danger || '#FF7A8C';

  root.style.setProperty('--bg', t.bg);
  root.style.setProperty('--bg-card', cardBg);
  root.style.setProperty('--bg-sub', subBg);
  root.style.setProperty('--bg-hover', hoverBg);
  root.style.setProperty('--bg-prompt', isUrban ? '#081d21' : '#2a2a28');
  root.style.setProperty('--bg-reply', isUrban ? '#071518' : '#252523');
  root.style.setProperty('--bg-badge', isUrban ? '#0b2226' : '#363633');
  root.style.setProperty('--bg-pill', isUrban ? '#0a2226' : '#363633');
  root.style.setProperty('--bg-pill-accent', isUrban ? '#0d2c31' : '#3d332d');
  root.style.setProperty('--border', borderCol);
  root.style.setProperty('--border-strong', borderStrong);
  root.style.setProperty('--text', textCol);
  root.style.setProperty('--text-dim', dimCol);
  root.style.setProperty('--text-strong', t.text_strong || '#FFFFFF');
  root.style.setProperty('--accent', accent);
  root.style.setProperty('--accent-fill', accentFill);
  root.style.setProperty('--on-accent-fill', onAccentFill);
  root.style.setProperty('--btn-bg', cardBg);
  root.style.setProperty('--btn-fg', isUrban ? accent : textCol);
  root.style.setProperty('--btn-border', borderStrong);
  root.style.setProperty('--btn-primary-bg', accentFill);
  root.style.setProperty('--btn-primary-fg', onAccentFill);
  root.style.setProperty('--btn-primary-border', accent);
  root.style.setProperty('--btn-primary-hover', t.accent_fill_hover || (isUrban ? '#0d353b' : (t.accent_hover || accentFill)));
  root.style.setProperty('--header-bg', isUrban ? '#04171a' : '#1d1d1b');
  root.style.setProperty('--header-fg', isUrban ? accent : textCol);
  root.style.setProperty('--header-divider', dimCol);
  root.style.setProperty('--header-btn-bg', isUrban ? 'rgba(165,243,255,0.08)' : 'rgba(255,255,255,0.08)');
  root.style.setProperty('--header-btn-hover', isUrban ? 'rgba(165,243,255,0.18)' : 'rgba(255,255,255,0.16)');
  root.style.setProperty('--header-btn-border', isUrban ? 'rgba(165,243,255,0.38)' : 'rgba(255,255,255,0.28)');
  root.style.setProperty('--nav-active-fg', isUrban ? accent : textCol);
  root.style.setProperty('--nav-code-fg', isUrban ? accent : dimCol);
  root.style.setProperty('--pill-fg', isUrban ? accent : textCol);
  root.style.setProperty('--pill-border', borderStrong);
  root.style.setProperty('--math-fg', isUrban ? accent : textCol);
  root.style.setProperty('--math-bg', subBg);
  root.style.setProperty('--ok', okCol);
  root.style.setProperty('--ok-bg', isUrban ? 'rgba(126,224,184,0.14)' : 'rgba(143,180,122,0.18)');
  root.style.setProperty('--ok-border', isUrban ? 'rgba(126,224,184,0.42)' : 'rgba(143,180,122,0.45)');
  root.style.setProperty('--warn', warnCol);
  root.style.setProperty('--warn-bg', 'rgba(231,192,130,0.15)');
  root.style.setProperty('--err', errCol);
  root.style.setProperty('--err-bg', isUrban ? 'rgba(255,92,114,0.16)' : 'rgba(229,112,94,0.18)');
  root.style.setProperty('--err-border', isUrban ? 'rgba(255,122,140,0.45)' : 'rgba(229,112,94,0.48)');
  root.style.setProperty('--node-idle', dimCol);
  root.style.setProperty('--node-done-bg', okCol);
  root.style.setProperty('--node-done-fg', '#061412');
  finishSerene();
}

function renderSidebarNav() {
  if (!state) return;
  const ac = state.active_course || 'music';
  document.querySelectorAll('.sidebar .nav-item[data-view]').forEach(btn => {
    const v = btn.getAttribute('data-view');
    const isAct = (currentView === v);
    btn.classList.toggle('active', isAct);
    if (isAct && btn.closest('details')) btn.closest('details').open = true;
    if (isAct) btn.setAttribute('aria-current', 'page');
    else btn.removeAttribute('aria-current');
  });
  const list = $('courseNavList');
  if (!list) return;
  const catalog = state.courses_catalog || [];
  list.innerHTML = '';
  catalog.forEach(item => {
    if (!item.enabled) return;
    const btn = document.createElement('button');
    btn.className = 'nav-item' + (currentView === 'course' && ac === item.id ? ' active' : '');
    if (currentView === 'course' && ac === item.id) btn.setAttribute('aria-current', 'page');
    btn.innerHTML =
      '<span class="nav-code">' + esc(item.short_label || item.id.toUpperCase()) + '</span>' +
      '<span>' + esc(item.name) + '</span>';
    btn.onclick = async () => {
      stopPerfTimers();
      if (typeof stopEnglishAudio === 'function') stopEnglishAudio();
      workspace = null;
      currentView = 'course';
      const nextTab = (Boolean(state.stage0_trial_only) && ['music', 'literature', 'english'].includes(item.id)) ? 'stage0' : 'today';
      currentTab = nextTab;
      if (item.id !== ac) {
        await postAction({type: 'set_active_course', course: item.id});
      }
      await fetchState();
    };
    list.appendChild(btn);
  });
}

function renderTopMidi() {
  if (!state) return;
  renderSidebarNav();
  const ac = state.active_course || 'music';
  const catalog = state.courses_catalog || [];
  const activeDesc = catalog.find(x => x.id === ac);
  if ($('headerCourseLabel')) {
    const viewLabels = {
      report: '学习报告',
      style: '教师风格',
      models: '模型配置',
      modules: '课程管理',
    };
    $('headerCourseLabel').textContent = currentView === 'course'
      ? (activeDesc ? activeDesc.name : '长期课程')
      : (viewLabels[currentView] || '长期课程');
  }
  if ($('courseTopbar')) {
    $('courseTopbar').style.display = (currentView === 'course') ? 'flex' : 'none';
  }
  if ($('activeCourseTitle') && activeDesc) {
    $('activeCourseTitle').textContent = activeDesc.name;
  }
  const GAOKAO_SUBJS = ['oep', 'physics', 'chinese', 'chemistry', 'biology', 'gaokao_english'];
  const isGaokaoCourse = GAOKAO_SUBJS.includes(ac);
  const stage0TrialCourse = currentView === 'course' && Boolean(state.stage0_trial_only) && ['music', 'literature', 'english'].includes(ac);
  if (stage0TrialCourse && ['today', 'outline'].includes(currentTab)) currentTab = 'stage0';
  if (isGaokaoCourse) {
    const validGkTabs = ac === 'chinese'
      ? ['today', 'classical', 'practice', 'teacher', 'outline', 'archive', 'staged']
      : ['today', 'practice', 'teacher', 'outline', 'archive', 'staged'];
    if (!validGkTabs.includes(currentTab)) currentTab = 'today';
  } else {
    if (currentTab === 'practice' || currentTab === 'classical' || currentTab === 'staged') {
      currentTab = stage0TrialCourse ? 'stage0' : 'today';
    }
  }
  if ($('stageBadge')) $('stageBadge').hidden = currentView !== 'course';
  if ($('navTabs')) {
    $('navTabs').style.display = 'inline-flex';
    $('navTabs').querySelectorAll('.tab').forEach(b => {
      const tabId = b.dataset.tab;
      if (isGaokaoCourse) {
        b.hidden = (tabId === 'stage0') || (tabId === 'classical' && ac !== 'chinese');
      } else {
        b.hidden = (tabId === 'practice' || tabId === 'classical' || tabId === 'staged')
          || (stage0TrialCourse && ['today', 'outline'].includes(tabId));
      }
      b.classList.toggle('active', tabId === currentTab);
    });
  }
  document.querySelectorAll('#subjSwitch .subj-btn').forEach(b => {
    b.classList.toggle('active', b.getAttribute('data-course') === ac);
  });
  if ($('midiBar')) $('midiBar').style.display = (currentView === 'course' && ac === 'music') ? 'flex' : 'none';
  if ($('litBookBar')) $('litBookBar').style.display = (currentView === 'course' && ac === 'literature') ? 'flex' : 'none';
  if ($('engStatusBar')) $('engStatusBar').style.display = (currentView === 'course' && ac === 'english') ? 'flex' : 'none';
  if ($('gaokaoStatusBar')) $('gaokaoStatusBar').style.display = (currentView === 'course' && isGaokaoCourse) ? 'flex' : 'none';

  const gaokaoMeta = {
    oep: ['高考数学', 'M01'],
    physics: ['高考物理', 'P03'],
    chinese: ['高考语文', 'C03'],
    chemistry: ['高考化学', 'H01'],
    biology: ['高考生物', 'B01'],
    gaokao_english: ['高考英语', 'E01'],
  };
  if (gaokaoMeta[ac]) {
    const sub = state[ac] || {};
    const [lbl, defMod] = gaokaoMeta[ac];
    const modId = sub.selected_module || sub.active_module_id || defMod;
    const modObj = (sub.modules || []).find(m => m.id === modId);
    if ($('stageBadge')) $('stageBadge').textContent = lbl + ' · ' + modId;
    if ($('gaokaoActiveModPill')) {
      $('gaokaoActiveModPill').textContent = modObj ? (modObj.id + ' · ' + modObj.name) : modId;
    }
    return;
  }

  if (ac === 'literature') {
    const ls = state.lit_snapshot || {};
    if ($('stageBadge')) $('stageBadge').textContent = '文学素养 · Stage ' + (ls.stage || 0);
    const shelf = ls.bookshelf || [];
    const ab = shelf.find(b => b.id === ls.active_book_id) || shelf[0];
    if ($('litActiveBookPill')) {
      $('litActiveBookPill').textContent = ab ? ('📖 《' + ab.title + '》') : '📖 自选阅读（未添加书目）';
    }
    return;
  }

  if (ac === 'english') {
    const es = state.eng_snapshot || {};
    const stages = (state.eng_meta && state.eng_meta.stages) || [];
    const curSt = es.stage || 0;
    const stInfo = stages.find(s => s.stage === curSt) || {};
    if ($('stageBadge')) $('stageBadge').textContent = '英语素养 · Stage ' + curSt + (stInfo.cefr ? (' (' + stInfo.cefr + ')') : '');
    const pl = es.placement || {};
    if ($('engPlacementPill')) {
      $('engPlacementPill').textContent = pl.done ? ('摸底定级：Stage ' + pl.stage + ' · ' + pl.score + '分') : '尚未摸底定级';
    }
    return;
  }

  const snap = state.snapshot || {};
  if ($('stageBadge')) $('stageBadge').textContent = '音乐素养 · Stage ' + (snap.stage || 0);
  const ps = state.piano_samples || {};
  const psBtn = $('btnPianoSamples');
  if (psBtn) {
    if (ps.installed) {
      psBtn.textContent = '🎹 真钢琴音源已就绪';
      psBtn.classList.add('btn-ok');
      psBtn.disabled = false;
      preloadPianoSamples();
    } else if (ps.downloading) {
      psBtn.textContent = '⬇ 下载中 ' + (ps.progress || 0) + '%';
      psBtn.classList.remove('btn-ok');
      psBtn.disabled = true;
    } else {
      psBtn.textContent = ps.error ? '🎹 重试下载钢琴音源' : '🎹 下载真钢琴音源';
      psBtn.classList.remove('btn-ok');
      psBtn.disabled = false;
    }
  }
  const m = state.midi || {};
  $('midiDot').className = 'dot' + (m.connected ? ' on' : '');
  $('midiStatusText').textContent = m.connected ? ('MIDI 已连接: ' + (m.active_name || '')) : (m.error || 'MIDI 未连接（可用虚拟键盘）');
  const sel = $('midiSelect');
  const devs = m.devices || [];
  sel.innerHTML = '';
  if (!devs.length) {
    const opt = document.createElement('option');
    opt.value = ''; opt.textContent = '无可用 MIDI 设备';
    sel.appendChild(opt);
  } else {
    devs.forEach(d => {
      const opt = document.createElement('option');
      opt.value = d.key; opt.textContent = d.name;
      if (d.key === m.active_key) opt.selected = true;
      sel.appendChild(opt);
    });
  }
}

function gradeBadge(grade) {
  if (grade === 'excellent') return '<span class="badge badge-excellent">优秀</span>';
  if (grade === 'pass') return '<span class="badge badge-pass">合格</span>';
  return '<span class="badge badge-fail">未达标</span>';
}

function daysSince(iso) {
  if (!iso) return 0;
  const ms = Date.now() - Date.parse(iso);
  return isNaN(ms) ? 0 : Math.floor(ms / 86400000);
}

function scrollCourseToTop() {
  const main = $('mainArea');
  main.scrollTop = 0;
  main.parentElement.scrollTop = 0; // 窄屏与低窗口由外层内容列滚动
}

function goCourseTab(tabId) {
  stopPerfTimers();
  if (typeof stopEnglishAudio === 'function') stopEnglishAudio();
  workspace = null;
  currentView = 'course';
  currentTab = tabId || 'today';
  if (state && state.active_course === 'chinese') {
    if (currentTab === 'classical') chnMode = 'classical';
    else if (currentTab === 'practice') chnMode = 'module';
  }
  renderTopMidi();
  renderMain();
}

function renderMain() {
  if (!state) return;
  const area = $('mainArea');
  area.dataset.subject = currentView === 'course' ? state.active_course : '';
  const route = currentView === 'course' ? state.active_course + '/' + currentTab : currentView;
  if (area.dataset.route !== route) { scrollCourseToTop(); area.dataset.route = route; }
  _renderMainBody(area);
  if (engPlayback && !engPlayback.player.root.isConnected) stopEnglishAudio();
  restoreFormDrafts(area);
}

function _renderMainBody(area) {
  const teacherPane = $('teacherOverlay');
  if (teacherPane && (currentView !== 'course' || currentTab !== 'teacher' || workspace || immersiveMode)) {
    teacherPane.remove();
    document.querySelector('.app').inert = false;
    parent.postMessage({type:'course_focus', active:false}, '*');
  }
  if (currentView === 'report') { renderReportView(area); return; }
  if (currentView === 'style') { renderStyleView(area); return; }
  if (currentView === 'models') { renderModelsView(area); return; }
  if (currentView === 'modules') { renderModulesView(area); return; }
  if (currentView !== 'course') currentView = 'course';
  if (workspace) {
    if (workspace.mode === 'theory') renderTheoryWorkspace(area);
    else if (workspace.mode === 'literature') renderLitWorkspace(area);
    else if (workspace.mode === 'eng_placement') renderEngPlacementWorkspace(area);
    else if (workspace.mode === 'eng_drill') renderEngDrillWorkspace(area);
    else if (workspace.mode === 'eng_writing') renderEngWritingWorkspace(area);
    else renderPerfWorkspace(area);
    return;
  }
  const ac = state.active_course || 'music';
  if (immersiveMode) { renderImmersiveOverlay(); return; }
  const oldOv = document.getElementById('immersiveOverlayRoot');
  if (oldOv) {
    oldOv.remove();
    parent.postMessage({type:'course_focus', active:false}, '*');
  }
  const appEl = document.querySelector('.app');
  if (appEl && appEl.inert && !teacherPane) appEl.inert = false;
  if (currentTab === 'teacher') { renderTeacherView(area, ac); return; }
  if (currentTab === 'staged') { renderStagedQuestions(area, ac); return; }
  if (ac === 'oep') { renderScienceModuleView(area, ac); _bindBasicModeToggles(area); return; }
  if (ac === 'physics') { renderPhysicsModuleView(area); _bindBasicModeToggles(area); return; }
  if (ac === 'chinese') { renderChineseModuleView(area); _bindBasicModeToggles(area); return; }
  if (ac === 'chemistry') { renderChemistryModuleView(area); _bindBasicModeToggles(area); return; }
  if (ac === 'biology') { renderBiologyModuleView(area); _bindBasicModeToggles(area); return; }
  if (ac === 'gaokao_english') { renderGaokaoEnglishModuleView(area); _bindBasicModeToggles(area); return; }
  if (ac === 'literature') {
    if (currentTab === 'stage0') renderStage0Trial(area, 'literature');
    else if (currentTab === 'today') renderLitToday(area);
    else if (currentTab === 'outline') renderLitOutline(area);
    else renderLitArchive(area);
    return;
  }
  if (ac === 'english') {
    if (currentTab === 'stage0') renderStage0Trial(area, 'english');
    else if (currentTab === 'today') renderEngToday(area);
    else if (currentTab === 'outline') renderEngOutline(area);
    else renderEngArchive(area);
    return;
  }
  if (ac !== 'music') {
    renderCustomCourseView(area, ac);
    return;
  }
  if (currentTab === 'stage0') renderStage0Trial(area, 'music');
  else if (currentTab === 'today') renderToday(area);
  else if (currentTab === 'outline') renderOutline(area);
  else renderArchive(area);
}

function renderToday(area) {
  const snap = state.snapshot || {};
  const tracks = snap.tracks || {};
  const units = state.units || [];
  const tState = tracks.theory || {unlocked_units:['0.1'], unit_best_scores:{}};
  const pState = tracks.performance || {unlocked_units:['0.1'], unit_best_scores:{}};
  const tDays = daysSince(tState.last_practiced_at);
  const pDays = daysSince(pState.last_practiced_at);
  const tCur = tState.unlocked_units[tState.unlocked_units.length - 1] || '0.1';
  const pCur = pState.unlocked_units[pState.unlocked_units.length - 1] || '0.1';
  const todaySes = snap.today_sessions || [];
  const latestInsp = snap.latest_inspected;
  const weakItems = snap.weak_items || [];

  const stages = state.stages || [{stage:0, title:'Stage 0'}];
  const curStage = snap.stage || 0;
  const canExamCur = Boolean(snap.can_exam);
  const unitOpts = (unlocked, cur) => stages.map(st => {
    const sUnits = units.filter(u => (u.stage || 0) === st.stage);
    if (!sUnits.length) return '';
    const opts = sUnits.map(u => {
      const ok = unlocked.includes(u.id);
      return `<option value="${u.id}" ${u.id===cur?'selected':''} ${ok?'':'disabled'}>Unit ${u.id} · ${u.title}${ok?'':' (未解锁)'}</option>`;
    }).join('');
    return `<optgroup label="${st.title}">${opts}</optgroup>`;
  }).join('');
  const stageReps = (state.repertoire || []).filter(r => r.stage === curStage);
  const warmupFocus = latestInsp
    ? (latestInsp.top_weakness || '')
    : (weakItems.length ? (weakItems[0].prompt || '') : '按当前单元节奏稳步推进');

  area.innerHTML = `
    <div class="gk-hero">
      <div class="gk-hero-info">
        <div class="row" style="gap:8px">
          <span class="pill pill-accent">Stage ${curStage}</span>
          <span class="gk-hero-title">音乐课 · 今日练琴</span>
        </div>
        <div class="row" style="gap:8px">
          <span class="dim">乐理 Unit ${esc(tCur)} · 演奏 Unit ${esc(pCur)}</span>
          ${todaySes.length ? `<span class="pill">${todaySes.length} 课已完成</span>` : ''}
        </div>
      </div>
      <div class="gk-hero-actions">
        <button class="btn" id="btnStartExam" ${canExamCur ? '' : 'disabled'}>${canExamCur ? `Stage ${curStage} 结业大考` : `大考（需通过 ${curStage}.1–${curStage}.4）`}</button>
        <button class="btn btn-primary" id="btnOpenHandin" ${todaySes.length ? '' : 'disabled'}>今日交卷${todaySes.length ? ` (${todaySes.length})` : ''}</button>
      </div>
    </div>

    <div class="grid-2">
      <div class="card gk-action-card">
        <div class="card-hdr">
          <div class="card-title">🎼 乐理与练耳</div>
          <span class="pill">Unit ${esc(tCur)}</span>
        </div>
        <div class="dim">概念卡片 → 按音听辨 → 限时小测</div>
        ${tDays >= 4 ? `<div class="hint-gray">已 ${tDays} 天未练乐理</div>` : ''}
        <div class="gk-card-foot">
          <select class="select" id="selTheoryUnit" style="flex:1;min-width:140px">${unitOpts(tState.unlocked_units, tCur)}</select>
          <button class="btn btn-primary" id="btnStartTheory">开始练习</button>
        </div>
      </div>

      <div class="card gk-action-card">
        <div class="card-hdr">
          <div class="card-title">🎹 演奏与视奏</div>
          <span class="pill">Unit ${esc(pCur)}</span>
        </div>
        <div class="dim">热身 → 读谱视奏 → 控速乐段打磨</div>
        ${pDays >= 4 ? `<div class="hint-gray">已 ${pDays} 天未练演奏</div>` : ''}
        <div class="gk-card-foot">
          <select class="select" id="selPerfUnit" style="flex:1;min-width:140px">${unitOpts(pState.unlocked_units, pCur)}</select>
          <button class="btn btn-primary" id="btnStartPerf">开始练琴</button>
        </div>
      </div>
    </div>

    <div class="gk-notice-strip${todaySes.length ? ' is-due' : ''}">
      <div class="row" style="gap:8px;flex:1;min-width:220px">
        <strong>今日状态</strong>
        ${todaySes.length
          ? todaySes.map(s => `<span class="pill">${s.track==='theory'?'乐理':'演奏'} ${esc(s.unit)} · ${esc(s.score)}分 ${gradeBadge(s.grade)}</span>`).join('')
          : '<span class="dim">今日尚无已完成课次</span>'}
      </div>
      <span class="pill pill-accent">重点：${esc(warmupFocus)}</span>
    </div>

    ${(stageReps.length || latestInsp) ? `
      <details class="gk-details-inline">
        <summary>娱乐名曲（${stageReps.length}）与最近检验批注${latestInsp ? ` · ${esc(latestInsp.date || '')}` : ''}</summary>
        <div class="gk-details-body" style="gap:12px;padding-top:6px">
          ${latestInsp ? `
            <div class="gk-wb-item">
              <div class="row" style="gap:8px">
                <strong>最近检验批注</strong>
                <span class="dim">${esc(latestInsp.persona || '检验官')} · ${esc(latestInsp.date || '')}</span>
              </div>
              <div class="dim">${esc(latestInsp.inspection_reply || '')}</div>
            </div>
          ` : ''}
          ${stageReps.length ? `
            <div class="gk-mod-grid" style="grid-template-columns:repeat(auto-fill,minmax(min(100%,15rem),1fr))">
              ${stageReps.map(r => `
                <div class="gk-wb-item" style="justify-content:space-between">
                  <div class="row" style="justify-content:space-between;gap:6px">
                    <strong>${r.title_zh}</strong>
                    <span class="pill">${r.simplify_label || r.simplify}</span>
                  </div>
                  <div class="dim">${r.composer} · ${r.tips}</div>
                  <div class="row" style="justify-content:flex-end">
                    <button class="btn btn-sm btn-primary" onclick="startFunPiece('${r.id}', 1)">弹着玩</button>
                  </div>
                </div>
              `).join('')}
            </div>
          ` : ''}
        </div>
      </details>
    ` : ''}
  `;

  $('btnStartTheory').onclick = () => startTheory($('selTheoryUnit').value, 'lesson');
  $('btnStartPerf').onclick = () => startPerf($('selPerfUnit').value, 'lesson');
  $('btnStartExam').onclick = () => startPerf(`${curStage}.exam`, 'exam');
  $('btnOpenHandin').onclick = openHandinPreview;
}

function renderOutline(area) {
  const snap = state.snapshot || {};
  const stages = state.stages || [{stage:0, title:'Stage 0 · 启蒙坐标', summary:''}];
  const curStage = snap.stage || 0;
  if (outlineStage === null) outlineStage = curStage;
  const activeStageMeta = stages.find(s => s.stage === outlineStage) || stages[0];
  const tState = (snap.tracks || {}).theory || {unlocked_units:['0.1'], unit_best_scores:{}, exams_passed:[]};
  const pState = (snap.tracks || {}).performance || {unlocked_units:['0.1'], unit_best_scores:{}, exams_passed:[]};
  const units = (state.units || []).filter(u => (u.stage || 0) === outlineStage);
  const examMeta = (state.exams && state.exams[outlineStage]) || state.exam;
  const canExam = Boolean((snap.can_exam_by_stage || {})[String(outlineStage)]);
  const examPassed = (pState.exams_passed || []).includes(outlineStage);

  const stageTabs = `
    <div class="gk-ctrl-bar">
      <div class="tabs">
        ${stages.map(s => `
          <button type="button" class="tab ${s.stage===outlineStage?'active':''}" onclick="selectOutlineStage(${s.stage})">
            Stage ${s.stage}${(pState.exams_passed||[]).includes(s.stage)?' ✓':''}
          </button>
        `).join('')}
      </div>
      <span class="dim">${activeStageMeta.summary || ''}</span>
    </div>
  `;

  const unitCards = `<div class="grid-2">${units.map(u => {
    const tOk = tState.unlocked_units.includes(u.id);
    const pOk = pState.unlocked_units.includes(u.id);
    const tb = tState.unit_best_scores[u.id];
    const pb = pState.unit_best_scores[u.id];
    return `
      <div class="card gk-action-card">
        <div class="card-hdr">
          <div class="card-title">Unit ${u.id} · ${u.title}</div>
          <span class="pill">${u.target_bpm} BPM</span>
        </div>
        <div class="dim">${u.summary}</div>
        <div class="gk-card-foot" style="justify-content:space-between">
          <div class="row" style="gap:6px">
            <span class="pill">乐理 ${tb ? tb.score + '分' : '—'}</span>
            <span class="pill">演奏 ${pb ? pb.score + '分' : '—'}</span>
          </div>
          <div class="row" style="gap:6px">
            <button class="btn btn-sm" ${tOk?'':'disabled'} onclick="startTheory('${u.id}','lesson')">乐理</button>
            <button class="btn btn-sm btn-primary" ${pOk?'':'disabled'} onclick="startPerf('${u.id}','lesson')">演奏</button>
          </div>
        </div>
      </div>
    `;
  }).join('')}</div>`;

  const examCard = examMeta ? `
    <div class="gk-notice-strip${canExam && !examPassed ? ' is-due' : ''}">
      <div class="row" style="gap:8px;flex:1;min-width:220px">
        <strong>🏆 ${examMeta.title}</strong>
        ${examPassed ? '<span class="badge badge-excellent">已通过</span>' : `<span class="pill">${canExam ? '已解锁' : `需通过 ${outlineStage}.1–${outlineStage}.4`}</span>`}
        <span class="dim">${examMeta.summary}</span>
      </div>
      <button class="btn btn-sm btn-primary" ${canExam?'':'disabled'} onclick="startPerf('${examMeta.id}','exam')">进入大考</button>
    </div>
  ` : '';

  const funCards = (state.repertoire || []).filter(r => r.stage === outlineStage);
  const funSection = funCards.length ? `
    <details class="gk-details-inline" open>
      <summary>Stage ${outlineStage} 娱乐名曲库（${funCards.length}）</summary>
      <div class="gk-mod-grid" style="margin-top:8px;grid-template-columns:repeat(auto-fill,minmax(min(100%,15rem),1fr))">
        ${funCards.map(r => `
          <div class="gk-wb-item" style="justify-content:space-between">
            <div class="row" style="justify-content:space-between;gap:6px"><strong>${r.title_zh}</strong><span class="pill">${r.simplify_label || r.simplify}</span></div>
            <div class="dim">${r.composer} · ${r.tips}</div>
            <div class="row" style="justify-content:flex-end"><button class="btn btn-sm" onclick="startFunPiece('${r.id}', 1)">弹着玩</button></div>
          </div>
        `).join('')}
      </div>
    </details>
  ` : '';

  area.innerHTML = stageTabs + unitCards + examCard + funSection;
}

function selectOutlineStage(st) {
  outlineStage = st;
  renderMain();
}

function renderArchive(area) {
  const snap = state.snapshot || {};
  const reports = snap.reports || [];
  const weakItems = snap.weak_items || [];
  const latestReport = reports.length ? reports[0] : null;
  area.innerHTML = `
    <div class="gk-stat-grid">
      <div class="gk-stat-card"><div class="gk-stat-label">历史交卷数</div><div class="gk-stat-val">${reports.length}</div></div>
      <div class="gk-stat-card"><div class="gk-stat-label">最近成绩</div><div class="gk-stat-val${latestReport ? ' is-accent' : ''}">${latestReport ? esc(latestReport.overall_score) + ' 分' : '—'}</div></div>
      <div class="gk-stat-card"><div class="gk-stat-label">待巩固短板</div><div class="gk-stat-val${weakItems.length ? ' is-accent' : ''}">${weakItems.length}</div></div>
    </div>
    <div class="card">
      <div class="card-hdr">
        <div class="card-title">📚 交卷与检验档案</div>
        <span class="pill">${reports.length} 份</span>
      </div>
      ${reports.length ? reports.map(r => `
        <div class="gk-wb-item">
          <div class="row">
            <strong>${esc(r.date || '')}</strong>
            ${gradeBadge(r.overall_grade)}
            <span>${esc(r.overall_score)} 分</span>
            <span class="dim">${esc(r.summary_text || '')}</span>
          </div>
          <div class="dim">短板：${esc(r.top_weakness || '')}</div>
          ${r.inspection_reply ? `<div style="color:var(--accent);font-size:12.5px">批注（${esc(r.persona || '检验')}）：${esc(r.inspection_reply)}</div>` : '<div class="hint-gray">等待检验回复同步…</div>'}
        </div>
      `).join('') : '<div class="gk-empty">暂无交卷日报</div>'}
    </div>
    <div class="card">
      <div class="card-hdr">
        <div class="card-title">🎯 错题短板库</div>
        <span class="pill">${weakItems.length} 项</span>
      </div>
      ${weakItems.length ? weakItems.map(w => `
        <div class="gk-notice-strip">
          <span>${esc(w.prompt || '')}</span>
          <div class="row" style="gap:8px">
            <span class="pill">错 ${Number(w.wrong_count || 0)} 次</span>
            <button class="btn btn-sm" onclick="clearWeak('${esc(w.id || '')}')">已掌握移除</button>
          </div>
        </div>
      `).join('') : '<div class="gk-empty">暂无错题短板</div>'}
    </div>
  `;
}

async function clearWeak(id) {
  await postAction({type: 'clear_weak_item', id});
  await fetchState();
}

let handinCourse = 'music';
let handinSubmitting = false;
let handinPreviewSeq = 0;

async function openHandinPreview(course = 'music') {
  const seq = ++handinPreviewSeq;
  const actMap = {music: 'preview_daily_report', literature: 'lit_preview_daily_report', english: 'eng_preview_daily_report'};
  const res = await postAction({type: actMap[course] || 'preview_daily_report'});
  if (seq !== handinPreviewSeq) return;
  if (!res.ok) return;
  handinCourse = course;
  $('handinPreviewText').textContent = res.prompt || '';
  const eBox = $('handinEphemeralBox');
  if ((course === 'literature' || course === 'english') && res.ephemeral_context) {
    eBox.style.display = 'block';
    eBox.open = false;
    $('handinEphemeralSummary').textContent = `查看临时贴入的原文参考（约 ${res.ephemeral_context.length} 字 · 仅本轮人设点评可见，不写入长期聊天记录）`;
    $('handinEphemeralText').textContent = res.ephemeral_context;
  } else {
    eBox.style.display = 'none';
    $('handinEphemeralText').textContent = '';
  }
  $('handinModal').classList.add('open');
}
$('btnCloseModal').onclick = $('btnCancelHandin').onclick = () => {
  handinPreviewSeq++;
  $('handinModal').classList.remove('open');
};
$('btnConfirmHandin').onclick = async () => {
  if (handinSubmitting) return;
  handinSubmitting = true;
  handinPreviewSeq++;
  $('btnConfirmHandin').disabled = true;
  const subMap = {music: 'submit_daily_report', literature: 'lit_submit_daily_report', english: 'eng_submit_daily_report'};
  try {
    const res = await postAction({type: subMap[handinCourse] || 'submit_daily_report'});
    if (res && res.ok) {
      $('handinModal').classList.remove('open');
      await fetchState();
    }
  } finally {
    handinSubmitting = false;
    $('btnConfirmHandin').disabled = false;
  }
};

"""
