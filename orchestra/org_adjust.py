"""P7 动态组织调整：任务组织快照、作用域差异诊断、人工重绑定/转派与零提权动态增派。"""
import copy
import secrets
from . import areas, board, relations, tasks, work_progress
from .board import require


def snapshot(graph):
    """提取可比对的轻量组织快照（忽略纯坐标、颜色与分组折叠）。"""
    rooms = {}
    for r in graph["rooms"]:
        scope = areas.effective(graph, r)
        rooms[r["id"]] = dict(
            name=r["name"],
            profile=r.get("profile", ""),
            backup=r.get("backup", ""),
            mode=r.get("mode", "controlled"),
            level=scope['level'],
            mounts=scope['mounts'],
            delegate=bool(r.get("delegate", False)),
            accept=bool(r.get("accept", True)),
            paused=bool(r.get("paused", False)),
            portal=r.get("portal", ""),
        )
    edges = sorted([sorted(e) for e in graph.get("edges", [])])
    rels = sorted(
        [dict(source=x["source"], target=x["target"], actions=sorted(x["actions"]))
         for x in graph.get("relations", [])],
        key=lambda item: (item["source"], item["target"]),
    )
    return dict(
        rooms=rooms,
        edges=edges,
        relations=rels,
        rounds=int(graph.get("rounds", 8)),
        seconds=int(graph.get("seconds", 600)),
    )


def diff_scope(tree, graph, version):
    """比对挂起任务快照与当前画布/配置，识别变更明细与提权风险。"""
    config_changed = tree.get("version") != version
    scope_changed = tree.get("scope") not in (tasks.scope(graph), tasks.scope(graph, legacy=True))
    changed = config_changed or scope_changed
    old = tree.get("org_snapshot")
    new = snapshot(graph)
    result = dict(
        changed=changed,
        config_changed=config_changed,
        scope_changed=scope_changed,
        added_rooms=[],
        removed_rooms=[],
        modified_rooms=[],
        edge_changes=[],
        escalated=False,
        summary=[],
    )
    if not changed:
        return result
    if config_changed:
        result["summary"].append("OIT 共享配置集合或内容已变化")
    if not isinstance(old, dict):
        if scope_changed:
            result["summary"].append("任务创建时未记录组织快照，无法逐项展开画布差异")
        return result
    old_rooms, new_rooms = old.get("rooms", {}), new.get("rooms", {})
    for rid, r in new_rooms.items():
        if rid not in old_rooms:
            result["added_rooms"].append(dict(id=rid, name=r["name"]))
            if r["mounts"] or r["mode"] == "native" or r["level"] >= 2:
                result["escalated"] = True
            result["summary"].append(f"新增员工：{r['name']}")
    for rid, r in old_rooms.items():
        if rid not in new_rooms:
            result["removed_rooms"].append(dict(id=rid, name=r["name"]))
            result["summary"].append(f"移除员工：{r['name']}")
    for rid, nr in new_rooms.items():
        if rid not in old_rooms:
            continue
        or_ = old_rooms[rid]
        changes = []
        esc = False
        for field, label in (
            ("name", "名称"), ("profile", "主配置"), ("backup", "备用配置"),
            ("mode", "运行模式"), ("level", "权限等级"), ("delegate", "自主委托"),
            ("accept", "接收开关"), ("paused", "暂停状态"),
        ):
            if or_.get(field) != nr.get(field):
                changes.append(f"{label}：{or_.get(field)} → {nr.get(field)}")
        added_mounts = sorted(set(nr["mounts"]) - set(or_["mounts"]))
        removed_mounts = sorted(set(or_["mounts"]) - set(nr["mounts"]))
        if added_mounts:
            changes.append("新增目录挂载：" + "、".join(added_mounts))
            esc = True
        if removed_mounts:
            changes.append("移除目录挂载：" + "、".join(removed_mounts))
        if nr["level"] > or_["level"]:
            esc = True
        if nr["mode"] == "native" and or_["mode"] != "native":
            esc = True
        if or_["mode"] == "chat" and nr["mode"] == "controlled" and nr["mounts"]:
            esc = True
        if changes:
            result["modified_rooms"].append(dict(id=rid, name=nr["name"], changes=changes, escalated=esc))
            if esc:
                result["escalated"] = True
            result["summary"].append(f"变更员工 {nr['name']}：" + "；".join(changes))
    old_edges = {tuple(e) for e in old.get("edges", [])}
    new_edges = {tuple(e) for e in new.get("edges", [])}
    for e in sorted(new_edges - old_edges):
        result["edge_changes"].append(f"新增连线：{e[0]} — {e[1]}")
    for e in sorted(old_edges - new_edges):
        result["edge_changes"].append(f"移除连线：{e[0]} — {e[1]}")
    old_rels = {(x["source"], x["target"]): tuple(x["actions"]) for x in old.get("relations", [])}
    new_rels = {(x["source"], x["target"]): tuple(x["actions"]) for x in new.get("relations", [])}
    for key in sorted(set(old_rels) | set(new_rels)):
        oa, na = old_rels.get(key, ()), new_rels.get(key, ())
        if oa != na:
            result["edge_changes"].append(f"权限变化 {key[0]}→{key[1]}：{list(oa)} → {list(na)}")
            if (set(na) - set(oa)) & {"supervise", "delegate"}:
                result["escalated"] = True
    if result["edge_changes"]:
        result["summary"].extend(result["edge_changes"][:8])
    return result


