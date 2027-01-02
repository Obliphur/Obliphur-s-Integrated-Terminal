# -*- coding: utf-8 -*-
"""能力评估与学习报告（修订稿 1.0）离线自检脚本。"""

from __future__ import annotations

import copy
from datetime import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from course.adaptive_selector import decide_next_item
from course.competency_evidence import (
    build_profile_report,
    compute_ability_profile,
    convert_question_to_practice,
    default_competency_state,
    local_day_from_ms,
    migrate_legacy_lesson_records,
    new_session,
    record_active_span,
    split_active_spans_by_day,
    update_session_current_question,
    upsert_evidence,
)
from course.competency_framework import (
    build_builtin_framework,
    build_pilot_framework,
    builtin_framework_aligned,
    diff_frameworks,
    generate_framework_ai,
    validate_framework,
)
from course.course_store import CourseStore
from course.learning_report import (
    compute_overview_stats,
    generate_teacher_commentary,
)
from devsync.devsync_docs import DocSyncMixin
from pages.course_page.handlers_gaokao import _GaokaoHandlersMixin
from pages.course_page.handlers_report import _ReportHandlersMixin
from pages.course_web import build_course_html


def _local_ms(year: int, month: int, day: int, hour: int, minute: int, second: int = 0) -> int:
    """构造本地时区毫秒时间戳。"""
    dt = datetime(year, month, day, hour, minute, second).astimezone()
    return int(round(dt.timestamp() * 1000))


def _seed_math_three_questions(store: CourseStore, day: str = "2026-12-20") -> tuple[dict, list[dict]]:
    """按提案第 02 节造出数学「函数」三题（M01，smart 模式）并写入 store。"""
    y, m, d = (int(x) for x in day.split("-"))
    fw = build_pilot_framework("oep")
    ok, errs = validate_framework(fw)
    assert ok, f"内置数学试点框架校验失败: {errs}"
    store.save_competency_framework("oep", fw)

    ses = new_session(
        "oep",
        mode="smart",
        scope="chapter",
        scope_ids=["M01"],
        started_at=_local_ms(y, m, d, 19, 0),
        session_id="ses_m01_demo",
    )
    record_active_span(ses, _local_ms(y, m, d, 19, 0), _local_ms(y, m, d, 19, 30))
    for qid in ("q_m01_1", "q_m01_2", "q_m01_3"):
        update_session_current_question(ses, {"question_id": qid})
    store.save_training_session(ses)

    ev_items = [
        # Q1：独立综合题（3 小问）——求导(pass)、图像判断(pass)、临界点取值条件(fail)
        {
            "id": "ev_q1_p1",
            "session_id": ses["id"],
            "question_id": "q_m01_1",
            "part_index": 1,
            "part_count": 3,
            "course_id": "oep",
            "chapter_id": "M01",
            "ability_id": "ab_deduction",
            "dimension_id": "dim_logic",
            "difficulty": 55,
            "novelty": 40,
            "mode": "smart",
            "effective_mode": "test",
            "assisted": False,
            "hint_count": 0,
            "passed": True,
            "cause": "",
            "evidence_text": "求导过程与符号正确",
            "context_tag": "ctx_func_1",
            "submitted_at": _local_ms(y, m, d, 19, 5),
            "submitted_day": day,
            "target_level": "III",
        },
        {
            "id": "ev_q1_p2",
            "session_id": ses["id"],
            "question_id": "q_m01_1",
            "part_index": 2,
            "part_count": 3,
            "course_id": "oep",
            "chapter_id": "M01",
            "ability_id": "ab_graph_analysis",
            "dimension_id": "dim_visual",
            "difficulty": 55,
            "novelty": 40,
            "mode": "smart",
            "effective_mode": "test",
            "assisted": False,
            "hint_count": 0,
            "passed": True,
            "cause": "",
            "evidence_text": "单调区间与图像趋势判断准确",
            "context_tag": "ctx_func_1",
            "submitted_at": _local_ms(y, m, d, 19, 8),
            "submitted_day": day,
            "target_level": "III",
        },
        {
            "id": "ev_q1_p3",
            "session_id": ses["id"],
            "question_id": "q_m01_1",
            "part_index": 3,
            "part_count": 3,
            "course_id": "oep",
            "chapter_id": "M01",
            "ability_id": "ab_case_analysis",
            "dimension_id": "dim_logic",
            "difficulty": 60,
            "novelty": 45,
            "mode": "smart",
            "effective_mode": "test",
            "assisted": False,
            "hint_count": 0,
            "passed": False,
            "cause": "条件遗漏",
            "evidence_text": "遗漏临界点等号取舍讨论",
            "context_tag": "ctx_func_1",
            "submitted_at": _local_ms(y, m, d, 19, 12),
            "submitted_day": day,
            "target_level": "III",
        },
        # Q2：辅助练习变式（1 小问，hint_count=2）
        {
            "id": "ev_q2_p1",
            "session_id": ses["id"],
            "question_id": "q_m01_2",
            "part_index": 1,
            "part_count": 1,
            "course_id": "oep",
            "chapter_id": "M01",
            "ability_id": "ab_case_analysis",
            "dimension_id": "dim_logic",
            "difficulty": 50,
            "novelty": 35,
            "mode": "smart",
            "effective_mode": "practice",
            "assisted": True,
            "hint_count": 2,
            "passed": True,
            "cause": "",
            "evidence_text": "在两次提示后补齐临界点讨论",
            "context_tag": "ctx_func_2",
            "submitted_at": _local_ms(y, m, d, 19, 18),
            "submitted_day": day,
            "target_level": "III",
        },
        # Q3：另一情境独立普通题（1 小问）
        {
            "id": "ev_q3_p1",
            "session_id": ses["id"],
            "question_id": "q_m01_3",
            "part_index": 1,
            "part_count": 1,
            "course_id": "oep",
            "chapter_id": "M01",
            "ability_id": "ab_case_analysis",
            "dimension_id": "dim_logic",
            "difficulty": 60,
            "novelty": 50,
            "mode": "smart",
            "effective_mode": "test",
            "assisted": False,
            "hint_count": 0,
            "passed": True,
            "cause": "",
            "evidence_text": "在新情境下独立完成临界点检验",
            "context_tag": "ctx_other",
            "submitted_at": _local_ms(y, m, d, 19, 25),
            "submitted_day": day,
            "target_level": "III",
        },
    ]
    for ev in ev_items:
        changed, _ = store.upsert_competency_evidence(ev)
        assert changed, f"写入证据失败: {ev['id']}"
    return ses, ev_items


def _make_mock_reply(text: str = "临界点讨论已见进步，仍需跨情境复验。") -> str:
    return json.dumps(
        {
            "teacher_commentary": {
                "progress": "求导与图像判断稳定通过。",
                "issues": "临界点等号取舍曾出现条件遗漏。",
                "suggestion": "再完成一道新情境独立题确认稳定性。",
                "full_text": text,
            },
            "recommended_training": {
                "course_id": "oep",
                "scope": "ability",
                "scope_ids": ["ab_case_analysis"],
                "ability_ids": ["ab_case_analysis"],
                "difficulty_range": [45, 70],
                "novelty_range": [40, 70],
                "mode": "independent",
                "reason": "补齐跨情境稳定性证据。",
            },
        },
        ensure_ascii=False,
    )


class _DummyReportPage(_ReportHandlersMixin):
    """用于离线调用 _ReportHandlersMixin 的轻量宿主。"""

    def __init__(self, store: CourseStore, chat_fn=None):
        self.store = store
        self._mock_chat_fn = chat_fn

    def _build_role_chat_fn(self, role: str):
        return self._mock_chat_fn


def test_math_three_question_chain():
    """场景 1：提案第 02 节数学「函数」三题完整链路。"""
    with tempfile.TemporaryDirectory() as td:
        store = CourseStore(td)
        ses, _ = _seed_math_three_questions(store, day="2026-12-20")
        comp = store.get_competency_state()

        stats = compute_overview_stats(
            comp,
            course_id="oep",
            preset="custom",
            start_day="2026-12-20",
            end_day="2026-12-20",
            today="2026-12-20",
        )
        assert stats["completed_questions"] == 3, stats
        assert stats["independent_questions"] == 2, stats
        assert stats["assisted_questions"] == 1, stats
        assert stats["independent_part_passed"] == 3, stats
        assert stats["independent_part_total"] == 4, stats
        assert stats["hint_used_questions"] == 1, stats
        assert stats["duration_missing"] is False, stats
        assert stats["active_duration_ms"] == 30 * 60 * 1000, stats

        prof = build_profile_report(
            comp,
            "oep",
            start_day="2026-12-20",
            end_day="2026-12-20",
            chapter_id="M01",
            as_of_day="2026-12-20",
        )
        case_ab = prof["abilities"]["ab_case_analysis"]
        assert case_ab["independent_fail_count"] == 1, case_ab
        assert case_ab["independent_pass_count"] == 1, case_ab
        assert case_ab["assisted_count"] >= 1, case_ab
        assert case_ab["confirmed_level"] == "", f"单情境独立通过不应直接确认等级: {case_ab}"
        assert case_ab["status"] != "已确认", case_ab

        fw = comp["frameworks"]["oep"]
        ev_list = list(comp["evidence"].values())
        decision = decide_next_item(fw, ev_list, ses, today_day="2026-12-20", rng_seed=42)
        assert decision["stop"] is False, decision
        assert decision["target_ability_id"], decision
        assert decision["chapter_id"] == "M01", decision
        assert decision["effective_mode"] in ("test", "practice", "variant", "review"), decision
        assert decision["display_mode_label"], decision


def test_zero_extra_model_calls():
    """场景 2：零额外模型请求核对及单次触发、复用、失败不重试。"""
    with tempfile.TemporaryDirectory() as td:
        store = CourseStore(td)
        call_log = {"count": 0}

        def _forbid_chat(sys_prompt: str, user_text: str) -> str:
            call_log["count"] += 1
            raise AssertionError("浏览/汇总/缓存复用/无有效记录场景严禁调用模型")

        page = _DummyReportPage(store, chat_fn=_forbid_chat)

        # 0 条有效记录时各只读动作及生成点评均不得调模型
        for payload in (
            ("report_get_overview", {"course_id": "oep", "preset": "custom", "start_day": "2026-12-20", "end_day": "2026-12-20"}),
            ("report_get_profile", {"course_id": "oep", "preset": "custom", "start_day": "2026-12-20", "end_day": "2026-12-20"}),
            ("report_list_history", {"course_id": "oep"}),
            ("report_compare", {"report_id_a": "missing_a", "report_id_b": "missing_b"}),
        ):
            res = page._handle_report_action(payload[0], payload[1])
            assert res is not None and res.get("calls") == 0, (payload[0], res)

        r_empty = page._handle_report_action(
            "report_generate_commentary",
            {"course_id": "oep", "report_type": "weekly", "start_day": "2026-12-20", "end_day": "2026-12-20"},
        )
        assert r_empty["ok"] is False and r_empty["calls"] == 0, r_empty
        assert call_log["count"] == 0, call_log

        # 写入有效数据后，显式触发生成点评严格调用 1 次
        _seed_math_three_questions(store, day="2026-12-20")

        def _ok_chat(sys_prompt: str, user_text: str) -> str:
            call_log["count"] += 1
            return _make_mock_reply("第一份点评：重点巩固临界点取舍。")

        page._mock_chat_fn = _ok_chat
        r1 = page._handle_report_action(
            "report_generate_commentary",
            {"course_id": "oep", "report_type": "weekly", "start_day": "2026-12-20", "end_day": "2026-12-20"},
        )
        assert r1["ok"] is True and r1["created"] is True and r1["reused"] is False, r1
        assert r1["calls"] == 1 and call_log["count"] == 1, (r1, call_log)
        rep1_id = r1["report"]["id"]

        # 相同范围再次请求：直接复用缓存，0 次模型调用
        page._mock_chat_fn = _forbid_chat
        r2 = page._handle_report_action(
            "report_generate_commentary",
            {"course_id": "oep", "report_type": "weekly", "start_day": "2026-12-20", "end_day": "2026-12-20"},
        )
        assert r2["ok"] is True and r2["reused"] is True and r2["created"] is False, r2
        assert r2["calls"] == 0 and call_log["count"] == 1, (r2, call_log)
        assert r2["report"]["id"] == rep1_id

        # 再写入一份不同类型报告用于对比，对比/历史/概况/画像仍为 0 次调用
        page._mock_chat_fn = _ok_chat
        r_daily = page._handle_report_action(
            "report_generate_commentary",
            {"course_id": "oep", "report_type": "daily", "start_day": "2026-12-20", "end_day": "2026-12-20"},
        )
        assert r_daily["ok"] is True and call_log["count"] == 2
        rep2_id = r_daily["report"]["id"]

        page._mock_chat_fn = _forbid_chat
        assert page._handle_report_action("report_list_history", {"course_id": "oep"})["calls"] == 0
        cmp_res = page._handle_report_action("report_compare", {"report_id_a": rep1_id, "report_id_b": rep2_id})
        assert cmp_res["ok"] is True and cmp_res["calls"] == 0, cmp_res
        assert page._handle_report_action("report_get_overview", {"course_id": "oep", "preset": "custom", "start_day": "2026-12-20", "end_day": "2026-12-20"})["calls"] == 0
        assert page._handle_report_action("report_get_profile", {"course_id": "oep", "preset": "custom", "start_day": "2026-12-20", "end_day": "2026-12-20"})["calls"] == 0
        assert call_log["count"] == 2

        # 模拟失败（强制重生成）：严格仅 1 次调用、不重试、原报告与统计不受损
        fail_calls = {"count": 0}

        def _fail_chat(sys_prompt: str, user_text: str) -> str:
            fail_calls["count"] += 1
            raise RuntimeError("模拟模型超时")

        page._mock_chat_fn = _fail_chat
        rf = page._handle_report_action(
            "report_generate_commentary",
            {
                "course_id": "oep",
                "report_type": "weekly",
                "start_day": "2026-12-20",
                "end_day": "2026-12-20",
                "force_regenerate": True,
            },
        )
        assert rf["ok"] is False and rf["calls"] == 1 and fail_calls["count"] == 1, (rf, fail_calls)

        comp_after = store.get_competency_state()
        assert rep1_id in comp_after["reports"]
        assert comp_after["reports"][rep1_id]["teacher_commentary"]["full_text"] == "第一份点评：重点巩固临界点取舍。"
        stats_after = compute_overview_stats(
            comp_after, course_id="oep", preset="custom", start_day="2026-12-20", end_day="2026-12-20"
        )
        assert stats_after["completed_questions"] == 3


