"""指令页的 WebView 模型。主线程处理领取、结算和日志，浏览器只在本地逐帧绘制。"""

import base64
import math
import time
import tkinter as tk
from datetime import datetime
from pathlib import Path

import config
from i18n import tr
from prescript import IDLE_ENTRIES, pad_code, type_code
from .prescript_logic import IDLE_TEXT, SCRAMBLE_CHARS, PrescriptLogicMixin


class PrescriptModel(tk.Frame):
    """空宿主仅用于 Tk 生命周期与定时器，不构建原生指令页。"""

    # 只复用不操作界面的规则和 MCI 音效逻辑，避免两种入口的回退音色、释放时机不同。
    _body_text = staticmethod(PrescriptLogicMixin._body_text)
    _fresh_grants = PrescriptLogicMixin._fresh_grants
    _mci = PrescriptLogicMixin._mci
    _open_sound = PrescriptLogicMixin._open_sound
    _play_sound = PrescriptLogicMixin._play_sound
    _close_sound = PrescriptLogicMixin._close_sound
    _cancel = PrescriptLogicMixin._cancel

    def __init__(self, master, engine, on_exit=None):
        super().__init__(master, bg="#000000")
        self.engine = engine
        self.on_exit = on_exit
        self.notify_changed = None
        self._active = False
        self._visit = 0
        self._visit_since = ""
        self._prev_type = ""
        self._body = ""
        self._codes = []
        self._body_gen = self._code_gen = 0
        self._body_until = self._code_until = 0.0
        self._code_ms = 0
        self._can_draw = False
        self._drawing = False
        self._editor = None
        self._editor_for = ""
        self._tick_job = self._editor_job = self._sound_job = None
        try:
            path = config.asset_path("themes", "urban_will", "image", "Index.png")
            self._image = "data:image/png;base64," + base64.b64encode(Path(path).read_bytes()).decode("ascii")
        except OSError:
            self._image = ""
        self.bind("<Destroy>", self._on_destroy, add="+")

    def show(self):
        if self._active:
            # 重复导航不重置正在编辑的日志，也不使原有页面的操作失效。
            self.engine.settle_rewards()
            self.refresh()
            return
        self._visit += 1
        self._visit_since = datetime.now().isoformat(timespec="seconds")
        # 入场时已有的内容不播动画；本次结算的新代码仍然播。
        self.refresh(force=True)
        self._active = True
        self.engine.settle_rewards()
        self.refresh()
        self._tick_job = self.after(1000, self._tick)

    def hide(self):
        self._active = False
        self._cancel("_tick_job")
        self._cancel("_editor_job")
        self._editor = None
        self._body_until = self._code_until = 0.0

    def _on_destroy(self, event):
        if event.widget is self:
            self.hide()
            self._cancel("_sound_job")
            self._close_sound()

    def _tick(self):
        self._tick_job = None
        if self._active:
            try:
                self.refresh()
            finally:
                if self._active:
                    self._tick_job = self.after(1000, self._tick)

    def refresh(self, force=False, *, sound_ms=0):
        # draw 内部也会同步触发 on_change；等它返回后只启动一次动画。
        if self._drawing:
            return
        cur = self.engine.current
        kind = str(cur.get("type") or "") if cur else ""
        body = self._body_text(cur) if cur else tr(IDLE_TEXT)
        if cur:
            codes = [pad_code(type_code(kind))]
        else:
            codes = [pad_code(str(g.get("code") or "")) for g in self._fresh_grants()] or [pad_code("NONE")]
        animate = self._active and not (self._prev_type in IDLE_ENTRIES and not cur)
        self._prev_type = kind
        now = time.monotonic()
        can = bool(self.engine.can_draw())
        changed = can != self._can_draw
        self._can_draw = can
        if force or body != self._body:
            self._body = body
            self._body_gen += 1
            self._body_until = now + max(0, len(body) - 1) * .05 if animate else 0.0
            self._cancel("_editor_job")
            changed = True
        if force or codes != self._codes:
            self._codes = codes
            self._code_gen += 1
            self._code_ms = (sound_ms or 100 * max(map(len, codes))) if animate else 0
            self._code_until = now + self._code_ms / 1000
            changed = True
        changed = self._sync_editor(cur if kind == "X" else None) or changed
        if changed and self._active and self.notify_changed:
            self.notify_changed()

    def _sync_editor(self, cur):
        """X 的正文打完后才取预填内容。换条、隐藏或作废时丢弃旧编辑器。"""
        key = str(cur.get("id") or "") if cur and self._active else ""
        if self._editor is not None and key == self._editor_for:
            return False
        changed = self._editor is not None
        self._editor = None
        if not key or key == self._editor_for:
            self._cancel("_editor_job")
        elif self._body_until > time.monotonic():
            if self._editor_job is None:
                delay = max(1, math.ceil((self._body_until - time.monotonic()) * 1000))
                self._editor_job = self.after(delay, self._open_editor)
        else:
            self._cancel("_editor_job")
            self._editor = self.engine.log_prefill()
            self._editor_for = key
            changed = True
        return changed

    def _open_editor(self):
        self._editor_job = None
        if self._active:
            self.refresh()

    def _draw(self):
        if (self._drawing or time.monotonic() < max(self._body_until, self._code_until)
                or not self.engine.can_draw()):
            return False
        self._drawing = True
        self._cancel("_sound_job")
        self._close_sound()
        try:
            length = self._open_sound()
            drawn = self.engine.draw() is not None
            if drawn:
                self._play_sound()
        finally:
            self._drawing = False
            if self._sound_job is None:
                self._close_sound()
        self.refresh(force=drawn, sound_ms=length if drawn else 0)
        return True

    def web_model(self):
        now = time.monotonic()
        return {
            "view": "prescript", "visit": self._visit, "active": self._active,
            "image": self._image, "body": self._body, "codes": self._codes,
            "bodyGen": self._body_gen, "codeGen": self._code_gen,
            "bodyLeft": max(0, round((self._body_until - now) * 1000)),
            "codeLeft": max(0, round((self._code_until - now) * 1000)),
            "codeMs": self._code_ms, "chars": SCRAMBLE_CHARS, "canDraw": self._can_draw,
            "editor": self._editor, "editorId": self._editor_for if self._editor is not None else "",
            "receive": tr("- 接收指令 -"), "save": tr("- 保存 -"),
        }

    def web_action(self, body):
        if not self._active or not isinstance(body, dict) or body.get("type") != "invoke":
            return False
        name, value = body.get("id"), body.get("value")
        if not isinstance(value, dict) or value.get("visit") != self._visit:
            return False
        if name == "focus":
            # 首次加载时网页的 focus() 不一定取得宿主窗口的键盘焦点。
            host = getattr(self.master, "_wv_host", None)
            if host is not None:
                host.focus_webview()
            return True
        if name in ("save", "close"):
            cur = self.engine.current
            if (self._editor is None or value.get("editorId") != self._editor_for or not cur
                    or cur.get("type") != "X" or str(cur.get("id")) != self._editor_for):
                return False
            if name == "save":
                if not isinstance(value.get("text"), str):
                    return False
                self.engine.submit_log(value["text"])
            else:
                self.engine.abandon_log()
            self.refresh()
            return True
        if self._editor is not None:
            return False
        if name == "draw" and value.get("codeGen") == self._code_gen:
            return self._draw()
        if name == "exit" and self.on_exit is not None:
            self.on_exit()
            return True
        return False


