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
  const body=p.locator('#toolBody'),click=text=>body.getByText(text,{exact:true}).click();
  // 扩展测试目录以产生分页、嵌套和滚动；历史、回退请求仍走真实后端。
  const tree=async route=>{
   const req=route.request().postDataJSON();
   if(req.op!=='workspace_tree')return route.fallback();
   if(req.path==='子目录')return route.fulfill({json:{entries:[{name:'测试',path:'子目录/测试',kind:'file',size:2048}]}});
   if(!req.offset)return route.fulfill({json:{more:400,entries:Array.from({length:24},(_,i)=>({name:'文件'+i,path:'文件'+i,kind:'file',size:1536}))}});
   const data=await (await route.fetch({postData:{...req,offset:0}})).json();
   data.entries.unshift({name:'子目录',path:'子目录',kind:'directory'});return route.fulfill({json:data})
  };
  await p.route('**/api',tree);
  await p.locator('.zoneHead').getByText('文件',{exact:true}).first().click();
  await p.locator('.workspaceDrawer summary').click();await click('加载更多');
  assert.equal(await body.locator('.bar span').first().textContent(),'1.5 KB');
  await click('子目录');await body.locator('details details .bar').first().waitFor();
  const row=name=>body.locator('.workspaceDrawer>details>div>.bar').filter({hasText:name});
  await row('b.txt').scrollIntoViewIfNeeded();
  const scroll=await p.locator('#tools').evaluate(d=>d.scrollTop);assert.ok(scroll>0);
  async function rollbackB(size){
   await row('b.txt').getByText('历史').click();await body.locator('.fileHistory summary').first().click();await click('回退此修改');
   await p.locator('.modalPrompt').getByText('回退',{exact:true}).click();
   await row('b.txt').getByText(size,{exact:true}).waitFor()
  }
  await rollbackB('3 B');
  await p.waitForFunction(y=>Math.abs($('tools').scrollTop-y)<2,scroll);
  assert.equal(await body.locator('details[open]').count(),2);
  await rollbackB('7 B');await p.unroute('**/api',tree);
  await row('a.txt').getByText('历史').click();
  await body.locator('.fileHistory summary').first().click();await click('查看所属任务的文件历史');
  await click('预览整个任务的回退');
  await body.getByText('共 2 个文件，回退 2 个').waitFor();
  assert.equal(await body.locator('summary').count(),2);
  assert.match(await body.innerText(),/删除新建文件/);
  await click('回退 2 个文件');await p.locator('.modalPrompt').getByText('取消').click();
  const stale=route=>{
   const req=route.request().postDataJSON();
   if(req.op==='task_file_rollback')return route.continue({postData:JSON.stringify({...req,plan:'失效预览'})});
   return route.fallback()
  };
  await p.route('**/api',stale);
  await click('回退 2 个文件');await p.locator('.modalPrompt').getByText('确认回退').click();
  await body.getByText(/请重新预览并确认回退/).waitFor();await p.unroute('**/api',stale);
  assert.ok(await body.getByText('回退 2 个文件').isEnabled());
  await click('重新预览');await body.getByText('重新预览',{exact:true}).waitFor({state:'detached'});
  await click('回退 2 个文件');await p.locator('.modalPrompt').getByText('确认回退').click();
  await p.locator('.taskMore>summary').click();await click('文件历史');await click('预览整个任务的回退');
  await body.getByText('共 2 个文件，回退 0 个').waitFor();assert.deepEqual(errors,[]);
  console.log('P33.3 单条回退保留文件树与滚动、任务预览、取消、过期计划拒绝与重新预览回退 OK');
 }finally{await browser.close()}
}
check().catch(e=>{console.error(e);process.exitCode=1});
