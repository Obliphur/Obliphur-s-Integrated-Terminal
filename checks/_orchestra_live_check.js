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
  await page.locator('.chatProgress').filter({hasText:'执行中'}).click();
  await button('#tools','补充指示').waitFor();
  await page.keyboard.press('Escape');
  await guide.click();await page.waitForSelector('.chatLink');
  await page.fill('.panel textarea','改用蓝色');
  const sent=response('interject');await page.click('.panel [data-act=send]');
  const posted=await sent,data=posted.request().postDataJSON();
  assert.equal(data.id,running.id);assert.equal(data.target,'one');
  const receipt=await posted.json();
  assert.ok(receipt.id);assert.equal(receipt.node,running.id);assert.equal(data.node,running.id);
  assert.equal(receipt.status,'delivered');
  await page.waitForFunction(()=>jobs.some(j=>j.calls===2));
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
  assert.deepEqual(errors,[]);
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
