# -*- coding: utf-8 -*-
"""高考英语原生课程模块：新高考 E01–E06 核心题型、必背高级句型/语法坑点、真题风格出题与新高考评分细则阅卷。"""

from __future__ import annotations

import copy
import json
import os
import re
import threading
import uuid
from datetime import datetime
from typing import Any

from ai_assist.quality import practice_profile
from .course_ai import call_model_text
from .gaokao_rubric import (
    EXERCISE_JSON_RULE, EXERCISE_JSON_RULE_NO_SOLUTION, GENERATOR_SKIP_SOLUTION_HINT,
    exercise_answer, question_metadata, extract_index_items, extract_json_object,
    format_axis_rubric,
    clean_question_prompt, question_text,
    norm_objective_answer, parse_eval_verdict,
    planned_coverage, practice_hint, record_practice_result, remember_exercise, restore_practice_state,
    module_targets, pick_next_basic_item, update_module_targets,
)
from .competency_framework import extract_competency_evidence
from .gaokao_base import GaokaoListSubjectStore, guard_submission


# 依据《普通高中英语课程标准（2017年版2020年修订）》及新高考全国卷核心题型（E01–E06）
GAOKAO_ENGLISH_MODULES: tuple[dict[str, Any], ...] = (
    {
        "id": "E01",
        "name": "阅读理解与七选五",
        "scope": "细节定位、推理判断、主旨大意、词义猜测与语篇衔接（七选五代词/逻辑连词/原词复现）",
        "prerequisites": [],
        "teaching_focus": "紧扣新高考「语篇逻辑与同义改写」：警惕原文原词拼凑干扰项，重点训练长难句主干拆解与七选五段首/段中衔接词定位。",
        "must_memorize": [
            "阅读正确项铁律：高频表现为原文核心句的「同义改写 / 上下义概括」；照搬原文生僻词却偷换主语/因果的选项多为干扰项",
            "七选五三步锁定：先看空前空后代词（it/they/such/this）指代对象 → 再看逻辑转折/递进/并列（however/instead/besides） → 最后核对段落小标题结构一致性",
            "高频熟词生义：address（处理/演讲）、course（进程/一道菜）、cover（报道/足以支付/行走）、observe（遵守/庆祝）、subject（使遭受/受……支配）",
        ],
    },
    {
        "id": "E02",
        "name": "完形填空（记叙/夹叙夹议）",
        "scope": "语篇情感线与人物心理转折、动词/形容词/副词精准辨析、上下文复现与固定搭配",
        "prerequisites": ["E01"],
        "teaching_focus": "新高考完形重「通篇情感弧线（困境→转折→顿悟/成长）」而非孤立单句语法，必须先通读首尾段定基调，再跨句找复现线索。",
        "must_memorize": [
            "完形黄金法则：首句不设空，首尾呼应定情感主线；单句选不出时，90% 的线索藏在后文 1–3 句的复现或反义对比里",
            "高频情感转折词：relieved（如释重负）、hesitant（犹豫的）、determined（坚定的）、overwhelmed（不知所措的）、grateful（感激的）",
        ],
    },
    {
        "id": "E03",
        "name": "语法填空（有提示词 + 无提示词）",
        "scope": "谓语动词时态语态主谓一致、非谓语动词（doing/done/to do）、词性转换、定语/名词性/状语从句连词、冠词介词代词",
        "prerequisites": [],
        "teaching_focus": "先判句子有几个谓语动词：无谓语填谓语（看时态/语态/主谓一致），已有谓语填非谓语（看主动/被动/目的）；无提示词优先排查冠/介/连/代。",
        "must_memorize": [
            "有提示词动词决策树：先查句中是否已有谓语且无并列连词 → 有则填非谓语（表目的用 to do，主动进行用 doing，被动完成用 done）→ 无则填谓语（时态+语态+单复数）",
            "无提示词四大高频：定语从句（缺主宾用 which/that/who，缺状语用 where/when/why，介词后只用 which/whom）、名词性从句（不缺成分用 that，缺主宾用 what）、冠词（a/an/the）、固定介词搭配",
        ],
    },
    {
        "id": "E04",
        "name": "应用文写作（15 分 · 80 词左右）",
        "scope": "建议信、邀请信、告知/活动报道、求助信、推荐信、演讲稿与投稿短文",
        "prerequisites": ["E03"],
        "teaching_focus": "新高考应用文去模板化、重「交际得体性与要点全覆盖」：开头直切目的不套话，主体分点展开（2–3 个具体细节），结尾自然得体。",
        "must_memorize": [
            "开头自然切入：Knowing that you are keen on..., I'm writing to share/recommend... / Last Friday witnessed an unforgettable activity themed...",
            "高分衔接替换：Besides → What's more / Equally important；Very important → of great significance / play a vital role in",
            "字数与书写红线：控制在 80–110 词，覆盖全部提示要点，杜绝中式直译（如用 attach great importance to 替代 pay very much attention to）",
        ],
    },
    {
        "id": "E05",
        "name": "读后续写（25 分 · 150 词左右）",
        "scope": "两段给定段首句衔接、人物动作/神态/心理细节描写（Show, don't tell）、主题升华与伏笔回收",
        "prerequisites": ["E02", "E04"],
        "teaching_focus": "紧扣新高考五档评分标准：第一段紧承给定段首句并自然引出第二段段首句；第二段完成矛盾解决、回收前文伏笔并点题升华；多用非谓语/倒装/with 复合结构描写动作与情绪。",
        "must_memorize": [
            "情绪动作化（Show, don't tell）：紧张→My heart pounded wildly, palms sweating；感动→A wave of warmth surged through me, tears blurring my vision",
            "高分句型武器：非谓语作状语（Taking a deep breath, she stepped forward.）、with 复合结构（With his eyes sparkling with excitement, ...）、无灵主语（Silence fell over the room.）",
            "两段衔接铁律：第一段尾句必须为第二段段首句铺好场景/情绪台阶；结尾 1–2 句用简洁感悟点题，切忌生硬喊口号",
        ],
    },
    {
        "id": "E06",
        "name": "概要写作（Summary · 60 词左右）",
        "scope": "段落核心要点定位、删除例证细节、同义改写与句式重构（严禁照抄原句）、逻辑衔接与客观转述",
        "prerequisites": ["E01", "E04"],
        "teaching_focus": "新高考概要写作核心规则：提炼每段 1 个主旨要点（通常 3–4 个要点），全程用自己的话同义改写，字数严格控制在 60 词左右（±20 词内），保持客观中立不加个人主观评价。",
        "must_memorize": [
            "概要写作四不原则：不抄原文原句（连续抄袭会被降档）、不写具体例子/数据细节、不加入个人观点（切忌出现 I think / in my opinion）、不遗漏任何段落主旨",
            "同义改写三板斧：词性转换（verb→noun / adj→adv）、句式重组（主动变被动、定语从句压缩为分词短语）、上下义概括（apples, bananas and pears → fruits）",
            "高频逻辑衔接词：因果（consequently / owing to）、转折（nevertheless / whereas）、并列递进（furthermore / additionally）、措施目的（to address this issue / therefore）",
        ],
    },
)


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _extract_json(text: str) -> Any:
    return extract_json_object(text)


