# -*- coding: utf-8 -*-
"""三科素养课程 Stage 0 统一内容包。"""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from .english import ENGLISH_STAGE0
from .literature import LITERATURE_STAGE0
from .music import MUSIC_STAGE0
from .schema import CONTENT_VERSION, legacy_stage0_unit, unit_sort_key
from .validator import validate_stage0_content as _validate_pack

STAGE0_CONTENT: dict[str, dict[str, Any]] = {
    "literature": LITERATURE_STAGE0,
    "music": MUSIC_STAGE0,
    "english": ENGLISH_STAGE0,
}


def get_stage0_lesson(course: str, unit_id: str) -> dict[str, Any] | None:
    """返回课程 Stage 0 单元内容的深拷贝，防止调用者改写内置素材。"""
    cid = str(course or "").strip().lower()
    uid = str(unit_id or "").strip()
    book = STAGE0_CONTENT.get(cid)
    if not isinstance(book, dict):
        return None
    row = book.get("exam") if uid == "0.exam" else (book.get("units") or {}).get(uid)
    return deepcopy(row) if isinstance(row, dict) else None


def validate_stage0_content() -> list[str]:
    """校验三科 Stage 0 全部单元与综合检验。"""
    return _validate_pack(STAGE0_CONTENT)


__all__ = [
    "CONTENT_VERSION",
    "LITERATURE_STAGE0",
    "MUSIC_STAGE0",
    "ENGLISH_STAGE0",
    "STAGE0_CONTENT",
    "get_stage0_lesson",
    "validate_stage0_content",
    "unit_sort_key",
    "legacy_stage0_unit",
]
