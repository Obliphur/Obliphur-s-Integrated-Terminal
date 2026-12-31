"""剖面人物试装。按角色局部坐标分层绘制，浏览器离线生成透明帧。"""

from .room_illustration import ILLUSTRATION_JS
from .room_parts import PARTS_JS

PIXEL_JS = r"""
const RoomPixel = (() => {
  const cache = new Map();
  let hits=0,misses=0;
  const supportedFrames=new Map();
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
    claudia:'hairpin earrings shirt cardigan bow skirt tights shoes watch bag',
    charlotte:'hairpin glasses shirt cardigan tie skirt tights shoes bag',
    gemina:'hairpin headphones tee cardigan skirt socks sneakers bracelet bag'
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
    const middle=has('forest_cardigan')?['#4a2c24','#734738','#a36d54']:
      has('knight_vest')?['#34313e','#534e5a','#827c88']:null;
    const knit=outer||middle||inner;
    const skirt=has('forest_pants')?['#2e292b','#4a4345','#706768']:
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
""" + PARTS_JS + ILLUSTRATION_JS + r"""
  function baseStyle(model,look){
    if(model==='user')return userStyle(look);
    const silver=model==='charlotte', twin=model==='gemina';
    const layers=look.layers??(samples[model]||'').split(' ');
    const has=k=>layers.includes(k), coat=has('cardigan');
    const shades=silver?['#6b5b87','#978ab8','#c0b6e2','#e7e1fa','#f8f5ff','#ffffff']:
      twin?['#452e6e','#6546a2','#8666cf','#aa8cf4','#d1bcff','#fbf2ff']:
      ['#6e343c','#a65047','#cf7058','#ee926f','#f9be95','#ffe6cf'];
    const knit=!coat?(has('tee')||has('shirt')?['#bdab9c','#ede2d8','#fffaf1']:['#495264','#687890','#94acc1']):
      silver?['#7c6794','#b7a0cc','#e2d0ec']:twin?['#5968ab','#88ade9','#badcfa']:
      ['#b99e86','#f1e5d4','#fffaf0'];
    const skirt=!has('skirt')?basic:
      silver?['#4f4868','#766f8d','#a19ab5']:twin?['#1e254d','#323c6e','#56649c']:
      ['#6a422d','#9e6a4a','#d4a37a'];
    return {has,silver,twin,shades,knit,skirt,sleeve:knit,expression:look.expression||'neutral',
      bag:twin?'#27325c':silver?'#644578':'#6b3831',watch:twin?'#6047a5':'#efb870',
      shoe:has('sneakers')?'#505db7':has('shoes')?'#623837':'#84788a',
      sock:has('tights')?(silver?'#ede8f3':'#523444'):has('socks')?'#ebeffd':'#ffdec2'};
  }
  function remember(key,f){
    if(cache.size>=192)cache.delete(cache.keys().next().value);
    cache.set(key,f);
  }
  // 逻辑坐标维持原大小，高清缓冲只用于绘制与合成。
  function surface(scale){
    const canvas=document.createElement('canvas');
    canvas.width=96*scale;canvas.height=128*scale;
    const ctx=canvas.getContext('2d');
    if(scale!==1)ctx.scale(scale,scale);
    return [canvas,ctx];
  }
  // 按发色和配饰预绘透明素材。眨眼、换装和动作切换时共享未变化的图层。
  const portraits=new Map();
  function portrait(key,width,height,wear,draw){
    if(portraits.has(key))return portraits.get(key);
    const canvas=document.createElement('canvas');
    canvas.width=width*3;canvas.height=height*3;
    const ctx=canvas.getContext('2d');
    ctx.setTransform(3,0,0,3,canvas.width/2,48);
    const pin=draw(illustration(ctx,wear));
    const entry={canvas,pin};
    if(portraits.size>=96)portraits.delete(portraits.keys().next().value);
    portraits.set(key,entry);
    return entry;
  }
  function frame(dir, action='idle', index=0, model='claudia',look={}) {
    const walk=action==='walk', i=index%(walk?8:4);
    const key=JSON.stringify([model,dir,action,i,look.layers,look.visuals,look.expression,look.hair_style,look.hair_color]);
    if(cache.has(key)){hits++;return cache.get(key);}
    misses++;
    const rig=skeleton(model,dir,walk,i),wear=style(model,look);
    const {back,bob,limbs}=rig;
    const smooth=typeof Path2D==='function'&&!wear.has('hat');
    const scale=smooth?3:1;
    const [canvas,ctx]=surface(scale);
    const pen=pixelPen(ctx,48,16,wear);
    let flower;
    if(smooth){
      const art=illustration(ctx,wear);
      const {cut,shades,dyed,expression,has,pinColor,rim}=wear;
      const styleKey=JSON.stringify([model,dir,cut,shades,dyed]);
      const blink=!walk&&i===3;
      const faceKey=JSON.stringify([styleKey,expression,blink,pinColor,rim,
        has('earrings'),has('hairpin'),has('glasses')]);
      const face=portrait(faceKey,64,80,wear,a=>a.head(model,dir,blink));
      function drape(){
        if(cut==='short'||cut==='bob')return;
        const hair=portrait(styleKey,96,84,wear,a=>a.fall({...rig,flow:0}));
        ctx.save();ctx.transform(1,0,rig.flow*.024,1,0,0);
        ctx.drawImage(hair.canvas,-48,-16,96,84);ctx.restore();
      }
      // 头部和背发共用偏移，发饰锚点也随之移动。
      const shift=rig.profile?-rig.side:rig.spine[0]+(walk?0:rig.side*.6);
      const headY=16+bob;
      rig.head[0]+=shift;
      ctx.save();ctx.translate(48+shift,headY);
      if(!back)drape();
      ctx.restore();
      // 自定义裁片仍按原样采样，保留纹理、开襟和多层穿搭。
      const daily=!wear.parts.size&&(model==='user'?
        wear.has('forest_pants')&&!look.layers?.some(k=>/^(nav|knight)_/.test(k)):
        wear.has('skirt')&&(wear.has('cardigan')||wear.has('shirt')||wear.has('tee')));
      // 正面空手时轻扶斜挎带，持物和交接仍沿用放下的掌心。
      if(daily&&action==='idle'&&model==='user'&&wear.has('bag')&&!back&&!rig.profile){
        const arm=limbs[dir==='se'?-1:1];
        rig.grip=arm.hand;
        arm.shoulder[1]-=1;
        arm.elbow=[dir==='s'?9.5:dir==='se'?-9.5:8.5,51+bob];
        // 掌心直接取自斜挎带的二次曲线，随躯干一起倾斜。
        const t=dir==='se' ? .36:.58,y=36+22*t-3*t*t;
        arm.palm=[-6+15*t+rig.spine[0]*(57-y)/18,y+bob];
      }
      ctx.save();ctx.translate(48,16);
      if(daily)art.clothes(rig,model);
      ctx.restore();
      if(!daily)drawClothes(rig,wear,pen);
      ctx.save();ctx.translate(48+shift,headY);
      if(back)drape();
      art.headphones(rig.side,back,rig.profile);
      ctx.drawImage(face.canvas,-32,-16,64,80);
      flower=face.pin&&[face.pin[0]+shift,face.pin[1]];
      ctx.restore();
    }else{
      const facePen=pixelPen(ctx,48,16+bob,wear);
      if(!back)hairFall(rig,wear,facePen);
      drawClothes(rig,wear,pen);
      if(back)hairFall(rig,wear,facePen);
      flower=drawFeatures(model,dir,wear,facePen,!walk&&i===3);
    }
    const point=([x,y])=>[48+x,16+y];
    const palms={},feet=[],joints={};
    for(const s of [-1,1]){
      const limb=limbs[s],hand=limb.hand;
      for(const k of ['shoulder','elbow','palm','hip','knee','ankle','toe'])joints[hand+'_'+k]=point(limb[k]);
      palms[hand]=joints[hand+'_palm'];feet.push(point([limb.toe[0],limb.toe[1]+3]));
    }
    const result={canvas,scale,dir,grip:rig.grip,index:i,url:canvas.toDataURL(),rect:[0,0,96,128],duration:walk?100:[1150,390,1420,110][i],
      root:[48,111],feet,palms,joints,head:point(rig.head),pelvis:point(rig.pelvis),spine:point(rig.spine),
      flower:flower?point([flower[0],flower[1]+bob]):null,facing:dirs[dir]};
    remember(key,result);
    return result;
  }
  // 站坐过渡以地面为原点，每件道具分别跟随坐姿的实际掌心。
  function seatedGrip(actor,iso,projection){
    const p=actor.pixelPose,props=p.contacts?.props;
    if(p.posture!=='sit'||!props?.length)return null;
    const origin=iso(p.anchor[0],p.anchor[1],0),grips=new Map();
    for(const prop of props){
      const points=prop.hands.map(h=>p.contacts.points?.[h+'_palm']);
      if(!points.length||!points.every(Boolean))return null;
      const [x,y,z]=points.length>1?lerp(points[0],points[1],.5):points[0];
      const [u,v]=iso(x,y,z*projection.pixelsPerMetre);
      grips.set(prop,[48+Math.round(u-origin[0]),111+Math.round(v-origin[1])]);
    }
    return grips;
  }
  function resting(actor){
    const p=actor.pixelPose;
    return ['lie','lean','recline'].includes(p.posture)&&!p.contacts.props.length&&!actor.bound&&!actor.hand_links?.length;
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
    const {has,knit,skirt,sock,shoe,sleeve,watch,bag,glove,tie,bottom,parts}=wear;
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
    // 倾听只转头，不旋转坐姿骨架、手中书本或家具的遮挡深度。
    const turn=look.listenTurn===1?1:look.listenTurn===-1?-1:0;
    const headDir=directions[(directions.indexOf(actor.pixelDir)+turn)&7];
    // 只调整投影后的轮廓，深度、坐骨、琴键和道具接触点继续使用真实关节。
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
    // 呼吸和坐姿轻晃只作用于上身，不移动支撑点、琴键或握点。
    const inhale=lift==='inhale'&&resting(actor);
    if(inhale)chest[1]--;
    if(lift==='sway'&&pose.posture==='sit')chest[0]++;
    // 平躺时头部向坐骨收拢，深度也须同步投影，否则枕面会切过脸部。
    if(lying)head[2]=hip[2]+(head[2]-hip[2])*.68;
    function hair(){
      // 坐卧复用站姿的发束与染色；随姿势沿肩背铺开，逐行按家具深度遮挡。
      const side=Math.sign(dirs[headDir][0]-dirs[headDir][1]);
      const box=(c,x,y)=>{
        const t=Math.max(0,(y-14)/48),z=head[2]+(hip[2]-head[2])*t;
        const dx=lying?-sign*t*17:(hip[0]-head[0])*t*.65;
        const u=head[0]+Math.round(.9*x+dx),v=head[1]+Math.round((y-14)*(lying ? .58:.9));
        if(env[v*size+u]<=z+7){ctx.fillStyle=c;ctx.fillRect(u,v,1,1);}
      };
      hairFall({flow:0,back:rear,side,profile:['e','w'].includes(headDir)},wear,{box});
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
    visiblePatch(head,58,70,-29,-29,12,()=>{
      if(typeof Path2D==='function'&&!has('hat')){
        ctx.save();ctx.translate(head[0],head[1]-14);ctx.scale(.9,.9);
        const art=illustration(ctx,wear);
        art.headphones(Math.sign(dirs[headDir][0]-dirs[headDir][1]),headDir.startsWith('n'),headDir==='e'||headDir==='w');
        art.head(model,headDir,lift==='blink');
        ctx.restore();return;
      }
      const pen=pixelPen(ctx,head[0],head[1]-14,wear,.9);
      drawFeatures(model,headDir,wear,pen,lift==='blink');
    });
    if(pose.posture==='lie'&&pose.map_kind==='bed'&&look.covered)
      visiblePatch(hip,164,128,-82,-72,16,()=>quilt(ctx,hip,actor.pixelDir,look.covered,inhale));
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
    if(book){
      // 封面、纸页与翻动中的单页都以掌心为锚。翻页从右侧抬起，再落向左侧。
      ctx.fillStyle='#302438';ctx.fillRect(l,y-10,w,12);
      ctx.fillStyle='#41617f';ctx.fillRect(l+1,y-9,w-2,10);
      if(prop.opened){
        ctx.fillStyle='#ffedc9';ctx.fillRect(l+1,y-9,w-2,9);
        ctx.fillStyle='#b58963';ctx.fillRect(x,y-9,1,10);
        for(const dx of [-6,2])for(const dy of [-7,-5,-3])ctx.fillRect(x+dx,y+dy,4,1);
        if(leaf===1||leaf===2){
          const d=leaf===1?1:-1;
          for(let i=0;i<5;i++){
            const u=x+i*d,v=y-10-Math.floor(i/2);
            ctx.fillStyle='#b58963';ctx.fillRect(u,v,1,11);
            ctx.fillStyle=i===4?'#dcc4a2':'#fff8e1';ctx.fillRect(u,v+1,1,9);
          }
        }
      }else{
        ctx.fillStyle='#ffedc9';ctx.fillRect(l+1,y-9,w-2,2);
        ctx.fillStyle='#243b57';ctx.fillRect(l+2,y-7,1,8);
        ctx.fillStyle='#e5bd71';ctx.fillRect(l+4,y-5,3,2);
      }
      const thumb=prop.hands[0]==='left'?l+w-3:l;
      ctx.fillStyle='#442d34';ctx.fillRect(thumb,y-2,4,4);
      ctx.fillStyle='#ffdab8';ctx.fillRect(thumb+1,y-1,2,2);
      return;
    }
    ctx.fillStyle='#302438';ctx.fillRect(l,y-9,w,11);
    ctx.fillStyle='#b86c42';ctx.fillRect(l+1,y-8,w-2,9);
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
  // 袖口延伸时，用同列袖色收起垂下的肤色指尖，不动另一只手和基础帧。
  function cuff(ctx,f,prop){
    if(!ctx.getImageData||!f.dir)return;
    for(const side of prop.hands){
      const palm=f.palms[side];if(!palm)continue;
      // 图像读写绕过画布变换，袖口取样须使用物理像素。
      const scale=f.scale||1,w=11*scale;
      const x=(Math.round(palm[0])-5)*scale,y=(Math.round(palm[1])-10)*scale;
      const patch=ctx.getImageData(x,y,w,16*scale),d=patch.data;
      for(let j=7*scale;j<16*scale;j++)for(let i=0;i<w;i++){
        const n=(j*w+i)*4,src=(4*scale*w+i)*4;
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
    if(f.grip)f=frame(f.dir,'holding',f.index,model,look);
    const key=JSON.stringify([extended?.hands,props.map(p=>[p.kind,p.opened,p.hands])]);
    if(f.held?.key!==key){
      const [layer,ctx]=surface(f.scale);
      const behind=prop=>f.dir==='n'||f.dir==='nw'||f.dir==='ne';
      for(const prop of props)if(behind(prop))drawHeld(ctx,f,prop,model,look);
      ctx.drawImage(f.canvas,0,0,96,128);
      if(extended)cuff(ctx,f,extended);
      for(const prop of props)if(prop.hands.length===2)cuff(ctx,f,prop);
      for(const prop of props)if(!behind(prop))drawHeld(ctx,f,prop,model,look);
      f.held={key,url:layer.toDataURL()};
    }
    return f.held.url;
  }
  // 站坐中间格：以足底为原点，膝盖向前、骨盆下降、上身微倾。手持物随同一行移动。
  function bend(dir,model,look,props,level,seatGrip=null){
    const f=frame(dir,'holding',0,model,look);
    const [canvas,ctx]=surface(f.scale);
    const [vx,vy]=dirs[dir],side=Math.sign(vx-vy);
    const drop=Math.round(level*14),hip=68+drop;
    const lean=y=>Math.round(side*level*(y<hip?5*Math.min(1,(hip-y)/38):
      7*Math.sin(Math.PI*Math.min(1,(y-hip)/(111-hip)))));
    for(let y=drop;y<111;y++){
      const source=y<hip?y-drop:68+Math.floor(43*(y-hip)/(111-hip));
      ctx.drawImage(f.canvas,0,source*f.scale,96*f.scale,f.scale,lean(y),y,96,1);
    }
    for(const prop of props){
      const grip=gripPoint(f,prop);
      if(!grip)continue;
      const y=Math.round(grip[1]<=68?grip[1]+drop:hip+(grip[1]-68)*(111-hip)/43);
      const x=grip[0]+lean(y),mix=level*level;
      const target=seatGrip?.get(prop);
      const tx=target?Math.round(x+(target[0]-x)*mix):x;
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
  // 场景按实际行程推进步相；独立预览没有路径，继续使用时间步钟。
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
      const f=frame(dir,walking?'walk':props.length?'holding':'idle',walking&&!still?Math.floor(elapsed/100):step++,model,look);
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
    let value={dawn:94,day:100,dusk:86,night:76}[time]??100;
    if(time==='night'&&lamp==='ceiling')value=98;
    let boost=0;
    for(const p of lights){
      const distance=Math.hypot(x-p.x,y-p.y);
      const t=Math.max(0,1-distance/.36);
      boost=Math.max(boost,Math.round(t*(p.level??2)*2)*6);
    }
    const warm=Math.min(30,(time==='dusk'?18:time==='dawn'?9:0)+boost);
    const ambient=time==='night'&&value+boost<90?' contrast(94%)':'';
    return 'brightness('+Math.min(118,value+boost)+'%) sepia('+warm+'%)'+ambient;
  }
  const naturalColor=model=>(baseStyle(model,{}).shades||chestnut)[3];
  return {naturalColor,naturalCut:model=>naturalHair[model],directions,canRender,frame,direction,play,travel,bend,withProps,gripPoint,reachArm,propAt,
    seatedGrip,supported,stillFrame,resting,lighting,stats:()=>({hits,misses,size:cache.size})};
})();
"""
