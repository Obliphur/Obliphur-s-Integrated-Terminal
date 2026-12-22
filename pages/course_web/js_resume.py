"""高考六科沉浸练习和课时检验的文字断点。"""
JS_RESUME = r"""
let resumeTimer = 0, resumePending = null, resumeClock = 0;
let resumeWriting = Promise.resolve();
function resumeTimestamp() {
  return resumeClock = Math.max(Date.now(), resumeClock + 1);
}
function resumeRecord(m) {
  if (m.kind === 'check' && m.mastery.active) {
    return {kind:'check', module_id:m.moduleId, lesson_id:m.lessonId, id:String(m.mastery.rev),
      stem:m.mastery.active.stem, number:1};
  }
  const q = m.currentExercise;
  if (m.kind === 'practice' && q?.id && q.stem && !m.teacherConfirmed) {
    const options = Array.isArray(q.options) ? q.options.map(o => (o.label || '') + '. ' + (o.text || '')) : [];
    const rec = {kind:'practice', module_id:m.moduleId, id:String(q.id),
      stem:[q.stem, ...options].join('\n'), number:m.questionNumber || 1};
    if (Array.isArray(q.question_image_refs) && q.question_image_refs.length) {
      rec.question_image_refs = q.question_image_refs;
    }
    return rec;
  }
  return null;
}
function flushResume(beacon = false) {
  clearTimeout(resumeTimer);
  if (!resumePending) return resumeWriting;
  const payload = resumePending;
  resumePending = null;
  if (beacon) {
    const url = '/api/action?token=' + encodeURIComponent(TOKEN);
    if (navigator.sendBeacon(url, new Blob([JSON.stringify(payload)], {type:'application/json'}))) return;
  }
  const previous = resumeWriting;
  const request = postAction(payload);
  resumeWriting = Promise.all([previous, request]).then(([, res]) => {
    if (!res?.ok && !resumePending && immersiveMode?.savedResumeId === payload.resume.id) {
      immersiveMode.savedResumeId = null;
      immersiveMode.error = '草稿未保存，请检查同步状态。';
      renderImmersiveOverlay();
    }
  });
  return resumeWriting;
}
function saveImmersiveResume(m, immediate = false) {
  const row = resumeRecord(m);
  if (!row) return;
  const draft = m.draftText || '';
  const draftImages = Array.isArray(m.pendingImageRefs)
    ? m.pendingImageRefs
        .map(r => {
          if (!r) return null;
          if (typeof r === 'string') {
            if (r.startsWith('data:')) return null;
            return { sha256: r, id: r, thumb_url: '/api/course_media/' + r + '?variant=thumb', orig_url: '/api/course_media/' + r + '?variant=orig' };
          }
          const sha = String(r.sha256 || r.id || '').trim();
          if (!sha || sha.startsWith('data:')) return null;
          return {
            sha256: sha,
            id: sha,
            thumb_url: String(r.thumb_url || ('/api/course_media/' + sha + '?variant=thumb')),
            orig_url: String(r.orig_url || ('/api/course_media/' + sha + '?variant=orig')),
            width: r.width || null,
            height: r.height || null,
            name: String(r.name || '').slice(0, 80),
          };
        })
        .filter(Boolean)
    : [];
  const imgSig = draftImages.map(x => x.sha256).join(',');
  if (m.savedResumeId === row.id && m.savedResumeDraft === draft && m.savedResumeImgSig === imgSig) return;
  m.savedResumeId = row.id;
  m.savedResumeDraft = draft;
  m.savedResumeImgSig = imgSig;
  resumePending = {
    type: 'practice_resume_save',
    subject: m.subject,
    resume: {...row, draft, draft_images: draftImages, ts: resumeTimestamp()},
    draft_images: draftImages,
  };
  clearTimeout(resumeTimer);
  if (immediate) return flushResume();
  resumeTimer = setTimeout(flushResume, 250);
}
async function retireImmersiveResume(subject, id) {
  if (!id) return;
  await flushResume();
  return postAction({type:'practice_resume_save', subject, clear_id:String(id), resume:{ts:resumeTimestamp()}});
}


async function openCourseResume(subject, row) {
  if (!row || immersiveMode) return;
  const r = await postAction({type:'practice_resume_open', subject, ts:row.ts});
  if (immersiveMode) return;
  if (!r?.ok) {
    if (r?.error) window.alert(r.error);
    await fetchState();
    return;
  }
  workspace = null;
  const selected = await postAction({type:'set_active_course', course:subject});
  if (!selected?.ok || immersiveMode) return;
  currentView = 'course';
  currentTab = 'today';
  await fetchState();
  const sub = state[subject] || {};
  if (state.active_course !== subject || (sub.selected_module || sub.active_module_id) !== row.module_id) return;
  if (row.kind === 'check') {
    window.alert('旧版课时检验已停用，请使用沉浸式刷题。');
    return;
  } else {
    await openImmersivePractice(subject, row.module_id, null, false, row);
  }
}
let pendingPractice = null;
async function openImmersivePractice(subjectKey, moduleId, curMod, autoGen, explicitResume = null) {
  const labelMap = {
    oep: '高考数学',
    physics: '高考物理',
    chinese: '高考语文',
    chemistry: '高考化学',
    biology: '高考生物',
    gaokao_english: '高考英语',
  };
  const genActionMap = {
    oep: 'oep_generate_exercise',
    physics: 'phys_generate_exercise',
    chinese: 'chn_generate_exercise',
    chemistry: 'chem_generate_exercise',
    biology: 'bio_generate_exercise',
    gaokao_english: 'gke_generate_exercise',
  };
  const setStatus = (msg) => {
    if (subjectKey === 'oep') oepStatusMsg = msg;
    else if (subjectKey === 'physics') physStatusMsg = msg;
    else if (subjectKey === 'chinese') chnStatusMsg = msg;
    else if (subjectKey === 'chemistry') chemStatusMsg = msg;
    else if (subjectKey === 'biology') bioStatusMsg = msg;
    else if (subjectKey === 'gaokao_english') gkeStatusMsg = msg;
  };
  const getSub = () => (state && state[subjectKey]) || {};
  const pickEx = (s) => (s && (s.current_exercise || (Array.isArray(s.exercises) && s.exercises[0]))) || null;
  const requestKey = subjectKey + ':' + moduleId;
  if (pendingPractice === requestKey) return;
  let curEx = pickEx(getSub());
  const candidate = explicitResume || state?.resume?.[subjectKey];
  const resume = candidate?.kind === 'practice' && candidate.module_id === moduleId &&
    (explicitResume || candidate.id === curEx?.id) ? candidate : null;
  const detached = !!(resume && resume.id !== curEx?.id);
  if (detached) curEx = {id:resume.id, stem:resume.stem, question_image_refs: Array.isArray(resume.question_image_refs) ? resume.question_image_refs : []};
  if (resume) resumeClock = Math.max(resumeClock, resume.ts);
  let genErr = '';
  if (!curEx && autoGen) {
    pendingPractice = requestKey;
    setStatus('正在生成首道题目…'); renderMain();
    let r;
    try {
      r = await postAction({
        type: genActionMap[subjectKey] || 'oep_generate_exercise',
        subject: subjectKey, module_id: moduleId, use_ai: true,
      });
    } catch (err) {
      r = { ok: false, error: String(err.message || err) };
    }
    if (pendingPractice !== requestKey) return;
    pendingPractice = null;
    setStatus('');
    if (immersiveMode || currentView !== 'course' || state.active_course !== subjectKey ||
        (getSub().selected_module || getSub().active_module_id) !== moduleId) {
      await fetchState();
      return;
    }
    if (r && r.ok) {
      setStatus('');
      if (r[subjectKey]) state[subjectKey] = r[subjectKey];
      curEx = r.exercise || pickEx(getSub());
    } else {
      genErr = '出题失败：' + ((r && r.error) || '未知错误');
      setStatus(genErr);
    }
  }
  const subObj = getSub();
  const subjLabel = subObj.label || labelMap[subjectKey] || subjectKey;
  const modId = (curMod && curMod.id) || moduleId || subObj.selected_module || subObj.active_module_id || '';
  const modName = (curMod && curMod.name) || '';
  const curQueue = Array.isArray(subObj.exercise_queue) ? subObj.exercise_queue.slice() : [];
  const confirmed = !!(curEx && curEx.teacher_confirmed);
  const initMsgs = [];
  if (confirmed) {
    initMsgs.push({
      role: 'ai',
      text: curQueue.length > 0
        ? '教师已确认本题完成！点击右上角「下一题」即可进入下一题（待练队列剩余 ' + curQueue.length + ' 题）。'
        : '教师已确认本题完成！可在右上角设置数量并点击「AI 生成题目」继续刷题。',
    });
  }
  const restoredRefs = Array.isArray(resume?.draft_images)
    ? resume.draft_images
        .map(r => {
          if (!r) return null;
          const sha = typeof r === 'string' ? r : String(r.sha256 || r.id || '').trim();
          if (!sha || sha.startsWith('data:')) return null;
          return {
            sha256: sha,
            id: sha,
            thumb_url: (typeof r === 'object' && r.thumb_url) || ('/api/course_media/' + sha + '?variant=thumb'),
            orig_url: (typeof r === 'object' && r.orig_url) || ('/api/course_media/' + sha + '?variant=orig'),
            width: (typeof r === 'object' && r.width) || null,
            height: (typeof r === 'object' && r.height) || null,
            name: (typeof r === 'object' && r.name) || '',
          };
        })
        .filter(Boolean)
    : [];
  const restoredUrls = restoredRefs.map(r => (r.thumb_url || r.orig_url) + ((r.thumb_url || r.orig_url).includes('?') ? '&' : '?') + 'token=' + encodeURIComponent(TOKEN));
  immersiveMode = {
    kind: 'practice',
    subject: subjectKey,
    moduleId: modId,
    title: subjLabel + ' · ' + modId + (modName ? (' ' + modName) : '') + ' · 刷题',
    refText: (curEx && curEx.stem) || '',
    currentExercise: curEx,
    queue: detached ? [] : curQueue,
    detached,
    questionNumber: resume?.number || 1,
    draftText: resume?.draft || '',
    pendingImages: restoredUrls,
    pendingImageRefs: restoredRefs,
    savedResumeId: resume?.id,
    savedResumeDraft: resume?.draft,
    savedResumeImgSig: restoredRefs.map(x => x.sha256).join(','),
    sentRefKey: null,
    teacherConfirmed: confirmed,
    messages: initMsgs,
    busy: false,
    error: genErr,
  };
  renderImmersiveOverlay();
  saveImmersiveResume(immersiveMode, true);
}

"""
