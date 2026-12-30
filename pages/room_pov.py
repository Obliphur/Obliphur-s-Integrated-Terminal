"""小屋第一人称实时视图。只接收无人简模，拖动和重绘完全在本地完成。"""

import base64

from comm.room_perspective import _tile, texture_scale


def scene_tiles(parts, known):
    """在本地服务线程中按需提供简模的原始纹样，不阻塞界面或随动重传。"""
    known = known if isinstance(known, list) else []
    materials = {part['material'] for part in parts}
    return {mat: dict(scale=scale, data=base64.b64encode(_tile(mat)).decode('ascii'))
            for mat in materials if (scale := texture_scale(mat)) and mat not in known}


POV_JS = r"""
window.RoomPov = (() => {
  // 与 room_perspective._raster 相同的世界轴：平面向右、向下，竖直向上，俯角为正。
  const vertex = `
    attribute vec3 point, rgb;
    attribute vec2 uv;
    uniform vec3 eye;
    uniform vec2 forward, tilt, zoom;
    uniform float nearPlane;
    varying vec3 color;
    varying vec2 tex;
    void main(){
      vec3 p = point - eye;
      float along = dot(p.xy, forward);
      float right = dot(p.xy, vec2(-forward.y, forward.x));
      float up = tilt.y * along + tilt.x * p.z;
      float d = tilt.x * along - tilt.y * p.z;
      gl_Position = vec4(vec2(right, up) * zoom, d - 2.0 * nearPlane, d);
      color = rgb;
      tex = uv;
    }`;
  const fragment = `
    precision mediump float;
    varying vec3 color;
    varying vec2 tex;
    uniform sampler2D pattern;
    void main(){
      gl_FragColor = vec4(color * (0.68 + 2.55 * texture2D(pattern, tex).r), 1.0);
    }`;

  // 纹样来自静态简模，整页按材质复用；WebGL 纹理随各自的画布释放。
  const tiles = new Map();
  // 角点低三位依次选择 x、y、z 的上下界。统一绕序，背面交给深度管线剔除。
  const faces = [[0,2,6,4],[1,5,7,3],[0,4,5,1],[2,3,7,6],[0,1,3,2],[4,6,7,5]];
  const radians = Math.PI/180;

  // 射线参数就是着色器中的前向深度 d。仅取盒子的入射面，近面被裁掉后背面也不可见。
  function firstSurface(parts,eye,ray,near){
    let hit=null, depth=Infinity;
    for(const part of parts){
      let enter=-Infinity, exit=Infinity;
      for(let i=0;i<3;i++){
        const lo=part.bounds[2*i]-eye[i], hi=part.bounds[2*i+1]-eye[i], v=ray[i];
        if(Math.abs(v)<1e-12){
          if(lo>0||hi<0){exit=-Infinity;break;}
          continue;
        }
        enter=Math.max(enter,(v>0?lo:hi)/v);
        exit=Math.min(exit,(v>0?hi:lo)/v);
        if(enter>exit)break;
      }
      if(enter>=near&&enter<=exit&&enter<depth){hit=part;depth=enter;}
    }
    return hit&&{part:hit,depth};
  }

  // 只在连续移动或环顾期间评估压力，偶发卡顿不改变清晰度。
  function motionQuality(){
    let level=0,frames=0,late=0,stable=0,span=0;
    function reset(){level=frames=late=stable=span=0;}
    function sample(dt){
      if(dt>0){
        frames++;span+=dt;
        if(dt>33.3)late++;
        if(frames===60){
          if(late>3&&span>1120){level=Math.min(2,level+1);stable=0;}
          else if(late<=1&&span<1060){
            if(++stable>=4){level=Math.max(0,level-1);stable=0;}
          }else stable=0;
          frames=late=span=0;
        }
      }
      return [1,.85,.7][level];
    }
    return {sample,reset};
  }

  function create(stage,onFailure,onDrag,onFrame){
    const canvas = document.createElement('canvas');
    canvas.style.cssText='position:absolute;inset:0;width:100%;height:100%;display:block;touch-action:none;user-select:none;cursor:grab';
    const gl = canvas.getContext('webgl',{alpha:false,depth:true,antialias:true});
    if(!gl)throw Error('无法创建三维绘图上下文');
    const program=gl.createProgram(), textures=new Map(), loc={};
    const layer=()=>({mesh:gl.createBuffer(),rgb:gl.createBuffer(),parts:[],order:[],batches:[]});
    const fixed=layer(),objects=layer();
    const events=new AbortController();
    const listen=(node,type,fn)=>node.addEventListener(type,fn,{signal:events.signal});
    let observer, camera, batches=[], yaw=0, pitch=0, drag=null, swallow=false, raf=0, disposed=false;
    let drawnWidth=0,drawnHeight=0,transition=null;
    const quality=motionQuality();
    let moving=false,lastMotion=null,idleTimer=0,reduced=false;
    let bound=null,projectionDirty=true;
    // 一段活动只用一个静止检测器。结束后至多补一张清晰帧，不维持空转绘制。
    function rest(){
      idleTimer=0;
      if(lastMotion===null)return;
      const wait=(drag?600:200)-(performance.now()-lastMotion);
      if(wait>0||moving||raf){idleTimer=setTimeout(rest,Math.max(16,wait));return;}
      resetMotion();
      if(reduced)schedule();
    }
    function resetMotion(){
      if(idleTimer)clearTimeout(idleTimer);
      idleTimer=0;moving=false;lastMotion=null;quality.reset();
    }

    function init(){
      for(const [type,source] of [[gl.VERTEX_SHADER,vertex],[gl.FRAGMENT_SHADER,fragment]]){
        const shader=gl.createShader(type);
        gl.shaderSource(shader,source);
        gl.compileShader(shader);
        gl.attachShader(program,shader);
        gl.deleteShader(shader);
      }
      gl.linkProgram(program);
      if(!gl.getProgramParameter(program,gl.LINK_STATUS))throw Error(gl.getProgramInfoLog(program)||'三维着色器不可用');
      gl.useProgram(program);
      for(const name of ['eye','forward','tilt','zoom','nearPlane'])loc[name]=gl.getUniformLocation(program,name);
      for(const name of ['point','rgb','uv']){
        loc[name]=gl.getAttribLocation(program,name);
        gl.enableVertexAttribArray(loc[name]);
      }
      gl.pixelStorei(gl.UNPACK_ALIGNMENT,1);
      gl.enable(gl.DEPTH_TEST);
      gl.enable(gl.CULL_FACE);
      gl.blendColor(0,0,0,.3);
      gl.blendFunc(gl.CONSTANT_ALPHA,gl.ONE_MINUS_CONSTANT_ALPHA);
      gl.clearColor(.5,.5,.5,1);
    }
    function texture(mat){
      if(!textures.has(mat)){
        const tex=gl.createTexture(), side=mat?128:1;
        textures.set(mat,tex);
        gl.bindTexture(gl.TEXTURE_2D,tex);
        gl.texImage2D(gl.TEXTURE_2D,0,gl.LUMINANCE,side,side,0,gl.LUMINANCE,gl.UNSIGNED_BYTE,mat?tiles.get(mat).data:new Uint8Array([32]));
        gl.generateMipmap(gl.TEXTURE_2D);
        gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.LINEAR_MIPMAP_LINEAR);
      }
      return textures.get(mat);
    }
    function bind(layer){
      gl.bindBuffer(gl.ARRAY_BUFFER,layer.mesh);
      gl.vertexAttribPointer(loc.point,3,gl.FLOAT,false,20,0);
      gl.vertexAttribPointer(loc.uv,2,gl.FLOAT,false,20,12);
      gl.bindBuffer(gl.ARRAY_BUFFER,layer.rgb);
      gl.vertexAttribPointer(loc.rgb,3,gl.UNSIGNED_BYTE,true,0,0);
    }
    function relight(layer,colors){
      const rgb=new Uint8Array(layer.parts.length*36*3);
      let n=0;
      for(const index of layer.order){
        const row=colors[index];
        if(row?.length!==6||!row.every(Number.isInteger))throw Error('三维光色无效');
        for(const c of row)for(let k=0;k<6;k++){
          rgb[n++]=c>>16;rgb[n++]=c>>8;rgb[n++]=c;
        }
      }
      gl.bindBuffer(gl.ARRAY_BUFFER,layer.rgb);
      gl.bufferData(gl.ARRAY_BUFFER,rgb,gl.DYNAMIC_DRAW);
    }
    function upload(layer,parts){
      const groups=new Map();
      layer.parts=parts;layer.order=[];layer.batches=[];
      if(!parts.length)return;
      for(const [index,part] of parts.entries()){
        const mat=tiles.has(part.material)?part.material:'';
        if(!groups.has(mat))groups.set(mat,[]);
        groups.get(mat).push(index);
      }
      const data=new Float32Array(parts.length*36*5);
      let n=0;
      for(const [mat,indices] of groups){
        const start=n/5,scale=mat?tiles.get(mat).scale/128:0;
        for(const index of indices){
          const b=parts[index].bounds;
          if(b?.length!==6||!b.every(Number.isFinite))throw Error('三维部件无效');
          layer.order.push(index);
          for(let i=0;i<6;i++){
            const face=faces[i];
            for(const j of [0,1,2,0,2,3]){
              const k=face[j], x=b[k&1], y=b[2+((k>>1)&1)], z=b[4+(k>>2)];
              data[n++]=x;data[n++]=y;data[n++]=z;
              data[n++]=(i<2?y:x)*scale;data[n++]=(i>=4?y:z)*scale;
            }
          }
        }
        layer.batches.push({layer,start,count:n/5-start,tex:texture(mat),glass:mat==='glass'});
      }
      gl.bindBuffer(gl.ARRAY_BUFFER,layer.mesh);
      gl.bufferData(gl.ARRAY_BUFFER,data,gl.STATIC_DRAW);
      relight(layer,parts.map(p=>p.colors));
    }
    // 仅确认支撑关系变化时插值。几何更新和重复回执都不重启过渡。
    function interpolate(now){
      const t=transition;
      if(!t)return;
      const p=Math.max(0,Math.min(1,(now-t.start)/320)),s=p*p*(3-2*p);
      camera.eye=t.eye.map((v,i)=>v+(camera.goal[i]-v)*s);
      if(t.turn){
        yaw=t.yaw+t.arc*s;
        pitch=t.pitch+(camera.pitch-t.pitch)*s;
      }
      if(p<1)schedule();
      else {camera.eye=camera.goal;transition=null;}
    }
    function draw(now){
      raf=0;
      if(disposed||document.hidden||!camera)return;
      try{
        const w=stage.clientWidth,h=stage.clientHeight;
        if(!w||!h)return;
        interpolate(now);
        const active=moving;
        moving=false;
        const stamp=performance.now();
        const dt=active&&lastMotion!==null?stamp-lastMotion:0;
        const resized=w!==drawnWidth||h!==drawnHeight;
        if(resized)quality.reset();
        if(active){
          lastMotion=stamp;
          if(!idleTimer)idleTimer=setTimeout(rest,210);
        }
        const native=Math.min(window.devicePixelRatio||1,2,Math.sqrt(2073600/(w*h)));
        // 保留原始画幅和拾取坐标，低于约 40 万像素的窗口不再降采样。
        const factor=lastMotion===null?1:Math.min(1,Math.max(quality.sample(dt),Math.sqrt(400000/(w*h))/native));
        reduced=factor<1;
        const width=Math.max(1,Math.round(w*native*factor)),height=Math.max(1,Math.round(h*native*factor));
        if(projectionDirty||resized||canvas.width!==width||canvas.height!==height){
          if(canvas.width!==width)canvas.width=width;
          if(canvas.height!==height)canvas.height=height;
          gl.viewport(0,0,width,height);
          gl.uniform2f(loc.zoom,camera.focal*h/w,camera.focal);
          projectionDirty=false;drawnWidth=w;drawnHeight=h;
        }
        gl.uniform3fv(loc.eye,camera.eye);
        gl.uniform2f(loc.forward,Math.cos(yaw),Math.sin(yaw));
        gl.uniform2f(loc.tilt,Math.cos(pitch),Math.sin(pitch));
        gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
        for(const {layer,start,count,tex,glass} of batches){
          if(layer!==bound){bind(layer);bound=layer;}
          gl.bindTexture(gl.TEXTURE_2D,tex);
          if(glass){
            gl.colorMask(false,false,false,false);
            gl.drawArrays(gl.TRIANGLES,start,count);
            gl.colorMask(true,true,true,true);
            gl.enable(gl.BLEND);gl.depthFunc(gl.EQUAL);
          }
          gl.drawArrays(gl.TRIANGLES,start,count);
          if(glass){gl.disable(gl.BLEND);gl.depthFunc(gl.LESS);}
        }
        if(active)onFrame?.(stamp,dt,width,height);
      }catch(error){fail(error);}
    }
    function motion(){moving=true;schedule();}
    function schedule(){
      if(!raf&&camera&&!disposed&&!document.hidden)raf=requestAnimationFrame(draw);
    }
    function update(scene,preserveLook=false){
      if(disposed)return;
      const {parts,room_m,half_fov,near,patterns}=scene;
      if(!Array.isArray(parts)||![room_m,half_fov,near].every(Number.isFinite)||
         room_m<=0||half_fov<=0||half_fov>=90||near<=0)throw Error('三维场景无效');
      for(const [mat,pattern] of Object.entries(patterns)){
        const data=Uint8Array.from(atob(pattern.data), ch=>ch.charCodeAt(0));
        if(data.length!==128*128)throw Error('三维纹样无效');
        tiles.set(mat,{scale:pattern.scale,data});
      }
      const count=scene.fixed_count??parts.length;
      if(scene.reuse){
        if(!camera||!scene.stamps||camera.geometry!==scene.stamps.geometry||fixed.parts.length!==count)
          throw Error('三维缓存已失效');
        if(scene.relight)relight(fixed,scene.relight);
      }else{
        if(!Number.isInteger(count)||count<=0||count>parts.length)throw Error('三维场景不完整');
        upload(fixed,parts.slice(0,count));
      }
      upload(objects,scene.reuse?parts:parts.slice(count));
      // 玻璃最后绘制，深度预写只让最近一层参与混色。
      batches=[...fixed.batches,...objects.batches].sort((a,b)=>a.glass-b.glass);
      if(gl.getError()!==gl.NO_ERROR)throw Error('三维简模上传失败');
      gl.uniform1f(loc.nearPlane,near);
      projectionDirty=true;
      const first=!camera;
      camera??={eye:[]};
      Object.assign(camera,{parts:fixed.parts.concat(objects.parts),geometry:scene.stamps?.geometry,
        targets:scene.targets,near,room:room_m,focal:1/Math.tan(half_fov*radians)});
      setCamera(scene,!first&&preserveLook);
      schedule();
    }
    function direction(){return [Math.cos(yaw),Math.sin(yaw)];}
    function place(xy,z,forward,down,preserveLook,walking=false){
      const goal=[xy[0]*camera.room,xy[1]*camera.room,z];
      const home=Math.atan2(forward[1],forward[0]),tilt=down*radians;
      const moved=goal.some((v,i)=>camera.goal?.[i]!==v);
      if(!moved&&camera.yaw===home&&camera.pitch===tilt)return;
      camera.goal=goal;camera.yaw=home;camera.pitch=tilt;
      if(!preserveLook){
        if(!camera.eye.length||document.hidden||matchMedia('(prefers-reduced-motion: reduce)').matches)return reset();
        // 从上一帧实际显示的角度沿短弧转向；连续换姿不跳回上一目标。
        const arc=Math.atan2(Math.sin(home-yaw),Math.cos(home-yaw));
        transition={start:performance.now(),eye:camera.eye,yaw,pitch,arc,turn:!drag};
      }else if(!transition)camera.eye=goal;
      if(moved||transition){if(walking)motion();else schedule();}
    }
    function setCamera({eye,forward,pitch:down},preserveLook=true){
      if(!camera||disposed)return;
      if(eye.length!==3||forward.length!==2||!Math.hypot(...forward)||
         ![...eye,...forward,down].every(Number.isFinite))throw Error('三维眼点无效');
      place(eye,eye[2],forward,down,preserveLook);
    }
    function move(xy,facing){
      // 行走只换站立眼点与回正方向。侧移、倒退、转弯均不接管当前视线。
      if(!camera||disposed)return;
      if(transition)transition.turn=false;
      place(xy,camera.goal[2],facing,6,true,true);
    }
    function pick(clientX,clientY){
      if(!camera||disposed||!drawnWidth||!drawnHeight)return null;
      const rect=canvas.getBoundingClientRect();
      const u=(clientX-rect.left)/rect.width,v=(clientY-rect.top)/rect.height;
      if(!(u>=0&&u<1&&v>=0&&v<1))return null;
      // 反解顶点着色器在 d=1 的投影；不归一化，才能直接与 near 比较。
      const {eye,parts,room,focal,near}=camera, [fx,fy]=direction();
      const right=(2*u-1)*drawnWidth/drawnHeight/focal,up=(1-2*v)/focal;
      const c=Math.cos(pitch),s=Math.sin(pitch),along=c+s*up;
      const ray=[fx*along-fy*right,fy*along+fx*right,c*up-s];
      const hit=firstSurface(parts,eye,ray,near);
      if(!hit)return null;
      const key=hit.part.key;
      const target=key==='floor'||key==='rug'?{kind:'floor'}:camera.targets?.[key];
      if(!target)return null;
      return {...target,xy:[(eye[0]+hit.depth*ray[0])/room,(eye[1]+hit.depth*ray[1])/room]};
    }
    function floorPoint(clientX,clientY){
      const hit=pick(clientX,clientY);
      return hit?.kind==='floor'?hit.xy:null;
    }
    function reset(){
      if(!camera||disposed)return;
      endDrag();transition=null;camera.eye=camera.goal;yaw=camera.yaw;pitch=camera.pitch;schedule();
    }
    function endDrag(e){
      if(!drag||(e&&e.pointerId!==drag.id))return;
      if(e?.type!=='pointerup'||Math.hypot(e.clientX-drag.x,e.clientY-drag.y)>=4)swallow=true;
      const id=drag.id;drag=null;canvas.style.cursor='grab';
      if(canvas.hasPointerCapture(id))canvas.releasePointerCapture(id);
      if(lastMotion!==null){
        if(idleTimer)clearTimeout(idleTimer);
        idleTimer=setTimeout(rest,Math.max(16,200-(performance.now()-lastMotion)));
      }
    }
    function dispose(){
      if(disposed)return;
      disposed=true;events.abort();observer?.disconnect();endDrag();resetMotion();
      cancelAnimationFrame(raf);canvas.remove();
      for(const tex of textures.values())gl.deleteTexture(tex);
      for(const layer of [fixed,objects]){gl.deleteBuffer(layer.mesh);gl.deleteBuffer(layer.rgb);}
      gl.deleteProgram(program);
      if(!gl.isContextLost())gl.getExtension('WEBGL_lose_context')?.loseContext();
    }
    function fail(error){
      if(disposed)return;
      dispose();onFailure(error);
    }
    try{
      init();
      listen(canvas,'webglcontextlost',()=>fail(Error('三维绘图上下文已丢失')));
      listen(canvas,'pointerdown',e=>{
        if(!camera||drag||e.button!==0||!e.isPrimary)return;
        e.preventDefault();stage.focus({preventScroll:true});
        swallow=false;canvas.setPointerCapture(e.pointerId);
        drag={id:e.pointerId,x:e.clientX,y:e.clientY,yaw,pitch,step:Math.PI/Math.max(250,stage.clientWidth)};
        canvas.style.cursor='grabbing';
      });
      listen(canvas,'pointermove',e=>{
        if(drag?.id!==e.pointerId)return;
        const dx=e.clientX-drag.x,dy=e.clientY-drag.y;
        if(!swallow&&Math.hypot(dx,dy)<4)return;
        if(!swallow){
          onDrag?.();
          if(transition)transition.turn=false;
          drag.yaw=yaw;drag.pitch=pitch;
        }
        swallow=true;
        yaw=(drag.yaw+dx*drag.step)%(2*Math.PI);
        pitch=Math.max(-85*radians,Math.min(85*radians,drag.pitch+dy*drag.step));
        motion();
      });
      // 避免快速甩动启动浏览器的惯性滚动手势，吞掉紧随其后的独立轻点。
      listen(canvas,'touchmove',e=>{if(swallow&&e.cancelable)e.preventDefault();});
      for(const type of ['pointerup','pointercancel','lostpointercapture'])listen(canvas,type,endDrag);
      listen(canvas,'click',e=>{if(swallow){e.preventDefault();e.stopPropagation();swallow=false;}});
      listen(window,'blur',()=>endDrag());
      listen(document,'visibilitychange',()=>{
        if(document.hidden){endDrag();resetMotion();cancelAnimationFrame(raf);raf=0;}else schedule();
      });
      listen(window,'resize',schedule);
      observer=new ResizeObserver(()=>{
        if(!stage.clientWidth||!stage.clientHeight){
          endDrag();resetMotion();cancelAnimationFrame(raf);raf=0;drawnWidth=drawnHeight=0;
        }else if(stage.clientWidth!==drawnWidth||stage.clientHeight!==drawnHeight)schedule();
      });
      observer.observe(stage);
      stage.appendChild(canvas);
    }catch(error){dispose();throw error;}
    return {update,setCamera,direction,move,pick,floorPoint,reset,dispose};
  }
  return {create, materials:()=>Array.from(tiles.keys())};
})();
"""
