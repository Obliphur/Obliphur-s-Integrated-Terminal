"""员工图与命名配置。每条有向消息通道独立续接。"""
import hashlib
import json
import re
import threading
from .engine import PROVIDERS
from . import areas, relations


def initial():
    def room(key, name, x, y):
        return dict(id=key, name=name, x=x, y=y, profile="", agent=False, memory="", color="jade")
    return dict(revision=0, areas=[], rooms=[room("main", "main", 0, -110),
                                  room("one", "员工 01", -168, 84),
                                  room("two", "员工 02", 168, 84)],
                edges=[["main", "one"], ["main", "two"]],
                profiles=[dict(id="demo", name="离线演示", provider="demo", model="", instruction="")],
                budget_tokens=0, budget_policy="warn", priority="normal",
                economy_route=False, max_concurrency=2, auxiliary_profile='')


def require(ok, message="画布数据无效"):
    if not ok:
        raise ValueError(message)


POLICIES = ("silent", "auto", "always", "receive")
THEMES = ("jade", "blue", "gold", "rose", "violet", "slate")


DEFAULT_COMPACT_PERCENT = 25
AUTO_DEFAULTS = dict(auto_compact=True, compact_percent=DEFAULT_COMPACT_PERCENT, auto_work_memory=False,
                     auto_persona_memory=False, auto_memory_minutes=4, auto_clear=False, auto_clear_minutes=10)


# 只允许不会授予权限或清除本地记录的策略跨画布生效。
RUN_DEFAULTS = dict(timeout=180, retries=0, cooldown_reset=True, cooldown_minutes=5, cooldown_cycles=2)
SYSTEM_KEYS = RUN_DEFAULTS.keys() | {'auto_compact', 'compact_percent'}


def effective_rooms(graph, desk=None):
    # 只在使用时合并，不将继承值写回员工或改变任务授权指纹。
    global_defaults = getattr(getattr(desk, 'hub', None), 'system_defaults', {})
    defaults = {**AUTO_DEFAULTS, **RUN_DEFAULTS, **global_defaults, **graph.get('auto_defaults', {})}
    return {r['id']: {**defaults, **r} for r in graph['rooms']}


def _validate_auto(values):
    for key, (lower, upper) in {'timeout': (10, 1800), 'retries': (0, 10),
                               'cooldown_minutes': (1, 120), 'cooldown_cycles': (0, 10)}.items():
        if key in values:
            require(type(values[key]) is int and lower <= values[key] <= upper, '超时或重试设置超出范围')
    require(type(values.get('cooldown_reset', True)) is bool, '间歇重置开关无效')
    for key, default in AUTO_DEFAULTS.items():
        value = values.get(key, default)
        if type(default) is bool:
            require(type(value) is bool, '自动策略开关无效')
        elif key == 'compact_percent':
            require(type(value) is int and 1 <= value <= 100, '自动压缩阈值须为 1 至 100 的整数')
        else:
            require(type(value) is int and 1 <= value <= 10080, '空闲延时须为 1 至 10080 分钟的整数')


def validate_defaults(values, *, system=False):
    allowed = SYSTEM_KEYS if system else AUTO_DEFAULTS.keys() | RUN_DEFAULTS.keys()
    require(isinstance(values, dict) and values.keys() <= allowed, '自动策略无效')
    _validate_auto(values)


