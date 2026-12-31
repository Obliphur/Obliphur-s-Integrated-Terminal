'use strict';
const assert=require('node:assert/strict');
const {chromium}=require('playwright');
(async()=>{
 const browser=await chromium.launch({channel:process.env.ORCHESTRA_BROWSER||(process.platform==='win32'?'msedge':'chromium')});
 const page=await browser.newPage({viewport:{width:1080,height:720}}),errors=[];
 page.setDefaultTimeout(6000);page.on('pageerror',e=>errors.push(e.message));
 const click=name=>page.getByRole('button',{name,exact:true}).click();
 const snap=async key=>{if(process.env.OIT_CHECK_SHOTS)await page.screenshot({path:process.env.OIT_CHECK_SHOTS+'/'+key+'.png'})};
 try{
  await page.goto(process.argv[2]);await page.waitForSelector('#main');await page.waitForFunction(()=>polledOnce&&!polling);
  assert.equal(await page.evaluate(()=>jobs[0].simple_chat),true);
  await snap('canvas');
  const openZone=async()=>{
   await page.evaluate(()=>editArea(zones().find(a=>a.id==='modelZone')||{...freshArea(),id:'modelZone',x:1600,y:800,w:220,h:160}));
   await page.click('#areaModelsBox summary')
  };
  const saveZone=async()=>{await click('保存工作区');await page.waitForFunction(()=>!$('areaEditor').open&&!areaModelState)};
  const model=page.locator('.areaModelRow[data-profile-id="demo"]');
  await openZone();assert.ok(await model.locator('[type=checkbox]').isDisabled());
  await model.locator('.areaModelNote').fill('本地复核');await saveZone();
  await openZone();assert.ok(await page.isChecked('#areaModeInherit'));
  assert.equal(await model.locator('.areaModelNote').inputValue(),'本地复核');
  await page.check('#areaModeExplicit');assert.match(await page.innerText('#areaModelsBadge'),/禁止增员/);await saveZone();
  await openZone();assert.ok(await page.isChecked('#areaModeExplicit'));await model.locator('[type=checkbox]').check();await saveZone();
  assert.deepEqual(await page.evaluate(()=>zones().find(a=>a.id==='modelZone').model_whitelist),['demo']);
  await openZone();await page.check('#areaModeInherit');await model.locator('.areaModelNote').fill('');await saveZone();
  assert.ok(await page.evaluate(()=>{
   const a=zones().find(a=>a.id==='modelZone'),g=structuredClone(board);
   g.rooms[1].parent_id=g.rooms[1].parent_room='main';pruneRelations(g);
   if(g.rooms[1].parent_id!=='main')return false;
   g.edges=g.edges.filter(e=>!e.includes('one'));pruneRelations(g);
   return !('model_whitelist' in a||'model_notes' in a||'parent_id' in g.rooms[1]||'parent_room' in g.rooms[1])
  }));
  assert.ok(await page.evaluate(()=>commit(g=>g.areas=g.areas.filter(a=>a.id!=='modelZone'))));
  console.log('工作区备注、空名单、指定模型、恢复继承及断连解除直属关系 OK');
  await page.click('#settingsMenu');await page.click('#systemSettings summary');
  assert.equal(await page.inputValue('#globalTimeout'),'135');
  assert.equal(await page.locator('#globalAuto [name=auto_clear]').count(),0);
  await page.fill('#globalTimeout','190');await click('保存全局默认值');
  await page.waitForFunction(()=>systemDefaults.timeout===190);
  await page.keyboard.press('Escape');
  await page.click('#boards');await click('画布属性');await page.click('#tools .roomSec summary');
  assert.equal(await page.inputValue('#canvasTimeout'),'190');
  assert.equal(await page.inputValue('#canvasRetries'),'2');
  await page.fill('#canvasTimeout','240');await click('保存画布设置');
  await page.waitForFunction(()=>board.auto_defaults.timeout===240&&!$('tools').open);
  // 新建方案不能借用当前画布的 240 秒与重试 2 次，也不能把预览值写回员工。
  const preview=()=>page.evaluate(async()=>{
   const plan=await api('plan_workflow',{planner:'demo',goal:'预览检查',max_rooms:2,allowed_profiles:[]});
   function show(){
    const before=JSON.stringify(plan.graph);
    renderPlanPreview(plan,{allowed:[]});
    if(before!==JSON.stringify(plan.graph))throw Error('预览改写了方案');
    return [...document.querySelectorAll('#tools .planRoom .planMeta')].map(c=>c.textContent)
   }
   const base=show()[0];
   plan.graph.auto_defaults={retries:4,cooldown_reset:true,cooldown_minutes:8,compact_percent:53};
   Object.assign(plan.graph.rooms[2],{timeout:65,retries:0,cooldown_cycles:0,auto_compact:false});
   return [base,...show()]
  });
  assert.deepEqual(await preview(),[
   '超时 190 秒 · 重试 1 次 · 间歇关闭 · 自动压缩 42%',
   '超时 190 秒 · 重试 4 次 · 间歇 8 分钟 × 2 轮 · 自动压缩 53%',
   '超时 65 秒 · 重试 0 次 · 间歇 8 分钟 × 0 轮 · 自动压缩关闭'
  ]);
  await page.keyboard.press('Escape');
  const count=await page.evaluate(()=>{const n=board.rooms.length;create();return n});
  await page.waitForFunction(n=>board.rooms.length===n+1,count);
  assert.ok(await page.evaluate(()=>{
   const r=board.rooms.at(-1);
   return [...autoTemplate.querySelectorAll('[name]')].every(c=>!(c.name in r))
  }));
  const open=async()=>{
   await page.locator('.node[data-id=one]').click({button:'right'});await click('员工属性');
   await page.waitForFunction(()=>!roomAutoEditor.notesBusy);
   await snap('props');
   if(!await page.locator('#secMemory summary').isVisible())await clickAdvanced();
   await page.click('#secMemory summary');
  };
  const clickAdvanced=()=>page.locator('#room summary').filter({hasText:'高级设置'}).first().click();
  const save=async()=>{await click('保存属性');await page.waitForSelector('#room[open]',{state:'hidden'})};
  await open();assert.equal(await page.inputValue('#timeout'),'240');
  await page.fill('#timeout','210');await save();
  await open();assert.equal(await page.inputValue('#timeout'),'210');
  await page.click('#roomAuto [data-field=timeout]');assert.equal(await page.inputValue('#timeout'),'240');await save();
  assert.ok(await page.evaluate(()=>!('timeout' in room('one'))&&!('retries' in room('one'))));
  await page.click('#settingsMenu');await page.click('#systemSettings summary');await click('恢复初始值');await click('保存全局默认值');
  await page.waitForFunction(()=>!Object.keys(systemDefaults).length);
  await page.keyboard.press('Escape');
  assert.equal((await preview())[0],'超时 180 秒 · 重试 0 次 · 间歇 5 分钟 × 2 轮 · 自动压缩 15%');
  await page.keyboard.press('Escape');
  await page.click('#tasks');await page.locator('#jobRows .taskTitle').waitFor({state:'attached'});
  assert.equal(await page.isVisible('#jobRows .taskTitle'),false);
  await snap('tasks');await page.click('#jobRows .chatHistory summary');assert.ok(await page.isVisible('#jobRows .taskTitle'));
  await page.click('#jobRows .taskTitle');await page.waitForSelector('.taskAnswer');
  assert.equal(await page.innerText('.taskAnswer'),'你好！');
  assert.equal(await page.locator('.taskDetail>details:not([open])').count(),2);
  await page.click('.taskWork>summary');assert.match(await page.innerText('.taskWork'),/工作摘要/);
  assert.doesNotMatch(await page.innerText('.taskWork'),/任务诊断|工具|节点记录|运行日志/);
  await page.keyboard.press('Escape');
  await page.locator('.node[data-id=one]').click();await page.waitForSelector('.panel textarea');
  await page.locator('.feed .peer').getByText('你好！',{exact:true}).waitFor();await snap('chat');
  assert.equal(await page.isVisible('.panel .targets'),false);
  assert.equal(await page.locator('.panel .compose button:visible').count(),2);
  assert.equal(await page.locator('.feed .resultCard').count(),0);
  await page.fill('.panel textarea','原收件人的草稿');await page.click('[data-act=close]');
  await page.locator('.node[data-id=two]').click();
  assert.equal(await page.innerText('.panel h2'),'主管');
  assert.equal(await page.inputValue('.panel textarea'),'原收件人的草稿');
  await page.fill('.panel textarea','');
  await page.locator('.panel input[type=file]:not([accept]):not([webkitdirectory])').setInputFiles({name:'测试.txt',mimeType:'text/plain',buffer:Buffer.from('仅用于检查')});
  await page.waitForSelector('.fileChip');await page.click('[data-act=close]');await page.locator('.node[data-id=two]').click();
  assert.equal(await page.innerText('.panel h2'),'主管');await page.locator('.fileChip [title=移除附件]').click();
  await page.click('[data-act=close]');await page.locator('.node[data-id=two]').click();assert.equal(await page.innerText('.panel h2'),'开发');
  await page.click('[data-act=plus]');await click('选择收件人');await page.locator('.recipients button').filter({hasText:'主管'}).click();
  assert.ok(await page.isVisible('[data-act=batch]'));assert.match(await page.innerText('[data-act=send]'),/2/);
  await page.setViewportSize({width:460,height:650});
  assert.ok(await page.locator('.compose').evaluate(e=>e.scrollWidth<=e.clientWidth+1));
  assert.equal(await page.evaluate(()=>jobs.length),1);
  await checkRecipients(page,click);
  assert.deepEqual(errors,[]);
 }catch(e){console.error(errors,(await page.locator('body').innerText()).slice(-550));throw e}
 finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});

