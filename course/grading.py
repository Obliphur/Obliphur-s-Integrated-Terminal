# -*- coding: utf-8 -*-
"""课程评分阈值中心：集中定义默认及格线/优秀线，并支持按学科覆盖。"""

from __future__ import annotations

from typing import Sequence

DEFAULT_PASS_LINE = 75.0
DEFAULT_EXCELLENCE_LINE = 90.0

# 保留模块级常量名以兼容既有导入
PASS_LINE = DEFAULT_PASS_LINE
EXCELLENCE_LINE = DEFAULT_EXCELLENCE_LINE


def get_grade_thresholds(course_id: str | None = None) -> tuple[float, float]:
    """返回指定学科的 (及格线, 优秀线)；未指定或未注册时回退默认阈值。"""
    cid = str(course_id or "").strip()
    if cid:
        try:
            from .course_registry import get_course_registry

            desc = get_course_registry().get(cid)
            if desc is not None:
                return float(desc.pass_line), float(desc.excellence_line)
        except Exception:
            pass
    return DEFAULT_PASS_LINE, DEFAULT_EXCELLENCE_LINE


def classify_grade(
    score: float,
    hard_gates: Sequence[str] = (),
    *,
    course: str | None = None,
    pass_line: float | None = None,
    excellence_line: float | None = None,
    excellent_extra: bool = True,
) -> str:
    """根据分数、硬门槛与学科阈值判定成绩等级（fail / pass / excellent）。"""
    p_default, e_default = get_grade_thresholds(course)
    p_line = float(p_default if pass_line is None else pass_line)
    e_line = float(e_default if excellence_line is None else excellence_line)
    if hard_gates or float(score) < p_line:
        return "fail"
    if float(score) >= e_line and excellent_extra:
        return "excellent"
    return "pass"


def _fmt_num(val: float) -> str:
    num = float(val)
    return str(int(num)) if num.is_integer() else f"{num:g}"


def format_threshold_line(course_id: str | None = None) -> str:
    """格式化学科合格线与优秀线说明文本。"""
    p_line, e_line = get_grade_thresholds(course_id)
    return f"合格线 {_fmt_num(p_line)} / 优秀线 {_fmt_num(e_line)}"