def validate(board):
    defaults = board.get('auto_defaults', {})
    validate_defaults(defaults)
    areas.validate(board.get("areas", []))
    theme = board.get("theme", "jade")
    require(theme in THEMES, "画布主题无效")
    bg = board.get("bg", "")
    require(isinstance(bg, str) and (not bg or re.fullmatch(r"#[0-9a-fA-F]{6}", bg)), "背景颜色格式须为 #RRGGBB")
    rooms, profiles, edges = board["rooms"], board["profiles"], board["edges"]
    require(len(rooms) <= 150 and len(profiles) <= 80 and len(edges) <= 600, "画布容量已满")
    require(isinstance(board.get("rounds",0),int) and board.get("rounds",0)>=0, "轮次上限无效")
    require(isinstance(board.get("seconds",600),int) and 30<=board.get("seconds",600)<=86400, "运行时间上限须为 30 至 86400 秒")
    from . import metering
    metering.settings({}, board)
    require(type(board.get('max_concurrency', 2)) is int and 1 <= board.get('max_concurrency', 2) <= 32, '并发上限无效')
    require(type(board.get('economy_route', False)) is bool, '经济路由开关无效')
    auxiliary = board.get('auxiliary_profile', '')
    require(isinstance(auxiliary, str) and (not auxiliary or re.fullmatch(r'oit:[a-zA-Z0-9_-]{1,80}', auxiliary)),
            '轻量辅助模型须使用 OIT 共享配置')
    limits = board.get('profile_limits', {})
    require(isinstance(limits, dict) and len(limits) <= 500, '配置限额无效')
    for key, row in limits.items():
        require(isinstance(key, str) and isinstance(row, dict), '配置限额无效')
        require(type(row.get('max_concurrency', 2)) is int and 1 <= row.get('max_concurrency', 2) <= 32, '配置并发数无效')
        window = row.get('context_window_tokens', 1000000)
        require(type(window) is int and 4000 <= window <= 2000000, '上下文窗口须为 4000 至 2000000 Token')
    for rows in (rooms, profiles):
        require(len({r["id"] for r in rows}) == len(rows), "节点或配置编号重复")
        require(len({r["name"].strip().casefold() for r in rows}) == len(rows), "名称重复")
        for r in rows:
            require(re.fullmatch(r"[a-zA-Z0-9_-]{1,48}", r["id"]), "节点或配置编号格式无效")
            require(0 < len(r["name"].strip()) <= 40, "请输入 1 至 40 字的名称")
    for p in profiles:
        require(p.get("provider") in PROVIDERS,
                f'本地配置“{p["name"]}”的 provider 仅支持 {"、".join(PROVIDERS)}；API 请引用 OIT 共享配置')
        require(re.fullmatch(r"(?:[a-zA-Z0-9][a-zA-Z0-9._:/-]{0,119})?", p["model"]), "模型名称格式不正确")
        note = p.get("model_note", "")
        require(isinstance(note, str) and len(note) <= 240, "模型建议须为不超过 240 字的文本")
        require(len(p["instruction"]) <= 1000, "配置说明不能超过 1000 字")
    ids = {r["id"] for r in rooms}
    profile_ids = {p["id"] for p in profiles}
    require("main" in ids, "画布缺少 main 入口节点")
    for r in rooms:
        require(all(isinstance(r.get(k,False),bool) for k in ("accept","delegate","bridge","paused","deny_files")), "员工布尔开关无效")
        require(all(isinstance(r.get(k,""),str) for k in ("memory","workspace","group","notes")), "员工文本字段无效")
        require(r.get("policy", "silent") in POLICIES, "员工汇报策略无效")
        require(r.get("context", "separate") in ("separate", "shared", "task", "none"), "员工上下文模式无效")
        require(areas.valid_level(r.get("level", 0)) and len(r.get("notes", "")) <= 8000, "员工权限等级或备注超出限制")
        _validate_auto(r)
        require(all(v in POLICIES for v in r.get("overrides", {}).values()), "员工连线策略覆盖无效")
        from . import toolsets
        toolsets.validate(r)
        require(r.get("mode", "controlled") in ("controlled", "native", "chat"), "员工模式无效")
        persona = r.get("persona", "")
        require(isinstance(persona, str) and (not persona or re.fullmatch(r"[a-zA-Z0-9_\u4e00-\u9fff-]{1,60}", persona)),
                "员工人设标识无效")
        for ref in (r["profile"], r.get("backup", "")):
            require(isinstance(ref, str) and (not ref or ref in profile_ids or re.fullmatch(r"oit:[a-zA-Z0-9_-]{1,80}", ref)),
                    "请先解除员工的主配置或备用配置绑定")
        require(r["id"] != "main" or (r["name"] == "main" and not r["profile"] and not r.get("backup") and not r.get("portal")), "main 入口节点配置无效")
        portal = r.get("portal", "")
        require(isinstance(portal, str) and (not portal or re.fullmatch(r"[a-zA-Z0-9_-]{1,48}", portal)), "外交官目标画布无效")
        require(r["color"] in THEMES, "员工颜色无效")
        require(isinstance(r["agent"], bool), "员工代理开关无效")
        require(len(r["memory"]) <= 1000, "员工记忆不能超过 1000 字")
        require(all(type(r[k]) is int and abs(r[k]) <= 50000 for k in ("x", "y")), "员工坐标超出范围")
        visible = r.get('visible', True)
        temporary = r.get('temporary', False)
        lifecycle = 'active' if temporary else 'permanent'
        require(type(visible) is bool and type(temporary) is bool and visible != temporary, '员工可见性与临时标记不一致')
        require(r.get('lifecycle', lifecycle) == lifecycle, '员工生命周期无效')
        parent_id = r.get('parent_id', r.get('parent_room', ''))
        require(isinstance(parent_id, str) and r.get('parent_room', parent_id) == parent_id and
                (not parent_id or parent_id in ids and parent_id != r['id']), '直属上级无效')
        if not visible:
            require(parent_id and parent_id != 'main' and r.get('deny_files') and not r.get('portal')
                    and r.get('mode') == 'controlled' and not r.get('mcp_tools'), '临时员工权限无效')
    seen = set()
    for edge in edges:
        require(isinstance(edge, (list, tuple)) and len(edge) == 2 and all(isinstance(k, str) for k in edge), "连线格式无效")
        a, b = edge
        pair = frozenset((a, b))
        require(a in ids and b in ids and a != b and pair not in seen, "无效或重复的连线")
        seen.add(pair)
    relations.validate(board)


