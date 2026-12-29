'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const {chromium} = require('playwright');

const url = new URL('http://localhost/');
const replies = new Map();
let seq = 0;
const pipe = require('node:readline').createInterface({input: process.stdin});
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
    return route.fulfill({status: result.error ? 400 : 200, json: result.error ? result : result.data});
  }
  const file = target.pathname === '/' ? 'office.html' : target.pathname === '/workflow' ? 'index.html' : target.pathname.slice(1);
  if (['urban_scene.css', 'urban_scene.js', 'office_scene.css', 'office_scene.js'].includes(file)) {
    const map = {'urban_scene.css': 'urban_css', 'urban_scene.js': 'urban_js', 'office_scene.css': 'css', 'office_scene.js': 'js'};
    const res = await callPy({op: '__asset__', name: map[file]});
    const ct = file.endsWith('.css') ? 'text/css; charset=utf-8' : 'application/javascript; charset=utf-8';
    return route.fulfill({status: 200, contentType: ct, body: res.data.body});
  }
  if (file === 'office.html') {
    const raw = fs.readFileSync('orchestra/office.html', 'utf8').replace(
      '<link rel="stylesheet" href="/office.css">',
      '<link rel="stylesheet" href="/office.css"><link rel="stylesheet" href="/urban_scene.css"><script defer src="/urban_scene.js"></script><script defer src="/reader.js"></script>'
    );
    return route.fulfill({status: 200, contentType: 'text/html; charset=utf-8', body: raw});
  }
  if (file === 'index.html') {
    const raw = fs.readFileSync('orchestra/index.html', 'utf8').replace(
      '<link rel="stylesheet" href="/board.css">',
      '<link rel="stylesheet" href="/board.css"><link rel="stylesheet" href="/office_scene.css"><script defer src="/office_scene.js"></script>'
    );
    return route.fulfill({status: 200, contentType: 'text/html; charset=utf-8', body: raw});
  }
  if (!['task_center.js','office.css', 'office.js', 'spaces.js', 'board.css', 'board.js', 'areas.js', 'reader.js', 'studio.js', 'resources.js', 'files.js', 'files.css', 'knowledge.js', 'advisor.js'].includes(file)) return route.abort();
  return route.fulfill({path: 'orchestra/' + file});
}

