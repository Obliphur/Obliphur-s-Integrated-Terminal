# -*- coding: utf-8 -*-
"""课程统一持久化辅助与学科存储基类：统一原子写入与旧版独立 JSON 状态无缝迁移。"""

from __future__ import annotations

import copy
import json
import os
import threading
from typing import Any


def read_json(path: str) -> dict[str, Any] | None:
    """安全读取 JSON 字典文件；文件不存在或解析失败时返回 None。"""
    if not path or not os.path.isfile(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def atomic_write_json(path: str, payload: Any) -> None:
    """原子写入 JSON 文件（同目录临时文件 + os.replace）。"""
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


class CourseSubjectStore:
    """所有扩展/高考学科的统一存储基类，状态统一落盘在 CourseStore 的 course_state.json 中。"""

    course_id: str = ""
    legacy_filename: str = ""

    def __init__(self, data_dir: str, *, course_store: Any = None) -> None:
        self.data_dir = str(data_dir)
        if course_store is None:
            from .course_store import get_course_store

            course_store = get_course_store(self.data_dir)
        self._store = course_store
        self.course_dir = self._store.course_dir
        self._dir = self._store.course_dir
        self.path = self._store.path
        self._path = self._store.path
        self._lock = self._store._lock
        self._state = self._store.ensure_subject_state(
            self.course_id,
            self._default_state,
            normalizer=self._normalize_state,
            legacy_filename=self.legacy_filename,
        )

    def _default_state(self) -> dict[str, Any]:
        return {}

    def _normalize_state(self, raw: dict[str, Any]) -> dict[str, Any]:
        base = self._default_state()
        if isinstance(raw, dict):
            base.update(copy.deepcopy(raw))
        return base

    def _save(self) -> None:
        self._store.save_subject_state(self.course_id, self._state)