def _strip_legacy_prices(graph):
    graph.pop('budget_cost', None)
    for row in graph.get('profile_limits', {}).values():
        for key in ('input_price', 'output_price', 'cached_price'):
            row.pop(key, None)


def load(folder):
    path = folder / "canvas" / "board.json"
    # Windows 上短暂的读取句柄也可能阻止原子替换，读写共用同一把可重入锁。
    with _write_lock:
        if not path.exists():
            return initial()
        raw = path.read_text("utf-8")
    graph = json.loads(raw)
    _strip_legacy_prices(graph)
    # 原有的节点办公室预设已废弃；共享空间独立保存在画布的空间状态中。
    for node in graph["rooms"]:
        node.pop("office", None)
    # 旧版自动创建的空配置在没有引用时让位给 OIT 目录。
    bound = {r.get(k) for r in graph["rooms"] for k in ("profile", "backup")}
    graph["profiles"] = [p for p in graph["profiles"] if not (
        p["id"] not in bound and p["id"] == p["provider"] and
        {"codex":"Codex", "claude":"Claude Code"}.get(p["id"]) == p["name"]
        and not p["model"] and not p["instruction"])]
    return graph


def detach_portals(graph, peer=None):
    """复制画布或解除拼接时，一并清除外交官的连线与策略。"""
    drop = {r["id"] for r in graph["rooms"] if r.get("portal") and (peer is None or r["portal"] == peer)}
    if not drop:
        return False
    graph["rooms"] = [r for r in graph["rooms"] if r["id"] not in drop]
    graph["edges"] = [e for e in graph["edges"] if drop.isdisjoint(e)]
    graph["relations"] = [r for r in graph.get("relations", []) if not drop.intersection((r["source"], r["target"]))]
    for room in graph["rooms"]:
        for key in drop:
            room.get("overrides", {}).pop(key, None)
    return True


_write_lock = threading.RLock()


def update(folder, data, *, change_portals=False, advance_org=False):
    # 后台新增员工与前端保存必须串行完成版本检查及替换。
    with _write_lock:
        return _update(folder, data, change_portals, advance_org)


