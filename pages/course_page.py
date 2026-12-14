# -*- coding: utf-8 -*-
"""🎓 长期课程独立页面（WebView2 优先，无运行时自动回退 Tk，支持实时 MIDI 与每日交卷检验）。"""

from __future__ import annotations

import base64
import json
import os
import queue
import re
import threading
import time
import tkinter as tk
import uuid
from tkinter import ttk

import ai_assist
import config
import music_midi_input
import music_piano_samples
from config import COLORS
from course.gaokao_rubric import remember_exercise
from course import (
    ALL_UNITS,
    CourseAIStore,
    CourseDescriptor,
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
    classify_grade,
    format_english_inspection_prompt,
    format_inspection_prompt,
    format_literature_inspection_prompt,
    generate_english_drill_session,
    generate_english_exemplar_local,
    generate_english_exemplar_with_ai,
    generate_english_writing_session,
    generate_exemplar_local,
    generate_exemplar_with_ai,
    generate_literature_session,
    generate_music_performance_session,
    generate_music_theory_session,
    generate_placement_test,
    generate_sight_reading,
    generate_stage_exam,
    get_course_ai_store,
    get_course_registry,
    get_course_store,
    get_eng_unit_meta,
    get_lit_unit_meta,
    get_stage_for_unit,
    get_unit_meta,
    grade_english_drill_session,
    grade_english_writing_local,
    grade_english_writing_with_ai,
    grade_literature_local,
    grade_literature_with_ai,
    grade_melody_playback,
    grade_performance_take,
    grade_placement_test,
    grade_rhythm_tap,
    grade_theory_session,
    list_stage_repertoire,
    load_repertoire_exercise,
    make_chat_fn,
    recommend_books_local,
    recommend_books_with_ai,
)
from i18n import tr
from .course_web import _COURSE_HTML
from .webview2_host import LocalWebServer, WebView2Host, is_webview2_available


