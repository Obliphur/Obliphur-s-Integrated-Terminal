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
 function retryable(j){return !j.finished&&j.done!==false&&!j.approval&&['失败','已中断','冷却重试中'].includes(j.status)}
 // 分类只用于展示和排列操作；不能据错误文字推断授权、是否已执行或可否续办。
 function problem(j){
  const text=j.error||'';
  if(j.uncertain)return {title:'操作结果待核实',hint:'上次操作可能已执行。请先核实文件和外部操作，避免重复执行。'};
  if(j.needs_renew)return {title:'时长或调用次数已达上限',hint:'请延长任务时长或调用上限后继续。'};
  if(j.status==='已中断'&&text.includes('无需审批'))return {title:'可继续任务',hint:'原客户端不再需要审批，可重试继续。'};
  if(/空转|未推进|通信循环|重复操作/.test(text))return {title:'任务空转',hint:'请核对已有结果，补充缺失条件或调整方案。',guide:true};
  if(/文件.*冲突|版本冲突|写入冲突|文件版本已变化/.test(text))return {title:'文件冲突',hint:'请先协调修改顺序，重新读取并合并变更。',guide:true};
  if(/并行任务受阻/.test(text))return {title:'并行任务受阻',hint:'重试将保留已完成的分支。',guide:true};
  if(/未找到程序|程序启动失败|程序未启动|工具暂不可用/.test(text))return {title:'工具不可用',hint:'请检查工具或补充可行的替代方案。',guide:true};
  if(/目录不存在|文件不存在|目标路径|路径无效/.test(text))return {title:'路径异常',hint:'请核对工作目录，补充正确的路径。',guide:true};
  if(/测试失败|自检失败|未通过|退出码/.test(text))return {title:'检查未通过',hint:'请核对失败用例和退出码，再补充处理要求。',guide:true};
  if(/未授权|禁止访问|拒绝访问|访问权限|授权范围|需要审批/.test(text))return {title:'访问受限',hint:'请先核对授权范围或审批要求。'};
  if(/会话.*失效|会话编号无效|上下文.*(超|上限)|context[_ ](length|window)/i.test(text))return {title:'会话或上下文异常',hint:'可重建上下文后继续。',rebuild:true};
  if(/鉴权|401|403|密钥|登录|配置|请求参数错误/.test(text))return {title:'配置或鉴权异常',hint:'请核对员工配置、登录状态和权限。',backup:true};
  if(/限流|429|rate.limit/i.test(text))return {title:'服务限流',hint:'请稍后再试。',backup:true};
  if(j.offline_wait||/网络|连接失败|连接中断|network/i.test(text))return {title:'网络异常',hint:'请检查网络连接。',backup:true};
  if(/请求超时|上游服务异常|回复为空|格式异常|标准输出为空/.test(text))return {title:'模型服务异常',hint:'请稍后再试。',backup:true};
  if(/超时|服务暂时不可用/.test(text))return {title:'操作超时或服务不可用',hint:'请检查耗时和服务状态。'};
  if(/安全策略|被拦截/.test(text))return {title:'请求被拦截',hint:'请先核对任务要求。',guide:true};
  if(j.status==='已中断')return {title:'运行中断',hint:'请核对已执行的操作后继续。'};
  return {title:'执行异常',hint:'请查看技术信息，核对进度后再继续。'}
 }
 function technical(raw,label='技术信息'){
  const detail=el('details','','technical');detail.append(el('summary',label),el('pre',raw));return detail
 }
 function progress(j,rows){
  if(j.status==='排队中'){
   const busy=rows.some(other=>other.id!==j.id&&other.status==='执行中'&&(other.active||other.target)===(j.active||j.target));
   return busy?'排队中 · 等待员工空闲':'排队中'
  }
  if(retryable(j))return status(j)+' · '+problem(j).title;
  if(j.status!=='执行中'||j.schedule_warnings?.length)return status(j);
  const op=j.room_states?.[j.active||j.target]?.op;
  return (op&&op!=='排队中'?op:'执行中')+' · '+(j.calls||0)+' 次调用'
 }
 // 详情已带诊断快照，不在轮询或收起时构造工具明细。
 function diagnostics(diag={},queue,clear){
  const detail=el('details','','job'),seconds=ms=>((ms||0)/1000).toFixed(2)+' 秒';
  detail.append(el('summary','任务诊断'));
  detail.ontoggle=()=>{
   if(!detail.open)return;
   detail.ontoggle=null;
   if(queue)detail.append(el('div',`工具队列 · 待执行 ${queue.pending||0} · 执行中 ${queue.running||0} · 成功 ${queue.success||0} · 失败 ${queue.failed||0} · 跳过 ${queue.skipped||0}`));
   if(Object.keys(diag).length){
    detail.append(el('div',`模型 ${diag.calls||0} 次 · 累计 ${seconds(diag.model_ms)} · 失败 ${diag.failures||0} 次`));
    if(diag.first_count)detail.append(el('div',`平均首字 ${seconds(diag.first_ms/diag.first_count)}（${diag.first_count} 次流式观测）`));
    if(diag.stream_count)detail.append(el('div',`首字后平均耗时 ${seconds(diag.generation_ms/diag.stream_count)}`));
    detail.append(el('div',`排队 ${seconds(diag.queue_ms)} · 请求准备 ${seconds(diag.prepare_ms)} · 工具 ${seconds(diag.tool_ms)}`),
     el('div',`工具 ${diag.tool_calls||0} 次 · 复用 ${diag.tool_reuses||0} 次 · 纠偏 ${diag.corrections||0} 次`),
     el('div',`输入 ${diag.prompt_chars||0} 字符 · 输出 ${diag.output_chars||0} 字符 · 背景去重 ${diag.dedup_chars||0} 字符 · 节选省略 ${diag.trimmed_chars||0} 字符`));
    if(diag.last_period)detail.append(el('div',`最近检测到 ${diag.last_period} 步重复`));
    for(const [name,row] of Object.entries(diag.tools||{}))detail.append(el('div',name+' · '+row.calls+' 次 · '+seconds(row.ms)))
   }
   if(clear)detail.append(clear)
  };
  return detail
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
 return {group,status,progress,controls,retryable,problem,technical,diagnostics}
})();
