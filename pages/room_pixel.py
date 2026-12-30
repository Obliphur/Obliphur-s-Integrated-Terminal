"""剖面像素试装。按角色局部坐标逐层落格，浏览器离线生成透明帧。"""

PIXEL_JS = r"""
const RoomPixel = (() => {
  const cache = new Map();
  const heads=new Map();
  // 内置图集和个人头像分层，重置个人素材不会清空内置图。原始参考图不随程序分发。
  let defaults=new Map(),books=[];
  function loadArt(image){
    if(image.naturalWidth!==416||image.naturalHeight!==139)throw Error('内置图集尺寸异常');
    const next=new Map();
    function tile(x,y,w,h){
      const c=document.createElement('canvas');c.width=w;c.height=h;
      const ctx=c.getContext('2d');ctx.drawImage(image,x,y,w,h,0,0,w,h);
      const data=ctx.getImageData(0,0,w,h).data;
      let n=0;
      for(let i=3;i<data.length;i+=4)if(data[i]>32)n++;
      if(n<w*h*.15||n>w*h*.96)throw Error('内置图格异常');
      return c;
    }
    const order=['s','w','n','e','sw','nw','ne','se'];
    ['claudia','charlotte','gemina'].forEach((m,y)=>{
      next.set(m,new Map(order.map((d,x)=>[d,tile(x*52,y*41,52,41)])));
    });
    // 右斜向远眼藏在刘海下。只标记该内置画布，不影响个人导入的头像。
    landmarks.set(next.get('charlotte').get('se'),{dir:'se',points:[{x:4,y:16},{x:12,y:16}]});
    const props=[0,1,2,3].map(i=>tile(i*22,123,22,16));
    defaults=next;books=props;invalidate();
  }
  function install(model,dirs,tiles){
    if(!Object.hasOwn(samples,model)||dirs.length!==4||new Set(dirs).size!==4||
       !dirs.every(d=>directions.includes(d))||tiles.length!==4||
       !tiles.every(c=>c?.width===52&&c.height===41))throw Error('无效的头像组');
    const next=new Map(heads.get(model));
    dirs.forEach((d,i)=>next.set(d,tiles[i]));
    heads.set(model,next);invalidate();
  }
  function resetHeads(model){heads.delete(model);invalidate()}
  let hits=0,misses=0;
  const supportedFrames=new Map();
  function invalidate(){cache.clear();supportedFrames.clear()}
  // 同室其他人走停时复用未改变的支撑姿势。投影、遮挡、衣层和手部均参与匹配。
  function stillFrame(actor,boxes,iso,projection,depth,leaf=0,lift=''){
    const p=actor.pixelPose;
    const key=JSON.stringify([actor.pixelModel,actor.pixelDir,actor.bound,actor.hand_links,p.anchor,p.contacts,
      p.appearance,p.posture,p.map_kind,p.work,boxes,projection,leaf,lift]);
    if(!supportedFrames.has(key)){
      if(supportedFrames.size>=36)supportedFrames.delete(supportedFrames.keys().next().value);
      supportedFrames.set(key,supported(actor,boxes,iso,projection,depth,leaf,lift));
    }
    return supportedFrames.get(key);
  }
  // 输入为世界平面向量。先按等距轴转到屏幕朝向，八个扇区等宽，避免把镜头俯角算进方向。
  const directions=['e','se','s','sw','w','nw','n','ne'];
  const half=Math.SQRT1_2;
  const dirs={e:[half,-half],se:[1,0],s:[half,half],sw:[0,1],
    w:[-half,half],nw:[-1,0],n:[-half,-half],ne:[0,-1]};
  function direction([x,y]) {
    if(!x&&!y)return 's';
    return directions[Math.round(Math.atan2(x+y,x-y)*4/Math.PI)&7];
  }
  const samples={
    claudia:'hairpin earrings shirt cardigan bow skirt tights shoes watch',
    charlotte:'hairpin glasses shirt cardigan tie skirt tights shoes',
    gemina:'hairpin headphones tee cardigan skirt socks sneakers bracelet'
  };
  const basic=['#344054','#50627a','#647d91'];
  function userStyle(look){
    const layers=new Set(look.layers??['forest_shirt','forest_cardigan','forest_pants','forest_shoes','forest_bag','forest_watch']);
    const aliases={nav_glasses:'glasses',nav_clip:'clip',forest_bag:'bag',knight_tie:'tie',
      nav_watch:'watch',forest_watch:'watch',nav_shoes:'sneakers',forest_shoes:'shoes',brown_leather_shoes:'shoes'};
    for(const k of layers)if(aliases[k])layers.add(aliases[k]);
    const has=k=>layers.has(k);
    const inner=has('nav_shirt')?['#8696ab','#b2c6d9','#deebf4']:
      has('knight_shirt')||has('forest_shirt')?['#b19785','#eee0c8','#fff7e4']:
      has('forest_tee')||has('nav_tee')?['#aaafb7','#e0e1df','#fafafa']:['#46677e','#6490a3','#99c5ce'];
    const outer=has('nav_jacket')?['#242735','#414753','#667484']:
      has('knight_coat')?['#372630','#553e39','#836052']:null;
    const middle=has('forest_cardigan')?['#492934','#75433a','#aa7051']:
      has('knight_vest')?['#34313e','#534e5a','#827c88']:null;
    const knit=outer||middle||inner;
    const skirt=has('forest_pants')?['#302830','#4e4242','#766157']:
      has('knight_pants')?['#212230','#393945','#62606e']:
      has('nav_pants')?['#252834','#434855','#727884']:basic;
    const sock=has('forest_socks')?'#503431':has('nav_socks')?'#404451':has('white_socks')?'#fffafa':'#ffdec2';
    return {has,inner,middle,outer,knit,skirt,sock,sleeve:outer||(has('forest_cardigan')?middle:inner),
      shoe:has('nav_shoes')?'#9998a4':has('forest_shoes')?'#422729':'#754636',
      bag:'#be9662',watch:has('nav_watch')?'#53606f':'#d6c7b2',patterns:new Map(),expression:look.expression||'neutral'};
  }
  // 分件帧、坐卧投影和伸手动画共享同一套配色，不向存档反写推断的视觉信息。
  function ramp(color){
    const mix=(to,t)=>'#'+[1,3,5].map(i=>Math.round(parseInt(color.slice(i,i+2),16)*(1-t)+to*t)
      .toString(16).padStart(2,'0')).join('');
    return [mix(0,.27),color,mix(255,.28)];
  }
  function style(model,look={}){
    const base=baseStyle(model,look);
    if(!Array.isArray(look.visuals)||!look.visuals.length)return base;
    const parts=new Map(),flags=new Map();
    for(const item of look.visuals){
      if(item?.v!==1||!/^#[0-9a-f]{6}$/i.test(item.color))continue;
      parts.set(item.slot,item);
      const shape=item.design?.cut||item.template;
      switch(item.slot){
        case 'top_style':flags.set('shirt',true);break;
        case 'sleeve_style':flags.set('sleeves',true);break;
        case 'outer_style':flags.set('cardigan',true);flags.set('closed',item.closure!=='open');break;
        case 'bottom_style':flags.set('skirt',shape==='skirt'||shape==='dress');break;
        case 'shoe_style':flags.set('sneakers',shape==='sneakers');flags.set('shoes',shape!=='sneakers');break;
        case 'socks':flags.set('tights',shape==='tights');flags.set('socks',shape!=='tights');break;
        case 'neckwear':flags.set(shape==='bow'?'bow':'tie',true);break;
        case 'accessory':flags.set(shape==='earrings'?'earrings':'glasses',true);break;
        case 'headwear':flags.set(shape==='headphones'?'headphones':'hairpin',true);break;
        case 'wristwear':flags.set('watch',true);break;
        case 'bag':flags.set('bag',true);break;
      }
    }
    const has=k=>flags.get(k)??base.has(k), color=k=>parts.get(k)?.color;
    const top=color('top_style'),coat=color('outer_style'),bottom=color('bottom_style'),cuff=color('sleeve_style');
    const inner=top?ramp(top):base.inner||(coat?['#bdab9c','#ede2d8','#fffaf1']:null);
    const outer=coat?ramp(coat):base.outer;
    const knit=outer||(top&&!base.middle&&!base.has('cardigan')?inner:base.knit);
    const sleeve=cuff?ramp(cuff):outer||(top&&!base.has('cardigan')&&!base.has('forest_cardigan')?inner:base.sleeve);
    return {...base,has,inner,outer,knit,sleeve,
      skirt:bottom?ramp(bottom):base.skirt,dyedSkirt:!!bottom,
      shoe:color('shoe_style')||base.shoe,sock:color('socks')||base.sock,
      bag:color('bag')||base.bag,watch:color('wristwear')||base.watch,
      glove:color('gloves'),patterns:new Map([...parts].filter(([,v])=>v.design)),tie:color('neckwear'),rim:color('accessory'),pinColor:color('headwear')};
  }
  function baseStyle(model,look){
    if(model==='user')return userStyle(look);
    const silver=model==='charlotte', twin=model==='gemina';
    const layers=look.layers??(samples[model]||'').split(' ');
    const has=k=>layers.includes(k), coat=has('cardigan');
    const shades=silver?['#625b85','#8984ac','#b1aed2','#dcdaef','#fafaff']:
      twin?['#343068','#474995','#5b5bbb','#8185ef','#adaaff']:
      ['#703436','#aa4932','#d76537','#ec8247','#ffa965'];
    const knit=!coat?(has('tee')||has('shirt')?['#bdab9c','#ede2d8','#fffaf1']:['#495264','#687890','#94acc1']):
      silver?['#77628c','#ae97bf','#dbc4e3']:twin?['#5968ab','#88ade9','#badcfa']:
      ['#b48365','#eaca9e','#fff1d7'];
    const skirt=!has('skirt')?basic:
      silver?['#544e6e','#817994','#a89fb6']:twin?['#1b2148','#303768','#535f96']:
      ['#805034','#b77c51','#e4ad73'];
    return {has,silver,twin,shades,knit,skirt,sleeve:knit,expression:look.expression||'neutral',
      bag:twin?'#242949':silver?'#644578':'#6b3831',watch:twin?'#6047a5':'#efb870',patterns:new Map(),
      shoe:has('sneakers')?'#505db7':has('shoes')?'#623837':'#84788a',
      sock:has('tights')?(silver?'#ede8f3':'#523444'):has('socks')?'#ebeffd':'#ffdec2'};
  }
  // Orchestra 20×16 闭合裁片只含有界整数。以当前部位的轮廓映射到像素帧，
  // 只画颜色多边形，剪裁和分件帧共用；不会解释 SVG、路径或可执行样式。
  function drawPattern(ctx,item,zone,back,opened=false){
    const rows=item?.design?.[back?'back':'front'];
    if(!Array.isArray(rows)||!rows.length)return;
    const {x,y,w,h,shape}=zone;
    if(!Number.isFinite(x+y+w+h)||w<=0||h<=0)return;
    ctx.save();ctx.translate(0,shape==='bottom'?y-63:y-48);ctx.beginPath();
    if(shape==='outer'){
      ctx.moveTo(34,48);ctx.lineTo(62,48);ctx.lineTo(67,59);ctx.lineTo(63,75);
      ctx.lineTo(53,69);ctx.lineTo(43,69);ctx.lineTo(33,75);ctx.lineTo(29,59);ctx.closePath();
      if(opened&&!back){const gap=Math.max(1,Math.min(6,item.design.opening||2));ctx.moveTo(48-gap,50);
        ctx.lineTo(48+gap,50);ctx.lineTo(48+gap,75);ctx.lineTo(48-gap,75);ctx.closePath();}
    }else if(shape==='top'){
      ctx.moveTo(38,48);ctx.lineTo(58,48);ctx.lineTo(62,54);ctx.lineTo(60,69);
      ctx.lineTo(36,69);ctx.lineTo(34,54);ctx.closePath();
    }else if(item.design.cut==='skirt'||item.template==='skirt'||item.template==='dress'){
      ctx.moveTo(40,63);ctx.lineTo(56,63);ctx.lineTo(63,103);ctx.lineTo(33,103);ctx.closePath();
    }else{
      ctx.rect(38,64,10,39);ctx.rect(50,64,10,39);
    }
    ctx.clip('evenodd');ctx.imageSmoothingEnabled=false;
    for(const polygon of rows){
      if(!Array.isArray(polygon)||polygon.length<7||polygon.length>33||polygon.length%2!==1||
         typeof polygon[0]!=='string'||!/^#[a-f0-9]{6}$/i.test(polygon[0]))continue;
      ctx.fillStyle=polygon[0];ctx.beginPath();
      for(let i=1;i+1<polygon.length;i+=2){
        const px=x+(polygon[i]/20)*w,py=(shape==='bottom'?63:48)+(polygon[i+1]/16)*h;
        if(i===1)ctx.moveTo(px,py);else ctx.lineTo(px,py);
      }
      ctx.closePath();ctx.fill();
    }
    ctx.restore();
  }
  // 按头部图块找睫毛下缘，不使用裁片坐标预测表情或身体位置。
  const landmarks=new WeakMap();
  function eyeAnchors(head,dir){
    if(dir.startsWith('n'))return [];
    const last=landmarks.get(head);
    if(last?.dir===dir)return last.points;
    const side=dir==='s'?0:dir.endsWith('e')?1:-1, profile=dir==='w'||dir==='e';
    const centers=profile?[26+side*9]:[21+side*4,31+side*4];
    const ctx=head.getContext('2d');
    if(!ctx.getImageData)return null;
    const p=ctx.getImageData(0,0,52,41).data;
    const value=(x,y)=>{const i=4*(y*52+x);return (p[i]*2+3*p[i+1]+p[i+2])/6};
    const candidates=[];
    for(const center of centers){
      const matches=[];
      for(let y=19;y<31;y++)for(let x=center-3;x<=center+3;x++){
        let score=0,lid=0,cheek=0;
        for(let dx=-2;dx<=2;dx++){
          const top=value(x+dx,y),below=value(x+dx,y+3);
          if(top<120&&p[4*(y*52+x+dx)+3]>128)lid++;
          if(below>164&&p[4*((y+3)*52+x+dx)+3]>128)cheek++;
          score+=below-top;
        }
        score-=16*Math.abs(x-center)+8*Math.abs(y-23);
        if(cheek>=3&&lid>=3&&score>305)matches.push({x:x-26,y:y-8,score});
      }
      candidates.push(matches.sort((a,b)=>b.score-a.score));
    }
    let result=profile&&candidates[0].length?[candidates[0][0]]:null,best=0;
    // 远眼略窄时，约束双眼间距与高度，不能把发梢当作第二只眼睛。
    if(!profile)for(const a of candidates[0])for(const b of candidates[1]){
      const gap=b.x-a.x,diff=Math.abs(a.y-b.y);
      if(gap<7||gap>14||diff>2)continue;
      const score=a.score+b.score-96*diff-28*Math.abs(gap-(side?8:10));
      if(score>best){result=[a,b];best=score;}
    }
    landmarks.set(head,{dir,points:result});return result;
  }
  // 整身常服图：每格 96×112，前三行站姿，后三行坐姿。坐姿以臀部而非脚底定位。
  const bodyOrder=['s','w','n','e','sw','nw','ne','se'];
  const daily=[
    'bag bow cardigan earrings hairpin shirt shoes skirt tights watch',
    'bag cardigan glasses hairpin shirt shoes skirt tie tights',
    'bag bracelet cardigan hairpin headphones skirt sneakers socks tee'];
  const userDaily=['forest_bag forest_cardigan forest_pants forest_shirt forest_shoes forest_watch',
    'brown_leather_shoes closed knight_coat knight_pants',
    'closed nav_clip nav_glasses nav_jacket nav_pants nav_shoes nav_watch'];
  const outfits=new Map();
  function clearOutfits(){outfits.clear();invalidate()}
  function outfit(key,pose,tiles,revision){
    if(!tiles)outfits.delete(key+pose);
    else{
      if(tiles.length!==8||!tiles.every(c=>c.width===96&&c.height===112))throw Error('无效配装图');
      outfits.set(key+pose,{revision,tiles:[0,2,4,6,1,3,5,7].map(i=>tiles[i])});
    }
    invalidate();
  }
  let bodies=null,userBodies=null,restArt=null,relaxArt=null,keyArt=null;
  const keyCache=new Map();
  function keyPixels({image,sx,sy}){
    const id=sx+sy*4;
    if(!keyCache.has(id)){
      const canvas=document.createElement('canvas');canvas.width=canvas.height=192;
      const ctx=canvas.getContext('2d');ctx.drawImage(image,sx,sy,192,192,0,0,192,192);
      keyCache.set(id,new Uint32Array(ctx.getImageData(0,0,192,192).data.buffer));
    }
    return keyCache.get(id);
  }
  function loadKeys(image){
    if(image.naturalWidth!==768||image.naturalHeight!==1152)throw Error('演奏图集尺寸异常');
    keyArt=image;keyCache.clear();supportedFrames.clear();
  }
  function loadRelax(image){
    if(image.naturalWidth!==768||image.naturalHeight!==2304)throw Error('斜靠图集尺寸异常');
    relaxArt=image;supportedFrames.clear();
  }
  function loadRest(image){
    if(image.naturalWidth!==768||image.naturalHeight!==1152)throw Error('卧姿图集尺寸异常');
    restArt=image;supportedFrames.clear();
  }
  function loadBodies(image,user=false){
    if(image.naturalWidth!==768||image.naturalHeight!==672)throw Error('整身图集尺寸异常');
    if(user)userBodies=image;else bodies=image;
    invalidate();
  }
  function bodyArt(model,dir,look,pose){
    const col=bodyOrder.indexOf(dir),user=model==='user';
    if(col<0)return null;
    const supportedPose=['lie','lean','recline','keys'].includes(pose);
    const entry=!supportedPose&&look.artKey&&outfits.get(look.artKey+pose);
    // 快照必须同键、同姿势、同版本；删除或重做后不能显示仍驻留在内存里的旧图。
    const pick=look.match;
    const custom=entry&&(pick===undefined?entry.revision===undefined:
      pick?.key===look.artKey&&pick.pose===pose&&pick.revision===entry.revision);
    if(!custom&&(look.builtin===false||look.visuals?.length||heads.get(model)?.has(dir)))return null;
    const layers=look.layers?.slice().sort().join(' ');
    const row=user?(layers===undefined?0:userDaily.indexOf(layers)):['claudia','charlotte','gemina'].indexOf(model);
    if(custom)return {image:entry.tiles[col],row:Math.max(0,row),sx:0,sy:0,user,custom:true};
    const image=supportedPose?({lie:restArt,lean:relaxArt,recline:relaxArt,keys:keyArt})[pose]:(user?userBodies:bodies);
    if(!image||row<0||look.missing||(!user&&layers!==undefined&&layers!==daily[row]))return null;
    if(supportedPose){
      // 家具沿两条世界轴放置。个人形象、混搭或定制配装不能借用常服姿势。
      const view=['se','sw','ne','nw'].indexOf(dir);
      if(view<0||!layers||pick===undefined&&look.artKey&&(outfits.has(look.artKey+'stand')||outfits.has(look.artKey+'sit')))return null;
      return {image,row,sx:view*192,sy:(row+(user?3:0)+(pose==='lean'?6:0))*192,user};
    }
    return {image,row,sx:col*96,sy:(row+(pose==='sit'?3:0))*112,user};
  }
  // 图内眼线和掌心标记。背面不绘五官，眼镜和发饰已在整身原画内。
  const lids=[
    [[28,42,54],[28,31],null,[28,65],[33,35,48],null,null,[33,51,62]],
    [[33,42,53],[33,33],null,[33,63],[35,36,48],null,null,[35,50,61]],
    [[29,42,53],[29,31],null,[29,65],[34,36,46],null,null,[33,54,64]],
    [[44,42,54],[44,31],null,[42,64],[45,35,47],null,null,[44,53,64]],
    [[46,42,53],[46,35],null,[45,60],[47,36,46],null,null,[47,50,61]],
    [[43,42,53],[42,32],null,[41,63],[46,36,46],null,null,[45,51,62]],
    [[25,42,53],[24,39],null,[24,57],[25,39,49],null,null,[25,47,57]],
    [[41,42,53],[40,39],null,[40,57],[39,40,49],null,null,[39,47,56]]];
  function faceDetails(ctx,row,col,x,y,expression,blink){
    const mark=lids[row][col];if(!mark)return;
    const [line,...eyes]=mark;
    const dark='#493048',skin='#ffdfce';
    for(const [i,u] of eyes.entries()){
      const l=x+u-2,t=y+line;
      if(blink||expression==='sleep'){
        ctx.fillStyle=skin;ctx.fillRect(l,t-1,5,5);
        ctx.fillStyle=dark;ctx.fillRect(l,t+2,5,1);
      }else if(expression==='focus'||expression==='frown'){
        ctx.fillStyle=dark;ctx.fillRect(l,t,5,1);
        if(expression==='frown')ctx.fillRect(l+3*i,t-2,2,1);
      }
    }
    if(expression==='smile'&&eyes.length===2){
      ctx.fillStyle='#9e5054';ctx.fillRect(x+Math.round((eyes[0]+eyes[1])/2)-1,y+line+6,3,1);
    }
  }
  // 个人整身图沿用头像的眼缘识别。找不到可靠双眼时保留原图，绝不套用他人的眼位。
  const outfitEyes=new WeakMap();
  function customBlink(ctx,image,dir,x,y,seated){
    if(dir.startsWith('n')||!image.getContext)return;
    const top=seated?20:5;
    if(!outfitEyes.has(image)){
      const tile=document.createElement('canvas');tile.width=52;tile.height=41;
      tile.getContext('2d').drawImage(image,22,top,52,41,0,0,52,41);
      outfitEyes.set(image,eyeAnchors(tile,dir));
    }
    for(const eye of outfitEyes.get(image)||[]){
      const u=x+48+eye.x-2,v=y+top+eye.y+8;
      ctx.fillStyle='#ffdfcf';ctx.fillRect(u,v-2,5,5);
      ctx.fillStyle='#493048';ctx.fillRect(u,v+1,5,1);
    }
  }
  function standingArt(canvas,art,dir,look,walk,i){
    const {image,row,sx,sy,user,custom}=art;
    const ctx=canvas.getContext('2d'),col=bodyOrder.indexOf(dir),[vx,vy]=dirs[dir];
    const side=Math.sign(vx-vy),rear=dir.startsWith('n'),profile=dir==='e'||dir==='w';
    // 0/4 为摆动脚经过支撑脚，2/6 为双脚交接。落地段与抬脚段分开，
    // 避免腿迈得最远时反而悬空，也避免正侧面前后半步完全相同。
    const stride=walk?[0,5,8,5,0,-5,-8,-5][i]:0;
    const swing=walk?[0,1,2,1,0,-1,-2,-1][i]:0;
    const bob=walk?[-1,0,1,0,-1,0,1,0][i]:i===2?-1:0;
    const pivot=custom?87:user?73:[84,92,84][row];
    const feet=[],axis=custom?48:user?[48,48,48,48,49,47,48,48][col]:
      [[48,40,48,58,46,39,51,52],[48,43,48,55,48,41,49,51],[48,38,48,59,46,39,48,51]][row][col],offset=48-axis;
    const shortLeg=!user&&!custom&&row===1;
    const sideStep=profile?(shortLeg ? .82:1.25):side?(shortLeg ? .36:.58):0;
    const shift=s=>Math.round(stride*s*sideStep*side);
    const lift=s=>walk?Math.max(0,s*[4,2,0,-2,-4,-2,0,2][i]):0;
    const ground=s=>Math.round(stride*s*(rear?-.42:.42)*(profile?0:side ? .65:1));
    const arm=s=>Math.round((profile?-side:-s)*swing*(profile?1.5:1));
    ctx.imageSmoothingEnabled=false;
    const project=y=>3+y+Math.round(bob*Math.min(1,(108-y)/32));
    // 衣摆在腿根收回原位。整身图按袖口附近的宽度局部伸缩，不裁下头部或手臂重贴。
    for(let y=0;y<(walk?pivot:108);y++){
      const dy=project(y),height=Math.max(1,project(y+1)-dy);
      const weight=walk?Math.max(0,Math.min(1,(y-44)/21,(pivot-y)/10)):0;
      // 只微移发尾、衣摆的外轮廓，鞋底、眼线和袖口不变。
      const sway=!walk&&i===2&&((y>=38&&y<55)||(y>=78&&y<85))?1:0;
      const left=Math.round(arm(-1)*weight)-sway,right=Math.round(arm(1)*weight)+sway;
      if(!walk||profile||(!left&&!right)){
        ctx.drawImage(image,sx,sy+y,96,1,offset+left,dy,96+right-left,height);
      }else{
        // 对角视图按肩线逆向扭转，前后两臂不与躯干同时横移。
        const seam=axis+Math.round(swing*side*weight);
        ctx.drawImage(image,sx,sy+y,axis,1,offset+left,dy,seam-left,height);
        ctx.drawImage(image,sx+axis,sy+y,96-axis,1,offset+seam,dy,96+right-seam,height);
      }
    }
    // 以目标行反采样，拉伸膝部、保持鞋底完整；脚向镜头迈出时也不会留下透明横缝。
    const legs=[-1,1].sort((a,b)=>ground(a)-ground(b)||lift(b)-lift(a));
    for(const s of legs){
      const dx=shift(s),dy=ground(s)-lift(s);
      if(walk){
        const l=profile||s<0?0:axis,w=profile?96:s<0?axis:96-axis;
        const from=project(pivot),to=111+dy,shoe=7;
        for(let v=from;v<to;v++){
          const u=Math.min(1,(v-from)/(to-from-shoe));
          const y=v>=to-shoe?108+v-to:Math.floor(pivot+u*(108-shoe-pivot));
          const knee=Math.sin(Math.PI*u)*lift(s)*side*.65;
          ctx.drawImage(image,sx+l,sy+y,w,1,offset+l+Math.round(dx*u+knee),v,w,1);
        }
      }
      feet[s<0?0:1]=[48+s*(profile?0:6)+dx,111+dy];
    }
    if(!custom)faceDetails(ctx,user?6:row,col,offset,3+bob,look.expression,!walk&&i===3);
    else if(look.expression==='sleep'||(!walk&&i===3))customBlink(ctx,image,dir,offset,3+bob,false);
    const palms={};
    for(const s of [-1,1]){
      const hand=(rear?-s:s)>0?'left':'right';
      const x=profile?48-side*2:48+s*(side?12:15);
      const far=side&&(side>0?hand==='left':hand==='right');
      const depth=rear&&far?side*(user?31:36):0;
      palms[hand]=[x+depth+Math.round(arm(s)*(profile?1:.4)),(user?73:76)+bob];
    }
    return {canvas,dir,url:canvas.toDataURL(),rect:[0,0,96,128],duration:walk?100:[1150,390,1420,110][i],
      root:[48,111],feet,palms,head:[48,29+bob],pelvis:[48,66+bob],spine:[48,53+bob],facing:dirs[dir]};
  }
  function remember(key,f){
    if(cache.size>=192)cache.delete(cache.keys().next().value);
    cache.set(key,f);
  }
  function frame(dir, action='idle', index=0, model='claudia',look={},previewHead=null,partsOnly=false) {
    const walk=action==='walk', i=index%(walk?8:4);
    const art=previewHead||partsOnly?null:bodyArt(model,dir,look,'stand');
    const key=JSON.stringify([art?.row,art?.custom,look.artKey,model,dir,action,i,look.layers,
      look.visuals,look.expression,partsOnly]);
    if(!previewHead){
      if(cache.has(key)){hits++;return cache.get(key);}
      misses++;
    }
    const canvas=document.createElement('canvas');
    canvas.width=96; canvas.height=128;
    if(art){
      const f=standingArt(canvas,art,dir,look,walk,i);remember(key,f);return f;
    }
    const ctx=canvas.getContext('2d');
    const profile=dir==='e'||dir==='w',straight=dir==='s'||dir==='n';
    const side=straight?0:dir.endsWith('e')?1:-1,back=dir.startsWith('n');
    const nearHand=back?-1:1,farArm=side||1;
    const face=side*(profile?8:4);
    const eyes=profile?[-side]:[-1,1];
    const stride=walk?[0,4,6,4,0,-4,-6,-4][i]:0;
    const swing=walk?[0,1,2,1,0,-1,-2,-1][i]:0;
    const bob=walk?[0,1,1,1,0,1,1,1][i]:i===2?1:0;
    const {has,silver,twin,shades,knit,skirt,expression,shoe,sock,inner,middle,outer,bag,watch,sleeve,dyedSkirt,glove,tie,rim,pinColor,patterns}=style(model,look);
    const [dark,shadow,red,hair,glow]=shades||[],[tan,cream,ivory]=knit;
    const ink=silver||twin?'#332945':'#402334',gold='#ffda91',skin='#ffdec2',
          peach='#ed9979',black='#302434',white='#fffafa';
    let dy=0;
    function box(c,x,y,w=1,h=1){
      ctx.fillStyle=c;ctx.fillRect(48+Math.round(x),16+Math.round(y+dy),w,h);
    }
    function oval(c,x,y,w,h) {
      for(let v=-h;v<=h;v++){
        const a=Math.round(w*Math.sqrt(1-v*v/((h+.25)*(h+.25))));
        box(c,x-a,y+v,2*a+1);
      }
    }
    function line(c,x,y,u,v,w=1){
      const n=Math.max(1,Math.abs(u-x),Math.abs(v-y));
      for(let k=0;k<=n;k++)box(c,x+(u-x)*k/n,y+(v-y)*k/n,w,w);
    }
    function curl(s,x,y,n,shift,lit) {
      for(let k=0;k<n;k++){
        const t=k/n, tip=Math.max(0,(t-.76)*4);
        const u=x+s*(Math.round(shift*t+2*Math.sin(9*t)*t+3*Math.sin(t*3))-Math.round(3*tip*tip));
        const w=Math.max(1,Math.round(5-4*tip));
        box(ink,u-w,y+k,2*w+1);
        box(dark,u-w+1,y+k,2*w-1);
        if(w>1)box(twin&&k>22?(k>34?'#af58af':'#8363c1'):lit?red:shadow,u-w+1,y+k,2*w-2);
        if(w>2)box(twin&&k>22?(k>34?'#ee9edd':'#bd93ee'):lit?hair:red,u-w+2,y+k,w);
        if(w>3 && (k%19)<6)box(lit?glow:hair,u-w+2,y+k,2);
      }
    }
    function locks(){
      oval(ink,0,32,17,27); oval(dark,0,32,16,26);
      for(const s of [-1,1]){
        curl(s,13*s,16,46+s,swing*s+7,true);
        curl(s,9*s,16,49-s,swing*s+4,true);
      }
    }
    function leg(s){
      const d=side*stride*s, x=(profile?2:5)*s+d, z=side*s*(back?1:-1);
      const lift=walk?Math.max(0,s*[4,2,0,0,-4,-2,0,0][i]):0;
      const y=91+z-(walk?0:Math.abs(z))-lift+Math.round((back?-1:1)*s*stride/(straight?2:3));
      if(!has('skirt')){
        line(ink,5*s-5,58,x-5,y-11,10);
        line(skirt[1],5*s-4,59,x-4,y-11,8);
        line(skirt[2],5*s-3,62,x-3,y-11,2);
        box(skirt[0],x-4,y-5,8,2);
        if(has('nav_pants'))box(skirt[0],5*s-3,68,7,4);
      }else{
        line(ink,4*s-3,62,x-3,y-6,7);
        line(has('tights')?sock:skin,4*s-2,63,x-2,y-5,5);
        if(has('socks'))line(sock,Math.round((4*s+x*3)/4)-2,y-12,x-2,y-5,5);
        if(has('tights'))line(silver?'#fffafa':'#755055',4*s-2,68,x-2,y-5,2);
      }
      oval(ink,x+side,y,5,3); oval(shoe,x+side,y,4,2);
      if(has('sneakers')){box(white,x+side-4,y+1,9,2);box(white,x-2,y-2,5);}
      if(has('shoes')){box('#b87a50',x-3,y-2,6);box(cream,x-2,y-2,2);
        if(!back)box('#8c5340',x+side*3-1,y,3);}
      if(!has('sneakers')&&!has('shoes'))oval(sock,x+side,y,4,2);
      return [48+x+side,16+y+3];
    }
    const feet=[leg(-1),leg(1)];
    // 混搭与个人头像没有匹配的整身图时，仍按脚底统一到 102 像素身高。
    // 仅重采样躯干以上区域，脚步、落地点和头像预览框沿用原坐标。
    function alignBody(palms){
      if(previewHead||partsOnly||!ctx.getImageData||!ctx.clearRect)return;
      const rgba=ctx.getImageData(0,0,96,40).data;
      const index=rgba.findIndex((alpha,k)=>k%4===3&&alpha>96);
      if(index<0)return;
      const top=Math.floor(index/384),target=9+bob;
      if(top===target)return;
      const patch=document.createElement('canvas');patch.width=96;patch.height=86;
      patch.getContext('2d').drawImage(canvas,0,0);
      ctx.clearRect(0,0,96,86);ctx.imageSmoothingEnabled=false;
      ctx.drawImage(patch,0,top,96,86-top,0,target,96,86-target);
      for(const palm of Object.values(palms))palm[1]=86-Math.round((86-palm[1])*(86-target)/(86-top));
    }
    dy=bob;
    if(!has('skirt')){
      oval(ink,0,57,11,8);oval(skirt[1],0,57,10,7);box(skirt[0],-10,55,21,3);
    }
    if(model!=='user'&&!back)locks();
    // 格裙的褶线随裙摆展开，不随人体翻转。
    const length=has('skirt')?(silver?37:twin?20:25):0;
    for(let k=0;k<length;k++){
      const w=10+Math.floor(k*8/length), y=47+k;
      for(let a=-w;a<=w;a++){
        const u=Math.round(12*a/w), v=k-Math.round(2*(a/w)**2);
        const band=(u+18)%6, row=v%7;
        let c=band<2?'#875038':band===2?'#b77a4f':'#cc9058';
        if(row===1||row===2)c=band<2?'#5a3332':'#99613e';
        if(row===4||band===4)c=band<2?'#b77b52':'#ecbc80';
        if(silver||twin||dyedSkirt)c=skirt[band===0?0:band===2?2:1];
        if(Math.abs(a)===w||k===length-1)c=ink;
        box(c,a+swing,y+v-k);
      }
    }
    if(model==='user'){
      const palms={};
      function userArm(s){
        const a=(profile?8:15)*s-side*stride*s;
        line(ink,9*s-4,34,a-4,49,9);line(sleeve[1],9*s-3,34,a-3,49,7);
        line(sleeve[2],9*s-2,34,a-2,49,3);box(sleeve[0],a-4,52,9,3);
        if(s===nearHand&&has('watch')){box(black,a-4,53,9,3);box(watch,a-2,52,5,5);box(white,a-1,53,2);}
        oval(ink,a,58,3,4);oval(glove||skin,a,58,2,3);
        palms[s===nearHand?'left':'right']=[48+a,74+dy];
      }
      userArm(farArm);
      oval(ink,0,44,12,16);box(ink,-11,40,23,19);
      oval(cream,0,44,11,15);box(cream,-10,40,21,17);
      box(tan,-10,55,21,3);box(ivory,-9,40,2,14);
      drawPattern(ctx,patterns.get('top_style'),{x:34,y:48+dy,w:28,h:21,shape:'top'},back);
      const mid=side*(profile?5:2);
      if(!back){
        if(outer&&!has('closed'))box((middle||inner)[1],mid-4,33,9,22);
        if(middle){
          for(let j=0;j<11;j++){
            const w=5-Math.floor(j/2);box(inner[1],mid-w,33+j,2*w+1);
            for(const s of [-1,1])box(middle[2],mid+s*w,33+j,2);
          }
        }
        if(has('tie')||has('bow')){box(tie||'#645476',mid-1,34,3,middle?9:17);box('#ac99c0',mid-2,34,5,3);}
        if(!has('tie'))for(let k=39;k<55;k+=5)box(has('closed')?ivory:tan,mid,k,2,2);
        if(has('closed')){box(tan,mid-1,32,2,23);box(ivory,mid,34,2,4);}
        if(has('clip')){box('#cedde8',mid+5,38,2,7);box(white,mid+3,40,6,2);}
      }
      drawPattern(ctx,patterns.get('outer_style'),{x:29,y:48+dy,w:38,h:27,shape:'outer'},back,!has('closed'));
      drawPattern(ctx,patterns.get('bottom_style'),{x:33,y:63+dy,w:30,h:40,shape:'bottom'},back);
      if(has('bag')){
        const b=back?-1:1;
        line(ink,-b*9-1,33,b*12-1,55,4);line(bag,-b*9,33,b*12,55,2);
        box(ink,b*13-8,54,17,14);box(bag,b*13-7,55,15,12);
        box('#835839',b*13-7,60,15,2);box(gold,b*13-1,59,3,4);
      }
      userArm(-farArm);
      // 混搭没有专属整身图时也沿用新版发型。取无眼镜或有眼镜的同人头部。
      if(userBodies){
        const col=bodyOrder.indexOf(dir),x=48-([48,47,48,49,48,48,48,48][col]);
        ctx.drawImage(userBodies,col*96+27,has('glasses')?230:6,42,30,27+x,18+dy,42,30);
        faceDetails(ctx,6,col,x,12+dy,expression,!walk&&i===3);
      }else{
      oval(ink,0,17,16,16);oval('#393245',0,16,15,14);oval('#52445a',-2,12,12,9);
      if(!back){
        oval(peach,face,23,profile?9:11,9);oval(skin,face,23,profile?8:10,8);
        for(const s of eyes){
          const ex=profile?side*11:face+s*5;
          const blink=expression==='sleep'||(!walk&&i===3);
          box(ink,ex-2,21,4,blink?1:5);
          if(!blink)box(white,ex-1,22);
          if(has('glasses')){
            box(rim||'#697584',ex-4,20,9);box(rim||'#697584',ex-4,26,9);
            for(const e of [-4,4])box(rim||'#697584',ex+e,20,1,7);
            box(white,ex-3,21,2);if(!profile)box(rim||'#697584',face-1,22,3);
          }
        }
        box(tan,face+side*(profile?6:1)-1,28,2);
        for(let a=-2;a<3;a++)line('#393245',a*5-3,10,a*5+side*3-3,12+Math.abs(a)*2,6);
      }
      box('#796076',-9,8,7,2);box('#796076',1,7,4);
      }
      if(pinColor&&has('hairpin')&&(!profile||side<0)){
        const x=back?-10:10;oval(ink,x,11,4,3);oval(pinColor,x,11,3,2);
      }
      alignBody(palms);
      const user={canvas,dir,url:canvas.toDataURL(),rect:[0,0,96,128],duration:walk?100:[1150,390,1420,110][i],
        root:[48,111],feet,palms,head:[48,32+dy],pelvis:[48,65+dy],spine:[48,53+dy],facing:dirs[dir]};
      remember(key,user);
      return user;
    }
    const palms={};
    function arm(s){
      const x=(profile?7:15)*s-side*stride*s, y=55-s*side;
      line(ink,s*9-5,32,x-5,y-9,10);
      line(tan,s*9-4,33,x-4,y-9,8);
      line(cream,s*9-4,33,x-4,y-10,7);
      line(ivory,s*9-3,33,x-3,y-11,4);
      oval(ink,x,y,3,4);oval(glove||peach,x,y,2,3);box(glove||skin,x-2,y-3,4,5);
      box(ink,x-5,y-7,10,5);box(cream,x-4,y-7,8,4);
      for(let a=-3;a<=3;a+=3)box(ivory,x+a,y-7,1,3);
      if(s===nearHand){
        if(has('watch')){box(black,x-4,y-5,8,2);box(watch,x-1,y-6,3,3);}
        if(has('bracelet')){box('#6047a5',x-3,y-4,7,2);box(glow,x,y-4,2,2);}
      }
      palms[s===nearHand?'left':'right']=[48+x,16+y+dy];
    }
    arm(farArm);
    oval(ink,0,41,12,15);box(ink,-11,39,23,16);
    box(tan,-10,34,21,20);box(cream,-10,34,19,18);
    const mid=side*(profile?6:3);
    if(!back){
      if(has('shirt')||has('tee'))box(inner?.[1]||white,mid-4,32,9,15);
      box(skirt[0],mid-4,47,9,4);
      box(gold,mid-1,48,3,2);
      for(const s of [-1,1]){
        line(ivory,mid+s*5-1,33,mid+s*5-1,52,3);
        if(!has('bow')&&!has('tie'))continue;
        line(tie||(silver?'#532d70':black),mid-1,35,mid+s*3-1,42,2);
        oval(tie||black,mid+s*3,35,2,2);
        box('#635065',mid+s*3-1,34,2);
      }
      if(has('bow')||has('tie'))box('#b38350',mid-1,35,2,2);
      if(has('tee'))for(const [x,y] of [[-2,39],[2,41],[-1,44]])box(hair,mid+x,y,2,2);
      if(has('closed'))box(cream,mid-6,34,12,18);
      drawPattern(ctx,patterns.get('top_style'),{x:34,y:48+dy,w:28,h:21,shape:'top'},back);
      drawPattern(ctx,patterns.get('bottom_style'),{x:33,y:63+dy,w:30,h:40,shape:'bottom'},back);
      if(has('cardigan'))for(let k=40;k<53;k+=5)box(tan,mid+(has('closed')?0:5),k,2,2);
      drawPattern(ctx,patterns.get('outer_style'),{x:29,y:48+dy,w:38,h:27,shape:'outer'},back,!has('closed'));
      if(has('headphones'))for(const s of [-1,1]){
        oval(ink,mid+s*6,35,4,5);oval('#989dc3',mid+s*6,35,3,4);box(white,mid+s*6-2,33,2,4);
      }
    }
    if(has('bag')){
      const b=back?-1:1, c=bag;
      line(ink,-b*9,33,b*12,56,4);line(c,-b*9+1,33,b*12+1,56,2);
      box(ink,b*13-7,51,15,14);box(c,b*13-6,52,13,12);
      box(tan,b*13-6,56,13);box(gold,b*13-1,55,3,4);
      if(twin){box(white,b*13+3,60,5);box(white,b*13+5,58,1,5);}
    }
    arm(-farArm);
    if(back)locks();
    if(back)for(let s=-1;s<=1;s++)curl(s||1,s*6,15,45-Math.abs(s)*3,swing*(s||1)-1,true);
    // 头像只替换头部。可靠识别到眼睛时沿用原脸眨眼、阅读或闭眼。
    // 预览直接合成整身，绝不安装未确认的部件或污染正式帧缓存。
    const head=previewHead||heads.get(model)?.get(dir)||defaults.get(model)?.get(dir);
    const marks=head&&eyeAnchors(head,dir);
    if(head && (back||expression==='neutral'||marks)){
      ctx.imageSmoothingEnabled=false;
      ctx.drawImage(head,22,8+dy);
      const points=marks||eyes.map(s=>({x:profile?side*10:face+s*5,y:19}));
      for(const [index,{x,y}] of points.entries()){
        if(marks){
          const closed=expression==='sleep'||(!walk&&i===3),pink=twin&&eyes[index]===-1;
          if(expression==='frown')line(ink,x-2*eyes[index],y-1,x+2*eyes[index],y-3);
          if(closed){
            box('#ffe3d4',x-2,y-1,5,4);box(ink,x-2,y+1,5);
          }else{
            const top=expression==='focus'?y+1:y;
            box(ink,x-2,top,5);box(ink,x-1,top+1,3,y+4-top);
            box(pink?'#d45aa6':silver?'#8a72b8':'#bf602b',x-1,top+1,3,y+3-top);
            box(white,x-1,top+1);box(black,x,top+1);box(pink?'#f2a6ce':silver?'#dbbeee':'#ffb763',x,y+3,2);
          }
        }
        if(has('glasses')){
          box(rim||'#766579',x-4,y-1,9);box(rim||'#766579',x-4,y+5,9);
          for(const edge of [-4,4])box(rim||'#766579',x+edge,y-1,1,7);
          box(white,x-3,y,2);
          if(index)line(rim||'#766579',points[0].x+4,points[0].y+1,x-4,y+1);
        }
      }
      if(marks&&!back&&expression==='smile'){
        const x=profile?points[0].x+side*2:(points[0].x+points[1].x)/2+side;
        const y=points[0].y+7;
        box('#aa5055',x-1,y,3);box('#bd7071',x+2,y-1);box('#bd7071',x-2,y-1);
      }
    }else{
      // 头顶、刘海和远侧脸根据朝向分别绘制。
      // 保持异色瞳的解剖侧，正侧面只绘制可见眼睛。
      oval(ink,0,16,17,16);oval(dark,0,16,16,15);
      oval(red,0,14,16,13);oval(hair,-1,12,14,11);
      if(!back){
        const rw=profile?8:11;
        oval(dark,face,21,rw+1,12);oval(peach,face,21,rw,11);oval(skin,face,22,rw,9);
        for(const s of eyes){
          const x=profile?side*11:face+s*5, w=s===side?4:5;
          box('#e9836b',x-2,26,4);
          const closed=expression==='sleep'||(!walk&&i===3);
          const top=closed?23:expression==='focus'?21:19;
          box(ink,x-2,top,w+1,closed?1:2);
          if(expression==='frown')line(ink,x-3*s,18,x+2*s,16);
          if(!closed){
            const pink=twin&&s===-1;
            box(ink,x-2,top+1,w,25-top);
            box(pink?'#9a347c':silver?'#685393':'#9f4820',x-1,top+2,w-2,24-top);
            box(pink?'#ed6dc0':silver?'#b099d9':'#f29b3e',x-1,24,w-2,2);
            box(white,x-1,top+1);box(ink,x,top+2,1,2);
          }
          if(has('glasses')){
            const frameColor=rim||'#766579';
            box(frameColor,x-4,20,9);box(frameColor,x-4,26,9);
            for(const edge of [-4,4])box(frameColor,x+edge,20,1,7);
            box(white,x-3,21,2);box(frameColor,face-1,22,3);
          }
        }
        box('#ae5751',face+side*(profile?6:1)-1,28,3);
        if(expression==='smile')for(const s of [-1,1])box('#ae5751',face+side+s*2,27);
        for(const s of [-1,1]){
          if(profile&&s===side)continue;
          const x=straight?s*14:profile?s*7:s===side?side*16:-side*12;
          curl(s,x,11,s===side?22:33,0,true);
        }
        for(let a=-2;a<=2;a++){
          const x=face+a*5, n=10+(a===0?4:Math.abs(a)*2);
          for(let k=0;k<n;k++){
            const w=Math.min(4,Math.ceil((n-k)*.48)), u=x-Math.round(side*(n-k)/4);
            box(shadow,u-w,5+k,2*w+1);box(hair,u-w+1,5+k,2*w-1);
            if(k===4||k===5)box(glow,u-w+2,5+k,w);
          }
        }
      }else{
        oval(red,0,24,15,11);
        for(let a=-2;a<=2;a++){
          const x=a*6;
          line(shadow,x,11,x+side*2,35+Math.abs(a)*2,2);line(hair,x-1,10,x+side,34,2);
          box(glow,x-2,10+Math.abs(a),4,2);
        }
      }
      if(silver||twin){
        line(shadow,-2,1,-3,-5,3);line(hair,-2,-4,3,-6,3);box(glow,3,-6,3,3);
      }
      if(twin)for(const s of [-1,1]){
        const x=s*17,y=10+s*side;
        oval(ink,x,y,7,8);oval(shadow,x,y,6,7);oval(hair,x,y-1,5,5);
        oval(red,x,y,3,3);box(glow,x-3,y-5,4,2);box(hair,x,y,2,2);
      }
      box(glow,-9,6,7,2);box(silver||twin?white:gold,-7,6,3);box(glow,2,5,4);
    }
    // 花饰固定于本人左侧。远侧只露出外缘，发带与花瓣分别处理。
    const near=side!==1, f=(back?-1:1)*(profile?6:near?12:16), fy=near?13:10;
    if(has('earrings')&&!back)for(const s of eyes)box(rim||gold,s*11,29,2,3);
    const pin=has('hairpin')&&!(profile&&!near);
    if(pin&&(silver||twin)){
      if(silver){
        box(dark,f-1,fy+3,3,14);box(white,f,fy+4,1,12);
        for(const s of [-1,1])for(const t of [-1,1]){
          oval(dark,f+s*2,fy+t*2,3,3);oval(white,f+s*2,fy+t*2,2,2);box(red,f+s*2,fy+t*2);
        }
      }else{
        for(let a=-5;a<=5;a++){
          const r=Math.floor(5/(Math.abs(a)+1));
          box(ink,f-r-1,fy+a,2*r+3);box(white,f-r,fy+a,2*r+1);
        }
      }
    }else if(pin){
      if(near){
        line(ink,f-1,fy+4,f+2,fy+18,4);line(black,f,fy+4,f-4,fy+16,3);
        box(ivory,f+2,fy+16,3,5);box(cream,f+1,fy+20,4,2);
        for(let s of [-1,1])oval(black,f+s*3,fy+5,3,3);
      }
      for(const [a,b] of [[0,-3],[3,0],[0,3],[-3,0]]){
        if(!near && a===(back?3:-3))continue;
        oval(dark,f+a,fy+b,2,2);oval('#ff932e',f+a,fy+b,1,1);
      }
      box(gold,f-1,fy-1,3,3); box(white,f-1,fy-1);
    }
    if(pin&&pinColor)box(pinColor,f-2,fy-2,5,5);
    alignBody(palms);
    const result={canvas,dir,url:canvas.toDataURL(),rect:[0,0,96,128],duration:walk?100:[1150,390,1420,110][i],
      root:[48,111],feet,palms,head:[48,32+dy],pelvis:[48,65+dy],spine:[48,53+dy],
      flower:pin&&!silver&&!twin?[48+f,16+fy+dy]:null,facing:dirs[dir]};
    if(!previewHead)remember(key,result);
    return result;
  }
  const seatOffset=[0,-5,0,5,-3,3,-3,3],seatPalm=[48,27,48,69,37,27,69,59];
  function lapOffset(dir,props,prop){
    if(props.length<2)return 0;
    const sign=(prop.hands[0]==='left'?1:-1)*(dir.startsWith('n')?-1:1);
    return sign*7;
  }
  function seatedGrip(actor,iso,projection,prop=null,floor=false){
    const p=actor.pixelPose,dir=actor.pixelDir,col=bodyOrder.indexOf(dir),props=p.contacts?.props||[];
    if(p.posture!=='sit'||!prop||p.work?.kind==='piano'||p.map_kind==='piano'||col<0)return null;
    const pelvis=p.contacts?.points?.pelvis;
    if(!Array.isArray(pelvis)||pelvis.length!==3||!pelvis.every(Number.isFinite))return null;
    const [x,y,z]=pelvis,[u,v]=iso(x,y,z*projection.pixelsPerMetre);
    // 站坐过渡图的原点是地面；落座后的道具与整身原画都以座面为原点。
    const [fx,fy]=iso(p.anchor[0],p.anchor[1],floor?0:p.anchor[2]*projection.pixelsPerMetre);
    return [Math.round(u-fx)+seatOffset[col]+seatPalm[col]+(floor?0:lapOffset(dir,props,prop)),108+Math.round(v-fy)];
  }
  // 支撑姿势独立落格。逐段投影四肢和躯干，保留局部深度，不缩放站姿图。
  function resting(actor){
    const p=actor.pixelPose;
    if(!['lie','lean','recline'].includes(p.posture)||p.contacts.props.length||actor.bound||actor.hand_links?.length)return null;
    return bodyArt(actor.pixelModel,actor.pixelDir,p.appearance||{},p.posture);
  }
  // 场景选材与支撑帧共用判定，不能把站姿图或不适用的坐姿图当成任意姿势素材。
  function supportArt(actor){
    const pose=actor.pixelPose,model=actor.pixelModel,look=pose.appearance||{},props=pose.contacts.props;
    const player=pose.posture==='sit'&&pose.work?.kind==='piano'&&pose.contacts.working?.length===2&&
      !actor.bound&&!actor.hand_links?.length&&!props.length&&bodyArt(model,actor.pixelDir,look,'keys');
    const upright=pose.posture==='sit'&&pose.map_kind==='bed'&&!props.length&&!actor.bound&&
      !actor.hand_links?.length&&bodyArt(model,actor.pixelDir,look,'recline');
    const flat=upright||resting(actor);
    const art=bodyArt(model,actor.pixelDir,look,'sit');
    // 只有校准过肩、袖、膝的原画使用琴姿变体。其他配装仍按真实关节落位。
    const keyboard=pose.work?.kind==='piano'&&!props.length&&pose.contacts.working?.length===2&&
      art&&!art.custom&&!art.user&&actor.pixelDir.length===2;
    const seated=pose.posture==='sit'&&(keyboard||(pose.work?.kind!=='piano'&&pose.map_kind!=='piano'));
    return {player,upright,flat,art:seated?art:null,keyboard};
  }
  const supportPoints=['pelvis','chest','head',...['left','right'].flatMap(side=>
    ['shoulder','palm','knee','ankle','toe'].map(j=>side+'_'+j))];
  function canRender(actor){
    const {pixelPose:p,pixelModel:model,pixelDir:dir,anchor}=actor;
    const vector=(v,n)=>Array.isArray(v)&&v.length===n&&v.every(Number.isFinite);
    if(!directions.includes(dir)||!(model==='user'||Object.hasOwn(samples,model))||
       !Array.isArray(p?.appearance?.layers)||!vector(p.anchor,3)||!vector(p.facing,2)||
       !Number.isFinite(anchor?.x)||!Number.isFinite(anchor.y))return false;
    const c=p.contacts;
    if(!c)return p.posture==='stand';
    if(!Array.isArray(c.props)||!c.points||!Object.values(c.points).every(v=>vector(v,3))||
       !c.props.every(prop=>Array.isArray(prop?.hands)&&prop.hands.length>0&&
         prop.hands.every(side=>side==='left'||side==='right')))return false;
    return p.posture==='stand'||(['sit','lie','lean','recline'].includes(p.posture)&&
      supportPoints.every(k=>vector(c.points[k],3)));
  }
  // 仅判断是否有整身原画，不能用它决定能否显示分件人物。
  function hasArtwork(actor){
    const {pixelPose:p,pixelModel:model,pixelDir:dir}=actor,look=p?.appearance;
    if(!dir||!model||!Array.isArray(look?.layers))return false;
    if(p.posture==='stand'){
      return !!bodyArt(model,dir,look,'stand');
    }
    if(!p.contacts?.points||!p.contacts.props)return false;
    const {player,flat,art}=supportArt(actor);
    return !!(player||flat||art);
  }
  const pinImages=new WeakMap();
  function pinAvatar(model){
    const custom=heads.get(model);
    const tile=custom?.get('s')||custom?.get('sw')||custom?.get('se')||defaults.get(model)?.get('s');
    if(!tile)return '';
    if(!pinImages.has(tile))pinImages.set(tile,tile.toDataURL());
    return pinImages.get(tile);
  }
  // 原画实测：每格以坐骨为零，记录发顶和鞋底距离，卧姿记录沿床方向的投影宽度。
  // 与 102 像素站姿、89 像素坐姿同尺。仅在绘制时换算，接触点和图集不缩放。
  const proportions={
    lean:[[75,76,71,70],[77,78,74,74],[84,83,76,74],[78,77,73,72],[74,74,70,69],[78,78,70,71]],
    feet:[[38,35],[36,38],[32,32],[44,44],[34,34],[44,44]],
    recline:[[71,67,68,67],[72,72,71,70],[77,77,73,72],[70,70,69,70],[69,69,69,69],[70,71,67,68]],
    lie:[[129,123,140,140],[140,136,144,138],[135,137,153,153],[143,135,144,143],[133,132,135,146],[139,136,145,139]],
    keys:[[78,78,76,76],[84,84,85,85],[79,79,82,82],[77,76,77,77],[74,74,75,75],[75,75,76,76]]
  };
  function artScale(art,pose){
    const row=art.sy/192%6,col=art.sx/192;
    const scale=({lean:60,recline:54,lie:104,keys:60})[pose]/proportions[pose][row][col];
    const lower=pose==='lean'&&col<2?28/proportions.feet[row][col]:scale;
    return [scale,lower];
  }
  // 以床面长轴为经线，沿横向拱起，按屏幕深度从远到近铺被。被沿不越过肩颈。
  function quilt(ctx,hip,dir,amount,breath){
    if(!(amount>0))return;
    const side=dir.endsWith('e')?1:-1,front=dir.startsWith('n')?-1:1;
    const edge=Math.round(41-amount*(front>0?55:49));
    const colors=['#7887a5','#8b9cba','#a0b1d0','#aebeda','#bdcce4','#d4def0','#e8eff9'];
    // 不同鞋尖高度有差异，贴着已经过家具深度裁剪的足部轮廓补出被角。
    if(ctx.getImageData){
      const data=ctx.getImageData(0,0,192,192).data;
      for(let i=Math.max(24,edge+3);i<76;i++){
        const x=hip[0]+side*i;
        let top=192,bottom=0;
        for(let j=0;j<192;j++)if(data[(j*192+x)*4+3]>96){top=Math.min(top,j);bottom=j;}
        if(top>bottom)continue;
        ctx.fillStyle=colors[2];ctx.fillRect(x-2,top-2,5,bottom-top+5);
        ctx.fillStyle=colors[4];ctx.fillRect(x-2,top-2,5,2);
      }
    }
    for(let z=-84;z<=84;z++)for(let dx=-85;dx<=85;dx++){
      const t=(dx+front*z)/2,u=dx-t;
      const start=edge+Math.round(2*Math.sin(u/8));
      if(t<start||t>46||Math.abs(u)>24)continue;
      const arch=Math.max(0,1-(u/24)**2),hem=t-start;
      const puff=arch*(12+3*Math.cos(t/9)+Math.max(0,7-Math.abs(t-34)*.85)+(breath&&t<0?1:0));
      const h=Math.round(puff*Math.min(1,(47-t)/8)+(hem<6?3:0)+arch*Math.sin(u*.48+t*.16));
      const fold=Math.sin(u*.48+t*.16)+.5*Math.sin(t*.54+u*.1);
      const shade=Math.round(1+2*arch+.55*fold+front*u*.035);
      const band=hem<1?6:hem<6?5:hem<7?1:hem<8?4:Math.max(0,Math.min(4,shade));
      const x=hip[0]+side*dx,y=hip[1]+8+Math.round(z*.525);
      ctx.fillStyle=colors[Math.max(0,shade-1)];ctx.fillRect(x,y-h,1,Math.max(2,h+1));
      ctx.fillStyle=colors[band];ctx.fillRect(x,y-h,1,3);
    }
  }
  const headCrops=new WeakMap();
  function headBounds(canvas){
    if(headCrops.has(canvas))return headCrops.get(canvas);
    const ctx=canvas.getContext('2d');
    if(!ctx.getImageData)return [22,8,52,41];
    const data=ctx.getImageData(22,8,52,41).data;
    let l=52,t=41,r=-1,b=-1;
    for(let y=0;y<41;y++)for(let x=0;x<52;x++)if(data[(y*52+x)*4+3]>96){
      l=Math.min(l,x);r=Math.max(r,x);t=Math.min(t,y);b=Math.max(b,y);
    }
    const bounds=r<0?[22,8,52,41]:[22+l,8+t,r-l+1,b-t+1];
    headCrops.set(canvas,bounds);return bounds;
  }
  function supported(actor,boxes,iso,projection,depth,leaf=0,lift=''){
    const pose=actor.pixelPose, model=actor.pixelModel, dark='#342638';
    const look=pose.appearance||{};
    const {has,knit,shades,skirt,sock,shoe,silver,twin,inner,middle,outer,sleeve,watch,bag,glove,tie,patterns}=style(model,look);
    const [,cloth,light]=knit;
    const size=192,o=size/2,base=iso(...pose.anchor.slice(0,2),pose.anchor[2]*projection.pixelsPerMetre);
    const env=depth(boxes,base[0]-projection.ox-o,base[1]-projection.oy-o,size,size,1);
    const canvas=document.createElement('canvas');canvas.width=canvas.height=size;
    const ctx=canvas.getContext('2d'), pts={};
    for(const [key,[x,y,z]] of Object.entries(pose.contacts.points)){
      let [u,v]=iso(x,y,z*projection.pixelsPerMetre);
      pts[key]=[Math.round(o+u-base[0]),Math.round(o+v-base[1]),(x+y)*projection.hw];
    }
    // 只抬离键盘一只手，不修改实际骨架、琴凳位置或手部占用。
    if(lift&&look.playing&&pose.work?.kind==='piano'&&pose.contacts.working?.includes(lift)){
      pts[lift+'_palm'][1]-=3;
    }
    const blend=(a,b,t)=>a.map((v,k)=>v+(b[k]-v)*t);
    function dab([x,y,z],radius,c){
      ctx.fillStyle=c;
      for(let j=-radius;j<=radius;j++){
        const r=Math.round(Math.sqrt(radius*radius-j*j));
        for(let i=-r;i<=r;i++){
          const u=Math.round(x+i),v=Math.round(y+j);
          if(env[v*size+u]<=z+radius*.7+2)ctx.fillRect(u,v,1,1);
        }
      }
    }
    function tube(a,b,r,c){
      const n=Math.max(1,Math.ceil(Math.hypot(a[0]-b[0],a[1]-b[1])));
      for(const [w,col] of [[r,dark],[r-1,c]])for(let k=0;k<=n;k++)dab(blend(a,b,k/n),w,col);
    }
    const {pelvis:hip,chest,head}=pts, sides=['left','right'].sort((a,b)=>pts[a+'_shoulder'][2]-pts[b+'_shoulder'][2]);
    const rear=actor.pixelDir[0]==='n';
    const props=pose.contacts.props;
    const {player,upright,flat,art,keyboard}=supportArt(actor);
    if(player){
      const near=pts[sides[1]+'_palm'],far=pts[sides[0]+'_palm'];
      const side=actor.pixelDir.endsWith('e')?1:-1;
      const knee=blend(pts.left_knee,pts.right_knee,.5);
      // 原画以坐骨和腕部为锚。只在袖口附近反向采样，琴凳进深和手腕抬落不改变腿、肩或座位。
      const output=ctx.createImageData(size,size),dst=new Uint32Array(output.data.buffer);
      const src=keyPixels(player),reach=side*(near[0]-hip[0]),target=side*(far[0]-hip[0]);
      const lifted=lift&&pts[lift+'_palm'];
      const index=player.sy/size;
      const [scale]=artScale(player,'keys');
      const handLine=rear?[-22,-26,-23,-23,-20,-20][index]:[-15,-16,-12,-9,-6,-8][index];
      for(let j=-91;j<54;j++){
        const y=hip[1]+j;
        const legDepth=blend(hip,knee,Math.min(1,Math.max(0,(j+12)/18)))[2];
        for(let i=-72;i<80;i++){
          const x=hip[0]+side*i;
          const hand=(i>(target+reach)/2)===rear?near:far;
          const t=Math.min(1,Math.max(0,(i-9)/Math.max(1,Math.max(target,reach)-12)));
          // 凳面在臀部下方，腿脚则伸向琴体。两段独立比较，避免凳面割去臀部。
          let z=legDepth+6;
          if(rear&&i>9&&j<=-11)z=Math.max(hand[2],hip[2]-i)+6;
          if(rear&&j>=-10&&j<11&&i<15)z=Math.max(z,hip[2]+Math.min(j,7)*projection.hw/projection.hh+2);
          if(boxes.length&&env[y*size+x]>z)continue;
          const wrist=hand[1]-hip[1];
          const w=rear?Math.min(1,Math.max(0,(j+44)/14,(-j-6)/12)):
            Math.max(0,Math.min(1,(j+29)/22,(22-j)/18));
          // 手腕区保持原来的键位采样，袖口逐渐过渡到统一比例的肩胯。
          const bend=t*w;
          const mix=Math.min(1,t*1.65)*Math.min(1,w*1.5);
          const u=i+(i/scale-i)*(1-mix)-bend*(Math.max(reach,target)-(rear?42:32));
          const adjust=rear?handLine-near[1]+hip[1]:Math.max(-9,handLine-far[1]+hip[1]);
          const farArm=rear&&index===4?Math.max(0,1-Math.abs(i-target)/12)*
            Math.max(0,1-Math.abs(j+30)/10):0;
          const v=j+(j/scale-j)*(1-mix)+bend*adjust+farArm*7;
          if(Math.abs(u)>94||Math.abs(v)>91)continue;
          const raise=lifted===hand?3*Math.min(1,t*2)*w*Math.max(0,1-Math.abs(j-wrist)/16):0;
          dst[y*size+x]=src[(o+Math.round(v+raise))*size+o+side*Math.round(u)];
        }
      }
      ctx.putImageData(output,0,0);
      return canvas.toDataURL();
    }
    // 床心没有可以垂腿的边缘。坐起时用同一套斜靠原画伸腿，绕骨盆扶直上身。
    if(flat){
      // 以承重面为原点。每列沿头胸、膝足之间的实际投影插值，头枕高度来自接触点。
      const foot=blend(pts.left_ankle,pts.right_ankle,.5);
      const sign=actor.pixelDir.endsWith('e')?1:-1;
      const lying=pose.posture==='lie',lean=pose.posture==='lean';
      const ox=hip[0]-o+(lying?sign*2:0),oy=hip[1]-o+(lying?Math.sign(foot[1]-head[1]):0);
      const slope=projection.hw/projection.hh;
      ctx.imageSmoothingEnabled=false;
      if(boxes.length){
        ctx.beginPath();
        for(let u=0;u<size;u++){
          const t=Math.max(0,Math.min(1,(u-head[0])/(foot[0]-head[0])));
          const axis=blend(head,foot,t),offset=axis[2]+(.5-axis[1])*slope;
          // 床头视角下发丝铺在枕面，不能沿屏幕向下无限延展到床头板前。
          const limit=lying&&rear?head[2]+12+sign*(u-head[0]):Infinity;
          const along=(u-hip[0])*sign;
          const leg=hip[2]+(foot[2]-hip[2])*Math.min(1,Math.max(0,along/(lean?23:46)));
          let start=0;
          for(let v=0;v<=size;v++){
            let z=Math.min(offset+v*slope,limit);
            if(!lying){
              // 后仰时头部离开床面。背靠、扶手按肩胯深度裁切，腿部则沿脚踝方向延展。
              const upper=Math.min(1,Math.max(0,(hip[1]-v-4)/38));
              const torso=hip[2]+(head[2]-hip[2])*upper;
              z=(along>6&&v>=hip[1]-(rear?32:8)?leg:torso)+(upper*5+5);
              if(lean&&!rear&&v>=hip[1]-10){
                // 小腿跨过座缘，两只鞋在同一前向平面，外侧脚不能被坐垫截断。
                const edge=2*foot[2]-hip[2]-along+4;
                z=Math.max(z,Math.min(edge,hip[2]+(v-hip[1]+10)*2.5));
              }
              if(lean){
                // 靠背内沿是一个竖直面。同一深度画整排发丝会在反面穿出靠背。
                z=rear?Math.min(z,hip[2]+along+18):Math.max(z,hip[2]-along-18);
              }else{
                // 落在被面上的发尾与裤脚不能沿用抬高的头部深度。
                z=Math.max(z,hip[2]+(v-hip[1])*slope);
              }
            }
            if(v===size||env[v*size+u]>z+2){
              if(v>start)ctx.rect(u,start,1,v-start);
              start=v+1;
            }
          }
        }
        ctx.clip();
      }
      const [scale,lower]=artScale(flat,lying?'lie':lean?'lean':'recline');
      const half=Math.round(o*scale),sh=Math.round(o*lower);
      const bx=ox+o,by=oy+o,turn=look.listenTurn||0;
      // 反向逐行采样，头、肩随姿势变化，坐骨及贴地的脚不随呼吸移动。
      const top=half+(upright?10:0);
      for(let dy=-top;dy<sh;dy++){
        const k=Math.max(0,Math.min(1,(-dy-4)/38));
        const tilt=upright?Math.round(16*k)*sign:0;
        const shift=tilt+(lying?0:Math.round(3*k*turn));
        const source=Math.round((dy+(upright?Math.round(6*k):0))/(dy<0?scale:lower));
        if(source < -o||source>=o)continue;
        const inhale=lift==='inhale'&&Math.abs(dy-(lying?-4:-18))<6;
        ctx.drawImage(flat.image,flat.sx,flat.sy+o+source+(inhale?1:0),size,1,bx-half+shift,by+dy,half*2,1);
      }
      if(lying&&pose.map_kind==='bed')quilt(ctx,hip,actor.pixelDir,look.covered,lift==='inhale');
      return canvas.toDataURL();
    }
    if(art){
      const {image,row,sx,sy,user,custom}=art,col=bodyOrder.indexOf(actor.pixelDir);
      const dx=seatOffset[col],x=hip[0]-48+dx,y=hip[1]-79;
      const knee=blend(pts.left_knee,pts.right_knee,.5);
      const right=actor.pixelDir.endsWith('e');
      function playArm(s){
        const near=s===sides[1], shoulder=rear?[35,37,35][row]:[50,50,49][row];
        const a=[x+(right?96-shoulder:shoulder)+(near?0:right?3:-3),y+61,pts[s+'_shoulder'][2]];
        const p=pts[s+'_palm'],elbow=blend(a,p,.42);
        elbow[1]+=7;
        const colors=[['#855345','#c69a7e','#efd4bd','#fff1db'],['#604773','#9785b5','#c1b2db','#e9ddfb'],
          ['#494684','#646bbd','#92abf9','#c1dcff']][row];
        for(let layer=0;layer<4;layer++)for(let k=0;k<=32;k++){
          const q=k<16?blend(a,elbow,k/16):blend(elbow,p,(k-16)/19);
          q[1]-=layer*.45;
          dab(q,Math.max(0,(k<16?4:3)-layer),colors[layer]);
        }
        dab(blend(elbow,p,.8),2,colors[1]);dab(p,3,'#885348');dab(p,2,'#ffdec6');
      }
      if(keyboard)playArm(sides[0]);
      // 仅通过身体原画内部的横向微偏转响应倾听，椅面和手的位置不随镜头漂移。
      const turn=look.listenTurn||0;
      for(let j=19;j<108;j++){
        const sway=lift==='sway'&&j>50&&j<66?1:0;
        const shift=Math.round(turn*3*Math.min(1,Math.max(0,(68-j)/20)))+sway;
        let z=blend(hip,knee,Math.max(0,Math.min(1,(j-66)/20)))[2];
        if(!rear&&pose.map_kind==='sofa'&&j>78)z=Math.max(z,Math.min(2*knee[2]-hip[2],hip[2]+(j-78)*2));
        visiblePatch([x+shift,y+j,z],96,1,0,0,j<65?9:4,()=>
          ctx.drawImage(image,sx,sy+j,96,1,x+shift,y+j,96,1));
      }
      if(keyboard){
        // 原坐姿双手交叠在膝上，按各自材质从同张图延展裙摆，不能留下第二双手。
        const [u,v,w,h]= (rear?[[24,75,7,5],[26,72,5,5],[21,75,5,5]]:
                              [[29,74,19,6],[30,71,15,5],[30,75,12,5]])[row];
        const start=right?96-u-w:u;
        for(let k=0;k<h;k++)visiblePatch([x+start,y+v+k,hip[2]],w,1,0,0,4,()=>
          ctx.drawImage(image,sx+start,sy+v+h+1, w,1,x+start,y+v+k,w,1));
        playArm(sides[1]);
      }
      const faceX=x+turn*3;
      if(!custom)visiblePatch([faceX,y+32,head[2]],96,28,0,0,9,()=>
        faceDetails(ctx,user?7:row+3,col,faceX,y,look.expression,lift==='blink'));
      else if(lift==='blink'||look.expression==='sleep')visiblePatch([faceX,y+32,head[2]],96,28,0,0,9,()=>
        customBlink(ctx,image,actor.pixelDir,faceX,y,true));
      for(const prop of props){
        const palm=pts[prop.hands[0]+'_palm'];if(!palm||actor.pixelDir==='n')continue;
        const grip=[x+seatPalm[col]+lapOffset(actor.pixelDir,props,prop),y+76,palm[2]];
        visiblePatch(grip,24,28,-12,-15,6,()=>propAt(ctx,prop,grip,leaf));
      }
      return canvas.toDataURL();
    }
    // 倾听只转头，不旋转坐姿骨架、手中书本或家具的遮挡深度。
    const turn=look.listenTurn===1?1:look.listenTurn===-1?-1:0;
    const headDir=directions[(directions.indexOf(actor.pixelDir)+turn)&7];
    const f=frame(headDir,'idle',lift==='blink'?3:0,model,look,null,true);
    // 混搭、个人头像或手部约束走分层路径。只调整投影后的轮廓，深度、坐骨、
    // 琴键和道具接触点继续使用真实关节。非直立姿势沿座面长轴展开。
    const lying=pose.posture==='lie',extended=lying||pose.posture==='recline',lean=pose.posture==='lean';
    const sign=actor.pixelDir.endsWith('e')?1:-1;
    const [left,top,width,height]=headBounds(f.canvas);
    const dx=Math.round((left+width*.5-48)*.9);
    const w=Math.round(width*.9),h=Math.round(height*.9);
    const crown=extended?54:60;
    if(extended||lean){
      const span=lying?52-w/2:extended?32:13;
      head[0]=hip[0]-sign*Math.round(span)-(lying?dx:0);
      if(lying)head[1]=hip[1]+(rear?12:-21);
    }
    if(!lying)head[1]=hip[1]-crown+Math.round(h/2);
    const center=blend(pts.left_shoulder,pts.right_shoulder,.5);
    for(const side of sides){
      const knee=pts[side+'_knee'],ankle=pts[side+'_ankle'],toe=pts[side+'_toe'];
      const shoulder=pts[side+'_shoulder'],palm=pts[side+'_palm'];
      for(const axis of [0,1]){
        const offset=shoulder[axis]-center[axis];
        shoulder[axis]=Math.round(hip[axis]+(head[axis]-hip[axis])*.65+offset*.83);
        if(extended&&!props.length&&!actor.bound&&!actor.hand_links?.length&&!pose.contacts.working?.includes(side))
          palm[axis]=Math.round(hip[axis]+(palm[axis]-hip[axis])*.8);
      }
      // 鞋底最低点按坐姿图的下半身校准，保持左右脚及前后视角的高差。
      for(const pt of [knee,ankle,toe]){
        pt[0]=hip[0]+Math.round((pt[0]-hip[0])*(extended ? .74 : .68));
        pt[1]=hip[1]+Math.round((pt[1]-hip[1])*(extended ? .74 : .49));
      }
    }
    for(const axis of [0,1])chest[axis]=Math.round(hip[axis]+(head[axis]-hip[axis])*.47);
    // 平躺时头部向坐骨收拢，深度也须同步投影，否则枕面会切过脸部。
    if(lying)head[2]=hip[2]+(head[2]-hip[2])*.68;
    function hair(){
      if(model==='user')return;
      for(const s of [-1,1]){
        const tip=[hip[0]+s*13,hip[1]+2,hip[2]];
        tube([head[0]+s*9,head[1],head[2]],tip,6,shades[2]);
        tube([head[0]+s*8,head[1],head[2]],tip,3,twin?'#c38be3':shades[3]);
      }
    }
    if(!rear)hair();
    for(const s of sides){
      const knee=pts[s+'_knee'],ankle=pts[s+'_ankle'];
      const lower=has('skirt')?(has('tights')?sock:'#ffdec2'):skirt[1];
      tube(knee,ankle,has('skirt')?4:5,lower);
      if(has('socks'))tube(blend(knee,ankle,.68),ankle,4,sock);
      tube(ankle,pts[s+'_toe'],4,has('shoes')||has('sneakers')?shoe:sock);
      tube(hip,knee,6,skirt[1]);
    }
    if(has('skirt')){
      for(let k=0;k<16;k++){
        const edge=blend(pts.left_knee,pts.right_knee,k/15);
        for(let j=0;j<=18;j++)dab(blend(hip,edge,j/18),3,
          skirt[k%5===0||(!silver&&!twin&&j%6===0)?0:j%6===1?2:1]);
        if(silver){
          const hem=blend(pts.left_ankle,pts.right_ankle,k/15);
          for(let j=0;j<10;j++)dab(blend(edge,hem,j/15),3,skirt[k%4===0?0:1]);
        }
      }
    }
    tube(hip,chest,11,cloth);tube(chest,blend(chest,head,.62),9,light);
    tube(blend(chest,head,.54),head,5,'#ffdec2');
    if(!rear){
      const inset=outer&&!has('closed')?(middle||inner)[1]:middle?inner[1]:light;
      tube(blend(hip,chest,middle ? .65 : .35),blend(chest,head,.36),3,
        has('closed')?knit[0]:model==='user'?inset:inner?.[1]||'#fff3df');
      if(has('clip'))dab(blend(chest,pts.right_shoulder,.6),2,'#dbe6f2');
      if(has('bow')||has('tie'))dab(chest,3,tie||(model==='user'?'#9380a4':dark));
    }
    if(has('bag')){
      tube(pts.right_shoulder,hip,2,dark);
      const pouch=[hip[0]+(rear?-11:11),hip[1],hip[2]];
      dab(pouch,8,dark);dab(pouch,7,bag);
      const [x,y,z]=pouch;
      for(let dx=-6;dx<=6;dx++)dab([x+dx,y,z],1,dark);
      dab(pouch,2,'#ffda91');
    }
    if(has('headphones'))for(const s of sides)dab(blend(chest,pts[s+'_shoulder'],.65),4,'#b5b5d3');
    for(const s of sides){
      const a=pts[s+'_shoulder'],b=pts[s+'_palm'],elbow=blend(a,b,.5);
      elbow[1]+=6;
      tube(a,elbow,5,sleeve[1]);tube(elbow,b,4,sleeve[2]);
      if(s==='left'&&(has('watch')||has('bracelet')))dab(blend(b,elbow,.3),4,watch);
      dab(b,3,dark);dab(b,2,glove||'#ffdab8');
    }
    if(rear)hair();
    // 头部与道具同样按接触点深度裁切；不能在身体遮挡完成后整张覆盖家具。
    function visiblePatch([x,y,z],w,h,dx,dy,bias,draw){
      if(!boxes.length){draw();return;}
      const left=Math.max(0,Math.floor(x+dx)),right=Math.min(size,Math.ceil(x+dx+w));
      ctx.save();ctx.beginPath();
      for(let j=Math.max(0,Math.floor(y+dy));j<Math.min(size,y+dy+h);j++){
        let start=left;
        for(let i=left;i<=right;i++)if(i===right||env[j*size+i]>z+bias){
          if(i>start)ctx.rect(start,j,i-start,1);
          start=i+1;
        }
      }
      ctx.clip();draw();ctx.restore();
    }
    const x0=dx-Math.round(w/2),y0=-Math.round(h/2);
    ctx.imageSmoothingEnabled=false;
    visiblePatch(head,w,h,x0,y0,12,()=>ctx.drawImage(f.canvas,left,top,width,height,head[0]+x0,head[1]+y0,w,h));
    if(pose.posture==='lie'&&pose.map_kind==='bed'&&look.covered)
      visiblePatch(hip,164,128,-82,-72,16,()=>quilt(ctx,hip,actor.pixelDir,look.covered,false));
    for(const prop of pose.contacts.props){
      const first=pts[prop.hands[0]+'_palm'],other=pts[prop.hands[1]+'_palm'];
      const p=first&&other?blend(first,other,.5).map(Math.round):first;
      if(p)visiblePatch(p,24,28,-12,-15,6,()=>propAt(ctx,prop,p,leaf));
    }
    return canvas.toDataURL();
  }
  function propAt(ctx,prop,p,leaf=0){
    if(!p)return;
    const [x,y]=p,book=prop.kind==='book',w=book?(prop.opened?18:10):7;
    const l=Math.round(x-w/2);
    if(prop.kind==='box'){
      const u=x-10,v=y-13;
      ctx.fillStyle='#4d3540';ctx.fillRect(u,v,20,15);
      ctx.fillStyle='#c48654';ctx.fillRect(u+1,v+1,18,13);
      ctx.fillStyle='#ebc087';ctx.fillRect(u+1,v+1,18,3);ctx.fillRect(x-2,v+1,4,13);
      ctx.fillStyle='#925936';ctx.fillRect(u+1,v+4,18,1);
      ctx.fillStyle='#ffd3af';for(const d of [-10,7])ctx.fillRect(x+d,y-2,3,4);
      return;
    }
    if(prop.kind==='bag'){
      ctx.fillStyle='#442c32';ctx.fillRect(x-3,y-4,6,4);ctx.fillRect(x-6,y-1,12,13);
      ctx.fillStyle='#b57148';ctx.fillRect(x-5,y,10,11);
      ctx.fillStyle='#744237';ctx.fillRect(x-5,y+4,10,2);
      ctx.fillStyle='#ffda84';ctx.fillRect(x-1,y+4,2,3);
      ctx.fillStyle='#ffd3af';ctx.fillRect(x-2,y-4,4,3);
      return;
    }
    if(prop.kind==='consumable'){
      ctx.fillStyle='#304656';ctx.fillRect(x-4,y-10,8,12);
      ctx.fillStyle='#73b7ad';ctx.fillRect(x-3,y-9,6,10);
      ctx.fillStyle='#ffeac3';ctx.fillRect(x-3,y-12,6,3);ctx.fillRect(x-3,y-6,6,4);
      ctx.fillStyle='#ffd3af';ctx.fillRect(x-3,y-2,3,3);
      return;
    }
    if(book&&books.length){
      const tile=books[prop.opened?(leaf===1?2:leaf===2?3:1):0];
      ctx.drawImage(tile,Math.round(x)-11,Math.round(y)-13);
      const thumb=prop.hands[0]==='left'?l+w-3:l;
      ctx.fillStyle='#442d34';ctx.fillRect(thumb,y-2,4,4);
      ctx.fillStyle='#ffdab8';ctx.fillRect(thumb+1,y-1,2,2);
      return;
    }
    ctx.fillStyle='#302438';ctx.fillRect(l,y-9,w,11);
    ctx.fillStyle=book?'#41617f':'#b86c42';ctx.fillRect(l+1,y-8,w-2,9);
    ctx.fillStyle='#ffedc9';ctx.fillRect(l+1,y-8,w-2,prop.opened?7:2);
    if(prop.opened){ctx.fillStyle='#b58963';ctx.fillRect(x,y-8,1,9);}
    ctx.fillStyle='#ffdab8';ctx.fillRect(l+1,y-2,3,3);
  }
  // 同一帧只保留最近一次持握合成，物品换手或开合即失效。
  function gripPoint(f,prop){
    const a=f.palms[prop.hands[0]],b=f.palms[prop.hands[1]];
    if(!a||!b)return a;
    const side=f.facing?Math.sign(f.facing[0]-f.facing[1]):0;
    return [48+side*(f.dir?.startsWith('n')?24:8),Math.round((a[1]+b[1])/2)-2];
  }
  // 让两手分别托住盒底，手掌跟随此帧的袖口，不改变手部占用。
  function reachArm(ctx,from,to,model,look){
    const {sleeve,glove}=style(model,look);
    const dx=to[0]-from[0],dy=to[1]-from[1],n=Math.ceil(Math.hypot(dx,dy));
    if(n<3)return;
    for(let r=3;r>=1;r--){
      ctx.fillStyle=r===3?'#493647':sleeve[3-r];
      for(let i=0;i<n;i++){
        const t=i/n,x=Math.round(from[0]+dx*t),y=Math.round(from[1]+dy*t+2*Math.sin(Math.PI*t));
        ctx.fillRect(x-r,y-r,2*r+1,2*r);
      }
    }
    ctx.fillStyle='#603e39';ctx.fillRect(to[0]-3,to[1]-3,6,5);
    ctx.fillStyle=glove||'#ffd3af';ctx.fillRect(to[0]-2,to[1]-2,4,3);
  }
  // 袖口延伸时，用原图同列袖色收起垂下的肤色指尖，不动其他手或整身图缓存。
  function cuff(ctx,f,prop){
    if(!ctx.getImageData||!f.dir)return;
    for(const side of prop.hands){
      const palm=f.palms[side];if(!palm)continue;
      const x=Math.round(palm[0])-5,y=Math.round(palm[1])-10;
      const patch=ctx.getImageData(x,y,11,16),d=patch.data;
      for(let j=7;j<16;j++)for(let i=0;i<11;i++){
        const n=(j*11+i)*4,src=(4*11+i)*4;
        if(d[n+3]>128&&d[n]>185&&d[n+1]>125&&d[n]>d[n+2]+18&&d[src+3]>128)
          d.copyWithin(n,src,src+3);
      }
      ctx.putImageData(patch,x,y);
    }
  }
  function drawHeld(ctx,f,prop,model,look){
    const p=gripPoint(f,prop);if(!p)return;
    if(f.dir?.startsWith('n')&&Math.abs(p[0]-48)>17&&prop.hands.length===1){
      const s=Math.sign(p[0]-48);
      reachArm(ctx,[48+s*11,p[1]-6],p,model,look);
    }
    if(prop.hands.length===2)for(const [index,side] of prop.hands.entries()){
      const from=f.palms[side],x=Math.min(61,Math.max(35,from[0]));
      const target=from[0]===f.palms[prop.hands[1-index]][0]?index===0:x<48;
      reachArm(ctx,[x,from[1]-4],[p[0]+(target?-8:8),p[1]],model,look);
    }
    propAt(ctx,prop,p);
  }
  function withProps(f,props,model,look,extended=null){
    if(!props.length&&!extended)return f.url;
    const key=JSON.stringify([extended?.hands,props.map(p=>[p.kind,p.opened,p.hands])]);
    if(f.held?.key!==key){
      const layer=document.createElement("canvas");layer.width=96;layer.height=128;
      const ctx=layer.getContext("2d");
      const behind=prop=>f.dir==='n'||f.dir==='nw'||f.dir==='ne';
      for(const prop of props)if(behind(prop))drawHeld(ctx,f,prop,model,look);
      ctx.drawImage(f.canvas,0,0);
      if(extended)cuff(ctx,f,extended);
      for(const prop of props)if(prop.hands.length===2)cuff(ctx,f,prop);
      for(const prop of props)if(!behind(prop))drawHeld(ctx,f,prop,model,look);
      f.held={key,url:layer.toDataURL()};
    }
    return f.held.url;
  }
  // 站坐中间格：以足底为原点，膝盖向前、骨盆下降、上身微倾。手持物随同一行移动。
  function bend(dir,model,look,props,level,seatGrip=null){
    const f=frame(dir,'idle',0,model,look);
    const canvas=document.createElement('canvas');canvas.width=96;canvas.height=128;
    const ctx=canvas.getContext('2d');ctx.imageSmoothingEnabled=false;
    const [vx,vy]=dirs[dir],side=Math.sign(vx-vy);
    const drop=Math.round(level*14),hip=68+drop;
    const lean=y=>Math.round(side*level*(y<hip?5*Math.min(1,(hip-y)/38):
      7*Math.sin(Math.PI*Math.min(1,(y-hip)/(111-hip)))));
    for(let y=drop;y<111;y++){
      const source=y<hip?y-drop:68+Math.floor(43*(y-hip)/(111-hip));
      ctx.drawImage(f.canvas,0,source,96,1,lean(y),y,96,1);
    }
    for(const prop of props){
      const grip=gripPoint(f,prop);
      if(!grip)continue;
      const y=Math.round(grip[1]<=68?grip[1]+drop:hip+(grip[1]-68)*(111-hip)/43);
      const x=grip[0]+lean(y),mix=level*level;
      if(seatGrip&&dir==='n'&&mix>.5)continue;
      const tx=seatGrip?Math.round(x+(seatGrip[0]+lapOffset(dir,props,prop)-x)*mix):x;
      const ty=seatGrip?Math.round(y+(seatGrip[1]-y)*mix):y;
      if(Math.hypot(tx-x,ty-y)>5){
        // 从袖口接到握书点，避免合书悬在胸前。只绘制这段临时前臂。
        const colors=style(model,look).sleeve;
        for(let r=3;r>=1;r--){
          ctx.fillStyle=colors[3-r];
          for(let i=0;i<=20;i++){
            const u=i/20;
            ctx.fillRect(Math.round(x+(tx-x)*u)-r,Math.round(y+(ty-y)*u+2*Math.sin(Math.PI*u))-r,2*r+1,2*r);
          }
        }
      }
      propAt(ctx,prop,[tx,ty]);
    }
    return canvas.toDataURL();
  }
  // 方向和持物不是步态。重绘同一节点时沿用步钟，不延后下一次落脚。
  const gait=new WeakMap();
  // 场景按实际行程推进步相；独立图集预览没有路径，继续使用时间步钟。
  function travel(node,dir,model,props,look,x,y){
    let state=gait.get(node);
    if(state?.x==null||state.model!==model)state={model,x,y,phase:0};
    const distance=Math.hypot(x-state.x,y-state.y);
    state.phase=distance>.08?0:(state.phase+distance/.016)%8;
    state.x=x;state.y=y;
    const still=state.still??=matchMedia('(prefers-reduced-motion: reduce)').matches;
    const index=still?0:Math.floor(state.phase);
    if(state.index!==index||state.dir!==dir){
      node.setAttribute('href',withProps(frame(dir,still?'idle':'walk',index,model,look),props,model,look));
      state.index=index;state.dir=dir;
    }
    gait.set(node,state);
  }
  function play(node,dir,walking=false,model='claudia',props=[],look={}) {
    let step=0,timer;
    const prev=gait.get(node);
    const start=walking&&prev?.model===model&&prev.start!=null?prev.start:performance.now();
    if(walking)gait.set(node,{start,model});else gait.delete(node);
    const still=matchMedia('(prefers-reduced-motion: reduce)').matches;
    function paint(){
      const elapsed=Math.max(0,performance.now()-start);
      const f=frame(dir,walking?'walk':'idle',walking&&!still?Math.floor(elapsed/100):step++,model,look);
      const url=withProps(f,props,model,look);
      node.setAttribute(node.tagName.toLowerCase()==='image'?'href':'src',url);
      if(!still)timer=setTimeout(()=>{
        if(node.isConnected && !node.closest('#modalMask:not(.open)'))paint();
      },walking?f.duration-elapsed%f.duration:f.duration);
    }
    // 停步时先收回迈得最远的脚，再落到待机图，转向或再次起步可立即取消。
    if(!still&&!walking&&prev?.model===model&&prev.dir===dir&&prev.index%4===2){
      node.setAttribute('href',withProps(frame(dir,'walk',prev.index+1,model,look),props,model,look));
      timer=setTimeout(()=>{if(node.isConnected)paint()},60);
    }else paint();
    return ()=>clearTimeout(timer);
  }
  // 亮度分档，跨档只刷新显示滤镜，保留原帧与调色阶梯。
  function lighting(time,lamp,lights,x,y){
    let value={dawn:94,day:100,dusk:86,night:62}[time]??100;
    if(time==='night'&&lamp==='ceiling')value=98;
    let boost=0;
    for(const p of lights){
      const distance=Math.hypot(x-p.x,y-p.y);
      const t=Math.max(0,1-distance/.36);
      boost=Math.max(boost,Math.round(t*(p.level??2)*2)*6);
    }
    const warm=Math.min(30,(time==='dusk'?18:time==='dawn'?9:0)+boost);
    return 'brightness('+Math.min(118,value+boost)+'%) sepia('+warm+'%)';
  }
  return {directions,canRender,hasArtwork,pinAvatar,frame,direction,play,travel,bend,withProps,gripPoint,reachArm,propAt,seatedGrip,supported,stillFrame,resting,lighting,install,resetHeads,loadArt,loadBodies,loadRest,loadRelax,loadKeys,outfit,clearOutfits,stats:()=>({hits,misses,size:cache.size})};
})();
"""
