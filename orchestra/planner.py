"""AI 自动布线（组织设计助手）：零信任解析、硬校验、分层排版与工作区包裹。"""
from collections import deque
from graphlib import CycleError, TopologicalSorter
import json
import re
from pathlib import Path

from . import areas, board, relations
from .board import require
from .profiles import CLI

STRATEGIES = ("economy", "balanced", "quality")
AUTOMATIONS = ("chat", "controlled")
COLORS = ("jade", "blue", "gold", "rose", "violet")
SAFE_FIELDS = ("id", "name", "provider", "model", "ready")


def _clean_dirs(raw_dirs):
    if raw_dirs is None:
        return []
    require(isinstance(raw_dirs, list) and len(raw_dirs) <= 24, "工作目录最多 24 个")
    out, seen = [], set()
    for raw in raw_dirs:
        require(isinstance(raw, str) and 0 < len(raw.strip()) <= 1024, "工作目录路径无效")
        item = raw.strip()
        require(Path(item).is_absolute() and not item.startswith(("\\\\", "//")) and "\0" not in item,
                "工作目录须为本机绝对路径")
        key = item.casefold()
        if key not in seen:
            seen.add(key)
            out.append(item)
    return out


def _normalize_req(req):
    goal = str(req.get("goal", "")).strip()
    require(0 < len(goal) <= 4000, "请填写 1 至 4000 字的工作目标")
    max_rooms = req.get("max_rooms", 6)
    require(type(max_rooms) is int and 1 <= max_rooms <= 15, "最大房间数须在 1 至 15 之间")
    strategy = req.get("strategy", "balanced")
    require(strategy in STRATEGIES, "策略无效")
    automation = req.get("automation", "controlled")
    require(automation in AUTOMATIONS, "自动化模式无效")
    dirs = _clean_dirs(req.get("directories", []))
    return dict(
        goal=goal,
        max_rooms=max_rooms,
        strategy=strategy,
        automation=automation,
        independent_review=bool(req.get("independent_review", True)),
        directories=dirs,
        allowed_profiles=req.get("allowed_profiles"),
        planner=str(req.get("planner", "demo") or "demo").strip(),
    )


def _candidates(req, catalog_view, local_profiles):
    pool = []
    seen = set()
    for row in catalog_view.get("rows", []):
        if row["id"] in seen:
            continue
        seen.add(row["id"])
        pool.append({k: row.get(k, "") if k != "ready" else bool(row.get("ready")) for k in SAFE_FIELDS})
    for row in local_profiles or []:
        if row["id"] in seen:
            continue
        seen.add(row["id"])
        pool.append(dict(id=row["id"], name=row["name"], provider=row["provider"],
                         model=row.get("model", ""), ready=True))
    allowed = req.get("allowed_profiles")
    if allowed is None:
        return [c for c in pool if c["ready"] and c["provider"] != "demo"]
    require(isinstance(allowed, list), "可用配置列表无效")
    wanted = set()
    for item in allowed:
        require(isinstance(item, str) and item in seen, f"可用配置不存在：{item}")
        wanted.add(item)
    return [c for c in pool if c["id"] in wanted]


