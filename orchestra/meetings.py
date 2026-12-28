"""临时会议（只读圆桌讨论）：多名员工轮流发言、主持人决议并可选沉淀为 Artifact。"""
import json
import secrets
import sqlite3
import time
from . import artifacts
from .board import require
from .profiles import CLI
from . import scheduler

MIN_PARTICIPANTS = 2
MAX_PARTICIPANTS = 6
MAX_ROUNDS = 3


def _row_to_dict(row):
    d = dict(row)
    d["participants"] = json.loads(d["participants"])
    d["transcript"] = json.loads(d["transcript"])
    return d


def _add_timeline(db, task_id, room_id, actor, kind, summary, ref, stamp):
    db.execute("INSERT INTO timeline VALUES(?,?,?,?,?,?,?,?)",
               (secrets.token_hex(12), task_id or "", str(room_id), str(actor),
                str(kind), str(summary)[:500], str(ref)[:100], stamp))


def create_record(store, *, topic, task_id, artifact_id, host_id, participants, rounds):
    ident = secrets.token_hex(12)
    now = time.time()
    host_name = next((p["name"] for p in participants if p["id"] == host_id), host_id)
    names = "、".join(p["name"] for p in participants)
    with store.open() as db:
        db.row_factory = sqlite3.Row
        db.execute(
            "INSERT INTO meetings VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (ident, topic, task_id, artifact_id, host_id,
             json.dumps([p["id"] for p in participants], ensure_ascii=False),
             rounds, "执行中", "[]", "", "", "", now, now),
        )
        _add_timeline(db, task_id, host_id, host_name, "meeting_started",
                      f"发起会议「{topic[:60]}」（{names}）", ident, now)
        row = db.execute("SELECT * FROM meetings WHERE id=?", (ident,)).fetchone()
    return _row_to_dict(row)


def update_record(store, ident, *, status=None, transcript=None, resolution=None,
                  resolution_artifact=None, error=None, timeline=None):
    now = time.time()
    sets, args = ["updated=?"], [now]
    if status is not None:
        sets.append("status=?")
        args.append(status)
    if transcript is not None:
        sets.append("transcript=?")
        args.append(json.dumps(transcript, ensure_ascii=False))
    if resolution is not None:
        sets.append("resolution=?")
        args.append(resolution)
    if resolution_artifact is not None:
        sets.append("resolution_artifact=?")
        args.append(resolution_artifact)
    if error is not None:
        sets.append("error=?")
        args.append(str(error)[:500])
    args.append(ident)
    with store.open() as db:
        db.execute(f"UPDATE meetings SET {','.join(sets)} WHERE id=?", args)
        if timeline:
            task_id, room_id, actor, kind, summary, ref = timeline
            _add_timeline(db, task_id, room_id, actor, kind, summary, ref, now)


def get(store, ident):
    with store.open() as db:
        db.row_factory = sqlite3.Row
        row = db.execute("SELECT * FROM meetings WHERE id=?", (ident,)).fetchone()
    require(row is not None, "未找到会议记录")
    return _row_to_dict(row)


def list_recent(store, limit=50):
    limit = max(1, min(int(limit or 50), 200))
    with store.open() as db:
        db.row_factory = sqlite3.Row
        rows = db.execute("SELECT * FROM meetings ORDER BY updated DESC LIMIT ?", (limit,)).fetchall()
    return [_row_to_dict(r) for r in rows]


def prepare(req, graph, catalog, store):
    topic = str(req.get("topic", "")).strip()
    require(0 < len(topic) <= 4000, "会议议题须在 1 至 4000 字之间")
    rounds = req.get("rounds", 2)
    require(type(rounds) is int and 1 <= rounds <= MAX_ROUNDS, f"会议轮数须在 1 至 {MAX_ROUNDS} 之间")
    raw_ids = req.get("participants")
    require(isinstance(raw_ids, list), "请选择参会员工")
    ordered = []
    for rid in raw_ids:
        if isinstance(rid, str) and rid not in ordered:
            ordered.append(rid)
    require(MIN_PARTICIPANTS <= len(ordered) <= MAX_PARTICIPANTS,
            f"参会员工人数须为 {MIN_PARTICIPANTS} 至 {MAX_PARTICIPANTS} 人")
    rooms_by_id = {r["id"]: r for r in graph["rooms"]}
    local_profiles = {p["id"]: p for p in graph["profiles"]}
    participants = []
    for rid in ordered:
        r = rooms_by_id.get(rid)
        require(r is not None and rid != "main", "参会员工无效或包含 main")
        require(not r.get("paused"), f"员工「{r['name']}」已暂停")
        require(r.get("accept", True), f"员工「{r['name']}」已关闭接收")
        ref = r.get("profile", "")
        require(bool(ref), f"员工「{r['name']}」未绑定配置")
        if ref.startswith("oit:"):
            p = catalog.resolve(ref)
            provider = CLI.get(p["preset"], "api")
            model = "" if p.get("model") == "订阅模型" else p.get("model", "")
            cfg = p
            memory = r.get("memory", "")
        else:
            p = local_profiles.get(ref)
            require(p is not None, f"员工「{r['name']}」配置已失效")
            provider = p["provider"]
            model = p.get("model", "")
            cfg = {}
            memory = "\n".join(filter(None, [p.get("instruction", ""), r.get("memory", "")]))
        participants.append(dict(id=rid, name=r["name"], profile=ref, provider=provider,
                                 limit=scheduler.limit(graph, ref), rates=graph.get('profile_limits', {}).get(ref, {}),
                                 model=model, memory=memory, cfg=cfg))
    host_id = str(req.get("host") or ordered[0]).strip()
    require(host_id in ordered, "主持人须为参会员工之一")
    task_id = str(req.get("task_id") or "").strip()
    artifact_id = str(req.get("artifact_id") or "").strip()
    context_text = ""
    if artifact_id:
        require(bool(task_id), "关联成果前请先指定关联任务")
    if task_id:
        t = store.load(task_id)
        context_text = f"关联任务：{t['nodes'][0]['message'][:1500]}"
        if artifact_id:
            art = artifacts.get(store, artifact_id, task_id=task_id)
            context_text += (f"\n参考成果：{art['name']} v{art['version']}（{art['kind']}，{art['status']}）\n"
                             f"{art['content'][:12000]}")
    save_artifact = bool(req.get("save_artifact", bool(task_id))) and bool(task_id)
    return dict(topic=topic, rounds=rounds, host_id=host_id, participants=participants,
                task_id=task_id, artifact_id=artifact_id, context_text=context_text,
                save_artifact=save_artifact)


