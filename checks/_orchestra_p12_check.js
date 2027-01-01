'use strict';
// 由同名 Python 检查启动临时工作台，浏览器端不连接任何外部服务。
const assert = require('node:assert/strict');
const fs = require('node:fs');
const {chromium} = require('playwright');
const [cycles, seconds] = process.argv.slice(2).map(Number);
const url = new URL('http://localhost/');
const replies = new Map();
let seq = 0;
const pipe = require('node:readline').createInterface({input:process.stdin});
pipe.on('line', line => {
  const msg = JSON.parse(line);
  replies.get(msg.id)(msg);
  replies.delete(msg.id);
});
function callPy(payload) {
  return new Promise(resolve => {
    replies.set(++seq, resolve);
    process.stdout.write(JSON.stringify([seq, payload]) + '\n');
  });
}
async function dispatch(route) {
  const req = route.request(), target = new URL(req.url());
  if (target.origin !== url.origin) return route.abort();
  if (target.pathname === '/api') {
    const result = await callPy(req.postDataJSON());
    return route.fulfill({status:result.error ? 400 : 200,json:result.error ? result : result.data});
  }
  const file = (target.pathname === '/' || target.pathname === '/workflow' || target.pathname === '/office') ? 'index.html' : target.pathname.slice(1);
  if (!['index.html','task_center.js','board.css','board.js','areas.js','reader.js','studio.js','resources.js','files.js','files.css','knowledge.js','advisor.js','rehearsal.css','rehearsal_chars.js','rehearsal.js'].includes(file)) return route.abort();
  return route.fulfill({path:'orchestra/'+file});
}
async function profileProbes(page) {
  const requests=[];
  const mock=async route=>{
    const request=route.request().postDataJSON();
    if(!['models','probe'].includes(request.op))return route.fallback();
    requests.push(request);
    return route.fulfill({json:request.op==='models'?{models:['mock-a','mock-b']}:{ok:true}});
  };
  await page.route('**/api',mock);
  try {
    const legacy=async route=>{
      const req=route.request().postDataJSON();
      if(req.op==='auto_approve')return route.fulfill({status:400,json:{error:'未知操作'}});
      if(req.op==='catalog'&&req.force)return route.fulfill({json:await page.evaluate(()=>({...catalog,auto_approve:undefined}))});
      return route.fallback()
    };
    await page.route('**/api',legacy);
    await page.click('#settingsMenu');
    await page.waitForSelector('#profiles[open]');
    assert.ok(await page.isDisabled('#autoApprove'));
    await page.keyboard.press('Escape');
    await page.unroute('**/api',legacy);
    await page.click('#settingsMenu');
    await page.waitForSelector('#profiles[open]');
    assert.equal(await page.isChecked('#autoApprove'),false);
    await page.check('#autoApprove');
    await page.getByRole('button',{name:'开启',exact:true}).click();
    await page.waitForFunction(()=>!$('autoApprove').disabled);
    assert.equal(await page.evaluate(async()=>(await api('auto_approve')).enabled),true);
    await page.uncheck('#autoApprove');
    await page.waitForFunction(()=>!$('autoApprove').disabled);
    assert.equal(await page.evaluate(async()=>(await api('auto_approve')).enabled),false);
    await page.evaluate(()=>editProfile('demo'));
    assert.equal(await page.isVisible('#sharedWindow'),false);
    await page.click('#addProfile');
    await page.click('#profileAdvanced > summary');
    assert.equal(await page.isVisible('#sharedWindow'),true);
    assert.equal(await page.evaluate(()=>profileFields().context_window_tokens),null);
    await page.evaluate(()=>showPreset({...catalog.presets.custom,context_window_tokens:128000}));
    await page.click('#profileAdvanced > summary');
    assert.equal(await page.inputValue('#sharedWindow'),'128000');
    for(const bad of ['3999','2000001','4000.5']){
      await page.fill('#sharedWindow',bad);assert.equal(await page.evaluate(()=>$('sharedWindow').checkValidity()),false);
    }
    await page.fill('#sharedWindow','64000');
    await page.fill('#baseURL','https://example.org/v1');
    await page.fill('#apiKey','draft-test');
    await page.click('#discover');
    await page.selectOption('#models','mock-b');
    assert.equal(await page.inputValue('#model'),'mock-b');
    assert.equal(await page.inputValue('#sharedWindow'),'');
    await page.fill('#sharedWindow','8000');await page.fill('#model','mock-a');
    assert.equal(await page.inputValue('#sharedWindow'),'');
    await page.selectOption('#models','mock-b');
    await page.click('#probe');
    await page.locator('.modalPrompt .primary').click();
    await page.waitForSelector('#probeStatus[data-state=ok]');
    assert.match(await page.innerText('#probeStatus'),/连接成功/);
    assert.deepEqual(requests.map(x=>x.op),['models','probe']);
    assert.equal(requests[0].key,'draft-test');
    assert.equal(requests[1].model,'mock-b');
    assert.equal(requests[0].context_window_tokens,64000);assert.equal(requests[1].context_window_tokens,null);
    await page.fill('#baseURL','https://other.example/v1');
    assert.equal(await page.isVisible('#models'),false);
    await page.keyboard.press('Escape');
    await page.waitForFunction(()=>!$('profiles').open&&!$('apiKey').value);
  } finally { await page.unroute('**/api',mock) }
}
async function autoPolicies(page){
  const click=text=>page.getByRole('button',{name:text,exact:true}).click();
  const canvas=async()=>{await page.click('#boards');await click('画布属性');await page.click('#tools .roomSec summary')};
  const saveCanvas=async()=>{await click('保存画布设置');await page.waitForSelector('#tools[open]',{state:'hidden'})};
  const open=async(batch=false)=>{
    if(!batch)await page.click('[data-id=one] .more');await click(batch?'批量自动策略':'员工属性');
    if(!batch){await page.click('#roomAdvanced>summary');await page.click('#secMemory summary')}
  };
  const save=async()=>{await click('保存属性');await page.waitForSelector('#room[open]',{state:'hidden'})};
  const get=()=>page.evaluate(async()=>{
    const g=(await api('board')).board;
    return [g.auto_defaults,...g.rooms.map(r=>Object.fromEntries(Object.entries(r).filter(([k])=>k.startsWith('auto_')||k==='compact_percent')))];
  });
  const profile=async()=>{await page.click('.resourceBox summary');await page.selectOption('[aria-label="单独设置配置"]','demo')};
  const windowSize=page.locator('[name=context_window_tokens]');
  await page.evaluate(()=>catalog.rows.push({id:'oit:aux_test',name:'离线辅助',provider:'api',model:'small',ready:true}));
  await canvas();
  const helper=page.locator('#tools [name=auxiliary_profile]');
  assert.equal(await helper.count(),1);
  assert.equal(await helper.inputValue(),'');
  assert.equal(await helper.locator('option').first().textContent(),'不使用 · 本地匹配');
  assert.equal(await helper.locator('option[value=demo]').count(),0);
  await helper.selectOption('oit:aux_test');await saveCanvas();
  assert.equal(await page.evaluate(async()=>(await api('board')).board.auxiliary_profile),'oit:aux_test');
  await canvas();assert.equal(await helper.inputValue(),'oit:aux_test');
  await helper.selectOption('');
  assert.equal(await page.inputValue('#canvasCompactPercent'),'25');
  await page.fill('#canvasCompactPercent','40');await page.click('#canvasAutoWorkMemory');
  await page.click('.resourceBox summary');
  const budget=page.locator('.resourceBox [name=budget_tokens]'),choice=page.getByLabel('单独设置配置');
  await budget.fill('');await choice.focus();await choice.selectOption('demo');
  assert.ok(await choice.evaluate(el=>document.activeElement===el),'预览配置不应触发主预算校验');
  assert.equal(await windowSize.inputValue(),'1000000');await budget.fill('0');
  await saveCanvas();
  const defaults={compact_percent:40,auto_work_memory:true};
  assert.deepEqual(await get(),[defaults,{},{},{}]);
  assert.equal(await page.evaluate(()=>board.profile_limits?.demo),undefined);
  assert.equal(await page.evaluate(async()=>(await api('board')).board.auxiliary_profile),'');
  await page.evaluate(()=>{catalog.rows=catalog.rows.filter(p=>p.id!=='oit:aux_test')});
  await open();
  assert.equal(await page.inputValue('#compactPercent'),'40');
  assert.equal(await page.getAttribute('#autoWorkMemory','aria-pressed'),'true');
  for(const bad of ['0','101','2.5']){
    await page.fill('#compactPercent',bad);assert.equal(await page.evaluate(()=>$('compactPercent').checkValidity()),false);
  }
  await page.fill('#compactPercent','1');await page.uncheck('#autoCompact');await save();
  assert.deepEqual(await get(),[defaults,{},{auto_compact:false,compact_percent:1},{}]);
  await open();assert.equal(await page.isVisible('#compactPercent'),false);
  assert.equal(await page.locator('#roomAuto select').count(),0);
  await page.check('#autoCompact');assert.equal(await page.inputValue('#compactPercent'),'1');
  await page.click('#roomAuto [data-field=compact_percent]');assert.equal(await page.inputValue('#compactPercent'),'40');
  await page.uncheck('#autoCompact');await save();
  assert.deepEqual(await get(),[defaults,{},{auto_compact:false},{}]);
  for(const id of ['main','one','two'])await page.click('.node[data-id='+id+']',{modifiers:['Shift']});
  await open(true);assert.ok(await page.evaluate(()=>$('autoCompact').indeterminate));
  assert.equal(await page.inputValue('#batchLevel'),'keep');
  await page.selectOption('#batchLevel','0');
  await page.fill('#compactPercent','100');await page.click('#autoWorkMemory');await save();
  assert.ok(await page.evaluate(()=>board.rooms.filter(r=>r.id!=='main').every(r=>r.deny_files&&r.level===0&&!r.agent)));
  const changes={compact_percent:100,auto_work_memory:false};
  assert.deepEqual(await get(),[defaults,{},{...changes,auto_compact:false},changes]);
  await open(true);
  await page.selectOption('#roomAuto [data-field=compact_percent]','inherit');await save();
  assert.deepEqual(await get(),[defaults,{},{auto_compact:false,auto_work_memory:false},{auto_work_memory:false}]);
  await page.keyboard.press('Escape');
  await page.click('[data-id=one] .more');
  assert.doesNotMatch(await page.innerText('#menu'),/连接管理|多选员工/);
  await page.keyboard.press('Escape');
  for(const id of ['one','two'])await page.click('.node[data-id='+id+']',{modifiers:['Shift']});
  await open(true);await page.selectOption('#batchLevel','inherit');await click('全部恢复继承');await save();
  assert.ok(await page.evaluate(()=>board.rooms.every(r=>!r.deny_files)));
  await page.keyboard.press('Escape');
  assert.equal(await page.isVisible('#selectionBar'),false);
  assert.deepEqual(await get(),[defaults,{},{},{}]);
  await canvas();await click('恢复系统默认');await profile();
  for(const bad of ['3999','4000.5','2000001']){
    await windowSize.fill(bad);assert.equal(await windowSize.evaluate(c=>c.checkValidity()),false);
  }
  await windowSize.fill('64000');await saveCanvas();
  assert.deepEqual(await get(),[{},{},{},{}]);
  assert.deepEqual(await page.evaluate(()=>board.profile_limits.demo),{context_window_tokens:64000});
  await canvas();await profile();assert.match(await choice.locator('option:checked').innerText(),/已自定义/);
  await page.keyboard.press('Escape');
  await open();assert.ok(await page.isChecked('#autoCompact'));assert.equal(await page.inputValue('#compactPercent'),'25');
  await page.keyboard.press('Escape');
}
async function memoryAndRetry(page){
  const click=text=>page.getByRole('button',{name:text,exact:true}).click();
  const open=async()=>{
    await page.click('[data-id=one] .more');await click('员工属性');await page.click('#roomAdvanced>summary');await page.click('#secMemory summary');
    await page.waitForSelector('#workMemory:enabled');
  };
  const save=async()=>{await click('保存属性');await page.waitForSelector('#room[open]',{state:'hidden'})};
  const notes=async(fields={})=>(await callPy({op:'notes',target:'one',...fields})).data;
  const writes=[];
  const capture=req=>{
    if(req.method()!=='POST')return;
    const data=req.postDataJSON();if(data.op==='notes'&&data.set)writes.push(data);
  };
  page.on('request',capture);
  // 模拟已过期但双轨都未保存的排程，不向前台客户端发起后台整理。
  const blocked=async route=>{
    const req=route.request().postDataJSON();
    if(req.op!=='notes'||req.target!=='one')return route.fallback();
    return route.fulfill({json:{work:'保留工作',persona:'保留个性',memory_unavailable:'Antigravity 不支持后台记忆整理，请切换受控客户端或 API',
      job:{status:'已暂停'},clear_pending:'work,persona',clear_overdue:true}})
  };
  await page.route('**/api',blocked);
  try{
    await open();
    assert.ok(await page.isDisabled('#updateMemoryNow'));
    assert.ok(await page.isVisible('#cancelMemoryJob'));
    assert.match(await page.innerText('#memoryJobHint'),/Antigravity.+自动清空已到期.+工作、个性记忆保存/);
    assert.match(await page.innerText('#roomHighlights'),/自动清空等待记忆保存/);
    await page.fill('#workMemory','人工编辑仍可用');
    await page.selectOption('#binding','');
    assert.ok(await page.isDisabled('#updateMemoryNow'));
    assert.match(await page.innerText('#memoryJobHint'),/请先保存模型设置/);
    assert.equal(await page.inputValue('#workMemory'),'人工编辑仍可用');
    await page.keyboard.press('Escape')
  }finally{await page.unroute('**/api',blocked)}
  await open();assert.ok(await page.isEnabled('#updateMemoryNow'));
  await notes({set:true,work:'另一窗口的新记忆'});
  await page.fill('#compactPercent','35');await save();
  assert.equal((await notes()).work,'另一窗口的新记忆');assert.equal(writes.length,0);
  await open();await notes({set:true,work:'后台刚整理的记忆'});
  await page.fill('#personaMemory','保留个性草稿');await save();
  assert.equal(writes.length,1);assert.deepEqual(writes[0].expected,{persona:''});
  assert.equal(writes[0].persona,'保留个性草稿');assert.ok(!('work' in writes[0]));
  assert.equal((await notes()).work,'后台刚整理的记忆');
  await open();await page.fill('#personaMemory','修改草稿');
  await page.click('#clearWorkMemory');await page.click('.modalPrompt .dangerBtn');
  await page.waitForFunction(()=>!$('workMemory').disabled&&!$('workMemory').value);
  assert.equal(await page.inputValue('#personaMemory'),'修改草稿');
  await page.click('#updateMemoryNow');assert.match(await page.innerText('#notice'),/先保存/);
  await save();assert.deepEqual(writes[1].expected,{persona:'保留个性草稿'});
  assert.equal((await notes()).persona,'修改草稿');page.off('request',capture);
  await open();await page.fill('#personaMemory','本地不同意覆盖');
  await notes({set:true,persona:'另一窗口同步更新'});
  await click('保存属性');await page.waitForFunction(()=>$('notice').textContent.includes('记忆未保存'));
  assert.equal((await notes()).persona,'另一窗口同步更新');
  assert.equal(await page.inputValue('#personaMemory'),'本地不同意覆盖');
  const revision=await page.evaluate(()=>board.revision);
  await page.click('#reloadNotes');await click('保留改动');
  await page.waitForFunction(()=>!roomAutoEditor.needsReload);
  assert.equal(await page.inputValue('#personaMemory'),'本地不同意覆盖');
  await page.fill('#personaMemory','合并修订');await save();
  assert.equal(await page.evaluate(()=>board.revision),revision);
  assert.equal((await notes()).persona,'合并修订');

  // 核实操作结果时关闭不等于“未执行”；只有明确选择才可发出重试。
  await page.evaluate(()=>{
    window.retryCalls=[];window.origAction=taskAction;taskAction=(j,op,fields)=>retryCalls.push({op,fields});
    const line=el('div');line.id='verifyRetry';line.style='position:fixed;top:80px;left:20px;z-index:99999';
    document.body.append(line);addTaskActions(line,{active:'one',uncertain:true,status:'失败'})
  });
  try{
    for(const decision of ['Escape','取消','未执行','已执行']){
      await click('重试');await click('已核实');await page.waitForSelector('.modalPrompt .primary');
      if(decision==='Escape')await page.keyboard.press('Escape');
      else await page.locator('.modalPrompt').getByRole('button',{name:decision,exact:true}).click();
      await page.waitForSelector('#verifyRetry button[data-pending]',{state:'detached'});
    }
    assert.deepEqual(await page.evaluate(()=>retryCalls.map(c=>[c.op,c.fields.verified,c.fields.applied])),
      [['retry',true,false],['retry',true,true]]);
  }finally{await page.evaluate(()=>{taskAction=window.origAction;$('verifyRetry').remove();delete window.origAction;delete window.retryCalls})}
}
async function interactions(page) {
  const click = text => page.getByRole('button',{name:text,exact:true}).click();
  const escape = () => page.keyboard.press('Escape');
  await page.waitForSelector('#main');
  await page.waitForFunction(() => polledOnce && !polling);
  await profileProbes(page);
  assert.equal(await page.locator('nav > button').count(),6);
  assert.equal(await page.locator('#pause,#secTools,#clearCanvasHistory,#syncRoom').count(),0);
  await page.click('#boards');
  for (const text of ['画布属性', '跨画布连接', '更多', '导入画布']) await click(text);
  await page.waitForSelector('#toolBody input[type=file]', {state:'attached'});
  await escape();
  await page.click('#newMenu');
  await click('绘制工作区');
  await page.waitForSelector('#canvas.drawing');
  await escape();
  await page.click('#tasks');
  await click('共享记忆');
  await escape();
  await page.click('[data-id=one] .more');
  await click('员工属性');await page.click('#roomAdvanced>summary');
  await page.click('#secMemory summary');
  assert.equal(await page.inputValue('#autoMemoryMinutes'),'4');
  assert.equal(await page.getAttribute('#autoClear','aria-pressed'),'false');
  assert.equal(await page.isVisible('#autoMemoryMinutes'),false);assert.equal(await page.isVisible('#autoClearMinutes'),false);
  await page.click('#autoClear');await page.click('#autoWorkMemory');
  await page.fill('#autoMemoryMinutes','7');
  await page.fill('#autoClearMinutes','2');
  const attrs=await page.evaluate(()=>roomValues());
  assert.deepEqual([attrs.auto_clear,attrs.auto_clear_minutes,attrs.auto_memory_minutes],[true,2,7]);
  await page.click('#secMemory summary');
  assert.ok(!['tool_protocol','tool_plan','tool_allow','mcp_tools'].some(k=>k in attrs));
  await page.click('#secExec summary');await page.selectOption('#mode','chat');
  assert.equal(await page.isVisible('#level'), false);
  await page.selectOption('#mode','controlled');
  await page.waitForSelector('#level');
  await page.click('#secMemory summary');
  await page.uncheck('#cooldownReset');
  assert.equal(await page.isVisible('#cooldownMinutes'), false);
  await escape();
  const hints=await page.evaluate(()=>['已暂停','已停用','等待中'].map(status=>{
    renderMemoryJob({status,error:'重试',run_at:Date.now()/1000+30});return $('memoryJobHint').textContent
  }));
  assert.match(hints[0],/已暂停/);assert.match(hints[1],/已停用/);assert.match(hints[2],/秒后重试/);
  await autoPolicies(page);
  await memoryAndRetry(page);
  await page.click('#minus');
  const scaleBefore = await page.innerText('#fit');
  await page.setViewportSize({width:840,height:680});
  await page.evaluate(async () => {
    const next = structuredClone(board);
    next.rooms.push({...next.rooms[2], id:'new', name:'后台新员工', y:280});
    await api('save_board', {board:next});
  });
  await page.waitForSelector('[data-id=new]');
  assert.equal(await page.innerText('#fit'), scaleBefore);
  await page.click('#main');
  await page.locator('.panel input[type=file]:not([accept]):not([webkitdirectory])').setInputFiles({
    name:'计划.md',mimeType:'text/markdown',buffer:Buffer.from('# 离线附件\n\n正文')
  });
  await page.waitForSelector('.fileChip');
  await page.fill('.panel textarea','离线回归任务');
  await page.evaluate(() => {
    const b = document.querySelector('.panel [data-act=send]');
    b.click(); b.click();
  });
  await page.waitForFunction(() => jobs.length === 1 && jobs[0].finished);
  const [attachment]=await Promise.all([
    page.waitForEvent('popup'),page.locator('.attachedDoc').click()
  ]);
  assert.equal(await attachment.innerText('h1'),'离线附件');
  await attachment.close();
  const md='# 开发记录\n\n| 模块 | 状态 |\n| --- | --- |\n| 同步 | 通过 |\n\n<script>throw Error(1)</script>';
  const [reader]=await Promise.all([
    page.waitForEvent('popup'),
    page.locator('.panel input[accept]').setInputFiles({name:'记录.md',mimeType:'text/markdown',buffer:Buffer.from(md)})
  ]);
  await reader.waitForSelector('table');
  assert.equal(await reader.innerText('h1'),'开发记录');
  assert.equal(await reader.locator('script').count(),0);
  await reader.getByText('原文').click();
  assert.equal(await reader.locator('.raw').textContent(),md);
  await reader.close();
  const ctx=page.locator('.panel [data-act=ctx]');
  const read=()=>page.evaluate(()=>api('context',{source:'main',target:'one',revision:board.revision,read:true}));
  await ctx.click();await click('立即压缩上下文');
  await page.waitForFunction(()=>/上下文已压缩|暂无可压缩/.test($('notice').textContent));
  await ctx.click();await click('编辑保留摘要');
  const summary=page.locator('.modalPrompt textarea');
  assert.equal(await summary.inputValue(),(await read()).summary);
  await summary.fill('自定义摘要\n后续计划');await page.click('.modalPrompt .primary');
  await page.waitForFunction(()=>$('notice').textContent==='摘要已保存');
  assert.equal((await read()).summary,'自定义摘要\n后续计划');
  await ctx.click();await click('清空上下文');await escape();
  assert.equal((await read()).summary,'自定义摘要\n后续计划');
  await ctx.click();await click('清空上下文');await page.click('.modalPrompt .dangerBtn');
  await page.waitForFunction(()=>$('notice').textContent==='上下文已清空');
  assert.equal((await read()).summary,'');
  assert.equal(await page.locator('.panel [data-act=clear]').isVisible(),false);
  assert.deepEqual(await page.evaluate(()=>{
    const busy={status:'执行中',active:'one',id:'1',room_states:{one:{op:'读取文件'}},calls:9};
    const queued={status:'排队中',active:'one',id:'2'};
    return [TaskCenter.progress(busy,[busy]),TaskCenter.progress(queued,[busy,queued])]
  }),['读取文件','排队中 · 等待员工空闲']);
  await ctx.click();await click('清空记录');
  await page.locator('.modalPrompt').getByText('取消').click();
  await page.waitForSelector('.feed article');
  const rejected=await page.evaluate(async()=>{
    try{await api('clear_history',{source:'main',target:'one',revision:board.revision,stamp:'过期版本'})}
    catch(e){return e.message.includes('重新确认')}
    return false
  });
  assert.equal(rejected,true);
  await page.click('#tasks');
  assert.deepEqual(await page.locator('#tools .tabBar button').allTextContents(),['任务','评价']);
  await page.click('#jobControls summary');await click('清空全员上下文');
  assert.match(await page.innerText('.modalPrompt'),/1 个会话、[1-9]\d* 条聊天记录/);
  await page.locator('.modalPrompt').getByText('确认',{exact:true}).click();
  await escape();
  await page.waitForFunction(()=>document.querySelector('.feed').textContent==='还没有消息。');
  assert.equal(await page.evaluate(async()=> (await api('list')).rows.length),0);
  await page.evaluate(()=>api('context',{source:'main',target:'one',revision:board.revision,summary:'仅有上下文'}));
  await ctx.click();await click('清空记录');
  await page.locator('.modalPrompt').getByText('确认清空').click();
  await page.waitForFunction(()=>document.querySelector('.feed').textContent==='还没有消息。');
  await page.waitForFunction(async()=> (await api('list')).rows.length===0);
  assert.equal(await page.evaluate(async()=> (await api('jobs')).length),1);
  await page.evaluate(async()=>{
    const original=api,[job]=await api('jobs');
    try{
      api=async(op,req)=>{
        const result=await original(op,req);
        if(op==='task_detail')result.work_plan={stages:[{title:'核查',status:'已完成',note:'共五项'},{title:'复核',status:'受阻',note:'等待文件'}]};
        return result
      };
      await taskDetail(job.id)
    }finally{api=original}
  });
  assert.match(await page.innerText('#tools'),/受阻：复核/);
  await page.click('.taskWork>summary');assert.match(await page.innerText('.taskWork'),/阶段进度 1\/2/);
  assert.match(await page.innerText('#tools'),/等待文件/);
  await escape();
  await page.evaluate(()=>api('context',{source:'main',target:'one',revision:board.revision,summary:'仅有上下文'}));
  await page.click('.panel [data-act=close]');
  await page.click('#boards');
  await click('更多');
  assert.ok(!(await page.innerText('#tools')).includes('清空'));
  await escape();
  await page.click('#tasks');
  await page.click('#jobControls summary');await click('清空全员上下文');
  assert.match(await page.innerText('.modalPrompt'),/1 个会话、0 条/);
  await page.locator('.modalPrompt').getByText('取消').click();
  assert.equal(await page.evaluate(async()=> (await api('list')).rows.length),1);
  await escape();
  await page.click('#inbox');
  await page.locator('#tools .mailManage summary').click();await click('清空收件箱');
  await page.locator('.modalPrompt').getByText('确认清空').click();
  await page.getByText('暂无来信', {exact:true}).waitFor();
  assert.equal(await page.evaluate(async()=> (await api('inbox')).length),0);
  await escape();await page.click('#tasks');await click('历史会话');
  await page.waitForSelector('#records[open]');
  assert.ok(!(await page.innerText('#records')).includes('清空所有'));
  assert.equal(await page.locator('dialog[open]').count(),1);
  await page.fill('#archiveSearch','肯定没有匹配的会话');await page.waitForSelector('#archiveEmpty');
  await page.fill('#archiveSearch','');await page.locator('.archiveOpen').first().click();await page.waitForSelector('.archiveHead');
  assert.equal(await page.evaluate(async()=>{
    const selected=archiveSelected,head=$('log').firstChild;
    await openArchive(true);return selected&&archiveSelected===selected&&head===$('log').firstChild
  }),true);
  await page.click('#backTasks');
  await page.click('#jobControls summary');await click('清空全员上下文');
  await page.locator('.modalPrompt').getByText('确认',{exact:true}).click();
  await page.waitForFunction(async()=> (await api('list')).rows.length===0);
  await escape();
  await page.click('#main');
  await page.fill('.panel textarea','保留草稿');
  await page.click('.panel [data-act=close]');
  await page.click('#main');
  assert.equal(await page.inputValue('.panel textarea'),'保留草稿');
  await page.click('.panel [data-act=close]');
  await page.evaluate(()=>api('schedule',{target:'one',minutes:10,message:'离线取消测试'}));
  await page.click('#tasks');
  await page.waitForSelector('#jobRows .taskTitle');
  await page.locator('#jobControls summary').filter({hasText:'定时任务'}).click();
  await click('取消定时');
  await page.locator('.modalPrompt').getByText('确认',{exact:true}).click();
  await page.waitForFunction(async()=>!(await api('timers')).length);
  assert.equal(await page.isVisible('#jobRows .taskRow'),true);
  await page.click('#jobRows .taskTitle');
  await page.waitForSelector('.taskWork>summary');
  assert.equal(await page.locator('.taskWork').evaluate(d=>d.open),false);
  await click('‹ 任务列表');
  await page.click('#jobControls summary');
  await click('归档已结束');
  await page.locator('.modalPrompt').getByText('确认',{exact:true}).click();
  await page.waitForSelector('#jobRows .taskTitle',{state:'detached'});
  await page.click('#jobControls summary');
  await page.locator('#jobControls button').filter({hasText:'恢复'}).first().click();
  await page.waitForSelector('#jobRows .taskTitle');
  // 切换页面后才返回旧请求，确定性复现串页，避免依赖机器速度。
  await page.evaluate(() => {
    const real = api;
    window.delayed = new Promise(resolve => {
      api = (op, fields) => {
        if (op !== 'metrics') return real(op, fields);
        api = real;
        return new Promise(release => resolve(release));
      };
    });
  });
  await click('评价');
  await page.locator('#toolBody').getByRole('button',{name:'任务',exact:true}).click();
  await page.evaluate(async () => {
    (await window.delayed)({overview:{},rooms:[],profiles:[]});
    await new Promise(requestAnimationFrame);
  });
  assert.equal(await page.locator('#tools .metricCards').count(),0);
  await click('评价');
  await page.click('.resourceBox summary');
  await page.waitForSelector('.usageScroll table');
  await click('组织诊断');
  await page.waitForFunction(()=>!$('toolBody').innerText.includes('正在计算'));
  await escape();
  await page.click('#boards');await click('画布属性');
  await page.click('.resourceBox summary');
  await page.fill('.resourceBox [name=budget_tokens]','25000');
  await click('保存画布设置');
  await page.waitForFunction(()=>board.budget_tokens===25000&&!$('tools').open);
  console.error('P12: 画布、属性、精简入口、离线任务、草稿、延迟响应 OK');
}