def prompt_payload(req, candidates):
    """组装脱敏提示词；严禁向规划模型传入 api_key、base_url 或 command。"""
    safe_candidates = [{k: c.get(k) for k in SAFE_FIELDS} for c in candidates]
    system = (
        "你是 Orchestra 的组织设计助手。请根据用户的工作目标与约束，设计一份清晰、可执行的多房间 AI 协作工作流。\n"
        "只返回一个 JSON 对象，不要附加解释文字。结构如下：\n"
        '{"canvas_name":"1-40字画布名","summary":"简要说明分工与流转","rounds":12,"seconds":600,'
        '"rooms":[{"id":"pm","name":"项目经理","profile":"配置id或空字符串","backup":"可选备用id或空",'
        '"memory":"职责说明","policy":"silent|auto|always|receive","context":"separate|shared|task|none",'
        '"retries":2,"cooldown_reset":true,"cooldown_minutes":5,"cooldown_cycles":2,"auto_compact":true,"timeout":180,'
        '"color":"jade|blue|gold|rose|violet","needs_workspace":false}],'
        '"links":[{"source":"main或房间id","target":"房间id或main","actions":["send","delegate","notice","review","supervise"]}],'
        '"initial_task":{"target":"与main直连的房间id","message":"首条任务指令","criterion":"验收条件"}}\n'
        "硬性规则：\n"
        "1. 房间数量 1..max_rooms，禁止创建 id 或名称为 main 的房间。\n"
        "2. profile/backup 只能从提供的 candidates 中选取 id，或留空；不得编造配置。\n"
        "3. 所有房间必须从 main 沿有效连线可达；supervise/delegate/review 关系均不得成环。\n"
        "4. 若 independent_review 为 true，必须设置独立的审查房间，并建立指向它的 review 关系，审查房间不得反向 delegate 回被审方。\n"
        "5. 不要请求 native 模式或写入权限；needs_workspace=true 仅表示需要只读访问用户提供的目录。\n"
        "6. main 只能作为普通通信/通知的接收方（target=main 时 actions 仅限 send/notice），且 source=main 不含 supervise。"
    )
    user = json.dumps(dict(
        goal=req["goal"],
        max_rooms=req["max_rooms"],
        strategy=req["strategy"],
        automation=req["automation"],
        independent_review=req["independent_review"],
        has_directories=bool(req["directories"]),
        directory_count=len(req["directories"]),
        candidates=safe_candidates,
    ), ensure_ascii=False)
    return system, user


def _extract_json(raw):
    if isinstance(raw, dict):
        data = raw
    else:
        require(isinstance(raw, str) and raw.strip(), "规划模型返回空内容")
        text = raw.strip()
        fence = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.S)
        if fence:
            text = fence.group(1)
        try:
            data = json.loads(text)
        except ValueError:
            start, end = text.find("{"), text.rfind("}")
            require(start >= 0 and end > start, "规划模型未返回有效 JSON")
            try:
                data = json.loads(text[start:end + 1])
            except ValueError as exc:
                raise ValueError("规划模型返回的 JSON 解析失败") from exc
    require(isinstance(data, dict), "规划结果必须是 JSON 对象")
    if "rooms" not in data and isinstance(data.get("reply"), str):
        return _extract_json(data["reply"])
    return data


def _pick_profile(candidates, index=0):
    if not candidates:
        return ""
    return candidates[index % len(candidates)]["id"]


