"""小屋分件人物的局部骨架与裁片。嵌入 RoomPixel，共用画布、色板和帧缓存。"""

PARTS_JS = r"""
  // 身体坐标原点为 (48,16)。骨架不读衣服；鞋、袖、裤片及持物只消费同一帧关节。
  const builds={
    user:     {shoulder:10,waist:10,palm:58,hem:27},
    claudia:  {shoulder:9,waist:9,palm:55,hem:25},
    charlotte:{shoulder:9,waist:9,palm:56,hem:37},
    gemina:   {shoulder:9,waist:9,palm:54,hem:20}
  };
  function skeleton(model,dir,walk,i){
    const build=builds[model],profile=dir==='e'||dir==='w',straight=dir==='s'||dir==='n';
    const side=straight?0:dir.endsWith('e')?1:-1,back=dir.startsWith('n');
    const stride=walk?[0,4,6,4,0,-4,-6,-4][i]:0;
    const swing=walk?[0,1,2,1,0,-1,-2,-1][i]:0;
    const bob=walk?[0,1,1,1,0,1,1,1][i]:i===2?1:0;
    const limbs={};
    for(const s of [-1,1]){
      const step=side*stride*s,z=side*s*(back?1:-1);
      const lift=walk?Math.max(0,s*[4,2,0,0,-4,-2,0,0][i]):0;
      const x=(profile?2:5)*s+step,y=91+z-(walk?0:Math.abs(z))-lift+
        Math.round((back?-1:1)*s*stride/(straight?2:3));
      const palm=[(profile?4:side?13:15)*s-Math.round(step*(profile?1:.48)),
        build.palm+bob-side*s-Math.round(s*stride*(profile?0:.32))];
      const shoulder=[(profile?5:build.shoulder)*s,33+bob];
      limbs[s]={s,hand:(back?-s:s)>0?'left':'right',shoulder,palm,
        elbow:[Math.round((shoulder[0]+palm[0])/2)+s,Math.round((shoulder[1]+palm[1])/2)],
        hip:[(profile?3:5)*s,55+bob],knee:[Math.round((x+5*s)/2+side*lift*.6),Math.round((y+50+bob)/2)],
        ankle:[x,y-4],toe:[x+side,y]};
    }
    return {build,profile,straight,side,back,swing,bob,limbs,far:side||1,
      head:[0,16+bob],spine:[0,37+bob],pelvis:[0,49+bob]};
  }
  const lerp=(a,b,t)=>a.map((v,i)=>v+(b[i]-v)*t);
  const along=(a,b,c,t)=>t<.5?lerp(a,b,2*t):lerp(b,c,2*t-1);
  const bounded=(n,lo,hi,fallback)=>Number.isFinite(n)&&n>=lo&&n<=hi?n:fallback;
  const shapeOf=item=>item?.design?.cut||item?.template;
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
    return {...base,has,layers,parts,bottom,skirt,skirtLength,pantsLength,knit:top.palette,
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
    const waist=bounded(d?.waist,8,12,build.waist+(outer?1:0))-(profile?2:0);
    const hem=bounded(d?.hem,9,13,build.waist+(outer?3:1))-(profile?2:0);
    const mid=side*(profile?6:3),trim=item?.trim_color||palette[2];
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
      const shade=x>w-3||row<3?0:x===2-w?2:1;
      return fabric(item,back,(x+w)/(2*w),t,palette[shade],trim);
    }
    return {length,extent,sample};
  }
  function drawClothes(rig,wear,pen){
    const {build,profile,side,back,swing,bob,limbs,far}=rig;
    const {has,layers,skirt,skirtLength,bottom,pantsLength,sock,shoe,bag,watch,sleeve,glove,tie,parts}=wear;
    const {box,line,oval,ink,skin,white,gold,black}=pen;
    const mid=side*(profile?6:3),shoePart=parts.get('shoe_style'),boot=shapeOf(shoePart)==='boots';
    function leg({s,hip,knee,ankle,toe:[x,y]}){
      const cut=has('skirt')?0:Math.max(.25,pantsLength),hem=bounded(bottom?.design?.hem,6,11,8);
      const rows=ankle[1]-hip[1];
      for(let j=0;j<=rows+2;j++){
        const t=j/rows,cx=Math.round(along(hip,knee,ankle,Math.min(t,1))[0]),py=hip[1]+j;
        const pants=t<=cut,stocking=has('tights')||has('socks')&&t>1-(parts.get('socks')?.length??.28);
        const w=pants?Math.round(5+(hem/2-5)*t):3;
        box(ink,cx-w,py,w*2+1);
        for(let col=1-w;col<w;col++){
          const u=((col+w)/(2*w)+(s>0?1:0))/2;
          let c=stocking?sock:skin;
          if(pants)c=t>=cut-1/rows?bottom?.trim_color||skirt[0]:fabric(bottom,back,u,t/cut,
            skirt[col===1-w?2:col===w-1?0:1],skirt[2]);
          if(boot&&t>1-(shoePart.length??.35))c=shoe;
          box(c,cx+col,py);
        }
        if(boot&&j===Math.floor(rows*(1-(shoePart.length??.35)))+1)box(shoePart.trim_color||ink,cx-w,py,2*w+1);
      }
      oval(ink,x,y,5,3);oval(has('shoes')||has('sneakers')?shoe:sock,x,y,4,2);
      if(has('sneakers')){box(shoePart?.trim_color||white,x-4,y+1,9,2);box(white,x-2,y-2,5);}
      if(has('shoes')){box(shoePart?.trim_color||'#b87a50',x-3,y-2,6);box(white,x-2,y-2,2);}
    }
    function arm({shoulder,elbow,palm:[x,y],hand}){
      const n=y-shoulder[1]-3,cut=wear.sleeveLength;
      for(let j=0;j<=n;j++){
        const t=j/n,px=Math.round(along(shoulder,elbow,[x,y],t)[0]),py=shoulder[1]+j;
        const w=t<=cut?4:3;
        box(ink,px-w,py,w*2+1);
        for(let a=1-w;a<w;a++){
          const c=t>cut?skin:j===Math.floor(n*cut)?wear.sleevePart?.trim_color||sleeve[0]:
            fabric(wear.sleevePart,back,(a+w)/(2*w),t/(cut||1),sleeve[a===-2?2:a>1?0:1],sleeve[2]);
          box(c,px+a,py);
        }
      }
      oval(ink,x,y,3,4);oval(glove||skin,x,y,2,3);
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
        const t=k/skirtLength,w=10+Math.floor((hem-1)*t),y=47+k+bob;
        for(let a=-w;a<=w;a++){
          const u=Math.round(12*a/w),v=k-Math.round(2*(a/w)**2),band=(u+18)%6,row=v%7;
          let c=skirt[band===0?0:band===2?2:1];
          if(!wear.silver&&!wear.twin&&!bottom){
            c=band<2?'#875038':band===2?'#b77a4f':'#cc9058';
            if(row===1||row===2)c=band<2?'#5a3332':'#99613e';
            if(row===4||band===4)c=band<2?'#b77b52':'#ecbc80';
          }
          c=fabric(bottom,back,(a+w)/(2*w),t,c,skirt[2]);
          if(k===skirtLength-2&&bottom?.trim_color)c=bottom.trim_color;
          if(Math.abs(a)===w||k===skirtLength-1)c=ink;
          box(c,a+Math.round(swing*t),y+v-k);
        }
      }
    }
    function collar(){
      if(back)return;
      const neck=parts.get('neckwear'),c=tie||'#584155';
      if(has('tie')){
        line(c,mid-1,34+bob,mid-1,47+bob,3);box(ink,mid-2,34+bob,5,3);box(c,mid-1,34+bob,3,2);
      }else if(has('bow')){
        for(const s of [-1,1]){line(c,mid-1,36+bob,mid+s*3-1,42+bob,2);oval(c,mid+s*3,36+bob,2,2);}
        box(gold,mid-1,35+bob,2,2);
      }
      if(neck?.design)for(let y=0;y<9;y++)for(let x=-5;x<=5;x++){
        const dye=fabric(neck,false,(x+5)/11,y/9,null,gold);if(dye)box(dye,mid+x,34+y+bob);
      }
    }
    leg(limbs[far]);leg(limbs[-far]);lower();arm(limbs[far]);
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
      const b=back?-1:1,trim=parts.get('bag')?.trim_color||'#835839';
      line(ink,-b*9-1,33+bob,b*12-1,55+bob,4);line(bag,-b*9,33+bob,b*12,55+bob,2);
      box(ink,b*13-8,54+bob,17,14);box(bag,b*13-7,55+bob,15,12);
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
  function longHair({swing,back},{shades,twin},{oval,box,ink}){
    const [dark,shadow,red,hair,glow]=shades;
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
    oval(ink,0,32,17,27); oval(dark,0,32,16,26);
    for(const s of [-1,1]){
      curl(s,13*s,16,46+s,swing*s+7,true);
      curl(s,9*s,16,49-s,swing*s+4,true);
    }
    if(back)for(let s=-1;s<=1;s++)curl(s||1,s*6,15,45-Math.abs(s)*3,swing*(s||1)-1,true);
  }
  function drawFeatures(model,dir,wear,pen,blink){
    const {has,silver,twin,expression,rim,pinColor,parts}=wear;
    const {oval,line,box,ink,gold,white,black,skin}=pen;
    const short=model==='user',back=dir.startsWith('n'),profile=dir==='e'||dir==='w';
    const side=dir==='n'||dir==='s'?0:dir.endsWith('e')?1:-1;
    const face=side*(profile?8:4),eyes=profile?[-side]:[-1,1];
    const [dark,shadow,red,hair,glow]=wear.shades||['#282535','#353143','#463f55','#585165','#817486'];
    const r=short?15:16;
    oval(ink,0,14,r+1,18);oval(dark,0,14,r,17);
    oval(red,0,12,r,15);oval(hair,-2,9,r-3,11);
    if(!back){
      const rw=profile?8:11;
      oval(dark,face,20,rw+1,12);oval('#ed9979',face,20,rw,11);oval(skin,face,21,rw,10);
      for(const s of eyes){
        const x=profile?side*11:face+s*5,w=s===side?4:5;
        box('#f4a893',x-2,26,4);
        const closed=expression==='sleep'||blink,top=closed?23:expression==='focus'?21:19;
        box(ink,x-2,top,w+1,closed?1:2);
        if(expression==='frown')line(ink,x-3*s,18,x+2*s,16);
        if(!closed){
          const pink=twin&&s===-1;
          box(ink,x-2,top+1,w,25-top);
          box(pink?'#9a347c':silver?'#685393':short?'#524860':'#9f4820',x-1,top+2,w-2,24-top);
          box(pink?'#ed6dc0':silver?'#b099d9':short?'#9383a3':'#f29b3e',x-1,24,w-2,2);
          box(white,x-1,top+1);box(ink,x,top+2,1,2);
        }
        if(has('glasses')){
          const c=rim||'#766579';
          box(c,x-4,19,9);box(c,x-4,26,9);
          for(const edge of [-4,4])box(c,x+edge,19,1,7);
          box(white,x-3,20,2);if(!profile)box(c,face-1,21,3);
        }
      }
      const mouth=face+side*(profile?5:1);
      box('#ae5751',mouth-1,28,3);
      if(expression==='smile')for(const s of [-1,1])box('#ae5751',mouth+s*2,27);
    }
    // 从发旋沿侧脸收束。侧向时远侧鬓发藏在脸后面，短发在耳后结束。
    for(let a=-3;a<=3;a++){
      const edge=Math.abs(a)===3,s=Math.sign(a)||1;
      if(profile&&s===side&&Math.abs(a)>=2)continue;
      const root=a*3-side*2,tip=back?a*4+side*2:edge?s*(profile?6:13)+side*2:face+a*5;
      const fringe=short?[18,17,21]:silver?[16,18,20]:twin?[18,15,21]:[19,15,18];
      const n=back?(short?34-Math.abs(a):38+[6,1,4,0][Math.abs(a)]):
        edge?(short?26:37):fringe[Math.abs(a)]+(a<0?1:0);
      for(let k=0;k<n;k++){
        const t=k/n,x=Math.round(root+(tip-root)*t+s*Math.sin(t*3.5)*(edge?4:2)+(short?2:1)*Math.sin(k*.34+a));
        const w=Math.min(4,Math.ceil((n-k)*.45)),y=k-2+Math.abs(a);
        box(shadow,x-w,y,2*w+1);box(a===2?red:hair,x-w+1,y,2*w-1);
        if(w>2){box(red,x+w-1,y);if(k===8||k===9&&a%2===0)box(glow,x-w+2,y,w);}
      }
    }
    if(silver||twin){line(shadow,-2,1,-3,-5,3);line(hair,-2,-4,3,-6,3);box(glow,3,-6,3,3);}
    if(twin)for(const s of [-1,1]){
      const x=s*17,y=10+s*side;
      oval(ink,x,y,7,8);oval(shadow,x,y,6,7);oval(hair,x,y-1,5,5);
      oval(red,x,y,3,3);box(glow,x-3,y-5,4,2);box(hair,x,y,2,2);
    }
    if(short&&pinColor&&has('hairpin')&&(!profile||side<0)){
      const x=back?-10:10;oval(ink,x,11,4,3);oval(pinColor,x,11,3,2);
    }
    // 花饰固定于本人左侧。远侧只露出外缘，发带与花瓣分别处理。
    const near=side!==1, f=(back?-1:1)*(profile?6:near?12:16), fy=near?13:10;
    if(has('earrings')&&!back)for(const s of eyes)box(rim||gold,s*11,29,2,3);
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
        line(ink,f-1,fy+4,f+2,fy+18,4);line(black,f,fy+4,f-4,fy+16,3);
        box('#fff1d7',f+2,fy+16,3,5);box('#eaca9e',f+1,fy+20,4,2);
        for(let s of [-1,1])oval(black,f+s*3,fy+5,3,3);
      }
      for(const [a,b] of [[0,-3],[3,0],[0,3],[-3,0]]){
        if(!near && a===(back?3:-3))continue;
        oval(dark,f+a,fy+b,2,2);oval('#ff932e',f+a,fy+b,1,1);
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
          fabric(hat,back,(x+w)/(2*w),y/12,hat.color,trim),x,-6+y);
      }
    }
    if(has('headphones'))for(const s of [-1,1]){
      if(profile&&s===side)continue;
      const x=s*(profile?6:15);oval(ink,x,23,4,6);oval(pinColor||'#989dc3',x,23,3,5);box(white,x-2,21,2,4);
    }
    return pin&&!silver&&!twin?[f,fy]:null;
  }
"""
