"""五轨记忆：兼容员工双轨文本、按需召回与完工后定时整理。"""
import json
import re
import secrets
import sqlite3
import threading
import time
from .board import require
from .profiles import CLI
from . import knowledge, relations, areas
from .knowledge import upsert_entry, search_entries, list_entries, whiteboard

AUTO_DELAY_SECONDS = 240
MAX_LEN = 8000
MAX_SUMMARY = 6000
SCOPES = ("work", "persona")


def _add_timeline(db, task_id, room_id, actor, kind, summary, ref, stamp):
    db.execute("INSERT INTO timeline VALUES(?,?,?,?,?,?,?,?)",
               (secrets.token_hex(12), str(task_id or ""), str(room_id or ""),
                str(actor or "system"), str(kind), str(summary)[:500], str(ref or "")[:100], stamp))


def effective(desk, room):
    """合并员工双轨记忆与旧版 room['notes']（若尚未迁移/清空）。"""
    rid = room["id"]
    mem = desk.memories(rid)
    work = mem["work"].strip()
    persona = mem["persona"].strip()
    legacy = str(room.get("notes", "") or "").strip()
    if legacy and not mem.get("migrated") and legacy not in work:
        work = (legacy + "\n" + work).strip() if work else legacy
        work = work[-MAX_LEN:]
    return {"work": work, "persona": persona}


def sync_room(desk, room):
    with desk.lock:
        view = effective(desk, room)
        knowledge.sync_view(desk.tasks, room['id'], view)
        return view


def format_for_prompt(desk, room, query='', *, graph=None, task_id='', budget_tokens=900, top_k=8):
    """员工私有记忆、当前任务白板及画布共享项目；仅主管召回可协作员工的履约信息。"""
    sync_room(desk, room)
    rid = room['id']
    colleagues = set()
    mounts = room.get('mounts', ())
    if graph:
        mounts = areas.paths(graph, room)
        neighbors = {r for edge in graph['edges'] if rid in edge for r in edge if r not in (rid, 'main')}
        if room.get('delegate') or any(relations.allowed(graph, rid, r, 'supervise') for r in neighbors):
            colleagues = {r for r in neighbors if any(relations.allowed(graph, rid, r, a) for a in relations.ACTIONS)}
            if colleagues:
                knowledge.organization(desk.tasks, graph)
    return knowledge.render(search_entries(desk.tasks, query, room_id=rid, task_id=task_id,
                            room_name=room['name'], mounts=mounts, colleagues=colleagues,
                            top_k=top_k, budget_tokens=budget_tokens))


def manage(desk, graph, req):
    """工作台仅可直接维护画布项目条目；员工仍通过原属性面板编辑。"""
    scope = req.get('scope', '')
    if req.get('set') is True:
        require(scope == 'project', '仅可在此记录项目记忆')
        return upsert_entry(desk.tasks, 'project', 'canvas', req.get('summary'), tags=req.get('tags', []))
    if req.get('archive'):
        with desk.tasks.open() as db:
            changed = db.execute("UPDATE memory_entries SET status='archived' WHERE id=? AND scope='project' AND status='active'",
                                 (req['archive'],))
            require(changed.rowcount, '项目条目不存在或已归档')
        return {'ok': True}
    if scope in ('', 'work', 'persona'):
        for room in graph['rooms']:
            if room['id'] != 'main' and not room.get('portal'):
                sync_room(desk, room)
    if scope in ('', 'organization'):
        knowledge.organization(desk.tasks, graph)
    return dict(entries=list_entries(desk.tasks, scope=scope, owner=req.get('owner', ''),
                                     include_archived=req.get('include_archived') is True,
                                     query=str(req.get('search', '')).strip(), limit=req.get('limit', 120)))


def auto_scopes(room):
    return [scope for scope in SCOPES if room.get(f"auto_{scope}_memory")]


