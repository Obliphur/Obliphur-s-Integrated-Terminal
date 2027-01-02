# -*- coding: utf-8 -*-
"""高考六科（数学 / 物理 / 语文 / 化学 / 生物 / 高考英语）统一动作处理器。"""

from __future__ import annotations

import copy
import hashlib

from i18n import tr


def _competency_evidence_id(course_id, ex_id, part_index, session_id, ev_existing):
    """同题同小问的证据 ID；不同训练会话复用同一道题时加会话后缀，避免互相覆盖。"""
    base = f"ev_gk_{course_id}_{ex_id}_p{part_index}"
    if not isinstance(ev_existing, dict):
        return base
    old = ev_existing.get(base)
    if not isinstance(old, dict):
        return base
    old_sid = str(old.get("session_id") or "").strip()
    sid = str(session_id or "").strip()
    if not sid or not old_sid or old_sid == sid:
        return base
    tag = hashlib.sha1(sid.encode("utf-8", "ignore")).hexdigest()[:8]
    return f"{base}_s{tag}"


def _training_current_exercise_eligible(ex, ses, ev_map) -> bool:
    """训练开始时判断练习器里的当前题是否适合归入这次会话。"""
    if not isinstance(ex, dict) or not isinstance(ses, dict) or not ex.get("id"):
        return False
    if ex.get("teacher_confirmed") or ex.get("submitted") or ex.get("evaluated_at") or ex.get("disputed"):
        return False
    qid = str(ex.get("id") or "")
    if isinstance(ev_map, dict):
        for ev in ev_map.values():
            if isinstance(ev, dict) and not ev.get("voided") and str(ev.get("question_id") or "") == qid:
                return False
    scope = str(ses.get("scope") or "chapter")
    scope_ids = [str(x).strip() for x in (ses.get("scope_ids") or []) if str(x).strip()]
    mod = str(ex.get("module_id") or "")
    if scope in ("chapter", "chapters", "diagnosis") and scope_ids and mod not in scope_ids:
        return False
    if scope == "ability" and scope_ids:
        aids = set()
        for part in (ex.get("assessment_plan") or []):
            if isinstance(part, dict):
                aid = str(part.get("ability_id") or part.get("target_ability_id") or "").strip()
                if aid:
                    aids.add(aid)
        if not (aids & set(scope_ids)):
            return False
    return True


