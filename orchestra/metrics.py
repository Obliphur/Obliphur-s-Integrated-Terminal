"""基于 SQLite 账本统计配置与房间表现评价（纯只读聚合）。"""
import json


def _rate(num, den):
    return round(num * 100.0 / den, 1) if den > 0 else None


def summarize(store, graph, catalog_view):
    profile_meta = {}
    for row in catalog_view.get("rows", []):
        profile_meta[row["id"]] = (row["name"], row.get("provider", "api"))
    for p in graph.get("profiles", []):
        profile_meta[p["id"]] = (p["name"], p.get("provider", ""))
    room_meta = {r["id"]: r for r in graph.get("rooms", [])}

    with store.open() as db:
        task_rows = db.execute("SELECT snapshot FROM tasks").fetchall()
        art_rows = db.execute("SELECT room, status, reviewer FROM artifacts").fetchall()
        meet_rows = db.execute("SELECT participants FROM meetings").fetchall()
        parallel_batches = db.execute(
            "SELECT count(*) FROM timeline WHERE kind='parallel_dispatch'"
        ).fetchone()[0]
        turn_rows = db.execute("SELECT node, duration_ms FROM turns").fetchall()

    overview = dict(
        tasks_total=0, tasks_completed=0, tasks_partial=0, tasks_failed=0, tasks_cancelled=0, tasks_active=0,
        total_calls=0, avg_calls_per_task=0.0, parallel_batches=int(parallel_batches),
        artifacts_total=len(art_rows), artifacts_approved=0, artifacts_rejected=0,
        meetings_total=len(meet_rows),
    )

    p_stats = {}
    r_stats = {}

    def get_p(pid):
        if pid not in p_stats:
            name, provider = profile_meta.get(pid, (pid or "未记录", ""))
            p_stats[pid] = dict(id=pid, name=name, provider=provider, nodes=0, calls=0,
                                completed=0, failed=0, supervised=0, artifacts=0,
                                reviewed=0, approved=0, rejected=0, _dur_sum=0, _dur_cnt=0)
        return p_stats[pid]

    def get_r(rid):
        if rid not in r_stats:
            rm = room_meta.get(rid, {})
            pref = rm.get("profile", "")
            pname = profile_meta.get(pref, (pref or "未配置", ""))[0] if pref else "未配置"
            r_stats[rid] = dict(id=rid, name=rm.get("name", rid), profile_name=pname,
                                nodes=0, calls=0, completed=0, failed=0, artifacts=0, meetings=0,
                                _dur_sum=0, _dur_cnt=0)
        return r_stats[rid]

    node_owner = {}
    for (snap,) in task_rows:
        t = json.loads(snap)
        overview["tasks_total"] += 1
        overview["total_calls"] += int(t.get("calls", 0))
        st = t.get("status", "")
        if st in ("已完成", "已接收"):
            overview["tasks_completed"] += 1
        elif st == "部分完成":
            overview["tasks_partial"] += 1
        elif st in ("失败", "已中断"):
            overview["tasks_failed"] += 1
        elif st == "已取消":
            overview["tasks_cancelled"] += 1
        else:
            overview["tasks_active"] += 1
        for n in t.get("nodes", []):
            rid = n.get("target", "")
            pid = n.get("profile") or room_meta.get(rid, {}).get("profile") or "(未记录)"
            node_owner[n.get("id", "")] = (pid, rid)
            ps = get_p(pid)
            rs = get_r(rid)
            calls = int(n.get("calls", 0))
            ps["nodes"] += 1
            rs["nodes"] += 1
            ps["calls"] += calls
            rs["calls"] += calls
            nst = n.get("state", "")
            if nst in ("已完成", "已接收"):
                ps["completed"] += 1
                rs["completed"] += 1
            elif nst in ("失败", "已中断"):
                ps["failed"] += 1
                rs["failed"] += 1
            if n.get("supervisor"):
                ps["supervised"] += 1

    if overview["tasks_total"]:
        overview["avg_calls_per_task"] = round(overview["total_calls"] / overview["tasks_total"], 1)

    for room_id, status, _reviewer in art_rows:
        if status in ("已通过", "已交付"):
            overview["artifacts_approved"] += 1
        elif status == "已驳回":
            overview["artifacts_rejected"] += 1
        rs = get_r(room_id)
        rs["artifacts"] += 1
        pid = room_meta.get(room_id, {}).get("profile") or "(未记录)"
        ps = get_p(pid)
        ps["artifacts"] += 1
        if status in ("已通过", "已交付", "已驳回"):
            ps["reviewed"] += 1
            if status in ("已通过", "已交付"):
                ps["approved"] += 1
            else:
                ps["rejected"] += 1

    for (raw_parts,) in meet_rows:
        try:
            parts = json.loads(raw_parts)
        except ValueError:
            parts = []
        for rid in parts:
            get_r(rid)["meetings"] += 1

    for node_id, dur in turn_rows:
        dur_v = int(dur or 0)
        if dur_v > 0 and node_id in node_owner:
            pid, rid = node_owner[node_id]
            p_stats[pid]["_dur_sum"] += dur_v
            p_stats[pid]["_dur_cnt"] += 1
            r_stats[rid]["_dur_sum"] += dur_v
            r_stats[rid]["_dur_cnt"] += 1

    profiles_out = []
    for ps in p_stats.values():
        srate = _rate(ps["completed"], ps["completed"] + ps["failed"])
        arate = _rate(ps["approved"], ps["reviewed"])
        d_sum, d_cnt = ps.pop("_dur_sum"), ps.pop("_dur_cnt")
        avg_ms = round(d_sum / d_cnt) if d_cnt else None
        hints = []
        if (ps["completed"] + ps["failed"]) >= 3 and srate is not None and srate < 60:
            hints.append("故障偏高，建议排查连接或绑定备用")
        if ps["reviewed"] >= 2 and arate is not None and arate < 50:
            hints.append("驳回偏多，建议细化指令或切换模型")
        if ps["supervised"] > 0:
            hints.append(f"曾触发 {ps['supervised']} 次监督介入")
        profiles_out.append(dict(ps, success_rate=srate, approval_rate=arate, avg_ms=avg_ms, hint="；".join(hints)))
    profiles_out.sort(key=lambda item: (-item["calls"], -item["nodes"], item["name"]))

    rooms_out = []
    for rs in r_stats.values():
        d_sum, d_cnt = rs.pop("_dur_sum"), rs.pop("_dur_cnt")
        avg_ms = round(d_sum / d_cnt) if d_cnt else None
        rooms_out.append(dict(rs, success_rate=_rate(rs["completed"], rs["completed"] + rs["failed"]), avg_ms=avg_ms))
    rooms_out.sort(key=lambda item: (-item["calls"], -item["nodes"], item["name"]))

    return dict(overview=overview, profiles=profiles_out, rooms=rooms_out)
