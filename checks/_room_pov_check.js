'use strict';
const assert = require('node:assert/strict');
const { chromium } = require('playwright');

// 慢速输入模拟有压力的连续帧；只用真实画布和原有采样入口，不改业务状态。
async function checkMotionScale(page) {
  const canvas = page.locator('#sceneStage canvas');
  await page.click('#btnRoomManage');
  await page.click('#btnRoomPerf');
  await page.click('#btnExpandView');
  await page.waitForFunction(() => document.querySelector('#sceneStage canvas').width === innerWidth);
  const {width, height} = await canvas.boundingBox();
  const x = width / 2, y = height * .2;
  const ground = () => page.evaluate(() => liveView.renderer().floorPoint(innerWidth / 2, innerHeight / 2));
  const render = async dx => {
    await page.mouse.move(x + dx, y + width * .28);
    await page.evaluate(() => new Promise(done => requestAnimationFrame(done)));
  };
  await page.mouse.move(x, y);
  await page.mouse.down();
  await render(0);
  const before = await ground();
  assert(before, '没有找到眼前地面');
  for (let i = 0; i < 64; i++) {
    await page.waitForTimeout(38);
    await render(i % 2 ? 0 : 12);
  }
  assert(await canvas.evaluate(c => c.width < c.clientWidth && c.height < c.clientHeight), '连续慢帧未降采样');
  assert.deepEqual(await ground(), before, '分辨率变化不应改变拾取坐标');
  await page.mouse.up();
  await page.waitForFunction(() => document.querySelector('#sceneStage canvas').width === innerWidth);
  assert.deepEqual(await ground(), before);
  const draws = await page.evaluate(() => eyes.length);
  await page.waitForTimeout(320);
  assert.equal(await page.evaluate(() => eyes.length), draws, '静止时采样不应发起额外绘制');
  await page.keyboard.press('Escape');
  await page.click('#perfStatus');
  const report = await page.innerText('#modalBody');
  assert(report.includes('33.3 ms') && report.includes('移动请求 0') && !report.includes('像素人物'), report);
  await page.locator('#modalFtr button', {hasText:'关闭'}).click();
  assert(await page.locator('#perfStatus').isHidden());
  await page.focus('#sceneStage');
  await page.keyboard.press('Home');
}

