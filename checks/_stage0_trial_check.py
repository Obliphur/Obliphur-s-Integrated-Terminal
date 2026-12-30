# -*- coding: utf-8 -*-
"""三科 Stage 0 个人试学闭环、冷却/门禁/合并、即时自查与数值排序自检。"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import config
from course import CourseStore
from course.stage0_content import CONTENT_VERSION, STAGE0_CONTENT, unit_sort_key, validate_stage0_content
from course.trial_access import unit_is_open
from pages.course_page import CoursePage
from pages.course_page.handlers_builtin import _BuiltinHandlersMixin


class _TrialHandler(_BuiltinHandlersMixin):
    def __init__(self, store):
        self.store = store


def _set_submitted_at(store: CourseStore, course: str, task_id: str, iso: str) -> None:
    """把测试稿的首次提交时间移到指定时间，不依赖系统时钟。"""
    row = store._state["stage0_trials"][course][task_id]
    row["submitted_at"] = iso
    row["updated_at"] = iso
    store._save()


def _check_trial_revisions(tmp: str) -> None:
    cid, uid = "english", "0.1"
    tid = STAGE0_CONTENT[cid]["units"][uid]["independent_tasks"][0]["id"]

    def save(store, answer, second, **kwargs):
        with patch("course.course_store._stage0_now_iso", return_value=f"2026-12-30T01:02:{second:02d}Z"):
            return store.record_stage0_trial(cid, tid, answer, unit_id=uid, **kwargs)

    def snapshot(store):
        return {"stage0_trials": store.sync_doc()["stage0_trials"]}

    def exchange(left, right):
        a, b = snapshot(left), snapshot(right)
        left.apply_sync_doc(b)
        right.apply_sync_doc(a)
        assert snapshot(left) == snapshot(right)
        assert not left.apply_sync_doc(b) and not right.apply_sync_doc(a)
        row = left.stage0_trial_task_state(cid, tid)
        assert all(set(h) == {"answer", "updated_at", "reference_opened"} for h in row["history"])
        return row

    def rate(store):
        return store.stage0_trial_metrics(cid)["first_independent_rate"]

    # 两端同秒并发，包含 Python 码点顺序与 Kotlin 码元顺序相反的答案。
    a, b = (CourseStore(os.path.join(tmp, name)) for name in ("a", "b"))
    save(a, "😀", 1)
    save(b, "\ue000", 1)
    assert rate(a) == 1.0
    with patch("course.course_store._stage0_now_iso", return_value="2026-12-30T01:02:01Z"):
        assert a.mark_stage0_reference(cid, tid)
    assert rate(a) == 1.0
    tied = exchange(a, b)
    assert tied["answer"] == "\ue000" and [h["answer"] for h in tied["history"]] == ["😀"]
    assert tied["reference_opened"] and rate(b) == 1.0
    save(b, "修订", 2, reference_opened=True)
    exchange(a, b)
    assert rate(CourseStore(a.data_dir)) == 1.0
    save(a, "同稿", 3, prompt="题面 A")
    save(b, "同稿", 3, prompt="题面 B")
    same = exchange(a, b)
    assert same["prompt"] == "题面 B" and all(h["answer"] != "同稿" for h in same["history"])

    # 首稿已参考则不能靠修订或另一端较晚的独立提交变成独立稿。
    assisted = CourseStore(os.path.join(tmp, "assisted"))
    save(assisted, "参考稿", 0, reference_opened=True)
    save(assisted, "改稿", 4)
    assert rate(assisted) == 0.0
    exchange(a, assisted)
    assert rate(CourseStore(a.data_dir)) == 0.0

    # 复现两端每轮各写一次，再互换提交前未同步的快照；检查 12 条上限与截断方向。
    a, b = (CourseStore(os.path.join(tmp, name)) for name in ("left", "right"))
    for i in range(0, 16, 2):
        save(a, str(i), i)
        save(b, str(i + 1), i + 1)
        row = exchange(a, b)
        assert row["answer"] == str(i + 1)
        assert [h["answer"] for h in row["history"]] == [str(n) for n in range(max(0, i - 11), i + 1)]
        assert CourseStore(a.data_dir).stage0_trial_task_state(cid, tid) == row

    # 旧档深层独有修订、重复修订以及同答案不同时间的回改均须保留正确版本。
    old = dict(tied)
    del old["first_independent"]
    deep = dict(answer=old["answer"], updated_at="2026-12-29T20:00:00Z", reference_opened=False)
    old["history"] = [dict(answer="中间稿", updated_at="2026-12-29T21:00:00Z", history=[deep]),
                      dict(deep, reference_opened=True)]
    old["history"][0]["history"].append(dict(answer="深层稿", updated_at="2026-12-29T19:00:00Z"))
    legacy = CourseStore(os.path.join(tmp, "legacy"))
    legacy._state["stage0_trials"] = {cid: {tid: old}}
    legacy._save()
    legacy = CourseStore(legacy.data_dir)
    fresh = CourseStore(os.path.join(tmp, "fresh"))
    incoming = {"stage0_trials": {cid: {tid: old}}}
    assert fresh.apply_sync_doc(incoming) and not fresh.apply_sync_doc(incoming)
    flat = exchange(legacy, fresh)
    assert [h["answer"] for h in flat["history"]] == ["深层稿", old["answer"], "中间稿"]
    assert flat["history"][1]["reference_opened"] and rate(legacy) == 1.0


def _check_exam_reload(tmp: str) -> None:
    def stages(store):
        return store.sync_doc()["prog:literature"]["tracks"]["reading"]["exams_passed"]

    store = CourseStore(tmp)
    store.record_session(track="reading", unit="1.exam", score=90, grade="pass", mode="exam", course="literature")
    assert stages(store) == stages(CourseStore(tmp)) == [1]
    peer = CourseStore(os.path.join(tmp, "peer"))
    peer.apply_sync_doc({"prog:literature": store.sync_doc()["prog:literature"]})
    assert stages(CourseStore(peer.data_dir)) == [1]
    # 仅没有列表的旧布尔记录代表第 0 阶段，显式空列表也必须尊重。
    track = store._state["courses"]["literature"]["tracks"]["reading"]
    track["exams_passed"] = []
    store._save()
    assert stages(CourseStore(tmp)) == []
    del track["exams_passed"]
    store._save()
    assert stages(CourseStore(tmp)) == [0]
    peer.apply_sync_doc({"prog:literature": {"tracks": {"reading": {"exam_passed": True}}}})
    assert stages(CourseStore(peer.data_dir)) == [0, 1]


def main() -> None:
    old_flag = getattr(config, "COURSE_STAGE0_TRIAL_ONLY", True)
    config.COURSE_STAGE0_TRIAL_ONLY = True
    try:
        # 1. 强校验 + 单元规模 + 自然数值排序（0.2 < 0.9 < 0.10 < 0.exam）
        errs = validate_stage0_content()
        assert errs == [], f"validate_stage0_content failed: {errs}"
        assert len(STAGE0_CONTENT["english"]["units"]) == 10
        assert len(STAGE0_CONTENT["literature"]["units"]) == 8
        assert len(STAGE0_CONTENT["music"]["units"]) == 10
        assert sorted(["0.10", "0.2", "0.exam", "0.9", "0.1"], key=unit_sort_key) == ["0.1", "0.2", "0.9", "0.10", "0.exam"]
        assert unit_is_open("music", "0.10")
        assert not unit_is_open("music", "1.1")
        assert not unit_is_open("music", "1.invalid")

        with tempfile.TemporaryDirectory() as tmp:
            _check_trial_revisions(os.path.join(tmp, "revisions"))
            store = CourseStore(tmp)
            handler = _TrialHandler(store)
            first = handler._handle_builtin_action("stage0_get_lesson", {
                "course": "music", "unit_id": "0.1",
            })
            assert first["ok"] and first["lesson"]["version"] == CONTENT_VERSION
            assert "answer_guidance" not in first["lesson"]["independent_tasks"][0]
            assert not store.stage0_trial_exam_ready("music")
            assert handler._handle_builtin_action("stage0_get_lesson", {"course": "music", "unit_id": "0.exam"})["error"] == "stage0_exam_requires_independent"

            # 保存端也必须拦截未解锁的 0.exam
            exam_i1 = STAGE0_CONTENT["music"]["exam"]["independent_tasks"][0]
            exam_save_blocked = handler._handle_builtin_action("stage0_save_attempt", {
                "course": "music", "unit_id": "0.exam", "task_id": exam_i1["id"], "answer": "提前偷交检验",
            })
            assert not exam_save_blocked["ok"] and exam_save_blocked["error"] == "stage0_exam_requires_independent"

            i1 = STAGE0_CONTENT["music"]["units"]["0.1"]["independent_tasks"][0]
            saved = handler._handle_builtin_action("stage0_save_attempt", {
                "course": "music", "unit_id": "0.1", "task_id": i1["id"], "answer": "先确认黑键分组，再找中央 C。",
            })
            assert saved["ok"] and saved["attempt"]["task_kind"] == "independent"
            assert saved["attempt"]["content_version"] == CONTENT_VERSION
            lesson_after = handler._handle_builtin_action("stage0_get_lesson", {"course": "music", "unit_id": "0.1"})
            assert lesson_after["lesson"]["independent_tasks"][0]["answer_guidance"]
            assert handler._handle_builtin_action("stage0_mark_reference", {"course": "music", "task_id": i1["id"]})["ok"]
            assert store.stage0_trial_task_state("music", i1["id"])["reference_opened_at"].endswith("Z")

            # 修订答案后，reference_opened 仍应保留，且 24h 冷却按首次 submitted_at 计不被重置
            i2 = STAGE0_CONTENT["music"]["units"]["0.1"]["independent_tasks"][1]
            r1 = STAGE0_CONTENT["music"]["units"]["0.1"]["delayed_retests"][0]
            too_early = handler._handle_builtin_action("stage0_save_attempt", {
                "course": "music", "unit_id": "0.1", "task_id": r1["id"], "answer": "隔日复测尝试。",
            })
            assert not too_early["ok"] and too_early["error"] == "retest_requires_independent"
            handler._handle_builtin_action("stage0_save_attempt", {
                "course": "music", "unit_id": "0.1", "task_id": i2["id"], "answer": "保持掌心拱形，手腕放松。",
            })
            _set_submitted_at(store, "music", i1["id"], "2020-01-01T00:00:00Z")
            _set_submitted_at(store, "music", i2["id"], "2020-01-01T00:00:00Z")
            # 现在修订 i1（updated_at 会变为今天），但 submitted_at 仍是 2020 年
            revised = handler._handle_builtin_action("stage0_save_attempt", {
                "course": "music", "unit_id": "0.1", "task_id": i1["id"], "answer": "修订：先找两黑键左侧 C，再核对手型。",
            })
            assert len(revised["attempt"]["history"]) == 1
            assert revised["attempt"]["reference_opened"] is True
            assert revised["attempt"]["submitted_at"] == "2020-01-01T00:00:00Z"
            retest = handler._handle_builtin_action("stage0_save_attempt", {
                "course": "music", "unit_id": "0.1", "task_id": r1["id"], "answer": "独立定位 F 与 C4。",
            })
            assert retest["ok"] and retest["attempt"]["task_kind"] == "retest"

            # 完成全部单元独立任务后 0.exam 开放，且 summary 统计准确
            for uid, lesson in STAGE0_CONTENT["music"]["units"].items():
                for task in lesson["independent_tasks"]:
                    if task["id"] in store.stage0_trial_snapshot("music"):
                        continue
                    store.record_stage0_trial(
                        "music", task["id"], "独立作答记录。", unit_id=uid,
                        task_kind="independent", material_family=task["material_family"],
                    )
            assert store.stage0_trial_exam_ready("music")
            summary = store.stage0_trial_completion_summary("music")
            assert summary["exam_ready"] is True and summary["retest_units_done"] == 1
            exam = handler._handle_builtin_action("stage0_get_lesson", {"course": "music", "unit_id": "0.exam"})
            assert exam["ok"] and exam["lesson"]["unit_id"] == "0.exam"

            # stage0_auto_check 覆盖文学 quote_anchor 与英语 writing_check
            lit_u4 = STAGE0_CONTENT["literature"]["units"]["0.4"]["independent_tasks"][0]
            lit_chk = handler._handle_builtin_action("stage0_auto_check", {
                "course": "literature", "unit_id": "0.4", "task_id": lit_u4["id"],
                "answer": f"原文中「{lit_u4['material'][:20].strip()}」直接呈现了细节。",
            })
            assert lit_chk["ok"] and lit_chk["engine"] == "quote_anchor" and lit_chk["passed"]

            eng_u1 = STAGE0_CONTENT["english"]["units"]["0.1"]["independent_tasks"][0]
            eng_chk = handler._handle_builtin_action("stage0_auto_check", {
                "course": "english", "unit_id": "0.1", "task_id": eng_u1["id"],
                "answer": "Yesterday I had a big rain so I stay home and do a decision.",
            })
            assert eng_chk["ok"] and eng_chk["engine"] == "writing_check" and not eng_chk["passed"]

            # 词数够但没有任何目标表达时不得通过；关键词按整词匹配
            eng_no_kw = (
                "Rain began to fall before dinner. I stayed inside and watched the water run down the window. "
                "I lit a small lamp and opened a book about stars. The room felt warm and calm. Later I cooked "
                "noodles and listened to music until the storm ended. My sister called at seven and asked about "
                "my plans for the weekend. I told her the weather was too wild for a walk, so we agreed to meet "
                "on Sunday afternoon. Then I finished my notes and went to bed early."
            )
            chk_no_kw = handler._handle_builtin_action("stage0_auto_check", {
                "course": "english", "unit_id": "0.1", "task_id": eng_u1["id"], "answer": eng_no_kw,
            })
            assert chk_no_kw["ok"] and chk_no_kw["word_count"] >= 55 and not chk_no_kw["passed"]
            assert chk_no_kw["matched_keywords"] == [] and len(chk_no_kw["missing_keywords"]) >= 4

            # 用上 make/take/have/get 四种变形但没写 do，属于题面允许的 4/5，不得误杀
            eng_four_kw = (
                "Rain began to pour before dinner, so I made a new plan and stayed inside. I turned on the lamp, "
                "took a warm cup of tea, and got ready to read a book. Later I had dinner with my family and told "
                "them about my day. We had a quiet evening at home and I got some rest before bed. The storm "
                "finally stopped after midnight and the street was calm again."
            )
            chk_four = handler._handle_builtin_action("stage0_auto_check", {
                "course": "english", "unit_id": "0.1", "task_id": eng_u1["id"], "answer": eng_four_kw,
            })
            assert chk_four["ok"] and chk_four["word_count"] >= 55 and chk_four["passed"], chk_four
            assert len(chk_four["matched_keywords"]) == 4

            # 备选表达用 for 代替 since、用 could 代替 should 也应视为达标
            eng_alt_task = next(t for t in STAGE0_CONTENT["english"]["units"]["0.6"]["guided_practice"] if t["id"] == "en06-g4")
            chk_alt = handler._handle_builtin_action("stage0_auto_check", {
                "course": "english", "unit_id": "0.6", "task_id": eng_alt_task["id"],
                "answer": "I have kept a reading log for three years. I bought my first notebook two months ago and filled it with short notes every evening after dinner.",
            })
            assert chk_alt["ok"] and chk_alt["passed"] and "for" in chk_alt["matched_keywords"][0]

            eng_alt2 = next(t for t in STAGE0_CONTENT["english"]["units"]["0.7"]["independent_tasks"] if t["id"] == "en07-i2")
            chk_alt2 = handler._handle_builtin_action("stage0_auto_check", {
                "course": "english", "unit_id": "0.7", "task_id": eng_alt2["id"],
                "answer": "I will help you set up the room before the meeting starts. You could take the early bus and arrive by nine. You don't have to print the paper ticket because the code is enough. Let me know if that time works for you.",
            })
            assert chk_alt2["ok"] and chk_alt2["passed"], chk_alt2

            # 同步合并：reference_opened 必须单调 OR 保留，不被晚改的 False 覆盖
            doc = store.sync_doc()
            assert "stage0_trials" in doc and i1["id"] in doc["stage0_trials"]["music"]
            peer = CourseStore(os.path.join(tmp, "peer"))
            assert peer.apply_sync_doc(doc)
            assert peer.stage0_trial_task_state("music", i1["id"])["reference_opened"] is True
            late_doc = store.sync_doc()
            late_doc["stage0_trials"]["music"][i1["id"]]["updated_at"] = "2099-01-01T00:00:00Z"
            late_doc["stage0_trials"]["music"][i1["id"]]["reference_opened"] = False
            late_doc["stage0_trials"]["music"][i1["id"]]["reference_opened_at"] = ""
            late_doc["stage0_trials"]["music"][i1["id"]]["feedback_state"] = "submitted"
            peer.apply_sync_doc(late_doc)
            merged_i1 = peer.stage0_trial_task_state("music", i1["id"])
            assert merged_i1["reference_opened"] is True
            assert merged_i1["feedback_state"] == "reference_opened"
            assert merged_i1["submitted_at"] == "2020-01-01T00:00:00Z"

        # 1.5 确认音乐 Stage 0 接入真实 midi_take，且 trial_only 下三科循环练习可用但不计正式成绩
        music_midi_count = sum(
            1
            for row in list(STAGE0_CONTENT["music"]["units"].values()) + [STAGE0_CONTENT["music"]["exam"]]
            for field in ("guided_practice", "independent_tasks", "delayed_retests")
            for task in (row.get(field) or [])
            if (task.get("auto_check") or {}).get("engine") == "midi_take"
        )
        assert music_midi_count >= 15, f"expected >=15 midi_take tasks, got {music_midi_count}"
        with tempfile.TemporaryDirectory() as tmp2:
            s2 = CourseStore(tmp2)
            # 必须走 CoursePage._handle_web_action 外层入口，确保两层守卫一致
            p2 = object.__new__(CoursePage)
            p2.store = s2
            p2._ai_profile = lambda role="default": None
            p2._lit_jobs = {}
            p2._eng_jobs = {}
            import threading
            p2._lit_jobs_lock = threading.Lock()
            p2._eng_jobs_lock = threading.Lock()
            p2._web_server = None
            p2._destroyed = False
            assert p2._handle_web_action({"type": "start_theory", "unit_id": "0.10"})["ok"]
            assert not p2._handle_web_action({"type": "start_theory", "unit_id": "1.1"})["ok"]
            assert p2._handle_web_action({"type": "start_performance", "unit_id": "0.10"})["ok"]
            assert p2._handle_web_action({"type": "new_sight_reading", "unit_id": "0.10"})["ok"]
            assert p2._handle_web_action({"type": "start_fun_piece", "piece_id": "s0-beyer-no12"})["ok"]
            th_done = p2._handle_web_action({"type": "finish_theory_session", "unit_id": "0.10", "results": []})
            assert th_done["ok"] and th_done.get("trial_only") is True
            assert p2._handle_web_action({"type": "eng_start_drill", "unit_id": "0.8", "use_ai": False})["ok"]
            assert not p2._handle_web_action({"type": "eng_start_drill", "unit_id": "1.1", "use_ai": False})["ok"]
            dr_sess = p2._handle_web_action({"type": "eng_start_drill", "unit_id": "0.1", "use_ai": False})["session"]
            dr_done = p2._handle_web_action({"type": "eng_submit_drill", "session": dr_sess, "answers": {}})
            assert dr_done["ok"] and dr_done.get("trial_only") is True
            assert p2._handle_web_action({"type": "eng_start_writing", "unit_id": "0.10", "use_ai": False})["ok"]
            assert p2._handle_web_action({"type": "lit_start_session", "unit_id": "0.7"})["ok"]
            assert not p2._handle_web_action({"type": "lit_start_session", "unit_id": "1.1"})["ok"]
            assert not p2._handle_web_action({"type": "eng_start_placement"})["ok"]
            assert not (s2._state.get("sessions") or []), "trial loop practice must not record official sessions"

            # 同轮重试只记一次；相同答案的新一轮仍应追加。旧请求按当天内容去重。
            legacy = {"type": "finish_performance_session", "unit_id": "0.1", "take_results": [{"score": 85}]}
            for _ in range(2):
                assert p2._handle_web_action(legacy)["ok"]
            assert len(s2.unit_practice_logs("music", "0.1")) == 1
            for cid, body in (
                ("music", legacy),
                ("music", {"type": "finish_theory_session", "unit_id": "0.1", "results": []}),
                ("music", {"type": "practice_log_save", "course": "music", "unit_id": "0.1", "score": 81}),
                ("literature", {"type": "lit_submit_session", "payload": {"unit_id": "0.1"}, "use_ai": False}),
                ("english", {"type": "eng_submit_drill", "session": dr_sess, "answers": {}}),
                ("english", {"type": "eng_submit_writing", "payload": {"unit": "0.1", "draft": "Test."}, "use_ai": False}),
            ):
                count = len(s2.unit_practice_logs(cid, "0.1"))
                for n in (1, 2):
                    request = dict(body, request_id=f"round-{n}")
                    assert p2._handle_web_action(request)["ok"]
                    assert p2._handle_web_action(dict(request, duration_sec=99))["ok"]
                    rows = s2.unit_practice_logs(cid, "0.1")
                    assert len(rows) == count + n and all(row["duration_sec"] != 99 for row in rows), body
            # 重启后重放同一提交仍能匹配原日志。
            p2.store = CourseStore(tmp2)
            assert p2._handle_web_action(request)["ok"]
            assert len(p2.store.unit_practice_logs("english", "0.1")) == len(rows)

        # 1.55 试用期下 outline 与练歌/练习日志入口都不得泄露或写入高阶段数据
        with tempfile.TemporaryDirectory() as tmp_gate:
            s_gate = CourseStore(tmp_gate)
            c_gate = s_gate._course("music")
            c_gate["stage"] = 4
            for tr in c_gate["tracks"].values():
                tr["unlocked_units"] = ["4.4"]
                tr["unit_best_scores"] = {"4.4": {"score": 96.0, "grade": "excellent"}}
            snap_gate = s_gate.outline_snapshot()
            assert snap_gate["stage"] == 0, snap_gate
            assert snap_gate["chapters"] and all(str(ch.get("unit", "")).startswith("0.") for ch in snap_gate["chapters"]), snap_gate
            h_gate = _TrialHandler(s_gate)
            assert not h_gate._handle_builtin_action("practice_log_save", {"course": "music", "unit_id": "4.4"})["ok"]
            assert not s_gate.unit_practice_logs("music", unit_id="4.4")
            assert not h_gate._handle_builtin_action("music_practice_generate", {"unit_id": "4.4"})["ok"]
            assert h_gate._handle_builtin_action("music_practice_generate", {"unit_id": "0.1"})["ok"]

        # 1.6 非试用模式下：未作答就提交的英语题不得标记为 done_ids
        config.COURSE_STAGE0_TRIAL_ONLY = False
        with tempfile.TemporaryDirectory() as tmp3:
            _check_exam_reload(os.path.join(tmp3, "exam"))
            s3 = CourseStore(tmp3)
            p3 = object.__new__(CoursePage)
            p3.store = s3
            p3._ai_profile = lambda role="default": None
            p3._lit_jobs = {}
            p3._eng_jobs = {}
            import threading
            p3._lit_jobs_lock = threading.Lock()
            p3._eng_jobs_lock = threading.Lock()
            p3._web_server = None
            p3._destroyed = False
            sess = p3._handle_web_action({"type": "eng_start_drill", "unit_id": "0.1", "use_ai": False})["session"]
            qs = sess.get("questions") or []
            assert len(qs) >= 2
            answered_id = str(qs[0]["id"])
            unanswered_id = str(qs[1]["id"])
            p3._handle_web_action({"type": "eng_submit_drill", "session": sess, "answers": {answered_id: 0}})
            done_ids = set(s3.get_english_done_ids("drill"))
            assert answered_id in done_ids, "answered item must be marked done"
            assert unanswered_id not in done_ids, "unanswered item must NOT be marked done"
        config.COURSE_STAGE0_TRIAL_ONLY = True

        # 2. 静态 meta 顺序正确且不泄漏 answer_guidance / guidance
        meta = CoursePage._build_static_meta()
        assert meta["stage0_trial_only"] is True
        assert [s["stage"] for s in meta["stages"]] == [0]
        assert all(int(u["stage"]) == 0 for u in meta["units"])
        assert [u["unit_id"] for u in meta["stage0_catalog"]["english"]["units"]] == [f"0.{i}" for i in range(1, 11)]
        assert "answer_guidance" not in json.dumps(meta["stage0_catalog"], ensure_ascii=False)
        print("_stage0_trial_check OK")
    finally:
        config.COURSE_STAGE0_TRIAL_ONLY = old_flag


if __name__ == "__main__":
    main()
