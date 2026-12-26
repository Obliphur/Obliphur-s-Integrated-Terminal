# -*- coding: utf-8 -*-
"""页面宿主：WebView2 直接使用业务模型；仅在缺少运行时或初始化失败时创建 Tk 页面。"""

from __future__ import annotations

import json
import urllib.parse
from typing import Any, Callable

import config
from config import COLORS
from i18n import tr
from .contract_logic import palette as contract_palette
from .ui_perf import measure
from .webview2_host import LocalWebServer, WebHostBase, call_on_ui


def _blend_hex(fg: str, bg: str, ratio: float = 0.45) -> str:
    try:
        a = fg.lstrip("#")
        b = bg.lstrip("#")
        if len(a) == 6 and len(b) == 6:
            r = int(int(a[0:2], 16) * (1 - ratio) + int(b[0:2], 16) * ratio)
            g = int(int(a[2:4], 16) * (1 - ratio) + int(b[2:4], 16) * ratio)
            bl = int(int(a[4:6], 16) * (1 - ratio) + int(b[4:6], 16) * ratio)
            return f"#{r:02x}{g:02x}{bl:02x}"
    except Exception:
        pass
    return fg


class WebPageAdapter(WebHostBase):
    """纯网页页面适配器（零 Tkinter，供统一 WebView2 外壳直接挂载 URL）。"""

    def __init__(self, master, builder: Callable, title="", *, model=None, renderer=None, page_key: str = ""):
        super().__init__(master)
        object.__setattr__(self, "_web_adapter_ready", False)
        self._page_key = str(page_key or "")
        self._visible = False
        self._title = title
        self._builder = builder
        self._renderer = renderer
        self._delegate = None
        self._notify_job = None
        self._web_server: LocalWebServer | None = None
        self._revision = 0
        self._delegate = (model or builder)(self)
        if hasattr(self._delegate, "set_web_mode"):
            self._delegate.set_web_mode(True)
        if hasattr(self._delegate, "notify_changed"):
            self._delegate.notify_changed = self.notify_changed
        self._build_webview()
        object.__setattr__(self, "_web_adapter_ready", True)

    def __getattr__(self, name):
        delegate = self.__dict__.get("_delegate")
        if delegate is not None:
            return getattr(delegate, name)
        raise AttributeError(name)

    def __setattr__(self, name, value):
        if name.startswith("_") or not self.__dict__.get("_web_adapter_ready"):
            object.__setattr__(self, name, value)
            return
        delegate = self.__dict__.get("_delegate")
        if delegate is not None and hasattr(delegate, name):
            setattr(delegate, name, value)
        else:
            object.__setattr__(self, name, value)

    def _colors(self):
        return config.web_theme_payload(getattr(self, "_page_key", None) or None)

    def _build_webview(self):
        html = model_html(self._renderer)
        self._web_server = LocalWebServer(
            html_provider=lambda tok: html.replace("__TOKEN__", json.dumps(tok)).replace("__TOKEN_RAW__", urllib.parse.quote(tok)),
            get_state=lambda: self._call_on_ui(self._build_state),
            handle_action=lambda body: self._call_on_ui(lambda: self._handle_action(body), on_late_done=self._notify),
            thread_name="oit-page-web",
        )

    def apply_theme(self):
        self._notify()

    def show(self):
        self._visible = True
        show = getattr(self._delegate, "show", None) or getattr(self._delegate, "refresh", None)
        if show:
            show()
        if self._web_server is not None:
            self._web_server.start()
        self._notify()

    def hide(self):
        self._visible = False
        if hasattr(self._delegate, "hide"):
            self._delegate.hide()

    def refresh(self, *args, **kwargs):
        result = self._delegate.refresh(*args, **kwargs)
        self._notify()
        return result

    def notify_changed(self):
        self._notify()

    def _notify(self):
        if self._web_server is None or self._destroyed:
            return
        if self._notify_job is not None:
            return
        try:
            self._notify_job = self.after(50, self._flush_notify)
        except Exception:
            self._notify_job = None

    def _flush_notify(self):
        self._notify_job = None
        if self._web_server is not None and not self._destroyed:
            self._web_server.notify("update")

    def _call_on_ui(self, fn, on_late_done=None):
        return call_on_ui(self, self, fn, on_late_done=on_late_done)

    def _build_state(self):
        with measure(f"web.model.{type(self._delegate).__name__}"):
            self._revision += 1
            return {"model": self._delegate.web_model(), "colors": self._colors(),
                    "theme": config.page_theme_name(getattr(self, "_page_key", None) or None),
                    "pixel": bool(config.page_theme_colors(getattr(self, "_page_key", None) or None)["pixel"]),
                    "revision": self._revision, "profile": config.dev_mode_enabled(),
                    "font_size": max(12, round(15 * float(config.UI_SCALE or 1)))}

    def _handle_action(self, body):
        if not isinstance(body, dict) or self._destroyed:
            return {"ok": False, "error": "inactive"}
        accepted = self._delegate.web_action(body)
        if self._destroyed:
            return {"ok": bool(accepted)}
        return {"ok": bool(accepted), "state": self._build_state()}

    def destroy(self):
        if self._destroyed:
            return
        self._destroyed = True
        if self._notify_job:
            try:
                self.after_cancel(self._notify_job)
            except Exception:
                pass
            self._notify_job = None
        if hasattr(self._delegate, "destroy"):
            try:
                self._delegate.destroy()
            except Exception:
                pass
        if self._web_server is not None:
            self._web_server.stop()
        super().destroy()

    def _on_destroy(self, _event=None):
        self.destroy()


class ContractWebPageAdapter(WebPageAdapter):
    """合约专用网页：保留起源 / 都市之意两套词条板视觉和交互。"""

    def _build_webview(self):
        self._web_server = LocalWebServer(
            html_provider=lambda tok: _CONTRACT_HTML.replace("__TOKEN__", json.dumps(tok)).replace("__TOKEN_RAW__", urllib.parse.quote(tok)),
            get_state=lambda: self._call_on_ui(self._build_state),
            handle_action=lambda body: self._call_on_ui(lambda: self._handle_action(body), on_late_done=self._notify),
            thread_name="oit-contract-web",
        )

    def _build_state(self):
        return self._delegate.web_model()


