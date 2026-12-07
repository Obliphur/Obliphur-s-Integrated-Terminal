# -*- coding: utf-8 -*-
"""课程注册表与可扩展学科接口：统一管理内置学科、可选学科模块及未来新科目。"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from .grading import DEFAULT_EXCELLENCE_LINE, DEFAULT_PASS_LINE


@dataclass(frozen=True)
class CourseDescriptor:
    """单个学科 / 可选衍生模块的元数据契约。"""

    id: str
    name: str
    short_label: str
    category: str = "builtin"  # builtin | derivative | custom
    description: str = ""
    badge: str = ""
    optional: bool = False
    default_enabled: bool = True
    supports_ai_teacher: bool = True
    supports_tracks: tuple[str, ...] = ()
    tabs: tuple[str, ...] = ("today", "teacher", "outline", "archive")
    order: int = 100
    pass_line: float = DEFAULT_PASS_LINE
    excellence_line: float = DEFAULT_EXCELLENCE_LINE
    meta: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["supports_tracks"] = list(self.supports_tracks)
        d["tabs"] = list(self.tabs)
        return d


_DEFAULT_COURSES: tuple[CourseDescriptor, ...] = (
    CourseDescriptor(
        id="music",
        name="音乐素养",
        short_label="MUS",
        category="builtin",
        description="乐理与练耳、演奏与视奏、MIDI 实时判卷与 Stage 0–4 渐进曲目训练。",
        badge="内置",
        optional=False,
        default_enabled=True,
        supports_ai_teacher=True,
        supports_tracks=("theory", "performance"),
        tabs=("today", "teacher", "outline", "archive"),
        order=10,
    ),
    CourseDescriptor(
        id="literature",
        name="文学素养",
        short_label="LIT",
        category="builtin",
        description="文本细读、原文证据锚点、四维 Rubric 评分与书单推进。",
        badge="内置",
        optional=False,
        default_enabled=True,
        supports_ai_teacher=True,
        supports_tracks=("reading",),
        tabs=("today", "teacher", "outline", "archive"),
        order=20,
    ),
    CourseDescriptor(
        id="english",
        name="英语素养",
        short_label="ENG",
        category="builtin",
        description="摸底定级、听写与词汇精练、去翻译腔写作训练与表达库积累。",
        badge="内置",
        optional=False,
        default_enabled=True,
        supports_ai_teacher=True,
        supports_tracks=("drill", "writing"),
        tabs=("today", "teacher", "outline", "archive"),
        order=30,
    ),
    CourseDescriptor(
        id="oep",
        name="高考数学",
        short_label="MTH",
        category="optional",
        description="M01–M18 知识与技巧索引、沉浸式精讲、双轴刷题与过程评估。",
        badge="可选学科",
        optional=True,
        default_enabled=False,
        supports_ai_teacher=True,
        supports_tracks=(),
        tabs=("oep",),
        order=40,
        meta={"native": True},
    ),
    CourseDescriptor(
        id="physics",
        name="高考物理",
        short_label="PHY",
        category="optional",
        description="P01–P16 课标模块、必背二级结论与临界口诀清单、双轴练题、过程评估与统一授课教师。",
        badge="可选学科",
        optional=True,
        default_enabled=False,
        supports_ai_teacher=True,
        supports_tracks=(),
        tabs=("physics",),
        order=50,
        meta={"native": True},
    ),
    CourseDescriptor(
        id="chinese",
        name="高考语文",
        short_label="CHN",
        category="optional",
        description="C01–C06 素养模块、课内文言文精读（左侧可点注释原文 + 右侧教师实时讨论）、双轴练题与过程评估。",
        badge="可选学科",
        optional=True,
        default_enabled=False,
        supports_ai_teacher=True,
        supports_tracks=(),
        tabs=("chinese",),
        order=60,
        meta={"native": True},
    ),
    CourseDescriptor(
        id="chemistry",
        name="高考化学",
        short_label="CHM",
        category="optional",
        description="H01–H12 课标模块、必背高频规律口诀、平衡与有机综合大题生成与过程阅卷。",
        badge="可选学科",
        optional=True,
        default_enabled=False,
        supports_ai_teacher=True,
        supports_tracks=(),
        tabs=("chemistry",),
        order=70,
        meta={"native": True},
    ),
    CourseDescriptor(
        id="biology",
        name="高考生物",
        short_label="BIO",
        category="optional",
        description="B01–B08 课标模块、必背长句因果与概念边界、电泳/系谱/柱状/曲线结构化图表大题与因果链阅卷。",
        badge="可选学科",
        optional=True,
        default_enabled=False,
        supports_ai_teacher=True,
        supports_tracks=(),
        tabs=("biology",),
        order=80,
        meta={"native": True},
    ),
    CourseDescriptor(
        id="gaokao_english",
        name="高考英语",
        short_label="GKE",
        category="optional",
        description="E01–E06 新高考六大题型（阅读七选五、完形、语法填空、应用文、读后续写、概要写作）、必背高级表达与五档评分阅卷。",
        badge="可选学科",
        optional=True,
        default_enabled=False,
        supports_ai_teacher=True,
        supports_tracks=(),
        tabs=("gaokao_english",),
        order=90,
        meta={"native": True},
    ),
)


class CourseRegistry:
    """课程注册表：支持内置学科、可选衍生模块与运行时动态注册新科目。"""

    def __init__(self):
        self._items: dict[str, CourseDescriptor] = {}
        for desc in _DEFAULT_COURSES:
            self._items[desc.id] = desc

    def register(self, descriptor: CourseDescriptor, *, overwrite: bool = False) -> CourseDescriptor:
        cid = str(descriptor.id or "").strip()
        if not cid:
            raise ValueError("课程 id 不能为空")
        if cid in self._items and not overwrite:
            raise ValueError(f"课程已存在：{cid}")
        self._items[cid] = descriptor
        return descriptor

    def unregister(self, course_id: str) -> bool:
        cid = str(course_id or "").strip()
        if cid in ("music", "literature", "english"):
            return False
        return self._items.pop(cid, None) is not None

    def get(self, course_id: str) -> CourseDescriptor | None:
        return self._items.get(str(course_id or "").strip())

    def has(self, course_id: str) -> bool:
        return str(course_id or "").strip() in self._items

    def list_all(self) -> list[CourseDescriptor]:
        return sorted(self._items.values(), key=lambda x: (x.order, x.id))

    def list_dicts(self, enabled_courses: set[str] | None = None) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for desc in self.list_all():
            item = desc.to_dict()
            if enabled_courses is None:
                item["enabled"] = bool(desc.default_enabled)
            else:
                item["enabled"] = desc.id in enabled_courses
            out.append(item)
        return out


_GLOBAL_REGISTRY = CourseRegistry()


def get_course_registry() -> CourseRegistry:
    return _GLOBAL_REGISTRY


def register_course(descriptor: CourseDescriptor, *, overwrite: bool = False) -> CourseDescriptor:
    return _GLOBAL_REGISTRY.register(descriptor, overwrite=overwrite)
