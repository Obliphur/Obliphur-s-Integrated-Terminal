// 只解释声明式数据。公式由有限语法解析，消息内容不参与脚本或 HTML 拼接。
const OitVisual = (() => {
  const valid = ok => { if (!ok) throw Error("Invalid visual"); };
  const number = n => Number.isFinite(n) && Math.abs(n) <= 1e12;
  const list = (a, max, test) => Array.isArray(a) && a.length > 0 && a.length <= max && a.every(test);
  const label = x => typeof x === "string" && x.length <= 256;
  const fmt = x => String(+x.toPrecision(5));

  function formula(source) {
    valid(label(source));
    const tokens = source.match(/\d*\.?\d+(?:e[+-]?\d+)?|[a-z]+|[^\s]/g) || [];
    valid(tokens.length <= 120);
    let i = 0;
    function parse(min = 0) {
      const t = tokens[i++];
      let f;
      if (t === 'x') f = x => x;
      else if (t === 'pi') f = () => Math.PI;
      else if (number(Number(t))) f = () => Number(t);
      else if (t === '-' || t === '+') {
        const inner = parse(3);
        f = x => (t === '-' ? -1 : 1) * inner(x);
      } else {
        valid(t === '(' || (['sin','cos','tan','sqrt','abs','log','exp'].includes(t) && tokens[i++] === '('));
        const inner = parse();
        valid(tokens[i++] === ')');
        f = t === '(' ? inner : x => Math[t](inner(x));
      }
      while (i < tokens.length) {
        const op = tokens[i], p = ['+','-'].includes(op) ? 1 : ['*','/'].includes(op) ? 2 : op === '^' ? 3 : -1;
        if (p < min) break;
        i++;
        const a = f, b = parse(p + (op === '^' ? 0 : 1));
        f = x => op === '+' ? a(x)+b(x) : op === '-' ? a(x)-b(x) :
          op === '*' ? a(x)*b(x) : op === '/' ? a(x)/b(x) : a(x)**b(x);
      }
      return f;
    }
    const result = parse();
    valid(i === tokens.length);
    return result;
  }

  function el(parent, tag, text) {
    const node = document.createElement(tag);
    if (text != null) node.textContent = text;
    parent.append(node);
    return node;
  }
  function button(parent, text, action) {
    const b = el(parent, 'button', text);
    b.type = 'button';
    b.onclick = action;
    return b;
  }
  function table(body, d) {
    valid(list(d.columns, 24, label) && list(d.rows, 300, r =>
      Array.isArray(r) && r.length === d.columns.length && r.every(x => label(x) || number(x))));
    const grid = el(body, 'table'), head = el(el(grid,'thead'),'tr'), rows = el(grid,'tbody');
    let index = -1, dir = 1;
    function draw(data) {
      rows.replaceChildren();
      for (const row of data) {
        const tr = el(rows,'tr');
        row.forEach(x => el(tr,'td',x));
      }
    }
    d.columns.forEach((name, j) => button(el(head,'th'), name, () => {
      dir = index === j ? -dir : 1;
      index = j;
      Array.from(head.cells).forEach((cell,k) => cell.firstChild.textContent =
        d.columns[k] + (k !== j ? '' : dir > 0 ? ' ↑' : ' ↓'));
      draw(d.rows.slice().sort((a,b) => dir * (number(a[j]) && number(b[j]) ? a[j]-b[j] :
        String(a[j]).localeCompare(String(b[j]), undefined, {numeric:true}))));
    }));
    draw(d.rows);
  }

  function plot(body,d) {
    const fn = d.type === 'function' && formula(d.expr);
    let range = d.range || [-5,5];
    if (fn) {
      valid(Array.isArray(range) && range.length === 2 && range.every(number) && range[1] > range[0]);
      el(body,'code','y = ' + d.expr);
    } else valid(list(d.labels, 200, label) && list(d.values, 200, number) && d.labels.length === d.values.length);
    const canvas = el(body,'canvas'), out = el(body,'output'), ctx = canvas.getContext('2d');
    canvas.width = 1080; canvas.height = 600;
    ctx.scale(2,2);
    const bar = d.type === 'bar';
    function draw() {
      const [lo,hi] = range;
      const xs = fn ? Array.from({length:501},(_,i) => lo+(hi-lo)*i/500) : d.labels;
      const ys = fn ? xs.map(fn) : d.values;
      const good = ys.filter(number);
      valid(good.length);
      let min = Math.min(...good), max = Math.max(...good);
      if (bar) { min = Math.min(0,min); max = Math.max(0,max); }
      if (min === max) { min--; max++; }
      const step = 425 / Math.max(1,xs.length - (bar ? 0 : 1));
      const X = i => 88 + (i + (bar || xs.length === 1 ? .5 : 0))*step;
      const Y = v => 255 - 230*(v-min)/(max-min);
      function paint(active) {
        ctx.clearRect(0,0,540,300);
        ctx.font = '16px sans-serif'; ctx.textAlign = 'right';
        ctx.fillStyle = '#59718b';
        for (let j=0;j<=4;j++) {
          const y = 255-j*57.5;
          ctx.fillText(fmt(min+(max-min)*j/4),80,y+5,77);
          ctx.fillRect(88,y,425,.6);
        }
        ctx.textAlign = 'center';
        ctx.beginPath();
        xs.forEach((x,i) => {
          const px = X(i), v = ys[i];
          if (i % Math.ceil(xs.length/5) === 0 || (fn && i === 500)) {
            ctx.fillStyle = '#59718b';
            ctx.fillText(fn ? fmt(x) : x, Math.min(500,px),284,74);
          }
          if (!number(v)) return;
          const y = Y(v);
          ctx.fillStyle = i === active ? '#ed9141' : '#128579';
          if (bar) ctx.fillRect(px-step*.34,Y(0),step*.68,y-Y(0));
          else {
            if (!i || !number(ys[i-1]) || (fn && Math.abs(y-Y(ys[i-1])) > 170)) ctx.moveTo(px,y);
            else ctx.lineTo(px,y);
            if (!fn || i === active) ctx.fillRect(px-3,y-3,6,6);
          }
        });
        ctx.lineWidth = 2.6; ctx.strokeStyle = '#128579'; ctx.stroke();
        out.textContent = (fn ? 'x = '+fmt(xs[active])+'   y = ' : xs[active]+' · ') +
          (number(ys[active]) ? (fn ? fmt(ys[active]) : ys[active]) : '—');
      }
      canvas.onpointermove = canvas.onpointerdown = e => paint(Math.max(0,Math.min(xs.length-1,
        Math.round((540*e.offsetX/canvas.clientWidth-X(0))/step))));
      paint(Math.floor(xs.length/2));
    }
    draw();
    if (fn) {
      for (const [name,scale] of [['−',2],['+',.5],['↺',1]]) button(body,name,() => {
        const old = range, mid = (old[0]+old[1])/2;
        range = scale === 1 ? d.range || [-5,5] : old.map(x => mid+(x-mid)*scale);
        try { valid(range.every(number) && range[1]-range[0]>1e-9); draw(); }
        catch { range = old; }
      });
    }
  }

  function graph(body,d) {
    const solid = d.type === '3d', nodes = solid ? d.vertices : d.nodes;
    valid(list(nodes, solid ? 128 : 16, solid ? v => Array.isArray(v) && v.length===3 && v.every(number) : label));
    valid(list(d.edges, 256, e => Array.isArray(e) && e.length===2 &&
      e.every(i => Number.isInteger(i) && i>=0 && i<nodes.length) && e[0]!==e[1]));
    const canvas = el(body,'canvas'), c = canvas.getContext('2d');
    canvas.width = 1080; canvas.height = 820; c.scale(2,2);
    let yaw=.55, pitch=.38;
    const center = solid && [0,1,2].map(i => nodes.reduce((s,v)=>s+v[i],0)/nodes.length);
    const offsets = solid && nodes.map(v => v.map((x,i)=>x-center[i]));
    const radius = solid && Math.max(...offsets.map(v=>Math.hypot(...v)));
    function draw() {
      const points = nodes.map((v,i) => {
        if (!solid) {
          const a = i*2*Math.PI/nodes.length-Math.PI/2;
          return [270+196*Math.cos(a),205+174*Math.sin(a)];
        }
        const [x,y,z] = offsets[i].map(n => n*174/(radius||1));
        const depth = z*Math.cos(yaw)-x*Math.sin(yaw);
        return [270+x*Math.cos(yaw)+z*Math.sin(yaw),205+y*Math.cos(pitch)-depth*Math.sin(pitch)];
      });
      c.clearRect(0,0,540,410);
      c.strokeStyle='#128579'; c.lineWidth=2.4;
      for (const [a,b] of d.edges) {
        const [x,y]=points[a], [u,v]=points[b], angle=Math.atan2(v-y,u-x);
        c.beginPath(); c.moveTo(x,y); c.lineTo(u,v); c.stroke();
        if (!solid) {
          const t=Math.max(.5,1-28/Math.max(1,Math.hypot(u-x,v-y)));
          c.save(); c.translate(x+(u-x)*t,y+(v-y)*t); c.rotate(angle);
          c.fillStyle='#128579'; c.beginPath(); c.moveTo(0,0); c.lineTo(-13,7); c.lineTo(-13,-7); c.fill(); c.restore();
        }
      }
      c.font='17px sans-serif'; c.textAlign='center';
      points.forEach(([x,y],i) => {
        c.fillStyle='#144859'; c.beginPath(); c.arc(x,y,solid?5:20,0,2*Math.PI); c.fill();
        if (!solid) { c.fillStyle='white'; c.fillText(String(i+1),x,y+6); }
      });
    }
    draw();
    if (solid) {
      let last;
      canvas.style.touchAction='none';
      canvas.onpointerdown=e=>{canvas.setPointerCapture(e.pointerId); last=e;};
      canvas.onpointermove=e=>{
        if (!last || !canvas.hasPointerCapture(e.pointerId)) return;
        yaw+=(e.clientX-last.clientX)/90; pitch+=(e.clientY-last.clientY)/90;
        last=e; draw();
      };
      button(body,'↺',()=>{yaw=.55; pitch=.38; draw();});
    } else {
      const legend=el(body,'ol');
      nodes.forEach(name=>el(legend,'li',name));
    }
  }

  function render(parent,raw,expand=true) {
    try {
      valid(raw.length <= 2000000);
      const d=JSON.parse(raw);
      valid(label(d.title));
      const card=document.createElement('section');
      card.className='oit-visual';
      const header=el(card,'header');
      el(header,'strong',d.title);
      if (expand) button(header,'⤢',()=>{
        const dialog=el(document.body,'dialog');
        dialog.className='oit-panel';
        button(dialog,'×',()=>dialog.close());
        render(dialog,raw,false);
        dialog.onclose=()=>dialog.remove();
        dialog.showModal();
      });
      const body=el(card,'div');
      switch (d.type) {
        case 'table': table(body,d); break;
        case 'bar': case 'line': case 'function': plot(body,d); break;
        case 'diagram': case '3d': graph(body,d); break;
        case 'quiz': {
          valid(label(d.question) && list(d.options,10,label) && Number.isInteger(d.answer) &&
            d.answer>=0 && d.answer<d.options.length && label(d.explanation));
          el(body,'p',d.question);
          const result=document.createElement('output');
          d.options.forEach((name,i)=>button(body,name,()=>{
            result.textContent=(i===d.answer?'✓ ':'✗ ')+d.options[d.answer]+' · '+d.explanation;
          }));
          body.append(result);
          break;
        }
        case 'gallery': {
          valid(list(d.images,12,s=>typeof s==='string' && /^data:image\/(png|jpeg|webp);base64,[a-zA-Z0-9+/]+=*$/.test(s)));
          const img=el(body,'img'), counter=el(body,'output');
          img.alt=d.title;
          let index=0;
          function move(n) {
            index=(index+n+d.images.length)%d.images.length;
            img.src=d.images[index]; counter.textContent=(index+1)+' / '+d.images.length;
          }
          button(body,'‹',()=>move(-1)); button(body,'›',()=>move(1));
          img.onclick=()=>img.classList.toggle('zoom');
          move(0); break;
        }
        default: return false;
      }
      parent.append(card);
      return true;
    } catch { return false; }
  }
  function message(parent,text,plain) {
    let start=0;
    const add=s=>{ if(s) plain ? plain(parent,s) : parent.append(document.createTextNode(s)); };
    for (const m of text.matchAll(/^```oit[ \t]*\r?\n([\s\S]*?)^```[ \t]*\r?$/gm)) {
      const fragment=document.createDocumentFragment();
      if (!render(fragment,m[1])) continue;
      add(text.slice(start,m.index));
      parent.append(fragment);
      start=m.index+m[0].length;
    }
    add(text.slice(start));
  }
  return {message,render,formula};
})();