CSS = r'''
.ps-view{position:fixed;inset:0;background:var(--bg,#000);color:var(--text,#fff);font:1.06667em/1.3 "OITUnifont","Unifont","Microsoft YaHei UI",sans-serif;outline:0}
.ps-view [hidden]{display:none!important}
.ps-view .ps-screen{height:100%;display:flex;flex-direction:column;overflow:auto;align-items:center;padding:32px 8px}
.ps-view .ps-center{margin:auto;max-width:100%;text-align:center}
.ps-view .ps-icon{display:block;width:8em;height:auto;margin:0 auto .625em}
.ps-view .ps-codes{color:var(--accent,#a5f3ff);font-size:1.5em;font-weight:bold;text-shadow:0 0 3px #2c6670,0 0 1px #2c6670;white-space:pre;line-height:1.35}
.ps-view .ps-body{margin:.25em auto 1.125em;white-space:pre-wrap;overflow-wrap:anywhere;max-width:max(20em,50vw)}
.ps-view button{background:#000;color:#fff;border:0;padding:1px 2px;font:inherit;filter:none;cursor:pointer}
.ps-view button:hover{color:#f00;filter:none}
.ps-view .ps-receive{transition:color .5s linear}
.ps-view .ps-receive:disabled{transition:none;color:#444;cursor:default;opacity:1}
.ps-view .ps-exit{position:absolute;left:4px;top:2px;color:#2a3535;padding:2px 8px}
.ps-view .ps-exit:hover{color:var(--text-dim)}
.ps-view .ps-editor{position:absolute;inset:11% 15%;display:flex;flex-direction:column;gap:8px;align-items:end}
.ps-view textarea{flex:1;min-height:0;width:100%;font:inherit;background:#050505;color:#fff;border:1px solid #2a3535;outline:none;resize:none;padding:10px 12px;caret-color:var(--accent);scrollbar-color:#2a3535 #050505}
.ps-view textarea::selection{background:#2c6670}
'''


