"""六科微课中的离线图解。曲线、切线和反馈链均为本地确定性模型。"""

JS_LESSON_VISUAL = r"""
function openLessonVisual(subject, lesson) {
  const title = new Map([['oep','二次函数与切线'], ['physics','位移图与瞬时速度'],
    ['chemistry','可逆反应的动态平衡'], ['biology','血糖的负反馈调节']]).get(subject);
  if (!title) return;
  const d = document.createElement('dialog');
  d.className = 'lesson-check';
  d.setAttribute('aria-label', title);
  d.innerHTML = `<div class="row"><strong style="flex:1">交互图解 · ${title}</strong><button class="btn">关闭</button></div><section></section>`;
  d.querySelector('button').onclick = () => d.close();
  d.onclose = () => d.remove();
  const area = d.querySelector('section');
  area.style.cssText = 'display:grid;gap:12px;grid-template-columns:minmax(0,1fr)';
  if (subject === 'oep' || subject === 'physics') lessonSlopePlot(area, subject === 'physics');
  else lessonMechanismFlow(area, subject === 'chemistry');
  document.body.appendChild(d);
  d.showModal();
}

function lessonSlopePlot(area, motion) {
  const left = motion ? 0 : -2, range = motion ? 24 : 12;
  const labels = motion ? ['加速度 a (m/s²)','初速度 v₀ (m/s)','时刻 t (s)'] : ['系数 a','截距 b','切点横坐标 x'];
  const defaults = motion ? [-1,2,3] : [1,0,1];
  const info = motion ? '恒加速度直线运动，初始位置为 0。s = v₀t + at²/2' : 'f(x) = ax² + b；a = 0 时退化为常函数。';
  area.innerHTML = `<div>${info}</div><svg viewBox="0 0 510 244" role="img" aria-label="曲线与切线" style="width:100%;color:var(--text)"></svg><strong></strong>` +
    labels.map((s,i) => `<label style="display:flex;gap:12px;align-items:center"><span style="min-width:145px">${s} = <output></output></span><input aria-label="${s}" type="range" min="${i===2?left:-2}" max="${i===2?left+4:2}" step="${i===2?0.1:0.5}" value="${defaults[i]}" style="flex:1;min-width:0;accent-color:var(--accent)"></label>`).join('');
  const sliders = [...area.querySelectorAll('input')], outputs = area.querySelectorAll('output');
  const px = t => 42 + (t-left)*106, py = v => 122 - v/range*98;
  const read = n => (Math.abs(n) < 0.0001 ? 0 : n).toFixed(2);
  const label = (x,y,s) => `<text x="${x}" y="${y}" fill="currentColor" font-size="13" text-anchor="middle">${s}</text>`;
  const line = (x1,y1,x2,y2,axis) => `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="currentColor" opacity="${axis?0.55:0.14}"/>`;
  let grid = label(px(0),16,motion?'s/m':'y') + label(487,126,motion?'t/s':'x');
  for (let t=left;t<=left+4;t++) grid += line(px(t),24,px(t),220,t===0) + label(px(t),239,t);
  for (let i=-3;i<=3;i++) {
    const v = i*range/3;
    grid += line(42,py(v),466,py(v),!i) + label(20,py(v)+4,v);
  }
  function draw() {
    const [a,b,x] = sliders.map((el,i) => {
      const n = Number(el.value);
      outputs[i].textContent = read(n);
      return n;
    });
    const curve = t => motion ? b*t + a*t*t/2 : a*t*t+b;
    const y = curve(x), slope = motion ? b+a*x : 2*a*x;
    const pts = Array.from({length:129},(_,i) => {
      const t = left+i/32;
      return `${px(t)},${py(curve(t))}`;
    }).join(' ');
    area.querySelector('svg').innerHTML = grid + `<svg x="42" y="24" width="424" height="196" viewBox="42 24 424 196" overflow="hidden">
      <polyline points="${pts}" fill="none" stroke="var(--accent)" stroke-width="3"/>
      <line x1="42" y1="${py(y+slope*(left-x))}" x2="466" y2="${py(y+slope*(left+4-x))}" stroke="var(--err)" stroke-width="2"/></svg>
      <circle cx="${px(x)}" cy="${py(y)}" r="5" fill="var(--err)"/>`;
    area.querySelector('strong').textContent = motion ? `位移 ${read(y)} m · 切线斜率 v = ${read(slope)} m/s` : `f(x) = ${read(y)} · 切线斜率 f′(x) = ${read(slope)}`;
  }
  area.oninput = draw;
  draw();
}

function lessonMechanismFlow(area, chem) {
  const options = chem ? ['加入 A','加入 B','不改变'] : ['血糖偏高','血糖偏低'];
  const answers = chem ? ['正向移动','逆向移动','不移动'] : ['胰岛素','胰高血糖素'];
  const info = chem ? '定温定容的理想体系 A ⇌ B，K = 2。初始平衡 [A] = 1、[B] = 2，浓度单位 mol/L。加入时浓度瞬增 1 mol/L。' : '健康人体短期调节的简化模型，只比较两种胰岛激素。';
  let index = 0;
  function draw(guess = -1) {
    const buttons = (items,kind) => items.map((s,i) => `<button class="btn ${kind==='set' && index===i ? 'btn-primary':''}" data-kind="${kind}" data-i="${i}">${s}</button>`).join('');
    area.innerHTML = `<div>${info}</div><div class="row">${buttons(options,'set')}</div>
      <strong>${chem?'预测：平衡如何移动？':'预测：哪种激素分泌增加？'}</strong><div class="row">${buttons(answers,'answer')}</div>`;
    if (guess < 0) return;
    let nodes;
    if (chem) {
      const a = index===0 ? 2 : 1, b = index===1 ? 3 : 2, end = (a+b)/3;
      nodes = [`瞬时反应商 Q = [B]/[A] = ${b}/${a} ${['&lt;','&gt;','='][index]} K`,
        ['正反应更快，A 减少、B 增多','逆反应更快，B 减少、A 增多','正逆反应速率仍相等'][index],
        `平衡 [A] ≈ ${end.toFixed(2)}，[B] ≈ ${(2*end).toFixed(2)} mol/L`, 'Q = K，正逆反应等速，反应仍在进行'];
    } else nodes = index===0 ? ['血糖偏高','胰岛 β 细胞：胰岛素分泌增加','肌肉等摄取葡萄糖增加，糖原合成增强','血糖回落 → 对 β 细胞的刺激减弱 ↺'] :
      ['血糖偏低','胰岛 α 细胞：胰高血糖素分泌增加','肝糖原分解及糖异生增强，肝脏释放葡萄糖','血糖回升 → 对 α 细胞的刺激减弱 ↺'];
    area.innerHTML += `<strong>${guess===index?'预测正确':'再想想：'+answers[index]}</strong><div style="text-align:center">` +
      nodes.map(s => `<div style="border:1px solid var(--border);background:var(--bg-sub);padding:9px;border-radius:10px">${s}</div>`).join('↓') +
      '</div><button class="btn" data-kind="retry">重新预测</button>';
  }
  area.onclick = e => {
    const btn = e.target.closest('button[data-kind]');
    if (!btn) return;
    if (btn.dataset.kind==='set') index = Number(btn.dataset.i);
    draw(btn.dataset.kind==='answer' ? Number(btn.dataset.i) : -1);
  };
  draw();
}
"""
