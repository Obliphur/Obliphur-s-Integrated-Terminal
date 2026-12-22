# -*- coding: utf-8 -*-
"""三科素养课程通用练习规约、8 种训练模式与回访策略。

职责：
1. 定义统一的 8 种训练模式枚举（revisit / redo / similar / variant / targeted_weak / stretch / mixed / delayed_novel），
   以及每种模式对证据口径、辅助/独立标记与防重复的默认规则。
2. 直接从新版 STAGE0_CONTENT[course]["units"][unit_id]（及 0.exam 或后续 Stage 1–4 单元）
   抽取统一的教学规约 dict，彻底替代旧版 legacy_stage0_unit() 的硬折叠映射。
3. 为三科的 AI 生成器与程序化引擎提供同源的单元目标、技能列表、难易边界、
   允许范围与薄弱项筛选约束，并可导出至 Android 端共享 JSON 资源。
"""

from __future__ import annotations

import copy
from typing import Any

PRACTICE_MODES: dict[str, dict[str, Any]] = {
    "revisit": {
        "id": "revisit",
        "label": "重温讲解",
        "desc": "重读概念讲解、示范与正反例对照，不计分。",
        "effective_mode": "practice",
        "record_evidence": False,
        "requires_novel_material": False,
        "allow_hints": True,
        "uses_ai": False,
    },
    "redo": {
        "id": "redo",
        "label": "重做原题",
        "desc": "重做本单元原题并保留修订历史，不覆盖首次原稿。",
        "effective_mode": "practice",
        "record_evidence": True,
        "requires_novel_material": False,
        "allow_hints": True,
        "uses_ai": False,
    },
    "similar": {
        "id": "similar",
        "label": "同类练习",
        "desc": "锁定当前单元知识点与难度，替换全新素材或题目。",
        "effective_mode": "test",
        "record_evidence": True,
        "requires_novel_material": True,
        "allow_hints": False,
        "uses_ai": True,
    },
    "variant": {
        "id": "variant",
        "label": "变式迁移",
        "desc": "改变情境、体裁或考查角度，检验迁移能力。",
        "effective_mode": "variant",
        "record_evidence": True,
        "requires_novel_material": True,
        "allow_hints": False,
        "uses_ai": True,
    },
    "targeted_weak": {
        "id": "targeted_weak",
        "label": "针对补弱",
        "desc": "围绕历史错因、薄弱技能与未达标要点定向出题。",
        "effective_mode": "practice",
        "record_evidence": True,
        "requires_novel_material": True,
        "allow_hints": True,
        "uses_ai": True,
    },
    "stretch": {
        "id": "stretch",
        "label": "难度拔高",
        "desc": "在当前单元知识边界内增加复杂度，不越级引入未学概念。",
        "effective_mode": "variant",
        "record_evidence": True,
        "requires_novel_material": True,
        "allow_hints": False,
        "uses_ai": True,
    },
    "mixed": {
        "id": "mixed",
        "label": "综合串联",
        "desc": "串联当前单元与已学先修单元的技能进行综合训练。",
        "effective_mode": "variant",
        "record_evidence": True,
        "requires_novel_material": True,
        "allow_hints": False,
        "uses_ai": True,
    },
    "delayed_novel": {
        "id": "delayed_novel",
        "label": "陌生复测",
        "desc": "使用全新陌生素材家族检验长期保持。",
        "effective_mode": "review",
        "record_evidence": True,
        "requires_novel_material": True,
        "allow_hints": False,
        "uses_ai": True,
    },
}

PRACTICE_MODE_ORDER: tuple[str, ...] = (
    "similar",
    "variant",
    "targeted_weak",
    "stretch",
    "mixed",
    "delayed_novel",
    "revisit",
    "redo",
)