def reassign_candidates(tree, graph):
    """返回当前活跃节点可人工转派的合法目标员工列表。"""
    cur = tasks.current(tree)
    src = cur["source"]
    action = cur["action"]
    out = []
    for r in graph["rooms"]:
        rid = r["id"]
        if rid in ("main", cur["target"]) or not r.get("profile") or r.get("paused"):
            continue
        if src == "main":
            ok = any({"main", rid} == set(e) for e in graph["edges"])
        else:
            ok = relations.allowed(graph, src, rid, action)
        if ok:
            out.append(dict(id=rid, name=r["name"], profile=r["profile"]))
    return out


def rebind(tree, graph, version, *, reassign_to="", reason=""):
    """经用户显式确认后刷新任务作用域，作废旧授权，并可选将当前节点转派至新员工。"""
    require(not tree["finished"], "任务已结束，不能再调整")
    require(tree["status"] not in ("排队中", "执行中"), "任务正在运行，请先等待暂停或取消")
    diff = diff_scope(tree, graph, version)
    # 无论是否变更，重绑定一律作废旧授权令牌，防止绕过审批
    had_approval = bool(tree.pop("approval", None))
    had_approval = bool(tree.pop("cli_grants", None)) or had_approval
    tree.pop('business_decisions',None)
    for node in tree['nodes']:
        if tree.get('effect_node') != node['id'] and (diff['changed'] or reassign_to):
            # 审批前生成的参数不能自动应用在新的目录、员工或扩大的权限范围内。
            from . import tool_dispatch
            if node.get('pending') or node.get('tool_queue'):
                tool_dispatch.abandon(node, '组织或授权已变，未执行的请求已撤回，须按新范围重新判断。')
            for field in ('budget_reply','mcp_bindings','discovered_tools','file_versions','work_index','work_scope'):
                node.pop(field,None)
        if (node.get('pending_wait') or {}).get('approval'):
            node.pop('pending_wait',None)
            if node.get('state')=='等待授权':
                node['state']='待处理'
        node.pop('last_consult',None)
        node.pop('reused_consult',None)
        request=node.pop('consult',None)
        if request:
            node.pop('live_op',None)
            node['steps'].append('组织变更，原请示未获批准，请重新评估：'+request['question'])
    cur = tasks.current(tree)
    tl = []
    notes = []
    if had_approval:
        notes.append("旧授权已作废")
        if tree['status']=='等待授权':
            tree.update(status='已中断',error='审批已过期，请核对新范围后继续。')
    reassign_to = str(reassign_to or "").strip()
    if reassign_to:
        require(not tree.get("effect"), "存在未核实的外部操作，禁止直接转派；请先核实")
        cands = {c["id"]: c["name"] for c in reassign_candidates(tree, graph)}
        require(reassign_to in cands, "目标员工不可用或未获该方向授权")
        target_name = cands[reassign_to]
        old_target = cur["target"]
        cur["state"] = "已改派"
        cur["output"] = f"人工调配至 {target_name}"
        replacement = tasks.node(cur["source"], reassign_to, cur["message"],
                                 cur["kind"], cur["parent"], cur["action"])
        work_progress.transfer(cur, replacement, tree)
        for child in tree['nodes']:
            if cur['id'] in child.get('depends_on', ()):
                child['depends_on'] = [replacement['id'] if dep == cur['id'] else dep for dep in child['depends_on']]
        tree["nodes"].append(replacement)
        if cur.get("parent"):
            parent = next((n for n in tree["nodes"] if n["id"] == cur["parent"]), None)
            if parent and parent.get("waiting_batch") and cur["id"] in parent["waiting_batch"]:
                replacement["batch"] = parent["id"]
                idx = parent["waiting_batch"].index(cur["id"])
                parent["waiting_batch"][idx] = replacement["id"]
        tree["current"] = replacement["id"]
        tree["question"] = ""
        tree["error"] = ""
        if tree["status"] in ("待确认", "等待授权", "失败", "已中断"):
            tree["status"] = "已中断"
        notes.append(f"当前节点已从 {old_target} 转派至 {target_name}")
        tl.append((reassign_to, "main", "org_adjusted",
                   f"人工将节点转派至 {target_name}" + (f"（{reason[:60]}）" if reason else ""),
                   replacement["id"]))
    else:
        # 若原员工已被删除且未转派，禁止静默留下悬空目标
        require(any(r["id"] == cur["target"] for r in graph["rooms"]),
                "当前节点所属员工已从画布删除，请选择转派目标员工")
        tl.append((cur["target"], "main", "org_adjusted",
                   "用户确认并重绑定组织变更" + (f"：{reason[:80]}" if reason else ""),
                   tree["id"]))
    tree["scope"] = tasks.scope(graph)
    tree["version"] = version
    tree["graph"] = graph["revision"]
    tree["org_snapshot"] = snapshot(graph)
    tree["org_version"] = graph.get("org_version", 0)
    desc = "组织调整已确认" + ("（" + "；".join(notes) + "）" if notes else "")
    tree["events"].append(desc)
    return tree, diff, tl


