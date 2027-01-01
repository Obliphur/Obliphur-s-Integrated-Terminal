"""P7 动态组织调整：任务组织快照、作用域差异诊断、人工重绑定/转派与零提权动态增派。"""
import copy
import secrets
from . import areas, board, relations, tasks, toolsets, work_progress
from .board import require


def snapshot(graph):
    """提取可比对的轻量组织快照（忽略纯坐标、颜色与分组折叠）。"""
    rooms = {}
    for r in graph["rooms"]:
        scope = areas.effective(graph, r)
        mode = r.get("mode", "controlled")
        bridge_on = bool(r.get("bridge", True))
        oit_tools = sorted(toolsets.select(r, {'courses': '', 'progress': ''})) if (mode == "controlled" and bridge_on) else []
        rooms[r["id"]] = dict(
            name=r["name"],
            profile=r.get("profile", ""),
            backup=r.get("backup", ""),
            mode=mode,
            level=scope['level'],
            mounts=scope['mounts'],
            deny_files=bool(scope.get('deny_files')),
            delegate=bool(r.get("delegate", False)),
            staff_profiles=sorted(area_profiles(graph, r)) if r.get('delegate') else [],
            accept=bool(r.get("accept", True)),
            paused=bool(r.get("paused", False)),
            portal=r.get("portal", ""),
            bridge=bridge_on,
            tool_plan=r.get("tool_plan", "auto"),
            tool_allow=sorted(r.get("tool_allow", [])),
            mcp_tools=sorted(r.get("mcp_tools", [])),
            oit_tools=oit_tools,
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
        if 'staff_profiles' in or_ and nr['staff_profiles'] != or_['staff_profiles']:
            added = set(nr['staff_profiles']) - set(or_['staff_profiles'])
            removed = set(or_['staff_profiles']) - set(nr['staff_profiles'])
            if added:
                changes.append('新增可用于增员的模型：' + '、'.join(sorted(added)))
                esc = True
            if removed:
                changes.append('撤销可用于增员的模型：' + '、'.join(sorted(removed)))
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
        if or_.get("mode") == "chat" and nr["mode"] == "controlled" and nr["mounts"]:
            esc = True
        if "oit_tools" not in or_ or "bridge" not in or_:
            changes.append("旧记录未包含查询与工具能力明细，无法比对能力变更，请人工核对")
        else:
            if or_.get("bridge") != nr.get("bridge"):
                changes.append(f"OIT 查询开关：{'开启' if or_.get('bridge') else '关闭'} → {'开启' if nr.get('bridge') else '关闭'}")
                if nr.get("bridge") and not or_.get("bridge"):
                    esc = True
            added_oit = sorted(set(nr.get("oit_tools", [])) - set(or_.get("oit_tools", [])))
            removed_oit = sorted(set(or_.get("oit_tools", [])) - set(nr.get("oit_tools", [])))
            if added_oit:
                changes.append("新增 OIT 查询能力：" + "、".join(added_oit))
                esc = True
            if removed_oit:
                changes.append("移除 OIT 查询能力：" + "、".join(removed_oit))
            if or_.get("tool_plan") != nr.get("tool_plan"):
                changes.append(f"工具方案：{or_.get('tool_plan')} → {nr.get('tool_plan')}")
                if nr.get("tool_plan") in ("auto", "dev", "files", "custom") and or_.get("tool_plan") in ("chat", "lookup"):
                    esc = True
            added_allow = sorted(set(nr.get("tool_allow", [])) - set(or_.get("tool_allow", [])))
            removed_allow = sorted(set(or_.get("tool_allow", [])) - set(nr.get("tool_allow", [])))
            if added_allow:
                changes.append("新增工具授权：" + "、".join(added_allow))
                esc = True
            if removed_allow:
                changes.append("移除工具授权：" + "、".join(removed_allow))
            added_mcp = sorted(set(nr.get("mcp_tools", [])) - set(or_.get("mcp_tools", [])))
            removed_mcp = sorted(set(or_.get("mcp_tools", [])) - set(nr.get("mcp_tools", [])))
            if added_mcp:
                changes.append("新增外部 MCP：" + "、".join(added_mcp))
                esc = True
            if removed_mcp:
                changes.append("移除外部 MCP：" + "、".join(removed_mcp))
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
    if scope_changed and not result["summary"]:
        result["summary"].append("配置或能力指纹已变化，请核对员工权限与查询能力后再继续")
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
    if tree.get('bindings', {}).get('blocked'):
        diff['changed'] = True
    # 无论是否变更，重绑定一律作废旧授权令牌，防止绕过审批
    old_approval = tree.pop("approval", None)
    had_approval = bool(old_approval)
    had_approval = bool(tree.pop("cli_grants", None)) or had_approval
    had_approval = bool(tree.pop('host_grants', None)) or had_approval
    current_graph = with_temporary(graph, tree)
    tree.pop('business_decisions',None)
    previous_rooms = (tree.get('org_snapshot') or {}).get('rooms', {})
    next_rooms = snapshot(current_graph)['rooms']
    approval_owner = old_approval.get('owner') if isinstance(old_approval, dict) else None
    for node in tree['nodes']:
        if tree.get('effect_node') != node['id'] and (diff['changed'] or reassign_to):
            # 审批前生成的参数不能自动应用在新的目录、员工或扩大的权限范围内。
            from . import tool_dispatch
            if node.get('pending') or node.get('tool_queue'):
                tool_dispatch.abandon(node, '组织或授权已变，未执行的请求已撤回，须按新范围重新判断。')
            from . import work_state
            old = previous_rooms.get(node['target']) or {}
            new = next_rooms.get(node['target']) or {}
            changed = (not old or not new or bool(old.get('deny_files')) != bool(new.get('deny_files'))
                       or any(old.get(k) != new.get(k) for k in ('level','mounts','mode','tool_plan','tool_allow')))
            if changed:
                work_state.forget_sources(node, revoked=True)
            for field in ('budget_reply','reply_stamp','delegation_log','mcp_bindings','discovered_tools'):
                node.pop(field,None)
            if changed or reassign_to:
                node.pop('file_versions', None)
        if (node.get('pending_wait') or {}).get('approval'):
            node.pop('pending_wait',None)
            if node.get('state')=='等待授权':
                node['state']='待处理'
                if node.get('live_op')=='等待授权':
                    node.pop('live_op',None)
        if (had_approval or tree['status']=='等待授权') and node.get('state')=='等待授权' and (
                node['id']==approval_owner or node['id']==tree.get('current')):
            node['state']='已中断'
            if node.get('live_op')=='等待授权':
                node.pop('live_op',None)
        node.pop('host_reviewed', None)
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
            if cur.get('state')=='等待授权':
                cur['state']='已中断'
                if cur.get('live_op')=='等待授权':
                    cur.pop('live_op',None)
    reassign_to = str(reassign_to or "").strip()
    if reassign_to:
        require(not tree.get("effect"), "存在未核实的外部操作，禁止直接转派；请先核实")
        cands = {c["id"]: c["name"] for c in reassign_candidates(tree, current_graph)}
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
                if cur.get("batch_id"):
                    replacement["batch_id"] = cur["batch_id"]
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
        require(any(r["id"] == cur["target"] for r in current_graph["rooms"]),
                "当前节点所属员工已从画布删除，请选择转派目标员工")
        tl.append((cur["target"], "main", "org_adjusted",
                   "用户确认并重绑定组织变更" + (f"：{reason[:80]}" if reason else ""),
                   tree["id"]))
    if diff['changed'] or reassign_to:
        work_progress.unbind(tree)
    tree["scope"] = tasks.scope(graph)
    tree.pop('bindings', None)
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


def run_overrides(values, *, legacy=False):
    """仅收录明确有效的执行与压缩设置；动态增派兼容旧接口的字符串参数。"""
    overrides = {}
    for key in board.SYSTEM_KEYS & values.keys():
        value = values[key]
        if legacy and isinstance(value, str):
            if key in ("cooldown_reset", "auto_compact"):
                value = value.strip().lower()
                if value in ("true", "1", "yes", "on"):
                    value = True
                elif value in ("false", "0", "no", "off"):
                    value = False
            else:
                try:
                    value = int(value)
                except ValueError:
                    continue
        try:
            board.validate_defaults({key: value}, system=True)
        except ValueError:
            continue
        overrides[key] = value
    return overrides


def direct_parent(graph, room_id):
    """只有明示的直属关系才授予归档权，旧画布的普通连线不推断为上下级。"""
    room = next((r for r in graph['rooms'] if r['id'] == room_id), None)
    if not room or room_id == 'main':
        return ''
    return room.get('parent_id') or room.get('parent_room', '')


def area_profiles(graph, parent_room):
    """工作区白名单按创建者覆盖的全部工作区求交集；旧字段缺失时仅继承主/备配置。"""
    explicit = areas.model_limit(graph, parent_room)
    if explicit is not None:
        return explicit
    return {v for v in (parent_room.get('profile'), parent_room.get('backup')) if v}


def model_note(graph, room, ref, *, profile=None, catalog=None):
    notes = [a.get('model_notes', {}).get(ref, '').strip() for a in areas.groups_for(graph, room)]
    joined = '；'.join(dict.fromkeys(filter(None, notes)))[:areas.MAX_NOTE_LEN]
    if joined:
        return joined
    if isinstance(profile, dict):
        pnote = str(profile.get('model_note') or '').strip()
        if pnote:
            return pnote[:areas.MAX_NOTE_LEN]
    for p in graph.get('profiles', ()):
        if isinstance(p, dict) and p.get('id') == ref:
            pnote = str(p.get('model_note') or '').strip()
            if pnote:
                return pnote[:areas.MAX_NOTE_LEN]
            break
    if catalog is not None and str(ref or '').startswith('oit:'):
        try:
            pnote = str(catalog.resolve(ref).get('model_note') or '').strip()
            if pnote:
                return pnote[:areas.MAX_NOTE_LEN]
        except ValueError:
            pass
    return ''


def split_temporary(graph):
    """任务私有成员及其连接只进入任务快照，不能污染画布或改变其他任务的权限指纹。"""
    hidden = {r['id'] for r in graph['rooms'] if r.get('temporary')}
    def part(temporary):
        return dict(rooms=[r for r in graph['rooms'] if (r['id'] in hidden) == temporary],
                    edges=[e for e in graph['edges'] if bool(hidden.intersection(e)) == temporary],
                    relations=[r for r in graph.get('relations', [])
                               if (r['source'] in hidden or r['target'] in hidden) == temporary])
    return dict(graph, **part(False)), part(True)


def with_temporary(graph, tree):
    temporary = tree.get('temporary_org')
    if not temporary or tree.get('finished'):
        return graph
    merged = dict(graph)
    for key in ('rooms', 'edges', 'relations'):
        merged[key] = [*graph.get(key, []), *temporary[key]]
    board.validate(merged)
    return merged


def add_room_to_graph(graph, req, *, allowed_profiles=None, room_id="", creator_id=""):
    """创建直属员工；复制安全运行属性，文件权限保持零提权。"""
    before_access = areas.access(graph)
    next_g = copy.deepcopy(graph)
    name = str(req.get("name", "")).strip()
    require(0 < len(name) <= 40, "新员工名称须在 1 至 40 字之间")
    parent_id = str(req.get('parent_id', req.get('parent_room', creator_id or 'main')) or 'main').strip()
    require(req.get('parent_room', parent_id) == parent_id, '直属上级不一致')
    parent_room = next((r for r in next_g['rooms'] if r['id'] == parent_id), None)
    require(parent_room and not parent_room.get('portal'), '接入上级员工不存在')
    visible = req.get('visible', not parent_room.get('temporary'))
    require(type(visible) is bool, 'visible 须为布尔值')
    require(not (visible and parent_room.get('temporary')), '临时员工只能创建临时下级')
    require(visible or creator_id, '临时员工只能在具体任务内创建')
    # 主管手动增派仍可创建未绑定的员工；工具调用必须绑定真实调用者与可用目录。
    defaults = parent_room if creator_id else {}
    profile = str(req.get('profile', defaults.get('profile', '')) or '').strip()
    backup = str(req.get('backup', defaults.get('backup', '')) or '').strip()
    if creator_id:
        require(creator_id == parent_id and parent_id != 'main' and parent_room.get('delegate') is True,
                '只能创建自己的直属下级')
        available = allowed_profiles if allowed_profiles is not None else {p['id'] for p in graph['profiles']}
        eligible = area_profiles(graph, parent_room).intersection(available)
        require(eligible, '当前工作区模型白名单中没有可用配置，禁止增员')
        if 'backup' not in req and backup not in eligible:
            backup = ''
        require(profile in eligible and (not backup or backup in eligible), '配置不存在或未授权，请从可用白名单选择主备配置')
    elif allowed_profiles is not None:
        require(all(not ref or ref in allowed_profiles for ref in (profile, backup)), '配置不存在或未授权')
    memory = str(req.get('memory', defaults.get('memory', '')) or '').strip()[:1000]
    color = str(req.get('color', defaults.get('color', 'blue')) or 'blue')
    if color not in board.THEMES:
        color = "blue"
    context = str(req.get('context', defaults.get('context', 'separate')) or 'separate').strip()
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
    if creator_id and 'supervise' not in cleaned:
        cleaned.append('supervise')
    x, y = _find_safe_pos(next_g, parent_room)
    inherited = {k: defaults[k] for k in (board.SYSTEM_KEYS | board.AUTO_DEFAULTS.keys() |
                 {'tool_plan', 'tool_protocol', 'tool_allow'}) if k in defaults}
    inherited.update(run_overrides(req, legacy=True))
    policy = req.get('policy', defaults.get('policy', 'silent'))
    new_room = dict(
        id=rid, parent_id=parent_id, name=name, x=x, y=y, profile=profile, backup=backup,
        mode="controlled", agent=False, level=0, deny_files=True,
        policy=policy if policy in board.POLICIES else 'silent',
        context=context, accept=defaults.get('accept', True),
        delegate=req.get('delegate', defaults.get('delegate', False)),
        bridge=defaults.get('bridge', bool(creator_id)), paused=False,
        **inherited, memory=memory, color=color, notes="", workspace="", group="",
        visible=visible, temporary=not visible, lifecycle="active" if not visible else "permanent",
    )
    existing = next((r for r in next_g['rooms'] if r['id'] == rid), None)
    if existing is not None:
        existing_link = next((r for r in next_g.get('relations', ()) if r['source'] == parent_id and r['target'] == rid), {})
        require(creator_id and existing_link.get('actions') == cleaned and
                all(existing.get(k) == v for k, v in new_room.items() if k not in ('x', 'y')), '员工 ID 已存在')
        return graph, rid
    require(all(r['name'].strip().casefold() != name.casefold() for r in next_g['rooms']), '员工名称已存在')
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


def remove_room_from_graph(graph, parent_id, room_id):
    """归档直属下级；调用方须先验证运行任务与未交付成果。重复归档成功。"""
    next_g = copy.deepcopy(graph)
    room = next((r for r in next_g["rooms"] if r["id"] == room_id), None)
    if room is None:
        return next_g, False
    owner = next((r for r in next_g['rooms'] if r['id'] == parent_id), None)
    require(owner and owner.get('delegate') and parent_id != 'main' and not room.get('portal') and
            direct_parent(next_g, room_id) == parent_id and any({room_id, parent_id} == set(e) for e in next_g['edges']),
            '只能归档自己的直属下级')
    require(not any((r.get('parent_id') or r.get('parent_room')) == room_id for r in next_g['rooms']) and
            not any(r['source'] == room_id and 'supervise' in r['actions'] for r in next_g.get('relations', ())),
            '该员工仍有直属下级，不能归档')
    require(not any(room_id in e and parent_id not in e for e in next_g['edges']), '该员工仍连接其他单位，须先交接')
    next_g['rooms'].remove(room)
    for r in next_g['rooms']:
        r.get('overrides', {}).pop(room_id, None)
    next_g["edges"] = [e for e in next_g["edges"] if room_id not in e]
    next_g["relations"] = [r for r in next_g.get("relations", []) if room_id not in (r["source"], r["target"])]
    board.validate(next_g)
    return next_g, True
