"""房间专属视口。WebView 顶层观察外壳，跨源子页只提交 iframe 内的 CSS 坐标。"""
import ctypes
from ctypes import wintypes
import json
import math
import secrets
import time


# 只在当前房间激活期间注册。父页不接收子页指令，不读取跨源文档。
_OBSERVER = r'''(() => {
  window.__oitRoomStop?.();
  const origin = __ORIGIN__, epoch = __EPOCH__;
  let previous='', last=0, timer, raf, target;
  const stop = () => {
    clearInterval(timer); cancelAnimationFrame(raf); observer.disconnect();
    removeEventListener('resize', schedule); removeEventListener('scroll',schedule,true); window.__oitRoomStop=null;
    target?.postMessage({type:'oit_room_stop',epoch},origin);
  };
  function send() {
    raf=0;
    const frame=Array.from(document.querySelectorAll('iframe.page-frame.active')).find(f=>new URL(f.src).origin===origin);
    if(!frame) { previous=''; return; }
    const r=frame.getBoundingClientRect(), now=performance.now();
    const info={type:'oit_room_bounds', epoch, left:r.left, top:r.top, w:r.width, h:r.height,
      dpr:devicePixelRatio, blocked:document.hidden || !!document.querySelector('.modal-backdrop.open,.sleep-cover.open,dialog[open]'),
      inset:document.getElementById('navRestore')?.getBoundingClientRect().right||0};
    const key=JSON.stringify(info);
    if(previous!==key || now-last>700 || target!==frame.contentWindow){
      previous=key; last=now; target=frame.contentWindow;
      target.postMessage(info,origin);
    }
  }
  function schedule(){if(!raf)raf=requestAnimationFrame(send);}
  const observer=new MutationObserver(schedule);
  observer.observe(document.body,{subtree:true,attributes:true,attributeFilter:['class','style','data-nav'],childList:true});
  window.__oitRoomStop=stop; addEventListener('resize',schedule);
  addEventListener('scroll',schedule,true);
  timer=setInterval(send,100); send();
})()'''


def _script(root, source):
    ptr = getattr(root, '_wv_ptr', 0)
    if ptr and not getattr(root, '_closed', False):
        from .webview2_host import _vcall
        run = _vcall(ptr, 29, ctypes.c_long, wintypes.LPCWSTR, ctypes.c_void_p)
        return run(ptr, source, None) >= 0
    return False


def pixels(body):
    values = [body.get(k) for k in ('x', 'y', 'right', 'bottom', 'dpr')]
    if any(type(v) not in (int, float) or not 0 <= v <= 65536 or not math.isfinite(v) for v in values):
        raise ValueError('房间坐标无效')
    x, y, right, bottom, scale = values
    if not .25 <= scale <= 8:
        raise ValueError('缩放无效')
    x, y = math.ceil(x*scale), math.ceil(y*scale)
    return x, y, math.floor(right*scale)-x, math.floor(bottom*scale)-y


class RoomView:
    def __init__(self, page):
        self.page = page
        self.manager = self.timer = None
        self.epoch = ''
        self.last = self.serial = 0
        self.registered = False

    def _inject(self):
        origin = self.page._web_server.url.split('/?', 1)[0]
        _script(self.page.master, _OBSERVER.replace('__ORIGIN__', json.dumps(origin)).replace('__EPOCH__', json.dumps(self.epoch)))

    def show(self):
        if self.epoch:
            return
        # 设置页切换场景后会重新进入房间。标准小屋不注入轮询，也不发送视口请求。
        try:
            import mc_runtime
            self.manager = mc_runtime.manager(self.page.data_dir)
            if self.manager.status()['renderer'] != 'minecraft':
                return
        except Exception:
            return
        self._renew()
        self.timer = self.page.after(1000, self._watch)

    def _renew(self):
        # iframe 被重建时 JS 序号从头开始，必须同时更新页面代号并拒收旧回调。
        self.epoch = secrets.token_hex(12)
        self.serial = 0
        self.last = time.monotonic()
        try:
            self._inject()
        except Exception:
            pass

    def _watch(self):
        if not self.epoch or self.page._destroyed:
            return
        if time.monotonic()-self.last > 2.5:
            self._detach()
            self._renew()
        self.timer = self.page.after(1000, self._watch)

    def _detach(self):
        if self.manager and self.registered:
            try:
                self.manager.detach_view(seq=time.monotonic_ns())
                self.registered = False
            except Exception:
                pass

    def hide(self):
        if not self.epoch:
            return
        self.epoch = ''
        self._detach()
        self.page.after_cancel(self.timer)
        self.timer = None
        try:
            _script(self.page.master, 'window.__oitRoomStop?.()')
        except Exception:
            pass

    def update(self, body):
        seq = body.get('seq')
        if (not self.epoch or body.get('epoch') != self.epoch or not self.page._visible or
                type(seq) is not int or seq <= self.serial):
            return {'ok':False}
        self.serial, self.last = seq, time.monotonic()
        try:
            if self.manager is None:
                import mc_runtime
                self.manager = mc_runtime.manager(self.page.data_dir)
            status = self.manager.status()
            enabled = status.get('renderer') == 'minecraft'
            if enabled and not body.get('classic'):
                x, y, width, height = pixels(body)
                hwnd = self.page.winfo_id()
                dpi = ctypes.windll.user32.GetDpiForWindow(wintypes.HWND(hwnd))
                visible = bool(status.get('world_ready') and body.get('visible') is True and width >= 64 and height >= 64)
                self.registered = True
                self.manager.set_viewport(parent_hwnd=hwnd, x=x, y=y, width=max(0,width), height=max(0,height),
                                          dpi=dpi, visible=visible, seq=time.monotonic_ns())
            else:
                self._detach()
            return dict(ok=True, enabled=enabled, ready=bool(enabled and status.get('world_ready')),
                        message=str(status.get('message') or status.get('state') or '')[:160])
        except Exception:
            self._detach()
            return dict(ok=True, enabled=False, ready=False)


