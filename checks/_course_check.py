# -*- coding: utf-8 -*-
"""长期课程（音乐素养 Stage 0）自检：存储、课程包、评分器、硬门槛、CoursePage 生命周期与侧边栏顺序。"""

import os
import sys
import tempfile
import tkinter as tk

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import config
from app.app_sidebar import DEFAULT_ORDER, normalize_order
from course import (
    ALL_UNITS,
    CourseStore,
    MUSIC_STAGES,
    STAGE0_EXAM,
    STAGE0_UNITS,
    STAGE_EXAMS,
    STAGE_REPERTOIRE,
    format_inspection_prompt,
    generate_dynamic_theory_session,
    generate_music_performance_session,
    generate_music_theory_session,
    generate_performance_session,
    generate_sight_reading,
    generate_stage0_exam,
    generate_stage_exam,
    generate_theory_session,
    grade_melody_playback,
    grade_performance_take,
    grade_rhythm_tap,
    grade_theory_session,
    list_stage_repertoire,
    load_repertoire_exercise,
)
from pages.course_page import CoursePage
from pages.course_web import _COURSE_HTML


def _synth_events(notes, bpm: float = 60.0, pause_after: set[int] | None = None, drop: set[int] | None = None):
    beat_ms = 60000.0 / bpm
    events = []
    extra_offset = 0.0
    for idx, n in enumerate(notes):
        if drop and idx in drop:
            continue
        if pause_after and idx in pause_after:
            extra_offset += beat_ms * 2.5
        t_on = float(n["beat"]) * beat_ms + extra_offset
        t_off = t_on + float(n["dur"]) * beat_ms * 0.85
        events.append({"type": "on", "midi": int(n["midi"]), "ts_ms": t_on})
        events.append({"type": "off", "midi": int(n["midi"]), "ts_ms": t_off})
    return events