class WebSidebar:
    """侧边栏导航状态模型（零 Tkinter，供统一外壳读取）。"""

    def __init__(self, master, labels: dict[str, str], order_get: Callable[[], list[str]],
                 current_get: Callable[[], str], on_select: Callable[[str], None],
                 on_reorder: Callable[[str, str | None], Any] | None = None, on_fallback=None):
        self.master = master
        self.labels = dict(labels)
        self._windows = {}
        self.on_fallback = on_fallback
        self.order_get = order_get
        self.current_get = current_get
        self.on_select = on_select
        self.on_reorder = on_reorder
        self._nav_revision = 0
        self._destroyed = False
        self._visible = True
        self._server = None
        self._nav_job = None
        self._use_webview = True
        self._on_change: Callable[[], None] | None = None

    @property
    def enabled(self):
        return True

    def start(self):
        self.notify()

    def show(self):
        self._visible = True
        self.notify()

    def hide(self):
        self._visible = False

    def set_windows(self, windows):
        self._windows = {str(window): (window, title) for window, title in windows}
        self.notify()

    def badge(self, key, label):
        if self.labels.get(key) != label:
            self.labels[key] = label
            self.notify()

    def notify(self):
        if callable(self._on_change) and not self._destroyed:
            self._on_change()

    def apply_theme(self):
        self.notify()

    def destroy(self):
        self._destroyed = True


from themes.serene_web import CSS as SERENE_CSS

_SIDEBAR_HTML = r'''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><style>
@font-face{font-family:"OITUnifont";src:url("/fonts/unifont.ttf?token=__TOKEN_RAW__") format("truetype");font-display:swap}
:root{--side-bg:#f8f9fa;--side-text:#1e293b;--side-dim:#64748b;--side-active-bg:#2563eb;--side-active-fg:#ffffff;--side-hover:#e2e8f0;--side-divider:#64748b;--side-accent:#2563eb;--nav-size:13px}
*{box-sizing:border-box}
html,body{margin:0;width:100%;height:100%;overflow-x:hidden;overflow-y:auto;background:var(--side-bg);color:var(--side-text);font:var(--nav-size) "Microsoft YaHei UI","Segoe UI",system-ui,sans-serif;user-select:none}
html[data-pixel="1"],html[data-pixel="1"] body,html[data-pixel="1"] button{font-family:"OITUnifont","Unifont",monospace!important;-webkit-font-smoothing:none;font-smooth:never}
body.is-dragging,body.is-dragging *{cursor:move !important}
.nav{position:relative;min-height:100%;padding:14px 0 10px 0;display:flex;flex-direction:column;gap:2px}
.item{width:100%;border:0;border-radius:0;background:transparent;color:var(--side-text);padding:11px 14px;text-align:left;cursor:pointer;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font:inherit;line-height:1.25;transition:background-color .1s ease,color .1s ease;touch-action:none}
.item:hover{background:var(--side-hover)}
.item.dim{color:var(--side-dim)}
.item.active,.item.dim.active,.item.active:hover{background:transparent;color:var(--side-active-fg);font-weight:600}
.item{position:relative;z-index:1}
.nav-mark{position:absolute;inset:0 0 auto;pointer-events:none;background:var(--side-active-bg)}
html[data-oit-motion] .nav-mark.ready{transition:transform 155ms cubic-bezier(.2,.8,.2,1)}
html:not([data-oit-motion]) .item{transition:none}
.divider-wrap{width:100%;height:12px;display:flex;align-items:center;padding:0 10px;cursor:ns-resize;touch-action:none}
.divider{width:100%;height:2px;background:var(--side-divider);pointer-events:none}
.min-windows{margin-top:auto;padding:16px 8px 0}
.min-windows>div{display:flex;gap:4px;margin-top:5px}
.min-windows button{background:var(--side-hover);color:var(--side-text);border:0;border-radius:4px;font:inherit;cursor:pointer;padding:6px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.min-windows button:first-child{flex:1;min-width:0;text-align:left}
.nav-entry.dragging{opacity:.6;outline:1px solid var(--side-accent)}
.drop-indicator{position:absolute;left:2px;right:2px;height:2px;background:var(--side-accent);pointer-events:none;display:none;z-index:10}
</style></head><body><div class="nav" id="nav"></div><script>
const TOKEN=__TOKEN__;const $=id=>document.getElementById(id);
let drag=null,pendingState=null;
function css(c,sz){for(const[k,v]of Object.entries(c||{})){if(v)document.documentElement.style.setProperty('--'+k.replaceAll('_','-'),v)}if(sz)document.documentElement.style.setProperty('--nav-size',sz+'px')}
async function postAction(payload){try{const r=await fetch('/api/action?token='+encodeURIComponent(TOKEN),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});const j=await r.json();if(j&&j.state){pendingState=null;render(j.state)}else if(pendingState){const s=pendingState;pendingState=null;render(s)}}catch(e){if(pendingState){const s=pendingState;pendingState=null;render(s)}}}
let selecting=false,queuedKey=null,navRevision=0,layoutSig='';
function highlight(key){
  const mark=$('navMark');
  if(!mark)return;
  let active=null;
  for(const b of $('nav').querySelectorAll('button.item')){
    const selected=b.dataset.key===key;
    b.classList.toggle('active',selected);
    if(selected){active=b;b.setAttribute('aria-current','page')}else b.removeAttribute('aria-current');
  }
  mark.hidden=!active;
  if(active){
    mark.style.height=active.offsetHeight+'px';
    mark.style.transform='translateY('+active.offsetTop+'px)';
    if(!mark.classList.contains('ready'))requestAnimationFrame(()=>mark.classList.add('ready'));
  }
}
async function selectPage(key){
  queuedKey=key;
  highlight(key);
  if(selecting)return;
  selecting=true;
  try{
    while(queuedKey!==null){
      const target=queuedKey;queuedKey=null;
      await postAction({type:'select',key:target});
    }
  }finally{
    selecting=false;
    if(pendingState){const s=pendingState;pendingState=null;render(s)}else load();
  }
}
function reorderItem(key,before){return postAction({type:'reorder',key,before})}
function cleanupDrag(){if(!drag)return;drag.el.classList.remove('dragging');document.body.classList.remove('is-dragging');const ind=$('dropIndicator');if(ind)ind.style.display='none';try{if(drag.el.hasPointerCapture&&drag.el.hasPointerCapture(drag.pointerId))drag.el.releasePointerCapture(drag.pointerId)}catch(e){}drag=null}
function attachDrag(el,key){
  el.addEventListener('pointerdown',e=>{
    if(e.button!==0)return;
    drag={key,el,pointerId:e.pointerId,startY:e.clientY,dragging:false,before:null};
    try{el.setPointerCapture(e.pointerId)}catch(err){}
  });
  el.addEventListener('pointermove',e=>{
    if(!drag||e.pointerId!==drag.pointerId)return;
    if(!drag.dragging&&Math.abs(e.clientY-drag.startY)>=6){
      drag.dragging=true;
      drag.el.classList.add('dragging');
      document.body.classList.add('is-dragging');
    }
    if(!drag.dragging)return;
    const n=$('nav');
    const entries=[...n.querySelectorAll('.nav-entry')].filter(node=>node!==drag.el);
    let before=null,beforeNode=null;
    for(const node of entries){
      const rect=node.getBoundingClientRect();
      if(e.clientY<rect.top+rect.height/2){before=node.dataset.key;beforeNode=node;break}
    }
    drag.before=before;
    const ind=$('dropIndicator');
    if(ind){
      let y=0;
      if(beforeNode){y=beforeNode.offsetTop}
      else if(entries.length){const last=entries[entries.length-1];y=last.offsetTop+last.offsetHeight}
      ind.style.top=y+'px';
      ind.style.display='block';
    }
  });
  el.addEventListener('pointerup',e=>{
    if(!drag||e.pointerId!==drag.pointerId)return;
    const d=drag;
    cleanupDrag();
    if(!d.dragging){
      if(d.key!=='__divider__')selectPage(d.key);
      else if(pendingState){const s=pendingState;pendingState=null;render(s)}
      return;
    }
    reorderItem(d.key,d.before);
  });
  el.addEventListener('pointercancel',e=>{
    if(!drag||e.pointerId!==drag.pointerId)return;
    cleanupDrag();
    if(pendingState){const s=pendingState;pendingState=null;render(s)}
  });
}
function makeDivider(){
  const w=document.createElement('div');
  w.className='divider-wrap nav-entry';
  w.dataset.key='__divider__';
  const d=document.createElement('div');
  d.className='divider';
  w.appendChild(d);
  attachDrag(w,'__divider__');
  return w;
}
function render(s){
  if(!s)return;
  if(s.revision<navRevision)return;
  navRevision=s.revision;
  if(drag||selecting){pendingState=s;return}
  css(s.colors,s.font_size);
  document.documentElement.dataset.pixel=s.pixel?'1':'0';
  const n=$('nav');
  const items=s.items||[];
  const sig=JSON.stringify([items.map(x=>x.key),s.divider_at,s.windows]);
  if(sig===layoutSig){
    n.querySelectorAll('button.item').forEach((b,i)=>{
      if(b.textContent!==items[i].label)b.textContent=items[i].label;
      b.classList.toggle('dim',!!items[i].dim);
    });
    highlight(s.current);return;
  }
  layoutSig=sig;
  const mark=document.createElement('div');mark.id='navMark';mark.className='nav-mark';
  n.replaceChildren(mark);
  const divAt=Math.max(0,Math.min(Number.isFinite(s.divider_at)?s.divider_at:items.length,items.length));
  for(let i=0;i<=items.length;i++){
    if(i===divAt)n.appendChild(makeDivider());
    if(i===items.length)break;
    const x=items[i];
    const b=document.createElement('button');
    b.type='button';
    b.className='item nav-entry'+(x.dim?' dim':'')+(x.key===s.current?' active':'');
    b.dataset.key=x.key;
    b.textContent=x.label;
    b.onclick=e=>{if(e.detail===0)selectPage(x.key)};
    attachDrag(b,x.key);
    n.appendChild(b);
  }
  const ind=document.createElement('div');
  ind.id='dropIndicator';
  ind.className='drop-indicator';
  n.appendChild(ind);
  if(s.windows?.length){
    const dock=document.createElement('div');dock.className='min-windows';n.append(dock);
    for(const [key,title] of s.windows){
      const row=document.createElement('div');dock.append(row);
      for(const [type,text] of [['restore',title],['close','×']]){
        const b=document.createElement('button');b.textContent=text;b.title=type==='close'?'关闭':title;
        b.onclick=()=>postAction({key,type});row.append(b);
      }
    }
  }
  highlight(s.current);
}
async function load(){try{const r=await fetch('/api/state?token='+encodeURIComponent(TOKEN));const j=await r.json();render(j.state)}catch(e){}}
const es=new EventSource('/api/events?token='+encodeURIComponent(TOKEN));window.oitMotion?.bind(es);es.addEventListener('update',load);load();
</script></body></html>'''


