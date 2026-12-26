# -*- coding: utf-8 -*-
"""跨章节知识依赖图与学习路径规划自检。"""

from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from course.knowledge_graph import (
    build_all_graphs,
    build_graph_from_items,
    downstream_dependents,
    recommend_study_plan,
    upstream_prerequisites,
    validate_graph,
)


def check_adaptive(g):
    import tempfile
    from course.adaptive_planner import plan, course_plan, next_step
    from course.course_store import CourseStore
    from course.oep_math import OEPMathStore

    def ev(i, passed=True, **kw):
        return dict(dict(course_id="oep", chapter_id="M01", question_id=f"q{i}", submitted_at=i,
                         effective_mode="test", passed=passed), **kw)

    def run(rows):
        return plan(g, {}, rows, "M04")

    assert run([])["action"] == "learn"
    assert plan(g, {"M01": {"in_progress": 1}}, [], "M04")["action"] == "resume"
    assert plan(g, {"M01": {"done": 2, "total": 2}}, [], "M04")["action"] == "verify"
    assert run([ev(1), ev(1)])["states"]["M01"]["state"] == "initial"
    assert run([ev(1, False), ev(2)])["recommended_next"] == "M01"
    assert run([ev(1), ev(2)])["recommended_next"] == "M02"
    assert run([ev(1), ev(2), ev(3)])["states"]["M01"]["state"] == "stable"
    assert run([ev(i, context_tag=f"scene{i}") for i in range(3)])["states"]["M01"]["state"] == "transfer"
    assert run([ev(1), ev(2, False)])["action"] == "diagnose"
    assert run([ev(1, False), ev(2, False)])["action"] == "repair"
    assert run([ev(1), ev(1, rev=2, voided=True), ev(2, assisted=True), ev(3, hint_count=1),
                ev(4, course_id="music"), ev(5, converted_to_practice=True)])["action"] == "learn"
    parts = [ev(6, part_count=5, part_index=i) for i in range(5)]
    assert run(parts)["states"]["M01"]["samples"] == 1
    assert run(parts[:-1])["action"] == "learn"
    assert plan(g, {}, [], "obsolete")["error"] == "unknown_goal"
    assert run([])["ordered_path"][-1]["id"] == "M04"
    track = {"module_id": "M04", "modules_progress": {}}
    step = next_step("oep", track, {})
    assert step["id"] == "M01" and step["goal"] == "M04"
    assert set(step) == {"id", "name", "goal", "action", "estimated_minutes"}
    assert step["action"] == "learn" and step["estimated_minutes"] >= 5
    for flag in ("in_progress", "all_done"):
        assert next_step("oep", {**track, flag: 1}, {}) is None
    assert next_step("oep", {"module_id": "unknown"}, {}) is None
    comp = {"evidence": {"a": ev(1), "b": ev(2)}}
    assert next_step("oep", track, comp)["id"] == "M02"
    for row in comp["evidence"].values():
        row["chapter_id"] = "M04"
    assert next_step("oep", track, comp) is None
    with tempfile.TemporaryDirectory() as td:
        store = CourseStore(td)
        assert course_plan("oep", store, "M04", subject=OEPMathStore(td))["recommended_next"] == "M01"
        for cid in ("music", "english", "literature"):
            assert course_plan(cid, store)["recommended_next"] == "0.1"


def main() -> None:
    graphs = build_all_graphs()
    assert len(graphs) == 9, list(graphs.keys())
    for cid, g in graphs.items():
        ok, errs = validate_graph(g)
        assert ok, f"{cid} 依赖图校验失败: {errs}"
        assert len(g["nodes"]) >= 6, f"{cid} 节点过少: {len(g['nodes'])}"
        assert len(g["topo_order"]) == len(g["nodes"])

    math_g = graphs["oep"]
    up = upstream_prerequisites(math_g, "M04")
    assert "M01" in up and "M02" in up and "M03" in up and "M04" not in up, up
    down = downstream_dependents(math_g, "M01")
    assert "M02" in down and "M03" in down, down

    # 未完成 M01 时目标 M04 的推荐起点应为 M01；M02 薄弱且 M01 已完成时应优先补 M02
    plan1 = recommend_study_plan(math_g, completed_ids=set(), goal_id="M04")
    assert plan1["recommended_next"] == "M01", plan1
    plan2 = recommend_study_plan(math_g, completed_ids={"M01", "M02", "M03"}, weak_ids={"M02"}, goal_id="M04")
    assert plan2["recommended_next"] == "M02", plan2

    # 环检测与悬挂节点检测
    cyc = build_graph_from_items("t", [
        {"id": "A", "prerequisites": ["B"]},
        {"id": "B", "prerequisites": ["A"]},
        {"id": "C", "prerequisites": ["MISSING"]},
    ])
    ok_c, errs_c = validate_graph(cyc)
    assert not ok_c and len(errs_c) == 2, (ok_c, errs_c)
    assert recommend_study_plan(cyc)["error"] == "invalid_graph"
    assert not validate_graph(build_graph_from_items("x", [{"id": "a", "prerequisites": ["a"]}]))[0]
    assert [x["id"] for x in plan2["unlocked"]] == ["M02"]
    check_adaptive(math_g)
    print("_knowledge_graph_check OK")


if __name__ == "__main__":
    main()
