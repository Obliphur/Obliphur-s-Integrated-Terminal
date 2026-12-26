# -*- coding: utf-8 -*-
"""跨章节知识依赖图与自动学习规划（统一覆盖高考六科与素养三科 Stage 0，纯本地 DAG 计算，0 模型调用）。"""

from __future__ import annotations

from collections import deque
from typing import Any


def build_graph_from_items(course_id: str, items: list[dict[str, Any]]) -> dict[str, Any]:
    """根据模块/单元列表（含 id / name / prerequisites）构建统一依赖图。"""
    nodes: dict[str, dict[str, Any]] = {}
    order: list[str] = []
    for raw in items or ():
        if not isinstance(raw, dict):
            continue
        nid = str(raw.get("id") or raw.get("unit_id") or "").strip()
        if not nid or nid in nodes:
            continue
        prereqs = []
        for p in raw.get("prerequisites") or ():
            pid = str(p or "").strip()
            if pid and pid not in prereqs:
                prereqs.append(pid)
        nodes[nid] = {
            "id": nid,
            "name": str(raw.get("name") or raw.get("title") or nid).strip(),
            "prerequisites": prereqs,
            "dependents": [],
        }
        order.append(nid)

    dangling: list[tuple[str, str]] = []
    for nid in order:
        valid_prereqs: list[str] = []
        for pid in nodes[nid]["prerequisites"]:
            if pid in nodes:
                valid_prereqs.append(pid)
                if nid not in nodes[pid]["dependents"]:
                    nodes[pid]["dependents"].append(nid)
            else:
                dangling.append((nid, pid))
        nodes[nid]["prerequisites"] = valid_prereqs

    topo_order, cycles = topological_sort(nodes)
    return {
        "course_id": str(course_id or "").strip(),
        "nodes": nodes,
        "order": order,
        "topo_order": topo_order,
        "dangling_edges": dangling,
        "cycle_nodes": cycles,
    }


def topological_sort(nodes: dict[str, dict[str, Any]]) -> tuple[list[str], list[str]]:
    """Kahn 拓扑排序；返回 (topo_order, cycle_nodes)。"""
    indeg = {nid: len(info.get("prerequisites") or ()) for nid, info in nodes.items()}
    q = deque(sorted(nid for nid, d in indeg.items() if d == 0))
    out: list[str] = []
    while q:
        cur = q.popleft()
        out.append(cur)
        for nxt in sorted(nodes[cur].get("dependents") or ()):
            indeg[nxt] -= 1
            if indeg[nxt] == 0:
                q.append(nxt)
    cycles = sorted(nid for nid in nodes if nid not in out)
    return out, cycles


def validate_graph(graph: dict[str, Any]) -> tuple[bool, list[str]]:
    errs: list[str] = []
    if graph.get("dangling_edges"):
        errs.append("存在未定义的先修节点：" + ", ".join(f"{a}->{b}" for a, b in graph["dangling_edges"][:8]))
    if graph.get("cycle_nodes"):
        errs.append("存在循环依赖：" + ", ".join(graph["cycle_nodes"][:8]))
    return len(errs) == 0, errs


def upstream_prerequisites(graph: dict[str, Any], node_id: str) -> list[str]:
    """按拓扑顺序返回某节点全部直接与间接先修节点（不含自身）。"""
    nodes = graph.get("nodes") or {}
    if node_id not in nodes:
        return []
    seen: set[str] = set()
    stack = list(nodes[node_id].get("prerequisites") or ())
    while stack:
        cur = stack.pop()
        if cur in seen or cur not in nodes:
            continue
        seen.add(cur)
        stack.extend(nodes[cur].get("prerequisites") or ())
    topo = graph.get("topo_order") or list(nodes.keys())
    return [nid for nid in topo if nid in seen]


def downstream_dependents(graph: dict[str, Any], node_id: str) -> list[str]:
    """按拓扑顺序返回依赖某节点的全部后续节点（不含自身）。"""
    nodes = graph.get("nodes") or {}
    if node_id not in nodes:
        return []
    seen: set[str] = set()
    stack = list(nodes[node_id].get("dependents") or ())
    while stack:
        cur = stack.pop()
        if cur in seen or cur not in nodes:
            continue
        seen.add(cur)
        stack.extend(nodes[cur].get("dependents") or ())
    topo = graph.get("topo_order") or list(nodes.keys())
    return [nid for nid in topo if nid in seen]


