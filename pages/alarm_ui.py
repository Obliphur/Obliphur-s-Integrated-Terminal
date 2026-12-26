# -*- coding: utf-8 -*-
"""闹钟弹窗（零 Tkinter：响铃弹窗 RingWindow + 共时闹钟弹窗 open_co_alarm）。"""

from __future__ import annotations

import json
import threading
from datetime import datetime, timedelta

import toast
from i18n import tr
from . import web_modal

_RING_HTML = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<title>闹钟</title>
<style>
  :root { __VARS__ }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body { height: 100%; background: var(--bg); color: var(--text);
    font-family: "Microsoft YaHei UI", "Segoe UI", system-ui, sans-serif;
    display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 10px; }
  .time { font-size: 46px; font-weight: 800; letter-spacing: 0.04em; color: var(--accent); }
  .sub { font-size: 14px; color: var(--dim); margin-bottom: 10px; }
  .acts { display: flex; gap: 10px; }
  button { border: 1px solid var(--border); background: var(--card); color: var(--text);
    border-radius: 10px; padding: 10px 20px; font: inherit; font-size: 14px; cursor: pointer; }
  button.primary { background: var(--accent-fill); border-color: var(--accent-fill); color: var(--on-accent); font-weight: 700; }
</style>
</head>
<body>
  <div id="time" class="time">--:--</div>
  <div id="sub" class="sub">闹钟</div>
  <div class="acts">
    <button id="snoozeBtn">贪睡 5 分钟</button>
    <button class="primary" id="closeBtn">关闭闹钟</button>
  </div>
<script>
const TOKEN = __TOKEN__;
async function post(type) {
  await fetch('/api/action?token=' + encodeURIComponent(TOKEN), {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({ type })
  });
}
fetch('/api/state?token=' + encodeURIComponent(TOKEN)).then(r => r.json()).then(j => {
  if (j && j.ok) {
    document.getElementById('time').textContent = j.state.time || '';
    document.getElementById('sub').textContent = j.state.sub || '闹钟';
  }
});
document.getElementById('snoozeBtn').onclick = () => post('snooze');
document.getElementById('closeBtn').onclick = () => post('close');
</script>
</body>
</html>
"""


class RingWindow:
    """置顶响铃窗口：支持贪睡 5 分钟或关闭闹钟。"""

    SNOOZE_MINUTES = 5

    def __init__(self, root, at: datetime, co_name: str, on_close, on_snooze=None):
        self._root = root
        self._co_name = co_name
        self._on_close = on_close
        self._on_snooze = on_snooze
        self._closed = False
        sub = tr("{name} 起床了 · 共时闹钟", name=co_name) if co_name else tr("闹钟")
        self._ctrl = web_modal.open_custom_window(
            title=tr("闹钟"),
            html_provider=lambda tok: _RING_HTML.replace("__VARS__", web_modal.theme_css_vars()).replace("__TOKEN__", json.dumps(tok)),
            get_state=lambda: {"time": f"{at:%H:%M}", "sub": sub},
            handle_action=self._action,
            width=380,
            height=220,
            topmost=True,
            resizable=False,
            on_close=self._finish_close,
            thread_name="oit-alarm-ring",
        )

    def _action(self, body: dict, _ctrl: dict) -> dict:
        t = str(body.get("type") or "")
        if t == "snooze":
            self.snooze()
        elif t == "close":
            self.close()
        return {"ok": True}

    def snooze(self):
        if self._closed:
            return
        root = self._root
        co_name = self._co_name
        on_close = self._on_close
        on_snooze = self._on_snooze
        snooze_at = datetime.now() + timedelta(minutes=self.SNOOZE_MINUTES)
        self.close()
        prev_timer = getattr(root, "_oit_alarm_snooze_timer", None)
        if prev_timer is not None:
            try:
                prev_timer.cancel()
            except Exception:
                pass
        app = getattr(on_close, "__self__", None)

        def _fire():
            if app is not None:
                if getattr(app, "shutting_down", False):
                    return
                dm = getattr(app, "dm", None)
                if dm is not None and getattr(dm, "resetting", False):
                    return
                if hasattr(app, "_alarm_ring"):
                    if getattr(app, "_alarm_win", None) is None:
                        cb = getattr(app, "_on_main", None)
                        if callable(cb):
                            cb(lambda: app._alarm_ring({"at": snooze_at, "co": bool(co_name)}))
                        else:
                            app._alarm_ring({"at": snooze_at, "co": bool(co_name)})
                    return
            if callable(on_snooze):
                on_snooze(snooze_at)
                return
            RingWindow(root, snooze_at, co_name, on_close)

        t = threading.Timer(self.SNOOZE_MINUTES * 60, _fire)
        t.daemon = True
        try:
            root._oit_alarm_snooze_timer = t
        except Exception:
            pass
        t.start()
        toast.info(tr("闹钟已推迟 5 分钟（{at} 再响）。", at=f"{snooze_at:%H:%M}"))

    def _finish_close(self):
        if self._closed:
            return
        self._closed = True
        if callable(self._on_close):
            self._on_close()

    def close(self):
        if self._closed:
            return
        self._finish_close()
        if self._ctrl and callable(self._ctrl.get("close")):
            self._ctrl["close"]()

    def winfo_exists(self) -> bool:
        return not self._closed

    def lift(self):
        win = (self._ctrl or {}).get("win")
        if win is not None:
            win.lift()

    destroy = close


_CO_HTML = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<title>共时闹钟</title>
<style>
  :root { __VARS__ }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body { height: 100%; background: var(--bg); color: var(--text);
    font-family: "Microsoft YaHei UI", "Segoe UI", system-ui, sans-serif; font-size: 13.5px; }
  body { display: flex; flex-direction: column; padding: 18px 20px; gap: 12px; }
  .check { display: flex; align-items: center; gap: 8px; cursor: pointer; }
  .warn { color: var(--warn); font-size: 12.5px; }
  .devs { display: flex; flex-direction: column; gap: 6px; padding-left: 4px; }
  .title { font-weight: 700; }
  .foot { margin-top: auto; display: flex; justify-content: flex-end; }
  button.primary { border: 0; background: var(--accent-fill); color: var(--on-accent);
    border-radius: 8px; padding: 8px 18px; font: inherit; font-weight: 600; cursor: pointer; }
</style>
</head>
<body>
  <label class="check title"><input id="onCb" type="checkbox" /><span id="onLbl"></span></label>
  <div id="other" class="warn"></div>
  <div id="devWrap" class="devs">
    <div style="font-weight:700;margin-top:4px">响铃的设备</div>
    <div id="devList" class="devs"></div>
  </div>
  <div id="hint" class="warn"></div>
  <div class="foot"><button class="primary" id="closeBtn">关闭</button></div>
<script>
const TOKEN = __TOKEN__;
async function post(body) {
  const r = await fetch('/api/action?token=' + encodeURIComponent(TOKEN), {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)
  });
  return r.json();
}
function render(s) {
  document.getElementById('onLbl').textContent = '把「' + s.name + '」设为共时闹钟';
  document.getElementById('onCb').checked = !!s.on;
  document.getElementById('other').textContent = s.other_note || '';
  document.getElementById('hint').textContent = s.hint || '';
  document.getElementById('devWrap').style.display = s.on ? 'flex' : 'none';
  const list = document.getElementById('devList');
  list.replaceChildren();
  for (const d of (s.devices || [])) {
    const lab = document.createElement('label'); lab.className = 'check';
    const cb = document.createElement('input'); cb.type = 'checkbox'; cb.checked = !!d.checked;
    cb.onchange = async () => {
      const checked = [];
      list.querySelectorAll('input[type=checkbox]').forEach(el => { if (el.checked) checked.push(el.dataset.id); });
      await post({ type: 'devs', ids: checked });
      fetchState();
    };
    cb.dataset.id = d.id;
    const sp = document.createElement('span'); sp.textContent = d.label;
    lab.append(cb, sp); list.appendChild(lab);
  }
}
async function fetchState() {
  const r = await fetch('/api/state?token=' + encodeURIComponent(TOKEN));
  const j = await r.json();
  if (j && j.ok) render(j.state);
}
document.getElementById('onCb').onchange = async (e) => { await post({ type: 'toggle', on: e.target.checked }); fetchState(); };
document.getElementById('closeBtn').onclick = () => post({ type: 'close' });
fetchState();
</script>
</body>
</html>
"""