def test_cross_device_sync_and_regrade():
    """场景 3：跨端同步 + 重复同步去重 + 另一端重判 + 回传标过期 + devsync 单调合并。"""
    with tempfile.TemporaryDirectory() as dir_a, tempfile.TemporaryDirectory() as dir_b:
        store_a = CourseStore(dir_a)
        store_b = CourseStore(dir_b)

        _seed_math_three_questions(store_a, day="2026-12-20")
        comp_a = store_a.get_competency_state()
        orig_text = "原点评：临界点取舍遗漏，建议针对性复练。"
        rep, created, err = generate_teacher_commentary(
            comp_a,
            course_id="oep",
            report_type="weekly",
            start_day="2026-12-20",
            end_day="2026-12-20",
            chat_fn=lambda _s, _u: _make_mock_reply(orig_text),
        )
        assert created and not err and isinstance(rep, dict), err
        assert "ev_q1_p3" in rep["cited_evidence_ids"], rep["cited_evidence_ids"]
        assert rep["stale_by_regrade"] is False
        saved_rep = store_a.save_learning_report(rep)
        rid = saved_rep["id"]

        # A -> B 首次同步
        doc_a = store_a.sync_doc()
        assert "comp:ev:oep" in doc_a
        assert store_b.apply_sync_doc(doc_a) is True

        # 重复同步相同文档：题量与证据条数不增长
        ev_cnt_before = len(store_b.get_competency_state()["evidence"])
        assert store_b.apply_sync_doc(doc_a) is False
        comp_b = store_b.get_competency_state()
        assert len(comp_b["evidence"]) == ev_cnt_before == 5
        stats_b = compute_overview_stats(
            comp_b, course_id="oep", preset="custom", start_day="2026-12-20", end_day="2026-12-20"
        )
        assert stats_b["completed_questions"] == 3
        assert stats_b["independent_part_passed"] == 3
        assert stats_b["independent_part_total"] == 4

        # 在 B 端重判 Q1 第 3 小问为通过
        old_day = comp_b["evidence"]["ev_q1_p3"]["submitted_day"]
        updated_ev, stale_b = store_b.regrade_competency_evidence("ev_q1_p3", passed=True, cause="")
        assert updated_ev is not None
        assert updated_ev["rev"] == 2, updated_ev
        assert updated_ev["passed"] is True and updated_ev["cause"] == ""
        assert updated_ev["original_passed"] is False, updated_ev
        assert updated_ev["original_cause"] == "条件遗漏", updated_ev
        assert updated_ev["submitted_day"] == old_day, updated_ev
        assert rid in stale_b, stale_b

        # B -> A 回传同步
        assert store_a.apply_sync_doc(store_b.sync_doc()) is True
        comp_a2 = store_a.get_competency_state()
        stats_a2 = compute_overview_stats(
            comp_a2, course_id="oep", preset="custom", start_day="2026-12-20", end_day="2026-12-20"
        )
        assert stats_a2["completed_questions"] == 3
        assert stats_a2["independent_part_passed"] == 4
        assert stats_a2["independent_part_total"] == 4

        rep_a2 = comp_a2["reports"][rid]
        assert rep_a2["stale_by_regrade"] is True, rep_a2
        assert rep_a2["teacher_commentary"]["full_text"] == orig_text, rep_a2

        # 校验 devsync_docs 将 comp:ev:oep 视为单调合并文档（即使远端时间戳更旧也不被 LWW 丢弃）
        applied_changes: list[tuple[str, dict]] = []

        class _FakeLocal:
            def __init__(self, doc_val):
                self._doc_val = doc_val

            def docs(self):
                return {"course": copy.deepcopy(self._doc_val)}

            def apply(self, doc, changes):
                applied_changes.append((doc, copy.deepcopy(changes)))

            def changed(self):
                pass

            def dev_mode(self):
                return False

            def away_window(self):
                return None

            def peer_saw_me(self, _info):
                pass

            def away_priority(self, *_args):
                pass

            def set_dev_mode(self, _v):
                pass

        class _FakeSync(DocSyncMixin):
            def __init__(self, local_obj):
                self.local = local_obj
                self.my_id = "dev_a"
                self.lock = threading.Lock()
                self.state = {
                    "gone": {},
                    "peers": {"dev_b": {}},
                    "ledgers": {},
                    "status": {},
                    "track": {
                        "course": {
                            "comp:ev:oep": ["old_hash", 9999999999999],
                        }
                    },
                }

            def _peer_offset(self, _sender):
                return 0

            def mother_id(self):
                return "dev_b"

            def _voice_inventory(self):
                return {}

            def _stamp(self, local_docs):
                return {
                    "course": {
                        "comp:ev:oep": [9999999999999, local_docs["course"]["comp:ev:oep"]],
                    }
                }

            def _save(self):
                pass

        local_course = {"comp:ev:oep": copy.deepcopy(store_a.sync_doc()["comp:ev:oep"])}
        remote_ev_bucket = copy.deepcopy(local_course["comp:ev:oep"])
        remote_ev_bucket["ev_q1_p3"]["rev"] = 3
        remote_ev_bucket["ev_q1_p3"]["passed"] = False
        sync_obj = _FakeSync(_FakeLocal(local_course))
        sync_obj.merge(
            {
                "device": {"id": "dev_b"},
                "docs": {
                    "course": {
                        # 刻意使用极旧时间戳，若走 LWW 会被丢弃
                        "comp:ev:oep": [1000, remote_ev_bucket],
                    }
                },
            },
            init=False,
        )
        assert any(doc == "course" and "comp:ev:oep" in ch for doc, ch in applied_changes), (
            f"comp:ev:oep 必须走单调合并，不得被 LWW 忽略: {applied_changes}"
        )


def test_observation_dedup_cross_day_and_levels():
    """场景 4：5 小问拓展题观测去重、V 级跨日复验门槛、确认后连错标待复验、未测留空与列表降级。"""
    fw = build_pilot_framework("oep")
    comp = default_competency_state()
    comp["frameworks"]["oep"] = fw

    day1 = "2026-12-20"
    day2 = "2026-12-21"
    for idx in range(1, 6):
        upsert_evidence(
            comp,
            {
                "id": f"ev_ext_{idx}",
                "session_id": "ses_ext",
                "question_id": "q_ext_1",
                "part_index": idx,
                "part_count": 5,
                "course_id": "oep",
                "chapter_id": "M01",
                "ability_id": "ab_case_analysis",
                "dimension_id": "dim_logic",
                "effective_mode": "test",
                "assisted": False,
                "passed": True,
                "context_tag": "ctx_ext",
                "target_level": "V",
                "submitted_at": _local_ms(2026, 12, 20, 10, idx),
                "submitted_day": day1,
            },
        )

    stats = compute_overview_stats(
        comp, course_id="oep", preset="custom", start_day=day1, end_day=day1, today=day1
    )
    assert stats["completed_questions"] == 1, stats
    assert stats["independent_part_total"] == 5, stats
    assert stats["independent_part_passed"] == 5, stats

    prof1 = compute_ability_profile(list(comp["evidence"].values()), fw, today_day=day1)
    ab1 = prof1["abilities"]["ab_case_analysis"]
    assert ab1["sample_size"] == 1, ab1
    assert ab1["confirmed_level"] == "", f"单道 5 小问拓展题只能计 1 次观测，不得自行确认等级: {ab1}"
    assert ab1["preliminary_level"] == "V", ab1
    assert ab1["cross_day_review_passed"] is False, ab1

    # 未测维度严禁填 0；有效维度 < 3 时必须启用列表降级
    unmeasured_dims = [d for d in prof1["dimensions"] if d["id"] != "dim_logic"]
    assert unmeasured_dims and all(d["score"] is None for d in unmeasured_dims), unmeasured_dims
    assert prof1["valid_axes_count"] == 1 and prof1["use_list_fallback"] is True, prof1

    # 同日另一情境独立通过（无跨日复验）：可确认 IV，但不能确认 V
    upsert_evidence(
        comp,
        {
            "id": "ev_ext_ctx2",
            "session_id": "ses_ext2",
            "question_id": "q_ext_2",
            "part_index": 1,
            "part_count": 1,
            "course_id": "oep",
            "chapter_id": "M01",
            "ability_id": "ab_case_analysis",
            "dimension_id": "dim_logic",
            "effective_mode": "test",
            "assisted": False,
            "passed": True,
            "context_tag": "ctx_ext_2",
            "target_level": "V",
            "submitted_at": _local_ms(2026, 12, 20, 14, 0),
            "submitted_day": day1,
        },
    )
    prof2 = compute_ability_profile(list(comp["evidence"].values()), fw, today_day=day1)
    ab2 = prof2["abilities"]["ab_case_analysis"]
    assert ab2["confirmed_level"] == "IV", f"缺少跨日复验时最高确认 IV: {ab2}"
    assert ab2["cross_day_review_passed"] is False, ab2

    # 跨日延迟复验通过（submitted_day > first_pass_day 且 effective_mode == "review"）：确认 V
    upsert_evidence(
        comp,
        {
            "id": "ev_ext_review",
            "session_id": "ses_ext3",
            "question_id": "q_ext_3",
            "part_index": 1,
            "part_count": 1,
            "course_id": "oep",
            "chapter_id": "M01",
            "ability_id": "ab_case_analysis",
            "dimension_id": "dim_logic",
            "effective_mode": "review",
            "assisted": False,
            "passed": True,
            "context_tag": "ctx_ext_review",
            "target_level": "V",
            "submitted_at": _local_ms(2026, 12, 21, 9, 0),
            "submitted_day": day2,
        },
    )
    prof3 = compute_ability_profile(list(comp["evidence"].values()), fw, today_day=day2)
    ab3 = prof3["abilities"]["ab_case_analysis"]
    assert ab3["confirmed_level"] == "V", ab3
    assert ab3["cross_day_review_passed"] is True, ab3
    assert ab3["status"] == "已确认", ab3

    # 确认后连续独立失败：标记待复验，不立刻降级
    for idx, qid in enumerate(("q_fail_1", "q_fail_2"), start=1):
        upsert_evidence(
            comp,
            {
                "id": f"ev_post_fail_{idx}",
                "session_id": "ses_ext4",
                "question_id": qid,
                "part_index": 1,
                "part_count": 1,
                "course_id": "oep",
                "chapter_id": "M01",
                "ability_id": "ab_case_analysis",
                "dimension_id": "dim_logic",
                "effective_mode": "test",
                "assisted": False,
                "passed": False,
                "cause": "条件遗漏",
                "context_tag": f"ctx_fail_{idx}",
                "target_level": "V",
                "submitted_at": _local_ms(2026, 12, 21, 15, idx * 5),
                "submitted_day": day2,
            },
        )
    prof4 = compute_ability_profile(list(comp["evidence"].values()), fw, today_day=day2)
    ab4 = prof4["abilities"]["ab_case_analysis"]
    assert ab4["status"] == "待复验", ab4
    assert ab4["confirmed_level"] == "V", f"连续失败应标待复验而非立刻降级: {ab4}"


