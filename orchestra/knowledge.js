'use strict';

// 共享记忆：只访问当前画布的知识接口，异步结果不覆盖新页面。
async function openKnowledge(){
 const body=dialog('共享记忆'),canvas=canvasId;
 const names={persona:'个性',work:'工作',project:'项目',organization:'组织',task:'任务白板'};
 const bar=el('div','','bar'),q=el('input',''),scope=el('select',''),history=el('input','');
 const list=el('div',''),form=el('div',''),label=el('label','');
 let revision=0;
 const alive=()=>currentPage(body)&&canvasId===canvas;
 q.type='search';q.placeholder='搜索记忆或标签';q.style.flex='1';
 scope.append(...options({'':'全部',...names},''));scope.setAttribute('aria-label','记忆类型');
 history.type='checkbox';label.append(history,'含归档');
 bar.append(scope,q,button('搜索',load),label,button('记录项目',edit,'primary'));
 body.append(bar,form,list);
 scope.onchange=history.onchange=load;
 q.onkeydown=e=>{if(e.key==='Enter'&&!e.isComposing)load()};
 q.onsearch=()=>{if(!q.value)load()};
 function edit(){
  const summary=el('textarea',''),tags=el('input',''),buttons=el('div','','bar');
  summary.placeholder='项目事实、决策或接口约定';summary.maxLength=1000;summary.rows=3;summary.style.width='100%';
  tags.placeholder='标签，用逗号分隔';tags.style.flex='1';
  buttons.append(tags,button('取消',()=>form.replaceChildren()),button('保存',async()=>{
   if(!alive())return;
   if(!summary.value.trim()){summary.focus();return}
   await api('knowledge',{set:true,scope:'project',summary:summary.value.trim(),tags:tags.value.split(/[,，、]/).map(s=>s.trim()).filter(Boolean)});
   if(!alive())return;
   form.replaceChildren();scope.value='project';q.value='';await load()
  },'primary'));
  form.replaceChildren(summary,buttons);summary.focus()
 }
 async function load(){
  const version=++revision;
  try{
   const {entries}=await api('knowledge',{search:q.value.trim(),scope:scope.value,include_archived:history.checked});
   if(version!==revision||!alive())return;
   list.replaceChildren();
   if(!entries.length)list.append(el('p','暂无匹配记忆'));
   for(const item of entries){
    const card=el('article','','job'),head=el('div','','bar');
    const owner=item.scope==='task'?item.task_id.slice(0,8):item.scope==='project'?'':room(item.owner)?.name||'历史房间';
    head.append(el('span',names[item.scope],'tag'),el('strong',owner),el('span','命中 '+item.hit_count+' · '+new Date(item.updated_at*1000).toLocaleDateString(),'planMeta'));
    if(item.status!=='active')head.append(el('span',item.status==='replaced'?'已替换':'已归档','tag'));
    else if(item.scope==='project')head.append(button('归档',async()=>{
     if(!await uiConfirm('归档这条项目记忆？')||!alive())return;
     await api('knowledge',{archive:item.id});await load()
    }));
    const text=el('div',item.summary);text.style.overflowWrap='anywhere';text.style.whiteSpace='pre-wrap';
    card.append(head,text);
    if(item.scope==='project'&&item.tags.length)card.append(el('div',item.tags.join(' · '),'planMeta'));
    list.append(card)
   }
  }catch(e){if(version===revision&&alive())list.replaceChildren(el('p',e.message))}
 }
 await load()
}
