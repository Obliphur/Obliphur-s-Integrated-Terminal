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
  await tools.locator('.taskWork>summary').click();assert.match(await tools.innerText(),/工作摘要/);
  assert.doesNotMatch(await tools.innerText(),/list_connections|工具队列|时间线|执行记录/);
  await tools.locator('.taskMore>summary').click();await tools.getByText('历史记录',{exact:true}).click();
  assert.match(await tools.innerText(),/执行记录/);assert.match(await tools.innerText(),/list_connections/);
  assert.equal(await tools.locator('.taskActions .primary').innerText(),'补充指示并继续');
  assert.equal(await tools.getByText('查看详情',{exact:true}).count(),0);
  console.log('执行中保持详情打开，自动转到失败并提供续办 OK');
  await press(tools,'继续任务');await page.locator('.feed').getByText('原任务已续办').waitFor();
  await send('写入 demo.txt');await page.waitForSelector('#approval[open]');
  assert.ok(await page.locator('#approval h2').evaluate(h=>h.innerText.endsWith('demo.txt')&&h.scrollWidth<=h.clientWidth+1));
  assert.equal(await page.isVisible('#approvalDetail'),false);
  const request=await page.evaluate(()=>jobs.find(j=>j.approval).approval);
  assert.ok(request.applicant&&request.scope_label&&request.scope);
  assert.equal(await page.innerText('#allowTask'),'允许并不再询问同类请求');
  assert.ok((await page.innerText('#approvalScope')).includes(request.scope_label));
  assert.match(await page.innerText('#approvalRisk'),/新建文件/);
  await page.click('#approvalToggle');assert.match(await page.innerText('#approvalDetail'),/仅写一次/);
  assert.equal(await page.evaluate(()=>plainApproval({title:'确认高风险程序操作',detail:$('approvalDetail').textContent})),undefined);
  await page.evaluate(()=>api('pause',{value:true}));await page.click('#allow');
  await page.waitForSelector('#approval[open] .planWarn');assert.match(await page.innerText('#approval'),/已暂停/);
  await page.click('#later');await page.click('#tasks');await press(tools,'恢复全部画布任务');
  await press(page.locator('.modalPrompt'),'确认');await page.waitForFunction(()=>!paused);
  await press(tools,'授权');await page.click('#allow');await page.waitForFunction(()=>jobs.length===2&&jobs.every(j=>j.finished));
  await page.keyboard.press('Escape');await send('分组整理');
  const checkFile=async name=>{
   await page.waitForFunction(name=>$('approval').open&&$('approvalTitle').textContent.endsWith(name),name)
  };
  await checkFile('首份.txt');await page.click('#allowTask');
  // 第二份同目录文档已复用，扩展名改变必须再确认；从原详情撤销，再验证后续申请。
  await checkFile('变更.md');await page.click('#later');await page.click('#tasks');
  await tools.getByRole('button',{name:'分组整理',exact:true}).click();
  await tools.locator('.taskMore>summary').click();await press(tools,'撤销本任务授权');
  await tools.locator('.taskMore[open]').waitFor();await tools.getByText('撤销本任务授权',{exact:true}).waitFor({state:'detached'});
  await press(tools,'查看授权');await checkFile('变更.md');await page.click('#allow');
  await checkFile('重新确认.txt');await page.click('#allowTask');
  await checkFile('密码.txt');assert.ok(await page.isHidden('#allowTask'));
  assert.ok(await page.isVisible('#approvalDetail'));assert.match(await page.innerText('#approvalDetail'),/仅测试/);
  await page.click('#allow');await page.waitForFunction(()=>jobs.length===3&&jobs.every(j=>j.finished));
  assert.deepEqual(errors,[]);
 }catch(e){console.error((await page.locator('body').innerText()).slice(-800),errors);throw e}
 finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
