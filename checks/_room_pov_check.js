'use strict';
const assert = require('node:assert/strict');
const { chromium } = require('playwright');

async function run() {
  const url = new URL(process.argv[2]), shell = new URL(process.argv[3]);
  assert.equal(url.hostname, '127.0.0.1');
  assert.equal(shell.hostname, url.hostname);
  let browser;
  for (const channel of ['msedge', 'chromium', undefined]) {
    try {
      browser = await chromium.launch({ channel, headless: true });
      break;
    } catch {}
  }
  if (!browser) throw Error('未找到可用的 Edge/Chromium 浏览器');
  try {
    const page = await browser.newPage({ viewport: { width: 1280, height: 820 } });
    page.setDefaultTimeout(8000);
    const errors = [], actions = [], knownMaterials = [], walks = [], plans = [];
    let offline = false, rejectWalk = false;
    page.on('pageerror', e => errors.push(e.message));
    await page.route('**/*', route => {
      const req = route.request(), target = new URL(req.url());
      if (target.origin !== url.origin && target.origin !== shell.origin) return route.abort();
      if (target.pathname === '/api/action') {
        const { type, materials } = req.postDataJSON();
        actions.push(type);
        if (type === 'walk_floor') {
          const step = req.postDataJSON();
          if (rejectWalk) return route.fulfill({json: {ok: false, seq: step.seq, toast: '位置已变化'}});
          walks.push(step);
        }
        if (type === 'plan_floor') plans.push(req.postDataJSON());
        if (type === 'live_pov') knownMaterials.push(materials);
        if (offline && type === 'live_pov') return route.abort();
      }
      return route.continue();
    });
    // 仅测试页保留绘制缓冲，跨帧读取真实像素；不依赖图形驱动的具体颜色。
    await page.addInitScript(() => {
      const get = HTMLCanvasElement.prototype.getContext;
      HTMLCanvasElement.prototype.getContext = function (type, options) {
        if (type.includes('webgl')) {
          if (window.noGL) return null;
          options = { ...options, preserveDrawingBuffer: true };
        }
        return get.call(this, type, options);
      };
      window.frame = () => {
        const source = document.querySelector('#sceneStage canvas');
        if (!source || !source.width || !source.height) return '';
        const canvas = document.createElement('canvas');
        canvas.width = 64; canvas.height = 36;
        const ctx = canvas.getContext('2d');
        ctx.drawImage(source, 0, 0, 64, 36);
        const pixels = new Uint32Array(ctx.getImageData(0, 0, 64, 36).data.buffer);
        return new Set(pixels).size > 8 ? canvas.toDataURL() : '';
      };
    });
    await page.goto(url.href);
    const select = page.locator('#btnViewMode');
    const choose = async mode => {
      if (!await select.isVisible()) await page.click('#btnRoomManage');
      await select.selectOption(mode);
    };
    const svg = mode => page.waitForFunction(m => {
      const stage = document.querySelector('#sceneStage');
      return document.querySelector('#btnViewMode').value === m && stage.dataset.rsMode === m &&
        !!stage.querySelector('svg.scene-svg') && !stage.querySelector('canvas');
    }, mode);
    const ready = () => page.waitForFunction(() => !!window.frame());
    const requests = () => actions.filter(t => t === 'live_pov').length;
    await svg('iso');
    assert.equal(requests(), 0);
    await choose('pov');
    await ready();
    const initial = await page.evaluate(() => window.frame());
    assert.equal(await page.locator('#sceneStage svg.scene-svg').count(), 0);
    for (const id of ['btnRotate', 'btnCamera', 'btnPixel']) {
      assert(await page.locator('#' + id).evaluate(b => b.hidden), id);
    }

    // 横向转头、俯仰与复位都只重绘本地画面，普通状态刷新不能抢回视线。
    const box = await page.locator('#sceneStage canvas').boundingBox();
    const drag = async (dx, dy) => {
      const x = box.x + (box.width - dx) / 2, y = box.y + (box.height - dy) / 2;
      await page.mouse.move(x, y);
      await page.mouse.down();
      await page.mouse.move(x + dx, y + dy, { steps: 6 });
      await page.mouse.up();
      await page.evaluate(() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done))));
      return page.evaluate(() => window.frame());
    };
    // 连续转过四个约 90° 的扇区，不能卡在半圈或掉出屋外。
    const turns = [initial];
    for (let i = 0; i < 4; i++) turns.push(await drag(box.width / 2, 0));
    assert(turns.every(Boolean) && new Set(turns.slice(0, 4)).size === 4 && turns[4] !== turns[3],
      '连续水平环顾没有覆盖四个方向');
    const tilted = await drag(0, box.height * .18);
    assert(tilted && tilted !== turns[4], '俯仰没有改变画面');
    await page.evaluate(() => fetchState());
    assert.equal(await page.evaluate(f => window.frame() === f, tilted), true);
    await page.click('#btnExpandView');
    await page.waitForFunction(() => document.querySelector('#sceneStage canvas').width === innerWidth);
    await page.keyboard.press('Escape');
    await page.waitForFunction(f => window.frame() === f, tilted);
    await page.keyboard.press('Home');
    await page.waitForFunction(f => window.frame() === f, initial);
    assert.equal(requests(), 1);
    assert(!actions.some(t => ['local_pov', 'take_snapshot', 'walk_floor', 'plan_floor'].includes(t)));

    // 真正按下按键和点击，不模拟脚点；以服务端最终状态核对视线、步距及接续位置。
    const direction = () => page.evaluate(() => liveView.renderer().direction());
    const position = () => page.evaluate(() => STATE.world.actors.user.anchor.slice(0, 2));
    const idle = async () => {
      await page.evaluate(() => roomControls.settle());
      await page.waitForFunction(() => !roomControls.inTransit() && STATE.walk_seq >= acceptedWalk);
      return position();
    };
    const near = (a, b, eps = 1e-6) => assert(Math.hypot(a[0]-b[0], a[1]-b[1]) < eps, `${a} != ${b}`);
    const start = await position();
    const side = await page.evaluate(() => STATE.world.room_m);
    const maxStep = 1.5 / side / 60;
    const click = (u, v) => page.mouse.click(box.x + box.width*u, box.y + box.height*v);
    await click(.5, .5); // 初始画面中心是家具，不能透过它寻路。
    await drag(box.width / 2, box.width * .20);
    assert.equal(plans.length, 0, '家具或环顾拖动触发了地面行走');
    const east = await direction();
    near(east, [1, 0], .01);
    await page.keyboard.down('w');
    await page.waitForFunction(() => roomControls.prediction()?.xy[0] > .54);
    await page.keyboard.up('w');
    const forward = await idle();
    assert(forward[0] > start[0] && Math.abs(forward[1]-start[1]) < .003);
    near(await direction(), east);
    await page.keyboard.press('ArrowRight');
    const right = await idle();
    assert(right[1] > forward[1] && Math.abs(right[0]-forward[0]) < .003);
    near(await direction(), east);
    const before = await page.evaluate(() => new Promise(done => requestAnimationFrame(() => done(window.frame()))));
    // 预测被拒绝后，退回最后确认点，不改朝向，不重复提交。
    rejectWalk = true;
    await page.keyboard.press('s');
    near(await idle(), right);
    rejectWalk = false;
    await page.waitForFunction(f => window.frame() === f, before);
    near(await direction(), east);
    await click(.5, .5);
    await page.waitForFunction(() => roomControls.inTransit());
    await page.waitForFunction(() => !roomControls.inTransit());
    const goal = await idle();
    assert.equal(plans.length, 1);
    near(plans[0].goal, goal);
    assert(goal[0] > .75, '未走到同室者后方的可见地面');
    const guest = await page.evaluate(() => STATE.world.actors['guest.txt'].anchor);
    assert(walks.some(w => w.path.some(([,y]) => Math.abs(y - guest[1]) > .07)), '未绕开同室者');
    near(await direction(), east);
    // 直行撞墙停在半径外，转入聊天立即停步；仍按住的方向键也不能跨焦点恢复。
    await page.keyboard.down('ArrowUp');
    await page.waitForFunction(() => roomControls.prediction()?.xy[0] >=
      1 - (STATE.world.actors.user.radius_m + 1.5/60) / STATE.world.room_m);
    await page.focus('#entry');
    const wall = await idle();
    const count = walks.length;
    await page.keyboard.up('ArrowUp');
    await page.keyboard.type('wasd');
    await page.keyboard.press('ArrowLeft');
    assert.equal(walks.length, count);
    assert.equal(await page.inputValue('#entry'), 'wasd');
    assert(wall[0] <= 1 - .208 / side + 1e-8);
    await page.fill('#entry', '');
    // 放大时退出会截获 Escape，仍须结束行走。切视角不能先挂上旧状态再补走一步。
    await page.click('#btnExpandView');
    await page.keyboard.down('a');
    await page.waitForFunction(() => !!roomControls.prediction());
    await page.keyboard.press('Escape');
    await page.waitForFunction(() => !roomControls.inTransit());
    await page.keyboard.up('a');
    const restored = await idle();
    assert(restored[1] < wall[1]);
    await page.keyboard.down('s');
    await page.waitForFunction(() => !!roomControls.prediction());
    await choose('iso'); await svg('iso');
    await page.keyboard.up('s');
    const stopped = await position();
    assert(stopped[0] < restored[0]);
    assert.equal(requests(), 1, '走动或纠偏重取了整间屋子');
    let prev = start;
    for (const {start: origin, path} of walks) {
      near(origin, prev);
      for (const p of path) {
        near(p, prev, maxStep + 1e-7);
        assert(Math.hypot(p[0]-guest[0], p[1]-guest[1]) >= .416 / side - 1e-8);
        prev = p;
      }
    }
    near(stopped, prev);
    assert(walks.at(-1).stop);
    await page.evaluate(() => fetchState());
    near(await position(), stopped);
    await choose('plan'); await svg('plan');

    // 让一次真实场景响应在切回蓝图之后再交给调用方，验证过时回包隔离。
    await page.evaluate(() => {
      const original = window.fetch;
      window.fetch = async (...args) => {
        const response = await original(...args);
        if (args[1]?.body && JSON.parse(args[1].body).type === 'live_pov') {
          window.fetch = original;
          const data = await response.json();
          await new Promise(done => { window.releaseScene = done; });
          return Response.json(data);
        }
        return response;
      };
    });
    await choose('pov');
    await page.waitForFunction(() => !!window.releaseScene);
    assert.deepEqual(knownMaterials[0], []);
    assert(knownMaterials[1].includes('wood') && knownMaterials[1].includes('fabric'));
    await choose('plan'); await svg('plan');
    await page.evaluate(() => {
      window.releaseScene();
      return new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)));
    });
    await svg('plan');
    offline = true;
    await choose('pov'); await svg('iso');
    offline = false;
    await page.evaluate(() => { window.noGL = true; });
    await choose('pov'); await svg('iso');
    await page.evaluate(() => { window.noGL = false; });
    await choose('pov'); await ready();
    assert.equal(await page.locator('#sceneStage canvas').count(), 1);
    await page.locator('#sceneStage canvas').dispatchEvent('webglcontextlost');
    await svg('iso');
    // 真实统一外壳 + 跨端口小屋，强制展开的侧栏也必须让位，退出后原样恢复。
    await page.goto(shell.href);
    const room = page.frameLocator('iframe.page-frame.active');
    const stage = room.locator('#sceneStage'), expand = room.locator('#btnExpandView');
    await stage.locator('svg.scene-svg').waitFor();
    const normal = await stage.boundingBox();
    for (const mode of ['iso', 'plan', 'pov']) {
      if (mode !== 'iso') {
        await room.locator('#btnRoomManage').click();
        await room.locator('#btnViewMode').selectOption(mode);
      }
      await stage.locator(mode === 'pov' ? 'canvas' : 'svg.scene-svg').waitFor();
      await expand.click();
      await page.waitForSelector('.app-shell.immersed[data-nav="hide"]');
      assert.deepEqual(await stage.boundingBox(), { x: 0, y: 0, width: 1280, height: 820 });
      assert(!await page.locator('#navRestore').isVisible() && !await room.locator('#entry').isVisible());
      if (mode === 'plan') await expand.click();
      else await page.keyboard.press('Escape');
      await page.waitForSelector('.app-shell:not(.immersed)[data-nav="wide"]');
      assert.deepEqual(await stage.boundingBox(), normal);
      assert.equal(await room.locator('#btnViewMode').inputValue(), mode);
    }
    assert.deepEqual(errors, []);
    console.log('小屋三维：环顾、按视线移动、地面寻路、碰撞、回执纠偏、迟到回包、图形回退、放大还原 OK');
  } finally {
    await browser.close();
  }
}
run().catch(e => { console.error(e); process.exitCode = 1; });
