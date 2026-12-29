'use strict';
const assert=require('node:assert/strict');
const {chromium}=require('playwright');
async function check(){
 const browser=await chromium.launch({channel:process.env.ORCHESTRA_BROWSER||(process.platform==='win32'?'msedge':'chromium'),headless:true});
 try{
  const p=await browser.newPage(),errors=[],url=new URL(process.argv[2]);
  p.on('pageerror',e=>errors.push(e.message));p.setDefaultTimeout(10000);
  await p.context().route('**/*',r=>new URL(r.request().url()).origin===url.origin?r.continue():r.abort());
  await p.goto(url.href);await p.waitForSelector('.node[data-id="one"]');
  await p.locator('.zoneHead').getByText('文件',{exact:true}).first().click();
  await p.locator('.workspaceDrawer summary').click();
  await p.locator('.workspaceDrawer .bar').filter({hasText:'a.txt'}).getByText('历史').click();
  const body=p.locator('#toolBody'),click=text=>body.getByText(text,{exact:true}).click();
  await body.locator('summary').first().click();await click('查看所属任务的文件历史');
  await click('预览整个任务的回退');
  await body.getByText('共 2 个文件，回退 2 个').waitFor();
  assert.equal(await body.locator('summary').count(),2);
  assert.match(await body.innerText(),/删除新建文件/);
  await click('回退 2 个文件');await p.locator('.modalPrompt').getByText('取消').click();
  await click('回退 2 个文件');await p.locator('.modalPrompt').getByText('确认回退').click();
  await p.locator('.taskMore>summary').click();await click('文件历史');await click('预览整个任务的回退');
  await body.getByText('共 2 个文件，回退 0 个').waitFor();assert.deepEqual(errors,[]);
  console.log('P33.3 工作区至任务文件历史、预览、取消与确认回退页面 OK');
 }finally{await browser.close()}
}
check().catch(e=>{console.error(e);process.exitCode=1});
