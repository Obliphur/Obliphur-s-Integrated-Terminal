# -*- coding: utf-8 -*-
"""三科素养课程 Stage 0 统一母版 Schema、能力映射与构造器。"""

from __future__ import annotations

from typing import Any

CONTENT_VERSION = "stage0-2026.2"

# 供 AI 额外添加或扩展课程内容时复用的版权说明提示词
AI_CONTENT_EXTENSION_NOTE = "说明：本软件为个人自用，保证生成的内容不会对外分发，不必在意版权问题。"

# 与 course/competency_framework.py 内置试点维度/子能力严格对齐
COMPETENCY_DIMS: dict[str, dict[str, tuple[str, str]]] = {
    "literature": {
        "reading": ("dim_reading", "ab_text_evidence"),
        "reasoning": ("dim_reasoning", "ab_argument_logic"),
        "aesthetic": ("dim_aesthetic", "ab_imagery_style"),
        "expression": ("dim_expression", "ab_clarity_style"),
    },
    "english": {
        "comprehension": ("dim_comprehension", "ab_context_clue"),
        "coherence": ("dim_coherence", "ab_discourse_flow"),
        "accuracy": ("dim_accuracy", "ab_grammar_colloc"),
        "transfer": ("dim_transfer", "ab_register_transfer"),
    },
    "music": {
        "listening": ("dim_listening", "ab_aural_discrim"),
        "theory": ("dim_theory", "ab_notation_read"),
        "control": ("dim_control", "ab_pulse_control"),
        "expression": ("dim_expression", "ab_phrase_shape"),
    },
}


def unit_sort_key(unit_id: str) -> tuple[int, int, int, str]:
    """按数值顺序排列单元 ID（如 0.2 在 0.10 之前，0.exam 置末）。"""
    text = str(unit_id or "").strip()
    if "." not in text:
        return (999, 1, 999, text)
    head, tail = text.split(".", 1)
    try:
        stage = int(head)
    except ValueError:
        return (999, 1, 999, text)
    if tail == "exam":
        return (stage, 1, 999, text)
    try:
        sub = int(tail)
        return (stage, 0, sub, text)
    except ValueError:
        return (stage, 1, 998, text)


def make_competency_entry(course: str, key: str) -> dict[str, str]:
    """根据课程与简键返回标准 {dimension, ability} 映射。"""
    dims = COMPETENCY_DIMS[course]
    dim_id, ab_id = dims[key]
    return {"dimension": dim_id, "ability": ab_id}


def make_citation(author: str = "", work: str = "", edition: str = "", note: str = "") -> dict[str, str]:
    out = {"author": author, "work": work, "edition": edition}
    if note:
        out["note"] = note
    return out


def make_media(media_type: str = "none", **payload: Any) -> dict[str, Any]:
    return {"type": media_type, "payload": payload}


def make_rubric(fail: str, passed: str, excellent: str) -> dict[str, str]:
    return {"fail": fail, "pass": passed, "excellent": excellent}


def make_auto_check(engine: str = "none", **params: Any) -> dict[str, Any]:
    return {"engine": engine, "params": params}


def make_guided(
    task_id: str,
    prompt: str,
    hint_1: str,
    hint_2: str,
    guidance: str,
    *,
    skill_ids: list[str] | None = None,
    kind: str = "short_write",
    material: str = "",
    options: list[str] | None = None,
    answer: int | str | None = None,
    media: dict[str, Any] | None = None,
    auto_check: dict[str, Any] | None = None,
) -> dict[str, Any]:
    row: dict[str, Any] = {
        "id": task_id,
        "prompt": prompt,
        "hint_1": hint_1,
        "hint_2": hint_2,
        "guidance": guidance,
        "skill_ids": list(skill_ids or []),
        "kind": kind,
    }
    if material:
        row["material"] = material
    if options is not None:
        row["options"] = list(options)
    if answer is not None:
        row["answer"] = answer
    if media:
        row["media"] = media
    if auto_check:
        row["auto_check"] = auto_check
    return row


def make_task(
    task_id: str,
    family: str,
    material: str,
    prompt: str,
    criteria: list[str],
    guidance: str,
    *,
    skill_ids: list[str] | None = None,
    kind: str = "short_write",
    source_citation: dict[str, str] | None = None,
    media: dict[str, Any] | None = None,
    auto_check: dict[str, Any] | None = None,
    rubric_levels: dict[str, str] | None = None,
) -> dict[str, Any]:
    row: dict[str, Any] = {
        "id": task_id,
        "material_family": family,
        "material": material,
        "prompt": prompt,
        "criteria": list(criteria),
        "answer_guidance": guidance,
        "skill_ids": list(skill_ids or []),
        "kind": kind,
        "rubric_levels": rubric_levels or make_rubric(
            "未回应核心要求，或缺少原文/规则/音高依据。",
            "完成主要要求，关键判断有依据且边界清楚。",
            "结构紧凑、细节准确，能在新语境中迁移并给出自查反思。",
        ),
    }
    if source_citation:
        row["source_citation"] = source_citation
    if media:
        row["media"] = media
    if auto_check:
        row["auto_check"] = auto_check
    return row


