'use strict';
// 真实切换页面，两个画布故意使用相同的员工编号。服务端只使用临时目录与离线回包。
const assert=require('node:assert/strict');
const {chromium}=require('playwright');
(async()=>{
 const browser=await chromium.launch({channel:process.env.ORCHESTRA_BROWSER||(process.platform==='win32'?'msedge':'chromium')});
 const page=await browser.newPage(),errors=[],sends=[];
 page.setDefaultTimeout(12000);
 page.on('pageerror',e=>errors.push(e.message));
 page.on('request',r=>{if(r.method()==='POST'&&r.postDataJSON().op==='queue')sends.push(r.postDataJSON())});
 const ready=async()=>{await page.waitForSelector('#main');await page.waitForFunction(()=>polledOnce&&!polling)};
 const click=name=>page.getByRole('button',{name,exact:true}).click();
 const menu=async name=>{await page.click('[data-act=ctx]');await click(name)};
 const move=async id=>{
  const next=page.waitForEvent('load');await page.evaluate(target=>switchTo(target),id);await next;await ready();
  assert.equal(await page.evaluate(()=>canvasId),id)
 };
 const text='.panel textarea',chip='.panel .fileChip';
 try{
  await page.goto(process.argv[2]);await ready();
  const other=await page.evaluate(async()=>{
   const graph=structuredClone(board);graph.rooms.find(r=>r.id==='one').name='另一主管';
   for(const r of graph.rooms)r.paused=false;
   return (await api('new_canvas',{name:'草稿隔离',graph})).id
  });
  await page.locator('.node[data-id=one]').click();
  await menu('任务编号 · 默认');await page.fill('.modalPrompt input','编号 A');await click('确定');
  await menu('验收条件');await page.fill('.modalPrompt input','单独复查');await click('确定');
  await menu('本次预算与优先级');await page.fill('#tools [name=budget_tokens]','79');await click('确定');
  await page.click('[data-act=plus]');await click('要求回复');
  await page.fill(text,'独立草稿 A');
  await page.locator('.panel input[type=file]:not([accept]):not([webkitdirectory])').setInputFiles({name:'A.txt',mimeType:'text/plain',buffer:Buffer.from('private-A')});
  await page.waitForSelector(chip);
  // 暂存失败不能切画布、不能丢附件或阻止继续编辑。
  await page.evaluate(async other=>{
   const original=api;
   try{
    api=(op,args)=>op==='park_draft'?Promise.reject(Error('模拟暂存失败')):original(op,args);
    await switchTo(other)
   }finally{api=original}
  },other);
  assert.ok(await page.isEditable(text));assert.equal(await page.inputValue(text),'独立草稿 A');
  assert.equal(await page.evaluate(()=>canvasId),'default');await move(other);
  assert.equal(await page.locator('.panel').count(),0);
  await page.locator('.node[data-id=one]').click();assert.equal(await page.inputValue(text),'');
  assert.equal(await page.locator(chip).count(),0);
  const isolated=await page.evaluate(async()=>{
   const original=await api('board',{canvas:'default'}),alt=await api('board',{canvas:'default',resume_draft:'different-window'});
   return !original.draft&&!alt.draft&&!JSON.stringify([localStorage,sessionStorage,history.state]).includes('独立草稿 A')
  });assert.ok(isolated);
  await page.fill(text,'独立草稿 B');await page.click('[data-act=close]');await move('default');
  assert.equal(await page.inputValue(text),'独立草稿 A');assert.equal(await page.inputValue('[data-act=kind]'),'ask');
  assert.match(await page.innerText('.panel h2'),/主管 \/ 编号 A/);assert.match(await page.innerText(chip),/A.txt/);
  const snap=await page.evaluate(()=>windows.get('main').snapshot());
  assert.deepEqual(snap.targets,['one']);assert.equal(snap.criterion,'单独复查');assert.equal(snap.budget.budget_tokens,79);
  assert.equal(snap.files[0].data,Buffer.from('private-A').toString('base64'));assert.equal(sends.length,0);
  await menu('清空草稿');await click('取消');assert.equal(await page.inputValue(text),'独立草稿 A');
  await menu('清空草稿');await page.locator('.modalPrompt .dangerBtn').click();
  await page.waitForFunction(()=>!windows.get('main').input.value);assert.equal(await page.locator(chip).count(),0);
  await move(other);assert.equal(await page.isVisible(text),false);await page.click('#main');
  assert.equal(await page.inputValue(text),'独立草稿 B');assert.equal(await page.innerText('.panel h2'),'另一主管');
  await page.click('[data-act=send]');await page.waitForFunction(()=>!windows.get('main').input.value&&jobs.some(j=>j.finished));
  assert.equal(sends.length,1);assert.equal(sends[0].message,'独立草稿 B');assert.equal(sends[0].canvas,other);
  await move('default');await page.click('#main');assert.equal(await page.inputValue(text),'');
  await move(other);await page.click('#main');assert.equal(await page.inputValue(text),'');assert.equal(sends.length,1);
  // 离开期间另一端暂停了必选员工，不能用剩下的一人替代原批次。
  await page.locator('.recipients button').filter({hasText:'另一主管'}).click();
  await page.click('[data-act=plus]');await click('选择收件人');
  await page.locator('.recipients button').filter({hasText:'开发'}).click();
  await page.check('[data-act=required]');await page.fill(text,'两个收件人');
  await page.locator('.panel input[type=file]:not([accept]):not([webkitdirectory])').setInputFiles({name:'batch.txt',mimeType:'text/plain',buffer:Buffer.from('batch')});
  await page.waitForSelector(chip);await move('default');
  await page.evaluate(async canvas=>{
   const graph=(await api('board',{canvas})).board;graph.rooms.find(r=>r.id==='two').paused=true;
   await api('save_board',{canvas,board:graph})
  },other);
  await move(other);
  assert.equal(await page.locator('.recipients [aria-pressed=true]').count(),2);
  assert.ok(await page.isChecked('[data-act=required]'));assert.ok(await page.isDisabled('[data-act=send]'));
  assert.match(await page.innerText('.recipients'),/开发.*已暂停/);
  assert.match(await page.innerText(chip),/batch.txt/);await page.locator(text).press('Enter');
  assert.equal(await page.inputValue(text),'两个收件人');assert.equal(sends.length,1);
  assert.ok(await page.evaluate(()=>commit(g=>{g.rooms.find(r=>r.id==='two').paused=false})));
  assert.ok(await page.isEnabled('[data-act=send]'));assert.ok(await page.isChecked('[data-act=required]'));
  assert.deepEqual(errors,[])
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
