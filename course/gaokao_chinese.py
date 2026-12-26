# -*- coding: utf-8 -*-
"""高考语文原生课程模块：C01–C06 教研模块 + 课内文言文精读（可点击简易注释）+ 练题与过程评估。"""

from __future__ import annotations

import copy
import time
import uuid
from datetime import datetime
from typing import Any

from i18n import tr

from ai_assist.quality import practice_profile
from .course_ai import call_model_text
from . import classical_reading as reading
from .gaokao_rubric import (
    EXERCISE_JSON_RULE, EXERCISE_JSON_RULE_NO_SOLUTION, GENERATOR_SKIP_SOLUTION_HINT,
    exercise_answer, question_metadata,
    extract_json_object, format_axis_rubric,
    clean_question_prompt, question_text,
    norm_objective_answer, parse_eval_verdict,
    planned_coverage, practice_hint, record_practice_result, remember_exercise, restore_practice_state,
    module_targets, pick_next_basic_item, update_module_targets,
)
from .competency_framework import extract_competency_evidence
from .gaokao_base import GaokaoSingleSubjectStore, guard_submission


# 依据《普通高中语文课程标准（2017年版2020/2025年修订）》与新高考语文教考衔接命题趋势
GAOKAO_CHINESE_MODULES: tuple[dict[str, Any], ...] = (
    {
        "id": "C01",
        "name": "信息类文本阅读",
        "scope": "非连续性多文本整合、概念界定、论证结构分析、信息筛选与微项目情境任务",
        "prerequisites": [],
        "teaching_focus": "多文本间互补/递进/辩驳关系建构；警惕偷换概念、强加因果、以偏概全、无中生有；按真实任务身份组织答案",
    },
    {
        "id": "C02",
        "name": "文学类文本阅读",
        "scope": "小说/散文叙事视角、人物心理与留白、意象与结构张力、双文本互证与审美鉴赏",
        "prerequisites": ["C01"],
        "teaching_focus": "反对套话模板（如泛泛而谈“生动形象”），要求紧扣具体文本语境分析叙事效果与双文本对照",
    },
    {
        "id": "C03",
        "name": "文言文阅读与教考衔接",
        "scope": "课内20篇必背文言文迁移、实词虚词推断、断句、文化常识、信息归因与直译",
        "prerequisites": [],
        "teaching_focus": "以课内实词虚词和特殊句式（判断/被动/倒装/省略）为锚点迁移课外；翻译抓“留删补换调”与动词三态",
    },
    {
        "id": "C04",
        "name": "古代诗歌鉴赏",
        "scope": "意象意境、抒情方式与表现手法、炼字炼句、典故情感脉络与双诗比较阅读",
        "prerequisites": ["C03"],
        "teaching_focus": "由景入情、知人论世；关注题目/注释/诗眼线索；避免贴标签式答手法，落回具体情感与语境效果",
    },
    {
        "id": "C05",
        "name": "语言文字运用",
        "scope": "语境成语与词语辨析、病句修改、情境补写、标点与修辞交际效果、图文转化",
        "prerequisites": ["C01"],
        "teaching_focus": "结合上下文逻辑与交际目的分析语言表达效果，强化语篇衔接与精准压缩/仿写",
    },
    {
        "id": "C06",
        "name": "思辨写作与任务驱动",
        "scope": "审题立意、核心概念界定、二元/多元辩证关系、分论点推进、去模板化说理",
        "prerequisites": ["C01", "C02"],
        "teaching_focus": "核心概念先界定再展开；防套作与假大空排比；在具体情境与反面观照中推进思辨层次",
    },
)

CHINESE_MODULE_MAP = {m["id"]: m for m in GAOKAO_CHINESE_MODULES}


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _extract_json(text: str) -> dict | None:
    return extract_json_object(text)


