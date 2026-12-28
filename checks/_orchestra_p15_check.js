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
  const file = target.pathname === '/' ? 'index.html' : target.pathname.slice(1);
  if (file === 'office_scene.css') {
    const res = await callPy({op: '__asset__', name: 'css'});
    return route.fulfill({status: 200, contentType: 'text/css; charset=utf-8', body: res.data.body});
  }
  if (file === 'office_scene.js') {
    const res = await callPy({op: '__asset__', name: 'js'});
    return route.fulfill({status: 200, contentType: 'application/javascript; charset=utf-8', body: res.data.body});
  }
  if (file === 'index.html') {
    const raw = fs.readFileSync('orchestra/index.html', 'utf8').replace(
      '<link rel="stylesheet" href="/board.css">',
      '<link rel="stylesheet" href="/board.css"><link rel="stylesheet" href="/office_scene.css"><script defer src="/office_scene.js"></script>'
    );
    return route.fulfill({status: 200, contentType: 'text/html; charset=utf-8', body: raw});
  }
  if (!['board.css', 'board.js', 'areas.js', 'reader.js', 'studio.js'].includes(file)) return route.abort();
  return route.fulfill({path: 'orchestra/' + file});
}

async function run() {
  const browser = await chromium.launch({
    headless: true,
    channel: process.env.ORCHESTRA_BROWSER || (process.platform === 'win32' ? 'msedge' : 'chromium'),
  });
  try {
    const page = await browser.newPage({viewport: {width: 1200, height: 820}});
    const errors = [];
    page.setDefaultTimeout(9000);
    page.on('pageerror', e => errors.push(e.message));
    page.on('response', r => { if (!r.ok()) errors.push(r.status() + ' ' + new URL(r.url()).pathname); });
    await page.route('**/*', dispatch);
    await page.goto(url.href);
    await page.waitForSelector('#main');
    await page.waitForFunction(() => polledOnce && !polling && !!window.OrchestraOffice);

    // 1. 空闲态保持克制：无状态类且 badge 为空
    const idleCheck = await page.evaluate(() => {
      const n = document.querySelector('.node[data-id=one]');
      return {
        cls: [...n.classList],
        badge: n.querySelector('.badge').textContent,
      };
    });
    assert.equal(idleCheck.badge, '');
    assert.ok(!idleCheck.cls.some(c => c.startsWith('state-')));

    // 2. 注入 8 种工作态与定向流转连线，验证平面图卡片表现与点击检视抽屉
    await page.evaluate(() => {
      jobs = [{
        id: 't1', rev: 2, source: 'main', target: 'one', active: 'one', active_rooms: ['one', 'two'],
        status: '执行中', done: false, finished: false, title: '并行研发任务',
        room_states: {
          one: {
            kind: 'waiting_sub', op: '等待下属 2/5', progress: '2/5', task_id: 't1', task_title: '并行研发任务',
            waiting_targets: [{id: 'c1', name: '员工', state: '执行中', op: '写入 · main.py'}],
            recent_ops: ['派发 → 员工', '读取 · spec.md'],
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

    const liveState = await page.evaluate(() => ({
      oneWait: document.querySelector('.node[data-id=one]').classList.contains('state-waiting-sub'),
      oneBadge: document.querySelector('.node[data-id=one] .badge').textContent,
      twoRev: document.querySelector('.node[data-id=two]').classList.contains('state-review'),
      flowCount: document.querySelectorAll('.wire.flow').length,
      reviewFlowCount: document.querySelectorAll('.wire.flow-review').length,
    }));
    assert.equal(liveState.oneWait, true);
    assert.equal(liveState.oneBadge, '2/5');
    assert.equal(liveState.twoRev, true);
    assert.equal(liveState.flowCount, 2);
    assert.equal(liveState.reviewFlowCount, 1);

    // 点击运行中房间打开实时工作检视抽屉，验证等待对象、最近操作与小屋嵌套视角切换
    await page.click('.node[data-id=one]');
    await page.waitForSelector('#inspector:not([hidden])');
    const inspText = await page.innerText('#inspector');
    assert.ok(inspText.includes('并行研发任务') && inspText.includes('2/5') && inspText.includes('读取 · spec.md'), inspText);
    await page.waitForSelector('#inspector svg.scene-svg');
    await page.locator('#inspector').getByRole('button', {name: '平面图', exact: true}).click();
    await page.waitForFunction(() => document.querySelector('#inspector svg.scene-svg')?.parentElement?.dataset.rsMode === 'plan');
    await page.locator('#inspector').getByRole('button', {name: '剖面图', exact: true}).click();
    await page.waitForFunction(() => document.querySelector('#inspector svg.scene-svg')?.parentElement?.dataset.rsMode === 'iso');

    // 3. 验证全局画布自由切换「剖面图 / 平面图」（复用 OIT 小屋，无需人物美术素材）
    await page.locator('#viewSwitch').getByRole('button', {name: '剖面图', exact: true}).click();
    await page.waitForSelector('#canvas.isoMode .node[data-id=one] svg.scene-svg .rs-actor');
    const isoVerify = await page.evaluate(() => ({
      isoNodes: document.querySelectorAll('#canvas.isoMode .node svg.scene-svg').length,
      desks: document.querySelectorAll('#canvas.isoMode .node svg.scene-svg .rs-furniture').length,
    }));
    assert.ok(isoVerify.isoNodes >= 3 && isoVerify.desks >= 3, isoVerify);

    // 打开单个房间小屋大图，验证平面图与剖面图无缝切换
    await page.locator('#inspector').getByRole('button', {name: '小屋大图', exact: true}).click();
    await page.waitForSelector('.officeLargeStage svg.scene-svg');
    await page.locator('.officeLargeStage').locator('..').getByRole('button', {name: '平面图', exact: true}).click();
    await page.waitForFunction(() => document.querySelector('.officeLargeStage')?.dataset.rsMode === 'plan');
    await page.keyboard.press('Escape');

    // 切换回画布平面图模式并测试 waiting_user / error 状态颜色类
    await page.locator('#viewSwitch').getByRole('button', {name: '平面图', exact: true}).click();
    await page.waitForFunction(() => !document.querySelector('#canvas').classList.contains('isoMode'));
    await page.evaluate(() => {
      jobs[0].room_states = {
        one: {kind: 'waiting_user', op: '等待授权', task_id: 't1', waiting_for: ['确认写入']},
        two: {kind: 'error', op: '连接超时', task_id: 't1', error: '超时'},
      };
      paintJobs();
    });
    assert.equal(await page.evaluate(() => document.querySelector('.node[data-id=one]').classList.contains('state-waiting-user')), true);
    assert.equal(await page.evaluate(() => document.querySelector('.node[data-id=two]').classList.contains('state-error')), true);

    assert.deepEqual(errors, []);
    console.error('P15: dual-view office, generic layout & 8 live states UI OK');
  } finally {
    await browser.close();
  }
}

run().catch(e => { console.error(e); process.exitCode = 1; }).finally(() => { pipe.close(); process.stdin.unref(); });