JS = r'''
const root=$('body');
let p=root._prescript;
if(!p || !p.view.isConnected){
  const node=(parent,tag,cls)=>{
    const el=document.createElement(tag);
    el.className='ps-'+cls;
    parent.appendChild(el);
    return el;
  };
  const view=node(root,'div','view');
  view.tabIndex=-1;
  const screen=node(view,'div','screen'), center=node(screen,'div','center');
  const icon=node(center,'img','icon'), codes=node(center,'div','codes');
  icon.alt='';
  icon.onerror=()=>icon.hidden=true;
  const body=node(center,'div','body'), draw=node(center,'button','receive');
  const editor=node(view,'div','editor'), text=node(editor,'textarea','text');
  text.spellcheck=false;
  text.setAttribute('aria-label','活动记录');
  const save=node(editor,'button','save'), exit=node(view,'button','exit');
  exit.textContent='×';
  root._prescript=p={view,screen,icon,codes,body,draw,editor,text,save,exit};
  const send=(id,extra={})=>action(id,'invoke',{visit:p.visit,...extra});
  const leave=()=>p.editorId ? send('close',{editorId:p.editorId}) : send('exit');
  const submit=()=>send('save',{editorId:p.editorId,text:text.value});
  exit.onclick=leave;
  save.onclick=submit;
  draw.onclick=()=>{
    if(!p.bodyTimer && !p.codeTimer && !p.editorId)send('draw',{codeGen:p.codeGen});
  };
  document.addEventListener('keydown',e=>{
    if(!view.isConnected || view.hidden || e.isComposing)return;
    if(e.key==='Escape'){
      e.preventDefault();e.stopPropagation();
      if(!e.repeat)leave();
    }else if(p.editorId && e.ctrlKey && e.key.toLowerCase()==='s'){
      e.preventDefault();e.stopPropagation();
      if(!e.repeat)submit();
    }
  },true);
}
const entering=p.visit!==m.visit;
p.visit=m.visit;
p.view.hidden=!m.active;
if(!m.active){
  clearTimeout(p.bodyTimer);clearTimeout(p.codeTimer);
  p.text.value='';p.editorId='';
  return;
}
if(m.image && !p.icon.hasAttribute('src'))p.icon.src=m.image;
if(!m.image)p.icon.hidden=true;
p.draw.textContent=m.receive;
p.draw.disabled=!m.canDraw;
p.save.textContent=m.save;
// 只在目标变化或强制重播时启动动画，普通状态刷新不打断逐字显示。
if(p.bodyGen!==m.bodyGen){
  p.bodyGen=m.bodyGen;
  clearTimeout(p.bodyTimer);
  const chars=Array.from(m.body), end=performance.now()+m.bodyLeft;
  const type=()=>{
    const left=Math.max(0,end-performance.now());
    p.body.textContent=chars.slice(0,Math.max(1,chars.length-Math.ceil(left/50))).join('');
    p.bodyTimer=left ? setTimeout(type,Math.min(50,left)) : null;
  };
  type();
}
if(p.codeGen!==m.codeGen){
  p.codeGen=m.codeGen;
  clearTimeout(p.codeTimer);
  const lines=m.codes.map(s=>Array.from(s)), longest=Math.max(...lines.map(s=>s.length));
  const end=performance.now()+m.codeLeft;
  const scramble=()=>{
    const left=Math.max(0,end-performance.now());
    const done=left ? Math.floor((1-left/m.codeMs)*longest) : longest;
    p.codes.textContent=lines.map(line=>line.map((c,i)=>i<done?c:m.chars[Math.floor(Math.random()*m.chars.length)]).join('')).join('\n');
    p.codeTimer=left ? setTimeout(scramble,Math.min(25,left)) : null;
  };
  scramble();
}
// 稳定复用 textarea，后台刷新绝不覆盖草稿、光标、撤销栈或滚动位置。
if(entering || p.editorId!==m.editorId){
  p.editorId=m.editorId;
  p.editor.hidden=!p.editorId;
  p.screen.hidden=!!p.editorId;
  p.exit.setAttribute('aria-label',p.editorId?'关闭':'退出');
  p.text.value=m.editor??'';
  if(!document.hasFocus())action('focus','invoke',{visit:p.visit});
  if(p.editorId){
    p.text.focus({preventScroll:true});
    p.text.setSelectionRange(0,0);
    p.text.scrollTop=0;
  }else{
    p.view.focus({preventScroll:true});
  }
}
'''