async function soak(page) {
  const started = Date.now();
  const result = await page.evaluate(async count => {
    // 加速阶段使用固定规模的任务历史，只替换数据源，执行实际渲染与窗口逻辑。
    const real = api, rows = Array.from({length:80}, (_,i) =>
      ({id:'job'+i, rev:1, status:'已完成', finished:true, done:true, target:'one', title:'记录 '+i}));
    let active = null, peak = 0;
    api = async (op, fields) => {
      if (op === 'jobs') return {jobs:active ? [...rows,active] : rows, paused:false};
      if (op === 'room_dialog') return {rows:[]};
      if (op === 'unread') return 0;
      return real(op, fields);
    };
    try {
      $('tasks').click();
      await poll();
      const list = $('jobRows'), first = list.querySelector('.taskRow');
      await poll();
      if (!first || first !== list.querySelector('.taskRow')) throw Error('静态记录被重建');
      active={id:'live',rev:1,done:false,source:'main',target:'one',status:'内部逐步日志',title:'任务测试'};
      await poll();
      if(list.innerText.includes(active.status)||!list.innerText.includes('执行中'))throw Error('任务列表逐步日志未收起');
      const preview=windows.get('main').node.querySelector('.preview');
      if(preview.textContent)throw Error('消息窗重复显示运行日志');
      active.preview='公开回复';await poll();
      if(preview.textContent!==active.preview)throw Error('公开回复预览丢失');
      $('tools').close();
      // 旧审批的迟到回执不能关闭下一张审批单。
      let finish, submits=0;
      const fixture=api;
      api=(op,fields)=>{
        if(op!=='approve')return fixture(op,fields);
        submits++;
        return new Promise(resolve=>{finish=resolve});
      };
      const approval=id=>({id,done:true,approval:{id,title:id,detail:'离线'}});
      active=approval('first');
      await poll();
      $('allow').click();
      $('allow').click();
      if(submits!==1)throw Error('重复提交审批');
      active=approval('second');
      await poll();
      finish({});
      await Promise.resolve();
      if(!$('approval').open || approvalKey!=='second')throw Error('迟到回执关闭了新审批');
      active=null;
      await poll();
      api=fixture;
      const initial = document.querySelectorAll('*').length;
      for (let i=0;i<count;i++) {
        openPanel('one');
        if (i%10===0) {
          active = {id:'running',rev:i+1,done:true,approval:{id:'a'+i,title:'模拟审批',detail:'离线'}};
          await poll();
          if (!$('approval').open) throw Error('审批未显示');
          $('later').click();
          await poll();
          if ($('approval').open || deferred.size!==1) throw Error('有效的暂缓审批丢失');
          active = null;
        }
        await poll();
        windows.get('one').close();
        peak = Math.max(peak, deferred.size);
        if (windows.size !== 1 || document.querySelectorAll('.panel').length !== 1 ||
            $('tasks').textContent === '连接中断') throw Error('窗口或轮询异常 '+i);
        if (i%50===0) await new Promise(requestAnimationFrame);
      }
      return {peak, pending:deferred.size, growth:document.querySelectorAll('*').length-initial};
    } finally { api=real;window.stress=false }
  },cycles);
  console.error('P12: 加速轮询',cycles,'耗时毫秒',Date.now()-started,result);
  assert.equal(result.pending,0,'已结束的审批仍在稍后处理集合中');
  assert.ok(result.growth <= 2,'节点数量异常增长');
}

