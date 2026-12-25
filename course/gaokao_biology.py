# -*- coding: utf-8 -*-
"""高考生物原生课程模块：课标 B01–B08 目录、必背长句表达与概念边界清单、结构化图表大题与因果链阅卷。"""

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
from .diagram_renderer import render_diagram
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


# 依据《普通高中生物学课程标准（2017年版2020年修订）》必修1-2 + 选择性必修1-3 + 2026 新高考生物命题趋势
GAOKAO_BIOLOGY_MODULES: tuple[dict[str, Any], ...] = (
    {
        "id": "B01",
        "name": "分子与细胞结构",
        "scope": "细胞中的元素与化合物、生物膜系统、细胞器分工合作、物质跨膜运输（主动运输/胞吞胞吐）",
        "prerequisites": [],
        "teaching_focus": "紧扣「结构与功能相适应」生命观念，辨析易混概念边界（如载体蛋白与通道蛋白、自由扩散与协助扩散、原核与真核细胞器差异）。",
        "must_memorize": [
            "通道蛋白只容许与自身通道直径和形状相适配、大小和电荷相适宜的分子或离子通过，转运时不与被转运物质结合",
            "生物膜系统包括细胞膜、细胞器膜和核膜，仅真核细胞具有；原核细胞有细胞膜但无生物膜系统",
            "长句规范：分泌蛋白合成运输路径——核糖体合成肽链 → 内质网加工折叠 → 囊泡 → 高尔基体进一步修饰分类包装 → 囊泡 → 细胞膜胞吐分泌（线粒体供能）",
        ],
    },
    {
        "id": "B02",
        "name": "细胞代谢（酶、ATP、呼吸与光合作用）",
        "scope": "酶的特性与曲线、ATP 与能量代谢、有氧/无氧呼吸场所与产物、光反应与暗反应耦合、净光合与光补偿/饱和点",
        "prerequisites": ["B01"],
        "teaching_focus": "2026 高考高频大题：农光互补/光呼吸/逆境胁迫下的净光合曲线与气孔导度分析，强调「气孔因素 vs 非气孔因素」因果链长句表述。",
        "must_memorize": [
            "真正光合速率 = 净光合速率 + 呼吸速率；测真正光合时需同时在黑暗条件下测呼吸速率",
            "气孔限制 vs 非气孔限制判据：若胞间 CO2 浓度（Ci）下降且气孔导度下降 → 气孔因素；若气孔导度下降但 Ci 反而升高 → 非气孔因素（叶绿体/暗反应酶活性受损）",
            "长句规范：突然停止光照，光反应产生的 ATP 和 NADPH 减少 → C3 还原受阻 → 短时间内 C3 含量上升、C5 含量下降",
        ],
    },
    {
        "id": "B03",
        "name": "细胞生命历程（分裂、分化、衰老与凋亡）",
        "scope": "有丝分裂与减数分裂图像及核 DNA/染色体数量变化、细胞分化与全能性、细胞自噬与凋亡",
        "prerequisites": ["B01"],
        "teaching_focus": "区分减数分裂异常（同源染色体未分离 vs 姐妹染色单体未分离）导致的配子类型，以及细胞凋亡（基因编程）与坏死的本质差异。",
        "must_memorize": [
            "减Ⅰ后期同源染色体分离（等位基因分离、非同源染色体自由组合）；减Ⅱ后期着丝粒分裂、姐妹染色单体分开",
            "细胞凋亡是由基因决定的细胞自动结束生命的过程（对机体有利）；细胞坏死是极端物理/化学因素导致的病理性死亡",
        ],
    },
    {
        "id": "B04",
        "name": "遗传规律、伴性遗传与分子电泳定位（遗传大题核心）",
        "scope": "孟德尔定律与 9:3:3:1 变式、伴性遗传与系谱图、PCR 电泳条带基因定位、实验杂交方案设计",
        "prerequisites": ["B03"],
        "teaching_focus": "2026 新高考遗传大题核心：减少机械复杂概率计算，强化「系谱图 + PCR 电泳条带联合定位」以及「设计杂交实验验证基因位置/显隐性」的长句方案书写。",
        "must_memorize": [
            "系谱图判断口诀：「无中生有为隐性，隐性遗传看女病，父子患病为伴性（常隐看父子正常）」；「有中生无为显性，显性遗传看男病，母女患病为伴性」",
            "验证基因位于常染色体还是 X 染色体（已知显隐性）：选用「隐性雌性 × 显性雄性」，若子代雌性全显性、雄性全隐性则为伴 X 遗传",
            "电泳条带与基因型对应：杂合子同时出现野生型与突变型两条带；若某男性仅有一条带且表现为患病，需结合母亲/女儿条带排除常染色体纯合可能",
        ],
    },
    {
        "id": "B05",
        "name": "遗传的分子基础与变异进化",
        "scope": "DNA 复制与中心法则、表观遗传（DNA 甲基化/组蛋白修饰）、基因突变/重组/染色体变异、现代生物进化理论",
        "prerequisites": ["B04"],
        "teaching_focus": "聚焦表观遗传（碱基序列不变但表型可遗传改变）、基因编辑与育种原理分析。",
        "must_memorize": [
            "表观遗传核心表述：基因的碱基序列保持不变，但基因表达和表型发生可遗传变化的现象（如启动子区 DNA 甲基化抑制 RNA 聚合酶结合，从而抑制转录）",
            "原核生物转录与翻译可同时同地进行；真核生物细胞核内先转录加工，再经核孔进入细胞质翻译",
        ],
    },
    {
        "id": "B06",
        "name": "稳态与调节（神经、体液、免疫与植物激素）",
        "scope": "反射弧与动作电位、突触传递与药物阻断机制、血糖/体温/水盐分级与反馈调节、体液/细胞免疫与免疫逃逸、植物激素协同拮抗",
        "prerequisites": ["B01"],
        "teaching_focus": "2026 高考高频情境（疾病防控、肿瘤免疫治疗、神经-免疫调控）：重在画清「刺激→感受器/靶细胞→信号通路→效应」因果链与对照实验柱状图分析。",
        "must_memorize": [
            "动作电位产生与恢复：Na+ 内流（协助扩散）引起去极化形成动作电位；K+ 外流（协助扩散）引起复极化恢复静息电位；Na+-K+ 泵（主动运输）维持膜内外离子浓度差",
            "兴奋在神经元间单向传递原因：神经递质只存在于突触小泡中，只能由突触前膜释放，然后作用于突触后膜上的特异性受体",
            "免疫调节长句：肿瘤细胞表面高表达 PD-L1 与细胞毒性 T 细胞表面 PD-1 结合，抑制 T 细胞活化增殖，从而实现免疫逃逸",
        ],
    },
    {
        "id": "B07",
        "name": "种群、群落与生态系统",
        "scope": "种群密度调查与 J/S 型增长、群落演替与生态位、能量流动与物质循环、碳中和与生态修复",
        "prerequisites": ["B02"],
        "teaching_focus": "紧扣碳中和与生态修复情境：能量传递效率计算（同化量之比）、生态位分化减少竞争、反馈调节维持稳态。",
        "must_memorize": [
            "能量流动特点：单向流动、逐级递减；相邻营养级传递效率 = 下一营养级同化量 / 上一营养级同化量 × 100%（一般 10%–20%）",
            "粪便中的能量不属于该营养级的同化量，而属于上一营养级流向分解者的能量",
            "群落中物种生态位分化意义：有利于不同生物充分利用环境资源，减小种间竞争",
        ],
    },
    {
        "id": "B08",
        "name": "生物技术与工程（发酵、细胞工程与基因工程）",
        "scope": "无菌技术与微生物筛选计数、植物组织培养与单克隆抗体、PCR 引物设计与限制酶双酶切、重组质粒鉴定",
        "prerequisites": ["B05"],
        "teaching_focus": "2026 高考选必三压轴核心：PCR 引物 5'→3' 方向与酶切位点添加（双酶切防自身环化与反向连接）、工程菌抗肿瘤实验设计。",
        "must_memorize": [
            "PCR 引物设计铁律：DNA 聚合酶只能从引物的 3' 端延伸子链；引物 5' 端可添加限制酶识别序列与保护碱基，且两条引物需分别与目的基因两条模板链的 3' 端互补",
            "双酶切优点：使用两种不同限制酶切割目的基因和质粒，可防止目的基因自身环化、质粒自身环化以及目的基因与质粒反向连接",
            "单克隆抗体两次筛选：第一次用选择培养基筛选出杂交瘤细胞；第二次用克隆化培养和抗体检测筛选出能分泌所需特异性抗体的杂交瘤细胞",
        ],
    },
)


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _extract_json(text: str) -> Any:
    return extract_json_object(text)


