# -*- coding: utf-8 -*-
"""英语课程共用的分句、语音设置和播放控制。"""

JS_ENGLISH_PLAYER = r"""
// 在原文上保留位置，显示、合成和浏览器兜底共用同一份分句结果。
function englishSegments(text) {
  const lines = Array.from(text.matchAll(/[^\r\n]+/g));
  const labels = lines.map(([line]) => line.match(/^\s*([A-Z][a-zA-Z'’-]*(?: [A-Z][a-zA-Z'’-]*)?|Speaker \d+)\s*[:：]\s*(?=\S)/));
  const dialogue = labels.filter(Boolean).length >= 2;
  const parts = [];
  const speakers = new Map();
  function append(start, end, speaker, label) {
    while (start < end) {
      while (start < end && /\s/.test(text[start])) start++;
      if (start >= end) break;
      let cut = end;
      if (end - start > 1000) {
        cut = text.lastIndexOf(' ', start + 1000);
        if (cut <= start) cut = start + 1000;
        if (/[\uD800-\uDBFF]/.test(text[cut-1])) cut--;
      }
      const value = text.slice(start, cut).trimEnd();
      if (!speakers.has(speaker)) speakers.set(speaker, speakers.size);
      parts.push({text:value, start, speaker, slot:speakers.get(speaker), label});
      label = null;
      start = cut;
    }
  }
  lines.forEach(({0:line, index}, i) => {
    const tag = labels[i];
    const named = tag && (dialogue || /^(?:[A-Z]|Speaker \d+|Narrator)$/.test(tag[1])) &&
      !/^(?:Note|Notice|Warning|Context|Example|Tip|Time|Summary|Question|Answer|Title|Date|Location)$/i.test(tag[1]);
    const speaker = named ? tag[1] : '';
    let label = named ? index : null;
    let from = named ? tag[0].length : 0;
    for (const match of line.matchAll(/[.!?…]+["”’')\]]*(?=\s|$)/g)) {
      const end = match.index + match[0].length;
      if (end < line.length && match[0] === '.') {
        const left = line.slice(from, end);
        if (/\b(?:Mr|Ms|Mrs|Dr|Prof|Sr|Jr|St|e\.g|i\.e)\.$/i.test(left) || /\b[A-Z]\.$/.test(left)) continue;
        if (/\b(?:[A-Za-z]\.){2,}$/.test(left) && !/^\s+[A-Z]/.test(line.slice(end))) continue;
      }
      append(index + from, index + end, speaker, label);
      label = null;
      from = end;
    }
    append(index + from, index + line.length, speaker, label);
  });
  return parts;
}

let engPlayback = null;
let engSave = Promise.resolve();

function englishPlayerMarkup(dictId = '') {
  return `<div class="eng-player" style="margin:8px 0">
    <div class="row" style="flex-wrap:wrap;gap:6px">
      <button type="button" class="btn btn-sm btn-primary" data-eng="play" ${dictId ? `data-play-dict="${escHtml(dictId)}"` : ''}>播放</button>
      ${[['stop','停止'],['prev','上一句'],['replay','重读'],['next','下一句']].map(([key,name])=>`<button type="button" class="btn btn-sm" data-eng="${key}">${name}</button>`).join('')}
      <label><input type="checkbox" data-eng="loop"> 单句循环</label>
      <span data-eng="status" class="dim" role="status"></span>
    </div>
    <details style="margin-top:6px"><summary style="cursor:pointer">语音设置</summary>
      <div class="row" style="flex-wrap:wrap;margin-block:6px">
        <select class="select" data-eng="lang" aria-label="口音"><option value="en-US">美音</option><option value="en-GB">英音</option></select>
        <select class="select" data-eng="rate" aria-label="语速">${[0.6,0.8,1,1.2,1.5].map(x=>`<option value="${x}">${x}×</option>`).join('')}</select>
        <span data-eng="engine" class="dim"></span>
      </div>
      <div data-eng="voices"></div>
    </details></div>`;
}

function englishTranscript(text, parts) {
  let pos = 0, html = '';
  parts.forEach((part,i) => {
    if (part.label != null) {
      html += escHtml(text.slice(pos,part.label)) + `<strong data-role="${part.slot}">${escHtml(text.slice(part.label,part.start))}</strong>`;
    } else html += escHtml(text.slice(pos,part.start));
    html += `<span role="button" tabindex="0" data-line="${i}" style="cursor:pointer;border-radius:4px">${escHtml(part.text)}</span>`;
    pos = part.start + part.text.length;
  });
  return html + escHtml(text.slice(pos));
}

function bindEnglishPlayers(items, scope) {
  if (!items.length) return;
  const players = items.map(({root,text,hidden,material}) => {
    const parts = englishSegments(text);
    const el = key => root.querySelector(`[data-eng="${key}"]`);
    const player = {root, parts, el, index:0, hidden, voices:[], lang:'en-US', rate:1};
    const multiple = parts.length > 1;
    for (const name of ['prev','next']) el(name).hidden = !multiple;
    if (!hidden && material && material.textContent.trim() === text.trim()) {
      material.innerHTML = englishTranscript(text,parts);
      material.querySelectorAll('[data-line]').forEach(span=>{
        span.onclick = () => speakEnglish(player,Number(span.dataset.line));
        span.onkeydown = e => { if (['Enter',' '].includes(e.key)) { e.preventDefault(); span.click(); } };
      });
      material.querySelectorAll('[data-role]').forEach(span=>{
        span.style.cursor = 'pointer';
        span.onclick = () => {
          root.querySelector('details').open = true;
          el('voices').querySelectorAll('select')[Number(span.dataset.role)]?.focus();
        };
      });
      player.material = material;
    }
    el('play').onclick = () => {
      if (engPlayback?.player === player && !engPlayback.preview) toggleEnglishPause(engPlayback);
      else speakEnglish(player,player.index);
    };
    el('stop').onclick = () => { if (engPlayback?.player === player) stopEnglishAudio(); player.index = 0; player.status(''); };
    el('prev').onclick = () => speakEnglish(player,Math.max(0,player.index-1));
    el('next').onclick = () => speakEnglish(player,Math.min(parts.length-1,player.index+1));
    el('replay').onclick = () => speakEnglish(player,player.index,true);
    player.status = message => {
      el('status').textContent = [hidden ? '听写原文已隐藏' : '', multiple ? `${player.index+1}/${parts.length}` : '',message].filter(Boolean).join(' · ');
      el('prev').disabled = !player.index;
      el('next').disabled = player.index >= parts.length-1;
    };
    player.status('');
    return player;
  });

  function save(changes) {
    engSave = engSave.then(()=>postAction({type:'eng_voice_save',...changes})).then(r=>{
      if (!r.ok) players.forEach(p=>p.status('设置保存失败'));
    });
  }
  function load(lang) {
    const ready = engSave.then(()=>postAction({type:'eng_voices',lang})).then(result=>{
      const {prefs={},voices=[],engine=''} = result;
      const accent = result.lang || lang || 'en-US';
      for (const p of players) {
        if (!p.root.isConnected || p.ready !== ready) continue;
        p.lang = p.el('lang').value = accent;
        p.rate = prefs.rate || 1;
        p.el('rate').value = String(p.rate);
        p.engine = engine;
        const roles = [...new Set(p.parts.map(part=>part.speaker))];
        const box = p.el('voices');
        p.el('engine').textContent = !result.ok ? '音色读取失败，将使用默认音色' :
          (engine || '系统默认') + (roles.length > voices.length ? ' · 可用音色不足' : '');
        box.innerHTML = roles.map((name,i)=>`<div class="row" style="margin-block:6px">
          <label>${escHtml(name && p.hidden ? `人物 ${i+1}` : name || '朗读者')}
            <select class="select"><option value="">自动${voices.length ? ' · '+escHtml(voices[i%voices.length].label) : ''}</option>
            ${voices.map(v=>`<option value="${escHtml(v.id)}">${escHtml(v.label)}</option>`).join('')}</select>
          </label><button type="button" class="btn btn-sm">试听</button></div>`).join('');
        p.voices = Array.from(box.querySelectorAll('select'));
        p.voices.forEach((select,slot)=>{
          const key = JSON.stringify([scope,engine,accent,roles[slot]]);
          select.value = prefs.voices?.[key] || '';
          if (select.selectedIndex < 0) select.selectedIndex = 0;
          select.onchange = () => { stopEnglishAudio(); save({key,voice:select.value}); load(accent); };
          box.querySelectorAll('button')[slot].onclick = () => speakEnglish(p,p.index,true,slot);
        });
        p.el('lang').disabled = p.el('rate').disabled = false;
      }
    });
    players.forEach(p=>{
      p.ready = ready;
      p.el('lang').disabled = p.el('rate').disabled = true;
      p.el('voices').innerHTML = '';
    });
  }
  players.forEach(p=>{
    p.el('lang').onchange = () => { stopEnglishAudio(); save({lang:p.el('lang').value}); load(p.el('lang').value); };
    p.el('rate').onchange = () => { stopEnglishAudio(); save({rate:Number(p.el('rate').value)}); load(p.lang); };
  });
  load();
}

function highlightEnglish(p, index) {
  if (!p.material) return;
  p.material.querySelectorAll('[data-line]').forEach(span=>{
    span.style.background = Number(span.dataset.line) === index ? 'color-mix(in srgb,var(--accent) 24%,transparent)' : '';
  });
  p.material.querySelectorAll('[data-role]').forEach(span=>{
    span.style.color = Number(span.dataset.role) === p.parts[index]?.slot ? 'var(--accent)' : '';
  });
}

function stopEnglishAudio(message = '') {
  const run = engPlayback;
  engPlayback = null;
  if (!run) return;
  run.controller.abort();
  clearTimeout(run.timer);
  if (run.src) {
    run.src.onended = null;
    run.src.stop();
    run.src.disconnect();
  }
  if (run.utterance) {
    window.speechSynthesis.cancel();
    if (run.paused) window.speechSynthesis.resume();
  }
  run.player.el('play').textContent = '播放';
  run.player.status(message);
  highlightEnglish(run.player,-1);
}

function toggleEnglishPause(run) {
  run.paused = !run.paused;
  run.player.el('play').textContent = run.paused ? '继续' : '暂停';
  if (run.paused) {
    run.player.status('已暂停');
    // Web Audio 与其他课程共用上下文，仅暂停当前音源。
    if (run.src) {
      run.offset += run.ctx.currentTime - run.started;
      run.src.onended = null;
      run.src.stop();
      run.src.disconnect();
      run.src = null;
      run.resume = () => startEnglishBuffer(run);
    } else if (run.utterance) window.speechSynthesis.pause();
  } else {
    run.player.status(run.message);
    if (run.utterance) window.speechSynthesis.resume();
    const resume = run.resume;
    run.resume = null;
    if (resume) resume();
  }
}

function startEnglishBuffer(run) {
  const src = run.src = run.ctx.createBufferSource();
  src.buffer = run.audio.buffer;
  src.connect(run.ctx.destination);
  src.onended = () => { src.disconnect(); run.src = null; run.done(); };
  run.started = run.ctx.currentTime;
  src.start(0,Math.min(run.offset,src.buffer.duration));
}

async function prepareEnglish(run, part) {
  const p = run.player;
  const {signal} = run.controller;
  try {
    const res = await postAction({type:'eng_speak', text:part.text, lang:p.lang, rate:p.rate,
      voice:p.voices[part.slot]?.value || '', slot:part.slot},signal);
    if (!signal.aborted && res.ok && res.audio_b64 && run.ctx) {
      const bytes = Uint8Array.from(atob(res.audio_b64),c=>c.charCodeAt(0));
      return {buffer:await run.ctx.decodeAudioData(bytes.buffer),engine:res.engine};
    }
  } catch (_) {}
  return null;
}

function playEnglishFallback(run, part) {
  const p = run.player;
  try {
    const speech = window.speechSynthesis;
    const u = run.utterance = new SpeechSynthesisUtterance(part.text);
    u.rate = p.rate;
    u.lang = p.lang;
    const voices = speech.getVoices().filter(v=>v.lang.toLowerCase()===p.lang.toLowerCase());
    if (voices.length) u.voice = voices[part.slot % voices.length];
    u.onend = () => { run.utterance = null; run.done(); };
    u.onerror = () => { if (run === engPlayback) stopEnglishAudio('朗读失败，请重试'); };
    speech.speak(u);
  } catch (_) {
    run.utterance = null;
    stopEnglishAudio('朗读失败，请重试');
  }
}

// 每次只预取下一句。切换材料、跳句或改音色统一使旧的请求与回调失效。
async function speakEnglish(player, index, single = false, previewSlot = null) {
  stopEnglishAudio();
  const preview = previewSlot != null;
  const parts = preview ? [{text:'Good morning. How are you today?',slot:previewSlot}] : player.parts;
  if (!parts.length) return;
  const run = engPlayback = {player, preview, controller:new AbortController(), message:'准备中'};
  if (!preview) { player.index = index; player.el('play').textContent = '暂停'; }
  player.status(run.message);
  try {
    run.ctx = ensureAudio();
    if (run.ctx.state === 'suspended') await run.ctx.resume();
  } catch (_) { run.ctx = null; }
  await player.ready;
  if (engPlayback !== run) return;
  function whenReady(fn) {
    if (run !== engPlayback) return;
    if (!player.root.isConnected) { stopEnglishAudio(); return; }
    if (run.paused) run.resume = fn;
    else fn();
  }
  async function play(i, prepared) {
    const part = parts[i];
    if (!preview) player.index = i;
    highlightEnglish(player,preview ? -1 : i);
    player.status(run.message = '准备中');
    const audio = await prepared;
    whenReady(()=>{
      const fallback = audio && audio.engine !== player.engine;
      run.message = !audio ? '使用浏览器语音' : fallback ? `已切换到 ${audio.engine}` : preview ? '试听中' : '播放中';
      player.status(run.message);
      run.audio = audio;
      run.offset = 0;
      let next;
      const looping = () => !preview && player.el('loop').checked;
      run.done = () => whenReady(()=>{
        const repeat = looping();
        if (!repeat && (single || i+1 === parts.length)) {
          if (!single) player.index = 0;
          stopEnglishAudio('播放完毕');
          return;
        }
        const j = repeat ? i : i+1;
        const delay = parts[j].speaker !== part.speaker ? 480 : 180;
        run.timer = setTimeout(()=>whenReady(()=>play(j,repeat ? prepared : next || prepareEnglish(run,parts[j]))),delay);
      });
      if (audio) startEnglishBuffer(run);
      else run.timer = setTimeout(()=>whenReady(()=>playEnglishFallback(run,part)),60);
      if (!single && !looping() && i+1 < parts.length) next = prepareEnglish(run,parts[i+1]);
    });
  }
  const first = preview ? 0 : index;
  whenReady(()=>play(first,prepareEnglish(run,parts[first])));
}
"""
