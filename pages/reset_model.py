"""重置页：确认词仍写入应用的确认变量，最终确认与清除交给原有流程。"""

import config
from i18n import tr


class ResetModel:
    def __init__(self, master, app):
        self.app = app
        self.notify_changed = None
        self._visible = self._busy = False
        self._session = 0
        # 主题重建前可能用过原生回退，不能再向旧按钮写状态。
        app.btn_reset = None

    def show(self):
        self._session += 1
        self._visible = True
        self.refresh()

    def refresh(self):
        if self._visible and self.notify_changed:
            self.notify_changed()

    def hide(self):
        self._visible = False
        self.app.var_confirm.set("")

    def web_model(self):
        value = self.app.var_confirm.get()
        return {
            "view": "reset", "session": self._session,
            "title": tr("🔄  重置"), "warn": tr("⚠  警告:这会永久删除全部数据"),
            "label": tr("输入 RESET 以确认"), "button": tr("🔄  重置并清除数据"),
            "flavor": "" if getattr(config, "THEME", "") == "urban_will" else tr("就这样回到一切之初,修正错误的抉择."),
            "value": value, "enabled": value.strip() == "RESET" and self._visible and not self._busy,
        }

    def web_action(self, body):
        if not self._visible or self._busy or not isinstance(body, dict):
            return False
        payload = body.get("value")
        if not isinstance(payload, dict) or payload.get("session") != self._session:
            return False
        value = payload.get("text")
        if not isinstance(value, str):
            return False
        if body.get("id") == "confirm" and body.get("type") == "set":
            self.app.var_confirm.set(value)
            return True
        if (body.get("id") != "reset" or body.get("type") != "invoke"
                or value.strip() != "RESET" or value != self.app.var_confirm.get()):
            return False
        self._busy = True
        try:
            self.app.on_reset()
        finally:
            self._busy = False
        return True


CSS = r"""
.reset-title{max-width:640px;margin:0 auto;font-size:22px;font-weight:750;letter-spacing:-.015em;padding:4px 0 14px;border-bottom:1px solid var(--border)}
.reset-warn{max-width:640px;margin:24px auto 20px;padding:16px 20px;border:1px solid color-mix(in srgb,var(--danger) 48%,var(--border));border-radius:12px;background:var(--danger-bg);color:var(--danger);font-weight:600;line-height:1.6}
.reset-field{max-width:640px;margin:0 auto 14px;display:flex;align-items:center;gap:12px;flex-wrap:wrap;padding:18px 20px;border:1px solid var(--border);border-radius:12px;background:var(--bg-card);font-size:14px;color:var(--text-dim);font-weight:500}
.reset-field input{flex:1 1 200px;max-width:260px;color:var(--text);font-family:ui-monospace,"Cascadia Mono","Consolas",monospace;letter-spacing:.08em}
#body>button.danger{display:inline-flex;align-items:center;margin:4px 0 0 max(0px,calc(50% - 320px));padding:9px 20px;border-radius:9px}
.reset-flavor{max-width:640px;margin:28px auto 0;padding:6px 14px;border-left:3px solid var(--accent);color:var(--text-dim);font-size:13.5px;line-height:1.7}
"""

JS = r"""
const root=$('body');
let ui=root.resetUI;
if(!ui){
  const add=(parent,tag,cls,text='')=>{
    const el=document.createElement(tag);
    el.className=cls;el.textContent=text;parent.append(el);return el;
  };
  add(root,'h1','reset-title',m.title);
  add(root,'div','reset-warn',m.warn);
  const field=add(root,'label','reset-field',m.label);
  const input=add(field,'input','');
  input.autocomplete='off';input.spellcheck=false;
  const button=add(root,'button','danger',m.button);
  if(m.flavor) add(root,'p','reset-flavor',m.flavor);
  ui=root.resetUI={input,button};
  const payload=()=>({session:ui.session,text:input.value});
  input.oninput=()=>{
    button.disabled=true;
    action('confirm','set',payload());
  };
  button.onclick=()=>{
    button.disabled=true;
    action('reset','invoke',payload());
  };
}
if(ui.session!==m.session){
  ui.session=m.session;
  ui.input.value=m.value;
}
ui.button.disabled=!m.enabled || ui.input.value!==m.value;
"""