class _GaokaoHandlersMixin:
    """高考六科选章、出题、判卷、异议、基础模式与错题本操作。"""

    _UNGRADED_VERDICTS = ("UNREADABLE", "CONFLICT", "QUESTION_INVALID")

    @staticmethod
    def _extract_media_submission_kwargs(body: dict) -> dict:
        """提取前端透传的多图作答字段（保持向后兼容，缺省字段不塞冗余垃圾）。"""
        out: dict = {}
        for key in ("image_data_url", "image_meta", "image_refs", "confirmed_transcription", "prev_image_data_url"):
            if key in body and body.get(key) not in (None, ""):
                out[key] = body.get(key)
        if "enhance" in body and body.get("enhance") is not None:
            out["enhance"] = bool(body.get("enhance"))
        if "prefer" in body and body.get("prefer") is not None:
            prefer = str(body.get("prefer") or "").strip().lower()
            if prefer in ("image", "text", ""):
                out["prefer"] = prefer
        raw_urls = body.get("image_data_urls")
        if isinstance(raw_urls, list):
            urls = [str(u) for u in raw_urls if isinstance(u, str) and u.strip()]
            if urls:
                out["image_data_urls"] = urls
        prev_ref = body.get("prev_image_ref")
        if isinstance(prev_ref, (dict, str)) and prev_ref not in ("", {}):
            out["prev_image_ref"] = prev_ref
        if "is_retry" in body:
            out["is_retry"] = bool(body.get("is_retry"))
        if body.get("upload_ms") is not None:
            try:
                out["upload_ms"] = float(body.get("upload_ms"))
            except (TypeError, ValueError):
                pass
        return out

    @classmethod
    def _should_skip_competency_evidence(cls, ex: dict | None) -> bool:
        """严格守门：无法读图、图文冲突、题干无效或待重拍/待确认时禁止推进掌握度与素养证据。"""
        if not isinstance(ex, dict):
            return True
        if ex.get("needs_rescan") or ex.get("needs_user_confirm"):
            return True
        verdict = str(ex.get("verdict") or ex.get("grading_verdict") or "").strip().upper()
        if verdict in cls._UNGRADED_VERDICTS:
            return True
        return False

    @staticmethod
    def _call_compat(fn, *args, **kwargs):
        """调用 store 方法并自动过滤旧签名暂不支持的可选关键字参数（兼容平滑过渡）。"""
        import inspect
        try:
            return fn(*args, **kwargs)
        except TypeError as exc:
            try:
                sig = inspect.signature(fn)
                if any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()):
                    raise exc
                allowed = {k: v for k, v in kwargs.items() if k in sig.parameters}
                if len(allowed) == len(kwargs):
                    raise exc
                return fn(*args, **allowed)
            except (ValueError, TypeError):
                raise exc

    def _vision_role_kwargs(self) -> dict:
        """读取可选的读图与主教师复核档案；不再自动启用副判卷双路。"""
        if hasattr(self, "_vision_grading_profiles"):
            try:
                vp = self._vision_grading_profiles() or {}
                out: dict = {}
                if vp.get("arbiter_profile"):
                    out["arbiter_profile"] = vp["arbiter_profile"]
                if vp.get("vision_reader"):
                    out["vision_reader_profile"] = vp["vision_reader"]
                return out
            except Exception:
                pass
        return {}

    def _vision_reader_profiles_for_transcribe(self, vp: dict | None = None, prof: dict | None = None) -> list[dict]:
        """构造传给 transcribe_exercise 的视觉读图候选配置列表（兼容无 _ai_profiles_for_role 的场景）。"""
        if hasattr(self, "_ai_profiles_for_role"):
            try:
                res = self._ai_profiles_for_role("vision_reader")
                if isinstance(res, list) and res:
                    return [p for p in res if isinstance(p, dict)]
            except Exception:
                pass
        if hasattr(self, "_resolve_role_profiles"):
            try:
                res = self._resolve_role_profiles("vision_reader")
                if isinstance(res, list) and res:
                    return [p for p in res if isinstance(p, dict)]
            except Exception:
                pass
        if isinstance(vp, dict) and isinstance(vp.get("vision_reader"), dict):
            return [vp["vision_reader"]]
        return [prof] if isinstance(prof, dict) else []

    def _outline_signature(self, store, mid: str) -> tuple:
        """提取章节当前大纲签名（用于判断重新生成索引是否发生实质变更）。"""
        if store is None:
            return ()
        try:
            with store._lock:
                st = getattr(store, "_state", {}) or {}
                idx_obj = (st.get("indexes") or {}).get(mid)
                if isinstance(idx_obj, dict):
                    entries = idx_obj.get("entries") or []
                else:
                    entries = (st.get("index_items") or {}).get(mid) or []
                titles = tuple(
                    str((e or {}).get("title") or (e or {}).get("name") or "").strip()
                    for e in entries
                    if isinstance(e, dict)
                )
                return (len(entries), titles)
        except Exception:
            return ()

    def _post_outline_framework_sync(self, course_id: str, outline_changed: bool) -> dict:
        """大纲更新后触发素养体系检查（自动首次生成或提示建议更新）。"""
        if not hasattr(self, "_ensure_competency_framework_after_outline"):
            return {"framework_status": "pending", "suggest_framework_update": False}
        info = self._ensure_competency_framework_after_outline(course_id, outline_changed=outline_changed)
        return {
            "framework_status": str(info.get("framework_status") or "pending"),
            "suggest_framework_update": bool(info.get("suggest_framework_update", False)),
        }

    def _get_saved_fw_safe(self, course_id: str) -> dict | None:
        store = getattr(self, "store", None)
        if store is None or not hasattr(store, "get_competency_state"):
            return None
        comp = store.get_competency_state()
        fws = comp.get("frameworks") if isinstance(comp.get("frameworks"), dict) else {}
        fw = fws.get(course_id)
        if isinstance(fw, dict) and fw.get("dimensions"):
            return fw
        return None

    def _part_count_from_body(self, body: dict) -> int:
        qtype = str(body.get("question_type") or "").strip().lower()
        if qtype == "extended":
            return 5
        if qtype == "composite":
            return 3
        if qtype == "normal":
            return 1
        raw_parts = body.get("parts") or body.get("part_count")
        if raw_parts is not None:
            try:
                pv = int(raw_parts)
                if pv >= 5:
                    return 5
                if pv >= 3:
                    return 3
            except (TypeError, ValueError):
                pass
        return 1

    def _prepare_exercise_competency_plan(self, course_id: str, module_id: str, body: dict) -> tuple:
        """出题前基于已保存素养框架选定考核目标并生成提示词（绝不回退试点框架）。"""
        session_id = str(body.get("session_id") or body.get("training_session_id") or "").strip()
        eff_mode = str(body.get("effective_mode") or "").strip().lower()
        if eff_mode not in ("test", "practice", "variant", "review"):
            eff_mode = "test"
        part_count = self._part_count_from_body(body)
        fw = self._get_saved_fw_safe(course_id)
        size_request = f"本题按所选题型设计为 {part_count} 个相关且可分别作答的小问。" if part_count > 1 else ""
        if fw is None:
            return size_request, [], part_count, session_id, eff_mode, None
        from course.competency_framework import (
            build_assessment_plan_targets,
            format_generation_competency_prompt,
        )

        decision = {
            "target_ability_id": str(body.get("target_ability_id") or "").strip(),
            "target_level": str(body.get("target_level") or "").strip().upper(),
        }
        user_ability_notes: dict = {}
        today_day = ""
        ev_list: list = []
        try:
            from course.competency_evidence import compute_ability_profile, local_day_from_ms
            import time as _time
            today_day = local_day_from_ms(int(_time.time() * 1000))
            comp = self.store.get_competency_state() if hasattr(self, "store") and hasattr(self.store, "get_competency_state") else {}
            ev_list = [
                v for v in (comp.get("evidence") or {}).values()
                if isinstance(v, dict) and str(v.get("course_id") or "") == course_id
            ]
            if ev_list:
                prof = compute_ability_profile(ev_list, fw, today_day=today_day)
                user_ability_notes = prof.get("abilities") or {}
        except Exception:
            comp = {}
            ev_list = []
            user_ability_notes = {}
        if not decision["target_ability_id"] and session_id:
            try:
                ses = (comp.get("sessions") or {}).get(session_id)
                if isinstance(ses, dict):
                    from course.adaptive_selector import decide_next_item

                    auto_dec = decide_next_item(fw, ev_list, ses)
                    if isinstance(auto_dec, dict) and not auto_dec.get("stop"):
                        decision["target_ability_id"] = str(auto_dec.get("target_ability_id") or "").strip()
                        if not body.get("question_type") and auto_dec.get("parts"):
                            part_count = int(auto_dec["parts"])
                        if not body.get("effective_mode") and auto_dec.get("effective_mode"):
                            em = str(auto_dec["effective_mode"]).strip().lower()
                            if em in ("test", "practice", "variant", "review"):
                                eff_mode = em
            except Exception:
                pass
        targets = build_assessment_plan_targets(fw, decision, chapter_id=module_id, part_count=part_count)
        comp_prompt = (
            format_generation_competency_prompt(
                targets,
                user_ability_notes=user_ability_notes,
                today_day=today_day,
            )
            if targets
            else size_request
        )
        return comp_prompt, targets, part_count, session_id, eff_mode, fw

    def _build_generation_learner_context(
        self,
        course_id: str,
        module_id: str,
        *,
        fw: dict | None = None,
    ) -> str:
        """汇总本学科私教记忆摘要与素养证据库中的个人近期错因，供出题模型个性化定向出题。"""
        parts: list[str] = []
        ai_st = getattr(self, "ai_store", None)
        if ai_st is not None and hasattr(ai_st, "learner_memory_snapshot"):
            try:
                from course.course_ai import format_ai_learner_memory_context
                mem_ctx = format_ai_learner_memory_context(ai_st.learner_memory_snapshot(course_id))
                if mem_ctx:
                    parts.append(mem_ctx)
            except Exception:
                pass
        if isinstance(fw, dict) and fw.get("dimensions"):
            try:
                import time as _time
                from course.competency_evidence import compute_ability_profile, local_day_from_ms
                from course.competency_framework import candidate_abilities_for_chapter

                comp = self.store.get_competency_state() if hasattr(self, "store") and hasattr(self.store, "get_competency_state") else {}
                ev_list = [
                    v for v in (comp.get("evidence") or {}).values()
                    if isinstance(v, dict) and str(v.get("course_id") or "") == course_id
                ]
                if ev_list:
                    today_day = local_day_from_ms(int(_time.time() * 1000))
                    prof = compute_ability_profile(ev_list, fw, today_day=today_day)
                    ab_map = prof.get("abilities") or {}
                    ch_aids = {
                        str(c.get("id") or "")
                        for c in candidate_abilities_for_chapter(fw, module_id, limit=24, strict=True)
                        if c.get("id")
                    }
                    flagged: list[tuple[tuple[int, int, int, str], str]] = []
                    for aid, info in ab_map.items():
                        if not isinstance(info, dict):
                            continue
                        status = str(info.get("status") or "").strip()
                        cause = str(info.get("recent_cause") or "").strip()
                        due = str(info.get("due_day") or "").strip()
                        fail_cnt = int(info.get("independent_fail_count") or 0)
                        is_due = bool(due and due <= today_day)
                        if not (status == "有失误记录" or is_due or cause or fail_cnt > 0):
                            continue
                        in_ch = 0 if aid in ch_aids else 1
                        prio_due = 0 if is_due else 1
                        prio_fail = -fail_cnt
                        segs: list[str] = [f"{info.get('name') or aid}"]
                        if status:
                            segs.append(status)
                        if fail_cnt > 0:
                            segs.append(f"失误{fail_cnt}次")
                        if is_due:
                            segs.append("到期复验")
                        if cause:
                            segs.append(f"近期错因：{cause[:80]}")
                        flagged.append(((in_ch, prio_due, prio_fail, aid), "  * " + "，".join(segs)))
                    if flagged:
                        flagged.sort(key=lambda x: x[0])
                        lines = [row for _, row in flagged[:4]]
                        parts.append(
                            "【素养证据薄弱点与个人错因（请优先设计针对性变式或复验题，严禁照抄旧题）】\n"
                            + "\n".join(lines)
                        )
            except Exception:
                pass
        return "\n\n".join(parts)

    def _finalize_exercise_competency_plan(
        self,
        store,
        module_id: str,
        ex: dict | None,
        targets: list[dict],
        part_count: int,
        session_id: str,
        effective_mode: str,
        fw: dict | None,
        keep_current: bool = False,
    ) -> dict | None:
        """出题后核验并持久化 assessment_plan 与训练会话元数据。"""
        if not isinstance(ex, dict) or not ex.get("id"):
            return ex
        plan: list[dict] = []
        if fw is not None:
            from course.competency_framework import normalize_assessment_plan

            plan = normalize_assessment_plan(ex.get("assessment_plan"), targets, fw, part_count)
        meta: dict = {
            "part_count": part_count,
            "effective_mode": effective_mode,
        }
        if session_id:
            meta["training_session_id"] = session_id
        if plan:
            meta["assessment_plan"] = plan
        elif "assessment_plan" in ex:
            # 移除未通过框架校验的原始字段，防止后续错误归因
            meta["assessment_plan"] = []
        if hasattr(store, "attach_exercise_competency_meta"):
            updated = store.attach_exercise_competency_meta(module_id, str(ex["id"]), meta)
            if isinstance(updated, dict):
                ex = updated
        else:
            ex.update(meta)
        if session_id and hasattr(self, "_update_training_session_locked"):
            try:
                from course.competency_evidence import update_session_current_question

                qsummary = {
                    "question_id": str(ex.get("id") or ""),
                    "id": str(ex.get("id") or ""),
                    "stem": str(ex.get("stem") or "")[:2000],
                    "chapter_id": str(module_id or ""),
                    "effective_mode": effective_mode,
                    "converted_to_practice": bool(ex.get("converted_to_practice")),
                    "assessment_plan": copy.deepcopy(plan) if plan else [],
                }
                # 每题都登记 question_ids；只有真正顶替当前题的题（keep_current=False）才改为 current_question
                plan_abs = sorted({
                    str(p.get("ability_id") or "").strip()
                    for p in (plan or ()) if isinstance(p, dict) and str(p.get("ability_id") or "").strip()
                })
                import time as _time
                now_ms = int(_time.time() * 1000)

                def _mutate_ses(ses: dict) -> None:
                    update_session_current_question(ses, qsummary, make_current=not bool(keep_current))
                    if effective_mode in ("test", "review") and plan_abs:
                        from course.teaching_outcome import link_episode_question
                        link_episode_question(
                            ses,
                            chapter_id=str(module_id or ""),
                            ability_ids=plan_abs,
                            question_id=str(ex.get("id") or ""),
                            now_ms=now_ms,
                        )

                self._update_training_session_locked(session_id, _mutate_ses)
            except Exception:
                pass
        return ex

    def _build_grading_competency_prompt_for_exercise(self, course_id: str, store, module_id: str, exercise_id: str) -> str:
        """批改前基于已保存框架与题目 assessment_plan 构造逐问归因提示词。"""
        fw = self._get_saved_fw_safe(course_id)
        if fw is None or store is None:
            return ""
        try:
            norm_mid = store.get_module(module_id)["id"] if hasattr(store, "get_module") else str(module_id or "").strip().upper()
            with store._lock:
                slot = (getattr(store, "_state", {}) or {}).get("exercises", {}).get(norm_mid)
                target = None
                if isinstance(slot, dict):
                    if not exercise_id or str(slot.get("id") or "") == exercise_id:
                        target = slot
                elif isinstance(slot, list):
                    target = next(
                        (e for e in slot if isinstance(e, dict) and (not exercise_id or str(e.get("id") or "") == exercise_id)),
                        None,
                    )
            if not isinstance(target, dict):
                return ""
            plan = target.get("assessment_plan")
            if not isinstance(plan, list) or not plan:
                return ""
            from course.competency_framework import format_grading_competency_prompt

            return format_grading_competency_prompt(plan, fw)
        except Exception:
            return ""

    def _record_grading_to_teacher_memory_safe(
        self,
        course_id: str,
        module_id: str,
        ex: dict | None,
        *,
        user_answer: str = "",
        user_process: str = "",
    ) -> None:
        """将正式批改结果（仅已明确判分）同步写入本学科教师上下文，便于后续追问与压缩摘要衔接。"""
        try:
            ai_store = getattr(self, "ai_store", None)
            if ai_store is None or not hasattr(ai_store, "record_exchange") or not isinstance(ex, dict):
                return
            verdict = str(ex.get("verdict") or "").strip().upper()
            is_correct = ex.get("is_correct")
            if verdict == "PASS" or is_correct is True:
                verdict_label = "通过"
            elif verdict == "NEEDS_WORK" or is_correct is False:
                verdict_label = "未通过"
            else:
                return
            stem = str(ex.get("stem") or "").strip()
            ans_parts: list[str] = []
            if str(user_answer or "").strip():
                ans_parts.append(str(user_answer).strip())
            if str(user_process or "").strip():
                ans_parts.append(str(user_process).strip())
            trans = str(ex.get("transcription") or "").strip()
            rec_ans = str(ex.get("recognized_answer") or "").strip()
            if trans:
                ans_parts.append(f"【作答转写】{trans}")
            elif rec_ans:
                ans_parts.append(f"【识别答案】{rec_ans}")
            prompt_parts: list[str] = ["【正式批改记录】"]
            if stem:
                prompt_parts.append(f"【当前题目】\n{stem[:1200]}")
            prompt_parts.append(f"【学生作答】\n{chr(10).join(ans_parts) if ans_parts else '[附作答图片]'}")
            reply_parts: list[str] = [f"【批改结论】{verdict_label}"]
            score = ex.get("score")
            max_score = ex.get("max_score")
            if isinstance(score, (int, float)) and not isinstance(score, bool):
                reply_parts[0] += f"（{score}/{max_score}）" if isinstance(max_score, (int, float)) and not isinstance(max_score, bool) else f"（{score} 分）"
            fb = str(ex.get("process_feedback") or ex.get("feedback") or "").strip()
            if fb:
                reply_parts.append(fb)
            fe = ex.get("first_error")
            if isinstance(fe, dict) and (fe.get("anchor_text") or fe.get("visual_evidence") or fe.get("error_type")):
                fe_bits = [str(fe.get(k) or "").strip() for k in ("error_type", "anchor_text", "visual_evidence") if str(fe.get(k) or "").strip()]
                if fe_bits:
                    reply_parts.append("【首错定位】" + "；".join(fe_bits))
            tags = [str(t).strip() for t in (ex.get("sub_tags") or []) if str(t or "").strip()]
            if tags:
                reply_parts.append("【标签】" + "、".join(tags))
            models_used = ex.get("models_used") or []
            model_label = " / ".join(str(m) for m in models_used if m) if isinstance(models_used, list) else str(models_used or "")
            img_refs = ex.get("user_image_refs") if isinstance(ex.get("user_image_refs"), list) else None
            ai_store.record_exchange(
                course=course_id,
                unit=module_id,
                prompt="\n\n".join(prompt_parts),
                reply="\n".join(reply_parts),
                model=model_label,
                image_refs=img_refs,
                fallback_profile=self._ai_profile("compressor") if hasattr(self, "_ai_profile") else None,
            )
        except Exception:
            pass

    def _record_competency_evidence_safe(
        self,
        course_id: str,
        module_id: str,
        ex: dict | None = None,
        *,
        session_id: str = "",
    ) -> None:
        """严格将已通过框架校验且明确归因的批改结果写入 competency.evidence（无框架或无归因直接跳过）。"""
        try:
            store = getattr(self, "store", None)
            if store is None or not hasattr(store, "upsert_competency_evidence") or not hasattr(store, "get_competency_state"):
                return
            if not isinstance(ex, dict):
                return
            ex_id = str(ex.get("id") or "").strip()
            if not ex_id:
                return
            try:
                from ai_assist import usage_log
                usage_log.record_question_done(course=course_id, task="题目提交", question_id=ex_id)
            except Exception:
                pass

            comp = store.get_competency_state()
            fws = comp.get("frameworks") if isinstance(comp.get("frameworks"), dict) else {}
            fw = fws.get(course_id)
            if not isinstance(fw, dict) or not fw.get("dimensions"):
                return
            ev_existing = comp.get("evidence") if isinstance(comp.get("evidence"), dict) else {}

            def _next_evidence_rev(ev_id: str) -> int:
                old_row = ev_existing.get(ev_id)
                return (int(old_row.get("rev") or 1) + 1) if isinstance(old_row, dict) else 1

            from course.competency_framework import find_ability, level_rank

            fw_ver = int(fw.get("version") or 1)
            eff_session_id = str(session_id or ex.get("training_session_id") or "").strip()
            eff_mode = str(ex.get("effective_mode") or "test").strip().lower()
            if eff_mode not in ("test", "practice", "variant", "review"):
                eff_mode = "test"
            from course.competency_evidence import question_converted_to_practice

            sessions_map = comp.get("sessions") if isinstance(comp.get("sessions"), dict) else {}
            session_obj = sessions_map.get(eff_session_id) if eff_session_id else None
            converted = bool(ex.get("converted_to_practice")) or question_converted_to_practice(session_obj, ex_id)
            if converted:
                # 独立题看提示后被前端转为「本题辅助练习」：证据必须按辅助练习记录，不能算独立检验
                eff_mode = "practice"
            mode_label = "independent" if eff_mode in ("test", "review") else ("practice" if eff_mode == "practice" else "smart")

            raw_plan = ex.get("assessment_plan") if isinstance(ex.get("assessment_plan"), list) else []
            plan_by_idx: dict[int, dict] = {}
            for idx, p in enumerate(raw_plan, start=1):
                if not isinstance(p, dict):
                    continue
                try:
                    p_idx = int(p.get("part_index") or idx)
                except (TypeError, ValueError):
                    p_idx = idx
                paid = str(p.get("ability_id") or "").strip()
                dim, ab = find_ability(fw, paid)
                if dim and ab:
                    plan_by_idx[p_idx] = {
                        "part_index": p_idx,
                        "ability_id": paid,
                        "dimension_id": str(dim.get("id") or ""),
                        "target_level": str(p.get("target_level") or "III").strip().upper() or "III",
                    }

            raw_items = ex.get("competency_evidence")
            if isinstance(raw_items, list) and raw_items:
                valid_rows: list[dict] = []
                for idx, raw in enumerate(raw_items, start=1):
                    if not isinstance(raw, dict):
                        continue
                    try:
                        p_idx = int(raw.get("part_index") or idx)
                    except (TypeError, ValueError):
                        p_idx = idx
                    aid = str(raw.get("ability_id") or "").strip()
                    dim, ab = find_ability(fw, aid)
                    if not (dim and ab):
                        planned = plan_by_idx.get(p_idx)
                        if not planned:
                            continue
                        aid = planned["ability_id"]
                        dim_id = planned["dimension_id"]
                        t_lvl = str(raw.get("target_level") or planned["target_level"] or "III").strip().upper()
                    else:
                        dim_id = str(dim.get("id") or "")
                        t_lvl = str(raw.get("target_level") or (plan_by_idx.get(p_idx) or {}).get("target_level") or "III").strip().upper()
                    if level_rank(t_lvl) == 0:
                        t_lvl = "III"
                    valid_rows.append({
                        "part_index": p_idx,
                        "ability_id": aid,
                        "dimension_id": dim_id,
                        "passed": bool(raw.get("passed", False)),
                        "cause": str(raw.get("cause") or ""),
                        "evidence_text": str(raw.get("evidence_text") or "")[:240],
                        "target_level": t_lvl,
                    })
                if valid_rows:
                    total = max(int(ex.get("part_count") or 0), len(valid_rows))
                    for row in valid_rows:
                        ev_id = _competency_evidence_id(
                            course_id, ex_id, row["part_index"], eff_session_id, ev_existing,
                        )
                        store.upsert_competency_evidence({
                            "id": ev_id,
                            "rev": _next_evidence_rev(ev_id),
                            "session_id": eff_session_id,
                            "question_id": ex_id,
                            "part_index": row["part_index"],
                            "part_count": total,
                            "course_id": course_id,
                            "chapter_id": module_id,
                            "ability_id": row["ability_id"],
                            "dimension_id": row["dimension_id"],
                            "difficulty": ex.get("difficulty") if ex.get("difficulty") is not None else 50,
                            "novelty": ex.get("novelty") if ex.get("novelty") is not None else 40,
                            "mode": mode_label,
                            "effective_mode": eff_mode,
                            "assisted": eff_mode == "practice",
                            "converted_to_practice": converted,
                            "hint_count": 0,
                            "passed": row["passed"],
                            "cause": row["cause"],
                            "evidence_text": row["evidence_text"],
                            "framework_version": fw_ver,
                            "target_level": row["target_level"],
                        })
                return

            # 无模型逐问归因时，仅当存在经框架核验的 assessment_plan 时按计划写入；严禁回退 cands[0]
            if not plan_by_idx:
                return
            grade = str(ex.get("grade") or "").strip().lower()
            if "passed" in ex:
                passed = bool(ex.get("passed"))
            elif grade in ("pass", "excellent", "ok", "correct"):
                passed = True
            elif grade in ("fail", "wrong", "incorrect"):
                passed = False
            elif ex.get("is_correct") is not None:
                passed = bool(ex.get("is_correct"))
            elif str(ex.get("status") or "").strip().lower() in ("passed", "evaluated"):
                passed = str(ex.get("status") or "").strip().lower() == "passed"
            else:
                return
            cause = str(ex.get("cause") or ex.get("error_type") or ex.get("mistake_type") or "")
            ev_text = str(ex.get("process_feedback") or ex.get("feedback") or ex.get("evaluation") or "")[:240]
            total = max(int(ex.get("part_count") or 0), len(plan_by_idx))
            for p_idx in sorted(plan_by_idx.keys()):
                planned = plan_by_idx[p_idx]
                t_lvl = planned["target_level"] if level_rank(planned["target_level"]) > 0 else "III"
                ev_id = _competency_evidence_id(
                    course_id, ex_id, p_idx, eff_session_id, ev_existing,
                )
                store.upsert_competency_evidence({
                    "id": ev_id,
                    "rev": _next_evidence_rev(ev_id),
                    "session_id": eff_session_id,
                    "question_id": ex_id,
                    "part_index": p_idx,
                    "part_count": total,
                    "course_id": course_id,
                    "chapter_id": module_id,
                    "ability_id": planned["ability_id"],
                    "dimension_id": planned["dimension_id"],
                    "difficulty": ex.get("difficulty") if ex.get("difficulty") is not None else 50,
                    "novelty": ex.get("novelty") if ex.get("novelty") is not None else 40,
                    "mode": mode_label,
                    "effective_mode": eff_mode,
                    "assisted": eff_mode == "practice",
                    "converted_to_practice": converted,
                    "hint_count": 0,
                    "passed": passed,
                    "cause": cause,
                    "evidence_text": ev_text,
                    "framework_version": fw_ver,
                    "target_level": t_lvl,
                })
        except Exception:
            pass

    def _record_immersive_teacher_evidence_safe(
        self,
        course_id: str,
        module_id: str,
        ex: dict | None,
        *,
        session_id: str = "",
        feedback: str = "",
    ) -> None:
        """沉浸式刷题经主教师 [NEXT_READY] 确认后，把这次作答计入能力证据与学习报告。

        主教师只给出是否掌握的整体确认，不编造逐问错因：按 assessment_plan 的每个分项记为通过；
        该题若已被前端转为本题辅助练习，则按辅助练习写入（_record_competency_evidence_safe 会读会话状态）。
        """
        if not isinstance(ex, dict) or not str(ex.get("id") or "").strip():
            return
        if self._should_skip_competency_evidence(ex):
            return
        try:
            # 同一道题的主教师确认可能因断线重放或学生再问一句而重复到达。
            # 若该题在相同证据口径下已经全部通过，就不再递增 rev，避免白白
            # 把已经生成的报告标成过期，也避免重复计入「本次训练」。
            store = getattr(self, "store", None)
            if store is not None and hasattr(store, "get_competency_state"):
                comp = store.get_competency_state() or {}
                from course.competency_evidence import question_converted_to_practice
                eff_sid = str(session_id or ex.get("training_session_id") or "").strip()
                session_obj = (comp.get("sessions") or {}).get(eff_sid) if eff_sid else None
                converted = bool(ex.get("converted_to_practice")) or question_converted_to_practice(session_obj, ex.get("id"))
                eff_mode = "practice" if converted else str(ex.get("effective_mode") or "test").strip().lower()
                if eff_mode not in ("test", "practice", "variant", "review"):
                    eff_mode = "test"
                plan = ex.get("assessment_plan") if isinstance(ex.get("assessment_plan"), list) else []
                ev_map = comp.get("evidence") if isinstance(comp.get("evidence"), dict) else {}
                plan_ids: list[str] = []
                for idx, p in enumerate(plan, start=1):
                    if not isinstance(p, dict):
                        continue
                    try:
                        p_idx = int(p.get("part_index") or idx)
                    except (TypeError, ValueError):
                        p_idx = idx
                    plan_ids.append(_competency_evidence_id(
                        course_id, ex["id"], p_idx, eff_sid, ev_map,
                    ))
                prior = [ev_map.get(eid) for eid in plan_ids]
                if plan_ids and all(
                    isinstance(row, dict) and bool(row.get("passed"))
                    and str(row.get("effective_mode") or "") == eff_mode
                    and bool(row.get("assisted")) == (eff_mode == "practice")
                    and bool(row.get("converted_to_practice")) == converted
                    and not row.get("voided")
                    for row in prior
                ):
                    return
            ev_ex = dict(ex)
            ev_ex["passed"] = True
            ev_ex["grade"] = "pass"
            ev_ex["cause"] = ""
            ev_ex["process_feedback"] = str(feedback or ev_ex.get("process_feedback") or "").strip()[:240]
            ev_ex.pop("competency_evidence", None)
            self._record_competency_evidence_safe(course_id, module_id, ev_ex, session_id=session_id)
        except Exception:
            pass

    def _void_competency_evidence_safe(self, course_id: str, exercise_id: str) -> None:
        """题目被标记异议后，同步作废其已写入的 competency.evidence 记录。"""
        try:
            store = getattr(self, "store", None)
            ex_id = str(exercise_id or "").strip()
            if store is None or not ex_id or not hasattr(store, "regrade_competency_evidence") or not hasattr(store, "get_competency_state"):
                return
            prefix = f"ev_gk_{course_id}_{ex_id}_p"
            comp = store.get_competency_state()
            ev_map = comp.get("evidence") if isinstance(comp.get("evidence"), dict) else {}
            for ev_id, ev in list(ev_map.items()):
                if not isinstance(ev, dict):
                    continue
                if (str(ev_id).startswith(prefix) or str(ev.get("question_id") or "") == ex_id) and not ev.get("voided"):
                    store.regrade_competency_evidence(str(ev_id), voided=True)
        except Exception:
            pass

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
                old_sig = self._outline_signature(store, mid)
                idx = store.generate_index(self.ai_store, mid, profile=self._ai_profile("generator"))
                new_sig = self._outline_signature(store, mid)
                fw_info = self._post_outline_framework_sync(subj, outline_changed=(old_sig != new_sig))
                return {"ok": True, "index": idx, **fw_info, subj: store.snapshot()}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}
        if action == "generate_exercise":
            try:
                comp_prompt, targets, part_count, session_id, eff_mode, fw = self._prepare_exercise_competency_plan(subj, mid, body)
                learner_ctx = self._build_generation_learner_context(subj, mid, fw=fw)
                verifier = self._ai_profile("verifier")
                ex = self._call_compat(
                    store.generate_exercise,
                    self.ai_store,
                    mid,
                    difficulty=str(body.get("difficulty") or "standard"),
                    focus=str(body.get("focus") or ""),
                    profile=self._ai_profile("generator"),
                    image_gen_profile=self._ai_profile("image_generator"),
                    keep_current=bool(body.get("keep_current")),
                    question_prompt=body.get("question_prompt") or "",
                    competency_prompt=comp_prompt,
                    learner_context=learner_ctx,
                    generate_solution=not bool(verifier),
                    review_draft=self._review_exercise_draft,
                )
                ex = self._finalize_exercise_competency_plan(
                    store, mid, ex, targets, part_count, session_id, eff_mode, fw,
                    keep_current=bool(body.get("keep_current")),
                )
                return {"ok": True, "exercise": ex, subj: store.snapshot()}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}
        if action == "dispute_exercise":
            try:
                ex = self._call_compat(
                    store.dispute_exercise,
                    mid,
                    str(body.get("exercise_id") or ""),
                    reason=str(body.get("reason") or ""),
                    arbiter_profile=self._ai_profile("teacher"),
                )
                if ex.get("dispute_accepted") is True:
                    self._void_competency_evidence_safe(subj, str(ex.get("id") or body.get("exercise_id") or ""))
                return {"ok": True, "exercise": ex, subj: store.snapshot()}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}
        if action == "transcribe_exercise":
            try:
                ex_id = str(body.get("exercise_id") or "")
                if not hasattr(store, "transcribe_exercise"):
                    return {"ok": False, "error": "当前学科暂不支持两阶段转写核对。"}
                vp = self._vision_grading_profiles() if hasattr(self, "_vision_grading_profiles") else {}
                prof = vp.get("vision_reader") or self._ai_profile("vision_reader") or self._ai_profile("teacher")
                reader_profiles = self._vision_reader_profiles_for_transcribe(vp, prof)
                res = self._call_compat(
                    store.transcribe_exercise,
                    mid,
                    exercise_id=ex_id,
                    profile=prof,
                    evaluator_profile=prof,
                    reader_profiles=reader_profiles,
                    **self._extract_media_submission_kwargs(body),
                )
                return {"ok": True, **(res if isinstance(res, dict) else {"transcription": res}), subj: store.snapshot()}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}
        if action == "submit_attempt":
            try:
                ex_id = str(body.get("exercise_id") or "")
                grading_comp_prompt = self._build_grading_competency_prompt_for_exercise(subj, store, mid, ex_id)
                media_kw = self._extract_media_submission_kwargs(body)
                role_kw = self._vision_role_kwargs()
                ex = self._call_compat(
                    store.submit_attempt,
                    self.ai_store,
                    mid,
                    ex_id,
                    str(body.get("user_answer") or ""),
                    profile=self._ai_profile("teacher"),
                    grading_competency_prompt=grading_comp_prompt,
                    **media_kw,
                    **role_kw,
                )
                if not self._should_skip_competency_evidence(ex):
                    self._record_competency_evidence_safe(subj, mid, ex, session_id=str(body.get("session_id") or ""))
                    self._record_grading_to_teacher_memory_safe(subj, mid, ex, user_answer=str(body.get("user_answer") or ""))
                return {"ok": True, "exercise": ex, subj: store.snapshot()}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}
        return None

    def _handle_gaokao_action(self, atype: str, body: dict) -> dict | None:
        if atype == 'practice_resume_save':
            subject = str(body.get('subject') or '')
            row = dict(body.get('resume') or {})
            if 'draft_images' in body and 'draft_images' not in row:
                raw_imgs = body.get('draft_images')
                if isinstance(raw_imgs, list):
                    # 只允许保存轻量引用对象（严禁把 data URL / base64 塞进断点状态）
                    clean_imgs = []
                    for it in raw_imgs[:24]:
                        if isinstance(it, dict):
                            sha = str(it.get('sha256') or it.get('id') or '').strip()
                            if not sha:
                                continue
                            clean_imgs.append({
                                'sha256': sha,
                                'id': sha,
                                'thumb_url': str(it.get('thumb_url') or f'/api/course_media/{sha}?variant=thumb'),
                                'orig_url': str(it.get('orig_url') or f'/api/course_media/{sha}?variant=orig'),
                                'width': it.get('width'),
                                'height': it.get('height'),
                                'name': str(it.get('name') or '')[:80],
                            })
                        elif isinstance(it, str) and not it.startswith('data:') and len(it) <= 128:
                            clean_imgs.append({'sha256': it, 'id': it, 'thumb_url': f'/api/course_media/{it}?variant=thumb', 'orig_url': f'/api/course_media/{it}?variant=orig'})
                    row['draft_images'] = clean_imgs
            if 'question_image_refs' in row:
                from course.question_images import sanitize_question_image_refs
                row['question_image_refs'] = sanitize_question_image_refs(row.get('question_image_refs'))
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
            st = self.oep_math.set_module(str(body.get("module_id") or ""), subject="oep")
            return {"ok": True, "oep": self.oep_math.snapshot("oep"), "physics": self.gaokao_physics.snapshot(), "subject_state": st}

        if atype == "oep_set_targets":
            st = self.oep_math.set_targets(
                difficulty=body.get("difficulty"),
                novelty=body.get("novelty"),
                subject="oep",
            )
            return {"ok": True, "oep": self.oep_math.snapshot("oep"), "physics": self.gaokao_physics.snapshot(), "subject_state": st}

        if atype == "oep_generate_index":
            mid = str(body.get("module_id") or self.oep_math.snapshot("oep").get("selected_module") or "M01")
            try:
                old_sig = self._outline_signature(self.oep_math, mid)
                idx = self.oep_math.generate_index(mid, profile=self._ai_profile("generator"))
                new_sig = self._outline_signature(self.oep_math, mid)
                fw_info = self._post_outline_framework_sync("oep", outline_changed=(old_sig != new_sig))
                return {"ok": True, "index": idx, **fw_info, "oep": self.oep_math.snapshot("oep"), "physics": self.gaokao_physics.snapshot()}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if atype == "oep_generate_exercise":
            mid = str(body.get("module_id") or self.oep_math.snapshot("oep").get("selected_module") or "M01")
            try:
                comp_prompt, targets, part_count, session_id, eff_mode, fw = self._prepare_exercise_competency_plan("oep", mid, body)
                learner_ctx = self._build_generation_learner_context("oep", mid, fw=fw)
                verifier = self._ai_profile("verifier")
                ex = self._call_compat(
                    self.oep_math.generate_exercise,
                    mid,
                    profile=self._ai_profile("generator"),
                    image_gen_profile=self._ai_profile("image_generator"),
                    difficulty=body.get("difficulty"),
                    novelty=body.get("novelty"),
                    keep_current=bool(body.get("keep_current")),
                    question_prompt=body.get("question_prompt") or "",
                    competency_prompt=comp_prompt,
                    learner_context=learner_ctx,
                    generate_solution=not bool(verifier),
                    review_draft=self._review_exercise_draft,
                )
                ex = self._finalize_exercise_competency_plan(
                    self.oep_math, mid, ex, targets, part_count, session_id, eff_mode, fw,
                    keep_current=bool(body.get("keep_current")),
                )
                return {"ok": True, "exercise": ex, "oep": self.oep_math.snapshot("oep"), "physics": self.gaokao_physics.snapshot()}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if atype == "oep_submit_exercise":
            mid = str(body.get("module_id") or self.oep_math.snapshot("oep").get("selected_module") or "M01")
            try:
                ex_id = str(body.get("exercise_id") or "")
                grading_comp_prompt = self._build_grading_competency_prompt_for_exercise("oep", self.oep_math, mid, ex_id)
                ex = self._call_compat(
                    self.oep_math.submit_exercise,
                    mid,
                    exercise_id=ex_id,
                    answer=str(body.get("answer") or ""),
                    process=str(body.get("process") or ""),
                    evaluator_profile=self._ai_profile("teacher"),
                    grading_competency_prompt=grading_comp_prompt,
                    **self._extract_media_submission_kwargs(body),
                    **self._vision_role_kwargs(),
                )
                if not self._should_skip_competency_evidence(ex):
                    self._record_competency_evidence_safe("oep", mid, ex, session_id=str(body.get("session_id") or ""))
                    self._record_grading_to_teacher_memory_safe(
                        "oep", mid, ex,
                        user_answer=str(body.get("answer") or ""),
                        user_process=str(body.get("process") or ""),
                    )
                return {"ok": True, "exercise": ex, "oep": self.oep_math.snapshot("oep"), "physics": self.gaokao_physics.snapshot()}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if atype == "oep_transcribe_exercise":
            mid = str(body.get("module_id") or self.oep_math.snapshot("oep").get("selected_module") or "M01")
            try:
                if not hasattr(self.oep_math, "transcribe_exercise"):
                    return {"ok": False, "error": "当前学科暂不支持两阶段转写核对。"}
                vp = self._vision_grading_profiles() if hasattr(self, "_vision_grading_profiles") else {}
                prof = vp.get("vision_reader") or self._ai_profile("vision_reader") or self._ai_profile("teacher")
                reader_profiles = self._vision_reader_profiles_for_transcribe(vp, prof)
                res = self._call_compat(
                    self.oep_math.transcribe_exercise,
                    mid,
                    exercise_id=str(body.get("exercise_id") or ""),
                    profile=prof,
                    evaluator_profile=prof,
                    reader_profiles=reader_profiles,
                    **self._extract_media_submission_kwargs(body),
                )
                return {"ok": True, **(res if isinstance(res, dict) else {"transcription": res}), "oep": self.oep_math.snapshot("oep")}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if atype == "oep_dispute_exercise":
            mid = str(body.get("module_id") or self.oep_math.snapshot("oep").get("selected_module") or "M01")
            try:
                ex = self._call_compat(
                    self.oep_math.dispute_exercise,
                    mid,
                    str(body.get("exercise_id") or ""),
                    reason=str(body.get("reason") or ""),
                    arbiter_profile=self._ai_profile("teacher"),
                )
                if ex.get("dispute_accepted") is True:
                    self._void_competency_evidence_safe("oep", str(ex.get("id") or body.get("exercise_id") or ""))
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
                old_sig = self._outline_signature(self.gaokao_physics, mid)
                idx = self.gaokao_physics.generate_index(mid, profile=self._ai_profile("generator"))
                new_sig = self._outline_signature(self.gaokao_physics, mid)
                fw_info = self._post_outline_framework_sync("physics", outline_changed=(old_sig != new_sig))
                return {"ok": True, "index": idx, **fw_info, "physics": self.gaokao_physics.snapshot()}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if atype == "phys_generate_exercise":
            mid = str(body.get("module_id") or self.gaokao_physics.snapshot().get("selected_module") or "P03")
            try:
                comp_prompt, targets, part_count, session_id, eff_mode, fw = self._prepare_exercise_competency_plan("physics", mid, body)
                learner_ctx = self._build_generation_learner_context("physics", mid, fw=fw)
                verifier = self._ai_profile("verifier")
                ex = self._call_compat(
                    self.gaokao_physics.generate_exercise,
                    mid,
                    profile=self._ai_profile("generator"),
                    image_gen_profile=self._ai_profile("image_generator"),
                    difficulty=body.get("difficulty"),
                    novelty=body.get("novelty"),
                    keep_current=bool(body.get("keep_current")),
                    question_prompt=body.get("question_prompt") or "",
                    competency_prompt=comp_prompt,
                    learner_context=learner_ctx,
                    generate_solution=not bool(verifier),
                    review_draft=self._review_exercise_draft,
                )
                ex = self._finalize_exercise_competency_plan(
                    self.gaokao_physics, mid, ex, targets, part_count, session_id, eff_mode, fw,
                    keep_current=bool(body.get("keep_current")),
                )
                return {"ok": True, "exercise": ex, "physics": self.gaokao_physics.snapshot()}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if atype == "phys_submit_exercise":
            mid = str(body.get("module_id") or self.gaokao_physics.snapshot().get("selected_module") or "P03")
            try:
                ex_id = str(body.get("exercise_id") or "")
                grading_comp_prompt = self._build_grading_competency_prompt_for_exercise("physics", self.gaokao_physics, mid, ex_id)
                ex = self._call_compat(
                    self.gaokao_physics.submit_exercise,
                    mid,
                    exercise_id=ex_id,
                    answer=str(body.get("answer") or ""),
                    process=str(body.get("process") or ""),
                    evaluator_profile=self._ai_profile("teacher"),
                    grading_competency_prompt=grading_comp_prompt,
                    **self._extract_media_submission_kwargs(body),
                    **self._vision_role_kwargs(),
                )
                if not self._should_skip_competency_evidence(ex):
                    self._record_competency_evidence_safe("physics", mid, ex, session_id=str(body.get("session_id") or ""))
                    self._record_grading_to_teacher_memory_safe(
                        "physics", mid, ex,
                        user_answer=str(body.get("answer") or ""),
                        user_process=str(body.get("process") or ""),
                    )
                return {"ok": True, "exercise": ex, "physics": self.gaokao_physics.snapshot()}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if atype == "phys_transcribe_exercise":
            mid = str(body.get("module_id") or self.gaokao_physics.snapshot().get("selected_module") or "P03")
            try:
                if not hasattr(self.gaokao_physics, "transcribe_exercise"):
                    return {"ok": False, "error": "当前学科暂不支持两阶段转写核对。"}
                vp = self._vision_grading_profiles() if hasattr(self, "_vision_grading_profiles") else {}
                prof = vp.get("vision_reader") or self._ai_profile("vision_reader") or self._ai_profile("teacher")
                reader_profiles = self._vision_reader_profiles_for_transcribe(vp, prof)
                res = self._call_compat(
                    self.gaokao_physics.transcribe_exercise,
                    mid,
                    exercise_id=str(body.get("exercise_id") or ""),
                    profile=prof,
                    evaluator_profile=prof,
                    reader_profiles=reader_profiles,
                    **self._extract_media_submission_kwargs(body),
                )
                return {"ok": True, **(res if isinstance(res, dict) else {"transcription": res}), "physics": self.gaokao_physics.snapshot()}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if atype == "phys_dispute_exercise":
            mid = str(body.get("module_id") or self.gaokao_physics.snapshot().get("selected_module") or "P03")
            try:
                ex = self._call_compat(
                    self.gaokao_physics.dispute_exercise,
                    mid,
                    str(body.get("exercise_id") or ""),
                    reason=str(body.get("reason") or ""),
                    arbiter_profile=self._ai_profile("teacher"),
                )
                if ex.get("dispute_accepted") is True:
                    self._void_competency_evidence_safe("physics", str(ex.get("id") or body.get("exercise_id") or ""))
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
                old_sig = self._outline_signature(self.gaokao_chinese, mid)
                idx = self.gaokao_chinese.generate_index(mid, profile=self._ai_profile("generator"))
                new_sig = self._outline_signature(self.gaokao_chinese, mid)
                fw_info = self._post_outline_framework_sync("chinese", outline_changed=(old_sig != new_sig))
                return {"ok": True, "index": idx, **fw_info, "chinese": self.gaokao_chinese.snapshot()}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if atype == "chn_generate_exercise":
            mid = str(body.get("module_id") or self.gaokao_chinese.snapshot().get("selected_module") or "C03")
            try:
                comp_prompt, targets, part_count, session_id, eff_mode, fw = self._prepare_exercise_competency_plan("chinese", mid, body)
                learner_ctx = self._build_generation_learner_context("chinese", mid, fw=fw)
                verifier = self._ai_profile("verifier")
                ex = self._call_compat(
                    self.gaokao_chinese.generate_exercise,
                    mid,
                    profile=self._ai_profile("generator"),
                    image_gen_profile=self._ai_profile("image_generator"),
                    difficulty=body.get("difficulty"),
                    novelty=body.get("novelty"),
                    keep_current=bool(body.get("keep_current")),
                    question_prompt=body.get("question_prompt") or "",
                    competency_prompt=comp_prompt,
                    learner_context=learner_ctx,
                    generate_solution=not bool(verifier),
                    review_draft=self._review_exercise_draft,
                )
                ex = self._finalize_exercise_competency_plan(
                    self.gaokao_chinese, mid, ex, targets, part_count, session_id, eff_mode, fw,
                    keep_current=bool(body.get("keep_current")),
                )
                return {"ok": True, "exercise": ex, "chinese": self.gaokao_chinese.snapshot()}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if atype == "chn_submit_exercise":
            mid = str(body.get("module_id") or self.gaokao_chinese.snapshot().get("selected_module") or "C03")
            try:
                ex_id = str(body.get("exercise_id") or "")
                grading_comp_prompt = self._build_grading_competency_prompt_for_exercise("chinese", self.gaokao_chinese, mid, ex_id)
                ex = self._call_compat(
                    self.gaokao_chinese.submit_exercise,
                    mid,
                    exercise_id=ex_id,
                    answer=str(body.get("answer") or ""),
                    process=str(body.get("process") or ""),
                    evaluator_profile=self._ai_profile("teacher"),
                    grading_competency_prompt=grading_comp_prompt,
                    **self._extract_media_submission_kwargs(body),
                    **self._vision_role_kwargs(),
                )
                if not self._should_skip_competency_evidence(ex):
                    self._record_competency_evidence_safe("chinese", mid, ex, session_id=str(body.get("session_id") or ""))
                    self._record_grading_to_teacher_memory_safe(
                        "chinese", mid, ex,
                        user_answer=str(body.get("answer") or ""),
                        user_process=str(body.get("process") or ""),
                    )
                return {"ok": True, "exercise": ex, "chinese": self.gaokao_chinese.snapshot()}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if atype == "chn_transcribe_exercise":
            mid = str(body.get("module_id") or self.gaokao_chinese.snapshot().get("selected_module") or "C03")
            try:
                if not hasattr(self.gaokao_chinese, "transcribe_exercise"):
                    return {"ok": False, "error": "当前学科暂不支持两阶段转写核对。"}
                vp = self._vision_grading_profiles() if hasattr(self, "_vision_grading_profiles") else {}
                prof = vp.get("vision_reader") or self._ai_profile("vision_reader") or self._ai_profile("teacher")
                reader_profiles = self._vision_reader_profiles_for_transcribe(vp, prof)
                res = self._call_compat(
                    self.gaokao_chinese.transcribe_exercise,
                    mid,
                    exercise_id=str(body.get("exercise_id") or ""),
                    profile=prof,
                    evaluator_profile=prof,
                    reader_profiles=reader_profiles,
                    **self._extract_media_submission_kwargs(body),
                )
                return {"ok": True, **(res if isinstance(res, dict) else {"transcription": res}), "chinese": self.gaokao_chinese.snapshot()}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if atype == "chn_dispute_exercise":
            mid = str(body.get("module_id") or self.gaokao_chinese.snapshot().get("selected_module") or "C03")
            try:
                ex = self._call_compat(
                    self.gaokao_chinese.dispute_exercise,
                    mid,
                    str(body.get("exercise_id") or ""),
                    reason=str(body.get("reason") or ""),
                    arbiter_profile=self._ai_profile("teacher"),
                )
                if ex.get("dispute_accepted") is True:
                    self._void_competency_evidence_safe("chinese", str(ex.get("id") or body.get("exercise_id") or ""))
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

        # ---- 统一沉浸式刷题提交入口 ----
        if atype == "training_transcribe_answer":
            subj = str(body.get("subject") or body.get("course_id") or "oep").strip().lower()
            store = self._practice_store(subj)
            if store is None:
                return {"ok": False, "error": f"不支持的学科：{subj}"}
            mid = str(body.get("module_id") or store.snapshot().get("selected_module") or store.snapshot().get("active_module_id") or "")
            ex_id = str(body.get("exercise_id") or "")
            try:
                if not hasattr(store, "transcribe_exercise"):
                    return {"ok": False, "error": "当前学科暂不支持两阶段转写核对。"}
                vp = self._vision_grading_profiles() if hasattr(self, "_vision_grading_profiles") else {}
                prof = vp.get("vision_reader") or self._ai_profile("vision_reader") or self._ai_profile("teacher")
                reader_profiles = self._vision_reader_profiles_for_transcribe(vp, prof)
                res = self._call_compat(
                    store.transcribe_exercise,
                    mid,
                    exercise_id=ex_id,
                    profile=prof,
                    evaluator_profile=prof,
                    reader_profiles=reader_profiles,
                    **self._extract_media_submission_kwargs(body),
                )
                return {"ok": True, **(res if isinstance(res, dict) else {"transcription": res}), subj: store.snapshot()}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if atype == "training_submit_answer":
            subj = str(body.get("subject") or body.get("course_id") or "oep").strip().lower()
            store = self._practice_store(subj)
            if store is None:
                return {"ok": False, "error": f"不支持的学科：{subj}"}
            mid = str(body.get("module_id") or store.snapshot().get("selected_module") or store.snapshot().get("active_module_id") or "")
            ex_id = str(body.get("exercise_id") or "")
            ans = str(body.get("answer") if "answer" in body else (body.get("user_answer") or ""))
            proc = str(body.get("process") or "")
            try:
                grading_comp_prompt = self._build_grading_competency_prompt_for_exercise(subj, store, mid, ex_id)
                media_kw = self._extract_media_submission_kwargs(body)
                role_kw = self._vision_role_kwargs()
                if hasattr(store, "submit_exercise"):
                    ex = self._call_compat(
                        store.submit_exercise,
                        mid,
                        exercise_id=ex_id,
                        answer=ans,
                        process=proc,
                        evaluator_profile=self._ai_profile("teacher"),
                        grading_competency_prompt=grading_comp_prompt,
                        **media_kw,
                        **role_kw,
                    )
                else:
                    ex = self._call_compat(
                        store.submit_attempt,
                        self.ai_store,
                        mid,
                        ex_id,
                        ans,
                        profile=self._ai_profile("teacher"),
                        grading_competency_prompt=grading_comp_prompt,
                        **media_kw,
                        **role_kw,
                    )
                if not self._should_skip_competency_evidence(ex):
                    self._record_competency_evidence_safe(subj, mid, ex, session_id=str(body.get("session_id") or ""))
                    self._record_grading_to_teacher_memory_safe(subj, mid, ex, user_answer=ans, user_process=proc)
                return {"ok": True, "exercise": ex, subj: store.snapshot()}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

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
                    active_mid = str(snap.get("selected_module") or snap.get("active_module_id") or "")
                    if active_mid and mid != active_mid:
                        return {"ok": False, "error": tr("题目或队列已变化，请重新进入刷题。"), subj: snap}
                    current = snap.get("current_exercise") or {}
                    expected_id = str(body.get("exercise_id") or "")
                    if not store.is_pending_exercise(current) or (expected_id and current.get("id") != expected_id):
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
                    return {"ok": True, "exercise": nxt, "staged_questions": copy.deepcopy(staged), subj: fresh}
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
                next_id = body.get("next_id")
                queue = snap.get("exercise_queue") or []
                if (mid != snap["selected_module"] or (expected_id and current.get("id") != expected_id)
                        or (next_id and (not queue or queue[0].get("id") != next_id
                                         or store.is_pending_exercise(current)))):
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
                    studio_body = dict(body)
                    if "image_data_url" in body and body.get("image_data_url"):
                        studio_body["image_data_url"] = body.get("image_data_url")
                    if "image_refs" in body and body.get("image_refs"):
                        studio_body["image_refs"] = body.get("image_refs")
                    res = store.lesson_studio(mid, lid, studio_body, self._ai_profile(role) if role else None)
                elif atype == "lesson_check":
                    action = str(body.get("action") or "").strip().lower()
                    if action == "start":
                        return {"ok": False, "error": "旧版课时检验已停用，请使用沉浸式刷题。"}
                    role = {"submit": "evaluator", "hint": "teacher"}.get(action)
                    res = store.lesson_check(mid, lid, action, str(body.get("value") or ""),
                                             body.get("rev"), self._ai_profile(role) if role else None,
                                             (body.get("image_data_url") or "") if action == "submit" else "")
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
