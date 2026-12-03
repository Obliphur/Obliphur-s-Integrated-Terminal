# -*- coding: utf-8 -*-
"""长期课程模块（通用课程引擎 + 音乐素养 Stage 0）。"""

from .course_store import CourseStore, STAGE0_UNIT_ORDER, get_course_store
from .music_grader import (
    EXCELLENCE_LINE,
    PASS_LINE,
    format_inspection_prompt,
    grade_melody_playback,
    grade_performance_take,
    grade_rhythm_tap,
    grade_theory_session,
)
from .music_stage0 import (
    STAGE0_EXAM,
    STAGE0_UNITS,
    generate_performance_session,
    generate_stage0_exam,
    generate_theory_session,
    midi_to_name,
)

__all__ = [
    "CourseStore",
    "STAGE0_UNIT_ORDER",
    "get_course_store",
    "PASS_LINE",
    "EXCELLENCE_LINE",
    "format_inspection_prompt",
    "grade_theory_session",
    "grade_performance_take",
    "grade_rhythm_tap",
    "grade_melody_playback",
    "STAGE0_UNITS",
    "STAGE0_EXAM",
    "generate_theory_session",
    "generate_performance_session",
    "generate_stage0_exam",
    "midi_to_name",
]