def _update(folder, data, change_portals, advance_org=False):
    previous = load(folder)
    require(data["revision"] == previous["revision"], "其他窗口已更改画布，请刷新后重试。")
    # 组织版本只由已审批的优化递增，不接受前端保存、撤销或导入的自报版本。
    data.pop('org_version', None)
    if advance_org or previous.get('org_version'):
        data['org_version'] = previous.get('org_version', 0) + int(advance_org)
    validate(data)
    _strip_legacy_prices(data)
    require(all(r.get('visible', True) for r in data['rooms']), '临时子代理仅属于当前任务，不能保存到画布')
    for node in data["rooms"]:
        node.pop("office", None)
    if not change_portals:
        def links(g):
            return {r["id"]: r["portal"] for r in g["rooms"] if r.get("portal")}
        require(links(data) == links(previous), "请在跨画布连接中管理外交官")
    # 仅本次保存生效，不把布局保护选项写入画布。
    if data.pop("_preserveAccess", False):
        require(areas.access(previous) == areas.access(data), "自动排列会改变文件授权，已保留原布局")
    data["revision"] += 1
    path = folder / "canvas" / "board.json"
    path.parent.mkdir(exist_ok=True)
    tmp = path.with_suffix(".new")
    tmp.write_text(json.dumps(data, ensure_ascii=False), "utf-8")
    tmp.replace(path)
    return data


def route(board, req, catalog=None):
    source, target = req["source"], req["target"]
    require(req["revision"] == board["revision"], "画布已更新，请刷新后重试。")
    require(target != "main" and any({source, target} == set(e) for e in board["edges"]), "只能发送给直接相连的员工")
    room = next(r for r in board["rooms"] if r["id"] == target)
    if room.get("portal"):
        parts = [source, target, "portal", room["portal"]]
        key = hashlib.sha256(json.dumps(parts).encode()).hexdigest()[:24]
        return dict(id=key, provider="portal", portal=room["portal"], model="", agent=False,
                    memory="", source=source, target=target, room_name=room["name"],
                    context="separate", policy="always")
    if room["profile"].startswith("oit:") and catalog:
        from .profiles import CLI
        p = catalog.resolve(room["profile"])
        profile = dict(id=room["profile"], provider=CLI.get(p["preset"], "api"), instruction="",
                       model="" if p.get("model") in ("订阅模型","subscription","auto") else p.get("model", ""))
    else:
        profile = next((p for p in board["profiles"] if p["id"] == room["profile"]), None)
    require(profile, "请先为员工选择配置")
    # 不把其他客户端、配置或权限范围的历史自动交给新接收方。
    parts = [source, target, profile["id"], profile["provider"], profile["model"], room["agent"]]
    mode = room.get("mode", "controlled")
    if mode != "controlled":
        parts.append(mode)
    if mode == "native":
        parts.append(req.get("native_task", ""))
    context = room.get("context", "separate")
    if context == "shared":
        parts[0] = "*"
    if context == "task":
        parts[0] = "task:" + req.get("task", "default")[:100]
    if context == "none":
        parts.append("none")
    scope = areas.effective(board, room)
    if scope["level"]:
        parts.extend([scope["level"], scope["mounts"]])
    if room.get('tool_plan','auto')!='auto' or room.get('mcp_tools') or room.get('tool_protocol','auto')!='auto':
        parts.extend([room.get('tool_plan'),room.get('tool_allow'),room.get('mcp_tools'),room.get('tool_protocol')])
    if not room.get("bridge",True):
        parts.append("no-oit-tools")
    if room["profile"].startswith("oit:"):
        parts.extend([p["preset"], p.get("base_url"), p.get("command")])
    key = hashlib.sha256(json.dumps(parts).encode()).hexdigest()[:24]
    return dict(id=key, provider=profile["provider"], model=profile["model"], agent=room["agent"],
                context_profile=room['profile'],
                memory="\n".join(filter(None, [profile["instruction"], room["memory"]])),
                source=source, target=target, room_name=room["name"], context=context,
                policy=room.get("overrides", {}).get(source, room.get("policy", "silent")))