def test_cross_midnight_active_spans():
    """场景 5：跨午夜活跃时段按本地日期拆分，无时段时标记 duration_missing。"""
    s_ms = _local_ms(2026, 12, 20, 23, 45)
    e_ms = _local_ms(2026, 12, 21, 0, 15)
    split = split_active_spans_by_day([[s_ms, e_ms]])
    assert set(split.keys()) == {"2026-12-20", "2026-12-21"}, split
    assert split["2026-12-20"] == 15 * 60 * 1000, split
    assert split["2026-12-21"] == 15 * 60 * 1000, split

    comp = default_competency_state()
    ses = new_session("oep", session_id="ses_mid", started_at=s_ms)
    record_active_span(ses, s_ms, e_ms)
    comp["sessions"][ses["id"]] = ses
    upsert_evidence(
        comp,
        {
            "id": "ev_mid_1",
            "session_id": ses["id"],
            "question_id": "q_mid_1",
            "course_id": "oep",
            "chapter_id": "M01",
            "ability_id": "ab_domain_def",
            "effective_mode": "test",
            "passed": True,
            "submitted_at": s_ms + 5 * 60 * 1000,
            "submitted_day": local_day_from_ms(s_ms),
        },
    )

    st_d1 = compute_overview_stats(comp, course_id="oep", preset="custom", start_day="2026-12-20", end_day="2026-12-20")
    st_d2 = compute_overview_stats(comp, course_id="oep", preset="custom", start_day="2026-12-21", end_day="2026-12-21")
    st_ses = compute_overview_stats(comp, course_id="oep", preset="session", session_id=ses["id"])
    assert st_d1["active_duration_ms"] == 15 * 60 * 1000, st_d1
    assert st_d2["active_duration_ms"] == 15 * 60 * 1000, st_d2
    assert st_ses["active_duration_ms"] == 30 * 60 * 1000, st_ses

    # 无 active_spans 的会话必须标记 duration_missing=True
    comp_no_span = default_competency_state()
    ses_empty = new_session("oep", session_id="ses_no_span", started_at=s_ms)
    comp_no_span["sessions"][ses_empty["id"]] = ses_empty
    upsert_evidence(
        comp_no_span,
        {
            "id": "ev_ns_1",
            "session_id": ses_empty["id"],
            "question_id": "q_ns_1",
            "course_id": "oep",
            "chapter_id": "M01",
            "ability_id": "ab_domain_def",
            "effective_mode": "test",
            "passed": True,
            "submitted_at": s_ms,
            "submitted_day": "2026-12-20",
        },
    )
    st_ns = compute_overview_stats(comp_no_span, course_id="oep", preset="session", session_id=ses_empty["id"])
    assert st_ns["completed_questions"] == 1 and st_ns["duration_missing"] is True, st_ns


def test_convert_single_question_to_practice():
    """场景 6：独立题请求提示仅转换本题，不污染会话 mode。"""
    fw = build_pilot_framework("oep")
    ses = new_session("oep", mode="independent", scope="chapter", scope_ids=["M01"])
    update_session_current_question(ses, {"question_id": "q1", "effective_mode": "test", "assisted": False})

    ok = convert_question_to_practice(ses, "q1")
    assert ok is True
    assert ses["mode"] == "independent", ses
    assert ses["current_question"]["converted_to_practice"] is True, ses["current_question"]
    assert ses["current_question"]["effective_mode"] == "practice", ses["current_question"]
    assert ses["current_question"]["assisted"] is True, ses["current_question"]

    next_dec = decide_next_item(fw, [], ses, today_day="2026-12-20", rng_seed=7)
    assert next_dec["stop"] is False
    assert next_dec["planned_mode"] == "test" and next_dec["effective_mode"] == "test", next_dec


def test_diagnosis_budget_framework_diff_and_legacy_archive():
    """场景 7：诊断预算上限即停、能力框架差异保留与失败保旧、旧记录只读归档。"""
    fw = build_pilot_framework("oep")
    comp = default_competency_state()
    comp["frameworks"]["oep"] = fw

    diag_ses = new_session("oep", mode="smart", scope="diagnosis", budget_questions=2)
    d1 = decide_next_item(fw, list(comp["evidence"].values()), diag_ses, today_day="2026-12-20", rng_seed=1)
    assert d1["stop"] is False and d1["target_ability_id"], d1
    update_session_current_question(diag_ses, {"question_id": "diag_q1"})
    upsert_evidence(
        comp,
        {
            "id": "ev_diag_1",
            "session_id": diag_ses["id"],
            "question_id": "diag_q1",
            "course_id": "oep",
            "chapter_id": d1["chapter_id"] or "M01",
            "ability_id": d1["target_ability_id"],
            "effective_mode": "test",
            "passed": True,
            "submitted_day": "2026-12-20",
            "submitted_at": _local_ms(2026, 12, 20, 12, 0),
        },
    )

    d2 = decide_next_item(fw, list(comp["evidence"].values()), diag_ses, today_day="2026-12-20", rng_seed=2)
    assert d2["stop"] is False and d2["target_ability_id"] != d1["target_ability_id"], (d1, d2)
    update_session_current_question(diag_ses, {"question_id": "diag_q2"})
    upsert_evidence(
        comp,
        {
            "id": "ev_diag_2",
            "session_id": diag_ses["id"],
            "question_id": "diag_q2",
            "course_id": "oep",
            "chapter_id": d2["chapter_id"] or "M01",
            "ability_id": d2["target_ability_id"],
            "effective_mode": "test",
            "passed": True,
            "submitted_day": "2026-12-20",
            "submitted_at": _local_ms(2026, 12, 20, 12, 5),
        },
    )

    d3 = decide_next_item(fw, list(comp["evidence"].values()), diag_ses, today_day="2026-12-20", rng_seed=3)
    assert d3["stop"] is True, d3

    diag_prof = compute_ability_profile(list(comp["evidence"].values()), fw, today_day="2026-12-20")
    remaining = [a for aid, a in diag_prof["abilities"].items() if aid not in (d1["target_ability_id"], d2["target_ability_id"])]
    assert remaining and all(a["status"] == "待测" for a in remaining), remaining

    # 素养体系差异保留
    new_fw = copy.deepcopy(fw)
    # 改名临时 ID，但保持名称/描述不变，应被映射回旧 ID
    new_fw["dimensions"][0]["sub_abilities"][0]["id"] = "ab_domain_def_renamed_tmp"
    # 修改另一项描述，应记录到 changed
    new_fw["dimensions"][1]["sub_abilities"][0]["description"] += "（补充边界检验）"
    # 新增子能力
    new_fw["dimensions"][0]["sub_abilities"].append(
        {
            "id": "ab_new_extra",
            "name": "新定义符号适应",
            "description": "快速理解陌生运算符号的定义。",
            "criteria": {
                "I": "提示下复述新定义规则。",
                "II": "独立完成简单代入计算。",
                "III": "稳定完成复合新定义判断。",
                "IV": "能反推满足新定义的参数范围。",
                "V": "跨日复验陌生综合新定义题。",
            },
            "knowledge_points": ["新定义"],
            "chapter_ids": ["M01"],
        }
    )
    # 删除原 deduction 子能力（同步清理章节目标和知识点引用）
    removed_id = "ab_deduction"
    new_fw["dimensions"][1]["sub_abilities"] = [
        ab for ab in new_fw["dimensions"][1]["sub_abilities"] if ab["id"] != removed_id
    ]
    for tgt in new_fw["chapter_targets"].values():
        tgt["ability_ids"] = [a for a in tgt["ability_ids"] if a != removed_id]
    for kp_meta in new_fw["knowledge_points"].values():
        kp_meta["ability_ids"] = [a for a in kp_meta["ability_ids"] if a != removed_id]

    merged = diff_frameworks(fw, new_fw)
    assert merged["version"] == fw["version"] + 1, merged["version"]
    assert len(merged["diff_log"]) == 1, merged["diff_log"]
    log = merged["diff_log"][0]
    assert "ab_domain_def" in {ab["id"] for ab in merged["dimensions"][0]["sub_abilities"]}
    assert log["remapped_ids"].get("ab_domain_def_renamed_tmp") == "ab_domain_def", log
    assert "ab_new_extra" in log["added"], log
    assert removed_id in log["removed"], log
    assert any(c["id"] == "ab_case_analysis" for c in log["changed"]), log

    # generate_framework_ai 失败必须保留旧框架
    res_fw, err = generate_framework_ai(
        "oep",
        "M01 集合与逻辑",
        {"M01": {"target_level": "IV"}},
        lambda _s, _u: (_ for _ in ()).throw(RuntimeError("模拟失败")),
        old_fw=fw,
    )
    assert err and res_fw == fw, (res_fw, err)

    res_fw2, err2 = generate_framework_ai(
        "oep",
        "M01 集合与逻辑",
        {"M01": {"target_level": "IV"}},
        lambda _s, _u: "not valid json",
        old_fw=fw,
    )
    assert err2 and res_fw2 == fw, (res_fw2, err2)

    # 旧记录只读归档：绝不生成评估证据
    legacy_comp = default_competency_state()
    sample_legacy = {"M01": {"lessons": {"L1": {"status": "done", "review_count": 3}}}}
    arch = migrate_legacy_lesson_records(legacy_comp, "oep", sample_legacy)
    assert arch["read_only"] is True
    assert legacy_comp["legacy_archive"]["oep"]["read_only"] is True
    assert legacy_comp["legacy_archive"]["oep"]["data"] == sample_legacy
    assert len(legacy_comp["evidence"]) == 0


def test_nav_order_and_course_html_js_syntax():
    """场景 8：导航顺序校验与 build_course_html() 渲染及内联 JS 语法校验。"""
    shell_path = os.path.join(ROOT, "pages", "course_web", "shell_html.py")
    with open(shell_path, "r", encoding="utf-8") as fh:
        shell_src = fh.read()
    directory = shell_src.index('id="courseNavList"')
    report = shell_src.index('id="navViewReport"')
    settings = shell_src.index('<details id="courseSettings">')
    end = shell_src.index("</details>", settings)
    assert directory < report < settings
    for item in ("navViewStyle", "navViewModels", "navViewModules"):
        assert settings < shell_src.index(item) < end
    assert "navViewOverview" not in shell_src and "navViewStaged" not in shell_src

    html = build_course_html()
    assert "学习报告" in html and "课程设置" in html and "navViewReport" in html

    node_exe = shutil.which("node")
    if node_exe:
        scripts = re.findall(r"<script(?![^>]*\bsrc=)[^>]*>([\s\S]*?)</script>", html, re.IGNORECASE)
        assert scripts, "build_course_html 未包含任何内联 script"
        with tempfile.TemporaryDirectory() as td:
            for idx, code in enumerate(scripts):
                if not code.strip():
                    continue
                js_path = os.path.join(td, f"inline_{idx}.js")
                with open(js_path, "w", encoding="utf-8") as out:
                    out.write(code)
                proc = subprocess.run([node_exe, "--check", js_path], capture_output=True, text=True)
                assert proc.returncode == 0, f"inline script #{idx} JS 语法错误:\n{proc.stderr}"