class CoursePage(tk.Frame):
    """独立长期课程页面（音乐素养 Stage 0：乐理与练耳 + 演奏与视奏）。"""

    def __init__(self, master, data_dir: str, comm=None, show_page=None, coread_getter=None, sync=None):
        super().__init__(master, bg=COLORS["bg"])
        self.data_dir = str(data_dir)
        self.comm = comm
        self.show_page = show_page
        self.coread_getter = coread_getter
        self.sync = sync
        self.store = get_course_store(self.data_dir)
        self.registry = get_course_registry()
        self.ai_store = get_course_ai_store(self.data_dir)
        self.oep_math = OEPMathStore(self.data_dir, course_store=self.store)
        self.gaokao_physics = GaokaoPhysicsStore(self.data_dir, course_store=self.store)
        self.gaokao_chinese = GaokaoChineseStore(self.data_dir, course_store=self.store)
        self.gaokao_chemistry = GaokaoChemistryStore(self.data_dir, course_store=self.store)
        self.gaokao_biology = GaokaoBiologyStore(self.data_dir, course_store=self.store)
        self.gaokao_english = GaokaoEnglishStore(self.data_dir, course_store=self.store)
        self._teacher_jobs_lock = threading.Lock()
        self._teacher_jobs: dict[str, dict] = {}
        self._inspection_lock = threading.Lock()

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
            # 页面可见且活跃时保持 30ms 响应；隐藏在后台时降频到 250ms 减少 Tk 主线程空转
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

    def _serve_extra_get(self, path: str):
        if path.startswith("/piano/") and path.endswith(".mp3"):
            stem = path[len("/piano/"):-4]
            if stem.isdigit():
                sp = music_piano_samples.sample_path(int(stem))
                if sp:
                    with open(sp, "rb") as f:
                        return 200, f.read(), "audio/mpeg"
        return None

    def _log_course_gen(self, atype: str, body: dict, res: dict, elapsed: float):
        """记录每次课程题目/索引生成的耗时、模型与结果到 course_gen.log，方便排查失败原因。"""
        try:
            log_path = os.path.join(self.data_dir, "course_gen.log")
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
        """纯数据/网络/模型类操作直接在 HTTP 工作线程执行，避免阻塞 Tkinter UI 线程导致 UI call timed out。"""
        atype = str((body or {}).get("type") or "")
        bg_prefixes = ("oep_", "phys_", "chn_", "chem_", "bio_", "gke_", "ai_", "ext_", "camera_", "practice_")
        is_gen = atype.endswith("_generate_exercise") or atype.endswith("_generate_index")
        t0 = time.monotonic()
        if atype.startswith(bg_prefixes) or atype in ("eng_speak", "set_basic_mode", "set_module_targets", "set_course_enabled", "add_trigger", "remove_trigger"):
            res = self._handle_web_action(body)
        else:
            res = self._call_on_ui(lambda: self._handle_web_action(body), timeout=15.0)
        if is_gen:
            self._log_course_gen(atype, body or {}, res, time.monotonic() - t0)
        return res

    def _build_webview(self):
        self._web_server = LocalWebServer(
            html_provider=lambda tok: _COURSE_HTML.replace("__TOKEN__", json.dumps(tok)),
            get_state=self._build_web_state,
            handle_action=self._dispatch_web_action,
            thread_name="oit-course-web",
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
        if self.store.snapshot().get("active_course", "music") == "music":
            self._open_midi(self._midi_active_key)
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

    # ---- 状态与动作分发 ----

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
        """限制内存任务表上限，优先淘汰已完成/出错的旧任务，避免长期运行内存泄漏。"""
        if len(jobs) <= max_size:
            return
        finished = [k for k, v in jobs.items() if (v or {}).get("status") != "running"]
        for k in finished[:max(0, len(jobs) - max_size)]:
            jobs.pop(k, None)
        while len(jobs) > max_size:
            jobs.pop(next(iter(jobs)), None)

    def _oit_public_model_config(self) -> dict:
        """读取 OIT 全局 AIConfig 配置列表，叠加课程内角色分配（不再单独维护 API Key）。"""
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
            "roles": {r: course_roles.get(r) for r in ("teacher", "generator", "verifier", "evaluator", "compressor")},
            "role_labels": {
                "teacher": "授课教师（仅讲授与答疑，不负责出题）",
                "generator": "出题模型（独立负责出题与知识索引）",
                "verifier": "独立验证",
                "evaluator": "过程评估",
                "compressor": "记忆压缩",
            },
        }

    def _ai_profile(self, role: str = "evaluator") -> dict | None:
        # 1. 优先按课程角色分配从 OIT 全局 AIConfig 读取对应配置
        cfg = self._oit_ai_config()
        if cfg is not None:
            try:
                assigned = (self.ai_store.public_model_config().get("roles") or {}).get(role)
                if assigned and assigned in getattr(cfg, "profiles", {}):
                    prof = cfg.profile(assigned)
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
        # 2. 回退到 OIT 全局主配置 / 沟通配置
        if self.comm is not None:
            try:
                prof = self.comm.profile(isolated=True) if hasattr(self.comm, "profile") else None
                if not prof and hasattr(self.comm, "main_profile"):
                    prof = self.comm.main_profile()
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
        return self.ai_store.resolve_role_profile(role)

    def _build_web_state(self) -> dict:
        self._sync_inspection_from_comm()
        snap = self.store.snapshot()
        lit_snap = snap.get("literature") or self.store.literature_snapshot()
        eng_snap = snap.get("english") or self.store.english_snapshot()
        oep_st = self.oep_math.snapshot()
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
            "theme": {
                "bg": COLORS.get("bg", "#f5f4ed"),
                "bg_card": COLORS.get("bg_card", "#fffef9"),
                "border": COLORS.get("border", "#d8ded0"),
                "text": COLORS.get("text", "#1f302b"),
                "text_dim": COLORS.get("text_dim", "#526459"),
                "accent": COLORS.get("accent", "#365344"),
                "accent_fill": COLORS.get("accent_fill", "#243d33"),
                "on_accent_fill": COLORS.get("on_accent_fill", "#fffdf3"),
            },
            "question_prompt_title": tr("出题提示词"),
            "question_prompt_label": tr("出题提示词（选填）"),
            "practice_changed": tr("题目或队列已变化，请重新进入刷题。"),
            "active_course": snap.get("active_course", "music"),
            "courses_catalog": self.registry.list_dicts(enabled_courses=enabled_set),
            "oep": oep_st,
            "physics": self.gaokao_physics.snapshot(),
            "chinese": self.gaokao_chinese.snapshot(),
            "chemistry": self.gaokao_chemistry.snapshot(),
            "biology": self.gaokao_biology.snapshot(),
            "gaokao_english": self.gaokao_english.snapshot(),
            "ai_models": self._oit_public_model_config(),
            "teacher_style": self.ai_store.get_teacher_style(),
            "ai_context": self.ai_store.context_snapshot(course=snap.get("active_course", "music")),
            "triggers": self.store.list_triggers(),
            "external_problems": self.ai_store.list_external_problems(),
            "due_expressions_count": len(self.store.due_expressions(limit=20)),
            "stages": MUSIC_STAGES,
            "units": ALL_UNITS,
            "exams": STAGE_EXAMS,
            "exam": STAGE_EXAMS[0],
            "repertoire": list_stage_repertoire(),
            "snapshot": snap,
            "lit_meta": {
                "genres": LIT_GENRES,
                "stages": LIT_STAGES,
                "units": LIT_UNITS,
                "exams": LIT_EXAMS,
                "dims": LIT_RUBRIC_DIMS,
                "dim_labels": DIM_LABELS,
            },
            "lit_snapshot": lit_snap,
            "eng_meta": {
                "stages": ENG_STAGES,
                "units": ENG_UNITS,
                "exams": ENG_EXAMS,
                "dims": ENG_RUBRIC_DIMS,
                "dim_labels": ENG_DIM_LABELS,
            },
            "eng_snapshot": eng_snap,
            "has_ai": self._ai_profile() is not None,
            "coread_ready": self._coread_service() is not None,
            "piano_samples": music_piano_samples.piano_samples_status(),
            "midi": midi_info,
        }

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
        """汇总当前学科的阶段、薄弱短板与最近课次，自动注入授课教师上下文。"""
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
                return ""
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
        """优先投递给主聊天人设；若未连接 comm，则回退由课程统一授课教师模型生成点评并存档。"""
        if self.comm is not None and hasattr(self.comm, "send"):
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
                        send_err = str(self.comm.send("") or "")
                    else:
                        send_err = str(self.comm.send(prompt_text, reading_context=ephemeral_ctx) or "")
                except TypeError:
                    send_err = str(self.comm.send(prompt_text) or "")
                if not send_err:
                    self._reply_poll_ticks = 0
                    self._reply_poll_job = self.after(1500, self._poll_inspection_reply)
                    return ""
            except Exception as exc:
                send_err = str(exc)
        else:
            send_err = ""

        # 回退到课程统一授课教师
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
                )
                reply_text = str((res.get("exchange") or {}).get("reply") or "").strip()
                if reply_text:
                    self.store.attach_inspection_reply(rep["id"], reply_text, persona="授课教师")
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
        """仅确认原请求所属的题目，避免迟到的回复推进另一题。"""
        store = self._practice_store(course)
        if store is None or not exercise_id:
            return None
        mid = module_id or store.snapshot().get("selected_module")
        return store.confirm_exercise(mid, exercise_id=exercise_id)

    def _verify_exercise(self, exercise: dict | None, subject: str) -> dict | None:
        """用独立验证模型核对并修正新生成的题目。"""
        if not isinstance(exercise, dict):
            return exercise
        try:
            from course.course_ai import verify_and_correct_exercise
            corrected = verify_and_correct_exercise(self._ai_profile("verifier"), exercise, subject=subject)
        except Exception:
            return exercise
        store = self._practice_store(subject)
        mid = exercise.get("module_id")
        if corrected == exercise or store is None or not mid:
            return exercise
        with store._lock:
            current = store._state["exercises"].get(mid)
            candidates = list(current) if isinstance(current, list) else [current]
            candidates.extend(store._state.get("exercise_queue", {}).get(mid, []))
            for item in candidates:
                if not item or item.get("id") != exercise["id"]:
                    continue
                # 校验期间也可能收到提交、异议或教师确认，不能用旧快照覆盖。
                if not (item.get("submitted") or item.get("evaluated_at") or item.get("teacher_confirmed")):
                    item.update({k: v for k, v in corrected.items() if v != exercise.get(k)})
                    remember_exercise(store._state, item, correction=True)
                    store._save()
                return dict(item)
        return exercise

    def _handle_web_action(self, body: dict) -> dict:
        atype = str(body.get("type") or "")

        if atype == "set_active_course":
            cid = self.store.set_active_course(str(body.get("course") or "music"))
            if cid == "music":
                self._open_midi(self._midi_active_key)
            else:
                self._close_midi()
            return {"ok": True, "active_course": cid}

        if atype == "reconnect_midi":
            self._open_midi(str(body.get("device_key") or ""))
            return {"ok": True}

        if atype == "piano_samples_status":
            return {"ok": True, "status": music_piano_samples.piano_samples_status()}

        if atype == "install_piano_samples":
            def _on_dl_update(_st):
                if self._web_server is not None and not self._destroyed:
                    self._web_server.notify("update")
            started = music_piano_samples.install_piano_samples(on_update=_on_dl_update)
            return {"ok": True, "started": started, "status": music_piano_samples.piano_samples_status()}

        if atype == "clear_weak_item":
            course = str(body.get("course") or "music")
            self.store.clear_weak_item(str(body.get("id") or ""), course=course)
            return {"ok": True}

        if atype == "start_theory":
            unit_id = str(body.get("unit_id") or "0.1")
            weak = self.store.due_weak_items("theory", limit=3)
            sess = generate_music_theory_session(unit_id, weak_items=weak)
            return {"ok": True, "session": sess}

        if atype == "reroll_theory_phase":
            unit_id = str(body.get("unit_id") or "0.1")
            phase = str(body.get("phase") or "drills")
            weak = self.store.due_weak_items("theory", limit=3) if phase == "drills" else []
            sess = generate_music_theory_session(unit_id, weak_items=weak)
            items = sess.get("quiz" if phase == "quiz" else "drills") or []
            return {"ok": True, "items": items, "seed": sess.get("seed")}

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
                grade = classify_grade(
                    avg,
                    gates,
                    course="music",
                    excellent_extra=all(t.get("grade") == "excellent" for t in takes),
                )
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
            send_err = self._dispatch_daily_inspection(rep, format_inspection_prompt(rep), course="music")
            return {"ok": True, "report": rep, "comm_error": send_err}

        # ---- 文学素养接口 ----

        if atype == "lit_add_book":
            try:
                book = self.store.add_book(
                    title=str(body.get("title") or ""),
                    author=str(body.get("author") or ""),
                    genre=str(body.get("genre") or "free"),
                    current_chapter=str(body.get("current_chapter") or ""),
                    notes=str(body.get("notes") or ""),
                    coread_book_id=body.get("coread_book_id"),
                )
                return {"ok": True, "book": book}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if atype == "lit_select_book":
            ok = self.store.select_book(str(body.get("book_id") or ""))
            return {"ok": ok}

        if atype == "lit_remove_book":
            ok = self.store.remove_book(str(body.get("book_id") or ""))
            return {"ok": ok}

        if atype == "lit_set_preferred_genre":
            g = self.store.set_preferred_genre(str(body.get("genre") or "free"))
            return {"ok": True, "preferred_genre": g}

        if atype == "lit_list_coread_books":
            svc = self._coread_service()
            if svc is None:
                return {"ok": False, "error": "coread_not_running"}
            try:
                return {"ok": True, "books": svc.books()}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if atype == "lit_fetch_coread_page":
            svc = self._coread_service()
            if svc is None:
                return {"ok": False, "error": "coread_not_running"}
            try:
                bid = int(body.get("book_id") or 0)
                page = int(body.get("page") or 1)
                return {"ok": True, "text": svc.read_book(bid, page=page)}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if atype == "lit_recommend_books":
            lit_snap = self.store.literature_snapshot()
            shelf = lit_snap.get("bookshelf") or []
            stage = int(lit_snap.get("stage") or 0)
            pref = str(body.get("preferred_genre") or lit_snap.get("preferred_genre") or "free")
            exclude = list(body.get("exclude_titles") or [])
            profile = self._ai_profile("generator") if body.get("use_ai", True) else None
            if profile is None:
                items = recommend_books_local(shelf, stage=stage, preferred_genre=pref, exclude_titles=exclude, limit=4)
                self.store.save_recommendations(items, source="local")
                return {"ok": True, "status": "done", "items": items, "source": "local"}

            job_id = f"job_{uuid.uuid4().hex[:10]}"
            with self._lit_jobs_lock:
                self._lit_jobs[job_id] = {"status": "running", "kind": "recommend"}
                self._prune_jobs(self._lit_jobs)

            def _run_rec():
                try:
                    items, src = recommend_books_with_ai(
                        profile, shelf, stage=stage, preferred_genre=pref, exclude_titles=exclude, limit=4,
                        chat_fn=make_chat_fn(profile),
                    )
                    self.store.save_recommendations(items, source=src)
                    with self._lit_jobs_lock:
                        self._lit_jobs[job_id] = {"status": "done", "kind": "recommend", "items": items, "source": src}
                        self._prune_jobs(self._lit_jobs)
                    srv = self._web_server
                    if srv is not None and not self._destroyed:
                        srv.notify("lit_job", {"job_id": job_id, "status": "done", "kind": "recommend", "items": items, "source": src})
                        srv.notify("update")
                except Exception as exc:
                    with self._lit_jobs_lock:
                        self._lit_jobs[job_id] = {"status": "error", "kind": "recommend", "error": str(exc)}
                        self._prune_jobs(self._lit_jobs)
                    srv = self._web_server
                    if srv is not None and not self._destroyed:
                        srv.notify("lit_job", {"job_id": job_id, "status": "error", "kind": "recommend", "error": str(exc)})

            threading.Thread(target=_run_rec, daemon=True, name="OIT-lit-rec").start()
            return {"ok": True, "status": "running", "job_id": job_id}

        if atype == "lit_start_session":
            unit_id = str(body.get("unit_id") or "0.1")
            mode = str(body.get("mode") or "lesson")
            lit_snap = self.store.literature_snapshot()
            shelf = lit_snap.get("bookshelf") or []
            book_id = str(body.get("book_id") or lit_snap.get("active_book_id") or "")
            book = next((b for b in shelf if b.get("id") == book_id), None)
            if book is None and shelf:
                book = shelf[0]
            if book is None and lit_snap.get("preferred_genre"):
                book = {"title": "自选书目", "author": "", "genre": lit_snap["preferred_genre"], "current_chapter": ""}
            weak = self.store.due_weak_items("reading", limit=4, course="literature")
            sess = generate_literature_session(unit_id, book=book, mode=mode, weak_items=weak)
            return {"ok": True, "session": sess}

        if atype == "lit_submit_session":
            payload = dict(body.get("payload") or body)
            unit_id = str(payload.get("unit_id") or "0.1")
            mode = str(payload.get("mode") or "lesson")
            book = payload.get("book") or {}
            unit_meta = get_lit_unit_meta(unit_id)
            profile = self._ai_profile() if body.get("use_ai", True) else None

            def _commit_lit_result(graded: dict) -> dict:
                for wk in graded.get("weak_items") or []:
                    self.store.record_weak_item(
                        "reading", unit_id, wk.get("kind", "lit"), wk.get("prompt", ""), wk.get("target") or {},
                        course="literature",
                    )
                rev_cnt = max(0, int(payload.get("revision_count") or 0))
                init_score = payload.get("initial_score")
                prev_score = payload.get("prev_score")
                score_delta = round(float(graded["score"]) - float(prev_score), 1) if prev_score is not None else 0.0
                return self.store.record_session(
                    track="reading",
                    unit=unit_id,
                    score=graded["score"],
                    grade=graded["grade"],
                    mode=mode,
                    hard_gate_failed=graded.get("hard_gate_failed"),
                    breakdown=graded.get("breakdown"),
                    highlights=graded.get("highlights"),
                    weaknesses=graded.get("weaknesses"),
                    skills=unit_meta.get("skills"),
                    course="literature",
                    meta={
                        "book_id": book.get("id") or "",
                        "book_title": book.get("title") or "",
                        "book_author": book.get("author") or "",
                        "genre": book.get("genre") or payload.get("genre") or "free",
                        "chapter": payload.get("chapter") or book.get("current_chapter") or "",
                        "excerpt": payload.get("excerpt") or "",
                        "quotes": payload.get("quotes") or [],
                        "review": payload.get("review") or "",
                        "evaluator": graded.get("evaluator") or "local",
                        "feedback": graded.get("feedback") or "",
                        "revision_count": rev_cnt,
                        "initial_score": init_score,
                        "score_delta": score_delta,
                    },
                )

            if profile is None:
                res = grade_literature_local(payload)
                ses = _commit_lit_result(res)
                return {"ok": True, "status": "done", "result": res, "session": ses}

            job_id = f"job_{uuid.uuid4().hex[:10]}"
            with self._lit_jobs_lock:
                self._lit_jobs[job_id] = {"status": "running", "kind": "grade"}
                self._prune_jobs(self._lit_jobs)

            def _run_grade():
                try:
                    res = grade_literature_with_ai(profile, payload, chat_fn=make_chat_fn(profile))
                    ses = _commit_lit_result(res)
                    with self._lit_jobs_lock:
                        self._lit_jobs[job_id] = {"status": "done", "kind": "grade", "result": res, "session": ses}
                        self._prune_jobs(self._lit_jobs)
                    srv = self._web_server
                    if srv is not None and not self._destroyed:
                        srv.notify("lit_job", {"job_id": job_id, "status": "done", "kind": "grade", "result": res, "session": ses})
                        srv.notify("update")
                except Exception as exc:
                    with self._lit_jobs_lock:
                        self._lit_jobs[job_id] = {"status": "error", "kind": "grade", "error": str(exc)}
                        self._prune_jobs(self._lit_jobs)
                    srv = self._web_server
                    if srv is not None and not self._destroyed:
                        srv.notify("lit_job", {"job_id": job_id, "status": "error", "kind": "grade", "error": str(exc)})

            threading.Thread(target=_run_grade, daemon=True, name="OIT-lit-grade").start()
            return {"ok": True, "status": "running", "job_id": job_id}

        if atype == "lit_generate_exemplar":
            payload = dict(body.get("payload") or {})
            grade_result = dict(body.get("grade_result") or {})
            profile = self._ai_profile("generator") if body.get("use_ai", True) else None
            if profile is None:
                ex = generate_exemplar_local(payload, grade_result)
                return {"ok": True, "status": "done", "exemplar": ex, "source": "local"}

            job_id = f"job_{uuid.uuid4().hex[:10]}"
            with self._lit_jobs_lock:
                self._lit_jobs[job_id] = {"status": "running", "kind": "exemplar"}
                self._prune_jobs(self._lit_jobs)

            def _run_ex():
                try:
                    ex, src = generate_exemplar_with_ai(profile, payload, grade_result, chat_fn=make_chat_fn(profile))
                    with self._lit_jobs_lock:
                        self._lit_jobs[job_id] = {"status": "done", "kind": "exemplar", "exemplar": ex, "source": src}
                        self._prune_jobs(self._lit_jobs)
                    srv = self._web_server
                    if srv is not None and not self._destroyed:
                        srv.notify("lit_job", {"job_id": job_id, "status": "done", "kind": "exemplar", "exemplar": ex, "source": src})
                except Exception as exc:
                    with self._lit_jobs_lock:
                        self._lit_jobs[job_id] = {"status": "error", "kind": "exemplar", "error": str(exc)}
                        self._prune_jobs(self._lit_jobs)
                    srv = self._web_server
                    if srv is not None and not self._destroyed:
                        srv.notify("lit_job", {"job_id": job_id, "status": "error", "kind": "exemplar", "error": str(exc)})

            threading.Thread(target=_run_ex, daemon=True, name="OIT-lit-ex").start()
            return {"ok": True, "status": "running", "job_id": job_id}

        if atype == "lit_job_status":
            jid = str(body.get("job_id") or "")
            with self._lit_jobs_lock:
                job = self._lit_jobs.get(jid)
            if not job:
                return {"ok": False, "error": "job_not_found"}
            return {"ok": True, **job}

        if atype == "lit_preview_daily_report":
            rep = self.store.build_daily_report(course="literature")
            if rep is None:
                return {"ok": False, "error": "no_sessions_today"}
            return {
                "ok": True,
                "report": rep,
                "prompt": format_literature_inspection_prompt(rep),
                "ephemeral_context": rep.get("ephemeral_context") or "",
            }

        if atype == "lit_submit_daily_report":
            persona = self._persona_name()
            rep = self.store.submit_daily_report(persona=persona, course="literature")
            if rep is None:
                return {"ok": False, "error": "no_sessions_today"}
            prompt_text = format_literature_inspection_prompt(rep)
            ephemeral_ctx = str(rep.get("ephemeral_context") or "")
            send_err = self._dispatch_daily_inspection(
                rep, prompt_text, course="literature", ephemeral_ctx=ephemeral_ctx
            )
            return {"ok": True, "report": rep, "comm_error": send_err}

        # ---- 英语素养动作 ----

        if atype == "eng_speak":
            from course.english_tts import synthesize_english_wav
            text = str(body.get("text") or "").strip()
            lang = str(body.get("lang") or "en-US")
            rate = float(body.get("rate") or 1.0)
            if not text:
                return {"ok": False, "error": "empty text"}
            try:
                wav_bytes = synthesize_english_wav(text, lang=lang, rate=rate)
                return {
                    "ok": True,
                    "audio_b64": base64.b64encode(wav_bytes).decode("ascii"),
                    "mime": "audio/wav",
                }
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if atype == "eng_start_placement":
            return {"ok": True, "session": generate_placement_test()}

        if atype == "eng_submit_placement":
            answers = dict(body.get("answers") or {})
            res = grade_placement_test(answers)
            placement = self.store.apply_english_placement(
                recommended_stage=res["recommended_stage"],
                score=res["score"],
                stage_scores=res["stage_scores"],
            )
            return {"ok": True, "result": res, "placement": placement}

        if atype == "eng_start_drill":
            unit_id = str(body.get("unit_id") or "0.1")
            mode = str(body.get("mode") or "lesson")
            weak = self.store.due_weak_items("drill", limit=4, course="english")
            sess = generate_english_drill_session(unit_id, weak_items=weak, mode=mode)
            return {"ok": True, "session": sess}

        if atype == "eng_submit_drill":
            session_obj = dict(body.get("session") or {})
            answers = dict(body.get("answers") or {})
            unit_id = str(session_obj.get("unit") or body.get("unit_id") or "0.1")
            mode = str(session_obj.get("mode") or body.get("mode") or "lesson")
            do_record = body.get("record", True)
            res = grade_english_drill_session(session_obj, answers)
            if not do_record:
                return {"ok": True, "result": res, "session": None}
            for wk in res.get("weak_items") or []:
                self.store.record_weak_item(
                    "drill", unit_id, wk.get("kind", "choice"), wk.get("prompt", ""), wk.get("target") or "",
                    course="english",
                )
            ses = self.store.record_session(
                track="drill",
                unit=unit_id,
                score=res["score"],
                grade=res["grade"],
                mode=mode,
                hard_gate_failed=res.get("hard_gate_failed"),
                breakdown=res.get("breakdown"),
                highlights=res.get("highlights"),
                weaknesses=res.get("weaknesses"),
                duration_sec=int(body.get("duration_sec") or 0),
                course="english",
            )
            return {"ok": True, "result": res, "session": ses}

        if atype == "eng_start_writing":
            unit_id = str(body.get("unit_id") or "0.1")
            mode = str(body.get("mode") or "lesson")
            due_exprs = self.store.due_expressions(limit=3)
            sess = generate_english_writing_session(unit_id, mode=mode, due_expressions=due_exprs)
            return {"ok": True, "session": sess}

        if atype == "eng_submit_writing":
            payload = dict(body.get("payload") or body)
            unit_id = str(payload.get("unit") or payload.get("unit_id") or "0.1")
            payload["unit"] = unit_id
            mode = str(payload.get("mode") or "lesson")
            task = payload.get("task") or {}
            unit_meta = get_eng_unit_meta(unit_id)
            profile = self._ai_profile() if body.get("use_ai", True) else None

            def _commit_eng_result(graded: dict) -> dict:
                # 若本次写作中使用了到期 SRS 表达，推进其间隔复习等级
                draft_lower = str(payload.get("draft") or "").lower()
                srs_list = payload.get("srs_review_expressions") or []
                hit_ids = [
                    str(it.get("id"))
                    for it in srs_list
                    if isinstance(it, dict) and it.get("id") and str(it.get("phrase") or "").lower() in draft_lower
                ]
                if hit_ids:
                    self.store.mark_expression_reviewed(hit_ids, hit=True)
                rev_cnt = max(0, int(payload.get("revision_count") or 0))
                init_score = payload.get("initial_score")
                prev_score = payload.get("prev_score")
                score_delta = round(float(graded["score"]) - float(prev_score), 1) if prev_score is not None else 0.0
                return self.store.record_session(
                    track="writing",
                    unit=unit_id,
                    score=graded["score"],
                    grade=graded["grade"],
                    mode=mode,
                    hard_gate_failed=graded.get("hard_gate_failed"),
                    breakdown=graded.get("breakdown"),
                    highlights=graded.get("highlights"),
                    weaknesses=graded.get("weaknesses"),
                    duration_sec=int(body.get("duration_sec") or 0),
                    course="english",
                    meta={
                        "task_id": task.get("task_id") or payload.get("task_id") or "",
                        "task_title": task.get("title") or payload.get("task_title") or unit_meta.get("title") or "",
                        "source_excerpt": payload.get("source_excerpt") or task.get("source_excerpt") or "",
                        "prompt_en": payload.get("prompt_en") or task.get("prompt_en") or "",
                        "draft": payload.get("draft") or "",
                        "chinglish_notes": graded.get("chinglish_notes") or [],
                        "evaluator": graded.get("evaluator") or "local",
                        "feedback": graded.get("feedback") or "",
                        "revision_count": rev_cnt,
                        "initial_score": init_score,
                        "score_delta": score_delta,
                    },
                )

            if profile is None:
                res = grade_english_writing_local(payload)
                ses = _commit_eng_result(res)
                return {"ok": True, "status": "done", "result": res, "session": ses}

            job_id = f"job_{uuid.uuid4().hex[:10]}"
            with self._eng_jobs_lock:
                self._eng_jobs[job_id] = {"status": "running", "kind": "grade"}
                self._prune_jobs(self._eng_jobs)

            def _run_eng_grade():
                try:
                    res = grade_english_writing_with_ai(profile, payload, chat_fn=make_chat_fn(profile))
                    ses = _commit_eng_result(res)
                    with self._eng_jobs_lock:
                        self._eng_jobs[job_id] = {"status": "done", "kind": "grade", "result": res, "session": ses}
                        self._prune_jobs(self._eng_jobs)
                    srv = self._web_server
                    if srv is not None and not self._destroyed:
                        srv.notify("eng_job", {"job_id": job_id, "status": "done", "kind": "grade", "result": res, "session": ses})
                        srv.notify("update")
                except Exception as exc:
                    with self._eng_jobs_lock:
                        self._eng_jobs[job_id] = {"status": "error", "kind": "grade", "error": str(exc)}
                        self._prune_jobs(self._eng_jobs)
                    srv = self._web_server
                    if srv is not None and not self._destroyed:
                        srv.notify("eng_job", {"job_id": job_id, "status": "error", "kind": "grade", "error": str(exc)})

            threading.Thread(target=_run_eng_grade, daemon=True, name="OIT-eng-grade").start()
            return {"ok": True, "status": "running", "job_id": job_id}

        if atype == "eng_generate_exemplar":
            payload = dict(body.get("payload") or {})
            grade_result = dict(body.get("grade_result") or {})
            profile = self._ai_profile("generator") if body.get("use_ai", True) else None
            if profile is None:
                ex = generate_english_exemplar_local(payload, grade_result)
                return {"ok": True, "status": "done", "exemplar": ex, "source": "local"}

            job_id = f"job_{uuid.uuid4().hex[:10]}"
            with self._eng_jobs_lock:
                self._eng_jobs[job_id] = {"status": "running", "kind": "exemplar"}
                self._prune_jobs(self._eng_jobs)

            def _run_eng_ex():
                try:
                    ex, src = generate_english_exemplar_with_ai(profile, payload, grade_result, chat_fn=make_chat_fn(profile))
                    with self._eng_jobs_lock:
                        self._eng_jobs[job_id] = {"status": "done", "kind": "exemplar", "exemplar": ex, "source": src}
                        self._prune_jobs(self._eng_jobs)
                    srv = self._web_server
                    if srv is not None and not self._destroyed:
                        srv.notify("eng_job", {"job_id": job_id, "status": "done", "kind": "exemplar", "exemplar": ex, "source": src})
                except Exception as exc:
                    with self._eng_jobs_lock:
                        self._eng_jobs[job_id] = {"status": "error", "kind": "exemplar", "error": str(exc)}
                        self._prune_jobs(self._eng_jobs)
                    srv = self._web_server
                    if srv is not None and not self._destroyed:
                        srv.notify("eng_job", {"job_id": job_id, "status": "error", "kind": "exemplar", "error": str(exc)})

            threading.Thread(target=_run_eng_ex, daemon=True, name="OIT-eng-ex").start()
            return {"ok": True, "status": "running", "job_id": job_id}

        if atype == "eng_job_status":
            jid = str(body.get("job_id") or "")
            with self._eng_jobs_lock:
                job = self._eng_jobs.get(jid)
            if not job:
                return {"ok": False, "error": "job_not_found"}
            return {"ok": True, **job}

        if atype == "eng_add_expression":
            try:
                item = self.store.add_expression(
                    phrase=str(body.get("phrase") or ""),
                    note=str(body.get("note") or ""),
                    before=str(body.get("before") or ""),
                    after=str(body.get("after") or ""),
                    unit=str(body.get("unit") or ""),
                )
                return {"ok": True, "expression": item}
            except ValueError as exc:
                return {"ok": False, "error": str(exc)}

        if atype == "eng_remove_expression":
            ok = self.store.remove_expression(str(body.get("id") or ""))
            return {"ok": ok}

        if atype == "eng_preview_daily_report":
            rep = self.store.build_daily_report(course="english")
            if rep is None:
                return {"ok": False, "error": "no_sessions_today"}
            return {
                "ok": True,
                "report": rep,
                "prompt": format_english_inspection_prompt(rep),
                "ephemeral_context": rep.get("ephemeral_context") or "",
            }

        if atype == "eng_submit_daily_report":
            persona = self._persona_name()
            rep = self.store.submit_daily_report(persona=persona, course="english")
            if rep is None:
                return {"ok": False, "error": "no_sessions_today"}
            prompt_text = format_english_inspection_prompt(rep)
            ephemeral_ctx = str(rep.get("ephemeral_context") or "")
            send_err = self._dispatch_daily_inspection(
                rep, prompt_text, course="english", ephemeral_ctx=ephemeral_ctx
            )
            return {"ok": True, "report": rep, "comm_error": send_err}

        # ---- OEP 原生高考数学模块 & 统一 AI 配置 / 授课教师 / 上下文 ----

        if atype == "set_course_enabled":
            cid = str(body.get("course") or "").strip()
            en = bool(body.get("enabled", True))
            try:
                cur = self.store.set_course_enabled(cid, en)
                if cid == "oep":
                    self.oep_math.set_enabled(en)
                return {"ok": True, "enabled_courses": cur}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if atype == "oep_configure":
            en = bool(body.get("enabled", False))
            st = self.oep_math.set_enabled(en)
            try:
                self.store.set_course_enabled("oep", en)
            except Exception:
                pass
            return {"ok": True, "oep": st}

        if atype == "oep_select_module":
            subj = str(body.get("subject") or ("physics" if str(body.get("module_id") or "").startswith("P") else "oep"))
            st = self.oep_math.set_module(str(body.get("module_id") or ""), subject=subj)
            return {"ok": True, "oep": self.oep_math.snapshot("oep"), "physics": self.gaokao_physics.snapshot(), "subject_state": st}

        if atype == "oep_set_targets":
            subj = str(body.get("subject") or "oep")
            st = self.oep_math.set_targets(
                difficulty=body.get("difficulty"),
                novelty=body.get("novelty"),
                subject=subj,
            )
            return {"ok": True, "oep": self.oep_math.snapshot("oep"), "physics": self.gaokao_physics.snapshot(), "subject_state": st}

        if atype == "oep_generate_index":
            subj = str(body.get("subject") or "oep")
            mid = str(body.get("module_id") or self.oep_math.snapshot(subj).get("selected_module") or ("P01" if subj == "physics" else "M01"))
            try:
                idx = self.oep_math.generate_index(mid, profile=self._ai_profile("generator"))
                return {"ok": True, "index": idx, "oep": self.oep_math.snapshot("oep"), "physics": self.gaokao_physics.snapshot()}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if atype == "oep_generate_exercise":
            subj = str(body.get("subject") or "oep")
            mid = str(body.get("module_id") or self.oep_math.snapshot(subj).get("selected_module") or ("P01" if subj == "physics" else "M01"))
            try:
                ex = self.oep_math.generate_exercise(
                    mid,
                    profile=self._ai_profile("generator"),
                    difficulty=body.get("difficulty"),
                    novelty=body.get("novelty"),
                    keep_current=bool(body.get("keep_current")),
                    question_prompt=body.get("question_prompt") or "",
                )
                ex = self._verify_exercise(ex, "oep")
                return {"ok": True, "exercise": ex, "oep": self.oep_math.snapshot("oep"), "physics": self.gaokao_physics.snapshot()}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if atype == "oep_submit_exercise":
            subj = str(body.get("subject") or "oep")
            mid = str(body.get("module_id") or self.oep_math.snapshot(subj).get("selected_module") or ("P01" if subj == "physics" else "M01"))
            try:
                ex = self.oep_math.submit_exercise(
                    mid,
                    exercise_id=str(body.get("exercise_id") or ""),
                    answer=str(body.get("answer") or ""),
                    process=str(body.get("process") or ""),
                    evaluator_profile=self._ai_profile("evaluator"),
                )
                return {"ok": True, "exercise": ex, "oep": self.oep_math.snapshot("oep"), "physics": self.gaokao_physics.snapshot()}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if atype == "oep_dispute_exercise":
            subj = str(body.get("subject") or "oep")
            mid = str(body.get("module_id") or self.oep_math.snapshot(subj).get("selected_module") or ("P01" if subj == "physics" else "M01"))
            try:
                ex = self.oep_math.dispute_exercise(mid)
                return {"ok": True, "exercise": ex, "oep": self.oep_math.snapshot("oep"), "physics": self.gaokao_physics.snapshot()}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        # ---- 高考物理原生模块 ----

        if atype == "phys_select_module":
            st = self.gaokao_physics.set_module(str(body.get("module_id") or "P03"))
            return {"ok": True, "physics": st}

        if atype == "phys_toggle_memorized":
            st = self.gaokao_physics.toggle_memorized(str(body.get("entry_id") or ""))
            return {"ok": True, "physics": st}

        if atype == "phys_generate_index":
            mid = str(body.get("module_id") or self.gaokao_physics.snapshot().get("selected_module") or "P03")
            try:
                idx = self.gaokao_physics.generate_index(mid, profile=self._ai_profile("generator"))
                return {"ok": True, "index": idx, "physics": self.gaokao_physics.snapshot()}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if atype == "phys_generate_exercise":
            mid = str(body.get("module_id") or self.gaokao_physics.snapshot().get("selected_module") or "P03")
            try:
                ex = self.gaokao_physics.generate_exercise(
                    mid,
                    profile=self._ai_profile("generator"),
                    difficulty=body.get("difficulty"),
                    novelty=body.get("novelty"),
                    keep_current=bool(body.get("keep_current")),
                    question_prompt=body.get("question_prompt") or "",
                )
                ex = self._verify_exercise(ex, "physics")
                return {"ok": True, "exercise": ex, "physics": self.gaokao_physics.snapshot()}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if atype == "phys_submit_exercise":
            mid = str(body.get("module_id") or self.gaokao_physics.snapshot().get("selected_module") or "P03")
            try:
                ex = self.gaokao_physics.submit_exercise(
                    mid,
                    exercise_id=str(body.get("exercise_id") or ""),
                    answer=str(body.get("answer") or ""),
                    process=str(body.get("process") or ""),
                    evaluator_profile=self._ai_profile("evaluator"),
                )
                return {"ok": True, "exercise": ex, "physics": self.gaokao_physics.snapshot()}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if atype == "phys_dispute_exercise":
            mid = str(body.get("module_id") or self.gaokao_physics.snapshot().get("selected_module") or "P03")
            try:
                ex = self.gaokao_physics.dispute_exercise(mid)
                return {"ok": True, "exercise": ex, "physics": self.gaokao_physics.snapshot()}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        # ---- 高考语文原生模块（含课内文言文精读） ----

        if atype == "chn_select_module":
            st = self.gaokao_chinese.set_module(str(body.get("module_id") or "C03"))
            return {"ok": True, "chinese": st}

        if atype == "chn_select_classical":
            st = self.gaokao_chinese.set_classical(str(body.get("text_id") or "quanxue"))
            return {"ok": True, "chinese": st}

        if atype == "chn_generate_index":
            mid = str(body.get("module_id") or self.gaokao_chinese.snapshot().get("selected_module") or "C03")
            try:
                idx = self.gaokao_chinese.generate_index(mid, profile=self._ai_profile("generator"))
                return {"ok": True, "index": idx, "chinese": self.gaokao_chinese.snapshot()}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if atype == "chn_generate_exercise":
            mid = str(body.get("module_id") or self.gaokao_chinese.snapshot().get("selected_module") or "C03")
            try:
                ex = self.gaokao_chinese.generate_exercise(
                    mid,
                    profile=self._ai_profile("generator"),
                    difficulty=body.get("difficulty"),
                    novelty=body.get("novelty"),
                    keep_current=bool(body.get("keep_current")),
                    question_prompt=body.get("question_prompt") or "",
                )
                ex = self._verify_exercise(ex, "chinese")
                return {"ok": True, "exercise": ex, "chinese": self.gaokao_chinese.snapshot()}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if atype == "practice_next_exercise":
            subj = str(body.get("subject") or "oep")
            store = self._practice_store(subj)
            if store is None:
                return {"ok": False, "error": "unknown_subject"}
            with store._lock:
                snap = store.snapshot()
                mid = str(body.get("module_id") or snap["selected_module"])
                expected_id = str(body.get("exercise_id") or "")
                current = snap.get("current_exercise") or {}
                if mid != snap["selected_module"] or (expected_id and current.get("id") != expected_id):
                    return {"ok": False, "error": tr("题目或队列已变化，请重新进入刷题。"), subj: snap}
                nxt = store.next_exercise(mid)
                return {"ok": True, "exercise": nxt, subj: store.snapshot()}

        if atype == "chn_submit_exercise":
            mid = str(body.get("module_id") or self.gaokao_chinese.snapshot().get("selected_module") or "C03")
            try:
                ex = self.gaokao_chinese.submit_exercise(
                    mid,
                    exercise_id=str(body.get("exercise_id") or ""),
                    answer=str(body.get("answer") or ""),
                    process=str(body.get("process") or ""),
                    evaluator_profile=self._ai_profile("evaluator"),
                )
                return {"ok": True, "exercise": ex, "chinese": self.gaokao_chinese.snapshot()}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if atype == "chn_dispute_exercise":
            mid = str(body.get("module_id") or self.gaokao_chinese.snapshot().get("selected_module") or "C03")
            try:
                ex = self.gaokao_chinese.dispute_exercise(mid)
                return {"ok": True, "exercise": ex, "chinese": self.gaokao_chinese.snapshot()}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if atype == "chem_select_module":
            self.gaokao_chemistry.set_active_module(str(body.get("module_id") or "H06"))
            return {"ok": True, "chemistry": self.gaokao_chemistry.snapshot()}

        if atype == "chem_toggle_memorized":
            res = self.gaokao_chemistry.toggle_memorized(str(body.get("item_id") or ""))
            return {"ok": True, **res, "chemistry": self.gaokao_chemistry.snapshot()}

        if atype == "chem_generate_index":
            mid = str(body.get("module_id") or self.gaokao_chemistry.snapshot().get("active_module_id") or "H06")
            try:
                idx = self.gaokao_chemistry.generate_index(self.ai_store, mid, profile=self._ai_profile("generator"))
                return {"ok": True, "index": idx, "chemistry": self.gaokao_chemistry.snapshot()}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if atype == "chem_generate_exercise":
            mid = str(body.get("module_id") or self.gaokao_chemistry.snapshot().get("active_module_id") or "H06")
            try:
                ex = self.gaokao_chemistry.generate_exercise(
                    self.ai_store,
                    mid,
                    difficulty=str(body.get("difficulty") or "standard"),
                    focus=str(body.get("focus") or ""),
                    profile=self._ai_profile("generator"),
                    keep_current=bool(body.get("keep_current")),
                    question_prompt=body.get("question_prompt") or "",
                )
                ex = self._verify_exercise(ex, "chemistry")
                return {"ok": True, "exercise": ex, "chemistry": self.gaokao_chemistry.snapshot()}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if atype == "chem_dispute_exercise":
            mid = str(body.get("module_id") or self.gaokao_chemistry.snapshot().get("active_module_id") or "H06")
            try:
                ex = self.gaokao_chemistry.dispute_exercise(mid)
                return {"ok": True, "exercise": ex, "chemistry": self.gaokao_chemistry.snapshot()}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if atype == "chem_submit_attempt":
            mid = str(body.get("module_id") or self.gaokao_chemistry.snapshot().get("active_module_id") or "H06")
            try:
                ex = self.gaokao_chemistry.submit_attempt(
                    self.ai_store,
                    mid,
                    str(body.get("exercise_id") or ""),
                    str(body.get("user_answer") or ""),
                    profile=self._ai_profile("evaluator"),
                )
                return {"ok": True, "exercise": ex, "chemistry": self.gaokao_chemistry.snapshot()}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if atype == "bio_select_module":
            self.gaokao_biology.set_active_module(str(body.get("module_id") or "B04"))
            return {"ok": True, "biology": self.gaokao_biology.snapshot()}

        if atype == "bio_toggle_memorized":
            res = self.gaokao_biology.toggle_memorized(str(body.get("item_id") or ""))
            return {"ok": True, **res, "biology": self.gaokao_biology.snapshot()}

        if atype == "bio_generate_index":
            mid = str(body.get("module_id") or self.gaokao_biology.snapshot().get("active_module_id") or "B04")
            try:
                idx = self.gaokao_biology.generate_index(self.ai_store, mid, profile=self._ai_profile("generator"))
                return {"ok": True, "index": idx, "biology": self.gaokao_biology.snapshot()}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if atype == "bio_generate_exercise":
            mid = str(body.get("module_id") or self.gaokao_biology.snapshot().get("active_module_id") or "B04")
            try:
                ex = self.gaokao_biology.generate_exercise(
                    self.ai_store,
                    mid,
                    difficulty=str(body.get("difficulty") or "standard"),
                    focus=str(body.get("focus") or ""),
                    profile=self._ai_profile("generator"),
                    keep_current=bool(body.get("keep_current")),
                    question_prompt=body.get("question_prompt") or "",
                )
                ex = self._verify_exercise(ex, "biology")
                return {"ok": True, "exercise": ex, "biology": self.gaokao_biology.snapshot()}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if atype == "bio_dispute_exercise":
            mid = str(body.get("module_id") or self.gaokao_biology.snapshot().get("active_module_id") or "B04")
            try:
                ex = self.gaokao_biology.dispute_exercise(mid)
                return {"ok": True, "exercise": ex, "biology": self.gaokao_biology.snapshot()}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if atype == "bio_submit_attempt":
            mid = str(body.get("module_id") or self.gaokao_biology.snapshot().get("active_module_id") or "B04")
            try:
                ex = self.gaokao_biology.submit_attempt(
                    self.ai_store,
                    mid,
                    str(body.get("exercise_id") or ""),
                    str(body.get("user_answer") or ""),
                    profile=self._ai_profile("evaluator"),
                )
                return {"ok": True, "exercise": ex, "biology": self.gaokao_biology.snapshot()}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if atype == "gke_select_module":
            self.gaokao_english.set_active_module(str(body.get("module_id") or "E03"))
            return {"ok": True, "gaokao_english": self.gaokao_english.snapshot()}

        if atype == "gke_toggle_memorized":
            res = self.gaokao_english.toggle_memorized(str(body.get("item_id") or ""))
            return {"ok": True, **res, "gaokao_english": self.gaokao_english.snapshot()}

        if atype == "gke_generate_index":
            mid = str(body.get("module_id") or self.gaokao_english.snapshot().get("active_module_id") or "E03")
            try:
                idx = self.gaokao_english.generate_index(self.ai_store, mid, profile=self._ai_profile("generator"))
                return {"ok": True, "index": idx, "gaokao_english": self.gaokao_english.snapshot()}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if atype == "gke_generate_exercise":
            mid = str(body.get("module_id") or self.gaokao_english.snapshot().get("active_module_id") or "E03")
            try:
                ex = self.gaokao_english.generate_exercise(
                    self.ai_store,
                    mid,
                    difficulty=str(body.get("difficulty") or "standard"),
                    focus=str(body.get("focus") or ""),
                    profile=self._ai_profile("generator"),
                    keep_current=bool(body.get("keep_current")),
                    question_prompt=body.get("question_prompt") or "",
                )
                ex = self._verify_exercise(ex, "gaokao_english")
                return {"ok": True, "exercise": ex, "gaokao_english": self.gaokao_english.snapshot()}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if atype == "gke_dispute_exercise":
            mid = str(body.get("module_id") or self.gaokao_english.snapshot().get("active_module_id") or "E03")
            try:
                ex = self.gaokao_english.dispute_exercise(mid)
                return {"ok": True, "exercise": ex, "gaokao_english": self.gaokao_english.snapshot()}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if atype == "gke_submit_attempt":
            mid = str(body.get("module_id") or self.gaokao_english.snapshot().get("active_module_id") or "E03")
            try:
                ex = self.gaokao_english.submit_attempt(
                    self.ai_store,
                    mid,
                    str(body.get("exercise_id") or ""),
                    str(body.get("user_answer") or ""),
                    profile=self._ai_profile("evaluator"),
                )
                return {"ok": True, "exercise": ex, "gaokao_english": self.gaokao_english.snapshot()}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if atype == "set_basic_mode":
            subj = str(body.get("subject") or "").strip().lower()
            en = bool(body.get("enabled", False))
            if subj == "oep":
                return {"ok": True, "oep": self.oep_math.set_basic_mode(en)}
            if subj == "physics":
                return {"ok": True, "physics": self.gaokao_physics.set_basic_mode(en)}
            if subj == "chinese":
                return {"ok": True, "chinese": self.gaokao_chinese.set_basic_mode(en)}
            if subj == "chemistry":
                return {"ok": True, "chemistry": self.gaokao_chemistry.set_basic_mode(en)}
            if subj == "biology":
                return {"ok": True, "biology": self.gaokao_biology.set_basic_mode(en)}
            if subj == "gaokao_english":
                return {"ok": True, "gaokao_english": self.gaokao_english.set_basic_mode(en)}
            return {"ok": False, "error": f"不支持的学科：{subj}"}

        if atype == "set_module_targets":
            subj = str(body.get("subject") or "").strip().lower()
            mid = body.get("module_id")
            diff = body.get("difficulty")
            nov = body.get("novelty")
            diff_val = int(diff) if diff is not None and str(diff).strip() != "" else None
            nov_val = int(nov) if nov is not None and str(nov).strip() != "" else None
            if subj == "oep":
                return {"ok": True, "oep": self.oep_math.set_targets(difficulty=diff_val, novelty=nov_val, subject="oep", module_id=mid)}
            if subj == "physics":
                return {"ok": True, "physics": self.gaokao_physics.set_targets(difficulty=diff_val, novelty=nov_val, module_id=mid)}
            if subj == "chinese":
                return {"ok": True, "chinese": self.gaokao_chinese.set_targets(difficulty=diff_val, novelty=nov_val, module_id=mid)}
            if subj == "chemistry":
                return {"ok": True, "chemistry": self.gaokao_chemistry.set_targets(difficulty=diff_val, novelty=nov_val, module_id=mid)}
            if subj == "biology":
                return {"ok": True, "biology": self.gaokao_biology.set_targets(difficulty=diff_val, novelty=nov_val, module_id=mid)}
            if subj == "gaokao_english":
                return {"ok": True, "gaokao_english": self.gaokao_english.set_targets(difficulty=diff_val, novelty=nov_val, module_id=mid)}
            return {"ok": False, "error": f"不支持的学科：{subj}"}

        if atype == "ai_save_profile":
            try:
                cfg = self.ai_store.save_profile(
                    label=str(body.get("label") or ""),
                    protocol=str(body.get("protocol") or "openai"),
                    base_url=str(body.get("base_url") or ""),
                    model=str(body.get("model") or ""),
                    api_key=str(body.get("api_key") or ""),
                    profile_id=body.get("profile_id"),
                )
                return {"ok": True, "ai_models": cfg}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if atype == "ai_delete_profile":
            try:
                cfg = self.ai_store.delete_profile(str(body.get("profile_id") or ""))
                return {"ok": True, "ai_models": cfg}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if atype == "ai_assign_role":
            role = str(body.get("role") or "")
            pid = str(body.get("profile_id") or "").strip() or None
            if role not in ("teacher", "generator", "verifier", "evaluator", "compressor"):
                return {"ok": False, "error": f"未知角色：{role}"}
            with self.ai_store._lock:
                self.ai_store._state["models"]["roles"][role] = pid
                self.ai_store._save()
            return {"ok": True, "ai_models": self._oit_public_model_config()}

        if atype == "open_oit_ai_settings":
            if callable(self.show_page):
                try:
                    self.show_page("settings")
                except Exception:
                    pass
            return {"ok": True}

        if atype == "ai_discover_models":
            try:
                models = self.ai_store.discover_models(
                    base_url=str(body.get("base_url") or ""),
                    protocol=str(body.get("protocol") or "openai"),
                    api_key=str(body.get("api_key") or ""),
                    profile_id=str(body.get("profile_id") or ""),
                )
                return {"ok": True, "models": models}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if atype == "ai_save_teacher_style":
            preset_val = body.get("preset")
            st = self.ai_store.save_teacher_style(
                str(body.get("custom") or ""),
                course=str(body.get("course") or "").strip() or None,
                preset=str(preset_val).strip() if preset_val is not None else None,
            )
            return {"ok": True, "teacher_style": self.ai_store.get_teacher_style()}

        if atype == "ai_save_context_settings":
            try:
                ctx = self.ai_store.save_context_settings(
                    auto_compress=bool(body.get("auto_compress", True)),
                    compress_ratio_pct=body.get("compress_ratio_pct"),
                    estimated_token_threshold=body.get("estimated_token_threshold"),
                )
                return {"ok": True, "ai_context": ctx}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if atype == "ai_edit_live_memory":
            try:
                mems = self.ai_store.upsert_live_memory(
                    body=str(body.get("body") or ""),
                    memory_id=body.get("memory_id"),
                    active=bool(body.get("active", True)),
                )
                active_cid = str(body.get("course") or self.store.snapshot().get("active_course") or "").strip() or None
                return {"ok": True, "live_memories": mems, "ai_context": self.ai_store.context_snapshot(course=active_cid)}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if atype == "ai_compress_context":
            try:
                course = str(body.get("course") or self.store.snapshot().get("active_course") or "").strip() or None
                res = self.ai_store.compress_context(course=course, fallback_profile=self._ai_profile("compressor"))
                return {"ok": True, **res}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if atype == "ai_teacher_ask":
            course = str(body.get("course") or self.store.snapshot().get("active_course") or "music")
            desc = self.registry.get(course)
            course_label = desc.name if desc else course
            prompt = str(body.get("prompt") or "").strip()
            image_data = str(body.get("image") or "").strip()
            unit = str(body.get("unit") or "")
            unit_info = str(body.get("unit_info") or "")
            exercise_id = str(body.get("exercise_id") or "")
            req_id = str(body.get("request_id") or uuid.uuid4().hex)
            if not prompt and not image_data:
                return {"ok": False, "error": "请输入提问内容或粘贴图片。"}
            fallback = self._ai_profile("teacher")
            job_id = f"tjob_{uuid.uuid4().hex[:10]}"
            with self._teacher_jobs_lock:
                self._teacher_jobs[job_id] = {"status": "running"}
                self._prune_jobs(self._teacher_jobs)

            learner_summary = self._build_learner_summary(course)

            def _run_teacher():
                try:
                    res = self.ai_store.ask_teacher(
                        course=course,
                        course_label=course_label,
                        prompt=prompt,
                        unit=unit,
                        unit_info=unit_info,
                        learner_summary=learner_summary,
                        request_id=req_id,
                        image_data=image_data,
                        fallback_profile=fallback,
                    )
                    reply_text = str((res.get("exchange") or {}).get("reply") or res.get("reply") or "")
                    teacher_confirmed = bool(
                        exercise_id and body.get("practice_mode", True)
                        and re.search(r"\[NEXT_READY\]\s*$", reply_text, re.IGNORECASE)
                        and self._confirm_practice_exercise(course, unit, exercise_id=exercise_id)
                    )
                    payload = {"status": "done", **res, "teacher_confirmed": teacher_confirmed}
                    with self._teacher_jobs_lock:
                        self._teacher_jobs[job_id] = payload
                    srv = self._web_server
                    if srv is not None and not self._destroyed:
                        srv.notify("teacher_job", {"job_id": job_id, **payload})
                        if teacher_confirmed:
                            srv.notify("update", {})
                except Exception as exc:
                    with self._teacher_jobs_lock:
                        self._teacher_jobs[job_id] = {"status": "error", "error": str(exc)}
                    srv = self._web_server
                    if srv is not None and not self._destroyed:
                        srv.notify("teacher_job", {"job_id": job_id, "status": "error", "error": str(exc)})

            threading.Thread(target=_run_teacher, daemon=True, name="OIT-course-teacher").start()
            return {"ok": True, "status": "running", "job_id": job_id}

        if atype == "ai_teacher_job_status":
            jid = str(body.get("job_id") or "")
            with self._teacher_jobs_lock:
                job = self._teacher_jobs.get(jid)
            if not job:
                return {"ok": False, "error": "job_not_found"}
            return {"ok": True, **job}

        if atype == "add_trigger":
            try:
                item = self.store.add_trigger(
                    course=str(body.get("course") or self.store.snapshot().get("active_course") or "music"),
                    cue=str(body.get("cue") or ""),
                    strategy=str(body.get("strategy") or ""),
                    unit=str(body.get("unit") or ""),
                )
                return {"ok": True, "trigger": item, "triggers": self.store.list_triggers()}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if atype == "remove_trigger":
            ok = self.store.remove_trigger(str(body.get("id") or ""))
            return {"ok": ok, "triggers": self.store.list_triggers()}

        if atype == "ai_search_exchanges":
            hits = self.ai_store.search_exchanges(
                query=str(body.get("query") or ""),
                course=str(body.get("course") or ""),
                limit=int(body.get("limit") or 20),
            )
            return {"ok": True, "hits": hits}

        if atype == "ext_add_problem":
            try:
                prob = self.ai_store.add_external_problem(
                    title=str(body.get("title") or ""),
                    content=str(body.get("content") or ""),
                    image=str(body.get("image") or ""),
                    course=str(body.get("course") or "external"),
                )
                return {"ok": True, "problem": prob, "external_problems": self.ai_store.list_external_problems()}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if atype == "ext_get_problem":
            prob = self.ai_store.get_external_problem(str(body.get("id") or ""))
            if not prob:
                return {"ok": False, "error": "找不到该外部题目。"}
            return {"ok": True, "problem": prob}

        if atype == "ext_remove_problem":
            ok = self.ai_store.remove_external_problem(str(body.get("id") or ""))
            return {"ok": ok, "external_problems": self.ai_store.list_external_problems()}

        if atype == "ext_ask_problem":
            pid = str(body.get("id") or "")
            prompt = str(body.get("prompt") or "").strip()
            if not pid or not prompt:
                return {"ok": False, "error": "请选择题目并输入提问内容。"}
            fallback = self._ai_profile("teacher")
            job_id = f"ejob_{uuid.uuid4().hex[:10]}"
            with self._teacher_jobs_lock:
                self._teacher_jobs[job_id] = {"status": "running"}
                self._prune_jobs(self._teacher_jobs)

            def _run_ext():
                try:
                    prob = self.ai_store.ask_external_problem(problem_id=pid, prompt=prompt, fallback_profile=fallback)
                    with self._teacher_jobs_lock:
                        self._teacher_jobs[job_id] = {"status": "done", "problem": prob}
                    srv = self._web_server
                    if srv is not None and not self._destroyed:
                        srv.notify("teacher_job", {"job_id": job_id, "status": "done", "problem": prob})
                except Exception as exc:
                    with self._teacher_jobs_lock:
                        self._teacher_jobs[job_id] = {"status": "error", "error": str(exc)}
                    srv = self._web_server
                    if srv is not None and not self._destroyed:
                        srv.notify("teacher_job", {"job_id": job_id, "status": "error", "error": str(exc)})

            threading.Thread(target=_run_ext, daemon=True, name="OIT-ext-ask").start()
            return {"ok": True, "status": "running", "job_id": job_id}

        if atype == "camera_devices":
            devs = []
            try:
                from recorder import camera_devices
                for d in (camera_devices() or []):
                    devs.append({"id": f"pc|{d.get('id') or ''}", "name": f"本机 · {d.get('name') or '摄像头'}"})
            except Exception:
                pass
            if self.sync is not None:
                try:
                    plat = self.sync.peers()
                    for s in self.sync.device_states():
                        if not s.get("online"):
                            continue
                        p = plat.get(s["id"]) or {}
                        if str(p.get("platform", "")).lower().startswith("android"):
                            pname = str(s.get("name") or p.get("name") or "手机")
                            devs.append({"id": f"phone|{s['id']}", "name": f"手机相机 · {pname}"})
                except Exception:
                    pass
            return {"ok": True, "devices": devs}

        if atype == "camera_capture":
            try:
                cam = str(body.get("camera") or "").strip()
                if cam.startswith("phone|"):
                    if self.sync is None:
                        return {"ok": False, "error": "设备同步未就绪，无法调用手机相机。"}
                    pid = cam[6:]
                    raw = self.sync.request_phone_photo(pid)
                    b64 = base64.b64encode(raw).decode("ascii")
                    mime = "image/jpeg" if raw[:2] == b"\xff\xd8" else "image/png"
                    return {"ok": True, "image": f"data:{mime};base64,{b64}"}
                from camera_capture import capture
                local_cam = cam[3:] if cam.startswith("pc|") else cam
                raw = capture(camera=local_cam)
                if not raw:
                    return {"ok": False, "error": "没有找到可用的摄像头或拍照失败。"}
                b64 = base64.b64encode(raw).decode("ascii")
                return {"ok": True, "image": f"data:image/png;base64,{b64}"}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if atype == "export_course_archive":
            data = self.ai_store.export_archive_data(self.store)
            return {"ok": True, "archive": data}

        return {"ok": False, "error": f"unknown_action:{atype}"}
