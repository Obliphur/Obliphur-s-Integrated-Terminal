"""按真实课程进度和独立检验生成只读建议，不改变课程门禁及素养等级。"""

from __future__ import annotations

from .knowledge_graph import build_course_graph, downstream_dependents, recommend_study_plan, upstream_prerequisites

_STAGE0 = {"music", "literature", "english"}
_ACTIONS = {"unseen": "learn", "learning": "resume", "pending": "verify",
            "initial": "verify", "weak": "repair", "conflict": "diagnose"}
_DEFAULT_MINUTES = {"learn": 15, "resume": 10, "verify": 6, "repair": 12, "diagnose": 10}


def _course(cid):
    return "gaokao_english" if cid == "gk_english" else cid


def _samples(rows, course_id):
    # 同题按最新修订保留每个小问，全部独立通过才记为一次成功。
    latest = {}
    for row in rows:
        if not isinstance(row, dict) or _course(row.get("course_id")) != course_id:
            continue
        qid, mid = row.get("question_id"), row.get("chapter_id")
        if not qid or not mid:
            continue
        key = (mid, qid, row.get("part_index") or 0)
        rank = (row.get("rev") or 1, row.get("submitted_at") or 0, str(row.get("id") or ""))
        if key not in latest or rank > latest[key][0]:
            latest[key] = rank, row
    groups = {}
    for (mid, qid, _), (_, row) in latest.items():
        groups.setdefault((mid, qid), []).append(row)
    result = {}
    for (mid, qid), parts in groups.items():
        if any(p.get("voided") or p.get("assisted") or p.get("converted_to_practice")
               or p.get("hint_count") or p.get("effective_mode") not in ("test", "review")
               or not isinstance(p.get("passed"), bool) for p in parts):
            continue
        if len(parts) < max(p.get("part_count") or 1 for p in parts):
            continue
        tags = {str(p.get("context_tag") or "").strip() for p in parts}
        tag = next(iter(tags)) if len(tags) == 1 else ""
        # 端上自动拼出的题号不能用作陌生情境证据。
        if qid in tag or tag == mid:
            tag = ""
        result.setdefault(mid, []).append((max(p.get("submitted_at") or 0 for p in parts),
                                           qid, all(p["passed"] for p in parts), tag))
    return result


def _state(progress, samples):
    recent = sorted(samples)[-5:]
    n = len(recent)
    passed = [s[2] for s in recent]
    done = progress.get("done", 0)
    total = progress.get("total", 0)
    complete = total > 0 and done >= total
    state = "pending" if complete else "learning" if done or progress.get("in_progress") else "unseen"
    if n >= 2 and not any(passed[-2:]):
        state = "weak"
    elif n >= 3 and all(passed[-3:]):
        state = "transfer" if len({s[3] for s in recent[-3:] if s[3]}) >= 2 else "stable"
    elif n and not passed[-1] and any(passed[:-1]):
        state = "conflict"
    elif n:
        state = "initial" if passed[-1] else "pending"
    confidence = "high" if n >= 3 and state in ("stable", "transfer", "weak") else "medium" if n >= 2 else "low"
    return dict(state=state, confidence=confidence, samples=n, completed=complete,
                verified=n >= 2 and all(passed[-2:]))


def _estimate_minutes_and_yield(evidence, course_id):
    """利用本地学习速度分析估计章节耗时收益（0 模型调用，无可靠耗时则返回中性值）。"""
    rows = [r for r in evidence if isinstance(r, dict) and _course(r.get("course_id")) == course_id]
    if not rows:
        return None, {}
    try:
        from .learning_analytics import compute_learning_velocity
        vel = compute_learning_velocity(rows, course_id="all")
    except Exception:
        return None, {}
    avg_ms = vel.get("avg_active_ms_to_master")
    base_min = max(5, min(45, round(avg_ms / 60000))) if isinstance(avg_ms, (int, float)) and avg_ms > 0 else None
    yields = {}
    items = vel.get("items") or []
    by_ch = {}
    for row in rows:
        mid, aid = row.get("chapter_id"), row.get("ability_id")
        if mid and aid:
            by_ch.setdefault(mid, set()).add(aid)
    ab_dur = {
        str(it.get("ability_id") or ""): float(it["active_ms_to_master"])
        for it in items
        if isinstance(it, dict) and it.get("mastered") and (it.get("active_ms_to_master") or 0) > 0
    }
    if ab_dur:
        ref = sum(ab_dur.values()) / len(ab_dur)
        for mid, aids in by_ch.items():
            durs = [ab_dur[a] for a in aids if a in ab_dur]
            if durs:
                avg_d = sum(durs) / len(durs)
                yields[mid] = max(0.1, min(1.0, round(ref / max(avg_d, 1.0) * 0.5, 2)))
    return base_min, yields


