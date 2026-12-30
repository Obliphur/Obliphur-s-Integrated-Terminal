'use strict';
// 排练楼分件式二维角色与横版家具渲染器（纯 SVG DOM 构建，无内联事件与 Emoji）
window.RehearsalArt = (() => {
  const NS = 'http://www.w3.org/2000/svg';
  const OUTLINE = '#171c26';

  const DEFAULT_OPTIONS = {
    "outer_style": ["none", "jacket", "trench", "cardigan"],
    "outer_color": ["#526887", "#bd9269", "#57786f", "#874b62", "#ddd5c4"],
    "bottom_style": ["straight", "wide", "pleated"],
    "shoe_style": ["loafers", "sneakers", "boots"],
    "shoe_color": ["#1c222d", "#764c39", "#dddfe4", "#954451"],
    "headwear": ["none", "headphones", "star_clip"],
    "neckwear": ["none", "badge", "tie", "bow"],
    headwear_color: ['#d9e7ff','#79a8f2','#93506a','#e4b46a','#34455e'],
    neckwear_color: ['#bc5360','#eef4ff','#daa655','#41605c','#414c7d'],
    accessory_color: ['#c7d3e6','#edd3a4','#253043','#80524e','#7b9489'],
    hair_style: ['short', 'bob', 'long', 'ponytail', 'curly'],
    hair_color: ['#2b303a', '#4a3728', '#6d4c41', '#3a4f7a', '#8d5b4c', '#c9ccd6', '#7a5195', '#2e4038'],
    skin_tone: ['#f5dcc4', '#efd0b1', '#e5be9b', '#d3a683'],
    top_style: ['shirt', 'hoodie', 'blazer', 'sweater', 'vest'],
    top_color: ['#4a6b8a', '#3d7a68', '#7c6ae6', '#a85c6b', '#b5893d', '#4f5d6b', '#d9dee8', '#2d3b4e'],
    bottom_color: ['#28303d', '#363b47', '#48423d', '#2e3d4f', '#3d3345'],
    accessory: ['none', 'round_glasses', 'square_glasses', 'headphones', 'star_clip', 'badge'],
    eye_style: ['bright', 'focused', 'gentle'],
  };

  const COLOR_MAP = {
    jade: '#3d7a68',
    blue: '#4a6b8a',
    gold: '#b5893d',
    rose: '#a85c6b',
    violet: '#7c6ae6',
    slate: '#4f5d6b',
  };

  function s(tag, attrs = {}, parent = null) {
    const node = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (v !== undefined && v !== null) node.setAttribute(k, String(v));
    }
    if (parent) parent.appendChild(node);
    return node;
  }

  function hashStr(str) {
    let h = 2166136261;
    const text = String(str || 'emp');
    for (let i = 0; i < text.length; i++) {
      h ^= text.charCodeAt(i);
      h = Math.imul(h, 16777619);
    }
    return h >>> 0;
  }

  function resolveAppearance(emp, custom) {
    const h = hashStr(emp?.id || emp?.name || 'emp');
    const isMain = !!emp?.is_main;
    const base = {
      build: 'regular',
      outer_style: 'none', outer_color: '#526887', bottom_style: 'straight',
      shoe_style: 'loafers', shoe_color: '#1c222d', headwear: 'none', neckwear: 'none',
      hair_style: isMain ? 'bob' : DEFAULT_OPTIONS.hair_style[h % DEFAULT_OPTIONS.hair_style.length],
      hair_color: isMain ? '#c9ccd6' : DEFAULT_OPTIONS.hair_color[(h >>> 3) % DEFAULT_OPTIONS.hair_color.length],
      skin_tone: DEFAULT_OPTIONS.skin_tone[(h >>> 6) % DEFAULT_OPTIONS.skin_tone.length],
      top_style: isMain ? 'blazer' : DEFAULT_OPTIONS.top_style[(h >>> 8) % DEFAULT_OPTIONS.top_style.length],
      top_color: isMain ? '#2d3b4e' : (COLOR_MAP[emp?.color] || DEFAULT_OPTIONS.top_color[(h >>> 11) % DEFAULT_OPTIONS.top_color.length]),
      bottom_color: DEFAULT_OPTIONS.bottom_color[(h >>> 14) % DEFAULT_OPTIONS.bottom_color.length],
      accessory: isMain ? 'star_clip' : DEFAULT_OPTIONS.accessory[(h >>> 17) % DEFAULT_OPTIONS.accessory.length],
      eye_style: DEFAULT_OPTIONS.eye_style[(h >>> 20) % DEFAULT_OPTIONS.eye_style.length],
    };
    // 旧存档的配饰共用一个槽，拆分时保留原来的颜色。
    const look = { ...base, ...custom };
    if (['star_clip','headphones'].includes(look.accessory)) {
      look.headwear = custom?.headwear ?? look.accessory;
      look.accessory = 'none';
    } else if (look.accessory === 'badge') {
      look.neckwear = custom?.neckwear ?? 'badge';
      look.accessory = 'none';
    }
    look.accessory_color ??= look.accessory === 'square_glasses' ? '#d2dceb' : '#c7d3e6';
    look.headwear_color ??= look.headwear === 'headphones' ? '#79a8f2' : '#d9e7ff';
    look.neckwear_color ??= ({badge:'#eef4ff',bow:'#c55666'})[look.neckwear] || '#bc5360';
    return look;
  }

  function drawBackHair(g, ap) {
    const c = ap.hair_color;
    if (ap.hair_style === 'long') {
      s('path', {
        d: 'M-14,-46 Q-18,-26 -14,-12 L14,-12 Q18,-26 14,-46 Z',
        fill: c, stroke: OUTLINE, 'stroke-width': 1.8, 'stroke-linejoin': 'round',
      }, g);
    } else if (ap.hair_style === 'bob') {
      s('path', {
        d: 'M-15,-45 Q-17,-31 -12,-27 L12,-27 Q17,-31 15,-45 Z',
        fill: c, stroke: OUTLINE, 'stroke-width': 1.7, 'stroke-linejoin': 'round',
      }, g);
    } else if (ap.hair_style === 'ponytail') {
      s('path', {
        d: 'M-12,-48 Q-24,-42 -21,-26 Q-16,-30 -11,-38 Z',
        fill: c, stroke: OUTLINE, 'stroke-width': 1.7, 'stroke-linejoin': 'round',
      }, g);
    } else if (ap.hair_style === 'curly') {
      s('circle', { cx: -12, cy: -38, r: 7, fill: c, stroke: OUTLINE, 'stroke-width': 1.6 }, g);
      s('circle', { cx: 12, cy: -38, r: 7, fill: c, stroke: OUTLINE, 'stroke-width': 1.6 }, g);
    }
  }

  function drawFrontHair(g, ap) {
    const c = ap.hair_color;
    // 顶部发冠与斜刘海，留出五官清晰可见
    s('path', {
      d: 'M-14.5,-44 C-15.5,-59 15.5,-59 14.5,-44 C12,-49 7,-50 3,-44 C-1,-49 -7,-49 -14.5,-44 Z',
      fill: c, stroke: OUTLINE, 'stroke-width': 1.8, 'stroke-linejoin': 'round',
    }, g);
    if (ap.hair_style === 'short') {
      s('path', { d: 'M-13,-48 L-15,-41 L-10,-44 Z', fill: c, stroke: OUTLINE, 'stroke-width': 1.2 }, g);
    }
  }

  function drawAccessory(g, ap, designs, back, side) {
    const glasses = designs?.[ap.accessory], head = designs?.[ap.headwear];
    if (!back && ap.accessory !== 'none') {
      const color = ap.accessory_color;
      if (glasses) drawGlasses(g,glasses,color,side);
      else {
        const round = ap.accessory === 'round_glasses';
        for (const x of side ? [8.5] : [-5.2,5.2]) {
          s('rect',{x:x-4.2,y:round?-43.2:-42.5,width:8.4,height:round?8.4:7,rx:round?4.2:1.4,
            fill:'#b4dcff24',stroke:color,'stroke-width':1.2},g);
        }
        s('path',{d:side?'M-3 -41 H4.5':'M-1 -39 H1',stroke:color,'stroke-width':1.2},g);
      }
    }
    if (head) {
      const box = head.cut==='hat' ? [-16,-60,32,12] : [side?-4:5,-53,9,9];
      drawDecoration(g,head,ap.headwear_color,back,box);
    } else if (ap.headwear === 'headphones') {
      s('path', { d: 'M-15,-42 C-15,-59 15,-59 15,-42', fill: 'none', stroke: '#4d5d75', 'stroke-width': 3 }, g);
      s('rect', { x: -17.5, y: -44, width: 4.5, height: 9, rx: 2, fill: ap.headwear_color, stroke: OUTLINE, 'stroke-width': 1.2 }, g);
      s('rect', { x: 13, y: -44, width: 4.5, height: 9, rx: 2, fill: ap.headwear_color, stroke: OUTLINE, 'stroke-width': 1.2 }, g);
    } else if (!back && ap.headwear === 'star_clip') {
      s('path', {
        d: 'M7.5,-50.5 L8.8,-47.5 L11.8,-46.3 L8.8,-45.1 L7.5,-42.1 L6.2,-45.1 L3.2,-46.3 L6.2,-47.5 Z',
        fill: ap.headwear_color, stroke: OUTLINE, 'stroke-width': 1,
      }, g);
    }
  }

  function drawLayers(body, ap, seated, back, designs) {
    const path = (d, fill, stroke = OUTLINE) => s('path', { d, fill, stroke, 'stroke-width': 1, 'stroke-linejoin': 'round' }, body);
    if (ap.bottom_style === 'pleated') {
      path(seated ? 'M-8 -11 H9 L12 -5 H-8Z' : 'M-8 -11 H8 L11 -4 Q0 -2 -11 -4Z', ap.bottom_color);
      path('M-4 -9 l-1 5 M0 -9 v5 M4 -9 l1 5', 'none', '#ffffff60');
    }
    const outer = designs?.[ap.outer_style], chest = designs?.[ap.neckwear];
    if (outer) {
      drawOriginal(body,outer,ap.outer_color,back,seated);
    } else if (ap.outer_style !== 'none') {
      const hem = ap.outer_style === 'trench' && !seated ? -5 : -9;
      const open = ap.outer_style === 'cardigan' ? 5 : 3;
      for (const sign of [-1,1]) {
        const piece = path('M0 -26 L-10 -25 L-11 '+hem+' H'+(back ? 0 : -open)+' L'+(back ? 0 : -open)+' -17 Z', ap.outer_color);
        piece.setAttribute('transform','scale('+sign+' 1)');
        if (!back) {
          const lapel = path(ap.outer_style === 'cardigan' ? 'M-3 -24 L-5 -17 V-10' : 'M-5 -25 L-8 -21 H-6 L-7 -19 L-3 -15', 'none', '#ffffff90');
          lapel.setAttribute('transform','scale('+sign+' 1)');
        }
      }
      if (ap.outer_style === 'trench') path('M-10 -13 H10','none','#161b2866');
    }
    if (back) return;
    const g = body;
    if (chest) drawDecoration(g,chest,ap.neckwear_color,false,chest.cut==='pin'?[-9,-22,6,6]:[-6,-25,12,12]);
    if (ap.neckwear === 'tie') path('M-2 -25 H2 L1 -22 L2 -14 L0 -12 L-2 -14 L-1 -22Z',ap.neckwear_color);
    if (ap.neckwear === 'bow') path('M-5 -25 L0 -23 L5 -25 V-20 L0 -22 L-5 -20Z',ap.neckwear_color);
    if (ap.neckwear === 'badge') {
      s('line', { x1: -3, y1: -26, x2: 2, y2: -17, stroke: '#8ba4cc', 'stroke-width': 1.2 }, g);
      s('rect', { x: -0.5, y: -17.5, width: 5.5, height: 7, rx: 1, fill: ap.neckwear_color, stroke: OUTLINE, 'stroke-width': 1 }, g);
    }
  }

  function drawEyesAndMouth(g, ap, pose) {
    const eyeY = -39;
    const isAlert = pose === 'alert';
    const isCelebrate = pose === 'celebrate';
    const isFocused = pose === 'sit_type' || pose === 'sit_tool' || pose === 'sit_review';
    if (isCelebrate) {
      s('path', { d: 'M-7,-39 Q-4.5,-42 -2,-39', fill: 'none', stroke: OUTLINE, 'stroke-width': 1.7, 'stroke-linecap': 'round' }, g);
      s('path', { d: 'M3,-39 Q5.5,-42 8,-39', fill: 'none', stroke: OUTLINE, 'stroke-width': 1.7, 'stroke-linecap': 'round' }, g);
      s('path', { d: 'M-2,-33.5 Q1,-30.5 4,-33.5', fill: 'none', stroke: OUTLINE, 'stroke-width': 1.4, 'stroke-linecap': 'round' }, g);
      return;
    }
    const eyes = s('g', {class:'rh-eyes'}, g);
    if (ap.eye_style === 'focused') s('path',{d:'M-7 -43 l4 1 M8 -43 l-4 1',stroke:OUTLINE,'stroke-width':1.2},eyes);
    const r = ap.eye_style === 'bright' ? 2.1 : 1.7;
    s('ellipse', { cx: -4.6, cy: eyeY, rx: r, ry: isFocused ? r * 0.72 : r * 1.05, fill: '#1a2232' }, eyes);
    s('ellipse', { cx: 5.6, cy: eyeY, rx: r, ry: isFocused ? r * 0.72 : r * 1.05, fill: '#1a2232' }, eyes);
    if (!isFocused && !isAlert) {
      s('circle', { cx: -5.2, cy: eyeY - 0.8, r: 0.7, fill: '#fff' }, eyes);
      s('circle', { cx: 5, cy: eyeY - 0.8, r: 0.7, fill: '#fff' }, eyes);
    }
    if (isAlert) {
      s('circle', { cx: 1, cy: -32.8, r: 2, fill: '#2a222b' }, g);
    } else if (pose === 'ask' || pose === 'raise_hand') {
      s('path', { d: 'M-1.5,-33.2 Q1,-31.8 3.5,-33.2', fill: 'none', stroke: OUTLINE, 'stroke-width': 1.3, 'stroke-linecap': 'round' }, g);
    } else {
      s('path', { d: 'M-1.5,-33.2 L3.5,-33.2', fill: 'none', stroke: OUTLINE, 'stroke-width': 1.2, 'stroke-linecap': 'round' }, g);
    }
    // 淡淡腮红
    s('ellipse', { cx: -8, cy: -35.5, rx: 2, ry: 1.1, fill: 'rgba(230,130,130,0.28)' }, g);
    s('ellipse', { cx: 9, cy: -35.5, rx: 2, ry: 1.1, fill: 'rgba(230,130,130,0.28)' }, g);
  }

  function drawStateBadge(g, pose) {
    const bg = s('g', { class: 'rh-part-badge', transform: 'translate(0,-66)' }, g);
    if (pose === 'raise_hand') {
      // 琥珀审批盾牌
      s('path', {
        d: 'M0,-8 L8,-5 L8,2 C8,6 0,10 0,10 C0,10 -8,6 -8,2 L-8,-5 Z',
        fill: '#d99b38', stroke: '#fff2cc', 'stroke-width': 1.4,
      }, bg);
      s('path', { d: 'M-3,1 L-0.5,3.5 L4,-2', fill: 'none', stroke: '#1b160c', 'stroke-width': 1.8, 'stroke-linecap': 'round', 'stroke-linejoin': 'round' }, bg);
    } else if (pose === 'ask') {
      // 暖蓝回复气泡
      s('rect', { x: -9, y: -8, width: 18, height: 14, rx: 5, fill: '#4a9eff', stroke: '#e6f2ff', 'stroke-width': 1.3 }, bg);
      s('text', { x: 0, y: 3, 'text-anchor': 'middle', fill: '#0b192e', 'font-size': 11, 'font-weight': 700 }, bg).textContent = '?';
    } else if (pose === 'alert') {
      // 红警三角
      s('path', { d: 'M0,-9 L9.5,8 L-9.5,8 Z', fill: '#e05248', stroke: '#ffd6d2', 'stroke-width': 1.4, 'stroke-linejoin': 'round' }, bg);
      s('line', { x1: 0, y1: -3, x2: 0, y2: 3, stroke: '#fff', 'stroke-width': 2, 'stroke-linecap': 'round' }, bg);
      s('circle', { cx: 0, cy: 5.5, r: 1.1, fill: '#fff' }, bg);
    } else if (pose === 'celebrate') {
      s('path', {
        d: 'M0,-7 L2.1,-2.1 L7,0 L2.1,2.1 L0,7 L-2.1,2.1 L-7,0 L-2.1,-2.1 Z',
        fill: '#5ad6a8', stroke: '#e8fff6', 'stroke-width': 1,
      }, bg);
    } else if (pose === 'stand_wait') {
      s('circle', { cx: 0, cy: 0, r: 7.5, fill: '#6c7a94', stroke: '#d6e0f0', 'stroke-width': 1.2 }, bg);
      s('path', { d: 'M0,-4 L0,0 L3,2', fill: 'none', stroke: '#fff', 'stroke-width': 1.5, 'stroke-linecap': 'round' }, bg);
    }
  }

  // 模型只提供闭合色块。所有裁片、镂空和遮挡都由身体坐标决定，缩略图与舞台共用。
  let clipSeq = 0;
  function pattern(group, layers, point, color, outline) {
    const id = 'rh-cut-' + (++clipSeq);
    const clip = s('clipPath',{id},group);
    s('path',{d:outline,'clip-rule':'evenodd'},clip);
    const piece = s('g',{'clip-path':'url(#'+id+')'},group);
    s('path',{d:outline,fill:color,'fill-rule':'evenodd'},piece);
    for (const [fill,...coords] of layers) {
      const points=[];
      for (let i=0;i<coords.length;i+=2) points.push(point(coords[i],coords[i+1]));
      s('polygon',{points:points.join(' '),fill},piece);
    }
  }

  function originalGroup(parent, type, back) {
    return s('g',{class:'rh-original-'+type,'data-side':back?'back':'front'},parent);
  }

  function drawOriginal(body, design, color, back, seated) {
    const outer = design.slot==='outer_style';
    const length = seated ? Math.min(16,design.length) : design.length;
    const group = originalGroup(body,outer?'outer':'top',back);
    const shoulder = outer ? 11 : 10;
    function point(x,y) {
      const width = y<=10 ? shoulder+(design.waist-shoulder)*y/10 :
        design.waist+(design.hem-design.waist)*(y-10)/6;
      return [(x-10)*width/10,-25+length*y/16].join(',');
    }
    const edge = [point(0,0),point(20,0),point(20,10),point(20,16)];
    if (outer && !back) {
      // 从下摆向领口留出连续的开襟；跨过中线的图案也不会盖住内搭。
      const gap = design.opening;
      edge.push(point(10+gap,16),point(10+gap,7),point(11,0),point(9,0),point(10-gap,7),point(10-gap,16));
    }
    edge.push(point(0,16),point(0,10));
    const outline = 'M'+edge.join(' L')+'Z';
    pattern(group,back?design.back:design.front,point,color,outline);
    s('path',{d:outline,fill:'none',stroke:OUTLINE,'stroke-width':1.2,'stroke-linejoin':'round'},group);
  }

  function drawDecoration(body, design, color, back, [left,top,width,height]) {
    const group = originalGroup(body,design.slot,back);
    const point = (x,y)=>[left+x*width/20,top+y*height/16].join(',');
    const [[, ...coords], ...details] = back?design.back:design.front;
    const edge = [];
    for (let i=0;i<coords.length;i+=2) edge.push(point(coords[i],coords[i+1]));
    const outline = 'M'+edge.join(' L')+'Z';
    pattern(group,details,point,color,outline);
    s('path',{d:outline,fill:'none',stroke:OUTLINE,'stroke-width':width>12?1.2:.55,'stroke-linejoin':'round'},group);
  }

  function drawGlasses(body, design, color, side) {
    const group = originalGroup(body,'accessory',false);
    const frame = (w,h,r)=>`M${r-w} ${-h} H${w-r} Q${w} ${-h} ${w} ${r-h}
      V${h-r} Q${w} ${h} ${w-r} ${h} H${r-w} Q${-w} ${h} ${-w} ${h-r}
      V${r-h} Q${-w} ${-h} ${r-w} ${-h}Z`;
    const {radius,rim} = design;
    const outline = frame(4.8,4.5,radius)+frame(4.8-rim,4.5-rim,Math.max(0,radius-rim));
    s('path',{d:side?'M-4 -41 H5':'M-1 -39 H1',stroke:color,'stroke-width':rim},group);
    for (const sign of side?[1]:[-1,1]) {
      const lens = s('g',{transform:'scale('+sign+' 1) translate('+(side?'8 -40':'5 -39')+')'},group);
      pattern(lens,design.front,(x,y)=>[(x-10)*.48,(y-8)*9/16].join(','),color,outline);
    }
  }

  function drawBottom(parent, design, color, back, seated, sign) {
    const group = originalGroup(parent,'bottom',back);
    const skirt = design.cut==='skirt';
    const length = seated ? Math.min(skirt?6:9,design.length) : design.length;
    function point(x,y) {
      const t = y/16;
      const width = 8+(design.hem-8)*t;
      if (skirt) return [(seated?2*t:0)+(x-10)*width/10,-11+length*t].join(',');
      // 单腿从外侧向内侧投影，落座时膝盖前移，脚踝仍与鞋对齐。
      const cx = seated ? 7 : sign*4;
      return [cx+sign*(10-x)*Math.min(3.8,width/2)/10,-11+length*t].join(',');
    }
    const outline = 'M'+[point(0,0),point(20,0),point(20,16),point(0,16)].join(' L')+'Z';
    pattern(group,back?design.back:design.front,point,color,outline);
    s('path',{d:outline,fill:'none',stroke:OUTLINE,'stroke-width':1,'stroke-linejoin':'round'},group);
  }

  function drawLegs(body, ap, seated, back, design) {
    const legs = seated ? body : s('g',{class:'rh-legs'},body);
    const pants = design?.cut==='pants';
    if (seated) {
      s('rect',{x:-8,y:-11,width:17,height:6,rx:2.5,fill:ap.bottom_color,stroke:OUTLINE,'stroke-width':1.5},body);
    }
    for (const sign of seated?[1]:[-1,1]) {
      // 一条腿一个动画节点，裤片、花纹和鞋随同一条腿迈步。
      const step = s('g',{},legs);
      const cx = seated ? 8 : sign*4;
      const w = seated ? 6 : ap.bottom_style==='wide'?7.6:5;
      s('rect',{x:seated?4:cx-w/2,y:seated?-8:-11,width:w,height:seated?7:11,rx:w>6?1:2,
        fill:design?ap.skin_tone:ap.bottom_color,stroke:OUTLINE,'stroke-width':pants ? .7 : 1.5},step);
      if (pants) drawBottom(step,design,ap.bottom_color,back,seated,sign);
      const foot = s('g',{transform:'translate('+cx+' '+(seated?-1:0)+')'},step);
      if (ap.shoe_style === 'boots') s('rect',{x:-3,y:-5,width:6,height:6,rx:1,fill:ap.shoe_color,stroke:OUTLINE},foot);
      s('ellipse',{cx:0,cy:0,rx:3.8,ry:2,fill:ap.shoe_color,stroke:OUTLINE,'stroke-width':.6},foot);
      if (ap.shoe_style === 'sneakers') s('path',{d:'M-3 1 H3',stroke:'#fff','stroke-width':1.5},foot);
    }
    if (design?.cut==='skirt') drawBottom(body,design,ap.bottom_color,back,seated);
  }

  function renderCharacterSVG(emp, customAppearance, pose = 'stand_idle', opts = {}) {
    const ap = resolveAppearance(emp, customAppearance);
    const back = pose === 'back' || pose === 'stand_write';
    const sleeve = ap.outer_style === 'none' ? ap.top_color : ap.outer_color;
    const seated = pose.startsWith('sit_');
    const flip = !!opts.flip;
    const svg = s('svg', {
      viewBox: '-26 -78 52 84',
      class: 'rh-actor-svg rh-pose-' + pose,
      'aria-hidden': 'true',
    });
    const shape = ap.build === 'slim' ? [.91, 1.03] : ap.build === 'broad' ? [1.12, .97] : [1,1];
    const direction = s('g', flip ? { transform: 'scale(-1,1)' } : {}, svg);
    const root = s('g', { transform: `scale(${shape.join(',')})` }, direction);
    // 脚下接地柔影
    s('ellipse', { cx: 0, cy: seated ? -2 : 1, rx: 14, ry: 4.5, fill: 'rgba(0,0,0,0.28)' }, root);

    // 1. 后发
    const body = s('g', { class: 'rh-part-body' }, root);
    drawBackHair(body, ap);

    // 2. 远侧手臂（后手）
    const backArmD = (pose === 'raise_hand')
      ? 'M-9,-22 L-16,-39'
      : 'M-8,-23 L-13,-12';
    s('path', {
      class: 'rh-arm-back',
      d: backArmD, fill: 'none', stroke: OUTLINE, 'stroke-width': 6.6, 'stroke-linecap': 'round',
    }, body);
    s('path', {
      class: 'rh-arm-back',
      d: backArmD, fill: 'none', stroke: sleeve, 'stroke-width': 3.6, 'stroke-linecap': 'round',
    }, body);

    // 3. 腿部与鞋
    drawLegs(body,ap,seated,back,opts.designs?.[ap.bottom_style]);

    // 4. 躯干与上衣
    const original = opts.designs?.[ap.top_style];
    if (original) {
      drawOriginal(body,original,ap.top_color,back,seated);
    } else {
      s('path', {
        d: 'M-9.5,-25 Q0,-28 9.5,-25 L10.5,-9 L-10.5,-9 Z',
        fill: ap.top_color, stroke: OUTLINE, 'stroke-width': 1.8, 'stroke-linejoin': 'round',
      }, body);
      if (ap.top_style === 'sweater') {
        for (const y of [-21,-17,-13]) s('path',{d:`M-8 ${y}h16`,stroke:'#fff4','stroke-width':1.5},body);
      }
      if (back) {
        if (ap.top_style === 'hoodie') s('path',{d:'M-7 -25 Q0 -11 7 -25',fill:ap.top_color,stroke:OUTLINE},body);
      } else if (ap.top_style === 'blazer') {
        s('path', { d: 'M-4,-25 L0,-16 L4,-25', fill: '#edf2fa', stroke: OUTLINE, 'stroke-width': 1 }, body);
      } else if (ap.top_style === 'shirt') {
        s('path', { d: 'M-4,-25 L0,-21 L4,-25', fill: '#eef3fa', stroke: OUTLINE, 'stroke-width': 1 }, body);
      } else if (ap.top_style === 'hoodie') {
        s('line', { x1: -2.5, y1: -24, x2: -2.5, y2: -17, stroke: 'rgba(255,255,255,0.65)', 'stroke-width': 1.1 }, body);
        s('line', { x1: 2.5, y1: -24, x2: 2.5, y2: -17, stroke: 'rgba(255,255,255,0.65)', 'stroke-width': 1.1 }, body);
      } else if (ap.top_style === 'vest') {
        s('path', { d: 'M-3,-25 L0,-14 L3,-25', fill: 'rgba(255,255,255,0.85)' }, body);
      }

    }
    drawLayers(body, ap, seated, back, opts.designs);

    // 5. 头部与五官
    s('circle', { cx: 0, cy: -40, r: 14.5, fill: ap.skin_tone, stroke: OUTLINE, 'stroke-width': 1.9 }, body);
    if (back) {
      s('path',{d:'M-15 -41 Q-15 -56 0 -56 Q16 -55 15 -40 L12 -30 Q4 -25 -12 -30 Z',
        fill:ap.hair_color,stroke:OUTLINE,'stroke-width':1.6},body);
      s('path',{d:'M-9 -47 Q-5 -53 5 -51 M-11 -39 Q-8 -36 -9 -33',stroke:'#ffffff40',fill:'none'},body);
      if (ap.hair_style === 'ponytail') s('path',{d:'M-4 -38 Q-10 -21 0 -18 Q8 -23 4 -38 Z',fill:ap.hair_color,stroke:OUTLINE},body);
    } else if (pose === 'walk') {
      s('path',{d:'M-14 -36 Q-19 -54 0 -56 Q12 -56 15 -46 L3 -45 L-1 -34 Z',fill:ap.hair_color,stroke:OUTLINE},body);
      s('ellipse',{cx:8,cy:-40,rx:1.6,ry:2.3,fill:OUTLINE},body);
      s('path',{d:'M8 -34 q3 2 5 0',stroke:OUTLINE,fill:'none'},body);
    } else {
      drawEyesAndMouth(body, ap, pose);
      drawFrontHair(body, ap);
    }
    drawAccessory(body,ap,opts.designs,back,pose==='walk');

    // 7. 手持道具
    if (pose === 'stand_read') {
      const book = s('g',{class:'rh-book'},body);
      s('path',{d:'M-11 -23 Q-5 -24 0 -21 Q5 -24 11 -23 V-12 Q5 -13 0 -10 Q-5 -13 -11 -12 Z',
        fill:'#fff5dc',stroke:'#794f3e','stroke-width':1.5},book);
      s('path',{d:'M0 -21 V-10 M-9 -20 l6 1 m-6 2 l5 1 M3 -19 l6 -1 m-6 4 l5 -1',
        fill:'none',stroke:'#b4957f'},book);
      s('path',{class:'rh-page',d:'M0 -21 Q5 -24 10 -23 V-13 L0 -10 Z',fill:'#fbebcf'},book);
    } else if (pose === 'sit_review' || pose === 'stand_think') {
      s('rect', { x: 7, y: -23, width: 10, height: 12, rx: 1.5, fill: '#f0f4ff', stroke: '#6c8cd8', 'stroke-width': 1.4, transform: 'rotate(-8 12 -17)' }, body);
      s('line', { x1: 9, y1: -19, x2: 14, y2: -19, stroke: '#7c93bd', 'stroke-width': 1.2 }, body);
      s('line', { x1: 9, y1: -16, x2: 14, y2: -16, stroke: '#7c93bd', 'stroke-width': 1.2 }, body);
    } else if (pose === 'sit_tool') {
      s('rect', { x: 8, y: -20, width: 10, height: 7, rx: 1, fill: '#1a2d3d', stroke: '#4ee0b8', 'stroke-width': 1.2 }, body);
    }

    // 8. 近侧手臂（前手）
    let frontArmD = 'M8,-23 L13,-12';
    if (pose === 'sit_type' || pose === 'sit_tool') frontArmD = 'M8,-22 L15,-16';
    else if (pose === 'raise_hand') frontArmD = 'M9,-23 L16,-44';
    else if (pose === 'celebrate') frontArmD = 'M9,-23 L17,-41';
    else if (pose === 'stand_think') frontArmD = 'M8,-22 L9,-31';
    else if (pose === 'stand_read') frontArmD = 'M10 -22 L13 -14 L9 -14';
    else if (pose === 'stand_write') frontArmD = 'M9 -22 L18 -27 L20 -38';
    const drink = pose === 'stand_coffee' || pose === 'stand_water';
    if (drink) frontArmD = 'M8 -22 L14 -15 L16 -23';
    const hand = s('g',{class:'rh-hand'},body);
    s('path', {
      class: 'rh-arm-front',
      d: frontArmD, fill: 'none', stroke: OUTLINE, 'stroke-width': 6.8, 'stroke-linecap': 'round',
    }, hand);
    s('path', {
      class: 'rh-arm-front',
      d: frontArmD, fill: 'none', stroke: sleeve, 'stroke-width': 3.8, 'stroke-linecap': 'round',
    }, hand);

    if (drink) {
      const coffee = pose === 'stand_coffee';
      if (coffee) s('path',{d:'M20 -28 q7 0 0 5',stroke:'#e3c4a0',fill:'none','stroke-width':2},hand);
      s('path',{d:'M12 -30 H21 L20 -22 H13 Z',fill:coffee?'#fff3db':'#b4e7fc',stroke:OUTLINE},hand);
      s('ellipse',{cx:16.5,cy:-29.5,rx:4,ry:1.2,fill:coffee?'#855236':'#59b6e0'},hand);
    } else if (pose === 'stand_write') {
      s('path',{d:'M19 -36 L22 -43',stroke:'#8bd4ff','stroke-width':2.4,'stroke-linecap':'round'},hand);
    }
    // 9. 头顶状态徽标
    if (['raise_hand','ask','alert','celebrate','stand_wait'].includes(pose)) drawStateBadge(root, pose);
    return svg;
  }

  function renderPortraitSVG(emp, customAppearance, designs) {
    const svg = renderCharacterSVG(emp,customAppearance,'stand_idle',{designs});
    svg.removeAttribute('class');
    svg.setAttribute('viewBox','-23 -63 46 46');
    svg.setAttribute('width','100%');
    svg.setAttribute('height','100%');
    svg.prepend(s('rect',{x:-23,y:-63,width:46,height:46,fill:'#1e283a'}));
    return svg;
  }

  function drawFurniture(layer, item, x, w, h, lighting, active) {
    const g = s('g', {
      transform: item.flip ? `translate(${x + w},0) scale(-1,1)` : `translate(${x},0)`,
      class: 'rh-furn rh-furn-' + item.kind,
      'data-furniture': item.id, 'data-fixed': String(!!item.fixed),
    }, layer);
    const floorY = h - 22;
    const stroke = OUTLINE;
    const wood = '#755c48';
    const metal = '#435166';
    const screenGlow = active ? '#5fa8ff' : '#263447';

    switch (item.kind) {
      case 'window': {
        s('rect', { x: 8, y: 24, width: w-16, height: 88, rx: 3, fill: 'var(--sky-end)', stroke: '#687d9a', 'stroke-width': 3 }, g);
        for (let i=0; i<8; i++) {
          const x = 10+i*23, y=42+((i*31)%46);
          s('rect',{x,y,width:21,height:110-y,fill:i%2?'#21344a':'#30445e'},g);
          for (let k=y+5; k<106; k+=9) s('path',{d:`M${x+4} ${k}h13`, stroke:'var(--windows)', 'stroke-dasharray':'4 3','stroke-width':3},g);
        }
        s('path',{d:'M46 26 L88 26 48 110 10 110 Z M100 26 L112 26 72 110 60 110 Z',fill:'#ffffff17'},g);
        s('line', { x1: w / 2, y1: 24, x2: w / 2, y2: 112, stroke: '#5a6d8a', 'stroke-width': 2.5 }, g);
        break;
      }
      case 'whiteboard': {
        s('rect', { x: 10, y: 34, width: w - 20, height: 64, rx: 3, fill: '#d6deea', stroke: '#4d5d75', 'stroke-width': 3 }, g);
        s('rect', { x: 18, y: 44, width: (w - 40) * 0.48, height: 5, rx: 2, fill: '#6c8cd8' }, g);
        s('rect', { x: 18, y: 56, width: (w - 40) * 0.72, height: 4, rx: 2, fill: '#94a7c2' }, g);
        s('rect', { x: 18, y: 66, width: (w - 40) * 0.56, height: 4, rx: 2, fill: '#94a7c2' }, g);
        s('circle', { cx: w - 34, cy: 76, r: 9, fill: 'none', stroke: '#3d997d', 'stroke-width': 2.5 }, g);
        break;
      }
      case 'bookshelf': {
        s('rect', { x: 8, y: 28, width: w - 16, height: floorY - 28, rx: 2, fill: '#3f352e', stroke, 'stroke-width': 2 }, g);
        for (let row = 0; row < 3; row++) {
          const sy = 56 + row * 28;
          s('line', { x1: 10, y1: sy, x2: w - 10, y2: sy, stroke: '#5a4a3f', 'stroke-width': 3 }, g);
          const colors = ['#5d7aa8', '#a8656b', '#4f8f7a', '#b8944f', '#7a68a8'];
          for (let b = 0; b < 5; b++) {
            s('rect', { x: 16 + b * ((w - 38) / 5), y: sy - 20 + (b % 2) * 4, width: 11, height: 20 - (b % 2) * 4, rx: 1, fill: colors[(b + row) % colors.length] }, g);
          }
        }
        break;
      }
      case 'wardrobe': {
        // 暖木双门与透光挂衣区，衣架在远处也能辨认。
        g.setAttribute('role','button');
        g.setAttribute('aria-label','打开公共衣柜');
        g.setAttribute('tabindex','0');
        s('title',{},g).textContent='公共衣柜';
        s('rect',{x:5,y:19,width:w-10,height:floorY-19,rx:4,fill:'#85614d',stroke,'stroke-width':2},g);
        s('rect',{x:10,y:25,width:w-20,height:84,rx:2,fill:'#243348',stroke:'#c89a6a'},g);
        s('path',{d:'M14 35 H54 M32 35 q0 -5 4 -3 q4 2 -2 6 v4 l-14 8 h28 l-14 -8',fill:'none',stroke:'#edcc95','stroke-width':2},g);
        s('path',{d:'M27 47 L34 51 L41 47 L50 53 L46 78 L42 76 L43 97 H25 L26 76 L22 78 L18 53Z',fill:'#638b95',stroke,'stroke-width':1.5},g);
        s('path',{d:'M27 47 L34 64 L41 47 L34 50Z M34 64 V96',fill:'#f7e6cc',stroke:'#344156','stroke-width':1.4},g);
        s('path',{d:'M12 27 H28 L12 64Z M56 68 V106 H41Z',fill:'#ffffff15'},g);
        s('path',{d:'M10 114 H58 V134 H10Z M34 114 V134',fill:'#624639',stroke:'#452f27','stroke-width':1.5},g);
        s('path',{d:'M22 120 h7 M39 120 h7',stroke:'#f1cf94','stroke-width':2.5,'stroke-linecap':'round'},g);
        break;
      }
      case 'file_cabinet': {
        s('rect', { x: 12, y: floorY - 76, width: w - 24, height: 76, rx: 2, fill: '#47566b', stroke, 'stroke-width': 2 }, g);
        for (let d = 0; d < 3; d++) {
          s('rect', { x: 16, y: floorY - 70 + d * 24, width: w - 32, height: 19, rx: 1, fill: '#546680', stroke: '#2c3747', 'stroke-width': 1 }, g);
          s('rect', { x: w / 2 - 7, y: floorY - 62 + d * 24, width: 14, height: 3, rx: 1, fill: '#b9c7db' }, g);
        }
        break;
      }
      case 'server_rack': {
        s('rect', { x: 12, y: floorY - 94, width: w - 24, height: 94, rx: 2, fill: '#1e2634', stroke: '#3c4a62', 'stroke-width': 2 }, g);
        for (let r = 0; r < 6; r++) {
          const ry = floorY - 86 + r * 14;
          s('rect', { x: 17, y: ry, width: w - 34, height: 9, rx: 1, fill: '#2a3548' }, g);
          s('circle', { cx: 23, cy: ry + 4.5, r: 1.8, fill: r % 2 === 0 ? '#50d1a0' : '#58a6ff' }, g);
        }
        break;
      }
      case 'art_frame': {
        s('rect', { x: 12, y: 38, width: w - 24, height: 50, rx: 2, fill: '#2c3548', stroke: '#8c7d6b', 'stroke-width': 3 }, g);
        s('circle', { cx: w * 0.42, cy: 56, r: 9, fill: '#d9b57e' }, g);
        s('path', { d: `M15,85 L${w * 0.45},62 L${w * 0.72},78 L${w - 15},56 L${w - 15},85 Z`, fill: '#4e6c8f' }, g);
        break;
      }
      case 'workstation':
      case 'exec_desk': {
        g.setAttribute('data-desk', item.id);
        const isExec = item.kind === 'exec_desk';
        // 办公椅（略靠左，与右侧显示器错开以不挡角色脸部）
        s('rect', { x: w * 0.28, y: floorY - 46, width: 22, height: 28, rx: 5, fill: '#2f3848', stroke, 'stroke-width': 1.6 }, g);
        s('rect', { x: w * 0.27, y: floorY - 22, width: 24, height: 6, rx: 2, fill: '#3a4659', stroke, 'stroke-width': 1.3 }, g);
        s('line', { x1: w * 0.39, y1: floorY - 16, x2: w * 0.39, y2: floorY, stroke: metal, 'stroke-width': 3 }, g);
        // 桌面与桌腿
        s('rect', { x: 10, y: floorY - 30, width: w - 20, height: 7, rx: 1.5, fill: isExec ? '#6e4f3a' : wood, stroke, 'stroke-width': 1.8 }, g);
        s('rect', { x: 16, y: floorY - 23, width: 5, height: 23, fill: metal, stroke, 'stroke-width': 1.2 }, g);
        s('rect', { x: w - 21, y: floorY - 23, width: 5, height: 23, fill: metal, stroke, 'stroke-width': 1.2 }, g);
        if (!isExec) {
          s('path',{d:`M15 ${floorY-61} l29 5 v20 l-29 -3 Z`,fill:screenGlow,stroke:'#101b2a','stroke-width':2.6},g);
          s('path',{d:`M29 ${floorY-37}v7`,stroke:metal,'stroke-width':4},g);
          if (active) s('path',{d:`M19 ${floorY-54}l14 2m-14 3l19 3m-19 2l10 2`,stroke:'#a5eee8','stroke-width':1.8},g);
        }
        // 错位斜置显示器（靠右放置，绝不遮挡人物五官）
        s('rect', { x: w - 42, y: floorY - 56, width: 26, height: 20, rx: 2, fill: screenGlow, stroke: '#212a38', 'stroke-width': 2.2 }, g);
        if (active) {
          s('rect', { x: w - 39, y: floorY - 52, width: 14, height: 2.5, rx: 1, fill: '#dcebff' }, g);
          s('rect', { x: w - 39, y: floorY - 47, width: 18, height: 2.5, rx: 1, fill: '#a9d0ff' }, g);
        }
        s('rect', { x: w - 31, y: floorY - 36, width: 4, height: 6, fill: metal }, g);
        if (isExec) {
          // 成果托盘
          s('rect', { x: 18, y: floorY - 35, width: 16, height: 5, rx: 1, fill: '#d6a44e', stroke, 'stroke-width': 1 }, g);
        }
        break;
      }
      case 'meeting_table': {
        s('rect', { x: 16, y: floorY - 28, width: w - 32, height: 8, rx: 2, fill: '#6c5442', stroke, 'stroke-width': 1.8 }, g);
        s('rect', { x: 32, y: floorY - 20, width: 8, height: 20, fill: metal, stroke, 'stroke-width': 1.2 }, g);
        s('rect', { x: w - 40, y: floorY - 20, width: 8, height: 20, fill: metal, stroke, 'stroke-width': 1.2 }, g);
        break;
      }
      case 'sofa': {
        s('rect', { x: 12, y: floorY - 38, width: w - 24, height: 22, rx: 6, fill: '#4e5d75', stroke, 'stroke-width': 1.8 }, g);
        s('rect', { x: 8, y: floorY - 24, width: w - 16, height: 18, rx: 4, fill: '#5f708d', stroke, 'stroke-width': 1.8 }, g);
        s('rect', { x: 14, y: floorY - 6, width: 6, height: 6, fill: '#2c3545' }, g);
        s('rect', { x: w - 20, y: floorY - 6, width: 6, height: 6, fill: '#2c3545' }, g);
        break;
      }
      case 'coffee_bar': {
        s('rect', { x: 10, y: floorY - 36, width: w - 20, height: 36, rx: 2, fill: '#59473c', stroke, 'stroke-width': 1.8 }, g);
        s('rect', { x: 8, y: floorY - 40, width: w - 16, height: 5, rx: 1, fill: '#8e7767', stroke, 'stroke-width': 1.2 }, g);
        s('rect', { x: 20, y: floorY - 62, width: 22, height: 22, rx: 2, fill: '#2b3445', stroke, 'stroke-width': 1.5 }, g);
        s('circle', { cx: 31, cy: floorY - 52, r: 3, fill: '#d99b38' }, g);
        s('rect', { x: w - 34, y: floorY - 50, width: 10, height: 10, rx: 2, fill: '#eef2f7', stroke, 'stroke-width': 1 }, g);
        break;
      }
      case 'water_cooler': {
        s('rect', { x: w / 2 - 11, y: floorY - 44, width: 22, height: 44, rx: 2, fill: '#cfd8e6', stroke, 'stroke-width': 1.5 }, g);
        s('rect', { x: w / 2 - 9, y: floorY - 64, width: 18, height: 21, rx: 5, fill: 'rgba(110,180,245,0.6)', stroke: '#7fa8d4', 'stroke-width': 1.4 }, g);
        break;
      }
      case 'plant': {
        s('path', { d: `M${w / 2 - 11},${floorY - 22} L${w / 2 + 11},${floorY - 22} L${w / 2 + 8},${floorY} L${w / 2 - 8},${floorY} Z`, fill: '#8a624c', stroke, 'stroke-width': 1.5 }, g);
        s('ellipse', { cx: w / 2, cy: floorY - 36, rx: 13, ry: 11, fill: '#3d7d63', stroke, 'stroke-width': 1.5 }, g);
        s('ellipse', { cx: w / 2 - 8, cy: floorY - 44, rx: 8, ry: 10, fill: '#4c9678', stroke, 'stroke-width': 1.3 }, g);
        s('ellipse', { cx: w / 2 + 7, cy: floorY - 46, rx: 8, ry: 11, fill: '#4a8f72', stroke, 'stroke-width': 1.3 }, g);
        break;
      }
      case 'floor_lamp': {
        s('line', { x1: w / 2, y1: floorY, x2: w / 2, y2: floorY - 76, stroke: '#5d6b80', 'stroke-width': 3 }, g);
        s('ellipse', { cx: w / 2, cy: floorY - 1, rx: 10, ry: 3, fill: '#364152' }, g);
        s('path', { d: `M${w / 2 - 13},${floorY - 72} L${w / 2 + 13},${floorY - 72} L${w / 2 + 8},${floorY - 88} L${w / 2 - 8},${floorY - 88} Z`, fill: '#f2d99b', stroke, 'stroke-width': 1.5 }, g);
        break;
      }
    }
  }

  function renderRoomSceneSVG(room, slotW, height, activeFacilities) {
    const width = room.slots * slotW;
    const interactive = room.items.some(i=>i.kind==='wardrobe');
    const svg = s('svg', { viewBox: `0 0 ${width} ${height}`, class: 'rh-scene-svg', 'aria-hidden': interactive ? null : 'true' });
    const shadows = s('g', { fill: '#080e1d55' }, svg);
    for (const it of room.items.filter(i => i.lane === 'main')) {
      s('ellipse',{cx:(it.slot+it.span*.5)*slotW,cy:height-21,rx:it.span*slotW*.48,ry:5},shadows);
    }
    const back = s('g', { class: 'rh-lane-back' }, svg);
    const main = s('g', { class: 'rh-lane-main' }, svg);
    if (room.items.some(i=>i.kind==='meeting_table')) {
      const pane=s('g',{'pointer-events':'none'},main);
      s('rect',{x:3,y:4,width:width-6,height:height-27,fill:'#83cbe411',stroke:'#98bed344'},pane);
      for(let x=slotW;x<width;x+=slotW*2) {
        s('path',{d:`M${x} 4v${height-27}`,stroke:'#90a9bf66','stroke-width':3},pane);
        s('path',{d:`M${x+14} 5l-42 115`,stroke:'#edfaff13','stroke-width':13},pane);
      }
    }
    const lighting = room.style?.lighting || 'warm';
    const act = activeFacilities instanceof Set ? activeFacilities : new Set();
    for (const it of room.items || []) {
      const target = it.lane === 'back' ? back : main;
      drawFurniture(target, it, it.slot * slotW, it.span * slotW, height, lighting, act.has(it.id));
    }
    return svg;
  }

  function cityscape() {
    const sky = s('svg',{class:'rh-sky',viewBox:'0 0 1600 900', preserveAspectRatio:'xMidYMax slice','aria-hidden':true});
    const defs = s('defs',{},sky);
    const glass = s('pattern',{id:'rh-glass',width:39,height:44,patternUnits:'userSpaceOnUse'},defs);
    s('path',{d:'M3 3h6m6 0h6m7 0h6M3 15h6m19 0h6M15 27h6M3 39h6m12 0h6',
      stroke:'var(--windows)','stroke-width':4},glass);
    for(let i=0;i<84;i++) s('circle',{cx:(i*1513)%1600,cy:(i*i*53)%530,r:i%4===0?1.6:.8,fill:'#fffa',class:'rh-star'},sky);
    s('circle',{cx:1300,cy:161,r:43,fill:'var(--orb)',class:'rh-orb'},sky);
    for(let layer=0;layer<3;layer++){
      const skyline=s('g',{opacity:[.37,.66,1][layer]},sky);
      let x=-50;
      for(let i=0;x<1600;i++){
        const seed=hashStr(layer+'-'+i), w=44+seed%87, h=110+(seed>>>8)%(500-layer*140);
        const y=900-h, fill=['#364e69','#1e314c','#101e33'][layer];
        if(i%3===0) {
          s('rect',{x:x+11,y:y-18,width:w-24,height:22,fill},skyline);
          s('path',{d:`M${x+w/2} ${y}v-57`,stroke:fill,'stroke-width':3},skyline);
          s('circle',{cx:x+w/2,cy:y-58,r:2,fill:'#ffc398'},skyline);
        }
        s('rect',{x,y,width:w,height:h,fill},skyline);
        s('rect',{x:x+5,y:y+9,width:w-11,height:h-10,fill:'url(#rh-glass)',opacity:.36+seed%5*.09},skyline);
        s('rect',{x,y,width:w*.16,height:h,fill:'#050f2338'},skyline);
        x+=w+3;
      }
    }
    return sky;
  }

  return {
    cityscape,
    DEFAULT_OPTIONS,
    resolveAppearance,
    renderCharacterSVG,
    renderPortraitSVG,
    renderRoomSceneSVG,
  };
})();
