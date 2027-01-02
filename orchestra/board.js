'use strict';
const $=id=>document.getElementById(id), token=location.hash.slice(1);
const clients={demo:'离线演示',codex:'Codex',claude:'Claude Code'};
const canvas=$('canvas'),menu=$('menu'),windows=new Map();
let board,available=[],saving=false,busy=false,noticeTimer;
let scale=1,ox=0,oy=0,drag=null,link='',sender='',editing='',profileId='',reading=0;
const desktop=typeof desktopKey!=='undefined',storage=desktop?desktopView:localStorage;
const wfChannel=!desktop&&typeof window!=='undefined'&&typeof window.BroadcastChannel==='function'?new window.BroadcastChannel('orchestra_workflow'):null;
let callId=0,viewTimeout;
const calls=new Map();
if(desktop)window.chrome.webview.addEventListener('message',e=>{
 const data=e.data;if(data.readerFallback){openReader(data.readerFallback.title,data.readerFallback.text,true);return}
 if(data.openNotice&&typeof openNotice==='function'){openNotice(data.openNotice);return}
 if(data.selectCanvas&&typeof switchTo==='function'&&data.selectCanvas!==canvasId){switchTo(data.selectCanvas);return}
 const c=calls.get(data.id);if(!c)return;
 calls.delete(data.id);clearTimeout(c.timer);
 if(data.error)c.reject(Error(data.error));else c.resolve(data.data)
});
function saveView(reload=false){
 if(!desktop){if(reload)location.reload();return}
 clearTimeout(viewTimeout);
 const post=()=>window.chrome.webview.postMessage({key:desktopKey,view:storage,reload});
 if(reload)post();else viewTimeout=setTimeout(post,120)
}
let catalog,canvasId=storage.orchestraCanvas||'default',paused=false;
const undo=[],redo=[],selection=new Set();
function boardPoint(x,y){return {x:Math.round(x),y:Math.round(y)}}
const profiles=()=>[...catalog.rows,...board.profiles];
const room=id=>board.rooms.find(r=>r.id===id), profile=id=>profiles().find(p=>p.id===id);
const uid=()=>Array.from(crypto.getRandomValues(new Uint8Array(16)),v=>v.toString(16).padStart(2,'0')).join('');
const neighbors=id=>board.edges.filter(e=>e.includes(id)).map(e=>room(e.find(k=>k!==id))).filter(Boolean);
const clamp=(x,a,b)=>Math.max(a,Math.min(b,x));
function el(tag,text,cls=''){
 const n=document.createElement(tag);n.textContent=text;n.className=cls;return n
}
function button(text,action,cls=''){
 const b=el('button',text,cls);b.type='button';
 b.onclick=e=>{
  if(b.dataset.pending)return;
  const result=action(e);
  if(result?.then){
   b.dataset.pending='1';
   return result.catch(err=>notify(err.message)).finally(()=>{delete b.dataset.pending})
  }
 };return b
}
function notify(text){
 const n=$('notice'),host=document.querySelector('dialog[open]')||document.body;
 host.append(n);n.textContent=text;n.hidden=false;clearTimeout(noticeTimer);noticeTimer=setTimeout(()=>n.hidden=true,3600)
}
function uiConfirm(message,{title='请确认',ok='确定',cancel='取消',danger=false,dismiss='',field=null}={}){
 return new Promise(resolve=>{
  const d=el('dialog','','modalPrompt');
  d.append(el('h2',title),el('p',String(message||''),'promptMsg'));
  if(field)d.append(field);
  const bar=el('div','','bar');
  const cancelBtn=button(cancel,()=>d.close('no'));
  const okBtn=button(ok,()=>d.close('yes'),danger?'dangerBtn':'primary');
  const back=dismiss?button(dismiss,()=>d.close()):null;
  if(back)bar.append(back);
  if(cancel)bar.append(cancelBtn);bar.append(okBtn);d.append(bar);document.body.append(d);
  // 两个选项都能继续执行时，关闭窗口不代表选择了其中任何一个。
  d.onclose=()=>{d.remove();resolve(back&&!['yes','no'].includes(d.returnValue)?null:d.returnValue==='yes')};
  d.showModal();(back||(danger&&cancel?cancelBtn:okBtn)).focus()
 })
}
// 聊天按宿主的 Unicode 码点上限在提交时校验，避免浏览器按 UTF-16 静默截断粘贴。
function messageFits(input,limit=24000){
 if(input.value.length<=limit)return true;
 let count=0;
 for(const ch of input.value.trim())if(++count>limit){
  input.focus();input.setCustomValidity('消息超过 '+limit+' 字，未发送，已保留完整草稿');
  input.reportValidity();input.setCustomValidity('');return false
 }
 return true
}
function uiPrompt(message,defaultValue='',{title='请输入',placeholder='',ok='确定',cancel='取消',maxLength=2000,messageLimit=0,multiline=false,field=null}={}){
 return new Promise(resolve=>{
  const d=el('dialog','','modalPrompt'),form=el('form','');
  form.append(el('h2',title));
  if(field)form.append(field);
  if(message)form.append(el('p',String(message),'promptMsg'));
  const input=el(multiline?'textarea':'input','');if(multiline)input.rows=9;input.value=defaultValue??'';input.placeholder=placeholder;if(!messageLimit)input.maxLength=maxLength;
  const bar=el('div','','bar');
  const cancelBtn=button(cancel,()=>d.close('cancel'));
  const okBtn=el('button',ok,'primary');okBtn.type='submit';
  bar.append(cancelBtn,okBtn);form.append(input,bar);d.append(form);document.body.append(d);
  form.onsubmit=e=>{e.preventDefault();if(!messageLimit||messageFits(input,messageLimit))d.close('ok')};
  d.onclose=()=>{d.remove();resolve(d.returnValue==='ok'?input.value:null)};
  d.showModal();input.focus();input.select()
 })
}
async function api(op,fields={}){
 if(desktop)return new Promise((resolve,reject)=>{
  const id=++callId,timer=setTimeout(()=>{calls.delete(id);reject(Error('窗口请求超时'))},310000);
  calls.set(id,{resolve,reject,timer});
  window.chrome.webview.postMessage({id,key:desktopKey,request:{op,canvas:canvasId,...fields}})
 });
 const res=await fetch('/api',{method:'POST',headers:{'X-Orchestra':token,'Content-Type':'application/json'},body:JSON.stringify({op,canvas:canvasId,...fields})});
 const data=await res.json();if(!res.ok)throw Error(data.error||'请求失败');return data
}
function locked(){
 if(busy||saving||!board){notify('请等待当前操作完成');return true}return false
}
function refreshPanels(){
 for(const [id,w] of windows){
  if(!room(id))w.close();
  else if(!w.node.hidden)w.refresh()
 }
}
async function commit(change,record=true,{preserveAccess=false}={}){
 if(locked())return false;
 if(drag||areaDrag){notify('请先结束拖动');return false}
 saving=true;const old=board;
 // 撤销与重做是完整快照，不能让旧图继承当前图的可选字段。
 const copy=record?structuredClone(old):{revision:old.revision};menu.hidden=true;
 try{
  change(copy);pruneRelations(copy);
  const changes=accessChanges(old,copy);
  if(preserveAccess){
   if(changes.length){notify('自动排列会改变文件授权，已保留原布局');return false}
   copy._preserveAccess=true
  }else if(changes.length&&!await confirmAccess(changes))return false;
  board=await api('save_board',{board:copy});
  if(record){undo.push(old);if(undo.length>40)undo.shift();redo.length=0}return true
 }catch(e){notify(e.message);return false}
 finally{saving=false;draw();refreshPanels()}
}
function view(){
 storage['view-'+canvasId]=JSON.stringify([scale,ox,oy]);saveView();
 const world=$('world');
 world.style.transform='translate('+ox+'px,'+oy+'px) scale('+scale+')';
 world.dataset.zoom=scale<.72?'far':scale>=1.25?'near':'normal';
 $('fit').textContent=Math.round(scale*100)+'%';
 canvas.style.backgroundPosition=ox+'px '+oy+'px'
}
function fit(){
 if(!board||!canvas.clientWidth||!canvas.clientHeight){window.__canvasNeedsFit=true;return}
 window.__canvasNeedsFit=false;
 const xs=board.rooms.map(r=>r.x),ys=board.rooms.map(r=>r.y);
 for(const a of board.areas||[]){
  xs.push(a.x+112,a.x+a.w-112);ys.push(a.y+46,a.y+a.h-46)
 }
 const l=Math.min(...xs),t=Math.min(...ys),r=Math.max(...xs),b=Math.max(...ys);
 scale=Math.min(1,(canvas.clientWidth-28)/(r-l+252),(canvas.clientHeight-96)/(b-t+132));
 scale=Math.max(.05,scale);ox=canvas.clientWidth/2-scale*(l+r)/2;oy=canvas.clientHeight/2-20-scale*(t+b)/2;view()
}
function zoom(f,x=canvas.clientWidth/2,y=canvas.clientHeight/2){
 const next=clamp(scale*f,.05,2);ox=x-(x-ox)*next/scale;oy=y-(y-oy)*next/scale;scale=next;view()
}
$('minus').onclick=()=>zoom(.8);$('plus').onclick=()=>zoom(1.25);$('fit').onclick=fit;
canvas.onwheel=e=>{
 if(e.target.closest('#inspector'))return;
 e.preventDefault();if(drag||areaDrag)return;
 zoom(e.deltaY<0?1.1:1/1.1,e.clientX,e.clientY-canvas.offsetTop)
};
function point(e){return boardPoint((e.clientX-ox)/scale,(e.clientY-canvas.offsetTop-oy)/scale)}
function edgeMeta(aId,bId){
 const rows=(board.relations||[]).filter(r=>(r.source===aId&&r.target===bId)||(r.source===bId&&r.target===aId));
 if(!rows.length)return {configured:false,kind:'default',forward:false,backward:false,label:'',title:''};
 const eff=(src,dst)=>relationActions(board,src,dst).filter(k=>src==='main'?k!=='supervise':dst==='main'?k==='send'||k==='notice':true);
 const ab=eff(aId,bId),ba=eff(bId,aId),all=new Set([...ab,...ba]);
 const kind=all.has('supervise')?'supervise':all.has('review')?'review':all.has('delegate')?'delegate':all.has('send')?'send':all.has('notice')?'notice':'blocked';
 const label=!ab.length&&!ba.length?'禁通':all.has('supervise')&&all.has('delegate')?'上下级':all.has('supervise')?'监督':all.has('review')?'审核':all.has('delegate')?'委派':all.has('notice')&&!all.has('send')?'通知':ab.length&&ba.length?'双向':'单向';
 const na=room(aId)?.name||aId,nb=room(bId)?.name||bId;
 const fmt=list=>list.length?list.map(k=>relationNames[k]).join('、'):'禁止';
 const title=na+' → '+nb+'：'+fmt(ab)+'\n'+nb+' → '+na+'：'+fmt(ba);
 return {configured:true,kind,forward:ab.length>0,backward:ba.length>0,label,title}
}
function svgEl(tag,attrs={}){
 const node=document.createElementNS('http://www.w3.org/2000/svg',tag);
 for(const [k,v] of Object.entries(attrs))node.setAttribute(k,String(v));
 return node
}
const THEME_WIRE={jade:'#7ca596',blue:'#6d97b8',gold:'#b89452',rose:'#bc7587',violet:'#8f75b5',slate:'#728894'};
const THEME_ACCENT={jade:'#156351',blue:'#2f6c99',gold:'#9e6f20',rose:'#a64d63',violet:'#6f509c',slate:'#455d69'};
let portalGradSeq=0;
function addMarkers(svg){
 const defs=svgEl('defs');
 const tKey=board?.theme||'jade';
 const colors={default:THEME_WIRE[tKey]||THEME_WIRE.jade,supervise:THEME_ACCENT[tKey]||THEME_ACCENT.jade,delegate:'#3f78a6',review:'#b07e2f',send:THEME_WIRE[tKey]||THEME_WIRE.jade,notice:'#8ba39a',blocked:'#c6d2cc'};
 for(const [tk,col] of Object.entries(THEME_ACCENT))colors['t-'+tk]=col;
 for(const [k,color] of Object.entries(colors)){
  const m=svgEl('marker',{id:'arr-'+k,viewBox:'0 0 10 10',refX:8,refY:5,markerWidth:6,markerHeight:6,orient:'auto-start-reverse'});
  m.append(svgEl('path',{d:'M0 1.5 L8.5 5 L0 8.5 Z',fill:color}));
  defs.append(m)
 }
 svg.append(defs)
}
function wire(a,b,preview=false){
 if(!preview&&b.id==='main')[a,b]=[b,a];
 const sign=a.id==='main'||b.y>=a.y?1:-1;
 const y=a.y+sign*46,z=b.y-(preview?0:sign*46),bend=Math.max(44,Math.abs(y-z)*.55)*sign;
 const d='M'+a.x+' '+y+' C'+a.x+' '+(y+bend)+' '+b.x+' '+(z-bend)+' '+b.x+' '+z;
 const meta=preview?{configured:false,kind:'default',forward:false,backward:false,label:'',title:''}:edgeMeta(a.id,b.id);
 const isPortal=!preview&&(a.portal||b.portal);
 let gradId='';
 if(isPortal){
  const curTheme=board?.theme||'jade';
  const tA=a.portal?(a.color||curTheme):curTheme;
  const tB=b.portal?(b.color||curTheme):curTheme;
  const colA=THEME_ACCENT[tA]||THEME_ACCENT.jade;
  const colB=THEME_ACCENT[tB]||THEME_ACCENT.jade;
  gradId='pgrad-'+(++portalGradSeq);
  const defs=$('edges').querySelector('defs');
  if(defs){
   const grad=svgEl('linearGradient',{id:gradId,gradientUnits:'userSpaceOnUse',x1:a.x,y1:y,x2:b.x,y2:z});
   grad.append(
    svgEl('stop',{offset:'0%','stop-color':colA}),
    svgEl('stop',{offset:'48%','stop-color':colA}),
    svgEl('stop',{offset:'52%','stop-color':colB}),
    svgEl('stop',{offset:'100%','stop-color':colB})
   );
   defs.append(grad)
  }
 }
 for(const cls of preview?['wire']:['hit','wire']){
  const wCls=cls==='wire'?(meta.configured?'wire rel-'+meta.kind:'wire')+(isPortal?' portalWire':''):cls;
  const p=svgEl('path',{d,class:wCls});
  if(!preview){p.dataset.from=a.id;p.dataset.to=b.id}
  if(cls==='hit'){
   const title=meta.title||a.name+' ↔ '+b.name+' · 默认连接';
   p.append(Object.assign(svgEl('title'),{textContent:title}));
   p.setAttribute('role','button');p.setAttribute('tabindex','0');p.setAttribute('aria-label',title);
   const edit=()=>{
    editRelation(a,b);
    if($('tools').open){p.classList.add('editing');$('tools').addEventListener('close',()=>p.classList.remove('editing'),{once:true})}
   };
   const actions=[['连接权限',edit],['断开连接',()=>disconnect(a.id,b.id)]];
   p.oncontextmenu=e=>{e.preventDefault();e.stopPropagation();popup(e,actions)};
   p.onkeydown=e=>{
    if(e.key==='Enter'||e.key===' '){
     e.preventDefault();const rect=p.getBoundingClientRect();
     popup({clientX:rect.left+rect.width/2,clientY:rect.top+rect.height/2},actions)
    }
   }
  }else{
   if(isPortal&&gradId)p.style.stroke='url(#'+gradId+')';
   if(meta.configured){
    const curTheme=board?.theme||'jade';
    const endKey=isPortal?'t-'+(b.portal?(b.color||curTheme):curTheme):meta.kind;
    const startKey=isPortal?'t-'+(a.portal?(a.color||curTheme):curTheme):meta.kind;
    if(meta.forward)p.setAttribute('marker-end','url(#arr-'+endKey+')');
    if(meta.backward)p.setAttribute('marker-start','url(#arr-'+startKey+')')
   }
  }
  $('edges').append(p)
 }
 if(!preview){
  const label=meta.label||(isPortal?'跨画布':'默认连接');
  const mx=(a.x+b.x)/2,my=(y+z)/2;
  const w=Math.max(32,label.length*12+12),h=18;
  const g=svgEl('g',{class:'edgeTag rel-'+meta.kind});
  g.append(svgEl('rect',{x:mx-w/2,y:my-h/2,width:w,height:h,rx:9}));
  const t=svgEl('text',{x:mx,y:my+4,'text-anchor':'middle'});t.textContent=label;
  g.append(t);$('edges').append(g)
 }
}
function highlightWires(){
 const current=new Set(selection);
 for(const id of [link,drag?.id,$('nodes').querySelector('.node:hover')?.dataset.id,document.activeElement?.closest('.node')?.dataset.id])if(id)current.add(id);
 for(const path of $('edges').querySelectorAll('.hit')){
  path.classList.toggle('related',current.has(path.dataset.from)||current.has(path.dataset.to))
 }
}
function lines(){
 portalGradSeq=0;
 const svg=$('edges');svg.replaceChildren();addMarkers(svg);
 for(const [a,b] of board.edges)wire(room(a),room(b));
 if(link&&drag?.point)wire(room(link),drag.point,true);
 highlightWires();
 if(typeof paintJobEdges==='function')paintJobEdges()
}
function position(n,r){if(!n)return;n.style.left=r.x+'px';n.style.top=r.y+'px'}
function representative(r){
 return r.group&&board.collapsed?.includes(r.group)?board.rooms.find(v=>v.group===r.group):r
}
function applyCanvasTheme(){
 if(!board||typeof document==='undefined'||!document.body)return;
 const t=board.theme||'jade';
 if(document.body.dataset)document.body.dataset.theme=t;
 if(canvas?.style){
  if(board.bg)canvas.style.backgroundColor=board.bg;
  else canvas.style.backgroundColor=''
 }
}
function endSelection(){selection.clear();draw()}
function selectionBar(){
 const bar=$('selectionBar');
 const batch=board.rooms.filter(v=>selection.has(v.id)&&v.id!=='main'&&!v.portal);
 bar.hidden=canvas.hidden||batch.length<2;
 bar.replaceChildren();
 if(batch.length<2)return;
 const edit=button('批量自动策略',()=>properties(batch[0],batch),'primary');
 edit.disabled=batch.length<2;
 bar.append(el('span','已选 '+batch.length+' 人'),edit,button('删除所选',removeMany,'danger'),button('退出多选',endSelection))
}
function historyButtons(){
 $('undo').disabled=!undo.length;$('redo').disabled=!redo.length
}
function draw(){
 historyButtons();applyCanvasTheme();
 drawAreas();
 $('nodes').replaceChildren();
 for(const r of board.rooms){
  if(representative(r)!==r)continue;
  const main=r.id==='main',portal=!!r.portal,n=el('div','','node'+(main?' main':'')+(portal?' portal':'')+(link===r.id?' active':''));
  n.dataset.id=r.id;if(main)n.id="main";n.classList.toggle('selected',selection.has(r.id));n.dataset.color=r.color;n.tabIndex=0;n.setAttribute('role','button');position(n,r);
  const box=el('div','','nodeHead'),p=profile(r.profile);
  const grouped=r.group&&board.collapsed?.includes(r.group);
  box.append(el('strong',grouped?r.group+' / '+r.name:r.name),el('span','','badge'));
  if(!main){
   const missing=!portal&&!p,config=portal?'跨画布外交官':p?p.name:r.profile?'配置已失效':'未配置';
   const details=[r.paused&&'已暂停',!grouped&&r.group,config,p&&!portal&&(r.mode==='native'?'原生':r.mode==='chat'?'对话':r.agent?'受控':'')].filter(Boolean);
   const info=el('small',missing?config:details.join(' · '),missing?'nodeMissing':'nodeInfo');
   info.title=details.join(' · ');box.append(info)
  }
  const more=button('•••',e=>context(r,e),'more');more.title='员工菜单';more.setAttribute('aria-label',r.name+'的菜单');
  const icon=el('span',portal?'⇄':Array.from(r.name)[0],'icon');if(main)icon.replaceChildren(document.querySelector('.brand svg').cloneNode(true));
  n.append(icon,box,more,el('span','','port top'),el('span','','port bottom'));
  n.oncontextmenu=e=>{e.preventDefault();e.stopPropagation();context(r,e)};
  n.onkeydown=e=>{
   if(e.target!==n)return;
   if(e.key==='Enter'||e.key===' '){e.preventDefault();activate(r.id)}
  };
  n.onpointerenter=n.onpointerleave=highlightWires;
  n.addEventListener('focusin',highlightWires);n.addEventListener('focusout',highlightWires);
  decorateMounts(n,r);$('nodes').append(n)
 }
 selectionBar();lines();paintJobs()
}
function create(at){
 if(locked())return;
 let i=1,name;do{name='员工 '+String(i++).padStart(2,'0')}while(board.rooms.some(r=>r.name===name));
 const pos=at||boardPoint(((canvas.clientWidth||viewWidth)/2-ox)/scale,((canvas.clientHeight||viewHeight)/2-oy)/scale);
 while(board.rooms.some(r=>Math.abs(r.x-pos.x)<244&&Math.abs(r.y-pos.y)<112))pos.y+=142;
 const id=uid();
 return commit(b=>b.rooms.push({...pos,id,name,profile:'',memory:'',color:'jade',agent:false,delegate:true})).then(ok=>{
  if(ok){fit();if(canvas.hidden)window.RehearsalOffice?.onBoardChanged?.()}
 })
}
function connect(a,b){
 link='';if(a===b||neighbors(a).some(r=>r.id===b)){draw();notify('请选择一名尚未连接的员工');return}
 commit(g=>g.edges.push([a,b]))
}
function disconnect(a,b){commit(g=>g.edges=g.edges.filter(e=>!(e.includes(a)&&e.includes(b))))}
function pruneRelations(g){
 const ids=new Set(g.rooms.map(r=>r.id)),edges=new Set();
 for(const [a,b] of g.edges)if(ids.has(a)&&ids.has(b)){edges.add(a+':'+b);edges.add(b+':'+a)}
 if(g.relations)g.relations=g.relations.filter(r=>edges.has(r.source+':'+r.target));
 for(const r of g.rooms){
  const parent=r.parent_id||r.parent_room;
  if(parent&&!edges.has(parent+':'+r.id)){delete r.parent_id;delete r.parent_room}
  if(r.overrides)for(const id of Object.keys(r.overrides))if(!edges.has(id+':'+r.id))delete r.overrides[id]
 }
}
const relationNames={send:'普通通信',delegate:'委派任务',notice:'仅通知',review:'请求审核',supervise:'监督管理'};
function relationActions(g,source,target){
 const rows=(g.relations||[]).filter(r=>(r.source===source&&r.target===target)||(r.source===target&&r.target===source));
 if(rows.length)return rows.find(r=>r.source===source)?.actions||[];
 return target==='main'?['send','notice']:['send','delegate','notice']
}
function relationAllowed(source,target,action){
 const a=room(source),b=room(target);
 if(!a||!b||a===b||!Object.hasOwn(relationNames,action)||!board.edges.some(e=>e.includes(source)&&e.includes(target)))return false;
 if(source==='main'&&action!=='supervise')return true;
 if(target==='main'?!['send','notice'].includes(action):b.accept===false)return false;
 if(action==='delegate'&&!a.delegate)return false;
 return relationActions(board,source,target).includes(action)
}
function editRelation(a,b){
 if(locked())return;
 const body=dialog('连接权限'),directions=[];
 for(const [from,to] of [[a,b],[b,a]]){
  const source=from.id,target=to.id,actions=relationActions(board,source,target);
  const row=el('div','','folderItem'),checks=new Map();directions.push({source,target,checks});
  row.append(el('b',from.name+' → '+to.name));
  const fields=el('div','','bar');fields.style.flexWrap='wrap';
  for(const [key,name] of Object.entries(relationNames)){
   if(target==='main'&&!['send','notice'].includes(key))continue;
   const fixed=source==='main'&&key!=='supervise';
   const label=el('label',''),box=el('input','');box.type='checkbox';box.checked=fixed||actions.includes(key);box.disabled=fixed;
   checks.set(key,box);label.append(box,name);fields.append(label)
  }
  row.append(fields);
  if(source!=='main'&&target!=='main'&&to.accept===false)row.append(el('div',to.name+' 已关闭接收','danger'));
  if(source!=='main'&&target!=='main'&&!from.delegate)row.append(el('div',from.name+' 未开启自主委托','danger'));
  body.append(row)
 }
 async function save(reset){
  if(await commit(g=>{
   g.relations=(g.relations||[]).filter(r=>!(r.source===a.id&&r.target===b.id||r.source===b.id&&r.target===a.id));
   if(!reset)for(const {source,target,checks} of directions){
    const actions=[...checks].filter(([,box])=>box.checked).map(([key])=>key);
    g.relations.push({source,target,actions})
   }
  }))$('tools').close()
 }
 const bar=el('div','','bar');bar.append(button('恢复员工默认权限',()=>save(true)),button('保存连接权限',()=>save(false),'primary'));body.append(bar)
}
function activate(id){
 if(link){connect(link,id);return}
 const st=typeof getRoomLiveState==='function'?getRoomLiveState(id):null;
 if(id!=='main'&&st&&st.kind&&st.kind!=='idle'&&typeof openInspector==='function'){openInspector(id);return}
 const r=room(id);
 if(id!=='main'&&!r.portal&&!usable(r)){properties(r);return}
 if(id!=='main'&&usable(r)&&relationAllowed('main',id,'send')){
  openPanel('main');windows.get('main').applyDraft({target:id});return
 }
 if(id==='main'||room(id)?.portal||neighbors(id).some(r=>r.id!=='main'))openPanel(id);
 else properties(room(id))
}
canvas.ondragover=e=>{if(e.dataTransfer.types.includes('Files'))e.preventDefault()};
canvas.ondrop=async e=>{
 e.preventDefault();const target=e.target.closest('.node')?.dataset.id,list=[...e.dataTransfer.files];
 if(!target||!list.length||locked())return;
 if(target!=='main'&&(!usable(room(target))||room(target).portal)){notify('接收方不可用');return}
 let dest=target;
 if(target!=='main'&&!relationAllowed('main',target,'send')){
  const current=canvasId,revision=board.revision;
  const manager=neighbors('main').find(r=>usable(r)&&relationAllowed(r.id,target,'delegate'));
  if(!manager){notify('没有可转交的主管');return}
  if(!await uiConfirm('经 '+manager.name+' 转交给 '+room(target).name+'？',{title:'转交任务附件'}))return;
  if(current!==canvasId||revision!==board.revision||locked()){notify('画布已变化，请重新拖入');return}
  dest=manager.id
 }
 openPanel('main');
 await windows.get('main').addFiles(list,dest!==target?{via:dest,to:target}:null,dest==='main'?'':dest)
};
canvas.onpointerdown=e=>{
 if(!board||drag||areaDrag||e.button!==0||e.target.closest('button,#inspector'))return;
 const node=e.target.closest('.node'),id=node?.dataset.id;
 if(id&&locked())return;
 if(e.shiftKey){
  if(id){if(selection.has(id))selection.delete(id);else selection.add(id);draw();return}
  const box=el('div','','marquee');canvas.append(box);
  drag={box,x:e.clientX,y:e.clientY};canvas.setPointerCapture(e.pointerId);return
 }
 if(id&&room(id).group&&board.collapsed?.includes(room(id).group)){selection.clear();for(const v of board.rooms)if(v.group===room(id).group)selection.add(v.id)}
 if(id&&!selection.has(id)){selection.clear();for(const v of document.querySelectorAll('.selected'))v.classList.remove('selected');selectionBar();highlightWires()}
 if(!id&&link){link='';draw();return}
 const r=id&&room(id);
 drag={group:board.rooms.filter(v=>selection.has(v.id)).map(v=>({...v})),id,x:e.clientX,y:e.clientY,ox,oy,rx:r?.x,ry:r?.y,edge:e.target.closest('.hit'),port:e.target.classList.contains('port')};
 if(drag.port){link=id;draw()}
 canvas.setPointerCapture(e.pointerId)
};
canvas.onpointermove=e=>{
 if(!drag)return;
 const dx=e.clientX-drag.x,dy=e.clientY-drag.y;
 if(!drag.moved&&Math.hypot(dx,dy)<4)return;
 drag.moved=true;
 if(drag.box){Object.assign(drag.box.style,{left:Math.min(e.clientX,drag.x)+'px',top:Math.min(e.clientY,drag.y)-canvas.offsetTop+'px',width:Math.abs(dx)+'px',height:Math.abs(dy)+'px'});return}
 if(drag.port){drag.point=point(e);lines();return}
 if(!drag.id){ox=drag.ox+dx;oy=drag.oy+dy;view();return}
 const r=room(drag.id),delta=boardPoint(dx/scale,dy/scale);r.x=drag.rx+delta.x;r.y=drag.ry+delta.y;
 for(const v of drag.group){
  const other=room(v.id);other.x=v.x+r.x-drag.rx;other.y=v.y+r.y-drag.ry;
  position($('nodes').querySelector('[data-id="'+v.id+'"]'),other)
 }
 position($('nodes').querySelector('[data-id="'+r.id+'"]'),r);lines();previewMounts()
};
function finish(e,cancel=false){
 if(!drag)return;const d=drag;drag=null;
 if(d.box){
  const b=d.box.getBoundingClientRect();selection.clear();
  for(const node of document.querySelectorAll('.node')){
   const r=node.getBoundingClientRect();if(r.left<b.right&&r.right>b.left&&r.top<b.bottom&&r.bottom>b.top)selection.add(node.dataset.id)
  }
  d.box.remove();draw();return
 }
 if(!d.id){if(d.edge&&!cancel&&!d.moved)d.edge.oncontextmenu(e);return}
 const r=room(d.id),x=r.x,y=r.y;r.x=d.rx;r.y=d.ry;
 for(const v of d.group)Object.assign(room(v.id),{x:v.x,y:v.y});
 if(cancel){link='';draw();return}
 if(d.port){
  const dest=document.elementFromPoint(e.clientX,e.clientY)?.closest('.node');
  if(d.moved&&dest)connect(d.id,dest.dataset.id);
  else{if(d.moved)link='';else notify('点击另一名员工完成连接');draw()}
 }else if(d.moved)commit(g=>{
  const snap=v=>board.snap?Math.round(v/22)*22:v;
  for(const v of g.rooms)if(v.id===d.id||selection.has(v.id)){v.x+=snap(x)-d.rx;v.y+=snap(y)-d.ry}
 });
 else activate(d.id)
}
canvas.onpointerup=e=>finish(e);canvas.onpointercancel=e=>finish(e,true);
// 指针捕获会把子元素的双击重定向到画布；两次按下都必须来自空白区域。
const nonBlank='.node,.hit,#inspector,.zoneHead,.grip,button';
let lastBlank=false,doubleBlank=false;
canvas.addEventListener('pointerdown',e=>{
 if(e.button!==0)return;
 const blank=!drawing&&!areaDrag&&!e.shiftKey&&!e.target.closest(nonBlank);
 doubleBlank=blank&&lastBlank;lastBlank=blank
},true);
canvas.ondblclick=e=>{if(doubleBlank&&!drawing&&!areaDrag&&!e.target.closest(nonBlank))create(point(e))};
canvas.oncontextmenu=e=>{
 if(e.target.closest('#inspector'))return;
 e.preventDefault();popup(e,[['在这里新建员工',()=>create(point(e))],['适应画布',fit]])
};
function place(node,x,y){
 node.style.left=clamp(x,0,innerWidth-node.offsetWidth)+'px';node.style.top=clamp(y,0,innerHeight-node.offsetHeight)+'px'
}
function popup(e,items){
 menu.replaceChildren();
 for(const [label,action,cls] of items)menu.append(label?button(label,()=>{menu.hidden=true;return action()},cls):el('hr',''));
 menu.hidden=false;place(menu,e.clientX,e.clientY);
 menu.querySelector('button')?.focus({preventScroll:true})
}
document.addEventListener('pointerdown',e=>{if(!menu.contains(e.target))menu.hidden=true});
function context(r,e){
 if(locked())return;
 if(!e.clientX&&!e.clientY&&e.currentTarget){
  const rect=e.currentTarget.getBoundingClientRect();e={clientX:rect.right,clientY:rect.bottom}
 }
 link='';draw();
 const items=[[r.id==='main'?'打开消息窗':'查看员工对话',()=>openPanel(r.id)],['运行记录',()=>activity(r)],['连接员工',()=>{
  link=r.id;draw();$('nodes').querySelector('.active')?.focus({preventScroll:true});notify('选择另一名员工完成连接')
 }]];
 if(r.portal)items.unshift(['前往对方画布',()=>switchTo(r.portal)],['管理跨画布连接',()=>canvasPage('links')]);
 if(r.id!=='main'&&!r.portal){
  const remove=async()=>{
   if(await uiConfirm('删除“'+r.name+'”及连线？历史仍会保留。',{title:'删除员工',ok:'删除',danger:true}))commit(g=>{g.rooms=g.rooms.filter(v=>v.id!==r.id);g.edges=g.edges.filter(v=>!v.includes(r.id))})
  };
  items.push([r.paused?'恢复运行':'暂停员工',()=>commit(g=>g.rooms.find(v=>v.id===r.id).paused=!r.paused)],
   ['员工属性',()=>properties(r)],['更多 ›',()=>popup(e,[['复制员工',()=>duplicate(r)],['删除员工',remove,'danger']])])
 }
 popup(e,items)
}