# 音乐 Stage 0 零基础建议分次实操熟练时长（分钟）与建议练习次数
# study_minutes 沿用内容包 estimated_minutes（首学浏览/示范/引导）；
# practice_minutes 反映从零基础达到独立稳定完成所需的分次实操时间。
_MUSIC_STAGE0_PRACTICE_EST: dict[str, tuple[int, int]] = {
    "0.1": (90, 4),
    "0.2": (120, 5),
    "0.3": (150, 6),
    "0.4": (150, 6),
    "0.5": (150, 6),
    "0.6": (180, 7),
    "0.7": (150, 6),
    "0.8": (180, 7),
    "0.9": (180, 7),
    "0.10": (240, 8),
    "0.exam": (90, 3),
}

_LIT_STAGE0_PRACTICE_EST: dict[str, tuple[int, int]] = {
    "0.1": (60, 3),
    "0.2": (60, 3),
    "0.3": (75, 3),
    "0.4": (75, 3),
    "0.5": (75, 3),
    "0.6": (90, 4),
    "0.7": (90, 4),
    "0.8": (105, 4),
    "0.exam": (60, 2),
}

_ENG_STAGE0_PRACTICE_EST: dict[str, tuple[int, int]] = {
    "0.1": (60, 3),
    "0.2": (60, 3),
    "0.3": (60, 3),
    "0.4": (75, 3),
    "0.5": (60, 3),
    "0.6": (75, 3),
    "0.7": (75, 3),
    "0.8": (75, 3),
    "0.9": (90, 4),
    "0.10": (75, 3),
    "0.exam": (60, 2),
}


def practice_duration_profile(course: str, unit_id: str, study_minutes: int, recommended_sessions: int = 2) -> dict[str, int]:
    """拆分首学时长（study_minutes）与零基础练熟建议总时长（practice_minutes）。"""
    cid = str(course or "").strip()
    uid = str(unit_id or "0.1").strip()
    table = {
        "music": _MUSIC_STAGE0_PRACTICE_EST,
        "literature": _LIT_STAGE0_PRACTICE_EST,
        "english": _ENG_STAGE0_PRACTICE_EST,
    }.get(cid, {})
    study = max(15, int(study_minutes or 35))
    if uid in table:
        prac, prac_sessions = table[uid]
    else:
        mult = 3.2 if cid == "music" else 2.0
        prac = int(round(study * mult / 15.0) * 15)
        prac_sessions = max(int(recommended_sessions or 2), 3 if cid == "music" else 2)
    return {
        "study_minutes": study,
        "practice_minutes": int(prac),
        "recommended_sessions": int(recommended_sessions or 2),
        "recommended_practice_sessions": int(prac_sessions),
    }


def normalize_practice_mode(mode: str | None, *, default: str = "similar") -> str:
    """将请求中的训练模式归一化到 8 种标准模式之一。"""
    key = str(mode or "").strip().lower()
    if key in PRACTICE_MODES:
        return key
    aliases = {
        "lesson": "similar",
        "loop": "similar",
        "practice": "similar",
        "exam": "delayed_novel",
        "retest": "delayed_novel",
        "review": "delayed_novel",
        "weak": "targeted_weak",
        "hard": "stretch",
        "harder": "stretch",
        "synth": "mixed",
        "comprehensive": "mixed",
    }
    return aliases.get(key, default if default in PRACTICE_MODES else "similar")


def get_practice_mode_meta(mode: str | None) -> dict[str, Any]:
    """获取指定训练模式的元信息副本。"""
    return copy.deepcopy(PRACTICE_MODES[normalize_practice_mode(mode)])


def list_practice_modes() -> list[dict[str, Any]]:
    """按推荐展示顺序返回 8 种训练模式清单。"""
    return [copy.deepcopy(PRACTICE_MODES[k]) for k in PRACTICE_MODE_ORDER]


def _extract_concept_titles(lesson: dict[str, Any]) -> list[str]:
    out: list[str] = []
    for item in lesson.get("concept_brief") or []:
        if isinstance(item, dict):
            t = str(item.get("title") or "").strip()
            if t:
                out.append(t)
    return out[:6]


def _extract_contrast_summary(lesson: dict[str, Any]) -> dict[str, Any]:
    ec = lesson.get("exemplar_contrast")
    if not isinstance(ec, dict):
        return {}
    return {
        "title": str(ec.get("title") or "").strip(),
        "shifts": [str(s).strip() for s in (ec.get("shifts") or []) if str(s).strip()][:5],
    }