def test_phases_one_to_five_invariants():
    """场景 9：验收六阶段核心不变量（富字段/反照搬/严格映射/无试点回退/无 cands[0] 回退/跨章教学指导）。"""
    import copy
    from course.competency_framework import (
        build_pilot_framework,
        candidate_abilities_for_chapter,
        validate_framework,
        build_assessment_plan_targets,
        normalize_assessment_plan,
        extract_competency_evidence,
    )
    from course.competency_evidence import build_profile_report
    from course.learning_report import build_competency_teaching_guidance
    from pages.course_page.handlers_gaokao import _GaokaoHandlersMixin
    from pages.course_page.handlers_report import _ReportHandlersMixin

    fw = build_pilot_framework("oep")
    ok_rich, errs_rich = validate_framework(fw, require_rich_fields=True)
    assert ok_rich, errs_rich

    # 禁止直接复制章节/课时标题作为子能力名
    copied = copy.deepcopy(fw)
    all_subs = [ab for d in copied["dimensions"] for ab in d["sub_abilities"]]
    bad_titles = []
    for idx, ab in enumerate(all_subs):
        ab["name"] = f"课时标题{idx}"
        bad_titles.append(ab["name"])
    ok_copy, errs_copy = validate_framework(copied, forbidden_titles=bad_titles, require_rich_fields=True)
    assert not ok_copy and any("目录" in e or "标题" in e or "课时" in e for e in errs_copy), errs_copy

    # 严格章节映射不填充无关能力
    strict_cands = candidate_abilities_for_chapter(fw, "NON_EXISTENT_CHAPTER", strict=True)
    assert strict_cands == [], strict_cands

    # 无已保存框架时返回 pending 空画像，绝不回退试点框架
    empty_comp = default_competency_state()
    empty_prof = build_profile_report(empty_comp, "oep", start_day="2026-12-01", end_day="2026-12-07", as_of_day="2026-12-07")
    assert empty_prof.get("framework_status") == "pending" and not empty_prof.get("dimensions")
    assert build_competency_teaching_guidance(empty_comp, "oep", "M01") == ""

    # 正式写入拒绝试点框架（use_ai=False）
    class _DummyStore:
        def __init__(self, comp):
            self._comp = comp
            self.upserted = []
        def get_competency_state(self):
            return self._comp
        def upsert_competency_evidence(self, item):
            self.upserted.append(item)

    class _DummyHandler(_ReportHandlersMixin, _GaokaoHandlersMixin):
        def __init__(self, store):
            self.store = store

    dummy_store = _DummyStore(empty_comp)
    dummy_h = _DummyHandler(dummy_store)
    res_pilot = dummy_h._handle_report_action("report_generate_framework", {"course_id": "oep", "use_ai": False})
    assert res_pilot["ok"] is False and res_pilot["calls"] == 0

    # 无已保存框架或缺少可靠 ability_id 时严禁写入 competency.evidence（禁止 cands[0] 回退）
    dummy_h._record_competency_evidence_safe("oep", "M01", {"id": "q1", "passed": True})
    assert dummy_store.upserted == []

    saved_comp = default_competency_state()
    saved_comp["frameworks"]["oep"] = fw
    saved_store = _DummyStore(saved_comp)
    saved_h = _DummyHandler(saved_store)
    saved_h._record_competency_evidence_safe("oep", "M01", {"id": "q2", "passed": True})
    assert saved_store.upserted == []
    saved_h._record_competency_evidence_safe(
        "oep", "M01",
        {"id": "q3", "competency_evidence": [{"part_index": 1, "ability_id": "fake_unknown", "passed": True}]},
    )
    assert saved_store.upserted == []

    # 有效预规划 + 严格归因写入，且跨章节生成教学指导（0 LLM 调用）
    targets = build_assessment_plan_targets(fw, {"target_ability_id": all_subs[0]["id"]}, chapter_id="M01", part_count=3)
    assert len(targets) == 3
    plan = normalize_assessment_plan([], targets, fw, 3)
    assert len(plan) == 3
    extracted = extract_competency_evidence(
        {"competency_evidence": [{"part_index": 1, "ability_id": plan[0]["ability_id"], "passed": False, "cause": "条件遗漏", "evidence_text": "漏端点"}]}
    )
    assert len(extracted) == 1 and extracted[0]["ability_id"] == plan[0]["ability_id"]
    saved_h._record_competency_evidence_safe("oep", "M01", {"id": "q4", "assessment_plan": plan, "competency_evidence": extracted})
    assert len(saved_store.upserted) == 1 and saved_store.upserted[0]["ability_id"] == plan[0]["ability_id"]

    saved_comp["evidence"][saved_store.upserted[0]["id"]] = {**saved_store.upserted[0], "submitted_day": "2026-12-07"}
    guide = build_competency_teaching_guidance(saved_comp, "oep", "M02", as_of_day="2026-12-07")
    assert guide and "条件遗漏" in guide


def test_vision_evidence_and_loop_metrics():
    """验证 evidence_source 提取、低置信度/拒判不写入证据，以及 4 项视觉闭环报告指标。"""
    from course.competency_framework import extract_competency_evidence
    from pages.course_page.handlers_gaokao import _GaokaoHandlersMixin

    fw = build_pilot_framework("oep")
    ab_id = fw["dimensions"][0]["sub_abilities"][0]["id"]

    # 1. evidence_source 合法值保留、非法值归一化为 image_transcription
    valid_evs = extract_competency_evidence(json.dumps({
        "verdict": "PASS",
        "transcription_confidence": "high",
        "competency_evidence": [
            {"part_index": 1, "ability_id": ab_id, "passed": True, "evidence_source": "diagram_observation"},
            {"part_index": 2, "ability_id": ab_id, "passed": True, "evidence_source": "unknown_src"},
        ],
    }))
    assert len(valid_evs) == 2
    assert valid_evs[0]["evidence_source"] == "diagram_observation"
    assert valid_evs[1]["evidence_source"] == "image_transcription"

    # 2. 低置信度或拒判 verdict 严禁产出证据
    for bad_payload in (
        {"verdict": "PASS", "transcription_confidence": "low", "competency_evidence": [{"ability_id": ab_id, "passed": True}]},
        {"verdict": "UNREADABLE", "transcription_confidence": "high", "competency_evidence": [{"ability_id": ab_id, "passed": False}]},
        {"verdict": "CONFLICT", "transcription_confidence": "high", "competency_evidence": [{"ability_id": ab_id, "passed": False}]},
        {"verdict": "QUESTION_INVALID", "transcription_confidence": "high", "competency_evidence": [{"ability_id": ab_id, "passed": False}]},
    ):
        assert extract_competency_evidence(json.dumps(bad_payload)) == [], bad_payload

    assert _GaokaoHandlersMixin._should_skip_competency_evidence({"verdict": "UNREADABLE"}) is True
    assert _GaokaoHandlersMixin._should_skip_competency_evidence({"verdict": "CONFLICT"}) is True
    assert _GaokaoHandlersMixin._should_skip_competency_evidence({"needs_rescan": True}) is True
    assert _GaokaoHandlersMixin._should_skip_competency_evidence({"needs_user_confirm": True}) is True
    assert _GaokaoHandlersMixin._should_skip_competency_evidence({"verdict": "PASS"}) is False

    # 3. 4 项轻量视觉闭环报告指标聚合（norm_issue_rate / correction_rate / draft_upload_rate / unreadable_rate）
    comp = default_competency_state()
    base_ms = _local_ms(2026, 12, 20, 10, 0)
    ev_rows = [
        {
            "id": "ev_v1", "question_id": "qv1", "course_id": "oep", "chapter_id": "M01",
            "ability_id": ab_id, "dimension_id": fw["dimensions"][0]["id"],
            "passed": False, "submitted_at": base_ms, "submitted_day": "2026-12-20",
            "sub_tags": ["跳步失分"], "has_draft_image": True,
        },
        {
            "id": "ev_v2", "question_id": "qv2", "course_id": "oep", "chapter_id": "M01",
            "ability_id": ab_id, "dimension_id": fw["dimensions"][0]["id"],
            "passed": True, "submitted_at": base_ms + 1000, "submitted_day": "2026-12-20",
            "is_retry": True, "submission_mode": "image_only", "image_count": 2,
        },
        {
            "id": "ev_v3", "question_id": "qv3", "course_id": "oep", "chapter_id": "M01",
            "ability_id": ab_id, "dimension_id": fw["dimensions"][0]["id"],
            "passed": False, "submitted_at": base_ms + 2000, "submitted_day": "2026-12-20",
            "is_retry": True, "verdict": "UNREADABLE",
        },
        {
            "id": "ev_v4", "question_id": "qv4", "course_id": "oep", "chapter_id": "M01",
            "ability_id": ab_id, "dimension_id": fw["dimensions"][0]["id"],
            "passed": True, "submitted_at": base_ms + 3000, "submitted_day": "2026-12-20",
        },
    ]
    for ev in ev_rows:
        upsert_evidence(comp, ev)
    # 注入原始视觉统计字段（normalize_evidence 当前未透传这些扩展键，按存储层或未来扩展结构测聚合逻辑）
    comp["evidence"]["ev_v1"]["sub_tags"] = ["跳步失分"]
    comp["evidence"]["ev_v1"]["has_draft_image"] = True
    comp["evidence"]["ev_v2"]["is_retry"] = True
    comp["evidence"]["ev_v2"]["submission_mode"] = "image_only"
    comp["evidence"]["ev_v2"]["image_count"] = 2
    comp["evidence"]["ev_v3"]["is_retry"] = True
    comp["evidence"]["ev_v3"]["verdict"] = "UNREADABLE"

    ov = compute_overview_stats(comp, course_id="oep", preset="custom", start_day="2026-12-20", end_day="2026-12-20", today="2026-12-20")
    assert ov["norm_issue_rate"] == 0.25, ov["norm_issue_rate"]
    assert ov["correction_rate"] == 0.5, ov["correction_rate"]
    assert ov["draft_upload_rate"] == 0.5, ov["draft_upload_rate"]
    assert ov["unreadable_rate"] == 0.25, ov["unreadable_rate"]


def test_handler_evidence_retry_upsert():
    """同一题订正重批后，能力证据应能从“首次失败”更新为“通过”。"""
    class _DummyGaokao(_GaokaoHandlersMixin):
        pass

    with tempfile.TemporaryDirectory() as td:
        store = CourseStore(td)
        store.save_competency_framework("oep", build_pilot_framework("oep"))
        page = _DummyGaokao()
        page.store = store
        ex = {
            "id": "ex_retry_competency", "chapter_id": "M01", "part_count": 1,
            "assessment_plan": [{
                "part_index": 1, "ability_id": "ab_deduction",
                "dimension_id": "dim_logic", "target_level": "III",
            }],
            "passed": False, "cause": "推理断裂", "process_feedback": "首次作答有误",
            "difficulty": 50, "novelty": 40, "effective_mode": "test",
        }
        page._record_competency_evidence_safe("oep", "M01", ex)
        ev_id = "ev_gk_oep_ex_retry_competency_p1"
        first = store.get_competency_state()["evidence"][ev_id]
        assert first["passed"] is False and first["rev"] == 1
        ex["passed"] = True
        ex["cause"] = ""
        ex["process_feedback"] = "订正后正确"
        page._record_competency_evidence_safe("oep", "M01", ex)
        second = store.get_competency_state()["evidence"][ev_id]
        assert second["passed"] is True and second["rev"] == 2
        assert second["evidence_text"] == "订正后正确"


def test_review_before_practice_publication():
    """审核失败不得替换当前题、污染排队题或登记训练；解题必须使用重排后的图。"""
    from types import SimpleNamespace
    from unittest.mock import patch
    from course.gaokao_rubric import question_text
    from course.oep_math import OEPMathStore
    from pages.course_page.page import CoursePage

    with tempfile.TemporaryDirectory() as td:
        page = object.__new__(CoursePage)
        page.store = CourseStore(td)
        page.oep_math = OEPMathStore(td, course_store=page.store)
        page.gaokao_physics = SimpleNamespace(snapshot=lambda: {})
        page.gaokao_chinese = page.gaokao_chemistry = page.gaokao_biology = page.gaokao_english = None
        page.ai_store = SimpleNamespace()
        page.attempt_media = None
        page._ai_profile = lambda role: None
        for stem in ("如下图所示，求角度。", "下图为电路示意图。", "See the diagram below."):
            try:
                page._review_exercise_draft({"stem": stem, "solution": "解答"}, "oep")
                raise AssertionError("缺少题图的题目不应通过审核")
            except RuntimeError as exc:
                assert "未提供的配图" in str(exc)
        plain = {"stem": "求函数图像与横轴的交点。", "solution": "解答"}
        assert page._review_exercise_draft(plain, "oep") == plain
        page._ai_profile = lambda role: {"model": "mock"} if role in ("generator", "verifier") else None
        page.store.save_competency_framework("oep", build_pilot_framework("oep"))
        session = page._handle_report_action("training_session_start", {
            "course_id": "oep", "mode": "independent", "scope": "chapter", "scope_ids": ["M01"],
        })["session"]
        body = {"module_id": "M01", "session_id": session["id"]}
        initial = {"stem": "原题", "answer": "1", "solution": "原解"}
        with patch("course.oep_math.call_model_text", return_value=json.dumps(initial)):
            old = page.oep_math.generate_exercise("M01", profile={"model": "mock"})
        draft = {"stem": "观察图形", "answer": "A", "question_type": "choice", "options": ["甲", "乙"],
                 "diagram_svg": '<svg viewBox="0 0 100 80"><circle cx="45" cy="40" r="22"/></svg>'}
        before = copy.deepcopy(page.store.get_competency_state()["sessions"][session["id"]])
        with patch("course.oep_math.call_model_text", return_value=json.dumps(draft)), patch(
            "course.question_media_review.review_question_images",
            return_value={"image_verification": {"status": "failed_unverified", "reason": "字号过小"}},
        ):
            for keep in (False, True):
                r = page._handle_gaokao_action("oep_generate_exercise", dict(body, keep_current=keep))
                assert not r["ok"] and "字号过小" in r["error"], r
        assert page.store.get_competency_state()["sessions"][session["id"]] == before
        reopened = OEPMathStore(td, course_store=CourseStore(td))
        for st in (page.oep_math, reopened):
            snap = st.snapshot("oep")
            assert snap["current_exercise"]["id"] == old["id"] and not snap["exercise_queue"]
            assert [x["id"] for x in st._state["recent_questions"]["M01"]] == [old["id"]]

        convert = {"course_id": "oep", "module_id": "M01", "question_id": old["id"]}
        action = "training_session_convert_practice"
        assert not page._handle_report_action(action, dict(convert, question_id="stale"))["ok"]
        assert page._handle_report_action(action, convert)["ok"]
        assert page.oep_math.snapshot("oep")["current_exercise"]["converted_to_practice"]

        steps = []
        def review(ex, **kwargs):
            steps.append(kwargs["max_rounds"])
            out = dict(ex)
            out.pop("diagram_svg", None)
            out["question_images"] = ["重排后"]
            out["image_verification"] = {"status": "fixed" if len(steps) == 1 else "passed"}
            return out

        def solve(profile, ex, **kwargs):
            assert ex["question_images"] == ["重排后"] and not ex.get("diagram_svg")
            assert "A. 甲\nB. 乙" in question_text(ex)
            steps.append("解题")
            return dict(ex, verified=True, stem="修订题干", solution="最终解答")

        with patch("course.oep_math.call_model_text", return_value=json.dumps(draft)), patch(
            "course.question_media_review.review_question_images", side_effect=review,
        ), patch("course.course_ai.verify_and_correct_exercise", side_effect=solve):
            result = page._handle_gaokao_action("oep_generate_exercise", body)
        assert result["ok"] and steps == [2, "解题", 1], result
        final = result["exercise"]
        assert final["solution"] == "最终解答" and final["image_verification"]["status"] == "fixed"
        assert page.store.get_competency_state()["sessions"][session["id"]]["current_question"]["stem"] == "修订题干"


