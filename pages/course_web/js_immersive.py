# -*- coding: utf-8 -*-
"""长期课程沉浸式精讲覆盖层与消息流逻辑。"""

JS_IMMERSIVE = r"""let _imGlobalPasteFn = null, _imGlobalKeyFn = null, _imCameraSeq = 0;
function _imRefToUrl(ref) {
  if (!ref) return '';
  const withToken = (u) => {
    if (!u) return '';
    if (u.startsWith('data:') || u.startsWith('blob:') || u.startsWith('http://') || u.startsWith('https://')) return u;
    if (typeof TOKEN === 'undefined' || !TOKEN || u.includes('token=')) return u;
    return u + (u.includes('?') ? '&' : '?') + 'token=' + encodeURIComponent(TOKEN);
  };
  if (typeof ref === 'string') {
    const s = ref.trim();
    if (!s) return '';
    if (s.startsWith('data:') || s.startsWith('blob:') || s.startsWith('http://') || s.startsWith('https://') || s.startsWith('/')) {
      return withToken(s);
    }
    return withToken('/api/course_media/' + s + '?variant=thumb');
  }
  const u = ref.thumb_url || ref.orig_url || (ref.sha256 ? ('/api/course_media/' + ref.sha256 + '?variant=thumb') : (ref.id ? ('/api/course_media/' + ref.id + '?variant=thumb') : ''));
  return withToken(u);
}
function _imExtractImageRefs(obj) {
  if (!obj || typeof obj !== 'object') return [];
  const candidates = [obj.user_image_refs, obj.first_image_refs, obj.image_refs];
  for (const list of candidates) {
    if (Array.isArray(list) && list.length) return list.filter(Boolean);
  }
  return [];
}
function _imAnalyzeImageQuality(src) {
  if (typeof Image === 'undefined') return Promise.resolve({ blur: false, dark: false, glare: false, msg: '' });
  return new Promise(resolve => {
    const img = new Image();
    if (/^https?:\/\//i.test(src) && !src.startsWith(location.origin)) {
      img.crossOrigin = 'anonymous';
    }
    img.onload = () => {
      try {
        const maxSide = 256;
        const scale = Math.min(1, maxSide / Math.max(img.width || 1, img.height || 1));
        const w = Math.max(16, Math.round((img.width || 1) * scale));
        const h = Math.max(16, Math.round((img.height || 1) * scale));
        const c = document.createElement('canvas');
        c.width = w; c.height = h;
        const ctx = c.getContext('2d');
        ctx.drawImage(img, 0, 0, w, h);
        const d = ctx.getImageData(0, 0, w, h).data;
        const gray = new Float32Array(w * h);
        let sum = 0, over = 0;
        for (let i = 0; i < w * h; i++) {
          const g = 0.299 * d[i * 4] + 0.587 * d[i * 4 + 1] + 0.114 * d[i * 4 + 2];
          gray[i] = g; sum += g;
          if (g > 248) over++;
        }
        const mean = sum / (w * h);
        let lapSum = 0, lapSq = 0, cnt = 0;
        for (let y = 1; y < h - 1; y++) {
          for (let x = 1; x < w - 1; x++) {
            const idx = y * w + x;
            const lap = -4 * gray[idx] + gray[idx - 1] + gray[idx + 1] + gray[idx - w] + gray[idx + w];
            lapSum += lap; lapSq += lap * lap; cnt++;
          }
        }
        const lapMean = cnt ? lapSum / cnt : 0;
        const lapVar = cnt ? (lapSq / cnt - lapMean * lapMean) : 999;
        const warns = [];
        if (lapVar < 42) warns.push('可能略模糊');
        if (mean < 72) warns.push('偏暗');
        if (over / (w * h) > 0.35) warns.push('局部过曝/反光');
        resolve(warns);
      } catch (_) { resolve([]); }
    };
    img.onerror = () => resolve([]);
    img.src = src;
  });
}
function _imApplyDocEnhance(ctx, w, h, mode) {
  if (!mode || mode === 'orig') return;
  const imgData = ctx.getImageData(0, 0, w, h);
  const d = imgData.data;
  const grid = 16;
  const gw = Math.ceil(w / grid), gh = Math.ceil(h / grid);
  const bg = new Float32Array(gw * gh);
  for (let gy = 0; gy < gh; gy++) {
    for (let gx = 0; gx < gw; gx++) {
      let maxL = 60;
      const y0 = gy * grid, x0 = gx * grid;
      for (let y = y0; y < Math.min(h, y0 + grid); y += 2) {
        for (let x = x0; x < Math.min(w, x0 + grid); x += 2) {
          const i = (y * w + x) * 4;
          const l = 0.299 * d[i] + 0.587 * d[i + 1] + 0.114 * d[i + 2];
          if (l > maxL) maxL = l;
        }
      }
      bg[gy * gw + gx] = maxL;
    }
  }
  for (let y = 0; y < h; y++) {
    const gy = Math.min(gh - 1, Math.floor(y / grid));
    for (let x = 0; x < w; x++) {
      const gx = Math.min(gw - 1, Math.floor(x / grid));
      const i = (y * w + x) * 4;
      const norm = 240 / Math.max(80, bg[gy * gw + gx]);
      if (mode === 'deshadow') {
        d[i] = Math.min(255, Math.round(d[i] * norm));
        d[i + 1] = Math.min(255, Math.round(d[i + 1] * norm));
        d[i + 2] = Math.min(255, Math.round(d[i + 2] * norm));
      } else if (mode === 'bw') {
        const l = (0.299 * d[i] + 0.587 * d[i + 1] + 0.114 * d[i + 2]) * norm;
        const v = l > 182 ? 255 : (l < 110 ? 0 : Math.round((l - 110) * 255 / 72));
        d[i] = d[i + 1] = d[i + 2] = v;
      }
    }
  }
  ctx.putImageData(imgData, 0, 0);
}
function _imOpenImageEditor(src, opts) {
  if (!src) return;
  const onSave = opts && typeof opts.onSave === 'function' ? opts.onSave : null;
  if (!onSave) return _imOpenImageLightbox(src);
  let pv = document.getElementById('imImgLightbox');
  if (pv) { if (pv._imClose) pv._imClose(); else pv.remove(); }
  pv = document.createElement('div');
  pv.id = 'imImgLightbox';
  pv.style.cssText = 'position:fixed;inset:0;z-index:10050;background:rgba(15,24,20,0.82);display:flex;align-items:center;justify-content:center;padding:18px;cursor:zoom-out';
  pv.innerHTML =
    '<div class="im-editor-panel">' +
      '<div class="im-editor-bar">' +
        '<div class="row" style="gap:6px;flex-wrap:wrap">' +
          '<button type="button" class="btn btn-sm" id="imEdRotL">左转 90°</button>' +
          '<button type="button" class="btn btn-sm" id="imEdRotR">右转 90°</button>' +
          '<button type="button" class="btn btn-sm btn-primary" data-im-ed-mode="orig">原图</button>' +
          '<button type="button" class="btn btn-sm" data-im-ed-mode="deshadow">去阴影</button>' +
          '<button type="button" class="btn btn-sm" data-im-ed-mode="bw">黑白高对比</button>' +
          '<button type="button" class="btn btn-sm" id="imEdClearCrop">重置裁剪</button>' +
        '</div>' +
        '<div class="row" style="gap:6px">' +
          (onSave ? '<button type="button" class="btn btn-sm btn-primary" id="imEdApply">应用并替换</button>' : '') +
          '<button type="button" class="btn btn-sm" id="imEdClose">关闭</button>' +
        '</div>' +
      '</div>' +
      '<div class="im-editor-stage">' +
        '<div class="im-editor-status" id="imEdStatus">图片加载中…</div>' +
        '<canvas id="imEdCanvas" style="display:none"></canvas>' +
      '</div>' +
      '<div class="dim" style="font-size:12px">拖动画面可框选裁剪区域</div>' +
    '</div>';
  document.body.appendChild(pv);
  const canvas = pv.querySelector('#imEdCanvas');
  const statusEl = pv.querySelector('#imEdStatus');
  const ctx = canvas.getContext('2d');
  const img = new Image();
  if (/^https?:\/\//i.test(src) && !src.startsWith(location.origin)) {
    img.crossOrigin = 'anonymous';
  }
  let rot = 0, mode = 'orig', crop = null, dragging = false, startPt = null;
  const applyBtn = pv.querySelector('#imEdApply');
  if (applyBtn) applyBtn.disabled = true;
  const renderClean = (targetCanvas, targetCtx) => {
    const odd = (rot % 180) !== 0;
    const baseW = odd ? img.naturalHeight : img.naturalWidth;
    const baseH = odd ? img.naturalWidth : img.naturalHeight;
    const scale = Math.min(1, 1600 / Math.max(baseW, baseH));
    targetCanvas.width = Math.max(1, Math.round(baseW * scale));
    targetCanvas.height = Math.max(1, Math.round(baseH * scale));
    targetCtx.save();
    targetCtx.translate(targetCanvas.width / 2, targetCanvas.height / 2);
    targetCtx.rotate(rot * Math.PI / 180);
    targetCtx.drawImage(img, -img.naturalWidth * scale / 2, -img.naturalHeight * scale / 2, img.naturalWidth * scale, img.naturalHeight * scale);
    targetCtx.restore();
    _imApplyDocEnhance(targetCtx, targetCanvas.width, targetCanvas.height, mode);
  };
  const draw = () => {
    if (!img.naturalWidth) return;
    renderClean(canvas, ctx);
    if (crop && crop.w > 8 && crop.h > 8) {
      ctx.save();
      ctx.fillStyle = 'rgba(0,0,0,0.45)';
      ctx.fillRect(0, 0, canvas.width, crop.y);
      ctx.fillRect(0, crop.y + crop.h, canvas.width, canvas.height - (crop.y + crop.h));
      ctx.fillRect(0, crop.y, crop.x, crop.h);
      ctx.fillRect(crop.x + crop.w, crop.y, canvas.width - (crop.x + crop.w), crop.h);
      ctx.strokeStyle = '#6fe39c'; ctx.lineWidth = 2;
      ctx.strokeRect(crop.x, crop.y, crop.w, crop.h);
      ctx.restore();
    }
  };
  img.onload = () => {
    if (!img.naturalWidth) {
      if (statusEl) { statusEl.textContent = '图片加载失败，请关闭后重试或重拍'; statusEl.classList.add('is-error'); }
      return;
    }
    if (statusEl) statusEl.style.display = 'none';
    canvas.style.display = 'block';
    if (applyBtn) applyBtn.disabled = false;
    draw();
  };
  img.onerror = () => {
    canvas.style.display = 'none';
    if (statusEl) {
      statusEl.style.display = 'block';
      statusEl.textContent = '图片加载失败，请关闭后重试或重拍';
      statusEl.classList.add('is-error');
    }
    if (applyBtn) applyBtn.disabled = true;
  };
  img.src = src;
  const toCanvasPt = (e) => {
    const r = canvas.getBoundingClientRect();
    return { x: Math.max(0, Math.min(canvas.width, (e.clientX - r.left) * canvas.width / r.width)), y: Math.max(0, Math.min(canvas.height, (e.clientY - r.top) * canvas.height / r.height)) };
  };
  canvas.onmousedown = (e) => { if (!img.naturalWidth) return; dragging = true; startPt = toCanvasPt(e); crop = null; };
  canvas.onmousemove = (e) => {
    if (!dragging || !startPt || !img.naturalWidth) return;
    const p = toCanvasPt(e);
    crop = { x: Math.min(startPt.x, p.x), y: Math.min(startPt.y, p.y), w: Math.abs(p.x - startPt.x), h: Math.abs(p.y - startPt.y) };
    draw();
  };
  const stopDrag = () => { dragging = false; };
  window.addEventListener('mouseup', stopDrag);
  const closeModal = () => { window.removeEventListener('mouseup', stopDrag); pv.remove(); };
  pv._imClose = closeModal;
  pv.onclick = (e) => { if (e.target === pv) closeModal(); };
  pv.querySelector('#imEdRotL').onclick = () => { rot = (rot + 270) % 360; crop = null; draw(); };
  pv.querySelector('#imEdRotR').onclick = () => { rot = (rot + 90) % 360; crop = null; draw(); };
  pv.querySelector('#imEdClearCrop').onclick = () => { crop = null; draw(); };
  pv.querySelector('#imEdClose').onclick = closeModal;
  pv.querySelectorAll('[data-im-ed-mode]').forEach(btn => {
    btn.onclick = () => {
      mode = btn.getAttribute('data-im-ed-mode') || 'orig';
      pv.querySelectorAll('[data-im-ed-mode]').forEach(b => b.classList.toggle('btn-primary', b === btn));
      draw();
    };
  });
  if (applyBtn && onSave) {
    applyBtn.onclick = () => {
      if (!img.naturalWidth) return;
      const full = document.createElement('canvas');
      renderClean(full, full.getContext('2d'));
      let outCanvas = full;
      if (crop && crop.w > 12 && crop.h > 12) {
        const tmp = document.createElement('canvas');
        tmp.width = Math.round(crop.w); tmp.height = Math.round(crop.h);
        tmp.getContext('2d').drawImage(full, crop.x, crop.y, crop.w, crop.h, 0, 0, tmp.width, tmp.height);
        outCanvas = tmp;
      }
      const dataUrl = outCanvas.toDataURL('image/jpeg', 0.92);
      closeModal();
      onSave(dataUrl);
    };
  }
}
// 题图只读查看，不复用需要保存回调的裁剪编辑器。
function _imOpenImageLightbox(src) {
  if (!src) return;
  const existing = document.getElementById('imImgLightbox');
  if (existing) { if (existing._imClose) existing._imClose(); else existing.remove(); }
  const pv = document.createElement('div');
  pv.id = 'imImgLightbox';
  pv.className = 'im-viewer';
  pv.innerHTML = '<div class="im-viewer-panel" role="dialog" aria-modal="true" aria-label="查看题图">' +
    '<div class="im-viewer-bar"><button type="button" class="btn btn-sm" id="imViewClose">关闭</button></div>' +
    '<div class="im-viewer-stage" tabindex="0" aria-label="图片查看区域">' +
      '<div class="im-viewer-content"><img id="imViewImage" alt="题目配图" draggable="false" /></div>' +
      '<div class="im-viewer-status" id="imViewStatus">图片加载中…</div>' +
    '</div></div>';
  document.body.appendChild(pv);
  const stage = pv.querySelector('.im-viewer-stage');
  const img = pv.querySelector('#imViewImage');
  const status = pv.querySelector('#imViewStatus');
  let scale = 1, fit = 1, fitted = true;
  const setScale = (next, x, y) => {
    if (!img.naturalWidth || !img.naturalHeight) return;
    const rect = img.getBoundingClientRect();
    const sx = x == null ? stage.clientWidth / 2 : x;
    const sy = y == null ? stage.clientHeight / 2 : y;
    const sr = stage.getBoundingClientRect();
    const ix = (sr.left + sx - rect.left) / Math.max(1, rect.width);
    const iy = (sr.top + sy - rect.top) / Math.max(1, rect.height);
    scale = Math.max(fit, Math.min(4, next));
    img.style.width = Math.round(img.naturalWidth * scale) + 'px';
    img.style.height = Math.round(img.naturalHeight * scale) + 'px';
    const after = img.getBoundingClientRect();
    stage.scrollLeft += after.left + ix * after.width - sr.left - sx;
    stage.scrollTop += after.top + iy * after.height - sr.top - sy;
    fitted = scale <= fit + 0.001;
    img.style.cursor = fitted ? 'zoom-in' : 'zoom-out';
  };
  const resize = () => {
    if (!img.naturalWidth || !img.naturalHeight) return;
    const wasFitted = fitted;
    fit = Math.min(1, Math.max(1, stage.clientWidth - 16) / img.naturalWidth,
      Math.max(1, stage.clientHeight - 16) / img.naturalHeight);
    setScale(wasFitted ? fit : Math.max(fit, scale));
  };
  const close = () => { window.removeEventListener('resize', resize); pv.remove(); };
  pv._imClose = close;
  pv.onclick = e => { if (e.target === pv) close(); };
  pv.onkeydown = e => { if (e.key === 'Escape') { e.stopPropagation(); close(); } };
  pv.querySelector('#imViewClose').onclick = close;
  img.onload = () => { status.style.display = 'none'; img.style.display = 'block'; resize(); };
  img.onerror = () => { img.style.display = 'none'; status.textContent = '图片加载失败，请关闭后重试'; };
  img.title = '点击切换缩放，Ctrl + 滚轮调整大小';
  img.onclick = e => {
    const r = stage.getBoundingClientRect();
    setScale(fitted ? (fit < 1 ? 1 : 2) : fit, e.clientX - r.left, e.clientY - r.top);
    stage.focus({preventScroll:true});
  };
  stage.addEventListener('wheel', e => {
    if (!img.naturalWidth || (!e.ctrlKey && !e.metaKey)) return;
    e.preventDefault();
    const r = stage.getBoundingClientRect();
    setScale(scale * (e.deltaY < 0 ? 1.2 : 1 / 1.2), e.clientX - r.left, e.clientY - r.top);
  }, {passive:false});
  window.addEventListener('resize', resize);
  img.src = src;
  pv.querySelector('#imViewClose').focus();
}

function _sendImmersiveMessage(promptText, imageData) {
  if (!immersiveMode || immersiveMode.kind === 'check' || immersiveMode.busy || immersiveMode.advancing) return;
  if (immersiveMode.kind === 'practice' && !String(immersiveMode.currentExercise?.stem || '').trim()) return;
  let practiceAxes = null;
  const session = immersiveMode;
  const q = String(promptText || '').trim();
  const img = Array.isArray(imageData) ? imageData : (imageData ? [imageData] : []);
  const imgRefsRaw = Array.isArray(session.pendingImageRefs) ? session.pendingImageRefs.slice() : [];
  // 混合上传按页保留引用和原图，不能把已上传页的缩略图地址当成作答原图。
  const useRefs = imgRefsRaw.some(Boolean);
  const sendImageRefs = !useRefs ? [] : !img.length ? imgRefsRaw.filter(Boolean) :
    img.map((src, i) => imgRefsRaw[i] || {data_url:src});
  const sendImages = useRefs ? [] : img;
  if (session.imageReading || session.cameraBusy || (!q && !img.length)) return;
  if (typeof _checkUnifiedHintConvert === 'function' && _checkUnifiedHintConvert(session, q, img)) return;
  if (typeof pauseTrainingSpan === 'function') pauseTrainingSpan();
  immersiveMode.busy = true;
  immersiveMode.error = '';
  const sendingInput = document.getElementById('imChatInput');
  const sentDraft = sendingInput && sendingInput.value.trim() === q ? sendingInput.value : '';
  if (sendingInput && sentDraft) sendingInput.value = '';
  immersiveMode.draftText = sendingInput?.value || '';
  immersiveMode.followMessages = true;
  immersiveMode.pendingImages = [];
  immersiveMode.pendingImageRefs = [];
  immersiveMode.imageQualityWarns = [];
  const outgoing = { role: 'user', text: q || '（已附上作答/草稿截图）', images: img };
  immersiveMode.messages.push(outgoing);
  const restoreDraft = () => {
    if (typeof resumeTrainingSpan === 'function') resumeTrainingSpan();
    const index = session.messages.indexOf(outgoing);
    if (index < 0) return;
    session.messages.splice(index, 1);
    session.pendingImages = img.concat(session.pendingImages || []);
    session.pendingImageRefs = imgRefsRaw.concat(session.pendingImageRefs || []);
    const input = document.getElementById('imChatInput');
    const current = input ? input.value : session.draftText || '';
    const original = sentDraft || (current ? '' : q);
    session.draftText = current && original && original !== current ? original + '\n' + current : current || original;
    if (input) input.value = session.draftText;
    if (typeof saveImmersiveResume === 'function') saveImmersiveResume(session);
  };
  renderImmersiveOverlay();

  let ctxPrefix = '';
  let turnGuide = '';
  let pendingRefKey = null;
  const jobKind = immersiveMode.kind;
  const jobSubject = immersiveMode.subject;
  const jobModuleId = immersiveMode.moduleId;
  const jobLessonId = jobKind === 'lesson' ? String(immersiveMode.lessonId || '') : '';
  let jobExId = '';
  if (jobKind === 'practice') {
    const curEx = immersiveMode.currentExercise;
    jobExId = (curEx && curEx.id) ? String(curEx.id) : '';
    if (curEx) practiceAxes = [curEx.difficulty, curEx.novelty];
    const stemText = (curEx && questionContext(curEx)) || immersiveMode.refText || '';
    const refKey = (curEx && curEx.id) ? ('id:' + curEx.id) : ('stem:' + stemText);
    const needFullCtx = !!(stemText && immersiveMode.sentRefKey !== refKey);
    const studentText = q || '请查看我附上的手写草稿/作答图片并点评。';
    turnGuide =
      '（若学生给出了最终答案或完整推导，请直接明确判断对错、点评过程并指出卡点；若学生只是求助或卡住，请先给轻提示，不要直接剧透最终答案。' +
      '当且仅当你确认学生已经真正做对/掌握本题、可以进入下一题时，请在回复最末尾单独加上标记 [NEXT_READY]。）';
    if (needFullCtx) {
      pendingRefKey = refKey;
      ctxPrefix = '【当前题目】\n' + stemText +
        '\n\n【学生提问/作答】\n' + studentText;
    } else {
      ctxPrefix = studentText;
    }
  } else if (jobKind === 'lesson') {
    const lsn = immersiveMode.lesson || {};
    const prevL = immersiveMode.prevLesson;
    const allLs = Array.isArray(immersiveMode.lessons) ? immersiveMode.lessons : [];
    const outlineStr = allLs.map(x =>
      '第' + x.index + '节 [' + _lessonKindLabel(x.kind) + '] ' + x.title + (x.id === jobLessonId ? '（当前节）' : (x.status === 'done' ? '（已学）' : ''))
    ).join('\n');
    const lessonKey = 'lesson:' + jobModuleId + ':' + jobLessonId;
    const needLessonCtx = (immersiveMode.sentRefKey !== lessonKey);
    const studentText = q || '请查看我附上的图片或草稿。';
    turnGuide =
      '（【连续微课授课规范】请保持 5–8 分钟轻快节奏，不要一次倾倒过长教科书：\n' +
      '1. 若为开讲：先用 1–2 句自然衔接上一节，再分段讲透本节核心概念/模型/必背条目与易错边界（数学/化学公式请用标准 LaTeX），最后立刻给出 1–2 道极轻量的当堂微检验（概念辨析、一步关键推导或口头复述），等待学生作答；\n' +
      '2. 若学生在回答微检验或追问：明确判断对错并纠正卡点；\n' +
      '3. 当且仅当你确认学生已真正掌握本节微检验、可以通关进入下一节时：在回复末尾附上 2–4 条精炼板书结论，包裹在 [LESSON_NOTE]...[/LESSON_NOTE] 中，并在最末尾单独输出标记 [LESSON_PASS]。）';
    if (needLessonCtx) {
      pendingRefKey = lessonKey;
      const compGuide = lsn.competency_teaching_guidance || (immersiveMode.track && immersiveMode.track.competency_teaching_guidance) || '';
      ctxPrefix =
        '【连续微课上下文】\n' +
        '学科模块：' + (immersiveMode.title || '') + '\n' +
        (compGuide ? '本学科素养教学策略：' + compGuide + '\n' : '') +
        '学习目标：' + (lsn.goal || '') + '\n' +
        (lsn.summary ? ('本节要点：\n' + lsn.summary + '\n') : '') +
        (lsn.pitfall ? ('易错边界：' + lsn.pitfall + '\n') : '') +
        (prevL ? ('上一节衔接：第' + prevL.index + '节《' + prevL.title + '》' + (prevL.note ? ('，板书要点：' + prevL.note) : '') + '\n') : '本节为本章第 1 节。\n') +
        '本章课表：\n' + outlineStr +
        '\n\n【学生发言】\n' + studentText;
    } else {
      ctxPrefix = studentText;
    }
  } else {
    const teachKey = (immersiveMode.title || '') + '\n' + (immersiveMode.refText || '');
    const needTeachCtx = !!(immersiveMode.refText && immersiveMode.sentRefKey !== teachKey);
    const studentText = q || '请看我附上的图片。';
    if (needTeachCtx) {
      pendingRefKey = teachKey;
      ctxPrefix = '【当前精讲条目：' + (immersiveMode.title || '') + '】\n' + (immersiveMode.refText || '') + '\n\n【学生提问】\n' + studentText;
    } else {
      ctxPrefix = studentText;
    }
  }

  const isSameImmersiveContext = () => {
    if (immersiveMode !== session) return false;
    if (immersiveMode.kind !== jobKind || immersiveMode.subject !== jobSubject || immersiveMode.moduleId !== jobModuleId) {
      return false;
    }
    if (jobKind === 'lesson' && jobLessonId && String(immersiveMode.lessonId || '') !== jobLessonId) {
      return false;
    }
    if (jobKind === 'practice' && jobExId) {
      const curNow = immersiveMode.currentExercise;
      const curExId = (curNow && curNow.id) ? String(curNow.id) : '';
      if (curExId && curExId !== jobExId) return false;
    }
    return true;
  };

  const curExForQImg = (jobKind === 'practice')
    ? immersiveMode.currentExercise
    : null;
  const qImageRefs = (curExForQImg && Array.isArray(curExForQImg.question_image_refs)) ? curExForQImg.question_image_refs : [];
  const reviewMode = jobKind === 'practice' ? ((session.reviewMode === 'manual') ? 'manual' : 'auto') : 'manual';
  const reviewCount = (jobKind === 'practice' && reviewMode === 'manual') ? Math.max(1, Math.min(5, Math.round(Number(session.reviewCount || 1) || 1))) : 1;
  postAction({
    type: 'ai_teacher_ask', practice_axes: practiceAxes,
    course: jobSubject,
    unit: jobModuleId,
    prompt: ctxPrefix,
    turn_guide: turnGuide,
    image: sendImages,
    image_refs: sendImageRefs,
    question_image_refs: qImageRefs,
    practice_mode: jobKind === 'practice',
    review_mode: reviewMode,
    review_count: reviewCount,
    lesson_mode: jobKind === 'lesson',
    lesson_id: jobLessonId,
    exercise_id: jobExId,
    session_id: (immersiveMode.trainingSession && immersiveMode.trainingSession.id) || '',
    detached_resume: jobKind === 'practice' && !!immersiveMode.detached,
  }).then(r => {
    if (!r || !r.ok) {
      if (isSameImmersiveContext()) {
        immersiveMode.busy = false;
        restoreDraft();
        immersiveMode.error = (r && r.error) || '发送失败，请先在「模型配置」中设置主教师模型。';
        renderImmersiveOverlay();
      }
      return;
    }
    const jid = r.job_id;
    let finished = false;
    const finish = (res) => {
      if (finished) return;
      finished = true;
      const rawReply = (res && res.exchange && res.exchange.reply) || (res && res.reply) || '（无回复内容）';
      const isConfirmed = !!(res && res.teacher_confirmed);
      const sameCtx = isSameImmersiveContext();
      if (jobKind === 'practice' && isConfirmed && !(res && res.status === 'error')) {
        const subSt = state && state[jobSubject];
        if (subSt && subSt.current_exercise && (!jobExId || String(subSt.current_exercise.id || '') === jobExId)) {
          subSt.current_exercise.teacher_confirmed = true;
        }
        if (!sameCtx) {
          fetchState();
        }
      }
      if (!sameCtx) return;
      immersiveMode.busy = false;
      if (res && res.status === 'error') {
        restoreDraft();
        immersiveMode.error = res.error || '模型调用失败';
      } else {
        resumeTrainingSpan();
        if (pendingRefKey !== null) {
          immersiveMode.sentRefKey = pendingRefKey;
        }
        const reply = rawReply
          .replace(/\[LESSON_NOTE\][\s\S]*?\[\/LESSON_NOTE\]/gi, '')
          .replace(/\[LESSON_PASS\]/gi, '')
          .replace(/\[NEXT_READY\]/gi, '')
          .replace(/\[\[\s*AUTO_REVIEW\s*[:：][\s\S]*?\]\]/gi, '')
          .trim();
        immersiveMode.messages.push({ role: 'ai', text: reply, graded: jobKind === 'practice' && isConfirmed, reviewMeta: (res && res.review_meta) || null });
        if (jobKind === 'lesson' && res) {
          if (res.lesson_note) {
            immersiveMode.noteDraft = res.lesson_note;
            immersiveMode.noteStatus = '已自动沉淀教师板书笔记';
            if (immersiveMode.lesson) immersiveMode.lesson.note = res.lesson_note;
          }
          if (res.lesson_passed) {
            immersiveMode.lessonPassed = true;
            if (immersiveMode.lesson) immersiveMode.lesson.status = 'done';
            if (Array.isArray(immersiveMode.lessons)) {
              const curRow = immersiveMode.lessons.find(x => x.id === jobLessonId);
              if (curRow) {
                curRow.status = 'done';
                if (res.lesson_note) curRow.note = res.lesson_note;
              }
            }
            const nxt = immersiveMode.nextLesson;
            immersiveMode.messages.push({
              role: 'ai',
              text: nxt
                ? ('本节微检验已通关！板书笔记已自动保存到左栏，点击右上角即可无缝进入第 ' + nxt.index + ' 节《' + nxt.title + '》。')
                : '恭喜！本章所有连续微课已全部通关，点击右上角即可直接进入沉浸刷题巩固！',
            });
            fetchState();
          }
        }
        if (jobKind === 'practice' && isConfirmed) {
          immersiveMode.teacherConfirmed = true;
          retireImmersiveResume(jobSubject, jobExId);
          if (immersiveMode.currentExercise) {
            immersiveMode.currentExercise.teacher_confirmed = true;
          }
          if (Array.isArray(immersiveMode.queue) && immersiveMode.queue.length > 0) {
            immersiveMode.messages.push({
              role: 'ai',
              text: '教师已确认本题完成！点击右上角「下一题」即可进入下一题（待练队列剩余 ' + immersiveMode.queue.length + ' 题）。',
            });
          } else {
            immersiveMode.messages.push({
              role: 'ai',
              text: immersiveMode.detached ? '教师已确认本题完成。可返回本机练习。' : '教师已确认本题完成！可在练习设置中调整数量，再点击「AI 生成题目」继续刷题。',
            });
          }
        }
      }
      renderImmersiveOverlay();
    };
    teacherJobCallbacks.set(jid, finish);
    const poll = async () => {
      if (!teacherJobCallbacks.has(jid)) return;
      try {
        const st = await postAction({ type: 'ai_teacher_job_status', job_id: jid });
        if (st && !st.ok) {
          teacherJobCallbacks.delete(jid);
          finish({ status: 'error', error: st.error || '查询教师任务状态失败' });
        } else if (st && st.ok && st.status && st.status !== 'running') {
          teacherJobCallbacks.delete(jid);
          finish(st);
        } else {
          setTimeout(poll, 1200);
        }
      } catch (e) {
        teacherJobCallbacks.delete(jid);
        finish({ status: 'error', error: '网络轮询异常：' + String(e) });
      }
    };
    setTimeout(poll, 1500);
  }).catch(e => {
    if (isSameImmersiveContext()) {
      immersiveMode.busy = false;
      restoreDraft();
      immersiveMode.error = '发送请求异常：' + String(e);
      renderImmersiveOverlay();
    }
  });
}

// CSS 根据当前容器自动限制两侧最小空间；只在当前会话保存手动调整值。
function _imBindDivider(handle, panel, session, question, reset) {
  if (!handle || !panel) return;
  const wide = () => question && getComputedStyle(handle).cursor === 'ew-resize';
  const key = horizontal => question ? (horizontal ? 'questionWidth' : 'questionHeight') : 'composerHeight';
  const size = horizontal => horizontal ? panel.offsetWidth : panel.offsetHeight;
  const set = (horizontal, value) => {
    const field = key(horizontal);
    const prop = question ? (horizontal ? '--question-width' : '--question-height') : 'height';
    if (value == null) {
      panel.style.removeProperty(prop);
      delete session[field];
      reset?.();
    } else {
      panel.style.setProperty(prop, Math.max(0, Math.round(value)) + 'px');
      session[field] = size(horizontal);
      panel.style.setProperty(prop, session[field] + 'px');
    }
  };
  if (question && session.questionWidth) panel.style.setProperty('--question-width', session.questionWidth + 'px');
  if (question && session.questionHeight) panel.style.setProperty('--question-height', session.questionHeight + 'px');
  if (!question && session.composerHeight) panel.style.height = session.composerHeight + 'px';
  const updateAria = () => {
    const horizontal = wide();
    const available = horizontal ? panel.parentElement.clientWidth : panel.parentElement.clientHeight;
    handle.setAttribute('aria-orientation', horizontal ? 'vertical' : 'horizontal');
    handle.setAttribute('aria-valuenow', Math.round(100 * size(horizontal) / Math.max(1, available)));
  };
  handle.onfocus = updateAria;
  handle.ondblclick = () => { set(wide(), null); updateAria(); };
  handle.onkeydown = e => {
    const horizontal = wide();
    const step = horizontal ? {ArrowLeft:-20, ArrowRight:20} : {ArrowUp:-20, ArrowDown:20};
    if (e.key === 'Enter') { e.preventDefault(); handle.ondblclick(); return; }
    if (!step[e.key]) return;
    e.preventDefault();
    set(horizontal, size(horizontal) + (question ? 1 : -1) * step[e.key]);
    updateAria();
  };
  let drag;
  handle.onpointerdown = e => {
    if (e.button !== 0 || drag) return;
    const horizontal = wide();
    const axis = horizontal ? 'clientX' : 'clientY';
    drag = {id:e.pointerId, horizontal, axis, start:e[axis], size:size(horizontal)};
    handle.setPointerCapture(e.pointerId);
  };
  handle.onpointermove = e => {
    if (drag?.id !== e.pointerId || drag.horizontal !== wide()) return;
    set(drag.horizontal, drag.size + (question ? 1 : -1) * (e[drag.axis] - drag.start));
    updateAria();
  };
  handle.onpointerup = handle.onpointercancel = handle.onlostpointercapture = e => {
    if (drag?.id === e.pointerId) drag = null;
  };
  updateAria();
}

function renderImmersiveOverlay() {
  if (!immersiveMode) return;
  // 重绘前先保留输入框草稿与光标位置，避免后台出题/状态刷新清掉用户正在写的内容
  const prevNote = document.getElementById('imLessonNoteInput');
  if (prevNote && immersiveMode && immersiveMode.kind === 'lesson') {
    immersiveMode.noteDraft = prevNote.value;
  }
  const prevInp = document.getElementById('imChatInput');
  const hadFocus = !!(prevInp && document.activeElement === prevInp);
  const prevSelStart = prevInp ? prevInp.selectionStart : null;
  const prevSelEnd = prevInp ? prevInp.selectionEnd : null;
  if (prevInp) immersiveMode.draftText = prevInp.value;

  let root = document.getElementById('immersiveOverlayRoot');
  if (!root) {
    root = document.createElement('div');
    root.id = 'immersiveOverlayRoot';
    root.className = 'immersive-overlay';
    document.body.appendChild(root);
  }
  const m = immersiveMode;
  const sub = (state && state[m.subject]) || {};
  const isCheck = m.kind === 'check';
  const active = isCheck && m.mastery.active;
  const locked = (isCheck && m.busy) || m.cameraBusy || m.imageReading;
  const ex = m.kind === 'practice' ? m.currentExercise : null;
  const isPractice = (m.kind === 'practice');
  const noQuestion = isPractice && !String(ex?.stem || '').trim();
  const exerciseKey = ex?.id || ex?.stem;
  const sameQuestion = isPractice && root._previousExercise === exerciseKey;
  const previousCard = sameQuestion && root.querySelector('.im-question');
  const previousMessages = root.querySelector('#imMessagesBox');
  const keepChat = (!isPractice || sameQuestion) && !m.followMessages && previousMessages &&
    previousMessages.scrollHeight - previousMessages.clientHeight - previousMessages.scrollTop > 24;
  const chatScroll = keepChat ? previousMessages.scrollTop : null;
  const questionScroll = previousCard ? previousCard.scrollTop : 0;
  const solutionOpen = previousCard && previousCard.querySelector('.lit-details[open]');
  m.followMessages = false;
  if (root.dataset.focus !== String(isPractice || isCheck)) {
    root.dataset.focus = String(isPractice || isCheck);
    parent.postMessage({type:'course_focus', active:isPractice || isCheck}, '*');
  }
  const expandedReplies = new Set(Array.from(root.querySelectorAll('[data-reply][open]'), el => el.dataset.reply));
  const optionsOpen = root.querySelector('#imOptions')?.open;
  const isLesson = (m.kind === 'lesson');
  const sendOnCtrlEnter = !!m.ctrlEnterSend;

  const symMap = {
    chemistry: ['⇌', '→', '↑', '↓', 'ΔH', '₂', '₃', '₄', '⁺', '⁻', '·', 'mol/L'],
    biology: ['→', '⁺', '⁻', '₂', 'O₂', 'CO₂', 'ATP', 'DNA'],
    chinese: ['“”', '《》', '——', '①', '②', '③'],
    gaokao_english: ['—', '“”', '①', '②', '③'],
  };
  const chapExprs = (!isCheck && sub.current_index && Array.isArray(sub.current_index.expressions) && sub.current_index.expressions.length)
    ? sub.current_index.expressions
    : null;
  const syms = chapExprs || symMap[m.subject] || ['√', '²', '³', '±', '≤', '≥', '≠', 'π', 'θ', '∞', '∈', '⊆', '∪', '∩', '→'];
  const quickPrompts = isCheck ? [] : isPractice
    ? ['给个轻提示', '检查我这一步', '思路卡住了', '讲讲更简解法']
    : (isLesson
        ? ['开始微检验', '再举个直观例子', '这里没懂，慢一点', '帮我总结本节板书']
        : ['举个例题', '这部分易错点是什么', '帮我画个记忆框架']);

  const divider = (id, label) => '<div class="im-divider" id="' + id + '" role="separator" tabindex="0" ' +
    'aria-label="' + label + '" title="拖动调整' + label + '，双击恢复默认"></div>';
  const composerHtml = divider('imInputResizer', '作答区高度') +
    '<div class="im-composer"><div class="im-tools">' +
      '<div class="row" style="gap:4px;flex-wrap:wrap">' +
        quickPrompts.map(t => '<button class="btn" type="button" style="padding:2px 8px;font-size:11.5px" data-im-quick="' + esc(t) + '"' + (noQuestion ? ' disabled' : '') + '>' + esc(t) + '</button>').join('') +
        '<span style="width:1px;height:14px;background:var(--border);margin:0 2px"></span>' +
        syms.map(s => '<button class="btn" type="button" style="padding:1px 6px;font-size:12px" data-im-sym="' + esc(s) + '">' + esc(s) + '</button>').join('') +
      '</div>' +
      (m.pendingImages?.length
        ? '<div style="display:flex;gap:8px;overflow-x:auto;padding:4px">' +
          m.pendingImages.map((src, i) =>
            '<div class="ac-page" tabindex="0" data-im-thumb="' + i + '" style="flex:none;width:104px">' +
            '<span class="ac-page-badge">P' + (i + 1) + '</span>' +
            '<img data-im-preview="' + i + '" src="' + esc(src) + '" title="点击编辑 / 旋转 / 裁剪 / 去阴影" style="display:block;height:68px;width:100%;object-fit:cover;cursor:zoom-in" />' +
            '<div class="ac-page-ops">' +
              '<button class="btn" type="button" data-im-edit="' + i + '">编</button>' +
              '<button class="btn" type="button" data-im-move="-1" data-im-idx="' + i + '"' + (i === 0 ? ' disabled' : '') + '>←</button>' +
              '<button class="btn" type="button" data-im-move="1" data-im-idx="' + i + '"' + (i === m.pendingImages.length - 1 ? ' disabled' : '') + '>→</button>' +
              '<button class="btn btn-err" type="button" data-im-remove="' + i + '">×</button>' +
            '</div></div>'
          ).join('') + '</div>'
        : '') +
      ((m.imageQualityWarns && m.imageQualityWarns.length)
        ? '<div class="im-soft-warn">画质提示：' + esc(m.imageQualityWarns.join('、')) + '（点击缩略图可旋转/裁剪/去阴影，也可直接提交）</div>'
        : '') +
      (m.cameraOpen
        ? '<div class="im-cam-panel">' +
            '<div class="row" style="gap:6px;flex-wrap:wrap">' +
              '<span style="font-size:12px;font-weight:600">摄像头</span>' +
              '<select class="select" id="imCameraSelect" style="flex:1;min-width:160px;padding:3px 6px;font-size:12px">' +
                ((m.cameraDevices && m.cameraDevices.length)
                  ? m.cameraDevices.map(d => '<option value="' + esc(d.id) + '" ' + (d.id === m.selectedCamera ? 'selected' : '') + '>' + esc(d.name) + '</option>').join('')
                  : '<option value="">默认摄像头</option>') +
              '</select>' +
              '<label style="display:inline-flex;align-items:center;gap:4px;font-size:12px;cursor:pointer">' +
                '<input type="checkbox" id="chkImBurst" ' + (m.burstMode ? 'checked' : '') + ' />连拍</label>' +
              '<button class="btn" type="button" id="btnImCamRefresh" style="padding:2px 8px;font-size:12px">刷新</button>' +
              '<button class="btn btn-primary" type="button" id="btnImCamShot" ' + (m.cameraBusy ? 'disabled' : '') + ' style="padding:2px 10px;font-size:12px">' + (m.cameraBusy ? '拍照中…' : '立即拍照') + '</button>' +
              (m.cameraBusy && String(m.selectedCamera || '').startsWith('phone|') ? '<button class="btn btn-err" type="button" id="btnImCamCancel" style="padding:2px 8px;font-size:12px">取消等待</button>' : '') +
              '<button class="btn" type="button" id="btnImCamClose" style="padding:2px 8px;font-size:12px">收起</button>' +
            '</div>' +
            (m.cameraPreview
              ? '<div class="im-cam-preview">' +
                  '<div class="im-cam-preview-frame" id="imCamPreviewFrame" title="点击放大编辑">' +
                    '<img id="imCamPreviewImg" src="' + esc(m.cameraPreview) + '" alt="拍摄预览" />' +
                    '<div class="im-cam-preview-empty" id="imCamPreviewErr" style="display:none">预览加载失败</div>' +
                  '</div>' +
                  '<div class="im-cam-preview-actions">' +
                    '<button class="btn btn-sm btn-primary" type="button" id="btnImCamUse">使用这张照片</button>' +
                    '<button class="btn btn-sm" type="button" id="btnImCamPreview">编辑/放大</button>' +
                    '<button class="btn btn-sm" type="button" id="btnImCamRetake">重拍</button>' +
                  '</div>' +
                '</div>'
              : '<div class="dim" style="font-size:12px">' + (m.burstMode ? '连拍模式已开启：每次拍照自动追加为 P1/P2/P3…，面板不关闭。' : '选择摄像头后点「立即拍照」（Alt+P），拍完可预览编辑后再用。') + '</div>') +
          '</div>'
        : '') +
      '</div><div class="im-answer">' +
        '<textarea class="textarea" id="imChatInput" rows="2" placeholder="' +
          (sendOnCtrlEnter ? '输入答案/推导，支持 Ctrl+V 贴图（Ctrl+Enter 发送，Enter 换行）…' : '输入答案/推导，支持 Ctrl+V 贴图（Enter 发送，Shift+Enter 换行）…') +
          '" ' + (isCheck ? 'maxlength="8000" aria-label="答案与思路"' : '') + '></textarea>' +
        '<div style="display:flex;flex-direction:column;gap:4px;align-items:stretch">' +
          '<button class="btn btn-primary" type="button" id="btnImSend" ' + (locked || m.busy || noQuestion ? 'disabled' : '') + '>' +
            (isCheck ? '提交作答' : (isPractice ? ((m.reviewMode === 'manual' && Math.max(1, Math.min(5, Math.round(Number(m.reviewCount || 1) || 1))) > 1) ? ('发送（' + Math.max(1, Math.min(5, Math.round(Number(m.reviewCount || 1) || 1))) + ' 次）') : '发送') : '发送')) +
          '</button>' +
          '<div class="row" style="gap:4px;flex-wrap:wrap;justify-content:flex-end">' +
            '<input type="file" id="imImgFile" multiple accept="image/*,.heic,.heif,.bmp,.tif,.tiff" style="display:none" />' +
            '<button class="btn" type="button" id="btnImPickImg" title="上传手写草稿/题目截图" style="padding:2px 7px;font-size:11.5px">贴图</button>' +
            '<button class="btn" type="button" id="btnImCamera" title="选择摄像头并拍照" style="padding:2px 7px;font-size:11.5px">拍照</button>' +
            (isPractice
              ? '<label style="display:inline-flex;align-items:center;gap:3px;font-size:11px;color:var(--text-dim);white-space:nowrap" title="自动模式：普通明确题单路批改，手写歧义或复杂推导追加独立复核，结论冲突再启动仲裁；手动模式可指定 1–5 路并汇总">' +
                  '批改<select class="input" id="imReviewMode" style="width:52px;padding:1px 3px;font-size:11px">' +
                    '<option value="auto"' + (m.reviewMode === 'manual' ? '' : ' selected') + '>自动</option>' +
                    '<option value="manual"' + (m.reviewMode === 'manual' ? ' selected' : '') + '>手动</option>' +
                  '</select>' +
                '</label>' +
                '<label id="imReviewCountWrap" style="display:' + (m.reviewMode === 'manual' ? 'inline-flex' : 'none') + ';align-items:center;gap:3px;font-size:11px;color:var(--text-dim);white-space:nowrap" title="手动模式下并行安排 N 位同记忆评阅员共同批改，最后由主教师汇总回复">' +
                  '<input class="input" id="imReviewCount" type="number" min="1" max="5" value="' + Math.max(1, Math.min(5, Math.round(Number(m.reviewCount || 1) || 1))) + '" style="width:42px;padding:1px 4px;font-size:11.5px;text-align:center" />次' +
                '</label>'
              : '') +
            '<label style="display:inline-flex;align-items:center;gap:3px;font-size:11px;color:var(--text-dim);cursor:pointer;white-space:nowrap" title="勾选后按 Enter 换行，Ctrl+Enter 发送">' +
              '<input type="checkbox" id="chkImCtrlEnter" ' + (sendOnCtrlEnter ? 'checked' : '') + ' />Ctrl+↵' +
            '</label>' +
          '</div>' +
        '</div>' +
      '</div>' +
    '</div>';

  let generationOptions = '';
  let headerRight = isCheck ? checkHeader(m) : '';
  if (isPractice && !m.detached) {
    if (!Array.isArray(m.queue)) m.queue = [];
    const qCnt = m.queue.length;
    const batchVal = Number(m.batchCount || 1);
    generationOptions = _basicModeCtrlHtml(m.subject, sub, m.moduleId) + promptField(m.moduleId) +
      '<label>生成数量 <input class="input" id="imBatchCount" type="number" min="1" max="10" value="' + batchVal + '" style="width:54px" /></label>';
    headerRight =
      (isPendingPractice(m.currentExercise) && m.currentExercise.stem
        ? '<button class="btn" id="btnImSkipQuestion" ' + (m.busy || m.genBusy || m.advancing ? 'disabled' : '') + '>暂存并跳过</button>'
        : '') +
      (!isPendingPractice(m.currentExercise) && qCnt > 0
        ? '<button class="btn btn-ok" id="btnImNextQuestion">下一题</button>'
        : '') +
      '<button class="btn btn-primary" id="btnImNextAI" ' + (m.genBusy ? 'disabled' : '') + '>' +
        (m.genBusy ? ('生成中…') : ('AI 生成题目' + (qCnt ? '（待练 ' + qCnt + '）' : ''))) +
      '</button>';
  } else if (isLesson) {
    const nxtL = m.nextLesson;
    headerRight =
      '<button class="btn" id="btnImLessonWrong" title="将本节微检验卡点记入错题本安排次日复刷">' + (m.wrongLogged ? '已记错题本' : '记入错题本') + '</button>' +
      '<button class="btn" id="btnImLessonToggleDone" title="手动标记本节完成或取消完成">' +
        (m.lessonPassed ? '已完成（标记未完成）' : '手动完成课时') +
      '</button>' +
      (nxtL
        ? '<button class="btn ' + (m.lessonPassed ? 'btn-ok' : 'btn-primary') + '" id="btnImNextLesson">下一节 → 第 ' + nxtL.index + ' 节</button>'
        : '<button class="btn btn-ok" id="btnImLessonToPractice">本章学完 → 去刷题巩固</button>');
  }

  const msgHtml = (m.messages || []).map((msg, idx) => {
    const rm = msg.role !== 'user' && msg.reviewMeta && typeof msg.reviewMeta === 'object' ? msg.reviewMeta : null;
    const rmLabel = rm
      ? (rm.arbitrated ? ('已仲裁 · ' + (rm.calls || 3) + '次') : (rm.escalated ? ('双路一致 · ' + (rm.calls || 2) + '次') : (rm.mode === 'auto' ? '自适应单路' : '')))
      : '';
    const rmBadge = rmLabel
      ? ('<div style="margin-top:6px;font-size:11px;color:var(--text-dim)" title="' + esc(rm.reason || '') + '">[' + esc(rmLabel) + ']</div>')
      : '';
    const content = renderSimpleMd(msg.text);
    const review = isPractice && msg.role === 'ai' && (rm || msg.graded);
    const fold = review && String(msg.text || '').length > 120;
    const feedback = fold
      ? '<details class="im-feedback" data-reply="' + idx + '"' + (expandedReplies.has(String(idx)) ? ' open' : '') +
        '><summary>批改详情</summary>' + content + rmBadge + '</details>'
      : content + rmBadge;
    return '<div class="im-bubble ' + (msg.role === 'user' ? 'user' : 'ai') + (review ? ' im-review' : '') + '">' +
      (msg.images || (msg.image ? [msg.image] : _imExtractImageRefs(msg).map(_imRefToUrl).filter(Boolean))).map(src =>
        '<img src="' + esc(src) + '" style="max-width:100%;max-height:180px;border-radius:6px;margin:0 4px 6px 0" />').join('') +
      (fold ? '<div>' + esc(String(msg.text).trim().split(/\r?\n/)[0].slice(0, 100)) + '…</div>' : '') +
      feedback +
      '</div>';
  }).join('') + (m.busy ? ('<div class="im-bubble ai">' + ((isPractice && m.reviewMode !== 'manual') ? '主教师正在自适应批改…' : ((isPractice && Math.max(1, Math.min(5, Math.round(Number(m.reviewCount || 1) || 1))) > 1) ? ('主教师正在进行 ' + Math.max(1, Math.min(5, Math.round(Number(m.reviewCount || 1) || 1))) + ' 路独立批改并汇总…') : '主教师正在思考…')) + '</div>') : '');

  let bodyHtml = '';
  if (isPractice || isCheck) {
    // 刷题与检验共用题卡和输入栏。
    const exMeta = ex
      ? ((ex.difficulty != null && ex.novelty != null)
          ? ('（难度 ' + ex.difficulty + ' · 创新度 ' + ex.novelty + '）')
          : (ex.difficulty != null ? ('（难度 ' + ex.difficulty + '）') : ''))
      : '';
    const hideSolution = isPractice && !m.teacherConfirmed && isPendingPractice(ex) && _isIndependentCurrentQuestion(m);
    const typeLabels = { choice: '选择题', fill_blank: '填空题', open_ended: '解答题' };
    const typeBadge = ex ? '<span class="badge">' + esc(typeLabels[ex.question_type] || typeLabels.open_ended) + '</span>' : '';
    const questionLabel = ex ? '<span class="im-q-num">第 ' + esc(String(m.questionNumber || ex.number || 1)) + ' 题</span>' : esc(m.title);
    const apBadge = isPractice && typeof _buildAssessmentPlanBadge === 'function' ? _buildAssessmentPlanBadge(m, ex) : '';
    const choiceOptions = ex && ex.question_type === 'choice' && Array.isArray(ex.options)
      ? '<div class="im-choices" style="margin-top:8px;display:grid;gap:5px">' + ex.options.map(option =>
          '<div class="dim"><strong>' + esc(option.label || '') + '.</strong> ' + renderSimpleMd(option.text || '') + '</div>'
        ).join('') + '</div>'
      : '';
    bodyHtml = (m.error ? '<div class="err-banner">' + esc(m.error) + '</div>' : '') +
      '<div class="immersive-stack">' +
      (isCheck && !active ? '' : '<div class="card im-question" tabindex="0" aria-label="题面">' +
        '<div class="card-hdr">' +
          '<div class="card-title">' + questionLabel + exMeta + ' ' + typeBadge + (apBadge ? ' ' + apBadge : '') + '</div>' +
          '<div class="row">' +
            (ex && ex.solution && !hideSolution ? '<details class="lit-details" style="margin:0"><summary>参考解析</summary><div style="margin-top:6px;line-height:1.7">' + renderSimpleMd(ex.solution) + '</div></details>' : '') +
            (ex && !ex.disputed && !m.detached ? '<button class="btn btn-err" id="btnImDispute">标记异议</button>' : '') +
          '</div>' +
        '</div>' +
        promptBadge(ex) + '<div class="im-stem" style="line-height:1.75;user-select:text">' + renderSimpleMd(active ? active.stem : (ex && ex.stem) || m.refText || '暂无题目，点击右上角生成。') + '</div>' +
        (ex ? renderQuestionMediaHtml(ex) : '') + choiceOptions +
      '</div>' + divider('imQuestionResizer', '题面大小')) +
      '<div class="im-chat-col" style="flex:1">' +
        '<div class="im-messages" id="imMessagesBox">' + (isCheck ? checkContent(m) : msgHtml || '<div class="dim">直接在下方发你的最终答案、推导过程，或 Ctrl+V 粘贴手写草稿；主教师会自动结合参考解析帮你判断对错并点评思路。</div>') + '</div>' +
        (isCheck && !active ? '' : composerHtml) +
      '</div>' +
    '</div>';
  } else if (isLesson) {
    // 连续微课模式：左侧章节课表轨道 + 当前节资料 + 持久板书笔记，右侧沉浸互动课堂
    const allLs = Array.isArray(m.lessons) ? m.lessons : [];
    const curL = m.lesson || {};
    const railHtml = '<div class="lesson-rail">' +
      allLs.map(ls => {
        const isCur = ls.id === m.lessonId;
        const isDone = ls.status === 'done';
        const mark = isDone ? '✓' : (isCur ? '●' : String(ls.index));
        return '<button type="button" class="lesson-rail-item ' + (isCur ? 'current' : '') + (isDone ? ' done' : '') + '" data-im-jump-lesson="' + esc(ls.id) + '">' +
          '<span style="min-width:16px;text-align:center">' + esc(mark) + '</span>' +
          '<span style="flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">第 ' + ls.index + ' 节 · ' + esc(ls.title) + '</span>' +
        '</button>';
      }).join('') +
    '</div>';
    const memBox = (curL.kind === 'memory' && Array.isArray(curL.items) && curL.items.length)
      ? '<div style="margin-top:8px;padding:8px;border-radius:6px;background:var(--bg-sub);border:1px solid var(--border)">' +
          '<div style="font-size:12px;font-weight:700;margin-bottom:4px">本节必背条目（' + curL.items.length + ' 条）</div>' +
          curL.items.map((it, i) => '<div style="font-size:12.5px;line-height:1.55;padding:3px 0;border-top:' + (i ? '1px solid var(--border)' : 'none') + '">' + renderSimpleMd(it.summary || it.title || '') + '</div>').join('') +
        '</div>'
      : '';
    const doneLs = allLs.filter(x => x.status === 'done').length;
    const progPct = allLs.length ? Math.round(doneLs / allLs.length * 100) : 0;
    bodyHtml = '<div class="immersive-split">' +
      '<div class="card" style="overflow-y:auto">' +
        '<div class="card-hdr"><div class="card-title" style="font-size:0.95rem">本章连续课表（' + doneLs + '/' + allLs.length + '）</div></div>' +
        '<div class="lesson-rail-prog" aria-hidden="true"><i style="width:' + progPct + '%"></i></div>' +
        railHtml +
        '<div style="border-top:1px solid var(--border);padding-top:8px">' +
          '<div class="row" style="gap:6px;margin-bottom:4px">' +
            '<span class="badge ' + (m.lessonPassed ? 'badge-pass' : '') + '">' + esc(_lessonKindLabel(curL.kind)) + '</span>' +
            '<strong class="lesson-heading">' + esc(curL.title || '') + '</strong>' +
          '</div>' +
          (curL.goal ? '<div class="dim" style="font-size:12.5px"><strong>学习目标：</strong>' + esc(curL.goal) + '</div>' : '') +
          (curL.summary && curL.kind !== 'memory' && curL.summary !== curL.title ? '<div class="lesson-summary">' + renderSimpleMd(curL.summary) + '</div>' : '') +
          (curL.pitfall ? '<div class="dim" style="font-size:12px;margin-top:4px;color:var(--err)"><strong>易错边界：</strong>' + renderSimpleMd(curL.pitfall) + '</div>' : '') +
          memBox +
        '</div>' +
        '<div class="lesson-note-box">' +
          '<div class="row"><strong style="font-size:12.5px">本节板书笔记</strong><div class="spacer"></div>' +
            '<button class="btn" type="button" id="btnImSaveNote" style="padding:2px 8px;font-size:11.5px">保存笔记</button>' +
          '</div>' +
          '<textarea class="textarea" id="imLessonNoteInput" rows="4" placeholder="通关时教师会自动提炼核心板书到这里，也可随时手动补充你的理解…">' + esc(m.noteDraft || '') + '</textarea>' +
          (m.noteStatus ? '<div class="dim" style="font-size:11.5px;color:var(--ok)">' + esc(m.noteStatus) + '</div>' : '') +
        '</div>' +
      '</div>' +
      '<div class="im-chat-col">' +
        (m.error ? '<div class="err-banner" style="margin:10px">' + esc(m.error) + '</div>' : '') +
        '<div class="im-messages" id="imMessagesBox">' + (msgHtml || '<div class="dim">正在为你开启本节微课，稍候教师将承接上一节要点开讲…</div>') + '</div>' +
        composerHtml +
      '</div>' +
    '</div>';
  } else {
    // 知识精讲模式：左侧基础资料 + 右侧 IM 聊天框
    bodyHtml = '<div class="immersive-split">' +
      '<div class="card" style="overflow-y:auto">' +
        '<div class="card-title">' + esc(m.title) + '</div>' +
        '<div class="dim" style="line-height:1.75;user-select:text">' + renderSimpleMd(m.refText || '') + '</div>' +
      '</div>' +
      '<div class="im-chat-col">' +
        (m.error ? '<div class="err-banner" style="margin:10px">' + esc(m.error) + '</div>' : '') +
        '<div class="im-messages" id="imMessagesBox">' + (msgHtml || '<div class="dim">正在准备本条目精讲，或直接在下方追问。</div>') + '</div>' +
        composerHtml +
      '</div>' +
    '</div>';
  }

  root.dataset.subject = m.currentExercise?.course_id || state?.active_course || '';
  const unifiedBarHtml = isPractice && typeof _buildUnifiedBarHtml === 'function' ? _buildUnifiedBarHtml(m) : '';
  const hintConvertBanner = isPractice && typeof _buildHintConvertBanner === 'function' ? _buildHintConvertBanner(m) : '';
  root.innerHTML =
    '<div class="immersive-header">' +
      '<button class="btn" id="btnImExit">← 退出</button>' +
      '<strong style="font-size:15px">' + esc(m.title) + '</strong>' +
      '<div class="spacer"></div>' + headerRight +
    '</div>' + (isPractice ? '<details id="imOptions" class="im-options"' +
      ((optionsOpen ?? !ex?.stem) ? ' open' : '') + '><summary>练习设置 · ' +
      esc(({independent:'独立检验', practice:'辅助练习'})[m.trainingMode] || '智能混合') + '</summary>' +
      unifiedBarHtml + '<div class="row" id="imOptionFields">' + generationOptions + '</div></details>' : unifiedBarHtml) +
      hintConvertBanner + bodyHtml;

  if (isPractice) {
    const fields = root.querySelector('#imOptionFields');
    for (const el of [root.querySelector('#imReviewMode')?.closest('label'), root.querySelector('#imReviewCountWrap')]) {
      if (el) fields.append(el);
    }
    const options = root.querySelector('#imOptions');
    const changedExercise = ex?.stem && root._previousExercise !== exerciseKey;
    if (changedExercise) {
      options.open = false;
      const qCard = root.querySelector('.im-question');
      if (qCard) qCard.classList.add('is-entering');
    }
    root._previousExercise = exerciseKey;
    if (m.trainingDecision?.stop) options.open = true;
    const badge = root.querySelector('.im-mode-badge');
    if (badge) options.querySelector('summary').append(' ', badge);
    const next = root.querySelector('#btnImNextQuestion');
    const generate = root.querySelector('#btnImNextAI');
    const send = root.querySelector('#btnImSend');
    const primary = next || (ex?.stem && isPendingPractice(ex) ? send : generate) || send;
    for (const button of [next, generate, send]) {
      if (button) button.classList.toggle('btn-primary', button === primary);
    }
    if (next) next.classList.remove('btn-ok');
  }

  const box = document.getElementById('imMessagesBox');
  const card = root.querySelector('.im-question');
  if (solutionOpen && card?.querySelector('.lit-details')) card.querySelector('.lit-details').open = true;
  root.querySelectorAll('[data-ac-zoom]').forEach(img => {
    img.onclick = () => _imOpenImageLightbox(img.getAttribute('data-ac-zoom'));
  });

  const appendImage = src => {
    const images = m.pendingImages ||= [];
    if (images.reduce((n, item) => n + item.length, src.length) > 31 * 1024 * 1024) {
      m.error = '图片总大小超限，请压缩或移除部分图片后再添加';
      return false;
    }
    images.push(src);
    return true;
  };
  const appendUploadedImage = async (dataUrl, fileMeta) => {
    const imagesArr = m.pendingImages || (m.pendingImages = []);
    const refsArr = m.pendingImageRefs || (m.pendingImageRefs = []);
    let previewUrl = dataUrl;
    let ref = null;
    try {
      const r = await postAction({ type: 'course_media_upload', data_url: dataUrl, meta: fileMeta || {} });
      if (r && r.ok && r.image_ref) {
        ref = r.image_ref;
        previewUrl = _imRefToUrl(r.thumb_url || ref);
      }
    } catch (_) {}
    if (immersiveMode !== m) return false;
    if (m.pendingImages !== imagesArr || m.pendingImageRefs !== refsArr) return false;
    const images = imagesArr;
    const refs = refsArr;
    if (ref) {
      images.push(previewUrl);
      refs.push(ref);
    } else {
      if (!appendImage(dataUrl)) return false;
      refs.push(null);
    }
    _imAnalyzeImageQuality(previewUrl).then(warns => {
      if (immersiveMode === m && warns.length) {
        m.imageQualityWarns = Array.from(new Set((m.imageQualityWarns || []).concat(warns)));
        renderImmersiveOverlay();
      }
    });
    if (typeof saveImmersiveResume === 'function') saveImmersiveResume(m);
    return true;
  };
  const readImages = async files => {
    if (!files.length || immersiveMode !== m || locked || m.busy || m.advancing) return;
    m.imageReading = true;
    m.error = '';
    renderImmersiveOverlay();
    try {
      for (const file of files) {
        if (file.size > 20 * 1024 * 1024) { m.error = '单张图片不能超过 20 MiB'; continue; }
        const fname = String(file.name || '').toLowerCase();
        const isHeic = fname.endsWith('.heic') || fname.endsWith('.heif') || file.type === 'image/heic' || file.type === 'image/heif';
        const isBmpTiff = fname.endsWith('.bmp') || fname.endsWith('.tif') || fname.endsWith('.tiff') || file.type === 'image/bmp' || file.type === 'image/tiff';
        if (!file.type.startsWith('image/') && !isHeic && !isBmpTiff) {
          m.error = '支持 PNG / JPG / WEBP / GIF / BMP / TIFF / HEIC 图片'; continue;
        }
        const src = await new Promise(resolve => {
          const reader = new FileReader();
          reader.onloadend = () => resolve(reader.result);
          reader.readAsDataURL(file);
        });
        if (immersiveMode !== m) return;
        if (src) {
          await appendUploadedImage(src, { name: String(file.name || '').slice(0, 80), size: file.size || 0, type: file.type || '' });
        } else {
          m.error = isHeic ? 'HEIC 图片暂无法在此浏览器解码，请转为 JPG/PNG 或用手机拍照上传' : '图片读取失败';
        }
      }
    } catch { m.error = '图片读取失败'; }
    finally {
      m.imageReading = false;
      if (immersiveMode === m) renderImmersiveOverlay();
    }
  };

  const inpEl = document.getElementById('imChatInput');
  const composer = root.querySelector('.im-composer');
  const autoResize = () => {
    if (!inpEl || !composer || m.composerHeight) return;
    const answer = composer.querySelector('.im-answer');
    const top = inpEl.scrollTop;
    answer.style.setProperty('--answer-height', '64px');
    const maxHeight = composer.parentElement.clientHeight * 0.45;
    answer.style.setProperty('--answer-height', Math.min(inpEl.scrollHeight + 2, maxHeight) + 'px');
    inpEl.scrollTop = top;
  };
  _imBindDivider(root.querySelector('#imQuestionResizer'), card, m, true);
  _imBindDivider(root.querySelector('#imInputResizer'), composer, m, false, autoResize);
  if (inpEl) {
    inpEl.value = m.draftText || '';
    if (hadFocus) {
      inpEl.focus();
      if (prevSelStart !== null && prevSelEnd !== null) {
        try { inpEl.setSelectionRange(prevSelStart, prevSelEnd); } catch (_) {}
      }
    }
    inpEl.oninput = () => {
      m.draftText = inpEl.value;
      saveImmersiveResume(m);
      autoResize();
    };
    autoResize();
    inpEl.onpaste = (e) => {
      const items = (e.clipboardData && e.clipboardData.items) || [];
      const files = Array.from(items).filter(it => it.type?.startsWith('image/')).map(it => it.getAsFile()).filter(Boolean);
      if (files.length) { e.preventDefault(); readImages(files); }
    };
  }

  if (card) card.scrollTop = questionScroll;
  if (box && (!isCheck || active)) box.scrollTop = chatScroll ?? box.scrollHeight;

  const exit = () => {
    if (locked) return;
    if (typeof _finishUnifiedTrainingOnExit === 'function') _finishUnifiedTrainingOnExit(m);
    if (_imGlobalPasteFn) { window.removeEventListener('paste', _imGlobalPasteFn); _imGlobalPasteFn = null; }
    if (_imGlobalKeyFn) { window.removeEventListener('keydown', _imGlobalKeyFn); _imGlobalKeyFn = null; }
    const saved = flushResume();
    immersiveMode = null;
    const ov = document.getElementById('immersiveOverlayRoot');
    if (ov) { ov.remove(); parent.postMessage({type:'course_focus', active:false}, '*'); }
    if (isCheck) closeLessonCheck();
    saved.then(() => fetchState());
  };
  if (typeof _bindUnifiedBarEvents === 'function') _bindUnifiedBarEvents(m);
  document.getElementById('btnImExit').onclick = exit;
  if (isCheck) bindLessonCheck(root, m, inpEl, exit, locked);
  root.ondragover = (e) => { e.preventDefault(); root.classList.add('im-drop-active'); };
  root.ondragleave = (e) => { if (e.target === root) root.classList.remove('im-drop-active'); };
  root.ondrop = (e) => {
    e.preventDefault();
    root.classList.remove('im-drop-active');
    const files = Array.from((e.dataTransfer && e.dataTransfer.files) || []).filter(f => f.type.startsWith('image/') || /\.(heic|heif|bmp|tiff?)$/i.test(f.name || ''));
    if (files.length) readImages(files);
  };
  if (_imGlobalPasteFn) window.removeEventListener('paste', _imGlobalPasteFn);
  _imGlobalPasteFn = (e) => {
    if (immersiveMode !== m) return;
    if (document.getElementById('imImgLightbox')) return;
    const items = (e.clipboardData && e.clipboardData.items) || [];
    const files = Array.from(items).filter(it => it.type?.startsWith('image/')).map(it => it.getAsFile()).filter(Boolean);
    if (files.length) { e.preventDefault(); readImages(files); }
  };
  window.addEventListener('paste', _imGlobalPasteFn);
  if (_imGlobalKeyFn) window.removeEventListener('keydown', _imGlobalKeyFn);
  _imGlobalKeyFn = (e) => {
    if (immersiveMode !== m) return;
    if (document.getElementById('imImgLightbox')) {
      if (e.key === 'Escape') {
        const lv = document.getElementById('imImgLightbox');
        if (lv) {
          if (typeof lv._imClose === 'function') lv._imClose();
          else lv.remove();
        }
      }
      return;
    }
    if (e.altKey && (e.key === 'p' || e.key === 'P')) {
      e.preventDefault();
      const btnCam = document.getElementById('btnImCamera');
      if (btnCam) btnCam.click();
    } else if ((e.ctrlKey || e.metaKey) && e.key === 'Enter' && (!inpEl || document.activeElement !== inpEl)) {
      if ((m.pendingImages && m.pendingImages.length) && isPractice && document.getElementById('btnImSend')) {
        e.preventDefault();
        document.getElementById('btnImSend').click();
      }
    }
  };
  window.addEventListener('keydown', _imGlobalKeyFn);
  const revModeSel = document.getElementById('imReviewMode');
  const revCntWrap = document.getElementById('imReviewCountWrap');
  const revCntInp = document.getElementById('imReviewCount');
  const syncReviewUi = (normalize) => {
    const mode = (revModeSel && revModeSel.value === 'manual') ? 'manual' : (m.reviewMode === 'manual' ? 'manual' : 'auto');
    if (revModeSel) m.reviewMode = mode;
    if (revCntWrap) revCntWrap.style.display = mode === 'manual' ? 'inline-flex' : 'none';
    const raw = revCntInp ? Number(revCntInp.value) : Number(m.reviewCount || 1);
    const v = Math.max(1, Math.min(5, Math.round(Number.isFinite(raw) && raw > 0 ? raw : 1)));
    m.reviewCount = v;
    if (normalize && revCntInp) revCntInp.value = String(v);
    const sb = document.getElementById('btnImSend');
    if (sb && isPractice && !isCheck) sb.textContent = (mode === 'manual' && v > 1) ? ('发送（' + v + ' 次）') : '发送';
  };
  if (revModeSel) {
    revModeSel.onchange = () => {
      m.reviewMode = revModeSel.value === 'manual' ? 'manual' : 'auto';
      syncReviewUi(true);
    };
  }
  if (revCntInp) {
    revCntInp.oninput = () => syncReviewUi(false);
    revCntInp.onchange = () => syncReviewUi(true);
  }
  const sendNow = () => {
    if (locked || m.busy || m.advancing) return;
    if (noQuestion) return;
    const inp = document.getElementById('imChatInput');
    const val = inp ? inp.value.trim() : '';
    const img = m.pendingImages || [];
    if (isCheck) {
      if (!val && !img.length) { m.error = '请填写答案或附上作答图片'; renderImmersiveOverlay(); return; }
      runLessonCheck(m, 'submit', val);
      return;
    }
    if (!val && !img.length) return;
    flushResume();
    _sendImmersiveMessage(val, img);
  };
  const btnSend = document.getElementById('btnImSend');
  if (btnSend) btnSend.onclick = sendNow;
  if (inpEl) {
    inpEl.onkeydown = (e) => {
      if (e.isComposing || e.keyCode === 229) return;
      if (m.ctrlEnterSend) {
        if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); sendNow(); }
      } else {
        if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); sendNow(); }
      }
    };
  }
  const chkCtrl = document.getElementById('chkImCtrlEnter');
  if (chkCtrl) {
    chkCtrl.onchange = () => {
      m.ctrlEnterSend = !!chkCtrl.checked;
      renderImmersiveOverlay();
    };
  }
  const btnPickImg = document.getElementById('btnImPickImg');
  const fileImg = document.getElementById('imImgFile');
  if (btnPickImg && fileImg) {
    btnPickImg.onclick = () => fileImg.click();
    fileImg.onchange = () => {
      const files = Array.from(fileImg.files || []);
      fileImg.value = '';
      readImages(files);
    };
  }
  const openImgPreviewModal = (src, idx) => {
    if (!src) return;
    const origImg = idx != null && Array.isArray(m.pendingImages) ? m.pendingImages[idx] : undefined;
    const original = idx != null ? _normalizeImageRef(m.pendingImageRefs?.[idx])?.orig_url : null;
    _imOpenImageEditor(original ? _mediaUrlWithToken(original) : src, idx != null ? {
      onSave: async (newDataUrl) => {
        if (immersiveMode !== m) return;
        let preview = newDataUrl;
        let ref = null;
        try {
          const r = await postAction({ type: 'course_media_upload', data_url: newDataUrl, meta: { edited: true } });
          if (r && r.ok && r.image_ref) { ref = r.image_ref; preview = _imRefToUrl(r.thumb_url || ref); }
        } catch (_) {}
        if (immersiveMode !== m) return;
        if (idx != null && m.pendingImages && m.pendingImages[idx] === origImg) {
          m.pendingImages[idx] = preview;
          if (Array.isArray(m.pendingImageRefs)) m.pendingImageRefs[idx] = ref;
          if (typeof saveImmersiveResume === 'function') saveImmersiveResume(m);
          renderImmersiveOverlay();
        }
      },
    } : null);
  };
  root.querySelectorAll('[data-im-preview]').forEach(el => {
    const i = Number(el.dataset.imPreview);
    el.onclick = () => openImgPreviewModal(m.pendingImages[i], i);
  });
  root.querySelectorAll('[data-im-edit]').forEach(el => {
    const i = Number(el.dataset.imEdit);
    el.onclick = () => openImgPreviewModal(m.pendingImages[i], i);
  });
  root.querySelectorAll('[data-im-move]').forEach(el => {
    el.onclick = () => {
      if (locked) return;
      const idx = Number(el.dataset.imIdx);
      const dir = Number(el.dataset.imMove);
      const to = idx + dir;
      if (to < 0 || to >= m.pendingImages.length) return;
      const tmp = m.pendingImages[idx]; m.pendingImages[idx] = m.pendingImages[to]; m.pendingImages[to] = tmp;
      if (Array.isArray(m.pendingImageRefs)) {
        const rt = m.pendingImageRefs[idx]; m.pendingImageRefs[idx] = m.pendingImageRefs[to]; m.pendingImageRefs[to] = rt;
      }
      if (typeof saveImmersiveResume === 'function') saveImmersiveResume(m);
      renderImmersiveOverlay();
    };
  });
  root.querySelectorAll('[data-im-remove]').forEach(el => {
    el.onclick = () => {
      if (locked) return;
      const idx = Number(el.dataset.imRemove);
      m.pendingImages.splice(idx, 1);
      if (Array.isArray(m.pendingImageRefs)) m.pendingImageRefs.splice(idx, 1);
      if (typeof saveImmersiveResume === 'function') saveImmersiveResume(m);
      renderImmersiveOverlay();
    };
  });
  root.querySelectorAll('[data-im-thumb]').forEach(el => {
    el.onkeydown = (e) => {
      const idx = Number(el.dataset.imThumb);
      if (e.key === 'Delete' || e.key === 'Backspace') {
        e.preventDefault();
        m.pendingImages.splice(idx, 1);
        if (Array.isArray(m.pendingImageRefs)) m.pendingImageRefs.splice(idx, 1);
        if (typeof saveImmersiveResume === 'function') saveImmersiveResume(m);
        renderImmersiveOverlay();
      } else if (e.key === 'ArrowLeft' && idx > 0) {
        e.preventDefault();
        const t = m.pendingImages[idx]; m.pendingImages[idx] = m.pendingImages[idx - 1]; m.pendingImages[idx - 1] = t;
        if (Array.isArray(m.pendingImageRefs)) { const rt = m.pendingImageRefs[idx]; m.pendingImageRefs[idx] = m.pendingImageRefs[idx - 1]; m.pendingImageRefs[idx - 1] = rt; }
        renderImmersiveOverlay();
      } else if (e.key === 'ArrowRight' && idx < m.pendingImages.length - 1) {
        e.preventDefault();
        const t = m.pendingImages[idx]; m.pendingImages[idx] = m.pendingImages[idx + 1]; m.pendingImages[idx + 1] = t;
        if (Array.isArray(m.pendingImageRefs)) { const rt = m.pendingImageRefs[idx]; m.pendingImageRefs[idx] = m.pendingImageRefs[idx + 1]; m.pendingImageRefs[idx + 1] = rt; }
        renderImmersiveOverlay();
      } else if (e.key === 'r' || e.key === 'R') {
        e.preventDefault();
        openImgPreviewModal(m.pendingImages[idx], idx);
      }
    };
  });
  const chkBurst = document.getElementById('chkImBurst');
  if (chkBurst) chkBurst.onchange = () => { m.burstMode = !!chkBurst.checked; renderImmersiveOverlay(); };
  const closeCameraPanel = () => {
    if (m.cameraBusy) {
      _imCameraSeq++;
      m.cameraBusy = false;
    }
    m.cameraOpen = false;
    renderImmersiveOverlay();
  };
  const loadCameraDevices = async () => {
    try {
      const r = await postAction({ type: 'camera_devices' });
      if (immersiveMode !== m) return;
      if (r && r.ok && Array.isArray(r.devices)) {
        m.cameraDevices = r.devices;
        if (!m.selectedCamera && r.devices.length) m.selectedCamera = r.devices[0].id;
      }
    } catch (_) {}
    if (immersiveMode !== m || !m.cameraOpen) return;
    renderImmersiveOverlay();
  };
  const btnCamera = document.getElementById('btnImCamera');
  if (btnCamera) {
    btnCamera.onclick = async () => {
      if (m.cameraOpen) {
        closeCameraPanel();
        return;
      }
      m.cameraOpen = true;
      if (!m.cameraDevices || !m.cameraDevices.length) {
        renderImmersiveOverlay();
        await loadCameraDevices();
      } else {
        renderImmersiveOverlay();
      }
    };
  }
  const camSel = document.getElementById('imCameraSelect');
  if (camSel) {
    camSel.onchange = () => { m.selectedCamera = camSel.value; };
  }
  const btnCamRefresh = document.getElementById('btnImCamRefresh');
  if (btnCamRefresh) btnCamRefresh.onclick = () => loadCameraDevices();
  const btnCamClose = document.getElementById('btnImCamClose');
  if (btnCamClose) btnCamClose.onclick = closeCameraPanel;
  const btnCamCancel = document.getElementById('btnImCamCancel');
  if (btnCamCancel) btnCamCancel.onclick = () => {
    _imCameraSeq++;
    m.cameraBusy = false;
    m.error = '已取消等待手机回传';
    renderImmersiveOverlay();
  };
  const doCameraShot = async () => {
    if (locked || m.busy || m.advancing) return;
    const seq = ++_imCameraSeq;
    m.cameraBusy = true; m.error = ''; renderImmersiveOverlay();
    try {
      const r = await postAction({ type: 'camera_capture', camera: m.selectedCamera || '', store_media: true });
      if (seq !== _imCameraSeq || immersiveMode !== m) return;
      if (r && (r.waiting_user_tap || r.status === 'waiting_user_tap')) {
        m.error = '已通知手机，请在手机端点击通知完成拍照';
      } else if (r && r.ok && (r.image_ref || r.image)) {
        if (m.burstMode) {
          if (r.image_ref) {
            (m.pendingImages ||= []).push(_imRefToUrl(r.thumb_url || r.image_ref));
            (m.pendingImageRefs ||= []).push(r.image_ref);
            if (typeof saveImmersiveResume === 'function') saveImmersiveResume(m);
          } else if (r.image) {
            await appendUploadedImage(r.image, { source: 'camera-burst' });
            if (seq !== _imCameraSeq || immersiveMode !== m) return;
          }
          m.cameraPreview = '';
        } else {
          m.cameraPreview = r.image || _imRefToUrl(r.orig_url || r.thumb_url || r.image_ref);
          m.cameraPreviewRef = r.image_ref || null;
        }
      } else {
        m.error = (r && r.error) || '拍照失败，请检查摄像头权限或切换设备。';
      }
    } catch (e) {
      if (seq !== _imCameraSeq) return;
      m.error = '拍照请求异常：' + String((e && e.message) || e);
    }
    if (seq !== _imCameraSeq) return;
    m.cameraBusy = false;
    renderImmersiveOverlay();
  };
  const btnCamShot = document.getElementById('btnImCamShot');
  if (btnCamShot) btnCamShot.onclick = doCameraShot;
  const btnCamRetake = document.getElementById('btnImCamRetake');
  if (btnCamRetake) btnCamRetake.onclick = doCameraShot;
  const camPreviewFrame = document.getElementById('imCamPreviewFrame');
  const camPreviewImg = document.getElementById('imCamPreviewImg');
  const camPreviewErr = document.getElementById('imCamPreviewErr');
  const openCamPreviewEditor = () => {
    if (!m.cameraPreview) return;
    const origPreview = m.cameraPreview;
    _imOpenImageEditor(m.cameraPreview, {
      onSave: async (newDataUrl) => {
        if (immersiveMode !== m) return;
        let preview = newDataUrl;
        let ref = null;
        try {
          const r = await postAction({ type: 'course_media_upload', data_url: newDataUrl, meta: { edited: true, source: 'camera' } });
          if (r && r.ok && r.image_ref) {
            ref = r.image_ref;
            preview = _imRefToUrl(r.orig_url || r.thumb_url || ref);
          }
        } catch (_) {}
        if (immersiveMode !== m) return;
        if (m.cameraPreview !== origPreview) return;
        m.cameraPreview = preview;
        m.cameraPreviewRef = ref;
        renderImmersiveOverlay();
      },
    });
  };
  if (camPreviewImg) {
    const showCamPreviewErr = () => {
      if (camPreviewFrame) camPreviewFrame.classList.add('is-error');
      if (camPreviewErr) camPreviewErr.style.display = 'block';
    };
    const showCamPreviewOk = () => {
      if (camPreviewFrame) camPreviewFrame.classList.remove('is-error');
      if (camPreviewErr) camPreviewErr.style.display = 'none';
    };
    camPreviewImg.onerror = showCamPreviewErr;
    camPreviewImg.onload = showCamPreviewOk;
    if (camPreviewImg.complete) {
      if (camPreviewImg.naturalWidth) showCamPreviewOk();
      else showCamPreviewErr();
    }
  }
  if (camPreviewFrame) camPreviewFrame.onclick = () => { if (!camPreviewFrame.classList.contains('is-error')) openCamPreviewEditor(); };
  const btnCamPreview = document.getElementById('btnImCamPreview');
  if (btnCamPreview) btnCamPreview.onclick = openCamPreviewEditor;
  const btnCamUse = document.getElementById('btnImCamUse');
  if (btnCamUse) {
    btnCamUse.onclick = async () => {
      if (locked || m.busy || !m.cameraPreview || m.advancing) return;
      if (m.cameraPreviewRef) {
        (m.pendingImages ||= []).push(_imRefToUrl(m.cameraPreviewRef.thumb_url || m.cameraPreviewRef));
        (m.pendingImageRefs ||= []).push(m.cameraPreviewRef);
        if (typeof saveImmersiveResume === 'function') saveImmersiveResume(m);
      } else {
        await appendUploadedImage(m.cameraPreview, { source: 'camera' });
      }
      if (immersiveMode !== m) return;
      m.cameraPreview = '';
      m.cameraPreviewRef = null;
      if (!m.burstMode) m.cameraOpen = false;
      renderImmersiveOverlay();
    };
  }
  root.querySelectorAll('[data-im-quick]').forEach(btn => {
    btn.onclick = () => {
      const q = btn.getAttribute('data-im-quick') || '';
      if (q) _sendImmersiveMessage(q, m.pendingImages || []);
    };
  });
  root.querySelectorAll('[data-im-sym]').forEach(btn => {
    btn.onclick = () => {
      if (!inpEl) return;
      const sym = btn.getAttribute('data-im-sym') || '';
      const s = inpEl.selectionStart || 0;
      const e = inpEl.selectionEnd || 0;
      const next = inpEl.value.slice(0, s) + sym + inpEl.value.slice(e);
      if (isCheck && next.length > 8000) return;
      inpEl.value = next;
      m.draftText = inpEl.value;
      saveImmersiveResume(m);
      const pos = s + sym.length;
      inpEl.focus();
      try { inpEl.setSelectionRange(pos, pos); } catch (_) {}
    };
  });

  if (isLesson) {
    const noteInp = document.getElementById('imLessonNoteInput');
    if (noteInp) {
      noteInp.oninput = () => { m.noteDraft = noteInp.value; };
    }
    const btnSaveNote = document.getElementById('btnImSaveNote');
    if (btnSaveNote) {
      btnSaveNote.onclick = async () => {
        if (btnSaveNote.disabled) return;
        btnSaveNote.disabled = true;
        const text = (noteInp ? noteInp.value : m.noteDraft) || '';
        const r = await postAction({
          type: 'lesson_save_note', subject: m.subject, module_id: m.moduleId, lesson_id: m.lessonId, note: text,
        });
        if (immersiveMode !== m) return;
        if (r && r.ok) {
          if (r[m.subject]) state[m.subject] = r[m.subject];
          m.noteDraft = text;
          m.noteStatus = '笔记已保存';
          if (m.lesson) m.lesson.note = text;
        } else {
          m.error = (r && r.error) || '保存笔记失败';
        }
        renderImmersiveOverlay();
      };
    }
    const btnToggleDone = document.getElementById('btnImLessonToggleDone');
    if (btnToggleDone) {
      btnToggleDone.onclick = async () => {
        if (btnToggleDone.disabled) return;
        btnToggleDone.disabled = true;
        const actionType = m.lessonPassed ? 'lesson_reset' : 'lesson_complete';
        const r = await postAction({
          type: actionType, subject: m.subject, module_id: m.moduleId, lesson_id: m.lessonId,
          passed_by: 'manual', note: (noteInp ? noteInp.value : m.noteDraft) || '',
        });
        if (immersiveMode !== m) return;
        if (r && r.ok) {
          if (r[m.subject]) state[m.subject] = r[m.subject];
          m.lessonPassed = !m.lessonPassed;
          if (m.lesson) m.lesson.status = m.lessonPassed ? 'done' : 'todo';
          if (Array.isArray(m.lessons)) {
            const curRow = m.lessons.find(x => x.id === m.lessonId);
            if (curRow) curRow.status = m.lessonPassed ? 'done' : 'todo';
          }
          renderImmersiveOverlay();
        } else {
          m.error = (r && r.error) || '更新课时状态失败';
          renderImmersiveOverlay();
        }
      };
    }
    const btnWrong = document.getElementById('btnImLessonWrong');
    if (btnWrong) {
      if (m.wrongLogged) btnWrong.disabled = true;
      btnWrong.onclick = async () => {
        if (m.wrongLogged || btnWrong.disabled) return;
        btnWrong.disabled = true;
        const lastAi = [...(m.messages || [])].reverse().find(x => x.role === 'ai');
        const detail = lastAi ? String(lastAi.text || '').slice(0, 400) : '';
        const r = await postAction({
          type: 'lesson_record_wrong', subject: m.subject, module_id: m.moduleId, lesson_id: m.lessonId,
          title: (m.lesson && m.lesson.title) || m.lessonId, detail,
        });
        if (immersiveMode !== m) return;
        if (r && r.ok) {
          if (r[m.subject]) state[m.subject] = r[m.subject];
          m.wrongLogged = true;
          renderImmersiveOverlay();
        } else {
          m.error = (r && r.error) || '记入错题本失败';
          renderImmersiveOverlay();
        }
      };
    }
    const btnNextL = document.getElementById('btnImNextLesson');
    if (btnNextL && m.nextLesson) {
      btnNextL.onclick = () => {
        if (m.busy) { m.error = '主教师正在回复，请稍候再切换课时。'; renderImmersiveOverlay(); return; }
        openImmersiveLesson(m.subject, m.moduleId, m.nextLesson.id, { curMod: m.curMod, autoStart: true });
      };
    }
    const btnToPrac = document.getElementById('btnImLessonToPractice');
    if (btnToPrac) {
      btnToPrac.onclick = () => {
        if (m.busy) { m.error = '主教师正在回复，请稍候再切换。'; renderImmersiveOverlay(); return; }
        const subj = m.subject, mid = m.moduleId, cm = m.curMod;
        immersiveMode = null;
        const ov = document.getElementById('immersiveOverlayRoot');
        if (ov) { ov.remove(); parent.postMessage({type:'course_focus', active:false}, '*'); }
        openImmersivePractice(subj, mid, cm, true);
      };
    }
    root.querySelectorAll('[data-im-jump-lesson]').forEach(btn => {
      btn.onclick = () => {
        if (m.busy) { m.error = '主教师正在回复，请稍候再切换课时。'; renderImmersiveOverlay(); return; }
        const targetId = btn.getAttribute('data-im-jump-lesson') || '';
        if (targetId && targetId !== m.lessonId) {
          openImmersiveLesson(m.subject, m.moduleId, targetId, { curMod: m.curMod, autoStart: true });
        }
      };
    });
  }

  if (isPractice && !m.detached) {
    _bindBasicModeToggles(root);
    const btnSkipQ = document.getElementById('btnImSkipQuestion');
    if (btnSkipQ) {
      btnSkipQ.onclick = async () => {
        if (locked || m.genBusy || m.busy || m.advancing) return;
        m.advancing = true;
        m.error = '';
        btnSkipQ.disabled = true;
        let r;
        try {
          r = await postAction({ type: 'practice_stage_exercise', subject: m.subject, module_id: m.moduleId, exercise_id: m.currentExercise && m.currentExercise.id });
        } catch (err) {
          m.error = String(err.message || err);
        }
        m.advancing = false;
        if (immersiveMode !== m) return;
        if (!r || !r.ok) {
          m.error = m.error || (r && r.error) || '暂存失败，请重试。';
          renderImmersiveOverlay();
          return;
        }
        if (r[m.subject]) state[m.subject] = r[m.subject];
        m.queue = (r[m.subject] && r[m.subject].exercise_queue) || [];
        activatePracticeQuestion(r.exercise || null);
        m.messages.push({ role: 'ai', text: '这题已暂存，之后可在「暂存题目」页面取消暂存并立即加入题目池。建议把难度调低一些，再继续练习。' });
        renderImmersiveOverlay();
      };
    }
    function activatePracticeQuestion(nextEx, generated = false) {
      const previousId = m.currentExercise?.id;
      const draft = document.getElementById('imChatInput');
      if (draft) draft.value = '';
      m.draftText = '';
      m.pendingImages = [];
      m.pendingImageRefs = [];
      m.imageQualityWarns = [];
      m.cameraPreview = '';
      m.cameraPreviewRef = null;
      m.questionNumber = m.currentExercise ? (m.questionNumber || 1) + 1 : 1;
      m.currentExercise = nextEx;
      m.teacherConfirmed = false;
      m.refText = nextEx?.stem || '';
      m.sentRefKey = null;
      m.pendingHintConvert = null;
      m.currentConvertedToPractice = !!nextEx && !!m.trainingSession?.converted_question_ids?.includes(nextEx.id);
      if (nextEx) saveImmersiveResume(m, true);
      else retireImmersiveResume(m.subject, previousId);
      // 新生成的当前题已由出题接口登记，切换队列题（含暂存后）则需通知训练会话。
      if (!generated && typeof _onUnifiedNextQuestion === 'function') _onUnifiedNextQuestion(m);
    }
    const btnNextQ = document.getElementById('btnImNextQuestion');
    if (btnNextQ) {
      btnNextQ.onclick = async () => {
        if (locked || m.genBusy || m.busy || m.advancing) return;
        if (!Array.isArray(m.queue) || !m.queue.length) return;
        m.advancing = true;
        m.error = '';
        btnNextQ.disabled = true;
        let r;
        try {
          r = await postAction({
            type: 'practice_next_exercise', subject: m.subject, module_id: m.moduleId,
            exercise_id: m.currentExercise?.id, next_id: m.queue[0].id,
          });
        } catch (err) {
          m.error = String(err.message || err);
        } finally {
          m.advancing = false;
        }
        if (immersiveMode !== m) { fetchState(); return; }
        if (!r || !r.ok || !r.exercise) {
          m.error = m.error || (r && r.error) || state.practice_changed;
          if (r && r[m.subject]) {
            state[m.subject] = r[m.subject];
            m.queue = r[m.subject].exercise_queue || [];
          }
          renderImmersiveOverlay();
          return;
        }
        state[m.subject] = r[m.subject];
        m.queue = r[m.subject].exercise_queue.slice();
        activatePracticeQuestion(r.exercise);
        m.messages.push({
          role: 'ai',
          text: '已进入下一题（待练队列剩余 ' + m.queue.length + ' 题）。',
        });
        renderImmersiveOverlay();
      };
    }
    const cntInp = document.getElementById('imBatchCount');
    if (cntInp) {
      cntInp.onchange = () => {
        m.batchCount = Math.max(1, Math.min(10, parseInt(cntInp.value || '1', 10) || 1));
        cntInp.value = String(m.batchCount);
      };
    }
    document.getElementById('btnImNextAI').onclick = async () => {
      // 旧 DOM 上的点击事件可能在重绘前再次触发，避免并发请求交错写入题目状态。
      if (locked || m.genBusy || m.busy || m.advancing) return;
      const cnt = Math.max(1, Math.min(10, parseInt((document.getElementById('imBatchCount') && document.getElementById('imBatchCount').value) || '1', 10) || 1));
      m.batchCount = cnt;
      const prompt = questionPrompts.get(m.moduleId) || '';
      if (!Array.isArray(m.queue)) m.queue = [];
      const hadCurrent = isPendingPractice(m.currentExercise) || m.queue.length > 0;
      const genActionMap = {
        oep: 'oep_generate_exercise',
        physics: 'phys_generate_exercise',
        chinese: 'chn_generate_exercise',
        chemistry: 'chem_generate_exercise',
        biology: 'bio_generate_exercise',
        gaokao_english: 'gke_generate_exercise',
      };
      const actType = genActionMap[m.subject] || 'oep_generate_exercise';
      pauseTrainingSpan();
      m.genBusy = true; m.error = ''; renderImmersiveOverlay();
      let okCnt = 0;
      let fallbackCnt = 0;
      let lastAiErr = '';
      const trainingPayload = typeof _buildTrainingGenPayload === 'function' ? _buildTrainingGenPayload(m) : {};
      for (let i = 0; i < cnt; i++) {
        let r = null;
        try {
          r = await postAction({
            type: actType, question_prompt: prompt,
            subject: m.subject,
            module_id: m.moduleId,
            use_ai: true,
            keep_current: !!(hadCurrent || okCnt > 0),
            ...trainingPayload,
          });
        } catch (e) {
          m.error = '生成请求失败：' + String((e && e.message) || e);
          break;
        }
        if (immersiveMode !== m) { fetchState(); return; }
        const newEx = (r && r.exercise) || (r && r[m.subject] && r[m.subject].current_exercise) || null;
        if (r && r.ok && isPendingPractice(newEx)) {
          if (++okCnt === 1) clearPrompt(m.moduleId, prompt);
          if (newEx.source && newEx.source !== 'ai') {
            fallbackCnt++;
            if (newEx.ai_error) lastAiErr = String(newEx.ai_error);
          }
          if (r[m.subject]) state[m.subject] = r[m.subject];
          if (!hadCurrent && okCnt === 1) {
            activatePracticeQuestion(newEx, true);
          } else if (r[m.subject] && Array.isArray(r[m.subject].exercise_queue)) {
            m.queue = r[m.subject].exercise_queue.slice();
          } else {
            m.queue.push(newEx);
          }
        } else {
          m.error = (r && r.error) || ('第 ' + (i + 1) + ' 题生成失败');
          break;
        }
      }
      m.genBusy = false;
      resumeTrainingSpan();
      if (okCnt > 0 && hadCurrent) {
        m.messages.push({
          role: 'ai',
          text: '已按当前难度/创新度生成 ' + okCnt + ' 道新题并加入待练队列（共 ' + m.queue.length + ' 题）' +
            (fallbackCnt > 0 ? '（其中 ' + fallbackCnt + ' 题已自动降级为本地题库' + (lastAiErr ? '：' + lastAiErr : '') + '）' : '') +
            (isPendingPractice(m.currentExercise) ? '，当前题目由主教师确认完成后可在右上角点击「下一题」进入。' : '，点击右上角「下一题」继续。'),
        });
      } else if (fallbackCnt > 0 && !m.error) {
        m.error = '提示：出题未能调用模型（' + (lastAiErr || '请检查「模型与上下文」中的出题模型配置') + '），已自动降级为本地题库。';
      }
      renderImmersiveOverlay();
    };
    const btnDisp = document.getElementById('btnImDispute');
    if (btnDisp) {
      btnDisp.onclick = async () => {
        if (btnDisp.disabled) return;
        btnDisp.disabled = true;
        const dispActionMap = {
          oep: 'oep_dispute_exercise',
          physics: 'phys_dispute_exercise',
          chinese: 'chn_dispute_exercise',
          chemistry: 'chem_dispute_exercise',
          biology: 'bio_dispute_exercise',
          gaokao_english: 'gke_dispute_exercise',
        };
        try {
          const r = await postAction({ type: dispActionMap[m.subject] || 'oep_dispute_exercise', subject: m.subject, module_id: m.moduleId, exercise_id: m.currentExercise && m.currentExercise.id });
          if (immersiveMode !== m) return;
          if (r && r.ok) {
            if (r.oep) state.oep = r.oep;
            if (r.physics) state.physics = r.physics;
            if (r.chinese) state.chinese = r.chinese;
            if (r.chemistry) state.chemistry = r.chemistry;
            if (r.biology) state.biology = r.biology;
            if (r.gaokao_english) state.gaokao_english = r.gaokao_english;
            const nextCur = (state[m.subject] && (state[m.subject].current_exercise || (Array.isArray(state[m.subject].exercises) && state[m.subject].exercises[0]))) || r.exercise;
            if (nextCur) {
              m.currentExercise = nextCur;
              if (nextCur.disputed) {
                m.queue = state[m.subject]?.exercise_queue || m.queue;
                retireImmersiveResume(m.subject, nextCur.id);
              }
            }
          } else {
            m.error = (r && r.error) || '标记异议失败，请稍后重试。';
          }
        } catch (err) {
          m.error = '标记异议失败：' + String((err && err.message) || err);
        } finally {
          if (immersiveMode === m) renderImmersiveOverlay();
        }
      };
    }
  }
}

"""
