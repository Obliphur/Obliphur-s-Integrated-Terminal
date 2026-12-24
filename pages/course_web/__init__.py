# -*- coding: utf-8 -*-
"""🎓 长期课程本地 WebView2 前端包（按视图与职责拆分为独立子模块，对外保持 _COURSE_HTML 接口）。"""

from __future__ import annotations

from visual_widgets import HEAD
from .js_app_shell import JS_APP_SHELL
from .js_bootstrap import JS_BOOTSTRAP
from .js_core import JS_CORE
from .js_english import JS_ENGLISH
from .js_english_player import JS_ENGLISH_PLAYER
from .js_gaokao import JS_GAOKAO
from .js_resume import JS_RESUME
from .js_immersive import JS_IMMERSIVE
from .js_lesson_track import JS_LESSON_TRACK
from .js_lesson_check import JS_LESSON_CHECK
from .js_lesson_studio import JS_LESSON_STUDIO
from .js_lesson_visual import JS_LESSON_VISUAL
from .js_literature import JS_LITERATURE
from .js_music_perf import JS_MUSIC_PERF
from .js_music_theory import JS_MUSIC_THEORY
from .js_report import JS_REPORT
from .js_teacher import JS_TEACHER
from .js_stage0 import JS_STAGE0
from .shell_html import COURSE_BODY_HTML
from .styles import COURSE_HEAD_CSS


def build_course_html() -> str:
    """按固定顺序拼装长期课程完整单页 HTML。"""
    return "".join(
        (
            COURSE_HEAD_CSS.replace("</head>", HEAD + "</head>"),
            COURSE_BODY_HTML,
            JS_CORE,
            JS_REPORT,
            JS_APP_SHELL,
            JS_MUSIC_THEORY,
            JS_MUSIC_PERF,
            JS_LITERATURE,
            JS_ENGLISH_PLAYER,
            JS_ENGLISH,
            JS_STAGE0,
            JS_TEACHER,
            JS_RESUME,
            JS_IMMERSIVE,
            JS_LESSON_TRACK,
            JS_LESSON_CHECK,
            JS_LESSON_STUDIO,
            JS_LESSON_VISUAL,
            JS_GAOKAO,
            JS_BOOTSTRAP,
        )
    )


_COURSE_HTML = build_course_html()

__all__ = ["_COURSE_HTML", "build_course_html"]