def test_immersive_teacher_confirmation_feeds_learning_report():
    """沉浸式刷题经主教师 [NEXT_READY] 确认也应写入学习报告；转练题按辅助练习计量，本次训练按场次筛选。"""
    from types import SimpleNamespace
    from course.oep_math import OEPMathStore
    from course.competency_framework import build_assessment_plan_targets
    from course.competency_evidence import _is_independent_ev
    from pages.course_page.page import CoursePage

    with tempfile.TemporaryDirectory() as td:
        store = CourseStore(td)
        fw = build_pilot_framework("oep")
        store.save_competency_framework("oep", fw)
        oep = OEPMathStore(td, course_store=store)
        page = object.__new__(CoursePage)
        page.data_dir = td
        page.store = store
        page.oep_math = oep
        page.gaokao_physics = page.gaokao_chinese = page.gaokao_chemistry = None
        page.gaokao_biology = page.gaokao_english = None
        page.ai_store = SimpleNamespace()
        page.registry = SimpleNamespace(get=lambda _cid: SimpleNamespace(name="高考数学"))
        page._teacher_jobs_lock = threading.Lock()
        page._teacher_jobs = {}
        page._web_server = None
        page._destroyed = False
        page.attempt_media = None
        page._ai_profile = lambda role="teacher": None
        page._build_learner_summary = lambda course: ""

        rstart = page._handle_report_action("training_session_start", {
            "course_id": "oep", "mode": "independent", "scope": "chapter",
            "scope_ids": ["M01"], "question_type": "normal",
        })
        assert rstart and rstart["ok"], rstart
        sid = rstart["session"]["id"]
        all_abs = [ab for dim in fw["dimensions"] for ab in dim["sub_abilities"]]
        targets = build_assessment_plan_targets(
            fw, {"target_ability_id": all_abs[0]["id"]}, chapter_id="M01", part_count=1,
        )

        def _raw_ex(ex_id, stem):
            return {
                "id": ex_id, "module_id": "M01", "stem": stem, "expected_answer": "1",
                "answer": "1", "solution": "解析", "status": "pending", "question_type": "normal",
                "difficulty": 50, "novelty": 40,
            }

        ex1 = _raw_ex("ex_teacher_ev_1", "第一题")
        with oep._lock:
            oep._state.setdefault("exercises", {})["M01"] = ex1
            oep._save()
        ex1 = page._finalize_exercise_competency_plan(
            oep, "M01", ex1, targets, 1, sid, "test", fw, keep_current=False,
        )
        assert ex1.get("assessment_plan") and ex1.get("training_session_id") == sid, ex1
        ses_now = store.get_competency_state()["sessions"][sid]
        assert ses_now["current_question"]["question_id"] == ex1["id"], ses_now
        assert ex1["id"] in ses_now["question_ids"], ses_now

        seen = {}
        def teacher(**kw):
            seen.update(kw)
            return {"exchange": {"id": 123, "reply": "做对了！[NEXT_READY]"}, "context": {}}

        page.ai_store = SimpleNamespace(ask_teacher=teacher)

        def _ask_and_wait(ex_id, **extra):
            r = page._handle_ai_action("ai_teacher_ask", {
                "course": "oep", "unit": "M01", "prompt": "交卷",
                "exercise_id": ex_id, "practice_mode": True, **extra,
            })
            assert r and r.get("ok") and r.get("job_id"), r
            for _ in range(300):
                st = page._handle_ai_action("ai_teacher_job_status", {"job_id": r["job_id"]})
                if st.get("status") != "running":
                    return st
                time.sleep(0.01)
            raise AssertionError("teacher ask job timeout")

        # N0：主教师确认后，本次作答要写入 competency.evidence 并计入学习报告
        # 一页尚未入库、一页为原图引用：按提交顺序传原图，历史只保留轻量引用。
        page.attempt_media = SimpleNamespace(read_bytes=lambda sha, **kw: (b"b", "image/png"))
        url = "data:image/png;base64,"
        ref = {"sha256": "1" * 64}
        st1 = _ask_and_wait(ex1["id"], image_refs=[{"data_url": url + "YQ=="}, ref])
        assert st1.get("status") == "done" and st1.get("teacher_confirmed") is True, st1
        assert seen["image_data"] == [url + "YQ==", url + "Yg=="] and seen["image_refs"] == [ref]
        comp = store.get_competency_state()
        evs1 = [ev for ev in comp["evidence"].values() if ev.get("question_id") == ex1["id"]]
        assert evs1, "teacher confirmation must write competency evidence"
        assert all(ev.get("passed") and ev.get("session_id") == sid and ev.get("effective_mode") == "test"
                   and not ev.get("assisted") for ev in evs1), evs1
        ov1 = page._handle_report_action("report_get_overview", {
            "course_id": "oep", "preset": "session", "session_id": sid,
            "start_day": "2026-01-01", "end_day": "2026-01-07",
        })["overview"]
        assert ov1["completed_questions"] == 1 and ov1["independent_questions"] == 1, ov1
        assert ov1["period"]["session_id"] == sid
        assert ov1["period"]["start_day"] == local_day_from_ms(ses_now["started_at"]), ov1["period"]
        # 重放同一条 [NEXT_READY] 不应再次递增证据 rev 或重复计入本次训练。
        _revs_before = {eid: int(ev.get("rev") or 1) for eid, ev in comp["evidence"].items()
                        if ev.get("question_id") == ex1["id"]}
        assert _revs_before
        st1_again = _ask_and_wait(ex1["id"])
        assert st1_again.get("status") == "done" and st1_again.get("teacher_confirmed") is True, st1_again
        comp = store.get_competency_state()
        _revs_after = {eid: int(ev.get("rev") or 1) for eid, ev in comp["evidence"].items()
                       if ev.get("question_id") == ex1["id"]}
        assert _revs_after == _revs_before, (_revs_before, _revs_after)
        ov1_again = page._handle_report_action("report_get_overview", {
            "course_id": "oep", "preset": "session", "session_id": sid,
            "start_day": "2026-01-01", "end_day": "2026-01-07",
        })["overview"]
        assert ov1_again["completed_questions"] == 1 and ov1_again["independent_questions"] == 1, ov1_again

        # N1：独立题被前端转为辅助练习后，即使证据原文是 test，也不能再按独立题统计
        ex2 = _raw_ex("ex_teacher_ev_2", "第二题")
        with oep._lock:
            oep._state["exercises"]["M01"] = ex2
            oep._save()
        ex2 = page._finalize_exercise_competency_plan(
            oep, "M01", ex2, targets, 1, sid, "test", fw, keep_current=False,
        )
        rconv = page._handle_report_action("training_session_convert_practice", {
            "session_id": sid, "question_id": ex2["id"],
        })
        assert rconv and rconv["ok"], rconv
        assert rconv["session"]["current_question"]["converted_to_practice"] is True, rconv["session"]
        st2 = _ask_and_wait(ex2["id"])
        assert st2.get("status") == "done" and st2.get("teacher_confirmed") is True, st2
        comp = store.get_competency_state()
        evs2 = [ev for ev in comp["evidence"].values() if ev.get("question_id") == ex2["id"]]
        assert evs2 and all(ev.get("effective_mode") == "practice" and ev.get("assisted") is True
                            and ev.get("converted_to_practice") is True and not _is_independent_ev(ev)
                            for ev in evs2), evs2
        ov2 = page._handle_report_action("report_get_overview", {
            "course_id": "oep", "preset": "session", "session_id": sid,
            "start_day": "2026-01-01", "end_day": "2026-01-07",
        })["overview"]
        assert ov2["completed_questions"] == 2, ov2
        assert ov2["independent_questions"] == 1 and ov2["assisted_questions"] == 1, ov2
        assert ov2["hint_used_questions"] == 1, ov2

        # N2：队列中 keep_current 的题只登记 question_ids，不抢走 current_question
        ex3 = _raw_ex("ex_teacher_ev_3", "排队题")
        with oep._lock:
            oep._state.setdefault("exercise_queue", {})["M01"] = [ex3]
            oep._save()
        ex3 = page._finalize_exercise_competency_plan(
            oep, "M01", ex3, targets, 1, sid, "test", fw, keep_current=True,
        )
        ses_after = store.get_competency_state()["sessions"][sid]
        assert ex3["id"] in ses_after["question_ids"], ses_after
        assert ses_after["current_question"]["question_id"] == ex2["id"], ses_after

        # N3：画像的「本次训练」必须按 session_id 过滤，而不是只按日期/旧日期窗口
        upsert_evidence(comp, {
            "id": "ev_teacher_other_session", "session_id": "ses_other_profile",
            "question_id": "q_other", "course_id": "oep", "chapter_id": "M01",
            "ability_id": all_abs[1]["id"], "dimension_id": fw["dimensions"][0]["id"],
            "effective_mode": "test", "passed": True, "submitted_at": _local_ms(2026, 12, 20, 12, 0),
            "submitted_day": "2026-12-20",
        })
        store.save_competency_state(comp)
        prof = page._handle_report_action("report_get_profile", {
            "course_id": "oep", "preset": "session", "session_id": sid,
            "start_day": "2026-01-01", "end_day": "2026-01-07",
        })
        assert prof["ok"], prof
        assert prof["profile"]["abilities"][all_abs[1]["id"]]["sample_size"] == 0, prof["profile"]["abilities"][all_abs[1]["id"]]
        assert prof["profile"]["abilities"][all_abs[0]["id"]]["sample_size"] > 0
        assert prof["period"]["session_id"] == sid
        assert prof["period"]["start_day"] == ov2["period"]["start_day"]

        # 初次打开「本次训练」且未带 session_id：自动选最近场次，日期沿用该场次而不是前端预填的 7 天
        ov3 = page._handle_report_action("report_get_overview", {
            "course_id": "oep", "preset": "session",
            "start_day": "2026-01-01", "end_day": "2026-01-07",
        })["overview"]
        assert ov3["period"]["session_id"] == sid and ov3["completed_questions"] == 2, ov3

        # 先有独立证据、后来才转练：旧证据也必须改计为辅助练习，不能继续算独立题。
        rev_before = {eid: int(ev.get("rev") or 1) for eid, ev in store.get_competency_state()["evidence"].items()
                      if ev.get("question_id") == ex1["id"]}
        rlate = page._handle_report_action("training_session_convert_practice", {
            "session_id": sid, "question_id": ex1["id"],
        })
        assert rlate and rlate.get("ok"), rlate
        comp_late = store.get_competency_state()
        late_evs = [ev for ev in comp_late["evidence"].values() if ev.get("question_id") == ex1["id"]]
        assert late_evs and all(
            ev.get("effective_mode") == "practice" and ev.get("assisted") is True
            and ev.get("converted_to_practice") is True and not _is_independent_ev(ev)
            for ev in late_evs
        ), late_evs
        rev_after = {eid: int(ev.get("rev") or 1) for eid, ev in comp_late["evidence"].items()
                     if ev.get("question_id") == ex1["id"]}
        assert all(rev_after[eid] > rev_before[eid] for eid in rev_before), (rev_before, rev_after)
        rlate_again = page._handle_report_action("training_session_convert_practice", {
            "session_id": sid, "question_id": ex1["id"],
        })
        assert rlate_again and rlate_again.get("ok"), rlate_again
        rev_again = {eid: int(ev.get("rev") or 1) for eid, ev in store.get_competency_state()["evidence"].items()
                     if ev.get("question_id") == ex1["id"]}
        assert rev_again == rev_after, (rev_after, rev_again)
        ov_late = page._handle_report_action("report_get_overview", {
            "course_id": "oep", "preset": "session", "session_id": sid,
            "start_day": "2026-01-01", "end_day": "2026-01-07",
        })["overview"]
        assert ov_late["independent_questions"] == 0 and ov_late["assisted_questions"] == 2, ov_late
        # 不属于本会话的题号不能借转练请求改写证据。
        bad_conv = page._handle_report_action("training_session_convert_practice", {
            "session_id": sid, "question_id": "q_not_in_session",
        })
        assert bad_conv and bad_conv.get("ok") is False, bad_conv