def model_html(renderer):
    if renderer is None:
        return _GENERIC_HTML
    return (_GENERIC_HTML.replace("</style>", renderer.CSS + "\n</style>", 1)
            .replace("/*__VIEW__*/", renderer.JS, 1))


_GENERIC_HTML = r'''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>OIT</title><style>
@font-face{font-family:"OITUnifont";src:url("/fonts/unifont.ttf?token=__TOKEN_RAW__") format("truetype");font-display:swap}
:root{--bg:#ffffff;--bg-card:#f8f9fa;--border:#e2e8f0;--text:#1e293b;--text-dim:#64748b;--accent:#2563eb;--accent-hover:#1d4ed8;--accent-fill:#2563eb;--on-accent-fill:#ffffff;--danger:#dc2626;--warn:#d97706;--success:#16a34a;--danger-bg:#fef2f2}
*{box-sizing:border-box}
html,body{margin:0;width:100%;height:100%;overflow:hidden;background:var(--bg);color:var(--text);font:14.5px/1.55 "Inter","Microsoft YaHei UI","Segoe UI",system-ui,sans-serif;-webkit-font-smoothing:antialiased}
html[data-pixel="1"],html[data-pixel="1"] body,html[data-pixel="1"] button,html[data-pixel="1"] input,html[data-pixel="1"] select,html[data-pixel="1"] textarea{font-family:"OITUnifont","Unifont",monospace!important;-webkit-font-smoothing:none;font-smooth:never}
button,input,select{font:inherit}
button{border:1px solid var(--border);background:var(--bg-card);color:var(--text);border-radius:8px;padding:7px 14px;cursor:pointer;line-height:1.35;transition:background .15s ease,border-color .15s ease,color .15s ease,filter .15s ease,opacity .15s ease}
button:hover:not(:disabled){border-color:color-mix(in srgb,var(--accent) 55%,var(--border));background:color-mix(in srgb,var(--accent) 6%,var(--bg-card))}
button:focus-visible{outline:2px solid color-mix(in srgb,var(--accent) 45%,transparent);outline-offset:2px}
button:disabled{opacity:.42;cursor:not-allowed}
button.accent{background:var(--accent-fill);color:var(--on-accent-fill);border-color:var(--accent-fill);font-weight:600}
button.accent:hover:not(:disabled){background:var(--accent-hover);border-color:var(--accent-hover)}
button.danger{background:var(--danger);color:#ffffff;border-color:var(--danger);font-weight:600}
button.danger:hover:not(:disabled){filter:brightness(1.06)}
input,select{background:var(--bg);color:var(--text);border:1px solid var(--border);border-radius:8px;padding:7px 12px;outline:0;transition:border-color .15s ease,box-shadow .15s ease}
input:focus,select:focus{border-color:var(--accent);box-shadow:0 0 0 3px color-mix(in srgb,var(--accent) 16%,transparent)}
.app{height:100%;display:flex;flex-direction:column;padding:22px clamp(20px,3vw,32px) 18px}
.body{flex:1;min-height:0;overflow:auto;padding:2px 4px 20px;scrollbar-gutter:stable}
.col{display:flex;flex-direction:column;gap:10px}
.row{display:flex;flex-direction:row;align-items:center;gap:10px;flex-wrap:wrap}
.grid{display:grid;gap:10px;align-items:stretch}
.card{border:1px solid var(--border);background:var(--bg-card);border-radius:12px;padding:16px 18px;margin:4px 0;box-shadow:0 1px 2px rgba(0,0,0,.03)}
.sep{height:1px;background:var(--border);margin:10px 0;width:100%;opacity:.8}
.label{white-space:pre-wrap;line-height:1.55}
.control{display:inline-flex;align-items:center;gap:8px}
.check{display:inline-flex;align-items:center;gap:8px;border:1px solid var(--border);background:var(--bg);color:var(--text);padding:6px 12px;border-radius:8px;cursor:pointer;transition:border-color .15s ease,background .15s ease,color .15s ease}
.check:hover{border-color:color-mix(in srgb,var(--accent) 50%,var(--border))}
.check.on{border-color:var(--accent-fill);background:var(--accent-fill);color:var(--on-accent-fill);font-weight:600}
.pbar{width:100%;height:8px;background:color-mix(in srgb,var(--border) 65%,var(--bg));border-radius:999px;overflow:hidden;margin:8px 0}
.pbar-fill{height:100%;background:var(--accent-fill);border-radius:999px;transition:width .25s ease}
.svg-wrap{display:block;max-width:100%}
.rows{display:flex;flex-direction:column;border:1px solid var(--border);border-radius:12px;overflow:hidden;background:var(--bg-card)}
.trow{padding:10px 14px;border-bottom:1px solid var(--border);background:var(--bg-card);line-height:1.5}
.trow:last-child{border-bottom:0}
.month-head{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin:0 0 18px;padding-bottom:14px;border-bottom:1px solid var(--border)}
.month-head strong{font-size:22px;font-weight:750;letter-spacing:-.015em;margin-right:auto}
.month-head span{font-size:13.5px;font-variant-numeric:tabular-nums;margin-right:6px;padding:4px 12px;border-radius:999px;border:1px solid var(--border);background:var(--bg-card);color:var(--text-dim)}
.month-head button{padding:6px 13px;font-size:13px;border-radius:999px;background:color-mix(in srgb,var(--bg-card) 85%,var(--bg))}
.month-head button[aria-pressed=true]{background:var(--accent-fill);border-color:var(--accent-fill);color:var(--on-accent-fill);font-weight:600;opacity:1}
.month-grid{display:grid;grid-template-columns:repeat(7,minmax(48px,1fr));gap:8px;text-align:center}
.month-grid>div{display:grid;place-content:center;min-height:clamp(60px,11.5vh,104px);border-radius:12px;border:1px solid transparent;white-space:pre-line;line-height:1.6;font-size:14px;font-variant-numeric:tabular-nums;transition:border-color .15s ease,background .15s ease}
.month-grid>div:not(:empty){background:var(--bg-card);border-color:var(--border);box-shadow:0 1px 2px rgba(0,0,0,.025)}
.month-grid>div:not(:empty):hover{border-color:color-mix(in srgb,var(--accent) 45%,var(--border))}
.month-grid>div.today:not(:empty){background:var(--accent-fill);border-color:var(--accent-fill);color:var(--on-accent-fill);font-weight:650;box-shadow:0 0 0 2px color-mix(in srgb,var(--accent) 28%,transparent)}
.month-grid>span{padding:8px 6px;font-size:12.5px;font-weight:600;letter-spacing:.03em;color:var(--text-dim)}
''' + SERENE_CSS + r'''
html[data-theme-name^="serene"] .app { padding:var(--sp-6) clamp(20px,3vw,32px) var(--sp-5); }
html[data-theme-name^="serene"] .col, html[data-theme-name^="serene"] .row, html[data-theme-name^="serene"] .grid { gap:var(--sp-3); }
html[data-theme-name^="serene"] .card { padding:var(--sp-4) var(--sp-5); margin:var(--sp-1) 0; }
html[data-theme-name^="serene"] .card .card { padding:var(--sp-3) var(--sp-4); }
html[data-theme-name^="serene"] .sep { background:var(--hairline); margin:var(--sp-3) 0; }
html[data-theme-name^="serene"] .check { border-radius:var(--r-sm); border-color:var(--hairline); background:var(--bg-card); padding:6px var(--sp-3); }
html[data-theme-name^="serene"] .check.on { background:var(--wash-strong); border-color:var(--edge); color:var(--accent); font-weight:600; }
html[data-theme-name^="serene"] .pbar { height:6px; border-radius:var(--r-pill); }
html[data-theme-name^="serene"] .pbar-fill { border-radius:var(--r-pill); }
html[data-theme-name^="serene"] .rows { box-shadow:none; }
html[data-theme-name^="serene"] .trow { border-bottom-color:var(--hairline); padding:var(--sp-3) var(--sp-4); }
html[data-theme-name^="serene"] .net-panel progress { height:6px; border-radius:var(--r-pill); }
html[data-theme-name^="serene"] .net-clock { letter-spacing:-.025em; font-weight:600; }
html[data-theme-name^="serene"] .st-shell .card { box-shadow:none; }
html[data-theme-name^="serene"] .st-line:focus-within { background:var(--wash-soft); }
html[data-theme-name^="serene"] .today { font-variant-numeric:tabular-nums; }
</style></head><body><div class="app"><div id="body" class="body"></div></div><script>
const TOKEN=__TOKEN__;const $=id=>document.getElementById(id);const SVG_NS='http://www.w3.org/2000/svg';
function colors(c){if(!c)return;for(const [k,v] of Object.entries(c)){if(v)document.documentElement.style.setProperty('--'+k.replaceAll('_','-'),v)}}
let actions=Promise.resolve();
function action(id,type='invoke',value=''){
  const body=JSON.stringify({id,type,value});
  actions=actions.then(async()=>{
    const r=await fetch('/api/action?token='+encodeURIComponent(TOKEN),{method:'POST',headers:{'Content-Type':'application/json'},body});
    const j=await r.json();if(j.state)render(j.state);return j;
  }).catch(err=>{console.error(err);return {ok:false}});
  return actions;
}
let lastRevision=0,month=null;
function renderView(m){/*__VIEW__*/}
function renderMonth(m){
  if(!month){
    const add=(parent,tag,text='')=>{const el=document.createElement(tag);el.textContent=text;parent.appendChild(el);return el};
    const head=add($('body'),'div');head.className='month-head';
    const title=add(head,'strong'),total=add(head,'span'),buttons={};
    for(const [key,text] of Object.entries({...m.kinds,prev:'‹ 上月',current:'本月 ›'})){
      const b=buttons[key]=add(head,'button',text);
      b.onclick=()=>action(key);
    }
    const grid=add($('body'),'div');grid.className='month-grid';
    m.days.forEach(d=>add(grid,'span',d));
    month={title,total,buttons,cells:m.cells.map(()=>add(grid,'div'))};
  }
  month.title.textContent=m.title;month.total.textContent=m.total;
  for(const [k,b] of Object.entries(month.buttons)){
    b.disabled=k==='prev'?m.previous:k==='current'?!m.previous:k===m.kind;
    if(k in m.kinds)b.setAttribute('aria-pressed',String(k===m.kind));
  }
  m.cells.forEach((v,i)=>{
    const cell=month.cells[i];
    if(cell.textContent!==v)cell.textContent=v;
    cell.classList.toggle('today',m.today>0&&parseInt(v,10)===m.today);
  });
}
function render(s){
  if(!s?.model||s.revision<=lastRevision)return;
  const start=performance.now();
  colors(s.colors);
  document.documentElement.dataset.themeName=s.theme || "";
  document.documentElement.dataset.theme=s.colors?.dark ? 'dark' : 'light';
  document.documentElement.dataset.pixel=s.pixel?'1':'0';
  if(s.font_size)document.body.style.fontSize=s.font_size+'px';
  if(s.model.view==='calendar')renderMonth(s.model);else renderView(s.model);
  lastRevision=s.revision;
  if(s.profile)console.debug('[UI] web.patch',performance.now()-start,'ms');
}
async function load(){try{const r=await fetch('/api/state?token='+encodeURIComponent(TOKEN));const j=await r.json();render(j.state)}catch(e){}}
const es=new EventSource('/api/events?token='+encodeURIComponent(TOKEN));window.oitMotion?.bind(es);es.addEventListener('update',load);load();
</script></body></html>'''