async function run() {
  const browser = await chromium.launch({
    headless: true,
    channel: process.platform === 'win32' ? 'msedge' : 'chromium',
  });
  try {
    const context = await browser.newContext({viewport: {width: 1300, height: 860}});
    await context.route('**/*', dispatch);
    const home = await context.newPage();
    const errors = [];
    const attach = p => {
      p.setDefaultTimeout(10000);
      p.on('pageerror', e => errors.push(e.message));
      p.on('response', r => {
        if (!r.ok()) errors.push(r.status() + ' ' + (r.request().postDataJSON()?.op || new URL(r.url()).pathname));
      });
    };
    attach(home);

    // 1. 零配置直达当前画布 main 都市办公室，主界面无常驻视角切换条
    await home.goto(url.href);
    await home.waitForSelector('svg.urban-svg .uo-actor');
    const initCheck = await home.evaluate(() => ({
      hasViewSwitch: !!document.querySelector('#viewSwitch'),
      fallbackHidden: document.querySelector('#officeFallback')?.hidden === true,
      title: document.querySelector('#canvasTitle')?.textContent,
      furnCount: document.querySelectorAll('.uo-furn').length,
      skyLayers: document.querySelectorAll('.uo-skyline > g').length,
      spriteUrlOk: [...document.querySelectorAll('.uo-actor image')].every(i => (i.getAttribute('href') || '').startsWith('data:image/')),
    }));
    assert.equal(initCheck.hasViewSwitch, false);
    assert.equal(initCheck.fallbackHidden, true);
    assert.equal(initCheck.title, '主画布');
    assert.equal(initCheck.furnCount, 15);
    assert.equal(await home.locator('[data-furniture="main_workstation"] .uo-mon-panel').count(), 2);
    // 在同一条投影线上从桌后走到桌前，人物应跨过桌子和桌面装饰层。
    await home.waitForFunction(() => !!appState.outfit);
    assert.ok(await home.evaluate(() => {
      const player = document.querySelector('.uo-actor-layer');
      const desk = document.querySelector('[data-furniture="main_workstation"]');
      const actor = appState.renderHandle.actorNode;
      actor.moveTo(0.33, 0.08, [0,1], true);
      const behind = player.compareDocumentPosition(desk) & Node.DOCUMENT_POSITION_FOLLOWING;
      actor.moveTo(0.65, 0.4, [0,1], true);
      const front = player.compareDocumentPosition(desk) & Node.DOCUMENT_POSITION_PRECEDING;
      renderScene(true);
      return behind && front;
    }));
    const switchOutfit = async id => {
      await home.click('#settingsBtn');
      await home.click('#wardrobeBtn');
      const card = home.locator('[data-outfit="' + id + '"]');
      await card.waitFor();
      assert.match(await card.innerText(), /匹配度 100%/);
      await card.locator('img').evaluate(img => img.decode());
      await card.click();
      await home.waitForFunction(id => !document.querySelector('#officeDialog').open && appState.outfit.id === id, id);
    };
    const sprite = () => home.locator('.uo-actor image').getAttribute('href');
    const initialSprite = await sprite();
    await switchOutfit('my_home:preset_knight_daily');
    assert.ok(await sprite() !== initialSprite, '站立换装后应立即更换角色素材');
    await home.click('#inboxBtn');
    await home.getByText('主管来信').waitFor();
    assert.equal(await home.locator('#officeDialog .dlg-card').count(), 1);
    const dialogButton = name => home.locator('#officeDialog').getByRole('button', {name, exact:true});
    await dialogButton('全部标为已读').click();
    await home.locator('#inboxBadge').waitFor({state:'hidden'});
    await dialogButton('清空收件箱').click();
    await dialogButton('取消').click();
    await home.getByText('主管来信').waitFor();
    await dialogButton('清空收件箱').click();
    await dialogButton('确认清空').click();
    await home.getByText('收件箱为空').waitFor();
    await home.keyboard.press('Escape');
    await home.evaluate(() => openToolDialog('open_tasks'));
    await dialogButton('表现评价').click();
    await home.getByText('任务总数').waitFor();
    await home.keyboard.press('Escape');
    assert.ok(initCheck.skyLayers >= 3, initCheck);
    assert.equal(await home.isVisible('#attentionBtn'),false);
    assert.equal(await home.isVisible('#inboxBtn'),false);
    await home.evaluate(async()=>applyPayload({...await api('office_get',{canvas:appState.canvas}),attention:1}));
    await home.click('#attentionBtn');await home.locator('#officeDialog').waitFor();
    assert.equal(await home.locator('#officeDialog').getByRole('button',{name:'清空全员上下文',exact:true}).count(),0);
    await home.keyboard.press('Escape');

    // 2. 最小窗口 760x520 自适应不溢出
    await home.setViewportSize({width: 760, height: 520});
    const narrowCheck = await home.evaluate(() => ({
      noHScroll: document.documentElement.scrollWidth <= document.documentElement.clientWidth,
      barBtns: [...document.querySelectorAll('#officeBar button')].every(b => b.getBoundingClientRect().right <= window.innerWidth + 1),
    }));
    assert.equal(narrowCheck.noHScroll, true);
    assert.equal(narrowCheck.barBtns, true);
    await home.click('#settingsBtn');
    await home.click('#wardrobeBtn');
    await home.locator('.outfit-grid').waitFor();
    assert.ok(await home.locator('.outfit-grid').evaluate(grid => grid.scrollWidth <= grid.clientWidth));
    await home.keyboard.press('Escape');
    await home.setViewportSize({width: 1300, height: 860});

    // 监控独立于主管位置；可切换观察目标、固定工位和经过门进入。
    await home.click('#monitorBtn');
    await home.waitForSelector('.camera-stage [data-staff=one]');
    assert.equal(await home.locator('.camera-stage [data-staff]').count(), 2);
    assert.equal(await home.locator('.camera-stage .uo-staff-body image').count(),0);
    assert.equal(await home.locator('.camera-stage .uo-main-light').first().getAttribute('data-on'),'true');
    if (process.env.ORCHESTRA_PREVIEW) await home.locator('#officeDialog').screenshot({path:process.env.ORCHESTRA_PREVIEW});
    const widthBefore = await home.locator('.camera-stage').evaluate(n=>n.clientWidth);
    await home.click('#cameraFold');
    assert.ok(await home.locator('.camera-panel').isHidden());
    assert.ok(await home.locator('.camera-stage').evaluate(n=>n.clientWidth)>widthBefore);
    await home.click('#cameraFold');
    await home.selectOption('[aria-label="工作设施"]','pc2');
    await dialogButton('保存工作地点').click();
    await home.waitForFunction(() => appState.state.assignments.one?.facility === 'pc2');
    await dialogButton('建房').click();
    await home.getByLabel('新房间名称').fill('设计室');
    await dialogButton('创建并连接').click();
    await home.waitForSelector('[aria-label="新增家具"]');
    await home.selectOption('[aria-label="新增家具"]','workstation');
    await dialogButton('在画面中放置').click();
    await home.locator('.camera-stage').click();
    await home.getByLabel('是工作设施').waitFor();
    assert.equal(await home.getByLabel('是工作设施').isChecked(),true);
    await home.getByLabel('家具名称').fill('设计电脑');
    await dialogButton('保存家具属性').click();
    await home.waitForFunction(()=>Object.values(appState.state.spaces).some(s=>s.layout.items.some(i=>i.label==='设计电脑')));
    await dialogButton('关闭主灯').click();
    await home.waitForSelector('.camera-stage .uo-main-light[data-on=false]');
    await dialogButton('AI 装修').click();
    await home.selectOption('[aria-label="装修模型"]','demo');
    await home.getByLabel('装修要求').fill('增加一盆绿植');
    await dialogButton('生成预览').click();
    await dialogButton('应用此方案').waitFor();
    assert.ok(await home.evaluate(()=>!Object.values(appState.state.spaces).find(r=>r.name==='设计室').layout.items.some(i=>i.kind==='plant')));
    await dialogButton('应用此方案').click();
    await home.waitForFunction(()=>Object.values(appState.state.spaces).find(r=>r.name==='设计室').layout.items.some(i=>i.kind==='plant'));
    await dialogButton('互动').click();
    await dialogButton('邀请到此房间').click();
    await home.waitForSelector('.camera-stage [data-staff=one]');
    await dialogButton('返回工作地点').click();
    await home.waitForFunction(()=>!appState.state.visits.one);
    await home.selectOption('[aria-label="监控房间"]','director');
    assert.equal(await home.locator('.camera-stage [data-staff]').count(),0);
    await home.keyboard.press('Escape');
    await home.click('#officeStage [data-furniture=main_door]');
    assert.ok(await home.locator('#officeDialog').isHidden());
    await home.locator('#contextMenu').getByText(/公共办公室/).click();
    await home.locator('#contextMenu').getByText('进入「公共办公室」').click();
    await home.waitForSelector('#officeStage [data-staff=one]');
    await home.click('#spaceDoor');
    await home.locator('#contextMenu').getByText(/主管办公室/).click();
    await home.locator('#contextMenu').getByText('进入「主管办公室」').click();
    await home.waitForSelector('#officeStage [data-furniture=main_chair]');
    await home.click('#settingsBtn');
    await home.waitForSelector('#officeDialog[open]');
    assert.equal(await home.getByText('2.5D 等距剖面').count(),0);
    await home.selectOption('#officeDialog select', 'night');
    await home.waitForFunction(() => document.querySelector('#officeStage')?.dataset.light === 'night');
    await home.keyboard.press('Escape');

    // 4. 点击办公椅就座，随后按 WASD 移动起身；打开输入弹窗或失焦时不误触移动
    await home.click('[data-furniture="main_chair"]');
    await home.waitForFunction(() => appState.state?.actor?.posture === 'sit' && appState.state?.actor?.seat_id === 'main_chair');
    const seatedSprite = await sprite();
    await switchOutfit('');
    assert.ok(await sprite() !== seatedSprite, '坐姿应独立应用本体匹配素材');
    assert.equal(await home.evaluate(() => appState.state.actor.seat_id), 'main_chair');
    await home.keyboard.down('s');
    await home.waitForTimeout(220);
    await home.keyboard.up('s');
    await home.waitForFunction(() => appState.state?.actor?.posture === 'stand');

    await home.click('[data-furniture="main_phone"]', {button: 'right'});
    await home.waitForSelector('#contextMenu:not([hidden])');
    await home.getByRole('button', {name: '打开 main 聊天'}).click();
    await home.waitForSelector('#officeDialog[open] textarea');
    const beforeModal = await home.evaluate(() => [...appState.state.actor.xy]);
    await home.focus('#officeDialog textarea');
    await home.keyboard.type('wasd');
    const afterType = await home.evaluate(() => [...appState.state.actor.xy]);
    assert.deepEqual(afterType, beforeModal, '输入框聚焦时不得触发人物移动');
    await home.keyboard.press('Escape');
    await home.waitForFunction(() => !document.querySelector('#officeDialog')?.open);

    // 5. 连续点击工作台 10 次仍仅保持 1 个独立工作流窗口，且角色落座打字、双屏亮起
    const wfPromise = home.waitForEvent('popup');
    await home.locator('.uo-mon-panel').first().click();
    const wfPage = await wfPromise;
    attach(wfPage);
    for (let k = 0; k < 9; k++) {
      await home.evaluate(() => document.querySelector('[data-furniture="main_workstation"]')?.dispatchEvent(new MouseEvent('click', {bubbles: true})));
    }
    assert.equal(context.pages().length, 2, '多次点击电脑只能维持单个工作流窗口');
    await home.bringToFront();
    await home.waitForFunction(() => appState.state?.actor?.posture === 'sit' && appState.state?.actor?.pose_mode === 'computer');

    // 6. 验证独立工作流窗口内的 8 种工作态与定向流转连线
    await wfPage.bringToFront();
    await wfPage.waitForSelector('#main');
    await wfPage.waitForFunction(() => polledOnce && !polling && !!window.OrchestraOffice);
    assert.equal(await wfPage.locator('#viewSwitch, #viewModeToggle, #officePreset').count(), 0);
    await wfPage.evaluate(() => {
      // 定时器持有原 poll 引用，注入模拟任务前锁定轮询，避免真实空结果关掉详情抽屉。
      polling = true;
      room('one').persona='claudia';room('two').persona='gemina';
      board.areas=[{id:'test',name:'研发',folders:[],color:'jade',x:-240,y:-220,w:480,h:500}];
      draw();
      jobs = [{
        id: 't1', rev: 2, source: 'main', target: 'one', active: 'one', active_rooms: ['one', 'two'],
        created:Date.now()/1000-65,calls:7,
        status: '执行中', done: false, finished: false, title: '并行研发任务',
        room_states: {
          one: {
            kind: 'waiting_sub', op: '等待下属 2/5', progress: '2/5', task_id: 't1', task_title: '并行研发任务',
            waiting_targets: [{id: 'c1', name: '员工', state: '执行中', op: '写入 · main.py'}],
            instruction:'检查配置',recent_ops: ['派发 → 员工', '读取 · spec.md'],
          },
          two: {
            kind: 'review', op: '审核中', task_id: 't1', task_title: '并行研发任务',
            recent_ops: ['读取 · spec.md'],
          },
        },
        active_edges: [{source: 'main', target: 'one', kind: 'dispatch'}, {source: 'one', target: 'two', kind: 'review'}],
      }];
      paintJobs();
    });
    const wfStates = await wfPage.evaluate(() => ({
      oneWait: document.querySelector('.node[data-id=one]').classList.contains('state-waiting-sub'),
      oneBadge: document.querySelector('.node[data-id=one] .badge').textContent,
      twoRev: document.querySelector('.node[data-id=two]').classList.contains('state-review'),
      flowCount: document.querySelectorAll('.wire.flow').length,
      reviewFlowCount: document.querySelectorAll('.wire.flow-review').length,
    }));
    assert.equal(wfStates.oneWait, true);
    assert.equal(wfStates.oneBadge, '等待');assert.equal(await wfPage.evaluate(()=>getRoomLiveState('one').badge),'2/5');
    assert.equal(wfStates.twoRev, true);
    assert.equal(wfStates.flowCount, 2);
    assert.equal(wfStates.reviewFlowCount, 1);

    const snapshot=await wfPage.evaluate(()=>JSON.stringify(board));
    const badge=wfPage.locator('.node[data-id=one] .personaBadge');
    assert.equal(await badge.getAttribute('alt'),'claudia');
    const planWire=await wfPage.locator('.wire').first().getAttribute('d');
    await wfPage.evaluate(()=>{
      storage['viewMode-'+canvasId]='iso'; // 旧存档也只画平面节点。
      draw();
      const state=jobs[0].room_states.one,node=document.querySelector('.node[data-id=one]');
      for(const kind of ['thinking','tool','dispatching','waiting_user','error','idle']){
        jobs[0].room_states.one={kind,op:kind==='tool'?'读取 · a.js':''};paintJobs();
        if(STATE_CLASS[kind]&&!node.classList.contains(STATE_CLASS[kind]))throw Error(kind);
        if(kind==='tool'&&(node.querySelector('.badge').textContent!=='工作中'||getRoomLiveState('one').op!=='读取 · a.js'))throw Error('工具标签');
        if(kind==='idle'&&node.classList.contains('running'))throw Error('未恢复空闲');
      }
      jobs[0].room_states.one=state;paintJobs();
    });
    assert.equal(await wfPage.locator('#canvas.isoMode, .officeMiniStage').count(),0);
    assert.equal(await wfPage.evaluate(()=>JSON.stringify(board)),snapshot);
    assert.equal(await wfPage.locator('.wire').first().getAttribute('d'),planWire);
    assert.equal(await wfPage.locator('.wire.flow').count(),2);

    // 员工和 main 都不再提供独立办公室入口。
    await wfPage.click('.node[data-id=one]');
    await wfPage.waitForSelector('#inspector:not([hidden])');
    assert.match(await wfPage.locator('#inspector').innerText(),/已耗时 .*调用次数 7/);
    const drawer=wfPage.locator('#inspector');
    assert.doesNotMatch(await drawer.innerText(),/读取 · spec|检查配置/);
    await drawer.getByText('最近操作',{exact:true}).click();
    await wfPage.evaluate(()=>paintJobs());
    assert.match(await drawer.innerText(),/读取 · spec/);
    assert.doesNotMatch(await drawer.innerText(),/检查配置/);
    await wfPage.evaluate(()=>{
      jobs[0].question='需要选择目录';
      Object.assign(jobs[0].room_states.one,{kind:'waiting_user',waiting_for:[jobs[0].question]});paintJobs();
    });
    await drawer.getByRole('button',{name:'答复',exact:true}).waitFor();
    assert.match(await drawer.innerText(),/需要选择目录/);
    assert.equal(await wfPage.locator('#inspector').getByText('查看办公室',{exact:true}).count(),0);
    for(const selector of ['.node[data-id=one]','#main']){
      await wfPage.click(selector,{button:'right'});
      await wfPage.waitForSelector('#menu:not([hidden])');
      assert.equal(await wfPage.locator('#menu').getByText('查看办公室',{exact:true}).count(),0);
      await wfPage.keyboard.press('Escape');
    }

    // 7. 在工作台仍打开时走离工位：角色起身但工作台窗口依然保持开启；关闭工作台后停打字且主办公室继续存活
    await home.bringToFront();
    await home.keyboard.down('s');
    await home.waitForTimeout(240);
    await home.keyboard.up('s');
    await home.waitForFunction(() => appState.state?.actor?.posture === 'stand');
    assert.equal(wfPage.isClosed(), false, '人物走离工位不得关闭独立工作流窗口');

    await wfPage.close();
    await callPy({op: '__desktop_close_wf__'});
    await home.evaluate(() => onWorkflowStateChanged(false));
    assert.equal(await home.evaluate(() => appState.workflowOpen), false);

    // 8. 移动办公室家具仅更新空间状态
    await home.evaluate(() => api('office_move_item', {id: 'main_floor_lamp', x: 0.95, y: 0.22}));

    // 9. 验证 WebView2 NavigateToString（about:blank 隔离源）下的 desktop.office_document / desktop.document 内联文档可完整加载执行
    for (const [assetName, readyCheck] of [
      ['desktop_office_html', () => document.querySelector('#clockPill')?.textContent !== '--:--' && document.querySelectorAll('svg.urban-svg .uo-actor').length > 0],
      ['desktop_wf_html', () => !!document.querySelector('#main') && !!window.OrchestraOffice],
    ]) {
      const wvRes = await callPy({op: '__asset__', name: assetName});
      const wvPage = await browser.newPage({viewport: {width: 1200, height: 800}});
      attach(wvPage);
      const posted = [];
      await wvPage.addInitScript(() => {
        const listeners = [];
        window.chrome = {
          webview: {
            addEventListener(type, fn) { if (type === 'message') listeners.push(fn); },
            postMessage(msg) { window.__wvPost(msg); },
          },
        };
        window.__wvDeliver = payload => listeners.forEach(fn => fn({data: payload}));
      });
      await wvPage.exposeFunction('__wvPost', async msg => {
        posted.push(msg);
        if (msg?.request) {
          const reply = await callPy(msg.request);
          await wvPage.evaluate(({id, reply}) => {
            window.__wvDeliver(reply.error ? {id, error: reply.error} : {id, data: reply.data});
          }, {id: msg.id, reply});
        }
      });
      await wvPage.goto('about:blank');
      await wvPage.setContent(wvRes.data.body);
      await wvPage.waitForFunction(readyCheck);
      if (assetName === 'desktop_office_html') {
        assert.ok(posted.some(m => m?.request?.op === 'office_get'), 'WebView2 主界面须完成首屏请求');
        await wvPage.click('[data-furniture="main_workstation"]');
        await wvPage.waitForFunction(() => true);
        assert.ok(posted.some(m => m?.openWorkflow?.canvas), '点击电脑须发出 openWorkflow 消息');
      } else {
        // WebView2 的 about:blank 没有可用的浏览器持久存储。切换时只经本机内存中转。
        await wvPage.click('#main');await wvPage.fill('.panel textarea','工作台未发消息');
        const id=await wvPage.evaluate(async()=>{
          const {id}=await api('new_canvas',{name:'草稿检查',graph:structuredClone(board)});
          await switchTo(id);return id
        });
        assert.ok(posted.some(m=>m.reload&&m.view.orchestraCanvas===id));
        assert.ok(!posted.some(m=>m.view&&JSON.stringify(m.view).includes('工作台未发消息')));
        const parked=await callPy({op:'board',canvas:'default',resume_draft:'workflow'});
        assert.equal(parked.data.draft.text,'工作台未发消息');
        assert.ok(!(await callPy({op:'board',canvas:'default',resume_draft:'workflow'})).data.draft);
      }
      await wvPage.close();
    }

    assert.deepEqual(errors, []);
    console.error('P15: urban office + multi-window lifecycle + 8 live states UI OK');
  } finally {
    await browser.close();
  }
}

run().catch(e => { console.error(e); process.exitCode = 1; }).finally(() => { pipe.close(); process.stdin.unref(); });
