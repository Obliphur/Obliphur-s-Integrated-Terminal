'use strict';
const assert = require('node:assert/strict');
const { chromium } = require('playwright');
const url = new URL('http://localhost/');
const replies = new Map();
let seq = 0;
const pipe = require('node:readline').createInterface({ input: process.stdin });
pipe.on('line', line => {
  const msg = JSON.parse(line);
  replies.get(msg.id)(msg);
  replies.delete(msg.id);
});
function callPy(payload) {
  return new Promise(resolve => {
    replies.set(++seq, resolve);
    process.stdout.write(JSON.stringify([seq, payload]) + '\n');
  });
}
async function dispatch(route) {
  const req = route.request(), target = new URL(req.url());
  if (target.origin !== url.origin) return route.abort();
  if (target.pathname === '/api') {
    const result = await callPy(req.postDataJSON());
    return route.fulfill({ status: result.error ? 400 : 200, json: result.error ? result : result.data });
  }
  const file = (target.pathname === '/' || target.pathname === '/office' || target.pathname === '/workflow')
    ? 'index.html' : target.pathname.slice(1);
  if (!['index.html','task_center.js','board.css','board.js','areas.js','reader.js','studio.js','resources.js','files.js','files.css','knowledge.js','advisor.js','rehearsal.css','rehearsal_chars.js','rehearsal.js'].includes(file)) {
    return route.abort();
  }
  return route.fulfill({ path: 'orchestra/' + file });
}

// 在隔离页面复用真实刷新和缩放路径，固定楼层与工位密度，便于前后对照。
async function stress(page) {
  const cdp = await page.context().newCDPSession(page);
  const heap = async () => {
    await cdp.send('HeapProfiler.collectGarbage');
    return (await cdp.send('Runtime.getHeapUsage')).usedSize;
  };
  await page.evaluate(() => {
    const st = RehearsalOffice._debugState();
    clearInterval(st.liveTimer);
    window.realApi = api;
    window.sampleRoom = structuredClone(st.building.floors[0].rooms[0]);
    window.sampleEmp = structuredClone(st.live.employees[0]);
  });
  for (const size of [10,50,100]) {
    await page.evaluate(async size=>{
      const st=RehearsalOffice._debugState();
      const floors=[], employees=[], room_summaries={};
      for(let i=0;i<size;i++){
        if(i%15===0) floors.push({id:'f'+i,label:(floors.length+1)+'F',rooms:[]});
        const id='room'+Math.floor(i/5);
        if(i%5===0){
          floors.at(-1).rooms.push({...sampleRoom,id,name:id});
          room_summaries[id]={count:5,working:0,attention:0,errors:0,tokens:0};
        }
        employees.push({...sampleEmp,id:'e'+i,name:'员工'+i,is_main:false,room_id:id,slot_x:.8+1.55*(i%5),pose:'stand_idle'});
      }
      const building={...st.building,floors,edit_revision:size};
      const live={...st.live,employees,room_summaries,edit_revision:size,unassigned_ids:[],collaboration:{events:[],meetings:[]}};
      api=async(op,args)=>op==='office_live'?live:op==='office_building'?{canvas:st.canvas,building,live}:realApi(op,args);
      await RehearsalOffice.onBoardChanged();
      document.querySelector('.rh-zoom button:nth-child(2)').click();
      window.liveFixture=live;
    },size);
    const measure = async (cycles,change) => page.evaluate(async ([cycles,change])=>{
      const el=document.querySelector('#rehearsal'), times=[];
      let mutations=0;
      const obs=new MutationObserver(rows=>{mutations+=rows.length;});
      obs.observe(el,{subtree:true,attributes:true,childList:true,characterData:true});
      for(let i=0;i<cycles;i++){
        if(change){
          const emp=liveFixture.employees[i%liveFixture.employees.length];
          emp.pose=emp.pose==='stand_idle'?'stand_think':'stand_idle';
          emp.busy=!emp.busy;
        }
        const t=performance.now();
        await RehearsalOffice.onBoardChanged();
        el.querySelector('.rh-building').getBoundingClientRect();
        times.push(performance.now()-t);
      }
      obs.disconnect();
      times.sort((a,b)=>a-b);
      return {cycles,median:times[Math.floor(cycles*.5)],p95:times[Math.floor(cycles*.95)],mutations};
    },[cycles,change]);
    const idle=await measure(25,false);
    assert.equal(idle.mutations,0);
    const busy=await measure(30,true);
    assert.ok(busy.mutations>0);
    const zoom=await page.evaluate(async()=>{
      const z=document.querySelector('.rh-zoom'), times=[];
      for(let i=0;i<16;i++){
        await new Promise(requestAnimationFrame);
        const t=performance.now();
        z.querySelector(i%8<4?'button:last-child':'button:first-child').click();
        document.querySelector('.rh-world').getBoundingClientRect();
        times.push(performance.now()-t);
      }
      return times.sort((a,b)=>a-b)[8];
    });
    const nodes=await page.locator('#rehearsal *').count();
    if(size===100){
      const n=Number(process.env.OFFICE_CYCLES||100);
      await measure(100,true);
      const start=await heap(), run=await measure(n,true), end=await heap();
      console.error(JSON.stringify({run,heapDelta:end-start}));
      assert.ok(end-start<8*1024*1024);
      const seconds=Number(process.env.OFFICE_SOAK_SECONDS||0);
      if(seconds>0){
        const initial=await heap(), deadline=Date.now()+seconds*1000;
        let ticks=0;
        while(Date.now()<deadline){
          await page.waitForTimeout(Math.min(2500,Math.max(0,deadline-Date.now())));
          await measure(1,true);
          ticks++;
        }
        const delta=(await heap())-initial;
        console.error(JSON.stringify({seconds,ticks,heapDelta:delta}));
        assert.ok(delta<8*1024*1024);
      }
      assert.equal(await page.locator('.rh-room').count(),20);
      assert.equal(await page.locator('.rh-actor').count(),100);
    }
    if(size===10){
      // 仅日常展示跨房间闲逛，回到工作模式后恢复原房间。
      await page.evaluate(async()=>{
        for (const emp of liveFixture.employees) emp.busy=false;
        Object.assign(liveFixture.employees[0], {work_state:'idle',outing:{
          room_id:'room1',slot_x:2,pose:'stand_idle',active_facility:'',flip:false}});
        await RehearsalOffice.onBoardChanged();
      });
      const actorRoom=()=>page.locator('.rh-actor[data-emp="e0"]').evaluate(el=>el.closest('.rh-room').dataset.room);
      assert.equal(await actorRoom(),'room1');
      await page.click('#rhModeBtn');
      await page.click('#rhModeMenu [data-mode=work]');
      assert.equal(await actorRoom(),'room0');
      await page.click('#rhModeBtn');
      await page.click('#rhModeMenu [data-mode=daily]');
      assert.equal(await actorRoom(),'room1');
      // 开启简卡后，五人房间缩略展示两行。选中末位员工仍需保留，退出后恢复优先顺序。
      await page.click('#rhCoverToggle');
      await page.fill('.rh-search','员工4');
      await page.press('.rh-search','Enter');
      await page.evaluate(()=>{
        for(let i=0;i<12;i++) document.querySelector('.rh-zoom button').click();
      });
      const rows=page.locator('.rh-room[data-room="room0"] .rh-map-person');
      assert.equal(await rows.count(),2);
      assert.equal(await rows.last().getAttribute('data-emp'),'e4');
      assert.ok(await rows.last().evaluate(el=>el.classList.contains('selected')));
      await page.keyboard.press('Escape');
      assert.equal(await rows.last().getAttribute('data-emp'),'e1');
      await page.evaluate(async()=>{
        Object.assign(liveFixture.employees[4], {attention_kind:'error',needs_attention:true,attention_label:'异常'});
        Object.assign(liveFixture.employees[2], {attention_kind:'approval',needs_attention:true,attention_label:'待审批'});
        await RehearsalOffice.onBoardChanged();
      });
      await page.click('#rhModeBtn');
      await page.click('#rhModeMenu [data-mode=work]');
      assert.match(await page.locator('[data-warning=error] .rh-map-warning').innerText(),/执行异常.*2 人/);
      assert.equal(await rows.first().getAttribute('data-emp'),'e4');
      assert.match(await rows.last().innerText(),/待审批/);
      await page.click('#rhModeBtn');
      await page.click('#rhModeMenu [data-mode=daily]');
      assert.equal(await page.locator('[data-warning]').count(),0);
      await page.fill('.rh-search','');
    }
    console.error(JSON.stringify({size,idle,busy,zoom,nodes}));
  }
}

