# -*- coding: utf-8 -*-
"""演奏评判用 MIDI 设备选择与录制弹窗（零 Tkinter，基于 pages.web_modal）。"""

from __future__ import annotations

import json
import threading

import music_midi_input
from i18n import tr
from . import web_modal

_HTML = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<title>录制 MIDI</title>
<style>
  :root { __VARS__ }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body { height: 100%; background: var(--bg); color: var(--text);
    font-family: "Microsoft YaHei UI", "Segoe UI", system-ui, sans-serif; font-size: 13.5px; }
  body { display: flex; flex-direction: column; padding: 18px 20px; gap: 12px; }
  .row { display: flex; gap: 8px; }
  select { flex: 1; border: 1px solid var(--border); background: var(--card); color: var(--text);
    border-radius: 8px; padding: 7px 10px; font: inherit; }
  .status { flex: 1; color: var(--dim); font-size: 13px; white-space: pre-wrap; }
  .foot { display: flex; justify-content: flex-end; gap: 8px; }
  button { border: 1px solid var(--border); background: var(--card); color: var(--text);
    border-radius: 8px; padding: 7px 14px; font: inherit; cursor: pointer; }
  button.primary { background: var(--accent-fill); border-color: var(--accent-fill); color: var(--on-accent); font-weight: 600; }
  button:disabled { opacity: 0.45; cursor: not-allowed; }
</style>
</head>
<body>
  <div class="row">
    <select id="dev"></select>
    <button id="scanBtn">刷新设备</button>
  </div>
  <div id="status" class="status">正在扫描 MIDI 设备…</div>
  <div class="foot">
    <button id="cancelBtn">取消</button>
    <button class="primary" id="recBtn">开始录制</button>
  </div>
