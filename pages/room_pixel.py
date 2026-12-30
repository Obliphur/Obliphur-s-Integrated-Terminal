"""剖面像素试装。按角色局部坐标逐层落格，浏览器离线生成透明帧。"""

from .room_parts import PARTS_JS

PIXEL_JS = r"""
const RoomPixel = (() => {
  const cache = new Map();
  // 旧资源只读取底行的翻书道具，人物不取用其中的任何头像图块。
  let books=[];
  function loadArt(image){
    if(image.naturalWidth!==416||image.naturalHeight!==139)throw Error('内置图集尺寸异常');
    function tile(x,y,w,h){
      const c=document.createElement('canvas');c.width=w;c.height=h;
      const ctx=c.getContext('2d');ctx.drawImage(image,x,y,w,h,0,0,w,h);
      const data=ctx.getImageData(0,0,w,h).data;
      let n=0;
      for(let i=3;i<data.length;i+=4)if(data[i]>32)n++;
      if(n<w*h*.15||n>w*h*.96)throw Error('内置图格异常');
      return c;
    }
    books=[0,1,2,3].map(i=>tile(i*22,123,22,16));invalidate();
  }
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
      bag:'#be9662',watch:has('nav_watch')?'#53606f':'#d6c7b2',expression:look.expression||'neutral'};
  }
  // 分件帧、坐卧投影和伸手动画共享同一套配色，不向存档反写推断的视觉信息。
  function ramp(color){
    const mix=(to,t)=>'#'+[1,3,5].map(i=>Math.round(parseInt(color.slice(i,i+2),16)*(1-t)+to*t)
      .toString(16).padStart(2,'0')).join('');
    return [mix(0,.27),color,mix(255,.28)];
  }
""" + PARTS_JS + r"""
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
      bag:twin?'#242949':silver?'#644578':'#6b3831',watch:twin?'#6047a5':'#efb870',
      shoe:has('sneakers')?'#505db7':has('shoes')?'#623837':'#84788a',
      sock:has('tights')?(silver?'#ede8f3':'#523444'):has('socks')?'#ebeffd':'#ffdec2'};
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
    if(!custom&&(look.builtin===false||look.visuals?.length))return null;
    const layers=look.layers?.slice().sort().join(' ');
    const row=user?(layers===undefined?0:userDaily.indexOf(layers)):['claudia','charlotte','gemina'].indexOf(model);
    if(custom)return {image:entry.tiles[col],row:Math.max(0,row),sx:0,sy:0,user,custom:true};
    const image=supportedPose?({lie:restArt,lean:relaxArt,recline:relaxArt,keys:keyArt})[pose]:(user?userBodies:bodies);
    if(!image||row<0||look.missing||(!user&&layers!==undefined&&layers!==daily[row]))return null;
    if(supportedPose){
      // 家具沿两条世界轴放置。混搭或定制配装不能借用常服姿势。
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
  // 仅检测个人整身图中的眼缘。找不到可靠双眼时保留原图，绝不套用他人的眼位。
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
  function frame(dir, action='idle', index=0, model='claudia',look={}) {
    const walk=action==='walk', i=index%(walk?8:4);
    const art=bodyArt(model,dir,look,'stand');
    const key=JSON.stringify([art?.row,art?.custom,look.artKey,model,dir,action,i,look.layers,
      look.visuals,look.expression]);
    if(cache.has(key)){hits++;return cache.get(key);}
    misses++;
    const canvas=document.createElement('canvas');
    canvas.width=96; canvas.height=128;
    if(art){
      const f=standingArt(canvas,art,dir,look,walk,i);remember(key,f);return f;
    }
    const ctx=canvas.getContext('2d');
    const rig=skeleton(model,dir,walk,i),wear=style(model,look);
    const {back,bob,limbs}=rig;
    const pen=pixelPen(ctx,48,16,wear);
    const facePen=pixelPen(ctx,48,16+bob,wear);
    if(model!=='user'&&!back)longHair(rig,wear,facePen);
    drawClothes(rig,wear,pen);
    if(model!=='user'&&back)longHair(rig,wear,facePen);
    const flower=drawFeatures(model,dir,wear,facePen,!walk&&i===3);
    const point=([x,y])=>[48+x,16+y];
    const palms={},feet=[],joints={};
    for(const s of [-1,1]){
      const limb=limbs[s],hand=limb.hand;
      for(const k of ['shoulder','elbow','palm','hip','knee','ankle','toe'])joints[hand+'_'+k]=point(limb[k]);
      palms[hand]=joints[hand+'_palm'];feet.push(point([limb.toe[0],limb.toe[1]+3]));
    }
    const result={canvas,dir,url:canvas.toDataURL(),rect:[0,0,96,128],duration:walk?100:[1150,390,1420,110][i],
      root:[48,111],feet,palms,joints,head:point(rig.head),pelvis:point(rig.pelvis),spine:point(rig.spine),
      flower:flower?point([flower[0],flower[1]+bob]):null,facing:dirs[dir]};
    remember(key,result);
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
    // 分件站坐过渡的每件道具各自跟随真实掌心，不能套用整身图的膝上偏移。
    if(floor&&props.length&&props.every(v=>v.hands.every(h=>p.contacts.points?.[h+'_palm']))&&!hasArtwork(actor)){
      const origin=iso(p.anchor[0],p.anchor[1],0);
      return new Map(props.map(v=>{
        const points=v.hands.map(h=>{
          const [x,y,z]=p.contacts.points[h+'_palm'];
          return iso(x,y,z*projection.pixelsPerMetre);
        });
        const target=points.length>1?lerp(points[0],points[1],.5):points[0];
        return [v,[48+Math.round(target[0]-origin[0]),111+Math.round(target[1]-origin[1])]];
      }));
    }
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
  function supported(actor,boxes,iso,projection,depth,leaf=0,lift=''){
    const pose=actor.pixelPose, model=actor.pixelModel, dark='#342638';
    const look=pose.appearance||{};
    const wear=style(model,look);
    const {has,knit,shades,skirt,sock,shoe,twin,sleeve,watch,bag,glove,tie,bottom,parts}=wear;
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
    // 混搭或手部约束走分层路径。只调整投影后的轮廓，深度、坐骨、
    // 琴键和道具接触点继续使用真实关节。非直立姿势沿座面长轴展开。
    const lying=pose.posture==='lie',extended=lying||pose.posture==='recline',lean=pose.posture==='lean';
    const sign=actor.pixelDir.endsWith('e')?1:-1;
    // 姿势只由骨架决定，帽檐、发饰和转头都不能推动肩膀或坐骨。
    if(extended||lean){
      head[0]=hip[0]-sign*(lying?36:extended?32:13);
      if(lying)head[1]=hip[1]+(rear?12:-21);
    }
    if(!lying)head[1]=hip[1]-(extended?36:42);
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
    // 裤片按两段肢骨弯折，裙摆在双膝之间展开；采样点保持各自家具深度。
    const shoePart=parts.get('shoe_style'),boot=shapeOf(shoePart)==='boots';
    const leg=(s,t)=>along(hip,pts[s+'_knee'],pts[s+'_ankle'],t);
    for(const s of sides){
      const knee=pts[s+'_knee'],ankle=pts[s+'_ankle'];
      tube(hip,knee,5,has('tights')?sock:'#ffdec2');tube(knee,ankle,4,has('tights')?sock:'#ffdec2');
      if(has('socks'))tube(leg(s,1-bounded(parts.get('socks')?.length,0,1,.22)),ankle,4,sock);
      if(!has('skirt')){
        const end=Math.max(.25,wear.pantsLength),hem=bounded(bottom?.design?.hem,6,11,8);
        for(let k=0;k<=32;k++){
          const t=k/32,pt=leg(s,t*end),w=Math.round(6+(hem/2-6)*t);
          const c=fabric(bottom,rear,s==='left' ? .75 : .25,t,skirt[1],skirt[2]);
          dab(pt,w,k===32?bottom?.trim_color||skirt[0]:c);
        }
      }
      if(boot)tube(leg(s,1-bounded(shoePart.length,0,1,.35)),ankle,5,shoe);
      tube(ankle,pts[s+'_toe'],4,has('shoes')||has('sneakers')?shoe:sock);
    }
    if(has('skirt')){
      const end=Math.min(1,wear.skirtLength/43),hem=bounded(bottom?.design?.hem,6,11,9);
      for(let k=0;k<=16;k++)for(let j=0;j<=26;j++){
        const u=k/16,v=j/26,t=v*end,pt=blend(leg('right',t),leg('left',t),u);
        pt[0]+=(u-.5)*v*(hem-5);
        const c=fabric(bottom,rear,u,v,skirt[k%5===0?0:j%6===1?2:1],skirt[2]);
        dab(pt,3,j===26?bottom?.trim_color||skirt[0]:c);
      }
    }
    const neck=blend(chest,head,.45),midKnee=blend(pts.left_knee,pts.right_knee,.5);
    tube(hip,chest,7,skirt[1]);tube(chest,neck,7,knit[1]);tube(neck,head,5,'#ffdec2');
    // 横向沿肩线垂直于躯干，长衣越过坐骨后向膝盖延展，不在空中悬挂。
    const angle=Math.atan2(hip[0]-neck[0],hip[1]-neck[1]),ux=Math.cos(angle),uy=-Math.sin(angle);
    const profile=actor.pixelDir.length===1&&['e','w'].includes(actor.pixelDir);
    for(const layer of wear.layers){
      const cut=bodice(layer,builds[model],profile,Math.sign(dirs[actor.pixelDir][0]-dirs[actor.pixelDir][1]),rear);
      for(let j=0;j<=cut.length*2;j++){
        const t=j/2,pt=t<=22?blend(neck,hip,t/22):blend(hip,midKnee,(t-22)/21);
        const w=cut.extent(t/cut.length);
        for(let x=-w;x<=w;x++){
          const c=cut.sample(x,Math.floor(t));if(!c)continue;
          dab([pt[0]+x*ux,pt[1]+x*uy,pt[2]],1,c);
        }
      }
    }
    if(!rear){
      if(has('clip'))dab(blend(chest,pts.right_shoulder,.6),2,'#dbe6f2');
      if((has('bow')||has('tie'))&&(wear.layers.length===1||wear.layers.at(-1).open))
        dab(blend(chest,neck,.45),3,tie||(model==='user'?'#9380a4':dark));
    }
    if(has('bag')){
      tube(pts.right_shoulder,hip,2,dark);
      const pouch=[hip[0]+(rear?-11:11),hip[1],hip[2]];
      dab(pouch,8,dark);dab(pouch,7,bag);
      const [x,y,z]=pouch;
      for(let dx=-6;dx<=6;dx++)dab([x+dx,y,z],1,dark);
      dab(pouch,2,'#ffda91');
    }
    for(const s of sides){
      const a=pts[s+'_shoulder'],b=pts[s+'_palm'],elbow=blend(a,b,.5);
      elbow[1]+=6;
      const cut=wear.sleeveLength;
      tube(a,elbow,5,cut>=.5?sleeve[1]:'#ffdec2');tube(elbow,b,4,cut===1?sleeve[2]:'#ffdec2');
      for(let j=0;j<=24*cut;j++){
        const t=j/24,pt=along(a,elbow,b,t);
        const c=fabric(wear.sleevePart,rear,.5,t/(cut||1),sleeve[t<.5?1:2],sleeve[0]);
        dab(pt,t<.5?4:3,c);
      }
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
    visiblePatch(head,52,54,-26,-24,12,()=>{
      const pen=pixelPen(ctx,head[0],head[1]-14,wear,.9);
      drawFeatures(model,headDir,wear,pen,lift==='blink');
    });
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
    const {sleeve,glove,sleeveLength}=style(model,look);
    const dx=to[0]-from[0],dy=to[1]-from[1],n=Math.ceil(Math.hypot(dx,dy));
    if(n<3)return;
    for(let r=3;r>=1;r--){
      ctx.fillStyle=r===3?'#493647':sleeveLength<.75?'#ffdec2':sleeve[3-r];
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
      const layered=seatGrip instanceof Map,target=layered?seatGrip.get(prop):seatGrip;
      if(!layered&&target&&dir==='n'&&mix>.5)continue;
      const tx=target?Math.round(x+(target[0]+(layered?0:lapOffset(dir,props,prop))-x)*mix):x;
      const ty=target?Math.round(y+(target[1]-y)*mix):y;
      if(Math.hypot(tx-x,ty-y)>5){
        // 从袖口接到握书点，避免合书悬在胸前。只绘制这段临时前臂。
        const arm=style(model,look),colors=arm.sleeveLength<.75?['#9a6950','#f2b798','#ffdec2']:arm.sleeve;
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
  return {directions,canRender,hasArtwork,frame,direction,play,travel,bend,withProps,gripPoint,reachArm,propAt,seatedGrip,supported,stillFrame,resting,lighting,loadArt,loadBodies,loadRest,loadRelax,loadKeys,outfit,clearOutfits,stats:()=>({hits,misses,size:cache.size})};
})();
"""
