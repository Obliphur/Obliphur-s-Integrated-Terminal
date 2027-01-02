'use strict';
const assert=require('node:assert/strict');
const path=require('node:path');
const {chromium}=require('playwright');

// 只读取本地静态资源；拦截全部接口，连轮询也只返回测试快照。
async function check(page){
 const rooms=['main','one'].map((id,i)=>({id,name:i?'开发':'主管',profile:i?'demo':'',backup:'other',color:'jade',x:i*260,y:0}));
 const board={revision:1,rooms,edges:[['main','one']],areas:[],profiles:[{id:'demo',provider:'demo',name:'演示'}]};
 const base={id:'original',source:'main',target:'one',active:'one',done:true,finished:false,created:10,title:'原始任务',task:'',rev:0};
 let state={...base,status:'执行中',done:false},saved=[],nodes=[],detail={},changed=false;
 const actions=[],errors=[],queued=[],grants=[];let timers=0,details=0,unreads=0,catalogs=0;
 page.on('pageerror',err=>errors.push(err.message));
 await page.route('**/*',route=>{
  const req=route.request(),url=new URL(req.url());
  if(url.origin!=='http://localhost')return route.abort();
  if(url.pathname!=='/api'){
   const file=url.pathname==='/workflow'?'index.html':url.pathname.slice(1);
   if(!/^[\w-]+\.(js|css|html)$/.test(file))return route.abort();
   return route.fulfill({path:path.join(__dirname,'../orchestra',file)})
  }
  const data=req.postDataJSON(),send=json=>route.fulfill({json});
  switch(data.op){
   case 'board':return send({board,catalog:{rows:[],version:1},available:['demo'],paused:false});
   case 'jobs':return send({jobs:[state],paused:false,unread:2,catalog_changed:false});
   case 'unread':unreads++;return send(0);
   case 'catalog':catalogs++;return send({unchanged:true});
   case 'timers':timers++;return send([]);
   case 'metrics':{
    const usage={in_tokens:198103,out_tokens:17071,total_tokens:215174,cached_tokens:0,cost_est:0.249316};
    return send({overview:{...usage,tasks_total:2,tasks_completed:2,total_calls:22,avg_calls_per_task:11,
     inflight_calls:1,parallel_batches:1,cache_read_tokens:16892},rooms:[{...usage,name:'主管'}],profiles:[],
     tasks:[{...usage,name:'开发',cache_read_tokens:16892,cache_hits:0,cache_covered:13000}]})
   }
   case 'queue':queued.push(data);return send({id:'msg'+queued.length});
   case 'room_dialog':return send({rows:[{user:'只读消息',task_id:state.id,source:'main',target:'one'}]});
   case 'save_board':return send({...data.board,revision:data.board.revision+1});
   case 'history':return send(saved);
   case 'org_diff':return send({changed,escalated:changed,uncertain:state.uncertain,rev:state.rev});
   case 'task_detail':details++;return send({state,nodes,runs:[],events:[],...detail});
   case 'approve':grants.push(data);return send({id:state.id});
   case 'revoke_approvals':
    grants.push(data);state={...state,rev:state.rev+1,scoped_approvals:0};return send({id:state.id});
   case 'respond':case 'retry':case 'interject':
    actions.push(data);return send({id:state.id});
   default:errors.push(data.op);return route.abort()
  }
 });
 await page.goto('http://localhost/workflow#isolated');
 await page.waitForFunction(()=>polledOnce&&!polling);
 assert.deepEqual(await page.evaluate(()=>{
  const old=jobs;
  try{
   const failed={id:'prior',done:true,status:'失败',active:'one',target:'one',room_states:{one:{kind:'error'}}};
   jobs=[failed];
   const idle=getRoomLiveState('one').kind;
   jobs.push({id:'new',status:'执行中',active:'one',room_states:{one:{kind:'tool'}}});
   return [idle,getRoomLiveState('one').kind,!!intervention(failed),!!intervention({...failed,active:'indirect'}),
           !!intervention({...failed,active:'indirect',uncertain:true})];
  }finally{jobs=old}
 }),['idle','tool',true,false,true]);
 const feed=page.locator('.feed'),tools=page.locator('#tools'),prompt=page.locator('.modalPrompt');
 const btn=(root,name)=>root.getByRole('button',{name,exact:true});
 const press=(root,name)=>btn(root,name).click();
 const update=async(status,fields={})=>{
  state={...base,rev:state.rev+1,status,...fields};
  await page.waitForFunction(()=>!polling);
  await page.evaluate(async()=>{await poll();await windows.get('main').history()});
  await page.waitForFunction(rev=>jobs[0].rev===rev,state.rev)
 };
 const write=async(label,message)=>{
  if(!await page.isVisible('.chatLink'))await press(feed,label);
  await page.waitForSelector('.chatLink');await page.fill('.panel textarea',message);await page.click('.panel [data-act=send]');
  await page.waitForFunction(()=>!document.querySelector('.panel textarea').readOnly||!!document.querySelector('.modalPrompt'))
 };
 const sent=async count=>{
  await page.waitForFunction(()=>!polling&&!document.querySelector('.panel textarea').readOnly&&!document.querySelector('.modalPrompt,button[data-pending]'));
  assert.equal(actions.length,count);return actions.at(-1)
 };
 nodes=[{id:'direct',source:'main',target:'one',state:'执行中',message:base.title},
        {id:'child',source:'another',target:'one',state:'执行中',message:'下级节点'}];
 saved=[1,2].map(timestamp=>({timestamp,task_id:state.id,user:'消息'+timestamp,answer:'记录',status:'已答复'}));
 await page.click('#main');await page.fill('.panel textarea','未发送的草稿');
 await btn(feed,'补充指示').waitFor();
 assert.equal(await feed.locator(':scope > button.readDoc').count(),1);
 await write('补充指示','  接着检查  ');
 assert.deepEqual(await sent(1),{op:'interject',canvas:'default',id:base.id,node:'direct',target:'one',message:'接着检查'});
 await update('执行中',{done:false,scoped_approvals:2});
 await page.fill('.panel textarea','撤销本任务授权');
 const revoked=page.waitForResponse(r=>r.url().endsWith('/api')&&r.request().postDataJSON()?.op==='revoke_approvals');
 await page.click('.panel [data-act=send]');await revoked;
 await page.waitForFunction(()=>!document.querySelector('.panel textarea').readOnly);
 assert.deepEqual(grants.at(-1),{op:'revoke_approvals',canvas:'default',id:base.id,rev:state.rev-1});
 assert.equal(queued.length,0);assert.equal(actions.length,1);
 await page.fill('.panel textarea','未发送的草稿');
 nodes.push({...nodes[0],id:'other'});
 await press(feed,'补充指示');await sent(1);
 assert.match(await page.innerText('#notice'),/无法直接插话/);
 saved=[];nodes=[];
 await update('待确认',{question:'需要选哪个文件？',confirmation:true});
 await write('答复','第一个');
 assert.deepEqual(await sent(2),{op:'respond',canvas:'default',id:base.id,rev:state.rev,message:'第一个'});
 await update('已中断',{uncertain:true,error:'写入文件 · 原始细节',needs_renew:true});
 assert.match(await feed.innerText(),/待核实/);
 assert.doesNotMatch(await feed.innerText(),/原始细节/);
 await feed.getByText('技术信息',{exact:true}).click();assert.match(await feed.innerText(),/原始细节/);
 await write('补充指示并继续','   ');await sent(2);
 for(const decision of ['取消','已执行','未执行']){
  await write('补充指示并继续','先核对现有结果');
  await press(prompt,'已核实');await press(prompt,decision);
  if(decision==='取消'){await sent(2);continue}
  await press(prompt,'延长并继续');
  const a=await sent(decision==='已执行'?3:4);
  assert.deepEqual([a.op,a.id,a.rev,a.message,a.verified,a.applied,a.renew],['retry',base.id,state.rev,'先核对现有结果',true,decision==='已执行',true])
 }
 assert.equal(await page.inputValue('.panel textarea'),'未发送的草稿');
 await update('预算挂起',{question:'预算不足'});
 assert.equal(await feed.getByRole('button').count(),1);
 await feed.locator('button.readDoc').click();await btn(tools,'更新预算并继续').waitFor();
 assert.equal(await btn(tools,'答复').count(),0);await page.keyboard.press('Escape');
 await update('等待授权',{approval:{id:'auth',title:'写入文件',detail:'待写入内容'}});
 assert.match(await page.innerText('#approval'),/待写入内容/);
 await page.click('#later');assert.equal(await feed.getByRole('button').count(),1);
 await feed.locator('button.readDoc').click();await press(tools,'查看授权');await page.click('#later');
 await page.keyboard.press('Escape');await sent(4);
 const approval=page.locator('#approval'),full=page.locator('#approvalDetail'),toggle=page.locator('#approvalToggle');
 const approve=async(a,task_scope=false)=>{
  await press(approval,task_scope?'允许并不再询问同类请求':'仅允许此次');await approval.waitFor({state:'hidden'});
  assert.deepEqual(grants.at(-1),{op:'approve',canvas:'default',id:state.id,rev:state.rev,accept:true,task_scope,approval:a.id})
 };
 const request=async(a,active='one')=>{await update('等待授权',{approval:a,active});await approval.waitFor()};
 const command={id:'program',title:'确认高风险程序操作',reason:'命令涉及删除或清理文件，请核对实际目标。',detail:'C:\\项目 甲\n'+JSON.stringify(['python.exe','-c','原始参数'.repeat(140)])};
 await request(command);
 assert.match(await approval.innerText(),/高风险/);assert.match(await approval.innerText(),/删除或清理文件/);
 assert.match(await page.innerText('#approvalTarget'),/python\.exe.*\n.*项目 甲/);
 assert.doesNotMatch(await approval.innerText(),/原始参数/);assert.ok(await page.isHidden('#allowTask'));
 assert.equal(await toggle.getAttribute('aria-expanded'),'false');await toggle.click();
 assert.equal(await full.textContent(),command.detail);await page.evaluate(()=>poll());assert.ok(await full.isVisible());
 await toggle.click();assert.ok(await full.isHidden());await page.click('#later');
 const parallel={...command,id:'branch',owner:'child',applicant:'并行算法员工'};
 await update('执行中',{done:false,approval:parallel});await approval.waitFor();
 assert.equal(await page.innerText('#approvalWho'),'申请员工：并行算法员工');
 await toggle.click();await update('执行中',{done:false,approval:parallel,calls:7});
 assert.ok(await full.isVisible());assert.equal(await full.textContent(),parallel.detail);
 await approve(parallel);
 await request({...command,id:'unknown',detail:'未知格式\n请核对全部参数'});
 assert.ok(await full.isVisible());assert.ok(await toggle.isHidden());await page.click('#later');
 const mem={id:'once',title:'存入 开发 的工作记忆？',detail:'新的记忆内容'.repeat(100)};
 await request(mem);assert.ok(await full.isHidden());assert.ok(await page.isHidden('#allowTask'));
 assert.doesNotMatch(await approval.innerText(),/删除或清理文件/);await approve(mem);
 const scoped={id:'repeat',title:'运行 OIT 自检',detail:'python checks/demo.py\n将以当前用户权限运行本地项目代码。',scope:'entry',scope_label:'仅该员工复测 demo.py',applicant:'临时员工'};
 await request(scoped,'temporary');assert.match(await approval.innerText(),/仅该员工复测 demo.py/);
 assert.equal(await page.innerText('#approvalWho'),'申请员工：临时员工');
 assert.match(await page.innerText('#approvalRisk'),/高风险.*项目代码/);assert.doesNotMatch(await approval.innerText(),/客户端/);
 await approve(scoped,true);
 const download={...scoped,id:'jar',title:'下载文件',scope_label:'仅该员工从 https://repo.example.org 下载依赖包到 D1，不覆盖、不执行',detail:'https://repo.example.org/demo.jar\n新建：D1/demo.jar'};
 await request(download);assert.match(await page.innerText('#approvalScope'),/repo\.example\.org/);
 assert.match(await page.innerText('#approvalRisk'),/下载.*新建/);assert.ok(await page.isHidden('#approvalDetail'));
 await toggle.click();assert.equal(await full.textContent(),download.detail);await approve(download,true);
 const project={...download,id:'project',project_scopes:['a','b'],scope_label:'项目依赖 · 开发、测试\nhttps://repo.example.org\nhttps://hash.example.org'};
 await request(project);assert.equal(await page.innerText('#allowTask'),'允许本任务所列下载范围');
 assert.match(await page.innerText('#approvalScope'),/hash\.example\.org/);await approve(project);
 await request({...project,id:'team',shared_downloads:true});await page.click('#allowTask');await approval.waitFor({state:'hidden'});
 assert.equal(grants.at(-1).approval,'team');assert.equal(grants.at(-1).task_scope,true);
 const once={...scoped,id:'repeat-once'};await request(once);assert.equal(await page.innerText('#approvalWho'),'申请员工：开发');await approve(once);
 await request({id:'client',title:'客户端申请',detail:'原客户端参数',scope:'client'});
 assert.ok(await full.isVisible());assert.match(await approval.innerText(),/本机权限/);
 assert.ok(await page.isHidden('#allowTask'));await page.evaluate(()=>$('allowTask').click());assert.ok(await approval.isVisible());
 assert.doesNotMatch(await approval.innerText(),/仅该员工复测/);await page.click('#later');
 const diff='MISSING → '+'a'.repeat(64)+'\n--- /dev/null\n+++ password.txt\n@@ -0,0 +1 @@\n+完整差异内容\n';
 for(const name of ['core.js','index.html']){
  const detail=diff.replace('password.txt',name);
  await request({id:name,title:'写入文件 C:\\'+name,detail});
  assert.match(await approval.innerText(),/新建文件/);assert.doesNotMatch(await approval.innerText(),/覆盖/);
  assert.ok(await full.isHidden());assert.equal(await page.innerText('#approvalPreview'),'完整差异内容');
  assert.doesNotMatch(await approval.innerText(),/MISSING|dev\/null|aaaaaaa/);
  await toggle.click();assert.ok((await full.textContent()).endsWith(detail));assert.ok(await full.isVisible());
  assert.ok(await page.isHidden('#allowTask'));await page.click('#later')
 }
 await request({id:'replace',title:'写入文件 C:\\core.js',detail:diff.replace('MISSING','b'.repeat(64)).replace('/dev/null','core.js').replace('password.txt','core.js')});
 assert.match(await approval.innerText(),/覆盖/);assert.ok(await full.isVisible());await page.click('#later');
 for(const [id,title,detail] of [['sensitive','写入文件 C:\\password.txt',diff],['patch','批量应用补丁',diff+diff],['merged','写入文件 C:\\demo.txt','三方合并\n'+diff.replace('password','demo')]]){
  await request({id,title,detail,applicant:'开发'});assert.ok(await full.isVisible());assert.equal(await full.textContent(),detail);assert.ok(await page.isHidden('#allowTask'));await page.click('#later')
 }
 console.log('授权目标、风险、完整命令与复用范围，单次及本任务授权请求、旧客户端兼容 OK');
 const raw='空转：重复操作 <img src=x> 原始细节';
 await update('失败',{error:raw});changed=true;
 await page.evaluate(()=>board.profiles.push({id:'other',provider:'demo',name:'可用备用'},{id:'missing',provider:'invalid',name:'已失效'}));
 nodes=[{id:'direct',target:'one',state:'失败',error:raw,message:base.title,calls:1,directory:'D:/原始目录'}];
 detail={diagnostics:{calls:1,model_ms:1000,tools:{list_files:{calls:1,ms:128}}},tool_queue:{pending:1,running:2,success:3,failed:4,skipped:5}};
 await page.click('#tasks');assert.equal(await page.locator('#jobRows .taskRow button').count(),1);
 await tools.locator('.taskTitle').click();await btn(tools,'核对并调整').waitFor();
 assert.equal(await tools.getByText('组织调整',{exact:true}).count(),0);
 await press(tools,'更换模型');await prompt.locator('select').waitFor();
 assert.deepEqual(await prompt.locator('option').allTextContents(),['可用备用（备用）']);
 await press(prompt,'取消');await sent(4);
 assert.match(await tools.innerText(),/任务空转/);assert.match(await tools.innerText(),/权限扩大/);
 assert.doesNotMatch(await tools.innerText(),/原始细节|原始目录|工具队列/);
 assert.equal(await tools.locator('img').count(),0);
 await tools.locator('.taskMore>summary').click();await tools.getByText('技术信息',{exact:true}).click();assert.ok((await tools.innerText()).includes(raw));
 assert.equal(await tools.getByText(/list_files/).count(),0);
 const diag=tools.getByText('任务诊断',{exact:true});await diag.click();await tools.getByText(/list_files/).waitFor();
 assert.match(await tools.innerText(),/待执行 1 · 执行中 2 · 成功 3 · 失败 4 · 跳过 5/);
 await diag.click();await diag.click();assert.equal(await tools.getByText(/list_files/).count(),1);
 assert.equal(await btn(tools,'重建上下文').count(),0);assert.equal(await btn(tools,'切换备用').count(),0);
 changed=false;nodes=[];detail={diagnostics:{calls:1}};
 await update('失败',{error:'上下文超出模型上限'});await btn(tools,'重建上下文').waitFor();
 await tools.getByText(/模型 1 次/).waitFor();assert.doesNotMatch(await tools.innerText(),/工具队列/);
 await press(tools,'重建上下文');assert.equal((await sent(5)).rebuild,true);
 await update('冷却重试中',{error:'上游限流（429）',resume_at:Date.now()/1000+120});
 await feed.locator('button.readDoc').click();await btn(tools,'立即重试').waitFor();assert.match(await tools.innerText(),/自动重试/);
 await press(tools,'切换备用');await press(prompt,'切换');assert.equal((await sent(6)).backup,true);
 await update('已完成',{finished:true});assert.equal(await feed.getByRole('button').count(),0);
 await page.evaluate(()=>{$('tools').close();windows.get('main').applyDraft({message:'验收任务',criterion:'附上依据'})});
 const send=async()=>{await page.click('.panel [data-act=send]');await page.waitForFunction(()=>!windows.get('main').input.value&&!polling)};
 await send();await page.fill('.panel textarea','普通消息');await send();
 assert.deepEqual(queued.map(q=>q.criterion),['附上依据','']);
 assert.ok(await page.evaluate(()=>windows.get('main').snapshot()===null));
 assert.deepEqual(await page.evaluate(()=>{
  const node=el('div','');rich(node,'预估 $0.50 / 上限 $1.00 和 $x^2$\n\x60\x60\x60python\nprint(1)\n\x60\x60\x60');
  return [node.firstChild.textContent,node.querySelector('sup').textContent,node.querySelector('pre').textContent]
 }),['预估 $0.50 / 上限 $1.00 和 ','2','print(1)\n']);
 const stage={title:'整理结果',status:'进行中',note:'准备复核'};
 nodes=[{id:'root',source:'main',target:'one',state:'执行中',message:'用户完整要求',tool_names:['run_program'],live_op:'执行命令 · 参数甲',recent_ops:['python old.py']},
        {id:'child',parent:'root',target:'one',state:'受阻',message:'内部指令',output:'内部输出',error:'未找到程序 · 错误原文'}];
 detail={work_plan:{stages:[stage,{title:'验证',status:'已完成',note:'python verify.py'}]},runs:[[10,'执行历史']],events:['命令流水'],
         timeline:[{kind:'progress_report',actor:'开发',stamp:10,summary:'旧汇报'}],criterion:'原始条件'};
 const usage={used:72000,window:1000000,limit:250000,estimated:false};
 const meter=page.locator('.chatPanel .handle .contextMeter');
 assert.equal(await meter.isVisible(),false);
 await update('执行中',{done:false,calls:3,total_tokens:6480,preview:'仅工具输出',title:'run_program 原始命令',message:'用户完整要求',scoped_approvals:2,room_states:{one:{kind:'tool',op:'运行 · 命令原文',context_usage:usage}}});
 assert.ok(await meter.isVisible());
 assert.equal(await meter.locator('.contextValue').innerText(),'7.2%');
 assert.match(await meter.getAttribute('aria-valuetext'),/72,000 \/ 1,000,000 Token.*压缩线 25%/);
 assert.equal(await page.locator('.node[data-id=one] .contextMeter').getAttribute('title'),await meter.getAttribute('title'));
 assert.ok(await meter.evaluate(m=>{
  const track=m.querySelector('.contextTrack'),w=track.clientWidth;
  return w>0&&Math.abs(parseFloat(getComputedStyle(track,'::before').width)/w-.072)<.01&&
    Math.abs(parseFloat(getComputedStyle(track,'::after').left)+1-w*.25)<1
 }));
 const stream=feed.locator('.chatProgress > span.preview');
 assert.equal(await stream.textContent(),'');assert.doesNotMatch(await feed.innerText(),/命令原文|仅工具输出/);
 await feed.locator('button.chatProgress').click();
 await tools.locator('.taskWork .workPreview').waitFor();
 assert.match(await tools.locator('.workPreview').innerText(),/1 项待跟进/);
 await tools.locator('.taskWork>summary').click();
 assert.ok(await tools.locator('.workPreview').isHidden());
 const work=tools.locator('.taskWork'),more=tools.locator('.taskMore');
 assert.equal(await tools.locator('.contextMeter .contextValue').innerText(),'7.2%');
 assert.equal(await work.locator('.stageList progress').getAttribute('value'),'1');
 assert.match(await work.innerText(),/工作摘要/);assert.match(await work.innerText(),/阶段进度 1\/2/);
 assert.match(await work.innerText(),/准备复核/);assert.match(await work.innerText(),/受阻.*工具无法启动/);
 assert.doesNotMatch(await tools.innerText(),/原始条件|用户完整要求|run_program|命令|内部|旧汇报|执行历史|错误原文|python|撤销本任务授权/);
 assert.ok(await btn(tools,'补充指示').isVisible());await more.locator(':scope > summary').click();
 assert.match(await work.innerText(),/1 名员工参与/);assert.match(await more.innerText(),/3 次调用/);assert.match(await more.innerText(),/6480 Token/);
 await more.getByText('原始任务',{exact:true}).click();assert.match(await more.innerText(),/用户完整要求/);
 await more.getByText('完整阶段记录',{exact:true}).click();assert.match(await more.innerText(),/python verify.py/);
 await more.getByText('节点记录',{exact:true}).click();assert.match(await more.innerText(),/内部指令/);assert.match(await more.innerText(),/参数甲/);
 await more.getByText('最近操作',{exact:true}).click();assert.match(await more.innerText(),/python old.py/);
 await more.getByText('工具 · 1 项',{exact:true}).click();assert.match(await more.innerText(),/run_program/);
 await more.getByText('历史记录',{exact:true}).click();for(const text of ['执行历史','命令流水','旧汇报'])assert.ok((await more.innerText()).includes(text));
 // 与实测相同：状态仍是执行中，但新增并行成员、调用、用量和时间线。不能靠重开详情刷新。
 const scroll=await tools.evaluate(d=>{
  d.querySelector('[data-fold="nodes"] summary').focus({preventScroll:true});d.scrollTop=85;return d.scrollTop
 });
 assert.ok(scroll>0);
 nodes.push({...nodes[0],id:'design',parent:'root',target:'design',state:'执行中',live_op:'编写页面'});
 nodes[1]={...nodes[1],target:'algorithm',state:'执行中',error:''};
 detail.timeline.push({kind:'parallel_started',actor:'开发',stamp:11,summary:'本轮新汇报'});
 detail.diagnostics={tool_calls:21,rejected_batches:2,cache_read_tokens:42005,independent_cache_read_tokens:41365,
  cache_counts:{measured:1000,covered:800,hits:640},audit:[
   {turn:1,sent:'key',ms:123,change:'current',change_span:[256,512],common:800,covered:800,hits:640,measured:800,positive:1},
   {turn:2,sent:'none',ms:234,fallback:true,fallback_reason:'remembered',covered:0,measured:200,missing:1}],
  direct_images:1,delegated_images:2,generated_images:1,generation_references:2,reasoning_tokens:3630,tools:{list_files:{calls:21,ms:180}},
  calls:7,failures:1,unsent_probes:1,cli_probe_ms:14200,same_version_reads:2,restored_reads:3,session_rebuilds:1,
  settled_tools:{list_files:21,update_plan:4,dispatch_plan:1},turns:[{cli:{prepare_ms:100,probe_ms:2200,spawn_ms:40,wait_ms:3000,parse_ms:100,requested:'high',actual:'默认'},native:{calls:3,output_tokens:5418,reasoning_tokens:836,text_chars:15,args_chars:327,parsed_chars:399}},{native:{calls:0}}]};
 detail.tool_queue={success:26};
 const active={done:false,calls:7,total_tokens:25420,scoped_approvals:2,room_states:{one:{kind:'waiting_sub',progress:'0/2'}}};
 await update('执行中',active);await tools.locator(`.taskDetail[data-rev="${state.rev}"]`).waitFor();
 assert.equal(await tools.evaluate(d=>d.scrollTop),scroll);
 assert.ok(await page.evaluate(()=>document.activeElement.matches('[data-fold="nodes"] summary')));
 assert.match(await work.innerText(),/3 名员工参与/);assert.match(await more.innerText(),/7 次调用/);
 assert.match(await more.innerText(),/25420 Token/);assert.match(await more.innerText(),/本轮新汇报/);
 assert.match(await tools.innerText(),/等待协作 · 0\/2/);assert.match(await tools.innerText(),/编写页面/);
 const beforeSync=details;
 await update('执行中',{...active,rev:state.rev,room_states:{...active.room_states,design:{node_id:'design',kind:'queued',op:'排队中'}}});
 assert.match(await work.locator('[data-node="design"]').innerText(),/排队中/);
 await update('执行中',{...active,rev:state.rev,room_states:{...active.room_states,design:{node_id:'design',kind:'tool',node_state:'执行中',op:'核对页面'}}});
 assert.match(await work.locator('[data-node="design"]').innerText(),/核对页面/);
 assert.equal(details,beforeSync);
 await diag.click();await tools.getByText(/已结算工具 26 次 · 计时记录 21 次/).waitFor();
 assert.match(await more.innerText(),/update_plan · 已结算 4 次 · 未单独计时/);
 assert.match(await more.innerText(),/纠偏 0 次 · 入队前拒绝 2 批/);
 assert.match(await more.innerText(),/独立缓存读取 41365 Token · 推理 3630 Token/);
 assert.match(await more.innerText(),/供应商确认命中 640 Token · 供应商命中率 80.0% · 计量覆盖率 80.0%/);
 const audit=tools.getByText('逐轮缓存与用时',{exact:true});await audit.click();
 await tools.getByLabel('缓存参数',{exact:true}).selectOption('none');
 assert.match(await more.innerText(),/供应商命中率 未知 · 覆盖率 0.0%/);
 assert.match(await more.innerText(),/沿用参数回退 · 未上报/);
 await tools.getByLabel('缓存参数',{exact:true}).selectOption('key');
 await tools.getByText(/第 1 轮 · 缓存键 · 命中 640/).click();
 assert.match(await more.innerText(),/本地共同前缀 约 800 Token · 首处变化 当前工作（段内偏移 256–512 字符）/);
 await audit.click();
 assert.match(await more.innerText(),/直发 1 张次 · 委派 2 张次/);
 assert.match(await more.innerText(),/生图落盘 1 张 · 随请求发送参考图 2 张次/);
 assert.match(await more.innerText(),/调用 3 次 · 上报输出 5418 Token · 其中推理 836 Token · 同附文本 15 字符 · 参数 327 字符 · 解析后 399 字符/);
 assert.match(await more.innerText(),/能力检测 2.20 秒 · 启动 0.04 秒/);
 assert.match(await more.innerText(),/含预检 14.20 秒（未发送 1 次）/);
 assert.match(await more.innerText(),/同版全文重读 2 次 · 资料回填 3 次 · 会话重建 1 次/);
 assert.match(await more.innerText(),/请求 high · 传参 默认/);
 assert.equal(await tools.locator('.taskActions button').count(),1);
 await press(tools,'补充指示');
 const recipient=prompt.getByLabel('接收人');assert.equal(await recipient.inputValue(),'root');
 await recipient.selectOption('design');await prompt.locator('textarea').fill('核对页面');
 const delivered=page.waitForResponse(r=>r.url().endsWith('/api')&&r.request().postDataJSON()?.op==='interject');
 await press(prompt,'发送');await delivered;
 assert.deepEqual(actions.at(-1),{op:'interject',canvas:'default',id:state.id,target:'design',node:'design',message:'核对页面'});
 const fetched=details;await page.evaluate(()=>poll());assert.equal(details,fetched);
 assert.equal(await page.textContent('#inbox'),'收件箱 2');assert.equal(unreads,0);assert.equal(catalogs,0);
 console.log('并行详情同状态刷新、展开焦点与滚动、原生诊断、合并轮询 OK');
 const rev=state.rev;await press(more,'撤销本任务授权');await tools.locator(`.taskDetail[data-rev="${rev+1}"]`).waitFor();
 assert.deepEqual(grants.at(-1),{op:'revoke_approvals',canvas:'default',id:state.id,rev});
 assert.equal(await btn(tools,'撤销本任务授权').count(),0);assert.match(await more.innerText(),/旧汇报/);
 nodes[0]={...nodes[0],state:'已完成',output:'统一结论'};
 nodes[1]={...nodes[1],state:'已完成',output:'原始员工结果'};
 Object.assign(detail.diagnostics,{clock_sample:300,node_times:[
  {id:'root',room:'one',work_seconds:20,spans:[['work',10,30],['sub',30,90]]},
  {id:'child',room:'algorithm',work_seconds:40,spans:[['work',35,75]]}],
  turn_usage:[{node:'child',room:'algorithm',calls:2,tokens:250,covered:100,hits:25,measured:200,estimated:0}]});
 detail.ended=300;detail.diagnostics.wall_seconds=detail.ended-base.created;detail.file_revisions=[{rel_path:'core.js'}];
 await update('已完成',{finished:true,scoped_approvals:1});await tools.locator(`.taskDetail[data-rev="${state.rev}"]`).waitFor();
 assert.equal(await tools.getByText('撤销本任务授权',{exact:true}).count(),0);
 assert.match(await tools.innerText(),/总历时 4分50秒/);assert.match(await tools.innerText(),/变更文件 · core.js/);
 assert.doesNotMatch(await tools.innerText(),/原始员工结果/);
 const analysis=work.locator('.taskAnalysis');
 await analysis.locator(':scope > summary').click();
 await analysis.getByText('按员工统计',{exact:true}).click();
 assert.match(await analysis.innerText(),/250 Token · 缓存命中 25.0% · 计量覆盖 50.0%/);
 assert.equal(await analysis.locator('.timeTrack').count(),2);
 assert.equal(await analysis.locator('.timeSpan').count(),3);
 await analysis.locator('.bar button').nth(1).click();
 const child=tools.locator('.nodeDetail');
 assert.match(await child.innerText(),/原始交付[\s\S]*原始员工结果/);
 assert.match(await child.innerText(),/内部指令/);
 assert.match(await child.innerText(),/工作 40秒/);
 assert.match(await child.innerText(),/250 Token/);
 nodes.push({id:'leaf',parent:'child',target:'design',state:'受阻',output:'未完成验证',message:'回归检查'});
 await update('已完成',{finished:true});
 await child.locator('[data-node="leaf"]').click();
 assert.match(await child.innerText(),/回归检查[\s\S]*未完成验证/);
 await press(child,'‹ 返回');assert.match(await child.innerText(),/原始员工结果/);
 await press(child,'‹ 返回');assert.ok(await work.isVisible());
 assert.match(await analysis.innerText(),/缓存命中 25.0%/);
 await work.locator('[data-node="child"]').click();await press(child,'‹ 返回');
 assert.deepEqual(await page.evaluate(()=>{
  const old={id:'a',parent:'p',target:'one',state:'受阻'},b={...old,id:'b',state:'已完成'};
  const count=()=>TaskCenter.summary({},[old,b],[]).issues.map(n=>n.id);
  const unrelated=count();b.previous_task_id='a';const pending=count();b.review_status='已验收';
  return [unrelated,pending,count()]
 }),[['a'],['b'],[]]);
 assert.doesNotMatch(await tools.innerText(),/原始员工结果/);
 await page.keyboard.press('Escape');nodes=[];detail={};
 for(const preview of ['{"tool":"run_program","args":{}','工具 · read_file','python -c "print(0)"']){
  await update('执行中',{done:false,preview});assert.equal(await stream.textContent(),'')
 }
 await update('执行中',{done:false,room_states:{one:{kind:'thinking',context_usage:{...usage,limit:150000,used:152000,estimated:true}}}});
 assert.equal(await meter.locator('.contextValue').innerText(),'≈15.2%');
 assert.match(await meter.getAttribute('aria-valuetext'),/压缩线 15%/);
 assert.deepEqual(await page.evaluate(()=>{
  const w=windows.get('main'),m=w.node.querySelector('.contextMeter'),h=w.node.querySelector('.handle');
  const width=w.node.style.width;
  w.node.style.width='360px';
  const fit=h.scrollWidth<=h.clientWidth&&h.querySelector('h2').clientWidth>0;
  w.node.style.width=width;
  board.rooms.push({...room('one'),id:'second',name:'另一位'});board.edges.push(['main','second']);
  try{
   w.officeRecipients(['second']);const switched=m.hidden;
   w.officeRecipients(['one','second']);const group=m.hidden;
   w.officeRecipients(['one']);return [fit,switched,group,!m.hidden]
  }finally{board.rooms.pop();board.edges.pop();w.refresh()}
 }),[true,true,true,true]);
 await page.evaluate(()=>windows.get('main').history());
 assert.ok(await meter.evaluate(m=>m.classList.contains('atLimit')));
 await update('执行中',{done:false,room_states:{one:{kind:'thinking',context_usage:{...usage,used:18000,limit:0}}}});
 assert.equal(await meter.locator('.contextValue').innerText(),'1.8%');
 assert.match(await meter.getAttribute('title'),/自动压缩已关闭/);
 assert.ok(await meter.evaluate(m=>!m.classList.contains('atLimit')));
 saved=[{timestamp:1,user:'上次对话',answer:'已答复',context_usage:usage}];
 await update('已完成',{finished:true});assert.equal(await meter.locator('.contextValue').innerText(),'7.2%');
 saved=[];
 await update('执行中',{done:false,preview:'流式预览',room_states:{one:{kind:'tool',op:'处理中'}}});
 assert.equal(await meter.isVisible(),false);
 console.log('上下文占用条：实际占比、估算与压缩刻度、空闲和无数据 OK');
 assert.equal(await stream.textContent(),'流式预览');
 await update('执行中',{done:false,batch_targets:['one'],preview:'命令：git status'});
 assert.equal(await page.textContent('.chatPanel [data-act=stream]'),'');
 await update('执行中',{done:false,batch_targets:['one'],preview:'公开回复'});
 assert.equal(await page.textContent('.chatPanel [data-act=stream]'),'公开回复');
 console.log('工作阶段与摘要、节点和历史折叠、任务授权撤销、单聊与群发预览 OK');
 await page.evaluate(()=>{windows.get('main').close();openPanel('one')});
 await page.locator('.chatPanel:visible .chatProgress').waitFor();
 assert.equal(await page.locator('.chatPanel:visible .chatGuide').count(),0);
 await page.evaluate(()=>{windows.get('one').close();openNewCanvas('import')});
 assert.equal(await tools.locator('.tabBar .chosen').innerText(),'手动新建');
 await page.evaluate(()=>newCanvas(board,false,'仍在运行'));
 assert.match(await page.innerText('#notice'),/请等待任务完成/);
 await page.keyboard.press('Escape');
 const before=timers;await page.click('#tasks');await page.waitForSelector('#jobControls summary');
 await update('执行中',{done:false,calls:2});await update('执行中',{done:false,calls:3});
 assert.equal(timers,before+1);
 await page.keyboard.press('Escape');await update('已完成',{finished:true});
 await page.evaluate(async()=>{for(let k=0;k<5;k++)await poll()});
 assert.equal(await page.evaluate(()=>pollDelay),6000);
 await canvasGuards(page);
 await page.setViewportSize({width:850,height:610});
 await page.evaluate(()=>openMetrics());
 const ledger=tools.locator('.resourceBox');
 assert.match(await ledger.innerText(),/215174 Token · 任务独立缓存读取 16892 Token/);
 assert.doesNotMatch(await ledger.innerText(),/本地估算|美元|0[.]249316/);
 const cards=await page.innerText('.metricCards');
 assert.match(cards,/已结算调用\s*22/);assert.match(cards,/调用中\s*1/);assert.doesNotMatch(cards,/会议次数/);
 await ledger.locator('summary').click();
 await page.waitForFunction(()=>{
  const row=document.querySelector('.usageScroll tr:nth-child(2)');
  return row&&row.getBoundingClientRect().bottom<=$('tools').getBoundingClientRect().bottom;
 });
 assert.match(await ledger.innerText(),/输入内缓存[\s\S]*未知/);
 await press(ledger,'任务');
 assert.match(await ledger.innerText(),/0\.0%/);
 assert.match(await ledger.innerText(),/独立缓存读取[\s\S]*开发[\s\S]*16892/);
 console.log('850×610 评价页可见明细、已结算和在途调用、两类缓存、无美元估算 OK');
 assert.deepEqual(errors,[])
}
async function canvasGuards(page){
 await page.evaluate(()=>{
  board.areas=[{...freshArea(),x:40,y:150,w:350,h:160}];draw();
  jobs=[{id:'sample',target:'one',active:'one',message:'指令'.repeat(1600),status:'执行中'}];
  openInspector('one');$('inspector').querySelector('.instruction').open=true
 });
 const inspector=page.locator('#inspector');
 assert.deepEqual(await inspector.evaluate(box=>{
  const before=scale;
  const event=type=>box.dispatchEvent(new Event(type,{bubbles:true,cancelable:true}));
  return [event('wheel'),event('contextmenu'),getComputedStyle(box).userSelect,before===scale]
 }),[true,true,'text',true]);
 await page.keyboard.press('Escape');assert.ok(await inspector.isHidden());
 await page.locator('.zoneHead b').dblclick();await page.locator('.grip').dblclick();
 await page.evaluate(()=>toggleDrawing());await page.mouse.dblclick(120,180);
 assert.deepEqual(await page.evaluate(()=>[board.rooms.length,!!document.querySelector('dialog[open]')]),[2,false]);
 await page.mouse.dblclick(120,180);await page.waitForFunction(()=>board.rooms.length===3&&!saving);
 await page.evaluate(()=>{selection.add('one');canvas.hidden=true});
 const keys=async()=>{await page.keyboard.press('Control+z');await page.keyboard.press('Delete')};
 await keys();assert.deepEqual(await page.evaluate(()=>[undo.length,saving,!!document.querySelector('.modalPrompt')]),[1,false,false]);
 await page.evaluate(()=>{canvas.hidden=false;openPanel('main')});
 await page.locator('.feed').click();await keys();
 assert.deepEqual(await page.evaluate(()=>[undo.length,saving,!!document.querySelector('.modalPrompt')]),[1,false,false]);
 await page.click('[data-act=close]');await page.keyboard.press('Control+z');await page.waitForFunction(()=>board.rooms.length===2&&!saving);
 await page.keyboard.press('Control+Shift+z');await page.waitForFunction(()=>board.rooms.length===3&&!saving)
}
(async()=>{
 const browser=await chromium.launch({channel:process.env.ORCHESTRA_BROWSER||(process.platform==='win32'?'msedge':'chromium')});
 const page=await browser.newPage();page.setDefaultTimeout(7000);
 try{await check(page)}
 catch(e){console.error((await page.locator('body').innerText()).slice(-900));throw e}
 finally{await browser.close()}
})().catch(err=>{console.error(err);process.exitCode=1});
