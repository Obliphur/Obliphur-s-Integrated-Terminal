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

    // 2. 点击「办公室」进入排练楼，确认默认只有主管办公室
    await page.click('#office');
    await page.waitForSelector('#rehearsal:not([hidden]) .rh-room[data-room="director"]');
    const roomCount = await page.locator('#rehearsal .rh-room').count();
    assert.equal(roomCount, 1);
    const unText = await page.textContent('#rhUnassignedBtn');
    assert.ok(unText.includes('未入驻'), `应显示未入驻按钮：${unText}`);

    // 3. 进入编辑模式：添加楼层、添加开发部门房间
    await page.click('#rhEditBtn');
    await page.waitForSelector('.rh-add-floor-btn');
    await page.click('.rh-add-floor-btn >> nth=0');
    await page.waitForFunction(() => document.querySelectorAll('.rh-floor-row').length === 2);
    await page.click('.rh-floor-row >> nth=0 >> .rh-add-room-slot');
    await page.waitForSelector('#tools[open]');
    await page.fill('#tools input[placeholder*="开发部门"]', '开发部门');
    await page.click('#tools button.primary');
    await page.waitForFunction(() => document.querySelectorAll('#rehearsal .rh-room').length === 2);

    // 4. 打开未入驻抽屉并安排员工入驻主管办公室
    await page.click('#rhUnassignedBtn');
    await page.waitForSelector('.rh-drawer:not([hidden]) select');
    const firstRoomVal = await page.evaluate(() => {
      const sel = document.querySelector('.rh-drawer select');
      return [...sel.options].find(o => o.text.includes('开发部门')).value;
    });
    await page.selectOption('.rh-drawer select >> nth=0', firstRoomVal);
    await page.waitForFunction(() => document.querySelectorAll('#rehearsal .rh-actor').length === 1);

    // 5. 点击员工小人弹出右侧详情并保存外观
    await page.click('#rehearsal .rh-actor >> nth=0');
    await page.waitForSelector('#rehearsal .rh-panel:not([hidden])');
    await page.evaluate(() => {
      const sec = [...document.querySelectorAll('#rehearsal details.rh-sec')].find(d => d.querySelector('summary').textContent.includes('外观'));
      sec.open = true;
    });
    await page.click('#rehearsal button:has-text("保存外观")');
    await page.waitForTimeout(150);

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
    await page.click('#rehearsal button:has-text("应用此方案")');
    await page.waitForFunction(() => !document.querySelector('#rehearsal .rh-preview-banner'));

    // 7. 验证三级缩放 LOD（far / mid / near）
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

    // 8. 切换四种观察模式
    for (const label of ['工作', '消耗', '异常', '日常']) {
      await page.click(`#rehearsal .rh-seg button:has-text("${label}")`);
    }

    // 9. 返回画布
    await page.click('#rehearsal button:has-text("返回画布")');
    await page.waitForSelector('#canvas:not([hidden])');
    assert.deepEqual(errors, []);
  } finally {
    await browser.close();
  }
}

run().catch(e => { console.error(e); process.exitCode = 1; }).finally(() => { pipe.close(); process.stdin.unref(); });
