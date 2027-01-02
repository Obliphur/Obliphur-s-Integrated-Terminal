'use strict';
const TaskCenter = (() => {
 function group(j){
  // 待决定、异常优先；旧记录没有明确的单聊标记时仍按任务展示。
  if(j.approval||j.question||j.confirmation||j.uncertain||j.schedule_warnings?.length||j.completion_report?.ok===false||
     ['待确认','等待授权','预算挂起','部分完成','失败','已中断'].includes(j.status)||
     (j.error&&!['冷却重试中','已取消'].includes(j.status)))return 0;
  if(!j.finished||j.done===false)return j.done&&j.status!=='冷却重试中'?0:1;
  return j.simple_chat===true&&j.status==='已完成'?3:2
 }
 // 兼容旧快照中的逐步日志；显示文案不能用于授权操作。
 function status(j){
  if(j.schedule_warnings?.length)return j.status+' · 排程异常';
  if(!j.done&&!j.finished&&!j.approval&&!j.question&&!j.confirmation&&!j.error&&
     !['排队中','已暂停','等待中','待确认','等待授权','预算挂起','冷却重试中'].includes(j.status))return '执行中';
  return j.status
 }
 function running(j){
  return j.status==='执行中'&&!j.done&&!j.finished&&!j.approval&&!j.question&&!j.confirmation
 }
 function canCancelActive(j){
  if(j.finished||j.approval||j.question||j.confirmation)return false;
  return j.status==='冷却重试中'||(!j.done&&['执行中','排队中'].includes(j.status))
 }
 function retryable(j){return !j.finished&&j.done!==false&&!j.approval&&['失败','已中断','冷却重试中'].includes(j.status)}
 // 分类只用于展示和排列操作；不能据错误文字推断授权、是否已执行或可否续办。
 function problem(j){
  if(j.uncertain)return {title:'操作结果待核实',hint:'上次操作可能已经生效。请先核对文件或外部记录，重试时按实际结果选择“已执行”或“未执行”，避免重复操作。'};
  if(j.needs_renew)return {title:'任务时长或调用次数已用完',hint:'请核对用量。仍要继续时，选择“延长并继续”。'};
  const issue=problemCause(j);
  if(j.status==='冷却重试中')issue.hint='系统会自动重试，无需手动操作。';
  return issue
 }
 function problemCause(j){
  const text=j.error||'';
  if(j.status==='已中断'&&text.includes('无需审批'))return {title:'客户端已无需审批',hint:'选择“重试”继续原任务。'};
  if(/空转|未推进|通信循环|重复操作|重复查询|重复执行/.test(text)||j.stall_report)return {title:'任务空转，重复执行仍无进展',hint:'已保留已有成果，可补充指示纠正重复操作后继续。',guide:true,loop:true};
  if(/文件.*冲突|版本冲突|写入冲突|文件版本已变化/.test(text))return {title:'文件版本与写入依据不一致',hint:'请让员工重新读取最新文件，合并其他修改后再写入，避免覆盖他人的内容。',guide:true};
  if(/并行任务受阻/.test(text))return {title:'部分子任务无法继续',hint:'请查看受阻原因，补充缺失的条件后重试原任务。',guide:true};
  if(/未找到程序|程序启动失败|程序未启动|工具暂不可用/.test(text))return {title:'工具无法启动或暂不可用',hint:'请核对程序是否已安装、路径是否正确，或指定其他可用工具。',guide:true};
  if(/目录不存在|文件不存在|目标路径|路径无效/.test(text))return {title:'找不到文件或目标路径无效',hint:'请核对工作目录和文件名，补充正确路径后继续。',guide:true};
  if(/测试失败|自检失败|未通过/.test(text))return {title:'检查未通过',hint:'请展开技术信息，核对失败用例，修复后再运行检查。',guide:true};
  if(/退出码/.test(text))return {title:'程序未正常完成',hint:'请核对退出码和程序输出，修正命令或运行环境后再试。',guide:true};
  if(/未授权|禁止访问|拒绝访问|访问权限|授权范围|需要审批/.test(text))return {title:'当前权限不允许这项操作',hint:'请核对员工权限和目标位置，改用已授权的路径或工具。'};
  if(/会话.*失效|会话编号无效|session not found/i.test(text))return {title:'原会话已失效',hint:'请选择“重建上下文”，需要时再补充任务要求。',rebuild:true};
  if(/上下文.*(超|上限)|context[_ ](length|window)/i.test(text))return {title:'对话内容超出模型上限',hint:'请选择“重建上下文”，并尽量缩短输入或拆分任务。',rebuild:true};
  if(/鉴权|\b40[13]\b|密钥|登录/.test(text))return {title:'登录或密钥验证未通过',hint:'请重新登录客户端，或检查员工所用的 API 密钥和模型权限，再重试。',backup:true};
  if(/限流|\b429\b|rate.limit/i.test(text))return {title:'模型服务限制了请求频率或用量',hint:'请稍后重试。若仍受限，请检查模型额度。',backup:true};
  if(j.offline_wait||/网络|连接失败|连接中断|连接出现短暂故障|network/i.test(text))return {title:'网络连接不通',hint:'请检查网络和服务地址，连接恢复后再重试。',backup:true};
  if(/请求超时|上游服务异常/.test(text))return {title:text.includes('请求超时')?'模型未在规定时间内响应':'模型服务暂时无法响应',hint:'请稍后重试。若多次失败，请检查服务状态或更换模型配置。',backup:true};
  if(/回复为空|格式异常|标准输出为空/.test(text))return {title:'没有收到可用的模型回复',hint:'请重试。若仍无有效回复，请核对客户端输出或模型接口格式。',backup:true};
  if(/模型调用失败/.test(text))return {title:'模型调用未成功',hint:'请检查员工的模型配置和网络连接后重试。',backup:true};
  if(/配置|请求参数错误|命令行过长/.test(text))return {title:'客户端配置或请求参数不匹配',hint:'请展开技术信息，核对客户端路径、模型名称和请求参数后重试。',backup:true};
  if(/超时|服务暂时不可用/.test(text))return {title:'操作超时或服务暂不可用',hint:'请先核实操作是否生效，再检查服务状态，避免重复执行。'};
  if(/安全策略|被拦截/.test(text))return {title:'请求被安全策略拦截',hint:'请核对任务要求，改用符合策略的操作后继续。',guide:true};
  if(j.status==='已中断')return {title:'任务在执行中中断',hint:'请核对文件和外部操作，确认不会重复执行后再重试。'};
  return {title:'任务未能继续，原因待核实',hint:'请展开技术信息，核对最后一步和实际结果，再决定是否重试。'}
 }
 function technical(raw,label='技术信息'){
  const detail=el('details','','technical'),pre=el('pre',raw);
  pre.tabIndex=0;detail.append(el('summary',label),pre);return detail
 }
 // 流式预览也可能来自程序标准输出。优先看运行阶段，旧快照再过滤工具协议和命令行。
 function publicText(text){
  if(typeof text!=='string'||!text.trim())return '';
  if(/```|^\s*(?:[\[{]|<\/?(?:tool|function|invoke)|(?:工具(?:调用)?|原生|命令|程序输出|执行命令|运行程序)\s*[：:·]|(?:tool|command|arguments|args|tool_calls?)\s*[:=]|\$ |PS [^>\n]*>|[a-z]:\\[^>\n]*>)/im.test(text))return '';
  if(/\b(?:run_program|run_command|project_test|read_file|write_file|list_files|edit_file|apply_patch|tool_call|command_execution|mcp_\w+)\b|["'](?:tool|commands?|arguments|args|tool_calls?)["']\s*:/i.test(text))return '';
  if(/(?:^|[\s`：:;|&])(?:powershell|pwsh|cmd|bash|sh|python[\d.]*|node|npm|git|curl|wget|rm|del|remove-item)(?:\.exe)?\s+[-/\w.'"\\]/i.test(text))return '';
  return text
 }
 function preview(j){
  if(!j||j.done||j.finished)return '';
  const signal=j.room_states?.[j.active||j.target];
  // 现有快照把模型的“处理中”也标作 tool；仅放行已知的模型状态。
  if(signal?.kind&&!['thinking','review'].includes(signal.kind)&&!(signal.kind==='tool'&&['处理中','思考中'].includes(signal.op)))return '';
  if(/^(?:工具|原生|运行|执行命令|读取|写入|列目录)/.test(signal?.op||j.status))return '';
  return publicText(j.preview)
 }
 function title(j,fallback){
  const text=publicText(j.title)||publicText(j.task);
  if(!text)return fallback;
  const line=text.trim().split(/\r?\n/,1)[0];
  const stop=line.indexOf('。');
  if(stop>=8&&stop<=36)return line.slice(0,stop);
  return line.slice(0,36)+(line.length>36||line!==text.trim()?'…':'')
 }
 function progress(j,rows=[]){
  if(j.approval)return '等待授权';
  if(j.schedule_warnings?.length&&!retryable(j)&&!j.uncertain)return status(j);
  if(j.status==='预算挂起')return '等待调整预算';
  if(j.status==='排队中'){
   const busy=rows.some(other=>other.id!==j.id&&running(other)&&(other.active||other.target)===(j.active||j.target));
   return busy?'排队中 · 等待员工空闲':'排队中'
  }
  if(retryable(j)||j.uncertain||(j.error&&j.status!=='已取消'))return status(j)+' · '+problem(j).title;
  if(j.question||j.confirmation)return '等待答复';
  const label=status(j);
  if(label!=='执行中')return label;
  if(j.batch_wait?.length){
   const count=j.batch_wait.filter(c=>['已完成','已接收','受阻','部分完成','已接管','已取消','已改派'].includes(c.state)).length;
   return count===j.batch_wait.length?'等待汇总':'等待协作 · '+count+'/'+j.batch_wait.length
  }
  const signal=j.room_states?.[j.active||j.target],op=signal?.op||'';
  // 不把原始工具名、参数、逐步日志和调用量带到列表与对话入口。
  if(signal?.kind==='waiting_sub'&&signal.total_count>0&&signal.done_count===signal.total_count)return '等待汇总';
  if(signal?.kind==='waiting_sub')return '等待协作'+(/^\d+\/\d+$/.test(signal.progress)?' · '+signal.progress:'');
  if(signal?.kind==='queued')return '排队中';
  if(signal?.kind==='review')return '审核中';
  if(signal?.kind==='dispatching')return '安排分工';
  if(/^读取/.test(op))return '读取文件';
  if(/^写入/.test(op))return '写入文件';
  if(/^列目录/.test(op))return '查看文件';
  if(/^运行/.test(op))return '运行程序';
  if(/^创建成果/.test(op))return '整理成果';
  if(/^更新阶段进度/.test(op))return '更新进度';
  return label
 }
 // 工作摘要只统计参与、交付与状态，不截取节点消息、程序输出或时间线当作进度。
 function summary(state,nodes,artifacts){
  const participants=nodes.filter(n=>!n.coordinator),people=new Set(participants.map(n=>n.target).filter(Boolean));
  const children=participants.filter(n=>n.parent),next=new Map(),byId=new Map(nodes.map(n=>[n.id,n]));
  const returned=n=>n.returned??['已完成','受阻','已接收','已接管','部分完成'].includes(n.state);
  const accepted=n=>['已验收','接受限制'].includes(n.review_status);
  const issue=n=>!accepted(n)&&(n.review_status==='需返工'||['受阻','部分完成','失败','已中断','超时'].includes(n.state));
  // 只折叠明确的续办链。新版本交回后仍须验收，不能凭同名员工的新交付消除异常。
  const inherited=new Set();
  for(const n of children){
   const old=byId.get(n.previous_task_id);
   if(!old||old.parent!==n.parent||old.target!==n.target)continue;
   next.set(old.id,n);
   if(!accepted(n)&&(issue(old)||inherited.has(old.id)))inherited.add(n.id)
  }
  const issues=children.filter(n=>!next.has(n.id)&&(issue(n)||inherited.has(n.id)));
  const parts=[];
  if(people.size)parts.push(people.size+' 名员工参与');
  if(children.length)parts.push('累计回执 '+children.filter(returned).length+'/'+children.length);
  else parts.unshift(progress(state,[]));
  if(artifacts.length)parts.push(artifacts.length+' 项成果');
  if(issues.length)parts.push(issues.length+' 项待跟进');
  return {text:parts.join(' · '),issues,next,returned,inherited}
 }
 function cacheAudit(rows){
  const box=el('details'),controls=el('div','','bar'),list=el('div'),filters={};
  box.append(el('summary','逐轮缓存与用时'),controls,list);
  const sentLabels={key:'缓存键',explicit:'显式断点',none:'未发送参数',unknown:'未确认'};
  const label=(k,v)=>k==='sent'?sentLabels[v]||v:k==='room'&&typeof room==='function'?room(v)?.name||v:v;
  for(const [key,title] of Object.entries({model:'模型',room:'员工',stage:'阶段',profile:'配置',sent:'缓存参数'})){
   const select=filters[key]=el('select');
   select.setAttribute('aria-label',title);
   select.append(new Option('全部'+title,''));
   for(const v of new Set(rows.map(r=>r[key]).filter(Boolean)))
    select.append(new Option(label(key,v),v));
   select.onchange=render;
   controls.append(select)
  }
  function render(){
   const selected=rows.filter(r=>Object.entries(filters).every(([k,s])=>!s.value||s.value===r[k]));
   const sum=k=>selected.reduce((n,r)=>n+(r[k]||0),0);
   const pct=(a,b)=>b?(100*a/b).toFixed(1)+'%':'未知';
   list.replaceChildren(el('div',selected.length+' 轮 · 供应商命中率 '+pct(sum('hits'),sum('covered'))+
    ' · 覆盖率 '+pct(sum('covered'),sum('measured'))+
    ' · 命中 '+sum('positive')+' · 零命中 '+sum('zero')+' · 未上报 '+sum('missing')+' · 无计量 '+sum('unmetered')));
   let at=selected.length;
   function more(){
    const end=Math.max(0,at-30);
    while(at>end){
     const r=selected[--at],item=el('details');
     const sent=sentLabels[r.sent]||'不适用';
     const fallback=r.fallback_reason==='remembered'?'沿用参数回退':'参数回退';
     const span=r.change_span,position=span?`（段内偏移 ${span[0]}${span[0]===span[1]?'':'–'+span[1]} 字符）`:'';
     const result=[r.failed&&'调用失败',r.positive&&('命中 '+r.hits),r.zero&&'明确为零',r.missing&&'未上报',r.unmetered&&'无计量'].filter(Boolean).join('、');
     const changed=({first:'首轮或切换会话',tools:'工具声明',system:'系统提示',anchor:'任务或步骤',recall:'召回资料',
      history:'历史对话',current:'当前工作',images:'图片',none:'未变化'})[r.change]||'未知';
     item.append(el('summary',['第 '+r.turn+' 轮',label('room',r.room),r.model,r.fallback?fallback:sent,result,(r.ms/1000).toFixed(2)+' 秒'].filter(Boolean).join(' · ')),
      el('div','实测输入 '+(r.measured||'未知')+' · 缓存计量覆盖 '+r.covered+' Token · 准备 '+(r.prepare_ms||0)+' 毫秒'),
      el('div','本地共同前缀 '+(r.change==='first'||r.common==null?'未知':`约 ${r.common} Token`)+' · 首处变化 '+changed+position),
      el('div',['协议预留 '+(r.protocol_tokens??'未知')+' Token','工作预算 '+(r.work_budget||'未限制'),
       r.anchor_chars&&('前置正文 '+r.anchor_chars+' 字符'),r.folded&&'历史已折叠',r.json_fallback&&'已回退 JSON'].filter(Boolean).join(' · ')),
      el('div',[r.profile,r.protocol,r.family,r.mode,'键 '+(r.key_digest||'—'),'工具 '+(r.tools_digest||'—'),'系统 '+(r.system_digest||'—')].filter(Boolean).join(' · ')));
     list.append(item)
    }
    if(at){const next=el('button','更早记录');next.onclick=()=>{next.remove();more()};list.append(next)}
   }
   more()
  }
  box.ontoggle=()=>{if(box.open){box.ontoggle=null;render()}};
  return box
 }
 function duration(value){
  const s=Math.max(0,Math.floor(value));
  return (s>=60?Math.floor(s/60)+'分':'')+s%60+'秒'
 }
 function clockText(diag,delta){
  const by=diag.time_by_state,phase=diag.clock_state;
  const wall='总历时 '+duration(diag.wall_seconds+delta);
  if(!by)return wall;
  const elapsed=k=>(by[k]||0)+(phase===k?delta:0);
  const parts=['执行 '+duration(elapsed('执行中')),wall];
  if(phase&&phase!=='执行中')parts.push(phase+' '+duration(elapsed(phase)));
  return parts.join(' · ')
 }
 function clockLine(tag,render,live,cls=''){
  const line=el(tag,render(0),cls);
  if(live){
   const start=performance.now();
   line.classList.add('taskClock');
   line.tick=()=>{line.textContent=render((performance.now()-start)/1000)}
  }
  return line
 }
 function clock(diag,state){
  if(diag?.wall_seconds==null)return null;
  return clockLine('span',delta=>clockText(diag,delta),!state.finished,'planMeta')
 }
 // 详情已带诊断快照，不在轮询或收起时构造工具明细。
 function nodeClock(n,diag,age=0){
  return clockLine('div',tick=>{
   const delta=n.phase&&n.phase_since?Math.max(0,diag.clock_sample-n.phase_since)+age+tick:0;
   const waits={...n.wait_seconds};
   if(n.phase&&n.phase!=='work')waits[n.phase]=(waits[n.phase]||0)+delta;
   const parts=['工作 '+duration(n.work_seconds+(n.phase==='work'?delta:0))];
   for(const [k,v] of Object.entries(waits))parts.push(({sub:'等待下属',queue:'排队',review:'等待审核'})[k]+' '+duration(v));
   return parts.join(' · ')
  },!!n.phase,'planMeta')
 }
 function aggregate(rows,key){
  const grouped=new Map();
  for(const item of rows){
   const id=key(item);
   if(!grouped.has(id))grouped.set(id,{});
   const row=grouped.get(id);
   for(const field of ['tokens','calls','estimated','covered','hits','measured','failed'])row[field]=(row[field]||0)+(item[field]||0)
  }
  return grouped
 }
 function usageText(row){
  const pct=(a,b)=>(100*a/b).toFixed(1)+'%';
  return [row.calls+' 次调用',row.tokens.toLocaleString('zh-CN')+' Token',
   row.estimated&&row.estimated+' 次估算',row.failed&&row.failed+' 次调用失败',
   row.covered?'缓存命中 '+pct(row.hits,row.covered):'缓存命中未知',
   row.measured&&'计量覆盖 '+pct(row.covered,row.measured)].filter(Boolean).join(' · ')
 }
 function analysisPanel(diag,nodes,plan,openNode){
  const times=diag.node_times||[],usage=diag.turn_usage||[];
  if(!usage.length&&!times.some(n=>n.spans?.length||n.phase))return;
  const panel=el('details','','taskAnalysis'),sample=performance.now();
  panel.dataset.fold='analysis';
  panel.append(el('summary','并行时间线与用量'));
  const index=new Map(nodes.map((n,i)=>[n.id,{...n,number:i+1}]));
  const name=id=>room(id)?.name||id||'未记录员工';
  const label=n=>name(n.target)+' · '+(n.alias||'节点 '+n.number);
  const phases={work:'工作',sub:'等待下属',review:'等待审核',queue:'排队'};
  const age=()=>(performance.now()-sample)/1000;
  function timeline(){
   const lanes=[],start=diag.clock_sample;
   let left=start,right=0;
   for(const n of times){
    const node=index.get(n.id);
    if(!node)continue;
    const spans=[...(n.spans||[])];
    if(n.phase&&n.phase_since)spans.push([n.phase,n.phase_since,null]);
    if(!spans.length)continue;
    const line=el('div','','timeTrack'),head=el('div','','bar');
    head.append(button(label(node),()=>openNode(n.id)),nodeClock(n,diag,age()));
    if(n.trimmed)head.append(el('span','仅展示最近区间','planMeta'));
    for(const [kind,a,b] of spans){
     left=Math.min(left,a);right=Math.max(right,b??start);
     const piece=el('span','','timeSpan');
     piece.dataset.phase=kind;
     line.append(piece);lanes.push({piece,kind,a,b})
    }
    panel.append(head,line)
   }
   if(!lanes.length)return;
   const legend=el('div','','timeLegend');
   for(const [key,title] of Object.entries(phases)){
    const dot=el('i','');dot.dataset.phase=key;legend.append(dot,el('span',title))
   }
   const axis=el('div','','timeAxis');
   const stamp=t=>new Date(t*1000).toLocaleString('zh-CN',{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit',second:'2-digit',hour12:false});
   const running=lanes.some(s=>s.b==null);
   function draw(){
    if(!panel.open)return;
    const end=running?Math.max(right,start+age()):right,scale=100/Math.max(.001,end-left);
    axis.textContent=stamp(left)+' — '+stamp(end);
    for(const {piece,kind,a,b} of lanes){
     piece.style.left=(a-left)*scale+'%';
     piece.style.width=Math.max(0,(b??end)-a)*scale+'%';
     piece.title=phases[kind]+' · '+stamp(a)+' — '+stamp(b??end)
    }
   }
   panel.firstChild.after(legend,axis);
   if(running){axis.classList.add('taskClock');axis.tick=draw}
   draw()
  }
  panel.ontoggle=()=>{
   if(!panel.open)return;
   if(panel.dataset.ready){panel.querySelector('.timeAxis')?.tick?.();return}
   panel.dataset.ready='1';timeline();
   if(usage.length){
    const batchNames=new Map(),stages=new Map((plan?.stages||[]).map(s=>[s.id,s.title]));
    const key=n=>n.parent+':'+(n.batch_id||n.id);
    for(const n of nodes)if(n.parent&&!batchNames.has(key(n)))batchNames.set(key(n),'第 '+(batchNames.size+1)+' 批');
    const batch=r=>{const n=index.get(r.node);return n?.parent?key(n):n?'主管':'未知'};
    const groups=[['员工',r=>r.room,name],['批次',batch,k=>batchNames.get(k)||k],['阶段',r=>r.stage,k=>stages.get(k)||k||'未记录阶段']];
    for(const [title,group,format] of groups){
     const section=el('details');section.dataset.fold='usage:'+title;
     section.append(el('summary','按'+title+'统计'));
     for(const [k,row] of aggregate(usage,group)){
      section.append(el('b',format(k)),el('div',usageText(row),'planMeta'))
     }
     panel.append(section)
    }
   }
   if(diag.write_deferrals)panel.append(el('div','同文件写入错峰 '+diag.write_deferrals+' 次','planMeta'));
   const seen=new Map(),flags=[];
   for(const n of index.values()){
    if(n.action!=='delegate'||!n.message?.trim()||n.previous_task_id)continue;
    const k=JSON.stringify([n.parent,n.target,n.message.trim(),n.write_paths||[]]);
    if(seen.has(k))flags.push([n,'与节点 '+seen.get(k)+' 的派工内容相同']);
    else seen.set(k,n.number)
   }
   if(flags.length){
    panel.append(el('h3','可能重复的派工'));
    for(const [n,msg] of flags)panel.append(button(label(n)+' · '+msg,()=>openNode(n.id),'nodeLink'))
   }
  };
  return panel
 }
 function diagnostics(diag={},queue,clear){
  if(!Object.values(queue||{}).some(Boolean))queue=null;
  const sampled=performance.now();
  const measured=Object.values(diag).some(v=>v&&(typeof v!=='object'||Object.keys(v).length));
  if(!measured&&!queue&&!clear)return;
  const detail=el('details','','job'),seconds=ms=>((ms||0)/1000).toFixed(2)+' 秒';
  detail.append(el('summary','任务诊断'));
  detail.ontoggle=()=>{
   if(!detail.open)return;
   detail.ontoggle=null;
   if(queue)detail.append(el('div',`工具队列 · 待执行 ${queue.pending||0} · 执行中 ${queue.running||0} · 成功 ${queue.success||0} · 失败 ${queue.failed||0} · 跳过 ${queue.skipped||0}`));
   if(diag.last_batch?.length){
    const labels={success:'完成',failed:'失败',reused:'复用',skipped:'跳过',running:'执行中',pending:'待执行',waiting:'等待前置项',approval:'等待授权',uncertain:'待核实',handoff:'转入单项处理'};
    const reasons={cancelled:'已取消',invalidated:'条件改变',dependency:'前置项未完成',decision:'待重新判断',missing_receipt:'缺少回执'};
    detail.append(el('div','最近批次 · '+diag.last_batch.map(r=>[r.index+1,r.tool,reasons[r.reason]||labels[r.status],r.returncode==null?'':'退出码 '+r.returncode].filter(Boolean).join(' ')).join('；')))
   }
   if(measured){
    const attempts=diag.unsent_probes?'模型调用尝试':'模型';
    const probes=diag.cli_probe_ms||diag.unsent_probes?` · 含预检 ${seconds(diag.cli_probe_ms)}${diag.unsent_probes?`（未发送 ${diag.unsent_probes} 次）`:''}`:'';
    detail.append(el('div',`${attempts} ${diag.calls||0} 次 · 累计 ${seconds(diag.model_ms)} · 失败 ${diag.failures||0} 次${probes}`));
    if(diag.auxiliary_calls)detail.append(el('div','其中轻量辅助 '+diag.auxiliary_calls+' 次 · '+(diag.auxiliary_tokens||0)+' Token'));
    if(diag.direct_images||diag.delegated_images)detail.append(el('div',`带图请求回执 · 直发 ${diag.direct_images||0} 张次 · 委派 ${diag.delegated_images||0} 张次`));
    if(diag.generated_images)detail.append(el('div',`生图落盘 ${diag.generated_images} 张 · 随请求发送参考图 ${diag.generation_references||0} 张次`));
    if(diag.first_count)detail.append(el('div',`平均首字 ${seconds(diag.first_ms/diag.first_count)}（${diag.first_count} 次流式观测）`));
    if(diag.stream_count)detail.append(el('div',`首字后平均耗时 ${seconds(diag.generation_ms/diag.stream_count)}`));
    const cli=diag.turns?.findLast(t=>t.cli)?.cli;
    if(cli){
     const wait=cli.spawn_ms==null?'启动及等待 ':'启动 '+seconds(cli.spawn_ms)+' · 等待响应 ';
     detail.append(el('div',`最近 CLI · 准备 ${seconds(cli.prepare_ms)} · 能力检测 ${seconds(cli.probe_ms)} · ${wait}${seconds(cli.wait_ms)} · 结果处理 ${seconds(cli.parse_ms)}`),
      el('div',`推理强度 · 请求 ${cli.requested} · 传参 ${cli.actual}`))
    }
    const extra=[];
    const counts=diag.cache_counts;
    if(counts?.measured>0){
     const pct=(a,b)=>b?(100*a/b).toFixed(1)+'%':'未知';
     extra.push('已计量输入 '+counts.measured+' Token · 供应商确认命中 '+(counts.covered?counts.hits+' Token':'未知'),
      '供应商命中率 '+pct(counts.hits,counts.covered)+' · 计量覆盖率 '+pct(counts.covered,counts.measured))
    }else if(diag.measured_input>0)extra.push(`已计量输入 ${diag.measured_input} Token · 已知输入内缓存 ${diag.measured_cached||'未知'}`);
    const timed={db_read:'任务库读取',db_write:'任务库写入',assembly:'上下文组装',schedule:'分支调度',config:'配置检查',verification:'验收'};
    const totals=[['工具',diag.tool_ms],['请求准备',diag.prepare_ms],['会话排队',diag.queue_ms],
     ...Object.entries(diag.timings||{}).map(([k,v])=>[timed[k]||k,v*1000])];
    detail.append(el('div','各项为累计耗时，含并行和嵌套操作，不能相加计算总历时。'));
    const parts=totals.filter(([,ms])=>ms!=null).map(([label,ms])=>label+' '+seconds(ms));
    if(parts.length)detail.append(el('div',parts.join(' · ')));
    if(diag.run_seconds!=null)detail.append(el('div','运行区间合计（含区间内暂停，快照） '+seconds(diag.run_seconds*1000)));
    const age=(performance.now()-sampled)/1000;
    if(diag.time_by_state)detail.append(clockLine('div',delta=>Object.entries(diag.time_by_state)
     .filter(([k,v])=>v>=.001||k===diag.clock_state)
     .map(([k,v])=>k+' '+seconds((v+(k===diag.clock_state?age+delta:0))*1000)).join(' · '),!!diag.clock_state));
    if(diag.node_times?.length){
     const clocks=el('details');
     clocks.append(el('summary','员工计时'));
     for(const n of diag.node_times){
      clocks.append(clockLine('div',tick=>{
       const delta=n.phase_since?Math.max(0,diag.clock_sample-n.phase_since)+age+tick:0;
       const waits={...n.wait_seconds};
       if(n.phase&&n.phase!=='work')waits[n.phase]=(waits[n.phase]||0)+delta;
       const name=typeof room==='function'?room(n.room)?.name:n.room;
       return [(name||n.room),'工作 '+seconds(1000*(n.work_seconds+(n.phase==='work'?delta:0))),
       ...Object.entries(waits).map(([k,v])=>(({sub:'等待下属',queue:'排队',review:'等待审核'})[k]||k)+' '+seconds(v*1000))].join(' · ')
      },!!n.phase))
     }
     detail.append(clocks)
    }
    if(diag.audit?.length)detail.append(cacheAudit(diag.audit));
    const independent=diag.independent_cache_read_tokens??diag.cache_read_tokens;
    if(independent>0)extra.push(`独立缓存读取 ${independent} Token`);
    if(diag.reasoning_tokens>0)extra.push(`推理 ${diag.reasoning_tokens} Token`);
    if(extra.length)detail.append(el('div',extra.join(' · ')));
    const native=diag.turns?.findLast(t=>t.native?.calls>0)?.native;
    if(native)detail.append(el('div',`最近原生工具轮 · 调用 ${native.calls} 次 · 上报输出 ${native.output_tokens??'未知'} Token · 其中推理 ${native.reasoning_tokens??'未知'} Token · 同附文本 ${native.text_chars} 字符 · 参数 ${native.args_chars} 字符 · 解析后 ${native.parsed_chars} 字符`));
    const rejected=diag.rejected_batches>0?` · 入队前拒绝 ${diag.rejected_batches} 批`:'';
    const settled=queue?`已结算工具 ${(queue.success||0)+(queue.failed||0)} 次 · `:'';
    detail.append(el('div',`排队 ${seconds(diag.queue_ms)} · 请求准备 ${seconds(diag.prepare_ms)} · 工具计时 ${seconds(diag.tool_ms)}`),
     el('div',`${settled}计时记录 ${diag.tool_calls||0} 次 · 复用 ${diag.tool_reuses||0} 次 · 纠偏 ${diag.corrections||0} 次${rejected}`),
     el('div',`输入 ${diag.prompt_chars||0} 字符 · 输出 ${diag.output_chars||0} 字符 · 背景去重 ${diag.dedup_chars||0} 字符 · 节选省略 ${diag.trimmed_chars||0} 字符`));
    if(diag.same_version_reads||diag.restored_reads||diag.session_rebuilds)detail.append(el('div',`同版全文重读 ${diag.same_version_reads||0} 次 · 资料回填 ${diag.restored_reads||0} 次 · 会话重建 ${diag.session_rebuilds||0} 次`));
    if(diag.last_period)detail.append(el('div',`最近检测到 ${diag.last_period} 步重复`));
    if(diag.auto_recoveries)detail.append(el('div',`自动恢复 ${diag.auto_recoveries} 次`));
    if(diag.step_dedup_chars||diag.step_trimmed_chars)detail.append(el('div',`步骤层去重 ${diag.step_dedup_chars||0} 字符 · 裁剪 ${diag.step_trimmed_chars||0} 字符`));
    const lastTurn=diag.turns?.[diag.turns.length-1];
    if(lastTurn?.layers_tokens){
     const lt=lastTurn.layers_tokens;
     detail.append(el('div',`末轮分层 Token · L0-1 ${lt.L0_L1||0} · L2 ${lt.L2||0} · L3 ${lt.L3||0} · L4 ${lt.L4||0} · L5 预算 ${lt.L5_budget||0}（倍率 ${lastTurn.token_scale||1}）`));
     if(lastTurn.subtasks_inline||lastTurn.subtasks_summary)detail.append(el('div',`协作成果 · 内联 ${lastTurn.subtasks_inline||0} · 摘要 ${lastTurn.subtasks_summary||0}`));
    }
    for(const name of new Set([...Object.keys(diag.settled_tools||{}),...Object.keys(diag.tools||{})])){
     const row=diag.tools?.[name],count=diag.settled_tools?.[name];
     const items=[name];
     if(count)items.push(`已结算 ${count} 次`);
     if(!row)items.push('未单独计时');
     else{
      if(row.calls!==count)items.push(`计时 ${row.calls} 次`);
      items.push(seconds(row.ms))
     }
     detail.append(el('div',items.join(' · ')))
    }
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
 function management(bar,manage,rows,before,refresh,confirmAction,canvas,paused){
  bar.replaceChildren();manage.replaceChildren();bar.hidden=!paused;
  if(paused)bar.append(button('恢复全部画布任务',async()=>{
   if(!await confirmAction('恢复全部画布的任务和后台调度？'))return;
   await api('pause',{value:false});await refresh()
  },'primary'));
  manage.append(button('清空全员上下文',()=>clearContext(canvas,confirmAction),'danger'));
  const run=async(op,msg,data)=>{
   if(!await confirmAction(msg))return;
   const res=await api(op,{canvas,confirmed:true,...data});
   if(data.versions&&res.count!==Object.keys(data.versions).length)notify('状态已变化，部分任务已跳过');
   await refresh()
  };
  const batch=(op,label,items,msg)=>{
   if(items.length)manage.append(button(label,()=>run(op,msg+'（'+items.length+' 项）',{versions:Object.fromEntries(items.map(j=>[j.id,j.rev]))}),'danger'))
  };
  if(rows.some(j=>j.finished))manage.append(button('归档已结束',()=>run('archive_tasks','归档当前画布已结束的任务和历史聊天？成果和会话会保留。',{before})));
  batch('discard_failed','清理失败任务',rows.filter(j=>!j.finished&&!j.uncertain&&['失败','已中断'].includes(j.status)),'放弃续办并归档失败及中断任务？');
  batch('cancel_active','取消运行任务',rows.filter(canCancelActive),'取消当前画布运行、排队和冷却中的任务？已执行的操作不会撤销。');
 }
 function controls(host,refresh,confirmAction,canvas,rooms){
  // 列表的进度和管理操作分别更新；查询、定时任务及展开状态属于当前页面。
  const bar=el('div','','bar'),manage=el('div','','bar');
  const archive=el('details',''),query=el('input',''),list=el('div','');
  query.placeholder='搜索归档任务';query.maxLength=100;
  let seq=0,signature='';
  async function load(offset=0){
   const current=++seq;
   try{
    const res=await api('archived_tasks',{canvas,query:query.value,offset});
    if(seq!==current||!archive.isConnected)return;
    list.replaceChildren();
    if(!res.rows.length)list.append(el('div','暂无匹配记录'));
    for(const j of res.rows){
     const line=el('div','','bar');
     line.append(el('span',j.title+' · '+j.status),button('恢复',async()=>{
      await api('restore_task',{canvas,id:j.id});await poll();
      if(archive.isConnected&&current===seq)await load(res.rows.length===1&&offset?offset-50:offset)
     }));
     list.append(line)
    }
    if(offset)list.append(button('上一页',()=>load(offset-50)));
    if(res.more)list.append(button('下一页',()=>load(offset+50)))
   }catch(e){notify(e.message)}
  }
  archive.append(el('summary','批量管理与归档'),manage,query,button('搜索',()=>load()),list);
  query.onkeydown=e=>{if(e.key==='Enter'&&!e.isComposing){e.preventDefault();load()}};
  archive.ontoggle=()=>{if(archive.open)load()};
  host.append(bar,archive);
  pendingTimers(archive,canvas,confirmAction,rooms).catch(e=>{if(host.isConnected)notify(e.message)});
  return (rows,before,paused)=>{
   const next=JSON.stringify([paused,rows.map(j=>[j.id,j.rev,j.finished,j.status,j.uncertain,canCancelActive(j)])]);
   if(next===signature)return;
   signature=next;management(bar,manage,rows,before,refresh,confirmAction,canvas,paused)
  }
 }
 return {analysisPanel,aggregate,usageText,nodeClock,clock,clockText,group,status,progress,publicText,preview,title,summary,controls,running,retryable,problem,technical,diagnostics}
})();
