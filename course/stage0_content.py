# -*- coding: utf-8 -*-
"""素养课程 Stage 0 内容门面模块（实际内容已拆至 course/stage0/）。"""

from __future__ import annotations

from .stage0 import (
    CONTENT_VERSION,
    ENGLISH_STAGE0,
    LITERATURE_STAGE0,
    MUSIC_STAGE0,
    STAGE0_CONTENT,
    get_stage0_lesson,
    legacy_stage0_unit,
    unit_sort_key,
    validate_stage0_content,
)

__all__ = [
    "CONTENT_VERSION",
    "LITERATURE_STAGE0",
    "MUSIC_STAGE0",
    "ENGLISH_STAGE0",
    "STAGE0_CONTENT",
    "get_stage0_lesson",
    "legacy_stage0_unit",
    "validate_stage0_content",
    "unit_sort_key",
]