def test_builtin_formal_sessions_feed_competency_report():
    """内置三科正式完成的练习也要写入能力证据，不能只落在旧统计里。"""
    from types import SimpleNamespace
    from pages.course_page.page import CoursePage
    import config

    old_flag = getattr(config, "COURSE_STAGE0_TRIAL_ONLY", True)
    with tempfile.TemporaryDirectory() as td:
        store = CourseStore(td)
        for cid in ("music", "literature", "english"):
            stale = build_pilot_framework(cid)
            stale["dimensions"][0]["sub_abilities"][0]["id"] = "ab_ai_legacy_" + cid
            store.save_competency_framework(cid, stale)
        page = object.__new__(CoursePage)
        page.store = store
        page._ai_profile = lambda role="teacher": None
        page._web_server = None
        page._destroyed = False
        config.COURSE_STAGE0_TRIAL_ONLY = True
        try:
            def _ev_count(cid):
                return sum(
                    1 for ev in (store.get_competency_state().get("evidence") or {}).values()
                    if ev.get("course_id") == cid
                )

            # 试学期间即使框架已存在、直接走证据入口，也不能写进正式证据。
            assert store.record_reusable_practice_evidence("music", "0.1", score=88.0) is None
            r = page._handle_builtin_action("finish_theory_session", {
                "unit_id": "0.1", "results": [], "practice_mode": "similar",
            })
            assert r and r.get("ok") and r.get("trial_only") is True, r
            assert _ev_count("music") == 0, store.get_competency_state().get("evidence")

            config.COURSE_STAGE0_TRIAL_ONLY = False
            # 旧版模型自选 ID 的框架，读报告时就应自动修复为 Stage 0 规范 ID。
            repaired = page._handle_report_action("report_get_overview", {"course_id": "music", "preset": "7d"})
            assert repaired and repaired.get("ok"), repaired
            assert builtin_framework_aligned("music", store.get_competency_state()["frameworks"]["music"])
            for cid in ("music", "literature", "english"):
                rf = page._handle_report_action("report_generate_framework", {"course_id": cid, "use_ai": True})
                assert rf and rf.get("ok"), rf
                aligned = store.get_competency_state()["frameworks"][cid]
                assert builtin_framework_aligned(cid, aligned), aligned
                canonical = build_builtin_framework(cid)
                assert [ab["id"] for d in aligned["dimensions"] for ab in d["sub_abilities"]] == [
                    ab["id"] for d in canonical["dimensions"] for ab in d["sub_abilities"]
                ]
                assert "0.1" in aligned["chapter_targets"]
                assert any(ch.get("id") == "0.1" for ch in page._list_subject_chapters(cid))

            r = page._handle_builtin_action("finish_theory_session", {
                "unit_id": "0.1", "results": [], "practice_mode": "similar",
            })
            assert r and r.get("ok"), r
            assert _ev_count("music") == 1, store.get_competency_state().get("evidence")

            r = page._handle_builtin_action("finish_performance_session", {
                "unit_id": "0.1", "takes": [], "practice_mode": "similar",
            })
            assert r and r.get("ok"), r
            assert _ev_count("music") == 2, store.get_competency_state().get("evidence")

            r = page._handle_builtin_action("lit_submit_session", {
                "payload": {"unit_id": "0.1", "practice_mode": "similar"},
                "use_ai": False, "record": True,
            })
            assert r and r.get("ok"), r
            assert _ev_count("literature") == 1, store.get_competency_state().get("evidence")

            r = page._handle_builtin_action("eng_start_drill", {
                "unit_id": "0.1", "practice_mode": "similar", "force_ai": False,
            })
            assert r and r.get("ok") and r.get("session"), r
            sess = r["session"]
            answers = {}
            for q in (sess.get("questions") or []):
                qid = str((q or {}).get("id") or "")
                if qid:
                    answers[qid] = "A"
                    break
            r = page._handle_builtin_action("eng_submit_drill", {
                "session": sess, "answers": answers, "record": True,
            })
            assert r and r.get("ok"), r
            assert _ev_count("english") == 1, store.get_competency_state().get("evidence")

            r = page._handle_builtin_action("eng_submit_writing", {
                "payload": {
                    "unit_id": "0.1", "unit": "0.1", "draft": "This is a test.",
                    "practice_mode": "similar",
                },
                "use_ai": False, "record": True,
            })
            assert r and r.get("ok"), r
            assert _ev_count("english") == 2, store.get_competency_state().get("evidence")

            for cid, expected in (("music", 2), ("literature", 1), ("english", 2)):
                prof_res = page._handle_report_action("report_get_profile", {"course_id": cid, "preset": "7d"})
                assert prof_res and prof_res.get("ok"), prof_res
                assert any((a.get("sample_size") or 0) > 0
                           for a in (prof_res["profile"].get("abilities") or {}).values()), prof_res["profile"].get("abilities")
                assert any(ch.get("id") == "0.1" for ch in (prof_res.get("chapters") or [])), prof_res.get("chapters")
                assert _ev_count(cid) == expected

            # 同一提交重放（双击/重试）：session 和 evidence 都只能有一条。
            r = page._handle_builtin_action("finish_theory_session", {
                "unit_id": "0.1", "results": [], "practice_mode": "similar",
            })
            assert r and r.get("ok"), r
            r = page._handle_builtin_action("finish_performance_session", {
                "unit_id": "0.1", "takes": [], "practice_mode": "similar",
            })
            assert r and r.get("ok"), r
            r = page._handle_builtin_action("lit_submit_session", {
                "payload": {"unit_id": "0.1", "practice_mode": "similar"},
                "use_ai": False, "record": True,
            })
            assert r and r.get("ok"), r
            r = page._handle_builtin_action("eng_submit_drill", {
                "session": sess, "answers": answers, "record": True,
            })
            assert r and r.get("ok"), r
            r = page._handle_builtin_action("eng_submit_writing", {
                "payload": {
                    "unit_id": "0.1", "unit": "0.1", "draft": "This is a test.",
                    "practice_mode": "similar",
                },
                "use_ai": False, "record": True,
            })
            assert r and r.get("ok"), r
            assert [_ev_count(cid) for cid in ("music", "literature", "english")] == [2, 1, 2]

            # 带错题的重放也不能在 record_session 之前重复累积 weak_count。
            wrong_body = {
                "unit_id": "0.1",
                "results": [{"correct": False, "kind": "staff_note", "prompt": "replay weak probe", "target": {}}],
                "practice_mode": "similar",
            }
            rw = page._handle_builtin_action("finish_theory_session", wrong_body)
            assert rw and rw.get("ok"), rw
            w1 = [it for it in store.snapshot()["weak_items"] if it.get("prompt") == "replay weak probe"]
            assert w1, store.snapshot().get("weak_items")
            count1 = int(w1[0].get("wrong_count") or 0)
            rw = page._handle_builtin_action("finish_theory_session", wrong_body)
            assert rw and rw.get("ok"), rw
            w2 = [it for it in store.snapshot()["weak_items"] if it.get("prompt") == "replay weak probe"]
            assert len(w2) == len(w1) and int(w2[0].get("wrong_count") or 0) == count1, (w1, w2)
        finally:
            config.COURSE_STAGE0_TRIAL_ONLY = old_flag