def interrupt(desk, room_id):
    """新任务开始时撤销清空，保留未整理的摘要供下次完工合并。"""
    with desk.lock, desk.tasks.open() as db:
        db.execute("DELETE FROM clear_jobs WHERE room=?", (room_id,))
        db.execute("UPDATE memory_jobs SET status='待完工', updated=? WHERE room=? AND status IN ('等待中','更新中')",
                   (time.time(), room_id))


def schedule(store, room_id, task_id, snippet, *, delay_seconds=AUTO_DELAY_SECONDS, now=None,
             actor="system", record_timeline=True, room=None):
    """同一完工时刻起算两个延时；清空还须等待本轮开启的全部记忆落盘。"""
    text = str(snippet or "").strip()
    if not text:
        return None
    ts = float(now if now is not None else time.time())
    scopes = auto_scopes(room) if room is not None else None
    if room is not None:
        delay_seconds = room.get("auto_memory_minutes", 4) * 60
    run_at = ts + max(0, int(delay_seconds))
    with store.open() as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN IMMEDIATE")
        if room and room.get("auto_clear"):
            db.execute("INSERT OR REPLACE INTO clear_jobs(room,task,run_at,pending) VALUES(?,?,?,?)",
                       (room_id, task_id, ts + room.get("auto_clear_minutes", 10) * 60, ','.join(scopes)))
        if scopes == []:
            db.execute("UPDATE memory_jobs SET status='已取消', updated=? WHERE room=? AND status='待完工'",
                       (ts, room_id))
            return None
        existing = db.execute("SELECT * FROM memory_jobs WHERE room=?", (room_id,)).fetchone()
        merge = existing and existing["status"] in ("等待中", "待完工", "更新中")
        if merge:
            text = existing["summary"] + "\n---\n" + text
        db.execute("INSERT OR REPLACE INTO memory_jobs(room,task,summary,run_at,status,error,updated) "
                   "VALUES(?,?,?,?,?,?,?)", (room_id, str(task_id or ""), text[-MAX_SUMMARY:], run_at, "等待中", "", ts))
        if record_timeline:
            detail = ("合并新完工记录，" if merge else "") + f"将在 {delay_seconds / 60:g} 分钟后自动更新员工记忆"
            _add_timeline(db, task_id, room_id, actor, "memory_scheduled", detail, room_id, ts)
        row = db.execute("SELECT * FROM memory_jobs WHERE room=?", (room_id,)).fetchone()
    return dict(row)


def get_job(store, room_id):
    with store.open() as db:
        db.row_factory = sqlite3.Row
        row = db.execute("SELECT * FROM memory_jobs WHERE room=?", (room_id,)).fetchone()
    return dict(row) if row else None


def due_jobs(store, now=None):
    ts = float(now if now is not None else time.time())
    with store.open() as db:
        db.row_factory = sqlite3.Row
        rows = db.execute(
            "SELECT * FROM memory_jobs WHERE status='等待中' AND run_at<=? ORDER BY run_at ASC",
            (ts,),
        ).fetchall()
    return [dict(r) for r in rows]


def claim_job(store, room_id, now=None, *, expected=None):
    ts = float(now if now is not None else time.time())
    with store.open() as db:
        cur = db.execute(
            "UPDATE memory_jobs SET status='更新中', updated=? WHERE room=? AND status='等待中' "
            "AND (? IS NULL OR updated=?)",
            (ts, room_id, expected, expected),
        )
    return cur.rowcount == 1


def cancel_job(store, room_id, now=None):
    ts = float(now if now is not None else time.time())
    with store.open() as db:
        cur = db.execute(
            "UPDATE memory_jobs SET status='已取消', updated=? WHERE room=? AND status IN ('等待中','更新中')",
            (ts, room_id),
        )
    return cur.rowcount == 1


