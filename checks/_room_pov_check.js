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
    const errors = [], actions = [], knownMaterials = [];
    let offline = false;
    page.on('pageerror', e => errors.push(e.message));
    await page.route('**/*', route => {
      const req = route.request(), target = new URL(req.url());
      if (target.origin !== url.origin && target.origin !== shell.origin) return route.abort();
      if (target.pathname === '/api/action') {
        const { type, materials } = req.postDataJSON();
        actions.push(type);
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
    assert(!actions.some(t => ['local_pov', 'take_snapshot', 'walk_floor'].includes(t)));
    await choose('iso'); await svg('iso');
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
    console.log('小屋三维：真实画面、环顾与复位、迟到回包、图形回退、三种视图放大与还原 OK');
  } finally {
    await browser.close();
  }
}
run().catch(e => { console.error(e); process.exitCode = 1; });
