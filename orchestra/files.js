'use strict';
async function openWorkspaceFile(ref){
 const data=await api('workspace_preview',{revision:board.revision,...ref});
 if(data.choices){
  const body=dialog('选择工作目录');
  for(const [folder,label] of Object.entries(data.choices))body.append(button(folder+' · '+label,()=>openWorkspaceFile({...ref,folder})));
  return
 }
 openReader(data.name,data.kind==='image'?`data:${data.mime};base64,${data.data}`:data.text,data.kind==='image')
}
function openWorkspace(area){
 const body=dialog('工作区文件'),revision=board.revision;
 body.className='workspaceDrawer';
 function branch(parent,label,ref){
  const tree=el('details',''),list=el('div','');tree.append(el('summary',label),list);parent.append(tree);
  tree.ontoggle=async()=>{
   if(!tree.open)return;
   list.replaceChildren();await load(0)
  };
  async function load(offset){
   try{
    const {entries,more}=await api('workspace_tree',{...ref,offset});
    for(const item of entries){
     const child={...ref,path:item.path};
     if(item.kind==='directory'){branch(list,item.name,child);continue}
     const row=el('div','','bar');row.append(button(item.name,()=>openWorkspaceFile(child)),el('span',item.size+' B'),button('历史',async()=>fileHistoryPage('',(await api('file_revisions',child)).rows,area)));list.append(row)
    }
    if(more)list.append(button('加载更多',e=>{e.currentTarget.remove();return load(more)}));
    else if(!list.children.length)list.textContent='目录为空'
   }catch(e){list.textContent=e.message}
  }
 }
 for(const a of board.areas||[]){
  if(!a.folders.length||(area&&a.id!==area))continue;
  body.append(el('h3',a.name));a.folders.forEach((path,i)=>branch(body,path,{area:a.id,folder:'D'+(i+1),revision}))
 }
 if(!body.children.length)body.textContent='暂无工作区文件'
}
async function fileHistoryPage(task,rows,area){
 const body=dialog('文件历史');body.className='fileHistory';body.append(button('‹ 返回',()=>task?taskDetail(task):openWorkspace(area)));
 if(!rows.length)body.append(el('p','暂无文件修改记录'));
 const revision=board.revision,canvas=canvasId;
 if(task&&rows.length)body.append(button('预览整个任务的回退',()=>previewTaskFiles(body,{task,revision,canvas},rows),'chosen'));
 for(const row of rows){
  const card=el('details','','job'),summary=el('summary',`${row.area_folder} / ${row.rel_path} · ${new Date(row.stamp*1000).toLocaleString()}`);
  const pre=el('pre',''),ref={task:row.task_id,id:row.id,revision,canvas};card.append(summary,pre);body.append(card);
  card.ontoggle=async()=>{
   if(!card.open||pre.textContent)return;
   try{pre.textContent=(await api('file_revision',ref)).diff_text}catch(e){pre.textContent=e.message;return}
   if(!task)card.append(button('查看所属任务的文件历史',async()=>{
    const data=await api('file_revisions',{task:row.task_id,revision,canvas});
    if(currentPage(body)&&canvas===canvasId)fileHistoryPage(row.task_id,data.rows,area)
   }));
   card.append(button('回退此修改',async()=>{
    if(!await uiConfirm(`${row.before_sha==='MISSING'?'删除新建文件':'恢复修改前版本'}：${row.rel_path}？`,{title:'确认回退',ok:'回退',danger:true}))return;
    if(!currentPage(body)||canvas!==canvasId)return;
    await api('file_rollback',{...ref,confirm:true});notify('已安全回退');task?taskDetail(task):openWorkspace(area)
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
  control.disabled=true;
  try{
   const data=await api('task_file_rollback',{...ref,plan,confirm:true});
   if(currentPage(body)&&ref.canvas===canvasId){notify(`已安全回退 ${data.count} 个文件`);await taskDetail(ref.task)}
  }catch(err){status.textContent=err.message}
 },'dangerBtn'))
}
