# -*- coding: utf-8 -*-
"""长期课程英语素养视图、听写/写作工作台与表达库。"""

JS_ENGLISH = r"""// ---------------- 英语素养 Stage 0–4（摸底 + 听读写双轨 + 表达库） ----------------
let engJobCallbacks = new Map();
let engOutlineStage = null;
let engAddExprOpen = false;
let engSpeechAccent = 'en-US';
let engSpeechRate = 1.0;
let engAudioSrc = null;
let engSpeechRequest = 0;

function stopEnglishAudio() {
  engSpeechRequest++;
  if (engAudioSrc) {
    try { engAudioSrc.stop(); } catch (_) {}
    try { engAudioSrc.disconnect(); } catch (_) {}
    engAudioSrc = null;
  }
  try {
    if (window.speechSynthesis) window.speechSynthesis.cancel();
  } catch (_) {}
}

async function speakEnglish(text, lang, rate) {
  const clean = String(text || '').trim();
  if (!clean) return;
  const targetLang = lang || engSpeechAccent || 'en-US';
  const targetRate = Number(rate || engSpeechRate || 1.0);
  stopEnglishAudio();
  const request = engSpeechRequest;
  try {
    const res = await postAction({type: 'eng_speak', text: clean, lang: targetLang, rate: targetRate});
    if (res && res.ok && res.audio_b64) {
      const ctx = ensureAudio();
      if (ctx.state === 'suspended') {
        try { await ctx.resume(); } catch (_) {}
      }
      const bin = atob(res.audio_b64);
      const buf = new Uint8Array(bin.length);
      for (let i = 0; i < bin.length; i++) buf[i] = bin.charCodeAt(i);
      const audioBuf = await ctx.decodeAudioData(buf.buffer);
      if (request !== engSpeechRequest) return;
      const src = ctx.createBufferSource();
      src.buffer = audioBuf;
      src.connect(ctx.destination);
      src.onended = () => { if (engAudioSrc === src) engAudioSrc = null; };
      engAudioSrc = src;
      src.start(0);
      return;
    }
  } catch (_) {}
  // 后端 SAPI 不可用时的兜底：延迟避开 Chromium 同步 cancel()+speak() 取消 bug
  try {
    if (!window.speechSynthesis) return;
    setTimeout(() => {
      try {
        if (request !== engSpeechRequest) return;
        const u = new SpeechSynthesisUtterance(clean);
        u.lang = targetLang;
        u.rate = targetRate;
        const voices = window.speechSynthesis.getVoices ? window.speechSynthesis.getVoices() : [];
        const match = voices.find(v => (v.lang || '').toLowerCase() === targetLang.toLowerCase())
          || voices.find(v => (v.lang || '').toLowerCase().startsWith('en'));
        if (match) u.voice = match;
        window.speechSynthesis.speak(u);
      } catch (_) {}
    }, 60);
  } catch (_) {}
}

function engPollJob(jobId, onDone) {
  engJobCallbacks.set(jobId, onDone);
  let failCount = 0;
  const timer = setInterval(async () => {
    if (!engJobCallbacks.has(jobId)) { clearInterval(timer); return; }
    const res = await postAction({type: 'eng_job_status', job_id: jobId});
    const terminal = !res || !res.ok || res.status === 'done' || res.status === 'error';
    if (!res || !res.ok) {
      failCount += 1;
      if (failCount < 2 && !(res && res.error === 'job_not_found')) return;
    }
    if (terminal) {
      clearInterval(timer);
      const cb = engJobCallbacks.get(jobId);
      engJobCallbacks.delete(jobId);
      if (cb) cb(res || {ok: false, status: 'error', error: '任务状态查询失败'});
    }
  }, 1200);
}

function engCountWords(text) {
  const m = String(text || '').match(/[A-Za-z]+(?:'[A-Za-z]+)?/g);
  return m ? m.length : 0;
}

async function startEngPlacement() {
  const res = await postAction({type: 'eng_start_placement'});
  if (!res || !res.ok) return;
  workspace = {mode: 'eng_placement', session: res.session, answers: {}, result: null};
  renderMain();
}

let _engTrialSeenDrillIds = [];
let _engTrialSeenWriteIds = [];

async function startEngDrill(unitId, mode = 'lesson', keepLoop = false, forceAi = false) {
  const prevLoop = keepLoop && workspace ? Boolean(workspace.loopPractice) : Boolean(state.stage0_trial_only);
  const prevCount = keepLoop && workspace ? Number(workspace.loopCount || 0) : 0;
  const res = await postAction({type: 'eng_start_drill', unit_id: unitId, mode, force_ai: forceAi, seen_ids: _engTrialSeenDrillIds});
  if (!res || !res.ok) { alert((res && res.error) || '暂时无法启动英语特训，请重试。'); return; }
  if (res.status === 'running' && res.job_id) {
    workspace = {
      mode: 'eng_drill',
      loading: true,
      loadingText: forceAi ? '正在由 AI 生成一套全新的 Stage 0 英语特训题…' : '本阶段内置题库已做完，正在由 AI 按当前难度与薄弱点生成新题…',
      session: {unit: unitId, mode, title: unitId, questions: [], origin_unit: unitId},
      answers: {},
      result: null,
      savedExprs: new Set(),
      loopPractice: prevLoop,
      loopCount: prevCount,
      lastSubmission: null,
    };
    renderMain();
    engPollJob(res.job_id, (out) => {
      if (!workspace || workspace.mode !== 'eng_drill' || !workspace.loading) return;
      if (out && out.session) {
        workspace.loading = false;
        workspace.loadingText = '';
        workspace.session = out.session;
        (out.session.questions || []).forEach(q => { if (q && q.id && !_engTrialSeenDrillIds.includes(q.id)) _engTrialSeenDrillIds.push(q.id); });
        renderMain();
      } else {
        workspace = null;
        renderMain();
      }
    });
    return;
  }
  if (!res.session) return;
  (res.session.questions || []).forEach(q => { if (q && q.id && !_engTrialSeenDrillIds.includes(q.id)) _engTrialSeenDrillIds.push(q.id); });
  workspace = {
    mode: 'eng_drill',
    loading: false,
    session: res.session,
    answers: {},
    result: null,
    savedExprs: new Set(),
    loopPractice: prevLoop,
    loopCount: prevCount,
    lastSubmission: null,
  };
  renderMain();
}

async function startEngWriting(unitId, mode = 'lesson', forceAi = false) {
  const res = await postAction({type: 'eng_start_writing', unit_id: unitId, mode, force_ai: forceAi, seen_ids: _engTrialSeenWriteIds});
  if (!res || !res.ok) { alert((res && res.error) || '暂时无法启动英语写作练习，请重试。'); return; }
  if (res.status === 'running' && res.job_id) {
    workspace = {
      mode: 'eng_writing',
      loading: true,
      loadingText: forceAi ? '正在由 AI 生成一道全新的英语写作题…' : '本单元内置写作题已做过，正在由 AI 按当前难度与薄弱维度生成全新语境题…',
      session: {unit: unitId, mode, unit_title: unitId, task: {}, origin_unit: unitId},
      draft: '',
      result: null,
      submitting: false,
      exemplar: null,
      exemplarSource: '',
      exemplarLoading: false,
      revisionCount: 0,
      initialScore: null,
      prevScore: null,
      isRevising: false,
    };
    renderMain();
    engPollJob(res.job_id, (out) => {
      if (!workspace || workspace.mode !== 'eng_writing' || !workspace.loading) return;
      if (out && out.session) {
        workspace.loading = false;
        workspace.loadingText = '';
        workspace.session = out.session;
        const tid = (out.session.task || {}).task_id;
        if (tid && !_engTrialSeenWriteIds.includes(tid)) _engTrialSeenWriteIds.push(tid);
        renderMain();
      } else {
        workspace = null;
        renderMain();
      }
    });
    return;
  }
  if (!res.session) return;
  const tid = (res.session.task || {}).task_id;
  if (tid && !_engTrialSeenWriteIds.includes(tid)) _engTrialSeenWriteIds.push(tid);
  workspace = {
    mode: 'eng_writing',
    loading: false,
    session: res.session,
    draft: '',
    result: null,
    submitting: false,
    exemplar: null,
    exemplarSource: '',
    exemplarLoading: false,
    revisionCount: 0,
    initialScore: null,
    prevScore: null,
    isRevising: false,
  };
  renderMain();
}

function renderEngToday(area) {
  const es = state.eng_snapshot || {};
  const meta = state.eng_meta || {};
  const stages = meta.stages || [];
  const units = meta.units || [];
  const curStage = es.stage || 0;
  const stMeta = stages.find(s => s.stage === curStage) || stages[0] || {};
  const pl = es.placement || {};
  const dTrack = (es.tracks && es.tracks.drill) || {unlocked_units:['0.1'], unit_best_scores:{}};
  const wTrack = (es.tracks && es.tracks.writing) || {unlocked_units:['0.1'], unit_best_scores:{}};
  const dCur = dTrack.unlocked_units[dTrack.unlocked_units.length - 1] || '0.1';
  const wCur = wTrack.unlocked_units[wTrack.unlocked_units.length - 1] || '0.1';
  const dMeta = units.find(u => u.id === dCur) || units[0] || {};
  const wMeta = units.find(u => u.id === wCur) || units[0] || {};
  const canExam = !!es.can_exam;
  const todaySess = es.today_sessions || [];
  const exprBank = es.expression_bank || [];
  const latestInsp = es.latest_inspected;

  area.innerHTML = `
    <div class="grid-2">
      ${!pl.done ? `
        <div class="card" style="grid-column:1 / -1;border-color:var(--accent)">
          <div class="card-hdr">
            <div class="card-title">🧭 先花 2 分钟做个摸底定级？</div>
            <span class="pill pill-accent">10 题 · 覆盖 Stage 0–4</span>
          </div>
          <div class="dim">英语基础因人而异，做完 10 题摸底会自动定位最适合你的起始 Stage（并解锁前置单元），也可以直接从 Stage 0 起步。</div>
          <div class="row" style="margin-top:4px">
            <button class="btn btn-primary" id="btnEngStartPlacement">开始 2 分钟摸底测试</button>
          </div>
        </div>
      ` : ''}

      <div class="card" style="grid-column:1 / -1">
        <div class="card-hdr">
          <div class="card-title">${escHtml(stMeta.title || ('Stage ' + curStage))}</div>
          <span class="pill pill-accent">${escHtml(stMeta.cefr || '')}</span>
        </div>
        <div class="dim">${escHtml(stMeta.goal || '')}</div>
      </div>

      <div class="card">
        <div class="card-hdr">
          <div class="card-title">🎧 轨 A · 语感与听写特训</div>
          <span class="pill">${escHtml(dCur)}</span>
        </div>
        <div class="dim">${escHtml(dMeta.title || '')} — ${escHtml(dMeta.drill_focus || dMeta.focus || '')}</div>
        <div class="row">
          <button class="btn btn-primary" id="btnEngStartDrill">开始本单元特训</button>
          <span class="dim">含搭配/Chinglish/语域 + 逐词听写</span>
        </div>
      </div>

      <div class="card">
        <div class="card-hdr">
          <div class="card-title">✍️ 轨 B · 真实语境写作 + 修正</div>
          <span class="pill">${escHtml(wCur)}</span>
        </div>
        <div class="dim">${escHtml(wMeta.title || '')} — ${escHtml(wMeta.writing_focus || wMeta.focus || '')}</div>
        <div class="row">
          <button class="btn btn-primary" id="btnEngStartWriting">开始本单元写作</button>
          <span class="dim">四维评分 + 翻译腔对照 + 双档范例</span>
        </div>
      </div>

      <div class="card">
        <div class="card-hdr">
          <div class="card-title">🏅 Stage ${curStage} 阶段考核与交卷</div>
          ${canExam ? '<span class="pill pill-accent">已具备考核资格</span>' : '<span class="pill">需先通过 ' + curStage + '.4 双轨</span>'}
        </div>
        <div class="row">
          <button class="btn ${canExam ? 'btn-primary' : ''}" id="btnEngExamDrill" ${canExam ? '' : 'disabled'}>阶段考 · 语感听写</button>
          <button class="btn ${canExam ? 'btn-primary' : ''}" id="btnEngExamWrite" ${canExam ? '' : 'disabled'}>阶段考 · 写作验收</button>
        </div>
        <div class="row" style="margin-top:4px;padding-top:8px;border-top:1px solid var(--border)">
          <span class="dim">今日已完成 ${todaySess.length} 次练习</span>
          <div class="spacer"></div>
          <button class="btn btn-primary" id="btnEngHandin" ${todaySess.length ? '' : 'disabled'}>提交今日英语日报给当前人设</button>
        </div>
      </div>

      <div class="card">
        <div class="card-hdr">
          <div class="card-title">🗂️ 表达库预览 (${exprBank.length})</div>
          <button class="btn" id="btnEngGoArchive">查看全部</button>
        </div>
        ${exprBank.length ? exprBank.slice(0, 3).map(e => `
          <div style="background:var(--bg-sub);padding:7px 9px;border-radius:7px;border:1px solid var(--border)">
            <div style="font-weight:600;color:var(--accent)">${escHtml(e.phrase)}</div>
            <div class="dim">${e.before ? escHtml(e.before) + ' → ' : ''}${escHtml(e.after || e.note || '')}</div>
          </div>
        `).join('') : '<div class="dim">做题或改错时可把地道搭配一键存入表达库。</div>'}
      </div>

      ${latestInsp ? `
        <div class="card" style="grid-column:1 / -1">
          <div class="card-hdr">
            <div class="card-title">💬 最近一次人设英语点评（${escHtml(latestInsp.date)} · ${escHtml(latestInsp.persona || '人设')}）</div>
            ${gradeBadge(latestInsp.overall_grade)}
          </div>
          <div style="white-space:pre-wrap;line-height:1.55">${escHtml(latestInsp.inspection_reply)}</div>
        </div>
      ` : ''}
    </div>
  `;

  if ($('btnEngStartPlacement')) $('btnEngStartPlacement').onclick = () => startEngPlacement();
  $('btnEngStartDrill').onclick = () => startEngDrill(dCur, 'lesson');
  $('btnEngStartWriting').onclick = () => startEngWriting(wCur, 'lesson');
  $('btnEngExamDrill').onclick = () => startEngDrill(curStage + '.exam', 'exam');
  $('btnEngExamWrite').onclick = () => startEngWriting(curStage + '.exam', 'exam');
  $('btnEngHandin').onclick = () => openHandinPreview('english');
  $('btnEngGoArchive').onclick = () => {
    currentTab = 'archive';
    document.querySelectorAll('#navTabs .tab').forEach(b => b.classList.toggle('active', b.getAttribute('data-tab') === 'archive'));
    renderMain();
  };
}

function renderEngPlacementWorkspace(area) {
  const s = workspace.session;
  const qs = s.questions || [];
  const res = workspace.result;

  area.innerHTML = `
    <div class="card">
      <div class="card-hdr">
        <div class="card-title">${escHtml(s.title)}</div>
        <button class="btn" id="btnEngPlBack">返回</button>
      </div>
      <div class="dim">${escHtml(s.subtitle || '')}</div>
      ${res ? `
        <div style="background:var(--bg-sub);border:1px solid var(--accent);border-radius:10px;padding:12px 14px;display:flex;flex-direction:column;gap:8px">
          <div style="font-size:15px;font-weight:600;color:var(--accent)">${escHtml(res.summary)}</div>
          <div class="row">
            ${[0,1,2,3,4].map(st => `<span class="pill">Stage ${st}: ${(res.stage_scores || {})[String(st)] || 0}/2</span>`).join('')}
          </div>
          <div class="row">
            <button class="btn btn-primary" id="btnEngPlFinish">按 Stage ${res.recommended_stage} 进入课程</button>
          </div>
        </div>
      ` : ''}
      <div style="display:flex;flex-direction:column;gap:12px;margin-top:6px">
        ${qs.map((q, idx) => {
          const dItem = res && (res.details || []).find(d => d.id === q.id);
          return `
            <div style="background:var(--bg-sub);padding:10px 12px;border-radius:8px;border:1px solid ${dItem ? (dItem.correct ? 'var(--ok)' : 'var(--err)') : 'var(--border)'}">
              <div style="font-weight:600;margin-bottom:6px">${idx + 1}. <span class="pill">Stage ${q.stage}</span> ${escHtml(q.prompt)}</div>
              <div style="display:flex;flex-direction:column;gap:5px">
                ${(q.options || []).map((opt, oi) => {
                  const checked = String(workspace.answers[q.id]) === String(oi);
                  return `
                    <label style="display:flex;align-items:center;gap:8px;cursor:pointer;font-size:13px">
                      <input type="radio" name="pl_${q.id}" value="${oi}" ${checked ? 'checked' : ''} ${res ? 'disabled' : ''} />
                      <span>${escHtml(opt)}</span>
                      ${dItem && dItem.expected === oi ? '<span class="pill" style="color:var(--ok)">正确答案</span>' : ''}
                    </label>`;
                }).join('')}
              </div>
              ${dItem ? `<div class="dim" style="margin-top:6px">${escHtml(dItem.explanation)}</div>` : ''}
            </div>`;
        }).join('')}
      </div>
      ${!res ? `
        <div class="row" style="margin-top:10px">
          <div class="spacer"></div>
          <button class="btn btn-primary" id="btnEngPlSubmit">提交摸底并定级</button>
        </div>` : ''}
    </div>
  `;

  $('btnEngPlBack').onclick = () => { workspace = null; renderMain(); };
  if ($('btnEngPlFinish')) $('btnEngPlFinish').onclick = async () => { workspace = null; await fetchState(); };
  qs.forEach(q => {
    document.querySelectorAll(`input[name="pl_${q.id}"]`).forEach(inp => {
      inp.onchange = () => { workspace.answers[q.id] = Number(inp.value); };
    });
  });
  if ($('btnEngPlSubmit')) {
    $('btnEngPlSubmit').onclick = async () => {
      const out = await postAction({type: 'eng_submit_placement', answers: workspace.answers});
      if (out && out.ok) {
        workspace.result = out.result;
        await fetchState();
        renderMain();
      }
    };
  }
}

function renderWordDiffHtml(wordDiff) {
  return (wordDiff || []).map(w => {
    if (w.status === 'ok') return `<span style="color:var(--ok);margin-right:4px">${escHtml(w.word)}</span>`;
    if (w.status === 'wrong') return `<span style="color:var(--err);text-decoration:line-through;margin-right:2px">${escHtml(w.word)}</span><span style="color:var(--warn);margin-right:4px">(${escHtml(w.expected)})</span>`;
    if (w.status === 'missing') return `<span style="color:var(--warn);border-bottom:1px dashed var(--warn);margin-right:4px">[漏:${escHtml(w.expected)}]</span>`;
    return `<span style="color:var(--text-dim);text-decoration:line-through;margin-right:4px">${escHtml(w.word)}</span>`;
  }).join('');
}

function renderEngDrillWorkspace(area) {
  if (workspace.loading) {
    area.innerHTML = `
      <div class="card">
        <div class="card-hdr">
          <div class="card-title">🎧 正在准备英语特训</div>
          <button class="btn" id="btnEngDrillBack">返回</button>
        </div>
        <div class="dim" style="padding:18px 4px">${escHtml(workspace.loadingText || '正在生成题目…')}</div>
      </div>`;
    $('btnEngDrillBack').onclick = () => { workspace = null; renderMain(); };
    return;
  }
  const s = workspace.session;
  const qs = s.questions || [];
  const res = workspace.result;
  const srcBadge = s.source === 'ai'
    ? '<span class="pill pill-accent">AI 新题</span>'
    : (s.source === 'mixed' ? '<span class="pill pill-accent">题库 + AI 新题</span>' : '');

  area.innerHTML = `
    <div class="card">
      <div class="card-hdr">
        <div class="card-title">🎧 ${escHtml(s.title)} ${srcBadge}</div>
        <div class="row">
          <select class="select" id="engAccentSel">
            <option value="en-US" ${engSpeechAccent==='en-US'?'selected':''}>美音 en-US</option>
            <option value="en-GB" ${engSpeechAccent==='en-GB'?'selected':''}>英音 en-GB</option>
          </select>
          <select class="select" id="engRateSel">
            <option value="0.8" ${engSpeechRate===0.8?'selected':''}>0.8x 慢速</option>
            <option value="1" ${engSpeechRate===1.0?'selected':''}>1.0x 正常</option>
            <option value="1.2" ${engSpeechRate===1.2?'selected':''}>1.2x 较快</option>
          </select>
          ${s.auto_generated ? `<button class="btn ${workspace.loopPractice?'btn-ok':''}" id="btnEngDrillLoop">${workspace.loopPractice ? '🔁 循环练习: 开' : '🔁 循环练习: 关'}</button>` : ''}
          <button class="btn" id="btnEngDrillGenNew">生成新练习</button>
          <button class="btn" id="btnEngDrillBack">返回</button>
        </div>
      </div>
      ${s.trial_only ? '<div class="hint-gray" style="margin-bottom:4px">试学循环模式：结果仅作练习反馈，不计入正式成绩。</div>' : ''}
      ${s.fallback_note ? `<div class="hint-gray" style="color:var(--warn)">${escHtml(s.fallback_note)}</div>` : ''}
      <div class="dim">${escHtml(s.focus || '')}</div>

      ${res ? `
        <div style="background:var(--bg-sub);padding:11px 13px;border-radius:9px;border:1px solid var(--border);display:flex;flex-direction:column;gap:6px">
          <div class="row">
            <strong style="font-size:16px">${res.score} 分</strong>
            ${gradeBadge(res.grade)}
            <span class="pill">语感 ${res.breakdown.sense_accuracy}%</span>
            <span class="pill">听写 ${res.breakdown.dictation_accuracy} 分</span>
          </div>
          ${(res.hard_gate_failed || []).length ? `<div style="color:var(--err);font-size:12.5px">硬门槛未过：${escHtml(res.hard_gate_failed.join('；'))}</div>` : ''}
        </div>
      ` : ''}

      <div style="display:flex;flex-direction:column;gap:12px;margin-top:6px">
        ${qs.map((q, idx) => {
          const itemRes = res && (res.item_results || []).find(r => r.id === q.id);
          const expr = q.expression;
          const exprSaved = workspace.savedExprs && workspace.savedExprs.has(q.id);
          if (q.qtype === 'dictation') {
            return `
              <div style="background:var(--bg-sub);padding:10px 12px;border-radius:8px;border:1px solid ${itemRes ? (itemRes.correct ? 'var(--ok)' : 'var(--err)') : 'var(--border)'}">
                <div class="row" style="margin-bottom:6px">
                  <strong>${idx + 1}. 听写题</strong>
                  ${q.source === 'ai' ? '<span class="pill pill-accent">AI 新题</span>' : (q.already_done ? '<span class="pill">已做过</span>' : '')}
                  <button class="btn btn-primary" data-play-dict="${escHtml(q.id)}">🔊 播放朗读</button>
                  <span class="dim">中文提示：${escHtml(q.hint_zh || '')}</span>
                </div>
                <input class="input" style="width:100%" id="dict_${escHtml(q.id)}" placeholder="听完在这里输入你听到的英文句子…" value="${escHtml(workspace.answers[q.id] || '')}" ${res ? 'disabled' : ''} />
                ${itemRes ? `
                  <div style="margin-top:8px;font-size:13px">
                    <div>逐词比对：${renderWordDiffHtml(itemRes.word_diff)}</div>
                    <div class="dim" style="margin-top:4px">原句：${escHtml(itemRes.target)}</div>
                  </div>` : ''}
                ${res && expr ? `
                  <div class="row" style="margin-top:6px">
                    <span class="pill">${escHtml(expr.phrase)}</span>
                    <button class="btn" data-save-expr="${escHtml(q.id)}" ${exprSaved ? 'disabled' : ''}>${exprSaved ? '已入表达库' : '+ 存入表达库'}</button>
                  </div>` : ''}
              </div>`;
          }
          return `
            <div style="background:var(--bg-sub);padding:10px 12px;border-radius:8px;border:1px solid ${itemRes ? (itemRes.correct ? 'var(--ok)' : 'var(--err)') : 'var(--border)'}">
              <div style="font-weight:600;margin-bottom:6px">${idx + 1}. <span class="pill">${escHtml(q.kind || '')}</span> ${q.source === 'ai' ? '<span class="pill pill-accent">AI 新题</span>' : (q.already_done ? '<span class="pill">已做过</span>' : '')} ${escHtml(q.prompt)}</div>
              <div style="display:flex;flex-direction:column;gap:5px">
                ${(q.options || []).map((opt, oi) => {
                  const checked = String(workspace.answers[q.id]) === String(oi);
                  return `
                    <label style="display:flex;align-items:center;gap:8px;cursor:pointer;font-size:13px">
                      <input type="radio" name="dr_${q.id}" value="${oi}" ${checked ? 'checked' : ''} ${res ? 'disabled' : ''} />
                      <span>${escHtml(opt)}</span>
                      ${itemRes && itemRes.expected === oi ? '<span class="pill" style="color:var(--ok)">正确</span>' : ''}
                    </label>`;
                }).join('')}
              </div>
              ${itemRes ? `<div class="dim" style="margin-top:6px">${escHtml(itemRes.explanation)}</div>` : ''}
              ${res && expr ? `
                <div class="row" style="margin-top:6px">
                  <span class="pill">${escHtml(expr.phrase)}</span>
                  <button class="btn" data-save-expr="${escHtml(q.id)}" ${exprSaved ? 'disabled' : ''}>${exprSaved ? '已入表达库' : '+ 存入表达库'}</button>
                </div>` : ''}
            </div>`;
        }).join('')}
      </div>

      <div class="row" style="margin-top:10px">
        <div class="spacer"></div>
        ${res ? (workspace.loopPractice ? `<button class="btn" id="btnEngDrillNextRound">🔁 再练一轮</button><button class="btn btn-primary" id="btnEngDrillDone">${s.trial_only ? '完成并返回 Stage 0' : '结束循环并记入最终成绩'}</button>` : `<button class="btn btn-primary" id="btnEngDrillDone">完成返回</button>`) : `<button class="btn btn-primary" id="btnEngDrillSubmit">提交批改</button>`}
      </div>
    </div>
  `;

  $('btnEngDrillBack').onclick = () => { workspace = null; renderMain(); };
  if ($('btnEngDrillGenNew')) $('btnEngDrillGenNew').onclick = () => startEngDrill(s.origin_unit || s.unit || '0.1', s.mode || 'lesson', true, true);
  if ($('btnEngDrillLoop')) $('btnEngDrillLoop').onclick = () => {
    workspace.loopPractice = !workspace.loopPractice;
    renderMain();
  };
  $('engAccentSel').onchange = () => { engSpeechAccent = $('engAccentSel').value; };
  $('engRateSel').onchange = () => { engSpeechRate = Number($('engRateSel').value || 1.0); };
  document.querySelectorAll('[data-play-dict]').forEach(btn => {
    btn.onclick = () => {
      const qid = btn.getAttribute('data-play-dict');
      const q = qs.find(x => x.id === qid);
      if (q && q.sentence) speakEnglish(q.sentence, engSpeechAccent, engSpeechRate);
    };
  });
  qs.forEach(q => {
    if (q.qtype === 'dictation') {
      const inp = $('dict_' + q.id);
      if (inp) inp.oninput = () => { workspace.answers[q.id] = inp.value; };
    } else {
      document.querySelectorAll(`input[name="dr_${q.id}"]`).forEach(inp => {
        inp.onchange = () => { workspace.answers[q.id] = Number(inp.value); };
      });
    }
  });
  document.querySelectorAll('[data-save-expr]').forEach(btn => {
    btn.onclick = async () => {
      const qid = btn.getAttribute('data-save-expr');
      const q = qs.find(x => x.id === qid);
      if (!q || !q.expression) return;
      const ex = q.expression;
      const r = await postAction({
        type: 'eng_add_expression',
        phrase: ex.phrase || '',
        note: ex.note || '',
        before: ex.before || '',
        after: ex.after || '',
        unit: s.unit || '',
      });
      if (r && r.ok) {
        workspace.savedExprs.add(qid);
        await fetchState();
        renderMain();
      }
    };
  });
  if ($('btnEngDrillSubmit')) {
    $('btnEngDrillSubmit').onclick = async () => {
      const recordNow = !s.trial_only && !(workspace.loopPractice && s.auto_generated);
      const out = await postAction({type: 'eng_submit_drill', session: s, answers: workspace.answers, record: recordNow});
      if (out && out.ok) {
        workspace.result = out.result;
        workspace.lastSubmission = (recordNow || s.trial_only) ? null : {session: s, answers: {...workspace.answers}};
        if (recordNow) await fetchState();
        renderMain();
      }
    };
  }
  if ($('btnEngDrillNextRound')) {
    $('btnEngDrillNextRound').onclick = async () => {
      workspace.loopCount = (workspace.loopCount || 0) + 1;
      await startEngDrill(s.origin_unit || s.unit || '0.1', s.mode || 'lesson', true, false);
    };
  }
  if ($('btnEngDrillDone')) {
    $('btnEngDrillDone').onclick = async () => {
      if (workspace.lastSubmission && !s.trial_only) {
        await postAction({
          type: 'eng_submit_drill',
          session: workspace.lastSubmission.session,
          answers: workspace.lastSubmission.answers,
          record: true,
        });
        await fetchState();
      }
      workspace = null;
      renderMain();
    };
  }
}

function renderEngWritingWorkspace(area) {
  if (workspace.loading) {
    area.innerHTML = `
      <div class="card">
        <div class="card-hdr">
          <div class="card-title">✍️ 正在准备英语写作题</div>
          <button class="btn" id="btnEngWriteBack">返回</button>
        </div>
        <div class="dim" style="padding:18px 4px">${escHtml(workspace.loadingText || '正在生成全新写作任务…')}</div>
      </div>`;
    $('btnEngWriteBack').onclick = () => { workspace = null; renderMain(); };
  if ($('btnEngWriteGenNew')) $('btnEngWriteGenNew').onclick = () => startEngWriting(s.origin_unit || s.unit || '0.1', s.mode || 'lesson', true);
    return;
  }
  const s = workspace.session;
  const t = s.task || {};
  const stEx = s.stage_exemplar || {};
  const res = workspace.result;
  const ex = workspace.exemplar;
  const wc = engCountWords(workspace.draft);
  const minW = Number(s.min_words || 35);
  const wBadge = s.source === 'ai'
    ? '<span class="pill pill-accent">AI 新题</span>'
    : (s.already_done ? '<span class="pill">已做过</span>' : '');

  area.innerHTML = `
    <div class="card">
      <div class="card-hdr">
        <div class="card-title">✍️ ${escHtml(s.unit_title || s.unit)} · ${escHtml(t.title || '')} ${wBadge}</div>
        <div class="row">
          ${workspace.revisionCount > 0 ? `<span class="pill pill-accent">修正第 ${workspace.revisionCount} 版</span>` : ''}
          <button class="btn" id="btnEngWriteGenNew">生成新练习</button>
          <button class="btn" id="btnAskEngTeacher">带题问教师</button>
          <button class="btn" id="btnEngWriteBack">返回</button>
        </div>
      </div>
      ${s.trial_only ? '<div class="hint-gray" style="margin-bottom:4px">试学循环模式：结果仅作练习反馈，不计入正式成绩。</div>' : ''}
      ${s.fallback_note ? `<div class="hint-gray" style="color:var(--warn)">${escHtml(s.fallback_note)}</div>` : ''}

      <div style="background:var(--bg-sub);padding:10px 12px;border-radius:8px;border:1px solid var(--border);display:flex;flex-direction:column;gap:6px">
        <div><strong>场景说明：</strong>${escHtml(t.scenario_zh || '')}</div>
        ${t.source_excerpt ? `<div style="padding:7px 9px;border-left:3px solid var(--accent);background:var(--bg-prompt);color:var(--text);font-size:12.5px">${escHtml(t.source_excerpt)}</div>` : ''}
        <div><strong>英文任务：</strong>${escHtml(t.prompt_en || '')}</div>
        ${(s.srs_review_expressions && s.srs_review_expressions.length) ? `<div class="ok-banner" style="margin-top:4px">🔁 表达库到期回流（用到自动升级复习间隔）：${s.srs_review_expressions.map(x => `<strong>${escHtml(x.phrase)}</strong>`).join(' · ')}</div>` : ''}
        ${s.rewrite_warmup ? `<details class="lit-details" style="margin-top:4px"><summary>✍️ 写作前热身：去翻译腔一句改写</summary><div style="margin-top:6px;display:flex;flex-direction:column;gap:4px"><div style="color:var(--err)">原句（Chinglish）：${escHtml(s.rewrite_warmup.bad)}</div><div class="hint-gray">提示：${escHtml(s.rewrite_warmup.hint)}</div><div style="color:var(--ok)">参考改写：${escHtml(s.rewrite_warmup.ref)}</div></div></details>` : ''}
        <div class="row">
          ${(t.required_points || []).map(p => `<span class="pill">要点：${escHtml(p)}</span>`).join('')}
        </div>
        <div class="row">
          <span class="dim">推荐搭配：</span>
          ${(t.target_expressions || []).map(e => `<span class="pill pill-accent">${escHtml(e)}</span>`).join('')}
        </div>
      </div>

      ${stEx.weak_example ? `
        <details class="lit-details">
          <summary>展开参考：${escHtml(stEx.title || '翻译腔 vs 地道表达对照')}</summary>
          <div style="margin-top:8px;display:flex;flex-direction:column;gap:6px;font-size:12.5px">
            <div style="color:var(--err)"><strong>常见翻译腔：</strong>${escHtml(stEx.weak_example)}</div>
            <div style="color:var(--ok)"><strong>地道改写：</strong>${escHtml(stEx.strong_example)}</div>
            <div class="dim">${(stEx.key_shifts || []).map(k => '• ' + escHtml(k)).join('<br/>')}</div>
          </div>
        </details>` : ''}

      <div>
        <div class="row" style="margin-bottom:5px">
          <strong>你的英文作答</strong>
          <div class="spacer"></div>
          <span class="pill ${wc >= minW ? '' : 'pill-accent'}" id="engWordCounter">${wc} / 至少 ${minW} 词</span>
        </div>
        <textarea class="textarea" id="engDraftBox" rows="7" placeholder="Write your English response here..." ${workspace.submitting ? 'disabled' : ''}>${escHtml(workspace.draft)}</textarea>
      </div>

      ${workspace.submitError ? `<div class="err-banner">${escHtml(workspace.submitError)}</div>` : ''}

      <div class="row">
        <div class="spacer"></div>
        <button class="btn btn-primary" id="btnEngWriteSubmit" ${workspace.submitting ? 'disabled' : ''}>
          ${workspace.submitting ? '正在批改…' : (workspace.isRevising ? '提交修正版' : '提交批改')}
        </button>
      </div>

      ${res ? `
        <div style="background:var(--bg-sub);padding:12px 14px;border-radius:10px;border:1px solid var(--border);display:flex;flex-direction:column;gap:8px">
          <div class="row">
            <strong style="font-size:17px">${res.score} 分</strong>
            ${gradeBadge(res.grade)}
            <span class="pill">${res.evaluator === 'ai' ? 'AI 精细批改' : '本地规则评估'}</span>
            ${workspace.initialScore !== null && workspace.revisionCount > 0 ? `<span class="pill pill-accent">初稿 ${workspace.initialScore} → 当前 ${res.score}</span>` : ''}
          </div>
          ${(res.evaluator !== 'ai' && res.fallback_reason) ? `<div class="hint-gray" style="color:var(--warn)">${escHtml(res.fallback_reason)}</div>` : ''}
          <div class="row">
            ${Object.entries(res.breakdown || {}).map(([k, v]) => {
              const lbl = (state.eng_meta && state.eng_meta.dim_labels && state.eng_meta.dim_labels[k]) || k;
              return `<span class="pill">${escHtml(lbl)} ${v}/25</span>`;
            }).join('')}
          </div>
          ${(res.hard_gate_failed || []).length ? `<div style="color:var(--err);font-size:12.5px">硬门槛未过：${escHtml(res.hard_gate_failed.join('；'))}</div>` : ''}
          <div style="line-height:1.55">${escHtml(res.feedback || '')}</div>
          ${(res.highlights || []).length ? `<div style="font-size:12.5px;color:var(--ok)"><strong>亮点：</strong>${res.highlights.map(h => escHtml(h)).join('；')}</div>` : ''}
          ${(res.weaknesses || []).length ? `<div style="font-size:12.5px;color:var(--warn)"><strong>待改进：</strong>${res.weaknesses.map(w => escHtml(w)).join('；')}</div>` : ''}
          ${(res.chinglish_notes || []).length ? `
            <div style="border-top:1px dashed var(--border);padding-top:8px;display:flex;flex-direction:column;gap:5px">
              <strong>🔍 翻译腔 / 表达升级对照（Before → After）</strong>
              ${res.chinglish_notes.map(n => `
                <div style="font-size:12.5px;padding:6px 8px;background:var(--bg-card);border-radius:6px;border:1px solid var(--border)">
                  <span style="color:var(--err)">${escHtml(n.before)}</span> → <span style="color:var(--ok)">${escHtml(n.after)}</span>
                  <div class="dim">${escHtml(n.reason || '')}</div>
                </div>`).join('')}
            </div>` : ''}
          <div class="row" style="margin-top:4px;flex-wrap:wrap;gap:6px">
            <button class="btn btn-primary" id="btnEngRevise">✏️ 基于原稿修正重交</button>
            <button class="btn" id="btnEngExemplar" ${workspace.exemplarLoading ? 'disabled' : ''}>${workspace.exemplarLoading ? '生成范例中…' : '📖 查看双档示范范例'}</button>
            <div class="spacer"></div>
            ${s.trial_only ? '<button class="btn btn-ok" id="btnEngWriteNextNew">生成新练习</button>' : '<button class="btn btn-ok" id="btnEngGoHandin">预览并交卷（让人设点评）</button>'}
            <button class="btn" id="btnEngWriteDone">${s.trial_only ? '返回 Stage 0' : '返回课程主页'}</button>
          </div>
        </div>
      ` : ''}

      ${ex ? `
        <div style="background:var(--bg-sub);padding:12px 14px;border-radius:10px;border:1px solid var(--accent);display:flex;flex-direction:column;gap:8px">
          <div class="row">
            <strong>📖 同场景双档示范范例</strong>
            <span class="pill">${workspace.exemplarSource === 'ai' ? 'AI 生成' : '内置范例'}</span>
          </div>
          <div style="padding:8px 10px;border-radius:7px;background:var(--bg-card);border:1px solid var(--border)">
            <div style="font-weight:600;color:var(--accent);margin-bottom:4px">自然日常版（稳妥过关参考）</div>
            <div style="line-height:1.55">${escHtml(ex.natural)}</div>
          </div>
          <div style="padding:8px 10px;border-radius:7px;background:var(--bg-card);border:1px solid var(--border)">
            <div style="font-weight:600;color:var(--ok);margin-bottom:4px">进阶凝练版（高阶语感参考）</div>
            <div style="line-height:1.55">${escHtml(ex.advanced)}</div>
          </div>
          ${(ex.rewrite_tips || []).length ? `<div class="dim">${ex.rewrite_tips.map(tip => '• ' + escHtml(tip)).join('<br/>')}</div>` : ''}
        </div>
      ` : ''}
    </div>
  `;

  if ($('btnAskEngTeacher')) {
    $('btnAskEngTeacher').onclick = () => {
      const s = workspace.session || {};
      const t = s.task || {};
      const draft = (workspace.draft || '').slice(0, 320);
      askTeacherWithContext('english', '我在英语写作 ' + (s.unit || '') + '（' + (t.title || '') + '）遇到表达卡点，请帮我指出翻译腔并先给修改提示：\n题目：' + (t.prompt_en || '') + '\n我的草稿：' + (draft || '（尚未起草）'));
    };
  }
  $('btnEngWriteBack').onclick = () => { workspace = null; renderMain(); };
  if ($('btnEngWriteGenNew')) $('btnEngWriteGenNew').onclick = () => startEngWriting(s.origin_unit || s.unit || '0.1', s.mode || 'lesson', true);
  $('engDraftBox').oninput = () => {
    workspace.draft = $('engDraftBox').value;
    const c = engCountWords(workspace.draft);
    if ($('engWordCounter')) $('engWordCounter').textContent = `${c} / 至少 ${minW} 词`;
  };

  $('btnEngWriteSubmit').onclick = async () => {
    workspace.submitting = true;
    workspace.submitError = '';
    renderMain();
    const payload = {
      unit: s.unit,
      stage: s.stage,
      mode: s.mode,
      min_words: minW,
      scenario_zh: t.scenario_zh || '',
      source_excerpt: t.source_excerpt || '',
      prompt_en: t.prompt_en || '',
      required_points: t.required_points || [],
      target_expressions: t.target_expressions || [],
      srs_review_expressions: s.srs_review_expressions || [],
      keywords: t.keywords || [],
      task: t,
      draft: workspace.draft,
      revision_count: workspace.isRevising ? workspace.revisionCount : 0,
      initial_score: workspace.initialScore,
      prev_score: workspace.prevScore,
    };
    const out = await postAction({type: 'eng_submit_writing', payload, use_ai: true});
    const wRef = workspace;
    const finishGrade = async (doneRes) => {
      if (!workspace || workspace !== wRef) return;
      workspace.submitting = false;
      workspace.isRevising = false;
      if (doneRes && doneRes.ok && doneRes.result) {
        workspace.submitError = '';
        workspace.result = doneRes.result;
        if (workspace.initialScore === null) workspace.initialScore = doneRes.result.score;
        workspace.prevScore = doneRes.result.score;
        await fetchState();
      } else {
        workspace.submitError = (doneRes && doneRes.error) || '评定失败，请重试';
      }
      if (workspace === wRef) renderMain();
    };
    if (out && out.ok && out.status === 'done') {
      await finishGrade(out);
    } else if (out && out.ok && out.status === 'running' && out.job_id) {
      engPollJob(out.job_id, finishGrade);
    } else {
      workspace.submitting = false;
      workspace.submitError = (out && out.error) || '提交批改失败，请检查网络或模型配置';
      renderMain();
    }
  };

  if ($('btnEngRevise')) {
    $('btnEngRevise').onclick = () => {
      workspace.revisionCount += 1;
      workspace.isRevising = true;
      renderMain();
      if ($('engDraftBox')) $('engDraftBox').focus();
    };
  }
  if ($('btnEngExemplar')) {
    $('btnEngExemplar').onclick = async () => {
      workspace.exemplarLoading = true;
      renderMain();
      const payload = {
        unit: s.unit,
        scenario_zh: t.scenario_zh || '',
        prompt_en: t.prompt_en || '',
        min_words: minW,
        task: t,
        draft: workspace.draft,
      };
      const out = await postAction({type: 'eng_generate_exemplar', payload, grade_result: res || {}, use_ai: true});
      const wRef = workspace;
      const finishEx = (doneRes) => {
        if (!workspace || workspace !== wRef) return;
        workspace.exemplarLoading = false;
        if (doneRes && doneRes.ok && doneRes.exemplar) {
          workspace.exemplar = doneRes.exemplar;
          workspace.exemplarSource = doneRes.source || 'local';
        }
        renderMain();
      };
      if (out && out.ok && out.status === 'done') finishEx(out);
      else if (out && out.ok && out.status === 'running' && out.job_id) engPollJob(out.job_id, finishEx);
      else { workspace.exemplarLoading = false; renderMain(); }
    };
  }
  if ($('btnEngWriteNextNew')) $('btnEngWriteNextNew').onclick = () => startEngWriting(s.origin_unit || s.unit || '0.1', s.mode || 'lesson', true);
  if ($('btnEngGoHandin')) $('btnEngGoHandin').onclick = async () => { workspace = null; await fetchState(); openHandinPreview('english'); };
  if ($('btnEngWriteDone')) $('btnEngWriteDone').onclick = () => { workspace = null; renderMain(); };
}

function renderEngOutline(area) {
  const es = state.eng_snapshot || {};
  const meta = state.eng_meta || {};
  const stages = meta.stages || [];
  const units = meta.units || [];
  const curStage = es.stage || 0;
  if (engOutlineStage === null) engOutlineStage = curStage;
  const dTrack = (es.tracks && es.tracks.drill) || {unlocked_units:['0.1'], unit_best_scores:{}};
  const wTrack = (es.tracks && es.tracks.writing) || {unlocked_units:['0.1'], unit_best_scores:{}};
  const dUnlocked = new Set(dTrack.unlocked_units || ['0.1']);
  const wUnlocked = new Set(wTrack.unlocked_units || ['0.1']);
  const stUnits = units.filter(u => u.stage === engOutlineStage);
  const stMeta = stages.find(s => s.stage === engOutlineStage) || stages[0] || {};
  const canEx = !!(es.can_exam_by_stage && es.can_exam_by_stage[String(engOutlineStage)]);

  area.innerHTML = `
    <div class="card">
      <div class="card-hdr">
        <div class="card-title">🗺️ 英语素养 Stage 0–4 全阶段大纲</div>
      </div>
      <div class="row">
        ${stages.map(s => `<button class="btn ${s.stage === engOutlineStage ? 'btn-primary' : ''}" data-eng-stage="${s.stage}">Stage ${s.stage} (${escHtml(s.cefr)})</button>`).join('')}
      </div>
      <div class="dim" style="margin-top:6px">${escHtml(stMeta.title || '')} — ${escHtml(stMeta.goal || '')}</div>
      <div style="display:flex;flex-direction:column;gap:8px;margin-top:8px">
        ${stUnits.map(u => {
          const db = (dTrack.unit_best_scores || {})[u.id];
          const wb = (wTrack.unit_best_scores || {})[u.id];
          return `
            <div class="unit-row" style="padding:9px 11px;border:1px solid var(--border);border-radius:8px;background:var(--bg-sub)">
              <div class="row">
                <strong>${escHtml(u.title)}</strong>
                <div class="spacer"></div>
                <span class="pill">语感听写：${db ? (db.score + '分') : '未完成'}</span>
                <button class="btn" data-eng-drill="${escHtml(u.id)}" ${dUnlocked.has(u.id) ? '' : 'disabled'}>练听写</button>
                <span class="pill">写作：${wb ? (wb.score + '分') : '未完成'}</span>
                <button class="btn" data-eng-write="${escHtml(u.id)}" ${wUnlocked.has(u.id) ? '' : 'disabled'}>练写作</button>
              </div>
              <div class="dim" style="margin-top:4px">${escHtml(u.focus || '')}</div>
            </div>`;
        }).join('')}
      </div>
      <div class="row" style="margin-top:8px">
        <button class="btn ${canEx ? 'btn-primary' : ''}" id="btnEngOutExD" ${canEx ? '' : 'disabled'}>Stage ${engOutlineStage} 阶段考 · 语感听写</button>
        <button class="btn ${canEx ? 'btn-primary' : ''}" id="btnEngOutExW" ${canEx ? '' : 'disabled'}>Stage ${engOutlineStage} 阶段考 · 写作</button>
      </div>
    </div>
  `;

  document.querySelectorAll('[data-eng-stage]').forEach(b => {
    b.onclick = () => { engOutlineStage = Number(b.getAttribute('data-eng-stage')); renderMain(); };
  });
  document.querySelectorAll('[data-eng-drill]').forEach(b => {
    b.onclick = () => startEngDrill(b.getAttribute('data-eng-drill'), 'lesson');
  });
  document.querySelectorAll('[data-eng-write]').forEach(b => {
    b.onclick = () => startEngWriting(b.getAttribute('data-eng-write'), 'lesson');
  });
  $('btnEngOutExD').onclick = () => startEngDrill(engOutlineStage + '.exam', 'exam');
  $('btnEngOutExW').onclick = () => startEngWriting(engOutlineStage + '.exam', 'exam');
}

function renderEngArchive(area) {
  const es = state.eng_snapshot || {};
  const exprs = es.expression_bank || [];
  const weaks = es.weak_items || [];
  const sess = es.recent_sessions || [];
  const reps = es.reports || [];

  area.innerHTML = `
    <div class="grid-2">
      <div class="card">
        <div class="card-hdr">
          <div class="card-title">🗂️ 地道表达库 (${exprs.length})</div>
          <button class="btn" id="btnEngToggleAddExpr">${engAddExprOpen ? '收起' : '+ 手动添加'}</button>
        </div>
        ${engAddExprOpen ? `
          <div style="display:flex;flex-direction:column;gap:6px;padding:8px;background:var(--bg-sub);border-radius:8px;border:1px solid var(--border)">
            <input class="input" id="engNewPhrase" placeholder="地道英文表达（如：bear the brunt）" />
            <input class="input" id="engNewNote" placeholder="中文备注或替换说明（如：替代 suffer the most）" />
            <div class="row"><div class="spacer"></div><button class="btn btn-primary" id="btnEngSaveExpr">保存</button></div>
          </div>` : ''}
        <div style="display:flex;flex-direction:column;gap:6px;max-height:260px;overflow-y:auto">
          ${exprs.length ? exprs.map(e => `
            <div class="row" style="padding:7px 9px;background:var(--bg-sub);border:1px solid var(--border);border-radius:7px">
              <div style="flex:1">
                <strong style="color:var(--accent)">${escHtml(e.phrase)}</strong>
                <div class="dim">${e.before ? escHtml(e.before) + ' → ' : ''}${escHtml(e.after || e.note || '')}</div>
              </div>
              <button class="btn" data-del-expr="${escHtml(e.id)}">移除</button>
            </div>`).join('') : '<div class="dim">暂无收藏表达。</div>'}
        </div>
      </div>

      <div class="card">
        <div class="card-hdr"><div class="card-title">🎯 错题短板池 (${weaks.length})</div></div>
        <div style="display:flex;flex-direction:column;gap:6px;max-height:260px;overflow-y:auto">
          ${weaks.length ? weaks.map(w => `
            <div class="row" style="padding:7px 9px;background:var(--bg-sub);border:1px solid var(--border);border-radius:7px">
              <div style="flex:1">
                <div>${escHtml(w.prompt)}</div>
                <div class="dim">参考：${escHtml(w.target)} · 错 ${w.wrong_count} 次</div>
              </div>
              <button class="btn" data-clear-eng-wk="${escHtml(w.id)}">已掌握</button>
            </div>`).join('') : '<div class="dim">暂无英语错题短板。</div>'}
        </div>
      </div>

      <div class="card">
        <div class="card-hdr"><div class="card-title">📝 最近练习记录 (${sess.length})</div></div>
        <div style="display:flex;flex-direction:column;gap:8px;max-height:420px;overflow-y:auto">
          ${sess.length ? sess.map(s => {
            const m = s.meta || {};
            const rc = Number(m.revision_count || 0);
            const isWriting = s.track === 'writing';
            const evalTag = isWriting ? (m.evaluator === 'ai' ? 'AI 精细批改' : '本地规则评估') : '';
            const bdEntries = Object.entries(s.breakdown || {}).filter(([k]) => !isWriting || (state.eng_meta && state.eng_meta.dim_labels && state.eng_meta.dim_labels[k]));
            const notes = Array.isArray(m.chinglish_notes) ? m.chinglish_notes : [];
            const hasDetail = isWriting && (m.draft || notes.length || bdEntries.length || (s.highlights || []).length || (s.weaknesses || []).length);
            return `
              <div style="padding:9px 11px;background:var(--bg-sub);border:1px solid var(--border);border-radius:8px;display:flex;flex-direction:column;gap:5px">
                <div class="row" style="gap:6px;flex-wrap:wrap">
                  <strong>${escHtml(s.track === 'drill' ? '语感听写' : (m.task_title || '写作'))} · ${escHtml(s.unit)}</strong>
                  ${rc > 0 ? `<span class="pill pill-accent">修正 ${rc} 次</span>` : ''}
                  <div class="spacer"></div>
                  <strong>${s.score} 分</strong>
                  ${gradeBadge(s.grade)}
                </div>
                <div class="hint-gray">${escHtml(s.date)}${evalTag ? ` · ${evalTag}` : ''}</div>
                ${m.feedback ? `<div class="dim" style="line-height:1.5">${escHtml(m.feedback)}</div>` : ''}
                ${hasDetail ? `
                  <details class="lit-details" style="margin-top:2px">
                    <summary>展开作答与批改详情</summary>
                    <div style="margin-top:6px;display:flex;flex-direction:column;gap:6px;font-size:12.5px">
                      ${bdEntries.length ? `<div class="row" style="flex-wrap:wrap;gap:5px">${bdEntries.map(([k, v]) => {
                        const lbl = (state.eng_meta && state.eng_meta.dim_labels && state.eng_meta.dim_labels[k]) || k;
                        return `<span class="pill">${escHtml(lbl)} ${escHtml(v)}/25</span>`;
                      }).join('')}</div>` : ''}
                      ${(s.highlights || []).length ? `<div style="color:var(--ok)"><strong>亮点：</strong>${s.highlights.map(h => escHtml(h)).join('；')}</div>` : ''}
                      ${(s.weaknesses || []).length ? `<div style="color:var(--warn)"><strong>待改进：</strong>${s.weaknesses.map(w => escHtml(w)).join('；')}</div>` : ''}
                      ${notes.length ? `<div style="display:flex;flex-direction:column;gap:4px">${notes.map(n => `<div style="padding:5px 7px;background:var(--bg-card);border-radius:6px;border:1px solid var(--border)"><span style="color:var(--err)">${escHtml(n.before || '')}</span> → <span style="color:var(--ok)">${escHtml(n.after || '')}</span>${n.reason ? `<div class="dim">${escHtml(n.reason)}</div>` : ''}</div>`).join('')}</div>` : ''}
                      ${m.prompt_en ? `<div class="hint-gray">题目：${escHtml(m.prompt_en)}</div>` : ''}
                      ${m.draft ? `<div style="white-space:pre-wrap;line-height:1.55;padding:7px 9px;background:var(--bg-card);border-radius:6px;border:1px solid var(--border)">${escHtml(m.draft)}</div>` : ''}
                    </div>
                  </details>` : ''}
              </div>`;
          }).join('') : '<div class="dim">还没有英语练习记录。</div>'}
        </div>
      </div>

      <div class="card">
        <div class="card-hdr"><div class="card-title">💬 日报与人设点评 (${reps.length})</div></div>
        <div style="display:flex;flex-direction:column;gap:8px;max-height:240px;overflow-y:auto">
          ${reps.length ? reps.map(r => `
            <div style="background:var(--bg-sub);padding:9px 11px;border-radius:8px;border:1px solid var(--border)">
              <div class="row" style="justify-content:space-between">
                <strong>${escHtml(r.date)} · ${r.overall_score} 分</strong>
                ${gradeBadge(r.overall_grade)}
              </div>
              <div class="dim" style="margin-top:4px">${escHtml(r.summary_text || '')}</div>
              ${r.inspection_reply ? `<div style="margin-top:6px;padding-top:6px;border-top:1px dashed var(--border)"><strong>${escHtml(r.persona || '人设')}：</strong>${escHtml(r.inspection_reply)}</div>` : '<div class="hint-gray" style="margin-top:4px">等待人设点评</div>'}
            </div>`).join('') : '<div class="dim">还没有英语交卷日报。</div>'}
        </div>
      </div>
    </div>
  `;

  $('btnEngToggleAddExpr').onclick = () => { engAddExprOpen = !engAddExprOpen; renderMain(); };
  if ($('btnEngSaveExpr')) {
    $('btnEngSaveExpr').onclick = async () => {
      const phrase = ($('engNewPhrase').value || '').trim();
      const note = ($('engNewNote').value || '').trim();
      if (!phrase) return;
      const r = await postAction({type: 'eng_add_expression', phrase, note});
      if (r && r.ok) { engAddExprOpen = false; await fetchState(); }
    };
  }
  document.querySelectorAll('[data-del-expr]').forEach(b => {
    b.onclick = async () => { await postAction({type: 'eng_remove_expression', id: b.getAttribute('data-del-expr')}); await fetchState(); };
  });
  document.querySelectorAll('[data-clear-eng-wk]').forEach(b => {
    b.onclick = async () => { await postAction({type: 'clear_weak_item', course: 'english', id: b.getAttribute('data-clear-eng-wk')}); await fetchState(); };
  });
}

"""
