'use strict';
const assert=require('node:assert/strict');
const {chromium}=require('playwright');
(async()=>{
 const browser=await chromium.launch({channel:process.env.ORCHESTRA_BROWSER||(process.platform==='win32'?'msedge':'chromium')});
 const page=await browser.newPage({viewport:{width:1080,height:720}}),errors=[];
 page.on('pageerror',err=>errors.push(err.message));page.setDefaultTimeout(16000);
 const send=async message=>{await page.fill('.panel textarea',message);await page.click('.panel [data-act=send]')};
 const tools=page.locator('#tools');
 const press=(root,name)=>root.getByRole('button',{name,exact:true}).click();
 try{
  await page.goto(process.argv[2]);await page.click('#main');await send('核对当前分工');
  await page.click('#tasks');await tools.locator('.taskTitle').click();
  await tools.getByText('继续任务',{exact:true}).waitFor();
  assert.match(await tools.innerText(),/重复执行/);
  assert.equal(await tools.locator('.taskActions .primary').innerText(),'补充指示并继续');
  assert.equal(await tools.getByText('查看详情',{exact:true}).count(),0);
  console.log('执行中保持详情打开，自动转到失败并提供续办 OK');
  await press(tools,'继续任务');await page.locator('.feed').getByText('原任务已续办').waitFor();
  await send('写入 demo.txt');await page.waitForSelector('#approval[open]');
  assert.ok(await page.locator('#approval h2').evaluate(h=>h.innerText.endsWith('demo.txt')&&h.scrollWidth<=h.clientWidth+1));
  assert.equal(await page.isVisible('#approvalDetail'),false);
  await page.click('#approvalToggle');assert.match(await page.innerText('#approvalDetail'),/仅写一次/);
  assert.equal(await page.evaluate(()=>plainApproval({title:'确认高风险程序操作',detail:$('approvalDetail').textContent})),undefined);
  await page.evaluate(()=>api('pause',{value:true}));await page.click('#allow');
  await page.waitForSelector('#approval[open] .planWarn');assert.match(await page.innerText('#approval'),/已暂停/);
  await page.click('#later');await page.click('#tasks');await press(tools,'恢复全部画布任务');
  await press(page.locator('.modalPrompt'),'确认');await page.waitForFunction(()=>!paused);
  await press(tools,'授权');await page.click('#allow');await page.waitForFunction(()=>jobs.length===2&&jobs.every(j=>j.finished));
  assert.deepEqual(errors,[]);
 }catch(e){console.error((await page.locator('body').innerText()).slice(-800),errors);throw e}
 finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
