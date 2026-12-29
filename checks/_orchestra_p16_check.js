'use strict';
const assert=require('node:assert/strict');
const {chromium}=require('playwright');
async function check(){
 const browser=await chromium.launch({channel:process.env.ORCHESTRA_BROWSER||(process.platform==='win32'?'msedge':'chromium'),headless:true});
 try{
  const p=await browser.newPage(),errors=[],url=new URL(process.argv[2]);
  p.on('pageerror',e=>{console.error(e);errors.push(e.message)});p.setDefaultTimeout(12000);
  await p.context().route('**/*',r=>new URL(r.request().url()).origin===url.origin?r.continue():r.abort());
  await p.goto(url.href);await p.waitForSelector('.node[data-id="one"]');
  await p.evaluate(()=>editArea(board.areas[0]));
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
  await p.locator('.zoneHead').getByText('文件',{exact:true}).first().click();await p.locator('.workspaceDrawer summary').click();
  async function preview(name){
   const button=p.getByRole('button',{name,exact:true});await button.waitFor();
   const [w]=await Promise.all([p.waitForEvent('popup',{timeout:12000}),button.click()]);
   w.setDefaultTimeout(6000);await w.waitForSelector('main');return w
  }
  const csv=await preview('sample.csv');
  assert.equal(await csv.locator('tbody td').first().textContent(),'一,二');
  await csv.locator('th button').last().click();assert.equal(await csv.locator('tbody td').first().textContent(),'乙');
  await csv.locator('th input').first().fill('二');assert.equal(await csv.locator('tbody tr').count(),1);await csv.close();
  const json=await preview('sample.json');await json.getByText(/列表/).first().waitFor();await json.close();
  const code=await preview('demo.py');assert.equal(await code.locator('pre b').first().textContent(),'def');await code.close();
  const image=await preview('pixel.png');await image.waitForFunction(()=>document.querySelector('img')?.naturalWidth===1);
  await image.getByText('放大').click();assert.equal(await image.locator('img').evaluate(i=>i.style.width),'125%');await image.close();
  await p.locator('.workspaceDrawer .bar').filter({hasText:'demo.py'}).getByText('历史').click();
  await p.locator('#toolBody summary').first().click();await p.getByText('回退此修改').click();await p.locator('.modalPrompt').getByText('取消').click();
  await p.evaluate(id=>taskDetail(id),process.argv[3]);await p.locator('.taskMore>summary').click();await p.getByText('文件历史',{exact:true}).click();await p.locator('#toolBody summary').first().waitFor();
  await p.evaluate(()=>{document.querySelector('#tools').close();const d=el('div','','testChips');document.body.append(d);rich(d,'查看 D1/demo.py \x60sample.json\x60','one')});
  assert.equal(await p.locator('.testChips button').count(),2);
  await p.locator('.testChips').evaluate(d=>d.style.cssText='position:fixed;top:80px;left:10px;z-index:99999');
  const chat=await preview('D1/demo.py');await chat.locator('pre b').first().waitFor();await chat.close();
  await p.evaluate(()=>{const dt=new DataTransfer();dt.items.add(new File(['ok'],'拖入.txt',{type:'text/plain'}));const n=document.querySelector('.node[data-id="one"]');n.dispatchEvent(new DragEvent('drop',{bubbles:true,cancelable:true,dataTransfer:dt}))});
  await p.locator('.files .fileChip').filter({hasText:'拖入.txt'}).waitFor();
  await p.locator('.files [title="移除附件"]').click();
  await p.evaluate(()=>{const dt=new DataTransfer();dt.items.add(new File(['ok'],'转交.txt',{type:'text/plain'}));document.querySelector('.node[data-id="two"]').dispatchEvent(new DragEvent('drop',{bubbles:true,cancelable:true,dataTransfer:dt}))});
  await p.locator('.modalPrompt .primary').click();await p.locator('.files .fileChip').filter({hasText:'下游'}).waitFor();
  assert.deepEqual(errors,[]);
  console.log('P16 工作流文件树、CSV 筛选排序、JSON、代码、图片缩放、历史入口、路径芯片和拖放 OK')
 }finally{await browser.close()}
}
check().catch(e=>{console.error(e);process.exitCode=1});