def _find_safe_pos(graph, parent_room):
    """在上级员工下方寻找不与已有员工重叠、且不落入任何工作区矩形的安全坐标。"""
    def blocked(x, y):
        for r in graph["rooms"]:
            if abs(r["x"] - x) < 245 and abs(r["y"] - y) < 115:
                return True
        for a in graph.get("areas", []):
            if a["x"] - 10 <= x <= a["x"] + a["w"] + 10 and a["y"] - 10 <= y <= a["y"] + a["h"] + 10:
                return True
        return False

    px, py = parent_room["x"], parent_room["y"]
    for row in range(1, 10):
        for dx in (0, 270, -270, 540, -540, 810, -810):
            x, y = int(px + dx), int(py + row * 170)
            if abs(x) <= 45000 and abs(y) <= 45000 and not blocked(x, y):
                return x, y
    # 回退到全部工作区与员工的最右侧安全带
    max_x = max([r["x"] for r in graph["rooms"]] + [a["x"] + a["w"] for a in graph.get("areas", [])] + [0])
    return int(max_x + 280), int(py)


def _parse_bool(val, default):
    if isinstance(val, bool):
        return val
    if isinstance(val, str):
        low = val.strip().lower()
        if low in ("true", "1", "yes", "on"):
            return True
        if low in ("false", "0", "no", "off"):
            return False
    return default