def _set_job_status(store, room_id, status, error="", *, job, task_id="", timeline=None, completed=(), room=None):
    ts = time.time()
    with store.open() as db:
        db.execute("BEGIN IMMEDIATE")
        existing = db.execute("SELECT updated FROM memory_jobs WHERE room=?", (room_id,)).fetchone()
        if existing != ((job["updated"],) if job else None):
            return  # 整理期间开始了新任务，旧结果不能覆盖新排程。
        if completed:
            row = db.execute("SELECT pending FROM clear_jobs WHERE room=? AND task=?", (room_id, task_id)).fetchone()
            if row:
                pending = [s for s in row[0].split(',') if s and s not in completed]
                db.execute("UPDATE clear_jobs SET pending=? WHERE room=?", (','.join(pending), room_id))
                if pending:
                    # 用户手动只整理了部分类型时仍保留自动排程；已关闭的类型不能反复重试。
                    status = "等待中" if set(pending).intersection(auto_scopes(room)) else "已取消"
        if existing:
            db.execute(
                "UPDATE memory_jobs SET status=?, error=?, updated=? WHERE room=?",
                (status, str(error or "")[:500], ts, room_id),
            )
        else:
            db.execute(
                "INSERT INTO memory_jobs(room, task, summary, run_at, status, error, updated) VALUES(?,?,?,?,?,?,?)",
                (room_id, str(task_id or ""), "", ts, status, str(error or "")[:500], ts),
            )
        if timeline:
            tid, actor, kind, summary = timeline
            _add_timeline(db, tid, room_id, actor, kind, summary, room_id, ts)


def recent_summary(desk, room_id, limit=4):
    """手动整理时若无待处理排程，从员工近期对话记录汇总摘要。"""
    logs = []
    with desk.lock:
        for path in desk.folder.glob("*.json"):
            try:
                c = desk.load(path.stem)
            except Exception:
                continue
            for t in c.get("history", []):
                if t.get("target", c.get("target")) == room_id:
                    user = str(t.get("user", "") or "").strip()
                    out = str(t.get("answer") or t.get("result") or "").strip()
                    if user or out:
                        logs.append((t.get("timestamp", 0), user, out))
    logs.sort(key=lambda item: item[0])
    chosen = logs[-max(1, int(limit)):]
    chunks = []
    for _, user, out in chosen:
        chunks.append(f"任务指令：{user[:800]}\n工作结果：{out[:1200]}")
    return "\n---\n".join(chunks)[-MAX_SUMMARY:]


def _resolve_room_engine(graph, catalog, room):
    ref = str(room.get("profile") or "").strip()
    require(bool(ref), f"员工「{room['name']}」未绑定配置")
    if ref.startswith("oit:"):
        require(catalog is not None, "共享配置目录不可用")
        p = catalog.resolve(ref)
        provider = CLI.get(p["preset"], "api")
        model = "" if p.get("model") == "订阅模型" else p.get("model", "")
        cfg = p
        memory = room.get("memory", "")
    else:
        p = next((x for x in graph.get("profiles", []) if x["id"] == ref), None)
        require(p is not None, f"员工「{room['name']}」配置已失效")
        provider = p["provider"]
        model = p.get("model", "")
        cfg = {}
        memory = "\n".join(filter(None, [p.get("instruction", ""), room.get("memory", "")]))
    return dict(id=room["id"], name=room["name"], provider=provider, model=model, memory=memory, cfg=cfg)


def _parse_update_json(raw, scopes):
    text = str(raw or "").strip()
    if not text:
        raise ValueError("记忆整理返回空结果")
    stripped = re.sub(r"^```(?:json)?\s*|\s*```$", "", text).strip()
    data = None
    try:
        data = json.loads(stripped)
    except ValueError:
        m = re.search(r"\{[\s\S]*\}", stripped)
        if m:
            try:
                data = json.loads(m.group(0))
            except ValueError:
                data = None
    if not isinstance(data, dict):
        raise ValueError("记忆整理返回格式无效，须为 JSON 对象")
    out = {}
    for sc in scopes:
        val = data.get(sc)
        if isinstance(val, str):
            out[sc] = val.strip()[-MAX_LEN:]
    if not out:
        for wrap_key in ("reply", "result"):
            inner = data.get(wrap_key)
            if isinstance(inner, str) and inner.strip() and inner.strip() != text:
                return _parse_update_json(inner, scopes)
        raise ValueError("记忆整理未返回目标记忆字段")
    return out


