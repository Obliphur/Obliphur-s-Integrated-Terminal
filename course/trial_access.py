# -*- coding: utf-8 -*-
"""素养课程试用阶段访问策略；不删除或改写用户的既有进度。"""

from __future__ import annotations

import re

COURSE_IDS = frozenset({"music", "literature", "english"})


def trial_only() -> bool:
    """课程 Stage 0 试用期开关；默认锁定后续阶段。"""
    try:
        import config

        return bool(getattr(config, "COURSE_STAGE0_TRIAL_ONLY", True))
    except Exception:
        return True


def stage_is_open(course_id: str, stage: int) -> bool:
    """判断某个内置素养课程阶段是否在当前版本开放。"""
    try:
        number = int(stage)
    except (TypeError, ValueError):
        return False
    return number >= 0 and not (str(course_id or "") in COURSE_IDS and trial_only() and number > 0)


def unit_stage(unit_id: str) -> int | None:
    """从数字阶段单元或阶段考核 ID 读取阶段；非分阶段素材返回 None。"""
    match = re.fullmatch(r"(\d+)\.(?:\d+|exam)", str(unit_id or "").strip())
    return int(match.group(1)) if match else None


def unit_is_open(course_id: str, unit_id: str) -> bool:
    text = str(unit_id or "").strip()
    stage = unit_stage(text)
    # 非分阶段素材（例如文学书目标识）不受 Stage 0 门禁；数字前缀但格式非法的 ID 则拒绝，避免绕过锁定。
    if stage is None and re.match(r"^\d+\.", text):
        return False
    return stage is None or stage_is_open(course_id, stage)


def filter_track_state(course_id: str, track: dict) -> dict:
    """返回可供界面展示的进度副本，保留实际存档不动。"""
    result = dict(track or {})
    if not trial_only() or str(course_id or "") not in COURSE_IDS:
        return result
    result["unlocked_units"] = [uid for uid in result.get("unlocked_units", ["0.1"]) if unit_is_open(course_id, uid)] or ["0.1"]
    result["unit_best_scores"] = {
        uid: score for uid, score in (result.get("unit_best_scores") or {}).items() if unit_is_open(course_id, uid)
    }
    result["exams_passed"] = [stage for stage in (result.get("exams_passed") or []) if stage_is_open(course_id, stage)]
    if not stage_is_open(course_id, 1):
        result["exam_passed"] = 0 in result["exams_passed"]
    return result
