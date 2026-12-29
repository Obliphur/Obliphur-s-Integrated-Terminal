'use strict';
const assert=require('node:assert/strict');
const path=require('node:path');
const {chromium}=require('playwright');

// 只加载工作区里的真实页面和静态资源，所有请求都在本进程处理。
async function setup(page){
 const rooms=['main','one','two','portal'].map((id,i)=>({id,name:['main','开发','测试','外交官'][i],
  x:i*260,y:0,profile:'',color:'jade',portal:i===3?'other':''}));
 const responses={board:{board:{revision:1,rooms,areas:[],profiles:[],edges:[]},catalog:{rows:[],version:1},available:[],paused:false},
  jobs:{jobs:[],paused:false},catalog:{unchanged:true},unread:0,timers:[],knowledge:{entries:[]}};
 await page.route('**/*',route=>{
  const req=route.request(),url=new URL(req.url());
  if(url.origin!=='http://localhost')return route.abort();
  if(url.pathname==='/api'){
   const op=req.postDataJSON().op;
   return Object.hasOwn(responses,op)?route.fulfill({json:responses[op]}):route.abort()
  }
  const file=url.pathname==='/workflow'?'index.html':url.pathname.slice(1);
  if(!/^[\w-]+\.(js|css|html)$/.test(file))return route.abort();
  return route.fulfill({path:path.join(__dirname,'../orchestra',file)})
 });
 await page.goto('http://localhost/workflow#isolated');
 await page.locator('#main .more').waitFor();
 await page.evaluate(()=>{
  const base=api;
  const entry=(id,summary,scope,source='手动')=>({id,summary,scope,source,kind:scope==='personal'?'经验':'技能',
   enabled:true,successes:5,failures:2,revision:1,updated_at:1700000000});
  const staff={one:{auto:true,share:true,entries:[entry('a','审阅 <img src=x>','personal','task-one'),entry('b','本项目流程','project')]},
   two:{auto:false,share:true,entries:[entry('c','复测','project','task-two'),entry('d','回归','personal')]}};
  const mock=window.mock={staff,revision:17,project:true,calls:[],errors:[]};
  api=async(op,f={})=>{
   if(op==='board'&&mock.remote)return {board:mock.remote};
   if(op!=='knowledge')return base(op,f);
   if(f.scope!=='experience')return {entries:[]};
   mock.calls.push(f);
   if(mock.remote&&!mock.remote.rooms.some(r=>r.id===f.owner))throw Error('请选择当前画布的员工');
   const user=staff[f.owner],item=user?.entries.find(x=>x.id===f.id);
   if(!user||typeof f.search!=='string'||(f.action!=='list'&&f.revision!==mock.revision)){
    mock.errors.push(f);throw Error('参数或列表版本错误')
   }
   if(mock.conflict){mock.conflict=false;mock.revision++;throw Error('版本冲突，请刷新')}
   switch(f.action){
    case 'list':break;
    case 'edit':Object.assign(item,{summary:f.summary,scope:f.audience});break;
    case 'settings':Object.assign(user,{auto:f.auto,share:f.share});break;
    case 'enable':item.enabled=f.enabled;break;
    case 'delete':user.entries=user.entries.filter(x=>x.id!==f.id);break;
    case 'reset':
     if(f.confirm!==true||!['personal','project'].includes(f.audience))throw Error('未确认范围');
     for(const u of f.audience==='project'?Object.values(staff):[user])u.entries=u.entries.filter(x=>x.scope!==f.audience);
     break;
    default:throw Error('未知操作')
   }
   if(f.action!=='list')mock.revision++;
   const result=structuredClone({...user,revision:mock.revision,project:mock.project,
    entries:user.entries.filter(x=>x.summary.includes(f.search)&&(mock.project||x.scope!=='project'))});
   if(mock.hold){
    mock.hold=false;
    await new Promise(resolve=>{mock.release=resolve});
    delete mock.release;
    if(mock.fail)throw Error('过时错误')
   }
   return result
  }
 })
}

