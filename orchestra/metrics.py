"""基于 SQLite 账本统计配置与员工表现评价（纯只读聚合）。"""
import json
from . import metering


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
        # 防止任务快照和已入账调用来自不同时间点。
        db.execute("BEGIN")
        task_rows = db.execute("SELECT snapshot FROM tasks").fetchall()
        art_rows = db.execute("SELECT room, status, reviewer FROM artifacts").fetchall()
        meet_rows = db.execute("SELECT participants FROM meetings").fetchall()
        parallel_batches = db.execute(
            "SELECT count(*) FROM timeline WHERE kind='parallel_joined'"
        ).fetchone()[0]
        turn_rows = db.execute('''SELECT t.node,t.duration_ms,t.profile_id,t.room_id,r.task,
                               t.in_tokens,t.out_tokens,t.cached_tokens,t.estimated,
                               CASE WHEN json_valid(t.audit) THEN json_extract(t.audit,'$.covered','$.hits') END
                               FROM turns t LEFT JOIN runs r ON r.id=t.run''').fetchall()

    overview = dict(
        tasks_total=0, tasks_completed=0, tasks_partial=0, tasks_failed=0, tasks_cancelled=0, tasks_active=0,
        total_calls=len(turn_rows), inflight_calls=0, avg_calls_per_task=0.0, parallel_batches=int(parallel_batches),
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
                                reviewed=0, approved=0, rejected=0, **metering.EMPTY, _dur_sum=0, _dur_cnt=0)
        return p_stats[pid]

    def get_r(rid):
        if rid not in r_stats:
            rm = room_meta.get(rid, {})
            pref = rm.get("profile", "")
            pname = profile_meta.get(pref, (pref or "未配置", ""))[0] if pref else "未配置"
            r_stats[rid] = dict(id=rid, name=rm.get("name", rid), profile_name=pname,
                                nodes=0, calls=0, completed=0, failed=0, artifacts=0, meetings=0,
                                **metering.EMPTY, _dur_sum=0, _dur_cnt=0)
        return r_stats[rid]

    overview.update(metering.EMPTY, cache_read_tokens=0)
    task_stats = {}
    node_owner = {}
    for (snap,) in task_rows:
        t = json.loads(snap)
        title = t.get('task') or t.get('display_title') or t['nodes'][0]['message'][:100]
        # 独立缓存仅在任务诊断中上报，不推算员工/配置归属，也不叠加到输入。
        diag = t.get('diagnostics') or {}
        cache_read = diag.get('independent_cache_read_tokens', diag.get('cache_read_tokens', 0))
        task_stats[t['id']] = dict(metering.EMPTY, id=t['id'], name=title, calls=0, cache_read_tokens=cache_read)
        overview['cache_read_tokens'] += cache_read
        overview["tasks_total"] += 1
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
            if st == "执行中" and n.get("turn_inflight"):
                overview["inflight_calls"] += 1
            ps["nodes"] += 1
            rs["nodes"] += 1
            nst = n.get("state", "")
            if nst in ("已完成", "已接收"):
                ps["completed"] += 1
                rs["completed"] += 1
            elif nst in ("失败", "已中断"):
                ps["failed"] += 1
                rs["failed"] += 1
            if n.get("supervisor"):
                ps["supervised"] += 1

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

    for node_id, dur, pid, rid, tid, *usage, cache in turn_rows:
        # 只用有回执的输入做分母。旧记录及后台任务没有逐轮覆盖信息时不补零。
        covered, hits = json.loads(cache) if cache else (None, None)
        fallback_p, fallback_r = node_owner.get(node_id, ('(未记录)', ''))
        ps, rs = get_p(pid or fallback_p), get_r(rid or fallback_r)
        # 和办公室共用已落账的 turns。后台调用同样计入总数，不摊到任务均值。
        ps['calls'] += 1
        rs['calls'] += 1
        if tid in task_stats:
            task_stats[tid]['calls'] += 1
        for stats in (ps, rs, overview, task_stats.get(tid)):
            if stats is not None:
                metering.add(stats, *usage)
                if covered and hits is not None:
                    stats['cache_covered'] = stats.get('cache_covered', 0) + covered
                    stats['cache_hits'] = stats.get('cache_hits', 0) + hits
        for stats in (ps, rs):
            if dur:
                stats['_dur_sum'] += dur
                stats['_dur_cnt'] += 1

    if task_stats:
        overview["avg_calls_per_task"] = round(sum(t["calls"] for t in task_stats.values()) / len(task_stats), 1)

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

    return dict(overview=overview, profiles=profiles_out, rooms=rooms_out, tasks=list(task_stats.values()))