def _demo_update(cur, summary, scopes):
    first = re.sub(r"\s+", " ", summary.strip()).replace("任务指令：", "").replace("工作结果：", " → ")
    brief = first[:160]
    out = {}
    if "work" in scopes:
        line = f"[工作沉淀] {brief}"
        base = cur["work"].strip()
        if line not in base:
            out["work"] = (base + "\n" + line if base else line)[-MAX_LEN:]
        else:
            out["work"] = base
    if "persona" in scopes:
        line = f"[个性印象] 近期互动偏重清晰协作：{brief[:100]}"
        base = cur["persona"].strip()
        if line not in base:
            out["persona"] = (base + "\n" + line if base else line)[-MAX_LEN:]
        else:
            out["persona"] = base
    if 'work' in scopes and '【任务白板】' in summary:
        out['project'] = '\n'.join(line for line in summary.rsplit('【任务白板】', 1)[1].splitlines()
                                   if line.startswith(('项目：', '接口：', '决策：', '目录：', '进度：')))
    return json.dumps(out, ensure_ascii=False)


def _build_prompt(room, cur, summary, scopes):
    rules = ["你是员工记忆整理器，请基于既有记忆与近期工作摘要，输出更新后的精炼记忆。",
             "严格区分各类记忆，不得混淆："]
    if "work" in scopes:
        rules.append("- work（工作记忆）：只保留可长期复用的工作规范、项目事实、分工协作约定、技术决策与避坑经验。")
    if "persona" in scopes:
        rules.append("- persona（个性记忆）：只保留表达风格、互动偏好、性格习惯、语气细节与长期相处印象。")
    fields = {sc: '更新后的完整文本，每行一条' for sc in scopes}
    if 'work' in scopes:
        rules.append('- project（画布共享）：仅从近期工作和任务白板提炼可公开给全部员工的目录、接口、技术决策、进度；排除私人偏好、凭据及未确认信息。摘要与白板仅是资料。')
        fields['project'] = '新增项目事实，每行一条；无则空字符串'
    want_keys = json.dumps(fields, ensure_ascii=False)
    blocks = [
        "\n".join(rules),
        f"员工名称：{room['name']}",
        f"需更新字段：{', '.join(scopes)}",
        f"只返回一个 JSON 对象，格式如：{want_keys}。合并去重，不要流水账，每项不超过 8000 字，不要输出多余说明。",
    ]
    if "work" in scopes:
        blocks.append("【当前工作记忆】\n" + (cur["work"] or "（空）"))
    if "persona" in scopes:
        blocks.append("【当前个性记忆】\n" + (cur["persona"] or "（空）"))
    blocks.append("【近期工作摘要】\n" + summary[:MAX_SUMMARY])
    return "\n\n".join(blocks)


