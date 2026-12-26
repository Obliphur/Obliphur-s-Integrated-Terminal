"""联网申请页：与原生页共用显示口径，申请、额度校验和确认仍交给应用。"""

import time
from datetime import datetime

import config
from config import fmt_hm, fmt_ms
from i18n import tr


def net_mode(net):
    mode = net.mode
    return "offline" if mode == "dev" else mode


def _enabled(net):
    return {"request": net.remaining >= 60, "quick": net.quick_left >= 60,
            "loan": net.loan_left >= 60}


def net_snapshot(app, mode):
    """只读业务状态，不依赖页面是否已创建。"""
    n = app.net
    enabled = _enabled(n) if mode == "offline" else {}
    sub = ""
    if mode == "offline":
        status = tr("离线")
        clock = tr("剩余 {t}", t=fmt_hm(n.remaining))
        if not enabled["request"]:
            sub = tr("今日额度已用完，明日恢复。")
    elif mode == "pending":
        p = n.pending
        status = tr("冷静期中 —— 仍可取消")
        clock = fmt_ms(p["at"] - time.time())
        start_at = datetime.fromtimestamp(p["at"]).strftime("%H:%M")
        sub = tr("已申请 {m} 分钟 · {at} 联网", m=p["minutes"], at=start_at)
    else:
        status = tr("联网中")
        clock = fmt_ms(n.grant_left)
        if n.grant_quick:
            sub = tr("⚡ 快速访问 ×{a:g}", a=n.grant_rate)

    bits = []
    mult = n.quota_multiplier
    if abs(mult - 1.0) > 1e-9:
        bits.append(tr("今天的联网倍率 ×{m}: 每日额度 {base} → 今天 {quota}").format(
            m=f"{mult:g}", base=fmt_hm(float(config.DAILY_LIMIT)), quota=fmt_hm(n.limit)))
    if abs(n.outing_factor - 1.0) > 1e-9:
        bits.append(tr("外出: 今天只能用总额度的 {p}% (总额度 {full} → 能用 {total})").format(
            p=f"{n.outing_factor * 100:g}", full=fmt_hm(n.full_total), total=fmt_hm(n.today_total)))
    if n.outing_cooldown < 1.0:
        bits.append(tr("外出中: 联网冷静期 ×{f}").format(f=f"{n.outing_cooldown:g}"))
    if n.bonus_all > 0:
        bits.append(tr("今天已借 {bonus},明天将扣 {cost}(明天剩余 {left})").format(
            bonus=fmt_hm(n.bonus_all), cost=fmt_hm(n.tomorrow_used_all),
            left=fmt_hm(n.tomorrow_remaining)))
    if n.debt_all > 0:
        bits.append(tr("今天要先还昨天借的 {debt}").format(debt=fmt_hm(n.debt_all)))
    if n.gift_all > 0:
        bits.append(tr("今天合约奖励的联网额度 {t}", t=fmt_hm(n.gift_all)))
    return {
        "can_upgrade": mode == "pending" and not n.pending.get("quick"),
        "mode": mode, "enabled": enabled, "clock": clock, "sub": sub,
        "status": f"{status}  ·  {tr(app.settings.display_value('NET_MODE', config.NET_MODE))}",
        "used": float(n.quota_used), "total": max(1.0, n.today_total),
        "quota": tr("已用 {used} / {total}　·　快速访问 {quick}").format(
            used=fmt_hm(n.quota_used), total=fmt_hm(n.today_total),
            quick=fmt_hm(n.quick_left)),
        "debt": "\n".join(bits),
        "ctrl": tr("✕  取消申请") if mode == "pending" else tr("■  结束本次会话"),
        "upgrade": tr("⚡  改为快速访问(×{a:g})", a=config.QUICK_MULTIPLIER),
        "quick": tr("⚡  快速访问(×{a:g})", a=config.QUICK_MULTIPLIER),
    }