def test_session_binding_and_question_evidence_isolation():
    """开始训练只接管本 scope 的未完成题；同题跨场次证据互不覆盖。"""
    from types import SimpleNamespace
    from course.oep_math import OEPMathStore
    from course.competency_framework import build_assessment_plan_targets
    from pages.course_page.page import CoursePage

    with tempfile.TemporaryDirectory() as td:
        store = CourseStore(td)
        fw = build_pilot_framework("oep")
        store.save_competency_framework("oep", fw)
        oep = OEPMathStore(td, course_store=store)
        page = object.__new__(CoursePage)
        page.store = store
        page.oep_math = oep
        page.gaokao_physics = page.gaokao_chinese = page.gaokao_chemistry = None
        page.gaokao_biology = page.gaokao_english = None
        page.ai_store = SimpleNamespace()
        page.registry = SimpleNamespace(get=lambda _cid: SimpleNamespace(name="OEP"))
        page._web_server = None
        page._destroyed = False
        page.attempt_media = None
        page._ai_profile = lambda role="teacher": None
        page._build_learner_summary = lambda course: ""

        ex = {
            "id": "ex_scope_1", "module_id": "M01", "stem": "scope test",
            "expected_answer": "1", "answer": "1", "solution": "s",
            "status": "pending", "question_type": "normal", "difficulty": 50, "novelty": 40,
        }
        with oep._lock:
            oep._state.setdefault("exercises", {})["M01"] = dict(ex)
            oep._save()

        # 报告入口只接续本次范围内的待练题，并同步登记到会话。
        with oep._lock:
            oep._state['exercises']['M01'] = dict(ex, teacher_confirmed=True)
            oep._state.setdefault('exercise_queue', {})['M01'] = [
                dict(ex, status='open', id='queue_1'), dict(ex, status='open', id='queue_2')]
        request = {'course_id': 'oep', 'scope': 'chapter', 'scope_ids': ['M02']}
        mismatch = page._handle_report_action('training_session_start', request)
        assert not mismatch['session'].get('current_question') and len(oep.snapshot()['exercise_queue']) == 2
        request['scope_ids'] = ['M01']
        resumed = page._handle_report_action('training_session_start', request)
        assert resumed['session']['current_question']['question_id'] == 'queue_1', resumed
        assert resumed['practice']['current_exercise']['id'] == 'queue_1'
        assert [q['id'] for q in oep.snapshot()['exercise_queue']] == ['queue_2']
        with oep._lock:
            oep._state['exercises']['M01'] = dict(ex)
            oep._state['exercise_queue']['M01'] = []
            oep._save()

        # 目标是 M02，但练习器 current_exercise 还是 M01 的题：不能塞进新会话。
        r_other = page._handle_report_action("training_session_start", {
            "course_id": "oep", "mode": "smart", "scope": "chapter", "scope_ids": ["M02"],
        })
        assert r_other and r_other.get("ok"), r_other
        assert not r_other["session"].get("current_question"), r_other["session"]
        assert r_other["session"]["question_ids"] == [], r_other["session"]

        r_start = page._handle_report_action("training_session_start", {
            "course_id": "oep", "mode": "smart", "scope": "chapter", "scope_ids": ["M01"],
        })
        assert r_start and r_start.get("ok"), r_start
        ses = r_start["session"]
        sid = ses["id"]
        assert ses["current_question"]["question_id"] == ex["id"], ses
        assert ex["id"] in ses["question_ids"], ses

        target_ab = fw["dimensions"][0]["sub_abilities"][0]["id"]
        targets = build_assessment_plan_targets(
            fw, {"target_ability_id": target_ab}, chapter_id="M01", part_count=1,
        )
        ex = page._finalize_exercise_competency_plan(
            oep, "M01", dict(ex), targets, 1, sid, "test", fw, keep_current=False,
        )
        page._record_competency_evidence_safe("oep", "M01", {**ex, "passed": True}, session_id=sid)
        before = store.get_competency_state()["evidence"]
        old_rows = {eid: ev for eid, ev in before.items() if ev.get("question_id") == ex["id"]}
        assert old_rows and all(ev.get("session_id") == sid and ev.get("effective_mode") == "test"
                                for ev in old_rows.values()), old_rows
        old_ids = set(old_rows)
        old_revs = {eid: int(ev.get("rev") or 1) for eid, ev in old_rows.items()}

        rconv = page._handle_report_action("training_session_convert_practice", {
            "session_id": sid, "question_id": ex["id"],
        })
        assert rconv and rconv.get("ok"), rconv
        rows_after_conv = {eid: ev for eid, ev in store.get_competency_state()["evidence"].items()
                           if ev.get("question_id") == ex["id"]}
        assert all(ev.get("effective_mode") == "practice" and ev.get("assisted")
                   and ev.get("converted_to_practice") for ev in rows_after_conv.values()), rows_after_conv
        old_revs = {eid: int(ev.get("rev") or 1) for eid, ev in rows_after_conv.items()}

        # 已有证据的旧题也不该被新会话自动接管；它还能作为同一道题的新证据出现在新场次。
        r_next = page._handle_report_action("training_session_start", {
            "course_id": "oep", "mode": "smart", "scope": "chapter", "scope_ids": ["M01"],
        })
        assert r_next and r_next.get("ok"), r_next
        sid2 = r_next["session"]["id"]
        assert not r_next["session"].get("current_question"), r_next["session"]

        cur_ex = oep.snapshot().get("current_exercise") or ex
        ex2 = page._finalize_exercise_competency_plan(
            oep, "M01", dict(cur_ex), targets, 1, sid2, "test", fw, keep_current=False,
        )
        page._record_competency_evidence_safe("oep", "M01", {**ex2, "passed": True}, session_id=sid2)
        rows_both = {eid: ev for eid, ev in store.get_competency_state()["evidence"].items()
                     if ev.get("question_id") == ex["id"]}
        assert len(rows_both) == len(old_rows) + 1, rows_both
        old_after = {eid: ev for eid, ev in rows_both.items() if eid in old_ids}
        assert all(ev.get("session_id") == sid for ev in old_after.values()), old_after
        assert all(int(ev.get("rev") or 1) == old_revs[eid] for eid, ev in old_after.items()), old_after
        new_rows = [ev for eid, ev in rows_both.items() if eid not in old_ids]
        assert new_rows and all(ev.get("session_id") == sid2 and ev.get("effective_mode") == "test"
                                for ev in new_rows), new_rows

        ov_old = page._handle_report_action("report_get_overview", {
            "course_id": "oep", "preset": "session", "session_id": sid,
        })["overview"]
        assert ov_old["independent_questions"] == 0 and ov_old["assisted_questions"] == 1, ov_old
        ov_new = page._handle_report_action("report_get_overview", {
            "course_id": "oep", "preset": "session", "session_id": sid2,
        })["overview"]
        assert ov_new["independent_questions"] == 1 and ov_new["assisted_questions"] == 0, ov_new

        # 第一场再次转练不应影响第二场的同题；下钻必须按场次或指定的小问精确查询。
        qid = ex['id']
        assert page._handle_report_action('training_session_convert_practice', {
            'session_id': sid, 'question_id': qid,
        })['ok']
        assert store.get_competency_state()['evidence'][new_rows[0]['id']] == new_rows[0]
        query = {'course_id': 'oep', 'question_ids': [qid]}
        for extra in ({'preset': 'session', 'session_id': sid2}, {'evidence_ids': [new_rows[0]['id']]}):
            detail = page._handle_report_action('report_get_drilldown', {**query, **extra})
            assert detail['evidence'] == new_rows, detail
        assert not page._handle_report_action('report_get_drilldown', {
            **query, 'session_id': sid, 'evidence_ids': [new_rows[0]['id']],
        })['evidence']

        # 跨午夜正在训练，概况和画像要同时包含第二天的独立作答。
        comp = store.get_competency_state()
        comp['sessions'][sid2].update(started_at=_local_ms(2026, 1, 2, 23, 59), ended_at=0)
        comp['evidence'][new_rows[0]['id']].update(
            submitted_at=_local_ms(2026, 1, 3, 0, 1), submitted_day='2026-01-03')
        page._get_comp_state = lambda: comp
        from unittest.mock import patch
        opts = {'course_id': 'oep', 'preset': 'session', 'session_id': sid2}
        with patch('pages.course_page.handlers_report.time.time', return_value=_local_ms(2026, 1, 3, 0, 3) / 1000):
            overview = page._handle_report_action('report_get_overview', opts)['overview']
            profile = page._handle_report_action('report_get_profile', opts)
        assert overview['period']['end_day'] == profile['period']['end_day'] == '2026-01-03'
        assert overview['completed_questions'] == 1
        assert profile['profile']['abilities'][target_ab]['sample_size'] == 1
        assert any(s['id'] == sid2 for s in profile['sessions'])
        assert page._handle_report_action('report_get_drilldown', {
            **query, 'start_day': '2026-01-03', 'end_day': '2026-01-03', 'session_id': sid2,
        })['evidence']
        assert not page._handle_report_action('report_get_drilldown', {
            **query, 'start_day': '2026-01-02', 'end_day': '2026-01-02', 'session_id': sid2,
        })['evidence']

        # 没有任何场次，普通练习证据也不能出现在「本次训练」或用于生成该场评语。
        comp['sessions'] = {}
        for ev in comp['evidence'].values():
            ev['session_id'] = ''
        opts.update(session_id='', start_day='2026-01-03', end_day='2026-01-03')
        overview = page._handle_report_action('report_get_overview', opts)['overview']
        profile = page._handle_report_action('report_get_profile', opts)
        assert overview['completed_questions'] == 0 and not profile['sessions']
        assert all(ab['sample_size'] == 0 for ab in profile['profile']['abilities'].values())
        report = page._handle_report_action('report_generate_commentary', {**opts, 'report_type': 'session'})
        assert not report['ok'] and report['calls'] == 0, report
        assert page._handle_report_action('report_get_overview', {**opts, 'preset': 'custom'})['overview']['completed_questions'] == 1


def test_report_session_picker():
    """画像切换课程后，只显示当前学科的场次，明细请求使用同一场次和日期。"""
    from pages.course_web.js_report import JS_REPORT
    runtime = shutil.which('bun') or shutil.which('node')
    if not runtime:
        return
    script = JS_REPORT + r'''
const state = {}, esc = String, reportState = {tab:'profile', courseId:'physics', preset:'session',
  overviewData:{sessions:[{id:'old_math', course_id:'oep'}]}, sessions:[{id:'old_math'}]};
let request;
async function postAction(body) {
  request = body;
  return body.type === 'report_get_profile'
    ? {ok:true, profile:{}, period:{session_id:'new_physics'}, sessions:[{id:'new_physics', course_id:'physics'}]}
    : {ok:true, evidence:[]};
}
(async () => {
  _rptRerender = () => {};
  const radar = scores => _rptBuildRadarSvg(scores.map((score, id) =>
    ({id, score, name:'复杂情境中的建模与迁移'})), [], 0);
  const full = radar([5, 5, 5, 5]);
  const axisY = Number(full.match(/<line [^>]*y2="([^"]+)"/)[1]);
  const labelY = Number(full.match(/<text [^>]*y="([^"]+)"/)[1]);
  if (!(labelY < axisY) || !full.includes(' Z"') || full.match(/<tspan /g).length < 8)
    throw Error('雷达图满分外圈、标签分行或闭合区域异常');
  const partial = radar([4, null, null, 3]);
  if (!partial.includes('<path d="M ') || partial.includes(' Z"') || partial.match(/<circle /g).length !== 2)
    throw Error('缺测时应保留首尾相邻轴的连线且不填充');
  if (radar([null, null, null]).includes('<circle ')) throw Error('缺测不应绘成零分');
  await _rptLoadProfile();
  const picker = _rptBuildFilterBarHtml();
  if (!picker.includes('new_physics') || picker.includes('old_math')) throw Error(picker);
  await _rptOpenDrilldown('每日', ['q'], [], '2026-01-03');
  if (request.session_id !== 'new_physics' || request.start_day !== '2026-01-03' || request.end_day !== request.start_day)
    throw Error(JSON.stringify(request));
})().catch(e => { console.error(e); process.exitCode = 1; });
'''
    proc = subprocess.run([runtime, '-'], input=script, text=True, capture_output=True, encoding='utf-8')
    assert proc.returncode == 0, proc.stderr


def test_error_taxonomy_and_stagnation_detection() -> None:
    from course.learning_report import (
        compare_reports,
        compute_overview_stats,
        detect_learning_stagnation,
        normalize_error_cause,
    )
    assert normalize_error_cause("概念理解错误") == "概念误解"
    assert normalize_error_cause("方法选择错误") == "建模困难"
    assert normalize_error_cause("计算错误") == "运算失误"
    assert normalize_error_cause("知识迁移失败") == "知识迁移失败"
    assert normalize_error_cause("时间不够") == "时间压力失误"

    comp = {"frameworks": {}, "evidence": {}, "sessions": {}}
    base_ms = 1765411200000
    day = "2026-12-20"
    # 6 次独立作答，前 5 次失败且 3 次为方法选择错误(建模困难) + 2 次计算错误(运算失误)，且提示依赖高
    causes = ["方法选择错误", "方法选错", "选错方法", "计算错误", "运算失误", ""]
    for i, c in enumerate(causes):
        ev_id = f"st_ev_{i}"
        comp["evidence"][ev_id] = {
            "id": ev_id,
            "course_id": "oep",
            "chapter_id": "M01",
            "question_id": f"st_q_{i}",
            "ability_id": "ab_test",
            "dimension_id": "dim_test",
            "effective_mode": "test",
            "hint_count": 1 if i < 4 else 0,
            "passed": i == 5,
            "cause": c,
            "difficulty": 55,
            "novelty": 40,
            "submitted_day": day,
            "submitted_at": base_ms + i * 60000,
            "answer_ms": 100000 if i < 3 else 220000,
        }
    ov = compute_overview_stats(comp, course_id="oep", preset="today", today=day)
    cc_map = {c["cause"]: c for c in ov["common_causes"]}
    assert cc_map["建模困难"]["count"] == 3 and cc_map["建模困难"]["share_pct"] == 60.0
    assert cc_map["建模困难"]["action"]
    assert cc_map["运算失误"]["count"] == 2 and cc_map["运算失误"]["share_pct"] == 40.0
    kinds = {a["kind"] for a in ov["stagnation_alerts"]}
    assert "repeated_cause" in kinds and "low_pass_plateau" in kinds and "hint_dependency" in kinds, kinds
    assert ov["error_cause_summary"]["top_cause"] == "建模困难"

    cmp_res = compare_reports(
        {"id": "a", "stats_snapshot": {"completed_questions": 3, "common_causes": [{"cause": "运算失误", "count": 4}], "stagnation_alerts": []}},
        {"id": "b", "stats_snapshot": ov},
    )
    assert cmp_res["common_causes_delta"]["运算失误"] == -2
    assert cmp_res["common_causes_delta"]["建模困难"] == 3
    assert cmp_res["stagnation_count_delta"] == len(ov["stagnation_alerts"])

    # 无数据时不误报
    assert detect_learning_stagnation([]) == []


