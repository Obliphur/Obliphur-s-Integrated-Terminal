# -*- coding: utf-8 -*-
"""长期课程模块（通用课程引擎 + 音乐素养 Stage 0–4）。"""

from .course_store import ALL_UNIT_ORDER, CourseStore, STAGE0_UNIT_ORDER, get_course_store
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
from .music_procedural import generate_dynamic_theory_session, generate_sight_reading
from .music_repertoire import (
    STAGE_REPERTOIRE,
    extract_mscx_excerpt,
    list_stage_repertoire,
    load_repertoire_exercise,
)
from .music_stages import (
    ALL_UNITS,
    MUSIC_STAGES,
    STAGE_EXAMS,
    generate_music_performance_session,
    generate_music_theory_session,
    generate_stage_exam,
    get_stage_for_unit,
    get_unit_meta,
)

__all__ = [
    "ALL_UNIT_ORDER",
    "ALL_UNITS",
    "CourseStore",
    "MUSIC_STAGES",
    "STAGE0_UNIT_ORDER",
    "STAGE_EXAMS",
    "get_course_store",
    "get_stage_for_unit",
    "get_unit_meta",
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
    "generate_music_theory_session",
    "generate_music_performance_session",
    "generate_stage_exam",
    "generate_sight_reading",
    "generate_dynamic_theory_session",
    "STAGE_REPERTOIRE",
    "extract_mscx_excerpt",
    "list_stage_repertoire",
    "load_repertoire_exercise",
    "midi_to_name",
]