def demo_plan(req, candidates):
    """无需外部模型的离线组织方案生成，按约束动态组装。"""
    n = req["max_rooms"]
    need_ws = bool(req["directories"]) and req["automation"] == "controlled"
    review = req["independent_review"] and n >= 2
    goal_short = req["goal"].replace("\n", " ").strip()[:24]
    canvas_name = (goal_short or "AI 协作工作流")[:36]
    if n == 1:
        rooms = [dict(id="solo", name="执行助理", profile=_pick_profile(candidates, 0), backup="",
                      memory=f"职责：统筹并完成「{goal_short}」。", policy="always",
                      context="separate", color="jade", needs_workspace=need_ws)]
        links = [dict(source="main", target="solo", actions=["send", "delegate", "notice"]),
                 dict(source="solo", target="main", actions=["send", "notice"])]
        target = "solo"
    else:
        rooms = [dict(id="pm", name="项目经理", profile=_pick_profile(candidates, 0), backup="",
                      memory=f"职责：拆解「{goal_short}」、协调执行与审核并向主房间汇报。", policy="silent",
                      context="task", color="jade", needs_workspace=False)]
        links = [dict(source="main", target="pm", actions=["send", "delegate", "notice"]),
                 dict(source="pm", target="main", actions=["send", "notice"])]
        remaining = n - 1 - (1 if review else 0)
        worker_defs = [
            ("dev", "核心执行", "负责核心实现与整理工作成果。", "blue"),
            ("design", "方案设计", "负责结构规划、交互与文档梳理。", "violet"),
            ("research", "资料调研", "负责信息检索、对照分析与要点提炼。", "gold"),
            ("test", "验证测试", "负责用例设计与边界核查。", "rose"),
        ]
        workers = worker_defs[:max(0, min(remaining, len(worker_defs)))]
        if remaining > len(worker_defs):
            for i in range(len(worker_defs), remaining):
                workers.append((f"worker{i+1}", f"专项执行 {i+1}", "负责子任务并行处理。", COLORS[i % len(COLORS)]))
        if not workers and not review:
            workers = [worker_defs[0]]
        for idx, (rid, rname, mem, color) in enumerate(workers):
            rooms.append(dict(id=rid, name=rname, profile=_pick_profile(candidates, idx + 1), backup="",
                              memory="职责：" + mem, policy="silent", context="separate",
                              color=color, needs_workspace=need_ws and idx == 0))
            links.append(dict(source="pm", target=rid, actions=["send", "delegate", "supervise", "notice"]))
            links.append(dict(source=rid, target="pm", actions=["send", "notice"]))
        if review:
            rooms.append(dict(id="review", name="独立审查", profile=_pick_profile(candidates, len(workers) + 1), backup="",
                              memory="职责：独立检查成果质量、风险与验收条件，给出通过或驳回意见。", policy="silent",
                              context="separate", color="gold", needs_workspace=need_ws))
            links.append(dict(source="pm", target="review", actions=["send", "review", "notice"]))
            links.append(dict(source="review", target="pm", actions=["send", "notice"]))
        target = "pm"
    rounds = 8 if req["strategy"] == "economy" else 16 if req["strategy"] == "quality" else 12
    return dict(
        canvas_name=canvas_name,
        summary=f"离线生成 {len(rooms)} 房间协作方案" + ("（含独立审查）" if review else ""),
        rounds=rounds,
        seconds=600,
        rooms=rooms,
        links=links,
        initial_task=dict(
            target=target,
            message=req["goal"],
            criterion="输出结构完整、可核验的成果，必要时向主房间请求决策确认。",
        ),
    )


def _layout_and_area(graph, ws_ids, directories):
    """BFS 分层自动排版；若绑定目录，精准包裹 needs_workspace 房间并隔离其余房间。"""
    rooms_by_id = {r["id"]: r for r in graph["rooms"]}
    adj = {rid: [] for rid in rooms_by_id}
    for a, b in graph["edges"]:
        adj[a].append(b)
        adj[b].append(a)
    levels = {"main": 0}
    q = deque(["main"])
    while q:
        cur = q.popleft()
        for nxt in adj[cur]:
            if nxt not in levels:
                levels[nxt] = levels[cur] + 1
                q.append(nxt)
    rooms_by_id["main"]["x"] = 0
    rooms_by_id["main"]["y"] = -160
    max_lvl = max(levels.values())
    for lvl in range(1, max_lvl + 1):
        layer = [r for r in graph["rooms"] if levels.get(r["id"]) == lvl]
        ws_layer = [r for r in layer if r["id"] in ws_ids]
        plain_layer = [r for r in layer if r["id"] not in ws_ids]
        ordered = ws_layer + plain_layer
        y = -160 + lvl * 190
        for idx, r in enumerate(ordered):
            r["x"] = int(round((idx - (len(ordered) - 1) / 2) * 270))
            r["y"] = int(y)
    graph["areas"] = []
    if not directories or not ws_ids:
        return
    ws_rooms = [rooms_by_id[rid] for rid in ws_ids]
    min_x = min(r["x"] for r in ws_rooms)
    max_x = max(r["x"] for r in ws_rooms)
    min_y = min(r["y"] for r in ws_rooms)
    max_y = max(r["y"] for r in ws_rooms)
    pad_x, pad_y = 150, 85
    ax, ay = min_x - pad_x, min_y - pad_y
    aw = max(320, (max_x - min_x) + pad_x * 2)
    ah = max(180, (max_y - min_y) + pad_y * 2)
    # 防止非工作区房间被意外包入矩形
    for r in graph["rooms"]:
        if r["id"] in ws_ids or r["id"] == "main":
            continue
        if ax <= r["x"] <= ax + aw and ay <= r["y"] <= ay + ah:
            r["x"] = ax + aw + 170
    # 若同层非工作区房间外移后与别人太近，按 x 递增微调避让
    for lvl in range(1, max_lvl + 1):
        outside = sorted([r for r in graph["rooms"] if levels.get(r["id"]) == lvl and r["id"] not in ws_ids],
                         key=lambda item: item["x"])
        for i in range(1, len(outside)):
            if outside[i]["x"] - outside[i - 1]["x"] < 260:
                outside[i]["x"] = outside[i - 1]["x"] + 270
    area = dict(id="workspace_main", name="项目工作区", color="jade",
                x=int(ax), y=int(ay), w=int(aw), h=int(ah), folders=list(directories))
    areas.validate([area])
    graph["areas"] = [area]