def task_ledger(db, trees):
    """按节点汇总真实调用，未上线阶段计时的旧任务不伪造等待时间。"""
    nodes = [n['id'] for t in trees for n in t['nodes']]
    result = {}
    for i in range(0, len(nodes), 400):
        part = nodes[i:i+400]
        marks = ','.join('?' for _ in part)
        for nid, cnt, ms, it, ot, est in db.execute(f'''
            SELECT node,count(*),sum(duration_ms),sum(in_tokens),sum(out_tokens),sum(estimated)
            FROM turns WHERE node IN ({marks}) GROUP BY node''', part):
            result[nid] = dict(calls=cnt, duration_ms=ms, in_tokens=it, out_tokens=ot,
                               estimated_turns=est)
    return result


def room_turn_ledger(db, trees):
    """按 (节点, 实际执行员工) 汇总真实调用，避免独立复核等调用误记在主管名下。"""
    nodes = [n['id'] for t in trees for n in t['nodes']]
    result = {}
    for i in range(0, len(nodes), 400):
        part = nodes[i:i+400]
        marks = ','.join('?' for _ in part)
        for nid, rid, cnt, ms, it, ot, est in db.execute(f'''
            SELECT node,room_id,count(*),sum(duration_ms),sum(in_tokens),sum(out_tokens),sum(estimated)
            FROM turns WHERE node IN ({marks}) GROUP BY node,room_id''', part):
            result.setdefault(nid, []).append(dict(
                room_id=rid or '', calls=cnt, duration_ms=ms or 0,
                in_tokens=it or 0, out_tokens=ot or 0, estimated_turns=est or 0,
            ))
    return result


def compare_tasks(store, before, after):
    """只接受成对的代表任务与其在新版组织上的独立重跑，按任务而非节点计成功率。"""
    from .board import require
    left = before if isinstance(before, list) else [before]
    right = after if isinstance(after, list) else [after]
    require(0 < len(left) == len(right) <= 100 and all(isinstance(x, str) and x for x in left + right),
            '请选择配对的历史任务和验收分支')
    require(len(set(right)) == len(right), '验收分支重复')
    original, reruns = [store.load(k) for k in left], [store.load(k) for k in right]
    for a, b in zip(original, reruns):
        require(b.get('branch_of') == a['id'] and b.get('org_baseline_rev') == a['rev'] and
                b.get('org_version', 0) > a.get('org_version', 0), '重跑与原任务版本不匹配')
        require(b['finished'] or b['status'] in ('失败', '已中断'), '重跑尚未结束')
    with store.open() as db:
        turns = task_ledger(db, original + reruns)

    def aggregate(group):
        rows = [turns[n['id']] for t in group for n in t['nodes'] if n['id'] in turns]
        count = len(group)
        def total(key):
            return sum(r[key] for r in rows)
        calls, ms = total('calls'), total('duration_ms')
        wait = sum(sum(n.get('wait_seconds', {}).values()) for t in group for n in t['nodes'])
        timed = all(any('phase_seconds' in n for n in t['nodes']) for t in group)
        return dict(tasks=count, org_versions=sorted({t.get('org_version', 0) for t in group}),
                    success_rate=_rate(sum(t['status'] in ('已完成', '已接收') for t in group), count),
                    avg_ms=round(ms / calls) if calls else None, avg_calls=round(calls / count, 2),
                    avg_wait_seconds=round(wait / count, 2) if timed else None,
                    in_tokens=total('in_tokens'), out_tokens=total('out_tokens'),
                    total_tokens=total('in_tokens') + total('out_tokens'),
                    estimated=bool(total('estimated_turns')))

    old, new = aggregate(original), aggregate(reruns)
    delta = {k: round(new[k] - old[k], 8) if None not in (old[k], new[k]) else None
             for k in ('success_rate', 'avg_ms', 'avg_wait_seconds', 'total_tokens')}
    return dict(before=old, after=new, delta=delta)