def open_co_alarm(_parent, comm):
    """把当前聊天对象设为共时闹钟，并选择响铃设备。"""
    pid = comm.pid
    if not pid:
        toast.warn(tr("先选一个聊天对象。"))
        return
    import comm as comm_mod
    name = comm_mod.persona_title(comm.persona_name())

    def _state() -> dict:
        on = comm.co_alarm_pid() == pid
        other = bool(comm.co_alarm_pid() and not on)
        hint = ""
        if on:
            if comm.wake_after(pid, datetime.now()) is None:
                hint = tr("这个对象的日程里没有起床时间，闹钟不会响。")
            elif not comm.co_alarm_devs():
                hint = tr("没有选响铃的设备：不会响。")
        mine = comm.device()
        chosen = set(comm.co_alarm_devs())
        devices = list(comm.devices() or [])
        if not devices and mine:
            devices = [(mine, tr("本机"))]
        return {
            "name": name,
            "on": on,
            "other_note": tr("现在的共时闹钟是「{name}」，打开会换成这个对象。", name=comm.co_alarm_name()) if other else "",
            "hint": hint,
            "devices": [
                {"id": did, "label": dname + (" (" + tr("本机") + ")" if did == mine else ""), "checked": did in chosen}
                for did, dname in devices
            ],
        }

    def _action(body: dict, ctrl: dict) -> dict:
        t = str(body.get("type") or "")
        if t == "toggle":
            comm.set_co_alarm(pid if body.get("on") else "")
            return {"ok": True}
        if t == "devs":
            comm.set_co_alarm_devs([str(x) for x in (body.get("ids") or [])])
            return {"ok": True}
        if t == "close":
            ctrl["close"]()
            return {"ok": True}
        return {"ok": False}

    web_modal.open_custom_window(
        title=tr("共时闹钟"),
        html_provider=lambda tok: _CO_HTML.replace("__VARS__", web_modal.theme_css_vars()).replace("__TOKEN__", json.dumps(tok)),
        get_state=_state,
        handle_action=_action,
        width=460,
        height=380,
        topmost=True,
        block=False,
        thread_name="oit-co-alarm",
    )
