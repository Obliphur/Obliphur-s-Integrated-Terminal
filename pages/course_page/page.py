# -*- coding: utf-8 -*-
"""长期课程独立页面宿主（WebView2 优先，无运行时自动回退 Tk，支持实时 MIDI、分离式 /api/meta 与每日交卷检验）。"""

from __future__ import annotations

import json
import os
import queue
import threading
import time
import tkinter as tk
import urllib.parse
from tkinter import ttk

import ai_assist
import config
import music_midi_input
import music_piano_samples
from config import COLORS
from course import (
    ALL_UNITS,
    DIM_LABELS,
    ENG_DIM_LABELS,
    ENG_EXAMS,
    ENG_RUBRIC_DIMS,
    ENG_STAGES,
    ENG_UNITS,
    GaokaoBiologyStore,
    GaokaoChemistryStore,
    GaokaoChineseStore,
    GaokaoEnglishStore,
    GaokaoPhysicsStore,
    LIT_EXAMS,
    LIT_GENRES,
    LIT_RUBRIC_DIMS,
    LIT_STAGES,
    LIT_UNITS,
    MUSIC_STAGES,
    OEPMathStore,
    STAGE_EXAMS,
    get_course_ai_store,
    get_course_registry,
    get_course_store,
    list_stage_repertoire,
)
from course.gaokao_rubric import remember_exercise
from i18n import tr
from ..course_web import _COURSE_HTML
from ..webview2_host import LocalWebServer, WebView2Host, is_webview2_available
from .handlers_ai import _AIHandlersMixin
from .handlers_builtin import _BuiltinHandlersMixin
from .handlers_gaokao import _GaokaoHandlersMixin
from .handlers_report import _ReportHandlersMixin

_ALL_AI_ROLES = (
    "teacher",
    "generator",
    "verifier",
    "evaluator",
    "compressor",
    "vision_reader",
    "image_generator",
)
_AI_ROLE_LABELS = {
    "teacher": "主教师（负责讲授、批改与答疑）",
    "generator": "出题模型（独立负责出题与知识索引）",
    "verifier": "检验模型（完整解题、生成解析并修正题目，可选）",
    "evaluator": "过程评估",
    "compressor": "记忆压缩",
    "vision_reader": "视觉读图（转写手写稿）",
    "image_generator": "生图模型（题目配图，可选）",
}

_MAX_GEN_LOG_BYTES = 512 * 1024