def _extract_material_families(lesson: dict[str, Any]) -> list[str]:
    fams: list[str] = []
    for field in ("independent_tasks", "delayed_retests"):
        for task in lesson.get(field) or []:
            if isinstance(task, dict):
                f = str(task.get("material_family") or "").strip()
                if f and f not in fams:
                    fams.append(f)
    return fams


def _extract_rubric_summary(lesson: dict[str, Any]) -> dict[str, str]:
    for field in ("independent_tasks", "delayed_retests"):
        for task in lesson.get(field) or []:
            if isinstance(task, dict) and isinstance(task.get("rubric_levels"), dict):
                rub = task["rubric_levels"]
                if any(str(rub.get(k) or "").strip() for k in ("fail", "pass", "excellent")):
                    return {
                        k: str(rub.get(k) or "").strip()[:180]
                        for k in ("fail", "pass", "excellent")
                    }
    return {}


def _stage0_unit_allowed_range(course: str, unit_id: str) -> dict[str, Any]:
    """返回 Stage 0 各单元的知识边界白名单，防止 AI/程序生成越级超纲。"""
    cid = str(course or "").strip()
    uid = str(unit_id or "0.1").strip()
    if cid == "music":
        music_ranges: dict[str, dict[str, Any]] = {
            "0.1": {"clef": "treble", "time_sigs": ["4/4"], "key": "C_maj", "rh_range": [60, 67], "lh_range": [], "rhythm": "basic", "bpm": [54, 66], "forbid": ["accidentals", "triads", "eighth", "dotted", "bass_clef", "two_hands"], "task_types": ["note_id", "keyboard", "rhythm_tap", "sight_reading"]},
            "0.2": {"clef": "treble", "time_sigs": ["4/4"], "key": "C_maj", "rh_range": [60, 67], "lh_range": [], "rhythm": "basic", "bpm": [58, 72], "forbid": ["accidentals", "triads", "eighth", "dotted", "bass_clef", "two_hands"], "task_types": ["rhythm_tap", "note_values", "sight_reading", "ear_rhythm"]},
            "0.3": {"clef": "treble", "time_sigs": ["4/4"], "key": "C_maj", "rh_range": [60, 79], "lh_range": [], "rhythm": "basic", "bpm": [60, 72], "forbid": ["accidentals", "triads", "dotted", "bass_clef", "two_hands"], "task_types": ["staff_treble", "ear_step_skip", "sight_reading", "melody_playback"]},
            "0.4": {"clef": "treble", "time_sigs": ["2/4", "3/4", "4/4"], "key": "C_maj", "rh_range": [60, 76], "lh_range": [], "rhythm": "eighth", "bpm": [60, 76], "forbid": ["accidentals", "triads", "dotted", "bass_clef", "two_hands"], "task_types": ["rhythm_tap", "articulation", "sight_reading", "ear_rhythm"]},
            "0.5": {"clef": "grand", "time_sigs": ["4/4", "3/4"], "key": "C_maj", "rh_range": [60, 74], "lh_range": [48, 60], "rhythm": "basic", "bpm": [60, 74], "forbid": ["accidentals", "triads", "dotted", "simultaneous_two_hands"], "task_types": ["staff_bass", "grand_alternating", "sight_reading", "ear_direction"]},
            "0.6": {"clef": "grand", "time_sigs": ["4/4"], "key": "C_maj", "rh_range": [60, 74], "lh_range": [48, 60], "rhythm": "basic", "bpm": [58, 72], "forbid": ["triads", "dotted"], "task_types": ["accidentals", "half_whole", "c_major_scale", "sight_reading"]},
            "0.7": {"clef": "grand", "time_sigs": ["3/4", "4/4"], "key": "C_maj", "rh_range": [60, 76], "lh_range": [48, 60], "rhythm": "dotted", "bpm": [60, 76], "forbid": ["seventh_chords", "modulation"], "task_types": ["dotted_rhythm", "dynamics", "rhythm_tap", "sight_reading"]},
            "0.8": {"clef": "grand", "time_sigs": ["4/4"], "key": "C_maj", "rh_range": [60, 76], "lh_range": [48, 60], "rhythm": "basic", "bpm": [60, 74], "forbid": ["seventh_chords", "modulation"], "task_types": ["interval_theory", "ear_interval", "melody_playback", "sight_reading"]},
            "0.9": {"clef": "grand", "time_sigs": ["4/4", "3/4"], "key": "C_maj", "rh_range": [60, 76], "lh_range": [48, 60], "rhythm": "basic", "bpm": [60, 74], "forbid": ["seventh_chords", "modulation"], "task_types": ["triads", "harmony_improv", "ear_triad", "sight_reading"]},
            "0.10": {"clef": "grand", "time_sigs": ["3/4", "4/4"], "key": "C_maj", "rh_range": [60, 76], "lh_range": [48, 60], "rhythm": "eighth", "bpm": [62, 78], "forbid": ["seventh_chords", "modulation"], "task_types": ["two_hand_sync", "voice_balance", "harmony_improv", "fingering_interpretation", "sight_reading"]},
            "0.exam": {"clef": "grand", "time_sigs": ["3/4", "4/4"], "key": "C_maj", "rh_range": [60, 76], "lh_range": [48, 60], "rhythm": "dotted", "bpm": [62, 76], "forbid": ["seventh_chords", "modulation"], "task_types": ["sight_reading", "two_hand_sync", "interval_theory", "triads", "ear_interval"]},
        }
        return copy.deepcopy(music_ranges.get(uid, music_ranges["0.10"]))
    if cid == "literature":
        return {
            "length_chars": [220, 420],
            "task_types": ["close_reading", "paired_comparison", "imitation_rewrite", "short_critique"],
            "genres": ["fiction", "essay", "nonfiction", "documentary", "classic", "free"],
            "needs_human_review_for": ["classical_translation", "direct_quote_accuracy"],
        }
    if cid == "english":
        return {
            "cefr": "A2-B1",
            "min_words": 45 if uid == "0.exam" else 35,
            "task_types": ["collocation", "grammar_skeleton", "dictation", "dialogue_register", "reading_cloze", "translation", "writing"],
        }
    return {}


