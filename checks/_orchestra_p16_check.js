'use strict';
const assert=require('node:assert/strict');
const {chromium}=require('playwright');
async function checkTree(p){
 const summary=p.locator('.workspaceDrawer>details>summary');
 // 暂扣首次响应，收起重开后先返回新内容，再放行旧响应。
 await p.evaluate(()=>{
  const call=api;
  api=(op,ref)=>{
   if(op!=='workspace_tree')return call(op,ref);
   api=call;
   return new Promise(resolve=>{window.finishTree=()=>resolve({entries:[{name:'过期.txt',path:'过期.txt',kind:'file',size:1}]})})
  }
 });
 await summary.click();await p.waitForFunction(()=>window.finishTree!==undefined);
 await summary.click();await summary.click();
 await p.getByRole('button',{name:'demo.py'}).waitFor();await p.evaluate(()=>window.finishTree());
 assert.equal(await p.locator('.workspaceDrawer .bar').count(),4);
 await summary.click();await summary.click();await p.getByRole('button',{name:'demo.py'}).waitFor();
 assert.equal(await p.locator('.workspaceDrawer .bar').count(),4)
}
async function checkReader(p){
 const result=await p.evaluate(()=>{
  const doc=document.implementation.createHTMLDocument();
  renderReader(doc,'示例.md','*斜体* _强调_ 保留 a_b_c **粗体** `*代码*`\n> 连续\n> 引用\n- 一级\n  3. 二级\n     - 三级\n  4. 同级\n- 返回\n<img src="错误"><script>错误</script>');
  const all=selector=>Array.from(doc.querySelectorAll(selector),n=>n.textContent);
  return {em:all('em'),strong:all('strong'),quote:all('blockquote'),code:all('code'),html:all('img,script'),
   root:all('main>ul>li').length,nested:all('li>ol[start="3"]>li>ul>li'),siblings:all('li>ol>li').length}
 });
 assert.deepEqual(result,{em:['斜体','强调'],strong:['粗体'],quote:['连续\n引用'],code:['*代码*'],html:[],root:2,nested:['三级'],siblings:2});
 const cells=await p.evaluate(()=>{
  const doc=document.implementation.createHTMLDocument();
  renderReader(doc,'表.csv','名称,值\r\n甲,"一\r\n二"\r\n乙,2\r');
  return Array.from(doc.querySelectorAll('tbody td'),n=>n.textContent)
 });
 assert.deepEqual(cells,['甲','一\r\n二','乙','2'])
}
async function checkDesktopImages(browser,src){
 const page=await browser.newPage();
 await page.setContent('<dialog id="tools"></dialog>');
 for(const path of ['orchestra/reader.js','orchestra/files.js'])await page.addScriptTag({path});
 const result=await page.evaluate(async src=>{
  const messages=[],file={name:'小图.png',type:'image/png',data:src.split(',')[1]};
  Object.assign(window,{desktop:true,desktopKey:'test',canvasId:'default',board:{revision:1},$:id=>document.getElementById(id),
   el:(tag,text,cls)=>Object.assign(document.createElement(tag),{textContent:text,className:cls}),button:()=>document.createElement('button'),
   api:async()=>({...file,kind:'image',mime:file.type})});
  window.chrome.webview={postMessage:m=>messages.push(m.reader.text)};
  await openWorkspaceFile({path:file.name});openAttachment(file);
  const small=document.querySelectorAll('.readerFallback').length;
  openAttachment({...file,data:'A'.repeat(700000)});
  return {small,large:document.querySelectorAll('.readerFallback[open]').length,sources:messages.map(text=>text===src)}
 },src);
 assert.deepEqual(result,{small:0,large:1,sources:[true,true]});await page.close()
}
async function checkAreaOverlap(p){
 const zone=p.locator('.zone[data-zone="a_old"]'),manage=zone.getByRole('button',{name:'管理工作区：旧工作区'});
 const hits=locator=>locator.evaluate(n=>{
  const r=n.getBoundingClientRect();let count=0;
  for(let x=1;x<=9;x++)for(let y=1;y<=9;y++){
   const hit=document.elementFromPoint(r.left+r.width*x/10,r.top+r.height*y/10);
   if(n.contains(hit))count++
  }
  return count
 });
 await p.locator('#fit').click();
 for(const zoom of ['fit','plus','minus','minus','minus','plus']){
  if(zoom!=='fit')await p.locator('#'+zoom).click();
  assert.equal(await hits(manage),81);
  assert.equal(await hits(p.locator('.node[data-id="two"] strong')),81);
  await manage.click();await p.locator('#areaEditor[open]').waitFor();
  assert.equal(await p.inputValue('#areaName'),'旧工作区');
  await p.locator('#areaEditor [data-close]').click();await p.waitForFunction(()=>areaDraft===null)
 }
 const move=async target=>{
  await target.hover();
  const {x,y,width,height}=await target.boundingBox(),sx=x+width/2,sy=y+height/2;
  const rev=await p.evaluate(()=>board.revision);
  await p.mouse.move(sx,sy);await p.mouse.down();await p.mouse.move(sx+16,sy+8,{steps:4});await p.mouse.up();
  await p.waitForFunction(rev=>!saving&&board.revision>rev,rev)
 };
 await move(zone.locator('.zoneHead b'));await move(zone.locator('.grip'));
 assert.deepEqual(await p.evaluate(()=>{const {x,y,w,h}=board.areas.find(a=>a.id==='a_old');return [x,y,w,h]}),[60,50,280,190]);
 await p.locator('#fit').click();
 console.log('P16 1180×780 员工重叠工作区：管理按钮与员工名称均 81/81 可点，缩放、移动及调整尺寸 OK')
}
async function checkReferenceChoices(p){
 // 在已加载的页面中模拟可用视觉配置，截获请求，不调用实际模型。
 const queued=[];
 const guard=route=>{
  const body=route.request().postDataJSON();
  if(body.op!=='queue')return route.fallback();
  queued.push(body);return route.fulfill({json:{id:'mock-reference'}})
 };
 await p.route('**/api',guard);
 await p.evaluate(()=>{
  if(!available.includes('codex'))available.push('codex');
  room('one').profile=room('two').profile='mock';
  board.rooms.push({...room('two'),id:'three',name:'下游乙'});
  board.edges.push(['one','three']);
  windows.get('main').refresh()
 });
 const dialog=p.locator('.modalPrompt[open]'),send=p.locator('[data-act=send]:visible');
 async function attach(){
  await p.evaluate(()=>windows.get('main').addFiles([new File(['mock'],'样图.png',{type:'image/png'})],null,'one'));
  await send.click();await dialog.locator('summary').click()
 }
 await attach();
 const boxes=dialog.getByRole('checkbox');assert.equal(await boxes.count(),2);
 assert.equal(await boxes.first().isChecked(),false);
 await boxes.first().check();await dialog.getByText('取消').click();assert.equal(queued.length,0);
 await send.click();await dialog.locator('summary').click();assert.equal(await boxes.first().isChecked(),false);
 await boxes.first().check();await boxes.last().check();await dialog.locator('.primary').click();
 await p.waitForFunction(()=>!document.querySelector('.files .fileChip'));
 assert.deepEqual(queued[0].reference_targets,['two','three']);assert.equal(queued[0].attachment_target,undefined);
 await attach();assert.equal(await boxes.first().isChecked(),false);await dialog.locator('.primary').click();
 await p.waitForFunction(()=>!document.querySelector('.files .fileChip'));
 assert.deepEqual(queued[1].reference_targets,[]);await p.unroute('**/api',guard);
 console.log('P16 原附件确认框按次授权、取消与下次发送默认不共享 OK')
}
async function check(){
 const browser=await chromium.launch({channel:process.env.ORCHESTRA_BROWSER||(process.platform==='win32'?'msedge':'chromium'),headless:true});
 try{
  const p=await browser.newPage({viewport:{width:1180,height:780}}),errors=[],url=new URL(process.argv[2]);
  p.on('pageerror',e=>{console.error(e);errors.push(e.message)});p.setDefaultTimeout(12000);
  // 只拦截外域请求。本地 API 回退走浏览器默认处理，避免弹窗关闭时二次接管请求。
  await p.context().route(request=>request.origin!==url.origin,r=>r.abort());
  await p.goto(url.href);await p.waitForSelector('.node[data-id="one"]');
  await checkAreaOverlap(p);
  await p.locator('.zone[data-zone="a"]').getByRole('button',{name:'管理工作区：测试工作区'}).click();
  assert.equal(await p.inputValue('#areaLevel'),'1');
  await p.selectOption('#areaLevel','5');
  await p.locator('#areaForm .primary').click();
  await p.waitForFunction(()=>board.areas[0].level===5);
  assert.equal(await p.evaluate(()=>fileAccess(board,room('one')).level),2);
  await p.evaluate(()=>properties(room('one')));
  await p.locator('#level').evaluate(field=>revealRoomField(field));
  await p.selectOption('#level','inherit');
  await p.locator('#roomForm').evaluate(form=>form.requestSubmit());
  await p.getByText(/可读写工作区内外的文件.*高风险操作仍可能需要确认/).waitFor();
  await p.getByRole('button',{name:'确认变更'}).click();
  await p.waitForFunction(()=>fileAccess(board,room('one')).level===5&&!$('room').open);
  await p.reload();await p.waitForSelector('.node[data-id="one"]');
  assert.equal(await p.evaluate(()=>fileAccess(board,room('one')).level),5);
  await checkReader(p);
  await p.locator('.zoneHead').getByText('文件',{exact:true}).first().click();await checkTree(p);
  async function preview(name){
   const button=p.getByRole('button',{name,exact:true});await button.waitFor();
   const [w]=await Promise.all([p.waitForEvent('popup',{timeout:12000}),button.click()]);
   w.setDefaultTimeout(6000);await w.waitForSelector('main');return w
  }
  const csv=await preview('sample.csv');
  assert.equal(await csv.locator('tbody td').first().textContent(),'一,二');
  assert.ok(await csv.locator('th input').first().evaluate(n=>n.offsetWidth<=150&&n.offsetWidth<=n.parentElement.clientWidth));
  await csv.locator('th button').last().click();assert.equal(await csv.locator('tbody td').first().textContent(),'乙');
  await csv.locator('th input').first().fill('二');assert.equal(await csv.locator('tbody tr').count(),1);await csv.close();
  const json=await preview('sample.json');await json.getByText(/列表/).first().waitFor();await json.close();
  const code=await preview('demo.py');assert.equal(await code.locator('pre b').first().textContent(),'def');await code.close();
  const image=await preview('pixel.png');await image.waitForFunction(()=>document.querySelector('img')?.naturalWidth===1);
  await image.getByText('放大').click();assert.equal(await image.locator('img').evaluate(i=>i.style.width),'125%');
  await checkDesktopImages(browser,await image.locator('img').getAttribute('src'));await image.close();
  await p.locator('.workspaceDrawer .bar').filter({hasText:'demo.py'}).getByText('历史').click();
  await p.locator('#toolBody .fileHistory summary').first().click();await p.getByText('回退此修改').click();await p.locator('.modalPrompt').getByText('取消').click();
  await p.evaluate(id=>taskDetail(id),process.argv[3]);await p.locator('.taskMore>summary').click();await p.getByText('文件历史',{exact:true}).click();await p.locator('#toolBody .fileHistory summary').first().waitFor();
  await p.evaluate(()=>{document.querySelector('#tools').close();const d=el('div','','testChips');document.body.append(d);rich(d,'查看 D1/demo.py \x60sample.json\x60','one')});
  assert.equal(await p.locator('.testChips button').count(),2);
  await p.locator('.testChips').evaluate(d=>d.style.cssText='position:fixed;top:80px;left:10px;z-index:99999');
  const chat=await preview('D1/demo.py');await chat.locator('pre b').first().waitFor();await chat.close();
  await p.locator('.testChips').evaluate(d=>rich(d,'D1/pixel.png ![预览](D1/pixel.png) ![外链](https://example.invalid/a.png)','one'));
  await p.waitForFunction(()=>document.querySelectorAll('.testChips .chatPicture img').length===2);
  assert.deepEqual(await p.locator('.testChips img').evaluateAll(rows=>rows.map(i=>i.alt)),['D1/pixel.png','预览']);
  await p.locator('.testChips .chatPicture').evaluateAll(rows=>rows.forEach(b=>b.remove()));
  console.log('聊天工作区图片路径、Markdown 图片与外链隔离 OK');
  const choose=route=>{
   const req=route.request().postDataJSON();
   if(req.op==='workspace_preview'&&!req.folder)return route.fulfill({json:{choices:{D1:'测试工作区',D2:'备用'}}});
   return route.fallback()
  };
  await p.route('**/api',choose);await p.getByRole('button',{name:'sample.json',exact:true}).click();
  const chosen=await preview('D1 · 测试工作区');await chosen.close();await p.unroute('**/api',choose);
  assert.equal(await p.locator('#tools').evaluate(d=>d.open),false);
  await p.evaluate(()=>{const dt=new DataTransfer();dt.items.add(new File(['ok'],'拖入.txt',{type:'text/plain'}));const n=document.querySelector('.node[data-id="one"]');n.dispatchEvent(new DragEvent('drop',{bubbles:true,cancelable:true,dataTransfer:dt}))});
  await p.locator('.files .fileChip').filter({hasText:'拖入.txt'}).waitFor();
  await p.locator('.files [title="移除附件"]').click();
  await p.evaluate(()=>{const dt=new DataTransfer();dt.items.add(new File(['ok'],'转交.txt',{type:'text/plain'}));document.querySelector('.node[data-id="two"]').dispatchEvent(new DragEvent('drop',{bubbles:true,cancelable:true,dataTransfer:dt}))});
  await p.locator('.modalPrompt .primary').click();await p.locator('.files .fileChip').filter({hasText:'下游'}).waitFor();
  await p.locator('.files [title="移除附件"]').click();await checkReferenceChoices(p);
  await p.unrouteAll({behavior:'wait'});
  await p.context().unrouteAll({behavior:'wait'});
  assert.deepEqual(errors,[]);
  console.log('P16 文件树重开竞态、目录选择、Markdown、CSV 换行筛选排序、JSON、代码、图片缩放与桌面大小回退、历史入口、路径芯片和拖放 OK')
 }finally{await browser.close()}
}
check().catch(e=>{console.error(e);process.exitCode=1});