ROOM_MC_JS = r'''
(() => {
  const stage=document.getElementById('sceneStage'), toggle=document.getElementById('mcToggle');
  let frame=null, seq=0, accepted=0, classic=false, raf=0, active=false, suspended=false;
  function change(on){
    if(active===on)return;
    active=on;
    if(on){roomControls.stop(); if(snapPanelOpen)setSnapPanel(false);}
    stage.inert=on;
    document.body.classList.toggle('mc-active',on);
    schedule();
  }
  async function sync(leaving=false){
    if(raf){cancelAnimationFrame(raf); raf=0;}
    if(!frame || (suspended && !leaving))return;
    const r=stage.getBoundingClientRect(), current=++seq;
    // 恢复后也不能应用离页前尚未返回的响应。
    if(leaving)accepted=current;
    const blocked=document.hidden || frame.blocked || leaving || Math.abs(frame.w-innerWidth)>1 || Math.abs(frame.h-innerHeight)>1 ||
      frame.dpr!==devicePixelRatio || document.querySelector('.modal-mask.open,.menu.open,.hdr-popover.open,.toast-wrap:not(:empty),dialog[open]');
    const payload={type:'mc_viewport',seq:current,epoch:frame.epoch,classic,visible:active&&!blocked,
      x:Math.max(frame.inset,frame.left+Math.max(0,r.left)),y:frame.top+Math.max(0,r.top),
      right:frame.left+Math.min(innerWidth,r.right),bottom:frame.top+Math.min(innerHeight,r.bottom),dpr:devicePixelRatio};
    try{
      const res=await fetch(apiUrl('/api/action'),{method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify(payload),keepalive:leaving});
      const reply=await res.json();
      if(leaving || suspended || document.hidden || !reply.ok || current<=accepted || frame?.epoch!==payload.epoch)return;
      accepted=current;
      toggle.hidden=!reply.enabled;
      toggle.title=reply.message||'';
      change(reply.ready&&!classic);
      toggle.textContent=active?'切回原场景':classic?'返回游戏':(reply.message||'游戏准备中');
    }catch(_){if(!leaving && !suspended && !document.hidden && current===seq && frame?.epoch===payload.epoch)change(false);}
  }
  function schedule(){if(frame&&!suspended&&!document.hidden&&!raf)raf=requestAnimationFrame(()=>sync());}
  toggle.onclick=()=>{classic=!classic;change(false);schedule();};
  document.getElementById('mcView').onclick=e=>openMenu(e.clientX,e.clientY,[
    {label:'游戏视角 · 在游戏中按 F5 切换',disabled:true},
    {label:'返回标准小屋',onClick:()=>toggle.click()}]);
  document.getElementById('mcLight').onclick=e=>{if(STATE)openLampMenu(e,null);};
  addEventListener('scroll',schedule,true);
  addEventListener('message',e=>{
    if(e.source!==parent || parent===window)return;
    if(e.data?.type==='oit_room_stop' && frame?.epoch===e.data.epoch){
      frame=null; classic=false; toggle.hidden=true; change(false); return;
    }
    if(e.data?.type!=='oit_room_bounds')return;
    if(frame && frame.epoch!==e.data.epoch){classic=false;change(false);}
    frame=e.data; schedule();
  });
  const observe=new MutationObserver(schedule);
  for(const n of document.querySelectorAll('body,.modal-mask,.menu,.hdr-popover,.toast-wrap,.snap-panel'))
    observe.observe(n,{attributes:true,attributeFilter:['class'],childList:true});
  new ResizeObserver(schedule).observe(stage);
  addEventListener('resize',schedule);
  document.addEventListener('visibilitychange',()=>{if(!suspended)sync(document.hidden);});
  addEventListener('pagehide',()=>{suspended=true; sync(true);});
  addEventListener('pageshow',()=>{suspended=false; schedule();});
})();
'''