class GaokaoBiologyStore(GaokaoListSubjectStore):
    """高考生物原生状态管理与 AI 索引/大题生成/长句因果链阅卷服务。"""

    course_id = "biology"
    legacy_filename = "gaokao_biology_state.json"
    modules_tuple = GAOKAO_BIOLOGY_MODULES
    default_module_id = "B04"
    subject_label = "高考生物"
    memory_id_prefix = "bmem"
    memory_title_prefix = "必背长句/概念边界"
    memory_pitfall = "高考生物长句表达重因果链与专业术语，切忌口语化跳步。"
    not_found_label = "生物题目"

    def generate_index(self, ai_store: Any, module_id: str, *, profile: dict | None = None) -> dict[str, Any]:
        mod = self.get_module(module_id)
        mid = mod["id"]
        prompt = (
            f"请为高考生物模块 {mid}《{mod['name']}》（范围：{mod['scope']}）按「由浅入深、前后衔接的连续课时」顺序生成结构化课程大纲。\n"
            f"【2026新高考教研重点】{mod.get('teaching_focus', '')}\n"
            "仅输出含 items 数组的 JSON 对象，数组每项包含字段：kind（'knowledge' 或 'technique'）、title、goal（本节学完能掌握什么，15-30字）、summary、pitfall。"
            "按教学推进顺序生成 3–4 条核心概念边界 + 3–4 条实验探究/长句因果表达模型。"
        )
        items: list[dict[str, Any]] = []
        used_model = "local-fallback"
        prof = profile or (ai_store.resolve_role_profile("generator") if hasattr(ai_store, "resolve_role_profile") else None)
        if prof:
            try:
                raw_text = call_model_text(
                    prof,
                    "你是中国新高考生物特级教研员，严谨准确，仅输出含 items 数组的合法 JSON 对象。",
                    [{"role": "user", "content": prompt}],
                    json_output=True,
                )
                used_model = str(prof.get("model") or prof.get("label") or "ai")
                parsed = extract_index_items(raw_text)
                if parsed:
                    for idx, it in enumerate(parsed[:12]):
                        if isinstance(it, dict) and str(it.get("title") or "").strip():
                            items.append({
                                "id": f"bidx_{mid}_{idx + 1}",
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
                        "id": f"bidx_{mid}_k1",
                        "kind": "knowledge",
                        "fallback": True,
                        "title": f"{mod['name']}核心概念脉络",
                        "summary": mod["scope"],
                        "pitfall": mod.get("teaching_focus") or "注意区分概念边界与实验自变量/因变量。",
                    },
                    {
                        "id": f"bidx_{mid}_t1",
                        "kind": "technique",
                        "fallback": True,
                        "title": "长句因果链答题范式",
                        "summary": "按「题干条件/处理 → 分子或细胞机制变化 → 宏观表型/实验结果」三段式连贯作答。",
                        "pitfall": "避免口语化或漏掉中间关键因果环节。",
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
        diff_label = "基础模式（紧扣必背长句与概念边界，难度≤35、创新度≤25）" if basic_mode else f"自适应标准（难度 {eff_diff}/100，创新度 {eff_nov}/100）"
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
                    f"本题必须优先考查以下尚未充分练习的基础条目，禁止复杂压轴情境：{target_text}"
                )
        from .question_images import materialize_question_image, question_image_prompt_instruction
        img_prof = image_gen_profile or (ai_store.resolve_role_profile("image_generator") if hasattr(ai_store, "resolve_role_profile") else None)
        img_note = question_image_prompt_instruction(bool(img_prof), has_diagram_tools=True)
        bio_img_rule = (
            "【配图规则（重要）】优先将题干中的实验证据抽象为以下 5 种高保真结构化图表之一放在 diagram_spec 字段（只要现有图表能表达，严禁使用生图模型）：\n"
            if img_prof
            else "【配图规则（重要）】生物题严禁强行画写实细胞/解剖图；请将题干中的实验证据抽象为以下 5 种高保真结构化图表之一放在 diagram_spec 字段：\n"
        )
        prompt = (
            f"请为高考生物模块 {mid}《{mod['name']}》命制 1 道「{diff_label}」。\n"
            f"【课标范围】{mod['scope']}\n"
            f"【2026新高考教研重点】{mod.get('teaching_focus', '')}\n"
            f"{format_axis_rubric(eff_diff, eff_nov, basic_mode=basic_mode)}\n"
            + (f"【指定聚焦】{focus}\n" if focus else "")
            + bio_img_rule
            + "1) `xy_plot`（光合/呼吸/种群/电位曲线）；\n"
            "2) `bar_chart`（多组对照实验柱状图：`{type:'bar_chart',title,y_label,bars:[{label,value}]}`）；\n"
            "3) `gel_electrophoresis`（PCR 电泳条带图：`{type:'gel_electrophoresis',title,band_labels:[...],lanes:[{name,bands:[0,1]}]}`）；\n"
            "4) `pedigree`（遗传系谱图：`{type:'pedigree',title,generations:[[{id,sex:'M'|'F',affected:true|false,carrier?:true|false,parents?:[p1,p2]}]],couples?:[[p1,p2]]}`）；\n"
            "5) `flow_scheme`（信号通路/代谢途径/基因工程流程图）。\n"
            "同时必须包含至少 1 问长句因果表述或实验设计题。\n"
            + (
                "仅输出 JSON 对象，包含字段：stem、diagram_spec、solution（含长句采分关键词）、answer。"
                if generate_solution else
                "仅输出 JSON 对象，包含字段：stem、diagram_spec、answer；不要输出 solution，检验模型将独立解题并生成解析。"
            )
        )
        prof = profile or (ai_store.resolve_role_profile("generator") if hasattr(ai_store, "resolve_role_profile") else None)
        if not prof:
            raise RuntimeError("未检测到可用的出题模型配置，请先在「模型与上下文」中配置出题模型。")
        with self._lock:
            dedup_hint = practice_hint(self._state, mid, question_prompt)
        user_data_ctx = self._compose_generation_learner_context(mid, learner_context, ai_store=ai_store)
        raw_text = call_model_text(
            practice_profile(prof, eff_diff, eff_nov),
            "你是中国新高考生物命题专家，擅长真实科研情境、结构化实验图表与长句因果链命题。仅输出合法 JSON 对象。"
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
            raise RuntimeError("模型返回内容无法解析为合法的生物题目 JSON，请重试。")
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
            "id": f"bio_ex_{uuid.uuid4().hex[:10]}",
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
                raise ValueError(f"未找到生物题目：{exercise_id}")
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
                    "你是严谨的新高考生物阅卷老师，重点审查：① 专业术语是否规范（无错别字、不口语化）；"
                    "② 长句因果逻辑链是否完整（不跳步）；③ 实验设计是否满足对照与单一变量原则。"
                )
                if comp_prompt:
                    sys_p += comp_prompt
                else:
                    sys_p += "先在第一行给出结论（PASS 或 NEEDS_WORK），再逐问列出采分关键词与修改示范。"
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
            feedback = "已与参考答案完成本地比对，请对照下方参考解析核对长句采分关键词（配置 AI 模型后可启用因果链逐问阅卷）。"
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