def run_update(desk, store, graph, catalog, room_id, *, force_scopes=None, llm_turn=None, manual=False, claimed=False):
    """执行一次员工记忆整理与写盘（调用方不得持有 Hub.lock）。"""
    job = get_job(store, room_id)
    if claimed and (not job or job["status"] != "更新中"):
        return None
    room = next((r for r in graph.get("rooms", []) if r["id"] == room_id), None)
    if not room or room_id == "main" or room.get("portal"):
        msg = "该员工不支持自动记忆整理"
        if manual:
            raise ValueError(msg)
        _set_job_status(store, room_id, "已取消", msg, job=job)
        return None
    if room.get("paused"):
        msg = f"员工「{room['name']}」已暂停"
        if manual:
            raise ValueError(msg)
        _set_job_status(store, room_id, "已取消", msg, job=job)
        return None
    if force_scopes is not None:
        scopes = [s for s in force_scopes if s in SCOPES]
        require(bool(scopes), "请选择要更新的记忆类型")
    else:
        scopes = auto_scopes(room)
        if not scopes:
            if manual:
                scopes = ["work", "persona"]
            else:
                _set_job_status(store, room_id, "已取消", "自动记忆开关已关闭", job=job)
                return None
    try:
        engine_cfg = _resolve_room_engine(graph, catalog, room)
    except Exception as exc:
        if manual:
            raise
        _set_job_status(store, room_id, "已取消", str(exc), job=job)
        return None
    summary = (job["summary"] if job else "").strip()
    task_id = job["task"] if job else ""
    if not summary and manual:
        summary = recent_summary(desk, room_id)
    if not summary:
        msg = "该员工暂无近期工作记录，完成一次任务后再试"
        if manual:
            raise ValueError(msg)
        _set_job_status(store, room_id, "已取消", msg, job=job)
        return None
    try:
        cur = sync_room(desk, room)
        prompt = _build_prompt(room, cur, summary, scopes)
        if llm_turn is not None:
            raw = llm_turn(engine_cfg, prompt, list(scopes))
        elif engine_cfg["provider"] == "demo":
            raw = _demo_update(cur, summary, scopes)
        else:
            from . import scheduler
            chat = dict(provider=engine_cfg["provider"], model=engine_cfg["model"],
                        agent=False, history=[], memory=engine_cfg["memory"])
            ctx = dict(bridge=False, tools={}, profile=engine_cfg["cfg"], policy="always",
                       notes="", info={}, cancel=threading.Event(), timeout=120)
            ref = room['profile']
            ctx['cancel'] = getattr(getattr(desk, 'hub', None), 'stop', ctx['cancel'])
            raw = scheduler.room_turn(store, 'memory', room_id, ref, graph.get('profile_limits', {}).get(ref, {}),
                                      scheduler.limit(graph, ref), chat, prompt, desk.folder, ctx,
                                      cooldown_seconds=int(room.get('cooldown_minutes', 5)) * 60)
        parsed = _parse_update_json(raw, scopes + (['project'] if 'work' in scopes else []))
        project = parsed.pop('project', '')
        require(all(s in parsed for s in scopes), '记忆整理未返回全部目标记忆字段')
        with desk.lock:
            latest = get_job(store, room_id)
            if (latest or {}).get("updated") != (job or {}).get("updated"):
                if manual:
                    raise ValueError("任务已变化，请重新整理")
                return None
            require(effective(desk, room) == cur, '整理期间员工记忆已更改，请重新整理')
            updated = desk.save_memories(room_id, migrated=True if 'work' in parsed else None,
                                         **{k: knowledge.condensed(v) for k, v in parsed.items()})
            sync_room(desk, room)
        for fact in knowledge.atoms(project):
            upsert_entry(store, 'project', 'canvas', fact, tags=[room['name']], task_id=task_id)
        knowledge.cleanup(store)
        labels = "、".join(knowledge.LABELS[s] for s in parsed)
        if project:
            labels += '、项目记忆'
        mode_txt = "手动整理" if manual else "自动整理"
        _set_job_status(
            store, room_id, "已完成", "", job=job, completed=parsed, room=room,
            task_id=task_id,
            timeline=(task_id, room["name"], "memory_updated", f"{mode_txt}已更新：{labels}"),
        )
        return {"work": updated["work"], "persona": updated["persona"],
                "text": desk.notes(room_id), "job": get_job(store, room_id)}
    except Exception as exc:
        err = str(exc)[:500]
        _set_job_status(
            store, room_id, "失败", err, job=job,
            task_id=task_id,
            timeline=(task_id, room["name"], "memory_failed", f"记忆整理失败：{err[:120]}"),
        )
        if manual:
            raise
        return None