class GaokaoChineseStore(GaokaoSingleSubjectStore):
    """高考语文持久化存储：C01–C06 索引、课内文言文精读选中态、双轴练题与过程评估。"""

    course_id = "chinese"
    legacy_filename = "gaokao_chinese_state.json"
    modules_tuple = GAOKAO_CHINESE_MODULES
    default_module_id = "C03"
    subject_label = "高考语文"

    @staticmethod
    def _default_state() -> dict[str, Any]:
        return {
            "version": 1,
            "selected_module": "C03",
            "classical": {},
            "difficulty_target": 25,
            "novelty_target": 20,
            "module_targets": {},
            "basic_mode": False,
            "basic_coverage": {},
            "indexes": {},
            "lesson_progress": {},
            "exercises": {},
            "history": [],
            "wrong_book": [],
        }

    def _normalize_state(self, raw: dict[str, Any]) -> dict[str, Any]:
        st = self._default_state()
        if not isinstance(raw, dict):
            return st
        sel = str(raw.get("selected_module") or "C03")
        st["selected_module"] = sel if sel in CHINESE_MODULE_MAP else "C03"
        st["classical"] = reading.normalize(raw.get("classical"))
        st["difficulty_target"] = max(0, min(100, int(raw.get("difficulty_target", 25))))
        st["novelty_target"] = max(0, min(100, int(raw.get("novelty_target", 20))))
        if isinstance(raw.get("module_targets"), dict):
            st["module_targets"] = copy.deepcopy(raw["module_targets"])
        st["basic_mode"] = bool(raw.get("basic_mode", False))
        if isinstance(raw.get("basic_coverage"), dict):
            st["basic_coverage"] = dict(raw.get("basic_coverage"))
        if isinstance(raw.get("indexes"), dict):
            st["indexes"] = copy.deepcopy(raw["indexes"])
        if isinstance(raw.get("exercises"), dict):
            st["exercises"] = copy.deepcopy(raw["exercises"])
        restore_practice_state(st, raw)
        if isinstance(raw.get("history"), list):
            st["history"] = copy.deepcopy(raw["history"][-200:])
        self._normalize_wrong_book(st, raw)
        self._normalize_lesson_progress(st, raw)
        return st

    def set_module(self, module_id: str) -> dict[str, Any]:
        mid = str(module_id or "").strip().upper()
        if mid not in CHINESE_MODULE_MAP:
            raise ValueError(f"无效的高考语文模块编号：{mid or '(空)'}")
        with self._lock:
            from .course_sync import touch_setting_mt
            self._state["selected_module"] = mid
            touch_setting_mt(self._state, "selected_module")
            self._save()
        return self.snapshot()

    def _save_reading(self, previous: dict, items: list, selected: str) -> dict:
        # 查找期间不持有课程锁；若期间换过篇单或收到同步，不让迟到的响应覆盖新进度。
        with self._lock:
            if self._state["classical"] is not previous:
                raise RuntimeError("篇单已更新，请重新选择。")
            stamp = max(previous.get("updated_ms", 0) + 1, time.time_ns() // 1_000_000)
            self._state["classical"] = {"updated_ms": stamp, "items": items, "selected": selected}
            self._save()
            return self.snapshot()

    def generate_classical_list(self, *, profile: dict | None = None) -> dict:
        with self._lock:
            previous = self._state["classical"]
        items = reading.generate_list(profile, previous.get("items", []))
        selected = previous.get("selected", "")
        if not any(row["id"] == selected for row in items):
            selected = ""
        return self._save_reading(previous, items, selected)

    def set_classical(self, text_id: str, *, profile: dict | None = None, reload: bool = False) -> dict:
        with self._lock:
            previous = self._state["classical"]
            items = list(previous.get("items", []))
            index = next((i for i, row in enumerate(items) if row["id"] == text_id), None)
            if index is None:
                raise ValueError("篇单已更新，请重新选择。")
            if not reload and previous.get("selected") == text_id:
                return self.snapshot()
        if reload or not items[index].get("paragraphs"):
            items[index] = reading.find_article(profile, items[index])
        return self._save_reading(previous, items, text_id)

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            sel = self._state["selected_module"]
            book = self._state["classical"]
            items = book.get("items", [])
            cls = book.get("selected", "")
            hist = self._state["history"]
            mod_hist = [h for h in hist if h.get("module_id") == sel]
            correct_cnt = sum(1 for h in mod_hist if h.get("is_correct") is True and not h.get("disputed"))
            total_cnt = sum(1 for h in mod_hist if not h.get("disputed"))
            cur_idx = self._state["indexes"].get(sel)
            if cur_idx is None:
                cur_idx = {"module_id": sel, "version": "", "source": "none", "entries": []}
            cur_d, cur_n = module_targets(self._state, sel)
            wb_cnt, wb_due, wb_list = self._wrong_book_stats()
            return {
                "selected_module": sel,
                "selected_classical": cls,
                "difficulty_target": cur_d,
                "novelty_target": cur_n,
                "module_targets": copy.deepcopy(self._state.get("module_targets") or {}),
                "basic_mode": bool(self._state.get("basic_mode", False)),
                "basic_coverage": dict(self._state.get("basic_coverage") or {}),
                "modules": [
                    {"id": m["id"], "name": m["name"], "scope": m["scope"], "prerequisites": m["prerequisites"]}
                    for m in GAOKAO_CHINESE_MODULES
                ],
                "classical_list": [
                    {**reading.metadata(row), "loaded": bool(row.get("paragraphs"))} for row in items
                ],
                "current_classical": next((copy.deepcopy(row) for row in items if row["id"] == cls), None),
                "current_index": copy.deepcopy(cur_idx),
                "course_track": self._course_track_unlocked(sel),
                "current_exercise": copy.deepcopy(self._state["exercises"].get(sel)),
                "exercise_queue": copy.deepcopy(self._pending_queue(sel)),
                "stats": {
                    "module_attempts": total_cnt,
                    "module_correct": correct_cnt,
                    "total_attempts": sum(1 for h in hist if isinstance(h, dict) and not h.get("disputed")),
                    "wrong_book_count": wb_cnt,
                    "wrong_book_due": wb_due,
                },
                "wrong_book": wb_list,
            }

    def generate_index(self, module_id: str, *, profile: dict | None = None) -> dict[str, Any]:
        mid = module_id if module_id in CHINESE_MODULE_MAP else "C03"
        mod = CHINESE_MODULE_MAP[mid]
        if not profile:
            raise RuntimeError("未检测到可用的出题模型配置，请先在「模型与上下文」中配置出题模型。")
        sys_p = (
            "你是资深新高考语文教研员。请依据《普通高中语文课程标准（2017年版2020/2025年修订）》与新高考素养立意导向"
            "（情境任务、教考衔接、反机械答题模板、多文本整合与思辨），按「由浅入深、前后衔接的连续课时」顺序为指定模块输出 JSON："
            f'{{"entries":[{{"id":"{mid}-K-01","module_id":"{mid}","kind":"knowledge","name":"...","goal":"本节学习目标(15-30字)","pitfall":"常见审题/答题误区","prerequisites":[]}}]}}。'
            "要求：按教学推进顺序排列共 6–8 节（至少 3 条 knowledge 和 3 条 technique），聚焦真实语境分析与思维路径，不堆砌万能套话模板。"
        )
        usr_p = f"模块：{mid} {mod['name']}\n范围：{mod['scope']}\n教研焦点：{mod.get('teaching_focus', '')}"
        raw = call_model_text(profile, sys_p, [{"role": "user", "content": usr_p}], json_output=True)
        obj = _extract_json(raw)
        entries: list[dict[str, Any]] = []
        if obj and isinstance(obj.get("entries"), list):
            for i, e in enumerate(obj["entries"][:16], 1):
                if isinstance(e, dict) and str(e.get("name") or "").strip():
                    k = "technique" if e.get("kind") == "technique" else "knowledge"
                    entries.append({
                        "id": str(e.get("id") or f"{mid}-{'T' if k == 'technique' else 'K'}-{i:02d}"),
                        "module_id": mid,
                        "kind": k,
                        "name": str(e["name"]).strip()[:160],
                        "goal": str(e.get("goal") or "").strip()[:160],
                        "pitfall": str(e.get("pitfall") or "").strip()[:240],
                        "prerequisites": list(e.get("prerequisites") or []),
                    })
        if not entries:
            raise RuntimeError("模型返回内容无法解析为合法的语文索引 JSON，请重试。")

        idx_obj = {"module_id": mid, "version": _now_iso(), "source": "ai", "entries": entries}
        with self._lock:
            old_idx = self._state.get("indexes", {}).get(mid) or {}
            self._reset_progress_for_changed_lessons_unlocked(mid, old_idx.get("entries") or [], entries)
            self._state["indexes"][mid] = idx_obj
            self._save()
        return copy.deepcopy(idx_obj)

    def generate_exercise(self, module_id: str, *, profile: dict | None = None, image_gen_profile: dict | None = None, difficulty: int | None = None, novelty: int | None = None, keep_current: bool = False, question_prompt: str = "", competency_prompt: str = "", learner_context: str = "", generate_solution: bool = True) -> dict[str, Any]:
        question_prompt = clean_question_prompt(question_prompt)
        mid = module_id if module_id in CHINESE_MODULE_MAP else "C03"
        if not profile:
            raise RuntimeError("未检测到可用的出题模型配置，请先在「模型与上下文」中配置出题模型。")
        with self._lock:
            basic_mode = bool(self._state.get("basic_mode", False))
            mod_d, mod_n = module_targets(self._state, mid)
            base_diff = int(difficulty) if difficulty is not None else mod_d
            base_nov = int(novelty) if novelty is not None else mod_n
            diff = min(35, max(0, min(100, base_diff))) if basic_mode else max(0, min(100, base_diff))
            nov = min(25, max(0, min(100, base_nov))) if basic_mode else max(0, min(100, base_nov))
            idx_entries = list((self._state.get("indexes") or {}).get(mid, {}).get("entries") or [])
            cov = planned_coverage(self._state, mid)
            dedup_hint = practice_hint(self._state, mid, question_prompt)
        pref_ids = self.completed_lesson_item_ids(mid) if basic_mode else None
        basic_target_id, basic_target_text, cov_done, cov_total = (
            pick_next_basic_item(idx_entries, cov, preferred_ids=pref_ids) if basic_mode else ("", "", 0, 0)
        )

        mod = CHINESE_MODULE_MAP[mid]
        json_rule = EXERCISE_JSON_RULE if generate_solution else EXERCISE_JSON_RULE_NO_SOLUTION
        sys_p = (
            "你是新高考语文命题专家，坚持“无情境不成题、教考衔接、反模板化”。"
            "请严格输出 JSON："
            + (
                '{"stem":"题干（含简短文本材料与明确设问）","answer":"简明核心答案要点","solution":"分点解析（说明文本依据与答题思维路径）"}。'
                if generate_solution else
                '{"stem":"题干（含简短文本材料与明确设问）","answer":"简明核心答案要点"}。'
            )
            + ("" if generate_solution else GENERATOR_SKIP_SOLUTION_HINT)
        )
        usr_p = (
            f"模块：{mid} {mod['name']}（{mod['scope']}）\n"
            f"教研焦点：{mod.get('teaching_focus', '')}\n"
            f"{format_axis_rubric(diff, nov, basic_mode=basic_mode)}"
            + (f"\n【基础模式定向轮转（已覆盖 {cov_done}/{cov_total}）】本题优先考查以下尚未练熟的基础知识/技巧：{basic_target_text}" if basic_target_text else "")
            + dedup_hint
        )
        from .diagram_renderer import render_diagram
        from .question_images import materialize_question_image, question_image_prompt_instruction
        img_note = question_image_prompt_instruction(bool(image_gen_profile), has_diagram_tools=False)
        if img_note:
            usr_p += "\n\n" + img_note
        user_data_ctx = self._compose_generation_learner_context(mid, learner_context)
        if user_data_ctx:
            usr_p += user_data_ctx
        if competency_prompt:
            usr_p += "\n\n" + str(competency_prompt).strip()
        usr_p += "\n\n" + json_rule
        raw = call_model_text(practice_profile(profile, diff, nov, prompt=question_prompt), sys_p, [{"role": "user", "content": usr_p}], json_output=True)
        obj = _extract_json(raw)
        answer = exercise_answer(obj)
        try:
            qmeta = question_metadata(obj)
        except ValueError as exc:
            raise RuntimeError(f"模型返回题型属性无效：{exc}") from exc
        if not (obj and str(obj.get("stem") or "").strip() and answer and (generate_solution is False or str(obj.get("solution") or "").strip())):
            raise RuntimeError("模型返回内容无法解析为合法语文题目 JSON，请重试。")
        diagram_svg = render_diagram(obj.get("diagram_spec"), str(obj.get("diagram_svg") or ""))
        q_refs, q_fallback = materialize_question_image(
            obj,
            diagram_svg=diagram_svg,
            image_gen_profile=image_gen_profile,
            media_store=getattr(self, "_media_store", None),
            subject=self.course_id,
        )
        ex = {
            "id": f"cex_{uuid.uuid4().hex[:10]}",
            "module_id": mid,
            "difficulty": diff,
            "novelty": nov,
            "verified": False,
            "source": "ai",
            **qmeta,
            "stem": str(obj["stem"]).strip(),
            "diagram_svg": diagram_svg,
            "expected_answer": answer,
            "solution": str(obj.get("solution") or "").strip() if generate_solution else "",
            "created_at": _now_iso(),
            "submitted": False,
            "user_answer": "",
            "user_process": "",
            "is_correct": None,
            "process_feedback": "",
            "disputed": False,
            "teacher_confirmed": False,
            "basic_mode": basic_mode,
            "basic_target_id": basic_target_id,
            "question_prompt": question_prompt,
        }
        if q_refs:
            ex["question_image_refs"] = q_refs
        elif q_fallback:
            ex["question_images"] = q_fallback
        if isinstance(obj.get("assessment_plan"), list):
            ex["assessment_plan"] = copy.deepcopy(obj["assessment_plan"])

        with self._lock:
            cur_existing = (self._state.get("exercises") or {}).get(mid)
            if keep_current and isinstance(cur_existing, dict) and cur_existing.get("stem"):
                self._state.setdefault("exercise_queue", {}).setdefault(mid, []).append(ex)
            else:
                self._state["exercises"][mid] = ex
            remember_exercise(self._state, ex)
            self._save()
        return copy.deepcopy(ex)

    @guard_submission
    def submit_exercise(
        self,
        module_id: str,
        *,
        answer: str = "",
        process: str = "",
        exercise_id: str = "",
        evaluator_profile: dict | None = None,
        grading_competency_prompt: str = "",
        image_data_url: str | list[str] | None = None,
        image_data_urls: list[str] | tuple[str, ...] | None = None,
        image_meta: list[dict[str, Any]] | dict[str, Any] | None = None,
        image_refs: list[dict[str, Any]] | None = None,
        confirmed_transcription: str = "",
        secondary_profiles: tuple[dict[str, Any], ...] | list[dict[str, Any]] = (),
        arbiter_profile: dict[str, Any] | None = None,
        is_retry: bool = False,
        prev_image_data_url: str | list[str] | None = None,
        prev_image_ref: dict[str, Any] | str | None = None,
        enhance: bool = False,
        prefer: str = "",
        upload_ms: int = 0,
    ) -> dict[str, Any]:
        mid = module_id if module_id in CHINESE_MODULE_MAP else "C03"
        with self._lock:
            ex = self._state["exercises"].get(mid)
            if not ex:
                raise ValueError("当前模块没有进行中的题目，请先生成一道题。")
            if exercise_id and ex.get("id") != exercise_id:
                raise ValueError(tr("当前题目已切换，请重新作答。"))
            ex = copy.deepcopy(ex)

        ans_clean = str(answer or "").strip()
        g_proto = str((evaluator_profile or {}).get("protocol") or "openai").strip().lower() or "openai"
        g_model = str((evaluator_profile or {}).get("model") or "")
        img_pack = self._prepare_submission_inputs(
            image_data_url=image_data_url, image_data_urls=image_data_urls, image_meta=image_meta,
            image_refs=image_refs, prev_image_data_url=prev_image_data_url,
            prev_image_ref=prev_image_ref, enhance=enhance, prefer=prefer,
            protocol=g_proto, model=g_model,
        )
        has_images = bool(img_pack["urls"] or img_pack["hashes"])
        if not ans_clean and not has_images:
            raise ValueError("请上传作答图片或填写文字答案。")
        if has_images and not evaluator_profile and not secondary_profiles:
            raise ValueError("图片作答需要配置支持视觉的阅卷模型，本次作答未计入结果。")
        submission_mode = ("image_with_text" if ans_clean else "image_only") if has_images else "text_only"
        if has_images:
            from .vision_pipeline import grade_multimodal
            g_prof = practice_profile(evaluator_profile, question=ex, has_images=True, image_count=len(img_pack["urls"])) if evaluator_profile else None
            prefer_note = self._prefer_note(img_pack.get("prefer", ""))
            comp_prompt_eff = str(grading_competency_prompt or "").strip()
            if prefer_note:
                comp_prompt_eff = f"{comp_prompt_eff}\n{prefer_note}".strip()
            q_urls, q_metas = self._load_exercise_question_images(ex, protocol=g_proto, model=g_model)
            res = grade_multimodal(
                subject_id=self.course_id,
                question_text=question_text(ex),
                expected_answer=str(ex.get("expected_answer") or ""),
                solution=str(ex.get("solution") or ""),
                user_answer=ans_clean,
                user_process=str(process or ""),
                images=img_pack["urls"],
                image_metas=img_pack["metas"],
                image_hashes=img_pack["hashes"],
                question_images=q_urls or None,
                question_image_metas=q_metas or None,
                primary_profile=g_prof,
                secondary_profiles=secondary_profiles,
                arbiter_profile=arbiter_profile,
                competency_prompt=comp_prompt_eff,
                confirmed_transcription=confirmed_transcription,
                prev_images=img_pack["prev_urls"] or None,
            )
            if res["verdict"] in ("UNREADABLE", "CONFLICT", "QUESTION_INVALID") or res["passed"] is None:
                with self._lock:
                    current = self._state["exercises"].get(mid)
                    if not current or current.get("id") != ex["id"]:
                        raise ValueError(tr("当前题目已切换，请重新作答。"))
                    return self._persist_pending_vision_unlocked(
                        current, res, submission_mode=submission_mode,
                        img_pack=img_pack, upload_ms=upload_ms, is_retry=is_retry,
                    )
            is_ok = bool(res["passed"])
            feedback = str(res.get("feedback") or "")
            comp_evidence = extract_competency_evidence(res.get("raw") or "") if grading_competency_prompt else []
            user_process = str(process or "")[:6000]
            fp = f"{ans_clean}\u241f{user_process.strip()}\u241f{','.join(img_pack['hashes'])}"
            with self._lock:
                current = self._state["exercises"].get(mid)
                if not current or current.get("id") != ex["id"]:
                    raise ValueError(tr("当前题目已切换，请重新作答。"))
                was_submitted = bool(current.get("submitted")) and not is_retry
                self._apply_vision_fields(current, res, submission_mode=submission_mode, img_pack=img_pack, upload_ms=upload_ms, is_retry=is_retry)
                if not was_submitted and not current.get("disputed"):
                    record_practice_result(self._state, mid, current, is_ok)
                    fe = res.get("first_error") or {}
                    self._record_wrong_book(
                        mid, current, is_ok,
                        user_answer=ans_clean or str(res.get("recognized_answer") or "[图片作答]"),
                        feedback=feedback,
                        submission_mode=submission_mode,
                        recognized_answer=str(res.get("recognized_answer") or ""),
                        image_count=len(img_pack["hashes"]),
                        image_hashes=img_pack["hashes"],
                        user_image_refs=img_pack["refs"],
                        annotation_overlay=str(current.get("annotation_overlay") or ""),
                        first_error_summary=str(fe.get("anchor_text") or fe.get("error_type") or ""),
                        sub_tags=res.get("sub_tags") or [],
                        consensus_state=str(res.get("consensus_state") or ""),
                        transcription=str(res.get("transcription") or ""),
                        is_retry=is_retry,
                    )
                if not was_submitted or is_retry:
                    current.update(
                        submitted=True, user_answer=ans_clean, _submitted_answer=ans_clean,
                        _submitted_fingerprint=fp, user_process=user_process,
                        is_correct=is_ok, process_feedback=feedback, verdict=res["verdict"],
                    )
                    if comp_evidence:
                        current["competency_evidence"] = comp_evidence
                    self._save()
                return copy.deepcopy(current)
        exp_clean = str(ex.get("expected_answer") or "").strip()
        is_ok = bool(exp_clean and norm_objective_answer(ans_clean) == norm_objective_answer(exp_clean))
        feedback = ""
        ai_verdict = False
        comp_evidence: list[dict[str, Any]] = []
        comp_prompt = str(grading_competency_prompt or "").strip()
        eval_err = ""
        need_eval = bool(
            evaluator_profile
            and (process.strip() or ex.get("question_type") == "open_ended" or not is_ok or comp_prompt)
        )
        if need_eval:
            try:
                sys_p = (
                    "你是新高考语文阅卷与过程评估教师。请结合参考答案与学生作答，"
                    "点评文本依据抓准度、概念界定与表述精准度（200字以内），指出空泛套话。"
                )
                if comp_prompt:
                    sys_p += comp_prompt
                else:
                    sys_p += "请先在第一行给出结论（PASS 或 NEEDS_WORK），再写点评。"
                usr_p = f"题干：{question_text(ex)}\n参考答案：{exp_clean}\n学生答案：{ans_clean}\n作答思路：{process[:2000]}"
                raw_fb = self._call_evaluator_with_question_images(
                    practice_profile(evaluator_profile, question=ex),
                    sys_p,
                    usr_p,
                    ex,
                    json_output=bool(comp_prompt),
                    call_fn=call_model_text,
                )
                verdict, feedback = parse_eval_verdict(raw_fb)
                if verdict is not None:
                    is_ok = verdict
                    ai_verdict = True
                if comp_prompt:
                    comp_evidence = extract_competency_evidence(raw_fb)
            except Exception as exc:
                feedback = ""
                eval_err = str(exc).strip()[:160]
        else:
            eval_err = ""

        if ex.get("question_type", "open_ended") == "open_ended" and not ai_verdict:
            detail = f"（{eval_err}）" if eval_err else ""
            raise ValueError(f"主观题未获得有效 AI 判定{detail}，本次作答未计入结果；请检查阅卷模型后重试。")
        user_process = str(process or "")[:6000]
        with self._lock:
            current = self._state["exercises"].get(mid)
            if not current or current.get("id") != ex["id"]:
                raise ValueError(tr("当前题目已切换，请重新作答。"))
            was_submitted = bool(current.get("submitted")) and not is_retry
            if not was_submitted and not current.get("disputed"):
                record_practice_result(self._state, mid, current, is_ok)
                self._record_wrong_book(mid, current, is_ok, user_answer=ans_clean, feedback=feedback)
            if not was_submitted or is_retry:
                current.update(submitted=True, user_answer=ans_clean, _submitted_answer=ans_clean,
                               _submitted_fingerprint=f"{ans_clean}\u241f{user_process.strip()}\u241f", user_process=user_process,
                               submission_mode="text_only",
                               is_correct=is_ok, process_feedback=feedback,
                               verdict="PASS" if is_ok else "NEEDS_WORK",
                               needs_rescan=False, needs_user_confirm=False)
                if comp_evidence:
                    current["competency_evidence"] = comp_evidence
                self._save()
            return copy.deepcopy(current)