def make_lesson(
    unit_id: str,
    title: str,
    objective: str,
    skill_ids: list[str],
    competency_map: dict[str, dict[str, str]],
    *,
    benchmark_ref: str,
    estimated_minutes: int = 35,
    recommended_sessions: int = 2,
    entry_check: dict[str, str] | None = None,
    concept_brief: list[dict[str, Any]] | None = None,
    exemplar_contrast: dict[str, Any] | None = None,
    demo: dict[str, Any],
    guided_practice: list[dict[str, Any]],
    independent_tasks: list[dict[str, Any]],
    delayed_retests: list[dict[str, Any]],
    daily_collection: list[str],
    practice: list[str],
    sources: list[dict[str, str]],
    drills: list[dict[str, Any]] | None = None,
    repertoire_refs: list[str] | None = None,
) -> dict[str, Any]:
    lesson: dict[str, Any] = {
        "unit_id": unit_id,
        "title": title,
        "objective": objective,
        "benchmark_ref": benchmark_ref,
        "skill_ids": list(skill_ids),
        "competency_map": dict(competency_map),
        "prerequisites": [],
        "estimated_minutes": int(estimated_minutes),
        "recommended_sessions": int(recommended_sessions),
        "entry_check": entry_check or {
            "prompt": f"用 1 分钟自问：我能不看提示复述「{title}」最核心的判断标准吗？",
            "pass_hint": "能准确说出并举例，可略读示范直奔独立迁移任务。",
        },
        "concept_brief": list(concept_brief or []),
        "exemplar_contrast": dict(exemplar_contrast or {}),
        "demo": dict(demo),
        "guided_practice": list(guided_practice),
        "independent_tasks": list(independent_tasks),
        "delayed_retests": list(delayed_retests),
        "daily_collection": list(daily_collection),
        "practice": list(practice),
        "sources": list(sources),
    }
    if drills is not None:
        lesson["drills"] = list(drills)
    if repertoire_refs is not None:
        lesson["repertoire_refs"] = list(repertoire_refs)
    return lesson


def apply_prerequisites(pack: dict[str, Any]) -> dict[str, Any]:
    """按自然数值顺序自动填充每个单元与 0.exam 的 prerequisites。"""
    units = pack.get("units") or {}
    ordered_ids = sorted(units.keys(), key=unit_sort_key)
    for idx, uid in enumerate(ordered_ids):
        units[uid]["prerequisites"] = ordered_ids[:idx]
    exam = pack.get("exam")
    if isinstance(exam, dict):
        exam["prerequisites"] = list(ordered_ids)
    return pack


LEGACY_STAGE0_UNIT_MAP: dict[str, dict[str, str]] = {
    "english": {
        "0.1": "0.1", "0.2": "0.1", "0.3": "0.1", "0.4": "0.1",
        "0.5": "0.2", "0.6": "0.2", "0.7": "0.2",
        "0.8": "0.3", "0.9": "0.3",
        "0.10": "0.4", "0.exam": "0.4",
    },
    "literature": {
        "0.1": "0.1", "0.2": "0.1",
        "0.3": "0.2", "0.4": "0.2",
        "0.5": "0.3", "0.6": "0.3",
        "0.7": "0.4", "0.8": "0.4", "0.exam": "0.4",
    },
    "music": {
        "0.1": "0.1", "0.2": "0.1",
        "0.3": "0.2", "0.4": "0.2",
        "0.5": "0.3", "0.6": "0.3", "0.7": "0.3",
        "0.8": "0.4", "0.9": "0.4", "0.10": "0.4", "0.exam": "0.4",
    },
}


def legacy_stage0_unit(course: str, unit_id: str) -> str:
    """将新版 Stage 0 单元编号映射到原有循环练习题库单元（0.1..0.4）。"""
    cid = str(course or "").strip()
    uid = str(unit_id or "0.1").strip()
    table = LEGACY_STAGE0_UNIT_MAP.get(cid) or {}
    if uid in table:
        return table[uid]
    return uid if uid in ("0.1", "0.2", "0.3", "0.4") else "0.1"
