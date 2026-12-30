"""连线上的有向授权。未配置的边沿用旧权限，配置后按双向白名单解释。"""
from graphlib import CycleError, TopologicalSorter

ACTIONS = ("send", "delegate", "notice", "review", "supervise")
INBOX = ("send", "notice")


def validate(graph):
    """每个方向至多一条记录；禁止悬空授权和直接或间接的管理循环。"""
    rows = graph.get("relations", [])
    if not isinstance(rows, list) or len(rows) > 2 * len(graph["edges"]):
        raise ValueError("连线权限列表无效")
    edges = {frozenset(e) for e in graph["edges"]}
    seen = set()
    managers = TopologicalSorter()
    for room in graph.get('rooms', ()):
        parent = room.get('parent_id') or room.get('parent_room')
        if parent:
            if room['id'] == 'main' or frozenset((room['id'], parent)) not in edges:
                raise ValueError('直属上级必须直接连接到该员工')
            managers.add(room['id'], parent)
    for row in rows:
        if not isinstance(row, dict) or row.keys() != {"source", "target", "actions"}:
            raise ValueError("连线权限格式无效")
        source, target, actions = row["source"], row["target"], row["actions"]
        if (not isinstance(source, str) or not isinstance(target, str) or source == target
                or frozenset((source, target)) not in edges or (source, target) in seen):
            raise ValueError("连线权限重复或未直接连接")
        seen.add((source, target))
        if (not isinstance(actions, list) or len(actions) > len(ACTIONS)
                or any(action not in ACTIONS for action in actions) or len(set(actions)) != len(actions)):
            raise ValueError("连线动作重复或无效")
        if target == "main" and any(action not in INBOX for action in actions):
            raise ValueError("main 收件箱只接收普通消息和通知")
        if "supervise" in actions:
            managers.add(target, source)
    try:
        managers.prepare()
    except CycleError:
        raise ValueError("监督管理关系不能形成循环") from None


def copy_links(graph, original_id, new_id):
    """复制员工的连线已建立后调用。保留方向和限制，管理权必须重新授权。"""
    neighbors = {b if a == new_id else a for a, b in graph["edges"] if new_id in (a, b)}
    for row in list(graph.get("relations", [])):
        source, target = row["source"], row["target"]
        if source == original_id and target in neighbors:
            source = new_id
        elif target == original_id and source in neighbors:
            target = new_id
        else:
            continue
        actions = [key for key in row["actions"] if key != "supervise"]
        graph["relations"].append(dict(source=source, target=target, actions=actions))


def allowed(graph, source, target, action):
    """查询已校验画布。review 表示源员工请求目标审核，不授予监督管理权。"""
    if action not in ACTIONS or source == target:
        return False
    rooms = {r["id"]: r for r in graph["rooms"]}
    if source not in rooms or target not in rooms or not any(source in e and target in e for e in graph["edges"]):
        return False
    if source == "main" and action != "supervise":
        return True
    if target == "main" and action not in INBOX:
        return False
    if target != "main" and not rooms[target].get("accept", True):
        return False
    if action == "delegate" and not rooms[source].get("delegate", False):
        return False
    # 整条边采用白名单，单向配置不会让反向意外回落到旧权限。
    configured = False
    for row in graph.get("relations", []):
        if row["source"] == source and row["target"] == target:
            return action in row["actions"]
        if row["source"] == target and row["target"] == source:
            configured = True
    return not configured and action in ("send", "delegate", "notice")