def test_teaching_episodes() -> None:
    from course.course_sync import merge_competency_sessions_map
    from course.learning_analytics import TEACHING_STRATEGIES, compute_strategy_effectiveness, build_analytics_summary
    from course.teaching_outcome import link_episode_question, record_episode, strategy_samples
    from course.teaching_policy import (
        STRATEGY_SPECS,
        build_teaching_effect_report,
        candidate_strategies,
        evaluate_policy_state,
        select_strategy,
    )

    assert len(TEACHING_STRATEGIES) == 6 and len(STRATEGY_SPECS) == 6
    assert set(TEACHING_STRATEGIES) == set(STRATEGY_SPECS)

    session = {"id": "s", "course_id": "oep"}
    def record(eid):
        return record_episode(session, episode_id=eid, strategy_id="worked_example", chapter_id="M01",
                              ability_ids=["a"], question_ids=["q"], completed_at=100)

    assert record("ep") and not record("ep")
    with tempfile.TemporaryDirectory() as folder:
        store = CourseStore(folder)
        assert store.adaptive_teaching_enabled() is True
        assert store.set_adaptive_teaching(False) is False
        assert CourseStore(folder).adaptive_teaching_enabled() is False
        store.set_adaptive_teaching(True)
        store.save_training_session(session)
        store.save_training_session({"id": "s", "course_id": "oep", "updated_at": 200})
        saved = CourseStore(folder).get_competency_state()["sessions"]["s"]
        assert saved["teaching_episodes"] == session["teaching_episodes"]
        # 校验 adaptive_teaching 的按时间戳同步
        sync_doc = store.sync_doc()
        assert sync_doc["meta"]["adaptive_teaching"] is True
        store_b = CourseStore(folder)
        assert not store_b.apply_sync_doc({"meta": {"adaptive_teaching": False, "adaptive_teaching_updated_at": 1}})
        assert store_b.adaptive_teaching_enabled() is True
    sessions = {"s": {"id": "s", "course_id": "oep", "updated_at": 200}}
    assert merge_competency_sessions_map(sessions, {"s": session})
    assert not merge_competency_sessions_map(sessions, {"s": session})
    rows = [dict(id=f"e{i}", course_id="oep", chapter_id="M01", ability_id="a", session_id="s",
                 question_id="q", part_index=i, passed=i < 3, submitted_at=101, effective_mode="test")
            for i in range(5)]
    sample, = strategy_samples(rows * 2, sessions)
    assert len(sample["outcome_ids"]) == 5 and sample["strategy_score"] == 0.6
    assert "teaching_strategy" not in rows[0]
    rec = compute_strategy_effectiveness([sample], min_samples=1)["recommended"]
    assert not rec["actionable"] and rec["independent_pass_rate"] == 0.6
    assert compute_strategy_effectiveness([sample, dict(sample, course_id="physics")], min_samples=1)["recommended"] is None
    rows[0]["passed"] = False
    summary = build_analytics_summary(rows, sessions_map=sessions)
    assert summary["strategy"]["strategies"][0]["independent_pass_rate"] == 0.4
    assert "teaching_effect" in summary and summary["teaching_effect"]["headline"] == ""
    for key, value in dict(assisted=True, converted_to_practice=True, voided=True, submitted_at=99,
                           hint_count=1, chapter_id="M02", ability_id="b", effective_mode="practice").items():
        assert not strategy_samples([{**rows[0], key: value}], sessions)
    assert record("other")
    assert not strategy_samples(rows, {"s": session})

    # 延迟关联：仅当近期已完成过程唯一无歧义时才写入 question_ids；并验证同步取并集。
    ses_link = {"id": "s_link", "course_id": "oep"}
    assert record_episode(ses_link, episode_id="ep_lesson_1", strategy_id="visual_model_first",
                          chapter_id="M02", ability_ids=["a1"], question_ids=[],
                          completed_at=1000, allow_empty_questions=True,
                          knowledge_type="visual", stage="lesson")
    assert link_episode_question(ses_link, chapter_id="M02", ability_ids=["a1"],
                                 question_id="q_after", now_ms=2000) == "ep_lesson_1"
    assert ses_link["teaching_episodes"]["ep_lesson_1"]["question_ids"] == ["q_after"]
    ses_remote = {"id": "s_link", "course_id": "oep", "teaching_episodes": {
        "ep_lesson_1": {**ses_link["teaching_episodes"]["ep_lesson_1"], "question_ids": ["q_remote"]}
    }}
    assert merge_competency_sessions_map({"s_link": ses_link}, {"s_link": ses_remote})
    assert ses_link["teaching_episodes"]["ep_lesson_1"]["question_ids"] == ["q_after", "q_remote"]
    # 存在第二个重叠过程时拒绝猜测归因
    assert record_episode(ses_link, episode_id="ep_lesson_2", strategy_id="worked_example",
                          chapter_id="M02", ability_ids=["a1"], question_ids=[],
                          completed_at=1500, allow_empty_questions=True)
    assert link_episode_question(ses_link, chapter_id="M02", ability_ids=["a1"],
                                 question_id="q_ambig", now_ms=2500) == ""

    # 策略隔离、手动覆盖（含旧策略别名归一化）、L0→L1→L2→L3/L4 判定与回退检查
    assert select_strategy([], {}, "oep", effective_mode="test") is None
    assert select_strategy([], {}, "oep", stage="exam") is None
    assert select_strategy([], {}, "oep", adaptive_enabled=False) is None
    manual = select_strategy([], {}, "oep", manual_strategy="socratic_questioning")
    assert manual and manual["strategy_id"] == "scaffolded" and manual["selection_reason"] == "manual"
    assert candidate_strategies("oep", "theorem", "lesson")[0] == "first_principles"
    legacy_ses = {"id": "s_leg", "course_id": "oep"}
    assert record_episode(legacy_ses, episode_id="ep_leg", strategy_id="error_diagnosis",
                          chapter_id="M01", ability_ids=["a"], question_ids=["q_leg"], completed_at=100)
    assert legacy_ses["teaching_episodes"]["ep_leg"]["strategy_id"] == "free_output_first"

    # 单一策略即使 15 条样本也必须停在 L1（不得自动切换）
    single_ses = {"s1": {"id": "s1", "course_id": "oep", "teaching_episodes": {}}}
    single_ev = []
    for i in range(15):
        eid, qid = f"ep_a_{i}", f"qa_{i}"
        record_episode(single_ses["s1"], episode_id=eid, strategy_id="visual_model_first",
                       chapter_id="M01", ability_ids=["a"], question_ids=[qid],
                       completed_at=100 + i * 10, knowledge_type="visual", stage="lesson")
        single_ev.append(dict(id=f"ev_a_{i}", course_id="oep", chapter_id="M01", ability_id="a",
                              session_id="s1", question_id=qid, part_index=0, passed=True,
                              submitted_at=105 + i * 10, submitted_day="2026-12-20", effective_mode="test"))
    p_l1 = evaluate_policy_state(single_ev, single_ses, "oep", knowledge_type="visual", stage="lesson")
    assert p_l1["level"] == "L1" and not p_l1["actionable"]

    # 双策略各 14 条且领先显著时进入 L3/L4 并生成一句话发现
    for i in range(14):
        eid, qid = f"ep_b_{i}", f"qb_{i}"
        record_episode(single_ses["s1"], episode_id=eid, strategy_id="worked_example",
                       chapter_id="M01", ability_ids=["a"], question_ids=[qid],
                       completed_at=100 + i * 10, knowledge_type="visual", stage="lesson")
        single_ev.append(dict(id=f"ev_b_{i}", course_id="oep", chapter_id="M01", ability_id="a",
                              session_id="s1", question_id=qid, part_index=0, passed=(i < 5),
                              submitted_at=105 + i * 10, submitted_day="2026-12-20", effective_mode="test"))
    p_l3 = evaluate_policy_state(single_ev, single_ses, "oep", knowledge_type="visual", stage="lesson")
    assert p_l3["level"] in ("L3", "L4") and p_l3["actionable"]
    assert p_l3["preferred_strategy"] == "visual_model_first"
    eff_rep = build_teaching_effect_report(single_ev, single_ses, course_id="oep")
    assert eff_rep["headline"] and "直观与情境建模" in eff_rep["headline"]
    assert eff_rep["diagnostics"]["total_episodes"] >= 29

    # 早期失效回退：切换后连续 3 次明显失败应回退至原策略
    for i in range(4):
        eid, qid = f"ep_rb_{i}", f"qrb_{i}"
        record_episode(single_ses["s1"], episode_id=eid, strategy_id="visual_model_first",
                       chapter_id="M01", ability_ids=["a"], question_ids=[qid],
                       completed_at=500 + i * 10, knowledge_type="visual", stage="lesson")
        single_ev.append(dict(id=f"ev_rb_{i}", course_id="oep", chapter_id="M01", ability_id="a",
                              session_id="s1", question_id=qid, part_index=0, passed=False,
                              submitted_at=505 + i * 10, submitted_day="2026-12-21", effective_mode="test"))
    p_rb = evaluate_policy_state(single_ev, single_ses, "oep", knowledge_type="visual", stage="lesson")
    assert p_rb["level"] in ("L2", "L3", "L4")


def test_stage5_learning_analytics() -> None:
    from course.learning_analytics import (
        VELOCITY_BENCHMARK_NOTE,
        analyze_exam_pacing,
        build_isomorphic_variant_prompt,
        calibrate_question_difficulty,
        compute_learning_velocity,
        compute_strategy_effectiveness,
    )
    from course.learning_report import compute_overview_stats

    base_ms = 1765411200000
    evs = [
        # ab_1：第 1 次失败带提示(counterexample_first)，第 2 次无提示独立通过(掌握!)，第 3 次新情境独立通过(迁移成功)
        {"id": "e1", "course_id": "oep", "question_id": "q_dup", "ability_id": "ab_1", "context_tag": "c1",
         "difficulty": 50, "hint_count": 1, "effective_mode": "test", "passed": False, "answer_ms": 60000,
         "teaching_strategy": "counterexample_first", "submitted_day": "2026-12-18", "submitted_at": base_ms},
        {"id": "e2", "course_id": "oep", "question_id": "q_dup", "ability_id": "ab_1", "context_tag": "c1",
         "difficulty": 50, "hint_count": 0, "effective_mode": "test", "passed": True, "answer_ms": 40000,
         "teaching_strategy": "counterexample_first", "submitted_day": "2026-12-19", "submitted_at": base_ms + 86400000},
        {"id": "e3", "course_id": "oep", "question_id": "q_dup", "ability_id": "ab_1", "context_tag": "c2",
         "difficulty": 50, "hint_count": 0, "effective_mode": "test", "passed": True, "answer_ms": 30000,
         "teaching_strategy": "counterexample_first", "submitted_day": "2026-12-20", "submitted_at": base_ms + 172800000},
        # 补足 counterexample_first 到 5 条独立样本（4/5=80%）
        {"id": "e4", "course_id": "oep", "question_id": "q4", "ability_id": "ab_2", "context_tag": "c3",
         "difficulty": 60, "hint_count": 0, "effective_mode": "test", "passed": True, "answer_ms": 50000,
         "teaching_strategy": "counterexample_first", "submitted_day": "2026-12-20", "submitted_at": base_ms + 180000000},
        {"id": "e5", "course_id": "oep", "question_id": "q5", "ability_id": "ab_2", "context_tag": "c4",
         "difficulty": 60, "hint_count": 0, "effective_mode": "test", "passed": True, "answer_ms": 50000,
         "teaching_strategy": "counterexample_first", "submitted_day": "2026-12-20", "submitted_at": base_ms + 181000000},
        # worked_example 5 条独立样本（2/5=40%）
        *[
            {"id": f"w{i}", "course_id": "oep", "question_id": f"wq{i}", "ability_id": "ab_3", "context_tag": f"wc{i}",
             "difficulty": 60, "hint_count": 1 if i >= 2 else 0, "effective_mode": "test", "passed": i < 2,
             "teaching_strategy": "worked_example", "submitted_day": "2026-12-20", "submitted_at": base_ms + 190000000 + i * 1000}
            for i in range(5)
        ],
    ]
    vel = compute_learning_velocity(evs, course_id="oep")
    assert vel["benchmark_note"] == VELOCITY_BENCHMARK_NOTE
    ab1 = next(x for x in vel["items"] if x["ability_id"] == "ab_1")
    assert ab1["mastered"] and ab1["attempts_to_master"] == 2 and ab1["hints_to_master"] == 1
    assert ab1["active_ms_to_master"] == 100000 and ab1["transfer_rate"] == 1.0

    strat = compute_strategy_effectiveness(evs, course_id="oep", min_samples=5)
    assert strat["recommended"]["strategy"] == "counterexample_first"
    assert strat["recommended"]["actionable"] is True
    assert strat["recommended"]["margin_pp"] == 40.0

    calib = calibrate_question_difficulty(evs, course_id="oep", min_samples=3)
    qdup = next(x for x in calib["items"] if x["question_id"] == "q_dup")
    assert qdup["samples"] == 3 and qdup["status"] == "偏易", qdup

    vp = build_isomorphic_variant_prompt({"stem": "已知函数 f(x)=...", "difficulty": 60, "question_type": "open_ended"}, target_cause="方法选择错误", difficulty_offset=10)
    assert "建模困难" in vp and "目标难度：70" in vp

    pace = analyze_exam_pacing([
        {"id": "p1", "question_type": "choice", "actual_sec": 240, "passed": True},
        {"id": "p2", "question_type": "choice", "actual_sec": 30, "passed": False},
    ], total_minutes=4, subject="oep")
    assert len(pace["over_budget_items"]) == 1 and len(pace["rushed_items"]) == 1

    # compute_overview_stats 内联返回 analytics
    ov = compute_overview_stats({"frameworks": {}, "evidence": {e["id"]: e for e in evs}, "sessions": {}}, course_id="oep", preset="7d", today="2026-12-20")
    assert ov["analytics"]["strategy"]["recommended"]["strategy"] == "counterexample_first"
    assert ov["analytics"]["velocity"]["abilities_mastered"] >= 2

    # upsert_competency_evidence 保留 answer_ms 与 teaching_strategy
    from course.competency_evidence import upsert_evidence
    comp = {"frameworks": {}, "evidence": {}, "sessions": {}}
    upsert_evidence(comp, evs[0])
    saved = comp["evidence"]["e1"]
    assert saved["answer_ms"] == 60000 and saved["teaching_strategy"] == "counterexample_first"


def main() -> None:
    test_handler_evidence_retry_upsert()
    test_math_three_question_chain()
    test_zero_extra_model_calls()
    test_cross_device_sync_and_regrade()
    test_observation_dedup_cross_day_and_levels()
    test_cross_midnight_active_spans()
    test_convert_single_question_to_practice()
    test_diagnosis_budget_framework_diff_and_legacy_archive()
    test_nav_order_and_course_html_js_syntax()
    test_phases_one_to_five_invariants()
    test_vision_evidence_and_loop_metrics()
    test_review_before_practice_publication()
    test_immersive_teacher_confirmation_feeds_learning_report()
    test_builtin_formal_sessions_feed_competency_report()
    test_session_binding_and_question_evidence_isolation()
    test_report_session_picker()
    test_error_taxonomy_and_stagnation_detection()
    test_stage5_learning_analytics()
    test_teaching_episodes()
    print("_competency_report_check OK")


if __name__ == "__main__":
    main()