def _parse_int(val, default, lo, hi):
    if val is None or val == "":
        return default
    try:
        num = int(val)
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, num))


def add_room_to_graph(graph, req, *, allowed_profiles=None, room_id=""):
    """向画布动态增派新员工（默认 zero-privilege：controlled、deny_files=True、level=0）。"""
    before_access = areas.access(graph)
    next_g = copy.deepcopy(graph)
    name = str(req.get("name", "")).strip()
    require(0 < len(name) <= 40, "新员工名称须在 1 至 40 字之间")
    require(all(r["name"].strip().casefold() != name.casefold() for r in next_g["rooms"]), "员工名称已存在")
    parent_id = str(req.get("parent_room", "main") or "main").strip()
    parent_room = next((r for r in next_g["rooms"] if r["id"] == parent_id), None)
    require(parent_room is not None, "接入上级员工不存在")
    profile = str(req.get("profile", "") or "").strip()
    backup = str(req.get("backup", "") or "").strip()
    if allowed_profiles is not None:
        for ref in (profile, backup):
            if ref:
                require(ref in allowed_profiles, f"配置不存在或未授权：{ref}")
    memory = str(req.get("memory", "") or "").strip()[:1000]
    color = str(req.get("color", "blue") or "blue")
    if color not in board.THEMES:
        color = "blue"
    context = str(req.get("context", "separate") or "separate").strip()
    if context not in ("separate", "shared", "task", "none"):
        context = "separate"
    raw_actions = req.get("actions")
    if isinstance(raw_actions, str):
        raw_actions = [a.strip() for a in raw_actions.split(",") if a.strip()]
    if raw_actions is None:
        raw_actions = ["send", "delegate"] if parent_id != "main" else ["send", "notice"]
    require(isinstance(raw_actions, list), "连线动作无效")
    cleaned = []
    for act in raw_actions:
        require(act in relations.ACTIONS, f"未知连线动作：{act}")
        if parent_id == "main" and act == "supervise":
            continue
        if act not in cleaned:
            cleaned.append(act)
    rid = str(room_id or "").strip() or ("dyn_" + secrets.token_hex(4))
    require(all(r["id"] != rid for r in next_g["rooms"]), "员工 ID 已存在")
    x, y = _find_safe_pos(next_g, parent_room)
    new_room = dict(
        id=rid, name=name, x=x, y=y, profile=profile, backup=backup,
        mode="controlled", agent=False, level=0, deny_files=True,
        policy=req.get("policy", "silent") if req.get("policy") in board.POLICIES else "silent",
        context=context, accept=True, delegate=False, bridge=False, paused=False,
        timeout=_parse_int(req.get("timeout"), 180, 10, 1800),
        retries=_parse_int(req.get("retries"), 2, 0, 10),
        cooldown_reset=_parse_bool(req.get("cooldown_reset"), True),
        cooldown_minutes=_parse_int(req.get("cooldown_minutes"), 5, 1, 120),
        cooldown_cycles=_parse_int(req.get("cooldown_cycles"), 2, 0, 10),
        memory=memory, color=color, notes="", workspace="", group="",
    )
    # 未指定的运行参数跟随画布/全局，不把生成器的兜底值当成员工覆盖。
    for key in board.RUN_DEFAULTS:
        if key not in req:
            new_room.pop(key, None)
    if "auto_compact" in req:
        new_room["auto_compact"] = _parse_bool(req["auto_compact"], True)
    next_g["rooms"].append(new_room)
    next_g["edges"].append([parent_id, rid])
    next_g.setdefault("relations", [])
    next_g["relations"].append(dict(source=parent_id, target=rid, actions=cleaned))
    next_g["relations"].append(dict(source=rid, target=parent_id, actions=["send", "notice"]))
    if parent_id != "main" and "delegate" in cleaned:
        parent_room["delegate"] = True
    board.validate(next_g)
    require(areas.access(next_g) == before_access, "动态增派不得扩大现有文件目录授权")
    return next_g, rid