def compile_plan(raw, req, candidates):
    """零信任校验并编译规划方案为合法 Orchestra 画布与风险摘要。"""
    norm_req = _normalize_req(req)
    data = _extract_json(raw)
    warnings = []
    allowed_ids = {c["id"] for c in candidates}
    raw_rooms = data.get("rooms")
    raw_links = data.get("links")
    require(isinstance(raw_rooms, list) and 1 <= len(raw_rooms) <= norm_req["max_rooms"],
            f"房间数量须在 1 至 {norm_req['max_rooms']} 之间")
    require(isinstance(raw_links, list), "连线列表格式无效")
    rounds = data.get("rounds", 12)
    seconds = data.get("seconds", 600)
    require(type(rounds) is int and 1 <= rounds <= 30, "任务调用预算须在 1 至 30 之间")
    require(type(seconds) is int and 30 <= seconds <= 1800, "任务时长预算须在 30 至 1800 秒之间")
    rooms = [dict(id="main", name="main", x=0, y=-160, profile="", backup="", agent=False,
                  mode="controlled", level=0, deny_files=True, memory="", color="jade")]
    seen_ids, seen_names = {"main"}, {"main"}
    ws_ids = set()
    for idx, item in enumerate(raw_rooms):
        require(isinstance(item, dict), "房间定义格式无效")
        rid = str(item.get("id", "")).strip()
        name = str(item.get("name", "")).strip()
        require(rid and rid != "main" and re.fullmatch(r"[a-zA-Z0-9_-]{1,48}", rid), f"房间 ID 无效：{rid}")
        require(0 < len(name) <= 40 and name.casefold() != "main", f"房间名称无效：{name}")
        require(rid not in seen_ids, f"房间 ID 重复：{rid}")
        require(name.casefold() not in seen_names, f"房间名称重复：{name}")
        seen_ids.add(rid)
        seen_names.add(name.casefold())
        profile = str(item.get("profile", "") or "").strip()
        backup = str(item.get("backup", "") or "").strip()
        for ref in (profile, backup):
            if ref:
                require(ref in allowed_ids, f"规划包含不存在或未授权的配置：{ref}")
        req_mode = item.get("mode", "controlled")
        req_level = item.get("level", 0)
        if req_mode == "native":
            warnings.append(f"房间「{name}」企图启用原生 Agent 模式，已按安全策略强制降级。")
        if isinstance(req_level, int) and req_level >= 2:
            warnings.append(f"房间「{name}」企图启用 L{req_level} 权限，已按安全策略强制降级。")
        mode = "chat" if norm_req["automation"] == "chat" else "controlled"
        needs_ws = bool(item.get("needs_workspace")) and mode == "controlled" and bool(norm_req["directories"])
        level = 1 if needs_ws else 0
        deny_files = not needs_ws
        if needs_ws:
            ws_ids.add(rid)
        policy = item.get("policy", "silent")
        if policy not in board.POLICIES:
            policy = "silent"
        context = item.get("context", "separate")
        if context not in ("separate", "shared", "task", "none"):
            context = "separate"
        color = item.get("color", COLORS[idx % len(COLORS)])
        if color not in COLORS:
            color = COLORS[idx % len(COLORS)]
        default_retries = 1 if norm_req["strategy"] == "economy" else 3 if norm_req["strategy"] == "quality" else 2
        retries = item.get("retries", default_retries)
        retries = max(0, min(10, retries)) if type(retries) is int else default_retries
        timeout = item.get("timeout", 180)
        timeout = max(10, min(1800, timeout)) if type(timeout) is int else 180
        cooldown_reset = bool(item.get("cooldown_reset", True))
        cm = item.get("cooldown_minutes", 5)
        cooldown_minutes = max(1, min(120, cm)) if type(cm) is int else 5
        cc = item.get("cooldown_cycles", 2)
        cooldown_cycles = max(0, min(10, cc)) if type(cc) is int else 2
        auto_compact = bool(item.get("auto_compact", True))
        rooms.append(dict(
            id=rid, name=name, x=0, y=0,
            profile=profile, backup=backup,
            mode=mode, agent=level > 0, level=level, deny_files=deny_files,
            policy=policy, context=context,
            timeout=timeout, retries=retries, auto_compact=auto_compact,
            cooldown_reset=cooldown_reset, cooldown_minutes=cooldown_minutes, cooldown_cycles=cooldown_cycles,
            accept=True, delegate=False, bridge=False, paused=False,
            memory=str(item.get("memory", "") or "").strip()[:1000],
            color=color, notes="", workspace="", group="",
        ))
    # 整理有向连线与无向边
    edges_map = {}
    rel_map = {}
    for link in raw_links:
        require(isinstance(link, dict), "连线定义格式无效")
        src = str(link.get("source", "")).strip()
        dst = str(link.get("target", "")).strip()
        actions = link.get("actions", [])
        require(src in seen_ids and dst in seen_ids and src != dst, f"连线端点无效：{src} -> {dst}")
        require(isinstance(actions, list), "连线动作必须是列表")
        cleaned = []
        for act in actions:
            require(act in relations.ACTIONS, f"连线包含未知动作：{act}")
            if src == "main" and act == "supervise":
                warnings.append(f"已忽略 main → {dst} 的 supervise 授权。")
                continue
            if dst == "main" and act not in relations.INBOX:
                warnings.append(f"已忽略 {src} → main 的 {act} 授权（收件箱仅收 send/notice）。")
                continue
            if act not in cleaned:
                cleaned.append(act)
        pair = tuple(sorted((src, dst)))
        if pair not in edges_map:
            edges_map[pair] = [src, dst]
        cur = rel_map.setdefault((src, dst), [])
        for act in cleaned:
            if act not in cur:
                cur.append(act)
    edges = list(edges_map.values())
    rel_list = [dict(source=src, target=dst, actions=acts) for (src, dst), acts in rel_map.items()]
    room_by_id = {r["id"]: r for r in rooms}
    for (src, dst), acts in rel_map.items():
        if src != "main" and dst != "main" and acts:
            room_by_id[src]["delegate"] = True
    graph = dict(revision=0, areas=[], rooms=rooms, edges=edges, relations=rel_list,
                 profiles=[], rounds=rounds, seconds=seconds)
    # 校验监督无环
    relations.validate(graph)
    # 从 main 沿有效有向路径检查全图可达性
    reachable = {"main"}
    q = deque(["main"])
    while q:
        cur = q.popleft()
        for nxt in seen_ids:
            if nxt in reachable or nxt == cur:
                continue
            if any(relations.allowed(graph, cur, nxt, act) for act in ("send", "delegate", "review", "notice")):
                reachable.add(nxt)
                q.append(nxt)
    unreachable = sorted(room_by_id[k]["name"] for k in (seen_ids - reachable))
    require(not unreachable, "存在从 main 无法到达的房间：" + "、".join(unreachable))
    # 委派与审核依赖不得成环
    dep = TopologicalSorter()
    for (src, dst), acts in rel_map.items():
        if src != "main" and dst != "main" and any(a in ("delegate", "review") for a in acts):
            dep.add(dst, src)
    try:
        dep.prepare()
    except CycleError:
        raise ValueError("任务委派或审核关系存在循环依赖") from None
    # 独立审查检查：必须有 review 关系，且审查方不得反向 delegate 回被审方（含间接）
    if norm_req["independent_review"]:
        review_pairs = [(src, dst) for (src, dst), acts in rel_map.items()
                        if src != "main" and dst != "main" and "review" in acts]
        delegate_adj = {rid: [] for rid in seen_ids}
        for (src, dst), acts in rel_map.items():
            if src != "main" and dst != "main" and "delegate" in acts:
                delegate_adj[src].append(dst)

        def can_delegate(start, goal):
            seen = {start}
            dq = deque([start])
            while dq:
                u = dq.popleft()
                for v in delegate_adj.get(u, ()):
                    if v == goal:
                        return True
                    if v not in seen:
                        seen.add(v)
                        dq.append(v)
            return False

        valid_review = any(not delegate_adj.get(dst) and not can_delegate(dst, src) for src, dst in review_pairs)
        require(valid_review, "未生成有效的独立审查关系")
    # 排版与工作区精准包裹
    _layout_and_area(graph, ws_ids, norm_req["directories"])
    # 最终核验工作区隔离未漏出
    for r in graph["rooms"]:
        if r["id"] == "main":
            continue
        actual_paths = areas.paths(graph, r)
        if r["id"] in ws_ids:
            require(bool(actual_paths), f"工作区未能覆盖房间：{r['name']}")
        else:
            require(not actual_paths, f"非工作区房间被意外授权目录：{r['name']}")
    board.validate(graph)
    # 规范首条任务
    main_targets = [b if a == "main" else a for a, b in edges if "main" in (a, b)]
    raw_init = data.get("initial_task") if isinstance(data.get("initial_task"), dict) else {}
    init_target = str(raw_init.get("target", "") or "").strip()
    if init_target not in main_targets:
        init_target = main_targets[0]
    initial_task = dict(
        target=init_target,
        message=str(raw_init.get("message") or norm_req["goal"]).strip()[:24000],
        criterion=str(raw_init.get("criterion") or "").strip()[:2000],
    )
    canvas_name = str(data.get("canvas_name") or norm_req["goal"][:24] or "AI 工作流").strip()[:40]
    summary = str(data.get("summary") or f"共 {len(rooms) - 1} 个工作房间").strip()[:600]
    access_summary = [
        dict(room_id=rid, room_name=room_by_id[rid]["name"], level=1, folders=list(norm_req["directories"]))
        for rid in sorted(ws_ids)
    ]
    return dict(canvas_name=canvas_name, summary=summary, graph=graph,
                initial_task=initial_task, access_summary=access_summary, warnings=warnings)


