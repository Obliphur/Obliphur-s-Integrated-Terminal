# -*- coding: utf-8 -*-
"""长期课程内置三科（音乐 / 文学 / 英语）与公共课程动作处理器。"""

from __future__ import annotations

import base64
import hashlib
import json
import re
import threading
import uuid
from datetime import datetime

import music_piano_samples
from course import (
    classify_grade,
    format_english_inspection_prompt,
    format_inspection_prompt,
    format_literature_inspection_prompt,
    generate_english_drill_session,
    generate_english_drill_with_ai,
    generate_english_exemplar_local,
    generate_english_exemplar_with_ai,
    generate_english_practice_local,
    generate_english_practice_with_ai,
    generate_english_writing_session,
    generate_english_writing_with_ai,
    generate_exemplar_local,
    generate_exemplar_with_ai,
    generate_literature_practice_local,
    generate_literature_practice_with_ai,
    generate_literature_session,
    generate_music_performance_session,
    generate_music_practice_local,
    generate_music_practice_with_ai,
    generate_music_theory_session,
    generate_placement_test,
    generate_sight_reading,
    generate_stage_exam,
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
    load_repertoire_exercise,
    make_chat_fn,
    recommend_books_local,
    recommend_books_with_ai,
)


def _phrase_in_draft(phrase: str, draft_lower: str) -> bool:
    """按词边界与基础屈折后缀匹配短语，避免 'in time' 误匹配 'within timer'，同时覆盖常见动词时态变化。"""
    p = str(phrase or "").strip().lower()
    if not p or not draft_lower:
        return False
    tokens = [re.escape(tok) for tok in re.split(r"\s+", p) if tok]
    if not tokens:
        return False
    # 允许第一个词携带常见英文屈折后缀（ed/ing/s/es），其余词按词边界匹配
    pat = r"\b" + tokens[0] + r"(?:ed|d|ing|s|es)?"
    if len(tokens) > 1:
        pat += r"\s+" + r"\s+".join(tokens[1:])
    pat += r"\b"
    return bool(re.search(pat, draft_lower))


