"""桌面端轻量动效。所有反馈均可打断，不用动效的完成事件触发业务操作。"""

import ctypes
import sys
from time import perf_counter

import config


def reduced():
    if config.REDUCE_MOTION:
        return True
    if sys.platform == "win32":
        enabled = ctypes.c_int()
        # SPI_GETCLIENTAREAANIMATION：跟随 Windows 辅助功能中的动画开关。
        if ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(enabled), 0):
            return not enabled.value
    return False


def fade_in(window, target=1.0):
    """在窗口第一次布局前调用；不延迟焦点、关闭、超时或模态抓取。"""
    start = perf_counter()
    animate = not reduced()
    job = None

    def closed(event):
        if event.widget is window and job is not None:
            window.after_cancel(job)

    def frame():
        nonlocal job
        job = None
        try:
            t = min(1.0, (perf_counter() - start) / .145) if animate else 1.0
            if hasattr(window, "attributes"):
                window.attributes("-alpha", target * (1 - .32 * (1 - t) ** 3))
            if t < 1 and hasattr(window, "after"):
                job = window.after(15, frame)
        except Exception:
            pass

    if animate and hasattr(window, "bind"):
        window.bind("<Destroy>", closed, add="+")
    frame()


def web_motion(html):
    return html.replace("</head>", _MOTION.replace("__REDUCED__", "true" if config.REDUCE_MOTION else "false")
                        + "</head>", 1)


_MOTION = r"""
<style>
html[data-oit-motion] button:not(.nav-entry){transition:background-color 115ms,color 115ms,border-color 115ms,filter 100ms,scale 95ms ease-out}
html[data-oit-motion] button:enabled:not(.nav-entry):active{scale:.975}
html[data-oit-motion] .pbar-fill{transition:width 220ms ease-out}
</style>
<script>
window.oitMotion=(()=>{
  const root=document.documentElement,system=matchMedia('(prefers-reduced-motion: reduce)');
  let off=__REDUCED__,entry=null,scroll=null,raf=0;
  function stop(){if(raf)cancelAnimationFrame(raf);raf=0;scroll=null}
  function sync(){
    const enabled=!off&&!system.matches;
    root.toggleAttribute('data-oit-motion',enabled);
    if(!enabled){stop();entry?.cancel()}
  }
  function enter(){
    if(!root.hasAttribute('data-oit-motion')||document.hidden||document.querySelector('.nav#nav'))return;
    entry?.cancel();
    entry=document.body.animate([{opacity:.78},{opacity:1}],{duration:145,easing:'ease-out'});
  }
  function bind(es){
    es.addEventListener('motion',e=>{
      const m=JSON.parse(e.data);
      off=m.off;sync();
      if(m.enter){stop();enter()}
    });
  }
  // 只为整格滚轮补间。触控板的细粒度事件、缩放、横滚和文本编辑沿用浏览器行为。
  function step(now){
    raf=0;
    const s=scroll;
    if(!s||!s.el.isConnected||Math.abs(s.el.scrollTop-s.last)>1){stop();return}
    const t=Math.max(0,Math.min(1,(now-s.start)/155));
    s.el.scrollTop=s.to+(s.from-s.to)*(1-t)**3;
    s.last=s.el.scrollTop;
    if(t<1)raf=requestAnimationFrame(step);else scroll=null;
  }
  function wheel(e){
    if(e.defaultPrevented||!e.cancelable||e.ctrlKey||e.shiftKey||e.altKey||e.metaKey||e.deltaX||
       !e.deltaY||e.deltaMode===2||!root.hasAttribute('data-oit-motion')||
       e.target.closest?.('textarea,input,select,[contenteditable=true]')||
       (!e.deltaMode&&Math.abs(e.deltaY)<48)){stop();return}
    let el=e.target;
    while(el&&el!==root){
      if(el.scrollHeight>el.clientHeight&&/^(auto|scroll)$/.test(getComputedStyle(el).overflowY))break;
      el=el.parentElement;
    }
    if(!el||el===root)el=document.scrollingElement;
    const y=el.scrollTop,max=el.scrollHeight-el.clientHeight;
    const dy=e.deltaY*(e.deltaMode===1?18:1);
    if(max<=0||(dy<0&&y<=0)||(dy>0&&y>=max)){stop();return}
    e.preventDefault();
    const same=scroll&&scroll.el===el&&Math.abs(y-scroll.last)<=1&&(scroll.to-y)*dy>0;
    const to=Math.min(max,Math.max(0,(same?scroll.to:y)+dy));
    const start=same&&scroll.from===y?scroll.start:performance.now();
    scroll={el,from:y,last:y,to,start};
    if(!raf)raf=requestAnimationFrame(step);
  }
  sync();system.addEventListener('change',sync);
  window.addEventListener('wheel',wheel,{passive:false});
  for(const name of ['pointerdown','keydown','touchstart'])window.addEventListener(name,stop,true);
  document.addEventListener('visibilitychange',()=>{if(document.hidden){stop();entry?.cancel()}});
  document.addEventListener('DOMContentLoaded',enter,{once:true});
  return {bind};
})();
</script>
"""
