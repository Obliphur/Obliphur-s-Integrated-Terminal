'use strict';
const TaskCenter = (() => {
 function group(j){
  return j.finished ? 2 : j.approval || j.question || (j.done && j.status!=='冷却重试中') ? 0 : 1;
 }
 function controls(host, rows, before, refresh, confirmAction, canvas){
  const bar=el('div','','bar');
  const run=async(op,msg,data)=>{
   if(!await confirmAction(msg))return;
   const res=await api(op,{canvas,confirmed:true,...data});
   if(data.versions&&res.count!==Object.keys(data.versions).length)notify('状态已变化，部分任务已跳过');
   await refresh()
  };
  const batch=(op,label,items,msg)=>{
   if(items.length)bar.append(button(label,()=>run(op,msg+'（'+items.length+' 项）',{versions:Object.fromEntries(items.map(j=>[j.id,j.rev]))}),'danger'))
  };
  if(rows.some(j=>j.finished))bar.append(button('清空已结束',()=>run('archive_tasks','归档当前画布已结束的任务？成果和会话会保留。',{before})));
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
  archive.append(el('summary','归档'),query,button('搜索',()=>load()),list);
  archive.ontoggle=()=>{if(archive.open)load()};
  host.append(bar,archive)
 }
 return {group,controls}
})();
