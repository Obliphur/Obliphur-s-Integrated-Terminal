# -*- coding: utf-8 -*-
"""三科素养课程 Stage 0 强校验器：结构、连续性、唯一性、技能覆盖与三档量表。"""

from __future__ import annotations

from typing import Any

from .schema import COMPETENCY_DIMS, unit_sort_key


def _valid_competency_entry(course: str, entry: Any) -> bool:
    if not isinstance(entry, dict):
        return False
    valid_pairs = set(COMPETENCY_DIMS.get(course, {}).values())
    return (str(entry.get("dimension") or ""), str(entry.get("ability") or "")) in valid_pairs


def validate_stage0_content(stage0_content: dict[str, dict[str, Any]]) -> list[str]:
    """检查三科 Stage 0 的闭环字段、数值连续性、素材家族唯一性、技能覆盖与 rubric_levels。"""
    errors: list[str] = []
    expected_courses = ("literature", "music", "english")
    for course in expected_courses:
        if course not in stage0_content:
            errors.append(f"缺少课程：{course}")

    for course, data in stage0_content.items():
        if not isinstance(data, dict):
            errors.append(f"{course} 数据必须是字典")
            continue
        units = data.get("units") or {}
        ordered_ids = sorted(units.keys(), key=unit_sort_key)
        expected_ids = [f"0.{i}" for i in range(1, len(ordered_ids) + 1)]
        if len(ordered_ids) < 8:
            errors.append(f"{course} 单元数量过少（至少 8 个，当前 {len(ordered_ids)} 个）")
        if ordered_ids != expected_ids:
            errors.append(f"{course} 单元 ID 未按 0.1..0.N 连续排列：{ordered_ids}")

        rows: list[tuple[str, dict[str, Any]]] = [(uid, units[uid]) for uid in ordered_ids]
        exam = data.get("exam") or {}
        rows.append(("0.exam", exam))
        seen_ids: set[str] = set()

        for uid, row in rows:
            if not isinstance(row, dict):
                errors.append(f"{course}/{uid} 必须是字典")
                continue
            if row.get("unit_id") != uid:
                errors.append(f"{course}/{uid} 单元 ID 不一致")
            if not isinstance(row.get("prerequisites"), list):
                errors.append(f"{course}/{uid} prerequisites 必须为列表")
            if not str(row.get("objective") or row.get("title") or "").strip():
                errors.append(f"{course}/{uid} 缺少目标或标题")
            if not row.get("sources"):
                errors.append(f"{course}/{uid} 缺少 sources")

            skills = [str(s) for s in (row.get("skill_ids") or []) if s]
            if not skills:
                errors.append(f"{course}/{uid} 缺少 skill_ids")

            comp_map = row.get("competency_map") or {}
            if not isinstance(comp_map, dict):
                errors.append(f"{course}/{uid} competency_map 必须是字典")
            else:
                for sid in skills:
                    if not _valid_competency_entry(course, comp_map.get(sid)):
                        errors.append(f"{course}/{uid} 技能 {sid} 缺少有效的 competency_map 映射")

            if uid != "0.exam":
                for field in (
                    "benchmark_ref",
                    "entry_check",
                    "concept_brief",
                    "exemplar_contrast",
                    "demo",
                    "guided_practice",
                    "independent_tasks",
                    "delayed_retests",
                    "daily_collection",
                    "practice",
                ):
                    if not row.get(field):
                        errors.append(f"{course}/{uid} 缺少 {field}")
                ec = row.get("exemplar_contrast") or {}
                if isinstance(ec, dict):
                    for k in ("weak", "strong", "shifts"):
                        if not ec.get(k):
                            errors.append(f"{course}/{uid} exemplar_contrast 缺少 {k}")

            # 校验任务家族与全局任务 ID 唯一性（含 0.exam 的 delayed_retests！）
            covered_skills: set[str] = set()
            for field in ("guided_practice", "independent_tasks", "delayed_retests"):
                tasks = row.get(field) or []
                if uid == "0.exam" and field == "guided_practice":
                    continue
                if field in ("independent_tasks", "delayed_retests"):
                    families = [str(t.get("material_family") or "").strip() for t in tasks if isinstance(t, dict)]
                    if len(tasks) < 2 or any(not f for f in families) or len(set(families)) != len(families):
                        errors.append(f"{course}/{uid} {field} 必须包含至少两个不同且非空的素材家族")
                for task in tasks:
                    if not isinstance(task, dict):
                        errors.append(f"{course}/{uid} {field} 含非字典项")
                        continue
                    tid = str(task.get("id") or "").strip()
                    if not tid or tid in seen_ids:
                        errors.append(f"{course}/{uid} 存在空或重复任务 ID：{tid}")
                    seen_ids.add(tid)
                    for sid in (task.get("skill_ids") or []):
                        covered_skills.add(str(sid))
                    if field in ("independent_tasks", "delayed_retests"):
                        rubric = task.get("rubric_levels") or {}
                        if not all(str(rubric.get(k) or "").strip() for k in ("fail", "pass", "excellent")):
                            errors.append(f"{course}/{uid}/{tid} rubric_levels 缺少 fail/pass/excellent")
                    chk = task.get("auto_check") or {}
                    if isinstance(chk, dict) and chk.get("engine") == "midi_take":
                        params = chk.get("params") or {}
                        if not (params.get("notes") or []) or float(params.get("bpm") or 0) <= 0:
                            errors.append(f"{course}/{uid}/{tid} midi_take 缺少有效 notes 或 bpm")

            # 确保单元声明的每个技能在当前单元练习/独立/复测中至少被覆盖一次
            if uid != "0.exam":
                uncovered = [sid for sid in skills if sid not in covered_skills]
                if uncovered:
                    errors.append(f"{course}/{uid} 以下技能未在练习或任务中被覆盖：{uncovered}")

    return errors