async function run() {
  let browser;
  for (const ch of ['msedge', 'chromium', undefined]) {
    try {
      browser = await chromium.launch(ch ? { channel: ch, headless: true } : { headless: true });
      break;
    } catch {}
  }
  if (!browser) throw Error('未找到可用的 Edge/Chromium 浏览器');
  const errors = [];
  try {
    const ctx = await browser.newContext({ viewport: { width: 1280, height: 820 } });
    const page = await ctx.newPage();
    page.on('pageerror', e => errors.push(e.message));
    await page.route('**/*', dispatch);
    await page.goto(url.href);
    await page.waitForSelector('header nav #office');

    // 1. 顶栏按钮顺序：画布 → 办公室 → 任务
    const navIds = await page.evaluate(() => [...document.querySelectorAll('header nav button')].map(b => b.id));
    assert.deepEqual(navIds.slice(0, 3), ['boards', 'office', 'tasks']);

    // 2. 点击「办公室」进入排练楼，确认单行顶栏合并、无第二行 .rh-bar、#newMenu 隐藏、默认只有主管办公室
    await page.click('#office');
    await page.waitForSelector('#rehearsal:not([hidden]) .rh-room[data-room="director"]');
    assert.equal(await page.locator('#rehearsal .rh-bar').count(), 0);
    assert.equal(await page.locator('#rhHeaderTools:visible').count(), 1);
    assert.equal(await page.locator('#newMenu:visible').count(), 0);
    if (process.env.OFFICE_CYCLES) {
      await stress(page);
      assert.deepEqual(errors,[]);
      return;
    }
    const roomCount = await page.locator('#rehearsal .rh-room').count();
    assert.equal(roomCount, 1);
    const unText = await page.textContent('#rhUnassignedBtn');
    assert.ok(unText.includes('未入驻'), `应显示未入驻按钮：${unText}`);

    // 公共衣柜是可点击的家具，不占顶栏；从名单打开原有个人试衣窗，返回后保留筛选。
    const cabinet = page.locator('.rh-room[data-room=director] .rh-furn-wardrobe');
    const team = page.getByRole('dialog',{name:'公共衣柜',exact:true});
    const groupPick = name => team.getByRole('button',{name,exact:true}).click({timeout:5000});
    const roster = team.getByLabel('换装范围');
    const selected = team.locator('.wc-member[aria-pressed=true]');
    await cabinet.click({timeout:5000});
    await team.waitFor({timeout:5000});
    assert.equal(await team.locator('.wc-member').count(),3);
    await roster.selectOption({value:''});
    await groupPick('员工 01');
    const personal = page.getByRole('dialog',{name:'员工衣柜',exact:true});
    await personal.getByRole('button',{name:'取消',exact:true}).click();
    await personal.waitFor({state:'detached'});
    assert.equal(await roster.inputValue(),'');
    await groupPick('智能搭配');
    await selected.first().waitFor({timeout:5000});
    assert.equal(await selected.count(),3);
    await groupPick('全不选');
    assert.ok(await team.getByRole('button',{name:'加入草稿'}).isDisabled());
    await groupPick('全选');
    await groupPick('同风格搭配');
    await selected.first().waitFor({timeout:5000});
    const oldLooks = await selected.first().innerHTML();
    await groupPick('换一组');
    await selected.first().waitFor({timeout:5000});
    assert.notEqual(await selected.first().innerHTML(),oldLooks);
    await groupPick('取消');
    await team.waitFor({state:'detached'});
    assert.equal(await page.locator('#rhEditBtn.active').count(),0);
    assert.deepEqual((await callPy({op:'office_building'})).data.building.appearances,{});

    // 3. 进入编辑模式：添加楼层、添加开发部门房间，验证双向加房与单间复制/快捷删除
    await page.click('#rhEditBtn');
    await page.waitForSelector('.rh-add-floor-btn');
    await page.click('.rh-add-floor-btn >> nth=0');
    await page.waitForFunction(() => document.querySelectorAll('.rh-floor-row').length === 2);
    await page.click('.rh-floor-row >> nth=0 >> .rh-add-room-slot');
    await page.waitForSelector('#tools[open]');
    await page.fill('#tools input[placeholder*="开发部门"]', '开发部门');
    await page.click('#tools button.primary');
    await page.waitForFunction(() => document.querySelectorAll('#rehearsal .rh-room').length === 2);

    // 草稿不覆盖正式楼层，支持撤销和重做。
    assert.equal((await callPy({op:'office_building'})).data.building.floors.length, 1);
    await page.click('.rh-history button:has-text("撤销")');
    await page.waitForFunction(() => document.querySelectorAll('.rh-room').length === 1);
    await page.click('.rh-history button:has-text("重做")');
    await page.waitForFunction(() => document.querySelectorAll('.rh-room').length === 2);

    // 双向加房（左侧）、单间复制与快捷删除
    assert.equal(await page.locator('.rh-floor-row >> nth=0 >> .rh-add-room-slot').count(), 2, '有房间楼层应左右双向各有一个加房槽位');
    await page.click('.rh-floor-row >> nth=0 >> .rh-add-room-slot.left');
    await page.waitForSelector('#tools[open]');
    await page.fill('#tools input[placeholder*="开发部门"]', '左侧测试房');
    await page.click('#tools button.primary');
    await page.waitForFunction(() => document.querySelectorAll('#rehearsal .rh-room').length === 3);
    assert.equal(await page.locator('.rh-floor-row >> nth=0 >> .rh-room').first().locator('.rh-room-name').textContent(), '左侧测试房');
    await page.click('.rh-room:has-text("左侧测试房") .rh-room-clone');
    await page.waitForFunction(() => document.querySelectorAll('#rehearsal .rh-room').length === 4);
    await page.click('.rh-room:has-text("左侧测试房 2") .rh-room-del');
    await page.waitForFunction(() => document.querySelectorAll('#rehearsal .rh-room').length === 3);
    await page.click('.rh-room:has-text("左侧测试房") .rh-room-del');
    await page.waitForFunction(() => document.querySelectorAll('#rehearsal .rh-room').length === 2);

    // 4. 打开未入驻抽屉并安排员工入驻开发部门
    await page.click('#rhUnassignedBtn');
    await page.waitForSelector('.rh-drawer:not([hidden]) select');
    const firstRoomVal = await page.evaluate(() => {
      const sel = document.querySelector('.rh-drawer select');
      return [...sel.options].find(o => o.text.includes('开发部门')).value;
    });
    await page.selectOption('.rh-drawer select >> nth=1', firstRoomVal);
    await page.waitForFunction(() => document.querySelectorAll('#rehearsal .rh-actor').length === 1);

    // 5. 点击员工小人弹出右侧详情并保存外观
    await page.click('#rehearsal .rh-actor >> nth=0');
    await page.waitForSelector('#rehearsal .rh-panel:not([hidden])');
    const dress = () => page.click('.rh-panel button:has-text("更换装扮")');
    const closet = page.locator('dialog.rh-closet');
    const pick = name => closet.getByRole('button',{name,exact:true}).click();
    // 图片只进生成请求；模拟视觉模型回包沿用真实离线版型，不使用本机模型配置。
    const requests=[];
    const visionRoute=async route=>{
      const req=route.request().postDataJSON();
      if (req.op!=='office_outfit') return route.fallback();
      requests.push(req);
      const result=await callPy({...req,images:[],description:'配套短裙',profile:'demo'});
      await route.fulfill({json:result.data});
    };
    await page.route('**/api',visionRoute);
    await page.evaluate(()=>{RehearsalOffice._debugState().profileCache={rows:[
      {provider:'api',name:'视觉测试',id:'oit:mock',ready:true},
      {provider:'api',name:'纯文字',id:'oit:text',ready:true,supports_vision:false}]};});
    await dress();
    await closet.locator('.wc-more summary').click();
    assert.ok(await closet.getByRole('button',{name:'恢复默认'}).isVisible());
    await page.keyboard.press('Escape');
    assert.ok(await closet.isVisible());
    await pick('AI 设计');
    const range=closet.getByLabel('设计范围'), designer=closet.getByLabel('服装设计模型');
    const file=closet.locator('input[type=file]');
    const png=Buffer.from(await page.evaluate(()=>{
      const c=document.createElement('canvas'); c.width=2048; c.height=1536;
      const ctx=c.getContext('2d');
      ['#264b65','#438795','#f6e2b9','#d49c60'].forEach((color,i)=>{
        ctx.fillStyle=color; ctx.fillRect(i*512,0,512,1536);
      });
      return c.toDataURL().split(',')[1];
    }),'base64');
    const image={name:'仅供预览.png',mimeType:'image/png',buffer:png};
    await range.selectOption('multi');
    assert.equal(await closet.locator('.wc-design-parts [aria-pressed=true]').count(),3);
    for (const part of ['头饰','眼镜','胸饰']) await pick(part);
    await file.setInputFiles({...image,buffer:Buffer.from('损坏')});
    await closet.getByText('参考图无法读取',{exact:false}).waitFor({timeout:4000});
    await file.setInputFiles([image,image,image,image]);
    await closet.getByText('最多添加 3 张参考图').waitFor({timeout:4000});
    await file.setInputFiles([image,image,image]);
    await closet.getByAltText('参考图 3').waitFor({timeout:4000});
    assert.equal(await designer.inputValue(),'demo');
    await pick('生成并试穿');
    assert.match(await closet.getByRole('status').innerText(),/视觉 API/);
    await designer.selectOption('oit:text');
    await pick('生成并试穿');
    assert.equal(requests.length,0);
    await pick('移除参考图 2');
    await designer.selectOption('oit:mock');
    await page.setViewportSize({width:390,height:740});
    assert.ok(await closet.evaluate(el=>el.scrollWidth===el.clientWidth &&
      el.querySelector('footer').getBoundingClientRect().bottom<=innerHeight &&
      el.querySelector('.wc-design-actions').getBoundingClientRect().bottom<=el.querySelector('footer').getBoundingClientRect().top+1));
    assert.equal(await closet.getByAltText('参考图 1').evaluate(img=>img.naturalWidth),1600);
    await page.setViewportSize({width:1280,height:820});
    await pick('生成并试穿');
    await closet.getByText('已试穿 6 件原创服装').waitFor({timeout:5000});
    assert.equal(requests.length,1);
    assert.equal(requests[0].slots.length,6);
    assert.equal(requests[0].images.length,2);
    assert.ok(requests[0].images.every(r=>r.mime==='image/jpeg' && r.data.startsWith('/9j/') && !r.name));
    const batchModel=closet.locator('.wc-model');
    for (const part of ['top','outer','bottom','headwear','accessory','neckwear'])
      assert.ok(await batchModel.locator('.rh-original-'+part).count(),part);
    await pick('收入衣柜');
    await pick('撤销');
    assert.equal(await batchModel.locator('[class*="rh-original-"]').count(),0);
    await pick('单品');
    await pick('暮蓝飞鸟');
    await pick('取消');
    await closet.waitFor({state:'detached'});
    await page.unroute('**/api',visionRoute);
    await page.evaluate(()=>{RehearsalOffice._debugState().profileCache=null;});
    await dress();
    await pick('AI 设计');
    assert.equal(await closet.locator('.wc-reference-list img').count(),0);
    await pick('单品');
    await pick('外套');
    await pick('束腰风衣');
    await pick('取消');
    await dress();
    await pick('外套');
    assert.equal(await closet.locator('.wc-grid [aria-pressed=true]').textContent(),'无外套');
    await pick('短夹克');
    await pick('撤销');
    assert.equal(await closet.locator('.wc-grid [aria-pressed=true]').textContent(),'无外套');
    await pick('短夹克');
    await closet.locator('input[type=color]').fill('#334455');
    await pick('身形');
    await pick('宽肩');
    await pick('外套');
    await pick('收藏短夹克');
    await pick('归档束腰风衣');
    assert.equal(await closet.getByText('束腰风衣',{exact:true}).count(),0);
    await pick('公共套装');
    await closet.locator('.wc-extra input').fill('晚班');
    await pick('存为套装');
    await pick('AI 设计');
    await closet.locator('textarea').fill('休闲裙装');
    await pick('生成并试穿');
    await closet.getByText('已试穿',{exact:false}).waitFor({timeout:5000});
    await pick('撤销');
    await closet.getByLabel('设计范围').selectOption('top_style');
    await closet.locator('textarea').fill('飞鸟上装');
    await pick('生成并试穿');
    const original = closet.locator('.wc-model .rh-original-top');
    await original.waitFor({timeout:5000});
    assert.equal(await original.getAttribute('data-side'),'front');
    await pick('背面');
    assert.equal(await original.getAttribute('data-side'),'back');
    await pick('坐姿');
    assert.equal(await original.locator('polygon').count(),4);
    assert.equal(await original.locator('[clip-path]').count(),1);
    await pick('查看整套');
    assert.ok(await closet.locator('.wc-model [fill="#334455"]').count()>0);
    await pick('收入衣柜');
    await pick('撤销');
    await pick('单品');
    assert.equal(await closet.locator('input[type=color]').inputValue(),'#334455');
    await pick('左侧');
    await pick('坐姿');
    await pick('加入草稿');
    await closet.waitFor({state:'detached'});
    await dress();
    await pick('外套');
    assert.equal(await closet.locator('input[type=color]').inputValue(),'#334455');
    await pick('上装');
    await pick('暮蓝飞鸟');
    await original.waitFor({timeout:5000});
    await pick('归档暮蓝飞鸟');
    assert.equal(await original.count(),1);
    await pick('外套');
    await pick('归档');
    await pick('恢复暮蓝飞鸟');
    await pick('恢复束腰风衣');
    await pick('收藏');
    assert.equal(await closet.locator('.wc-grid [aria-pressed=true]').textContent(),'短夹克');
    await pick('短夹克');
    await pick('单品');
    await pick('束腰风衣');
    await pick('身形');
    await pick('修长');
    await pick('公共套装');
    await pick('晚班');
    await pick('单品');
    assert.equal(await closet.locator('.wc-grid [aria-pressed=true]').textContent(),'修长');
    await pick('外套');
    assert.equal(await closet.locator('.wc-grid [aria-pressed=true]').textContent(),'短夹克');
    await page.keyboard.press('Escape');
    await closet.waitFor({state:'detached'});

    // 多部位试穿：只改目标裁片，收纳和穿着的单品随同一份草稿提交。
    await dress();
    await pick('暮蓝飞鸟');
    await pick('AI 设计');
    const model = closet.locator('.wc-model');
    const design = async (slot,desc,name) => {
      const map={上装:'top_style',外套:'outer_style',下装:'bottom_style',头饰:'headwear',眼镜:'accessory',胸饰:'neckwear'};
      await closet.getByLabel('设计范围').selectOption(map[slot] || slot);
      await closet.locator('textarea').fill(desc);
      await pick('生成并试穿');
      await closet.getByText('已试穿「'+name+'」',{exact:true}).waitFor({timeout:5000});
    };
    await design('外套','深灰双排扣西装','银扣夜航');
    const coat = model.locator('.rh-original-outer');
    const hem = () => coat.evaluate(el=>el.getBBox().height);
    assert.equal(await hem(),19);
    assert.equal(await original.count(),1);
    // 开襟中央必须留空，背后则为整片，落座时衣摆缩短。
    const closed = () => coat.locator('clipPath path').evaluate(p=>p.isPointInFill(new DOMPoint(0,-16)));
    assert.equal(await closed(),false);
    await pick('背面');
    assert.equal(await closed(),true);
    await pick('坐姿');
    assert.equal(await hem(),16);
    await pick('正面');
    await pick('收入衣柜');
    await design('下装','红色格裙','落日格裙');
    await pick('单看下装');
    assert.equal(await coat.count(),0);
    await pick('查看整套');
    assert.equal(await coat.count(),1);
    await pick('收入衣柜');
    await design('下装','侧线长裤','极夜侧线裤');
    await design('头饰','贝雷帽','海盐贝雷帽');
    await design('眼镜','圆角眼镜','琥珀眉框');
    await design('胸饰','羽毛胸针','金羽胸针');
    await pick('收入衣柜');
    assert.equal(await model.locator('.rh-original-accessory clipPath').count(),2);
    assert.equal(await model.locator('.rh-original-neckwear').count(),1);
    await pick('背面');
    assert.equal(await model.locator('.rh-original-neckwear,.rh-original-accessory').count(),0);
    assert.equal(await model.locator('.rh-original-headwear[data-side=back]').count(),1);
    for (const direction of ['左侧','右侧']) {
      await pick(direction);
      assert.equal(await model.locator('.rh-original-accessory clipPath').count(),1);
      assert.equal(await model.locator('.rh-legs > g:has(.rh-original-bottom):has(ellipse)').count(),2);
    }
    await pick('坐姿');
    assert.equal(await model.locator('.rh-original-bottom').count(),1);
    await pick('正面');
    await pick('单品');
    await pick('胸饰');
    await closet.locator('input[type=color]').fill('#ed9365');
    await pick('收藏金羽胸针');
    await pick('归档金羽胸针');
    assert.equal(await model.locator('.rh-original-neckwear [fill="#ed9365"]').count(),1);
    await pick('公共套装');
    await closet.locator('.wc-extra input').fill('航海家');
    await pick('存为套装');
    await pick('晚班');
    assert.equal(await coat.count(),0);
    await pick('加入草稿');
    await closet.waitFor({state:'detached'});
    await dress();
    await pick('归档');
    await pick('恢复金羽胸针');
    await pick('收藏');
    await pick('金羽胸针');
    await pick('公共套装');
    await pick('航海家');
    assert.equal(await model.locator('.rh-original-neckwear [fill="#ed9365"]').count(),1);
    assert.equal(await model.locator('.rh-original-bottom').count(),2);
    await pick('单品');
    await pick('下装');
    await pick('落日格裙');
    assert.equal(await model.locator('.rh-original-bottom').count(),1);
    await pick('归档落日格裙');
    await pick('归档');
    await pick('移除落日格裙');
    assert.match(await closet.getByRole('status').innerText(),/穿着/);
    await pick('撤销');
    await pick('移除落日格裙');
    await pick('确认移除落日格裙');
    assert.equal(await closet.getByText('落日格裙',{exact:true}).count(),0);
    await pick('撤销');
    await pick('恢复落日格裙');
    // 授权只预览衣服，不能覆盖手动外观；切换场景、暂停、清空和撤销共用试衣历史。
    await pick('公共套装');
    await pick('自动换装');
    await pick('日常换装');
    await pick('晚班');
    assert.equal(await coat.count(),0);
    await pick('夜间换装');
    assert.equal(await coat.count(),1);
    await pick('航海家');
    const rotationStatus=()=>closet.getByRole('status').innerText();
    await pick('清空授权');
    assert.equal(await closet.locator('.wc-grid [aria-pressed=true]').count(),0);
    assert.match(await rotationStatus(),/夜间 .*已选 0 套/);
    await pick('撤销');
    assert.equal(await closet.locator('.wc-grid [aria-pressed=true]').textContent(),'航海家');
    assert.match(await rotationStatus(),/夜间 .*已选 1 套/);
    await pick('清空授权');
    await pick('工作换装');
    await pick('晚班');
    await pick('会议换装');
    await pick('晚班');
    await pick('暂停自动换装');
    assert.equal(await rotationStatus(),'会议 · 已选 1 套 · 已暂停');
    await pick('恢复自动换装');
    assert.equal(await rotationStatus(),'会议 · 已选 1 套');
    await pick('返回套装');
    assert.equal(await coat.count(),1);
    await pick('晚班');
    assert.match(await closet.getByRole('status').innerText(),/手动/);
    await pick('撤销');
    await pick('加入草稿');
    await closet.waitFor({state:'detached'});
    assert.equal(await page.locator('.rh-panel .rh-avatar-lg .rh-original-headwear').count(),1);
    assert.equal(await page.locator('.rh-actor .rh-original-outer').count(),1);
    assert.deepEqual((await callPy({op:'office_building'})).data.building.wardrobe.designs,{});

    // 公共套装来自尚未提交的草稿；单间不含访客，全员可取消个别成员，撤销一次恢复整批。
    await page.keyboard.press('Escape');
    await page.keyboard.press('0');
    await cabinet.click({timeout:5000});
    await roster.selectOption(firstRoomVal);
    await groupPick('部门制服');
    await selected.first().waitFor({timeout:5000});
    assert.equal(await selected.count(),1);
    assert.equal(await selected.first().getAttribute('data-member'),'one');
    await roster.selectOption('*');
    await selected.first().waitFor({timeout:5000});
    assert.equal(await selected.locator('.rh-original-outer').count(),3);
    await groupPick('main');
    assert.equal(await selected.count(),2);
    await team.getByLabel('搭配方案').selectOption({label:'套装 · 晚班'});
    await selected.first().waitFor({timeout:5000});
    assert.equal(await selected.count(),2);
    assert.equal(await selected.locator('.rh-original-outer').count(),0);
    assert.equal(await page.locator('.rh-actor .rh-original-outer').count(),1);
    await groupPick('加入草稿');
    await team.waitFor({state:'detached',timeout:5000});
    const looks = () => page.evaluate(()=>RehearsalOffice._debugState().building.appearances);
    const staged = await looks();
    assert.equal(staged.one.outer_style,'jacket');
    assert.equal(staged.two.outer_color,'#334455');
    assert.equal(staged.main,undefined);
    assert.equal(staged.two.build,undefined);
    await page.click('.rh-history button:has-text("撤销")');
    await page.waitForFunction(()=>!RehearsalOffice._debugState().building.appearances.two);
    assert.match((await looks()).one.outer_style,/^art_/);
    assert.deepEqual((await callPy({op:'office_building'})).data.building.appearances,{});

    // 6. 点击开发部门房间，验证右侧面板可滚动且底部「房间设置」可见可点，再执行 AI 装修预览 + 应用
    await page.click('#rehearsal .rh-room:has-text("开发部门")');
    await page.waitForSelector('#rehearsal .rh-textarea');
    const scrollInfo = await page.evaluate(() => {
      const body = document.querySelector('#rehearsal .rh-panel-body');
      const before = body.scrollTop;
      const canScroll = body.scrollHeight > body.clientHeight;
      body.scrollTop = body.scrollHeight;
      return { canScroll, before, after: body.scrollTop, scrollHeight: body.scrollHeight, clientHeight: body.clientHeight };
    });
    assert.ok(scrollInfo.canScroll, `右侧房间面板应可滚动：${JSON.stringify(scrollInfo)}`);
    assert.ok(scrollInfo.after > scrollInfo.before, `右侧房间面板 scrollTop 应增加：${JSON.stringify(scrollInfo)}`);
    const roomSetSummary = page.locator('#rehearsal details.rh-sec > summary', { hasText: '房间设置' });
    await roomSetSummary.click();
    await page.locator('#rehearsal button:has-text("保存设置")').waitFor({ state: 'visible' });
    await page.evaluate(() => { document.querySelector('#rehearsal .rh-panel-body').scrollTop = 0; });
    await page.fill('#rehearsal .rh-textarea', '科技蓝色风格，加一盆绿植');
    await page.click('#rehearsal button:has-text("生成 AI 装修预览")');
    await page.waitForSelector('#rehearsal .rh-preview-banner');
    await page.click('#rehearsal button:has-text("查看原貌")');
    await page.click('#rehearsal button:has-text("查看方案")');
    await page.click('#rehearsal button:has-text("应用此方案")');
    await page.waitForFunction(() => !document.querySelector('#rehearsal .rh-preview-banner'));

    // 7. 默认关闭简卡时始终为 full 模式且不应用阶段比例；开启简卡后按三级缩放 LOD 切换（far / mid / near）
    assert.equal(await page.getAttribute('#rhCoverToggle', 'aria-pressed'), 'false');
    assert.equal(await page.getAttribute('#rehearsal', 'data-lod'), 'full');
    await page.click('#rhCoverToggle');
    assert.equal(await page.getAttribute('#rhCoverToggle', 'aria-pressed'), 'true');
    await page.evaluate(() => {
      const st = RehearsalOffice._debugState();
      st.scale = 0.55;
      document.querySelector('#rehearsal .rh-zoom button').click();
    });
    assert.equal(await page.getAttribute('#rehearsal', 'data-lod'), 'far');
    await page.evaluate(() => {
      const st = RehearsalOffice._debugState();
      st.scale = 1.6;
      document.querySelector('#rehearsal .rh-zoom button:last-child').click();
    });
    assert.equal(await page.getAttribute('#rehearsal', 'data-lod'), 'near');

    page.setDefaultTimeout(6000);
    // 9. 浏览模式不暴露管理操作，搜索与远景分别走同一套选择逻辑。
    await page.click('#rhEditBtn');
    await page.waitForSelector('#rhEditBtn:not(.active)');
    assert.equal(await page.locator('.rh-panel:visible').count(), 0);
    // 切换状态文字时人物脚底不应随之移动。
    await page.click('.rh-zoom button:nth-child(2)');
    await page.click('.rh-zoom button:first-child');
    const committed = (await callPy({op:'office_building'})).data.building;
    assert.equal(Object.keys(committed.wardrobe.designs).length,7);
    assert.equal(committed.appearances.one.neckwear_color,'#ed9365');
    assert.deepEqual(committed.wardrobe.people.one.rotation,{work:['晚班'],meeting:['晚班']});
    assert.ok(!committed.wardrobe.people.one.rotation_paused);
    const foot = () => page.locator('.rh-actor-art').first().evaluate(el =>
      el.getBoundingClientRect().bottom - el.closest('.rh-room-stage').getBoundingClientRect().bottom);
    const baseline = await foot();
    // 顶栏仅保留两个视图，消耗按常驻部门独立统计。
    assert.deepEqual(await page.locator('#rhModeMenu button').allTextContents(),['日常','工作']);
    await page.click('#rhMoreBtn');
    await page.click('.rh-usage-open');
    assert.deepEqual(await page.locator('#tools .rh-usage thead th').allTextContents(),['常驻房间','已结算调用','Token']);
    assert.match(await page.innerText('#tools .rh-usage tfoot'),/^合计\s+[0-9,]+\s+[0-9,]+$/);
    await page.keyboard.press('Escape');
    for (const label of ['工作','日常']) {
      await page.click('#rhModeBtn');
      await page.click(`#rhModeMenu button:has-text("${label}")`);
      assert.ok(Math.abs(await foot() - baseline) < 1);
    }

    // 8b. 快捷键 `/` 聚焦搜索、`0` 适合窗口；悬停员工小人出现共享微气泡
    await page.keyboard.press('/');
    assert.ok(await page.evaluate(() => document.activeElement === document.querySelector('.rh-search')));
    await page.evaluate(() => document.activeElement.blur());
    await page.keyboard.press('0');
    await page.locator('#rehearsal .rh-actor').first().hover();
    await page.waitForSelector('#rehearsal .rh-hover-tip:not([hidden])');
    await page.mouse.move(10, 120);

    // 空搜索不能复用旧结果，中文输入法确认候选时不应跳转。
    const search = page.locator('.rh-search');
    await search.fill('开发部门');
    await search.fill('');
    await search.press('Enter');
    assert.equal(await page.locator('.rh-panel:visible').count(), 0);
    await search.fill('员工');
    await search.dispatchEvent('keydown', {key:'Enter', isComposing:true});
    assert.equal(await page.locator('.rh-panel:visible').count(), 0);
    await search.press('ArrowDown');
    await page.keyboard.press('ArrowDown');
    const option = page.locator('.rh-search-item').nth(1);
    assert.ok(await option.evaluate(el => el === document.activeElement));
    await page.evaluate(() => RehearsalOffice.onBoardChanged());
    assert.ok(await option.evaluate(el => el === document.activeElement));
    await page.keyboard.press('Escape');
    assert.equal(await page.locator('.rh-search-item:visible').count(), 0);
    await search.press('Enter');
    assert.equal(await page.locator('.rh-panel:visible').count(), 0);
    await page.fill('.rh-search', '开发部门');
    await page.press('.rh-search', 'Enter');
    await page.waitForSelector('.rh-panel.overview:visible');
    assert.equal(await page.locator('.rh-panel textarea, .rh-panel select').count(), 0);
    await page.click('.rh-office-actions button:has-text("部门群发")');
    const targets = page.locator('.chatPanel:visible .recipients button[aria-pressed="true"]');
    assert.equal(await targets.count(), 1);
    assert.match(await targets.innerText(), /员工 01/);
    await page.click('.chatPanel:visible [data-act="close"]');
    await page.keyboard.press('Escape');
    await page.waitForSelector('.rh-panel', {state: 'hidden'});
    await page.click('.rh-zoom button:nth-child(2)');
    const room = page.locator('.rh-room[data-room="director"]');
    await room.locator('.rh-room-head').dblclick();
    assert.equal(await page.locator('.rh-panel:visible').count(), 0);
    await page.click('.rh-zoom button:nth-child(2)');
    const point = await room.locator('.rh-room-head').boundingBox();
    await page.mouse.move(point.x + 25, point.y + 10);
    await page.mouse.down();
    await page.mouse.move(point.x + 60, point.y + 10, {steps: 5});
    await page.mouse.up();
    await page.waitForTimeout(300);
    assert.equal(await page.locator('.rh-panel:visible').count(), 0);
    await room.locator('.rh-room-head').click();
    await page.waitForSelector('.rh-panel.overview:visible');
    await page.click('.rh-office-actions button:has-text("全部成果")');
    await page.waitForSelector('#toolBody:has-text("暂无成果")');
    await page.keyboard.press('Escape');
    await page.click('.rh-office-actions button:has-text("批量派发")');
    const chat = page.locator('.chatPanel:visible').last();
    await chat.waitFor();
    const recipients = chat.locator('.recipients button[aria-pressed="true"]');
    assert.equal(await recipients.count(), 2);
    await chat.locator('textarea').fill('保留草稿');
    await page.evaluate(() => officeCompose(['one']));
    assert.equal(await recipients.count(), 2);
    assert.equal(await chat.locator('textarea').inputValue(), '保留草稿');
    await chat.locator('textarea').fill('');
    await chat.locator('[data-act="close"]').click();
    await page.keyboard.press('Escape');

    // 10. 连续覆盖、可读字号及姓名点击。
    const minus = page.locator('.rh-zoom button').first();
    for (let i = 0; i < 10 && await page.getAttribute('#rehearsal', 'data-lod') !== 'far'; i++) await minus.click();
    const cover = await page.locator('#rehearsal').evaluate(el => +el.style.getPropertyValue('--cover'));
    assert.ok(cover > 0 && cover < 1);
    for (let i = 0; i < 4 && await page.getAttribute('#rehearsal', 'data-lod') !== 'map'; i++) await minus.click();
    assert.equal(await page.getAttribute('#rehearsal', 'data-lod'), 'map');
    // 10b. 右下角远景简卡遮盖开关与 30% 最小缩放（未开简卡不应用阶段比例，完整播放小人动画）
    await page.click('#rhCoverToggle');
    assert.equal(await page.getAttribute('#rhCoverToggle', 'aria-pressed'), 'false');
    for (let i = 0; i < 6; i++) await minus.click();
    assert.equal(await page.evaluate(() => RehearsalOffice._debugState().scale), 0.3);
    assert.equal((await page.textContent('.rh-zoom-lod')).trim(), '30%');
    const stageState = await page.locator('#rehearsal .rh-room[data-room="director"] .rh-room-stage').evaluate(el => {
      const cs = getComputedStyle(el);
      const root = document.getElementById('rehearsal');
      const actor = document.querySelector('#rehearsal .rh-actor');
      const svg = actor?.querySelector('svg');
      const anims = actor ? [...actor.querySelectorAll('.rh-part-body,.rh-eyes,.rh-arm-front,.rh-arm-back,.rh-hand,.rh-page,.rh-part-badge')]
        .map(n => [n.getAttribute('class'), getComputedStyle(n).animationName])
        .filter(([, name]) => name && name !== 'none') : [];
      return {
        lod: root.dataset.lod,
        coverOff: root.classList.contains('cover-off'),
        coverVar: +root.style.getPropertyValue('--cover'),
        mapActive: root.classList.contains('map-active'),
        visibility: cs.visibility,
        contentVisibility: cs.contentVisibility,
        opacity: cs.opacity,
        pose: svg?.getAttribute('class') || '',
        anims,
      };
    });
    assert.equal(stageState.lod, 'full', JSON.stringify(stageState));
    assert.ok(stageState.coverOff && stageState.coverVar === 0 && !stageState.mapActive, JSON.stringify(stageState));
    assert.equal(stageState.visibility, 'visible', JSON.stringify(stageState));
    assert.notEqual(stageState.contentVisibility, 'hidden', JSON.stringify(stageState));
    assert.equal(stageState.opacity, '1', JSON.stringify(stageState));
    assert.ok(stageState.anims.length > 0, JSON.stringify(stageState));
    await page.click('#rhCoverToggle');
    assert.equal(await page.getAttribute('#rhCoverToggle', 'aria-pressed'), 'true');
    assert.ok(await page.locator('#rehearsal').evaluate(el => !el.classList.contains('cover-off') && el.classList.contains('map-active') && el.dataset.lod === 'map'));
    const label = page.locator('.rh-room[data-room="' + firstRoomVal + '"] .rh-map-person').first();
    const emp = await page.evaluate(id => RehearsalOffice._debugState().live.employees.find(e => e.room_id === id), firstRoomVal);
    assert.ok((await label.innerText()).includes(emp.name));
    assert.ok((await label.innerText()).includes(emp.outing ? '散步' : emp.work_label));
    assert.ok(await label.evaluate(el => el.getBoundingClientRect().height >= 12));
    assert.match(await page.locator('.rh-room[data-room="director"] .rh-map strong').innerText(), /空置/);
    await label.click();
    await page.waitForSelector('.rh-panel:not(.overview):visible');
    assert.ok(await label.evaluate(el => el.classList.contains('selected')));
    await page.setViewportSize({width:780,height:570});
    await page.waitForFunction(()=>{
      const box = sel => document.querySelector(sel).getBoundingClientRect();
      const v=box('.rh-viewport'), b=box('.rh-building'), p=box('.rh-panel');
      return b.left>=v.left-1 && b.right<=p.left+1 && b.top>=v.top-1 && b.bottom<=v.bottom+1;
    });
    await page.setViewportSize({width:1280,height:820});
    assert.equal(await page.locator('.rh-panel select').count(), 0);
    await page.keyboard.press('Escape');

    // 11. 不同员工使用独立草稿，轮询期间保持输入。
    await page.click('#rhUnassignedBtn');
    assert.equal(await page.locator('.rh-drawer select').count(), 0);
    const names = await page.evaluate(() => RehearsalOffice._debugState().live.employees.filter(e => !e.is_main).map(e => e.name));
    const choose = async name => {
      await page.fill('.rh-search', name);
      await page.press('.rh-search', 'Enter');
      await page.waitForSelector('.rh-dispatch');
    };
    await choose(names[0]);
    await page.fill('.rh-dispatch', '只给第一人');
    await choose(names[1]);
    assert.equal(await page.inputValue('.rh-dispatch'), '');
    await choose(names[0]);
    assert.equal(await page.inputValue('.rh-dispatch'), '只给第一人');
    await page.keyboard.press('Escape');
    await page.keyboard.press('Escape');
    // 模拟后台任务开始、断线、重连并完成，确认旧按钮消失且草稿仍在。
    await choose(names[0]);
    let phase = 'busy', busyPose = 'stand_think', destination;
    await page.route('**/api', async route => {
      const req = route.request().postDataJSON();
      if (req.op !== 'office_live') return route.fallback();
      if (phase === 'offline') return route.fulfill({ status: 503, json: { error: '测试断线' } });
      const {data} = await callPy(req);
      const e = data.employees.find(e => e.name === names[0]);
      if (phase.startsWith('rotate-')) {
        delete e.outing;
        Object.assign(e,{slot_x:3.5,pose:'stand_idle',work_state:'idle'});
        if (phase==='rotate-pause') data.paused=true;
        if (phase==='rotate-same') e.outfit={scene:'daily',suit:committed.wardrobe.suits.findIndex(row=>row.name==='航海家')};
        if (phase==='rotate-work') {
          e.outfit={scene:'work',suit:committed.wardrobe.suits.findIndex(row=>row.name==='晚班')};
          Object.assign(e,{busy:true,task_id:'shift',work_state:'working'});
        }
        return route.fulfill({json:data});
      }
      if (phase === 'report') {
        data.collaboration.events.push({seq:105,kind:'progress_report',room:'main',sender:e.id,ref:'trial'},
          {seq:106,kind:'subtask_done',room:e.id,target:'main',ref:'trial'});
        return route.fulfill({json:data});
      }
      if (phase === 'meeting') {
        e.visit = {room_id:'director', slot_x:2.1, flip:false, pose:'stand_talk', active_facility:'table'};
        data.collaboration.meetings.push({id:'daily',topic:'日报',host:e.id,room_id:'director',participants:[e.id]});
        data.collaboration.events.push({seq:110,kind:'meeting_turn',room:e.id,ref:'daily'});
        return route.fulfill({json:data});
      }
      if (phase === 'busy') {
        destination ??= e.slot_x > 5 ? 1 : 9;
        e.slot_x = destination;
        e.pose = busyPose;
        data.collaboration.events.push({seq:100, kind:'delivered', sender:'main', room:e.id, ref:'trial'});
        data.collaboration.meetings.push({topic:'核对任务', host:'main', participants:['main',e.id]});
      }
      if (phase === 'busy') Object.assign(e, { task_id: 'test', task_title: '正在验收', busy: true, work_label: '等待交付', task_status: '执行中',
        operation: '已结束 1/2', wait_seconds: 61, recent_ops: ['读取资料'], stall_reason: '重复轮询', stall_count: 3,
        waiting_targets: [{room_id:'two', state:'执行中'}, {room_id:'main', state:'已完成', settled:true}] });
      else e.completed_task = {id: 'test', title: '验收完毕'};
      return route.fulfill({json: data});
    });
    const refresh = () => page.evaluate(() => RehearsalOffice.onBoardChanged());
    await refresh();
    await page.waitForSelector('.rh-panel strong:has-text("正在验收")');
    await page.waitForSelector('.rh-walker .rh-legs');
    // 暂停在半路，仅改变目标姿态。不得重新起步或瞬移。
    const checkWalk = (actor, pause) => {

      const motion = actor.walk.anim;
      actor.classList.add('rh-cue');
      if (getComputedStyle(actor).visibility !== 'hidden') throw Error('终点人物提前出现');
      actor.classList.remove('rh-cue');
      const frames = motion.effect.getKeyframes();
      const {duration, easing} = motion.effect.getTiming();
      if (easing !== 'linear') throw Error('行走变速');
      for (let i=1; i<frames.length; i++) {
        const a = frames[i-1], b = frames[i];
        const dx = Math.abs(new DOMMatrix(b.transform).e - new DOMMatrix(a.transform).e);
        if (dx && Math.abs(dx*5 - duration*(b.offset-a.offset)) > .1) throw Error('步速不一致');
      }
      if (!pause) return duration;
      motion.pause();
      motion.currentTime = motion.effect.getTiming().duration / 2;
      window.midWalk = motion;
    };
    await page.locator('.rh-actor.travelling').evaluate(checkWalk, true);
    busyPose = 'sit_type';
    assert.equal(await page.locator('.rh-actor.travelling').count(), 1);
    assert.equal(await page.locator('.rh-meeting').count(),1);
    assert.equal(await page.locator('.rh-signal').count(),1);
    await refresh();
    assert.equal(await page.locator('.rh-signal').count(),1);
    assert.ok(await page.evaluate(() => {
      const actor = document.querySelector('.rh-actor.travelling');
      if (actor?.walk.anim !== window.midWalk || !actor.querySelector('.rh-pose-sit_type')) return false;
      window.midWalk.finish();
      delete window.midWalk;
      return true;
    }));
    await page.waitForSelector('.rh-walker', {state:'detached'});
    assert.equal(await page.locator('.rh-actor.travelling').count(), 0);
    const arm = page.locator('.rh-actor .rh-pose-sit_type .rh-arm-front').first();
    assert.equal(await arm.evaluate(el=>getComputedStyle(el).animationName),'rh-type');
    await page.emulateMedia({reducedMotion:'reduce'});
    assert.equal(await arm.evaluate(el=>getComputedStyle(el).animationName),'none');
    await page.emulateMedia({reducedMotion:'no-preference'});
    assert.equal(await page.locator('.rh-dispatch').count(), 0);
    assert.equal(await page.locator('.rh-dependency').count(), 2);
    assert.equal(await page.locator('.rh-dependency.settled').count(), 1);
    assert.ok((await page.innerText('.rh-wait-time')).includes('01:01'));
    assert.ok((await page.innerText('.rh-problem')).includes('重复轮询'));
    await page.waitForSelector('.rh-panel button:has-text("插话")');
    await page.click('#rhModeBtn');
    await page.click('#rhModeMenu [data-mode=work]');
    const warning = page.locator('.rh-room[data-warning=warn]');
    assert.match(await warning.locator('.rh-warning').innerText(), /重复轮询/);
    assert.notEqual(await warning.locator('.rh-room-stage').evaluate(el=>getComputedStyle(el,'::after').backgroundColor),'rgba(0, 0, 0, 0)');
    await page.evaluate(()=>{
      for(let i=0;i<12;i++) document.querySelector('.rh-zoom button').click();
    });
    assert.match(await warning.locator('.rh-map-warning').innerText(), /重复轮询/);
    await page.click('.rh-zoom button:nth-child(2)');
    phase = 'offline';
    await refresh();
    await page.waitForSelector('button:has-text("同步中断"):visible');
    phase = 'done';
    await refresh();
    await page.waitForSelector('.rh-panel button:has-text("查看成果")');
    assert.equal(await page.locator('.rh-room[data-warning]').count(),0);
    await page.click('#rhModeBtn');
    await page.click('#rhModeMenu [data-mode=daily]');
    assert.equal(await page.inputValue('.rh-dispatch'), '只给第一人');
    assert.equal(await page.locator('button:has-text("同步中断"):visible').count(), 0);
    await page.waitForSelector('.rh-walker', {state:'detached'});
    assert.equal(await page.locator('.rh-meeting').count(),0);
    assert.equal(await page.locator('.rh-dependency, .rh-panel button:has-text("插话")').count(), 0);
    await page.keyboard.press('Escape');
    const view = () => page.locator('.rh-world').evaluate(el => el.style.transform);
    const saved = await view();
    await page.click('#office');
    await page.click('#office');
    assert.equal(await view(), saved);

    // 重开后先等待基准事件序列建立，避免把新事件误当作进入办公室前的历史。
    await refresh();
    phase='report';
    await refresh();
    const sent=page.locator('.rh-signal[data-source="one"][data-target="main"]');
    assert.deepEqual(await sent.allTextContents(),['汇报','交付']);
    await refresh();
    assert.equal(await sent.count(),2);
    // 近景只绘制一次临时访客，管理视图和编辑模式保留常驻部门。
    phase = 'meeting';
    await refresh();
    const visitor = page.locator('.rh-room[data-room="director"] .rh-actor.visiting');
    await visitor.waitFor({state:'attached'});
    assert.equal(await page.locator('.rh-actor[data-emp="one"]').count(),1);
    assert.equal(await visitor.getAttribute('data-emp'),'one');
    assert.equal(await page.locator('.rh-meeting').count(),1);
    await page.evaluate(()=>{window.meetingBadge=document.querySelector('.rh-meeting')});
    await refresh();
    assert.ok(await page.evaluate(()=>window.meetingBadge === document.querySelector('.rh-meeting')));
    await page.evaluate(()=>{
      for (let i=0;i<12;i++) document.querySelector('.rh-zoom button').click();
    });
    assert.match(await label.innerText(),/参会中/);
    assert.match(await page.locator('.rh-room[data-room="director"] .rh-map strong').innerText(),/会议中/);
    await page.locator('.rh-room[data-room="director"] .rh-map strong').click();
    await page.waitForSelector('.rh-attendees');
    assert.equal(await page.locator('.rh-attendees button').innerText(), names[0]);
    await page.keyboard.press('Escape');
    await page.click('#rhEditBtn');
    assert.equal(await page.locator('.rh-actor.visiting,.rh-meeting').count(),0);
    const resident = page.locator('.rh-room[data-room="'+firstRoomVal+'"] .rh-actor[data-emp="one"]');
    assert.equal(await resident.count(),1);
    await page.click('#rhEditBtn');
    await page.click('.rh-zoom button:nth-child(2)');
    await visitor.waitFor({state:'attached'});
    phase = 'done';
    await refresh();
    await resident.waitFor({state:'attached'});
    assert.equal(await page.locator('.rh-actor.visiting,.rh-meeting').count(),0);
    const returnMs = await resident.evaluate(checkWalk, false);
    await page.waitForSelector('.rh-walker',{state:'detached', timeout:returnMs+2000});
    assert.ok(await resident.isVisible());
    assert.equal(await resident.count(),1);

    // 草稿取消后恢复原布局。
    await page.click('.rh-zoom button:nth-child(2)');
    await page.click('#rhEditBtn');
    await page.click('.rh-add-floor-btn >> nth=0');
    await page.waitForFunction(() => document.querySelectorAll('.rh-floor-row').length === 3);
    await page.click('.rh-zoom button:nth-child(2)');
    const pot = await room.locator('[data-furniture="dir_plant"] path').boundingBox();
    const stage = await room.locator('.rh-room-stage').boundingBox();
    await page.mouse.move(pot.x + pot.width / 2, pot.y + pot.height / 2);
    await page.mouse.down();
    await page.mouse.move(pot.x + pot.width / 2 - stage.width / 8, pot.y + pot.height / 2, {steps: 5});
    await page.mouse.up();
    await page.waitForFunction(() => RehearsalOffice._debugState().building.floors.flatMap(f=>f.rooms)
      .find(r=>r.id==='director').items.find(i=>i.id==='dir_plant').slot === 6);
    const actor = page.locator('.rh-actor[data-emp="one"]');
    await actor.dragTo(room.locator('.rh-room-head'));
    await page.waitForSelector('.rh-room[data-room="director"] .rh-actor[data-emp="one"]');
    await page.click('.rh-history button:has-text("取消编辑")');
    await page.waitForFunction(() => document.querySelectorAll('.rh-floor-row').length === 2);
    assert.equal((await callPy({op:'office_building'})).data.building.edit_revision, 1);

    // 不换工位也应先去衣柜；刷新不重启行程，在衣柜换装后才穿新衣跨楼层返回。
    phase='rotate-idle';
    await refresh();
    await page.click('.rh-zoom button:nth-child(2)');
    await resident.evaluate(el=>el.walk?.anim.finish());
    await page.waitForSelector('.rh-walker',{state:'detached'});
    assert.equal(await resident.locator('.rh-original-outer').count(),1);
    phase='rotate-same';
    await refresh();
    assert.equal(await page.locator('.rh-walker').count(),0);
    phase='rotate-work';
    await refresh();
    const approach=page.locator('.rh-walker[data-dressing=approach]');
    await approach.waitFor({state:'attached'});
    assert.equal(await approach.locator('.rh-original-outer').count(),1);
    await resident.evaluate(el=>{window.trip=el.walk.anim;window.trip.pause();});
    await refresh();
    assert.ok(await resident.evaluate(el=>el.walk.anim===window.trip));
    await resident.evaluate(el=>el.walk.anim.finish());
    const changing=page.locator('.rh-walker[data-dressing=change]');
    await changing.waitFor({state:'attached'});
    await resident.evaluate(el=>el.walk.anim.pause());
    const atCabinet=await changing.boundingBox(), doors=await cabinet.boundingBox();
    assert.ok(Math.abs(atCabinet.x+atCabinet.width/2-doors.x-doors.width/2)<4);
    assert.ok(Math.abs(atCabinet.y+atCabinet.height-doors.y-doors.height)<12);
    await resident.evaluate(el=>el.walk.anim.finish());
    await page.waitForSelector('.rh-walker[data-dressing=return]',{state:'attached'});
    assert.equal(await page.locator('.rh-walker .rh-original-outer').count(),0);
    await resident.evaluate(el=>el.walk.anim.finish());
    await page.waitForSelector('.rh-walker',{state:'detached'});
    assert.equal(await resident.locator('.rh-original-outer').count(),0);
    assert.deepEqual((await looks()).one,committed.appearances.one);
    phase='rotate-pause';
    await refresh();
    assert.equal(await resident.locator('.rh-original-outer').count(),0);
    assert.equal(await page.locator('.rh-walker').count(),0);
    // 还没走到衣柜就收到新任务，沿用正在穿的衣服，不跑第二趟。
    phase='rotate-idle';
    await refresh();
    await approach.waitFor({state:'attached'});
    await resident.evaluate(el=>{el.walk.anim.pause();el.walk.anim.currentTime=380;});
    phase='rotate-work';
    await refresh();
    assert.equal(await page.locator('.rh-walker[data-dressing]').count(),0);
    await resident.evaluate(el=>el.walk?.anim.finish());
    await page.waitForSelector('.rh-walker',{state:'detached'});
    await page.emulateMedia({reducedMotion:'reduce'});
    phase='rotate-idle';
    await refresh();
    assert.equal(await page.locator('.rh-walker').count(),0);
    assert.equal(await resident.locator('.rh-original-outer').count(),1);
    await page.emulateMedia({reducedMotion:'no-preference'});
    phase='done';
    await refresh();

    // 环境切换（含空区外立面）、真实时间线读取和只读回放。
    await page.click('#rhMoreBtn');
    await page.click('.rh-ambient');
    await page.selectOption('.rh-pref:nth-child(1) select','night');
    await page.selectOption('.rh-pref:nth-child(2) select','snow');
    await page.selectOption('.rh-pref:nth-child(3) select','terrace');
    assert.equal(await page.getAttribute('#rehearsal','data-weather'),'snow');
    assert.equal(await page.getAttribute('#rehearsal','data-time'),'night');
    assert.equal(await page.getAttribute('#rehearsal','data-facade'),'terrace');
    await page.keyboard.press('Escape');
    await page.click('#rhMoreBtn');
    await page.click('.rh-history-open');
    await page.click('#toolBody .rh-result:has-text("office-dem")');
    await page.click('.rh-replay button:has-text("暂停")');
    assert.match(await page.innerText('.rh-caption'),/测试事件0/);
    await page.selectOption('.rh-replay select','10');
    await page.click('.rh-replay button:has-text("下一步")');
    assert.match(await page.innerText('.rh-caption'),/测试事件1/);
    await page.click('.rh-replay button:has-text("返回实时")');
    assert.equal(await page.locator('.rh-replay').count(),0);
    assert.equal((await callPy({op:'office_replay',task:'office-demo'})).data.length,2);

    // 12. 再点顶栏高亮的「办公室」返回画布
    await page.click('#office');
    await page.waitForSelector('#canvas:not([hidden])');
    assert.equal(await page.locator('#rhHeaderTools:visible').count(), 0);
    assert.deepEqual(errors, []);
  } finally {
    await browser.close();
  }
}

run().catch(e => { console.error(e); process.exitCode = 1; }).finally(() => { pipe.close(); process.stdin.unref(); });
