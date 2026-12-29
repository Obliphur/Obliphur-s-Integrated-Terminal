'use strict';
async function openWorkspaceFile(ref,choosing=false){
 const canvas=canvasId,revision=ref.revision??board.revision,parent=$('tools').open?$('toolBody').firstElementChild:null;
 const data=await api('workspace_preview',{revision,...ref});
 if(canvas!==canvasId||revision!==board.revision||(parent?!currentPage(parent):$('tools').open))return;
 if(data.choices){
  const body=dialog('选择工作目录');
  for(const [folder,label] of Object.entries(data.choices))body.append(button(folder+' · '+label,()=>openWorkspaceFile({revision,...ref,folder},true)));
  return
 }
 if(choosing)$('tools').close();
 openReader(data.name,data.kind==='image'?`data:${data.mime};base64,${data.data}`:data.text)
}
function workspaceSize(bytes){
 const units=['B','KB','MB','GB','TB'];let n=bytes,i=0;
 while(n>=1024&&i<units.length-1){n/=1024;i++}
 return `${Number(n.toFixed(1))} ${units[i]}`
}
async function openWorkspace(area,restore){
 const body=dialog('工作区文件'),revision=board.revision,canvas=canvasId,roots=[];
 const active=()=>currentPage(body)&&canvas===canvasId;
 body.className='workspaceDrawer';
 async function history(row,ref){
  const {rows}=await api('file_revisions',ref);
  if(!active()||!row.isConnected)return;
  // 返回时按原目录深度和页数重读，回退造成的大小变化或文件删除也能立即反映。
  const expanded=new Map(),scroll=$('tools').scrollTop;
  for(const tree of body.querySelectorAll('details[open]'))expanded.set(tree.dataset.key,Number(tree.dataset.offset)||0);
  return fileHistoryPage('',rows,()=>openWorkspace(area,{expanded,scroll}))
 }
 function branch(parent,label,ref){
  const tree=el('details',''),list=el('div','');tree.append(el('summary',label),list);parent.append(tree);
  tree.dataset.key=JSON.stringify([ref.area,ref.folder,ref.path]);
  tree.ontoggle=()=>{
   if(!tree.open)list.replaceChildren();
   else if(!list.hasChildNodes())load(0)
  };
  async function load(offset,through=0){
   // 每次请求只替换自己的占位节点，收起或换页后丢弃迟到的成功或失败响应。
   const pending=el('span','加载中…');list.append(pending);
   const valid=()=>active()&&tree.open&&pending.isConnected;
   let page;
   try{page=await api('workspace_tree',{...ref,offset})}
   catch(e){
    if(valid())pending.replaceChildren(e.message,button('重试',()=>{pending.remove();return load(offset,through)}));
    return
   }
   if(!valid())return;
   pending.remove();tree.dataset.offset=offset;
   const children=[];
   for(const item of page.entries){
    const child={...ref,path:item.path};
    if(item.kind==='directory'){children.push(branch(list,item.name,child));continue}
    const row=el('div','','bar'),size=el('span',workspaceSize(item.size));size.title=item.size+' B';
    row.append(button(item.name,()=>openWorkspaceFile(child)),size,button('历史',()=>history(row,child)));list.append(row)
   }
   if(page.more&&page.more<=through)children.push(load(page.more,through));
   else if(page.more)list.append(button('加载更多',e=>{e.currentTarget.remove();return load(page.more)}));
   else if(!list.children.length)list.textContent='目录为空';
   await Promise.all(children)
  }
  const through=restore?.expanded.get(tree.dataset.key);
  if(through!==undefined){tree.open=true;return load(0,through)}
 }
 for(const a of board.areas||[]){
  if(!a.folders.length||(area&&a.id!==area))continue;
  body.append(el('h3',a.name));a.folders.forEach((path,i)=>roots.push(branch(body,path,{area:a.id,folder:'D'+(i+1),revision})))
 }
 if(!body.children.length)body.textContent='暂无工作区文件';
 await Promise.all(roots);
 if(restore&&active())$('tools').scrollTop=restore.scroll;
 restore=null
}
async function fileHistoryPage(task,rows,back=()=>taskDetail(task)){
 const body=dialog('文件历史');body.className='fileHistory';body.append(button('‹ 返回',back));
 if(!rows.length)body.append(el('p','暂无文件修改记录'));
 const revision=board.revision,canvas=canvasId;
 if(task&&rows.length)body.append(button('预览整个任务的回退',()=>previewTaskFiles(body,{task,revision,canvas},rows),'chosen'));
 for(const row of rows){
  const card=el('details','','job'),summary=el('summary',`${row.area_folder} / ${row.rel_path} · ${new Date(row.stamp*1000).toLocaleString()}`);
  const pre=el('pre',''),ref={task:row.task_id,id:row.id,revision,canvas};card.append(summary,pre);body.append(card);
  card.ontoggle=async()=>{
   if(!card.open||card.dataset.loaded)return;
   card.dataset.loaded='1';
   try{pre.textContent=(await api('file_revision',ref)).diff_text}catch(e){delete card.dataset.loaded;pre.textContent=e.message;return}
   if(!task)card.append(button('查看所属任务的文件历史',async()=>{
    const data=await api('file_revisions',{task:row.task_id,revision,canvas});
    if(currentPage(body)&&canvas===canvasId)fileHistoryPage(row.task_id,data.rows)
   }));
   card.append(button('回退此修改',async()=>{
    if(!await uiConfirm(`${row.before_sha==='MISSING'?'删除新建文件':'恢复修改前版本'}：${row.rel_path}？`,{title:'确认回退',ok:'回退',danger:true}))return;
    if(!currentPage(body)||canvas!==canvasId)return;
    await api('file_rollback',{...ref,confirm:true});
    if(currentPage(body)&&canvas===canvasId){notify('已安全回退');await back()}
   },'dangerBtn'))
  }
 }
}
async function previewTaskFiles(parent,ref,rows){
 const {files,plan,count}=await api('task_file_preview',ref);
 if(!currentPage(parent)||ref.canvas!==canvasId)return;
 const body=dialog('任务文件回退预览');body.className='fileHistory';
 body.append(button('‹ 文件历史',()=>fileHistoryPage(ref.task,rows)),el('h3',`共 ${files.length} 个文件，回退 ${count} 个`));
 for(const file of files){
  const card=el('details','','job');
  card.append(el('summary',`${file.action} · ${file.path} · ${file.count} 条修改`),
   el('pre',`${file.current_sha} → ${file.restore_sha}\n${file.diff_text}`));body.append(card)
 }
 if(!count)return;
 const deleted=files.filter(f=>f.action==='删除新建文件').length,status=el('p','');
 body.append(status,button(`回退 ${count} 个文件`,async e=>{
  const control=e.currentTarget;
  if(!await uiConfirm(`回退整个任务的 ${count} 个文件至任务首次修改前的版本，其中会删除 ${deleted} 个新建文件。确认继续？`,{title:'确认任务回退',ok:'确认回退',danger:true}))return;
  if(!currentPage(body)||ref.canvas!==canvasId)return;
  control.disabled=true;status.replaceChildren();
  let data;
  try{data=await api('task_file_rollback',{...ref,plan,confirm:true})}
  catch(err){
   control.disabled=false;
   status.append(err.message,button('重新预览',()=>previewTaskFiles(body,ref,rows)));return
  }
  if(currentPage(body)&&ref.canvas===canvasId){notify(`已安全回退 ${data.count} 个文件`);await taskDetail(ref.task)}
 },'dangerBtn'))
}