def main():
    with tempfile.TemporaryDirectory() as tmp:
        # 1. CourseStore 持久化、解锁、短板与日报闭环
        store = CourseStore(tmp)
        assert store.snapshot()["tracks"]["theory"]["unlocked_units"] == ["0.1"]
        assert not store.can_take_stage0_exam()

        wk = store.record_weak_item("theory", "0.1", "note_name_to_key", "请按 F4", {"midis": [65]})
        assert wk["wrong_count"] == 1
        wk2 = store.record_weak_item("theory", "0.1", "note_name_to_key", "请按 F4", {"midis": [65]})
        assert wk2["wrong_count"] == 2
        assert len(store.due_weak_items("theory")) == 1

        for uid in ("0.1", "0.2", "0.3", "0.4"):
            store.record_session("theory", uid, 82.0, "pass", day="2026-12-03")
            store.record_session("performance", uid, 92.0, "excellent", day="2026-12-03")
        assert store.can_take_stage0_exam()
        assert "0.4" in store.snapshot()["tracks"]["theory"]["unlocked_units"]

        rep = store.submit_daily_report(day="2026-12-03", persona="Claudia")
        assert rep is not None and rep["overall_grade"] == "pass"
        assert "音乐素养" in format_inspection_prompt(rep)
        assert store.attach_inspection_reply(rep["id"], "节奏稳，继续保持。", persona="Claudia")

        reloaded = CourseStore(tmp)
        snap = reloaded.snapshot(day="2026-12-03")
        assert snap["latest_inspected"]["inspection_reply"] == "节奏稳，继续保持。"

        # 2. 课程包生成（Stage 0–4 全阶段 20 单元 + 5 场大考）
        assert len(STAGE0_UNITS) == 4 and STAGE0_EXAM["id"] == "0.exam"
        assert len(MUSIC_STAGES) == 5 and len(ALL_UNITS) == 20 and len(STAGE_EXAMS) == 5
        for u in ALL_UNITS:
            ts_u = generate_music_theory_session(u["id"], seed=1)
            ps_u = generate_music_performance_session(u["id"], seed=1)
            assert ts_u["drills"] and ts_u["quiz"] and len(ps_u["exercises"]) == 3
        for st_idx in range(5):
            ex_st = generate_stage_exam(st_idx, seed=1)
            assert ex_st["theory_drills"] and len(ex_st["exercises"]) == 3

        # 2b. 多阶段晋级：通过 0.exam 解锁 Stage 1 (1.1)，通过 1.exam 解锁 Stage 2 (2.1)
        store.record_session("performance", "0.exam", 85.0, "pass", mode="exam", day="2026-12-03")
        snap1 = store.snapshot(day="2026-12-03")
        assert snap1["stage"] == 1 and "1.1" in snap1["tracks"]["theory"]["unlocked_units"]
        assert "1.1" in snap1["tracks"]["performance"]["unlocked_units"]
        for uid in ("1.1", "1.2", "1.3", "1.4"):
            store.record_session("theory", uid, 80.0, "pass", day="2026-12-03")
            store.record_session("performance", uid, 80.0, "pass", day="2026-12-03")
        assert store.can_take_stage_exam(1)
        store.record_session("performance", "1.exam", 88.0, "pass", mode="exam", day="2026-12-03")
        assert store.snapshot()["stage"] == 2 and "2.1" in store.snapshot()["tracks"]["theory"]["unlocked_units"]

        # 2c. 程序化无限视奏 & 动态乐理题库验证
        sr_a = generate_sight_reading("1.2", seed=101)
        sr_b = generate_sight_reading("1.2", seed=101)
        sr_c = generate_sight_reading("1.2", seed=202)
        assert sr_a == sr_b and sr_a["notes"] != sr_c["notes"]
        dt_a = generate_dynamic_theory_session("2.2", seed=101)
        dt_b = generate_dynamic_theory_session("2.2", seed=202)
        assert dt_a["drills"] != dt_b["drills"]

        # 2d. 真实名曲 .mscx 解析与 Stage 0–4 娱乐曲目验证
        all_rep = list_stage_repertoire()
        assert len(all_rep) >= 18
        for st_idx in range(5):
            st_reps = list_stage_repertoire(st_idx)
            assert len(st_reps) >= 3
        for pid in ("brahms-wiegenlied", "mozart-k545-1", "schumann-kinderszenen-07", "debussy-bergamasque-03", "mozart-k331-3"):
            ex_fun = load_repertoire_exercise(pid, start_measure=1, num_measures=8)
            assert ex_fun is not None and len(ex_fun["notes"]) > 0
        ex_seg2 = load_repertoire_exercise("mozart-k545-1", start_measure=9, num_measures=8)
        assert ex_seg2 is not None and ex_seg2["start_measure"] == 9 and len(ex_seg2["notes"]) > 0

        # 2e. 娱乐模式存档不影响正式成绩与解锁
        before_best = store.snapshot()["tracks"]["performance"]["unit_best_scores"].get("0.1")
        store.record_session("performance", "brahms-wiegenlied", 55.0, "fail", mode="fun", day="2026-12-03")
        after_best = store.snapshot()["tracks"]["performance"]["unit_best_scores"].get("0.1")
        assert before_best == after_best

        ts1 = generate_theory_session("0.1", weak_items=store.due_weak_items("theory"), seed=1)
        ts2 = generate_theory_session("0.1", weak_items=store.due_weak_items("theory"), seed=1)
        assert ts1 == ts2 and ts1["drills"][0]["id"].startswith("d_wk_")
        ps = generate_performance_session("0.4", seed=1)
        assert len(ps["exercises"]) == 3
        exam = generate_stage0_exam(seed=1)
        assert len(exam["theory_drills"]) == 28 and len(exam["exercises"]) == 3

        # 3. 乐理评分与硬门槛
        ok_res = [
            {"id": f"q{i}", "kind": "staff_to_key", "prompt": "p", "target": {"midis": [60]},
             "is_core_staff": True, "correct": True, "response_ms": 1800, "replays": 0}
            for i in range(6)
        ]
        g_exc = grade_theory_session(ok_res, "0.2")
        assert g_exc["grade"] == "excellent" and g_exc["score"] >= 90

        gate_res = list(ok_res)
        gate_res[0] = {**ok_res[0], "correct": False}
        gate_res[1] = {**ok_res[1], "correct": False}  # 2/6 = 33% > 25%
        g_gate = grade_theory_session(gate_res, "0.2")
        assert g_gate["grade"] == "fail" and g_gate["hard_gate_failed"]

        # 4. 演奏评分、视奏停顿硬门槛与速度门槛
        sr_ex = generate_performance_session("0.1")["exercises"][1]  # sight_reading @ 60
        ev_exc = _synth_events(sr_ex["notes"], bpm=60.0)
        r_exc = grade_performance_take(sr_ex["notes"], ev_exc, target_bpm=60.0, kind="sight_reading")
        assert r_exc["grade"] == "excellent" and r_exc["score"] >= 90

        ev_pass = _synth_events(sr_ex["notes"], bpm=54.0)  # 90% speed
        r_pass = grade_performance_take(sr_ex["notes"], ev_pass, target_bpm=60.0, kind="sight_reading")
        assert r_pass["grade"] == "pass"

        ev_slow = _synth_events(sr_ex["notes"], bpm=42.0)  # 70% speed < 75%
        r_slow = grade_performance_take(sr_ex["notes"], ev_slow, target_bpm=60.0, kind="repertoire")
        assert r_slow["grade"] == "fail" and r_slow["hard_gate_failed"]

        ev_pause = _synth_events(sr_ex["notes"], bpm=60.0, pause_after={2, 5})
        r_pause = grade_performance_take(sr_ex["notes"], ev_pause, target_bpm=60.0, kind="sight_reading")
        assert r_pause["grade"] == "fail" and r_pause["long_pauses"] >= 2

        rt = grade_rhythm_tap([0.0, 1.0, 2.0, 3.0], [1000.0, 2000.0, 3000.0, 4000.0], bpm=60.0)
        assert rt["passed"] and rt["score"] >= 90
        mp = grade_melody_playback([60, 62, 64], [60, 62, 64])
        assert mp["passed"] and mp["score"] == 100.0

        # 5. 侧边栏归一化含 course + 录制延时 & 自动翻页选项存在
        assert "course" in DEFAULT_ORDER
        assert "course" in normalize_order(["timer", "comm"])
        assert "recDelaySelect" in _COURSE_HTML and "oit_course_rec_delay" in _COURSE_HTML
        for token in ("createScoreFollower", "oit_course_auto_turn", "btnAutoTurn", "scrollStaffToBeat", "updatePerfLiveUI"):
            assert token in _COURSE_HTML, f"missing {token} in _COURSE_HTML"

        # 6. CoursePage 生命周期与 Action 调度（离屏 Tk）
        class _FakeComm:
            def __init__(self):
                self.messages = []
                self.sent = []

            def persona_name(self):
                return "Claudia"

            def send(self, text):
                self.sent.append(text)
                self.messages.append({"role": "ai", "text": "合格，下节课重点看左手换指。"})
                return ""

        root = tk.Tk()
        root.withdraw()
        root.geometry("400x300+-32000+-32000")
        try:
            comm = _FakeComm()
            page = CoursePage(root, tmp, comm=comm)
            page._use_webview = False
            page.show()
            st = page._build_web_state()
            assert st["snapshot"]["stage"] == 2 and len(st["stages"]) == 5 and len(st["units"]) == 20

            res_t = page._handle_web_action({"type": "start_theory", "unit_id": "0.1"})
            assert res_t["ok"] and len(res_t["session"]["drills"]) > 0

            res_fin = page._handle_web_action({
                "type": "finish_theory_session",
                "unit_id": "0.1",
                "results": ok_res,
            })
            assert res_fin["ok"] and res_fin["result"]["grade"] == "excellent"

            res_p = page._handle_web_action({"type": "start_performance", "unit_id": "2.3"})
            assert res_p["ok"] and len(res_p["session"]["exercises"]) == 3
            res_ex = page._handle_web_action({"type": "start_performance", "unit_id": "3.exam", "mode": "exam"})
            assert res_ex["ok"] and res_ex["session"]["unit_id"] == "3.exam"
            res_sr = page._handle_web_action({"type": "new_sight_reading", "unit_id": "1.1"})
            assert res_sr["ok"] and len(res_sr["exercise"]["notes"]) > 0
            res_fun = page._handle_web_action({"type": "start_fun_piece", "piece_id": "brahms-wiegenlied", "start_measure": 1})
            assert res_fun["ok"] and len(res_fun["session"]["exercises"][0]["notes"]) > 0

            res_sub = page._handle_web_action({"type": "submit_daily_report"})
            assert res_sub["ok"] and len(comm.sent) == 1
            page._sync_inspection_from_comm()
            assert page.store.snapshot()["latest_inspected"]["inspection_reply"] == "合格，下节课重点看左手换指。"

            page.hide()
            page.destroy()
        finally:
            try:
                root.destroy()
            except tk.TclError:
                pass

    print("_course_check OK")


if __name__ == "__main__":
    main()
