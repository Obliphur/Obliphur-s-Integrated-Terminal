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
    print("_knowledge_graph_check OK")


if __name__ == "__main__":
    main()
