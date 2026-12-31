"""小屋分件人物的局部骨架与裁片。嵌入 RoomPixel，共用画布、色板和帧缓存。"""

PARTS_JS = r"""
  // 身体坐标原点为 (48,16)。骨架不读衣服；鞋、袖、裤片及持物只消费同一帧关节。
  const builds={
    user:     {shoulder:7.5,waist:7.5,palm:60,hem:25},
    claudia:  {shoulder:6.8,waist:6.8,palm:58,hem:24},
    charlotte:{shoulder:6.8,waist:6.8,palm:59,hem:35},
    gemina:   {shoulder:6.8,waist:6.8,palm:57,hem:19}
  };
  function skeleton(model,dir,walk,i){
    const build=builds[model],profile=dir==='e'||dir==='w',straight=dir==='s'||dir==='n';
    const side=straight?0:dir.endsWith('e')?1:-1,back=dir.startsWith('n');
    const stride=walk?[0,4,6,4,0,-4,-6,-4][i]:0;
    const swing=walk?[0,1,2,1,0,-1,-2,-1][i]:0;
    const bob=walk?[0,1,1,1,0,1,1,1][i]:i===2?1:0;
    const flow=walk?[0,1,2,3,1,-1,-2,-2][i]:[0,1,0,0][i];
    // 秀气并拢站姿，双脚几乎齐平落地；行走时轻柔换重。
    const stance={
      user:[4,2,1],claudia:[3,1,-1],charlotte:[3,1,1],gemina:[4,2,-1]
    }[model];
    const [spread,depth,lead]=stance;
    const front=side?(back?side:-side):lead*(back?-1:1);
    const transfer=walk?[1,.7,0,-.7,-1,-.7,0,.7][i]:0;
    const weight=walk?Math.round(transfer*1.35):profile?-side*.7:front*.55;
    const lean=walk?(profile?side*.82:transfer*.65+side*.48):profile?side*.55:front*.35;
    const limbs={};
    for(const s of [-1,1]){
      const step=side*stride*s,z=side*s*(back?1:-1);
      const lift=walk?Math.max(0,s*[4,2,0,0,-4,-2,0,0][i]):0;
      const x=Math.round(walk?(profile?2:4)*s+Math.round(step*(profile?1.15:.44)):
        profile?side*(s===front?-2:3):s*(spread+(s===front?1:0)));
      const y=walk?91+z-lift+
        Math.round((back?-1:1)*s*stride/(straight?2:3)):91-(s===front?0:depth);
      const palm=[(profile?2.5:side?9.5:10.8)*s-Math.round(step*(profile?1.2:.7)),
        build.palm+bob-side*s-Math.round(s*stride*(profile?0:.3))];
      const shoulder=[(profile?2.5:build.shoulder+.5)*s,36+bob];
      if(!walk){
        shoulder[0]=profile?s:s*(side?7.2:build.shoulder+.5)-side*.6;
        shoulder[1]=37+(s===front?.5:-.5)+bob;
        palm[0]=profile?side*(s===front?1.5:3):s*(side?9.2:10.5);
        palm[1]-=s===front?0:1;
      }
      shoulder[0]+=Math.round(lean);
      if(walk){
        shoulder[1]+=1+Math.round(s*swing*.48);
        palm[1]+=1-Math.abs(swing)*.58;
        shoulder[0]-=step*.14;
      }
      const near=s===front;
      const hip=[(profile?1.5:3.6)*s+weight,58+bob+(walk?0:near?-.5:.5)];
      const kneeX=(hip[0]+x)/2+side*(lift*.78+(walk?.9:profile?(near?.4:2.4):near?0:1.2));
      const kneeY=Math.round((y+53+bob)/2);
      limbs[s]={s,hand:(back?-s:s)>0?'left':'right',shoulder,palm,
        elbow:[Math.round((shoulder[0]+palm[0])/2)+s*.5-(profile?side*1.5:0),Math.round((shoulder[1]+palm[1])/2)],
        hip,knee:[Math.round(kneeX),kneeY],
        ankle:[x,y-4],toe:[x+side,y]};
    }
    return {build,profile,straight,side,back,swing,flow,bob,limbs,far:walk?side||1:-front,walk,
      head:[0,16+bob],spine:[lean,40+bob],pelvis:[weight,52+bob]};
  }
  const lerp=(a,b,t)=>a.map((v,i)=>v+(b[i]-v)*t);
  const along=(a,b,c,t)=>t<.5?lerp(a,b,2*t):lerp(b,c,2*t-1);
  const bounded=(n,lo,hi,fallback)=>Number.isFinite(n)&&n>=lo&&n<=hi?n:fallback;
  const shapeOf=item=>item?.design?.cut||item?.template;
  const naturalHair={user:'short',claudia:'long',charlotte:'long',gemina:'twin'};
  const chestnut=['#2b1e21','#3f2c2f','#573e3e','#70524e','#9c7970','#cfb0a1'];
  // 保留选中的主色，暗部略偏冷，发丝反光略偏暖。极深、极浅的染色也保留层次。
  function hairPalette(hex){
    const mix=(target,t)=>'#'+target.map((v,i)=>Math.round(v*t+parseInt(hex.slice(1+2*i,3+2*i),16)*(1-t))
      .toString(16).padStart(2,'0')).join('');
    const cold=[13,5,27],warm=[255,244,229];
    return [mix([7,3,15],.84),mix(cold,.63),mix(cold,.34),hex,mix(warm,.34),mix([255,253,250],.72)];
  }
  // 从内向外保留每件上衣，不能用同槽位最后一件的颜色覆盖整个身体。
  function style(model,look={}){
    const base=baseStyle(model,look),native=base.has,flags=new Map(),parts=new Map(),upper=[];
    const has=k=>flags.get(k)??native(k),user=model==='user';
    for(const item of Array.isArray(look.visuals)?look.visuals:[]){
      if(item?.v!==1||!/^#[0-9a-f]{6}$/i.test(item.color))continue;
      const shape=shapeOf(item),slot=item.slot;
      parts.set(slot,item);
      switch(slot){
        case 'top_style':case 'outer_style':upper.push(item);break;
        case 'bottom_style':flags.set('skirt',shape==='skirt'||shape==='dress');break;
        case 'shoe_style':flags.set('sneakers',shape==='sneakers');flags.set('shoes',shape!=='sneakers');break;
        case 'socks':flags.set('tights',shape==='tights');flags.set('socks',shape!=='tights');break;
        case 'neckwear':flags.set(['bow','pin','collar'].includes(shape)?'bow':'tie',true);break;
        case 'accessory':flags.set(shape==='earrings'?'earrings':'glasses',true);break;
        case 'headwear':flags.set(shape==='headphones'?'headphones':shape==='hat'?'hat':'hairpin',true);break;
        case 'wristwear':flags.set(shape==='bracelet'?'bracelet':'watch',true);break;
        case 'bag':flags.set('bag',true);break;
      }
    }
    const color=k=>parts.get(k)?.color, layers=[];
    const add=(item,palette,kind,open=false)=>layers.push({item,palette,kind,open});
    const shirt=user?base.inner:native('cardigan')?['#bdab9c','#ede2d8','#fffaf1']:base.knit;
    const tee=has('tee')||has('nav_tee')||has('forest_tee');
    if(upper[0]?.slot!=='top_style'||shapeOf(upper[0])==='vest')add(null,shirt,tee?'tee':'shirt');
    // 旧图集只保留部件标志；补在第一件外套内侧，不改变已投影衣物的相对顺序。
    const specified=id=>upper.some(item=>item.id===id);
    function legacyLayers(){
      if(base.middle&&!specified('user_forest_cardigan')&&!specified('user_knight_vest'))
        add(null,base.middle,has('knight_vest')?'vest':'cardigan',!has('knight_vest'));
      if(!user&&native('cardigan')&&!specified(model+'_daily_cardigan'))
        add(null,base.knit,'cardigan',!native('closed'));
      if(base.outer&&!specified('user_knight_coat')&&!specified('user_nav_jacket'))
        add(null,base.outer,has('knight_coat')?'long_coat':'coat',!native('closed'));
    }
    let inserted=false;
    for(const item of upper){
      const outer=item.slot==='outer_style';
      if(outer&&!inserted){legacyLayers();inserted=true;}
      const kind=shapeOf(item)||(outer?'coat':'shirt');
      add(item,ramp(item.color),kind,(item.closure??(kind==='cardigan'?'open':'closed'))==='open');
    }
    if(!inserted)legacyLayers();
    // 单件可开襟上衣也需要内衬。正侧面开口偏向身体外缘，不能直接露出场景。
    if(layers[0].open)layers.unshift({item:null,palette:shirt,kind:'tee',open:false});
    // 多件同时敞开时逐层留出滚边；显式指定的裁片开口仍然优先。
    let opening=4;
    for(const layer of layers)if(layer.open){
      layer.opening=bounded(layer.item?.design?.opening,2,5,opening);
      opening=Math.min(7,layer.opening+2);
    }
    const top=layers.at(-1),arm=[...layers].reverse().find(l=>l.kind!=='vest')||layers[0];
    const cuff=parts.get('sleeve_style'),sleevePart=cuff||arm.item;
    const sleeveLength=bounded(cuff?.length,0,1,shapeOf(cuff)==='short'||!cuff&&arm.kind==='tee' ? .42 : 1);
    const bottom=parts.get('bottom_style'),skirt=bottom?ramp(bottom.color):base.skirt;
    const length=bounded(bottom?.length,0,1,null),grid=bounded(bottom?.design?.length,7,11,null);
    const skirtLength=grid!=null?14+(grid-7)*6:length!=null?Math.round(15+25*length):builds[model].hem;
    const pantsLength=length??(grid!=null ? .5+(grid-7)/8 : shapeOf(bottom)==='shorts' ? .44 : 1);
    const cut=look.hair_style||naturalHair[model],dyed=/^#[0-9a-f]{6}$/i.test(look.hair_color);
    const shades=dyed?hairPalette(look.hair_color):base.shades||chestnut;
    return {...base,cut,shades,dyed,has,layers,parts,bottom,skirt,skirtLength,pantsLength,knit:top.palette,
      sleeve:cuff?ramp(cuff.color):arm.palette,sleevePart,sleeveLength,
      shoe:color('shoe_style')||base.shoe,sock:color('socks')||base.sock,
      bag:color('bag')||base.bag,watch:color('wristwear')||base.watch,glove:color('gloves'),
      tie:color('neckwear'),rim:color('accessory'),pinColor:color('headwear')};
  }
  // 在 20×16 局部网格内采样色块，而非对画布叠加固定矩形。最后的色块在最上层。
  // 同一裁片可沿任意肢段弯曲，边界外绝不绘制，也无需在帧间保存纹理图像。
  function fabric(item,back,u,v,base,trim){
    if(!item)return base;
    const x=u*20,y=v*16,rows=item.design?.[back?'back':'front'];
    if(Array.isArray(rows))for(let n=Math.min(12,rows.length)-1;n>=0;n--){
      const p=rows[n];if(!Array.isArray(p)||p.length<7||p.length>33||!(p.length%2))continue;
      let inside=false;
      for(let i=1,j=p.length-2;i<p.length;j=i,i+=2){
        const a=p[i+1],b=p[j+1];
        if((a>y)!==(b>y)&&x<(p[j]-p[i])*(y-a)/(b-a)+p[i])inside=!inside;
      }
      if(inside&&/^#[0-9a-f]{6}$/i.test(p[0]))return p[0];
    }
    const band=Math.floor(y)%4===1,line=Math.floor(x)%5===2;
    if(item.pattern==='plaid'&&(band||line)||item.pattern==='stripes'&&band||
       item.pattern==='pinstripe'&&line||item.pattern==='dots'&&band&&line||
       item.material==='knit'&&(Math.floor(x)+Math.floor(y)*2)%7===0||
       item.material==='leather'&&x<3&&x>1&&y<8)return item.trim_color||trim;
    return base;
  }
  // 正反面共用版型边界，开襟只在正面留空。坐姿也按此处的比例沿躯干取样。
  function bodice(layer,build,profile,side,back){
    const {item,kind,open,palette}=layer,d=item?.design;
    const coat=kind==='coat'||kind==='long_coat'||item?.slot==='outer_style';
    const outer=coat||kind==='cardigan',vest=kind==='vest';
    const grid=bounded(d?.length,15,21,null),ratio=bounded(item?.length,0,1,null);
    const length=grid!=null?grid+(coat?7:4):ratio!=null?Math.round(16+ratio*25):
      kind==='long_coat'?38:coat?27:vest?19:outer?23:21;
    const waist=bounded(d?.waist,6,12,Math.round(build.waist)+(outer?1:0))-(profile?1:0);
    const hem=bounded(d?.hem,7,13,Math.round(build.waist)+(outer?3:1))-(profile?1:0);
    const mid=side*(profile?7:3),trim=item?.trim_color||palette[2];
    function extent(t){
      return Math.round(t<.6?waist+(1-t/.6)*(outer?2:1):waist+(t-.6)*2.5*(hem-waist));
    }
    function sample(x,row){
      const t=row/length,w=extent(t),a=Math.abs(x-mid);
      if(Math.abs(x)>w)return null;
      const gap=back?0:open?layer.opening+Math.max(0,Math.round(3*t-1)):
        vest?Math.max(0,6-Math.floor(row/2)):0;
      if(a<gap)return null;
      if(Math.abs(x)===w||row===length)return '#402e3b';
      if(gap&&a===gap||row===length-1||outer&&!back&&!gap&&x===mid)return trim;
      if(!back&&outer&&row<10&&a===Math.max(gap+1,6-Math.floor(row/2)))return palette[2];
      if(!back&&outer&&row>17&&row<20&&a>=5&&a<=8)return palette[0];
      if(!back&&kind!=='tee'&&row>4&&row%5===2&&
        (item?.pattern==='double_breasted'?a===Math.max(gap+1,3):x===mid+(gap?gap+1:1)))return palette[0];
      if(row===length-3&&outer&&Math.abs(x)%2===1)return palette[0];
      if(!back&&outer&&gap&&row>8&&row%6===3&&x===mid+gap+2)return '#efbf83';
      const crease=row===length-5+Math.floor(Math.abs(x)/3)&&a>4;
      const shade=x>w-3||row<3||crease?0:x===2-w||row===4&&a>3?2:1;
      return fabric(item,back,(x+w)/(2*w),t,palette[shade],trim);
    }
    return {length,extent,sample};
  }
  function drawClothes(rig,wear,pen){
    const {build,profile,side,back,swing,flow,bob,limbs,far}=rig;
    const {has,layers,skirt,skirtLength,bottom,pantsLength,sock,shoe,bag,watch,sleeve,glove,tie,parts}=wear;
    const {box,line,oval,ink,skin,white,gold,black}=pen;
    const leather=ramp(shoe),stock=ramp(sock),sole=has('sneakers')||has('shoes');
    const mid=side*(profile?6:3),shoePart=parts.get('shoe_style'),boot=shapeOf(shoePart)==='boots';
    function leg({s,hip,knee,ankle,toe:[x,y]}){
      const cut=has('skirt')?0:Math.max(.25,pantsLength),hem=bounded(bottom?.design?.hem,6,11,8);
      const rows=ankle[1]-hip[1];
      for(let j=0;j<=rows+2;j++){
        const t=j/rows,cx=Math.round(along(hip,knee,ankle,Math.min(t,1))[0]),py=hip[1]+j;
        const pants=t<=cut,stocking=has('tights')||has('socks')&&t>1-(parts.get('socks')?.length??.28);
        const w=pants?Math.round(5+(hem/2-5)*t):t<.42||t>.5&&t<.74||boot?4:3;
        box(ink,cx-w,py,w*2+1);
        for(let col=1-w;col<w;col++){
          const u=((col+w)/(2*w)+(s>0?1:0))/2;
          let c=stocking?stock[col===1-w||t<.49?0:col===-1&&t<.78?2:1]:
            col===1-w||t<.42?'#e6a188':skin;
          if(pants)c=t>=cut-1/rows?bottom?.trim_color||skirt[0]:fabric(bottom,back,u,t/cut,
            skirt[col===1-w?2:col===w-1?0:1],skirt[2]);
          if(boot&&t>1-(shoePart.length??.35))c=leather[col===-2?2:col>=w-2?0:1];
          box(c,cx+col,py);
        }
        if(boot&&j===Math.floor(rows*(1-(shoePart.length??.35)))+1)box(shoePart.trim_color||ink,cx-w,py,2*w+1);
      }

      if(profile){
        oval(ink,x+side*2,y,7,3);oval(sole?shoe:sock,x+side*2,y,6,2);
        box(ink,x+(side>0?-4:-8),y+2,13);box(leather[2],x+side*6,y-1,2);
      }else{oval(ink,x,y,5,3);oval(sole?shoe:sock,x,y,4,2);}
      box(sole?leather[0]:stock[0],x-4,y+1,9);box(ink,x-4,y+2,9);
      if(has('sneakers')){box(shoePart?.trim_color||white,x-4,y+1,9,2);box(white,x-2,y-2,5);}
      if(has('shoes')){
        box(leather[2],x-3,y-1,3);box('#efc494',x-2,y-1);
        box(shoePart?.trim_color||leather[0],x-3,y-3,7);box(gold,x+s*3,y-3);
      }
    }
    function arm({shoulder,elbow,palm:[x,y],hand}){
      const n=y-shoulder[1]-3,cut=wear.sleeveLength;
      for(let j=0;j<=n;j++){
        const t=j/n,px=Math.round(along(shoulder,elbow,[x,y],t)[0]),py=shoulder[1]+j;
        const w=t>cut?3:t<.12||t>.87?4:5;
        box(ink,px-w,py,w*2+1);
        for(let a=1-w;a<w;a++){
          const c=t>cut?skin:j===Math.floor(n*cut)?wear.sleevePart?.trim_color||sleeve[0]:
            fabric(wear.sleevePart,back,(a+w)/(2*w),t/(cut||1),sleeve[a===2-w&&j%9!==6?2:a>1||j===n-2||j%10===8&&a<-1?0:1],sleeve[2]);
          box(c,px+a,py);
        }
      }
      oval(ink,x,y,3,4);oval(glove||skin,x,y,2,3);
      if(!glove){box('#e6a28e',x+1,y,1,3);box(white,x-1,y-1);}
      if(cut===1){box(ink,x-4,y-5,9,3);box(wear.sleevePart?.trim_color||sleeve[2],x-3,y-5,7,2);box(sleeve[0],x+1,y-5,2,2);}
      if(hand==='left'){
        if(has('watch')){box(black,x-4,y-5,9,3);box(watch,x-2,y-6,5,5);box(white,x-1,y-5,2);}
        if(has('bracelet')){box(watch,x-3,y-5,7,2);box(white,x,y-5,2);}
      }
    }
    function lower(){
      if(!has('skirt')){
        oval(ink,0,56+bob,11,7);oval(skirt[1],0,56+bob,10,6);
        box(bottom?.trim_color||skirt[0],-10,54+bob,21,3);return;
      }
      const hem=bounded(bottom?.design?.hem,6,11,9);
      for(let k=0;k<skirtLength;k++){
        const t=k/skirtLength,w=10+Math.round((hem+1)*(profile ? .75 : 1)*t),y=47+k+bob;
        for(let a=-w;a<=w;a++){
          const u=Math.round(15*a/w),fold=(u+32)%6;
          const curve=Math.round(t*(3*(a/w)**2+(fold<2 ? .8 : 0)+swing*a/w*.52));
          const row=(k+curve)%8;
          let c=skirt[fold<2||t<.25?0:fold===2?2:1];
          if(!wear.silver&&!wear.twin&&!bottom){
            c=fold<2?'#714148':fold===2?'#de9b74':'#ae6756';
            if(row===1||row===2)c=fold<2?'#563645':'#8b4c4a';
            if(row===5||fold===4)c=fold<2?'#ae6959':'#efb384';
          }
          c=fabric(bottom,back,(a+w)/(2*w),t,c,skirt[2]);
          if(k===skirtLength-3)c=bottom?.trim_color||skirt[2];
          if(k===skirtLength-2)c=skirt[0];
          if(Math.abs(a)===w||k===skirtLength-1)c=ink;
          // 曲面落在同一列的相邻行上，避免走动时褶裥间出现透明针孔。
          box(c,a+Math.round(flow*t*t),y-curve,1,k===skirtLength-1?1:2);
        }
      }
    }
    function collar(){
      if(back)return;
      const neck=parts.get('neckwear'),c=tie||(wear.silver?'#5e4974':wear.twin?'#424480':'#662f3c');
      if(layers[0].kind==='shirt')for(const s of [-1,1]){
        line('#ba8585',mid+s*6,33+bob,mid+s*3,38+bob,2);
        line('#fff7ed',mid+s*5-1,32+bob,mid+s*3-1,36+bob,3);
      }
      if(has('tie')){
        line(c,mid-1,34+bob,mid-1,47+bob,3);box(ink,mid-2,34+bob,5,3);box(c,mid-1,34+bob,3,2);
      }else if(has('bow')){
        const ribbon=ramp(c);
        for(const s of [-1,1]){
          line(ribbon[0],mid-1,36+bob,mid+s*3-1,43+bob,2);
          oval(ribbon[0],mid+s*3,36+bob,3,3);oval(c,mid+s*3,36+bob,2,2);
          box(ribbon[2],mid+s*3-1,34+bob,2);
        }
        oval(ink,mid,36+bob,2,2);oval(gold,mid,36+bob,1,1);box(white,mid,35+bob);
      }
      if(neck?.design)for(let y=0;y<9;y++)for(let x=-5;x<=5;x++){
        const dye=fabric(neck,false,(x+5)/11,y/9,null,gold);if(dye)box(dye,mid+x,34+y+bob);
      }
    }
    leg(limbs[far]);leg(limbs[-far]);lower();arm(limbs[far]);
    oval(ink,0,36+bob,profile?8:11,5);oval(layers.at(-1).palette[0],0,36+bob,profile?7:10,4);
    box(ink,-6,27+bob,13,8);box('#dc8e79',-3,28+bob,7,6);box(skin,-2,31+bob,5,3);
    let dressed=false;
    for(const layer of layers){
      if(!dressed&&(layer.item?.slot==='outer_style'||['coat','long_coat','cardigan','vest'].includes(layer.kind))){
        collar();dressed=true;
      }
      const cut=bodice(layer,build,profile,side,back);
      for(let y=0;y<=cut.length;y++){
        const w=cut.extent(y/cut.length);
        for(let x=-w;x<=w;x++){
          const c=cut.sample(x,y);if(c)box(c,x+(y>24?Math.round(swing*(y-24)/17):0),32+bob+y);
        }
      }
    }
    if(!dressed)collar();
    if(!back&&has('clip')){box('#cedde8',mid+5,38+bob,2,7);box(white,mid+3,40+bob,6,2);}
    if(has('bag')){
      const b=profile?-side:back?-1:1,trim=parts.get('bag')?.trim_color||'#835839';
      line(ink,-b*9-1,33+bob,b*12-1,55+bob,4);line(bag,-b*9,33+bob,b*12,55+bob,2);
      box(ink,b*13-8,55+bob,17,11);box(ink,b*13-7,54+bob,15,13);box(ink,b*13-6,67+bob,13);
      box(bag,b*13-7,55+bob,15,12);box(trim,b*13-6,62+bob,13,4);
      box(ramp(bag)[2],b*13-6,56+bob,12);
      box(trim,b*13-7,60+bob,15,2);box(gold,b*13-1,59+bob,3,4);
    }
    arm(limbs[-far]);
  }
  // 头发、五官和服装共用像素笔。坐卧按关节直接落笔，不裁站立帧、不贴图。
  function pixelPen(ctx,ox,oy,wear,scale=1){
    const ink=wear.silver||wear.twin?'#332945':'#402334';
    function box(c,x,y,w=1,h=1){
      const a=Math.round(x*scale),b=Math.round(y*scale);
      ctx.fillStyle=c;ctx.fillRect(ox+a,oy+b,Math.max(1,Math.round((x+w)*scale)-a),Math.max(1,Math.round((y+h)*scale)-b));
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
    return {box,oval,line,ink,gold:'#ffda91',skin:'#ffdec2',black:'#302434',white:'#fffafa'};
  }
  // 发束的左右轮廓用少量关键行描述。弧面高光在同一个光带上断开，避免平行的梳齿线。
  function lock(pen,tones,rows,flip=1,shine=4){
    const [,shade,mid,base,light,glint]=tones,{box}=pen;
    for(let j=1;j<rows.length;j++){
      const [a,l,r]=rows[j-1],[b,u,v]=rows[j];
      for(let y=a;y<b;y++){
        const t=(y-a)/(b-a),x=Math.round(l+t*(u-l)),w=Math.max(1,Math.round(r+t*(v-r))-x+1);
        const stroke=(c,dx,n=1)=>box(c,flip>0?x+dx:1-x-dx-n,y,n);
        stroke(shade,0,w);
        if(w<3)continue;
        stroke(mid,1,w-2);
        if(w<5)continue;
        const tip=rows.at(-1)[0]-y,k=Math.abs(x+w/2),d=y-shine-Math.floor(k*k/95);
        const bright=Math.max(1,w-3-(tip<5?1:0));
        stroke(base,1,bright);
        if(d===0||d===1)stroke(light,2,Math.max(1,bright-2));
        if(d===0&&w>=7)stroke(glint,2,2);
        if(d===-2||d===2&&w>=7)stroke(light,2);
        if(tip<7&&w>5)stroke(light,1);
      }
    }
  }
  // 发束沿同一片连续底色分区着色。轮廓逐行相接，明暗边界随弧度波动，避免发间漏出背景。
  function hairFall({flow,back,side,profile},{shades,cut,silver,twin,dyed},{box}){
    if(cut==='short')return;
    const [edge,shade,mid,base,light,glint]=shades;
    const tails=cut==='twin',bob=cut==='bob',pony=cut==='pony';
    const sections=tails&&!profile?[-1,1]:[0];
    const n=pony?59:tails?55:bob?29:silver?55:51,root=pony?0:tails?6:10;
    const grad=twin&&!dyed&&tails;
    for(const s of sections){
      const offset=pony?-side*(profile?17:11):tails?(profile?-side*16:s*17-side*4):0;
      for(let j=0;j<n;j++){
        const t=j/(n-1),y=j+root,arc=Math.sin(Math.PI*t),tip=Math.max(0,(t-.77)/.23);
        const drift=side*(profile?(tails?8:12):5),sway=flow*t*t;
        const cx=Math.round(offset+(tails?s*6*arc:0)-drift*t+sway+
          (pony||tails?(s||-side||1)*(3*Math.sin(7*t)+2*Math.sin(10*t)):0));
        const wave=Math.sin(t*9-.9)*1.6;
        const size=pony?8+3*arc:tails?7+3*arc:bob?18+2*arc:18+6*arc+2*t-wave;
        const w=Math.round(size*(profile&&!pony&&!tails ? .86:1)*(1-(bob ? .29:.73)*tip**2));
        const pitch=bob?7:tails||pony?5:8;
        const underside=!back&&!pony&&!tails,fade=grad&&t>.69;
        const body=fade?'#bb81d9':grad&&t>.44?'#9982df':base;
        const half=fade?'#905cb9':grad&&t>.44?'#715cb7':mid;
        const shine=fade?'#e6b2fb':light;
        for(let x=-w;x<=w;x++){
          const u=x/w, bend=Math.sin(t*7+u*2)*(silver?2.4:1.6);
          const strand=(x+pitch*6-u*arc*3+bend+tip*1.6)%pitch;
          const end=(bob?2:4)*(.5+.5*Math.cos((x+bend)*6.28/pitch));
          if(j>n-1-end)continue;
          const rim=Math.abs(x)===w||j+1>n-1-end;
          const d=Math.abs(y-(bob?26:34)-Math.round(u*4+bend*2));
          let c=underside&&Math.abs(u)<.67?shade:u>.74||strand<1.4||t>.88?half:body;
          if(strand<.85&&(t>.54||u>.64||underside))c=shade;
          if(strand>2&&strand<4.5&&t>.24&&t<.83&&Math.abs(u)>.44)c=body;
          if(u<-.76&&u>-.94||strand>pitch-1.3&&t>.6)c=body;
          if((d<2&&strand>2&&strand<pitch-1||d<5&&strand>2&&strand<3||u<-.86&&t>.38&&t<.65)&&c===body)
            c=d===0&&strand<3?glint:shine;
          box(rim?edge:c,cx+x,y);
        }
      }
    }
  }
  const irises={
    claudia:['#5c2832','#9c452d','#e68635','#ffe08a'],
    charlotte:['#3f2b62','#714fa3','#b28ce8','#f0dcff'],
    gemina:['#5a2278','#9439b8','#d86ef2','#f9ccff'],
    amber:['#6c381a','#c47220','#f8b436','#fff49c'],
    user:['#342228','#643f3a','#9b6754','#eac096']
  };
  function eyesAndCheeks(model,pen,wear,face,side,profile,blink){
    const {box,line,ink,white}=pen,{has,expression,rim}=wear;
    const short=model==='user',sleep=expression==='sleep',smile=expression==='smile';
    const focus=expression==='focus',frown=expression==='frown';
    const lash=short?'#302538':wear.silver?'#473151':'#472134';
    for(const s of profile?[-side]:[-1,1]){
      const far=s===side,x=profile?side*12:face+s*(far?6:7),w=far||profile?3:4;
      const top=(short?17:16)+(focus?2:0);
      const [deep,iris,tint,spark]=irises[wear.twin&&s>0?'amber':model];
      box('#ffccbf',x-3,25,7,2);box('#f4a49f',x-2,26,4);box('#ffebe1',x-2,25,2);
      line(frown?lash:'#bc7072',x-s*3,top-(frown?1:3),x+s*2,top-(frown?4:3));
      if(sleep||blink){
        box(lash,x-w+1,21,2*w-1);box(lash,x+s*w,20);box(lash,x+s*(w+1),19);
      }else{
        const h=24-top;
        box('#e6b2b4',x-w+1,top,2*w,h);box(white,x-w+1,top+2,2*w,h-2);
        box(lash,x-w+1,top,2*w-1,2);box(lash,x+s*w,top,1,3);
        box(lash,x-w+2,top-1,2*w-3);
        if(!far&&!profile)box(lash,x+s*(w+1),top-1);
        const u=x+(profile?0:side),q=w-1;
        box(deep,u-q,top+1,2*q+1,h-1);box(deep,u-q+1,24,2*q-1);
        box(iris,u-q+1,top+3,2*q-1,h-3);box(tint,u-q+1,22,2*q-1,2);
        box(lash,u-1,top+1,2,h-3);box(spark,u-1,23,2);
        box(white,u-q+1,top+1,2,2);box(white,u+q-1,22);
        box(lash,x+s*(w-1),top-1,1,3);box('#f7ae9f',x-s*w,top,1,2);
        box('#ffe6d2',x-s*(w-1),23);box('#ffe6d2',x+s*w,23);
      }
      if(has('glasses')){
        const c=rim||'#71536a',r=w+1;
        box(c,x-r+1,15,2*r-1);box(c,x-r+2,25,2*r-3);
        for(const e of [-1,1]){box(c,x+e*r,16,1,8);box(c,x+e*(r-1),24);}
        box(white,x-r+1,17,1,2);if(!profile)box(c,face-2,19,5);
      }
    }
    if(!profile)box('#efa797',face+side,25,2);
    const mouth=face+side*(profile?6:1),lip='#b26168';
    if(smile){box(lip,mouth-2,27,5,2);box('#f39187',mouth-1,28,3,2);box(white,mouth-1,27,3);}
    else {box(lip,mouth-1,28,profile?2:3);if(frown)for(const s of [-1,1])box(lip,mouth+s*2,29);}
  }
  function drawFeatures(model,dir,wear,pen,blink){
    const {has,silver,twin,rim,pinColor,parts}=wear;
    const {oval,line,box,ink,gold,white,black}=pen;
    const short=wear.cut==='short',bob=wear.cut==='bob',tied=wear.cut==='pony'||wear.cut==='twin';
    const back=dir.startsWith('n'),profile=dir==='e'||dir==='w';
    const side=dir==='n'||dir==='s'?0:dir.endsWith('e')?1:-1;
    const face=side*(profile?8:4),eyes=profile?[-side]:[-1,1];
    const tones=wear.shades;
    const [dark,shadow,red,hair,glow,glint]=tones,r=short?18:19;
    oval(dark,0,11,r,20);oval(red,0,11,r-1,19);oval(hair,-1,8,r-3,16);
    if(back||profile){
      oval(dark,-side*3,22,13,10);oval(shadow,-side*3,22,12,9);
    }
    // 头顶保留整块亮面，亮带从发旋两侧沿弧线向耳后收束。
    for(let x=2-r;x<r-1;x++){
      const y=3+Math.floor(x*x/62);
      if((x+20)%7<5)box(glow,x,y,1,2);
      if((x+20)%9<2)box(glint,x,y);
    }
    if(back){
      for(const s of [-1,1]){
        const bend=side*s*3;
        lock(pen,tones,[[-6,3,5],[2,2,15],[14,5,18],[22,9+bend,16+bend],[short||tied?30:37,11+bend,11+bend]],s);
        lock(pen,tones,[[-8,0,4],[2,-2,9],[12,-1,11],[23,-2+bend,9+bend],[short||tied?33:bob?37:43,3+bend,3+bend]],s);
      }
    }else{
      // 额头、鼻尖、唇下和下颌分别收放，不把侧脸拉成平板。
      for(let y=8;y<=32;y++){
        const v=Math.max(0,(y-22)/10),rx=profile?10:short?14:15;
        const w=Math.round(rx-(rx-3)*v*v);
        const x=face+Math.round(side*(profile?2:1)*v);
        const nose=profile&&y>=21&&y<=23?1:0;
        const left=x-w-(side<0?nose:0),span=2*w+1+nose;
        box(y===32?ink:'#965466',left,y,span);
        if(y<32){
          box('#ed9f8f',left+1,y,span-2);
          box(y<15?'#ffcbaf':'#ffe6d2',left+2,y,span-4);
          if(y>15&&y<27)box('#ffeedf',x-2,y,4);
        }
      }
      eyesAndCheeks(model,pen,wear,face,side,profile,blink);
      // 前发通过额角左右宽度区分斜侧与正面，发梢避开瞳孔与嘴角。
      for(const s of [-1,1]){
        const far=s===side,shift=side*s*(profile?7:4),a=13+shift;
        if(profile&&far)continue;
        if(profile){
          lock(pen,tones,[[-6,0,5],[3,1,15],[16,-3,16],[23,-2,14],[29,-1,6]],s);
          oval(shadow,side*4,21,3,4);oval('#ffcfb7',side*4,21,2,3);box('#e99585',side*4,21);
        }
        lock(pen,tones,[[-5,6,10],[3,8,17],[13,a-1,19],[22,a,18],[short?28:35,a+2,a+2]],s);
        if(!short&&!tied&&!profile)lock(pen,tones,[[4,14,16],[18,a+2,19],[28,a,18],[34,a+1,18],
          [bob?38:43,bob?12:15,bob?12:15]],s,26);
      }
      const flip=side||1,shift=Math.abs(face),part=short?-6:bob?0:silver?1:twin?3:-3;
      const fringe=(rows)=>lock(pen,tones,rows.map(([y,l,r])=>{
        const k=Math.round(Math.min(1,Math.max(0,(y+5)/18))*shift);
        return [y,Math.min(l+k,19),Math.min(r+k,19)];
      }),flip);
      fringe([[-6,part,part+4],[2,part+2,14],[10,9,18],[short?19:16,14,14]]);
      fringe([[-7,part-3,part],[1,-14,part],[11,-15,-9],[short?21:18,-13,-13]]);
      if(short){
        fringe([[-8,-7,-3],[0,-4,8],[9,2,13],[16,11,11]]);
        fringe([[-6,-8,-5],[1,-11,1],[10,-10,-4],[17,-10,-10]]);
        fringe([[-6,-6,-3],[3,-6,5],[12,-1,5],[19,1,1]]);
      }else if(bob){
        fringe([[-7,0,5],[1,0,12],[10,5,14],[14,8,12],[16,12,12]]);
        fringe([[-7,-6,0],[3,-12,1],[12,-12,-4],[15,-11,-8]]);
        fringe([[-8,-3,1],[3,-6,6],[13,-5,5],[15,-3,4],[17,1,1]]);
      }else if(silver){
        fringe([[-8,0,5],[2,2,11],[10,6,13],[15,13,13]]);
        fringe([[-7,-4,0],[1,-11,1],[10,-13,-5],[16,-14,-14]]);
        fringe([[-8,-1,2],[3,-5,5],[12,-3,3],[20,-1,-1]]);
      }else if(twin){
        fringe([[-7,0,5],[2,-7,6],[11,-11,-3],[14,-13,-13]]);
        fringe([[-7,1,4],[4,1,10],[14,11,11]]);
        fringe([[-6,0,3],[4,-5,3],[13,-2,3],[17,2,2]]);
      }else{
        fringe([[-7,-4,0],[2,-3,10],[10,5,13],[15,12,12]]);
        fringe([[-6,-6,-3],[4,-12,-3],[11,-12,-8],[16,-13,-13]]);
        fringe([[-8,-4,-1],[1,-7,4],[9,-4,6],[15,-2,2],[19,1,1]]);
      }
    }
    // 细碎的弧形反光放在最外层，保留根部暗面。
    for(const x of [-14,-12,-9,-8,4,5,10,13]){
      const y=2+Math.floor(x*x/55);
      box(glow,x,y,2);if(x===-12||x===5)box(glint,x,y-1);
    }
    if(silver||twin||short){
      line(shadow,-2,-7,-5,-11);box(shadow,-8,-11,4);line(hair,-2,-8,3,-12);box(glow,4,-12,3);
    }
    if(wear.cut==='pony'&&(back||side)){
      const x=-side*(profile?17:11),y=back?8:2;
      oval(ink,x,y,6,4);oval(red,x,y-2,6,5);oval(hair,x-1,y-3,4,3);
      box(glow,x-3,y-5,4);box(gold,x-2,y+3,5);
    }
    if(wear.cut==='twin')for(const s of [-1,1]){
      if(profile&&s===side)continue;
      const x=s*18-side*3,y=5+s*side;
      oval(dark,x,y,7,7);oval(red,x,y,6,6);oval(hair,x-1,y-1,5,5);
      line(shadow,x-3,y+2,x+2,y-3);line(red,x-1,y+4,x+4,y-1);
      box(glow,x-4,y-3,4,2);box(glint,x-2,y-3,2);
    }
    if(model==='user'&&pinColor&&has('hairpin')&&(!profile||side<0)){
      const x=back?-10:10;oval(ink,x,11,4,3);oval(pinColor,x,11,3,2);
    }
    // 花饰固定于本人左侧。远侧只露出外缘，发带与花瓣分别处理。
    const near=side!==1, f=(back?-1:1)*(profile?9:near?16:19), fy=near?7:6;
    if(has('earrings')&&!back)for(const s of eyes){
      const x=profile?side*4:face+s*14;
      box(shadow,x,profile?24:26,1,3);box(rim||gold,x-1,profile?26:28,2,2);
    }
    const pin=model!=='user'&&has('hairpin')&&!(profile&&!near);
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
        line(ink,f-1,fy+4,f+2,fy+18,3);line(black,f,fy+4,f-3,fy+16,2);
        line('#7c4850',f,fy+6,f+3,fy+17);
        box('#fff1d7',f+2,fy+16,3,5);box('#eaca9e',f+1,fy+20,4,2);
        for(let s of [-1,1])oval(black,f+s*3,fy+5,3,3);
      }
      for(const [a,b] of [[0,-3],[3,0],[0,3],[-3,0]]){
        if(!near && a===(back?3:-3))continue;
        oval(dark,f+a,fy+b,2,2);oval('#ec8545',f+a,fy+b,1,1);box('#ffd593',f+a-1,fy+b-1);
      }
      box(gold,f-1,fy-1,3,3); box(white,f-1,fy-1);
    }
    if(pin&&pinColor)box(pinColor,f-2,fy-2,5,5);
    const hat=parts.get('headwear');
    if(has('hat')){
      const trim=hat.trim_color||ink;
      for(let y=0;y<=11;y++){
        const w=y===11?20:Math.round(14+Math.min(y,4));
        for(let x=-w;x<=w;x++)box(Math.abs(x)===w||!y?ink:y===9?trim:
          fabric(hat,back,(x+w)/(2*w),y/12,hat.color,trim),x,-12+y);
      }
    }
    if(has('headphones'))for(const s of [-1,1]){
      if(profile&&s===side)continue;
      const x=profile?side*4:s*19;oval(ink,x,23,4,6);oval(pinColor||'#989dc3',x,23,3,5);box(white,x-2,21,2,4);
    }
    return pin&&!silver&&!twin?[f,fy]:null;
  }
"""