def _format_history(transcript):
    if not transcript:
        return "（尚无发言）"
    return "\n".join(f"[第{t['round']}轮 · {t['name']}] {t['text']}" for t in transcript[-24:])


def _speak(participant, prompt, folder, cancel_event, llm_turn=None):
    if llm_turn is not None:
        return str(llm_turn(participant, prompt)).strip()
    if participant["provider"] == "demo":
        if "决议" in prompt and "主持" in prompt:
            return f"【离线会议决议】{participant['name']}综合各方观点，建议先锁定验收边界、分步交付并安排独立审查。"
        return f"{participant['name']}（离线发言）：已审阅议题与前序纪要，建议保持低耦合方案并补全边界校验。"
    from . import protocol
    chat = dict(provider=participant["provider"], model=participant["model"],
                agent=False, history=[], memory=participant["memory"])
    ctx = dict(bridge=False, tools={}, profile=participant["cfg"], policy="always",
               notes="", info={}, cancel=cancel_event, timeout=120)
    ref = participant.get('profile', '')
    raw = scheduler.room_turn(participant.get('_store'), 'meeting', participant.get('id', ''), ref, participant.get('rates', {}),
                              participant.get('limit', 2), chat, prompt, folder, ctx)
    text = str(raw).strip()
    try:
        parsed = protocol.parse(text, "always", prompt)
        unwrapped = parsed.get("reply") or parsed.get("result") or parsed.get("confirm")
        if isinstance(unwrapped, str) and unwrapped.strip():
            text = unwrapped.strip()
    except Exception:
        pass
    return text[:8000]


def run(desk, store, meeting_id, spec, cancel_event, stop_event, *, llm_turn=None):
    transcript = []
    participants = [dict(p, _store=store) for p in spec["participants"]]
    host = next(p for p in participants if p["id"] == spec["host_id"])
    base_ctx = f"会议议题：{spec['topic']}"
    if spec["context_text"]:
        base_ctx += f"\n背景资料（仅作参考）：\n{spec['context_text']}"
    try:
        for rnd in range(1, spec["rounds"] + 1):
            for p in participants:
                if cancel_event.is_set() or stop_event.is_set():
                    update_record(store, meeting_id, status="已取消", transcript=transcript,
                                  timeline=(spec["task_id"], host["id"], host["name"],
                                            "meeting_cancelled", "会议已取消", meeting_id))
                    return
                prompt = (f"你正在参加只读圆桌会议，本轮为第 {rnd}/{spec['rounds']} 轮。\n"
                          f"{base_ctx}\n前序发言纪要：\n{_format_history(transcript)}\n"
                          f"请以「{p['name']}」的身份简洁发表观点、指出风险或回应他人（不超过 400 字，勿调用工具）。")
                text = _speak(p, prompt, desk.folder, cancel_event, llm_turn=llm_turn)
                transcript.append(dict(round=rnd, room=p["id"], name=p["name"],
                                       text=text[:4000], stamp=time.time()))
                update_record(store, meeting_id, transcript=transcript,
                              timeline=(spec["task_id"], p["id"], p["name"],
                                        "meeting_turn", f"第{rnd}轮发言：{text[:90]}", meeting_id))
        if cancel_event.is_set() or stop_event.is_set():
            update_record(store, meeting_id, status="已取消", transcript=transcript,
                          timeline=(spec["task_id"], host["id"], host["name"],
                                    "meeting_cancelled", "会议已取消", meeting_id))
            return
        summary_prompt = (f"你是本次会议的主持人「{host['name']}」。\n{base_ctx}\n"
                          f"完整讨论记录：\n{_format_history(transcript)}\n"
                          "请整理最终会议决议，包含：共识结论、分歧与风险、下一步行动建议。")
        resolution = _speak(host, summary_prompt, desk.folder, cancel_event, llm_turn=llm_turn)[:12000]
        res_art_id = ""
        if spec["save_artifact"] and spec["task_id"]:
            art = artifacts.create(store, task_id=spec["task_id"], node_id=meeting_id,
                                   room_id=host["id"], name=f"会议决议：{spec['topic'][:30]}",
                                   content=resolution, kind="report", status="草稿")
            res_art_id = art["id"]
        update_record(store, meeting_id, status="已完成", transcript=transcript,
                      resolution=resolution, resolution_artifact=res_art_id,
                      timeline=(spec["task_id"], host["id"], host["name"],
                                "meeting_resolved", f"形成会议决议：{resolution[:100]}", meeting_id))
    except Exception as exc:
        update_record(store, meeting_id, status="失败", transcript=transcript, error=str(exc),
                      timeline=(spec["task_id"], host["id"], host["name"],
                                "meeting_failed", f"会议异常中断：{str(exc)[:100]}", meeting_id))
