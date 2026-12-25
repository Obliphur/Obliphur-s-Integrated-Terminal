# -*- coding: utf-8 -*-
"""长期课程文学素养视图与细读工作台。"""

JS_LITERATURE = r"""// ---------------- 文学素养视图与交互 ----------------
let litOutlineStage = null;
let litAddOpen = false;
let litRecLoading = false;
let litCoreadBooks = null;
let litJobCallbacks = new Map();

function escHtml(s) {
  return String(s || '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}

function litGenreLabel(gid) {
  const genres = (state.lit_meta && state.lit_meta.genres) || [];
  const hit = genres.find(g => g.id === gid);
  return hit ? hit.label : '自由不限';
}

function litPollJob(jobId, onDone) {
  litJobCallbacks.set(jobId, onDone);
  let failCount = 0;
  const timer = setInterval(async () => {
    if (!litJobCallbacks.has(jobId)) { clearInterval(timer); return; }
    const res = await postAction({type: 'lit_job_status', job_id: jobId});
    const terminal = !res || !res.ok || res.status === 'done' || res.status === 'error';
    if (!res || !res.ok) {
      failCount += 1;
      if (failCount < 2 && !(res && res.error === 'job_not_found')) return;
    }
    if (terminal) {
      clearInterval(timer);
      const cb = litJobCallbacks.get(jobId);
      litJobCallbacks.delete(jobId);
      if (cb) cb(res || {ok: false, status: 'error', error: '任务状态查询失败'});
    }
  }, 1200);
}

function renderLitToday(area) {
  const ls = state.lit_snapshot || {};
  const meta = state.lit_meta || {};
  const genres = meta.genres || [];
  const units = meta.units || [];
  const stages = meta.stages || [];
  const curStage = ls.stage || 0;
  const stMeta = stages.find(s => s.stage === curStage) || stages[0] || {};
  const shelf = ls.bookshelf || [];
  const activeBook = shelf.find(b => b.id === ls.active_book_id) || shelf[0] || null;
  const rTrack = (ls.tracks && ls.tracks.reading) || {unlocked_units: ['0.1'], unit_best_scores: {}};
  const unlocked = new Set(rTrack.unlocked_units || ['0.1']);
  const recs = ls.recommendations || [];
  const rAvg = ls.rubric_avg || {};
  const dimLabels = meta.dim_labels || {comprehension:'文本抓准度', evidence:'原文证据力', craft:'技法与结构眼力', reflection:'独立思辨与输出'};
  const dims = meta.dims || ['comprehension', 'evidence', 'craft', 'reflection'];
  const todaySes = ls.today_sessions || [];
  const weakItems = ls.weak_items || [];
  const latestInsp = ls.latest_inspected;

  const genreOpts = genres.map(g =>
    `<option value="${g.id}" ${g.id === (ls.preferred_genre || 'free') ? 'selected' : ''}>${escHtml(g.label)}</option>`
  ).join('');

  const unitOpts = stages.map(st => {
    const grp = units.filter(u => u.stage === st.stage).map(u => {
      const ok = unlocked.has(u.id);
      const best = (rTrack.unit_best_scores || {})[u.id];
      const tag = best ? ` [${best.score}分]` : (ok ? '' : ' [未解锁]');
      return `<option value="${u.id}" ${ok ? '' : 'disabled'}>${u.id} ${escHtml(u.title)}${tag}</option>`;
    }).join('');
    return `<optgroup label="Stage ${st.stage}">${grp}</optgroup>`;
  }).join('');

  const shelfHtml = shelf.length ? shelf.map(b => {
    const isAct = activeBook && b.id === activeBook.id;
    return `
      <div class="book-item ${isAct ? 'active' : ''}" data-select-book="${escHtml(b.id)}">
        <div>
          <div style="font-weight:600">《${escHtml(b.title)}》 <span class="dim">${escHtml(b.author || '')}</span></div>
          <div class="hint-gray">${escHtml(litGenreLabel(b.genre))}${b.current_chapter ? ' · ' + escHtml(b.current_chapter) : ''} · 已练 ${b.sessions_count || 0} 次</div>
        </div>
        <div class="row">
          ${isAct ? '<span class="badge badge-pass">在读</span>' : ''}
          <button class="btn" data-remove-book="${escHtml(b.id)}" style="padding:3px 8px;font-size:11.5px">移除</button>
        </div>
      </div>`;
  }).join('') : '<div class="dim">书架还是空的——加一本你正在读的书（纪实、非虚构、奇幻、小说都可以），或者先让系统按偏好给你推荐。</div>';

  const addFormHtml = litAddOpen ? `
    <div style="padding:10px;border:1px dashed var(--border);border-radius:8px;display:flex;flex-direction:column;gap:8px;background:var(--bg-sub)">
      <div class="row">
        <input class="input" id="litNewTitle" placeholder="书名（必填，如：江城 / 地海巫师 / 万历十五年）" style="flex:2;min-width:180px" />
        <input class="input" id="litNewAuthor" placeholder="作者（选填）" style="flex:1;min-width:110px" />
      </div>
      <div class="row">
        <select class="select" id="litNewGenre">${genres.map(g => `<option value="${g.id}" ${g.id === (ls.preferred_genre || 'free') ? 'selected' : ''}>${escHtml(g.label)}</option>`).join('')}</select>
        <input class="input" id="litNewChapter" placeholder="当前章节/页码（选填）" style="flex:1" />
        <button class="btn btn-primary" id="btnLitSaveBook">加入书架</button>
        <button class="btn" id="btnLitCancelAdd">取消</button>
      </div>
    </div>` : '';

  const recHtml = (litRecLoading || recs.length) ? `
    <div class="card">
      <div class="card-hdr">
        <div>
          <div class="card-title">✨ 基于书架的系统推荐书目 ${ls.recommendations_source === 'ai' ? '<span class="badge badge-excellent">AI 策展</span>' : (recs.length ? '<span class="badge">本地策展</span>' : '')}</div>
          <div class="hint-gray">结合你的在读书架、偏好方向与当前 Stage ${curStage} 阶段生成${curStage >= 3 ? '（含跨体裁对照位）' : ''}</div>
        </div>
        <button class="btn" id="btnLitRecRefresh" ${litRecLoading ? 'disabled' : ''}>${litRecLoading ? '推荐生成中…' : '换一批推荐'}</button>
      </div>
      ${litRecLoading ? '<div class="dim">正在分析你的书架与 Stage 阶段，挑选延伸书目…</div>' : `
        <div class="rec-grid">
          ${recs.map((r, idx) => `
            <div class="rec-card">
              <div class="row" style="justify-content:space-between">
                <strong>《${escHtml(r.title)}》</strong>
                <div class="row">
                  <span class="pill">${escHtml(r.genre_label || litGenreLabel(r.genre))}</span>
                  ${r.is_contrast ? '<span class="badge badge-excellent">跨体裁对照</span>' : ''}
                </div>
              </div>
              <div class="hint-gray">${escHtml(r.author || '')}</div>
              <div class="dim">${escHtml(r.reason || '')}</div>
              <div class="hint-gray">契合点：${escHtml(r.why_fit || '')}</div>
              <div class="hint-gray">观察提示：${escHtml(r.lens_tip || '')}</div>
              <div class="row" style="margin-top:4px">
                <button class="btn btn-primary" data-adopt-rec="${idx}" style="padding:4px 10px;font-size:12px">+ 加入书架并开读</button>
              </div>
            </div>
          `).join('')}
        </div>`}
    </div>` : '';

  const canExam = !!ls.can_exam;
  const shelfDrawerOpen = !!(litAddOpen || litRecLoading || recs.length);
  const heroTitle = activeBook ? `《${escHtml(activeBook.title)}》` : '自选阅读方向';
  const heroSub = activeBook
    ? `${escHtml(activeBook.author ? activeBook.author + ' · ' : '')}${escHtml(litGenreLabel(activeBook.genre))}${activeBook.current_chapter ? ' · ' + escHtml(activeBook.current_chapter) : ''}`
    : `当前未选书目，将按「${escHtml(litGenreLabel(ls.preferred_genre || 'free'))}」方向提问`;

  const todaySummary = todaySes.length
    ? todaySes.map(s => {
        const bk = (s.meta && s.meta.book_title) ? `《${escHtml(s.meta.book_title)}》` : '自选书目';
        return `${bk}（${s.unit}）：${s.score} 分`;
      }).join(' · ')
    : '今天还没有提交过文学细读';

  area.innerHTML = `
    <div class="gk-hero">
      <div class="gk-hero-info">
        <div class="row" style="gap:8px">
          <span class="pill pill-accent">Stage ${curStage}</span>
          <span class="gk-hero-title">${heroTitle}</span>
        </div>
        <div class="dim">${heroSub}</div>
        ${stMeta.freedom_policy ? `<div class="hint-gray">${escHtml(stMeta.freedom_policy)}</div>` : ''}
      </div>
      <div class="gk-hero-actions">
        <button class="btn btn-ghost btn-sm" id="btnLitAddToggle">+ 添加书籍</button>
        <button class="btn btn-sm" id="btnLitRecommend" ${litRecLoading ? 'disabled' : ''}>${litRecLoading ? '推荐中…' : '推荐书目'}</button>
        <button class="btn btn-primary" id="btnStartLitLesson">开始今日细读</button>
      </div>
    </div>

    <div class="grid-2">
      <div class="card gk-action-card">
        <div class="card-hdr">
          <div class="card-title">今日细读单元</div>
          <span class="pill">Stage ${curStage}</span>
        </div>
        <div class="dim">选择已解锁单元进行 10–15 分钟细读训练，完成后可参加阶段结业考核。</div>
        <div class="row">
          <select class="select" id="litUnitSelect" style="flex:1;min-width:160px">${unitOpts}</select>
        </div>
        <div class="gk-card-foot">
          <button class="btn ${canExam ? 'btn-ok' : ''}" id="btnStartLitExam" ${canExam ? '' : 'disabled'}>Stage ${curStage} 结业考核（${canExam ? '已解锁' : '需先通过 ' + curStage + '.4'}）</button>
        </div>
      </div>

      <div class="card gk-action-card">
        <div class="card-hdr">
          <div class="card-title">四维能力画像</div>
          <span class="pill">${state.has_ai ? 'AI + 硬锚点双层评定' : '本地硬锚点评定'}</span>
        </div>
        <div style="display:flex;flex-direction:column;gap:8px">
          ${dims.map(d => {
            const v = Number(rAvg[d] || 0);
            return `
              <div>
                <div class="row" style="justify-content:space-between;font-size:12px">
                  <span>${escHtml(dimLabels[d] || d)}</span>
                  <span class="dim" style="font-variant-numeric:tabular-nums">${v} / 25</span>
                </div>
                <div class="bar-track" style="margin-top:4px"><div class="bar-fill" style="width:${Math.min(100, v * 4)}%"></div></div>
              </div>`;
          }).join('')}
        </div>
      </div>
    </div>

    <div class="gk-notice-strip ${weakItems.length ? 'is-due' : ''}">
      <div class="row" style="gap:8px;flex:1;min-width:220px">
        <strong>今日交卷</strong>
        <span class="dim">已完成 ${todaySes.length} 次 · ${todaySummary}${weakItems.length ? ` · 待巩固短板 ${weakItems.length} 项` : ''}</span>
      </div>
      <button class="btn btn-sm ${todaySes.length ? 'btn-primary' : ''}" id="btnLitHandin" ${todaySes.length ? '' : 'disabled'}>预览并交卷给当前人设</button>
    </div>

    <details class="gk-details-inline" style="padding:12px 14px;border-radius:0.8rem;background:var(--bg-card)" ${shelfDrawerOpen ? 'open' : ''}>
      <summary>自由书架、荐书与短板追踪（${shelf.length} 本书 · ${weakItems.length} 项短板${latestInsp ? ' · 含最新点评' : ''}）</summary>
      <div class="gk-details-body" style="gap:12px;margin-top:12px">
        <div class="gk-ctrl-bar">
          <div class="gk-ctrl-group">
            <span class="dim">偏好方向</span>
            <select class="select" id="litPrefGenre">${genreOpts}</select>
          </div>
          <div class="gk-ctrl-group">
            ${state.coread_ready ? '<button class="btn btn-sm" id="btnLitImportCoread">从共读导入</button>' : ''}
          </div>
        </div>
        ${addFormHtml}
        <div style="display:flex;flex-direction:column;gap:6px">${shelfHtml}</div>
        ${recHtml}
        <div class="grid-2">
          <div style="background:var(--bg-sub);padding:11px 13px;border-radius:0.65rem;border:1px solid var(--border);display:flex;flex-direction:column;gap:6px">
            <div class="row" style="justify-content:space-between">
              <strong>短板追踪（${weakItems.length}）</strong>
            </div>
            ${weakItems.length ? weakItems.slice(0, 5).map(w => `
              <div class="row" style="justify-content:space-between;background:var(--bg-card);padding:6px 9px;border-radius:7px;border:1px solid var(--border)">
                <span class="dim" style="flex:1">${escHtml(w.prompt)}（${w.wrong_count || 1}次）</span>
                <button class="btn btn-sm" data-clear-lit-weak="${escHtml(w.id)}">已巩固</button>
              </div>`).join('') : '<div class="dim">暂无待巩固短板，保持细读与原文引证。</div>'}
          </div>
          <div style="background:var(--bg-sub);padding:11px 13px;border-radius:0.65rem;border:1px solid var(--border);display:flex;flex-direction:column;gap:6px">
            <div class="row" style="justify-content:space-between">
              <strong>最近检验回复</strong>
              ${latestInsp ? `<span class="hint-gray">${escHtml(latestInsp.persona || '人设')} · ${escHtml(latestInsp.date || '')}</span>` : ''}
            </div>
            ${latestInsp
              ? `<div style="line-height:1.6">${escHtml(latestInsp.inspection_reply || '')}</div>`
              : '<div class="dim">提交今日交卷后，人设检验回复会显示在这里。</div>'}
          </div>
        </div>
      </div>
    </details>
  `;

  // 绑定事件
  const bestDefault = units.filter(u => unlocked.has(u.id)).slice(-1)[0];
  if (bestDefault && $('litUnitSelect')) $('litUnitSelect').value = bestDefault.id;

  $('litPrefGenre').onchange = async () => {
    await postAction({type: 'lit_set_preferred_genre', genre: $('litPrefGenre').value});
    await fetchState();
  };
  $('btnLitAddToggle').onclick = () => { litAddOpen = !litAddOpen; renderMain(); };
  if ($('btnLitCancelAdd')) $('btnLitCancelAdd').onclick = () => { litAddOpen = false; renderMain(); };
  if ($('btnLitSaveBook')) $('btnLitSaveBook').onclick = async () => {
    const title = ($('litNewTitle').value || '').trim();
    if (!title) return;
    await postAction({
      type: 'lit_add_book',
      title,
      author: ($('litNewAuthor').value || '').trim(),
      genre: $('litNewGenre').value,
      current_chapter: ($('litNewChapter').value || '').trim(),
    });
    litAddOpen = false;
    await fetchState();
  };
  if ($('btnLitImportCoread')) $('btnLitImportCoread').onclick = async () => {
    const res = await postAction({type: 'lit_list_coread_books'});
    if (!res || !res.ok || !(res.books || []).length) return;
    const first = res.books[0];
    await postAction({
      type: 'lit_add_book',
      title: first.title,
      author: '',
      genre: ls.preferred_genre || 'free',
      coread_book_id: first.id,
    });
    await fetchState();
  };

  area.querySelectorAll('[data-select-book]').forEach(el => {
    el.onclick = async (ev) => {
      if (ev.target && ev.target.hasAttribute('data-remove-book')) return;
      await postAction({type: 'lit_select_book', book_id: el.getAttribute('data-select-book')});
      await fetchState();
    };
  });
  area.querySelectorAll('[data-remove-book]').forEach(btn => {
    btn.onclick = async (ev) => {
      ev.stopPropagation();
      await postAction({type: 'lit_remove_book', book_id: btn.getAttribute('data-remove-book')});
      await fetchState();
    };
  });

  const triggerRecommend = async (exclude = []) => {
    litRecLoading = true;
    renderMain();
    const res = await postAction({
      type: 'lit_recommend_books',
      preferred_genre: $('litPrefGenre') ? $('litPrefGenre').value : (ls.preferred_genre || 'free'),
      exclude_titles: exclude,
      use_ai: true,
    });
    if (res && res.ok && res.status === 'running' && res.job_id) {
      litPollJob(res.job_id, async () => { litRecLoading = false; await fetchState(); });
    } else {
      litRecLoading = false;
      await fetchState();
    }
  };
  $('btnLitRecommend').onclick = () => triggerRecommend([]);
  if ($('btnLitRecRefresh')) $('btnLitRecRefresh').onclick = () => triggerRecommend(recs.map(r => r.title));

  area.querySelectorAll('[data-adopt-rec]').forEach(btn => {
    btn.onclick = async () => {
      const r = recs[Number(btn.getAttribute('data-adopt-rec'))];
      if (!r) return;
      await postAction({type: 'lit_add_book', title: r.title, author: r.author || '', genre: r.genre || 'free', notes: r.lens_tip || ''});
      await fetchState();
    };
  });

  $('btnStartLitLesson').onclick = () => startLitWorkspace($('litUnitSelect').value, 'lesson');
  $('btnStartLitExam').onclick = () => startLitWorkspace(curStage + '.exam', 'exam');
  $('btnLitHandin').onclick = () => openHandinPreview('literature');
  area.querySelectorAll('[data-clear-lit-weak]').forEach(btn => {
    btn.onclick = async () => {
      await postAction({type: 'clear_weak_item', course: 'literature', id: btn.getAttribute('data-clear-lit-weak')});
      await fetchState();
    };
  });
}

async function startLitWorkspace(unitId, mode = 'lesson', forceAi = false, practiceMode = 'similar', taskType = 'auto', customExcerpt = '') {
  const res = await postAction({type: 'lit_start_session', unit_id: unitId, mode, force_ai: forceAi, practice_mode: practiceMode, task_type: taskType, custom_excerpt: customExcerpt});
  if (!res || !res.ok) { alert((res && res.error) || '暂时无法启动文学练习，请重试。'); return; }
  if (res.status === 'running' && res.job_id) {
    workspace = {
      mode: 'literature',
      loading: true,
      session: {unit_id: unitId, title: '正在生成文学细读练习…', book: {}, questions: [], origin_unit: unitId, trial_only: Boolean(state.stage0_trial_only)},
      chapter: '', excerpt: '', quotesText: '', answers: [], review: '',
      submitting: false, result: null, revisionCount: 0, initialScore: null, prevResult: null,
      exemplar: null, exemplarLoading: false, seenExemplarReview: '',
      jobId: res.job_id,
    };
    renderMain();
    litPollJob(res.job_id, (out) => {
      if (!workspace || workspace.mode !== 'literature' || !workspace.loading || workspace.jobId !== res.job_id) return;
      const sess = out && out.session;
      if (!sess) { workspace = null; renderMain(); return; }
      workspace = {
        mode: 'literature', loading: false, session: sess,
        chapter: sess.source_label || (sess.book && sess.book.current_chapter) || '',
        excerpt: sess.generated_excerpt || '', quotesText: '',
        answers: (sess.questions || []).map(q => ({id: q.id, prompt: q.prompt, dim: q.dim, answer: ''})),
        review: '', submitting: false, result: null, revisionCount: 0, initialScore: null, prevResult: null,
        exemplar: null, exemplarLoading: false, seenExemplarReview: '',
      };
      renderMain();
    });
    return;
  }
  const sess = res.session;
  workspace = {
    mode: 'literature',
    loading: false,
    session: sess,
    chapter: sess.source_label || (sess.book && sess.book.current_chapter) || '',
    excerpt: sess.generated_excerpt || '',
    quotesText: '',
    answers: (sess.questions || []).map(q => ({id: q.id, prompt: q.prompt, dim: q.dim, answer: ''})),
    review: '',
    submitting: false,
    result: null,
    revisionCount: 0,
    initialScore: null,
    prevResult: null,
    exemplar: null,
    exemplarLoading: false,
    seenExemplarReview: '',
  };
  renderMain();
}

function renderLitWorkspace(area) {
  const w = workspace;
  if (w.loading) {
    area.innerHTML = `<div class="card"><div class="card-hdr"><div class="card-title">正在生成新的文学细读练习…</div><button class="btn" id="btnLitExit">返回</button></div><div class="dim">正在按当前 Stage 0 单元目标准备选段与拆解问题…</div></div>`;
    $('btnLitExit').onclick = () => { workspace = null; renderMain(); };
    return;
  }
  const s = w.session;
  const bk = s.book || {};
  const dimLabels = (state.lit_meta && state.lit_meta.dim_labels) || {comprehension:'文本抓准度', evidence:'原文证据力', craft:'技法与结构眼力', reflection:'独立思辨与输出'};

  if (w.result) {
    const r = w.result;
    const bd = r.breakdown || {};
    const gates = r.hard_gate_failed || [];
    const delta = (w.initialScore !== null) ? Math.round((Number(r.score || 0) - Number(w.initialScore)) * 10) / 10 : 0;
    const progPill = (w.revisionCount > 0 && w.initialScore !== null)
      ? `<span class="pill pill-accent">初稿 ${w.initialScore} → 第 ${w.revisionCount} 次修正 ${r.score}（${delta >= 0 ? '+' : ''}${delta}）</span>`
      : '';
    const ex = w.exemplar;
    const exCard = w.exemplarLoading ? `
      <div class="card" style="background:var(--bg-sub)">
        <div class="dim">正在针对你贴出的原文生成示范范例与修正步骤…</div>
      </div>` : (ex ? `
      <div class="card" style="background:var(--bg-sub);border-color:var(--accent)">
        <div class="card-hdr">
          <div class="card-title">📖 针对本段原文的修正示范范例</div>
          <span class="pill">${ex.source === 'ai' ? 'AI 示范' : '本地示范模板'}</span>
        </div>
        <div class="dim"><strong>诊断：</strong>${escHtml(ex.diagnosis || '')}</div>
        <div>
          <strong style="font-size:12.5px">建议修改步骤：</strong>
          <ul style="margin:4px 0 0 18px;padding:0;line-height:1.55" class="dim">
            ${(ex.revision_steps || []).map(st => `<li>${escHtml(st)}</li>`).join('')}
          </ul>
        </div>
        <div style="border-left:3px solid var(--accent);padding-left:10px">
          <div class="hint-gray">示范原句锚点：${escHtml(ex.exemplar_quote || '')}</div>
          <div style="margin-top:4px;line-height:1.6">${escHtml(ex.exemplar_review || '')}</div>
        </div>
        <div>
          <strong style="font-size:12.5px">为什么这样写有效：</strong>
          <ul style="margin:4px 0 0 18px;padding:0;line-height:1.55" class="dim">
            ${(ex.why_it_works || []).map(wt => `<li>${escHtml(wt)}</li>`).join('')}
          </ul>
        </div>
        <div class="hint-gray">提示：参考思路后请用自己的话修正，直接照抄范例会触发防抄袭提醒。</div>
      </div>` : '');

    area.innerHTML = `
      <div class="card">
        <div class="card-hdr">
          <div class="card-title">📊 文学细读评定结果 · ${escHtml(s.unit_id)} ${escHtml(s.title)}</div>
          <div class="row">
            ${progPill}
            <span class="pill">${r.evaluator === 'ai' ? 'AI 客观 Rubric' : '本地硬锚点评定'}</span>
            ${gradeBadge(r.grade)}
          </div>
        </div>
        <div class="row" style="gap:16px">
          <div style="font-size:28px;font-weight:700;color:var(--accent)">${r.score} <span class="dim" style="font-size:14px">/ 100</span></div>
          <div class="dim" style="flex:1">${escHtml(r.feedback || '')}</div>
        </div>
        ${gates.length ? `<div style="padding:8px 10px;border-radius:8px;border:1px solid var(--err);background:var(--err-bg);color:var(--err)">触发硬门槛：${gates.map(escHtml).join('；')}</div>` : ''}
        <div class="grid-2">
          ${['comprehension', 'evidence', 'craft', 'reflection'].map(d => {
            const v = Number(bd[d] || 0);
            return `
              <div style="background:var(--bg-sub);padding:10px;border-radius:8px;border:1px solid var(--border)">
                <div class="row" style="justify-content:space-between"><strong>${escHtml(dimLabels[d] || d)}</strong><span>${v} / 25</span></div>
                <div class="bar-track" style="margin-top:6px"><div class="bar-fill" style="width:${Math.min(100, v * 4)}%"></div></div>
              </div>`;
          }).join('')}
        </div>
        <div class="grid-2">
          <div><strong>亮点</strong><div class="dim">${(r.highlights || []).map(escHtml).join('<br/>') || '暂无'}</div></div>
          <div><strong>待强化</strong><div class="dim">${(r.weaknesses || []).map(escHtml).join('<br/>') || '暂无'}</div></div>
        </div>
        <div class="row">
          <button class="btn btn-primary" id="btnLitRevise">✏️ 基于原稿修正重交</button>
          <button class="btn" id="btnLitExemplar" ${w.exemplarLoading ? 'disabled' : ''}>📖 查看本段原文示范范例</button>
          <div class="spacer"></div>
          <button class="btn" id="btnLitBackToday">${s.trial_only ? '返回 Stage 0' : '返回今日'}</button>
          ${s.trial_only ? '<button class="btn btn-ok" id="btnLitNextPractice">生成新练习</button>' : '<button class="btn btn-ok" id="btnLitGoHandin">预览并交卷（附原文临时参考）</button>'}
        </div>
      </div>
      ${exCard}`;

    $('btnLitRevise').onclick = () => {
      w.prevResult = w.result;
      w.result = null;
      w.revisionCount = (w.revisionCount || 0) + 1;
      renderMain();
    };
    $('btnLitExemplar').onclick = async () => {
      if (w.exemplarLoading) return;
      w.exemplarLoading = true;
      renderMain();
      const quotes = (w.quotesText || '').split(/\r?\n/).map(x => x.trim()).filter(Boolean);
      const payload = {
        unit_id: s.unit_id,
        lens: s.lens,
        genre: s.genre,
        book: s.book || {},
        excerpt: w.excerpt,
        quotes,
        answers: w.answers,
        review: w.review,
      };
      const res = await postAction({type: 'lit_generate_exemplar', payload, grade_result: r, use_ai: true});
      if (res && res.ok && res.status === 'running' && res.job_id) {
        litPollJob(res.job_id, (done) => {
          w.exemplarLoading = false;
          w.exemplar = done.exemplar || null;
          if (w.exemplar && w.exemplar.exemplar_review) w.seenExemplarReview = w.exemplar.exemplar_review;
          renderMain();
        });
      } else if (res && res.ok) {
        w.exemplarLoading = false;
        w.exemplar = res.exemplar || null;
        if (w.exemplar && w.exemplar.exemplar_review) w.seenExemplarReview = w.exemplar.exemplar_review;
        renderMain();
      } else {
        w.exemplarLoading = false;
        renderMain();
      }
    };
    $('btnLitBackToday').onclick = async () => { workspace = null; await fetchState(); };
    if ($('btnLitNextPractice')) $('btnLitNextPractice').onclick = () => startLitWorkspace(s.origin_unit || s.unit_id || '0.1', 'lesson', true);
    if ($('btnLitGoHandin')) $('btnLitGoHandin').onclick = async () => { workspace = null; await fetchState(); openHandinPreview('literature'); };
    return;
  }

  const stEx = s.stage_exemplar || null;
  const stExHtml = stEx ? `
    <details class="lit-details">
      <summary>💡 动笔前看一眼高分范例（Stage ${s.stage} · ${escHtml(stEx.genre_tag || '')}）</summary>
      <div style="margin-top:8px;display:flex;flex-direction:column;gap:6px">
        <div class="hint-gray">示范短段：${escHtml(stEx.sample_excerpt || '')}</div>
        <div class="dim"><span style="color:var(--err)">薄弱写法（易扣分）：</span>${escHtml(stEx.weak_example || '')}</div>
        <div class="dim"><span style="color:var(--ok)">优秀写法（带原句锚定）：</span>${escHtml(stEx.strong_review || '')}</div>
        <div class="hint-gray">${(stEx.why_strong || []).map(escHtml).join(' | ')}</div>
      </div>
    </details>` : '';

  const revBanner = w.prevResult ? `
    <div class="card" style="border-color:var(--warn);background:var(--warn-bg)">
      <div class="card-hdr">
        <div class="card-title">✏️ 正在进行第 ${w.revisionCount} 次修正打磨（上轮 ${w.prevResult.score} 分）</div>
        <span class="pill">原稿已保留，可直接修改后重交</span>
      </div>
      ${(w.prevResult.hard_gate_failed || []).length ? `<div class="dim" style="color:var(--err)">先修硬门槛：${w.prevResult.hard_gate_failed.map(escHtml).join('；')}</div>` : ''}
      ${(w.prevResult.weaknesses || []).length ? `<div class="dim">优先补强：${w.prevResult.weaknesses.map(escHtml).join('；')}</div>` : ''}
      <div class="hint-gray">${escHtml(w.prevResult.feedback || '')}</div>
    </div>` : '';

  area.innerHTML = `
    <div class="card">
      <div class="card-hdr">
        <div>
          <div class="card-title">📖 ${escHtml(s.unit_id)} ${escHtml(s.title)} <span class="pill">${escHtml(s.lens)}</span></div>
          <div class="dim">目标：${escHtml(s.objective)} · 方向：${escHtml(s.genre_label)}（${escHtml(s.genre_focus_hint || '')}）</div>
      ${(s.genre_scaffold && s.genre_scaffold.length) ? `<div class="row" style="margin-top:4px"><span class="hint-gray">本类体裁观察脚手架：</span>${s.genre_scaffold.map(sc => `<span class="pill">${escHtml(sc)}</span>`).join('')}</div>` : ''}
      ${s.weak_gate_prompt ? `<div class="err-banner" style="margin-top:6px">${escHtml(s.weak_gate_prompt)}</div>` : ''}
      ${s.contrast_prompt ? `<div class="ok-banner" style="margin-top:6px">${escHtml(s.contrast_prompt)}</div>` : ''}
        </div>
        <div class="row" style="gap:6px">
          <button class="btn" id="btnLitGenNew">生成新练习</button>
          <button class="btn" id="btnAskLitTeacher">带题问教师</button>
          <button class="btn" id="btnLitExit">返回</button>
        </div>
      </div>
      ${s.trial_only ? '<div class="hint-gray" style="margin-bottom:4px">试学循环模式：结果仅作练习反馈，不计入正式成绩。</div>' : ''}
      ${s.fallback_note ? `<div class="hint-gray" style="color:var(--warn)">${escHtml(s.fallback_note)}</div>` : ''}
      ${(s.weak_reminders || []).length ? `<div class="hint-gray">本次顺带留意短板：${s.weak_reminders.map(escHtml).join('；')}</div>` : ''}
      <div class="row">
        <span class="pill">在读：《${escHtml(bk.title || '自选书目')}》</span>
        <input class="input" id="wsLitChapter" value="${escHtml(w.chapter)}" placeholder="章节/页码（如 第三章 p.42）" style="width:220px" />
        ${(state.coread_ready && bk.coread_book_id) ? `
          <input class="input" id="wsCoreadPage" type="number" min="1" value="1" style="width:76px" />
          <button class="btn" id="btnFetchCoreadPage">拉取共读页原文</button>` : ''}
      </div>
      ${stExHtml}
    </div>
    ${revBanner}

    <div class="card">
      <div class="card-hdr">
        <div class="card-title">1. 贴入本次原文节选</div>
        <span class="hint-gray" id="wsExcerptCount">${w.excerpt.length} 字（至少 50 字；提交时仅作临时上下文给人设核对）</span>
      </div>
      <textarea class="textarea" id="wsLitExcerpt" rows="6" placeholder="把你刚读完的一段原文贴在这里（支持 100–2000 字片段）…">${escHtml(w.excerpt)}</textarea>
      <div class="card-hdr" style="margin-top:4px">
        <div class="card-title" style="font-size:13.5px">摘录 1–3 句原文关键句（每行一句，必须可在上方原文中找到）</div>
      </div>
      <textarea class="textarea" id="wsLitQuotes" rows="3" placeholder="每行摘一句你判断最关键的原话…">${escHtml(w.quotesText)}</textarea>
    </div>

    <div class="card">
      <div class="card-title">2. 细读问答（结合方向切口）</div>
      ${(s.questions || []).map((q, idx) => `
        <div style="display:flex;flex-direction:column;gap:4px">
          <div><strong>Q${idx + 1}. ${escHtml(q.prompt)}</strong> <span class="hint-gray">（${escHtml(q.hint || '')}）</span></div>
          <textarea class="textarea" data-lit-ans="${idx}" rows="3" placeholder="结合原文细节作答…">${escHtml((w.answers[idx] && w.answers[idx].answer) || '')}</textarea>
        </div>`).join('')}
    </div>

    <div class="card">
      <div class="card-hdr">
        <div class="card-title">3. 微短评输出</div>
        <span class="hint-gray" id="wsReviewCount">${w.review.length} / 建议不少于 ${s.min_review_chars || 80} 字</span>
      </div>
      <div class="dim">${escHtml(s.review_prompt || '')}</div>
      <textarea class="textarea" id="wsLitReview" rows="4" placeholder="写下你的微短评…">${escHtml(w.review)}</textarea>
      ${w.submitError ? '<div class="err-banner" role="alert">' + escHtml(w.submitError) + '</div>' : ''}
      <div class="row">
        <button class="btn btn-primary" id="btnLitSubmit" ${w.submitting ? 'disabled' : ''}>${w.submitting ? '正在评定（硬锚点 + Rubric）…' : '提交客观评定'}</button>
      </div>
    </div>
  `;

  if ($('btnAskLitTeacher')) {
    $('btnAskLitTeacher').onclick = () => {
      const s = workspace.session || {};
      const exc = (workspace.excerpt || '').slice(0, 260);
      askTeacherWithContext('literature', '我在文学素养 ' + (s.unit_id || '') + '（' + (s.lens || '') + '）细读下面这段原文时拿不准分析切入点，请先给轻提示：\n' + (exc || '（尚未粘贴原文）'));
    };
  }
  $('btnLitExit').onclick = () => { workspace = null; renderMain(); };
  if ($('btnLitGenNew')) $('btnLitGenNew').onclick = () => startLitWorkspace(s.origin_unit || s.unit_id || '0.1', 'lesson', true);
  $('wsLitChapter').oninput = () => { w.chapter = $('wsLitChapter').value; };
  $('wsLitExcerpt').oninput = () => {
    w.excerpt = $('wsLitExcerpt').value;
    if ($('wsExcerptCount')) $('wsExcerptCount').textContent = `${w.excerpt.trim().length} 字（至少 50 字；提交时仅作临时上下文给人设核对）`;
  };
  $('wsLitQuotes').oninput = () => { w.quotesText = $('wsLitQuotes').value; };
  area.querySelectorAll('[data-lit-ans]').forEach(ta => {
    ta.oninput = () => {
      const i = Number(ta.getAttribute('data-lit-ans'));
      if (w.answers[i]) w.answers[i].answer = ta.value;
    };
  });
  $('wsLitReview').oninput = () => {
    w.review = $('wsLitReview').value;
    if ($('wsReviewCount')) $('wsReviewCount').textContent = `${w.review.trim().length} / 建议不少于 ${s.min_review_chars || 80} 字`;
  };
  if ($('btnFetchCoreadPage')) $('btnFetchCoreadPage').onclick = async () => {
    const pg = Number($('wsCoreadPage').value || 1);
    const res = await postAction({type: 'lit_fetch_coread_page', book_id: bk.coread_book_id, page: pg});
    if (res && res.ok && res.text) {
      w.excerpt = res.text.slice(0, 3500);
      renderMain();
    }
  };
  $('btnLitSubmit').onclick = async () => {
    if (w.submitting) return;
    w.submitting = true;
    w.submitError = '';
    renderMain();
    const quotes = (w.quotesText || '').split(/\r?\n/).map(x => x.trim()).filter(Boolean);
    const payload = {
      unit_id: s.unit_id,
      mode: s.mode,
      lens: s.lens,
      genre: s.genre,
      min_review_chars: s.min_review_chars,
      book: s.book || {},
      chapter: w.chapter,
      excerpt: w.excerpt,
      quotes,
      answers: w.answers,
      review: w.review,
      reference_exemplar: w.seenExemplarReview || '',
      revision_count: w.revisionCount || 0,
      initial_score: w.initialScore,
      prev_score: w.prevResult ? w.prevResult.score : null,
    };
    const res = await postPracticeResult(w, {type: 'lit_submit_session', payload, use_ai: true});
    if (res && res.ok && res.status === 'running' && res.job_id) {
      litPollJob(res.job_id, (done) => {
        if (!workspace || workspace !== w) return;
        w.submitting = false;
        if (done && done.ok && done.result) {
          w.result = done.result;
          if (w.initialScore === null) w.initialScore = w.result.score;
        } else {
          w.submitError = (done && done.error) || '评定失败，请重试';
        }
        renderMain();
      });
    } else if (res && res.ok && res.result) {
      w.submitting = false;
      w.result = res.result;
      if (w.initialScore === null) w.initialScore = w.result.score;
      renderMain();
    } else {
      w.submitting = false;
      w.submitError = (res && res.error) || '评定失败，请重试';
      renderMain();
    }
  };
}

function renderLitOutline(area) {
  const ls = state.lit_snapshot || {};
  const meta = state.lit_meta || {};
  const stages = meta.stages || [];
  const units = meta.units || [];
  const exams = meta.exams || [];
  const rTrack = (ls.tracks && ls.tracks.reading) || {unlocked_units: ['0.1'], unit_best_scores: {}};
  const unlocked = new Set(rTrack.unlocked_units || ['0.1']);
  if (litOutlineStage === null) litOutlineStage = ls.stage || 0;
  const st = stages.find(x => x.stage === litOutlineStage) || stages[0] || {};
  const stUnits = units.filter(u => u.stage === litOutlineStage);
  const stExam = exams.find(e => e.stage === litOutlineStage) || {};
  const canExam = !!((ls.can_exam_by_stage || {})[String(litOutlineStage)]);

  area.innerHTML = `
    <div class="card">
      <div class="card-hdr">
        <div class="tabs">
          ${stages.map(s => `<button type="button" class="tab ${s.stage === litOutlineStage ? 'active' : ''}" data-lit-st="${s.stage}">Stage ${s.stage}</button>`).join('')}
        </div>
        <span class="pill pill-accent">Stage ${litOutlineStage}</span>
      </div>
      <div>
        <div class="card-title">${escHtml(st.title || '')}</div>
        <div class="dim">${escHtml(st.freedom_policy || '')}</div>
        <div class="hint-gray" style="margin-top:4px">阶段目标：${escHtml(st.goal || '')}</div>
      </div>
    </div>
    <div class="grid-2">
      ${stUnits.map(u => {
        const ok = unlocked.has(u.id);
        const best = (rTrack.unit_best_scores || {})[u.id];
        return `
          <div class="card gk-action-card">
            <div class="card-hdr">
              <div class="card-title">${u.id} ${escHtml(u.title)}</div>
              <span class="pill">${escHtml(u.lens)}</span>
            </div>
            <div class="dim">${escHtml(u.objective)}</div>
            <div class="gk-card-foot" style="justify-content:space-between">
              <span>${best ? gradeBadge(best.grade) + ` <span class="dim">${best.score} 分</span>` : `<span class="hint-gray">${ok ? '已解锁' : '未解锁'}</span>`}</span>
              <button class="btn btn-sm btn-primary" data-lit-go="${u.id}" ${ok ? '' : 'disabled'}>开始练习</button>
            </div>
          </div>`;
      }).join('')}
    </div>
    <div class="gk-notice-strip ${canExam ? 'is-due' : ''}">
      <div>
        <strong>${escHtml(stExam.title || '')}</strong>
        <div class="dim">${escHtml(stExam.goal || '')}</div>
      </div>
      <button class="btn btn-sm ${canExam ? 'btn-ok' : ''}" id="btnLitOutlineExam" ${canExam ? '' : 'disabled'}>参加考核</button>
    </div>
  `;
  area.querySelectorAll('[data-lit-st]').forEach(b => {
    b.onclick = () => { litOutlineStage = Number(b.getAttribute('data-lit-st')); renderMain(); };
  });
  area.querySelectorAll('[data-lit-go]').forEach(b => {
    b.onclick = () => startLitWorkspace(b.getAttribute('data-lit-go'), 'lesson');
  });
  if ($('btnLitOutlineExam')) $('btnLitOutlineExam').onclick = () => startLitWorkspace(litOutlineStage + '.exam', 'exam');
}

function renderLitArchive(area) {
  const ls = state.lit_snapshot || {};
  const sessions = ls.recent_sessions || [];
  const reports = ls.reports || [];
  const weakCnt = (ls.weak_items || []).length;
  const shelfCnt = (ls.bookshelf || []).length;
  area.innerHTML = `
    <div class="gk-stat-grid">
      <div class="gk-stat-card"><div class="gk-stat-label">细读记录</div><div class="gk-stat-val">${sessions.length}</div></div>
      <div class="gk-stat-card"><div class="gk-stat-label">交卷档案</div><div class="gk-stat-val">${reports.length}</div></div>
      <div class="gk-stat-card"><div class="gk-stat-label">书架藏书</div><div class="gk-stat-val">${shelfCnt}</div></div>
      <div class="gk-stat-card"><div class="gk-stat-label">待巩固短板</div><div class="gk-stat-val ${weakCnt ? 'is-accent' : ''}">${weakCnt}</div></div>
    </div>
    <div class="grid-2">
      <div class="card">
        <div class="card-hdr">
          <div class="card-title">最近文学细读记录</div>
          <span class="pill">${sessions.length} 条</span>
        </div>
        <div style="display:flex;flex-direction:column;gap:8px">
          ${sessions.length ? sessions.map(s => {
            const m = s.meta || {};
            return `
              <div class="gk-wb-item">
                <div class="row" style="justify-content:space-between">
                  <strong>${m.book_title ? '《' + escHtml(m.book_title) + '》' : '自选书目'} · ${escHtml(s.unit)}</strong>
                  <span>${s.score} 分 ${gradeBadge(s.grade)}</span>
                </div>
                <div class="hint-gray">${escHtml(s.date)} · ${escHtml(litGenreLabel(m.genre || 'free'))} · ${m.evaluator === 'ai' ? 'AI评定' : '本地评定'}${m.revision_count > 0 ? ` · 含 ${m.revision_count} 次修正` : ''}</div>
                ${m.feedback ? `<div class="dim">${escHtml(m.feedback)}</div>` : ''}
              </div>`;
          }).join('') : '<div class="gk-empty">还没有文学细读记录。</div>'}
        </div>
      </div>
      <div class="card">
        <div class="card-hdr">
          <div class="card-title">每日交卷与人设检验档案</div>
          <span class="pill">${reports.length} 份</span>
        </div>
        <div style="display:flex;flex-direction:column;gap:8px">
          ${reports.length ? reports.map(r => `
            <div class="gk-wb-item">
              <div class="row" style="justify-content:space-between">
                <strong>${escHtml(r.date)} · ${r.overall_score} 分</strong>
                ${gradeBadge(r.overall_grade)}
              </div>
              <div class="dim">${escHtml(r.summary_text || '')}</div>
              ${r.inspection_reply ? `<div style="padding-top:6px;border-top:1px dashed var(--border)"><strong>${escHtml(r.persona || '人设')}：</strong>${escHtml(r.inspection_reply)}</div>` : '<div class="hint-gray">等待人设点评</div>'}
            </div>`).join('') : '<div class="gk-empty">还没有文学交卷记录。</div>'}
        </div>
      </div>
    </div>`;
}

"""
