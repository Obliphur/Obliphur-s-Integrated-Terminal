# -*- coding: utf-8 -*-
"""🎓 长期课程独立页面（WebView2 优先，无运行时自动回退 Tk，支持实时 MIDI 与每日交卷检验）。"""

from __future__ import annotations

import json
import queue
import threading
import tkinter as tk
from tkinter import ttk

import config
import music_midi_input
from config import COLORS
from course import (
    ALL_UNITS,
    MUSIC_STAGES,
    STAGE_EXAMS,
    format_inspection_prompt,
    generate_music_performance_session,
    generate_music_theory_session,
    generate_sight_reading,
    generate_stage_exam,
    get_course_store,
    get_stage_for_unit,
    get_unit_meta,
    grade_melody_playback,
    grade_performance_take,
    grade_rhythm_tap,
    grade_theory_session,
    list_stage_repertoire,
    load_repertoire_exercise,
)
from i18n import tr
from .course_web import _COURSE_HTML
from .webview2_host import LocalWebServer, WebView2Host, is_webview2_available


class CoursePage(tk.Frame):
    """独立长期课程页面（音乐素养 Stage 0：乐理与练耳 + 演奏与视奏）。"""

    def __init__(self, master, data_dir: str, comm=None, show_page=None):
        super().__init__(master, bg=COLORS["bg"])
        self.data_dir = str(data_dir)
        self.comm = comm
        self.show_page = show_page
        self.store = get_course_store(self.data_dir)

        self._destroyed = False
        self._visible = False
        self._use_webview = is_webview2_available()
        self._tk_built = False
        self._wv_host: WebView2Host | None = None
        self._wv_loading: tk.Label | None = None
        self._web_server: LocalWebServer | None = None
        self._ui_queue: queue.SimpleQueue = queue.SimpleQueue()
        self._ui_poll_job = None
        self._wv_show_job = None

        self._midi_lock = threading.Lock()
        self._midi_input = None
        self._midi_devices: list = []
        self._midi_active_key: str = ""
        self._midi_active_name: str = ""
        self._midi_error: str = ""

        self._pending_report_id: str | None = None
        self._pending_msg_len: int = 0
        self._reply_poll_job = None
        self._reply_poll_ticks: int = 0

        self.bind("<Destroy>", self._destroy, add="+")
        if self._use_webview:
            self._build_webview()
        else:
            self._build_tk()

    # ---- 线程安全 UI 调度 ----

    def _schedule_ui_poll(self):
        if self._destroyed:
            return
        if self._ui_poll_job is not None:
            try:
                self.after_cancel(self._ui_poll_job)
            except tk.TclError:
                pass
        self._ui_poll_job = self.after(30, self._drain_ui_queue)

    def _drain_ui_queue(self):
        self._ui_poll_job = None
        if self._destroyed:
            return
        while True:
            try:
                fn, args, done, box = self._ui_queue.get_nowait()
            except queue.Empty:
                break
            try:
                box["value"] = fn(*args)
            except Exception as exc:
                box["error"] = exc
            finally:
                done.set()
        if not self._destroyed:
            self._ui_poll_job = self.after(30, self._drain_ui_queue)

    def _call_on_ui(self, fn, *args, timeout: float = 5.0):
        if self._destroyed:
            raise RuntimeError("course page destroyed")
        if threading.current_thread() is threading.main_thread():
            return fn(*args)
        done = threading.Event()
        box: dict = {}
        self._ui_queue.put((fn, args, done, box))
        if not done.wait(timeout):
            raise TimeoutError("UI call timed out")
        if "error" in box:
            raise box["error"]
        return box.get("value")

    # ---- WebView2 宿主 ----

    def _build_webview(self):
        self._web_server = LocalWebServer(
            html_provider=lambda tok: _COURSE_HTML.replace("__TOKEN__", json.dumps(tok)),
            get_state=lambda: self._call_on_ui(self._build_web_state),
            handle_action=lambda body: self._call_on_ui(lambda: self._handle_web_action(body)),
            thread_name="oit-course-web",
        )
        self._schedule_ui_poll()
        self._wv_host = WebView2Host(
            self,
            bg=COLORS["bg"],
            on_ready=self._on_webview_ready,
            on_error=self._fallback_to_tk,
        )
        self._wv_host.pack(fill="both", expand=True)
        self._wv_loading = tk.Label(
            self,
            text=tr("正在加载长期课程…"),
            bg=COLORS["bg"],
            fg=COLORS["text_dim"],
            font=config.font("body"),
        )
        self._wv_loading.place(relx=0.5, rely=0.5, anchor="center")

    def _start_webview_after_show(self):
        self._wv_show_job = None
        if self._destroyed or not self._visible or not self._use_webview:
            return
        if self._wv_host is None or self._web_server is None:
            return
        url = self._web_server.start()
        self._wv_host.lift()
        self._wv_host.start(url)
        self._wv_host.set_visible(True)
        self.after(120, self._sync_webview_visible)
        self._web_server.notify("update")

    def _on_webview_ready(self):
        if self._wv_loading is not None:
            try:
                self._wv_loading.place_forget()
            except tk.TclError:
                pass
        if self._wv_host is not None:
            self._wv_host.set_visible(self._visible)
            if self._visible:
                self.after_idle(self._sync_webview_visible)
                self.after(200, self._sync_webview_visible)

    def _sync_webview_visible(self):
        if self._destroyed or not self._use_webview or self._wv_host is None:
            return
        self._wv_host.sync_bounds()
        self._wv_host.set_visible(self._visible)
        if self._visible:
            self._wv_host.notify_parent_moved()

    def _fallback_to_tk(self, _reason: str = ""):
        if self._destroyed or not self._use_webview:
            return
        self._use_webview = False
        if self._wv_host is not None:
            try:
                self._wv_host.close()
                self._wv_host.destroy()
            except Exception:
                pass
            self._wv_host = None
        if self._wv_loading is not None:
            try:
                self._wv_loading.destroy()
            except Exception:
                pass
            self._wv_loading = None
        if self._web_server is not None:
            try:
                self._web_server.stop()
            except Exception:
                pass
            self._web_server = None
        if not self._tk_built:
            self._build_tk()
        if self._visible:
            self.show()

    def _build_tk(self):
        if self._tk_built:
            return
        self._tk_built = True
        wrap = tk.Frame(self, bg=COLORS["bg"])
        wrap.pack(fill="both", expand=True, padx=24, pady=24)
        tk.Label(
            wrap, text=tr("🎓 长期课程 · 音乐素养 Stage 0"),
            bg=COLORS["bg"], fg=COLORS["text"], font=config.font("h1", bold=True),
        ).pack(anchor="w")
        self._tk_status = tk.Label(
            wrap, text=tr("当前环境未启用 WebView2，已切换为简版视图。"),
            bg=COLORS["bg"], fg=COLORS["text_dim"], font=config.font("body"),
        )
        self._tk_status.pack(anchor="w", pady=(8, 12))
        ttk.Button(wrap, text=tr("刷新课程状态"), command=self.refresh).pack(anchor="w")

    # ---- 实时 MIDI 管理（hide/destroy 时必须释放端口，不抢占录音弹窗） ----

    @staticmethod
    def _dev_key(dev) -> str:
        return f"{dev.backend}:{dev.device_id}"

    def _on_midi_event(self, status: int, key: int, value: int, ts: int):
        # 在 WinMM / WinRT 回调线程运行：绝不触碰 Tk，只推送给本地 SSE。
        srv = self._web_server
        if srv is not None:
            try:
                srv.notify("midi", {
                    "status": int(status),
                    "key": int(key),
                    "value": int(value),
                    "ts": int(ts),
                })
            except Exception:
                pass

    def _open_midi(self, device_key: str = ""):
        self._close_midi()
        try:
            devices = list(music_midi_input.input_devices())
        except Exception as exc:
            self._midi_devices = []
            self._midi_active_key = ""
            self._midi_active_name = ""
            self._midi_error = str(exc)
            return
        self._midi_devices = devices
        if not devices:
            self._midi_active_key = ""
            self._midi_active_name = ""
            self._midi_error = ""
            return
        target = None
        if device_key:
            for d in devices:
                if self._dev_key(d) == device_key:
                    target = d
                    break
        if target is None:
            target = devices[0]
        try:
            inp = music_midi_input.MidiInput(target.device_id, backend=target.backend, on_event=self._on_midi_event)
            with self._midi_lock:
                self._midi_input = inp
            self._midi_active_key = self._dev_key(target)
            self._midi_active_name = target.name
            self._midi_error = ""
        except Exception as exc:
            self._midi_active_key = ""
            self._midi_active_name = ""
            self._midi_error = str(exc)

    def _close_midi(self):
        with self._midi_lock:
            inp = self._midi_input
            self._midi_input = None
        if inp is not None:
            try:
                inp.close()
            except Exception:
                pass

    # ---- 页面生命周期 ----

    def show(self):
        self._visible = True
        self._open_midi(self._midi_active_key)
        self._sync_inspection_from_comm()
        if self._use_webview:
            if self._wv_show_job is not None:
                try:
                    self.after_cancel(self._wv_show_job)
                except tk.TclError:
                    pass
            self._wv_show_job = self.after(16, self._start_webview_after_show)
        else:
            self.refresh()

    def hide(self):
        self._visible = False
        self._close_midi()
        if self._wv_show_job is not None:
            try:
                self.after_cancel(self._wv_show_job)
            except tk.TclError:
                pass
            self._wv_show_job = None
        if self._use_webview and self._wv_host is not None:
            self._wv_host.set_visible(False)

    def refresh(self):
        if self._destroyed:
            return
        if self._use_webview and self._web_server is not None:
            self._web_server.notify("update")
        elif self._tk_built and hasattr(self, "_tk_status"):
            snap = self.store.snapshot()
            self._tk_status.config(
                text=tr("今日已完成 {n} 次课，最近报告：{r}",
                        n=len(snap.get("today_sessions") or []),
                        r=(snap.get("latest_report") or {}).get("summary_text") or tr("无"))
            )

    def _destroy(self, _event=None):
        if _event is not None and _event.widget is not self:
            return
        if self._destroyed:
            return
        self._destroyed = True
        self._visible = False
        self._close_midi()
        for job in (self._ui_poll_job, self._wv_show_job, self._reply_poll_job):
            if job is not None:
                try:
                    self.after_cancel(job)
                except tk.TclError:
                    pass
        if self._wv_host is not None:
            try:
                self._wv_host.close()
            except Exception:
                pass
        if self._web_server is not None:
            try:
                self._web_server.stop()
            except Exception:
                pass

    # ---- 状态与动作分发 ----

    def _build_web_state(self) -> dict:
        self._sync_inspection_from_comm()
        return {
            "theme": {
                "bg": COLORS.get("bg", "#0f131b"),
                "bg_card": COLORS.get("bg_card", "#171c28"),
                "border": COLORS.get("border", "#2a3346"),
                "text": COLORS.get("text", "#e6edf7"),
                "text_dim": COLORS.get("text_dim", "#8b97ad"),
                "accent": COLORS.get("accent", "#67d5f7"),
                "accent_fill": COLORS.get("accent_fill", "#2563eb"),
                "on_accent_fill": COLORS.get("on_accent_fill", "#ffffff"),
            },
            "stages": MUSIC_STAGES,
            "units": ALL_UNITS,
            "exams": STAGE_EXAMS,
            "exam": STAGE_EXAMS[0],
            "repertoire": list_stage_repertoire(),
            "snapshot": self.store.snapshot(),
            "midi": {
                "connected": self._midi_input is not None,
                "active_key": self._midi_active_key,
                "active_name": self._midi_active_name,
                "error": self._midi_error,
                "devices": [
                    {"key": self._dev_key(d), "name": d.name, "backend": d.backend}
                    for d in self._midi_devices
                ],
            },
        }

    def _persona_name(self) -> str:
        if self.comm is not None and hasattr(self.comm, "persona_name"):
            try:
                return str(self.comm.persona_name() or "Claudia")
            except Exception:
                pass
        return "Claudia"

    def _sync_inspection_from_comm(self):
        if not self._pending_report_id or self.comm is None:
            return
        msgs = getattr(self.comm, "messages", None) or []
        for m in msgs[self._pending_msg_len:]:
            if m.get("role") == "ai" and str(m.get("text") or "").strip():
                self.store.attach_inspection_reply(
                    self._pending_report_id,
                    str(m.get("text") or "").strip(),
                    persona=self._persona_name(),
                )
                self._pending_report_id = None
                return

    def _poll_inspection_reply(self):
        self._reply_poll_job = None
        if self._destroyed or not self._pending_report_id:
            return
        self._sync_inspection_from_comm()
        if not self._pending_report_id:
            self.refresh()
            return
        self._reply_poll_ticks += 1
        if self._reply_poll_ticks < 30:
            self._reply_poll_job = self.after(1500, self._poll_inspection_reply)

    def _handle_web_action(self, body: dict) -> dict:
        atype = str(body.get("type") or "")

        if atype == "reconnect_midi":
            self._open_midi(str(body.get("device_key") or ""))
            return {"ok": True}

        if atype == "clear_weak_item":
            self.store.clear_weak_item(str(body.get("id") or ""))
            return {"ok": True}

        if atype == "start_theory":
            unit_id = str(body.get("unit_id") or "0.1")
            weak = self.store.due_weak_items("theory", limit=3)
            sess = generate_music_theory_session(unit_id, weak_items=weak)
            return {"ok": True, "session": sess}

        if atype == "grade_rhythm_tap":
            res = grade_rhythm_tap(
                body.get("beats") or [],
                body.get("tapped_ms") or [],
                float(body.get("bpm") or 66.0),
            )
            return {"ok": True, **res}

        if atype == "grade_melody_playback":
            res = grade_melody_playback(
                body.get("expected") or [],
                body.get("played") or [],
            )
            return {"ok": True, **res}

        if atype == "finish_theory_session":
            unit_id = str(body.get("unit_id") or "0.1")
            results = body.get("results") or []
            graded = grade_theory_session(results, unit_id=unit_id)
            for wk in graded.get("weak_items") or []:
                self.store.record_weak_item(
                    "theory", unit_id, wk.get("kind", ""), wk.get("prompt", ""), wk.get("target") or {},
                )
            unit_meta = get_unit_meta(unit_id)
            self.store.record_session(
                track="theory",
                unit=unit_id,
                score=graded["score"],
                grade=graded["grade"],
                mode="lesson",
                hard_gate_failed=graded["hard_gate_failed"],
                breakdown=graded["breakdown"],
                highlights=graded["highlights"],
                weaknesses=graded["weaknesses"],
                skills=unit_meta.get("skills"),
            )
            return {"ok": True, "result": graded}

        if atype == "start_performance":
            unit_id = str(body.get("unit_id") or "0.1")
            mode = str(body.get("mode") or "lesson")
            if mode == "exam" or unit_id.endswith(".exam"):
                sess = generate_stage_exam(get_stage_for_unit(unit_id))
            else:
                sess = generate_music_performance_session(unit_id)
            return {"ok": True, "session": sess}

        if atype == "new_sight_reading":
            unit_id = str(body.get("unit_id") or "0.1")
            return {"ok": True, "exercise": generate_sight_reading(unit_id)}

        if atype == "start_fun_piece":
            piece_id = str(body.get("piece_id") or "")
            start_m = int(body.get("start_measure") or 1)
            num_m = int(body.get("num_measures") or 8)
            ex = load_repertoire_exercise(piece_id, start_measure=start_m, num_measures=num_m)
            if ex is None:
                return {"ok": False, "error": "piece_not_found"}
            return {
                "ok": True,
                "session": {
                    "unit_id": piece_id,
                    "title": ex["title"],
                    "piece_id": piece_id,
                    "start_measure": ex["start_measure"],
                    "total_measures": ex["total_measures"],
                    "exercises": [ex],
                },
            }

        if atype == "grade_performance_take":
            ex = body.get("exercise") or {}
            events = body.get("events") or []
            res = grade_performance_take(
                ex.get("notes") or [],
                events,
                target_bpm=float(ex.get("target_bpm") or 60.0),
                kind=str(ex.get("kind") or "repertoire"),
                articulation=str(ex.get("articulation") or "normal"),
                time_sig=str(ex.get("time_sig") or "4/4"),
            )
            return {"ok": True, "result": res}

        if atype == "finish_performance_session":
            unit_id = str(body.get("unit_id") or "0.1")
            mode = str(body.get("mode") or "lesson")
            takes = [t for t in (body.get("take_results") or []) if isinstance(t, dict)]
            if takes:
                avg = round(sum(float(t.get("score", 0)) for t in takes) / len(takes), 1)
                gates = list(dict.fromkeys(g for t in takes for g in (t.get("hard_gate_failed") or [])))
                hls = list(dict.fromkeys(h for t in takes for h in (t.get("highlights") or [])))[:3]
                wks = list(dict.fromkeys(w for t in takes for w in (t.get("weaknesses") or [])))[:3]
                if gates or avg < 75:
                    grade = "fail"
                elif avg >= 90 and all(t.get("grade") == "excellent" for t in takes):
                    grade = "excellent"
                else:
                    grade = "pass"
                bd = {
                    "pitch": round(sum(float((t.get("breakdown") or {}).get("pitch", 0)) for t in takes) / len(takes), 1),
                    "rhythm": round(sum(float((t.get("breakdown") or {}).get("rhythm", 0)) for t in takes) / len(takes), 1),
                    "touch": round(sum(float((t.get("breakdown") or {}).get("touch", 0)) for t in takes) / len(takes), 1),
                }
            else:
                avg, grade, gates, hls, wks, bd = 0.0, "fail", ["未完成任何曲目"], [], ["请至少录制一遍练习"], {}

            unit_meta = get_unit_meta(unit_id)
            ses = self.store.record_session(
                track="performance",
                unit=unit_id,
                score=avg,
                grade=grade,
                mode=mode,
                hard_gate_failed=gates,
                breakdown=bd,
                highlights=hls,
                weaknesses=wks,
                skills=unit_meta.get("skills"),
            )
            return {"ok": True, "session": ses}

        if atype == "preview_daily_report":
            rep = self.store.build_daily_report()
            if rep is None:
                return {"ok": False, "error": "no_sessions_today"}
            return {"ok": True, "report": rep, "prompt": format_inspection_prompt(rep)}

        if atype == "submit_daily_report":
            persona = self._persona_name()
            rep = self.store.submit_daily_report(persona=persona)
            if rep is None:
                return {"ok": False, "error": "no_sessions_today"}
            send_err = ""
            if self.comm is not None and hasattr(self.comm, "send"):
                try:
                    self._pending_msg_len = len(getattr(self.comm, "messages", []) or [])
                    self._pending_report_id = rep["id"]
                    send_err = str(self.comm.send(format_inspection_prompt(rep)) or "")
                    if not send_err:
                        self._reply_poll_ticks = 0
                        self._reply_poll_job = self.after(1500, self._poll_inspection_reply)
                except Exception as exc:
                    send_err = str(exc)
            return {"ok": True, "report": rep, "comm_error": send_err}

        return {"ok": False, "error": f"unknown_action:{atype}"}