def _builtin_completion_request_id(kind: str, body: dict) -> str:
    """优先使用练习轮次 ID（跨午夜重试仍有效），旧请求按当天内容去重。"""
    request_id = str(body.get("request_id") or "").strip()
    if request_id:
        return f"builtin_{kind}_{uuid.uuid5(uuid.NAMESPACE_OID, request_id).hex}"
    try:
        raw = json.dumps(body or {}, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
    except Exception:
        raw = repr(body)
    digest = hashlib.sha1(raw.encode("utf-8", "ignore")).hexdigest()[:16]
    return f"builtin_{kind}_{datetime.now().strftime('%Y%m%d')}_{digest}"


class _BuiltinHandlersMixin:
    """音乐、文学、英语内置课程及公共课程切换/弱项动作。"""

    def _handle_builtin_action(self, atype: str, body: dict) -> dict | None:
        from course.trial_access import trial_only, unit_is_open
        is_trial = trial_only()
        if atype not in {"stage0_get_lesson", "stage0_save_attempt", "stage0_mark_reference", "stage0_auto_check", "practice_log_save", "practice_metrics", "music_practice_generate", "set_active_course", "set_course_enabled", "reconnect_midi", "piano_samples_status", "install_piano_samples", "clear_weak_item"}:
            if is_trial:
                action_course = "music"
                if atype.startswith("lit_"):
                    action_course = "literature"
                elif atype.startswith("eng_"):
                    action_course = "english"
                unit_id = str(body.get("unit_id") or body.get("unit") or "")
                payload = body.get("payload")
                if isinstance(payload, dict):
                    unit_id = unit_id or str(payload.get("unit_id") or payload.get("unit") or "")
                if atype in {"eng_start_placement", "eng_submit_placement"}:
                    return {"ok": False, "error": "英语试用期暂不开放跨阶段摸底，请从 Stage 0 开始。"}
                if atype == "start_fun_piece":
                    from course.music_repertoire import list_stage_repertoire
                    piece_id = str(body.get("piece_id") or "")
                    piece = next((row for row in list_stage_repertoire() if str(row.get("id") or "") == piece_id), None)
                    if piece is not None and int(piece.get("stage", 0)) > 0:
                        return {"ok": False, "error": "试用期仅开放 Stage 0 曲目。"}
                if unit_id and not unit_is_open(action_course, unit_id):
                    return {"ok": False, "error": "试用期仅开放 Stage 0。"}
        if atype == "stage0_get_lesson":
            from course.stage0_content import CONTENT_VERSION, get_stage0_lesson
            from course.trial_access import unit_is_open

            cid = str(body.get("course") or "").strip()
            uid = str(body.get("unit_id") or "").strip()
            if cid not in ("music", "literature", "english") or not unit_is_open(cid, uid):
                return {"ok": False, "error": "stage_locked"}
            lesson = get_stage0_lesson(cid, uid)
            if lesson is None:
                return {"ok": False, "error": "lesson_not_found"}
            if uid == "0.exam" and not self.store.stage0_trial_exam_ready(cid):
                return {"ok": False, "error": "stage0_exam_requires_independent"}
            lesson["version"] = CONTENT_VERSION
            attempts = self.store.stage0_trial_snapshot(cid)
            # 独立题与复测题的参考要点只在该任务已有提交后返回，静态目录和首次取课均不泄漏答案。
            for row in (lesson.get("independent_tasks") or []) + (lesson.get("delayed_retests") or []):
                if not isinstance(row, dict):
                    continue
                saved = attempts.get(str(row.get("id") or "")) or {}
                if not saved.get("submitted_at"):
                    row.pop("answer_guidance", None)
            for row in lesson.get("guided_practice") or []:
                if not isinstance(row, dict):
                    continue
                saved = attempts.get(str(row.get("id") or "")) or {}
                if not saved.get("submitted_at"):
                    row.pop("guidance", None)
            return {"ok": True, "lesson": lesson, "attempts": attempts}

        if atype == "stage0_mark_reference":
            cid = str(body.get("course") or "").strip()
            task_id = str(body.get("task_id") or "").strip()
            if cid not in ("music", "literature", "english") or not task_id:
                return {"ok": False, "error": "invalid_trial_attempt"}
            marked = self.store.mark_stage0_reference(cid, task_id)
            return {"ok": bool(marked), "attempt": marked} if marked else {"ok": False, "error": "reference_requires_submission"}

        if atype == "stage0_save_attempt":
            from course.stage0_content import get_stage0_lesson
            from course.trial_access import unit_is_open

            cid = str(body.get("course") or "").strip()
            uid = str(body.get("unit_id") or "").strip()
            task_id = str(body.get("task_id") or "").strip()
            answer = str(body.get("answer") or "").strip()
            lesson = get_stage0_lesson(cid, uid) if unit_is_open(cid, uid) else None
            if lesson is None:
                return {"ok": False, "error": "lesson_not_found"}
            if uid == "0.exam" and not self.store.stage0_trial_exam_ready(cid):
                return {"ok": False, "error": "stage0_exam_requires_independent"}
            independent = (lesson or {}).get("independent_tasks") or []
            retests = (lesson or {}).get("delayed_retests") or []
            guided = (lesson or {}).get("guided_practice") or []
            task_kind = "independent"
            task = next((row for row in independent if str(row.get("id") or "") == task_id), None)
            if task is None:
                task_kind = "retest"
                task = next((row for row in retests if str(row.get("id") or "") == task_id), None)
            if task is None:
                task_kind = "guided"
                task = next((row for row in guided if str(row.get("id") or "") == task_id), None)
            if task is None or not answer:
                return {"ok": False, "error": "invalid_trial_attempt"}
            try:
                saved = self.store.record_stage0_trial(
                    cid, task_id, answer, unit_id=uid, task_kind=task_kind,
                    material_family=str(task.get("material_family") or ""), prompt=str(task.get("prompt") or ""),
                    criteria=task.get("criteria") or [], skill_ids=(lesson or {}).get("skill_ids") or [],
                    reference_opened=bool(body.get("reference_opened", False)),
                    required_independent_count=len(independent) if task_kind == "retest" else 0,
                )
            except ValueError as exc:
                return {"ok": False, "error": str(exc)}
            return {"ok": True, "attempt": saved, "summary": self.store.stage0_trial_completion_summary(cid), "feedback": {
                "task_id": task_id, "task_kind": task_kind, "criteria": task.get("criteria") or [],
                "reference_available": True, "message": "已保存试学稿；请先自查，再按需查看反馈。",
            }, "answer_guidance": str(task.get("answer_guidance") or task.get("guidance") or "")}

        if atype == "stage0_auto_check":
            from course.stage0_content import get_stage0_lesson
            from course.trial_access import unit_is_open

            cid = str(body.get("course") or "").strip()
            uid = str(body.get("unit_id") or "").strip()
            task_id = str(body.get("task_id") or "").strip()
            answer = str(body.get("answer") or "").strip()
            if cid not in ("music", "literature", "english") or not unit_is_open(cid, uid):
                return {"ok": False, "error": "stage_locked"}
            lesson = get_stage0_lesson(cid, uid)
            if lesson is None:
                return {"ok": False, "error": "lesson_not_found"}
            all_tasks = (
                list(lesson.get("guided_practice") or [])
                + list(lesson.get("independent_tasks") or [])
                + list(lesson.get("delayed_retests") or [])
            )
            task = next((row for row in all_tasks if isinstance(row, dict) and str(row.get("id") or "") == task_id), None)
            if task is None:
                return {"ok": False, "error": "task_not_found"}
            chk = task.get("auto_check") or {}
            engine = str(chk.get("engine") or "none").strip()
            params = chk.get("params") if isinstance(chk.get("params"), dict) else {}

            if engine == "choice":
                expected = params.get("answer", task.get("answer"))
                try:
                    ok = str(answer) == str(expected) or int(answer) == int(expected)
                except (TypeError, ValueError):
                    ok = str(answer).strip().lower() == str(expected).strip().lower()
                return {"ok": True, "engine": engine, "passed": ok, "message": "选择正确！" if ok else "再检查一下条件与提示，换个选项试试。"}

            if engine == "quote_anchor":
                from course.literature_grader import _analyze_quote_anchor
                excerpt = str(params.get("excerpt") or task.get("material") or (lesson.get("demo") or {}).get("material") or "")
                quotes = re.findall(r"[「“\"'『]([^」”\"'』]{4,})[」”\"'』]", answer)
                if not quotes:
                    return {"ok": True, "engine": engine, "passed": False, "quotes": [], "message": "尚未检测到引号内的原文摘录，请用「……」或 “……” 标出原句。"}
                details = [_analyze_quote_anchor(q, excerpt) for q in quotes[:6]]
                hit = sum(1 for d in details if d.get("anchored"))
                return {
                    "ok": True,
                    "engine": engine,
                    "passed": hit >= 1,
                    "hit_count": hit,
                    "total_quotes": len(details),
                    "quotes": details,
                    "message": f"检测到 {len(details)} 处引文，{hit} 处成功锚定原文。" if hit else "引号内文本与原文相似度偏低，请逐字核对摘录。",
                }

            if engine == "word_diff":
                from course.english_grader import grade_dictation_sentence
                target = str(params.get("target") or "")
                if not target:
                    return {"ok": False, "error": "missing_target"}
                res = grade_dictation_sentence(target, answer)
                return {"ok": True, "engine": engine, "result": res, "passed": bool(res.get("passed"))}

            if engine == "writing_check":
                from course.english_grader import _english_words, detect_chinglish
                words = _english_words(answer)
                min_w = int(params.get("min_words") or 20)
                issues = detect_chinglish(answer)
                # 关键词按“整词/短语”匹配，支持 a|b 这类题面允许的备选表达；
                # 缩略词展开成完整形式，弯引号统一成直引号，避免 will / 'll、don't / do not 互认失败
                def _kw_norm(text: str) -> str:
                    s = str(text or "").replace("’", "'").replace("‘", "'").lower()
                    s = re.sub(r"\bcan't\b", "cannot", s)
                    s = re.sub(r"\bwon't\b", "will not", s)
                    s = re.sub(r"n't\b", " not", s)
                    s = re.sub(r"'ll\b", " will", s)
                    s = re.sub(r"'d\b", " would", s)
                    s = re.sub(r"'ve\b", " have", s)
                    s = re.sub(r"'re\b", " are", s)
                    s = re.sub(r"'m\b", " am", s)
                    return re.sub(r"\s+", " ", s).strip()

                low = _kw_norm(answer)

                def _keyword_hit(entry: str) -> bool:
                    for alt in str(entry).split("|"):
                        alt = _kw_norm(alt)
                        toks = re.findall(r"[a-z0-9']+", alt)
                        if not toks:
                            continue
                        pat = r"(?<![a-z0-9'])" + r"\s+".join(re.escape(t) for t in toks) + r"(?![a-z0-9])"
                        if re.search(pat, low):
                            return True
                    return False

                req_kws = [str(k) for k in (params.get("keywords") or []) if str(k).strip()]
                opt_kws = [str(k) for k in (params.get("optional_keywords") or []) if str(k).strip()]
                matched_kws = [k for k in req_kws if _keyword_hit(k)]
                missing_kws = [k for k in req_kws if k not in matched_kws]
                matched_opt = [k for k in opt_kws if _keyword_hit(k)]
                try:
                    need_kws = int(params.get("min_keyword_matches", len(req_kws)))
                except (TypeError, ValueError):
                    need_kws = len(req_kws)
                need_kws = max(0, min(need_kws, len(req_kws)))
                passed = len(words) >= min_w and not issues and len(matched_kws) >= need_kws
                msg = f"词数 {len(words)}/{min_w} · 命中核心表达 {len(matched_kws)}/{len(req_kws)}（至少 {need_kws} 个） · 检出 {len(issues)} 处疑似中式表达。"
                if missing_kws and len(matched_kws) < need_kws:
                    msg += " 还缺：" + "、".join(missing_kws[:6]) + "。"
                return {
                    "ok": True,
                    "engine": engine,
                    "passed": passed,
                    "word_count": len(words),
                    "min_words": min_w,
                    "chinglish_issues": issues,
                    "matched_keywords": matched_kws,
                    "missing_keywords": missing_kws,
                    "required_keywords": req_kws,
                    "min_keyword_matches": need_kws,
                    "optional_keywords": opt_kws,
                    "optional_matched": matched_opt,
                    "message": msg,
                }

            if engine == "rhythm_tap":
                res = grade_rhythm_tap(
                    params.get("beats") or [],
                    body.get("tapped_ms") or [],
                    bpm=float(params.get("bpm") or 60),
                    expected_durs=params.get("durs"),
                    tapped_durs_ms=body.get("tapped_durs_ms"),
                )
                return {"ok": True, "engine": engine, "result": res, "passed": bool(res.get("passed"))}

            if engine == "melody_playback":
                res = grade_melody_playback(params.get("midis") or [], body.get("played_midis") or [])
                return {"ok": True, "engine": engine, "result": res, "passed": bool(res.get("passed"))}

            if engine == "midi_take":
                res = grade_performance_take(
                    params.get("notes") or [],
                    body.get("recorded_events") or [],
                    target_bpm=float(params.get("bpm") or 60),
                    kind=str(params.get("kind") or "repertoire"),
                    articulation=str(params.get("articulation") or "normal"),
                    time_sig=str(params.get("time_sig") or "4/4"),
                    start_measure=max(1, int(params.get("start_measure") or 1)),
                )
                return {"ok": True, "engine": engine, "result": res, "passed": res.get("grade") in ("pass", "excellent")}

            return {"ok": True, "engine": "none", "passed": True, "message": "本题为开放自查题，请对照自查项与参考要点复盘。"}

        if atype == "set_active_course":
            cid = self.store.set_active_course(str(body.get("course") or "music"))
            if cid == "music":
                self._open_midi(self._midi_active_key)
            else:
                self._close_midi()
            return {"ok": True, "active_course": cid}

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

        if atype == "set_adaptive_teaching":
            enabled = self.store.set_adaptive_teaching(bool(body.get("enabled", True)))
            return {"ok": True, "adaptive_teaching": enabled}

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

        if atype == "practice_log_save":
            cid = str(body.get("course") or "music").strip()
            uid = str(body.get("unit_id") or "0.1").strip()
            if not unit_is_open(cid, uid):
                return {"ok": False, "error": "试用期仅开放 Stage 0。"}
            pm = str(body.get("practice_mode") or "similar").strip()
            score = body.get("score")
            score_val = float(score) if score is not None and score != "" else None
            assisted = bool(body.get("assisted", False))
            novel = bool(body.get("novel", True))
            skill_ids = [str(x) for x in (body.get("skill_ids") or []) if x]
            weak_tags = [str(x) for x in (body.get("weak_tags") or []) if x]
            req_id = _builtin_completion_request_id(atype, body) if is_trial or body.get("request_id") else ""
            log_entry = self.store.append_unit_practice_log(
                cid,
                uid,
                request_id=req_id,
                practice_mode=pm,
                task_type=str(body.get("task_type") or ""),
                source=str(body.get("source") or "local"),
                score=score_val,
                assisted=assisted,
                novel=novel,
                skill_ids=skill_ids,
                weak_tags=weak_tags,
                material_ref=str(body.get("material_ref") or ""),
                duration_sec=int(body.get("duration_sec") or 0),
                done_ids=[str(x) for x in (body.get("done_ids") or []) if x],
            )
            ev_out = None
            if score_val is not None:
                ev_out = self.store.record_reusable_practice_evidence(
                    cid, uid, practice_mode=pm, skill_ids=skill_ids,
                    score=score_val, assisted=assisted, novel=novel,
                    context_tag=f"{uid}:{pm}:{log_entry['id']}",
                    evidence_id=f"ev_builtin_{req_id}" if req_id else "",
                )
            return {
                "ok": True,
                "log": log_entry,
                "evidence": ev_out,
                "metrics": self.store.stage0_trial_metrics(cid),
            }

        if atype == "practice_metrics":
            cid = str(body.get("course") or "music").strip()
            uid = str(body.get("unit_id") or "").strip() or None
            return {
                "ok": True,
                "metrics": self.store.stage0_trial_metrics(cid),
                "weak_tags": self.store.stage0_weak_tags(cid, unit_id=uid),
                "recent_logs": self.store.unit_practice_logs(cid, unit_id=uid, limit=12),
            }

        if atype == "music_practice_generate":
            raw_unit = str(body.get("unit_id") or "0.1").strip()
            if not unit_is_open("music", raw_unit):
                return {"ok": False, "error": "试用期仅开放 Stage 0。"}
            pm = str(body.get("practice_mode") or "similar").strip()
            task_type = str(body.get("task_type") or "auto").strip()
            force_ai = bool(body.get("force_ai", False))
            weak_tags = list(body.get("weak_tags") or self.store.stage0_weak_tags("music", unit_id=raw_unit))
            profile = self._ai_profile("generator") if force_ai else None
            if profile is None:
                sess = generate_music_practice_local(
                    raw_unit, practice_mode=pm, task_type=task_type, weak_tags=weak_tags,
                )
                if force_ai:
                    sess["fallback_note"] = "未配置出题模型，已使用程序化引擎生成新练习。"
                sess["trial_only"] = is_trial
                return {"ok": True, "status": "done", "session": sess}
            sess = generate_music_practice_with_ai(
                profile, raw_unit, practice_mode=pm, task_type=task_type,
                weak_tags=weak_tags, chat_fn=make_chat_fn(profile),
            )
            sess["trial_only"] = is_trial
            return {"ok": True, "status": "done", "session": sess}

        # ---- 音乐素养 ----

        if atype == "start_theory":
            raw_unit = str(body.get("unit_id") or "0.1")
            pm = str(body.get("practice_mode") or "similar")
            weak = [] if is_trial else self.store.due_weak_items("theory", limit=3)
            sess = generate_music_theory_session(raw_unit, weak_items=weak)
            sess["practice_mode"] = pm
            sess["trial_only"] = is_trial
            sess["origin_unit"] = raw_unit
            return {"ok": True, "session": sess}

        if atype == "reroll_theory_phase":
            raw_unit = str(body.get("unit_id") or "0.1")
            phase = str(body.get("phase") or "drills")
            weak = [] if is_trial else (self.store.due_weak_items("theory", limit=3) if phase == "drills" else [])
            sess = generate_music_theory_session(raw_unit, weak_items=weak)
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
            raw_unit = str(body.get("unit_id") or "0.1")
            unit_id = raw_unit
            results = body.get("results") or []
            req_id = _builtin_completion_request_id("finish_theory_session", body)
            graded = grade_theory_session(results, unit_id=unit_id)
            if is_trial or body.get("record") is False:
                graded["trial_only"] = True
                pm = str(body.get("practice_mode") or "similar")
                self.store.append_unit_practice_log(
                    "music", raw_unit, request_id=req_id, practice_mode=pm, task_type="theory_drill",
                    source="procedural", score=float(graded.get("score") or 0),
                    assisted=bool(body.get("assisted", False)), novel=True,
                    weak_tags=[str(w) for w in (graded.get("weaknesses") or [])[:6]],
                    duration_sec=int(body.get("duration_sec") or 0),
                )
                self.store.record_reusable_practice_evidence(
                    "music", raw_unit, practice_mode=pm,
                    score=float(graded.get("score") or 0),
                    assisted=bool(body.get("assisted", False)), novel=True,
                    evidence_id=f"ev_builtin_{req_id}",
                )
                return {"ok": True, "result": graded, "trial_only": True}
            prior = self.store.find_session_by_request_id("music", req_id)
            if prior is not None:
                return {"ok": True, "result": graded}
            for r in results:
                if isinstance(r, dict) and r.get("weak_item_id"):
                    self.store.mark_weak_item_reviewed(
                        str(r["weak_item_id"]), hit=bool(r.get("correct")), course="music",
                    )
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
                duration_sec=int(body.get("duration_sec") or 0),
                request_id=req_id,
            )
            # 正式完成的练习也要写入能力证据，否则音乐理论只进旧统计，
            # 学习报告里看不到。
            self.store.record_reusable_practice_evidence(
                "music", unit_id, practice_mode=str(body.get("practice_mode") or "similar"),
                score=float(graded.get("score") or 0),
                assisted=bool(body.get("assisted", False)), novel=True,
                evidence_id=f"ev_builtin_{req_id}",
            )
            return {"ok": True, "result": graded}

        if atype == "start_performance":
            raw_unit = str(body.get("unit_id") or "0.1")
            mode = str(body.get("mode") or "lesson")
            pm = str(body.get("practice_mode") or ("delayed_novel" if mode == "exam" else "similar"))
            force_ai = bool(body.get("force_ai", False))
            task_type = str(body.get("task_type") or "sight_reading")
            if is_trial and raw_unit.startswith("0.") and mode != "exam" and not raw_unit.endswith(".exam"):
                weak_tags = self.store.stage0_weak_tags("music", unit_id=raw_unit)
                profile = self._ai_profile("generator") if force_ai else None
                if profile is not None:
                    sess = generate_music_practice_with_ai(
                        profile, raw_unit, practice_mode=pm, task_type=task_type,
                        weak_tags=weak_tags, chat_fn=make_chat_fn(profile),
                    )
                else:
                    sess = generate_music_practice_local(
                        raw_unit, practice_mode=pm, task_type=task_type, weak_tags=weak_tags,
                    )
                    if force_ai:
                        sess["fallback_note"] = "未配置出题模型，已使用程序化引擎生成乐谱。"
                if not sess.get("exercises"):
                    sess["exercises"] = [generate_sight_reading(raw_unit)]
            elif mode == "exam" or raw_unit.endswith(".exam"):
                sess = generate_stage_exam(0 if is_trial else get_stage_for_unit(raw_unit))
            else:
                sess = generate_music_performance_session(raw_unit)
            sess["trial_only"] = is_trial
            sess["origin_unit"] = raw_unit
            sess["practice_mode"] = pm
            return {"ok": True, "session": sess}

        if atype == "new_sight_reading":
            raw_unit = str(body.get("unit_id") or "0.1")
            design_brief = body.get("design_brief") if isinstance(body.get("design_brief"), dict) else None
            return {"ok": True, "exercise": generate_sight_reading(raw_unit, design_brief=design_brief)}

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

        if atype == "ai_performance_review":
            from course.music_review import review_performance
            try:
                cfg = self._oit_ai_config()
                fallback = cfg.config_for(self.comm.persona_name()) if cfg and self.comm else None
                profile = cfg.task_profile("review", fallback=fallback) if cfg else self._ai_profile()
                if not profile:
                    return {"ok": False, "error": "请先配置评判模型。"}
                text = review_performance(profile, body.get("exercise") or {}, body.get("events") or [])
                return {"ok": True, "review": text}
            except Exception as exc:
                return {"ok": False, "error": str(exc) or "演奏评判失败，请重试。"}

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
                start_measure=max(1, int(ex.get("start_measure") or 1)),
            )
            return {"ok": True, "result": res}

        if atype == "finish_performance_session":
            unit_id = str(body.get("unit_id") or "0.1")
            mode = str(body.get("mode") or "lesson")
            takes = [t for t in (body.get("take_results") or []) if isinstance(t, dict)]
            req_id = _builtin_completion_request_id("finish_performance_session", body)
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

            if is_trial or body.get("record") is False:
                pm = str(body.get("practice_mode") or "similar")
                self.store.append_unit_practice_log(
                    "music", unit_id, request_id=req_id, practice_mode=pm, task_type="sight_reading",
                    source=str(body.get("source") or "procedural"), score=avg,
                    assisted=bool(body.get("assisted", False)), novel=True,
                    weak_tags=list(wks[:6]),
                    duration_sec=int(body.get("duration_sec") or 0),
                )
                self.store.record_reusable_practice_evidence(
                    "music", unit_id, practice_mode=pm,
                    score=avg, assisted=bool(body.get("assisted", False)), novel=True,
                    evidence_id=f"ev_builtin_{req_id}",
                )
                return {
                    "ok": True,
                    "trial_only": True,
                    "session": {
                        "track": "performance", "unit": unit_id, "score": avg, "grade": grade,
                        "hard_gate_failed": gates, "breakdown": bd, "highlights": hls, "weaknesses": wks,
                        "trial_only": True,
                    },
                }
            prior = self.store.find_session_by_request_id("music", req_id)
            if prior is not None:
                return {"ok": True, "session": prior}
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
                duration_sec=int(body.get("duration_sec") or 0),
                request_id=req_id,
            )
            self.store.record_reusable_practice_evidence(
                "music", unit_id, practice_mode=str(body.get("practice_mode") or "similar"),
                score=float(avg), assisted=bool(body.get("assisted", False)), novel=True,
                evidence_id=f"ev_builtin_{req_id}",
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
            if rep.pop("_duplicate_submission", False):
                return {"ok": True, "report": rep, "duplicate": True}
            send_err = self._dispatch_daily_inspection(rep, format_inspection_prompt(rep), course="music")
            return {"ok": True, "report": rep, "comm_error": send_err}

        # ---- 文学素养 ----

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
            return {"ok": self.store.select_book(str(body.get("book_id") or ""))}

        if atype == "lit_remove_book":
            return {"ok": self.store.remove_book(str(body.get("book_id") or ""))}

        if atype == "lit_set_preferred_genre":
            return {"ok": True, "preferred_genre": self.store.set_preferred_genre(str(body.get("genre") or "free"))}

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
            raw_unit = str(body.get("unit_id") or "0.1")
            mode = str(body.get("mode") or "lesson")
            pm = str(body.get("practice_mode") or ("delayed_novel" if mode == "exam" else "similar"))
            task_type = str(body.get("task_type") or "auto")
            custom_excerpt = str(body.get("custom_excerpt") or "").strip()
            force_ai = bool(body.get("force_ai", False))
            lit_snap = self.store.literature_snapshot()
            shelf = lit_snap.get("bookshelf") or []
            book_id = str(body.get("book_id") or lit_snap.get("active_book_id") or "")
            book = next((b for b in shelf if b.get("id") == book_id), None)
            if book is None and shelf:
                book = shelf[0]
            if book is None and lit_snap.get("preferred_genre"):
                book = {"title": "自选书目", "author": "", "genre": lit_snap["preferred_genre"], "current_chapter": ""}
            if force_ai and book is None and not custom_excerpt:
                import random
                genre = random.choice(["fiction", "essay", "nonfiction", "classic", "documentary"])
                book = {"title": "AI 生成精读短练", "author": "", "genre": genre, "current_chapter": ""}
            weak_tags = self.store.stage0_weak_tags("literature", unit_id=raw_unit) if is_trial else [
                str(w.get("prompt") or "") for w in self.store.due_weak_items("reading", limit=4, course="literature")
                if isinstance(w, dict) and w.get("prompt")
            ]
            avoid_families = [
                str(r.get("material_ref") or "")
                for r in self.store.unit_practice_logs("literature", unit_id=raw_unit, limit=15)
                if r.get("material_ref")
            ]
            local_sess = generate_literature_practice_local(
                raw_unit,
                practice_mode=pm,
                task_type=task_type,
                book=book,
                custom_excerpt=custom_excerpt,
                weak_tags=weak_tags,
                avoid_families=avoid_families,
                mode=mode,
            )
            local_sess["trial_only"] = is_trial
            local_sess["origin_unit"] = raw_unit
            local_sess["book"] = book
            profile = self._ai_profile("generator") if force_ai else None
            if profile is None:
                if force_ai:
                    local_sess["fallback_note"] = "未配置出题模型，已切换本地阅读拆解练习。"
                return {"ok": True, "status": "done", "session": local_sess}

            job_id = f"job_{uuid.uuid4().hex[:10]}"
            with self._lit_jobs_lock:
                self._lit_jobs[job_id] = {"status": "running", "kind": "session"}
                self._prune_jobs(self._lit_jobs)

            def _run_lit_gen():
                try:
                    gen_sess = generate_literature_practice_with_ai(
                        profile,
                        raw_unit,
                        practice_mode=pm,
                        task_type=task_type,
                        book=book,
                        custom_excerpt=custom_excerpt,
                        weak_tags=weak_tags,
                        avoid_families=avoid_families,
                        mode=mode,
                        chat_fn=make_chat_fn(profile),
                    )
                    gen_sess["trial_only"] = is_trial
                    gen_sess["origin_unit"] = raw_unit
                    gen_sess["book"] = book
                    with self._lit_jobs_lock:
                        self._lit_jobs[job_id] = {"status": "done", "kind": "session", "session": gen_sess}
                        self._prune_jobs(self._lit_jobs)
                    srv = self._web_server
                    if srv is not None and not self._destroyed:
                        srv.notify("lit_job", {"job_id": job_id, "status": "done", "kind": "session", "session": gen_sess})
                except Exception as exc:
                    fb = dict(local_sess)
                    fb["fallback_note"] = f"AI 生成新练习失败，已回退本地练习：{exc}"
                    with self._lit_jobs_lock:
                        self._lit_jobs[job_id] = {"status": "done", "kind": "session", "session": fb, "warning": str(exc)}
                        self._prune_jobs(self._lit_jobs)
                    srv = self._web_server
                    if srv is not None and not self._destroyed:
                        srv.notify("lit_job", {"job_id": job_id, "status": "done", "kind": "session", "session": fb, "warning": str(exc)})

            threading.Thread(target=_run_lit_gen, daemon=True, name="OIT-lit-gen").start()
            return {"ok": True, "status": "running", "job_id": job_id}

        if atype == "lit_submit_session":
            payload = dict(body.get("payload") or body)
            unit_id = str(payload.get("unit_id") or "0.1")
            mode = str(payload.get("mode") or "lesson")
            book = payload.get("book") or {}
            unit_meta = get_lit_unit_meta(unit_id)
            profile = self._ai_profile() if body.get("use_ai", True) else None
            req_id = _builtin_completion_request_id("lit_submit_session", body)

            def _commit_lit_result(graded: dict) -> dict | None:
                if is_trial or body.get("record") is False:
                    graded["trial_only"] = True
                    pm = str(payload.get("practice_mode") or "similar")
                    self.store.append_unit_practice_log(
                        "literature", unit_id, request_id=req_id, practice_mode=pm,
                        task_type=str(payload.get("task_type") or "close_reading"),
                        source=str(payload.get("source") or "local"),
                        score=float(graded.get("score") or 0),
                        assisted=bool(payload.get("assisted", False)),
                        novel=str(payload.get("source") or "local") != "redo",
                        skill_ids=list(payload.get("skill_ids") or []),
                        weak_tags=[str(w) for w in (graded.get("weaknesses") or [])[:6]],
                        material_ref=str(payload.get("material_family") or payload.get("chapter") or ""),
                        duration_sec=int(body.get("duration_sec") or payload.get("duration_sec") or 0),
                    )
                    self.store.record_reusable_practice_evidence(
                        "literature", unit_id, practice_mode=pm,
                        skill_ids=list(payload.get("skill_ids") or []),
                        score=float(graded.get("score") or 0),
                        assisted=bool(payload.get("assisted", False)),
                        novel=True,
                        evidence_id=f"ev_builtin_{req_id}",
                    )
                    return None
                prior = self.store.find_session_by_request_id("literature", req_id)
                if prior is not None:
                    return prior
                for wk in graded.get("weak_items") or []:
                    self.store.record_weak_item(
                        "reading", unit_id, wk.get("kind", "lit"), wk.get("prompt", ""), wk.get("target") or {},
                        course="literature",
                    )
                rev_cnt = max(0, int(payload.get("revision_count") or 0))
                init_score = payload.get("initial_score")
                prev_score = payload.get("prev_score")
                score_delta = round(float(graded["score"]) - float(prev_score), 1) if prev_score is not None else 0.0
                ses = self.store.record_session(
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
                    duration_sec=int(body.get("duration_sec") or payload.get("duration_sec") or 0),
                    course="literature",
                    request_id=req_id,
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
                self.store.record_reusable_practice_evidence(
                    "literature", unit_id, practice_mode=str(payload.get("practice_mode") or "similar"),
                    skill_ids=list(payload.get("skill_ids") or []),
                    score=float(graded.get("score") or 0),
                    assisted=bool(payload.get("assisted", False)), novel=True,
                    evidence_id=f"ev_builtin_{req_id}",
                )
                return ses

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
            if rep.pop("_duplicate_submission", False):
                return {"ok": True, "report": rep, "duplicate": True}
            prompt_text = format_literature_inspection_prompt(rep)
            ephemeral_ctx = str(rep.get("ephemeral_context") or "")
            send_err = self._dispatch_daily_inspection(
                rep, prompt_text, course="literature", ephemeral_ctx=ephemeral_ctx,
            )
            return {"ok": True, "report": rep, "comm_error": send_err}

        # ---- 英语素养 ----

        if atype in ("eng_voices", "eng_voice_save"):
            from course.english_player import player_preferences
            from course.english_tts import english_voice_options
            data_dir = str(getattr(self, "data_dir", "") or "")
            try:
                if atype == "eng_voice_save":
                    player_preferences(data_dir, body)
                    return {"ok": True}
                prefs = player_preferences(data_dir)
                lang = body.get("lang") or prefs.get("lang") or "en-US"
                return {"ok": True, "prefs": prefs, "lang": lang,
                        **english_voice_options(lang=lang, data_dir=data_dir)}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        if atype == "eng_speak":
            from course.english_tts import synthesize_english_audio
            text = str(body.get("text") or "").strip()
            if len(text) > 1000:
                return {"ok": False, "error": "单次朗读超过 1000 字符，请分句播放"}
            lang = str(body.get("lang") or "en-US")
            rate = float(body.get("rate") or 1.0)
            engine = body.get("engine")
            if not text:
                return {"ok": False, "error": "empty text"}
            try:
                data_dir = str(getattr(self, "data_dir", "") or "")
                audio_bytes, mime, used_engine = synthesize_english_audio(
                    text,
                    lang=lang,
                    rate=rate,
                    engine=str(engine) if engine else None,
                    data_dir=data_dir,
                    voice=str(body.get("voice") or ""),
                    slot=max(0, int(body.get("slot") or 0)),
                )
                return {
                    "ok": True,
                    "audio_b64": base64.b64encode(audio_bytes).decode("ascii"),
                    "mime": mime,
                    "engine": used_engine,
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
            raw_unit = str(body.get("unit_id") or "0.1")
            mode = str(body.get("mode") or "lesson")
            pm = str(body.get("practice_mode") or ("delayed_novel" if mode == "exam" else "similar"))
            task_type = str(body.get("task_type") or "auto")
            force_ai = bool(body.get("force_ai", False))
            weak_tags = self.store.stage0_weak_tags("english", unit_id=raw_unit) if is_trial else [
                str(w.get("prompt") or "") for w in self.store.due_weak_items("drill", limit=4, course="english")
                if isinstance(w, dict) and w.get("prompt")
            ]
            seen_ids = [str(x) for x in (body.get("seen_ids") or []) if x]
            unit_done = self.store.unit_done_practice_ids("english", raw_unit)
            done_ids = list(dict.fromkeys(unit_done + seen_ids)) if is_trial else list(
                dict.fromkeys(list(self.store.get_english_done_ids("drill")) + unit_done + seen_ids)
            )
            local_sess = generate_english_practice_local(
                raw_unit,
                practice_mode=pm,
                task_type=task_type,
                weak_tags=weak_tags,
                avoid_ids=done_ids,
                mode=mode,
            )
            local_sess["trial_only"] = is_trial
            local_sess["origin_unit"] = raw_unit
            profile = self._ai_profile("generator") if force_ai else None
            if profile is None:
                if force_ai:
                    local_sess["fallback_note"] = "未配置出题模型，已从本地题库重新抽题。"
                return {"ok": True, "status": "done", "session": local_sess}

            snap = self.store.english_snapshot()
            recent_wks: list[str] = list(weak_tags)
            for s in (snap.get("recent_sessions") or [])[:8]:
                for w in (s.get("weaknesses") or []):
                    sw = str(w or "").strip()
                    if sw and sw not in recent_wks:
                        recent_wks.append(sw)
            exprs = list(snap.get("expression_bank") or [])[:5]

            job_id = f"job_{uuid.uuid4().hex[:10]}"
            with self._eng_jobs_lock:
                self._eng_jobs[job_id] = {"status": "running", "kind": "drill"}
                self._prune_jobs(self._eng_jobs)

            def _run_eng_drill_gen():
                try:
                    sess = generate_english_practice_with_ai(
                        profile,
                        raw_unit,
                        practice_mode=pm,
                        task_type=task_type,
                        weak_tags=recent_wks,
                        avoid_ids=done_ids,
                        due_expressions=exprs,
                        mode=mode,
                        chat_fn=make_chat_fn(profile),
                    )
                    sess["trial_only"] = is_trial
                    sess["origin_unit"] = raw_unit
                    with self._eng_jobs_lock:
                        self._eng_jobs[job_id] = {"status": "done", "kind": "drill", "session": sess}
                        self._prune_jobs(self._eng_jobs)
                    srv = self._web_server
                    if srv is not None and not self._destroyed:
                        srv.notify("eng_job", {"job_id": job_id, "status": "done", "kind": "drill", "session": sess})
                except Exception as exc:
                    with self._eng_jobs_lock:
                        self._eng_jobs[job_id] = {"status": "done", "kind": "drill", "session": local_sess, "warning": str(exc)}
                        self._prune_jobs(self._eng_jobs)
                    srv = self._web_server
                    if srv is not None and not self._destroyed:
                        srv.notify("eng_job", {"job_id": job_id, "status": "done", "kind": "drill", "session": local_sess, "warning": str(exc)})

            threading.Thread(target=_run_eng_drill_gen, daemon=True, name="OIT-eng-drill-gen").start()
            return {"ok": True, "status": "running", "job_id": job_id}

        if atype == "eng_submit_drill":
            session_obj = dict(body.get("session") or {})
            answers = dict(body.get("answers") or {})
            req_id = _builtin_completion_request_id("eng_submit_drill", body)
            unit_id = str(session_obj.get("unit") or body.get("unit_id") or "0.1")
            mode = str(session_obj.get("mode") or body.get("mode") or "lesson")
            do_record = (not is_trial) and bool(body.get("record", True))
            prior = self.store.find_session_by_request_id("english", req_id) if do_record else None
            qids = [
                qid
                for q in (session_obj.get("questions") or [])
                if isinstance(q, dict)
                for qid in (str(q.get("id") or "").strip(),)
                if qid and answers.get(qid) is not None and str(answers.get(qid)).strip() != ""
            ]
            if do_record and prior is None and qids:
                self.store.mark_english_items_done("drill", qids)
            res = grade_english_drill_session(session_obj, answers)
            if prior is not None:
                return {"ok": True, "result": res, "session": prior}
            if not do_record:
                res["trial_only"] = is_trial
                origin_u = str(session_obj.get("origin_unit") or unit_id)
                pm = str(session_obj.get("practice_mode") or "similar")
                self.store.append_unit_practice_log(
                    "english", origin_u, request_id=req_id, practice_mode=pm,
                    task_type=str(session_obj.get("task_type") or "drill"),
                    source=str(session_obj.get("source") or "local"),
                    score=float(res.get("score") or 0),
                    assisted=bool(body.get("assisted", False)),
                    novel=str(session_obj.get("source") or "local") == "ai" or pm != "redo",
                    skill_ids=list(session_obj.get("skill_ids") or []),
                    weak_tags=[str(w) for w in (res.get("weaknesses") or [])[:6]],
                    duration_sec=int(body.get("duration_sec") or 0),
                    done_ids=qids,
                )
                self.store.record_reusable_practice_evidence(
                    "english", origin_u, practice_mode=pm,
                    skill_ids=list(session_obj.get("skill_ids") or []),
                    score=float(res.get("score") or 0),
                    assisted=bool(body.get("assisted", False)),
                    novel=True,
                    evidence_id=f"ev_builtin_{req_id}",
                )
                return {"ok": True, "result": res, "session": None, "trial_only": is_trial}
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
                request_id=req_id,
            )
            self.store.record_reusable_practice_evidence(
                "english", str(session_obj.get("origin_unit") or unit_id),
                practice_mode=str(session_obj.get("practice_mode") or "similar"),
                skill_ids=list(session_obj.get("skill_ids") or []),
                score=float(res.get("score") or 0),
                assisted=bool(body.get("assisted", False)), novel=True,
                evidence_id=f"ev_builtin_{req_id}",
            )
            return {"ok": True, "result": res, "session": ses}

        if atype == "eng_start_writing":
            raw_unit = str(body.get("unit_id") or "0.1")
            mode = str(body.get("mode") or "lesson")
            pm = str(body.get("practice_mode") or ("delayed_novel" if mode == "exam" else "similar"))
            force_ai = bool(body.get("force_ai", False))
            due_exprs = [] if is_trial else self.store.due_expressions(limit=3)
            seen_ids = [str(x) for x in (body.get("seen_ids") or []) if x]
            unit_done = self.store.unit_done_practice_ids("english", raw_unit)
            done_ids = list(dict.fromkeys(unit_done + seen_ids)) if is_trial else list(
                dict.fromkeys(list(self.store.get_english_done_ids("writing")) + unit_done + seen_ids)
            )
            weak_tags = self.store.stage0_weak_tags("english", unit_id=raw_unit)
            local_sess = generate_english_practice_local(
                raw_unit,
                practice_mode=pm,
                task_type="writing",
                weak_tags=weak_tags,
                avoid_ids=done_ids,
                due_expressions=due_exprs,
                mode=mode,
            )
            local_sess["trial_only"] = is_trial
            local_sess["origin_unit"] = raw_unit
            profile = self._ai_profile("generator") if force_ai else None
            if profile is None:
                if force_ai:
                    local_sess["fallback_note"] = "未配置出题模型，已切换本地写作题。"
                return {"ok": True, "status": "done", "session": local_sess}

            snap = self.store.english_snapshot()
            recent_wks: list[str] = list(weak_tags)
            for s in (snap.get("recent_sessions") or [])[:12]:
                for w in (s.get("weaknesses") or []):
                    sw = str(w or "").strip()
                    if sw and sw not in recent_wks:
                        recent_wks.append(sw)

            job_id = f"job_{uuid.uuid4().hex[:10]}"
            with self._eng_jobs_lock:
                self._eng_jobs[job_id] = {"status": "running", "kind": "writing"}
                self._prune_jobs(self._eng_jobs)

            def _run_eng_writing_gen():
                try:
                    sess = generate_english_practice_with_ai(
                        profile,
                        raw_unit,
                        practice_mode=pm,
                        task_type="writing",
                        weak_tags=recent_wks,
                        avoid_ids=done_ids,
                        due_expressions=due_exprs,
                        mode=mode,
                        chat_fn=make_chat_fn(profile),
                    )
                    sess["trial_only"] = is_trial
                    sess["origin_unit"] = raw_unit
                    with self._eng_jobs_lock:
                        self._eng_jobs[job_id] = {"status": "done", "kind": "writing", "session": sess}
                        self._prune_jobs(self._eng_jobs)
                    srv = self._web_server
                    if srv is not None and not self._destroyed:
                        srv.notify("eng_job", {"job_id": job_id, "status": "done", "kind": "writing", "session": sess})
                except Exception as exc:
                    with self._eng_jobs_lock:
                        self._eng_jobs[job_id] = {"status": "done", "kind": "writing", "session": local_sess, "warning": str(exc)}
                        self._prune_jobs(self._eng_jobs)
                    srv = self._web_server
                    if srv is not None and not self._destroyed:
                        srv.notify("eng_job", {"job_id": job_id, "status": "done", "kind": "writing", "session": local_sess, "warning": str(exc)})

            threading.Thread(target=_run_eng_writing_gen, daemon=True, name="OIT-eng-write-gen").start()
            return {"ok": True, "status": "running", "job_id": job_id}

        if atype == "eng_submit_writing":
            payload = dict(body.get("payload") or body)
            unit_id = str(payload.get("unit") or payload.get("unit_id") or "0.1")
            payload["unit"] = unit_id
            mode = str(payload.get("mode") or "lesson")
            task = payload.get("task") or {}
            unit_meta = get_eng_unit_meta(unit_id)
            profile = self._ai_profile() if body.get("use_ai", True) else None
            req_id = _builtin_completion_request_id("eng_submit_writing", body)

            def _commit_eng_result(graded: dict) -> dict | None:
                if is_trial or body.get("record") is False:
                    graded["trial_only"] = True
                    pm = str(payload.get("practice_mode") or "similar")
                    tid = str(task.get("task_id") or payload.get("task_id") or "").strip()
                    self.store.append_unit_practice_log(
                        "english", unit_id, request_id=req_id, practice_mode=pm, task_type="writing",
                        source=str(payload.get("source") or "local"),
                        score=float(graded.get("score") or 0),
                        assisted=bool(payload.get("assisted", False)),
                        novel=str(payload.get("source") or "local") == "ai" or pm != "redo",
                        skill_ids=list(payload.get("skill_ids") or []),
                        weak_tags=[str(w) for w in (graded.get("weaknesses") or [])[:6]],
                        material_ref=str(task.get("title") or ""),
                        duration_sec=int(body.get("duration_sec") or 0),
                        done_ids=[tid] if tid else [],
                    )
                    self.store.record_reusable_practice_evidence(
                        "english", unit_id, practice_mode=pm,
                        skill_ids=list(payload.get("skill_ids") or []),
                        score=float(graded.get("score") or 0),
                        assisted=bool(payload.get("assisted", False)),
                        novel=True,
                        evidence_id=f"ev_builtin_{req_id}",
                    )
                    return None
                prior = self.store.find_session_by_request_id("english", req_id)
                if prior is not None:
                    return prior
                draft_lower = str(payload.get("draft") or "").lower()
                srs_list = [it for it in (payload.get("srs_review_expressions") or []) if isinstance(it, dict) and it.get("id")]
                hit_ids = [str(it["id"]) for it in srs_list if _phrase_in_draft(str(it.get("phrase") or ""), draft_lower)]
                miss_ids = [str(it["id"]) for it in srs_list if str(it["id"]) not in set(hit_ids)]
                if hit_ids:
                    self.store.mark_expression_reviewed(hit_ids, hit=True)
                if miss_ids:
                    self.store.mark_expression_reviewed(miss_ids, hit=False)
                rev_cnt = max(0, int(payload.get("revision_count") or 0))
                init_score = payload.get("initial_score")
                prev_score = payload.get("prev_score")
                score_delta = round(float(graded["score"]) - float(prev_score), 1) if prev_score is not None else 0.0
                tid = str(task.get("task_id") or payload.get("task_id") or "").strip()
                if tid and str(payload.get("draft") or "").strip():
                    self.store.mark_english_items_done("writing", [tid])
                ses = self.store.record_session(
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
                    request_id=req_id,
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
                self.store.record_reusable_practice_evidence(
                    "english", unit_id, practice_mode=str(payload.get("practice_mode") or "similar"),
                    skill_ids=list(payload.get("skill_ids") or []),
                    score=float(graded.get("score") or 0),
                    assisted=bool(payload.get("assisted", False)), novel=True,
                    evidence_id=f"ev_builtin_{req_id}",
                )
                return ses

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
            return {"ok": self.store.remove_expression(str(body.get("id") or ""))}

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
            is_dup = bool(rep.pop("_duplicate_submission", False))
            if is_dup and str(rep.get("inspection_reply") or "").strip():
                return {"ok": True, "report": rep, "duplicate": True}
            if is_dup:
                fresh = self.store.build_daily_report(day=rep.get("date"), course="english")
                ephemeral_ctx = str((fresh or {}).get("ephemeral_context") or "")
            else:
                ephemeral_ctx = str(rep.get("ephemeral_context") or "")
            prompt_text = format_english_inspection_prompt(rep)
            send_err = self._dispatch_daily_inspection(
                rep, prompt_text, course="english", ephemeral_ctx=ephemeral_ctx,
            )
            return {"ok": True, "report": rep, "comm_error": send_err, **({"retried": True} if is_dup else {})}

        return None
