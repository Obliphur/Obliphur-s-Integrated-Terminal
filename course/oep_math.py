# -*- coding: utf-8 -*-
"""高考数学原生课程模块（M01–M18）：目录、按章索引、按章可验算题、AI 出题与过程评估。"""

from __future__ import annotations

import copy
import json
import os
import random
import re
import threading
import uuid
from datetime import datetime
from typing import Any

from i18n import tr

from ai_assist.quality import practice_profile
from .course_ai import call_model_text
from .diagram_renderer import render_diagram
from .gaokao_rubric import (
    EXERCISE_JSON_RULE, EXERCISE_JSON_RULE_NO_SOLUTION, GENERATOR_SKIP_SOLUTION_HINT,
    exercise_answer, question_metadata,
    extract_json_object, format_axis_rubric,
    clean_question_prompt, question_text,
    parse_eval_verdict,
    planned_coverage, practice_hint, record_practice_result, remember_exercise, restore_practice_state,
    module_targets, pick_next_basic_item, update_module_targets,
)
from .competency_framework import extract_competency_evidence
from .gaokao_base import GaokaoSingleSubjectStore, guard_submission


# 依据《普通高中数学课程标准（2017年版2020年修订）》及 2024–2026 新高考 19 题新结构教研趋势：
# 强调“多想少算、反套路、回归定义与几何本质、跨模块融合、情境建模与严谨分类讨论”。
GAOKAO_MATH_MODULES: tuple[dict[str, Any], ...] = (
    {"id": "M01", "name": "集合与常用逻辑用语", "scope": "集合运算、充分必要条件、量词与命题否定", "prerequisites": [], "teaching_focus": "空集陷阱与端点开闭核验、充要条件与集合包含互译、含参命题否定的量词边界"},
    {"id": "M02", "name": "不等式", "scope": "基本不等式、不等关系与求解", "prerequisites": ["M01"], "teaching_focus": "基本不等式一正二定三相等核验、1的代换与齐次化、含参二次不等式按开口/判别式/根大小分层讨论"},
    {"id": "M03", "name": "函数", "scope": "函数性质、幂函数、指数函数、对数函数与零点", "prerequisites": ["M01", "M02"], "teaching_focus": "定义域优先原则、抽象函数对称性与周期性转化（如 f(x)+f(x-a)=0）、数形结合处理零点与比大小"},
    {"id": "M04", "name": "三角函数", "scope": "恒等变换、图象、周期与最值", "prerequisites": ["M03"], "teaching_focus": "齐次式与辅助角转化、整体换元求单调区间与对称中心、已知值域/零点反求 ω 的边界约束"},
    {"id": "M05", "name": "平面向量", "scope": "向量运算、坐标及数量积", "prerequisites": [], "teaching_focus": "基底法/坐标法/极化恒等式三路择优、投影的几何意义、三点共线系数和为1"},
    {"id": "M06", "name": "解三角形", "scope": "正弦定理、余弦定理、面积与最值", "prerequisites": ["M04"], "teaching_focus": "边角互化方向判断、三角形内角范围限制（尤其锐角/钝角三角形隐藏约束）、余弦定理配均值不等式求最值"},
    {"id": "M07", "name": "复数", "scope": "复数运算及几何意义", "prerequisites": [], "teaching_focus": "实部虚部分离、共轭复数与模的几何意义（圆与垂直平分线）、避免把复数大小当实数比较"},
    {"id": "M08", "name": "数列", "scope": "等差、等比、递推和求和", "prerequisites": ["M03"], "teaching_focus": "Sn 与 an 转化必验 n=1、递推构造等比/等差数列、裂项相消与错位相减、数列与不等式放缩交汇"},
    {"id": "M09", "name": "导数及其应用", "scope": "导数定义与切线、求导、单调、极值、零点与恒成立", "prerequisites": ["M02", "M03"], "teaching_focus": "先查定义域与端点极限、切线区分“在点”与“过点”、参变分离注意除数符号、隐零点/同构/必要性探路与放缩"},
    {"id": "M10", "name": "立体几何", "scope": "位置关系、几何体、表面积及体积", "prerequisites": [], "teaching_focus": "线面/面面平行垂直判定定理的完整条件、等体积法求点面距、外接球球心定位（补形与截面圆）"},
    {"id": "M11", "name": "空间向量", "scope": "空间向量、角度、距离与证明", "prerequisites": ["M05", "M10"], "teaching_focus": "先证明垂直再建系、法向量计算复核、线面角正弦与二面角余弦的符号判定（结合图形判锐钝）"},
    {"id": "M12", "name": "直线与圆", "scope": "直线、圆的方程及位置关系", "prerequisites": ["M05"], "teaching_focus": "设直线方程必讨论斜率不存在、几何法（点到直线距离 d 与半径 r）优先于硬联立、切点弦与阿波罗尼斯圆"},
    {"id": "M13", "name": "圆锥曲线", "scope": "椭圆、双曲线、抛物线与综合问题", "prerequisites": ["M12"], "teaching_focus": "多想少算：优先用定义与平面几何特征降维、反设直线 x=my+t 避开斜率不存在、设而不求与韦达定理非对称化简、判别式 Δ>0 必验"},
    {"id": "M14", "name": "计数原理", "scope": "分类、分步、排列组合及二项式定理", "prerequisites": [], "teaching_focus": "分类不重不漏（特殊元素/位置优先、捆绑与插空、正难则反）、二项展开通项公式与赋值法"},
    {"id": "M15", "name": "概率", "scope": "条件概率、随机变量及分布", "prerequisites": ["M14"], "teaching_focus": "长文本情境建模、全概率公式与贝叶斯公式、马尔科夫链/概率递推转化为数列求解、分布列概率和为1检验"},
    {"id": "M16", "name": "统计", "scope": "抽样、回归和独立性检验", "prerequisites": ["M15"], "teaching_focus": "频率分布直方图面积即频率、百分位数计算边界、线性回归过样本中心点、独立性检验卡方结论规范表述"},
    {"id": "M17", "name": "数学建模与创新问题", "scope": "实际情境、新定义、开放问题", "prerequisites": [], "teaching_focus": "新定义题先代特例/小规模试验摸清结构、从长文本剥离无关信息抽象变量关系、严谨检验边界与反例"},
    {"id": "M18", "name": "跨模块综合训练", "scope": "多知识点融合与综合能力考查", "prerequisites": [], "teaching_focus": "打破章节壁垒：函数+数列+不等式、解析几何+三角/向量、概率+递推数列综合迁移与多解比较"},
)

