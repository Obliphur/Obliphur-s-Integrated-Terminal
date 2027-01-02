# -*- coding: utf-8 -*-
"""学习报告、能力框架、证据重判、历史对比与统一训练会话动作处理器。"""

from __future__ import annotations

import copy
import time
from typing import Any

from course.adaptive_selector import decide_next_item
from course.competency_evidence import (
    build_profile_report,
    convert_question_to_practice,
    default_competency_state,
    finish_session,
    local_day_from_ms,
    migrate_legacy_lesson_records,
    new_session,
    record_active_span,
    split_active_spans_by_day,
    update_session_current_question,
)
from course.competency_framework import (
    BUILTIN_FRAMEWORK_COURSES,
    build_builtin_framework,
    builtin_framework_aligned,
    generate_framework_ai,
)
from course.course_ai import call_model_text
from course.learning_report import (
    compare_reports,
    compute_overview_stats,
    generate_teacher_commentary,
    list_reports,
    resolve_period,
)


def _as_int(val: Any, default: int = 0) -> int:
    try:
        if val is None or val == "":
            return default
        return int(val)
    except (TypeError, ValueError):
        return default


def _clamp_pair(raw: Any, default_pair: list[int]) -> list[int]:
    if isinstance(raw, (list, tuple)) and len(raw) >= 2:
        lo = max(0, min(100, _as_int(raw[0], default_pair[0])))
        hi = max(0, min(100, _as_int(raw[1], default_pair[1])))
        return [min(lo, hi), max(lo, hi)]
    return list(default_pair)