<script>
const TOKEN = __TOKEN__;
let lastSig = '';
async function post(body) {
  const r = await fetch('/api/action?token=' + encodeURIComponent(TOKEN), {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)
  });
  return r.json();
}
function render(s) {
  const sel = document.getElementById('dev');
  const sig = JSON.stringify(s.devices || []);
  if (sig !== lastSig) {
    lastSig = sig;
    sel.replaceChildren();
    (s.devices || []).forEach((label, i) => {
      const o = document.createElement('option');
      o.value = String(i); o.textContent = label;
      sel.appendChild(o);
    });
  }
  sel.disabled = s.busy || s.scanning || s.recording || !s.devices.length;
  document.getElementById('scanBtn').disabled = s.busy || s.scanning || s.recording;
  const rb = document.getElementById('recBtn');
  rb.textContent = s.recording ? '停止录制' : '开始录制';
  rb.disabled = s.busy || s.scanning || (!s.recording && !s.devices.length);
  document.getElementById('status').textContent = s.status || '';
}
async function fetchState() {
  const r = await fetch('/api/state?token=' + encodeURIComponent(TOKEN));
  const j = await r.json();
  if (j && j.ok) render(j.state);
}
document.getElementById('scanBtn').onclick = async () => { await post({ type: 'scan' }); fetchState(); };
document.getElementById('recBtn').onclick = async () => {
  await post({ type: 'toggle', index: Number(document.getElementById('dev').value || 0) });
  fetchState();
};
document.getElementById('cancelBtn').onclick = () => post({ type: 'cancel' });
fetchState();
setInterval(fetchState, 150);
</script>
</body>
</html>
"""


class MidiInputDialog:
    """MIDI 输入设备选择与录制控制器（零 Tkinter，后台异步扫描与打开）。"""

    def __init__(self, _parent=None, *, auto_open: bool = True):
        self.recorder = None
        self.devices: list = []
        self.result = None
        self._closed = False
        self._busy = False
        self._scanning = False
        self._refresh_gen = 0
        self._open_gen = 0
        self._status = tr("正在扫描 MIDI 设备…")
        self._lock = threading.Lock()
        self._ctrl = None
        self._refresh()
        if auto_open:
            self._ctrl = web_modal.open_custom_window(
                title=tr("录制 MIDI"),
                html_provider=lambda tok: _HTML.replace("__VARS__", web_modal.theme_css_vars()).replace("__TOKEN__", json.dumps(tok)),
                get_state=self._state,
                handle_action=self._action,
                width=430,
                height=210,
                resizable=False,
                topmost=True,
                on_close=self._cleanup,
                thread_name="oit-midi-dlg",
            )

    def _device_labels(self) -> list[str]:
        return [
            f"{i + 1}. {tr('Windows MIDI: {name}').format(name=d.name)}"
            if getattr(d, "backend", "") == "winrt" else f"{i + 1}. {d.name}"
            for i, d in enumerate(self.devices)
        ]

    def _state(self) -> dict:
        with self._lock:
            rec = self.recorder
            status = self._status
            if rec is not None:
                try:
                    started, err = rec.status()
                    if err:
                        status = str(err)
                    else:
                        status = tr("正在录制 MIDI…") if started else tr("等待第一个音符…")
                except Exception as exc:
                    status = str(exc)
            return {
                "devices": self._device_labels(),
                "busy": self._busy,
                "scanning": self._scanning,
                "recording": rec is not None,
                "status": status,
            }

    def _refresh(self):
        with self._lock:
            if self._closed or self._busy or self.recorder is not None:
                return
            self._refresh_gen += 1
            gen = self._refresh_gen
            self._scanning = True
            self.devices = []
            self._status = tr("正在扫描 MIDI 设备…")

        def worker():
            try:
                devices = music_midi_input.input_devices()
                msg = "" if devices else tr("未找到 MIDI 输入设备。")
                bt = music_midi_input.BLUETOOTH_MIDI_STATUS
            except (OSError, music_midi_input.MidiInputError) as exc:
                devices = []
                msg = tr("无法读取 MIDI 输入设备: {error}").format(error=exc)
                bt = music_midi_input.BLUETOOTH_MIDI_STATUS
            with self._lock:
                if self._closed or gen != self._refresh_gen or self._busy or self.recorder is not None:
                    return
                self._scanning = False
                self.devices = devices
                self._status = msg or bt

        threading.Thread(target=worker, daemon=True, name="OIT-midi-scan").start()

    def _start(self, index: int):
        with self._lock:
            if self._closed or self._busy or self.recorder is not None:
                return
            if index < 0 or index >= len(self.devices):
                return
            device = self.devices[index]
            self._busy = True
            self._open_gen += 1
            gen = self._open_gen
            self._status = tr("正在打开 MIDI 设备…")

        def worker():
            rec = None
            err = None
            try:
                rec = music_midi_input.MidiInput(device.device_id, backend=device.backend)
            except (OSError, music_midi_input.MidiInputError) as exc:
                err = exc
            with self._lock:
                if self._closed or gen != self._open_gen:
                    if rec is not None:
                        try:
                            rec.close()
                        except Exception:
                            pass
                    return
                self._busy = False
                if err is not None:
                    self._status = str(err)
                else:
                    self.recorder = rec
                    self._status = tr("等待第一个音符…")

        threading.Thread(target=worker, daemon=True, name="OIT-midi-open").start()

    def _stop(self):
        with self._lock:
            rec = self.recorder
        if rec is None:
            return
        try:
            data = rec.finish()
        except music_midi_input.MidiInputError as exc:
            self._close_recorder()
            with self._lock:
                self._status = str(exc)
            return
        self.result = data
        self._close_recorder()
        if self._ctrl and callable(self._ctrl.get("close")):
            self._ctrl["close"]()

    def _action(self, body: dict, ctrl: dict) -> dict:
        t = str(body.get("type") or "")
        if t == "scan":
            self._refresh()
            return {"ok": True}
        if t == "toggle":
            if self.recorder is not None:
                self._stop()
            else:
                self._start(int(body.get("index") or 0))
            return {"ok": True}
        if t == "cancel":
            self.result = None
            ctrl["close"]()
            return {"ok": True}
        return {"ok": False}

    def _close_recorder(self):
        with self._lock:
            rec = self.recorder
            self.recorder = None
        if rec is not None:
            try:
                rec.close()
            except Exception:
                pass

    def _cleanup(self):
        with self._lock:
            self._closed = True
            self._refresh_gen += 1
            self._open_gen += 1
        self._close_recorder()

    def wait(self):
        done = (self._ctrl or {}).get("done")
        if done is not None:
            done.wait()
        return self.result

    def destroy(self):
        self._cleanup()
        if self._ctrl and callable(self._ctrl.get("close")):
            self._ctrl["close"]()


def record_midi(parent=None):
    """打开 MIDI 录制窗并等待结果返回。"""
    return MidiInputDialog(parent).wait()