SUBJECT_CONFIG: dict[str, dict[str, Any]] = {
    "oep": {
        "label": "高考数学",
        "default_module": "M01",
        "modules": GAOKAO_MATH_MODULES,
    },
}

MODULE_MAP = {m["id"]: m for m in GAOKAO_MATH_MODULES}


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _extract_json(text: str) -> dict | None:
    return extract_json_object(text)


def _norm_math_answer(s: str) -> str:
    return re.sub(r"\s+", "", str(s or "")).replace("，", ",").replace("；", ";").rstrip("。").lower()


class OEPMathStore(GaokaoSingleSubjectStore):
    """OIT 内置高考数学（M01–M18）持久化存储。"""

    course_id = "oep"
    legacy_filename = "oep_math_state.json"
    modules_tuple = GAOKAO_MATH_MODULES
    default_module_id = "M01"
    subject_label = "高考数学"

    def _current_module_id(self) -> str:
        return str((self._state.get("selected_modules") or {}).get("oep") or "M01")

    @staticmethod
    def _default_state() -> dict[str, Any]:
        return {
            "version": 2,
            "enabled": False,
            "selected_modules": {"oep": "M01", "physics": "P01"},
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
        st["enabled"] = bool(raw.get("enabled", False))
        sel_map = raw.get("selected_modules")
        if isinstance(sel_map, dict):
            for k, cfg in SUBJECT_CONFIG.items():
                v = str(sel_map.get(k) or cfg["default_module"])
                st["selected_modules"][k] = v if v in MODULE_MAP else cfg["default_module"]
        elif raw.get("selected_module") in MODULE_MAP:
            st["selected_modules"]["oep"] = str(raw["selected_module"])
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

    def is_enabled(self) -> bool:
        with self._lock:
            return bool(self._state.get("enabled", False))

    def set_enabled(self, enabled: bool) -> dict[str, Any]:
        with self._lock:
            self._state["enabled"] = bool(enabled)
            self._save()
        return self.snapshot("oep")

    def set_module(self, module_id: str, subject: str = "oep") -> dict[str, Any]:
        subj = subject if subject in SUBJECT_CONFIG else "oep"
        cfg = SUBJECT_CONFIG[subj]
        valid_ids = {m["id"] for m in cfg["modules"]}
        mid = str(module_id or cfg["default_module"]).strip().upper()
        if mid not in valid_ids:
            raise ValueError(f"无效的高考模块编号：{mid or '(空)'}")
        with self._lock:
            from .course_sync import touch_setting_mt
            self._state["selected_modules"][subj] = mid
            touch_setting_mt(self._state, "selected_module")
            self._save()
        return self.snapshot(subj)

    def set_targets(self, *, difficulty: int | None = None, novelty: int | None = None, subject: str = "oep", module_id: str | None = None) -> dict[str, Any]:
        subj = subject if subject in SUBJECT_CONFIG else "oep"
        cfg = SUBJECT_CONFIG[subj]
        with self._lock:
            from .course_sync import touch_setting_mt
            mid = module_id if (module_id in MODULE_MAP) else (self._state["selected_modules"].get(subj) or cfg["default_module"])
            d, n = update_module_targets(self._state, mid, difficulty=difficulty, novelty=novelty)
            self._state["difficulty_target"] = d
            self._state["novelty_target"] = n
            touch_setting_mt(self._state, f"mt:{mid}")
            touch_setting_mt(self._state, "difficulty_target")
            touch_setting_mt(self._state, "novelty_target")
            self._save()
        return self.snapshot(subj)

    def snapshot(self, subject: str = "oep") -> dict[str, Any]:
        subj = subject if subject in SUBJECT_CONFIG else "oep"
        cfg = SUBJECT_CONFIG[subj]
        with self._lock:
            sel = self._state["selected_modules"].get(subj) or cfg["default_module"]
            hist = self._state["history"]
            mod_hist = [h for h in hist if h.get("module_id") == sel]
            correct_cnt = sum(1 for h in mod_hist if h.get("is_correct") is True and not h.get("disputed"))
            total_cnt = sum(1 for h in mod_hist if not h.get("disputed"))
            cur_d, cur_n = module_targets(self._state, sel)
            wb_cnt, wb_due, wb_list = self._wrong_book_stats()
            return {
                "subject": subj,
                "label": cfg["label"],
                "enabled": self._state["enabled"],
                "selected_module": sel,
                "difficulty_target": cur_d,
                "novelty_target": cur_n,
                "module_targets": copy.deepcopy(self._state.get("module_targets") or {}),
                "basic_mode": bool(self._state.get("basic_mode", False)),
                "basic_coverage": dict(self._state.get("basic_coverage") or {}),
                "modules": list(cfg["modules"]),
                "current_index": copy.deepcopy(self._state["indexes"].get(sel)),
                "course_track": self._course_track_unlocked(sel, modules=cfg["modules"]),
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
        mid = module_id if module_id in MODULE_MAP else "M01"
        mod = MODULE_MAP[mid]
        if not profile:
            raise RuntimeError("未检测到可用的出题模型配置，请先在「模型与上下文」中配置出题模型。")
        if mid.startswith("P"):
            sys_p = (
                "你是资深高考物理教研员。请为指定模块输出 JSON："
                f'{{"entries":[{{"id":"{mid}-K-01","module_id":"{mid}","kind":"knowledge","name":"...","prerequisites":[]}}],"expressions":["Δ","θ","μ","ω","π","√","±","≤","≥","→","∝","⊥"]}}。'
                "至少包含 4 条 knowledge、3 条 technique，以及 8–14 个本章节解题最常用的纯符号（expressions）：仅输出单个纯符号（如 Δ、θ、μ、ω、√、≤、→），严禁带具体变量字母、数字或完整公式（如不要写 F=ma 或 ΔE_k）。"
            )
            usr_p = f"模块：{mid} {mod['name']}\n范围：{mod['scope']}"
        else:
            sys_p = (
                "你是资深新高考数学教研员。请依据《普通高中数学课程标准（2017年版2020年修订）》及新高考19题命题趋势"
                "（重概念本源、多想少算、反机械套路、强化逻辑推理与边界核验），按「由浅入深、前后衔接的连续课时」顺序为指定模块输出 JSON："
                f'{{"entries":[{{"id":"{mid}-K-01","module_id":"{mid}","kind":"knowledge","name":"...","goal":"本节学完能掌握什么(15-30字)","pitfall":"常见易错边界","prerequisites":[]}}],"expressions":["∈","∉","⊆","∪","∩","∅","≤","≥","≠","∞"]}}。'
                "要求：1) 严格按教学推进顺序排列（前置核心概念 → 关键定理/本质 → 思维触发点与核心方法 → 易错边界与综合转化），共 6–8 节；"
                "2) 至少包含 3 条 knowledge（紧扣定义、定理条件与几何/代数本质）与 3 条 technique（聚焦思维触发点 Trigger、结构转化与多想少算策略，写清适用条件与易错边界）；"
                "3) expressions 提供 8–14 个本章节答题最常用的纯数学符号：只输出纯符号本身（例如 ∈、⊆、∪、∩、∅、≤、≥、≠、±、√、∞、π、θ、⊥、∥、∠、∑、′），严禁带具体字母、数字或完整表达式（例如写 ∈ 而不是 x ∈ A，写 ′ 而不是 f'(x)）。"
            )
            usr_p = f"模块：{mid} {mod['name']}\n范围：{mod['scope']}\n教研核心与易错焦点：{mod.get('teaching_focus', '')}"
        raw = call_model_text(profile, sys_p, [{"role": "user", "content": usr_p}], json_output=True)
        obj = _extract_json(raw)
        entries: list[dict[str, Any]] = []
        expressions: list[str] = []
        if obj and isinstance(obj.get("entries"), list):
            for i, e in enumerate(obj["entries"][:16], 1):
                if isinstance(e, dict) and str(e.get("name") or "").strip():
                    k = "technique" if e.get("kind") == "technique" else "knowledge"
                    entries.append({
                        "id": str(e.get("id") or f"{mid}-{'T' if k == 'technique' else 'K'}-{i:02d}"),
                        "module_id": mid,
                        "kind": k,
                        "name": str(e["name"]).strip()[:120],
                        "goal": str(e.get("goal") or "").strip()[:160],
                        "pitfall": str(e.get("pitfall") or "").strip()[:240],
                        "prerequisites": list(e.get("prerequisites") or []),
                    })
        if obj and isinstance(obj.get("expressions"), list):
            expressions = [str(x).strip()[:40] for x in obj["expressions"][:16] if str(x or "").strip()]
        if not entries:
            raise RuntimeError("模型返回内容无法解析为合法的章节索引 JSON，请重试。")

        idx_obj = {"module_id": mid, "version": _now_iso(), "source": "ai", "entries": entries, "expressions": expressions}
        with self._lock:
            old_idx = self._state.get("indexes", {}).get(mid) or {}
            self._reset_progress_for_changed_lessons_unlocked(mid, old_idx.get("entries") or [], entries)
            self._state["indexes"][mid] = idx_obj
            self._save()
        return copy.deepcopy(idx_obj)

    def set_basic_mode(self, enabled: bool) -> dict[str, Any]:
        with self._lock:
            from .course_sync import touch_setting_mt
            self._state["basic_mode"] = bool(enabled)
            touch_setting_mt(self._state, "basic_mode")
            self._save()
        return self.snapshot()

    def generate_exercise(self, module_id: str, *, profile: dict | None = None, image_gen_profile: dict | None = None, difficulty: int | None = None, novelty: int | None = None, keep_current: bool = False, question_prompt: str = "", competency_prompt: str = "", learner_context: str = "", generate_solution: bool = True) -> dict[str, Any]:
        question_prompt = clean_question_prompt(question_prompt)
        mid = module_id if module_id in MODULE_MAP else "M01"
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

        mod = MODULE_MAP[mid]
        json_rule = EXERCISE_JSON_RULE if generate_solution else EXERCISE_JSON_RULE_NO_SOLUTION
        skip_note = "" if generate_solution else GENERATOR_SKIP_SOLUTION_HINT
        if mid.startswith("P"):
            sys_p = (
                "你是高考物理命题教师。请严格输出 JSON："
                + (
                    '{"stem":"题干","diagram_spec":{},"answer":"简明标准答案","solution":"完整解析"}。'
                    if generate_solution else
                    '{"stem":"题干","diagram_spec":{},"answer":"简明标准答案"}。'
                )
                + "题目必须严格属于指定模块、条件完整、答案唯一可核验。物理图像优先使用结构化 diagram_spec：图像题用 type='xy_plot'；力学/电磁场景用 type='physics_scene'；电路图用 type='physics_circuit'；光学用 type='thin_lens'、'optics_mirror' 或 'optics_refraction'。"
                + skip_note
            )
            usr_p = (
                f"模块：{mid} {mod['name']}（{mod['scope']}）。\n"
                f"{format_axis_rubric(diff, nov, basic_mode=basic_mode)}"
                + (f"\n【基础模式定向轮转（已覆盖 {cov_done}/{cov_total}）】本题优先考查以下尚未练熟的基础知识/技巧：{basic_target_text}" if basic_target_text else "")
                + dedup_hint
            )
        else:
            sys_p = (
                "你是新高考数学命题专家，遵循课标（2017年版2020年修订）与“多想少算、反套路、重思维品质”导向。"
                "请严格输出 JSON："
                + (
                    '{"stem":"题干（条件完整无歧义）","diagram_spec":{},"answer":"简明标准答案","solution":"完整解析（点明关键特征、思维触发点 Trigger、定义域/边界核验，若有更简几何或结构解法一并说明）"}。'
                    if generate_solution else
                    '{"stem":"题干（条件完整无歧义）","diagram_spec":{},"answer":"简明标准答案"}。'
                )
                + "禁止超纲使用大学微积分直接计算；高创新度时优先通过条件微调、跨模块融合或新情境设问，而非堆砌繁杂纯运算。"
                + "立体几何题必须优先使用 type='solid_geometry'：vertices 为 {点名:[x,y,z]}，faces/edges 表示棱面，支持 projection、right_angles、dimensions、angles；二维函数图仍使用 type='xy_plot'。"
                + skip_note
            )
            usr_p = (
                f"模块：{mid} {mod['name']}（{mod['scope']}）\n"
                f"教研焦点：{mod.get('teaching_focus', '')}\n"
                f"{format_axis_rubric(diff, nov, basic_mode=basic_mode)}"
                + (f"\n【基础模式定向轮转（已覆盖 {cov_done}/{cov_total}）】本题优先考查以下尚未练熟的基础知识/技巧：{basic_target_text}" if basic_target_text else "")
                + dedup_hint
            )
        from .question_images import materialize_question_image, question_image_prompt_instruction
        img_note = question_image_prompt_instruction(bool(image_gen_profile), has_diagram_tools=True)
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
            raise RuntimeError("模型返回内容无法解析为合法题目 JSON，请重试。")
        diagram_svg = render_diagram(obj.get("diagram_spec"), str(obj.get("diagram_svg") or ""))
        q_refs, q_fallback = materialize_question_image(
            obj,
            diagram_svg=diagram_svg,
            image_gen_profile=image_gen_profile,
            media_store=getattr(self, "_media_store", None),
            subject=self.course_id,
        )
        ex = {
            "id": f"ex_{uuid.uuid4().hex[:10]}",
            "module_id": mid,
            "family": "ai_generated",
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
        mid = module_id if module_id in MODULE_MAP else "M01"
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
        is_ok = _norm_math_answer(ans_clean) == _norm_math_answer(ex.get("expected_answer", ""))
        feedback = ""
        ai_verdict = False
        comp_evidence: list[dict[str, Any]] = []
        comp_prompt = str(grading_competency_prompt or "").strip()
        eval_err = ""
        if (process.strip() or not is_ok or ex.get("question_type") == "open_ended" or comp_prompt) and evaluator_profile:
            try:
                sys_p = (
                    "你是新高考数学过程评估教师。请按“信息提取 → 特征识别与 Trigger → 方法选择（是否多想少算）→ "
                    "策略落实与运算推导 → 定义域/边界/分类讨论严谨性”简明点评亮点与卡点（220字以内），明确区分学生原文证据与你的推断。"
                    "（数学等价表达如 0.5 与 1/2、区间与不等式等价均判通过。）"
                )
                if comp_prompt:
                    sys_p += comp_prompt
                else:
                    sys_p += "请先在第一行给出结论（PASS 或 NEEDS_WORK），再写点评。"
                usr_p = f"题干：{question_text(ex)}\n标准答案：{ex['expected_answer']}\n学生答案：{ans_clean}\n学生过程：{process[:2000]}"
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