async function checkRecipients(page,click){
 const selected=page.locator('.recipients [aria-pressed=true]'),required=page.locator('[data-act=required]');
 const send=page.locator('[data-act=send]'),input=page.locator('.panel textarea'),kind=page.locator('[data-act=kind]');
 const drop=(target,name,image=false)=>page.locator('.node[data-id='+target+']').evaluate((node,{name,image})=>{
  const dataTransfer=new DataTransfer();
  dataTransfer.items.add(new File(['临时附件'],name,{type:image?'image/png':'text/plain'}));
  node.dispatchEvent(new DragEvent('drop',{bubbles:true,cancelable:true,dataTransfer}))
 },{name,image});
 const selectMode=async label=>{await page.click('[data-act=plus]');await click(label)};
 const change=async (id,patch)=>assert.ok(await page.evaluate(({id,patch})=>commit(g=>Object.assign(g.rooms.find(r=>r.id===id),patch)),{id,patch}));
 const disconnect=async id=>assert.ok(await page.evaluate(id=>commit(g=>g.edges=g.edges.filter(e=>!e.includes('main')||!e.includes(id))),id));
 const restore=()=>page.evaluate(()=>rewind(undo,redo));
 // 测试画布的初始配置只用于验证确认框；切到离线演示之前绝不放行新任务。
 const queued=[],histories=[];let offline=false;
 const guard=route=>{
  const body=route.request().postDataJSON();
  if(body.op==='history')histories.push(body);
  if(body.op==='queue'){
   queued.push(body);
   if(!offline)return route.fulfill({status:409,json:{error:'不应入队'}})
  }
  return route.continue()
 };
 await page.route('**/api',guard);
 await required.check();
 await drop('one','不应改为单发.txt');
 assert.equal(await selected.count(),2);assert.equal(await page.locator('.fileChip').count(),0);
 await input.fill('保留群发');await drop('main','群发.txt');await page.waitForSelector('.fileChip');
 const batch=async issue=>{
  assert.equal(await selected.count(),2);assert.ok(await required.isChecked());
  assert.equal(await input.inputValue(),'保留群发');assert.match(await page.innerText('.files'),/群发.txt/);
  assert.equal(await send.isDisabled(),!!issue);
  if(issue){
   assert.match(await page.innerText('.recipients'),issue);await input.press('Enter');
   const rev=await page.evaluate(async()=>{await windows.get('main').history();return board.revision});
   assert.ok(!histories.some(h=>h.revision===rev&&h.target==='one'))
  }
  assert.equal(queued.length,0)
 };
 await send.click();await page.waitForSelector('.modalPrompt[open]');
 await change('one',{paused:true});await click('确认发送');
 await page.locator('#notice').filter({hasText:'重新核对'}).waitFor();
 await batch(/主管.*已暂停.*移除/);
 await page.click('[data-act=close]');await page.evaluate(()=>openPanel('main'));await batch(/已暂停/);
 await change('one',{paused:false});await batch();
 // 收件人不变但发言方式变化时，旧确认也不能发送。
 await send.click();await page.waitForSelector('.modalPrompt[open]');
 await kind.evaluate(e=>{e.value='ask';e.dispatchEvent(new Event('change'))});await click('确认发送');
 await page.waitForSelector('.modalPrompt',{state:'detached'});await batch();
 assert.equal(await kind.inputValue(),'ask');await selectMode('按策略');
 await change('one',{profile:''});await batch(/主管.*未配置/);await restore();await batch();
 await disconnect('one');await batch(/主管.*未直连/);await restore();await batch();
 assert.ok(await page.evaluate(()=>commit(g=>{
  g.rooms=g.rooms.filter(r=>r.id!=='one');g.edges=g.edges.filter(e=>!e.includes('one'))
 })));
 await batch(/主管.*已删除/);await selected.filter({hasText:'移除'}).click();
 assert.equal(await selected.count(),1);assert.ok(await send.isEnabled());assert.ok(!await required.isVisible());
 assert.equal(await input.inputValue(),'保留群发');assert.match(await page.innerText('.files'),/群发.txt/);
 await restore();await input.fill('');await page.locator('.fileChip [title=移除附件]').click();
 // 空草稿中唯一已选员工断开，不能自动改选唯一剩余员工；显式移除后也不能回填。
 await disconnect('two');assert.match(await selected.innerText(),/开发.*未直连/);assert.ok(await send.isDisabled());
 await selected.click();await page.evaluate(()=>windows.get('main').refresh());
 assert.equal(await selected.count(),0);assert.ok(await send.isDisabled());await restore();
 assert.ok(await page.evaluate(()=>commit(g=>{for(const r of g.rooms)if(['one','two'].includes(r.id))r.profile='demo'})));
 assert.ok(await page.evaluate(()=>['one','two'].every(k=>profile(room(k).profile).provider==='demo')));offline=true;
 await page.locator('.recipients button').filter({hasText:'开发'}).click();
 await selectMode('仅通知');await drop('two','拒绝图片.png',true);
 assert.equal(await kind.inputValue(),'notice');assert.equal(await page.locator('.fileChip').count(),0);
 await selectMode('要求回复');await drop('two','图片.png',true);await page.waitForSelector('.fileChip');
 await selectMode('仅通知');assert.ok(await send.isDisabled());await page.locator('.fileChip [title=移除附件]').click();
 assert.ok(await send.isEnabled());await input.fill('只通知');await drop('two','通知.txt');await page.waitForSelector('.fileChip');
 assert.equal(await kind.inputValue(),'notice');await send.click();
 await page.waitForFunction(()=>jobs.some(j=>j.title==='只通知'&&j.done));
 assert.equal(queued.length,1);assert.equal(queued[0].kind,'notice');assert.equal(queued[0].target,'two');
 assert.equal(queued[0].files[0].name,'通知.txt');
 await selectMode('要求回复');await drop('two','要求回复.txt');await page.waitForSelector('.fileChip');
 assert.equal(await kind.inputValue(),'ask');await selectMode('选择收件人');
 await page.locator('.recipients button').filter({hasText:'主管'}).click();await required.check();
 await input.fill('两人回复');await change('one',{paused:true});assert.ok(await send.isDisabled());
 await change('one',{paused:false});assert.ok(await required.isChecked());await send.click();
 await page.waitForFunction(()=>jobs.some(j=>j.title==='两人回复'&&j.done));
 const result=await page.evaluate(()=>api('task_detail',{id:jobs.find(j=>j.title==='两人回复').id}));
 assert.equal(result.state.status,'已完成');assert.deepEqual(result.state.required_rooms,['two','one']);
 assert.equal(queued.length,2);assert.equal(queued[1].kind,'ask');assert.equal(queued[1].files[0].name,'要求回复.txt');
 assert.deepEqual(queued[1].batch_targets,['two','one']);assert.deepEqual(queued[1].required_rooms,['two','one']);
 await page.unroute('**/api',guard);
 await selected.filter({hasText:'主管'}).click();
 const original=await page.evaluate(()=>{
  const c=document.createElement('canvas');c.width=18;c.height=14;
  c.getContext('2d').fillRect(0,0,18,14);return c.toDataURL().split(',')[1]
 });
 await page.locator('.panel input[type=file]:not([accept]):not([webkitdirectory])').setInputFiles({name:'绿植.png',mimeType:'image/png',buffer:Buffer.from(original,'base64')});
 await page.waitForSelector('.files .chatPicture img');await input.fill('展示绿植');await send.click();
 await page.waitForFunction(()=>jobs.some(j=>j.title==='展示绿植'&&j.done));
 await page.evaluate(()=>windows.get('main').history());
 const picture=page.locator('.feed .me .chatPicture img[alt="绿植.png"]');
 await picture.waitFor();assert.equal(await picture.evaluate(i=>i.naturalWidth),18);
 const [reader]=await Promise.all([page.waitForEvent('popup'),picture.click()]);
 await reader.waitForSelector('img');assert.equal(await reader.locator('img').getAttribute('src'),'data:image/png;base64,'+original);
 await reader.close();
 console.log('图片草稿、会话回读与原图查看 OK');
 console.log('临时画布收件人失效与恢复、显式移除、确认竞态、附件发言方式和必选群发 OK')
}
