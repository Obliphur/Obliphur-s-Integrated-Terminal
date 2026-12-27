"""剖面输入、相机与移动预测。仅在画布获得焦点时接管方向键。"""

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
function floorStep(world,[x,y],[u,v]){
  const dx=u/320+v/168,dy=v/168-u/320,n=Math.hypot(dx,dy);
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
  let last=0,acc=0,raf=0,queue=[],sending=null,seq=Date.now()*100,epoch=0;
  const blocked=()=>document.querySelector("#modalMask.open,#ctxMenu.open,.hdr-popover.open")||document.hidden;
  function camera(){
    if(!svg()||mode!=="iso")return;
    if(follow&&xy){[cx,cy]=RoomScene.iso(...xy,0);cy-=38;}
    cx=Math.max(68,Math.min(752,cx));cy=Math.max(12,Math.min(528,cy));
    svg().setAttribute("viewBox",[cx-342/zoom,cy-258/zoom,684/zoom,516/zoom].join(" "));
  }
  function reset(){follow=false;zoom=1;cx=410;cy=270;camera();}
  function point(e){return new DOMPoint(e.clientX,e.clientY).matrixTransform(svg().getScreenCTM().inverse());}
  function paint(moving){
    if(!xy||mode!=="iso")return;
    RoomScene.move(stage,...xy,facing,moving);
    for(const [aid,[dx,dy]] of Object.entries(world.companions||{}))
      RoomScene.move(stage,xy[0]+dx,xy[1]+dy,facing,moving,aid);
    if(follow)camera();
  }
  let path=[],target=null,intent=0,dirty=false,flush=false,arrival=null;
  let claim=null,contact=null,standing=false,seatClick=0;
  const release=token=>{if(token)doAction({type:"cancel_contact",claim:token})};
  const seated=()=>world?.actors?.user?.location?.kind==="support";
  async function rise(code){
    if(standing||!seated())return;
    standing=true;
    try{
      const result=await doAction({type:"object_action",action:"stand"});
      if(result.ok&&xy&&code&&keysDown.has(code)&&document.activeElement===stage){
        keys.add(code);if(!raf)raf=requestAnimationFrame(tick);
      }
    }finally{standing=false;}
  }
  const keysDown=new Set();
  const finish=async token=>{
    await new Promise(resolve=>setTimeout(resolve,140));
    if(token!==contact)return;
    contact=null;
    await doAction({type:"seat_contact",claim:token});
  };
  function trace(){
    const root=svg();
    root?.querySelector(".rs-route")?.remove();
    if(!root||!path.length)return;
    const pts=[xy,...path].map(p=>RoomScene.iso(...p,0)), [u,v]=pts.at(-1);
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
    release(claim);release(contact);claim=contact=null;
    intent++;path=[];target=null;trace();
  }
  function send(){
    if(sending||(!queue.length&&!flush))return;
    const batch=queue.splice(0,32), gen=epoch;
    const payload={type:"walk_floor",room_id:room,version:1,start,path:batch,facing,seq:++seq,
      stop:flush,arrived:flush?arrival:null};
    const endToken=flush?contact:null;
    flush=false;arrival=null;
    if(batch.length)start=batch.at(-1);
    sending=doAction(payload).then(result=>{
      if(gen!==epoch)return;
      sending=null;
      if(!result.ok || result.seq!==payload.seq){
        queue=[];dirty=flush=false;xy=null;stop();stage.dataset.rsSig="";fetchState();return;
      }
      if(flush||queue.length>=8)send();
      else if(endToken&&endToken===contact)finish(endToken);
      else if(payload.stop&&!dirty)fetchState();
    });
  }
  function stop(done=false){
    if(dirty||raf)paint(false);
    if(dirty||done===true){
      flush=true;arrival=done===true?target:null;dirty=false;
    }
    const token=done===true?claim:null;
    if(token)claim=null;
    cancelRoute();contact=token;keys.clear();if(raf)cancelAnimationFrame(raf);raf=last=acc=0;
    send();
  }
  async function settle(){
    stop();
    while(sending)await sending;
  }
  async function go(goal,fid,slot_id,posture,near_actor){
    if(!control||mode!=="iso"||!xy){showToast("请先进入站立操控状态");return;}
    stage.focus({preventScroll:true});
    const pending=settle(), token=intent;
    await pending;
    if(token!==intent||!xy)return;
    const reply=await doAction({type:"plan_floor",room_id:room,version:1,goal,furniture_id:fid,slot_id,posture,near_actor});
    if(!reply.ok||token!==intent||!xy||document.activeElement!==stage){release(reply.claim);return;}
    if(Math.hypot(reply.start[0]-xy[0],reply.start[1]-xy[1])>1e-6){release(reply.claim);fetchState();return;}
    claim=reply.claim;
    target=reply.furniture_id;path=reply.path;trace();
    raf=requestAnimationFrame(tick);
  }
  function tick(t){
    raf=0;
    if((!keys.size&&!path.length)||!xy||blocked()||document.activeElement!==stage)return stop();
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
        p=floorStep(world,xy,[u,v]);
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
  function motion(update){
    if(update.room_id!==room||update.seq<=serial||!world)return;
    serial=update.seq;
    for(const message of Object.values(update.errors||{}))showToast(message,true);
    const rows=[];
    for(const [id,p] of Object.entries(update.moves)){
      const actor=world.actors[id];
      if(!actor||actor.posture!=="stand"||world.companions?.[id])continue;
      rows.push([id,actor.anchor,p]);
      actor.anchor=[...p.xy,0];actor.facing=p.facing;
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
    if(interpolator){cancelAnimationFrame(interpolator);interpolator=0;}
    serial=Math.max(serial,st.motion_seq||0);
    const w=st.world,a=w?.actors?.user;
    if(room!==st.room.id||mode!==viewMode){
      stop();epoch++;queue=[];sending=null;flush=dirty=false;arrival=null;
      room=st.room.id;mode=viewMode;reset();
    }
    world=w;
    camera();
    if(mode!=="iso"||w?.version!==1||a?.posture!=="stand"||w.issues.length){
      stop();xy=null;return;
    }
    if(!keys.size&&!path.length&&!sending&&!queue.length){xy=start=a.anchor.slice(0,2);facing=a.facing;}
    else {paint(true);trace();}
    camera();
  }
  stage.addEventListener("click",e=>{
    if(mode!=="iso"||!control||!svg()||!xy||blocked()||e.defaultPrevented||e.button!==0||
       e.target.closest(".rs-item,.rs-actor,.rs-actor-label,.rs-drop,[data-rs-lamp]"))return;
    const p=point(e);
    go(RoomScene.floorPoint(p.x,p.y));
  });
  stage.tabIndex=0;
  stage.setAttribute("aria-label","房间，方向键移动，Tab 切换观察，Shift+Tab 离开");
  stage.addEventListener("keydown",e=>{
    if(mode!=="iso"||blocked()||e.target!==stage||e.isComposing||e.keyCode===229||
      e.ctrlKey||e.metaKey||e.altKey||e.shiftKey)return;
    if(e.code==="Escape"){stop();return;}
    if(e.code==="Home"){e.preventDefault();reset();return;}
    if(e.code==="Tab"){e.preventDefault();stop();control=!control;showToast(control?"操控":"观察");return;}
    if(!control)return;
    if(e.code==="KeyF"||e.code==="KeyE"){
      e.preventDefault();
      if(e.repeat)return;
      if(seated()&&e.code==="KeyF"){rise();return;}
      if(!xy)return;
      const dist=it=>{const [l,r,t,b]=it.bounds;return Math.hypot(Math.max(l-xy[0],0,xy[0]-r),Math.max(t-xy[1],0,xy[1]-b));};
      const near=Object.entries(world.furniture).filter(([,it])=>dist(it)<.2).sort((a,b)=>dist(a[1])-dist(b[1]))[0];
      if(!near){showToast("附近没有可交互的家具");return;}
      const [fid,it]=near, slot=Object.keys(it.slots).find(k=>it.slots[k].type==="seat");
      if(e.code==="KeyF"&&slot){go(null,fid,slot,it.poses.includes("sit")?"sit":it.poses[0]);return;}
      const hs=STATE.hotspots.find(h=>h.label===it.label);
      if(hs)handleFacilityClick(hs,{clientX:stage.getBoundingClientRect().left+60,clientY:stage.getBoundingClientRect().top+60});
      return;
    }
    if(!inputs[e.code])return;
    keysDown.add(e.code);
    if(!xy){if(seated()&&!e.repeat){e.preventDefault();rise(e.code);}return;}
    if(e.repeat&&!keys.has(e.code))return;
    e.preventDefault();cancelRoute();keys.add(e.code);
    if(!raf)raf=requestAnimationFrame(tick);
  });
  window.addEventListener("keyup",e=>{keysDown.delete(e.code);if(keys.delete(e.code)&&!keys.size)stop()});
  for(const target of [stage,window])target.addEventListener("blur",()=>{keysDown.clear();stop()});
  document.addEventListener("visibilitychange",stop);
  stage.addEventListener("wheel",e=>{
    if(mode!=="iso"||!svg()||e.ctrlKey||e.metaKey)return;
    e.preventDefault();const p=point(e),old=zoom;follow=false;
    zoom=Math.max(.7,Math.min(4,zoom*Math.exp(-.0015*e.deltaY)));
    cx=p.x+(cx-p.x)*old/zoom;cy=p.y+(cy-p.y)*old/zoom;camera();
  },{passive:false});
  stage.addEventListener("pointerdown",e=>{
    if(mode!=="iso"||!svg()||e.button>1)return;
    if(path.length)stop();
    swallow=false;stage.focus({preventScroll:true});
    drag={id:e.pointerId,x:e.clientX,y:e.clientY,cx,cy,scale:svg().getScreenCTM().a};
  });
  stage.addEventListener("pointermove",e=>{
    if(!drag||drag.id!==e.pointerId)return;
    const u=e.clientX-drag.x,v=e.clientY-drag.y;
    if(!swallow&&Math.hypot(u,v)<5)return;
    swallow=true;follow=false;stage.setPointerCapture(e.pointerId);
    cx=drag.cx-u/drag.scale;cy=drag.cy-v/drag.scale;camera();
  });
  for(const type of ["pointerup","pointercancel","lostpointercapture"])stage.addEventListener(type,()=>{drag=null});
  stage.addEventListener("click",e=>{
    if(swallow){e.stopImmediatePropagation();e.preventDefault();swallow=false;}
  },true);
  document.getElementById("btnCamera").onclick=()=>{
    if(mode!=="iso")return;
    if(follow)reset();else{zoom=1.75;follow=true;camera();}
    stage.focus();
  };
  function approach(label,legacy){
    if(mode!=="iso"||!xy||!control)return legacy();
    const fid=Object.keys(world.furniture).find(k=>world.furniture[k].label===label);
    if(!fid)return legacy();
    return go(null,fid);
  }
  function sit(fid,sid,posture="sit"){
    if(mode!=="iso")return doAction({type:"object_action",action:"walk_sit",furniture_id:fid,slot_id:sid,posture});
    return go(null,fid,sid,posture);
  }
  function facility(hs,e){
    clearTimeout(seatClick);
    const f=STATE.objects?.furniture?.find(x=>x.label===hs.label);
    const seat=f?.slots.find(s=>s.type==="seat"&&!s.busy);
    if(mode!=="iso"||!seat||!xy||!e.detail)return handleFacilityClick(hs,e);
    if(e.detail>=2)return sit(f.id,seat.id,world.furniture[f.id].poses.includes("sit")?"sit":world.furniture[f.id].poses[0]);
    const rid=room;
    seatClick=setTimeout(()=>{if(room===rid&&mode==="iso")handleFacilityClick(hs,e)},260);
  }
  return {sync,stop,settle,approach,sit,facility,motion,near:id=>go(null,null,null,null,id)};
})();
"""