def get_unit_practice_spec(course: str, unit_id: str) -> dict[str, Any]:
    """抽取课程单元的统一教学规约（优先新版 STAGE0_CONTENT，其次回退各科原 Stage 1–4 定义）。"""
    cid = str(course or "").strip()
    uid = str(unit_id or "0.1").strip()

    if cid in ("music", "literature", "english") and uid.startswith("0."):
        try:
            from .stage0_content import CONTENT_VERSION, STAGE0_CONTENT

            pack = STAGE0_CONTENT.get(cid) or {}
            units = pack.get("units") or {}
            lesson = pack.get("exam") if uid == "0.exam" else units.get(uid)
            if isinstance(lesson, dict):
                dur = practice_duration_profile(
                    cid,
                    uid,
                    int(lesson.get("estimated_minutes") or 35),
                    int(lesson.get("recommended_sessions") or 2),
                )
                prereqs = [str(p) for p in (lesson.get("prerequisites") or []) if p]
                prereq_skills: list[str] = []
                for p_id in prereqs:
                    p_obj = units.get(p_id)
                    if isinstance(p_obj, dict):
                        for sid in p_obj.get("skill_ids") or []:
                            s = str(sid or "").strip()
                            if s and s not in prereq_skills:
                                prereq_skills.append(s)
                return {
                    "course": cid,
                    "unit_id": uid,
                    "stage": 0,
                    "is_stage0_v2": True,
                    "version": str(pack.get("version") or CONTENT_VERSION),
                    "title": str(lesson.get("title") or uid),
                    "objective": str(lesson.get("objective") or ""),
                    "benchmark_ref": str(lesson.get("benchmark_ref") or ""),
                    "skill_ids": [str(s) for s in (lesson.get("skill_ids") or []) if s],
                    "competency_map": copy.deepcopy(lesson.get("competency_map") or {}),
                    "prerequisites": prereqs,
                    "prerequisite_skill_ids": prereq_skills,
                    "concept_titles": _extract_concept_titles(lesson),
                    "exemplar_contrast": _extract_contrast_summary(lesson),
                    "rubric_summary": _extract_rubric_summary(lesson),
                    "material_families": _extract_material_families(lesson),
                    "allowed_range": _stage0_unit_allowed_range(cid, uid),
                    "estimated_minutes": dur["study_minutes"],
                    "study_minutes": dur["study_minutes"],
                    "practice_minutes": dur["practice_minutes"],
                    "recommended_sessions": dur["recommended_sessions"],
                    "recommended_practice_sessions": dur["recommended_practice_sessions"],
                    "tier_tags": {
                        "core_path": bool(uid != "0.exam"),
                        "high_density": (cid == "music" and uid in ("0.6", "0.8", "0.9", "0.10"))
                        or (cid == "literature" and uid in ("0.5", "0.6", "0.7", "0.8"))
                        or (cid == "english" and uid in ("0.4", "0.6", "0.9", "0.10")),
                        "optional_stretch": cid == "literature" and uid in ("0.6", "0.7", "0.8"),
                    },
                }
        except Exception:
            pass

    # Stage 1–4 回退到各科原有元数据
    stage_num = int(uid.split(".")[0]) if "." in uid and uid.split(".")[0].isdigit() else 0
    if cid == "music":
        from .music_stages import get_unit_meta

        meta = get_unit_meta(uid)
        dur = practice_duration_profile(cid, uid, 40, 2)
        return {
            "course": cid,
            "unit_id": uid,
            "stage": stage_num,
            "is_stage0_v2": False,
            "version": "legacy",
            "title": str(meta.get("title") or uid),
            "objective": str(meta.get("summary") or ""),
            "benchmark_ref": "",
            "skill_ids": [str(s) for s in (meta.get("skills") or []) if s],
            "competency_map": {},
            "prerequisites": [],
            "prerequisite_skill_ids": [],
            "concept_titles": [],
            "exemplar_contrast": {},
            "rubric_summary": {},
            "material_families": [],
            "allowed_range": {"target_bpm": int(meta.get("target_bpm") or 72)},
            "estimated_minutes": dur["study_minutes"],
            "study_minutes": dur["study_minutes"],
            "practice_minutes": dur["practice_minutes"],
            "recommended_sessions": dur["recommended_sessions"],
            "recommended_practice_sessions": dur["recommended_practice_sessions"],
            "tier_tags": {"core_path": True, "high_density": False, "optional_stretch": False},
        }
    if cid == "literature":
        from .literature_stages import get_lit_unit_meta

        meta = get_lit_unit_meta(uid)
        dur = practice_duration_profile(cid, uid, 35, 2)
        return {
            "course": cid,
            "unit_id": uid,
            "stage": stage_num,
            "is_stage0_v2": False,
            "version": "legacy",
            "title": str(meta.get("title") or uid),
            "objective": str(meta.get("objective") or ""),
            "benchmark_ref": "",
            "skill_ids": [str(s) for s in (meta.get("skills") or []) if s],
            "competency_map": {},
            "prerequisites": [],
            "prerequisite_skill_ids": [],
            "concept_titles": [],
            "exemplar_contrast": {},
            "rubric_summary": {},
            "material_families": [],
            "allowed_range": {"length_chars": [240, 480], "task_types": ["close_reading", "paired_comparison", "imitation_rewrite", "short_critique"]},
            "estimated_minutes": dur["study_minutes"],
            "study_minutes": dur["study_minutes"],
            "practice_minutes": dur["practice_minutes"],
            "recommended_sessions": dur["recommended_sessions"],
            "recommended_practice_sessions": dur["recommended_practice_sessions"],
            "tier_tags": {"core_path": True, "high_density": False, "optional_stretch": False},
        }
    from .english_stages import get_eng_unit_meta

    meta = get_eng_unit_meta(uid)
    dur = practice_duration_profile(cid, uid, 35, 2)
    return {
        "course": "english",
        "unit_id": uid,
        "stage": stage_num,
        "is_stage0_v2": False,
        "version": "legacy",
        "title": str(meta.get("title") or uid),
        "objective": str(meta.get("focus") or ""),
        "benchmark_ref": "",
        "skill_ids": [],
        "competency_map": {},
        "prerequisites": [],
        "prerequisite_skill_ids": [],
        "concept_titles": [],
        "exemplar_contrast": {},
        "rubric_summary": {},
        "material_families": [],
        "allowed_range": {"min_words": int(meta.get("min_words") or 40)},
        "estimated_minutes": dur["study_minutes"],
        "study_minutes": dur["study_minutes"],
        "practice_minutes": dur["practice_minutes"],
        "recommended_sessions": dur["recommended_sessions"],
        "recommended_practice_sessions": dur["recommended_practice_sessions"],
        "tier_tags": {"core_path": True, "high_density": False, "optional_stretch": False},
    }


