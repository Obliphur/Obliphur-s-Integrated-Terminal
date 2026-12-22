# -*- coding: utf-8 -*-
"""课程统一持久化辅助与学科存储基类：统一原子写入与旧版独立 JSON 状态无缝迁移。"""

from __future__ import annotations

import copy
import json
import os
import threading
import time
from typing import Any


def _is_valid_json_dict(raw: bytes) -> bool:
    try:
        data = json.loads(raw.decode("utf-8"))
        return isinstance(data, dict)
    except Exception:
        return False


def _load_one_json(path: str) -> tuple[dict[str, Any] | None, bool]:
    """读取单个 JSON 文件，返回 (dict_or_none, corrupted_flag)。"""
    if not path or not os.path.isfile(path):
        return None, False
    try:
        import securefile

        if securefile.managed(path):
            with securefile.open(path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            return (data, False) if isinstance(data, dict) else (None, True)
    except (ValueError, UnicodeDecodeError):
        return None, True
    except Exception:
        return None, False
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return (data, False) if isinstance(data, dict) else (None, True)
    except (ValueError, UnicodeDecodeError):
        return None, True
    except Exception:
        return None, False


def read_json(path: str) -> dict[str, Any] | None:
    """安全读取 JSON 字典文件：若主文件因断电/异常损坏，隔离坏文件并自动从 .bak 恢复。"""
    if not path:
        return None
    data, corrupt = _load_one_json(path)
    if data is not None:
        return data
    if corrupt and os.path.isfile(path):
        try:
            os.replace(path, f"{path}.corrupt.{int(time.time())}")
        except OSError:
            pass
    bak = path + ".bak"
    bak_data, _ = _load_one_json(bak)
    return bak_data


def atomic_write_json(path: str, payload: Any) -> None:
    """持久化写入 JSON：发布版走 securefile 加密信封，开发版走 continuity.durable_write（fsync + .bak + WRITE_THROUGH）。"""
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    try:
        import securefile
    except ImportError:
        securefile = None
    if securefile is not None and securefile.managed(path):
        # 受加密管理的路径禁止静默降级写明文，以免下次启动读取时误判损坏隔离。
        with securefile.open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        return
    try:
        import continuity

        continuity.durable_write(path, text.encode("utf-8"), bak=_is_valid_json_dict)
        return
    except Exception:
        pass
    tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            try:
                os.fsync(fh.fileno())
            except OSError:
                pass
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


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