class NetModel:
    def __init__(self, master, app):
        self.app = app
        self.notify_changed = None
        self._visible = self._busy = False
        self._model = None
        # 开发模式切换用 hasattr(net_ctrl) 判断本页是否已创建；原生回退会换回 Frame。
        app.net_ctrl = self

    def show(self):
        self._visible = True
        self.refresh()

    def hide(self):
        self._visible = False

    def refresh(self):
        app = self.app
        mode = net_mode(app.net)
        app._net_view = mode
        model = net_snapshot(app, mode)
        model.update(view="net", title=tr("🌐  联网申请"), files=tr("📁  文件通道"),
                     request=tr("📨  提交申请(需冷静期)"), loan=tr("💳  紧急借贷"),
                     minutes=app.var_min.get(), reason=app.var_reason.get())
        if model != self._model:
            self._model = model
            if self._visible and self.notify_changed:
                self.notify_changed()

    def web_model(self):
        if self._model is None:
            self.refresh()
        return self._model

    def web_action(self, body):
        if not self._visible or self._busy or not isinstance(body, dict):
            return False
        app = self.app
        name, kind, value = body.get("id"), body.get("type"), body.get("value")
        if not isinstance(name, str):
            return False
        mode = net_mode(app.net)
        if kind == "set" and name in ("minutes", "reason"):
            if mode != "offline" or not isinstance(value, str):
                return False
            (app.var_min if name == "minutes" else app.var_reason).set(value)
            self.refresh()
            return True
        if kind != "invoke":
            return False
        if name == "files":
            command = app.file_channel.open
        elif mode == "offline" and _enabled(app.net).get(name):
            # 单次提交带上两个字段，不能依赖失焦事件或上次刷新的表单值。
            if not isinstance(value, dict) or not all(isinstance(value.get(k), str) for k in ("minutes", "reason")):
                return False
            app.var_min.set(value["minutes"])
            app.var_reason.set(value["reason"])
            command = {"request": app.on_net_request, "quick": app.on_net_quick,
                       "loan": app.on_net_loan}[name]
        elif (name, mode) in (("cancel", "pending"), ("end", "online")):
            command = app.on_net_ctrl
        elif name == "upgrade" and mode == "pending":
            command = app.on_net_upgrade
        else:
            return False
        self._busy = True
        try:
            command()
        finally:
            self._busy = False
        self.refresh()
        return True


CSS = r"""
.net-head,.net-actions{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.net-head{max-width:720px;margin:0 auto;justify-content:space-between;border-bottom:1px solid var(--border);padding:2px 0 14px}
.net-head h1{font-size:22px;font-weight:750;letter-spacing:-.015em;margin:0}
.net-head button{border-radius:999px;padding:6px 14px;font-size:13px}
.net-panel{max-width:720px;margin:20px auto;padding:28px 30px;background:var(--bg-card);border:1px solid var(--border);border-radius:16px;line-height:1.65;font-variant-numeric:tabular-nums;box-shadow:0 1px 3px rgba(0,0,0,.035)}
.net-status{display:inline-flex;align-items:center;gap:9px;padding:5px 13px;border-radius:999px;border:1px solid var(--border);background:var(--bg);color:var(--text-dim);font-size:13px;font-weight:500}
.net-status::before{content:'';display:inline-block;background:var(--text-dim);width:8px;height:8px;border-radius:50%;flex:none}
.net-status[data-mode=pending]::before{background:var(--warn);box-shadow:0 0 0 3px color-mix(in srgb,var(--warn) 22%,transparent)}
.net-status[data-mode=online]::before{background:var(--success);box-shadow:0 0 0 3px color-mix(in srgb,var(--success) 22%,transparent)}
.net-clock{font-size:clamp(34px,5.2vw,48px);font-weight:750;letter-spacing:.02em;line-height:1.25;margin:16px 0 4px;font-family:ui-monospace,"Cascadia Mono","JetBrains Mono","Consolas",monospace;font-variant-numeric:tabular-nums}
.net-sub{color:var(--text-dim);font-size:13.5px;min-height:1.4em}
.net-panel progress{appearance:none;-webkit-appearance:none;display:block;width:100%;height:10px;margin:20px 0 12px;border:0;border-radius:999px;background:color-mix(in srgb,var(--border) 68%,var(--bg));overflow:hidden}
.net-panel progress::-webkit-progress-bar{background:color-mix(in srgb,var(--border) 68%,var(--bg));border-radius:999px}
.net-panel progress::-webkit-progress-value{background:var(--accent-fill);border-radius:999px;transition:width .25s ease}
.net-quota{white-space:pre-wrap;color:var(--accent);font-weight:600;font-size:13.5px;line-height:1.6}
.net-debt{white-space:pre-line;color:var(--warn);font-size:13px;line-height:1.65}
.net-debt:not(:empty){margin-top:12px;padding:10px 14px;border-radius:10px;border:1px solid color-mix(in srgb,var(--warn) 35%,var(--border));background:color-mix(in srgb,var(--warn) 8%,var(--bg))}
.net-form{max-width:720px;margin:0 auto;padding:22px 26px;background:var(--bg-card);border:1px solid var(--border);border-radius:16px;box-shadow:0 1px 2px rgba(0,0,0,.03)}
.net-form label{display:grid;align-items:center;grid-template-columns:4.5em minmax(0,1fr);gap:12px;margin-bottom:14px;font-size:14px;color:var(--text-dim);font-weight:500}
.net-form input{min-width:0;width:100%;max-width:440px;color:var(--text)}
.net-form input[type=number]{max-width:130px;font-variant-numeric:tabular-nums}
.net-form .net-actions{margin-top:18px;padding-top:16px;border-top:1px solid color-mix(in srgb,var(--border) 75%,transparent)}
.net-actions{max-width:720px;margin:0 auto}
.net-actions button{padding:8px 16px;border-radius:9px}
.net-panel [hidden],.net-actions button[hidden],.net-actions[hidden],.net-form[hidden]{display:none}
"""