async function run() {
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
    // 在空白页单独验证真实画布，避免模拟像素笔掩盖高清帧的裁剪和缩放问题。
    const {script, looks} = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));
    await page.addScriptTag({content: script});
    await page.evaluate(async outfits => {
      for (const look of outfits) {
        const render = (dir, i = 0) => RoomPixel.frame(dir, 'idle', i, look.model, look);
        const frames = RoomPixel.directions.map(dir => render(dir));
        // 强制整帧重画，验证缓存的脸部图层不会串色或累加发饰偏移。
        const base = render('se');
        const change = style => RoomPixel.frame('se', 'idle', 0, look.model, {...look, ...style});
        if (change({hair_color:'#22bb77'}).url === base.url)
          throw Error(look.model + ' 染发后仍复用旧图层');
        if (look.model === 'charlotte' &&
            change({layers:look.layers.filter(k=>k!=='glasses'), visuals:[]}).url === base.url)
          throw Error('摘下眼镜后仍复用旧图层');
        if (base.flower) {
          for (let i=0;i<8;i++) {
            const step=RoomPixel.frame('se','walk',i,look.model,look);
            if (!step.flower || step.head.some((x,j)=>
                Math.abs(step.flower[j]-x-base.flower[j]+base.head[j])>1e-6))
              throw Error(look.model+' 发饰偏离头部');
          }
        }
        if (change({layers:[...look.layers].reverse()}).url !== base.url)
          throw Error(look.model+' 相同常服重新合成不一致');
        if (new Set(frames.map(f => f.url)).size !== 8 || render('s', 3).url === render('s').url)
          throw Error(look.model + ' 方向或眨眼帧重复');
        for (const f of frames) {
          const {width, height} = f.canvas;
          if (width !== 288 || height !== 384) throw Error('常服未使用高清画布');
          if (f.dir === 'e' || f.dir === 'w') {
            const bare = RoomPixel.frame(f.dir, 'idle', 0, look.model, {
              ...look, layers: look.layers.filter(k => k !== 'bag' && k !== 'forest_bag')
            });
            if (bare.url === f.url || render(f.dir, 3).url === f.url)
              throw Error(look.model + f.dir + ' 侧面背包或眨眼无变化');
            const ctx = f.canvas.getContext('2d');
            for (let y = 42; y <= 52; y++) {
              const row = ctx.getImageData(45*f.scale, y*f.scale, 9*f.scale, 1).data;
              if (!row.some((v,i) => i%4===3 && v>128))
                throw Error(look.model + f.dir + ' 侧面颈肩断开');
            }
          }
          const poses = new Set();
          for (let i = 0; i < 8; i++) {
            const step = RoomPixel.frame(f.dir, 'walk', i, look.model, look);
            poses.add(step.url);
            const ctx = step.canvas.getContext('2d');
            const rgba = ctx.getImageData(0, 0, width, height).data;
            const alpha = (x, y) => rgba[4 * (y * width + x) + 3];
            const label = [look.model, f.dir, i].join('/');
            for (let x = 0; x < width; x++)
              if (alpha(x, 0) || alpha(x, height - 1)) throw Error(label + ' 纵向裁切');
            for (let y = 0; y < height; y++)
              if (alpha(0, y) || alpha(width - 1, y)) throw Error(label + ' 横向裁切');
            for (const [x, y] of step.feet)
              if (!alpha(x * step.scale, (y - 2) * step.scale)) throw Error(label + ' 鞋底偏离脚点');
          }
          if (poses.size !== 8) throw Error(look.model + f.dir + ' 步相重复');
          const prop = {kind:'book', hands:['left','right']};
          const held = RoomPixel.withProps(f, [prop], look.model, look);
          if (look.model === 'user' && ['s','se','sw'].includes(f.dir)) {
            const free = RoomPixel.frame(f.dir, 'holding', 0, look.model, look);
            if (!f.grip || f.palms[f.grip][1] >= free.palms[f.grip][1] ||
                held !== RoomPixel.withProps(free, [prop], look.model, look))
              throw Error('持物时没有松开包带');
          }
          const bend = RoomPixel.bend(f.dir, look.model, look, [prop], .5);
          for (const src of [held, bend]) {
            const img = new Image();
            img.src = src;
            await img.decode();
            const canvas = document.createElement('canvas');
            canvas.width = 96; canvas.height = 128;
            const ctx = canvas.getContext('2d');
            ctx.drawImage(img, 0, 0, 96, 128);
            const occupied = y => ctx.getImageData(0, y, 96, 10).data.some((v,i) => i%4===3 && v>128);
            if (!occupied(25) || !occupied(100)) throw Error(look.model + ' 头部或足部被裁切');
          }
        }
      }
    }, looks);
    console.log('小屋四套常服与八方向高清帧 OK');
    if (process.argv[2] === '--frames-only') return;
    const url = new URL(process.argv[2]), shell = new URL(process.argv[3]);
    assert.equal(url.hostname, '127.0.0.1');
    assert.equal(shell.hostname, url.hostname);
    const second = new URL(process.argv[4]), closet = new URL(process.argv[5]);
    assert.equal(closet.hostname, url.hostname);
    assert.equal(second.hostname, url.hostname);
    const errors = [], actions = [], knownMaterials = [], walks = [], plans = [];
    let offline = false, rejectWalk = false;
    page.on('pageerror', e => errors.push(e.message));
    await page.route('**/*', route => {
      const req = route.request(), target = new URL(req.url());
      if (![url.origin, shell.origin, second.origin, closet.origin].includes(target.origin)) return route.abort();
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
      window.eyes = [];
      const upload = WebGLRenderingContext.prototype.uniform3fv;
      WebGLRenderingContext.prototype.uniform3fv = function (loc, eye) {
        window.eyes.push([...eye]);
        return upload.call(this, loc, eye);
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
    await page.goto(closet.href);
    await checkCloset(page);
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
    const defaultActors = await page.evaluate(() => {
      const actors = [...document.querySelectorAll('#sceneStage svg.scene-svg g.rs-actor')];
      return {
        count: actors.length,
        allPawn: actors.length > 0 && actors.every(a =>
          !a.querySelector('.rs-pixel, .rs-supported, .rs-standee-img, .rs-standee-acrylic') &&
          !!a.querySelector('path') && !!a.querySelector('circle')),
      };
    });
    assert(defaultActors.allPawn, '默认剖面图应渲染几何体小人: ' + JSON.stringify(defaultActors));
    await checkFurniture(page);
    await checkMixedLayers(page);
    assert(!actions.some(t=>['wardrobe_sheet','outfit_art'].includes(t)));
    assert.equal(requests(), 0);
    await choose('pov');
    await ready();
    const initial = await page.evaluate(() => window.frame());
    assert.equal(await page.locator('#sceneStage svg.scene-svg').count(), 0);
    for (const id of ['btnRotate', 'btnCamera', 'btnPixel']) {
      assert(await page.locator('#' + id).evaluate(b => b.hidden), id);
    }

    await checkMotionScale(page);
    await page.waitForFunction(f => window.frame() === f, initial);
    assert.equal(requests(), 1, '采样和降分辨率不应重新请求简模');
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
    // 让同室者横穿眼前，既不显形也不触发重新上传或改变镜头。
    await page.evaluate(()=>{
      const moves={'guest.txt':{xy:[.5,.4],facing:[1,0]}};
      roomControls.motion({room_id:STATE.room.id,seq:STATE.motion_seq+1,moves});
    });
    await page.evaluate(()=>new Promise(done=>requestAnimationFrame(done)));
    assert.equal(await page.evaluate(()=>window.frame()),initial);
    await page.evaluate(()=>fetchState());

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
    await page.waitForSelector('#ctxMenu.open');
    await page.keyboard.press('w');
    assert.equal(walks.length, 0, '菜单内不应触发行走');
    await page.keyboard.press('Escape');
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
    await page.goto(second.href);
    await svg('iso');
    await choose('pov'); await ready();
    await interactions(page, {actions, plans, walks, requests, direction, choose, svg, ready, near});
    await checkIsoInteractions(page, choose, svg);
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
    console.log('小屋三维：慢帧降采样与恢复、环顾、按视线移动、地面寻路、碰撞、回执纠偏、迟到回包、图形回退、放大还原 OK');
  } finally {
    await browser.close();
  }
}
async function checkCloset(page) {
  await page.waitForFunction(()=>STATE?.wardrobe?.near);
  await page.evaluate(()=>openWardrobeModal());
  const body=page.locator('#modalBody'), foot=page.locator('#modalFtr');
  const grid=body.locator('.closet-grid'), rev=()=>page.evaluate(()=>STATE.wardrobe.revision);
  const click=(root,name)=>root.getByRole('button',{name,exact:true}).click();
  const before=await rev();
  assert.equal(await body.locator('select').count(),1);
  assert.equal(await body.locator('.closet-focus button').count(),0);
  await grid.locator('button').first().click();
  await body.locator('.fit-view img[alt="正面"]').waitFor();
  assert.equal(await rev(),before);
  await click(foot,'设计衣物');
  await body.locator('textarea').fill('暮色与飞鸟');
  await click(foot,'生成试穿');
  await body.locator('.fit-view img[alt="背面"]').waitFor();
  assert.equal(await rev(),before);
  await click(foot,'放入衣柜');
  await grid.getByText('暮蓝飞鸟',{exact:true}).click();
  assert.equal(await rev(),before+1);
  await click(body,'加入试搭');
  await click(body,'清空试搭');
  await grid.getByText('暮蓝飞鸟',{exact:true}).click();
  await click(body,'删除');await click(foot,'确定');
  await grid.waitFor();assert.equal(await grid.getByText('暮蓝飞鸟').count(),0);
  await click(foot,'配装');
  assert(!/生成|美术|素材/.test(await body.innerText()));
  await body.locator('.card-box button').first().click();
  await body.locator('.fit-view img[alt="正面"]').waitFor();
  assert.equal(await rev(),before+2);
  await click(foot,'返回换装');
  await click(body,'发型与发色');
  const side=body.locator('.hair-preview img[alt="侧面"]');
  const normal=await side.getAttribute('src');
  await click(body,'高马尾');
  const pony=await side.getAttribute('src');
  assert.notEqual(pony,normal);
  await click(body,'栗棕');
  const tinted=await side.getAttribute('src');
  assert.notEqual(tinted,pony);
  assert.equal(await rev(),before+2,'试发型不写档');
  await click(body,'应用');
  await page.waitForFunction(()=>STATE.world.actors.user.appearance.hair_style==='pony');
  await grid.locator('button').first().click();
  assert.equal(await body.locator('.fit-view img[alt="侧面"]').getAttribute('src'),tinted);
  await click(body,'发型与发色');
  await click(body,'恢复默认');
  assert.equal(await side.getAttribute('src'),normal);
  await click(body,'应用');
  await page.waitForFunction(()=>!STATE.world.actors.user.appearance.hair_color);
  console.log('ROOM CLOSET + HAIR OK');
}

async function checkFurniture(page) {
  const result = await page.evaluate(async () => {
    openCreateRoomModal();
    const option = [...document.querySelectorAll('#modalBody label')].find(n => n.textContent.includes('生成家具动画'));
    const unchecked = option.querySelector('input').checked === false;
    closeModal();
    const host = document.createElement('div');
    document.body.append(host);
    try {
      const state = structuredClone(STATE), chair = state.layout.items.find(i=>i.kind==='chair');
      const url = apiUrl('/api/visual/furniture/'+state.furniture_art.ready[chair.id]);
      const response = await fetch(url);
      if (!response.ok || response.headers.get('Content-Type') !== 'image/png') throw Error('本地帧图不可读');
      const bitmap = await createImageBitmap(await response.blob());
      const size = [bitmap.width,bitmap.height];bitmap.close();
      state.furnitureFrames = {[chair.id]:url};
      const draw = (quarter=0) => RoomScene.render(host,state,{mode:'iso',quarter});
      const count = () => host.querySelectorAll('.rs-furniture-frames').length;
      const steps = [];
      draw();steps.push(count());
      state.pending_actions=[{part:'设施',target_id:chair.token}];draw();steps.push(count());
      const user=state.world.actors.user;
      user.location={kind:'support',furniture_id:chair.id,slot_id:'seat'};user.posture='sit';
      draw();steps.push(count());
      const clip=host.querySelector('.rs-furniture-frames');
      const local=clip.parentNode.motionParts.pad.some(n=>n.getAnimations().length);
      await clip.getAnimations()[0].finished;
      await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
      draw();steps.push(count());
      state.logs.push({id:'a',room_id:'elsewhere',actions:state.pending_actions});draw();steps.push(count());
      state.logs.push({id:'b',room_id:state.room.id,actions:state.pending_actions});draw();steps.push(count());
      draw(1);steps.push(count());
      user.posture='lean';draw(1);steps.push(count());
      state.objects.position=state.layout.items.find(i=>i.kind==='window').label;
      draw(1);steps.push(host.querySelectorAll('.rs-breeze').length);
      state.room.id='elsewhere';draw(1);steps.push(count());
      return {unchecked,size,local,steps};
    } finally { host.remove(); }
  });
  assert.deepEqual(result,{unchecked:true,size:[256,64],local:true,steps:[0,0,1,0,0,1,0,1,1,0]});
  await page.evaluate(()=>openObjects());
  await page.locator('#modalBody').getByText('管理',{exact:true}).click({timeout:2000});
  await page.locator('#modalBody button').filter({hasText:'补生成'}).click();
  await page.locator('#modalFtr button').filter({hasText:'取消'}).click();
  console.log('ROOM FURNITURE OK');
}

async function checkIsoInteractions(page, choose, svg) {
  await choose('iso');
  await svg('iso');
  await page.evaluate(async () => {
    if (STATE.room.id !== 'my_home') await doAction({ type: 'switch_room', room_id: 'my_home' });
    if (STATE.objects.seated) await doAction({ type: 'object_action', action: 'stand' });
  });
  await page.waitForFunction(() => STATE.room.id === 'my_home' && !STATE.objects.seated);

  // 单击可坐家具必须弹出菜单（不能因 SVG 子元素抢焦点而失灵）
  for (const tok of ['[椅子]', '[床]', '[钢琴]']) {
    await page.locator(`#sceneStage svg.scene-svg g.rs-item[data-token="${tok}"]`).click();
    await page.waitForSelector('#ctxMenu.open');
    await page.keyboard.press('Escape');
    await page.waitForTimeout(40);
  }

  // 双击椅子必须走过去并坐下
  await page.locator('#sceneStage svg.scene-svg g.rs-item[data-token="[椅子]"]').dblclick();
  await page.waitForFunction(() => STATE.objects.seated && STATE.objects.position === '椅子', null, { timeout: 6000 });
  await page.evaluate(async () => {
    await doAction({ type: 'object_action', action: 'stand' });
    const cab = STATE.objects.furniture.find(f => f.kind === 'cabinet');
    document.getElementById('sceneStage').focus();
    await roomControls.approach(cab.label, () => {}, null, cab.id);
  });
  await page.waitForFunction(() => !roomControls.inTransit() && STATE.objects.position === '储物柜', null, { timeout: 6000 });

  // 站在储物柜旁时，像素人物透明边框不得挡住书桌点击
  await page.locator('#sceneStage svg.scene-svg g.rs-item[data-token="[书桌]"]').click({ timeout: 2000 });
  await page.waitForSelector('#ctxMenu.open');
  await page.keyboard.press('Escape');

  // 走到衣柜旁，在「物品与家具」->「挂衣物」挂好后必须回到「物品与家具」
  await page.evaluate(async () => {
    const w = STATE.objects.furniture.find(f => f.kind === 'wardrobe');
    document.getElementById('sceneStage').focus();
    await roomControls.approach(w.label, () => {}, null, w.id);
  });
  await page.waitForFunction(() => !roomControls.inTransit() && STATE.objects.position === '衣柜', null, { timeout: 6000 });
  await page.evaluate(() => openObjects());
  await page.waitForSelector('#modalMask.open');
  await page.locator('#modalBody button', { hasText: '挂衣物' }).click();
  await page.locator('#modalTitle', { hasText: '挂到「衣柜」' }).waitFor();
  await page.locator('#modalBody button', { hasText: /挂好/ }).first().click();
  await page.locator('#modalTitle', { hasText: '物品与家具 · 衣柜' }).waitFor();
  await page.click('#modalClose');
  console.log('ROOM ISO INTERACTIONS OK');
}

// 在真实剖面的副本上绘制，不改变衣柜、房间或生产画布的缓存。
async function checkMixedLayers(page) {
  const result = await page.evaluate(() => {
    const user = STATE.world.actors.user, subject = STATE.occupants.find(x => x.id === 'user');
    const look = user.appearance;
    const host = document.createElement('div');
    const mixed = {...look, layers:look.layers.filter(k => k!=='forest_bag')};
    function draw(appearance, quarter) {
      const actor = {...subject, pixelDir:RoomPixel.direction(user.facing), pixelModel:'user',
        pixelPose:{...user, appearance}};
      RoomScene.render(host, {...STATE, occupants:[actor]}, {mode:'iso', quarter});
      const node = host.querySelector('.rs-actor');
      if (!node.querySelector('.rs-pixel') || node.poseState.look.layers.includes('forest_bag'))
        throw Error('混搭误用棋子或借用旧衣层');
      return node.querySelector('.rs-pixel').getAttribute('href');
    }
    const turns = [0,1,2,3].map(q => draw(mixed,q));
    const dye = color => ({...mixed,missing:true,visuals:[{v:1,slot:'shoe_style',color}]});
    const red = dye('#fa0317'), blue = dye('#0217fb');
    const distinct = draw(red,0)!==draw(blue,0);
    let frames=0;
    for (const dir of RoomPixel.directions) for(let j=0;j<8;j++) {
      const a=RoomPixel.frame(dir,'walk',j,'user',red), b=RoomPixel.frame(dir,'walk',j,'user',blue);
      if(a.url===b.url || a.palms.left.join()!==b.palms.left.join()) throw Error('步态、主色或缓存错误');
      frames++;
    }
    // 真画布比较：骨架不随衣服变形，同槽位上衣必须保留内搭，裁片不得脱离裤腿。
    const spec=(slot,template,color)=>({v:1,slot,template,color,id:template});
    const shirt=spec('top_style','shirt','#f3bf08'), vest=spec('top_style','vest','#399673');
    const coat={...spec('outer_style','coat','#285abb'),closure:'open'};
    const band=c=>[[c,0,8,20,8,20,11,0,11]];
    const pants={...spec('bottom_style','pants','#683455'),design:{cut:'pants',length:11,hem:8,
      front:band('#fc2711'),back:band('#16effa')}};
    const pixels=f=>{
      const s=f.scale||1,w=96*s,h=128*s,off=s>>1;
      const p=f.canvas.getContext('2d').getImageData(0,0,w,h).data;
      return Uint32Array.from({length:96*128},(_,i)=>{
        const k=(((i/96|0)*s+off)*w+(i%96)*s+off)*4;
        return p[k+3]?p[k]*65536+p[k+1]*256+p[k+2]:0;
      });
    };
    for(const model of ['user','claudia','charlotte','gemina']){
      // 左右侧身时，头、颈、躯干到腰部必须连续。允许发梢和摆臂之间保留自然负空间。
      for(const d of ['e','w'])for(const k of [0,2,4,6]){
        const looks=new Set();
        for(const hair_style of ['short','bob','long','pony','twin']){
          const f=RoomPixel.frame(d,'walk',k,model,{hair_style,hair_color:'#427fc1'});
          const p=pixels(f);looks.add(f.url);
          if(!p.some(v=>v&&Math.hypot((v>>16)-0x42,((v>>8)&255)-0x7f,(v&255)-0xc1)<=8))
            throw Error(model+' 发色未投影');
          for(let y=13;y<=68;y++)for(let x=45;x<=51;x++)if(!p[y*96+x])
            throw Error(`${model} ${hair_style} ${d} ${k} 身体空洞 ${x},${y}`);
        }
        if(looks.size!==5)throw Error(model+' 发型缓存串用');
      }
      const render=(visuals,d='s',i=0)=>RoomPixel.frame(d,'walk',i,model,{layers:[],visuals});
      for(const d of ['s','w','e']){
        const lining=pixels(render([{...shirt,closure:'open'},pants],d,2));
        for(let y=52;y<=66;y++)for(let x=43;x<=53;x++)if(!lining[y*96+x])throw Error(model+' 单层开襟露底');
      }
      const set=[shirt,vest,coat,pants], opened=render(set), closed=render([shirt,vest,{...coat,closure:'closed'},pants]);
      const a=pixels(opened),b=pixels(closed);
      if(!a.includes(0x399673)||!a.includes(0xf3bf08)||b.includes(0x399673)||b.includes(0xf3bf08))
        throw Error(model+' 开襟遮挡不正确');
      const cardigan={...coat,id:'knit',template:'cardigan',color:'#c226a6',partial:true};
      const layered=pixels(render([shirt,cardigan,coat,pants]));
      if(![0xc226a6,0x285abb,0xf3bf08].every(v=>layered.includes(v)))throw Error(model+' 双层开襟覆盖');
      const over=pixels(render([shirt,{...coat,closure:'closed'},vest,pants]));
      if(!over.includes(0x399673)||over.includes(0xf3bf08))throw Error(model+' 衣层按类别错误重排');
      const boot=spec('shoe_style','boots','#225599');
      const darker=pixels(render([...set,boot]));
      if(!darker.includes(0x225599)||a.slice(0,80*96).some((v,k)=>v!==darker[k]))throw Error(model+' 换靴改变上半身');
      for(const d of RoomPixel.directions)for(const k of [0,2,4,6]){
        const f=render(set,d,k),g=render([...set,boot],d,k),p=pixels(f);
        if(JSON.stringify(f.joints)!==JSON.stringify(g.joints)||!Object.values(f.joints).flat().every(Number.isFinite))
          throw Error(model+' 换鞋后关节漂移');
        const rear=d.startsWith('n'),color=rear?0x16effa:0xfc2711;
        if(!p.includes(color)||p.includes(rear?0xfc2711:0x16effa))throw Error(model+'/'+d+' 裁片正背面错误');
        const {left_knee:l,right_knee:r}=f.joints;
        for(let j=0;j<p.length;j++)if(p[j]===color&&![l,r].some(([x,y])=>Math.abs(j%96-x)<=8&&Math.abs((j/96|0)-y)<=10))
          throw Error(model+'/'+d+' 裤片脱离膝盖');
      }
    }
    return {turns:new Set(turns).size,distinct,frames};
  });
  assert.deepEqual(result, {turns:4,distinct:true,frames:64});
  console.log('ROOM MIXED LAYERS + PARTS OK');
}

async function interactions(page, {actions, plans, walks, requests, direction, choose, svg, ready, near}) {
  const scenes = requests();
  const stage = page.locator('#sceneStage');
  const box = await stage.locator('canvas').boundingBox();
  const key = async code => { await stage.focus(); await page.keyboard.press(code); };
  const menu = text => page.locator('#ctxMenu.open .menu-item').filter({hasText:text}).click();
  const act = async payload => {
    const reply = await page.evaluate(p => doAction(p).then(({ok, toast, error})=>({ok, toast, error})), payload);
    assert(reply.ok, JSON.stringify({payload,reply}));
  };
  const pose = async (posture, z, slot) => {
    await page.waitForFunction(([posture,z,slot]) => {
      const u=STATE.world.actors.user, cam=STATE.live_camera;
      return u.posture===posture && (!slot||u.location.slot_id===slot) && !roomControls.inTransit() &&
        Math.abs(cam.eye[2]-z)<1e-6 && cam.eye.every((n,i)=>Math.abs(n*(i<2?STATE.world.room_m:1)-eyes.at(-1)[i])<1e-6);
    }, [posture,z,slot]);
  };
  // 只通过实际拖动改变视线，取可见区域中确实命中目标的点。
  const look = async (id, z) => {
    await key('Home');
    const [dx,dy] = await page.evaluate(([id,z])=>{
      const {eye:[x,y,h],forward:[fx,fy],pitch}=STATE.live_camera;
      const obj=STATE.layout.items.find(it=>it.id===id)||STATE.dropped_clothing.find(it=>it.id===id).anchor;
      const a=obj.x-x,b=obj.y-y;
      return [Math.atan2(b*fx-a*fy,a*fx+b*fy)/Math.PI, Math.atan2(h-z,Math.hypot(a,b)*STATE.world.room_m)/Math.PI-pitch/180];
    },[id,z]);
    const w=box.width;
    for(let i=0;i<2;i++){
      const x=box.x+w/2-dx*w/4,y=box.y+box.height/2-dy*w/4;
      await page.mouse.move(x,y); await page.mouse.down();
      await page.mouse.move(x+dx*w/2,y+dy*w/2,{steps:5}); await page.mouse.up();
    }
    await page.evaluate(()=>new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done))));
  };
  const hit = async (kind,id,twice=false) => {
    const point=await page.evaluate(([kind,id])=>{
      const b=document.querySelector('#sceneStage canvas').getBoundingClientRect();
      for(let d=0;d<=12;d++)for(let u=-d;u<=d;u++)for(let v=-d;v<=d;v++){
        if(Math.max(Math.abs(u),Math.abs(v))!==d)continue;
        const x=Math.floor(b.x+b.width*(.5+u/26)),y=Math.floor(b.y+b.height*(.5+v/26));
        const p=liveView.pick(x,y);
        if(p?.kind===kind&&p.id===id)return [x,y];
      }
    },[kind,id]);
    assert(point, `找不到可见目标 ${kind}/${id}`);
    await page.mouse.click(...point,{clickCount:twice?2:1});
    return point;
  };
  const chair='fac_椅子',desk='fac_书桌',bed='fac_床';
  await look(chair,.72);
  const cancel=page.waitForRequest(r=>r.postData()?.includes('cancel_contact'));
  await hit('furniture',chair,true);
  await page.waitForFunction(()=>!!roomControls.prediction());
  await page.keyboard.press('Escape');await cancel;
  await page.waitForFunction(()=>!roomControls.inTransit() && STATE.walk_seq>=acceptedWalk);
  assert.equal(actions.filter(t=>t==='seat_contact').length,0);
  await pose('stand',1.6);
  await look(chair,.72);
  await hit('furniture',chair);
  await menu('走到「椅子」旁');
  await page.waitForFunction(()=>STATE.objects.position==='椅子'&&!roomControls.inTransit());
  await pose('stand',1.6);
  assert(!plans.at(-1).slot_id && walks.at(-1).arrived===chair);
  // 在站位已经保存、接触动画还未开始的间隙取消，站位和事务版本也必须同步。
  await page.evaluate(()=>{
    const original=window.setTimeout;
    window.setTimeout=(fn,ms,...args)=>{
      if(ms!==140)return original(fn,ms,...args);
      window.setTimeout=original;window.resumeSeat=fn;return 0;
    };
  });
  await key('f');await page.waitForFunction(()=>!!window.resumeSeat);
  await page.keyboard.press('Escape');
  await page.evaluate(()=>window.resumeSeat());
  await page.waitForFunction(()=>STATE.walk_seq===acceptedWalk&&!roomControls.inTransit());
  assert.equal(actions.filter(t=>t==='seat_contact').length,0);
  // 将一次预占置为过期，未收到接触成功时始终保持站姿。
  await page.evaluate(()=>{window.eyes=[];});
  await page.route('**/api/action*', async route=>{
    const p=route.request().postDataJSON();
    if(p.type!=='seat_contact')return route.fallback();
    await route.fallback({postData:JSON.stringify({...p,expire:true})});
  });
  await key('f');
  await page.getByText('座位已变化，请重新选择',{exact:true}).waitFor();
  await page.unroute('**/api/action*');
  assert(await page.evaluate(()=>eyes.every(p=>p[2]===1.6)&&!STATE.objects.seated));
  await look(chair,.65);
  const n=actions.length;
  await hit('furniture',chair,true);
  await pose('sit',1.15,'seat');
  assert.deepEqual(actions.slice(n).filter(t=>['plan_floor','walk_floor','seat_contact'].includes(t)),
    ['plan_floor','walk_floor','seat_contact']);
  assert(await page.evaluate(()=>eyes.some(p=>p[2]>1.15&&p[2]<1.6)), '站坐镜头未过渡');
  assert.equal(await page.evaluate(()=>STATE.live_camera.pitch),21);
  await key('e'); await menu('起身'); await pose('stand',1.6);
  assert(await stage.evaluate(s=>s===document.activeElement));
  await key('f'); await pose('sit',1.15);
  await key('f'); await pose('stand',1.6);
  await look(bed,.49);
  await hit('furniture',bed);await menu('坐下 · 床 · 左');await pose('sit',1.17,'左');
  await key('e');await menu('坐下 · 床 · 右');await pose('sit',1.17,'右');
  assert.equal(plans.at(-1).slot_id,'右');
  await key('e'); await menu(/^斜靠$/);
  await page.waitForFunction(()=>STATE.world.actors.user.posture==='recline');
  const recline=await page.evaluate(()=>STATE.live_camera.eye);
  await key('e'); await menu(/^躺下$/); await pose('lie',.97,'右');
  const lying=await page.evaluate(()=>STATE.live_camera.eye);
  assert(lying[1]<recline[1] && lying[0]===recline[0] && lying[0]>.84);
  assert.equal(requests(),scenes,'换姿重建环境');
  await choose('iso');await svg('iso');
  assert.equal(await page.evaluate(()=>STATE.world.actors.user.posture),'lie');
  await choose('pov');await ready();await pose('lie',.97,'右');
  await key('f');await pose('stand',1.6);
  await look(desk,.9);
  await hit('lamp',desk);
  await menu('开大灯');
  await page.waitForFunction(()=>STATE.lamp_mode==='ceiling');
  const facing=await direction();
  const relight=async payload=>{
    const before=await page.evaluate(()=>window.frame());
    await act(payload);
    await page.waitForFunction(f=>!!window.frame()&&window.frame()!==f,before);
    near(await direction(),facing);
  };
  const prior=requests();
  const day=await page.evaluate(()=>window.frame());
  await stage.evaluate(s=>s.style.display='none');
  await page.waitForFunction(()=>!liveView.renderer());
  await act({type:'test_phase',phase:'dusk'});
  await page.waitForFunction(()=>STATE.room.phase==='dusk');
  assert.equal(requests(),prior);
  await stage.evaluate(s=>s.style.display='');
  await page.waitForFunction(f=>liveView.renderer()&&window.frame()&&window.frame()!==f,day);
  await page.waitForFunction(()=>{
    const b=document.querySelector('#sceneStage canvas').getBoundingClientRect();
    return !!liveView.pick(b.x+b.width/2,b.y+b.height/2);
  });
  near(await direction(),facing);
  await relight({type:'test_phase',phase:'night'});
  await relight({type:'set_lamp_mode',mode:'lamp'});
  await relight({type:'test_renovate'});
  await hit('furniture',desk);await menu('移动到「书桌」');
  await page.waitForFunction(()=>STATE.objects.position==='书桌'&&!roomControls.inTransit());
  const object = (action,fields={})=>act({type:'object_action',action,...fields});
  const lamp={furniture_id:desk,slot_id:'台灯'};
  await object('switch',lamp);
  await page.waitForFunction(()=>STATE.local_lights.length===1);
  await object('create',{template:'bag',name:'临时背包'});
  const item_id=await page.evaluate(()=>STATE.objects.items.find(it=>it.name==='临时背包').id);
  const put=()=>object('put',{item_id,furniture_id:desk,slot_id:'support'});
  await put();await look(item_id,.82);
  const spot=await hit('drop',item_id);await menu('拾起「临时背包」');
  await page.waitForFunction(()=>!STATE.dropped_clothing.length&&STATE.objects.items.some(it=>it.state==='in_hand'));
  await page.waitForFunction(([x,y])=>liveView.pick(x,y)?.kind==='furniture',spot);
  await put();await look(item_id,.82);await hit('drop',item_id);
  await page.waitForSelector('#ctxMenu.open');await key('Escape');
  await page.evaluate(()=>{window.oldRoomState=STATE;});
  await act({type:'switch_room',room_id:'lounge'});await ready();
  await page.evaluate(()=>applyState(window.oldRoomState));
  await pose('stand',1.6);
  assert.equal(await page.evaluate(()=>STATE.room.id),'lounge');
  assert.equal(await stage.locator('canvas').count(),1);
  console.log('小屋三维：走近、取消与失效预占、双击入座、F/E、换床位和姿势、灯光、跨时段、后台恢复、装修、拾放与切房 OK');
}
run().catch(e => { console.error(e); process.exitCode = 1; });