_CONTRACT_HTML = r'''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>OIT Contract</title><style>
@font-face{font-family:"OITUnifont";src:url("/fonts/unifont.ttf?token=__TOKEN_RAW__") format("truetype");font-display:swap}
:root{
  --bg:#1f2023;--text:#f2f2f2;--dim:#9a9ca1;--line:#c8202f;--tag:#c8202f;--tag-text:#ffffff;
  --board:#d6d7da;--band:#2c2d31;--band-text:#ececec;--band-dim:#9a9ca1;
  --tile:#45474d;--tile-text:#f4f4f4;--tile-rim:#6b6d73;
  --tile-on:#1d6fc4;--tile-on-text:#fff;--tile-on-rim:#9cc8ff;
  --tile-off:#bdbec1;--tile-off-text:#8e9095;--tile-off-rim:#a9aaad;
  --tile-rand:#f2b33d;--tile-rand-text:#141416;--tile-rand-rim:#ffd27a;
  --tile-ban:#7c3aed;--tile-ban-text:#fff;--tile-ban-rim:#c4a1ff;
  --sel:#141416;--sel-text:#f2f2f2;--sel-dim:#77797e;
  --bar:#26272b;--start:#9e1b28;--start-hover:#bf2433;--start-text:#fff;
  --start-off:#4a4b51;--start-off-text:#8e9095;
  --clear:#3a3b40;--clear-hover:#4a4b51;--clear-text:#ececec;
  --danger:#ff4d5a;--idle:#f2b33d;--live:#18181b;--live-rim:#c8202f;
  --hint:#2c2d31;--nav:#ececec;--nav-off:#55575c;
  --rules-rim:#3a3b40;
}
*{box-sizing:border-box}
html,body{margin:0;width:100%;height:100%;overflow:hidden;background:var(--bg);color:var(--text);font:14px/1.45 "Microsoft YaHei UI","Segoe UI",system-ui,sans-serif;-webkit-font-smoothing:antialiased}
html[data-pixel="1"],html[data-pixel="1"] body,html[data-pixel="1"] button,html[data-pixel="1"] input,html[data-pixel="1"] select,html[data-pixel="1"] textarea{font-family:"OITUnifont","Unifont",monospace!important;-webkit-font-smoothing:none;font-smooth:never}
button{font:inherit;border:1px solid var(--clear);background:var(--clear);color:var(--clear-text);padding:7px 14px;border-radius:6px;cursor:pointer;transition:background .14s ease,border-color .14s ease,filter .14s ease}
button:hover:not(:disabled){background:var(--clear-hover)}
button:disabled{opacity:.45;cursor:not-allowed}
.app{height:100%;display:flex;flex-direction:column;padding:14px 20px 12px;gap:10px;min-height:0}
.head{display:flex;align-items:center;gap:10px;min-height:36px;flex-wrap:nowrap;flex-shrink:0}
.tag{background:var(--tag,var(--line));color:var(--tag-text,#fff);padding:4px 10px;font-weight:700;font-size:12px;border-radius:4px;white-space:nowrap;flex-shrink:0}
.title{font-size:21px;font-weight:700;white-space:nowrap;flex-shrink:0}
.brand{color:var(--dim);font-weight:700;font-size:11.5px;letter-spacing:1.2px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.head-state{margin-left:auto;color:var(--danger);font-weight:700;white-space:nowrap;flex-shrink:0}
.rules{margin-left:auto;border:1px solid var(--rules-rim,var(--line));border-left:3px solid var(--line);background:var(--live);padding:7px 12px;white-space:pre-line;color:var(--dim);font-size:12px;line-height:1.45;max-width:min(440px,46%);border-radius:6px;flex-shrink:0}
.rule-title{color:var(--danger);font-weight:700}
.line{height:2px;background:var(--line);flex-shrink:0}
.live{border:1px solid var(--live-rim);border-left:4px solid var(--live-rim);background:var(--live);padding:10px 14px;display:flex;flex-wrap:wrap;gap:6px 18px;align-items:center;border-radius:8px;flex-shrink:0}
.left{font-size:24px;font-weight:700;font-variant-numeric:tabular-nums}
.viol{margin-left:auto;color:var(--danger);font-size:16px;font-weight:700;white-space:nowrap}
.live-sub{width:100%;color:var(--dim);white-space:pre-wrap;font-size:13px}
.idle{color:var(--idle);font-weight:700}
.board-wrap{flex:1;min-height:0;overflow:hidden;background:transparent;color:var(--band-text);display:flex;flex-direction:column;gap:8px;border:0;border-radius:0}
.board-fold{flex:0 0 auto;min-height:0;display:flex;flex-direction:column}
.board-fold.open{flex:1 1 auto}
.board-fold-btn{width:100%;display:flex;align-items:center;justify-content:space-between;gap:8px;text-align:left;cursor:pointer;color:var(--dim);font-size:12px;font-weight:600;padding:7px 12px;background:var(--bar);border:1px solid color-mix(in srgb,var(--line) 24%,var(--band));border-radius:8px;user-select:none;flex-shrink:0}
.board-fold-btn:hover{color:var(--text);border-color:color-mix(in srgb,var(--line) 55%,var(--band));background:color-mix(in srgb,var(--bar) 88%,var(--text))}
.board{display:flex;flex:1;min-height:0;overflow:hidden;background:var(--board);border-radius:10px;border:1px solid color-mix(in srgb,var(--line) 32%,var(--band));margin-top:6px}
.board-fold:not(.open) .board{display:none}
.band{width:108px;flex:0 0 108px;background:var(--band);display:flex;flex-direction:column;justify-content:space-between;align-items:center;padding:12px 8px;gap:8px;overflow:hidden}
.band-titles{flex:1;min-height:0;display:flex;align-items:center;justify-content:center;gap:10px;overflow:hidden}
.band-title{writing-mode:vertical-rl;transform:rotate(180deg);color:var(--band-dim);font-weight:700;font-size:13px;letter-spacing:1.4px;white-space:nowrap}
.band-sub{writing-mode:vertical-rl;transform:rotate(180deg);color:var(--band-text);font-weight:700;font-size:13px;letter-spacing:.5px;white-space:nowrap}
.nav{width:100%;display:flex;justify-content:space-between;align-items:center;color:var(--nav);padding-top:8px;border-top:1px solid color-mix(in srgb,var(--band-text) 16%,transparent);font-variant-numeric:tabular-nums;font-size:12.5px}
.nav button{background:transparent;border:0;color:var(--nav);font-size:17px;padding:2px 6px;border-radius:4px}
.nav button:hover:not(:disabled){background:color-mix(in srgb,var(--nav) 14%,transparent)}
.tiles{flex:1;min-width:0;min-height:0;overflow:auto;display:grid;gap:8px;padding:14px 16px;align-content:start;justify-content:start;scrollbar-gutter:stable}
.tile{position:relative;display:flex;align-items:center;justify-content:center;text-align:center;cursor:pointer;clip-path:polygon(25% 0%,75% 0%,100% 50%,75% 100%,25% 100%,0% 50%);border:0;border-radius:0;background:var(--t-rim,var(--tile-rim));padding:2px;width:96px;height:83px;font-size:12px;font-weight:700;line-height:1.25;transition:filter .12s ease,transform .1s ease}
.tile-in{width:100%;height:100%;clip-path:inherit;background:var(--t-bg,var(--tile));color:var(--t-fg,var(--tile-text));display:flex;flex-direction:column;align-items:center;justify-content:center;gap:2px;padding:6px 14px;overflow:hidden;word-break:break-word}
.tile-mark{font-size:10px;line-height:1;opacity:.9;white-space:nowrap}
.tile-name{font-size:12px;line-height:1.2;max-height:2.45em;overflow:hidden;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;white-space:normal}
.tile:hover{filter:brightness(1.12)}
.tile:active{transform:scale(.97)}
.combo-grid{flex:1;min-width:0;min-height:0;overflow:auto;display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:10px;padding:14px;align-content:start}
.combo{background:var(--sel);border:1px solid var(--tile-rim);border-radius:8px;padding:12px 14px;min-height:108px;display:flex;flex-direction:column;gap:6px}
.combo.done{border-color:var(--line);box-shadow:inset 3px 0 0 var(--line)}
.combo-name{font-weight:700;font-size:15.5px;display:flex;align-items:center;justify-content:space-between;gap:8px}
.combo-name small{font-size:11.5px;font-weight:600;padding:1px 7px;border-radius:999px;border:1px solid currentColor;opacity:.9;white-space:nowrap}
.combo-need{color:var(--sel-dim);font-size:12.5px;line-height:1.45}
.combo-desc{color:var(--sel-text);white-space:pre-wrap;font-size:13px;line-height:1.5}
.selected{width:100%;background:var(--sel);color:var(--sel-text);padding:12px 14px;max-height:170px;min-height:76px;overflow-y:auto;overflow-x:hidden;flex:0 0 auto;border-radius:10px;border:1px solid color-mix(in srgb,var(--sel-dim) 28%,transparent)}
.board-wrap.board-collapsed .selected{flex:1 1 auto;max-height:none;min-height:0}
.selected-title{color:var(--sel-dim);font-weight:700;margin-bottom:6px;font-size:12px;letter-spacing:.6px}
.selected-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:4px 16px}
.selected-row{padding:5px 8px;border-radius:5px;white-space:pre-wrap;overflow-wrap:anywhere;cursor:pointer;font-size:13px;line-height:1.45;transition:background .12s ease}
.selected-row:hover{background:color-mix(in srgb,var(--sel-text) 8%,transparent)}
.selected-row.void{color:var(--sel-dim);text-decoration:line-through;opacity:.75}
.selected-row.rand{color:var(--tile-rand)}
.bottom{background:var(--bar);display:flex;align-items:center;gap:16px;padding:10px 14px;border-radius:8px;flex-shrink:0}
.level-box{display:flex;flex-direction:column;min-width:68px}
.level-label{color:var(--dim);font-size:11.5px;white-space:nowrap}
.level{white-space:nowrap;font-size:24px;font-weight:700;line-height:1.15;font-variant-numeric:tabular-nums}
.info{white-space:pre-wrap;color:var(--text);font-size:13px;line-height:1.45}
.bottom-actions{margin-left:auto;display:flex;align-items:flex-end;gap:6px;flex-direction:column;flex-shrink:0}
.block{color:var(--dim);font-size:12px;white-space:pre-wrap;text-align:right;max-width:340px}
.start{background:var(--start);color:var(--start-text);font-size:15px;font-weight:700;padding:9px 24px;border:0;border-radius:6px;white-space:nowrap}
/* ── P6 · 合约词条板独立风格：源版精密仪器感 / 都市意志像素档案离散帧 ── */
.tile[aria-disabled="true"] .tile-in{
  background-image:repeating-linear-gradient(-45deg,transparent,transparent 5px,color-mix(in srgb,var(--danger) 18%,transparent) 5px,color-mix(in srgb,var(--danger) 18%,transparent) 9px);
}
.tile.is-picked{filter:drop-shadow(0 0 0 var(--tile-on-rim))}
.tile:focus-visible{outline:2px solid var(--line);outline-offset:2px}
html:not([data-pixel="1"]) .board{border-radius:10px}
html:not([data-pixel="1"]) .level{font-variant-numeric:tabular-nums;letter-spacing:.02em}
html[data-pixel="1"] :is(.tag,.rules,.live,.board,.board-fold-btn,.combo,.selected,.selected-row,.bottom,.start,button){
  border-radius:0!important;box-shadow:none!important;transition:none!important;
}
html[data-pixel="1"] .tile{transition:none!important}
html[data-pixel="1"] .tile:hover{filter:none;background:var(--line)}
html[data-pixel="1"] .live{border-width:2px;border-left-width:6px}
html[data-pixel="1"] .combo{border-width:2px}
.start:hover:not(:disabled){background:var(--start-hover)}
.start.off{background:var(--start-off);color:var(--start-off-text);cursor:default}
.last{color:var(--dim);font-size:12px;padding:0 4px;flex-shrink:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.rules-details{position:relative;margin-left:auto;background:var(--rules);border:1px solid var(--rules-rim);border-radius:6px;padding:4px 10px;font-size:11.5px;color:var(--dim);flex-shrink:0}
.rules-details>summary{cursor:pointer;color:var(--danger);font-weight:700;list-style:none;white-space:nowrap}
.rules-details>summary::-webkit-details-marker{display:none}
.rules-details[open]>span{position:absolute;right:0;top:calc(100% + 6px);z-index:30;display:block;min-width:260px;max-width:min(440px,80vw);background:var(--live);border:1px solid var(--rules-rim);border-left:3px solid var(--line);border-radius:8px;padding:10px 12px;white-space:pre-line;line-height:1.5;box-shadow:0 12px 28px rgba(0,0,0,.38)}
html[data-contract-state="invite"] .board-wrap .board{opacity:.55;pointer-events:none}
html[data-contract-state="done"] .last{padding:8px 12px;border-radius:6px;background:var(--bar);color:var(--text);font-size:13px;white-space:pre-wrap}
.hidden{display:none!important}
html[data-pixel="1"] .tile-mark,html[data-pixel="1"] .tile-name,html[data-pixel="1"] .band-title,html[data-pixel="1"] .band-sub{font-size:14px}
html[data-pixel="1"] .tile{width:108px;height:94px}
html[data-pixel="1"] .combo-name{font-size:16px}
@media(max-width:900px){
  .rules{display:none}
  .band{width:82px;flex-basis:82px}
  .selected-grid{grid-template-columns:1fr}
  .info{display:none}
  .tile{width:84px;height:73px}
  html[data-pixel="1"] .tile{width:96px;height:83px}
}
@media(max-width:640px){
  .app{padding:10px 12px}
  .band{width:64px;flex-basis:64px;padding:8px 4px}
  .bottom{gap:8px;padding:8px 10px}
  .start{padding:8px 16px;font-size:14px}
}
</style></head><body>
<div class="app">
  <div class="head">
    <div id="tag" class="tag"></div>
    <div class="title" id="title"></div>
    <div class="brand" id="brand"></div>
    <div class="head-state" id="state"></div>
    <details class="rules-details"><summary>规则</summary><span id="rules"></span></details>
  </div>
  <div class="line"></div>
  <div id="live" class="live hidden">
    <div id="left" class="left"></div>
    <div id="viol" class="viol"></div>
    <div id="liveSub" class="live-sub"></div>
    <div id="idle" class="idle"></div>
    <div id="recRow" class="live-sub hidden" style="display:flex;align-items:center;gap:10px;color:var(--danger);font-weight:700"><span id="recText"></span><button id="stopRec" class="hidden" style="margin-left:auto"></button></div>
  </div>
  <div id="boardWrap" class="board-wrap">
    <div id="boardFold" class="board-fold open">
      <button id="boardFoldBtn" type="button" class="board-fold-btn"><span id="boardFoldLabel">▾ 词条板</span></button>
      <div class="board">
        <div class="band">
          <div class="band-titles">
            <div id="bandTitle" class="band-title">CONTRACT LIST</div>
            <div id="bandSub" class="band-sub">可选词条</div>
          </div>
          <div class="nav"><button id="prev">◀</button><span id="page"></span><button id="next">▶</button></div>
        </div>
        <div id="tiles" class="tiles"></div>
        <div id="combos" class="combo-grid hidden"></div>
      </div>
    </div>
    <div id="selected" class="selected"></div>
  </div>
  <div id="last" class="last"></div>
  <div class="bottom">
    <button id="clear">🗑 清空</button>
    <div class="level-box"><div class="level-label">危机等级</div><div id="level" class="level">0</div></div>
    <div id="info" class="info"></div>
    <div class="bottom-actions">
      <div id="block" class="block"></div>
      <div id="invBox" class="hidden" style="display:flex;gap:8px"><button id="reject"></button><button id="accept" class="start"></button></div>
      <button id="start" class="start"></button>
    </div>
  </div>
</div>
<script>
const TOKEN=__TOKEN__;
const $=id=>document.getElementById(id);
let curActive=false;
let boardOpen=true;
let curInvite=false;
function syncBoardFold(){
  const fold=$('boardFold'),wrap=$('boardWrap'),fl=$('boardFoldLabel');
  if(fold)fold.classList.toggle('open',boardOpen);
  if(wrap)wrap.classList.toggle('board-collapsed',!boardOpen);
  if(fl){
    const arrow=boardOpen?'▾ ':'▸ ';
    fl.textContent=arrow+(curActive?'词条板（进行中只读）':(curInvite?'联合邀请词条（不可修改）':'词条板'));
  }
}
function css(c){for(const[k,v]of Object.entries(c||{})){if(v)document.documentElement.style.setProperty('--'+k.replaceAll('_','-'),v)}}
async function act(type,extra={}){
  try{
    const r=await fetch('/api/action?token='+encodeURIComponent(TOKEN),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({type,...extra})});
    const j=await r.json();
    if(j.state)render(j.state);
  }catch(e){}
}
function render(s){
  if(!s)return;
  const wasActive=curActive;
  curActive=!!s.active;
  const inv=!!s.invite&&!s.active;
  curInvite=inv;
  const cState=s.active?'active':(inv?'invite':(s.last?'done':'idle'));
  document.documentElement.dataset.contractState=cState;
  if(s.active&&!wasActive)boardOpen=false;
  else if(!s.active&&wasActive)boardOpen=true;
  syncBoardFold();
  css(s.colors);
  document.documentElement.dataset.pixel=s.pixel?'1':'0';
  $('tag').textContent=s.tag||'';
  $('title').textContent=s.title||'';
  $('brand').textContent=s.brand||'';
  $('state').textContent=s.state||'';
  $('rules').textContent=(s.rules||[]).join('\n');
  $('page').textContent=s.page+' / '+s.page_count;
  $('prev').disabled=s.page<=1;
  $('next').disabled=s.page>=s.page_count;
  $('live').classList.toggle('hidden',!s.active);
  $('left').textContent=s.left||'';
  $('viol').textContent=s.viol||'';
  $('liveSub').textContent=s.live||'';
  $('idle').textContent=s.idle||'';
  const hasRec=!!(s.rec_text||s.stop_rec);
  $('recRow').classList.toggle('hidden',!hasRec);
  $('recRow').style.display=hasRec?'flex':'none';
  $('recText').textContent=s.rec_text||'';
  $('stopRec').textContent=s.stop_rec_label||'■ 终止录像';
  $('stopRec').classList.toggle('hidden',!s.stop_rec);
  $('bandTitle').textContent=s.combo_page?'CONTRACT EFFECT':'CONTRACT LIST';
  $('bandSub').textContent=s.combo_page?'词条组合':'可选词条';
  $('tiles').classList.toggle('hidden',s.combo_page);
  $('combos').classList.toggle('hidden',!s.combo_page);
  $('clear').classList.toggle('hidden',s.active||s.invite);
  $('level').textContent=s.level||'0';
  $('info').textContent=s.info||'';
  $('block').textContent=s.block||'';
  $('last').textContent=s.last||'';
  $('invBox').classList.toggle('hidden',!inv);
  $('invBox').style.display=inv?'flex':'none';
  $('accept').textContent=s.accept_label||'接受';
  $('reject').textContent=s.reject_label||'拒绝';
  const b=$('start');
  b.classList.toggle('hidden',inv);
  b.textContent=s.button||'';
  b.classList.toggle('off',!!s.button_disabled);
  b.disabled=!!s.button_disabled&&!s.active;
  const tg=$('tiles');
  const focused=tg.contains(document.activeElement)?document.activeElement.dataset.term:null;
  const resetPreview=()=>{
    $('level').textContent=s.level||'0';
    $('bandSub').textContent=s.combo_page?'词条组合':'可选词条';
  };
  tg.replaceChildren();
  const tileW=s.pixel?'108px':'96px';
  tg.style.gridTemplateColumns='repeat('+(s.cols||1)+','+tileW+')';
  (s.tiles||[]).forEach(t=>{
    const tb=document.createElement('button');
    tb.className='tile';
    tb.style.setProperty('--t-bg',t.fill);
    tb.style.setProperty('--t-fg',t.fg);
    tb.style.setProperty('--t-rim',t.rim);
    tb.style.gridColumn=String(t.col+1);
    tb.style.gridRow=String(t.row+1);
    tb.dataset.term=t.id;
    const hint=t.conflict || (t.requires?'需先选择'+t.requires:
      t.preview==null?'':(t.picked?'移除':'选入')+'后危机等级 '+s.level+' → '+t.preview);
    tb.title=t.conflict?t.desc:[hint,t.desc].filter(Boolean).join(' · ');
    if(hint){
      const preview=()=>{
        $('bandSub').textContent=t.conflict||t.requires?hint:(t.picked?'移除预览':'选入预览');
        $('level').textContent=t.preview==null || t.requires?s.level:s.level+' → '+t.preview;
      };
      tb.onmouseenter=preview;
      tb.onfocus=()=>{if(tb.matches(':focus-visible') || t.conflict)preview()};
      tb.onmouseleave=tb.onblur=resetPreview;
      tb.onkeydown=e=>{if(e.key==='Escape')resetPreview()};
      if(t.conflict)tb.setAttribute('aria-disabled','true');
    }
    const inner=document.createElement('span');
    inner.className='tile-in';
    const mk=document.createElement('span');
    mk.className='tile-mark';
    mk.textContent=t.conflict?'冲突':(t.mark||'');
    const nm=document.createElement('span');
    nm.className='tile-name';
    nm.textContent=t.name||'';
    inner.append(mk,nm);
    tb.appendChild(inner);
    tb.onclick=()=>{
      if(t.conflict){tb.onfocus();return}
      resetPreview();
      act('tile',{id:t.id});
    };
    tg.appendChild(tb);
  });
  for(const tile of tg.children){
    if(tile.dataset.term===focused)tile.focus({preventScroll:true});
    if(tile.matches(':hover') && !focused)tile.onmouseenter?.();
  }
  const cb=$('combos');
  cb.replaceChildren();
  (s.combos||[]).forEach(c=>{
    const x=document.createElement('div');
    x.className='combo '+(c.state==='done'?'done':'');
    x.style.borderColor=c.color;
    const badge=c.state==='done'?'已达成':(c.state==='locked'?'未解锁':'');
    const head=document.createElement('div');
    head.className='combo-name';
    head.style.color=c.color;
    head.textContent=c.name||'';
    if(badge){const sm=document.createElement('small');sm.textContent=badge;head.appendChild(sm);}
    const need=document.createElement('div');need.className='combo-need';need.textContent='需要 '+(c.need||'');
    const desc=document.createElement('div');desc.className='combo-desc';desc.textContent=c.desc||'';
    x.append(head,need,desc);
    cb.appendChild(x);
  });
  const sel=$('selected');
  sel.replaceChildren();
  const st=document.createElement('div');st.className='selected-title';st.textContent='CONTRACT SELECTED · 已选中词条';
  sel.appendChild(st);
  const sg=document.createElement('div');sg.className='selected-grid';
  (s.selected||[]).forEach(x=>{
    const r=document.createElement('div');
    r.className='selected-row'+(x.void?' void':'')+(x.rand?' rand':'');
    r.textContent=x.mark+'  '+x.text;
    r.onclick=()=>x.tid&&act('selected',{tid:x.tid,rand:x.rand});
    sg.appendChild(r);
  });
  sel.appendChild(sg);
}
async function load(){try{const r=await fetch('/api/state?token='+encodeURIComponent(TOKEN));const j=await r.json();render(j.state)}catch(e){}}
$('boardFoldBtn').onclick=()=>{boardOpen=!boardOpen;syncBoardFold()};
$('prev').onclick=()=>act('flip',{step:-1});
$('next').onclick=()=>act('flip',{step:1});
$('clear').onclick=()=>act('clear');
$('start').onclick=()=>act(curActive?'end':'start');
$('accept').onclick=()=>act('respond',{accept:true});
$('reject').onclick=()=>act('respond',{accept:false});
$('stopRec').onclick=()=>act('stop_rec');
const es=new EventSource('/api/events?token='+encodeURIComponent(TOKEN));window.oitMotion?.bind(es);es.addEventListener('update',load);load();
</script></body></html>'''
