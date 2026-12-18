# -*- coding: utf-8 -*-
"""高考六科（数学 / 物理 / 语文 / 化学 / 生物 / 高考英语）统一动作处理器。"""

from __future__ import annotations

from i18n import tr


class _GaokaoHandlersMixin:
    """高考六科选章、出题、判卷、异议、基础模式与错题本操作。"""

    def _handle_list_gaokao(self, prefix: str, subj: str, store, default_mid: str, atype: str, body: dict) -> dict | None:
        if not atype.startswith(prefix):
            return None
        action = atype[len(prefix):]
        if action == "select_module":
            store.set_active_module(str(body.get("module_id") or default_mid))
            return {"ok": True, subj: store.snapshot()}
        if action == "toggle_memorized":
            res = store.toggle_memorized(str(body.get("item_id") or ""))
            return {"ok": True, **res, subj: store.snapshot()}
        mid = str(body.get("module_id") or store.snapshot().get("active_module_id") or default_mid)
        if action == "generate_index":
            try:
                idx = store.generate_index(self.ai_store, mid, profile=self._ai_profile("generator"))
                return {"ok": True, "index": idx, subj: store.snapshot()}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}
        if action == "generate_exercise":
            try:
                ex = store.generate_exercise(
                    self.ai_store,
                    mid,
                    difficulty=str(body.get("difficulty") or "standard"),
                    focus=str(body.get("focus") or ""),
                    profile=self._ai_profile("generator"),
                    keep_current=bool(body.get("keep_current")),
                    question_prompt=body.get("question_prompt") or "",
                )
                ex = self._verify_exercise(ex, subj)
                return {"ok": True, "exercise": ex, subj: store.snapshot()}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}
        if action == "dispute_exercise":
            try:
                ex = store.dispute_exercise(mid)
                return {"ok": True, "exercise": ex, subj: store.snapshot()}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}
        if action == "submit_attempt":
            try:
                ex = store.submit_attempt(
                    self.ai_store,
                    mid,
                    str(body.get("exercise_id") or ""),
                    str(body.get("user_answer") or ""),
                    profile=self._ai_profile("evaluator"),
                )
                return {"ok": True, "exercise": ex, subj: store.snapshot()}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}
        return None

    def _handle_gaokao_action(self, atype: str, body: dict) -> dict | None:
        if atype == 'practice_resume_save':
            subject = str(body.get('subject') or '')
            row = body.get('resume') or {}
            return {'ok': self.store.save_resume(subject, row, clear_id=str(body.get('clear_id') or ''))}
        if atype == 'practice_resume_open':
            subject = str(body.get('subject') or '')
            store = self._practice_store(subject)
            row = self.store.resumes().get(subject)
            if not row or row['ts'] != body.get('ts') or not store:
                return {'ok': False}
            if store.get_module(row['module_id'])['id'] != row['module_id']:
                return {'ok': False, 'error': '找不到断点所在的章节。'}
            store.set_module(row['module_id'])
            return {'ok': True, 'resume': row}

        # ---- 高考数学（oep） ----
        if atype == "oep_configure":
            en = bool(body.get("enabled", False))
            st = self.oep_math.set_enabled(en)
            try:
                self.store.set_course_enabled("oep", en)
            except Exception:
                pass
            return {"ok": True, "oep": st}

        if atype == "oep_select_module":
            subj = str(body.get("subject") or "oep")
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
            mid = str(body.get("module_id") or self.oep_math.snapshot(subj).get("selected_module") or "M01")
            try:
                idx = self.oep_math.generate_index(mid, profile=self._ai_profile("generator"))
                return {"ok": True, "index": idx, "oep": self.oep_math.snapshot("oep"), "physics": self.gaokao_physics.snapshot()}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if atype == "oep_generate_exercise":
            subj = str(body.get("subject") or "oep")
            mid = str(body.get("module_id") or self.oep_math.snapshot(subj).get("selected_module") or "M01")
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
            mid = str(body.get("module_id") or self.oep_math.snapshot(subj).get("selected_module") or "M01")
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
            mid = str(body.get("module_id") or self.oep_math.snapshot(subj).get("selected_module") or "M01")
            try:
                ex = self.oep_math.dispute_exercise(mid)
                return {"ok": True, "exercise": ex, "oep": self.oep_math.snapshot("oep"), "physics": self.gaokao_physics.snapshot()}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        # ---- 高考物理 ----
        if atype == "phys_select_module":
            return {"ok": True, "physics": self.gaokao_physics.set_module(str(body.get("module_id") or "P03"))}

        if atype == "phys_toggle_memorized":
            return {"ok": True, "physics": self.gaokao_physics.toggle_memorized(str(body.get("entry_id") or ""))}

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

        # ---- 高考语文 ----
        if atype == "chn_select_module":
            return {"ok": True, "chinese": self.gaokao_chinese.set_module(str(body.get("module_id") or "C03"))}

        if atype in ("chn_generate_classical_list", "chn_select_classical"):
            try:
                profile = self._ai_profile("generator")
                if atype == "chn_generate_classical_list":
                    snapshot = self.gaokao_chinese.generate_classical_list(profile=profile)
                else:
                    snapshot = self.gaokao_chinese.set_classical(
                        str(body.get("text_id") or ""), profile=profile, reload=body.get("reload") is True,
                    )
                return {"ok": True, "chinese": snapshot}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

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

        # ---- 化学 / 生物 / 高考英语（统一列表式学科分发） ----
        for prefix, subj, store, def_mid in (
            ("chem_", "chemistry", self.gaokao_chemistry, "H06"),
            ("bio_", "biology", self.gaokao_biology, "B04"),
            ("gke_", "gaokao_english", self.gaokao_english, "E03"),
        ):
            res = self._handle_list_gaokao(prefix, subj, store, def_mid, atype, body)
            if res is not None:
                return res

        # ---- 跨学科通用刷题与错题本动作 ----
        if atype == "practice_list_staged":
            subj = str(body.get("subject") or "oep")
            store = self._practice_store(subj)
            if store is None:
                return {"ok": False, "error": "unknown_subject"}
            with store._lock:
                staged = store._state.get("staged_questions") or {}
                return {"ok": True, "staged_questions": [dict(ex, module_id=mid) for mid, items in staged.items() for ex in items]}

        if atype in ("practice_stage_exercise", "practice_restore_staged"):
            subj = str(body.get("subject") or "oep")
            store = self._practice_store(subj)
            if store is None:
                return {"ok": False, "error": "unknown_subject"}
            with store._lock:
                snap = store.snapshot()
                mid = str(body.get("module_id") or snap.get("selected_module") or snap.get("active_module_id") or "")
                staged_by_module = store._state.setdefault("staged_questions", {})
                staged = staged_by_module.setdefault(mid, [])
                if atype == "practice_stage_exercise":
                    current = snap.get("current_exercise") or {}
                    expected_id = str(body.get("exercise_id") or "")
                    if not current or (expected_id and current.get("id") != expected_id):
                        return {"ok": False, "error": tr("题目或队列已变化，请重新进入刷题。"), subj: snap}
                    staged.append(current)
                    exercises = store._state.setdefault("exercises", {})
                    slot = exercises.get(mid)
                    if isinstance(slot, list):
                        exercises[mid] = [ex for ex in slot if ex.get("id") != current.get("id")]
                    elif isinstance(slot, dict) and slot.get("id") == current.get("id"):
                        exercises.pop(mid, None)
                    store._save()
                    nxt = store.next_exercise(mid)
                    fresh = store.snapshot()
                    return {"ok": True, "exercise": nxt, "staged_questions": staged, subj: fresh}
                ex_id = str(body.get("exercise_id") or "")
                item = next((ex for ex in staged if str(ex.get("id") or "") == ex_id), None)
                if not item:
                    return {"ok": False, "error": "暂存题目已不存在。", subj: snap}
                staged.remove(item)
                store._state.setdefault("exercise_queue", {}).setdefault(mid, []).append(item)
                store._save()
                return {"ok": True, "staged_questions": staged, subj: store.snapshot()}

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

        if atype == "set_basic_mode":
            subj = str(body.get("subject") or "").strip().lower()
            store = self._practice_store(subj)
            if store is None:
                return {"ok": False, "error": f"不支持的学科：{subj}"}
            return {"ok": True, subj: store.set_basic_mode(bool(body.get("enabled", False)))}

        if atype == "set_module_targets":
            subj = str(body.get("subject") or "").strip().lower()
            store = self._practice_store(subj)
            if store is None:
                return {"ok": False, "error": f"不支持的学科：{subj}"}
            mid = body.get("module_id")
            diff = body.get("difficulty")
            nov = body.get("novelty")
            diff_val = int(diff) if diff is not None and str(diff).strip() != "" else None
            nov_val = int(nov) if nov is not None and str(nov).strip() != "" else None
            if subj == "oep":
                return {"ok": True, "oep": store.set_targets(difficulty=diff_val, novelty=nov_val, subject="oep", module_id=mid)}
            return {"ok": True, subj: store.set_targets(difficulty=diff_val, novelty=nov_val, module_id=mid)}

        if atype == "practice_resolve_wrong":
            subj = str(body.get("subject") or "").strip().lower()
            store = self._practice_store(subj)
            if store is None:
                return {"ok": False, "error": f"不支持的学科：{subj}"}
            ok = store.resolve_wrong_item(str(body.get("exercise_id") or ""))
            return {"ok": ok, subj: store.snapshot()}

        # ---- 连续微课流通用动作（覆盖全部六门高考学科） ----
        if atype in ("lesson_studio", "lesson_check", "lesson_start", "lesson_complete", "lesson_reset", "lesson_save_note", "lesson_record_wrong"):
            subj = str(body.get("subject") or "").strip().lower()
            store = self._practice_store(subj)
            if store is None:
                return {"ok": False, "error": f"不支持的学科：{subj}"}
            mid = str(body.get("module_id") or store.snapshot().get("selected_module") or "")
            lid = str(body.get("lesson_id") or "").strip()
            try:
                if atype == "lesson_studio":
                    role = {"start": "generator", "submit": "evaluator"}.get(body.get("action"))
                    if body.get("section") == "teach" and role:
                        role = "teacher"
                    res = store.lesson_studio(mid, lid, body, self._ai_profile(role) if role else None)
                elif atype == "lesson_check":
                    action = str(body.get("action") or "")
                    role = {"start": "generator", "submit": "evaluator", "hint": "teacher"}.get(action)
                    res = store.lesson_check(mid, lid, action, str(body.get("value") or ""),
                                             body.get("rev"), self._ai_profile(role) if role else None,
                                             str(body.get("image_data_url") or "") if action == "submit" else "")
                elif atype == "lesson_start":
                    res = store.start_lesson(mid, lid)
                elif atype == "lesson_complete":
                    res = store.complete_lesson(
                        mid,
                        lid,
                        passed_by=str(body.get("passed_by") or "manual"),
                        note=str(body.get("note") or ""),
                    )
                elif atype == "lesson_reset":
                    res = store.reset_lesson(mid, lid)
                elif atype == "lesson_save_note":
                    res = store.save_lesson_note(mid, lid, str(body.get("note") or ""))
                else:
                    res = store.record_lesson_wrong(
                        mid,
                        lid,
                        title=str(body.get("title") or ""),
                        detail=str(body.get("detail") or ""),
                    )
                return {"ok": True, **res, subj: store.snapshot()}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        return None
