"""剖面和三维视图共用的移动预测、寻路与回执。仅在画布获得焦点时接管方向键。"""

CONTROLS_JS = r"""
function floorFree(world,x,y){
  if(world.party_blocked)return false;
  const companions=world.companions||{};
  const clear=(x,y)=>{
  const r=world.actors.user.radius_m/world.room_m;
  if(!(x>=r&&x<=1-r&&y>=r&&y<=1-r))return false;
  for(const item of Object.values(world.furniture)){
    if(!item.collision)continue;
    const [l,h,t,b]=item.bounds;
    if(Math.hypot(Math.max(l-x,0,x-h),Math.max(t-y,0,y-b))<r-1e-9)return false;
  }
  return Object.entries(world.actors).every(([id,a])=>id==="user"||Object.hasOwn(companions,id)||
    Math.hypot(a.anchor[0]-x,a.anchor[1]-y)>=r+a.radius_m/world.room_m-1e-9);
  };
  return clear(x,y)&&Object.values(companions).every(([dx,dy])=>clear(x+dx,y+dy));
}
function floorStep(world,[x,y],[u,v],q=0){
  const vector=[u/320+v/168,v/168-u/320];
  return groundStep(world,[x,y],q?RoomView.turn(-q,vector,true):vector);
}
function groundStep(world,[x,y],[dx,dy]){
  const n=Math.hypot(dx,dy);
  if(!n)return null;
  const step=1.5/world.room_m/60;
  const a=dx/n*step,b=dy/n*step;
  for(const [s,t] of [[a,b],[a,0],[0,b]]){
    if(Math.hypot(s,t)>1e-10 && floorFree(world,x+s,y+t))return [x+s,y+t];
  }
  return null;
}
const roomControls=(()=>{
  const stage=document.getElementById("sceneStage");
  const svg=()=>stage.querySelector("svg.scene-svg");
  const inputs={KeyW:[0,-1],ArrowUp:[0,-1],KeyS:[0,1],ArrowDown:[0,1],
    KeyA:[-1,0],ArrowLeft:[-1,0],KeyD:[1,0],ArrowRight:[1,0]};
  const keys=new Set();
  let world,room,xy,start,facing,mode,drag,swallow=false,control=true;
  let zoom=1,cx=410,cy=270,follow=false;
  let last=0,acc=0,raf=0,queue=[],sending=null,syncing=null,seq=Date.now()*100,epoch=0;
  const blocked=()=>document.querySelector("#modalMask.open,#ctxMenu.open,.hdr-popover.open")||document.hidden;
  const quarter=()=>Number(stage.dataset.quarter||0);
  const projection=()=>RoomScene.forSize?.(world?.room_m) || RoomScene;
  const viewport=()=>projection().viewport || [68,12,684,516];
  const project=p=>projection().iso(...(quarter()?RoomView.turn(quarter(),p):p),0);
  function camera(){
    if(!svg()||mode!=="iso")return;
    const anchor=xy||world?.actors?.user?.anchor?.slice(0,2);
    if(follow&&anchor){[cx,cy]=project(anchor);cy-=38;}
    const [x,y,w,h]=viewport();
    cx=Math.max(x,Math.min(x+w,cx));cy=Math.max(y,Math.min(y+h,cy));
    svg().setAttribute("viewBox",[cx-w/2/zoom,cy-h/2/zoom,w/zoom,h/zoom].join(" "));
  }
  function reset(){
    const [x,y,w,h]=viewport();
    follow=false;zoom=1;cx=x+w/2;cy=y+h/2;camera();
  }
  function point(e){return new DOMPoint(e.clientX,e.clientY).matrixTransform(svg().getScreenCTM().inverse());}
  function step([u,v]){
    if(mode!=="pov")return floorStep(world,xy,[u,v],quarter());
    const forward=liveView.renderer()?.direction();
    if(!forward)return null;
    // 视线只投到水平面，右向为 (-fy,fx)。俯仰、对角键与房间大小不改变实际步速。
    const [fx,fy]=forward;
    return groundStep(world,xy,[-v*fx-u*fy,-v*fy+u*fx]);
  }
  function paint(moving){
    if(!xy)return;
    if(mode==="pov"){
      if(moving||dirty)liveView.renderer()?.move(xy,facing);
      return;
    }
    if(mode!=="iso")return;
    RoomScene.move(stage,...xy,facing,moving);
    for(const [aid,[dx,dy]] of Object.entries(world.companions||{}))
      RoomScene.move(stage,xy[0]+dx,xy[1]+dy,facing,moving,aid);
    if(follow)camera();
  }
  let path=[],target=null,intent=0,dirty=false,flush=false,arrival=null;
  let claim=null,contact=null,standing=null,seatClick=null,planning=false,committing=null;
  let onArrival=null,completion=null;
  const release=token=>{if(token)doAction({type:"cancel_contact",claim:token})};
  const seated=()=>world?.actors?.user?.location?.kind==="support";
  const controlled=()=>mode==="pov"?!!liveView.renderer():mode==="iso"&&control;
  const canMove=()=>controlled()&&(!!xy||seated());
  const predicting=()=>!!(dirty||sending||queue.length||flush);
  const keysDown=new Set();
  // 起身回执会同步新的站立脚点。连续输入共享一次起身，只续接最后的移动意图。
  function rise(){
    if(!standing)standing=doAction({type:"object_action",action:"stand"}).finally(()=>{standing=null;});
    return standing;
  }
  const focused=()=>document.activeElement===stage||stage.contains(document.activeElement);
  async function readyToWalk(){
    if(committing)return null;
    const pending=seated()?rise():settle();
    const ticket=++intent;
    const result=await pending;
    if(ticket!==intent||result?.ok===false||!xy||!controlled()||
       !focused()||blocked())return null;
    return ticket;
  }
  async function walkFromSeat(code){
    const token=await readyToWalk();
    if(token!==intent)return;
    for(const held of keysDown)keys.add(held);
    if(!keys.size){
      // 短按在回执前已松开，也走一步；不要把它变成持续行走。
      const point=step(inputs[code]);
      if(!point)return;
      path=[point];
    }
    if(!raf)raf=requestAnimationFrame(tick);
  }
  const finish=async token=>{
    await new Promise(resolve=>setTimeout(resolve,140));
    if(token!==contact)return;
    if(blocked()||!controlled()||!focused())return stop();
    contact=null;
    committing=doAction({type:"seat_contact",claim:token});
    try{
      const result=await committing;
      if(!result.state)await fetchState();
    }finally{committing=null;}
  };
  function trace(){
    const root=svg();
    root?.querySelector(".rs-route")?.remove();
    if(!root||!path.length)return;
    const pts=[xy,...path].map(project), [u,v]=pts.at(-1);
    const layer=document.createElementNS(root.namespaceURI,"g");
    layer.setAttribute("class","rs-route");
    layer.style.pointerEvents="none";
    const line=document.createElementNS(root.namespaceURI,"polyline");
    line.setAttribute("points",pts.join(" "));
    line.style.cssText="fill:none;stroke:var(--accent);stroke-width:2.5;stroke-dasharray:3 5;stroke-linecap:round";
    const dot=document.createElementNS(root.namespaceURI,"ellipse");
    for(const [k,n] of Object.entries({cx:u,cy:v,rx:8,ry:4}))dot.setAttribute(k,n);
    dot.style.cssText="stroke:var(--accent);stroke-width:2;fill:#ffffffaa";
    layer.append(line,dot);
    root.insertBefore(layer,root.querySelector(".rs-actors"));
  }
  function cancelRoute(){
    // 到达已保存、接触尚未提交时取消，仍需取回座旁站位和最新事务版本。
    const arrived=contact&&!sending&&!flush;
    release(claim);release(contact);claim=contact=null;
    if(arrived)syncing=fetchState();
    intent++;planning=false;path=[];target=null;onArrival=completion=null;trace();
  }
  function send(){
    if(sending||(!queue.length&&!flush))return;
    const batch=queue.splice(0,32), gen=epoch;
    const payload={type:"walk_floor",room_id:room,version:1,start,path:batch,facing,seq:++seq,
      stop:flush,arrived:flush?arrival:null};
    const endToken=flush?contact:null;
    const callback=flush?completion:null, ticket=intent;
    if(flush)completion=null;
    flush=false;arrival=null;
    if(batch.length)start=batch.at(-1);
    sending=doAction(payload).then(result=>{
      if(gen!==epoch)return;
      sending=null;
      if(!result.ok || result.seq!==payload.seq){
        // 回滚到这批之前的脚点。即使取状态暂时失败，也不能停留在未确认的预测位置。
        if(mode==="pov"&&payload.start)liveView.renderer()?.move(payload.start,payload.facing);
        queue=[];dirty=flush=false;xy=null;stop();stage.dataset.rsSig="";syncing=fetchState();
        if(!result.toast)showToast("移动中断，正在同步位置",true);
        return;
      }
      if(flush||queue.length>=8)send();
      else if(endToken&&endToken===contact)finish(endToken);
      else if(payload.stop&&!dirty){
        syncing=Promise.resolve(fetchState()).then(()=>{
          if(callback&&gen===epoch&&ticket===intent&&room===STATE.room.id&&
             focused()&&!blocked()){
            if(payload.arrived?STATE.objects?.furniture?.some(f=>f.id===payload.arrived&&f.near):
               STATE.objects?.position==="房间中央")callback();
            else showToast("位置已变化，请重新选择家具",true);
          }
        });
      }
    });
  }
  function stop(done=false){
    if(dirty||raf)paint(false);
    if(dirty||done===true){
      flush=true;arrival=done===true?target:null;dirty=false;
    }
    const token=done===true?claim:null;
    if(token)claim=null;
    const after=done===true?onArrival:null;
    cancelRoute();completion=after;contact=token;keys.clear();if(raf)cancelAnimationFrame(raf);raf=last=acc=0;
    send();
  }
  async function settle(){
    stop();
    while(sending)await sending;
    if(syncing)await syncing;
    if(committing)await committing;
  }
  async function go(goal,fid,slot_id,posture,near_actor,after){
    if(!canMove()){showToast("请先切回操控模式或等待位置同步");return;}
    stage.focus({preventScroll:true});
    const token=await readyToWalk();
    if(token!==intent)return;
    planning=true;
    const waiting=setTimeout(()=>{if(token===intent)showToast("正在规划路线…")},250);
    const reply=await doAction({type:"plan_floor",room_id:room,version:1,goal,furniture_id:fid,slot_id,posture,near_actor});
    clearTimeout(waiting);
    if(token===intent)planning=false;
    if(!reply.ok||token!==intent||!xy||blocked()||!controlled()||!focused()){
      release(reply.claim);
      if(!reply.ok&&token===intent&&slot_id)fetchState();
      return;
    }
    if(Math.hypot(reply.start[0]-xy[0],reply.start[1]-xy[1])>1e-6){release(reply.claim);fetchState();return;}
    onArrival=after;
    claim=reply.claim;
    target=reply.furniture_id;path=reply.path;trace();
    raf=requestAnimationFrame(tick);
  }
  function tick(t){
    raf=0;
    if((!keys.size&&!path.length)||!xy||!controlled()||blocked()||!focused())return stop();
    acc+=last?Math.min(80,t-last):1000/60;last=t;
    let moved=false,stepped=false;
    while(acc>=1000/60){
      acc-=1000/60;stepped=true;
      if(queue.length>=32||flush)break;
      let p;
      if(path.length){
        const [a,b]=path[0],dx=a-xy[0],dy=b-xy[1],n=Math.hypot(dx,dy),step=1.5/world.room_m/60;
        if(n<=step){p=path.shift();}
        else p=[xy[0]+step*dx/n,xy[1]+step*dy/n];
        if(!floorFree(world,...p)){showToast("路线已被挡住");return stop();}
      }else{
        let u=0,v=0;
        for(const code of keys){u+=inputs[code][0];v+=inputs[code][1];}
        p=step([u,v]);
      }
      if(!p)break;
      const n=Math.hypot(p[0]-xy[0],p[1]-xy[1]);
      if(n>1e-10){
        facing=[(p[0]-xy[0])/n,(p[1]-xy[1])/n];
        xy=p;queue.push(p);moved=dirty=true;
      }
      if(!keys.size&&!path.length)return stop(true);
      if(queue.length>=8)send();
    }
    if(stepped)paint(moved);
    raf=requestAnimationFrame(tick);
  }
  let serial=0, interpolator=0;
  const idleTimers=new Map();
  function stopInterpolation(){
    if(interpolator)cancelAnimationFrame(interpolator);
    interpolator=0;
    for(const timer of idleTimers.values())clearTimeout(timer);
    idleTimers.clear();
  }
  function motion(update){
    if(update.room_id!==room||update.seq<=serial||!world)return;
    serial=update.seq;
    for(const message of Object.values(update.errors||{}))showToast(message,true);
    const rows=[];
    for(const [id,p] of Object.entries(update.moves)){
      const actor=world.actors[id];
      if(!actor||actor.posture!=="stand"||world.companions?.[id])continue;
      rows.push([id,actor.anchor,p]);
      // 连续 80ms 回执不能反复重启步态；仅在这名人物停下后切回待机。
      clearTimeout(idleTimers.get(id));
      if(mode==='iso')idleTimers.set(id,setTimeout(()=>{
        idleTimers.delete(id);
        RoomScene.move(stage,...p.xy,p.facing,false,id);
      },180));
      actor.anchor=[...p.xy,0];actor.facing=p.facing;
      // 旋转会重建 SVG；同步两份投影锚点，避免使用上次全量回执的旧位置。
      const [x,y]=p.xy;
      if(actor.map_anchor)Object.assign(actor.map_anchor,{x,y});
      const occ=STATE?.occupants?.find(o=>o.id===id);
      if(occ?.anchor)Object.assign(occ.anchor,{x,y});
    }
    if(mode!=="iso"||!rows.length)return;
    if(interpolator)cancelAnimationFrame(interpolator);
    const begin=performance.now();
    function animate(now){
      const t=Math.min(1,Math.max(0,(now-begin)/80));
      for(const [id,[x,y],p] of rows)
        RoomScene.move(stage,x+(p.xy[0]-x)*t,y+(p.xy[1]-y)*t,p.facing,true,id);
      interpolator=t<1?requestAnimationFrame(animate):0;
    }
    interpolator=requestAnimationFrame(animate);
  }
  function sync(st){
    stopInterpolation();
    serial=Math.max(serial,st.motion_seq||0);
    const w=st.world,a=w?.actors?.user;
    if(room!==st.room.id||mode!==viewMode||world?.room_m!==w?.room_m){
      cancelClick();stop();epoch++;queue=[];sending=syncing=null;flush=dirty=false;arrival=null;
      keysDown.clear();clearGesture();swallow=false;room=st.room.id;mode=viewMode;world=w;reset();
    }
    world=w;
    camera();
    if(mode==="plan"||w?.version!==1||a?.posture!=="stand"||w.issues.length){
      if(!standing||!seated()||w?.issues?.length)stop();
      xy=null;return;
    }
    if(!keys.size&&!path.length&&!sending&&!queue.length){xy=start=a.anchor.slice(0,2);facing=a.facing;}
    else {paint(true);trace();}
    camera();
  }
  stage.addEventListener("click",e=>{
    if(blocked()||e.defaultPrevented||e.button!==0||committing)return;
    if(mode==="pov"){
      const hit=liveView.pick(e.clientX,e.clientY);
      if(!hit){cancelClick();return;}
      e.stopPropagation();
      if(hit.kind==="floor"){cancelClick();go(hit.xy);return;}
      stop();
      if(hit.kind==="furniture"){
        const hs=hotspot(hit.id);
        if(hs)facility(hs,e,hit.xy);
      }else{
        cancelClick();
        handleSceneTarget(hit,e);
      }
      return;
    }
    if(!canMove()||!svg()||e.target.closest(".rs-item,.rs-actor,.rs-actor-label,.rs-drop,[data-rs-lamp]"))return;
    const p=point(e);
    go(RoomView.turn(-quarter(),projection().floorPoint(p.x,p.y)));
  });
  stage.tabIndex=0;
  stage.setAttribute("aria-label","房间，方向键移动，Tab 切换观察，Shift+Tab 离开");
  stage.addEventListener("keydown",e=>{
    if(mode==="plan"||blocked()||e.target!==stage||e.isComposing||e.keyCode===229||
      e.ctrlKey||e.metaKey||e.altKey||e.shiftKey)return;
    cancelClick();
    if(e.code==="Escape"){stop();return;}
    if(committing)return;
    if(mode==="iso"){
      if(e.code==="Home"){e.preventDefault();reset();return;}
      if(e.code==="Tab"){e.preventDefault();stop();control=!control;showToast(control?"操控":"观察");return;}
    }
    if(!controlled())return;
    if(e.code==="KeyF"||e.code==="KeyE"){
      e.preventDefault();
      if(e.repeat)return;
      const quick=e.code==="KeyF";
      if(seated()&&quick){rise();return;}
      if(!canMove())return;
      stop();
      let fid=world.actors.user.location?.furniture_id;
      if(!seated()){
        const dist=it=>{const [l,r,t,b]=it.bounds;return Math.hypot(Math.max(l-xy[0],0,xy[0]-r),Math.max(t-xy[1],0,xy[1]-b));};
        const near=Object.keys(world.furniture).filter(id=>dist(world.furniture[id])<.2)
          .sort((a,b)=>dist(world.furniture[a])-dist(world.furniture[b]));
        if(quick){
          for(const id of near){
            const seat=freeSeat(id,xy);
            if(seat)return sit(id,seat.id);
          }
          showToast("附近没有空座位");return;
        }
        fid=near[0];
      }
      const hs=hotspot(fid);
      if(!hs){showToast("附近没有可交互的家具");return;}
      const rect=stage.getBoundingClientRect();
      handleFacilityClick(hs,{clientX:rect.left+60,clientY:rect.top+60});
      return;
    }
    if(!inputs[e.code])return;
    if(!canMove())return;
    if(!xy){
      e.preventDefault();
      if(!e.repeat){keysDown.add(e.code);walkFromSeat(e.code);}
      return;
    }
    e.preventDefault();
    if(e.repeat)return;
    cancelRoute();keys.add(e.code);
    // 先走首步，避免两次绘制之间的短按被 keyup 吞掉。
    if(!raf&&mode==="pov")tick(performance.now());
    else if(!raf)raf=requestAnimationFrame(tick);
  });
  window.addEventListener("keyup",e=>{keysDown.delete(e.code);if(keys.delete(e.code)&&!keys.size)stop()});
  function interrupt(){cancelClick();keysDown.clear();clearGesture();stop()}
  stage.addEventListener("blur",e=>{if(!e.relatedTarget||!stage.contains(e.relatedTarget))interrupt();});
  window.addEventListener("blur",interrupt);
  document.addEventListener("visibilitychange",interrupt);
  stage.addEventListener("mousedown",e=>{
    if(mode==="iso"&&e.button===0&&e.target?.closest?.(".rs-item")){
      e.preventDefault();
      stage.focus({preventScroll:true});
    }
  });
  stage.addEventListener("wheel",e=>{
    if(mode!=="iso"||!svg()||e.ctrlKey||e.metaKey)return;
    e.preventDefault();const p=point(e),old=zoom;follow=false;
    zoom=Math.max(.7,Math.min(4,zoom*Math.exp(-.0015*e.deltaY)));
    cx=p.x+(cx-p.x)*old/zoom;cy=p.y+(cy-p.y)*old/zoom;camera();
  },{passive:false});
  const touches=new Map();
  let pinch=null;
  function pair(){
    const [a,b]=touches.values();
    return {clientX:(a.x+b.x)/2,clientY:(a.y+b.y)/2,d:Math.max(1,Math.hypot(a.x-b.x,a.y-b.y))};
  }
  function clearGesture(){
    if(touches.size)swallow=true;
    touches.clear();pinch=drag=null;
  }
  window.addEventListener("pagehide",interrupt);
  stage.addEventListener("pointerdown",e=>{
    if(mode!=="iso"||!svg()||e.button>1)return;
    if(e.pointerType==="touch"){
      if(touches.size>=2)return;
      touches.set(e.pointerId,{x:e.clientX,y:e.clientY});
      if(touches.size===2){
        const midpoint=pair();
        pinch={anchor:point(midpoint),zoom,d:midpoint.d};
        drag=null;follow=false;swallow=true;
        for(const id of touches.keys())stage.setPointerCapture(id);
        return;
      }
    }
    swallow=false;stage.focus({preventScroll:true});
    drag={id:e.pointerId,x:e.clientX,y:e.clientY,cx,cy,scale:svg().getScreenCTM().a};
  });
  stage.addEventListener("pointermove",e=>{
    if(touches.has(e.pointerId)){
      touches.set(e.pointerId,{x:e.clientX,y:e.clientY});
      if(pinch){
        const mid=pair();
        zoom=Math.min(4,Math.max(.7,pinch.zoom*mid.d/pinch.d));
        camera();
        const now=point(mid);
        cx+=pinch.anchor.x-now.x;cy+=pinch.anchor.y-now.y;camera();
        return;
      }
    }
    if(!drag||drag.id!==e.pointerId)return;
    const u=e.clientX-drag.x,v=e.clientY-drag.y;
    if(!swallow&&Math.hypot(u,v)<5)return;
    swallow=true;follow=false;stage.setPointerCapture(e.pointerId);
    cx=drag.cx-u/drag.scale;cy=drag.cy-v/drag.scale;camera();
  });
  for(const type of ["pointerup","pointercancel","lostpointercapture"])stage.addEventListener(type,e=>{
    // 子元素把触点交给画布时也会冒泡失捕事件，仍应保留双指手势。
    if(type==="lostpointercapture"&&e.target!==stage)return;
    if(touches.delete(e.pointerId))pinch=null;
    if(drag?.id===e.pointerId)drag=null;
    if(type==="pointercancel")swallow=true;
  });
  stage.addEventListener("click",e=>{
    if(swallow){e.stopImmediatePropagation();e.preventDefault();swallow=false;}
  },true);
  document.getElementById("btnCamera").onclick=()=>{
    if(mode!=="iso")return;
    if(follow)reset();else{zoom=1.75;follow=true;camera();}
    stage.focus();
  };
  function rotate(){
    if(mode!=="iso")return;
    if(!follow&&zoom!==1){
      const old=projection().floorPoint(cx,cy);
      [cx,cy]=projection().iso(...RoomView.turn(1,old),0);
    }else if(!follow)reset();
    clearGesture();
  }
  async function approach(label,legacy,after,furnitureId){
    if(mode==="plan"){
      const result=await legacy();
      if(result?.ok&&after)after();
      return result;
    }
    const fid=furnitureId||Object.keys(world?.furniture||{}).find(k=>world.furniture[k].label===label);
    if(!fid||!world?.furniture?.[fid]){showToast("没有找到可达的交互点",true);return;}
    return go(null,fid,null,null,null,after);
  }
  function sit(fid,sid,posture){
    const poses=world.furniture[fid]?.poses||[];
    posture??=poses.includes("sit")?"sit":poses[0];
    if(mode==="plan")return doAction({type:"object_action",action:"walk_sit",furniture_id:fid,slot_id:sid,posture});
    return go(null,fid,sid,posture);
  }
  function hotspot(fid){
    const item=STATE.layout.items.find(it=>it.id===fid);
    return item&&RoomScene.findHotspotForItem(item,STATE);
  }
  function freeSeat(fid,point,exact=false){
    const slots=world.furniture[fid]?.slots;
    const f=STATE.objects.furniture.find(x=>x.id===fid);
    const seats=f?.slots.filter(s=>s.type==="seat"&&slots?.[s.id])||[];
    if(point){
      const distance=s=>Math.hypot(slots[s.id].xy[0]-point[0],slots[s.id].xy[1]-point[1]);
      seats.sort((a,b)=>distance(a)-distance(b));
    }
    // 直接点到已占用的席位时展示菜单，不替用户选另一席。快捷键则找最近空位。
    return exact&&seats[0]?.busy?null:seats.find(s=>!s.busy);
  }
  function cancelClick(){clearTimeout(seatClick?.timer);seatClick=null;}
  function facility(hs,e,point){
    const fid=hs.furniture_id,seat=freeSeat(fid,point,!!point);
    const twice=e.detail===2&&seatClick?.fid===fid&&seatClick?.sid===seat?.id;
    cancelClick();
    if(!canMove()||!seat||!e.detail)return handleFacilityClick(hs,e);
    if(twice)return sit(fid,seat.id);
    // 双击窗口内切房、失焦、换视角或继续拖动均不再打开旧菜单。
    const timer=setTimeout(()=>{
      seatClick=null;
      const latest=hotspot(fid);
      if(latest&&!blocked()&&focused())handleFacilityClick(latest,e);
    },260);
    seatClick={fid,sid:seat.id,timer};
  }
  return {sync,stop,settle,rotate,approach,sit,facility,motion,cancelClick,interrupt,
    inTransit:()=>!!(standing||planning||contact||committing||predicting()||raf),
    prediction:()=>xy&&predicting()?{xy,facing}:null,
    collect:({x,y},after)=>go([x,y],null,null,null,null,after),near:id=>go(null,null,null,null,id)};
})();
"""