async function run() {
  const browser = await chromium.launch({headless:true,channel:process.env.ORCHESTRA_BROWSER ||
    (process.platform === 'win32' ? 'msedge' : 'chromium')});
  try {
    const context = await browser.newContext({viewport:{width:1100,height:760}});
    await context.addInitScript(() => {
      if (location.pathname === '/workflow') {
        localStorage.setItem('view-default', '{');
        const interval = window.setInterval;
        window.setInterval = (fn,ms) => interval(() => {if(!window.stress) fn()},ms);
      }
    });
    await context.route('**/*', dispatch);
    const home = await context.newPage();
    const errors = [];
    let polls = 0;
    const attach = p => {
      p.setDefaultTimeout(9000);
      p.on('pageerror',e => errors.push(e.message));
      p.on('response',r => {
        if(!r.ok()){
          const req=r.request().postDataJSON();
          if(!(r.status()===400&&(req?.stamp==='过期版本'||(req?.op==='notes'&&req.persona==='本地不同意覆盖'))))errors.push(r.status()+' '+new URL(r.url()).pathname);
        }
        if (r.request().method()==='POST' && r.request().postDataJSON().op==='jobs') polls++;
      });
    };
    attach(home);
    await home.goto(url.href);
    await home.waitForSelector('#office');
    await home.click('#office');
    await home.waitForSelector('#rehearsal:not([hidden]) .rh-room[data-room="director"]');
    await home.click('#office');
    await home.waitForSelector('#canvas:not([hidden])');
    const page = home;
    await page.setViewportSize({width:1100,height:760});
    await interactions(page);
    await page.waitForFunction(() => {window.stress=true;return !polling});
    await soak(page);
    if (seconds) {
      const before = polls;
      const start = Date.now();
      let loops=0;
      while(Date.now()-start < seconds*1000) {
        await page.evaluate(() => {
          openPanel('one');
          $('tasks').click();
        });
        await page.waitForTimeout(Math.min(1500, Math.max(0,seconds*1000-(Date.now()-start))));
        await page.evaluate(() => {
          if ($('tasks').textContent==='连接中断' || !document.querySelector('#jobRows .taskRow')) throw Error('持续运行期间任务列表异常');
          $('tools').close();
          windows.get('one').close()
        });
        loops++;
      }
      console.error('P12: 实际运行秒数',(Date.now()-start)/1000,'后台轮询次数',polls-before,'交互轮数',loops);
      assert.ok(polls-before >= Math.floor(seconds/2));
      assert.equal(await page.evaluate(() => jobs.length===1 && windows.size===1 && !$('approval').open),true);
    }
    assert.deepEqual(errors,[]);
  } finally { await browser.close() }
}
run().catch(e => { console.error(e);process.exitCode=1 }).finally(()=>{pipe.close();process.stdin.unref()});
