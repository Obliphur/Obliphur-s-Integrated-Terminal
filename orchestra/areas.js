'use strict';
const palette={jade:['松绿','#329974'],blue:['湖蓝','#4484d6'],gold:['杏黄','#ca8a26'],rose:['蔷薇','#d46281'],violet:['紫藤','#9569cb'],cyan:['青碧','#269baa']};
let drawing=false,areaDrag=null,areaDraft=null,areaModelState=null;
const zones=()=>board?.areas||[];
const inside=(a,r)=>r.x>=a.x&&r.x<=a.x+a.w&&r.y>=a.y&&r.y<=a.y+a.h;
const zoneRooms=a=>board.rooms.filter(r=>r.id!=='main'&&inside(a,r));
const memberZones=r=>zones().filter(a=>inside(a,r));
// 与 areas.effective 对齐；路径原文不折叠，宁可多确认一次也不漏掉目录变化。
function fileAccess(graph,r){
 const denied={level:0,folders:[]};
 if(!r||r.id==='main'||r.portal||r.deny_files||(r.mode||'controlled')!=='controlled')return denied;
 const groups=(graph.areas||[]).filter(a=>inside(a,r));
 const inherited=groups.length?Math.min(...groups.map(a=>a.level??1)):0;
 const level=r.level||(r.agent?1:inherited);
 const folders=!graph.areas&&r.workspace&&r.level>0?[r.workspace]:groups.flatMap(a=>a.folders);
 if(!level||(!folders.length&&!groups.length&&level!==5))return denied;
 return {level,folders:[...new Set(folders)].sort()}
}
function accessChanges(before,after){
 const prior=new Map(before.rooms.map(r=>[r.id,r])),changes=[];
 for(const r of after.rooms){
  const old=fileAccess(before,prior.get(r.id)),next=fileAccess(after,r);
  if(JSON.stringify(old)!==JSON.stringify(next))changes.push({name:r.name,old,next})
 }
 return changes
}
const accessNames=['禁用文件访问','只读工作区','确认后写入工作区','确认后运行自检','可申请额外权限','全机读写及运行程序（高风险操作仍可能需要确认）'];
function confirmAccess(changes){
 // 独立模态框保留所有差异，避免原生 confirm 截断长路径或多名员工。
 const d=el('dialog','','wide');d.append(el('h2','确认文件授权变更'));
 for(const {name,old,next} of changes){
  const item=el('div','','folderItem');item.append(el('b',name+' · '+accessNames[old.level]+' → '+accessNames[next.level]));
  if(next.level===5)item.append(el('div','可读写工作区内外的文件，并以当前系统用户身份运行程序。高风险操作仍可能需要确认。','danger'));
  for(const [label,scope] of [['原目录',old],['新目录',next]])if(scope.folders.length){
   item.append(el('div',label));for(const path of scope.folders)item.append(el('div',path))
  }
  d.append(item)
 }
 const bar=el('div','','bar');
 bar.append(button('取消',()=>d.close()),button('确认变更',()=>d.close('apply'),'primary'));
 d.append(bar);document.body.append(d);
 return new Promise(resolve=>{
  d.onclose=()=>{d.remove();resolve(d.returnValue==='apply')};d.showModal()
 })
}
function decorateMounts(n,r,areas=memberZones(r)){
 if(r.id==='main')return;
 n.querySelector('.mounts')?.remove();
 if(!areas.length)return;
 const chips=el('span','','mounts');chips.title=areas.map(a=>a.name+' · '+a.folders.length+' 个目录').join('\n');
 for(const a of areas.slice(0,6)){const chip=el('i','');chip.style.backgroundColor=palette[a.color][1];chips.append(chip)}
 if(areas.length>6)chips.append(el('small','+'+(areas.length-6)));
 n.append(chips)
}
function previewMounts(){
 const all=zones().map(a=>a.id===areaDrag?.next?.id?areaDrag.next:a);
 for(const n of $('nodes').children){const r=room(n.dataset.id);decorateMounts(n,r,all.filter(a=>inside(a,r)))}
}
function roomMounts(r){
 const out=$('roomMounts');out.replaceChildren();
 const groups=memberZones(r);
 if(!groups.length)out.append(el('div',!board.areas&&r.workspace?'旧目录 · '+r.workspace:'未处于工作区'));
 for(const a of groups){
  const item=el('div','','folderItem');item.style.borderColor=palette[a.color][1];
  item.append(el('b',a.name+' · '+accessNames[a.level??1]),el('div',a.folders.join('\n')||'未绑定目录'));out.append(item)
 }
}
function box(n,a){
 Object.assign(n.style,{left:a.x+'px',top:a.y+'px',width:a.w+'px',height:a.h+'px'});
 n.style.setProperty('--tone',palette[a.color][1])
}
function drawAreas(){
 $('areas').replaceChildren();
 if(!zones().length)return;
 // 按画布坐标避开卡片、端口和已放好的标题，不移动工作区或员工（坐标决定目录权限）。
 const occupied=board.rooms.filter(r=>representative(r)===r).map(r=>({left:r.x-112,right:r.x+112,top:r.y-60,bottom:r.y+60}));
 const width=290,height=42; // 标题首行含触屏按钮，不依赖缩放和悬停状态。
 for(const a of zones()){
  const n=el('section','','zone');n.dataset.zone=a.id;box(n,a);
  const head=el('div','','zoneHead'),name=el('b',a.name),more=button('•••',()=>editArea(a));
  const details=el('span',zoneRooms(a).length+' 人 · '+a.folders.length+' 个目录');
  name.title=a.name;more.setAttribute('aria-label','管理工作区：'+a.name);head.tabIndex=0;
  head.onkeydown=e=>{if(e.target===head&&(e.key==='Enter'||e.key===' ')){e.preventDefault();editArea(a)}};
  head.append(name);
  if(a.folders.length)head.append(button('文件',()=>openWorkspace(a.id)));
  head.append(more,details);
  const left=a.x+12,right=left+width;
  let top=a.y+10;
  for(const obstacle of occupied.filter(b=>b.left<right&&b.right>left).sort((a,b)=>a.top-b.top)){
   if(top+height<=obstacle.top)break;
   top=Math.max(top,obstacle.bottom+4)
  }
  if(top+height>a.y+a.h-(right>a.x+a.w-27?27:6))top=a.y+10;
  head.style.top=(top-a.y-2)+'px';
  occupied.push({left,right,top,bottom:top+height});
  n.append(head,el('div','','grip'));n.querySelector('.grip').title='拖动调整尺寸';
  n.oncontextmenu=e=>{e.stopPropagation();e.preventDefault();editArea(a)};
  $('areas').append(n)
 }
}
function freshArea(){
 let i=1;while(zones().some(a=>a.name==='工作区 '+i))i++;
 const colors=Object.keys(palette);
 const color=colors.find(k=>!zones().some(a=>a.color===k))||colors[zones().length%colors.length];
 return {id:uid(),name:'工作区 '+i,color,folders:[],level:1,x:0,y:0,w:0,h:0}
}
function setDrawing(on){
 $('newMenu').textContent=on?'绘制中 ▾':'＋ 新建 ▾';
 drawing=on;canvas.classList.toggle('drawing',on);
 $('guide').classList.toggle('drawing',on)
}
function endAreaDraw(){areaDrag=null;setDrawing(false);drawAreas();previewMounts()}
function toggleDrawing(){if(!locked()){link='';setDrawing(!drawing)}};
canvas.addEventListener('pointerdown',e=>{
 if(e.button!==0||!board||drag||areaDrag||e.target.closest('#inspector'))return;
 const handle=e.target.closest('.zoneHead,.grip');
 if(!drawing&&(!handle||e.target.closest('button')))return;
 e.stopImmediatePropagation();e.preventDefault();
 if(locked())return;
 const node=drawing?el('section','','zone ghost'):handle.closest('.zone');
 const a=drawing?freshArea():zones().find(v=>v.id===node.dataset.zone);
 areaDrag={start:point(e),original:a,next:{...a},node,resize:handle?.classList.contains('grip')};
 if(drawing)$('areas').append(node);
 canvas.setPointerCapture(e.pointerId)
},true);
canvas.addEventListener('pointermove',e=>{
 if(!areaDrag)return;
 e.stopImmediatePropagation();
 const {start,original:a,next:b,node,resize}=areaDrag,p=point(e),dx=p.x-start.x,dy=p.y-start.y;
 if(drawing)Object.assign(b,{x:Math.min(start.x,p.x),y:Math.min(start.y,p.y),w:Math.abs(dx),h:Math.abs(dy)});
 else if(resize)Object.assign(b,{w:Math.max(120,a.w+dx),h:Math.max(80,a.h+dy)});
 else Object.assign(b,{x:a.x+dx,y:a.y+dy});
 box(node,b);previewMounts()
},true);
canvas.addEventListener('pointerup',e=>{
 if(!areaDrag)return;
 e.stopImmediatePropagation();
 const {original,next,node}=areaDrag;areaDrag=null;
 if(drawing){
  setDrawing(false);
  if(next.w<120||next.h<80){notify('请绘制更大的矩形');drawAreas();return}
  editArea(next)
 }else if(JSON.stringify(original)!==JSON.stringify(next))commit(g=>Object.assign(g.areas.find(a=>a.id===next.id),next));
 else node.querySelector('.zoneHead')?.focus({preventScroll:true})
},true);
canvas.addEventListener('pointercancel',()=>{if(areaDrag)endAreaDraw()},true);
function renderDraft(){
 const a=areaDraft;
 $('swatches').replaceChildren(...Object.entries(palette).map(([key,[label,color]])=>{
  const b=button(a.color===key?'✓':'',()=>{a.color=key;renderDraft()});b.style.backgroundColor=color;b.title=label;b.setAttribute('aria-label',label);return b
 }));
 $('folderList').replaceChildren(...a.folders.map((p,i)=>{
  const row=el('div','','bar');row.append(el('span',p),button('×',()=>{a.folders.splice(i,1);renderDraft()}));return row
 }));
 const graph={areas:[...zones().filter(v=>v.id!==a.id),a]};
 const members=zoneRooms(a).map(r=>r.name+' · '+accessNames[fileAccess(graph,r).level]);
 $('areaMembers').textContent='区内员工（跟随工作区时取最严格权限）：'+(members.join('；')||'无')
}
function areaModelItems(){
 const boardRows=(board?.profiles||[]).map(p=>({id:p.id,name:p.name,model:p.model||'',defaultNote:String(p.model_note||'').trim(),group:'本画布模型',tag:'本画布',missing:false}));
 const oitRows=(typeof catalog!=='undefined'&&Array.isArray(catalog?.rows)?catalog.rows:[]).map(p=>({id:p.id,name:p.name,model:p.model||'',defaultNote:String(p.model_note||'').trim(),group:'OIT 模型',tag:'OIT',missing:false}));
 const known=new Set([...boardRows,...oitRows].map(p=>p.id));
 const missingIds=[...new Set([...areaModelState.whitelist,...Object.keys(areaModelState.notes)].filter(id=>id&&!known.has(id)))];
 const missingRows=missingIds.map(id=>({id,name:id,model:'原配置已删除或当前不可见',defaultNote:'',group:'已失效配置',tag:'已失效',missing:true}));
 return {groups:[['本画布模型',boardRows],['OIT 模型',oitRows],['已失效配置',missingRows]],known};
}
function updateAreaModelSummary(known){
 const badge=$('areaModelsBadge'),count=areaModelState.whitelist.size;
 const missing=[...areaModelState.whitelist].filter(id=>!known.has(id)).length;
 const limited=areaModelState.explicit;
 badge.textContent=!limited?'沿用主备模型':!count?'禁止增员':'已选 '+count+' 项'+(missing?' · '+missing+' 项失效':'');
 badge.classList.toggle('warn',limited&&(!count||missing>0));
}
function renderAreaModels(){
 if(!areaModelState)return;
 $('areaModeInherit').checked=!areaModelState.explicit;
 $('areaModeExplicit').checked=areaModelState.explicit;
 const {groups,known}=areaModelItems();
 updateAreaModelSummary(known);
 const list=$('areaModelList');list.replaceChildren();
 let total=0;
 for(const [title,rows] of groups){
  if(!rows.length)continue;
  total+=rows.length;
  list.append(el('div',title,'areaModelGroup'));
  for(const item of rows){
   const row=el('div','','areaModelRow'+(item.missing?' missing':''));
   row.dataset.profileId=item.id;
   const head=el('label','','areaModelHead');
   const cb=document.createElement('input');cb.type='checkbox';
   cb.checked=areaModelState.explicit&&areaModelState.whitelist.has(item.id);
   cb.disabled=!areaModelState.explicit||item.missing&&!cb.checked;
   cb.onchange=()=>{
    if(cb.checked)areaModelState.whitelist.add(item.id);else areaModelState.whitelist.delete(item.id);
    if(item.missing&&!cb.checked)cb.disabled=true;
    updateAreaModelSummary(known);
   };
   const titleWrap=el('span','');
   titleWrap.append(el('span',item.name,'areaModelName'));
   if(item.model)titleWrap.append(document.createTextNode(' '),el('span',item.model,'areaModelMeta'));
   const tag=el('span',item.tag,'tag'+(item.missing?' rejected':''));
   head.append(cb,titleWrap,tag);
   const note=document.createElement('input');note.type='text';note.className='areaModelNote';
   note.maxLength=240;note.placeholder=item.defaultNote?'默认继承模型配置：'+item.defaultNote:'适合的工作（可选）';note.setAttribute('aria-label',item.name+' 用途备注');
   note.value=(item.id in areaModelState.notes)?areaModelState.notes[item.id]:item.defaultNote;
   note.oninput=()=>{
    if(note.value.trim()===item.defaultNote)delete areaModelState.notes[item.id];
    else areaModelState.notes[item.id]=note.value;
   };
   row.append(head,note);
   list.append(row);
  }
 }
 if(!total)list.append(el('div','暂无可用模型配置','planMeta'));
}
$('areaModeInherit').onchange=()=>{if(areaModelState&&$('areaModeInherit').checked){areaModelState.explicit=false;renderAreaModels()}};
$('areaModeExplicit').onchange=()=>{if(areaModelState&&$('areaModeExplicit').checked){areaModelState.explicit=true;renderAreaModels()}};
function editArea(a){
 if(locked())return;
 areaDraft=structuredClone(a);$('areaName').value=a.name;$('folderPath').value='';
 const hasWl=Array.isArray(a.model_whitelist);
 const notes=Object.create(null);
 if(a.model_notes&&typeof a.model_notes==='object'&&!Array.isArray(a.model_notes)){
  for(const [k,v] of Object.entries(a.model_notes))if(typeof v==='string')notes[k]=v;
 }
 areaModelState={explicit:hasWl,whitelist:new Set(hasWl?a.model_whitelist.filter(v=>typeof v==='string'&&v.trim()):[]),notes};
 $('areaModelsBox').open=false;
 for(const option of $('areaLevel').options)option.textContent=accessNames[option.value];
 $('areaLevel').value=String(a.level??1);
 $('areaLevel').onchange=()=>{areaDraft.level=Number($('areaLevel').value);renderDraft()};
 $('areaDelete').hidden=!zones().some(v=>v.id===a.id);renderDraft();renderAreaModels();$('areaEditor').showModal()
}
$('areaEditor').onclose=()=>{areaDraft=null;areaModelState=null;drawAreas();previewMounts()};
function addFolder(p){
 if(!p)return;
 if(!areaDraft.folders.some(f=>f.toLowerCase()===p.toLowerCase()))areaDraft.folders.push(p);
 $('folderPath').value='';renderDraft()
}
$('folderPick').onclick=async()=>{
 const current=areaDraft;
 try{const result=await api('pick_directory');if(current===areaDraft)addFolder(result.path)}catch(e){notify(e.message)}
};
$('folderAdd').onclick=()=>addFolder($('folderPath').value.trim());
$('folderPath').onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();$('folderAdd').click()}};
$('areaForm').onsubmit=async e=>{
 e.preventDefault();$('folderAdd').click();
 const a=areaDraft;a.name=$('areaName').value.trim();
 if(!a.name||zones().some(v=>v.id!==a.id&&v.name===a.name)){notify('请填写唯一的工作区名称');return}
 if(areaModelState){
  if(areaModelState.explicit)a.model_whitelist=[...areaModelState.whitelist];
  else delete a.model_whitelist;
  const cleanedNotes=Object.create(null);
  for(const [k,v] of Object.entries(areaModelState.notes)){
   const t=String(v??'').trim();
   if(t){
    if(t.length>240){notify('工作区模型备注最多 240 字');return}
    cleanedNotes[k]=t;
   }
  }
  if(Object.keys(cleanedNotes).length)a.model_notes=cleanedNotes;
  else delete a.model_notes;
 }
 if(await commit(g=>{
  g.areas??=[];
  const i=g.areas.findIndex(v=>v.id===a.id);
  if(i<0)g.areas.push(a);else g.areas[i]=a
 }))$('areaEditor').close()
};
$('areaDelete').onclick=async()=>{
 if(await uiConfirm('删除此工作区？员工和磁盘文件都会保留。',{title:'删除工作区',ok:'删除',danger:true})&&await commit(g=>g.areas=g.areas.filter(a=>a.id!==areaDraft.id)))$('areaEditor').close()
};