class GaokaoEnglishStore(GaokaoListSubjectStore):
    """高考英语原生状态管理与 AI 索引/出题/新高考评分细则阅卷服务。"""

    course_id = "gaokao_english"
    legacy_filename = "gaokao_english_state.json"
    modules_tuple = GAOKAO_ENGLISH_MODULES
    default_module_id = "E03"
    subject_label = "高考英语"
    memory_id_prefix = "emem"
    memory_title_prefix = "必背技巧/高频表达"
    memory_pitfall = "新高考英语重语篇逻辑与地道表达，避免机械套模板。"
    not_found_label = "英语题目"

    def generate_index(self, ai_store: Any, module_id: str, *, profile: dict | None = None) -> dict[str, Any]:
        mod = self.get_module(module_id)
        mid = mod["id"]
        prompt = (
            f"请为新高考英语模块 {mid}《{mod['name']}》（范围：{mod['scope']}）按「由浅入深、前后衔接的连续课时」顺序生成结构化课程大纲。\n"
            f"【教研重点】{mod.get('teaching_focus', '')}\n"
            "仅输出含 items 数组的 JSON 对象，数组每项包含字段：kind（'knowledge' 或 'technique'）、title、goal（本节学完能掌握什么，15-30字）、summary、pitfall。"
            "按教学推进顺序生成 3–4 条高频考点/句式 + 3–4 条避坑与提分技巧。"
        )
        items: list[dict[str, Any]] = []
        used_model = "local-fallback"
        prof = profile or (ai_store.resolve_role_profile("generator") if hasattr(ai_store, "resolve_role_profile") else None)
        if prof:
            try:
                raw_text = call_model_text(
                    prof,
                    "你是中国新高考英语特级教研员，仅输出含 items 数组的合法 JSON 对象。",
                    [{"role": "user", "content": prompt}],
                    json_output=True,
                )
                used_model = str(prof.get("model") or prof.get("label") or "ai")
                parsed = extract_index_items(raw_text)
                if parsed:
                    for idx, it in enumerate(parsed[:12]):
                        if isinstance(it, dict) and str(it.get("title") or "").strip():
                            items.append({
                                "id": f"eidx_{mid}_{idx + 1}",
                                "kind": "technique" if str(it.get("kind")) == "technique" else "knowledge",
                                "title": str(it.get("title")).strip(),
                                "goal": str(it.get("goal") or "").strip()[:160],
                                "summary": str(it.get("summary") or "").strip(),
                                "pitfall": str(it.get("pitfall") or "").strip(),
                            })
                else:
                    used_model = "parse-error"
            except Exception as exc:
                used_model = f"error:{exc}"
        with self._lock:
            existing = list((self._state.get("index_items") or {}).get(mid) or [])
            memory_cards = [it for it in existing if it.get("kind") == "memory"]
            err_msg = ""
            if not items:
                err_msg = used_model[6:] if used_model.startswith("error:") else ("模型返回内容无法解析为课表条目" if used_model == "parse-error" else "")
                # 生成失败时保留已有非兜底索引，避免用本地兜底内容覆盖学习进度；兜底条目不阻断下次 AI 重试。
                if any(it.get("kind") != "memory" and not it.get("fallback") for it in existing):
                    return {"module_id": mid, "items": copy.deepcopy(existing), "model": "cached", "ai_error": err_msg}
                used_model = "local-fallback"
                items = [
                    {
                        "id": f"eidx_{mid}_k1",
                        "kind": "knowledge",
                        "fallback": True,
                        "title": f"{mod['name']}核心考查维度",
                        "summary": mod["scope"],
                        "pitfall": mod.get("teaching_focus") or "注意语篇上下文逻辑与地道搭配。",
                    },
                ]
            self._reset_progress_for_changed_lessons_unlocked(mid, existing, memory_cards + items)
            self._state.setdefault("index_items", {})[mid] = memory_cards + items
            self._save()
            res = {"module_id": mid, "items": memory_cards + items, "model": used_model}
            if err_msg:
                res["ai_error"] = err_msg
            return res

    def generate_exercise(self, ai_store: Any, module_id: str, difficulty: str = "standard", focus: str = "", *, profile: dict | None = None, image_gen_profile: dict | None = None, keep_current: bool = False, question_prompt: str = "", competency_prompt: str = "", learner_context: str = "", generate_solution: bool = True) -> dict[str, Any]:
        question_prompt = clean_question_prompt(question_prompt)
        mod = self.get_module(module_id)
        mid = mod["id"]
        with self._lock:
            basic_mode = bool(self._state.get("basic_mode", False))
            mod_d, mod_n = module_targets(self._state, mid)
            eff_diff = min(35, mod_d) if basic_mode else mod_d
            eff_nov = min(25, mod_n) if basic_mode else mod_n
        diff_label = "基础模式（紧扣高频基础表达与规则，难度≤35、创新度≤25）" if basic_mode else f"自适应标准（难度 {eff_diff}/100，创新度 {eff_nov}/100）"
        basic_target_id = ""
        if basic_mode:
            with self._lock:
                mod_items = list((self._state.get("index_items") or {}).get(mid) or [])
                cov = planned_coverage(self._state, mid)
            pref_ids = self.completed_lesson_item_ids(mid)
            basic_target_id, target_text, cov_done, cov_total = pick_next_basic_item(mod_items, cov, preferred_ids=pref_ids)
            if target_text:
                focus = (focus + "\n" if focus else "") + (
                    f"【基础模式定向轮转（已覆盖 {cov_done}/{cov_total}）】"
                    f"本题必须优先巩固以下尚未充分练习的基础表达/规则，词汇难度平实：{target_text}"
                )
        prompt = (
            f"请为新高考英语模块 {mid}《{mod['name']}》命制 1 道「{diff_label}」专项题。\n"
            f"【考查范围】{mod['scope']}\n"
            f"【教研重点】{mod.get('teaching_focus', '')}\n"
            f"{format_axis_rubric(eff_diff, eff_nov, basic_mode=basic_mode)}\n"
            + (f"【指定聚焦】{focus}\n" if focus else "")
            + "要求语言地道自然、贴近新高考全国卷真实语料难度。\n"
            + (
                "仅输出 JSON 对象，包含字段：stem（完整英文题干/材料与设问）、solution（逐题解析或高分范文与采分点）、answer（精简核对答案）。"
                if generate_solution else
                "仅输出 JSON 对象，包含字段：stem（完整英文题干/材料与设问）、answer（精简核对答案）；不要输出 solution，检验模型将独立解题并生成解析。"
            )
        )
        from .diagram_renderer import render_diagram
        from .question_images import materialize_question_image, question_image_prompt_instruction
        img_prof = image_gen_profile or (ai_store.resolve_role_profile("image_generator") if hasattr(ai_store, "resolve_role_profile") else None)
        img_note = question_image_prompt_instruction(bool(img_prof), has_diagram_tools=False)
        prof = profile or (ai_store.resolve_role_profile("generator") if hasattr(ai_store, "resolve_role_profile") else None)
        if not prof:
            raise RuntimeError("未检测到可用的出题模型配置，请先在「模型与上下文」中配置出题模型。")
        with self._lock:
            dedup_hint = practice_hint(self._state, mid, question_prompt)
        user_data_ctx = self._compose_generation_learner_context(mid, learner_context, ai_store=ai_store)
        raw_text = call_model_text(
            practice_profile(prof, eff_diff, eff_nov),
            "你是中国新高考英语命题专家，英文语料地道自然、设问严谨。仅输出合法 JSON 对象。"
            + ("" if generate_solution else GENERATOR_SKIP_SOLUTION_HINT),
            [{"role": "user", "content": prompt + dedup_hint + user_data_ctx + (f"\n\n{img_note}" if img_note else "") + (f"\n\n{competency_prompt.strip()}" if competency_prompt else "") + "\n\n" + (EXERCISE_JSON_RULE if generate_solution else EXERCISE_JSON_RULE_NO_SOLUTION)}],
            json_output=True,
        )
        used_model = str(prof.get("model") or prof.get("label") or "ai")
        parsed = _extract_json(raw_text)
        ans_text = exercise_answer(parsed)
        try:
            qmeta = question_metadata(parsed)
        except ValueError as exc:
            raise RuntimeError(f"模型返回题型属性无效：{exc}") from exc
        if not (ans_text and str(parsed.get("stem") or "").strip() and (generate_solution is False or str(parsed.get("solution") or "").strip())):
            raise RuntimeError("模型返回内容无法解析为合法的英语题目 JSON，请重试。")
        diagram_svg = render_diagram(parsed.get("diagram_spec"), str(parsed.get("diagram_svg") or ""))
        q_refs, q_fallback = materialize_question_image(
            parsed,
            diagram_svg=diagram_svg,
            image_gen_profile=img_prof,
            media_store=getattr(self, "_media_store", None),
            subject=self.course_id,
        )
        ex_data = {
            "stem": str(parsed.get("stem")).strip(),
            "diagram_svg": diagram_svg,
            "solution": str(parsed.get("solution") or "").strip() if generate_solution else "",
            "answer": ans_text,
            "expected_answer": ans_text,
            "difficulty": eff_diff,
            "novelty": eff_nov,
            "difficulty_level": difficulty,
            "verified": False,
            **qmeta,
            "source": "ai",
            "disputed": False,
            "teacher_confirmed": False,
        }
        if q_refs:
            ex_data["question_image_refs"] = q_refs
        elif q_fallback:
            ex_data["question_images"] = q_fallback
        item = {
            "id": f"gke_ex_{uuid.uuid4().hex[:10]}",
            "module_id": mid,
            "created_at": _now_iso(),
            "model": used_model,
            "status": "open",
            "basic_mode": basic_mode,
            "basic_target_id": basic_target_id,
            "question_prompt": question_prompt,
            "user_answer": "",
            "process_feedback": "",
            **ex_data,
        }
        if isinstance(parsed.get("assessment_plan"), list):
            item["assessment_plan"] = copy.deepcopy(parsed["assessment_plan"])
        with self._lock:
            cur_list = self._state.setdefault("exercises", {}).setdefault(mid, [])
            if keep_current and cur_list and isinstance(cur_list[0], dict) and cur_list[0].get("stem"):
                self._state.setdefault("exercise_queue", {}).setdefault(mid, []).append(item)
            else:
                cur_list.insert(0, item)
                self._state["exercises"][mid] = cur_list[:30]
            remember_exercise(self._state, item)
            self._save()
            return copy.deepcopy(item)

    @guard_submission
    def submit_attempt(
        self,
        ai_store: Any,
        module_id: str,
        exercise_id: str,
        user_answer: str = "",
        *,
        process: str = "",
        profile: dict | None = None,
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
        mid = self.get_module(module_id)["id"]
        with self._lock:
            exs = list((self._state.get("exercises") or {}).get(mid) or [])
            target = next((e for e in exs if e.get("id") == exercise_id), None)
            if not target:
                raise ValueError(f"未找到英语题目：{exercise_id}")
        ans = (user_answer or "").strip()
        prof = profile or (ai_store.resolve_role_profile("evaluator") if hasattr(ai_store, "resolve_role_profile") else None)
        g_proto = str((prof or {}).get("protocol") or "openai").strip().lower() or "openai"
        g_model = str((prof or {}).get("model") or "")
        img_pack = self._prepare_submission_inputs(
            image_data_url=image_data_url, image_data_urls=image_data_urls, image_meta=image_meta,
            image_refs=image_refs, prev_image_data_url=prev_image_data_url,
            prev_image_ref=prev_image_ref, enhance=enhance, prefer=prefer,
            protocol=g_proto, model=g_model,
        )
        has_images = bool(img_pack["urls"] or img_pack["hashes"])
        if not ans and not has_images:
            raise ValueError("请上传作答图片或填写作答内容")
        if has_images and not prof and not secondary_profiles:
            raise ValueError("图片作答需要配置支持视觉的阅卷模型，本次作答未计入结果。")
        submission_mode = ("image_with_text" if ans else "image_only") if has_images else "text_only"
        if has_images:
            from .vision_pipeline import grade_multimodal
            g_prof = practice_profile(prof, question=target, has_images=True, image_count=len(img_pack["urls"])) if prof else None
            prefer_note = self._prefer_note(img_pack.get("prefer", ""))
            comp_prompt_eff = str(grading_competency_prompt or "").strip()
            if prefer_note:
                comp_prompt_eff = f"{comp_prompt_eff}\n{prefer_note}".strip()
            q_urls, q_metas = self._load_exercise_question_images(target, protocol=g_proto, model=g_model)
            res = grade_multimodal(
                subject_id=self.course_id,
                question_text=question_text(target),
                expected_answer=str(target.get("answer") or target.get("expected_answer") or ""),
                solution=str(target.get("solution") or ""),
                user_answer=ans,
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
                    for e in self._state.get("exercises", {}).get(mid, []):
                        if e.get("id") == exercise_id:
                            return self._persist_pending_vision_unlocked(
                                e, res, submission_mode=submission_mode,
                                img_pack=img_pack, upload_ms=upload_ms,
                                is_retry=is_retry, is_list_style=True,
                            )
                raise ValueError(f"题目状态更新失败：{exercise_id}")
            passed = bool(res["passed"])
            feedback = str(res.get("feedback") or "")
            comp_evidence = extract_competency_evidence(res.get("raw") or "") if grading_competency_prompt else []
            fp = f"{ans}\u241f{str(process or '').strip()}\u241f{','.join(img_pack['hashes'])}"
            with self._lock:
                for e in self._state.get("exercises", {}).get(mid, []):
                    if e.get("id") == exercise_id:
                        was_evaluated = bool(e.get("evaluated_at")) and not is_retry
                        self._apply_vision_fields(e, res, submission_mode=submission_mode, img_pack=img_pack, upload_ms=upload_ms, is_retry=is_retry)
                        if not was_evaluated and not e.get("disputed"):
                            record_practice_result(self._state, mid, e, passed)
                            fe = res.get("first_error") or {}
                            self._record_wrong_book(
                                mid, e, passed,
                                user_answer=ans or str(res.get("recognized_answer") or "[图片作答]"),
                                feedback=feedback,
                                submission_mode=submission_mode,
                                recognized_answer=str(res.get("recognized_answer") or ""),
                                image_count=len(img_pack["hashes"]),
                                image_hashes=img_pack["hashes"],
                                user_image_refs=img_pack["refs"],
                                annotation_overlay=str(e.get("annotation_overlay") or ""),
                                first_error_summary=str(fe.get("anchor_text") or fe.get("error_type") or ""),
                                sub_tags=res.get("sub_tags") or [],
                                consensus_state=str(res.get("consensus_state") or ""),
                                transcription=str(res.get("transcription") or ""),
                                is_retry=is_retry,
                            )
                        if not was_evaluated or is_retry:
                            e.update(
                                user_answer=ans, _submitted_answer=ans, _submitted_fingerprint=fp,
                                process_feedback=feedback, status="passed" if passed else "evaluated",
                                is_correct=passed, verdict=res["verdict"], evaluated_at=_now_iso(),
                            )
                            if comp_evidence:
                                e["competency_evidence"] = comp_evidence
                            self._save()
                        return copy.deepcopy(e)
            raise ValueError(f"题目状态更新失败：{exercise_id}")
        exp_ref = exercise_answer(target)
        passed = bool(exp_ref and norm_objective_answer(ans) == norm_objective_answer(exp_ref))
        feedback = ""
        ai_verdict = False
        comp_evidence: list[dict[str, Any]] = []
        comp_prompt = str(grading_competency_prompt or "").strip()
        eval_err = ""
        need_eval = bool(
            prof and (str(process or "").strip() or target.get("question_type", "open_ended") == "open_ended"
                      or not passed or comp_prompt)
        )
        if need_eval:
            try:
                sys_p = (
                    "你是新高考英语资深阅卷老师。客观题逐题核对并点明语法/语篇依据；"
                    "写作题（应用文 15 分 / 读后续写 25 分 / 概要写作 25 分·60词左右）按新高考五档标准给预估分；"
                    "概要写作重点核查要点覆盖率、是否照抄原句、字数控制与客观中立性，并给出 2–3 句地道润色示范。"
                )
                if comp_prompt:
                    sys_p += comp_prompt
                else:
                    sys_p += "先在第一行标明 PASS 或 NEEDS_WORK。"
                raw_fb = self._call_evaluator_with_question_images(
                    practice_profile(prof, question=target),
                    sys_p,
                    (
                        f"题目：{question_text(target)}\n\n"
                        f"参考答案：{target.get('answer')}\n"
                        f"参考解析：{str(target.get('solution') or '')[:3000]}\n\n"
                        f"学生作答：{ans}"
                    ),
                    target,
                    json_output=bool(comp_prompt),
                    call_fn=call_model_text,
                ).strip()
                verdict, feedback = parse_eval_verdict(raw_fb)
                if verdict is not None:
                    passed = verdict
                    ai_verdict = True
                if comp_prompt:
                    comp_evidence = extract_competency_evidence(raw_fb)
            except Exception as exc:
                feedback = ""
                eval_err = str(exc).strip()[:160]
        else:
            eval_err = ""
        if target.get("question_type", "open_ended") == "open_ended" and not ai_verdict:
            detail = f"（{eval_err}）" if eval_err else ""
            raise ValueError(f"主观题未获得有效 AI 判定{detail}，本次作答未计入结果；请检查阅卷模型后重试。")
        if need_eval and not ai_verdict and prof:
            detail = f"（{eval_err}）" if eval_err else ""
            raise ValueError(f"未获得有效 AI 判定{detail}，本次作答未计入结果；请重试。")
        if not feedback:
            ref = exercise_answer(target)
            passed = bool(ref and norm_objective_answer(ans) == norm_objective_answer(ref))
            feedback = "已与参考答案完成本地比对，请对照下方解析/范文核对得分点（配置 AI 模型后可启用新高考五档作文批改与地道润色）。"
        with self._lock:
            for e in self._state.get("exercises", {}).get(mid, []):
                if e.get("id") == exercise_id:
                    was_evaluated = bool(e.get("evaluated_at")) and not is_retry
                    if not was_evaluated and not e.get("disputed"):
                        record_practice_result(self._state, mid, e, passed)
                        self._record_wrong_book(mid, e, passed, user_answer=ans, feedback=feedback)
                    if not was_evaluated or is_retry:
                        e["user_answer"] = ans
                        e["_submitted_answer"] = ans
                        e["_submitted_fingerprint"] = f"{ans}\u241f{str(process or '').strip()}\u241f"
                        e["submission_mode"] = "text_only"
                        e["process_feedback"] = feedback
                        e["status"] = "passed" if passed else "evaluated"
                        e["is_correct"] = passed
                        e["verdict"] = "PASS" if passed else "NEEDS_WORK"
                        e["needs_rescan"] = False
                        e["needs_user_confirm"] = False
                        e["evaluated_at"] = _now_iso()
                        if comp_evidence:
                            e["competency_evidence"] = comp_evidence
                        self._save()
                    return copy.deepcopy(e)
        raise ValueError(f"题目状态更新失败：{exercise_id}")