async function check(page){
 const dlg=page.locator('#tools'),scope=dlg.getByLabel('记忆类型'),owner=dlg.getByLabel('员工',{exact:true});
 const query=dlg.locator('input[type=search]'),prompt=page.locator('.modalPrompt');
 const text=(root,name)=>root.getByText(name,{exact:true});
 const click=(name,root=dlg)=>text(root,name).click();
 const hold=()=>page.evaluate(()=>{mock.hold=true});
 const release=()=>page.evaluate(()=>mock.release());
 const visible=name=>text(dlg,name).waitFor();
 const calls=()=>page.evaluate(()=>mock.calls);
 async function confirm(name,pattern,cancel=false,root=dlg){
  const before=await calls();
  await click(name,root);await prompt.waitFor();
  assert.match(await prompt.innerText(),pattern);
  assert.deepEqual(await calls(),before);
  await click(cancel?'取消':'确定',prompt);await prompt.waitFor({state:'detached'});
  if(cancel)assert.deepEqual(await calls(),before)
 }
 async function open(){
  await page.click('#tasks');await click('共享记忆',dlg);
  await visible('记录项目');await scope.selectOption({label:'经验与技能'})
 }
 await open();await visible('审阅 <img src=x>');
 assert.equal(await dlg.locator('img').count(),0);
 assert.equal(await text(dlg,'记录项目').isVisible(),false);
 assert.equal(await dlg.locator('input[type=checkbox]').isVisible(),false);
 assert.deepEqual(await owner.locator('option').allTextContents(),['开发','测试']);
 assert.deepEqual((await calls())[0],{scope:'experience',owner:'one',action:'list',search:''});
 await visible('来源：task-one');await visible('来源：手动');
 assert.match(await dlg.innerText(),/成功 5 · 失败 2/);
 // 控制响应到达顺序，而不是依赖定时器。旧员工、旧分类、旧页面都不能留下内容或错误。
 await hold();await click('搜索');assert.equal(await dlg.locator('article').count(),0);
 await owner.selectOption('two');await visible('复测');await release();
 assert.doesNotMatch(await dlg.innerText(),/task-one/);await visible('来源：task-two');
 await hold();await owner.selectOption('one');await scope.selectOption('project');await visible('记录项目');
 await page.evaluate(()=>{mock.fail=true;mock.release()});await visible('暂无匹配记忆');
 assert.equal(await owner.isVisible(),false);assert.doesNotMatch(await dlg.innerText(),/过时错误/);
 await click('记录项目');await dlg.locator('textarea').fill('项目草稿');
 await page.evaluate(()=>{mock.fail=false;mock.project=false});await scope.selectOption('experience');
 await visible('来源：task-one');assert.equal(await dlg.locator('textarea').count(),0);
 assert.equal(await text(dlg,'清空当前项目').count(),0);await click('编辑');
 assert.deepEqual(await dlg.getByLabel('适用范围').locator('option').allTextContents(),['个人','团队','通用']);await click('取消');
 await hold();await click('搜索');await page.keyboard.press('Escape');await dlg.waitFor({state:'hidden'});
 await page.evaluate(()=>{mock.project=true});await open();await visible('本项目流程');await release();await visible('本项目流程');
 await hold();await query.fill('流程');await query.press('Enter');
 await query.fill(' 审阅 ');await query.press('Enter');await visible('来源：task-one');await release();
 assert.equal(await text(dlg,'本项目流程').count(),0);
 await click('编辑');const field=dlg.getByLabel('内容'),range=dlg.getByLabel('适用范围');
 assert.equal(await field.getAttribute('maxlength'),'500');
 assert.deepEqual(await range.locator('option').allTextContents(),['个人','当前项目','团队','通用']);
 await field.fill('   ');await click('保存');assert.equal(await prompt.count(),0);
 await field.fill(' 审阅清单 ');await range.selectOption('team');
 await confirm('保存',/开发.*团队/,true);await confirm('保存',/团队/);await visible('审阅清单');
 assert.deepEqual((await calls()).at(-1),{scope:'experience',owner:'one',action:'edit',id:'a',search:'审阅',revision:17,summary:'审阅清单',audience:'team'});
 await hold();await confirm('停用',/停用/);await owner.selectOption('two');await visible('暂无匹配的经验与技能');
 await release();assert.equal(await text(dlg,'已停用').count(),0);
 await owner.selectOption('one');await visible('已停用');await confirm('恢复',/恢复/);await visible('停用');
 await confirm('自动积累：开',/关闭自动积累/);await visible('自动积累：关');
 await confirm('共享：开',/停止分享和接收/,true);await confirm('共享：开',/停止分享和接收/);await visible('共享：关');
 assert.deepEqual((await calls()).at(-1),{scope:'experience',owner:'one',action:'settings',search:'审阅',revision:21,auto:false,share:false});
 await confirm('共享：关',/允许分享和接收/);await visible('共享：开');
 await page.evaluate(()=>{mock.conflict=true});await confirm('删除',/无法撤销/);await visible('版本冲突，请刷新');
 await click('重新加载');await visible('审阅清单');
 await confirm('删除',/无法撤销/,true);await confirm('删除',/无法撤销/);await visible('暂无匹配的经验与技能');
 await query.fill('');await click('搜索');await visible('本项目流程');
 await owner.selectOption('two');await visible('复测');await visible('来源：task-two');assert.doesNotMatch(await dlg.innerText(),/task-one/);
 await confirm('清空个人',/测试.*个人/,true);
 // 确认期间页面已经更新：不能使用旧的员工或列表版本提交。
 const previous=await calls();await click('清空个人');await prompt.waitFor();
 await owner.evaluate(node=>{node.value='one';node.dispatchEvent(new Event('change'))});
 await click('确定',prompt);await prompt.waitFor({state:'detached'});await visible('本项目流程');
 assert.deepEqual((await calls()).slice(previous.length).map(f=>f.action),['list']);
 await owner.selectOption('two');await visible('复测');await confirm('清空个人',/测试.*个人/);
 assert.deepEqual(await page.evaluate(()=>mock.staff.two.entries.map(x=>x.id)),['c']);
 await confirm('清空当前项目',/当前项目所有员工/);await visible('暂无匹配的经验与技能');
 assert.deepEqual(await page.evaluate(()=>mock.staff.one.entries),[]);
 // 列表返回前员工离开，自动切回可用员工，不能套用旧列表的开关。
 await hold();await click('搜索');await page.evaluate(()=>{
  mock.staff.one.auto=true;mock.original=structuredClone(board);
  board.rooms=board.rooms.filter(r=>r.id!=='two');mock.release()
 });
 await visible('自动积累：开');assert.deepEqual(await owner.locator('option').allTextContents(),['开发']);
 assert.equal((await calls()).at(-1).owner,'one');
 // 确认期间删掉最后一人：取消写入，排除主房间和外交官，名单恢复后允许重新读取。
 const before=await calls();await click('清空个人');await prompt.waitFor();
 await page.evaluate(()=>{board.rooms=board.rooms.filter(r=>r.id!=='one')});
 await click('确定',prompt);await visible('暂无员工');assert.deepEqual(await calls(),before);
 assert.equal(await owner.locator('option').count(),0);
 await page.evaluate(()=>{mock.remote={...mock.original,revision:2}});
 await click('重新加载');await visible('自动积累：开');
 // 其他窗口删人导致接口拒绝时只重读名单和列表，不能向下一人重试写操作。
 await page.evaluate(()=>{mock.remote={...mock.remote,revision:3,rooms:mock.remote.rooms.filter(r=>r.id!=='one')}});
 const count=(await calls()).length;
 await confirm('清空个人',/开发.*个人/);await visible('自动积累：关');
 assert.deepEqual(await owner.locator('option').allTextContents(),['测试']);
 assert.deepEqual((await calls()).slice(count).map(f=>[f.action,f.owner]),[['reset','one'],['list','two']]);
 assert.deepEqual(await page.evaluate(()=>mock.errors),[])
}

(async()=>{
 const browser=await chromium.launch({headless:true,channel:process.env.ORCHESTRA_BROWSER||(process.platform==='win32'?'msedge':'chromium')});
 try{
  const page=await browser.newPage(),errors=[];page.setDefaultTimeout(5000);
  page.on('pageerror',err=>{errors.push(err.message);console.error(err)});
  await setup(page);await check(page);assert.deepEqual(errors,[]);
  if(process.argv[2]){
   const live=await browser.newPage();live.setDefaultTimeout(15000);
   await live.goto(process.argv[2]);await live.waitForSelector('#main');await live.click('#tasks');
   await live.locator('#tools').getByText('共享记忆',{exact:true}).click();
   const dialog=live.locator('#tools'),click=name=>dialog.getByText(name,{exact:true}).click();
   await dialog.getByLabel('记忆类型').selectOption('experience');await click('编辑');
   await dialog.getByLabel('内容').fill('联调修订');await click('保存');
   const confirm=()=>live.locator('.modalPrompt').getByText('确定',{exact:true}).click();
   await confirm();await dialog.getByText('联调修订',{exact:true}).waitFor();
   await click('停用');await confirm();await dialog.getByText('已停用',{exact:true}).waitFor()
  }
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
