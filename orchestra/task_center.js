'use strict';
const TaskCenter = (() => {
 function group(j){
  return j.finished ? 2 : j.approval || j.question || (j.done && j.status!=='冷却重试中') ? 0 : 1;
 }
 // 运行中 status 可能是逐步工具日志；只在详情中展开，不改写待处理或终态。
 function status(j){
  if(j.schedule_warnings?.length)return j.status+' · 排程异常';
  if(!j.done&&!j.finished&&!j.approval&&!j.question&&!j.error&&!['排队中','已暂停'].includes(j.status))return '执行中';
  return j.status
 }
 function progress(j,rows){
  if(j.status==='排队中'){
   const busy=rows.some(other=>other.id!==j.id&&other.status==='执行中'&&(other.active||other.target)===(j.active||j.target));
   return busy?'排队中 · 等待员工空闲':'排队中'
  }
  if(j.status!=='执行中'||j.schedule_warnings?.length)return status(j);
  const op=j.room_states?.[j.active||j.target]?.op;
  return (op&&op!=='排队中'?op:'执行中')+' · '+(j.calls||0)+' 次调用'
 }
 async function clearContext(canvas,confirmAction){
  const info=await api('clear_canvas_context',{canvas});
  if(!info.sessions)return notify(info.skipped?'有无法识别的会话，已跳过':'当前画布没有可清空的上下文');
  const message='清空画布「'+info.canvas+'」全员的 '+info.sessions+' 个会话、'+info.count+' 条聊天记录及上下文？此操作无法撤销。其他画布、任务、成果和长期记忆会保留。'+(info.skipped?'另有 '+info.skipped+' 个文件无法识别，将保留。':'');
  if(!await confirmAction(message))return;
  const result=await api('clear_canvas_context',{canvas,stamp:info.stamp});
  if(typeof syncHistoryEpoch==='function')syncHistoryEpoch(canvas,result.history_epoch);
  notify('已清空全员聊天记录和上下文')
 }
 // 只在已有计划时随任务显示，员工被删除或模型离线时也能停止后续调用。
 async function pendingTimers(host,canvas,confirmAction,rooms){
  const timers=await api('timers',{canvas});
  if(!host.isConnected||!timers.length)return;
  const section=el('details',''),heading=el('summary','定时任务 · '+timers.length);
  section.append(heading);
  for(const t of timers){
   const line=el('div','','bar job'),who=rooms.find(r=>r.id===t.target)?.name||'原员工';
   const due=t.error||((t.once?'单次':'每 '+t.minutes+' 分钟')+' · '+new Date(t.next*1000).toLocaleString());
   line.append(el('span',who+' · '+due+' · '+t.message.slice(0,60)),button('取消定时',async()=>{
    if(!await confirmAction('取消「'+who+'」的定时任务？\n'+t.message)||!line.isConnected)return;
    await api('unschedule',{canvas,id:t.id});
    line.remove();
    if(section.childElementCount===1)section.remove();
    else heading.textContent='定时任务 · '+(section.childElementCount-1)
   },'danger'));
   section.append(line)
  }
  host.after(section)
 }
 function controls(host, rows, before, refresh, confirmAction, canvas, rooms, paused=false){
  const bar=el('div','','bar');
  if(paused)bar.append(button('恢复全部画布任务',async()=>{
   if(!await confirmAction('恢复全部画布的任务和后台调度？'))return;
   await api('pause',{value:false});await refresh()
  },'primary'));
  const manage=el('div','','bar');
  bar.append(button('清空全员上下文',()=>clearContext(canvas,confirmAction)));
  const run=async(op,msg,data)=>{
   if(!await confirmAction(msg))return;
   const res=await api(op,{canvas,confirmed:true,...data});
   if(data.versions&&res.count!==Object.keys(data.versions).length)notify('状态已变化，部分任务已跳过');
   await refresh()
  };
  const batch=(op,label,items,msg)=>{
   if(items.length)manage.append(button(label,()=>run(op,msg+'（'+items.length+' 项）',{versions:Object.fromEntries(items.map(j=>[j.id,j.rev]))}),'danger'))
  };
  if(rows.some(j=>j.finished))manage.append(button('清空已结束',()=>run('archive_tasks','归档当前画布已结束的任务？成果和会话会保留。',{before})));
  batch('discard_failed','清理失败任务',rows.filter(j=>!j.finished&&!j.uncertain&&['失败','已中断'].includes(j.status)),'放弃续办并归档失败及中断任务？');
  batch('cancel_active','取消运行任务',rows.filter(j=>!j.finished&&['执行中','排队中','冷却重试中'].includes(j.status)),'取消当前画布运行、排队和冷却中的任务？已执行的操作不会撤销。');
  const archive=el('details',''),query=el('input',''),list=el('div','');
  query.placeholder='搜索归档任务';query.maxLength=100;
  let seq=0;
  async function load(offset=0){
   const current=++seq;
   try{
    const res=await api('archived_tasks',{canvas,query:query.value,offset});
    if(seq!==current||!archive.isConnected)return;
    list.replaceChildren();
    if(!res.rows.length)list.append(el('div','暂无匹配记录'));
    for(const j of res.rows){
     const line=el('div','','bar');
     line.append(el('span',j.title+' · '+j.status),button('恢复',async()=>{await api('restore_task',{canvas,id:j.id});await refresh()}));
     list.append(line)
    }
    if(offset)list.append(button('上一页',()=>load(offset-50)));
    if(res.more)list.append(button('下一页',()=>load(offset+50)))
   }catch(e){notify(e.message)}
  }
  archive.append(el('summary','批量管理与归档'),manage,query,button('搜索',()=>load()),list);
  archive.ontoggle=()=>{if(archive.open)load()};
  host.append(bar,archive);
  pendingTimers(archive,canvas,confirmAction,rooms).catch(e=>{if(host.isConnected)notify(e.message)})
 }
 return {group,status,progress,controls}
})();
