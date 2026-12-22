# -*- coding: utf-8 -*-
"""三科 Stage 0 个人试学闭环与试用期门禁自检。"""

from __future__ import annotations

import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import config
from course import CourseStore
from course.stage0_content import CONTENT_VERSION, STAGE0_CONTENT, validate_stage0_content
from course.trial_access import unit_is_open
from pages.course_page import CoursePage
from pages.course_page.handlers_builtin import _BuiltinHandlersMixin


class _TrialHandler(_BuiltinHandlersMixin):
    def __init__(self, store):
        self.store = store


def _set_oldest_attempt(store: CourseStore, course: str, task_id: str) -> None:
    """把测试稿的提交时间移到复测窗口之前，不依赖系统时钟。"""
    row = store._state["stage0_trials"][course][task_id]
    row["updated_at"] = "2020-01-01T00:00:00"
    store._save()


def main() -> None:
    old_flag = getattr(config, "COURSE_STAGE0_TRIAL_ONLY", True)
    config.COURSE_STAGE0_TRIAL_ONLY = True
    try:
        assert validate_stage0_content() == []
        assert all(len(pack["units"]) == 4 for pack in STAGE0_CONTENT.values())
        assert unit_is_open("music", "0.4")
        assert not unit_is_open("music", "1.1")
        assert not unit_is_open("music", "1.invalid")

        with tempfile.TemporaryDirectory() as tmp:
            store = CourseStore(tmp)
            handler = _TrialHandler(store)
            first = handler._handle_builtin_action({"type": "noop"} if False else "stage0_get_lesson", {
                "course": "music", "unit_id": "0.1",
            })
            assert first["ok"] and first["lesson"]["version"] == CONTENT_VERSION
            assert "answer_guidance" not in first["lesson"]["independent_tasks"][0]
            assert not store.stage0_trial_exam_ready("music")
            assert handler._handle_builtin_action("stage0_get_lesson", {"course": "music", "unit_id": "0.exam"})["error"] == "stage0_exam_requires_independent"

            i1 = STAGE0_CONTENT["music"]["units"]["0.1"]["independent_tasks"][0]
            saved = handler._handle_builtin_action("stage0_save_attempt", {
                "course": "music", "unit_id": "0.1", "task_id": i1["id"], "answer": "先数拍，再确认音名。",
            })
            assert saved["ok"] and saved["attempt"]["task_kind"] == "independent"
            lesson_after = handler._handle_builtin_action("stage0_get_lesson", {"course": "music", "unit_id": "0.1"})
            assert lesson_after["lesson"]["independent_tasks"][0]["answer_guidance"]
            assert handler._handle_builtin_action("stage0_mark_reference", {"course": "music", "task_id": i1["id"]})["ok"]
            assert store.stage0_trial_task_state("music", i1["id"])["reference_opened_at"].endswith("Z")

            revised = handler._handle_builtin_action("stage0_save_attempt", {
                "course": "music", "unit_id": "0.1", "task_id": i1["id"], "answer": "修订：先口数四拍，再核对起音与时值。",
            })
            assert len(revised["attempt"]["history"]) == 1

            i2 = STAGE0_CONTENT["music"]["units"]["0.1"]["independent_tasks"][1]
            too_early = handler._handle_builtin_action("stage0_save_attempt", {
                "course": "music", "unit_id": "0.1", "task_id": "mu01-r1", "answer": "F、A、G，最后音持续两拍。",
            })
            assert not too_early["ok"] and too_early["error"] == "retest_requires_independent"
            handler._handle_builtin_action("stage0_save_attempt", {
                "course": "music", "unit_id": "0.1", "task_id": i2["id"], "answer": "2-1-1，保持均匀脉冲。",
            })
            _set_oldest_attempt(store, "music", i1["id"])
            _set_oldest_attempt(store, "music", i2["id"])
            retest = handler._handle_builtin_action("stage0_save_attempt", {
                "course": "music", "unit_id": "0.1", "task_id": "mu01-r1", "answer": "F4、A4、G4，4拍完成。",
            })
            assert retest["ok"] and retest["attempt"]["task_kind"] == "retest"

            # 只有四个单元的全部独立任务完成后，Stage 0 综合检验才开放。
            for uid, lesson in STAGE0_CONTENT["music"]["units"].items():
                for task in lesson["independent_tasks"]:
                    if task["id"] in store.stage0_trial_snapshot("music"):
                        continue
                    store.record_stage0_trial("music", task["id"], "独立作答记录。", unit_id=uid,
                                             task_kind="independent", material_family=task["material_family"])
            assert store.stage0_trial_exam_ready("music")
            exam = handler._handle_builtin_action("stage0_get_lesson", {"course": "music", "unit_id": "0.exam"})
            assert exam["ok"] and exam["lesson"]["unit_id"] == "0.exam"

            doc = store.sync_doc()
            assert "stage0_trials" in doc and i1["id"] in doc["stage0_trials"]["music"]
            peer = CourseStore(os.path.join(tmp, "peer"))
            assert peer.apply_sync_doc(doc)
            assert peer.stage0_trial_task_state("music", i1["id"])["answer"].startswith("修订")
            with open(store.path, "r", encoding="utf-8") as fh:
                persisted = json.load(fh)
            assert persisted["stage0_trials"]["music"][i1["id"]]["content_version"] == CONTENT_VERSION

        meta = CoursePage._build_static_meta()
        assert meta["stage0_trial_only"] is True
        assert [s["stage"] for s in meta["stages"]] == [0]
        assert all(int(u["stage"]) == 0 for u in meta["units"])
        assert "answer_guidance" not in json.dumps(meta["stage0_catalog"], ensure_ascii=False)
        print("_stage0_trial_check OK")
    finally:
        config.COURSE_STAGE0_TRIAL_ONLY = old_flag


if __name__ == "__main__":
    main()