def generate(req, catalog_view, local_profiles, planner_profile, folder, *, llm_call=None):
    """生成并校验一份组织设计方案。llm_call 仅供离线测试注入。"""
    norm_req = _normalize_req(req)
    candidates = _candidates(norm_req, catalog_view, local_profiles)
    planner_ref = norm_req["planner"]
    if planner_ref == "demo":
        raw = demo_plan(norm_req, candidates)
        return compile_plan(raw, norm_req, candidates)
    system, user = prompt_payload(norm_req, candidates)
    if llm_call is not None:
        raw = llm_call(system, user, planner_profile)
        return compile_plan(raw, norm_req, candidates)
    require(planner_profile is not None, "请先选择有效的规划师配置")
    provider = CLI.get(planner_profile.get("preset", ""), "api")
    if provider in ("api", "agy"):
        import ai_assist as ai
        ai.check_profile(planner_profile)
        cfg = dict(planner_profile)
        if provider == "agy":
            cfg.update(_session_store={}, _session_key="planner")
        raw = ai.chat_messages(cfg, system, [{"role": "user", "content": user}], timeout=120)
    else:
        from .engine import turn
        model = planner_profile.get("model", "")
        if model == "订阅模型":
            model = ""
        chat = dict(provider=provider, model=model, agent=False, history=[], memory=system)
        ctx = dict(bridge=False, tools={}, profile=planner_profile, policy="always", notes="", info={})
        raw, _, _ = turn(chat, user, Path(folder) / "empty", ctx)
    return compile_plan(raw, norm_req, candidates)
