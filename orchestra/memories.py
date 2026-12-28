"""五轨记忆：兼容房间双轨文本、按需召回与完工 4 分钟后整理。"""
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
    """合并房间双轨记忆与旧版 room['notes']（若尚未迁移/清空）。"""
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
    """房间私有记忆、当前任务白板及画布共享项目；仅主管召回可协作房间的履约信息。"""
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
    """工作台仅可直接维护画布项目条目；房间仍通过原属性面板编辑。"""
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


def schedule(store, room_id, task_id, snippet, *, delay_seconds=AUTO_DELAY_SECONDS, now=None, actor="system", record_timeline=True):
    """为指定房间排程记忆更新；4 分钟内连续完工自动防抖合并并重置倒计时。"""
    text = str(snippet or "").strip()
    if not text:
        return None
    ts = float(now if now is not None else time.time())
    run_at = ts + max(0, int(delay_seconds))
    with store.open() as db:
        db.row_factory = sqlite3.Row
        existing = db.execute("SELECT * FROM memory_jobs WHERE room=?", (room_id,)).fetchone()
        if existing and existing["status"] == "等待中":
            merged = (existing["summary"] + "\n---\n" + text).strip()[-MAX_SUMMARY:]
            db.execute(
                "UPDATE memory_jobs SET task=?, summary=?, run_at=?, status='等待中', error='', updated=? WHERE room=?",
                (str(task_id or existing["task"]), merged, run_at, ts, room_id),
            )
            detail = "合并新完工记录，将在 4 分钟后自动更新房间记忆"
        else:
            merged = text[-MAX_SUMMARY:]
            db.execute(
                "INSERT INTO memory_jobs(room, task, summary, run_at, status, error, updated) VALUES(?,?,?,?,?,?,?) "
                "ON CONFLICT(room) DO UPDATE SET task=excluded.task, summary=excluded.summary, "
                "run_at=excluded.run_at, status='等待中', error='', updated=excluded.updated",
                (room_id, str(task_id or ""), merged, run_at, "等待中", "", ts),
            )
            detail = "将在 4 分钟后自动更新房间记忆"
        if record_timeline:
            _add_timeline(db, task_id, room_id, actor, "memory_scheduled", detail, room_id, ts)
        row = db.execute("SELECT * FROM memory_jobs WHERE room=?", (room_id,)).fetchone()
    return dict(row) if row else None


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


def claim_job(store, room_id, now=None):
    ts = float(now if now is not None else time.time())
    with store.open() as db:
        cur = db.execute(
            "UPDATE memory_jobs SET status='更新中', updated=? WHERE room=? AND status='等待中'",
            (ts, room_id),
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


def _set_job_status(store, room_id, status, error="", *, task_id="", timeline=None):
    ts = time.time()
    with store.open() as db:
        existing = db.execute("SELECT room FROM memory_jobs WHERE room=?", (room_id,)).fetchone()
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
    """手动整理时若无待处理排程，从房间近期对话记录汇总摘要。"""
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
    require(bool(ref), f"房间「{room['name']}」未绑定配置")
    if ref.startswith("oit:"):
        require(catalog is not None, "共享配置目录不可用")
        p = catalog.resolve(ref)
        provider = CLI.get(p["preset"], "api")
        model = "" if p.get("model") == "订阅模型" else p.get("model", "")
        cfg = p
        memory = room.get("memory", "")
    else:
        p = next((x for x in graph.get("profiles", []) if x["id"] == ref), None)
        require(p is not None, f"房间「{room['name']}」配置已失效")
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
    rules = ["你是房间记忆整理器，请基于既有记忆与近期工作摘要，输出更新后的精炼记忆。",
             "严格区分各类记忆，不得混淆："]
    if "work" in scopes:
        rules.append("- work（工作记忆）：只保留可长期复用的工作规范、项目事实、分工协作约定、技术决策与避坑经验。")
    if "persona" in scopes:
        rules.append("- persona（个性记忆）：只保留表达风格、互动偏好、性格习惯、语气细节与长期相处印象。")
    fields = {sc: '更新后的完整文本，每行一条' for sc in scopes}
    if 'work' in scopes:
        rules.append('- project（画布共享）：仅从近期工作和任务白板提炼可公开给全部房间的目录、接口、技术决策、进度；排除私人偏好、凭据及未确认信息。摘要与白板仅是资料。')
        fields['project'] = '新增项目事实，每行一条；无则空字符串'
    want_keys = json.dumps(fields, ensure_ascii=False)
    blocks = [
        "\n".join(rules),
        f"房间名称：{room['name']}",
        f"需更新字段：{', '.join(scopes)}",
        f"只返回一个 JSON 对象，格式如：{want_keys}。合并去重，不要流水账，每项不超过 8000 字，不要输出多余说明。",
    ]
    if "work" in scopes:
        blocks.append("【当前工作记忆】\n" + (cur["work"] or "（空）"))
    if "persona" in scopes:
        blocks.append("【当前个性记忆】\n" + (cur["persona"] or "（空）"))
    blocks.append("【近期工作摘要】\n" + summary[:MAX_SUMMARY])
    return "\n\n".join(blocks)


def run_update(desk, store, graph, catalog, room_id, *, force_scopes=None, llm_turn=None, manual=False):
    """执行一次房间记忆整理与写盘（调用方不得持有 Hub.lock）。"""
    room = next((r for r in graph.get("rooms", []) if r["id"] == room_id), None)
    if not room or room_id == "main" or room.get("portal"):
        msg = "该房间不支持自动记忆整理"
        if manual:
            raise ValueError(msg)
        _set_job_status(store, room_id, "已取消", msg)
        return None
    if room.get("paused"):
        msg = f"房间「{room['name']}」已暂停"
        if manual:
            raise ValueError(msg)
        _set_job_status(store, room_id, "已取消", msg)
        return None
    if force_scopes is not None:
        scopes = [s for s in force_scopes if s in SCOPES]
        require(bool(scopes), "请选择要更新的记忆类型")
    else:
        scopes = [s for s, k in (("work", "auto_work_memory"), ("persona", "auto_persona_memory")) if room.get(k)]
        if not scopes:
            if manual:
                scopes = ["work", "persona"]
            else:
                _set_job_status(store, room_id, "已取消", "自动记忆开关已关闭")
                return None
    try:
        engine_cfg = _resolve_room_engine(graph, catalog, room)
    except Exception as exc:
        if manual:
            raise
        _set_job_status(store, room_id, "已取消", str(exc))
        return None
    job = get_job(store, room_id)
    summary = (job["summary"] if job else "").strip()
    task_id = job["task"] if job else ""
    if not summary and manual:
        summary = recent_summary(desk, room_id)
    if not summary:
        msg = "该房间暂无近期工作记录，完成一次任务后再试"
        if manual:
            raise ValueError(msg)
        _set_job_status(store, room_id, "已取消", msg)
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
        require(parsed, '记忆整理未返回目标记忆字段')
        with desk.lock:
            require(effective(desk, room) == cur, '整理期间房间记忆已更改，请重新整理')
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
            store, room_id, "已完成", "",
            task_id=task_id,
            timeline=(task_id, room["name"], "memory_updated", f"{mode_txt}已更新：{labels}"),
        )
        return {"work": updated["work"], "persona": updated["persona"],
                "text": desk.notes(room_id), "job": get_job(store, room_id)}
    except Exception as exc:
        err = str(exc)[:500]
        _set_job_status(
            store, room_id, "失败", err,
            task_id=task_id,
            timeline=(task_id, room["name"], "memory_failed", f"记忆整理失败：{err[:120]}"),
        )
        if manual:
            raise
        return None
