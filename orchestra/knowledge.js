'use strict';

// 共享记忆：只访问当前画布的知识接口，异步结果不覆盖新页面。
async function openKnowledge(){
 const body=dialog('共享记忆'),canvas=canvasId;
 const names={persona:'个性',work:'工作',project:'项目',organization:'组织',task:'任务白板'};
 const audiences={personal:'个人',project:'当前项目',team:'团队',general:'通用'};
 const bar=row(),q=el('input',''),scope=el('select',''),owner=el('select',''),history=el('input','');
 const label=el('label',''),record=button('记录项目',edit,'primary'),list=el('div',''),form=el('div','');
 let version=0,roster;
 const alive=()=>currentPage(body)&&canvasId===canvas;
 function row(){
  const line=el('div','','bar');line.style.flexWrap='wrap';return line
 }
 q.type='search';q.placeholder='搜索记忆或标签';q.style.flex='1 1 150px';q.style.minWidth='0';
 scope.append(...options({'':'全部',...names,experience:'经验与技能'},''));scope.setAttribute('aria-label','记忆类型');
 owner.setAttribute('aria-label','员工');owner.hidden=true;
 function refreshOwners(expected=owner.value){
  const source=roster&&roster.revision>=board.revision?roster:board;
  const id=owner.value,staff=source.rooms.filter(r=>r.id!=='main'&&!r.portal);
  if(staff.length!==owner.length||staff.some((r,i)=>owner[i].value!==r.id||owner[i].text!==r.name)){
   owner.replaceChildren(...staff.map(r=>new Option(r.name,r.id)));
   if(staff.some(r=>r.id===id))owner.value=id
  }
  owner.disabled=!staff.length;
  return owner.value===expected
 }
 for(const node of [scope,owner,q]){node.style.width='auto';node.style.maxWidth='100%';node.style.margin='0'}
 history.type='checkbox';label.append(history,'含归档');label.style.margin='0';
 const searchButton=button('搜索',()=>{load()});
 bar.append(scope,owner,q,searchButton,label,record);
 body.append(bar,form,list);
 scope.onchange=()=>{
  const experience=scope.value==='experience';
  if(experience||!owner.hidden)q.value='';
  if(experience)form.replaceChildren();
  owner.hidden=!experience;label.hidden=record.hidden=experience;
  q.placeholder=experience?'搜索经验与技能':'搜索记忆或标签';load()
 };
 owner.onchange=history.onchange=()=>load();
 q.onkeydown=e=>{if(e.key==='Enter'&&!e.isComposing){e.preventDefault();load()}};
 q.onsearch=()=>{if(!q.value)load()};
 function edit(){
  const summary=el('textarea',''),tags=el('input',''),buttons=row();
  summary.placeholder='项目事实、决策或接口约定';summary.maxLength=1000;summary.rows=3;summary.style.width='100%';
  tags.placeholder='标签，用逗号分隔';tags.style.flex='1';
  buttons.append(tags,button('取消',()=>form.replaceChildren()),button('保存',async()=>{
   if(!alive())return;
   if(!summary.value.trim()){summary.focus();return}
   await api('knowledge',{set:true,scope:'project',summary:summary.value.trim(),tags:tags.value.split(/[,，、]/).map(s=>s.trim()).filter(Boolean)});
   if(!alive()||!form.contains(summary))return;
   form.replaceChildren();scope.value='project';q.value='';await load()
  },'primary'));
  form.replaceChildren(summary,buttons);summary.focus()
 }
 async function load(change,refresh=false){
  if(!alive())return;
  const request=++version,current=()=>request===version&&alive();
  const search=q.value.trim(),experience=scope.value==='experience';
  list.replaceChildren(el('p',change?'正在保存…':'正在加载…','planMeta'));
  try{
   if(experience){
    // 弹窗打开时画布轮询不会替换本地画布，员工被其他窗口删除时只刷新本页名单。
    if(refresh){
     const latest=await api('board');if(!current())return;
     roster=latest.board
    }
    if(!refreshOwners(change?.owner))change=null; // 不把原员工的写操作转给新选中的员工。
    if(!owner.value){list.replaceChildren(el('p','暂无员工'),button('重新加载',()=>load(null,true)));return}
   }
   const fields=experience?{scope:'experience',owner:owner.value,search,action:'list',...change}:
    {scope:scope.value,search,include_archived:history.checked};
   const data=await api('knowledge',fields);
   if(!current())return;
   list.replaceChildren();
   if(experience){
    if(!refreshOwners(fields.owner))return load();
    showExperience(data,current,fields.owner);return
   }
   const {entries}=data;
   if(!entries.length)list.append(el('p','暂无匹配记忆'));
   for(const item of entries){
    const card=el('article','','job'),head=el('div','','bar');
    const owner=item.scope==='task'?item.task_id.slice(0,8):item.scope==='project'?'':room(item.owner)?.name||'原员工';
    head.append(el('span',names[item.scope],'tag'),el('strong',owner),el('span','命中 '+item.hit_count+' · '+new Date(item.updated_at*1000).toLocaleDateString(),'planMeta'));
    if(item.status!=='active')head.append(el('span',item.status==='replaced'?'已替换':'已归档','tag'));
    else if(item.scope==='project')head.append(button('归档',async()=>{
     if(!await uiConfirm('归档这条项目记忆？')||!current())return;
     await api('knowledge',{archive:item.id});if(current())await load()
    }));
    const text=el('div',item.summary);text.style.overflowWrap='anywhere';text.style.whiteSpace='pre-wrap';
    card.append(head,text);
    if(item.scope==='project'&&item.tags.length)card.append(el('div',item.tags.join(' · '),'planMeta'));
    list.append(card)
   }
  }catch(e){
   if(!current())return;
   if(experience&&!refreshOwners())return load();
   if(experience&&!refresh&&['请选择当前画布的员工','员工不存在'].includes(e.message))return load(null,true);
   list.replaceChildren(el('p',e.message),button('重新加载',()=>load()))
  }
 }
 function showExperience({entries,revision,auto,share,project},current,id){
  const name=owner.selectedOptions[0].text,controls=row();controls.style.marginTop='12px';
  // 确认框和写操作都绑定本次列表；版本冲突时只允许重新读取，不自动重试写入。
  async function change(fields,message,danger=false){
   if(!current()||!await uiConfirm(message,{danger})||!current())return;
   await load({...fields,revision,owner:id})
  }
  function toggle(title,on,settings){
   const action=on?'关闭':'开启';
   let message='为「'+name+'」'+action+title+'？';
   if('share' in settings)message+=on?'将停止分享和接收经验与技能。':'将允许分享和接收经验与技能。';
   const btn=button(title+'：'+(on?'开':'关'),()=>change({action:'settings',auto,share,...settings},message),on?'toggleBtn on':'toggleBtn');
   btn.setAttribute('aria-pressed',String(on));return btn
  }
  function reset(audience,target){
   return button('清空'+audiences[audience],()=>change({action:'reset',audience,confirm:true},
    '清空'+target+'的全部经验与技能？包括未在搜索结果中显示的记录，无法撤销。',true),'danger')
  }
  controls.append(toggle('自动积累',auto,{auto:!auto}),toggle('共享',share,{share:!share}),reset('personal','「'+name+'」个人'));
  if(project)controls.append(reset('project','当前项目所有员工'));
  list.append(controls);
  if(!entries.length)list.append(el('p','暂无匹配的经验与技能'));
  for(const item of entries){
   const card=el('article','','job'),head=row(),actions=row(),text=el('div',item.summary);
   const title='「'+name+'」的这条'+item.kind;
   head.append(el('span',item.kind+' · '+audiences[item.scope],'tag'));
   if(!item.enabled)head.append(el('span','已停用','tag rejected'));
   head.append(el('span','成功 '+item.successes+' · 失败 '+item.failures+' · '+new Date(item.updated_at*1000).toLocaleDateString(),'planMeta'));
   text.style.whiteSpace='pre-wrap';
   const state=item.enabled?'停用':'恢复';
   const source=el('span','来源：'+item.source,'planMeta');source.style.flex='1 1 160px';
   actions.append(source,button('编辑',()=>{
    const summary=el('textarea',''),audience=el('select',''),buttons=row();
    summary.value=item.summary;summary.rows=3;summary.maxLength=500;summary.setAttribute('aria-label','内容');
    audience.setAttribute('aria-label','适用范围');audience.style.width='auto';audience.style.margin='0';
    for(const choice of options(audiences,item.scope)){
     if(item.scope==='project'&&choice.value!=='project')continue;
     if(!project&&choice.value==='project')continue;
     if(!share&&['team','general'].includes(choice.value)&&choice.value!==item.scope)continue;
     audience.add(choice)
    }
    audience.disabled=audience.options.length===1;
    buttons.append(audience,button('取消',()=>card.replaceChildren(head,text,actions)),button('保存',()=>{
     const value=summary.value.trim();
     if(!value||Array.from(value).length>500){summary.focus();notify('请输入 1 至 500 个字符');return}
     return change({action:'edit',id:item.id,summary:value,audience:audience.value},
      '保存'+title+'？适用范围：'+audiences[audience.value]+'。')
    },'primary'));
    card.replaceChildren(head,summary,buttons);summary.focus()
   }),button(state,()=>change({action:'enable',id:item.id,enabled:!item.enabled},state+title+'？')),
   button('删除',()=>change({action:'delete',id:item.id},'删除'+title+'？无法撤销。',true),'danger'));
   card.append(head,text,actions);list.append(card)
  }
 }
 await load()
}
