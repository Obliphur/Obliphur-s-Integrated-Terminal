# -*- coding: utf-8 -*-
"""课程 AI 模型配置、主教师对话、思维触发点、外部题目、相机拍题与档案导出处理器。"""

from __future__ import annotations

import base64
import re
import threading
import time
import uuid

from course.gaokao_rubric import parse_lesson_markers


class _AIHandlersMixin:
    """AI 教师、上下文、外部题目、摄像头与导出动作。"""

    def _handle_ai_action(self, atype: str, body: dict) -> dict | None:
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
            if role not in (
                "teacher", "generator", "verifier", "evaluator", "compressor",
                "vision_reader", "image_generator",
            ):
                return {"ok": False, "error": f"未知角色：{role}"}
            try:
                self.ai_store.assign_role(role, body.get("profile_id"))
                return {"ok": True, "ai_models": self._oit_public_model_config()}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if atype == "open_oit_ai_settings":
            if callable(self.show_page):
                try:
                    self.show_page("settings")
                except Exception:
                    pass
            return {"ok": True}

        if atype == "course_exit_page":
            try:
                self._exit_course_page()
            except Exception:
                pass
            return {"ok": True}

        if atype == "course_toggle_sidebar":
            if callable(self.toggle_sidebar):
                try:
                    self.toggle_sidebar()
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
            req_course = str(body.get("course") or "").strip() or None
            st = self.ai_store.save_teacher_style(
                str(body.get("custom") or ""),
                course=req_course,
                preset=str(preset_val).strip() if preset_val is not None else None,
            )
            return {"ok": True, "teacher_style": st}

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
            image_data = body.get("image") or ""
            image_refs = body.get("image_refs") if isinstance(body.get("image_refs"), list) else []
            q_refs_raw = body.get("question_image_refs") if isinstance(body.get("question_image_refs"), list) else []
            unit = str(body.get("unit") or "")
            unit_info = str(body.get("unit_info") or "")
            exercise_id = str(body.get("exercise_id") or "")
            lesson_mode = bool(body.get("lesson_mode", False))
            lesson_id = str(body.get("lesson_id") or "").strip()
            req_id = str(body.get("request_id") or uuid.uuid4().hex)
            if not prompt and not image_data and not image_refs and not q_refs_raw:
                return {"ok": False, "error": "请输入提问内容或粘贴图片。"}
            # 解析题目配图（优先使用请求携带的 question_image_refs，缺失时按 exercise_id 从当前学科仓库检索）
            from course.question_images import load_question_images, sanitize_question_image_refs
            q_refs = sanitize_question_image_refs(q_refs_raw)
            matched_ex = None
            if exercise_id and hasattr(self, "_practice_store"):
                pstore = self._practice_store(course)
                if pstore is not None and hasattr(pstore, "_state"):
                    try:
                        with pstore._lock:
                            st_dict = pstore._state or {}
                            for bk in ("exercises", "exercise_queue", "staged_questions"):
                                bucket = st_dict.get(bk) or {}
                                if isinstance(bucket, dict):
                                    for v in bucket.values():
                                        rows = v if isinstance(v, list) else [v]
                                        for r in rows:
                                            if isinstance(r, dict) and str(r.get("id") or "") == exercise_id:
                                                matched_ex = dict(r)
                                                break
                                        if matched_ex:
                                            break
                                if matched_ex:
                                    break
                            if not matched_ex:
                                for wb in (st_dict.get("wrong_book") or []):
                                    if isinstance(wb, dict) and str(wb.get("id") or wb.get("exercise_id") or "") == exercise_id:
                                        matched_ex = dict(wb)
                                        break
                    except Exception:
                        matched_ex = None
            if not q_refs and matched_ex:
                q_refs = sanitize_question_image_refs(matched_ex.get("question_image_refs"))
            fallback = self._ai_profile("teacher")
            t_proto = str((fallback or {}).get("protocol") or "openai")
            t_model = str((fallback or {}).get("model") or "")
            q_urls, q_metas = load_question_images(
                matched_ex,
                getattr(self, "attempt_media", None),
                refs=q_refs or None,
                protocol=t_proto,
                model=t_model,
            )
            expected_imgs = q_refs_raw or (matched_ex or {}).get("question_image_refs") or (matched_ex or {}).get("question_images") or []
            if body.get("practice_mode") and len(q_urls) != len(expected_imgs):
                return {"ok": False, "error": "题目配图未能完整读取，请检查原图后重试。"}
            # 混合作答按页读取原图；尚未上传的页只在本次请求中使用，不把大图写入对话引用。
            resolved_student_urls: list[str] = []
            if isinstance(image_data, list):
                resolved_student_urls = [str(u) for u in image_data if isinstance(u, str) and u.strip()]
            elif isinstance(image_data, str) and image_data.strip():
                resolved_student_urls = [image_data.strip()]
            image_warnings: list[str] = []
            max_teacher_images = 6
            if body.get("practice_mode") and len(resolved_student_urls) + len(image_refs) > max_teacher_images:
                return {"ok": False, "error": f"单次最多提交 {max_teacher_images} 张作答图片，请分批提交。"}
            if len(resolved_student_urls) > max_teacher_images:
                dropped_cnt = len(resolved_student_urls) - max_teacher_images
                resolved_student_urls = resolved_student_urls[:max_teacher_images]
                image_warnings.append(f"提问附带图片超过 {max_teacher_images} 张，已保留前 {max_teacher_images} 张（忽略 {dropped_cnt} 张）。")
            if image_refs and len(image_refs) > max_teacher_images:
                dropped_cnt = len(image_refs) - max_teacher_images
                image_refs = image_refs[:max_teacher_images]
                if not image_warnings:
                    image_warnings.append(f"提问附带图片超过 {max_teacher_images} 张，已保留前 {max_teacher_images} 张（忽略 {dropped_cnt} 张）。")
            media_store = getattr(self, "attempt_media", None)
            if image_refs and media_store is not None:
                decoded_urls: list[str] = []
                failed_cnt = 0
                for ref in image_refs:
                    if isinstance(ref, dict) and "data_url" in ref:
                        inline = str(ref["data_url"] or "").strip()
                        if not inline.startswith("data:image/") or ";base64," not in inline:
                            return {"ok": False, "error": "作答图片原图不可用，请重新添加。"}
                        decoded_urls.append(inline)
                        continue
                    sha = str(ref.get("sha256") or ref.get("id") or "").strip().lower() if isinstance(ref, dict) else str(ref or "").strip().lower()
                    if not sha:
                        failed_cnt += 1
                        continue
                    try:
                        res = media_store.read_bytes(sha, kind="orig")
                    except TypeError:
                        res = media_store.read_bytes(sha)
                    except Exception:
                        res = None
                    if isinstance(res, tuple):
                        raw, mime = res[0], (res[1] or "")
                    else:
                        raw, mime = res, ""
                    if raw:
                        if not mime:
                            mime = "image/jpeg" if raw[:2] == b"\xff\xd8" else ("image/png" if raw[:8] == b"\x89PNG\r\n\x1a\n" else "image/jpeg")
                        decoded_urls.append(f"data:{mime};base64,{base64.b64encode(raw).decode('ascii')}")
                    else:
                        failed_cnt += 1
                if failed_cnt and body.get("practice_mode"):
                    return {"ok": False, "error": f"有 {failed_cnt} 张作答图片读取失败，请重新添加后再提交。"}
                if decoded_urls:
                    resolved_student_urls.extend(decoded_urls)
                    if len(resolved_student_urls) > max_teacher_images:
                        extra_cnt = len(resolved_student_urls) - max_teacher_images
                        resolved_student_urls = resolved_student_urls[:max_teacher_images]
                        image_warnings.append(f"作答图片超过 {max_teacher_images} 张，已保留前 {max_teacher_images} 张（忽略 {extra_cnt} 张）。")
                    if failed_cnt > 0:
                        image_warnings.append(f"有 {failed_cnt} 张图片读取失败，已仅携带成功读取的图片。")
                elif failed_cnt > 0:
                    if not prompt and not q_urls and not resolved_student_urls:
                        return {"ok": False, "error": f"所选 {failed_cnt} 张图片均读取失败，请重新上传或拍摄后再提问。"}
                    image_warnings.append(f"所选 {failed_cnt} 张图片均读取失败，本次提问未附带图片。")
            elif image_refs and media_store is None:
                if body.get("practice_mode") or (not resolved_student_urls and not prompt and not q_urls):
                    return {"ok": False, "error": "媒体存储未就绪，无法读取所选图片，请重新上传或粘贴图片。"}
                image_warnings.append("媒体存储未就绪，本次提问未附带已引用的图片。")
            # 题目配图始终排在最前，且不占用学生的 6 张作答图片配额
            student_metas = [
                {"role": "answer", "page": i + 1, "note": ""}
                for i in range(len(resolved_student_urls))
            ]
            resolved_images: Any = q_urls + resolved_student_urls
            all_metas = q_metas + student_metas
            combined_refs: list[dict] = list(q_refs)
            for ref in image_refs:
                if isinstance(ref, dict):
                    if "data_url" not in ref:
                        combined_refs.append(ref)
                elif ref:
                    combined_refs.append({"sha256": str(ref)})
            image_refs = combined_refs
            effective_prompt = prompt
            if image_warnings:
                warn_line = "；".join(image_warnings)
                effective_prompt = f"{prompt}\n\n[图片提示：{warn_line}]".strip() if prompt else f"[图片提示：{warn_line}]"
            job_id = f"tjob_{uuid.uuid4().hex[:10]}"
            with self._teacher_jobs_lock:
                self._teacher_jobs[job_id] = {"status": "running"}
                self._prune_jobs(self._teacher_jobs)

            learner_summary = self._build_learner_summary(course)
            req_session_id = str(body.get("session_id") or body.get("training_session_id")
                                 or (matched_ex or {}).get("training_session_id") or "").strip()
            comp_snap = self.store.get_competency_state() if hasattr(self.store, "get_competency_state") else {}
            ses_map_snap = (comp_snap.get("sessions") or {}) if isinstance(comp_snap, dict) else {}
            ses_obj_snap = ses_map_snap.get(req_session_id) if req_session_id else None
            from course.competency_evidence import question_converted_to_practice
            ex_converted = bool((matched_ex or {}).get("converted_to_practice")) or question_converted_to_practice(ses_obj_snap, exercise_id)
            ex_eff_mode = str((matched_ex or {}).get("effective_mode") or "").strip().lower()
            is_independent_test = (
                bool(body.get("practice_mode"))
                and not lesson_mode
                and not ex_converted
                and ex_eff_mode in ("test", "review")
            )
            selected_strategy: dict | None = None
            adaptive_on = (
                self.store.adaptive_teaching_enabled()
                if hasattr(self.store, "adaptive_teaching_enabled") else True
            )
            if adaptive_on and not is_independent_test and (lesson_mode or body.get("practice_mode")):
                try:
                    from course.teaching_policy import select_strategy
                    ev_rows_snap = [
                        r for r in (comp_snap.get("evidence") or {}).values()
                        if isinstance(r, dict)
                    ]
                    sel_stage = "lesson" if lesson_mode else ("diagnosis" if str(body.get("error_cause") or "").strip() else "practice")
                    prior_state = ""
                    try:
                        from course.adaptive_planner import course_plan
                        cp = course_plan(course, self.store, goal_id=unit, competency=comp_snap)
                        prior_state = str(((cp.get("states") or {}).get(unit) or {}).get("state") or "")
                    except Exception:
                        prior_state = ""
                    selected_strategy = select_strategy(
                        ev_rows_snap,
                        ses_map_snap,
                        course,
                        stage=sel_stage,
                        effective_mode="practice" if not is_independent_test else ex_eff_mode,
                        text=f"{unit_info[:300]} {prompt[:200]}",
                        prior_state=prior_state,
                        repeated_error=(sel_stage == "diagnosis"),
                        manual_strategy=str(body.get("manual_strategy") or ""),
                        episode_slot=f"{unit}:{lesson_id or exercise_id}",
                        adaptive_enabled=adaptive_on,
                    )
                except Exception:
                    selected_strategy = None
            turn_guide_text = str(body.get("turn_guide") or "").strip()
            if selected_strategy and selected_strategy.get("instruction"):
                instr = str(selected_strategy["instruction"]).strip()
                turn_guide_text = f"{turn_guide_text}\n{instr}".strip() if turn_guide_text else instr
            ep_started_ms = int(time.time() * 1000)

            raw_review_mode = str(body.get("review_mode") or "").strip().lower()
            raw_review_count = body.get("review_count")
            if raw_review_mode == "auto" or (isinstance(raw_review_count, str) and raw_review_count.strip().lower() == "auto"):
                review_mode = "auto"
                review_count = 1
            else:
                review_mode = "manual"
                try:
                    review_count = max(1, min(5, int(raw_review_count or 1)))
                except (TypeError, ValueError):
                    review_count = 1

            def _run_teacher():
                try:
                    ask_kw = dict(
                        course=course,
                        course_label=course_label,
                        prompt=effective_prompt,
                        unit=unit,
                        unit_info=unit_info,
                        turn_guide=turn_guide_text,
                        unit_info_once=bool(body.get("unit_info_once", False)),
                        learner_summary=learner_summary,
                        request_id=req_id,
                        image_data=resolved_images,
                        image_metas=all_metas or None,
                        practice_axes=body.get("practice_axes") if body.get("practice_mode") else None,
                        exercise_id=exercise_id if body.get("practice_mode") else "",
                        independent_test=is_independent_test,
                        review_count=review_count,
                        review_mode=review_mode,
                        fallback_profile=fallback,
                        media_store=getattr(self, "attempt_media", None),
                    )
                    if image_refs:
                        ask_kw["image_refs"] = image_refs
                    res = self._call_compat(self.ai_store.ask_teacher, **ask_kw)
                    if image_refs and isinstance(res, dict) and isinstance(res.get("exchange"), dict):
                        res["exchange"].setdefault("image_refs", image_refs)
                        # 同步写入历史记录（若 store 未自动记录 image_refs）
                        try:
                            eid = res["exchange"].get("id")
                            if eid is not None:
                                with self.ai_store._lock:
                                    for ex_item in reversed(self.ai_store._state.get("context", {}).get("exchanges", [])):
                                        if ex_item.get("id") == eid:
                                            ex_item.setdefault("image_refs", image_refs)
                                            self.ai_store._save()
                                            break
                        except Exception:
                            pass
                    reply_text = str((res.get("exchange") or {}).get("reply") or res.get("reply") or "")
                    cleaned_reply = reply_text
                    parsed_pass = False
                    parsed_note = ""
                    if lesson_mode and lesson_id:
                        cleaned_reply, parsed_pass, parsed_note = parse_lesson_markers(reply_text)
                    teacher_confirmed = False
                    if (exercise_id and body.get("practice_mode", True)
                            and re.search(r"\[NEXT_READY\]\s*$", cleaned_reply, re.IGNORECASE)):
                        if body.get('detached_resume'):
                            teacher_confirmed = self.store.resumes().get(course, {}).get('id') == exercise_id
                        else:
                            confirmed_ex = self._confirm_practice_exercise(course, unit, exercise_id=exercise_id)
                            teacher_confirmed = bool(confirmed_ex)
                            if teacher_confirmed and isinstance(confirmed_ex, dict):
                                self._record_immersive_teacher_evidence_safe(
                                    course, unit, confirmed_ex,
                                    session_id=str(body.get("session_id") or body.get("training_session_id") or ""),
                                    feedback=cleaned_reply,
                                )
                    if teacher_confirmed:
                        self.store.save_resume(course, {'ts': time.time_ns() // 1_000_000}, clear_id=exercise_id)
                        try:
                            from ai_assist import usage_log
                            usage_log.record_question_done(course=course, task="刷题完成", question_id=exercise_id)
                        except Exception:
                            pass
                    lesson_passed = False
                    lesson_note = ""
                    next_lesson = None
                    lesson_updated = False
                    if lesson_mode and lesson_id:
                        if parsed_pass or parsed_note:
                            try:
                                lres = self._apply_lesson_teacher_outcome(
                                    course,
                                    unit,
                                    lesson_id,
                                    passed=parsed_pass,
                                    note=parsed_note,
                                )
                                if isinstance(lres, dict):
                                    lesson_passed = bool(parsed_pass)
                                    lesson_note = parsed_note
                                    next_lesson = lres.get("next_lesson")
                                    lesson_updated = True
                            except Exception:
                                pass
                    # 仅在策略已由系统选定且教学真实完成后记录过程；缺省能力框架时不捏造 ability_ids。
                    if selected_strategy and (lesson_passed or (teacher_confirmed and not is_independent_test)):
                        try:
                            from course.competency_evidence import new_session
                            from course.competency_framework import candidate_abilities_for_chapter
                            from course.teaching_outcome import record_episode
                            comp_now = self.store.get_competency_state() if hasattr(self.store, "get_competency_state") else {}
                            fw_now = ((comp_now.get("frameworks") or {}).get(course) if isinstance(comp_now, dict) else None)
                            ep_abs: list[str] = []
                            raw_plan = (matched_ex or {}).get("assessment_plan") if isinstance(matched_ex, dict) else None
                            if isinstance(raw_plan, list):
                                ep_abs = sorted({
                                    str(p.get("ability_id") or "").strip()
                                    for p in raw_plan if isinstance(p, dict) and str(p.get("ability_id") or "").strip()
                                })
                            if not ep_abs and isinstance(fw_now, dict) and unit:
                                ep_abs = sorted({
                                    str(c.get("id") or "").strip()
                                    for c in candidate_abilities_for_chapter(fw_now, unit, limit=6, strict=True)
                                    if isinstance(c, dict) and str(c.get("id") or "").strip()
                                })
                            if ep_abs and unit:
                                done_ms = int(time.time() * 1000)
                                target_sid = req_session_id or f"ses_als_{course}_{unit}"
                                ep_id = f"ep_{course}_{unit}_{lesson_id or exercise_id or done_ms}"
                                q_ids = [exercise_id] if exercise_id else []
                                dur_ms = max(0, done_ms - ep_started_ms)
                                persona_id = self._persona_name() if hasattr(self, "_persona_name") else ""

                                def _write_ep(ses: dict) -> bool:
                                    return record_episode(
                                        ses,
                                        episode_id=ep_id,
                                        strategy_id=str(selected_strategy["strategy_id"]),
                                        chapter_id=unit,
                                        ability_ids=ep_abs,
                                        question_ids=q_ids,
                                        completed_at=done_ms,
                                        selection_reason=str(selected_strategy.get("selection_reason") or "default"),
                                        strategy_version=int(selected_strategy.get("strategy_version") or 1),
                                        prior_mastery=prior_state,
                                        persona_id=persona_id,
                                        duration_ms=dur_ms,
                                        hint_count=0,
                                        knowledge_type=str(selected_strategy.get("knowledge_type") or ""),
                                        stage=str(selected_strategy.get("stage") or "lesson"),
                                        allow_empty_questions=bool(lesson_mode and not q_ids),
                                    )

                                existing_ses = ((comp_now.get("sessions") or {}).get(target_sid) if isinstance(comp_now, dict) else None)
                                if isinstance(existing_ses, dict) and hasattr(self, "_update_training_session_locked"):
                                    self._update_training_session_locked(target_sid, _write_ep)
                                elif hasattr(self.store, "save_training_session"):
                                    fresh_ses = new_session(
                                        course_id=course, mode="practice", scope="chapter",
                                        scope_ids=[unit], session_id=target_sid,
                                    )
                                    if _write_ep(fresh_ses):
                                        self.store.save_training_session(fresh_ses)
                        except Exception:
                            pass
                        if cleaned_reply != reply_text:
                            if isinstance(res.get("exchange"), dict):
                                res["exchange"]["reply"] = cleaned_reply
                            res["reply"] = cleaned_reply
                            try:
                                eid = res["exchange"].get("id") if isinstance(res.get("exchange"), dict) else None
                                if eid is not None:
                                    with self.ai_store._lock:
                                        for ex_item in reversed(self.ai_store._state.get("context", {}).get("exchanges", [])):
                                            if ex_item.get("id") == eid:
                                                ex_item["reply"] = cleaned_reply
                                                self.ai_store._save()
                                                break
                            except Exception:
                                pass
                    payload = {
                        "status": "done",
                        **res,
                        "teacher_confirmed": teacher_confirmed,
                        "lesson_passed": lesson_passed,
                        "lesson_note": lesson_note,
                        "next_lesson": next_lesson,
                    }
                    if image_warnings:
                        payload["image_warnings"] = image_warnings
                        payload["warning"] = "；".join(image_warnings)
                    with self._teacher_jobs_lock:
                        self._teacher_jobs[job_id] = payload
                        self._prune_jobs(self._teacher_jobs)
                    srv = self._web_server
                    if srv is not None and not self._destroyed:
                        srv.notify("teacher_job", {"job_id": job_id, **payload})
                        if teacher_confirmed or lesson_updated:
                            srv.notify("update", {})
                except Exception as exc:
                    with self._teacher_jobs_lock:
                        self._teacher_jobs[job_id] = {"status": "error", "error": str(exc)}
                        self._prune_jobs(self._teacher_jobs)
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
                        self._prune_jobs(self._teacher_jobs)
                    srv = self._web_server
                    if srv is not None and not self._destroyed:
                        srv.notify("teacher_job", {"job_id": job_id, "status": "done", "problem": prob})
                except Exception as exc:
                    with self._teacher_jobs_lock:
                        self._teacher_jobs[job_id] = {"status": "error", "error": str(exc)}
                        self._prune_jobs(self._teacher_jobs)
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
                want_ref = bool(body.get("store_media", False))
                if cam.startswith("phone|"):
                    if self.sync is None:
                        return {"ok": False, "error": "设备同步未就绪，无法调用手机相机。"}
                    pid = cam[6:]
                    photo_res = self.sync.request_phone_photo(pid)
                    if isinstance(photo_res, dict):
                        if photo_res.get("waiting_user_tap") or photo_res.get("status") == "waiting_user_tap":
                            return {"ok": True, **photo_res}
                        out = {"ok": True, **photo_res}
                        iref = photo_res.get("image_ref")
                        if isinstance(iref, dict):
                            sha = str(iref.get("sha256") or iref.get("id") or "").strip().lower()
                            if sha:
                                out.setdefault("thumb_url", f"/api/course_media/{sha}?variant=thumb")
                                out.setdefault("orig_url", f"/api/course_media/{sha}?variant=orig")
                        irefs = photo_res.get("image_refs")
                        if isinstance(irefs, list):
                            norm_refs = []
                            for item in irefs:
                                if isinstance(item, dict):
                                    sha = str(item.get("sha256") or item.get("id") or "").strip().lower()
                                    if sha:
                                        nr = {
                                            **item,
                                            "sha256": sha,
                                            "id": str(item.get("id") or sha),
                                            "thumb_url": item.get("thumb_url") or f"/api/course_media/{sha}?variant=thumb",
                                            "orig_url": item.get("orig_url") or f"/api/course_media/{sha}?variant=orig",
                                        }
                                        norm_refs.append(nr)
                                    else:
                                        norm_refs.append(item)
                                else:
                                    norm_refs.append(item)
                            out["image_refs"] = norm_refs
                            if norm_refs and isinstance(norm_refs[0], dict):
                                if norm_refs[0].get("thumb_url"):
                                    out.setdefault("thumb_url", norm_refs[0]["thumb_url"])
                                if norm_refs[0].get("orig_url"):
                                    out.setdefault("orig_url", norm_refs[0]["orig_url"])
                        return out
                    raw = photo_res
                    mime = "image/jpeg" if raw[:2] == b"\xff\xd8" else "image/png"
                    out: dict = {"ok": True}
                    if getattr(self, "attempt_media", None) is not None:
                        try:
                            ref = self.attempt_media.put_bytes(raw, mime=mime, meta={"role": "camera"})
                            sha = str((ref or {}).get("sha256") or (ref or {}).get("id") or "").strip().lower()
                            if sha:
                                out["image_ref"] = {
                                    **ref,
                                    "sha256": sha,
                                    "id": sha,
                                    "thumb_url": f"/api/course_media/{sha}?variant=thumb",
                                    "orig_url": f"/api/course_media/{sha}?variant=orig",
                                }
                                out["thumb_url"] = out["image_ref"]["thumb_url"]
                                out["orig_url"] = out["image_ref"]["orig_url"]
                        except Exception:
                            pass
                    if not want_ref or "image_ref" not in out:
                        b64 = base64.b64encode(raw).decode("ascii")
                        out["image"] = f"data:{mime};base64,{b64}"
                    return out
                from camera_capture import capture
                local_cam = cam[3:] if cam.startswith("pc|") else cam
                try:
                    raw = capture(camera=local_cam, fmt="jpeg", quality=92)
                except TypeError:
                    raw = capture(camera=local_cam)
                if not raw:
                    return {"ok": False, "error": "没有找到可用的摄像头或拍照失败。"}
                mime = "image/jpeg" if raw[:2] == b"\xff\xd8" else "image/png"
                out = {"ok": True}
                if getattr(self, "attempt_media", None) is not None:
                    try:
                        ref = self.attempt_media.put_bytes(raw, mime=mime, meta={"role": "camera"})
                        sha = str((ref or {}).get("sha256") or (ref or {}).get("id") or "").strip().lower()
                        if sha:
                            out["image_ref"] = {
                                **ref,
                                "sha256": sha,
                                "id": sha,
                                "thumb_url": f"/api/course_media/{sha}?variant=thumb",
                                "orig_url": f"/api/course_media/{sha}?variant=orig",
                            }
                            out["thumb_url"] = out["image_ref"]["thumb_url"]
                            out["orig_url"] = out["image_ref"]["orig_url"]
                    except Exception:
                        pass
                if not want_ref or "image_ref" not in out:
                    b64 = base64.b64encode(raw).decode("ascii")
                    out["image"] = f"data:{mime};base64,{b64}"
                return out
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if atype == "export_course_archive":
            data = self.ai_store.export_archive_data(self.store)
            return {"ok": True, "archive": data}

        return None
