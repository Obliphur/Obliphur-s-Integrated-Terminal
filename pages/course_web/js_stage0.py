# -*- coding: utf-8 -*-
"""Stage 0 融合式多媒介试学工作台（支持局部刷新不丢草稿、TTS、五线谱、虚拟钢琴与即时自查）。"""

JS_STAGE0 = r"""
let stage0Lesson = null;
let stage0Attempts = {};
let stage0Busy = false;
let stage0RequestSeq = 0;

function _s0FormatCitation(cit) {
  if (!cit || typeof cit !== 'object') return '';
  const parts = [cit.author, cit.work ? `《${cit.work}》` : '', cit.edition].filter(Boolean);
  return parts.join(' · ') + (cit.note ? `（${cit.note}）` : '');
}

function _s0RetestCountdown(saved, indepIds) {
  if (!Array.isArray(indepIds) || !indepIds.length) return '';
  const times = [];
  for (const id of indepIds) {
    const r = saved[id];
    const ts = r && (r.submitted_at || r.updated_at);
    if (!ts) return '请先完成本单元全部独立任务。';
    const ms = Date.parse(ts);
    if (Number.isNaN(ms)) return '';
    times.push(ms);
  }
  const dueMs = Math.max(...times) + 24 * 3600 * 1000;
  const rem = dueMs - Date.now();
  if (rem <= 0) return '已满 24 小时，可独立完成延后复测！';
  const hrs = Math.floor(rem / 3600000);
  const mins = Math.ceil((rem % 3600000) / 60000);
  return `复测冷却中：还剩约 ${hrs} 小时 ${mins} 分钟（按首次提交时间计，改错字不会重置）。`;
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
    return `<div class="s0-media-box" style="margin:8px 0;padding:8px;background:#fff;border-radius:8px;overflow-x:auto;border:1px solid var(--border)">
      ${renderStaffSVG(notes, clef, null, null, timeSig, 1)}
      <div class="row" style="margin-top:6px">
        <button class="btn" data-s0-play-notes="${enc}" data-s0-bpm="${bpm}">▶ 试听示范（${bpm} BPM）</button>
        ${p.caption ? `<span class="hint-gray">${escHtml(p.caption)}</span>` : ''}
      </div>
    </div>`;
  }
  if (media.type === 'tts' && p.text) {
    const txt = escHtml(p.text);
    const lang = escHtml(p.lang || 'en-US');
    return `<div class="row" style="margin:6px 0;flex-wrap:wrap">
      <button class="btn" data-s0-tts="${txt}" data-s0-lang="${lang}" data-s0-rate="0.8">慢速 0.8x</button>
      <button class="btn" data-s0-tts="${txt}" data-s0-lang="${lang}" data-s0-rate="1.0">常速 1.0x</button>
      <button class="btn" data-s0-tts="${txt}" data-s0-lang="en-GB" data-s0-rate="0.95">英音</button>
      ${p.hide_text ? '<span class="hint-gray">（听写材料默认隐藏原文）</span>' : ''}
    </div>`;
  }
  if (media.type === 'table' && Array.isArray(p.rows)) {
    return `<div style="overflow-x:auto;margin:8px 0"><table style="width:100%;border-collapse:collapse;font-size:13px">
      ${p.headers ? `<tr>${p.headers.map(h => `<th style="text-align:left;padding:4px 8px;border-bottom:1px solid var(--border)">${escHtml(h)}</th>`).join('')}</tr>` : ''}
      ${p.rows.map(r => `<tr>${r.map(c => `<td style="padding:4px 8px;border-bottom:1px solid var(--border-subtle, var(--border))">${escHtml(c)}</td>`).join('')}</tr>`).join('')}
    </table></div>`;
  }
  return '';
}

function _s0RenderAutoCheckBtn(task, courseId, unitId) {
  const eng = (task.auto_check || {}).engine || 'none';
  if (eng === 'none') return '';
  const labels = {
    quote_anchor: '原句锚点自查',
    word_diff: '听写逐词核对',
    writing_check: '词数与中式表达自查',
    choice: '核对选项',
    rhythm_tap: '节奏自查',
    melody_playback: '旋律自查',
    midi_take: 'MIDI 判分',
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
      ? issues.map(it => `<div class="hint-gray" style="color:var(--warn)">• 发现「${escHtml(it.matched || it.pattern || '')}」：${escHtml(it.tip || it.message || '建议换更自然表达')}</div>`).join('')
      : '<div class="hint-gray" style="color:var(--accent)">未检出常见中式表达。</div>';
    return `<div class="dim">${escHtml(res.message || '')}</div>${issueHtml}`;
  }
  if (eng === 'quote_anchor') {
    const rows = (res.quotes || []).map(q =>
      `<div class="hint-gray">• 「${escHtml((q.quote || '').slice(0, 60))}」 — ${q.anchored ? '已锚定原文' : '未匹配原文'}（相似度 ${Math.round(Number(q.similarity || 0) * 100)}%）</div>`
    ).join('');
    return `<div class="dim">${escHtml(res.message || '')}</div>${rows}`;
  }
  return `<div class="dim">${res.passed ? '通过：' : '提示：'}${escHtml(res.message || '')}</div>`;
}

function renderStage0Trial(area, courseId) {
  if (!stage0Lesson || stage0Lesson.course !== courseId) {
    area.innerHTML = '<div class="card"><div class="card-title">正在准备 Stage 0 试学材料…</div></div>';
    ensureStage0Lesson(courseId);
    return;
  }
  const courseName = {music:'音乐素养',literature:'文学素养',english:'英语素养'}[courseId] || courseId;
  const lesson = stage0Lesson;
  const saved = stage0Attempts || {};
  const catalog = (state.stage0_catalog || {})[courseId] || {};
  const units = Array.isArray(catalog.units) ? catalog.units : [];
  const exam = catalog.exam;
  const summary = (state.stage0_trial_summary || {})[courseId] || {};
  const examReady = Boolean((state.stage0_trial_ready || {})[courseId] || summary.exam_ready);
  const activeId = lesson.unit_id;
  const indepIds = (lesson.independent_tasks || []).map(t => t.id);

  const unitDoneBadge = u => {
    const ids = u.independent_ids || [];
    if (!ids.length) return '';
    const done = ids.filter(id => saved[id] && (saved[id].submitted_at || saved[id].updated_at)).length;
    return ` (${done}/${ids.length})`;
  };

  const taskHtml = (rows, label, retest = false) => (rows || []).map((task, i) => {
    const savedRow = saved[task.id] || {};
    const value = savedRow.answer || '';
    const canShowGuide = Boolean(savedRow.submitted_at || savedRow.updated_at);
    const refOpened = Boolean(savedRow.reference_opened);
    const cit = _s0FormatCitation(task.source_citation);
    const rub = task.rubric_levels || {};
    return `<div class="card" id="s0-card-${escHtml(task.id)}" style="background:var(--bg-sub)">
      <div class="card-hdr">
        <div class="card-title">${escHtml(label)} ${i + 1} · ${escHtml(task.id)}</div>
        <span class="pill" id="s0-badge-${escHtml(task.id)}">${refOpened ? '已看参考' : (canShowGuide ? '已独立提交' : '待作答')}</span>
      </div>
      ${cit ? `<div class="hint-gray" style="margin-bottom:4px">出处：${escHtml(cit)}</div>` : ''}
      ${task.material ? `<div class="dim" style="white-space:pre-wrap;line-height:1.65">${escHtml(task.material)}</div>` : ''}
      ${_s0RenderMedia(task.media, task.id)}
      <div style="font-weight:600;margin:8px 0">${escHtml(task.prompt || '')}</div>
      ${(task.criteria || []).length ? `<div class="hint-gray">自查要点：${task.criteria.map(escHtml).join(' · ')}</div>` : ''}
      ${(rub.fail || rub.pass || rub.excellent) ? `<details class="lit-details" style="margin:6px 0"><summary>查看三档评分量表</summary>
        <div class="hint-gray">• 未达标：${escHtml(rub.fail || '')}</div>
        <div class="hint-gray">• 合格线：${escHtml(rub.pass || '')}</div>
        <div class="hint-gray">• 优秀锚点：${escHtml(rub.excellent || '')}</div>
      </details>` : ''}
      ${retest ? `<div class="pill pill-accent" style="margin:6px 0">${escHtml(_s0RetestCountdown(saved, indepIds) || '延后复测：满 24 小时后可保存')}</div>` : ''}
      <textarea class="textarea" rows="4" id="s0-answer-${escHtml(task.id)}" placeholder="写下你的推理、谱面判断或英文作答">${escHtml(value)}</textarea>
      <div class="row" style="flex-wrap:wrap">
        <button class="btn btn-primary" data-stage0-save="${escHtml(task.id)}" data-stage0-unit="${escHtml(activeId)}">保存作答</button>
        ${_s0RenderAutoCheckBtn(task, courseId, activeId)}
        <button class="btn" id="s0-guide-btn-${escHtml(task.id)}" data-stage0-guide="${escHtml(task.id)}" ${canShowGuide ? '' : 'disabled'}>${canShowGuide ? '查看参考要点' : '提交后可查看参考要点'}</button>
      </div>
      <div id="s0-check-out-${escHtml(task.id)}" style="margin-top:6px"></div>
      <div class="dim" id="s0-guide-${escHtml(task.id)}" style="margin-top:6px;white-space:pre-wrap" hidden>${canShowGuide ? escHtml(task.answer_guidance || '') : ''}</div>
      <div class="hint-gray" id="s0-meta-${escHtml(task.id)}">素材家族：${escHtml(task.material_family || '')} · ${value ? `已保存${(savedRow.history || []).length ? `（修订 ${savedRow.history.length} 次）` : ''}` : '尚无作答记录'}</div>
    </div>`;
  }).join('');

  const conceptsHtml = (lesson.concept_brief || []).length
    ? `<div class="card"><div class="card-title">核心概念与规则卡</div>${lesson.concept_brief.map((c, idx) =>
        `<div style="margin-top:${idx ? 10 : 6}px;padding-top:${idx ? 10 : 0}px;${idx ? 'border-top:1px solid var(--border)' : ''}">
          <div style="font-weight:600">${escHtml(c.title || '')}</div>
          <div class="dim" style="white-space:pre-wrap;line-height:1.65;margin-top:4px">${escHtml(c.body || '')}</div>
          ${_s0RenderMedia(c.media, `cb-${idx}`)}
        </div>`
      ).join('')}</div>`
    : '';

  const ec = lesson.exemplar_contrast || {};
  const ecHtml = (ec.weak && ec.strong)
    ? `<div class="card"><div class="card-title">${escHtml(ec.title || '弱例 vs 强例对照')}</div>
        <div class="grid-2" style="margin-top:6px">
          <div style="padding:8px;border-radius:6px;background:var(--bg-sub)"><div class="hint-gray">常见弱例</div><div class="dim" style="white-space:pre-wrap">${escHtml(ec.weak)}</div></div>
          <div style="padding:8px;border-radius:6px;background:var(--bg-sub)"><div class="hint-gray" style="color:var(--accent)">达标/强例</div><div class="dim" style="white-space:pre-wrap">${escHtml(ec.strong)}</div></div>
        </div>
        ${(ec.shifts || []).length ? `<div class="hint-gray" style="margin-top:6px">${ec.shifts.map(s => `• ${escHtml(s)}`).join('<br>')}</div>` : ''}
      </div>`
    : '';

  const musicToolsHtml = (courseId === 'music')
    ? `<div class="card">
        <div class="card-hdr"><div class="card-title">融合琴键与 Stage 0 启蒙曲库</div><button class="btn" id="s0-toggle-piano">展开/收起虚拟琴键</button></div>
        <div id="s0-piano-box" hidden style="margin:8px 0">${typeof renderVirtualPiano === 'function' ? renderVirtualPiano() : ''}</div>
        <div class="row" style="flex-wrap:wrap;margin-top:6px">
          ${(state.repertoire || []).filter(r => Number(r.stage || 0) === 0).map(r =>
            `<button class="btn" data-s0-fun="${escHtml(r.id)}">${escHtml(r.title_zh || r.title)}（${escHtml(r.composer || '')}）</button>`
          ).join('')}
        </div>
      </div>`
    : '';

  const litToolsHtml = (courseId === 'literature')
    ? `<div class="card"><div class="card-title">延伸迁移 · 自选书目</div><div class="dim">完成本单元经典节选训练后，可用同样的「概括—引文—分析—边界」四步法读你自己的书目章节，并记在下方日常积累中。</div></div>`
    : '';

  area.innerHTML = `
    <div class="card" style="border-color:var(--accent)">
      <div class="card-hdr">
        <div>
          <div class="card-title">${courseName} · Stage 0 完整样板课程</div>
          <div class="dim">共 ${units.length} 个单元 + 综合检验 · 已完成独立题 ${summary.independent_done || 0}/${summary.independent_total || 0} · 隔日复测单元 ${summary.retest_units_done || 0}/${summary.units_total || units.length}${summary.full_complete ? ' · 完整闭环达成' : ''}</div>
        </div>
        <span class="pill pill-accent">${escHtml(stage0Lesson.version || '')}</span>
      </div>
      <div class="row" style="flex-wrap:wrap;gap:6px;margin-top:8px">
        ${units.map(u => `<button class="btn ${u.unit_id===activeId?'btn-primary':''}" data-stage0-unit="${escHtml(u.unit_id)}">${escHtml(u.unit_id)} · ${escHtml(u.title)}${escHtml(unitDoneBadge(u))}</button>`).join('')}
        ${exam ? `<button class="btn ${activeId==='0.exam'?'btn-primary':''}" data-stage0-unit="0.exam" ${examReady?'':'disabled'}>${examReady?'0.exam · 综合检验':'0.exam · 完成独立题后开放'}</button>` : ''}
      </div>
      <div class="hint-gray" id="s0-total-saved" style="margin-top:8px">已保存 ${Object.keys(saved).length} 份试学作答（试学稿与正式成绩分开存储）。</div>
    </div>
    <div class="card">
      <div class="card-hdr">
        <div>
          <div class="card-title">${escHtml(lesson.title || '')}</div>
          <div class="dim">${escHtml(lesson.objective || '')}</div>
          ${lesson.benchmark_ref ? `<div class="hint-gray" style="margin-top:4px">权威对标：${escHtml(lesson.benchmark_ref)}</div>` : ''}
        </div>
        <span class="pill">约 ${Number(lesson.estimated_minutes || 30)} 分钟 · ${Number(lesson.recommended_sessions || 2)} 次</span>
      </div>
      <div class="row" style="flex-wrap:wrap">${(lesson.skill_ids || []).map(x => `<span class="pill">${escHtml(x)}</span>`).join('')}</div>
      ${lesson.entry_check ? `<details class="lit-details" style="margin-top:8px"><summary>前置快速自测</summary><div class="dim">${escHtml(lesson.entry_check.prompt || '')}</div><div class="hint-gray">${escHtml(lesson.entry_check.pass_hint || '')}</div></details>` : ''}
    </div>
    ${conceptsHtml}
    ${ecHtml}
    ${lesson.demo ? `<div class="card">
      <div class="card-title">1 · 看示范</div>
      ${lesson.demo.source_citation ? `<div class="hint-gray" style="margin-top:4px">出处：${escHtml(_s0FormatCitation(lesson.demo.source_citation))}</div>` : ''}
      <div class="dim" style="white-space:pre-wrap;line-height:1.7;margin-top:6px">${escHtml(lesson.demo.material || '')}</div>
      ${_s0RenderMedia(lesson.demo.media, 'demo')}
      <div style="margin-top:8px;white-space:pre-wrap;line-height:1.65">${escHtml(lesson.demo.steps || '')}</div>
      <details class="lit-details"><summary>常见误区</summary><div class="dim">${escHtml(lesson.demo.pitfall || '')}</div></details>
    </div>` : ''}
    ${(lesson.guided_practice || []).length ? `<div class="card"><div class="card-title">2 · 带提示练习</div>${(lesson.guided_practice || []).map((g,i) => {
      const savedRow=saved[g.id]||{};
      const hasGuide=Boolean(savedRow.submitted_at||savedRow.updated_at);
      return `<details class="lit-details"><summary>${i+1}. ${escHtml(g.prompt || '')}</summary>
        ${g.material ? `<div class="dim" style="white-space:pre-wrap;margin:4px 0">${escHtml(g.material)}</div>` : ''}
        ${_s0RenderMedia(g.media, g.id)}
        ${Array.isArray(g.options) ? `<div class="hint-gray" style="margin:4px 0">${g.options.map((op, oi) => `${String.fromCharCode(65+oi)}. ${escHtml(op)}`).join('<br>')}</div>` : ''}
        <div class="hint-gray">提示一：${escHtml(g.hint_1 || '')}</div>
        <div class="hint-gray">提示二：${escHtml(g.hint_2 || '')}</div>
        <textarea class="textarea" rows="2" id="s0-answer-${escHtml(g.id)}" placeholder="先按提示独立尝试">${escHtml(savedRow.answer||'')}</textarea>
        <div class="row" style="flex-wrap:wrap">
          <button class="btn btn-primary" data-stage0-save="${escHtml(g.id)}" data-stage0-unit="${escHtml(activeId)}">保存引导练习</button>
          ${_s0RenderAutoCheckBtn(g, courseId, activeId)}
          <button class="btn" id="s0-guide-btn-${escHtml(g.id)}" data-stage0-guide="${escHtml(g.id)}" ${hasGuide?'':'disabled'}>查看反馈</button>
        </div>
        <div id="s0-check-out-${escHtml(g.id)}" style="margin-top:4px"></div>
        <div class="dim" id="s0-guide-${escHtml(g.id)}" style="white-space:pre-wrap" hidden>${hasGuide?escHtml(g.guidance||''):''}</div>
        <div class="hint-gray" id="s0-meta-${escHtml(g.id)}">${hasGuide ? '已保存' : '未保存'}</div>
      </details>`;
    }).join('')}</div>` : ''}
    <div class="card"><div class="card-title">3 · 独立迁移</div><div class="hint-gray">先独立作答，再决定是否打开参考要点。不同任务使用独立素材家族。</div>${taskHtml(lesson.independent_tasks, '独立任务')}</div>
    <div class="card"><div class="card-title">4 · 延后复测</div><div class="hint-gray">满 24 小时后在全新素材家族完成，修订错别字不会重置倒计时。</div>${taskHtml(lesson.delayed_retests, '复测任务', true)}</div>
    <div class="grid-2">
      <div class="card"><div class="card-title">日常积累</div>${(lesson.daily_collection || []).map((x,i)=>`<div class="dim" style="margin-top:4px">${i+1}. ${escHtml(x)}</div>`).join('')}</div>
      <div class="card"><div class="card-title">设备/情境实践</div>${(lesson.practice || []).map((x,i)=>`<div class="dim" style="margin-top:4px">${i+1}. ${escHtml(x)}</div>`).join('')}</div>
    </div>
    ${musicToolsHtml}
    ${litToolsHtml}
    <div class="card"><div class="hint-gray">素材出处与说明：${(lesson.sources || []).map(x => escHtml([x.citation, x.note].filter(Boolean).join('：'))).join('；')}</div></div>`;

  area.querySelectorAll('[data-stage0-unit]').forEach(btn => btn.onclick = () => loadStage0Lesson(courseId, btn.getAttribute('data-stage0-unit')));
  area.querySelectorAll('[data-s0-tts]').forEach(btn => btn.onclick = () => {
    if (typeof speakEnglish === 'function') {
      speakEnglish(btn.getAttribute('data-s0-tts'), btn.getAttribute('data-s0-lang') || 'en-US', Number(btn.getAttribute('data-s0-rate') || 1.0));
    }
  });
  area.querySelectorAll('[data-s0-play-notes]').forEach(btn => btn.onclick = () => {
    try { _s0PlayNotes(JSON.parse(btn.getAttribute('data-s0-play-notes') || '[]'), Number(btn.getAttribute('data-s0-bpm') || 68)); } catch (e) {}
  });
  const pianoToggle = document.getElementById('s0-toggle-piano');
  if (pianoToggle) pianoToggle.onclick = () => {
    const box = document.getElementById('s0-piano-box');
    if (box) {
      box.hidden = !box.hidden;
      if (!box.hidden && typeof bindVirtualPiano === 'function') {
        bindVirtualPiano(m => _s0PlayNotes([{midi: m, beat: 0, dur: 0.9}], 100), () => {});
      }
    }
  };
  area.querySelectorAll('[data-s0-fun]').forEach(btn => btn.onclick = () => {
    if (typeof startFunPiece === 'function') startFunPiece(btn.getAttribute('data-s0-fun'), 1, false);
  });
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
    if (!answer.trim() || stage0Busy) return;
    stage0Busy = true;
    btn.disabled = true;
    const out = await postAction({type:'stage0_save_attempt',course:courseId,unit_id:unitId,task_id:taskId,answer});
    stage0Busy = false;
    btn.disabled = false;
    if (out?.ok) {
      // 局部刷新当前任务卡，避免重建 DOM 冲掉同页其他未保存草稿
      stage0Attempts[taskId] = out.attempt;
      if (out.summary) {
        state.stage0_trial_summary = state.stage0_trial_summary || {};
        state.stage0_trial_summary[courseId] = out.summary;
        state.stage0_trial_ready = state.stage0_trial_ready || {};
        state.stage0_trial_ready[courseId] = Boolean(out.summary.exam_ready);
      }
      const guideBtn = document.getElementById('s0-guide-btn-' + taskId);
      if (guideBtn) { guideBtn.disabled = false; guideBtn.textContent = '查看参考要点'; }
      const guideDiv = document.getElementById('s0-guide-' + taskId);
      if (guideDiv && out.answer_guidance !== undefined) guideDiv.textContent = out.answer_guidance || '';
      const badge = document.getElementById('s0-badge-' + taskId);
      if (badge) badge.textContent = out.attempt?.reference_opened ? '已看参考' : '已独立提交';
      const meta = document.getElementById('s0-meta-' + taskId);
      const revLen = (out.attempt?.history || []).length;
      if (meta) meta.textContent = `已保存${revLen ? `（修订 ${revLen} 次）` : ''}`;
      const totalSaved = document.getElementById('s0-total-saved');
      if (totalSaved) totalSaved.textContent = `已保存 ${Object.keys(stage0Attempts).length} 份试学作答（试学稿与正式成绩分开存储）。`;
      const examBtn = area.querySelector('button[data-stage0-unit="0.exam"]');
      if (examBtn && out.summary?.exam_ready) {
        examBtn.disabled = false;
        examBtn.textContent = '0.exam · 综合检验';
      }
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
    if (!marked?.ok) return;
    if (marked.attempt) stage0Attempts[taskId] = marked.attempt;
    const badge = document.getElementById('s0-badge-' + taskId);
    if (badge) badge.textContent = '已看参考';
    const target = document.getElementById('s0-guide-' + taskId);
    if (target) target.hidden = !target.hidden;
  });
}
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