class _ReportHandlersMixin:
    """学习报告与统一能力训练动作（浏览/概况/画像/历史/对比零额外模型请求）。"""

    def _notify_report_update(self) -> None:
        srv = getattr(self, "_web_server", None)
        if srv is not None:
            try:
                srv.notify("update")
            except Exception:
                pass

    def _get_comp_state(self) -> dict[str, Any]:
        store = getattr(self, "store", None)
        if store is not None and hasattr(store, "get_competency_state"):
            return store.get_competency_state()
        return default_competency_state()

    def _ensure_builtin_frameworks(self, course_id: str) -> None:
        """内置三科的旧框架若用了模型自选 ID，按 Stage 0 规范重建并保存。"""
        cid = str(course_id or "").strip()
        targets = list(BUILTIN_FRAMEWORK_COURSES) if cid == "all" else (
            [cid] if cid in BUILTIN_FRAMEWORK_COURSES else []
        )
        if not targets:
            return
        try:
            comp = self._get_comp_state()
            for target in targets:
                if self._get_saved_framework(comp, target) is None:
                    self._ensure_competency_framework_after_outline(target, outline_changed=False)
                    comp = self._get_comp_state()
        except Exception:
            pass

    def _update_training_session_locked(self, sid: str, mutate) -> dict[str, Any] | None:
        """在 competency 锁内重读并增量修改训练会话，避免把旧副本整条覆盖回去。"""
        store = getattr(self, "store", None)
        if store is None:
            return None
        if hasattr(store, "_comp_ref") and getattr(store, "_lock", None) is not None:
            with store._lock:
                comp = store._comp_ref()
                ses = (comp.get("sessions") or {}).get(sid)
                if not isinstance(ses, dict):
                    return None
                mutate(ses)
                return store.save_training_session(ses)
        comp = self._get_comp_state()
        ses = (comp.get("sessions") or {}).get(sid)
        if not isinstance(ses, dict):
            return None
        mutate(ses)
        return store.save_training_session(ses)

    def _get_saved_framework(self, comp: dict[str, Any], course_id: str) -> dict[str, Any] | None:
        """仅返回已持久化保存且有效的能力框架；缺失时返回 None（绝不回退试点框架）。"""
        cid = str(course_id or "").strip()
        if not cid or cid == "all":
            return None
        fws = comp.get("frameworks") if isinstance(comp.get("frameworks"), dict) else {}
        fw = fws.get(cid)
        if cid in BUILTIN_FRAMEWORK_COURSES and not builtin_framework_aligned(cid, fw):
            return None
        if isinstance(fw, dict) and fw.get("dimensions"):
            return copy.deepcopy(fw)
        return None

    def _collect_subject_outline_and_titles(self, course_id: str) -> tuple[str, dict[str, Any], list[str]]:
        """采集学科完整章节大纲与已有章节/课时标题（用于独立生成素养体系及反照搬校验）。"""
        cid = str(course_id or "").strip()
        chapters: list[dict[str, Any]] = []
        forbidden: list[str] = []
        seen_titles: set[str] = set()

        def _add_title(val: Any) -> None:
            t = str(val or "").strip()
            if t and t not in seen_titles:
                seen_titles.add(t)
                forbidden.append(t)

        pstore = self._practice_store(cid) if hasattr(self, "_practice_store") else None
        if pstore is not None:
            try:
                snap = pstore.snapshot()
                mods = snap.get("modules") or []
                for m in mods:
                    if not isinstance(m, dict) or not m.get("id"):
                        continue
                    mid = str(m["id"])
                    mname = str(m.get("name") or mid)
                    _add_title(mname)
                    scope = str(m.get("scope") or "").strip()
                    focus = str(m.get("teaching_focus") or "").strip()
                    summary = str(m.get("summary") or m.get("description") or "").strip()
                    chapters.append({
                        "id": mid,
                        "name": mname,
                        "scope": scope[:240],
                        "teaching_focus": focus[:240],
                        "summary": summary[:160],
                    })
                    # 收集已有索引/课时标题作为 forbidden_titles
                    try:
                        if hasattr(pstore, "_compile_lessons_unlocked"):
                            with pstore._lock:
                                for lsn in pstore._compile_lessons_unlocked(mid):
                                    _add_title(lsn.get("title"))
                    except Exception:
                        pass
            except Exception:
                pass

        if not chapters:
            chapters = self._list_subject_chapters(cid)
            for ch in chapters:
                _add_title(ch.get("name"))

        lines: list[str] = []
        for ch in chapters:
            parts = [f"{ch['id']} 《{ch['name']}》"]
            if ch.get("scope"):
                parts.append(f"范围：{ch['scope']}")
            if ch.get("teaching_focus"):
                parts.append(f"教研重点：{ch['teaching_focus']}")
            if ch.get("summary"):
                parts.append(f"简介：{ch['summary']}")
            lines.append(" | ".join(parts))
        outline_text = "\n".join(lines) or f"学科：{cid}"
        chapter_hint = {
            ch["id"]: {"name": ch["name"], "target_level": "III", "review_days": 7}
            for ch in chapters
        }
        return outline_text, chapter_hint, forbidden

    def _ensure_competency_framework_after_outline(
        self,
        course_id: str,
        *,
        outline_changed: bool = False,
    ) -> dict[str, Any]:
        """大纲更新或首次开启训练时检查素养框架：缺失且有模型则自动生成一次；已有且大纲变更仅提示建议更新。"""
        cid = str(course_id or "").strip()
        if not cid or cid == "all":
            return {"framework_status": "pending", "suggest_framework_update": False}
        comp = self._get_comp_state()
        existing = self._get_saved_framework(comp, cid)
        if existing is not None:
            return {
                "framework_status": "ready",
                "suggest_framework_update": bool(outline_changed),
            }
        if cid in BUILTIN_FRAMEWORK_COURSES:
            try:
                saved = self.store.save_competency_framework(cid, build_builtin_framework(cid))
                self._notify_report_update()
                return {"framework_status": "ready", "suggest_framework_update": False, "framework": saved}
            except Exception as exc:
                return {
                    "framework_status": "pending",
                    "suggest_framework_update": False,
                    "framework_error": str(exc),
                }
        chat_fn = self._build_role_chat_fn("generator") if hasattr(self, "_build_role_chat_fn") else None
        if chat_fn is None:
            return {"framework_status": "pending", "suggest_framework_update": False}
        try:
            outline_text, chapter_hint, forbidden_titles = self._collect_subject_outline_and_titles(cid)
            new_fw, err = generate_framework_ai(
                cid,
                outline_text,
                chapter_hint,
                chat_fn,
                old_fw=None,
                forbidden_titles=forbidden_titles,
            )
            if err or not isinstance(new_fw, dict):
                return {
                    "framework_status": "pending",
                    "suggest_framework_update": False,
                    "framework_error": str(err or "生成能力框架失败"),
                }
            saved = self.store.save_competency_framework(cid, new_fw)
            self._notify_report_update()
            return {
                "framework_status": "ready",
                "suggest_framework_update": False,
                "framework": saved,
            }
        except Exception as exc:
            return {
                "framework_status": "pending",
                "suggest_framework_update": False,
                "framework_error": str(exc),
            }

    def _subject_catalog_items(self) -> list[dict[str, Any]]:
        try:
            items = self.registry.catalog() if getattr(self, "registry", None) else []
        except Exception:
            items = []
        out: list[dict[str, Any]] = []
        for item in items:
            if isinstance(item, dict) and item.get("id"):
                out.append({
                    "id": str(item["id"]),
                    "name": str(item.get("name") or item["id"]),
                    "short_label": str(item.get("short_label") or ""),
                    "enabled": bool(item.get("enabled", True)),
                })
        return out

    def _list_subject_chapters(self, course_id: str) -> list[dict[str, Any]]:
        cid = str(course_id or "").strip()
        if cid in BUILTIN_FRAMEWORK_COURSES:
            try:
                from course.stage0 import STAGE0_CONTENT, unit_sort_key

                pack = STAGE0_CONTENT.get(cid) or {}
                units = dict(pack.get("units") or {})
                exam = pack.get("exam")
                if isinstance(exam, dict) and exam.get("unit_id"):
                    units[str(exam["unit_id"])] = exam
                return [
                    {
                        "id": str(uid),
                        "name": str((units[uid] or {}).get("title") or uid),
                        "summary": str((units[uid] or {}).get("objective") or "")[:160],
                    }
                    for uid in sorted(units.keys(), key=unit_sort_key)
                    if isinstance(units[uid], dict)
                ]
            except Exception:
                return []
        pstore = self._practice_store(cid) if hasattr(self, "_practice_store") else None
        if pstore is not None:
            try:
                snap = pstore.snapshot()
                mods = snap.get("modules") or []
                return [
                    {
                        "id": str(m.get("id") or ""),
                        "name": str(m.get("name") or m.get("id") or ""),
                        "summary": str(m.get("summary") or m.get("description") or "")[:160],
                    }
                    for m in mods
                    if isinstance(m, dict) and m.get("id")
                ]
            except Exception:
                return []
        return []

    def _build_frameworks_meta(self, comp: dict[str, Any]) -> list[dict[str, Any]]:
        fws = comp.get("frameworks") if isinstance(comp.get("frameworks"), dict) else {}
        legacy = comp.get("legacy_archive") if isinstance(comp.get("legacy_archive"), dict) else {}
        meta = []
        seen: set[str] = set()
        for item in self._subject_catalog_items():
            cid = item["id"]
            seen.add(cid)
            fw = fws.get(cid) if isinstance(fws.get(cid), dict) else None
            meta.append({
                "course_id": cid,
                "name": item["name"],
                "enabled": item["enabled"],
                "exists": fw is not None,
                "version": int(fw.get("version") or 0) if fw else 0,
                "model": str(fw.get("model") or "") if fw else "",
                "has_legacy_archive": cid in legacy,
            })
        for cid, fw in fws.items():
            if cid not in seen and isinstance(fw, dict):
                meta.append({
                    "course_id": str(cid),
                    "name": str(cid),
                    "enabled": True,
                    "exists": True,
                    "version": int(fw.get("version") or 1),
                    "model": str(fw.get("model") or ""),
                    "has_legacy_archive": cid in legacy,
                })
        return meta

    def _list_recent_sessions(
        self, comp: dict[str, Any], course_id: str = "all", limit: int = 40, *, selected_id: str = "",
    ) -> list[dict[str, Any]]:
        cid = str(course_id or "all").strip()
        ses_map = comp.get("sessions") if isinstance(comp.get("sessions"), dict) else {}
        rows = []
        for sid, ses in ses_map.items():
            if not isinstance(ses, dict):
                continue
            s_cid = str(ses.get("course_id") or "")
            if cid != "all" and s_cid != cid:
                continue
            spans = split_active_spans_by_day(ses.get("active_spans") or [])
            rows.append({
                "id": str(ses.get("id") or sid),
                "course_id": s_cid,
                "mode": str(ses.get("mode") or "smart"),
                "scope": str(ses.get("scope") or "chapter"),
                "scope_ids": list(ses.get("scope_ids") or []),
                "started_at": _as_int(ses.get("started_at"), 0),
                "ended_at": _as_int(ses.get("ended_at"), 0),
                "question_count": len(set(str(q) for q in (ses.get("question_ids") or []) if q)),
                "active_duration_ms": sum(spans.values()),
            })
        rows.sort(key=lambda r: (r["started_at"], r["id"]), reverse=True)
        # 从历史报告打开的旧场次也要出现在下拉框中。
        return [row for i, row in enumerate(rows) if i < max(1, limit) or row["id"] == selected_id]

    def _build_role_chat_fn(self, role: str):
        profile = self._ai_profile(role) if hasattr(self, "_ai_profile") else None
        if not profile:
            return None

        def _chat(system_prompt: str, user_text: str) -> str:
            return call_model_text(
                profile,
                system_prompt,
                [{"role": "user", "content": user_text}],
                json_output=True,
            )

        return _chat

    def _get_teacher_style_effective(self, course_id: str) -> str:
        ai_store = getattr(self, "ai_store", None)
        if ai_store is None or not hasattr(ai_store, "get_teacher_style"):
            return ""
        try:
            cid = None if not course_id or course_id == "all" else course_id
            ts = ai_store.get_teacher_style(cid)
            if isinstance(ts, dict):
                return str(ts.get("effective") or ts.get("custom") or "")
            return str(ts or "")
        except Exception:
            return ""

    def _resolve_session_dates(self, comp: dict[str, Any], session_id: str) -> tuple[str, str]:
        if not session_id:
            return "", ""
        ses = (comp.get("sessions") or {}).get(session_id)
        if not isinstance(ses, dict):
            return "", ""
        started = _as_int(ses.get("started_at"), 0)
        # 训练跨午夜时，未结束的场次要统计至当前日期。
        ended = _as_int(ses.get("ended_at"), 0) or int(time.time() * 1000)
        if started <= 0:
            return "", ""
        s_day = local_day_from_ms(started)
        e_day = local_day_from_ms(max(started, ended))
        return s_day, e_day

    def _normalize_session_window(
        self, comp: dict[str, Any], course_id: str, preset: str, session_id: str,
        start_day: str, end_day: str,
    ) -> tuple[str, str, str]:
        """「本次训练」只看所选场次：没有选就给最近一场，并强制使用该场次自己的日期。"""
        if str(preset or "").strip() != "session":
            return "", start_day, end_day
        sid = str(session_id or "").strip()
        ses = (comp.get("sessions") or {}).get(sid)
        if not isinstance(ses, dict) or (course_id != "all" and ses.get("course_id") != course_id):
            sid = ""
            recent = self._list_recent_sessions(comp, course_id)
            if recent:
                sid = str(recent[0].get("id") or "")
        if sid:
            s_day, e_day = self._resolve_session_dates(comp, sid)
            if s_day and e_day:
                start_day, end_day = s_day, e_day
        return sid, start_day, end_day

    def _handle_report_action(self, atype: str, body: dict) -> dict | None:
        if not atype.startswith(("report_", "training_session_")):
            return None

        if atype == "report_get_overview":
            course_id = str(body.get("course_id") or "all").strip() or "all"
            self._ensure_builtin_frameworks(course_id)
            comp = self._get_comp_state()
            preset = str(body.get("preset") or "7d").strip() or "7d"
            start_day = str(body.get("start_day") or "").strip()
            end_day = str(body.get("end_day") or "").strip()
            session_id = str(body.get("session_id") or "").strip()
            session_id, start_day, end_day = self._normalize_session_window(
                comp, course_id, preset, session_id, start_day, end_day,
            )
            stats = compute_overview_stats(
                comp,
                course_id=course_id,
                preset=preset,
                start_day=start_day,
                end_day=end_day,
                session_id=session_id if preset == "session" else "",
                adaptive_enabled=self.store.adaptive_teaching_enabled(),
            )
            return {
                "ok": True,
                "overview": stats,
                "frameworks_meta": self._build_frameworks_meta(comp),
                "sessions": self._list_recent_sessions(comp, course_id, selected_id=session_id),
                "calls": 0,
            }

        if atype == "report_get_als_diagnostics":
            import config as _cfg
            if not _cfg.dev_mode_enabled():
                return {"ok": False, "error": "仅开发者模式可查看诊断信息"}
            course_id = str(body.get("course_id") or "all").strip() or "all"
            comp = self._get_comp_state()
            from course.teaching_policy import build_teaching_effect_report
            ev_rows = [r for r in (comp.get("evidence") or {}).values() if isinstance(r, dict)]
            report = build_teaching_effect_report(
                ev_rows,
                comp.get("sessions") or {},
                course_id=course_id,
                adaptive_enabled=self.store.adaptive_teaching_enabled(),
            )
            return {"ok": True, "course_id": course_id, "diagnostics": report.get("diagnostics") or {}, "level": report.get("level"), "calls": 0}

        if atype == "report_get_profile":
            course_id = str(body.get("course_id") or "all").strip() or "all"
            self._ensure_builtin_frameworks(course_id)
            comp = self._get_comp_state()
            preset = str(body.get("preset") or "7d").strip() or "7d"
            start_day = str(body.get("start_day") or "").strip()
            end_day = str(body.get("end_day") or "").strip()
            chapter_id = str(body.get("chapter_id") or "").strip()
            session_id = str(body.get("session_id") or "").strip()
            session_id, start_day, end_day = self._normalize_session_window(
                comp, course_id, preset, session_id, start_day, end_day,
            )
            period = resolve_period(preset, start_day=start_day, end_day=end_day, session_id=session_id)
            sessions = self._list_recent_sessions(comp, course_id, selected_id=session_id)
            if preset == "session" and not session_id:
                # 没有场次时仍保留画像框架，但不能回退到按日期统计普通作答。
                comp = {**comp, "evidence": {}}

            if course_id == "all":
                profile = build_profile_report(
                    comp,
                    "all",
                    start_day=period["start_day"],
                    end_day=period["end_day"],
                    as_of_day=period["end_day"],
                    session_id=session_id if preset == "session" else "",
                )
                return {
                    "ok": True,
                    "profile": profile,
                    "period": period,
                    "sessions": sessions,
                    "frameworks_meta": self._build_frameworks_meta(comp),
                    "is_pilot_preview": False,
                    "calls": 0,
                }

            fw = self._get_saved_framework(comp, course_id)
            profile = build_profile_report(
                comp,
                course_id,
                start_day=period["start_day"],
                end_day=period["end_day"],
                chapter_id=chapter_id,
                as_of_day=period["end_day"],
                session_id=session_id if preset == "session" else "",
            )
            legacy_map = comp.get("legacy_archive") if isinstance(comp.get("legacy_archive"), dict) else {}
            ch_targets = (fw.get("chapter_targets") if isinstance(fw.get("chapter_targets"), dict) else {}) if fw else {}
            return {
                "ok": True,
                "profile": profile,
                "period": period,
                "sessions": sessions,
                "framework": fw,
                "framework_status": "ready" if fw is not None else "pending",
                "is_pilot_preview": False,
                "chapters": self._list_subject_chapters(course_id),
                "chapter_target": copy.deepcopy(ch_targets.get(chapter_id)) if (fw and chapter_id) else None,
                "has_legacy_archive": course_id in legacy_map,
                "frameworks_meta": self._build_frameworks_meta(comp),
                "calls": 0,
            }

        if atype == "report_get_drilldown":
            comp = self._get_comp_state()
            course_id = str(body.get("course_id") or "all").strip() or "all"
            qids = {str(x).strip() for x in (body.get("question_ids") or []) if str(x).strip()}
            eids = {str(x).strip() for x in (body.get("evidence_ids") or []) if str(x).strip()}
            ev_map = comp.get("evidence") if isinstance(comp.get("evidence"), dict) else {}
            ses_map = comp.get("sessions") if isinstance(comp.get("sessions"), dict) else {}

            session_id = str(body.get("session_id") or "").strip()
            session_only = body.get("preset") == "session" or bool(session_id)
            start_day = str(body.get("start_day") or "").strip()
            end_day = str(body.get("end_day") or "").strip()
            matched = []
            matched_sids: set[str] = set()
            for eid, ev in ev_map.items():
                if not isinstance(ev, dict):
                    continue
                if course_id != "all" and str(ev.get("course_id") or "") != course_id:
                    continue
                ev_id = str(ev.get("id") or eid)
                sid = str(ev.get("session_id") or "")
                if session_only and (not session_id or sid != session_id):
                    continue
                # 分桶、错因及引用指定的是精确证据，不能再用同题其他小问/场次扩展结果。
                if eids:
                    if ev_id not in eids:
                        continue
                else:
                    if ev.get("voided") or str(ev.get("question_id") or eid) not in qids:
                        continue
                    day = str(ev.get("submitted_day") or local_day_from_ms(ev.get("submitted_at") or 0))
                    if (start_day and day < start_day) or (end_day and day > end_day):
                        continue
                matched.append(copy.deepcopy(ev))
                if sid:
                    matched_sids.add(sid)

            matched.sort(key=lambda r: (_as_int(r.get("submitted_at"), 0), _as_int(r.get("part_index"), 1)), reverse=True)
            sessions_info = {
                sid: {
                    "id": str(ses_map[sid].get("id") or sid),
                    "course_id": str(ses_map[sid].get("course_id") or ""),
                    "mode": str(ses_map[sid].get("mode") or ""),
                    "scope": str(ses_map[sid].get("scope") or ""),
                    "started_at": _as_int(ses_map[sid].get("started_at"), 0),
                    "ended_at": _as_int(ses_map[sid].get("ended_at"), 0),
                }
                for sid in matched_sids
                if isinstance(ses_map.get(sid), dict)
            }
            return {
                "ok": True,
                "evidence": matched,
                "sessions": sessions_info,
                "calls": 0,
            }

        if atype == "report_generate_framework":
            course_id = str(body.get("course_id") or "").strip()
            if not course_id or course_id == "all":
                return {"ok": False, "error": "请先选择具体学科再生成能力框架。"}
            use_ai = bool(body.get("use_ai", False))
            comp = self._get_comp_state()
            fws = comp.get("frameworks") if isinstance(comp.get("frameworks"), dict) else {}
            old_fw = fws.get(course_id) if isinstance(fws.get(course_id), dict) else None
            if course_id in BUILTIN_FRAMEWORK_COURSES:
                # 内置三科以 Stage 0 能力映射为准，不让模型自选能力 ID；
                # 这里同时修复历史模型框架与旧测试框架的 ID/章节错位。
                saved = self.store.save_competency_framework(course_id, build_builtin_framework(course_id))
                self._notify_report_update()
                return {"ok": True, "framework": saved, "used_ai": False, "calls": 0}

            if not use_ai:
                return {
                    "ok": False,
                    "error": "正式素养体系仅支持由模型独立生成，已取消试点框架写入。",
                    "calls": 0,
                }

            outline_text, chapter_hint, forbidden_titles = self._collect_subject_outline_and_titles(course_id)
            chat_fn = self._build_role_chat_fn("generator")
            if chat_fn is None:
                return {"ok": False, "error": "未配置可用的出题/架构模型，已保留现有能力框架。", "framework": old_fw, "calls": 0}
            new_fw, err = generate_framework_ai(
                course_id,
                outline_text,
                chapter_hint,
                chat_fn,
                old_fw=old_fw,
                forbidden_titles=forbidden_titles,
            )
            if err or not isinstance(new_fw, dict):
                return {"ok": False, "error": err or "生成能力框架失败，已保留旧框架。", "framework": old_fw, "calls": 1}
            saved = self.store.save_competency_framework(course_id, new_fw)
            self._notify_report_update()
            return {"ok": True, "framework": saved, "used_ai": True, "calls": 1}

        if atype == "report_regrade_evidence":
            eid = str(body.get("evidence_id") or "").strip()
            if not eid:
                return {"ok": False, "error": "缺少 evidence_id。"}
            passed_val = body.get("passed")
            voided_val = body.get("voided")
            updated, stale_ids = self.store.regrade_competency_evidence(
                eid,
                passed=bool(passed_val) if passed_val is not None else None,
                cause=str(body["cause"]) if "cause" in body and body["cause"] is not None else None,
                evidence_text=str(body["evidence_text"]) if "evidence_text" in body and body["evidence_text"] is not None else None,
                voided=bool(voided_val) if voided_val is not None else None,
            )
            if updated is None:
                return {"ok": False, "error": "未找到对应的评估证据。"}
            self._notify_report_update()
            return {"ok": True, "evidence": updated, "stale_report_ids": stale_ids}

        if atype == "report_list_history":
            comp = self._get_comp_state()
            reports = list_reports(
                comp,
                course_id=str(body.get("course_id") or "all").strip() or "all",
                report_type=str(body.get("report_type") or "").strip(),
                start_day=str(body.get("start_day") or "").strip(),
                end_day=str(body.get("end_day") or "").strip(),
            )
            return {"ok": True, "reports": reports, "calls": 0}

        if atype == "report_compare":
            comp = self._get_comp_state()
            reports_map = comp.get("reports") if isinstance(comp.get("reports"), dict) else {}
            id_a = str(body.get("report_id_a") or "").strip()
            id_b = str(body.get("report_id_b") or "").strip()
            rep_a = reports_map.get(id_a)
            rep_b = reports_map.get(id_b)
            if not isinstance(rep_a, dict) or not isinstance(rep_b, dict):
                return {"ok": False, "error": "请选择两份已存档报告进行对比。", "calls": 0}
            return {
                "ok": True,
                "comparison": compare_reports(rep_a, rep_b),
                "report_a": copy.deepcopy(rep_a),
                "report_b": copy.deepcopy(rep_b),
                "calls": 0,
            }

        if atype == "report_generate_commentary":
            course_id = str(body.get("course_id") or "all").strip() or "all"
            self._ensure_builtin_frameworks(course_id)
            comp = self._get_comp_state()
            report_type = str(body.get("report_type") or "weekly").strip() or "weekly"
            start_day = str(body.get("start_day") or "").strip()
            end_day = str(body.get("end_day") or "").strip()
            session_id = str(body.get("session_id") or "").strip()
            focus_question = str(body.get("focus_question") or "").strip()
            force_regen = bool(body.get("force_regenerate", False))

            if report_type == "session":
                session_id, start_day, end_day = self._normalize_session_window(
                    comp, course_id, "session", session_id, start_day, end_day,
                )
                if not session_id:
                    return {"ok": False, "error": "暂无训练场次，未发起请求。", "calls": 0}
            if not (start_day and end_day):
                preset_map = {"daily": "today", "weekly": "7d", "monthly": "30d", "session": "session", "custom": "custom"}
                period = resolve_period(preset_map.get(report_type, "7d"), start_day=start_day, end_day=end_day, session_id=session_id)
                start_day, end_day = period["start_day"], period["end_day"]

            # 先查缓存与有效记录数，避免不必要的模型构造/调用
            if not force_regen:
                existing_list = [
                    r for r in list_reports(comp, course_id=course_id, report_type=report_type)
                    if str(r.get("start_day") or "") == start_day
                    and str(r.get("end_day") or "") == end_day
                    and str(r.get("session_id") or "") == session_id
                ]
                if existing_list:
                    return {
                        "ok": True,
                        "report": existing_list[0],
                        "reused": True,
                        "created": False,
                        "calls": 0,
                    }

            stats_check = compute_overview_stats(
                comp,
                course_id=course_id,
                preset="session" if report_type == "session" and session_id else "custom",
                start_day=start_day,
                end_day=end_day,
                session_id=session_id if report_type == "session" else "",
            )
            if int(stats_check.get("completed_questions") or 0) <= 0:
                return {"ok": False, "error": "当前筛选范围内无有效训练记录，未发起请求。", "calls": 0}

            chat_fn = self._build_role_chat_fn("teacher") or self._build_role_chat_fn("evaluator")
            if chat_fn is None:
                return {"ok": False, "error": "未配置可用的主教师或批改模型，请先在「模型配置」中设置。", "calls": 0}

            teacher_style = self._get_teacher_style_effective(course_id)
            report, created, err = generate_teacher_commentary(
                comp,
                course_id=course_id,
                report_type=report_type,
                start_day=start_day,
                end_day=end_day,
                session_id=session_id if report_type == "session" else "",
                focus_question=focus_question,
                teacher_style=teacher_style,
                chat_fn=chat_fn,
                force_regenerate=force_regen,
            )
            if err or not isinstance(report, dict):
                return {"ok": False, "error": err or "生成点评失败，已保留旧报告。", "calls": 1}

            if created:
                saved = self.store.save_learning_report(report)
                self._notify_report_update()
            else:
                saved = report
            return {
                "ok": True,
                "report": saved,
                "reused": not created,
                "created": created,
                "calls": 1 if created else 0,
            }

        if atype == "report_migrate_legacy":
            course_id = str(body.get("course_id") or "").strip()
            if not course_id or course_id == "all":
                return {"ok": False, "error": "请选择具体学科进行旧记录归档。"}
            pstore = self._practice_store(course_id) if hasattr(self, "_practice_store") else None
            lesson_progress: dict[str, Any] = {}
            if pstore is not None:
                try:
                    snap = pstore.snapshot()
                    if isinstance(snap.get("lesson_progress"), dict):
                        lesson_progress = copy.deepcopy(snap["lesson_progress"])
                    elif hasattr(pstore, "_state") and isinstance(pstore._state.get("lesson_progress"), dict):
                        lesson_progress = copy.deepcopy(pstore._state["lesson_progress"])
                except Exception:
                    lesson_progress = {}
            store = self.store
            if getattr(store, "_lock", None) is not None and hasattr(store, "_comp_ref"):
                with store._lock:
                    comp = store._comp_ref()
                    record = migrate_legacy_lesson_records(comp, course_id, lesson_progress)
                    store.save_competency_state(comp)
            else:
                comp = self._get_comp_state()
                record = migrate_legacy_lesson_records(comp, course_id, lesson_progress)
                store.save_competency_state(comp)
            self._notify_report_update()
            return {"ok": True, "archive": record, "calls": 0}

        if atype == "training_session_start":
            course_id = str(body.get("course_id") or "oep").strip() or "oep"
            comp = self._get_comp_state()
            fw = self._get_saved_framework(comp, course_id)
            if fw is None:
                self._ensure_competency_framework_after_outline(course_id, outline_changed=False)
                comp = self._get_comp_state()
                fw = self._get_saved_framework(comp, course_id)
            ses = new_session(
                course_id,
                mode=str(body.get("mode") or "smart"),
                scope=str(body.get("scope") or "chapter"),
                scope_ids=[str(x) for x in (body.get("scope_ids") or []) if x],
                question_type=str(body.get("question_type") or "auto"),
                difficulty_range=_clamp_pair(body.get("difficulty_range"), [20, 80]),
                novelty_range=_clamp_pair(body.get("novelty_range"), [20, 80]),
                budget_questions=_as_int(body.get("budget_questions"), 0),
                budget_minutes=_as_int(body.get("budget_minutes"), 0),
            )
            from pages.course_page.handlers_gaokao import _training_current_exercise_eligible
            target = str(body.get("chapter_id") or "").strip().upper()
            explicit_target = bool(target)
            if target and ses["scope"] == "chapter" and not ses["scope_ids"]:
                ses["scope_ids"] = [target]
            decision = None
            if fw is not None:
                ev_list = [v for v in (comp.get("evidence") or {}).values() if isinstance(v, dict) and str(v.get("course_id") or "") == course_id]
                decision = decide_next_item(fw, ev_list, ses)
                # 单章入口明确传入 chapter_id。按能力、跨章推荐的入口则用本次决策的章节。
                if not target and (ses["scope"] != "chapter" or len(ses["scope_ids"]) > 1):
                    target = str(decision.get("chapter_id") or "").strip().upper()
            pstore = self._practice_store(course_id) if hasattr(self, "_practice_store") else None
            practice = None
            if pstore is not None:
                with pstore._lock:
                    practice = pstore.snapshot()
                    mid = practice.get("selected_module") or practice.get("active_module_id")
                    if target and target != mid:
                        try:
                            practice = pstore.set_module(target)
                            mid = practice.get("selected_module") or practice.get("active_module_id")
                        except ValueError as exc:
                            if explicit_target:
                                return {"ok": False, "error": str(exc)}
                    # 先切换仓库再读取对应章节的队列，避免把旧章节的题接入新会话。
                    cur_ex = practice.get("current_exercise")
                    queue = practice.get("exercise_queue") or []
                    if (queue and mid and not pstore.is_pending_exercise(cur_ex)
                            and _training_current_exercise_eligible(queue[0], ses, comp.get("evidence"))):
                        cur_ex = pstore.next_exercise(mid)
                        practice = pstore.snapshot()
                if _training_current_exercise_eligible(cur_ex, ses, comp.get("evidence")):
                    cur_qid = str(cur_ex["id"])
                    update_session_current_question(ses, {
                        "question_id": cur_qid, "id": cur_qid,
                        "stem": str(cur_ex.get("stem") or "")[:2000],
                        "chapter_id": str(cur_ex.get("module_id") or ""),
                        "effective_mode": str(cur_ex.get("effective_mode") or ""),
                        "assessment_plan": copy.deepcopy(cur_ex.get("assessment_plan") or []),
                    })
                    if fw is not None and ses["scope"] == "diagnosis":
                        decision = decide_next_item(fw, ev_list, ses)
            saved_ses = self.store.save_training_session(ses)
            self._notify_report_update()
            return {
                "ok": True,
                "session": saved_ses,
                "practice": practice,
                "decision": decision,
                "framework_status": "ready" if fw is not None else "pending",
            }

        if atype == "training_session_span":
            sid = str(body.get("session_id") or "").strip()
            if not sid:
                return {"ok": False, "error": "缺少 session_id。"}
            s_ms = _as_int(body.get("start_ms"), 0)
            e_ms = _as_int(body.get("end_ms"), 0)
            if not (e_ms > s_ms > 0):
                comp = self._get_comp_state()
                ses = (comp.get("sessions") or {}).get(sid)
                if not isinstance(ses, dict):
                    return {"ok": False, "error": "未找到训练会话。"}
                return {"ok": True, "session": ses}

            def _mutate_span(ses):
                record_active_span(ses, s_ms, e_ms)

            saved_ses = self._update_training_session_locked(sid, _mutate_span)
            if not saved_ses:
                return {"ok": False, "error": "未找到训练会话。"}
            return {"ok": True, "session": saved_ses}

        if atype == "training_session_next":
            sid = str(body.get("session_id") or "").strip()
            if not sid:
                return {"ok": False, "error": "缺少 session_id。"}
            comp = self._get_comp_state()
            ses = (comp.get("sessions") or {}).get(sid)
            if not isinstance(ses, dict):
                return {"ok": False, "error": "未找到训练会话。"}
            cid = str(ses.get("course_id") or "oep")
            next_qid = str(body.get("question_id") or "").strip()
            if next_qid:
                # 切到下一题：把当前题更新为新题（question_ids 已登记，不重复计数）
                def _mutate_next(s):
                    qinfo = {"question_id": next_qid, "id": next_qid}
                    try:
                        pstore = self._practice_store(cid) if hasattr(self, "_practice_store") else None
                        if pstore is not None and hasattr(pstore, "_state"):
                            snap = pstore.snapshot()
                            cand = [snap.get("current_exercise")] + list(snap.get("exercise_queue") or [])
                            found = next((e for e in cand if isinstance(e, dict) and str(e.get("id") or "") == next_qid), None)
                            if found:
                                qinfo.update({
                                    "id": str(found.get("id") or next_qid),
                                    "stem": str(found.get("stem") or "")[:2000],
                                    "chapter_id": str(found.get("module_id") or ""),
                                    "effective_mode": str(found.get("effective_mode") or ""),
                                    "assessment_plan": copy.deepcopy(found.get("assessment_plan") or []),
                                })
                    except Exception:
                        pass
                    update_session_current_question(s, qinfo, make_current=True)
                saved_next = self._update_training_session_locked(sid, _mutate_next)
                if saved_next:
                    ses = saved_next
            fw = self._get_saved_framework(comp, cid)
            decision = None
            if fw is not None:
                ev_list = [v for v in (comp.get("evidence") or {}).values() if isinstance(v, dict) and str(v.get("course_id") or "") == cid]
                decision = decide_next_item(fw, ev_list, ses)
            return {
                "ok": True,
                "session": ses,
                "decision": decision,
                "framework_status": "ready" if fw is not None else "pending",
            }

        if atype == "training_session_convert_practice":
            sid = str(body.get("session_id") or "").strip()
            qid = str(body.get("question_id") or "").strip()
            if not sid and qid and body.get("course_id") and body.get("module_id"):
                # 从学科页直接进入时没有训练会话，只允许将正在做的这一题转练。
                store = self._practice_store(str(body["course_id"]))
                if store is None:
                    return {"ok": False, "error": "未找到当前学科。"}
                with store._lock:
                    slot = store._state.get("exercises", {}).get(str(body["module_id"]))
                    current = (slot[0] if slot else None) if isinstance(slot, list) else slot
                    if not isinstance(current, dict) or current.get("id") != qid or not store.is_pending_exercise(current):
                        return {"ok": False, "error": "当前题目已变化，请重新进入刷题。"}
                    sid = str(current.get("training_session_id") or "")
                    if not sid:
                        current["converted_to_practice"] = True
                        store._save()
                        return {"ok": True, "question_id": qid}
            if not sid or not qid:
                return {"ok": False, "error": "缺少 session_id 或 question_id。"}
            comp = self._get_comp_state()
            cur_ses = (comp.get("sessions") or {}).get(sid)
            if not isinstance(cur_ses, dict):
                return {"ok": False, "error": "未找到训练会话。"}
            cur_q = cur_ses.get("current_question") if isinstance(cur_ses.get("current_question"), dict) else {}
            known_qids = {str(x).strip() for x in (cur_ses.get("question_ids") or []) if str(x).strip()}
            cur_qid = str(cur_q.get("question_id") or cur_q.get("id") or "").strip()
            if qid != cur_qid and qid not in known_qids:
                return {"ok": False, "error": "该题不属于本次训练会话，未记录转练。"}
            def _mutate_convert(ses):
                ok = convert_question_to_practice(ses, qid)
                # 不论当前题是否匹配，都记入单题转换名单，避免会话切题/同步后丢失转练状态
                converted = list(ses.get("converted_question_ids") or [])
                if qid not in converted:
                    converted.append(qid)
                    ses["converted_question_ids"] = converted
                ses["updated_at"] = max(_as_int(ses.get("updated_at"), 0), int(time.time() * 1000))
                return ok or qid in converted

            saved_ses = self._update_training_session_locked(sid, _mutate_convert)
            if saved_ses and hasattr(self.store, "reclassify_question_evidence_as_practice"):
                try:
                    self.store.reclassify_question_evidence_as_practice(
                        str(saved_ses.get("course_id") or ""), qid, session_id=sid,
                    )
                except Exception:
                    return {"ok": False, "error": "更新本场作答记录失败，请重试转练。"}
            if not saved_ses:
                return {"ok": False, "error": "未找到训练会话。"}
            self._notify_report_update()
            return {"ok": True, "session": saved_ses, "question_id": qid}

        if atype == "training_session_finish":
            sid = str(body.get("session_id") or "").strip()
            if not sid:
                return {"ok": False, "error": "缺少 session_id。"}
            ended_ms = _as_int(body.get("ended_at_ms"), 0)

            def _mutate_finish(ses):
                finish_session(ses, ended_ms)

            saved_ses = self._update_training_session_locked(sid, _mutate_finish)
            if not saved_ses:
                return {"ok": False, "error": "未找到训练会话。"}
            self._notify_report_update()
            return {"ok": True, "session": saved_ses}

        return None
