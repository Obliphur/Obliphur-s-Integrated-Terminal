"""演奏评判用的 MIDI 设备选择和录制。"""

import queue
import threading
import tkinter as tk
from tkinter import ttk

import config
from i18n import tr
import music_midi_input
from pages.widgets import Modal, COLORS


class MidiInputDialog(Modal):
    def __init__(self, parent):
        super().__init__(parent, tr("录制 MIDI"), width=config.scaled(420), height=config.scaled(225))
        self.recorder = None
        self.poll = None
        self.devices = []
        self._closed = False
        self._busy = False
        self._scanning = False
        self._refresh_gen = 0
        self._open_gen = 0
        self._ui_queue = queue.SimpleQueue()
        self._ui_poll = None

        row = ttk.Frame(self.body)
        row.pack(fill="x", pady=(4, 12))
        self.device = ttk.Combobox(row, state="readonly", exportselection=False)
        self.device.pack(side="left", fill="x", expand=True)
        self.scan = ttk.Button(row, text=tr("刷新设备"), command=self._refresh)
        self.scan.pack(side="right", padx=(8, 0))
        self.status = tk.Label(self.body, bg=COLORS["bg"], fg=COLORS["text"], anchor="w",
                               font=config.font("body"), wraplength=config.scaled(360), justify="left")
        self.status.pack(fill="x")

        self.record = ttk.Button(self.buttons, text=tr("开始录制"), style="Accent.TButton", command=self._start)
        self.record.pack(side="right")
        ttk.Button(self.buttons, text=tr("取消"), command=self.cancel).pack(side="right", padx=(0, 8))
        self.bind("<Destroy>", self._destroyed, add="+")
        self._refresh()

    def _safe_after(self, callback):
        if self._closed:
            return False
        self._ui_queue.put(callback)
        return True

    def _start_ui_poll(self):
        if self._closed or self._ui_poll is not None:
            return
        try:
            self._ui_poll = self.after(20, self._drain_ui)
        except (tk.TclError, RuntimeError):
            self._ui_poll = None

    def _drain_ui(self):
        self._ui_poll = None
        if self._closed:
            return
        while True:
            try:
                callback = self._ui_queue.get_nowait()
            except queue.Empty:
                break
            try:
                callback()
            except tk.TclError:
                return
        if not self._closed and (self._busy or self._scanning):
            self._start_ui_poll()

    def _alive(self):
        if self._closed:
            return False
        try:
            return bool(self.winfo_exists())
        except tk.TclError:
            return False

    def _refresh(self):
        if self._closed or self._busy or self.recorder is not None:
            return
        self._refresh_gen += 1
        gen = self._refresh_gen
        self._scanning = True
        self.devices = []
        self.device.set("")
        self.device["values"] = []
        self.device.config(state="disabled")
        self.scan.config(state="disabled")
        self.record.config(state="disabled")
        self.status.config(text=tr("正在扫描 MIDI 设备…"))
        self._start_ui_poll()

        def worker():
            bt_status = ""
            try:
                devices = music_midi_input.input_devices()
                message = "" if devices else tr("未找到 MIDI 输入设备.")
                bt_status = music_midi_input.BLUETOOTH_MIDI_STATUS
            except (OSError, music_midi_input.MidiInputError) as error:
                devices = []
                message = tr("无法读取 MIDI 输入设备: {error}").format(error=error)
                bt_status = music_midi_input.BLUETOOTH_MIDI_STATUS
            self._safe_after(lambda: self._on_refresh_done(gen, devices, message, bt_status))

        threading.Thread(target=worker, daemon=True, name="OIT-midi-scan").start()

    def _on_refresh_done(self, gen, devices, message, bt_status):
        if not self._alive() or gen != self._refresh_gen or self._busy or self.recorder is not None:
            return
        self._scanning = False
        self.devices = devices
        # 序号区分 Windows 返回同名的端口。
        self.device["values"] = [
            f"{i + 1}. {tr('Windows MIDI: {name}').format(name=device.name)}"
            if device.backend == "winrt" else f"{i + 1}. {device.name}"
            for i, device in enumerate(self.devices)
        ]
        self.scan.config(state="normal")
        self.device.config(state="readonly")
        if self.devices:
            self.device.current(0)
        else:
            self.device.set("")
        self.record.config(state="normal" if self.devices else "disabled")
        self.status.config(text=message or bt_status)

    def _start(self):
        if self._closed or self._busy or self.recorder is not None:
            return
        index = self.device.current()
        if index < 0 or index >= len(self.devices):
            return
        device = self.devices[index]
        self._busy = True
        self._open_gen += 1
        gen = self._open_gen
        self.scan.config(state="disabled")
        self.device.config(state="disabled")
        self.record.config(state="disabled")
        self.status.config(text=tr("正在打开 MIDI 设备…"))
        self._start_ui_poll()

        def worker():
            recorder = None
            error = None
            try:
                recorder = music_midi_input.MidiInput(device.device_id, backend=device.backend)
            except (OSError, music_midi_input.MidiInputError) as exc:
                error = exc

            def apply():
                if not self._alive() or gen != self._open_gen:
                    if recorder is not None:
                        try:
                            recorder.close()
                        except Exception:
                            pass
                    return
                self._on_open_done(recorder, error)

            if not self._safe_after(apply) and recorder is not None:
                try:
                    recorder.close()
                except Exception:
                    pass

        threading.Thread(target=worker, daemon=True, name="OIT-midi-open").start()

    def _on_open_done(self, recorder, error):
        self._busy = False
        if error is not None:
            self.scan.config(state="normal")
            self.device.config(state="readonly")
            self.record.config(state="normal" if self.devices else "disabled")
            self.status.config(text=str(error))
            return
        self.recorder = recorder
        self.record.config(state="normal", text=tr("停止录制"), command=self._stop)
        self._update_status()

    def _update_status(self):
        self.poll = None
        if self.recorder is None:
            return
        started, error = self.recorder.status()
        if error:
            self._stop()
            return
        self.status.config(text=tr("正在录制 MIDI…") if started else tr("等待第一个音符…"))
        self.poll = self.after(100, self._update_status)

    def _stop(self):
        if self.poll is not None:
            self.after_cancel(self.poll)
            self.poll = None
        if self.recorder is None:
            return
        try:
            data = self.recorder.finish()
        except music_midi_input.MidiInputError as error:
            self._close_recorder()
            self.status.config(text=str(error))
            self.scan.config(state="normal")
            self.device.config(state="readonly")
            self.record.config(text=tr("开始录制"), command=self._start)
        else:
            self.finish(data)

    def _close_recorder(self):
        if self.recorder is not None:
            self.recorder.close()
            self.recorder = None

    def _destroyed(self, event):
        if event.widget is self:
            self._closed = True
            self._refresh_gen += 1
            self._open_gen += 1
            if self.poll is not None:
                self.after_cancel(self.poll)
                self.poll = None
            if self._ui_poll is not None:
                try:
                    self.after_cancel(self._ui_poll)
                except (tk.TclError, RuntimeError):
                    pass
                self._ui_poll = None
            while True:
                try:
                    callback = self._ui_queue.get_nowait()
                except queue.Empty:
                    break
                try:
                    callback()
                except Exception:
                    pass
            self._close_recorder()


def record_midi(parent):
    """关闭录制窗后把键盘与鼠标控制交还给评判窗。"""
    try:
        return MidiInputDialog(parent).wait()
    finally:
        if parent.winfo_exists():
            parent.grab_set()