def build_practice_prompt_context(
    spec: dict[str, Any],
    practice_mode: str,
    *,
    weak_tags: list[str] | None = None,
    avoid_families: list[str] | None = None,
    prereq_titles: list[str] | None = None,
) -> str:
    """组装供三科 AI 生成器共用的标准化教学规约提示词上下文。"""
    pm = normalize_practice_mode(practice_mode)
    pm_meta = PRACTICE_MODES[pm]
    lines = [
        f"课程：{spec.get('course')} | 单元：{spec.get('unit_id')} · {spec.get('title')}",
        f"教学目标：{spec.get('objective') or ''}",
        f"核心技能：{', '.join(spec.get('skill_ids') or []) or '按当前单元目标'}",
        f"训练模式：{pm}（{pm_meta['label']}）— {pm_meta['desc']}",
    ]
    concepts = spec.get("concept_titles") or []
    if concepts:
        lines.append(f"核心概念要点：{'；'.join(concepts)}")
    ec = spec.get("exemplar_contrast") or {}
    if ec.get("shifts"):
        lines.append(f"达标跃迁要点：{'；'.join(ec['shifts'])}")
    rub = spec.get("rubric_summary") or {}
    if rub.get("pass"):
        lines.append(f"合格线：{rub['pass']}")
    if pm == "stretch":
        lines.append("难度约束：提高材料复杂度或推理深度，但严禁越级引入本单元尚未教授的全新核心概念。")
    elif pm == "mixed":
        if prereq_titles:
            lines.append(f"综合串联先修单元：{'；'.join(prereq_titles[-4:])}")
        elif spec.get("prerequisite_skill_ids"):
            lines.append(f"综合串联先修技能：{', '.join((spec.get('prerequisite_skill_ids') or [])[-6:])}")
    elif pm == "targeted_weak":
        lines.append(f"定向补弱重点：{'；'.join(weak_tags or []) or '围绕本单元高频易错点出题'}")
    elif pm == "delayed_novel":
        lines.append("陌生复测约束：必须使用全新情境与素材家族，检验长期保持与迁移。")
    if weak_tags and pm != "targeted_weak":
        lines.append(f"学习者近期薄弱标签参考：{'；'.join(weak_tags[:6])}")
    if avoid_families:
        lines.append(f"防重复（避开以下已用素材/标题）：{' | '.join(str(x)[:80] for x in avoid_families[:10] if x)}")
    return "\n".join(lines)


def export_practice_specs() -> dict[str, Any]:
    """导出供 Android 端直接读取的训练模式与 Stage 0 单元规约表。"""
    from .stage0_content import STAGE0_CONTENT, unit_sort_key

    out_specs: dict[str, dict[str, Any]] = {}
    for cid in ("literature", "music", "english"):
        pack = STAGE0_CONTENT.get(cid) or {}
        units = pack.get("units") or {}
        ordered = sorted(units.keys(), key=unit_sort_key)
        out_specs[cid] = {
            uid: get_unit_practice_spec(cid, uid)
            for uid in [*ordered, "0.exam"]
        }
    return {
        "modes": list_practice_modes(),
        "specs": out_specs,
    }