def build_course_graph(course_id: str) -> dict[str, Any]:
    """加载指定学科的真实内置课程依赖图（支持高考六科与素养三科 Stage 0）。"""
    cid = str(course_id or "").strip().lower()
    if cid in ("oep", "math", "gk_math"):
        from .oep_math import GAOKAO_MATH_MODULES
        return build_graph_from_items("oep", list(GAOKAO_MATH_MODULES))
    if cid in ("physics", "gk_physics"):
        from .gaokao_physics import GAOKAO_PHYSICS_MODULES
        return build_graph_from_items("physics", list(GAOKAO_PHYSICS_MODULES))
    if cid in ("chemistry", "gk_chemistry"):
        from .gaokao_chemistry import GAOKAO_CHEMISTRY_MODULES
        return build_graph_from_items("chemistry", list(GAOKAO_CHEMISTRY_MODULES))
    if cid in ("biology", "gk_biology"):
        from .gaokao_biology import GAOKAO_BIOLOGY_MODULES
        return build_graph_from_items("biology", list(GAOKAO_BIOLOGY_MODULES))
    if cid in ("chinese", "gk_chinese"):
        from .gaokao_chinese import GAOKAO_CHINESE_MODULES
        return build_graph_from_items("chinese", list(GAOKAO_CHINESE_MODULES))
    if cid in ("gk_english", "gaokao_english"):
        from .gaokao_english import GAOKAO_ENGLISH_MODULES
        return build_graph_from_items(cid, list(GAOKAO_ENGLISH_MODULES))
    if cid in ("music", "literature", "english"):
        from .stage0_content import STAGE0_CONTENT, unit_sort_key
        units = (STAGE0_CONTENT.get(cid) or {}).get("units") or {}
        items = [
            {
                "id": uid,
                "name": str(meta.get("title") or uid),
                "prerequisites": list(meta.get("prerequisites") or ()),
            }
            for uid, meta in sorted(units.items(), key=lambda kv: unit_sort_key(kv[0]))
            if isinstance(meta, dict)
        ]
        return build_graph_from_items(cid, items)
    return build_graph_from_items(cid, [])


def build_all_graphs() -> dict[str, dict[str, Any]]:
    """构建全部 9 门课程的统一依赖图字典。"""
    cids = ("oep", "physics", "chemistry", "biology", "chinese", "gk_english", "music", "literature", "english")
    return {cid: build_course_graph(cid) for cid in cids}


def recommend_study_plan(
    graph: dict[str, Any],
    completed_ids: set[str] | list[str] | tuple[str, ...] = (),
    *,
    weak_ids: set[str] | list[str] | tuple[str, ...] = (),
    goal_id: str = "",
) -> dict[str, Any]:
    """基于依赖图与已完成/薄弱节点计算学习路径（优先补齐目标关键路径上的薄弱先修）。"""
    nodes = graph.get("nodes") or {}
    done = {str(x).strip() for x in (completed_ids or ()) if str(x).strip()}
    weak = {str(x).strip() for x in (weak_ids or ()) if str(x).strip()} & set(nodes)
    topo = graph.get("topo_order") or []

    if not nodes or graph.get("cycle_nodes") or graph.get("dangling_edges") or (goal_id and goal_id not in nodes):
        return {"course_id": graph.get("course_id", ""), "goal_id": goal_id, "recommended_next": "",
                "unlocked": [], "blocked": [], "ordered_path": [],
                "error": "unknown_goal" if nodes and goal_id and goal_id not in nodes else "invalid_graph"}
    scope_set: set[str]
    if goal_id and goal_id in nodes:
        scope_set = set(upstream_prerequisites(graph, goal_id)) | {goal_id}
    else:
        scope_set = set(nodes)

    ordered_pending = [
        nid for nid in topo
        if nid in scope_set and (nid not in done or nid in weak)
    ]
    unlocked: list[str] = []
    blocked: list[dict[str, Any]] = []
    for nid in ordered_pending:
        # 已学完的中间节点不能掩盖更早的薄弱先修。
        missing = [p for p in upstream_prerequisites(graph, nid) if p not in done or p in weak]
        if missing:
            blocked.append({"id": nid, "name": nodes[nid]["name"], "missing_prerequisites": missing})
        else:
            unlocked.append(nid)

    # 先修薄弱项优先于新模块
    unlocked.sort(key=lambda nid: (0 if nid in weak else 1, topo.index(nid)))
    recommended_next = unlocked[0] if unlocked else ""
    return {
        "course_id": graph.get("course_id") or "",
        "goal_id": goal_id,
        "recommended_next": recommended_next,
        "unlocked": [
            {"id": nid, "name": nodes[nid]["name"], "is_weak": nid in weak, "dependents_count": len(nodes[nid].get("dependents") or ())}
            for nid in unlocked
        ],
        "blocked": blocked,
        "ordered_path": [
            {"id": nid, "name": nodes[nid]["name"], "is_weak": nid in weak}
            for nid in ordered_pending
        ],
    }
