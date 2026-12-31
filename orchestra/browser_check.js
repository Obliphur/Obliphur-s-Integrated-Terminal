// Node 专用。入参只能指定已拷贝的资源和声明式断言，不接受脚本、文件地址或浏览器启动参数。
'use strict';
const fs = require('node:fs'), path = require('node:path');
const config = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
const origin = 'https://preview.invalid';
const url = name => origin + '/' + name.split('/').map(encodeURIComponent).join('/');
const files = new Map(config.files.map(name => [url(name), name]));
const result = {passed:false, unavailable:true, frame:false, interactions:0, checks:[]};
const faults = new Set();
function fail(text) { if(faults.size<8) faults.add(String(text).slice(0,240)); }
const mime = {'.html':'text/html; charset=utf-8','.htm':'text/html; charset=utf-8','.js':'application/javascript',
  '.mjs':'application/javascript','.css':'text/css','.json':'application/json','.wasm':'application/wasm',
  '.svg':'image/svg+xml','.png':'image/png','.webp':'image/webp','.jpg':'image/jpeg','.jpeg':'image/jpeg',
  '.gif':'image/gif','.woff':'font/woff','.woff2':'font/woff2','.ttf':'font/ttf','.txt':'text/plain'};
const policy = "default-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-src 'none'; worker-src 'none'; object-src 'none'";
function verify(condition, reason) { if(!condition) throw Error(reason); }
async function frames(page) {
  // 后台脚本死循环不能拖住主进程。超时从 Node 侧判定，不依赖页面定时器。
  let timer;
  try {
    await Promise.race([page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve(true))))),
      new Promise((_,reject)=>{timer=setTimeout(()=>reject(Error('页面未响应连续渲染帧')),3500)})]);
  } finally { clearTimeout(timer); }
}
// 仅记录布尔结果，不将页面正文、图片或快照写回任务。
async function satisfied(el,s) {
  if(!await el.isVisible())return false;
  if(s.action==='assert_visible')return true;
  if(s.action==='assert_text')return (await el.innerText()).includes(s.text);
  if(s.action==='assert_attribute')return await el.getAttribute(s.attribute)===s.text;
  if(s.action==='assert_canvas')return el.evaluate(e=>{
    if(!(e instanceof HTMLCanvasElement) || !e.width || !e.height)return false;
    const small=document.createElement('canvas');small.width=small.height=64;
    const ctx=small.getContext('2d');ctx.drawImage(e,0,0,64,64);
    const px=new Uint32Array(ctx.getImageData(0,0,64,64).data.buffer);
    return px.some(x=>x!==px[0]);
  });
  return false;
}
async function run() {
  let chromium;
  try { ({chromium}=require('playwright')); } catch { throw Error('缺少 Playwright，未执行网页自检，请检查 Node 模块路径'); }
  const settings = {headless:true, chromiumSandbox:true, args:['--disable-background-networking','--disable-extensions',
    '--disable-sync','--host-resolver-rules=MAP * ~NOTFOUND','--force-webrtc-ip-handling-policy=disable_non_proxied_udp']};
  let browser;
  try {
    try { browser = await chromium.launch({...settings,channel:'msedge',timeout:10000}); }
    catch { browser = await chromium.launch({...settings,timeout:10000}); }
    result.unavailable=false;
    const mobile = config.viewport==='mobile';
    const context = await browser.newContext({viewport:mobile?{width:390,height:830}:{width:1200,height:830},
      deviceScaleFactor:mobile?2:1,isMobile:mobile,hasTouch:mobile, offline:true,acceptDownloads:false,
      serviceWorkers:'block',permissions:[],bypassCSP:false});
    context.setDefaultTimeout(3200);
    const page = await context.newPage();
    context.on('page',p=>{fail('不允许打开新窗口');p.close().catch(()=>{});});
    page.on('pageerror',e=>fail('页面异常：'+e.message));
    page.on('console',m=>{if(m.type()==='error')fail('控制台错误：'+m.text());});
    page.on('dialog',d=>{fail('页面弹窗');d.dismiss().catch(()=>{});});
    page.on('download',d=>{fail('页面请求下载');d.cancel().catch(()=>{});});
    page.on('crash',()=>fail('页面崩溃'));
    await context.route('**/*', async route=>{
      const request = route.request(), u = new URL(request.url());
      u.search='';u.hash='';
      const name = files.get(u.href);
      if(!name && u.href===origin+'/favicon.ico')return route.fulfill({status:204});
      if(!name || request.method()!=='GET' || (request.isNavigationRequest() && name!==config.path)) {
        fail(name?'非预期导航或写请求':u.origin===origin?'未授权资源：'+u.pathname:'外部请求已阻止');
        return route.abort();
      }
      return route.fulfill({body:fs.readFileSync(path.join('resources',name)),contentType:mime[path.extname(name).toLowerCase()],
        headers:{'Content-Security-Policy':policy,'X-DNS-Prefetch-Control':'off','Cache-Control':'no-store'}});
    });
    const entry=url(config.path);
    await page.goto(entry,{waitUntil:'load',timeout:6000});
    await frames(page);
    const visible = await page.evaluate(()=>{
      const shown = e=>{const r=e.getBoundingClientRect(),s=getComputedStyle(e);return r.width>0&&r.height>0&&r.bottom>0&&r.right>0&&r.x<innerWidth&&r.y<innerHeight&&s.visibility!=='hidden'&&s.display!=='none'&&s.opacity!=='0'};
      return shown(document.body)&&!!document.body.innerText.trim() || Array.from(document.querySelectorAll('canvas,svg,img,button,input,video')).some(shown);
    });
    verify(visible,'未检测到可见正文、图像、画布或控件');
    await page.screenshot({timeout:3500});
    result.frame=true;
    console.log('首帧及渲染响应通过 · '+(mobile?'390×830 触屏模拟':'1200×830'));
    const snapshots=new Map(), baseline=new Map();
    const find = s=>page.locator('css='+s.selector);
    const action = s=>s.action==='click'||s.action==='press';
    for(const [i,s] of config.steps.entries()) {
      const el=find(s), position=s.x===undefined?{}:{position:{x:s.x,y:s.y}};
      console.log(`步骤 ${i+1}：${s.action} ${s.selector}`);
      await el.waitFor({state:'visible'});
      if(action(s)) {
        // 记录下次操作之前各项预期是否已经满足，排除无效点击后仍然为真的断言。
        for(let j=i+1;j<config.steps.length&&!action(config.steps[j]);j++) {
          const check=config.steps[j];
          if(check.action.startsWith('assert_') && check.action!=='assert_changed')
            baseline.set(j, await satisfied(find(check),check));
        }
        if(s.action==='press')await el.press(s.key);
        else if(mobile)await el.tap(position);
        else await el.click(position);
        result.interactions++;
      } else if(s.action==='snapshot') {
        snapshots.set(s.selector,{image:await el.screenshot(),at:result.interactions});
      } else {
        let changed=false;
        if(s.action==='assert_changed') {
          const before=snapshots.get(s.selector);
          verify(before && !before.image.equals(await el.screenshot()),'缺少同一元素的快照或画面未变');
          changed=before.at<result.interactions;
        } else {
          const deadline=Date.now()+1600;
          while(!await satisfied(el,s)) {
            verify(Date.now()<deadline,s.action==='assert_canvas'?'画布未绘制或为单色':'状态不符合预期');
            await page.waitForTimeout(75);
          }
          changed=baseline.get(i)===false;
        }
        result.checks.push({action:s.action,step:i+1,after:result.interactions,changed});
      }
      await frames(page);
      if(faults.size)break;
    }
    await page.waitForTimeout(250);
    await frames(page);
    verify(page.url().split('#')[0]===entry,'页面离开了授权入口');
    const changes = result.checks.filter(c=>c.changed).length;
    if(result.interactions)console.log(`操作后从不满足变为满足的断言：${changes} 项`);
    if(!faults.size)result.passed=true;
  } finally {
    if(browser)await browser.close();
  }
}
run().catch(e=>fail(e.message)).finally(()=>{
  if(faults.size)result.passed=false;
  for(const issue of faults)console.error('ERROR '+issue);
  console.log(`网页自检${result.passed?'通过':'失败'} · 操作 ${result.interactions} 次 · 断言 ${result.checks.length} 项`);
  fs.writeFileSync('receipt.json',JSON.stringify(result));
  process.exitCode=result.passed?0:1;
});