JS = r"""
const root=$('body');
let ui=root.netUI;
if(!ui){
  ui=root.netUI={};
  const add=(parent,tag,cls='',text='')=>{
    const el=document.createElement(tag);
    el.className=cls; el.textContent=text; parent.append(el); return el;
  };
  const head=add(root,'header','net-head');
  add(head,'h1','',m.title);
  const button=(parent,cls,id)=>{
    const b=add(parent,'button',cls,m[id]);
    b.onclick=()=>action(id); return b;
  };
  button(head,'','files');
  const panel=add(root,'section','net-panel');
  for(const key of ['status','clock','sub']) ui[key]=add(panel,'div','net-'+key);
  ui.bar=add(panel,'progress'); ui.bar.setAttribute('aria-label','今日已用');
  ui.quota=add(panel,'div','net-quota'); ui.debt=add(panel,'div','net-debt');
  ui.form=add(root,'section','net-form');
  for(const [key,label] of [['minutes','分钟'],['reason','理由']]){
    const row=add(ui.form,'label','',label);
    const input=ui[key]=add(row,'input');
    if(key==='minutes'){input.type='number';input.min='1';input.max='1440';input.step='1'}
    input.autocomplete='off';
    input.onchange=()=>{
      const draft=input.value;
      input.pending=draft;
      Promise.resolve(action(key,'set',draft)).finally(()=>{if(input.pending===draft) delete input.pending});
    };
  }
  const buttons=add(ui.form,'div','net-actions');
  for(const id of ['request','quick','loan']){
    const b=ui[id]=button(buttons,id==='request'?'accent':id==='loan'?'danger':'',id);
    b.onclick=()=>action(id,'invoke',{minutes:ui.minutes.value,reason:ui.reason.value});
  }
  ui.controls=add(root,'div','net-actions');
  ui.ctrl=button(ui.controls,'accent','ctrl');
  ui.upgrade=button(ui.controls,'danger','upgrade');
}
for(const key of ['status','clock','sub','quota','debt','ctrl','upgrade','quick']){
  if(ui[key].textContent!==m[key]) ui[key].textContent=m[key];
}
ui.status.dataset.mode=m.mode;
ui.bar.max=m.total;ui.bar.value=m.used;
ui.form.hidden=m.mode!=='offline' || !Object.values(m.enabled).some(Boolean);
ui.controls.hidden=m.mode==='offline';
ui.ctrl.onclick=()=>action(m.mode==='pending'?'cancel':'end');
ui.upgrade.hidden=!m.can_upgrade;
ui.bar.hidden=ui.quota.hidden=m.mode!=='offline';
ui.debt.hidden=!m.debt;
for(const id of ['request','quick','loan']) ui[id].hidden=ui[id].disabled=!m.enabled[id];
for(const key of ['minutes','reason']){
  const input=ui[key];
  if(document.activeElement!==input && input.pending===undefined && input.value!==m[key]) input.value=m[key];
}
"""