class CoursePage(_BuiltinHandlersMixin, _GaokaoHandlersMixin, _AIHandlersMixin, _ReportHandlersMixin, tk.Frame):
    """独立长期课程页面（内置三科 + 高考六科 + 统一主教师）。"""

    def __init__(self, master, data_dir: str, comm=None, show_page=None, coread_getter=None, sync=None, on_exit=None, toggle_sidebar=None):
        super().__init__(master, bg=COLORS["bg"])
        self.data_dir = str(data_dir)
        self.comm = comm
        self.show_page = show_page
        self.coread_getter = coread_getter
        self.sync = sync
        self.on_exit = on_exit
        self.toggle_sidebar = toggle_sidebar
        self.store = get_course_store(self.data_dir)
        self.registry = get_course_registry()
        self.ai_store = get_course_ai_store(self.data_dir)
        try:
            from course.attempt_media import AttemptMediaStore
            self.attempt_media = AttemptMediaStore(self.data_dir)
        except Exception:
            self.attempt_media = None
        self.oep_math = OEPMathStore(self.data_dir, course_store=self.store)
        self.gaokao_physics = GaokaoPhysicsStore(self.data_dir, course_store=self.store)
        self.gaokao_chinese = GaokaoChineseStore(self.data_dir, course_store=self.store)
        self.gaokao_chemistry = GaokaoChemistryStore(self.data_dir, course_store=self.store)
        self.gaokao_biology = GaokaoBiologyStore(self.data_dir, course_store=self.store)
        self.gaokao_english = GaokaoEnglishStore(self.data_dir, course_store=self.store)
        if self.attempt_media is not None:
            for _st in (
                self.oep_math,
                self.gaokao_physics,
                self.gaokao_chinese,
                self.gaokao_chemistry,
                self.gaokao_biology,
                self.gaokao_english,
            ):
                if hasattr(_st, "attach_media_store"):
                    try:
                        _st.attach_media_store(self.attempt_media)
                    except Exception:
                        pass
        self._teacher_jobs_lock = threading.Lock()
        self._teacher_jobs: dict[str, dict] = {}
        self._inspection_lock = threading.Lock()
        self._static_meta_bytes: bytes | None = None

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
        self._midi_gen = 0
        self._midi_input = None
        self._midi_devices: list = []
        self._midi_active_key: str = ""
        self._midi_active_name: str = ""
        self._midi_error: str = ""

        self._pending_report_id: str | None = None
        self._pending_msg_len: int = 0
        self._reply_poll_job = None
        self._reply_poll_ticks: int = 0

        self._lit_jobs_lock = threading.Lock()
        self._lit_jobs: dict[str, dict] = {}
        self._eng_jobs_lock = threading.Lock()
        self._eng_jobs: dict[str, dict] = {}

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
        handled = 0
        while True:
            try:
                fn, args, done, box = self._ui_queue.get_nowait()
            except queue.Empty:
                break
            handled += 1
            try:
                box["value"] = fn(*args)
            except Exception as exc:
                box["error"] = exc
            finally:
                done.set()
        if not self._destroyed:
            delay = 30 if (self._visible or handled) else 250
            self._ui_poll_job = self.after(delay, self._drain_ui_queue)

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

    @staticmethod
    def _build_static_meta() -> dict:
        """返回只读静态课程目录（阶段/单元/曲库/评分维度），由前端通过 /api/meta 一次性拉取缓存。"""
        from course.stage0_content import STAGE0_CONTENT, unit_sort_key
        from course.practice_spec import list_practice_modes, practice_duration_profile
        from course.trial_access import trial_only

        trial = trial_only()
        stage0_catalog = {}
        for cid, content in STAGE0_CONTENT.items():
            raw_units = content.get("units") or {}
            ordered_ids = sorted(raw_units.keys(), key=unit_sort_key)
            units = []
            for uid in ordered_ids:
                u_raw = raw_units[uid]
                dur = practice_duration_profile(
                    cid, uid,
                    int(u_raw.get("estimated_minutes") or 30),
                    int(u_raw.get("recommended_sessions") or 2),
                )
                units.append({
                    "unit_id": uid,
                    "title": u_raw.get("title", ""),
                    "objective": u_raw.get("objective", ""),
                    "estimated_minutes": dur["study_minutes"],
                    "study_minutes": dur["study_minutes"],
                    "practice_minutes": dur["practice_minutes"],
                    "recommended_sessions": dur["recommended_sessions"],
                    "recommended_practice_sessions": dur["recommended_practice_sessions"],
                    "benchmark_ref": u_raw.get("benchmark_ref", ""),
                    "independent_ids": [
                        str(t.get("id") or "") for t in (u_raw.get("independent_tasks") or []) if isinstance(t, dict) and t.get("id")
                    ],
                })
            exam = content.get("exam") or {}
            stage0_catalog[cid] = {
                "default_unit": ordered_ids[0] if ordered_ids else "0.1",
                "course": cid,
                "version": content.get("version", ""),
                "total_units": len(units),
                "units": units,
                "exam": {
                    "unit_id": "0.exam",
                    "title": exam.get("title", ""),
                    "objective": exam.get("objective", ""),
                    "benchmark_ref": exam.get("benchmark_ref", ""),
                },
            }
        return {
            "stage0_trial_only": trial,
            "stage0_catalog": stage0_catalog,
            "practice_modes": list_practice_modes(),
            "stages": [s for s in MUSIC_STAGES if not trial or int(s.get("stage", 0)) == 0],
            "units": [u for u in ALL_UNITS if not trial or int(u.get("stage", 0)) == 0],
            "exams": [e for _, e in sorted(STAGE_EXAMS.items()) if not trial or int(e.get("stage", 0)) == 0],
            "exam": next((e for _, e in sorted(STAGE_EXAMS.items()) if not trial or int(e.get("stage", 0)) == 0), next(iter(STAGE_EXAMS.values()))),
            "repertoire": [r for r in list_stage_repertoire() if not trial or int(r.get("stage", 0)) == 0],
            "lit_meta": {
                "genres": LIT_GENRES,
                "stages": [s for s in LIT_STAGES if not trial or int(s.get("stage", 0)) == 0],
                "units": [u for u in LIT_UNITS if not trial or int(u.get("stage", 0)) == 0],
                "exams": [e for e in LIT_EXAMS if not trial or int(e.get("stage", 0)) == 0],
                "dims": LIT_RUBRIC_DIMS,
                "dim_labels": DIM_LABELS,
            },
            "eng_meta": {
                "stages": [s for s in ENG_STAGES if not trial or int(s.get("stage", 0)) == 0],
                "units": [u for u in ENG_UNITS if not trial or int(u.get("stage", 0)) == 0],
                "exams": [e for e in ENG_EXAMS if not trial or int(e.get("stage", 0)) == 0],
                "dims": ENG_RUBRIC_DIMS,
                "dim_labels": ENG_DIM_LABELS,
            },
        }

    def _serve_extra_get(self, path: str):
        if path == "/api/meta":
            if self._static_meta_bytes is None:
                self._static_meta_bytes = json.dumps(
                    {"ok": True, "meta": self._build_static_meta()},
                    ensure_ascii=False,
                ).encode("utf-8")
            return 200, self._static_meta_bytes, "application/json; charset=utf-8"
        if path.startswith("/api/course_media/"):
            import urllib.parse
            parsed_m = urllib.parse.urlsplit(path)
            sha = parsed_m.path[len("/api/course_media/"):].strip("/").lower()
            if len(sha) != 64 or not all(c in "0123456789abcdef" for c in sha):
                return 400, b'{"ok":false,"error":"invalid_sha"}', "application/json; charset=utf-8"
            if self.attempt_media is None:
                return 404, b'{"ok":false,"error":"media_store_unavailable"}', "application/json; charset=utf-8"
            qs_m = urllib.parse.parse_qs(parsed_m.query or "")
            variant = str((qs_m.get("variant") or qs_m.get("kind") or ["orig"])[0] or "orig").strip().lower()
            if variant not in ("orig", "thumb", "cache"):
                variant = "orig"
            tier = str((qs_m.get("tier") or [""])[0] or "").strip()[:120]
            if variant == "cache" and not tier:
                return 404, b'{"ok":false,"error":"tier_required"}', "application/json; charset=utf-8"
            try:
                res = self.attempt_media.read_bytes(sha, kind=variant, tier=tier)
            except TypeError:
                try:
                    res = self.attempt_media.read_bytes(sha, variant=variant)
                except Exception:
                    res = None
            except Exception:
                res = None
            if isinstance(res, tuple):
                data, ctype = res[0], (res[1] or "image/jpeg")
            else:
                data, ctype = res, ""
            if not data:
                return 404, b'{"ok":false,"error":"not_found"}', "application/json; charset=utf-8"
            if not ctype:
                ctype = "image/jpeg"
                if data[:8] == b"\x89PNG\r\n\x1a\n":
                    ctype = "image/png"
                elif data[:4] == b"RIFF" and data[8:12] == b"WEBP":
                    ctype = "image/webp"
                elif data[:6] in (b"GIF87a", b"GIF89a"):
                    ctype = "image/gif"
            return 200, data, ctype
        if path.startswith("/piano/") and path.endswith(".mp3"):
            stem = path[len("/piano/"):-4]
            if stem.isdigit():
                sp = music_piano_samples.sample_path(int(stem))
                if sp:
                    with open(sp, "rb") as f:
                        return 200, f.read(), "audio/mpeg"
        return None

    def _log_course_gen(self, atype: str, body: dict, res: dict, elapsed: float):
        """记录每次课程题目/索引生成的耗时、模型与结果到 course_gen.log（超过 512KB 自动轮转）。"""
        try:
            log_path = os.path.join(self.data_dir, "course_gen.log")
            if os.path.isfile(log_path) and os.path.getsize(log_path) > _MAX_GEN_LOG_BYTES:
                try:
                    os.replace(log_path, log_path + ".1")
                except OSError:
                    pass
            ts = time.strftime("%Y-%m-%d %H:%M:%S")
            ok = bool((res or {}).get("ok"))
            err = str((res or {}).get("error") or "")
            mid = str((body or {}).get("module_id") or "")
            subj = str((body or {}).get("subject") or "")
            prof = self._ai_profile("generator") or {}
            model = str(prof.get("model") or prof.get("config_id") or prof.get("provider") or "none")
            line = f"[{ts}] {atype} subj={subj} mod={mid} model={model} elapsed={elapsed:.2f}s ok={ok}"
            if err:
                line += f" error={err}"
            with open(log_path, "a", encoding="utf-8") as fh:
                fh.write(line + "\n")
        except Exception:
            pass

    def _dispatch_web_action(self, body: dict) -> dict:
        """纯数据/网络/模型/IO 类操作直接在 HTTP 工作线程执行，避免阻塞 Tkinter UI 线程。"""
        atype = str((body or {}).get("type") or "")
        bg_prefixes = (
            "oep_", "phys_", "chn_", "chem_", "bio_", "gke_",
            "ai_", "ext_", "camera_", "practice_", "lesson_",
            "training_", "report_",
        )
        bg_actions = (
            "eng_speak", "eng_voices", "eng_voice_save", "set_basic_mode", "set_module_targets", "set_course_enabled",
            "set_adaptive_teaching",
            "add_trigger", "remove_trigger", "lit_list_coread_books", "lit_fetch_coread_page",
            "export_course_archive", "course_media_upload", "course_media_stats",
            "course_media_clear_cache", "vision_traces",
            "music_practice_generate", "submit_daily_report",
            "lit_submit_daily_report", "eng_submit_daily_report",
        )
        is_gen = atype.endswith("_generate_exercise") or atype.endswith("_generate_index")
        t0 = time.monotonic()
        if atype.startswith(bg_prefixes) or atype in bg_actions:
            res = self._handle_web_action(body)
        else:
            res = self._call_on_ui(lambda: self._handle_web_action(body), timeout=15.0)
        if is_gen:
            self._log_course_gen(atype, body or {}, res, time.monotonic() - t0)
        return res

    def _build_webview(self):
        self._web_server = LocalWebServer(
            html_provider=lambda tok: _COURSE_HTML.replace("__TOKEN__", json.dumps(tok)).replace("__TOKEN_RAW__", urllib.parse.quote(tok)),
            get_state=self._build_live_web_state,
            handle_action=self._dispatch_web_action,
            thread_name="oit-course-web",
            max_body_bytes=32 * 1024 * 1024,
            extra_get=self._serve_extra_get,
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
        if self._ui_poll_job is not None:
            try:
                self.after_cancel(self._ui_poll_job)
            except Exception:
                pass
            self._ui_poll_job = None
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
        btn_row = tk.Frame(wrap, bg=COLORS["bg"])
        btn_row.pack(anchor="w")
        ttk.Button(btn_row, text=tr("← 返回"), command=self._exit_course_page).pack(side="left", padx=(0, 8))
        ttk.Button(btn_row, text=tr("刷新课程状态"), command=self.refresh).pack(side="left")

    def _exit_course_page(self):
        if callable(self.on_exit):
            self.on_exit()
        elif callable(self.show_page):
            self.show_page("timer")

    # ---- 实时 MIDI 管理 ----

    @staticmethod
    def _dev_key(dev) -> str:
        return f"{dev.backend}:{dev.device_id}"

    def _on_midi_event(self, status: int, key: int, value: int, ts: int):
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

    def _open_midi(self, device_key: str = "", *, expected_gen: int | None = None):
        with self._midi_lock:
            if expected_gen is not None and self._midi_gen != expected_gen:
                return
            self._midi_gen += 1
            gen = self._midi_gen
            old_inp = self._midi_input
            self._midi_input = None
        if old_inp is not None:
            try:
                old_inp.close()
            except Exception:
                pass
        try:
            devices = list(music_midi_input.input_devices())
        except Exception as exc:
            with self._midi_lock:
                if gen == self._midi_gen:
                    self._midi_devices = []
                    self._midi_active_key = ""
                    self._midi_active_name = ""
                    self._midi_error = str(exc)
            return
        with self._midi_lock:
            if gen != self._midi_gen or self._destroyed:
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
        except Exception as exc:
            with self._midi_lock:
                if gen == self._midi_gen:
                    self._midi_active_key = ""
                    self._midi_active_name = ""
                    self._midi_error = str(exc)
            return
        displaced = None
        with self._midi_lock:
            if gen != self._midi_gen or self._destroyed:
                displaced = inp
            else:
                displaced = self._midi_input
                self._midi_input = inp
                self._midi_active_key = self._dev_key(target)
                self._midi_active_name = target.name
                self._midi_error = ""
        if displaced is not None:
            try:
                displaced.close()
            except Exception:
                pass

    def _close_midi(self):
        with self._midi_lock:
            self._midi_gen += 1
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
        if self.store.snapshot().get("active_course", "music") == "music":
            with self._midi_lock:
                self._midi_gen += 1
                gen = self._midi_gen
                key = self._midi_active_key

            def _open_bg():
                self._open_midi(key, expected_gen=gen)
                if not self._destroyed and self._visible and self._use_webview and self._web_server is not None:
                    try:
                        self._web_server.notify("update")
                    except Exception:
                        pass

            threading.Thread(target=_open_bg, daemon=True, name="OIT-course-midi").start()
        else:
            self._close_midi()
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

    # ---- AI 配置、状态组装与学习画像 ----

    def _coread_service(self):
        if not callable(self.coread_getter):
            return None
        try:
            svc = self.coread_getter()
            if svc is not None and svc.refresh() == "ready":
                return svc
        except Exception:
            pass
        return None

    def _oit_ai_config(self):
        if self.comm is not None and getattr(self.comm, "ai", None) is not None:
            return self.comm.ai
        try:
            return ai_assist.AIConfig(os.path.join(self.data_dir, "ai_config.json"))
        except Exception:
            return None

    @staticmethod
    def _prune_jobs(jobs: dict[str, dict], max_size: int = 40) -> None:
        if len(jobs) <= max_size:
            return
        finished = [k for k, v in jobs.items() if (v or {}).get("status") != "running"]
        for k in finished[:max(0, len(jobs) - max_size)]:
            jobs.pop(k, None)
        while len(jobs) > max_size:
            jobs.pop(next(iter(jobs)), None)

    def _oit_public_model_config(self) -> dict:
        cfg = self._oit_ai_config()
        course_roles = (self.ai_store.public_model_config().get("roles") or {})
        profiles = []
        main_id = None
        if cfg is not None:
            try:
                main_id = cfg._visible_default() if hasattr(cfg, "_visible_default") else cfg.provider
                order = list(getattr(cfg, "order", None) or getattr(cfg, "profiles", {}).keys())
                names = getattr(cfg, "names", {}) or {}
                for cid in order:
                    if hasattr(cfg, "_visible") and not cfg._visible(cid):
                        continue
                    prof = cfg.profile(cid)
                    if not isinstance(prof, dict):
                        continue
                    profiles.append({
                        "id": cid,
                        "label": str(names.get(cid) or prof.get("model") or cid),
                        "protocol": str(prof.get("kind") or prof.get("preset") or prof.get("provider") or "openai"),
                        "base_url": str(prof.get("base_url") or ""),
                        "model": str(prof.get("model") or ""),
                        "has_key": bool(prof.get("api_key") or ai_assist.is_cli_profile(prof)),
                    })
            except Exception:
                pass
        return {
            "source": "oit",
            "profiles": profiles,
            "main": main_id,
            "roles": {r: course_roles.get(r) for r in _ALL_AI_ROLES},
            "role_labels": dict(_AI_ROLE_LABELS),
        }

    def _ai_profile(self, role: str = "evaluator") -> dict | None:
        cfg = self._oit_ai_config()
        assigned_roles = (self.ai_store.public_model_config().get("roles") or {})
        assigned = str(assigned_roles.get(role) or "").strip()
        if role == "verifier" and not assigned:
            # 检验模型可选：未明确设置时直接跳过题目检验，不跟随默认模型。
            return None
        if role == "image_generator":
            if not assigned:
                return None
            if cfg is not None and assigned in getattr(cfg, "profiles", {}):
                try:
                    prof = cfg.profile(assigned)
                    if isinstance(prof, dict):
                        if ai_assist.is_cli_profile(prof):
                            return None
                        ai_assist.check_profile(prof)
                        return prof
                except Exception:
                    return None
            return self.ai_store.resolve_role_profile("image_generator")
        if cfg is not None:
            try:
                if assigned and assigned in getattr(cfg, "profiles", {}):
                    prof = cfg.profile(assigned)
                    if isinstance(prof, dict):
                        if role == "vision_reader" and prof.get("supports_vision") is False:
                            prof = None
                    if isinstance(prof, dict):
                        if ai_assist.is_cli_profile(prof):
                            return prof
                        try:
                            ai_assist.check_profile(prof)
                            return prof
                        except Exception:
                            pass
            except Exception:
                pass
        if role == "verifier":
            # 配置已分配但健康检查失败时必须视为未配置，保留命题模型生成完整解析。
            # resolve_role_profile 只能检查字段完整性，不能证明 endpoint/model 可调用。
            if cfg is None:
                try:
                    return self.ai_store.resolve_role_profile(role)
                except Exception:
                    pass
            return None
        if role == "vision_reader":
            if hasattr(self.ai_store, "resolve_role_profile"):
                try:
                    rp = self.ai_store.resolve_role_profile(role)
                    if isinstance(rp, dict) and rp.get("supports_vision") is not False:
                        return rp
                except Exception:
                    pass
        if cfg is not None:
            try:
                prof = cfg.profile()
                if isinstance(prof, dict):
                    if ai_assist.is_cli_profile(prof):
                        return prof
                    try:
                        ai_assist.check_profile(prof)
                        return prof
                    except Exception:
                        pass
            except Exception:
                pass
        if self.comm is not None:
            try:
                prof = self.comm.main_profile() if hasattr(self.comm, "main_profile") else None
                if isinstance(prof, dict):
                    if ai_assist.is_cli_profile(prof):
                        return prof
                    try:
                        ai_assist.check_profile(prof)
                        return prof
                    except Exception:
                        if prof.get("api_key") or prof.get("base_url"):
                            return prof
            except Exception:
                pass

        return self.ai_store.resolve_role_profile(role)

    def _resolve_role_profiles(self, role: str) -> list[dict]:
        """解析某角色可用的模型列表（优先使用 ai_store.resolve_role_profiles）。"""
        vision_strict = role == "vision_reader"

        def _filter_profiles(items: list) -> list[dict]:
            out = [p for p in items if isinstance(p, dict)]
            if vision_strict:
                out = [p for p in out if p.get("supports_vision") is not False]
            return out

        if hasattr(self.ai_store, "resolve_role_profiles"):
            try:
                res = self.ai_store.resolve_role_profiles(role)
                if isinstance(res, list) and res:
                    filtered = _filter_profiles(res)
                    if filtered:
                        return filtered
            except Exception:
                pass
        prof = self._ai_profile(role)
        return _filter_profiles([prof]) if isinstance(prof, dict) else []

    def _vision_grading_profiles(self) -> dict:
        """聚合批改、复核与读图角色档案；批改与复核统一交给主教师。"""
        primary = self._ai_profile("teacher")
        vision_reader = self._ai_profile("vision_reader") or primary
        if isinstance(vision_reader, dict) and vision_reader.get("supports_vision") is False:
            vision_reader = None
        return {
            "vision_reader": vision_reader,
            "teacher": primary,
            "secondary_profiles": [],
            "arbiter_profile": primary if (isinstance(primary, dict) and primary.get("supports_vision") is not False) else None,
        }

    def _media_url(self, sha: str, variant: str = "orig") -> str:
        s = str(sha or "").strip().lower()
        if not s:
            return ""
        return f"/api/course_media/{s}?variant={urllib.parse.quote(variant)}"

    def _handle_course_media_action(self, atype: str, body: dict) -> dict | None:
        """处理课程作答图片上传、存储统计、缓存清理与视觉链路诊断轨迹。"""
        if atype == "course_media_upload":
            if self.attempt_media is None:
                return {"ok": False, "error": "媒体存储未就绪（course.attempt_media 尚未加载）。"}
            try:
                data_url = str(body.get("data_url") or body.get("image_data_url") or body.get("image") or "").strip()
                b64_raw = str(body.get("bytes_b64") or "").strip()
                kind = str(body.get("kind") or "answer").strip() or "answer"
                meta = body.get("meta") if isinstance(body.get("meta"), dict) else {}
                if kind and "role" not in meta:
                    meta = {**meta, "role": kind}
                if data_url:
                    if hasattr(self.attempt_media, "put_data_url"):
                        ref = self.attempt_media.put_data_url(data_url, meta=meta)
                    else:
                        return {"ok": False, "error": "媒体存储缺少 put_data_url 接口。"}
                elif b64_raw:
                    import base64
                    raw_bytes = base64.b64decode(b64_raw)
                    mime = str(body.get("mime") or "image/jpeg")
                    ref = self.attempt_media.put_bytes(raw_bytes, mime=mime, meta=meta)
                else:
                    return {"ok": False, "error": "缺少图片数据。"}
                if not isinstance(ref, dict):
                    ref = {"id": str(ref or ""), "sha256": str(ref or "")}
                sha = str(ref.get("sha256") or ref.get("id") or ref.get("hash") or "").strip().lower()
                thumb_sha = str(ref.get("thumb_sha256") or ref.get("thumb_hash") or sha).strip().lower()
                out_ref = dict(ref)
                out_ref.setdefault("sha256", sha)
                out_ref.setdefault("id", sha)
                thumb_url = self._media_url(thumb_sha or sha, "thumb")
                orig_url = self._media_url(sha, "orig")
                out_ref["thumb_url"] = thumb_url
                out_ref["orig_url"] = orig_url
                return {"ok": True, "image_ref": out_ref, "thumb_url": thumb_url, "orig_url": orig_url}
            except Exception as exc:
                return {"ok": False, "error": f"图片上传落盘失败：{exc}"}

        if atype == "course_media_stats":
            if self.attempt_media is None:
                return {"ok": False, "error": "媒体存储未就绪。"}
            try:
                stats = self.attempt_media.storage_stats()
                return {"ok": True, "stats": stats}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if atype == "course_media_clear_cache":
            if self.attempt_media is None:
                return {"ok": False, "error": "媒体存储未就绪。"}
            try:
                res = self.attempt_media.clear_cache()
                return {"ok": True, "cleared": res}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if atype == "vision_traces":
            try:
                from course import vision_pipeline
                limit = int(body.get("limit") or 50)
                traces = vision_pipeline.recent_traces(limit=limit) if hasattr(vision_pipeline, "recent_traces") else []
                return {"ok": True, "traces": traces}
            except Exception as exc:
                return {"ok": False, "error": f"读取视觉轨迹失败：{exc}", "traces": []}
        return None

    def _attach_track_guidance(self, comp: dict, course_id: str, subj_snap: dict | None) -> dict | None:
        """为课程轨道快照附加跨章节素养教学指导（0 次模型请求，不读取旧版课时掌握度）。"""
        if not isinstance(subj_snap, dict):
            return subj_snap
        track = subj_snap.get("course_track")
        if not isinstance(track, dict):
            return subj_snap
        try:
            from course.learning_report import build_competency_teaching_guidance

            ch_id = str(track.get("module_id") or subj_snap.get("selected_module") or subj_snap.get("active_module_id") or "")
            track["competency_teaching_guidance"] = build_competency_teaching_guidance(comp, course_id, ch_id)
        except Exception:
            track.setdefault("competency_teaching_guidance", "")
        return subj_snap

    def _build_live_web_state(self) -> dict:
        """轻量级动态状态（不含 ~55KB 静态目录，由前端通过 /api/meta 一次性缓存合并）。"""
        self._sync_inspection_from_comm()
        snap = self.store.snapshot()
        lit_snap = snap.get("literature") or self.store.literature_snapshot()
        eng_snap = snap.get("english") or self.store.english_snapshot()
        comp_state = self.store.get_competency_state() if hasattr(self.store, "get_competency_state") else {}
        oep_st = self._attach_track_guidance(comp_state, "oep", self.oep_math.snapshot())
        phys_st = self._attach_track_guidance(comp_state, "physics", self.gaokao_physics.snapshot())
        chn_st = self._attach_track_guidance(comp_state, "chinese", self.gaokao_chinese.snapshot())
        chem_st = self._attach_track_guidance(comp_state, "chemistry", self.gaokao_chemistry.snapshot())
        bio_st = self._attach_track_guidance(comp_state, "biology", self.gaokao_biology.snapshot())
        gke_st = self._attach_track_guidance(comp_state, "gaokao_english", self.gaokao_english.snapshot())
        # 仅在开启自适应教学时计算当前学科建议，失败不阻断原课程。
        adaptive_on = self.store.adaptive_teaching_enabled()
        active = snap.get("active_course", "music")
        stage0_next = {}
        if adaptive_on:
            try:
                from course.adaptive_planner import course_plan, next_step
                if active in ("music", "literature", "english"):
                    stage0_next[active] = course_plan(active, self.store, competency=comp_state)["recommended_next"]
                else:
                    subject = {"oep": oep_st, "physics": phys_st, "chinese": chn_st, "chemistry": chem_st,
                               "biology": bio_st, "gaokao_english": gke_st}.get(active)
                    track = (subject or {}).get("course_track")
                    if track and (step := next_step(active, track, comp_state)):
                        track["next_step"] = step
            except (KeyError, TypeError, ValueError, AttributeError):
                pass
        enabled_set = set(self.store.enabled_courses())
        if oep_st.get("enabled"):
            enabled_set.add("oep")
        with self._midi_lock:
            midi_info = {
                "connected": self._midi_input is not None,
                "active_key": self._midi_active_key,
                "active_name": self._midi_active_name,
                "error": self._midi_error,
                "devices": [
                    {"key": self._dev_key(d), "name": d.name, "backend": d.backend}
                    for d in list(self._midi_devices)
                ],
            }
        return {
            "theme": config.web_theme_payload("course"),
            "question_prompt_title": tr("出题提示词"),
            "question_prompt_label": tr("出题提示词（选填）"),
            "practice_changed": tr("题目或队列已变化，请重新进入刷题。"),
            "resume": self.store.resumes(),
            "active_course": snap.get("active_course", "music"),
            "adaptive_teaching": adaptive_on,
            "dev_mode": config.dev_mode_enabled(),
            "courses_catalog": self.registry.list_dicts(enabled_courses=enabled_set),
            "oep": oep_st,
            "physics": phys_st,
            "chinese": chn_st,
            "chemistry": chem_st,
            "biology": bio_st,
            "gaokao_english": gke_st,
            "ai_models": self._oit_public_model_config(),
            "teacher_style": self.ai_store.get_teacher_style(),
            "ai_context": self.ai_store.context_snapshot(course=snap.get("active_course", "music")),
            "triggers": self.store.list_triggers(),
            "external_problems": self.ai_store.list_external_problems(),
            "due_expressions_count": len(self.store.due_expressions(limit=20)),
            "snapshot": snap,
            "lit_snapshot": lit_snap,
            "eng_snapshot": eng_snap,
            "stage0_next": stage0_next,
            "stage0_trial_ready": {
                cid: self.store.stage0_trial_exam_ready(cid)
                for cid in ("music", "literature", "english")
            },
            "stage0_trial_summary": {
                cid: self.store.stage0_trial_completion_summary(cid)
                for cid in ("music", "literature", "english")
            },
            "stage0_trial_metrics": {
                cid: self.store.stage0_trial_metrics(cid)
                for cid in ("music", "literature", "english")
            },
            "has_ai": self._ai_profile() is not None,
            "coread_ready": self._coread_service() is not None,
            "piano_samples": music_piano_samples.piano_samples_status(),
            "midi": midi_info,
        }

    def _build_web_state(self) -> dict:
        """完整状态快照（合并静态目录与动态状态，兼容直接 Python 调用及自检）。"""
        return {**self._build_static_meta(), **self._build_live_web_state()}

    def _persona_name(self) -> str:
        if self.comm is not None and hasattr(self.comm, "persona_name"):
            try:
                return str(self.comm.persona_name() or "Claudia")
            except Exception:
                pass
        return "Claudia"

    def _sync_inspection_from_comm(self):
        with self._inspection_lock:
            rep_id = self._pending_report_id
            start_idx = self._pending_msg_len
            if not rep_id or self.comm is None:
                return
            msgs = list(getattr(self.comm, "messages", None) or [])
            found_text = ""
            for m in msgs[start_idx:]:
                if isinstance(m, dict) and m.get("role") == "ai" and str(m.get("text") or "").strip():
                    found_text = str(m.get("text") or "").strip()
                    break
            if not found_text:
                return
            self._pending_report_id = None
        self.store.attach_inspection_reply(
            rep_id,
            found_text,
            persona=self._persona_name(),
        )

    def _build_learner_summary(self, course: str) -> str:
        """汇总当前学科的阶段、薄弱短板、错题与最近课次（覆盖全部 9 门学科），自动注入主教师上下文。"""
        lines: list[str] = []
        try:
            if course == "literature":
                snap = self.store.literature_snapshot()
                lines.append(f"当前阶段：Stage {snap.get('stage', 0)}，偏好体裁：{snap.get('preferred_genre', 'free')}")
                shelf = snap.get("bookshelf") or []
                ab = next((b for b in shelf if b.get("id") == snap.get("active_book_id")), None) or (shelf[0] if shelf else None)
                if ab:
                    lines.append(f"当前在读：《{ab.get('title', '')}》 {ab.get('current_chapter', '')}")
                weak = snap.get("weak_items") or []
                recent = (snap.get("recent_sessions") or [])[:3]
            elif course == "english":
                snap = self.store.english_snapshot()
                lines.append(f"当前阶段：Stage {snap.get('stage', 0)}")
                weak = snap.get("weak_items") or []
                recent = (snap.get("recent_sessions") or [])[:3]
            elif course == "music":
                snap = self.store.snapshot()
                lines.append(f"当前阶段：Stage {snap.get('stage', 0)}")
                weak = snap.get("weak_items") or []
                recent = (snap.get("recent_sessions") or [])[:3]
            else:
                gstore = self._practice_store(course)
                ch_id = ""
                if gstore is not None and hasattr(gstore, "learner_summary_text"):
                    g_text = gstore.learner_summary_text()
                    if g_text:
                        lines.append(g_text)
                    try:
                        gsnap = gstore.snapshot()
                        ch_id = str(gsnap.get("selected_module") or gsnap.get("active_module_id") or "")
                    except Exception:
                        ch_id = ""
                if hasattr(self.store, "get_competency_state"):
                    from course.learning_report import build_competency_teaching_guidance

                    guidance = build_competency_teaching_guidance(
                        self.store.get_competency_state(),
                        course,
                        ch_id,
                    )
                    if guidance:
                        lines.append(guidance)
                weak = []
                recent = []
            if weak:
                w_str = "；".join(f"{w.get('prompt', '')}(错{w.get('wrong_count', 1)}次)" for w in weak[:5])
                lines.append(f"近期薄弱项：{w_str}")
            if recent:
                r_str = "；".join(f"{s.get('date', '')} {s.get('unit', '')} {s.get('score', 0)}分({s.get('grade', '')})" for s in recent)
                lines.append(f"最近课次：{r_str}")
            trgs = self.store.list_triggers(course=course, limit=8)
            if trgs:
                t_str = "；".join(f"线索「{t.get('cue', '')}」→ 策略「{t.get('strategy', '')}」" for t in trgs)
                lines.append(f"教师维护的思维触发点（Trigger）：{t_str}")
        except Exception:
            pass
        return "\n".join(lines)

    def _dispatch_daily_inspection(self, rep: dict, prompt_text: str, *, course: str, ephemeral_ctx: str = "") -> str:
        """优先投递给主聊天人设；若未连接 comm，则回退由课程统一主教师模型生成点评并存档。"""
        if self.comm is not None and hasattr(self.comm, "send"):
            def _send_via_comm() -> str:
                comm_err = ""
                try:
                    with self._inspection_lock:
                        self._pending_msg_len = len(getattr(self.comm, "messages", []) or [])
                        self._pending_report_id = rep["id"]
                    try:
                        attachment = str(prompt_text or "").strip()
                        if ephemeral_ctx:
                            attachment += "\n\n[\u8bfe\u7a0b\u539f\u6587\u53c2\u8003]\n" + str(ephemeral_ctx).strip()
                        if hasattr(self.comm, "set_course_review_draft"):
                            self.comm.set_course_review_draft(attachment)
                            comm_err = str(self.comm.send("") or "")
                        else:
                            comm_err = str(self.comm.send(prompt_text, reading_context=ephemeral_ctx) or "")
                    except TypeError:
                        comm_err = str(self.comm.send(prompt_text) or "")
                    if not comm_err:
                        self._reply_poll_ticks = 0
                        if self._reply_poll_job:
                            try:
                                self.after_cancel(self._reply_poll_job)
                            except Exception:
                                pass
                        self._reply_poll_job = self.after(1500, self._poll_inspection_reply)
                        return ""
                except Exception as exc:
                    comm_err = str(exc)
                with self._inspection_lock:
                    self._pending_report_id = ""
                return comm_err

            if threading.current_thread() is threading.main_thread():
                send_err = _send_via_comm()
            else:
                try:
                    send_err = self._call_on_ui(_send_via_comm, timeout=10.0)
                except Exception as exc:
                    send_err = str(exc)
            if not send_err:
                return ""
        else:
            send_err = ""

        prof = self._ai_profile("teacher")
        if prof is None:
            return send_err

        desc = self.registry.get(course)
        course_label = desc.name if desc else course
        full_prompt = prompt_text + (f"\n\n【临时原文参考】\n{ephemeral_ctx}" if ephemeral_ctx else "")

        def _run_teacher_inspect():
            try:
                res = self.ai_store.ask_teacher(
                    course=course,
                    course_label=course_label,
                    prompt=full_prompt,
                    fallback_profile=prof,
                    media_store=getattr(self, "attempt_media", None),
                )
                reply_text = str((res.get("exchange") or {}).get("reply") or "").strip()
                if reply_text:
                    self.store.attach_inspection_reply(rep["id"], reply_text, persona="主教师")
                    srv = self._web_server
                    if srv is not None and not self._destroyed:
                        srv.notify("update")
            except Exception:
                pass

        threading.Thread(target=_run_teacher_inspect, daemon=True, name="OIT-course-inspect").start()
        return ""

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

    def _practice_store(self, subject: str):
        return {
            "oep": self.oep_math, "physics": self.gaokao_physics,
            "chinese": self.gaokao_chinese, "chemistry": self.gaokao_chemistry,
            "biology": self.gaokao_biology, "gaokao_english": self.gaokao_english,
        }.get(subject)

    def _confirm_practice_exercise(self, course: str, module_id: str, exercise_id: str = "") -> dict | None:
        store = self._practice_store(course)
        if store is None or not exercise_id:
            return None
        mid = module_id or store.snapshot().get("selected_module")
        return store.confirm_exercise(mid, exercise_id=exercise_id)

    def _apply_lesson_teacher_outcome(
        self,
        course: str,
        module_id: str,
        lesson_id: str,
        *,
        passed: bool,
        note: str = "",
    ) -> dict | None:
        store = self._practice_store(course)
        if store is None or not lesson_id:
            return None
        mid = module_id or store.snapshot().get("selected_module")
        if passed:
            return store.complete_lesson(mid, lesson_id, passed_by="teacher", note=note)
        if note:
            return store.save_lesson_note(mid, lesson_id, note)
        return None

    def _image_review_profiles(self) -> list[dict]:
        """配图截图检验优先用检验模型，没有检验模型时回退到可用的视觉模型。"""
        profiles: list[dict] = []
        for role in ("verifier", "vision_reader", "teacher", "generator", "evaluator"):
            try:
                prof = self._ai_profile(role)
            except Exception:
                prof = None
            if isinstance(prof, dict) and prof:
                profiles.append(prof)
        return profiles

    def _verify_exercise(self, exercise: dict | None, subject: str) -> dict | None:
        if not isinstance(exercise, dict):
            return exercise
        from course.question_media_review import (
            _has_question_media,
            prepare_diagram_screenshot,
            review_question_images,
        )

        out = dict(exercise)
        # 工具绘图先实际渲染并截成图片，后续检验、阅卷与主教师都查看同一张截图。
        if str(out.get("diagram_svg") or "").strip():
            try:
                out = prepare_diagram_screenshot(
                    out,
                    getattr(self, "attempt_media", None),
                    subject=str(subject or ""),
                )
            except Exception as exc:
                raise RuntimeError(f"题目配图截图失败，拒绝返回未核验题目：{str(exc)[:300]}") from exc

        # 检验模型可选：未设置时跳过题目内容检验。
        verifier = self._ai_profile("verifier")
        if isinstance(verifier, dict) and verifier:
            try:
                from course.course_ai import verify_and_correct_exercise
                corrected = verify_and_correct_exercise(
                    verifier,
                    out,
                    subject=subject,
                    media_store=getattr(self, "attempt_media", None),
                )
                if isinstance(corrected, dict):
                    out = dict(corrected)
                if not str(out.get("solution") or "").strip():
                    raise RuntimeError("检验模型未返回完整解析，拒绝返回空解析题目。")
            except Exception as exc:
                prev_v = out.get("verification") if isinstance(out.get("verification"), dict) else {}
                out["verification"] = {
                    **prev_v,
                    "status": "error",
                    "ok": False,
                    "error": str(exc)[:300] or "核验异常",
                }
                if not str(out.get("solution") or "").strip():
                    raise RuntimeError("检验模型调用失败且题目没有完整解析，拒绝返回空解析题目。") from exc

        # verifier 可能返回新的 diagram_svg，必须重新截图后再统一核验；任何题图都不能绕过核验。
        if str(out.get("diagram_svg") or "").strip():
            try:
                out = prepare_diagram_screenshot(
                    out,
                    getattr(self, "attempt_media", None),
                    subject=str(subject or ""),
                )
            except Exception as exc:
                raise RuntimeError(f"修正后的题目配图截图失败，拒绝返回未核验题目：{str(exc)[:300]}") from exc
        if _has_question_media(out):
            try:
                out = review_question_images(
                    out,
                    subject=str(subject or ""),
                    reviewer_profiles=self._image_review_profiles(),
                    image_gen_profile=self._ai_profile("image_generator"),
                    media_store=getattr(self, "attempt_media", None),
                )
                image_status = str((out.get("image_verification") or {}).get("status") or "")
                if image_status in {"failed_unverified", "error", "screenshot_failed", "failed"}:
                    raise RuntimeError("题目配图未通过视觉核验，拒绝返回未核验题目。")
            except Exception as exc:
                raise RuntimeError(f"题目配图核验失败，拒绝返回未核验题目：{str(exc)[:300]}") from exc

        if out == exercise:
            return out
        store = self._practice_store(subject)
        mid = exercise.get("module_id")
        if store is None or not mid:
            return out
        with store._lock:
            current = store._state["exercises"].get(mid)
            candidates = list(current) if isinstance(current, list) else [current]
            candidates.extend(store._state.get("exercise_queue", {}).get(mid, []))
            for item in candidates:
                if not item or item.get("id") != exercise["id"]:
                    continue
                if not (item.get("submitted") or item.get("evaluated_at") or item.get("teacher_confirmed")):
                    for removed in ("diagram_svg", "question_image_refs", "question_images"):
                        if removed not in out and removed in item:
                            item.pop(removed, None)
                    diff = {k: v for k, v in out.items() if v != item.get(k)}
                    if out.get("verification") and not item.get("verification"):
                        diff.setdefault("verification", out["verification"])
                    item.update(diff)
                    remember_exercise(store._state, item, correction=True)
                    store._save()
                return dict(item)
        return out

    def _handle_web_action(self, body: dict) -> dict:
        atype = str((body or {}).get("type") or "")
        if atype in {"start_theory", "reroll_theory_phase", "finish_theory_session", "start_performance",
                     "new_sight_reading", "start_fun_piece", "finish_performance_session", "lit_start_session",
                     "lit_submit_session", "eng_start_placement", "eng_submit_placement", "eng_start_drill",
                     "eng_submit_drill", "eng_start_writing", "eng_submit_writing"}:
            from course.trial_access import trial_only, unit_is_open

            course_id = "music" if atype in {"start_theory", "reroll_theory_phase", "finish_theory_session",
                                             "start_performance", "new_sight_reading", "start_fun_piece",
                                             "finish_performance_session"} else ("literature" if atype.startswith("lit_") else "english")
            unit_id = str((body or {}).get("unit_id") or (body or {}).get("unit") or "")
            payload = (body or {}).get("payload") or {}
            if isinstance(payload, dict):
                unit_id = unit_id or str(payload.get("unit_id") or payload.get("unit") or "")
            session = (body or {}).get("session") or {}
            if isinstance(session, dict):
                unit_id = unit_id or str(session.get("unit_id") or session.get("unit") or "")
            if atype in {"eng_start_placement", "eng_submit_placement"} and trial_only():
                return {"ok": False, "error": "英语试用期暂不开放跨阶段摸底，请从 Stage 0 开始。"}
            if unit_id and not unit_is_open(course_id, unit_id):
                return {"ok": False, "error": "试用期仅开放 Stage 0。"}
        for handler in (self._handle_course_media_action, self._handle_builtin_action, self._handle_gaokao_action, self._handle_ai_action, self._handle_report_action):
            res = handler(atype, body)
            if res is not None:
                return res
        return {"ok": False, "error": f"unknown_action:{atype}"}
