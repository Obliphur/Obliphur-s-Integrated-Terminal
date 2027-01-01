'use strict';
const {chromium}=require('playwright');
const assert=require('node:assert/strict');

(async()=>{
 const browser=await chromium.launch({channel:process.env.ORCHESTRA_BROWSER||(process.platform==='win32'?'msedge':'chromium')});
 try{
  const page=await browser.newPage(),errors=[];
  page.setDefaultTimeout(12000);
  page.on('pageerror',e=>errors.push(e.message));
  const response=op=>page.waitForResponse(r=>r.request().method()==='POST'&&r.request().postDataJSON().op===op);
  const button=(selector,name)=>page.locator(selector).getByRole('button',{name,exact:true});
  await page.goto(process.argv[2]);
  await page.waitForSelector('#main');await page.waitForFunction(()=>polledOnce&&!polling);
  const [running,queued]=await page.evaluate(()=>jobs);
  assert.equal(running.status,'执行中');assert.equal(queued.status,'排队中');
  assert.equal(await page.evaluate(()=>getRoomLiveState('one').canvasState),'working');
  await page.click('#main');
  const recipient=page.locator('.recipients button').filter({hasText:'主管'});
  if(await recipient.isVisible()&&await recipient.getAttribute('aria-pressed')!=='true')await recipient.click();
  const guide=button('.feed','补充指示');
  await guide.waitFor();assert.equal(await page.locator('.chatGuide').count(),1);
  assert.match(await page.innerText('.feed'),/排队中 · 等待员工空闲/);
  const full='核对初稿'+'正文。'.repeat(3170)+'尾'+'聊天末尾🎻';
  const long='同一员工排队'+'🎻'.repeat(47993)+'终';
  assert.equal(Array.from(full).length,9520);assert.equal(Array.from(long).length,48000);
  assert.equal(running.message,full);assert.equal(queued.message,long);
  const bubbles=()=>page.locator('.feed article.me').evaluateAll(rows=>rows.map(row=>{
   const copy=row.cloneNode(true);copy.querySelectorAll('.chatReceipt').forEach(e=>e.remove());return copy.textContent
  }));
  assert.ok((await bubbles()).includes(full));assert.ok((await bubbles()).includes(long));
  const composer=page.locator('.panel textarea');
  assert.equal(await composer.getAttribute('maxlength'),null);
  assert.equal(await page.evaluate(text=>{
   const input=document.createElement('textarea');input.value=text;return messageFits(input,48000)
  },long),true);
  await composer.fill(long+'超');await page.click('.panel [data-act=send]');
  assert.equal(await composer.inputValue(),long+'超');await composer.fill('');
  await page.locator('.chatProgress').filter({hasText:'执行中'}).click();
  await button('#tools','补充指示').waitFor();
  await page.keyboard.press('Escape');
  await guide.click();await page.waitForSelector('.chatLink');
  await composer.fill('🎻'.repeat(24001));await page.click('.panel [data-act=send]');
  assert.equal(await composer.inputValue(),'🎻'.repeat(24001));assert.ok(await page.locator('.chatLink').isVisible());
  await page.fill('.panel textarea','改用蓝色');
  const sent=response('interject');await page.click('.panel [data-act=send]');
  const posted=await sent,data=posted.request().postDataJSON();
  assert.equal(data.id,running.id);assert.equal(data.target,'one');
  const receipt=await posted.json();
  assert.ok(receipt.id);assert.equal(receipt.node,running.id);assert.equal(data.node,running.id);
  assert.equal(receipt.status,'delivered');
  await page.waitForFunction(()=>jobs.some(j=>j.calls===2));
  assert.equal(await page.evaluate(()=>jobs[0].message),full);
  assert.ok((await bubbles()).includes(full));
  // 插话和下一轮均推进了版本；旧列表不能取消新的执行快照。
  const stale=await page.evaluate(j=>api('cancel_active',{confirmed:true,versions:{[j.id]:j.rev}}),running);
  assert.equal(stale.count,0);
  const detail=await page.evaluate(j=>api('task_detail',{id:j.id}),running);
  assert.equal(detail.state.status,'执行中');assert.equal(detail.nodes[0].instructions[0].message,'改用蓝色');
  await page.waitForFunction(s=>jobs.some(j=>j.id===s.id&&j.rev===s.rev),detail.state);
  await page.click('#tasks');
  await page.locator('#jobRows .taskRow').filter({hasText:'排队中 · 等待员工空闲'}).waitFor();
  await page.click('#jobControls details summary');
  await button('#jobControls','取消运行任务').click();
  const cancelled=response('cancel_active');await button('.modalPrompt','确认').click();
  const result=await cancelled,versions=result.request().postDataJSON().versions;
  assert.ok(versions[running.id]>running.rev);assert.equal(versions[queued.id],queued.rev);
  assert.equal((await result.json()).count,2);
  await page.waitForFunction(()=>jobs.length===2&&jobs.every(j=>j.finished&&j.status==='已取消'));
  await page.keyboard.press('Escape');
  const requestText='并行交付两个模块\n'+full;
  await composer.fill(requestText);
  const queuedRequest=response('queue');await page.click('.panel [data-act=send]');
  assert.equal((await queuedRequest).request().postDataJSON().message,requestText);
  await page.waitForSelector('#approval[open]');
  const pending=await page.evaluate(()=>jobs.find(j=>j.approval));
  assert.equal(pending.done,false);assert.equal(pending.active,'two');
  assert.equal(pending.message,requestText);
  assert.equal(await page.innerText('#approvalWho'),'申请员工：开发');
  assert.match(await page.innerText('#approvalTitle'),/core\.js$/);
  assert.match(await page.innerText('#approvalRisk'),/新建文件/);
  assert.equal(await page.innerText('#approvalPreview'),'// 已交付');
  assert.ok(await page.isHidden('#approvalDetail'));assert.ok(await page.isHidden('#allowTask'));
  await page.click('#approvalToggle');
  assert.ok((await page.innerText('#approvalDetail')).includes(pending.approval.detail.trim()));
  const approval=response('approve');await page.click('#allow');
  const postedApproval=(await approval).request().postDataJSON();
  assert.equal(postedApproval.approval,pending.approval.id);assert.equal(postedApproval.task_scope,false);
  await page.waitForFunction(id=>jobs.some(j=>j.id===id&&j.finished&&j.status==='已完成'),pending.id);
  await page.reload();await page.waitForFunction(()=>polledOnce&&!polling);
  await page.click('#main');
  if(await recipient.isVisible()&&await recipient.getAttribute('aria-pressed')!=='true')await recipient.click();
  await page.locator('.feed article.peer').filter({hasText:'全文交付结束🎻'}).waitFor();
  assert.ok((await bubbles()).includes(requestText));
  assert.ok((await page.locator('.feed article.peer').allTextContents()).some(s=>s.endsWith('主管已交付'+'结果。'.repeat(1500)+'全文交付结束🎻')));
  assert.deepEqual(errors,[]);
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