function bindings(value){
 $('binding').replaceChildren(new Option('未配置',''),...profiles().map(p=>new Option(p.name,p.id)));
 $('binding').value=profile(value)?value:'';
 if($('backup')){
  const cur=$('backup').value;
  $('backup').replaceChildren(new Option('不使用',''),...profiles().map(p=>new Option(p.name,p.id)));
  $('backup').value=profile(cur)?cur:''
 }
}
let batchRooms=null;
function properties(r,rows=[r]){
 batchRooms=rows.length>1?new Set(rows.map(v=>v.id)):null;
 editing=batchRooms?'':r.id;
 editRoomAuto(rows);
 if(batchRooms){$('room').showModal();return}
 $('roomName').value=r.name;bindings(r.profile);
 $('resumeEmployee').parentElement.hidden=!r.paused;$('resumeEmployee').checked=false;
 $('memory').value=r.memory;$('color').value=r.color;
 roomSettings(r);
 $('room').showModal()
}
$('roomForm').onsubmit=async e=>{
 e.preventDefault();
 const id=editing,ids=batchRooms,editor=roomAutoEditor;
 if(!editor.valid())return;
 if(ids){
  if(await commit(g=>{for(const r of g.rooms)if(ids.has(r.id))editor.apply(r)})){ $('room').close() }
  return
 }
 if(editor.notesBusy)return notify('请等待记忆操作完成');
 const changes={name:$('roomName').value.trim(),profile:$('binding').value,memory:$('memory').value.trim(),color:$('color').value};
 const notes=editor.memoryChanges(),canvas=canvasId;
 if(notes&&editor.needsReload){revealRoomField($('reloadNotes'));$('reloadNotes').focus();return notify('请先重新加载记忆')}
 const attrs=roomValues({...room(id),...changes});
 if(attrs.paused&&$('resumeEmployee').checked)attrs.paused=false;
 $('roomForm').inert=true;
 try{
  if(editor.savedRevision!==board.revision||editor.savedAttrs!==JSON.stringify(attrs)){
   if(!await commit(g=>{g.rooms[g.rooms.findIndex(r=>r.id===id)]=attrs}))return;
   editor.savedRevision=board.revision;editor.savedAttrs=JSON.stringify(attrs)
  }
  if(notes)await api('notes',{canvas,target:id,set:true,...notes});
  if(roomAutoEditor===editor)$('room').close()
 }catch(err){
  if(roomAutoEditor!==editor)return;
  editor.needsReload=true;editor.notesFailed('记忆未保存，请重新加载');revealRoomField($('reloadNotes'));
  notify('属性已保存，记忆未保存：'+err.message)
 }
 finally{if(roomAutoEditor===editor)$('roomForm').inert=false}
};
document.querySelectorAll('[data-close]').forEach(b=>b.onclick=()=>b.closest('dialog').close());
// 仅在图片进入可视区时请求；工作区图片沿用原有目录权限和画布版本。
function pictureButton(name,fetchImage,open){
 const canvas=canvasId,revision=board.revision;
 const valid=()=>canvas===canvasId&&revision===board.revision&&b.isConnected;
 const b=button(name,async()=>{
  if(!valid())return;
  if(open)return open();
  const file=await fetchImage(false);
  if(valid())openAttachment({...file,name})
 },'fileChip chatPicture');
 b.title=name;b.setAttribute('aria-label',name);
 async function show(){
  if(!valid())return;
  try{
   const file=await fetchImage(true);
   if(!valid()||!file||!['image/png','image/jpeg','image/webp'].includes(file.type))return;
   const img=el('img','');img.alt=name;img.decoding='async';
   img.onerror=()=>{b.textContent=name};
   const feed=b.closest('article')?.parentElement;
   if(feed&&feed.scrollHeight-feed.clientHeight-feed.scrollTop<48){
    const top=feed.scrollTop;
    img.onload=()=>{if(valid()&&feed.scrollTop>=top)feed.scrollTop=feed.scrollHeight}
   }
   img.src='data:'+file.type+';base64,'+file.data;
   b.replaceChildren(img)
  }catch{b.title=name+' · 预览不可用'}
 }
 const observer=new IntersectionObserver(items=>{
  if(!b.isConnected||items.some(x=>x.isIntersecting)){
   observer.disconnect();if(b.isConnected)show()
  }
 });
 observer.observe(b);
 return b
}
function entries(container,rows,opts={}){
 const previous=container.scrollTop,follow=container.scrollHeight-container.clientHeight-previous<48;
 const expanded=new Set(Array.from(container.querySelectorAll('.resultCard[open]'),d=>d.dataset.key));
 container.replaceChildren();
 const viewer=opts.viewer||'',chat=!!opts.chat;
 for(const t of rows){
  const solo=opts.peer&&(!t.source||t.source===viewer||t.source===opts.peer)&&(!t.target||t.target===viewer||t.target===opts.peer);
  const label=text=>[!solo&&t.name,text].filter(Boolean).join(' · ');
  const userIsMe=viewer?(!t.source||t.source===viewer):true;
  if(userIsMe){
   const user=el('article','','me');rich(user,t.user,t.target);user.title=t.sender||'';container.append(user)
  }else{
   const user=el('article','','peer');user.title=t.sender||'';
   if(!solo)user.append(el('b',t.sender||t.source||'对方'));
   rich(user,t.user,t.source);container.append(user)
  }
  const bubble=container.lastElementChild;
  for(const file of t.localPictures||[])bubble.append(pictureButton(file.name,()=>file,()=>openAttachment(file)));
  for(const pic of t.pictures||[]){
   if(pic.image)bubble.append(pictureButton(pic.name,small=>api('chat_image',{chat:pic.chat,image:pic.image,small})));
   else bubble.append(el('span',pic.name+' · 图片不可用','fileChip'))
  }
  if(!t.pictures&&t.document){
   for(const name of t.attachments||[])if(t.document.includes('[图片：'+name+']'))bubble.append(el('span',name+' · 原图未保存','fileChip'))
  }
  if(t.communication?.status&&typeof receiptBadge==='function'){
   const receipt=receiptBadge(t.communication);
   if(!chat)container.lastElementChild.append(receipt);
   else if(userIsMe&&!t.answer&&!t.approval&&!t.error&&!t.result&&['delivered','read','executed'].includes(t.communication.status)){
    receipt.setAttribute('aria-label',receipt.textContent);receipt.className='chatReceipt';
    receipt.textContent=t.communication.status==='delivered'?'✓':'✓✓';
    container.lastElementChild.append(receipt)
   }
  }
  if(t.document&&t.attachments?.length){
   const docs=t.document.split(/\n(?=附件 [^\n]+（仅作资料）\n|\[图片：)/);
   for(const part of docs){
    const match=part.match(/^附件 (.+)（仅作资料）\n/i);
    if(match&&t.attachments.includes(match[1]))container.append(button(match[1]+' ↗',()=>openReader(match[1],part.slice(match[0].length)),'readDoc attachedDoc'))
   }
  }
  const job=opts.activeJobs?.get(t.task_id);
  const replyIsMe=!!viewer&&!!t.target&&t.target===viewer;
  const inline=chat&&!t.answer&&!t.error&&!t.approval&&typeof t.result==='string'&&t.result.length>0;
  if(inline||t.answer){
   const answer=t.answer||t.result;
   const cls=replyIsMe?(t.confirmation?'me confirm':'me'):(t.confirmation?'confirm':'peer');
   const a=el('article','',cls),head=el('b',label(t.confirmation?'待确认':chat?'':t.status));a.dataset.quote=answer;
   if(answer.length>200||/(^|\n)(#{1,6} |\x60{3}|\|)|\*\*/.test(answer)){
    head.append(button('新窗口阅读',()=>openReader(label('回复'),answer),'readDoc'))
   }
   if(head.textContent)a.append(head);
   rich(a,answer,t.target);container.append(a)
  }else if(t.approval){
   const a=el('article','',replyIsMe?'me confirm':'confirm');a.append(el('b',label('等待授权')));rich(a,t.approval);container.append(a)
  }else if(t.error||t.stop_report){
   const a=el('article','',replyIsMe?'me confirm':'confirm');
   const title=label(chat?'':t.status||'失败');if(title)a.append(el('b',title));
   if(t.stop_report)a.append(el('div',t.stop_report));
   if(t.error)rich(a,t.error);container.append(a)
  }else if(!job&&!t.result&&t.inFlight){
   container.append(el('div',label(t.preview||(chat?'发送中':t.status||'处理中')),replyIsMe?'planMeta rightNote':'planMeta'))
  }
  if(job&&opts.onJob)opts.onJob(job,t);
  else if(job){
   const label=job.done?'处理任务 · '+TaskCenter.status(job):TaskCenter.progress(job,jobs);
   container.append(button(t.name+' · '+label+' ›',()=>taskDetail(job.id),'readDoc'))
  }
  if(!inline&&t.result&&(!chat||t.result.trim()!==t.answer?.trim())){
   const d=el('details','','resultCard'+(replyIsMe?' meResult':''));
   const summary=el('summary',''),title=el('span',label('工作成果'));
   const read=button('新窗口阅读 ↗',e=>{e.preventDefault();openReader(title.textContent,t.result)},'readDoc');
   summary.append(title,read);d.dataset.key=[t.task_id,t.timestamp,t.source,t.target].join('/');
   d.open=expanded.has(d.dataset.key);d.append(summary);rich(d,t.result,t.target);container.append(d)
  }
  if(t.pending&&(container.id==='log'||opts.showPending))container.append(el('small','已接收 · 待下次调用读取',replyIsMe?'rightNote':''))
 }
 container.scrollTop=follow?container.scrollHeight:previous
}
let archiveRows=[],archiveSelected='',archiveRequest=0;
$('archiveSearch').oninput=filterArchive;
function filterArchive(){
 const q=$('archiveSearch').value.trim().toLowerCase();let matches=0;
 for(const row of $('archiveItems').children){
  row.hidden=!row.dataset.key.includes(q);if(!row.hidden)matches++
 }
 $('archiveEmpty').hidden=matches>0;
 $('archiveEmpty').textContent=archiveRows.length?'没有匹配的会话':'暂无历史会话'
}
async function removeArchive(id){
 if(busy||!await uiConfirm('将删除所选本地会话及其上下文。任务与独立成果仍会保留。',{title:'删除历史会话',ok:'删除',danger:true}))return;
 try{
  await api('delete',{id});
  archiveRequest++;archiveRows=archiveRows.filter(r=>r.id!==id);
  if(archiveSelected===id){archiveSelected='';$('log').textContent=archiveRows.length?'请选择历史会话':'还没有会话'}
  renderArchiveList();$('archiveSearch').focus({preventScroll:true});
  for(const w of windows.values())w.history();
  notify('已删除本地历史')
 }catch(e){notify(e.message)}
}
function renderArchiveList(){
 const list=$('archiveItems'),scroll=$('threads').scrollTop;list.replaceChildren();
 for(const row of archiveRows){
  const wrap=el('div','','archiveRow'+(archiveSelected===row.id?' chosen':''));
  wrap.dataset.id=row.id;
  const roomLabel=row.room||clients[row.provider]||row.provider;
  const titleText=(row.title||'无标题')+(typeof row.count==='number'?'（'+row.count+'）':'');
  wrap.dataset.key=(roomLabel+' '+(row.title||'')).toLowerCase();
  const openBtn=button('',()=>selectArchive(row),'archiveOpen');
  openBtn.append(el('strong',roomLabel),el('small',titleText));
  const delBtn=button('×',e=>{e.stopPropagation();return removeArchive(row.id)},'archiveDel');
  delBtn.title='直接删除';delBtn.setAttribute('aria-label','删除');
  wrap.append(openBtn,delBtn);list.append(wrap)
 }
 filterArchive();$('threads').scrollTop=scroll
}
async function selectArchive(row){
 archiveSelected=row.id;
 for(const item of $('threads').querySelectorAll('.archiveRow')){
  item.classList.toggle('chosen',item.dataset.id===row.id)
 }
 try{
  const c=await api('get',{id:row.id});if(archiveSelected!==row.id)return;
  const head=el('div','','archiveHead bar');
  const roomLabel=row.room||clients[row.provider]||row.provider;
  const info=el('div','');info.append(el('b',roomLabel),el('small','　'+(clients[row.provider]||row.provider)+' · '+c.history.length+' 条记录'));
  head.append(info,button('删除此记录',()=>removeArchive(row.id),'danger'));
  const body=el('div','');
  entries(body,c.history.map(t=>({...t,name:roomLabel})),{showPending:true});
  $('log').replaceChildren(head,body)
 }catch(e){notify(e.message)}
}
const historyEpochs=new Map();
function syncHistoryEpoch(canvas,epoch,partial=false){
 if(canvas!==canvasId||!epoch||epoch<=(historyEpochs.get(canvas)||0))return;
 historyEpochs.set(canvas,epoch);
 if(partial){
  for(const w of windows.values())if(!w.node.hidden)w.history();
  if($('records').open)openArchive(true);
  return
 }
 archiveRequest++;archiveRows=[];archiveSelected='';$('log').textContent='还没有会话';renderArchiveList();
 for(const w of windows.values())w.clearLocalHistory();
}
async function openArchive(refresh=false){
 const request=++archiveRequest,d=$('records'),page=$('tools').open?$('toolBody').firstElementChild:null;
 try{
  const {rows}=await api('list');
  if(request!==archiveRequest||(refresh?!d.open:page&&!currentPage(page)))return;
  archiveRows=rows;
  if(!refresh||!rows.some(r=>r.id===archiveSelected)){
   archiveSelected='';$('log').textContent=rows.length?'请选择历史会话':'还没有会话'
  }
  renderArchiveList();
  if(!d.open){
   $('backTasks').onclick=()=>{d.close();$('tasks').click()};
   $('tools').close();d.showModal();$('archiveSearch').focus()
  }
 }catch(e){if(request===archiveRequest)notify(e.message)}
};