def plan(graph, progress, evidence, goal_id="", *, yield_estimates=None):
    """每次从快照重算。收益估计为 0～1，无可靠估计时取中值。"""
    cid = _course(graph["course_id"])
    samples = _samples(evidence, cid)
    states = {mid: _state(progress.get(mid, {}), samples.get(mid, [])) for mid in graph["nodes"]}
    done = {mid for mid, s in states.items() if s["verified"]
            or (cid in _STAGE0 and s["completed"] and not s["samples"])}
    weak = {mid for mid, s in states.items() if s["state"] in ("weak", "conflict")}
    result = recommend_study_plan(graph, done, weak_ids=weak, goal_id=goal_id)
    result.update(states=states, action="")
    if result.get("error"):
        return result
    upstream_of_goal = set(upstream_prerequisites(graph, goal_id)) if goal_id and goal_id in graph["nodes"] else set()
    auto_min, auto_yields = _estimate_minutes_and_yield(evidence, cid) if yield_estimates is None else (None, {})
    eff_yields = yield_estimates if yield_estimates is not None else auto_yields
    pending = {row["id"] for row in result["ordered_path"]}
    for row in result["unlocked"]:
        mid = row["id"]
        s = states[mid]
        downstream = set(downstream_dependents(graph, mid)) & pending
        if not goal_id:
            relevance = 0.5
        elif mid == goal_id:
            relevance = 1.0
        elif goal_id in graph["nodes"][mid]["dependents"]:
            relevance = 0.8
        elif mid in upstream_of_goal:
            relevance = 0.65
        else:
            relevance = 0.3
        blocking = len(downstream) / max(1, len(pending) - 1)
        weakness = {"weak": 1, "conflict": 0.8, "learning": 0.4}.get(s["state"], 0)
        benefit = min(1, max(0, eff_yields.get(mid, 0.5)))
        uncertainty = {"low": 1, "medium": 0.5, "high": 0}[s["confidence"]]
        row["priority"] = int(100 * (30 * relevance + 25 * blocking + 20 * weakness
                                     + 15 * benefit + 10 * uncertainty) + 0.5) / 100
        act = _ACTIONS[s["state"]]
        row["action"] = act
        row["estimated_minutes"] = auto_min if auto_min else _DEFAULT_MINUTES.get(act, 10)
    result["unlocked"].sort(key=lambda row: -row["priority"])
    if result["unlocked"]:
        best = result["unlocked"][0]
        result.update(recommended_next=best["id"], action=best["action"],
                      estimated_minutes=best.get("estimated_minutes", _DEFAULT_MINUTES.get(best["action"], 10)))
    return result


def next_step(course_id, track, comp):
    """只给课程页返回可操作的先修建议，进行中的课时优先。"""
    goal = track.get("module_id")
    if not goal or track.get("in_progress") or track.get("all_done"):
        return None
    graph = build_course_graph(course_id)
    if not graph["nodes"].get(goal, {}).get("prerequisites"):
        return None
    result = plan(graph, track.get("modules_progress") or {}, (comp.get("evidence") or {}).values(), goal)
    target = result["recommended_next"]
    if not target or target == goal or result["states"][goal]["verified"]:
        return None
    act = result.get("action") or "repair"
    return {
        "id": target,
        "name": graph["nodes"][target]["name"],
        "goal": goal,
        "action": act,
        "estimated_minutes": int(result.get("estimated_minutes") or _DEFAULT_MINUTES.get(act, 10)),
    }


def course_plan(course_id, store, goal_id="", *, subject=None, competency=None):
    """高考科目传对应课程实例，素养三科直接读试学任务，不改动存档。"""
    graph = build_course_graph(course_id)
    cid = _course(graph["course_id"])
    if cid in _STAGE0:
        from .stage0_content import STAGE0_CONTENT
        attempts = store.stage0_trial_snapshot(cid)
        progress = {}
        for mid, unit in STAGE0_CONTENT[cid]["units"].items():
            tasks = [attempts.get(t["id"]) or {} for t in unit["independent_tasks"]]
            count = sum(1 for r in tasks if (r.get("submitted_at") or r.get("updated_at"))
                        and (r.get("task_kind") or "independent") == "independent")
            progress[mid] = dict(done=count, total=len(tasks))
    else:
        progress = subject.course_track_snapshot()["modules_progress"] if subject and graph["nodes"] else {}
    comp = store.get_competency_state() if competency is None else competency
    return plan(graph, progress, (comp.get("evidence") or {}).values(), goal_id)
