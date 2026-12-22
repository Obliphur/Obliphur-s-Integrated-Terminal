# -*- coding: utf-8 -*-
"""英语素养 Stage 0 汇总包：Units 0.1–0.10 与 0.exam。"""

from __future__ import annotations

from .english_part1 import ENGLISH_UNITS_1_TO_5
from .english_part2 import ENGLISH_EXAM, ENGLISH_UNITS_6_TO_10
from .schema import CONTENT_VERSION, apply_prerequisites

ENGLISH_STAGE0 = {
    "course": "english",
    "version": CONTENT_VERSION,
    "units": {
        **ENGLISH_UNITS_1_TO_5,
        **ENGLISH_UNITS_6_TO_10,
    },
    "exam": ENGLISH_EXAM,
}

apply_prerequisites(ENGLISH_STAGE0)
