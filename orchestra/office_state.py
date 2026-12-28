"""P15 都市办公室空间状态、家具动作注册表、寻路与安全持久化（与画布工作流版本隔离）。"""
import copy
import heapq
import json
import math
import re
from pathlib import Path
from .board import require

ROOM_W_M = 10.0
ROOM_D_M = 8.0
ACTOR_RADIUS = 0.036         # ~0.36m 碰撞半径
WALK_SPEED = 2.1 / ROOM_W_M  # 2.1 m/s 归一化速度
SPAWN_POINT = (0.352, 0.55)
SPAWN_FACING = (0.7071, -0.7071)

ACTION_REGISTRY = {
    "monitor": {"label": "房间监控", "pose": "stand", "scope": "panel"},
    "open_workflow": {"label": "使用电脑", "pose": "computer", "scope": "window"},
    "sit_chair": {"label": "落座", "pose": "sit", "scope": "local"},
    "stand_up": {"label": "起身", "pose": "stand", "scope": "local"},
    "open_chat": {"label": "打开 main 聊天", "pose": "stand", "scope": "panel"},
    "open_tasks": {"label": "查看任务中心", "pose": "stand", "scope": "panel"},
    "open_archive": {"label": "查看历史会话", "pose": "stand", "scope": "panel"},
    "open_reader": {"label": "打开 Markdown 阅读器", "pose": "stand", "scope": "window"},
    "open_inbox": {"label": "查看收件箱", "pose": "stand", "scope": "panel"},
    "open_metrics": {"label": "查看表现评价", "pose": "stand", "scope": "panel"},
    "open_profiles": {"label": "管理模型配置", "pose": "stand", "scope": "panel"},
    "select_office": {"label": "房门选项", "pose": "stand", "scope": "panel"},
    "local_view_city": {"label": "望向城市窗景", "pose": "stand", "scope": "local"},
    "drink": {"label": "接水", "pose": "stand", "scope": "local"},
    "local_make_coffee": {"label": "制作咖啡", "pose": "stand", "scope": "local"},
}

# 10m × 8m 高层主管办公室默认布局（x ∈ [0, 1.0], y ∈ [0, 0.80]）
_ORIGINAL_OFFICE_ITEMS = [
    # 后方外墙（y=0）：整面连续落地窗景（至少三层都市楼群）
    {"id": "main_window_city", "label": "城市落地窗", "kind": "curtain_window",
     "x": 0.53, "y": 0.0, "w": 0.84, "h": 0.04, "rot": 0, "wall": "north", "collision": False,
     "interactions": [{"label": "望向城市窗景", "action": "local_view_city", "pose": "stand", "default": True}]},
    # 中后部主工位（L 形行政办公桌 + 双屏显示器 + 键鼠 + 主机 + 电话 + 收件托盘 + 工学办公椅）
    {"id": "main_workstation", "label": "主管办公桌", "kind": "workstation",
     "x": 0.44, "y": 0.165, "w": 0.28, "h": 0.11, "rot": 0, "wall": "", "collision": True,
     "seat": "main_chair", "work": True,
     "interactions": [
         {"label": "使用电脑", "action": "open_workflow", "pose": "computer", "default": True},
         {"label": "房间监控", "action": "monitor", "pose": "stand", "default": False},
         {"label": "管理配置", "action": "open_profiles", "pose": "computer"},
     ]},
    {"id": "main_desk_wing", "label": "工位副台", "kind": "desk_wing",
     "x": 0.255, "y": 0.205, "w": 0.09, "h": 0.17, "rot": 0, "wall": "", "collision": True,
     "interactions": [
         {"label": "使用电脑", "action": "open_workflow", "pose": "computer", "default": True},
     ]},
    {"id": "main_phone", "label": "办公电话", "kind": "office_phone",
     "x": 0.33, "y": 0.16, "w": 0.055, "h": 0.055, "rot": 0, "wall": "", "collision": False,
     "interactions": [{"label": "打开 main 聊天", "action": "open_chat", "pose": "stand", "default": True}]},
    {"id": "main_inbox_tray", "label": "收件托盘", "kind": "inbox_tray",
     "x": 0.55, "y": 0.16, "w": 0.06, "h": 0.055, "rot": 0, "wall": "", "collision": False,
     "interactions": [{"label": "查看收件箱", "action": "open_inbox", "pose": "stand", "default": True}]},
    {"id": "main_chair", "label": "办公椅", "kind": "office_chair",
     "x": 0.44, "y": 0.272, "w": 0.075, "h": 0.075, "rot": 180, "wall": "", "collision": True,
     "poses": ["sit"], "surface": 0.46, "height": 1.18,
     "interactions": [
         {"label": "落座", "action": "sit_chair", "pose": "sit", "default": True},
         {"label": "使用电脑", "action": "open_workflow", "pose": "computer"},
     ]},
    # 侧墙资料区（West 墙：服务器机柜、一体打印机、资料文件柜、开放文件架）
    {"id": "main_server_rack", "label": "服务器机柜", "kind": "server_rack",
     "x": 0.058, "y": 0.11, "w": 0.085, "h": 0.11, "rot": 270, "wall": "west", "collision": True,
     "interactions": [{"label": "管理模型配置", "action": "open_profiles", "pose": "stand", "default": True}]},
    {"id": "main_printer", "label": "一体打印机", "kind": "printer",
     "x": 0.058, "y": 0.25, "w": 0.085, "h": 0.10, "rot": 270, "wall": "west", "collision": True,
     "interactions": []},
    {"id": "main_file_cabinet", "label": "资料文件柜", "kind": "file_cabinet",
     "x": 0.055, "y": 0.39, "w": 0.08, "h": 0.12, "rot": 270, "wall": "west", "collision": True,
     "interactions": [{"label": "查看历史会话", "action": "open_archive", "pose": "stand", "default": True}]},
    {"id": "main_bookshelf", "label": "开放文件架", "kind": "shelf_rack",
     "x": 0.055, "y": 0.54, "w": 0.08, "h": 0.12, "rot": 270, "wall": "west", "collision": True,
     "interactions": [{"label": "打开 Markdown 阅读器", "action": "open_reader", "pose": "stand", "default": True}]},
    # 前侧入口（West 偏南玻璃门 + 门牌）
    {"id": "main_door", "label": "玻璃入口门", "kind": "glass_door",
     "x": 0.0, "y": 0.69, "w": 0.04, "h": 0.13, "rot": 270, "wall": "west", "collision": False,
     "interactions": [{"label": "房门选项", "action": "select_office", "pose": "stand", "default": True}]},
    # 临窗局部会客区（右上角落局部）
    {"id": "main_sofa", "label": "会客双人沙发", "kind": "office_sofa",
     "x": 0.84, "y": 0.13, "w": 0.20, "h": 0.095, "rot": 0, "wall": "", "collision": True,
     "poses": ["sit"], "surface": 0.44, "height": 0.82,
     "interactions": [{"label": "会客区就座", "action": "sit_chair", "pose": "sit", "default": True}]},
    {"id": "main_glass_table", "label": "玻璃茶几", "kind": "glass_table",
     "x": 0.84, "y": 0.255, "w": 0.12, "h": 0.075, "rot": 0, "wall": "", "collision": True,
     "interactions": []},
    {"id": "main_lounge_chair", "label": "接待单椅", "kind": "lounge_chair",
     "x": 0.70, "y": 0.245, "w": 0.075, "h": 0.075, "rot": 270, "wall": "", "collision": True,
     "poses": ["sit"], "surface": 0.44, "height": 0.82,
     "interactions": [{"label": "接待椅就座", "action": "sit_chair", "pose": "sit", "default": True}]},
    {"id": "main_floor_lamp", "label": "金属落地灯", "kind": "floor_lamp",
     "x": 0.96, "y": 0.21, "w": 0.045, "h": 0.045, "rot": 0, "wall": "", "collision": True,
     "interactions": []},
    # 另一侧协作区（电子白板、投影屏、会议桌、会议椅 + 前侧咖啡吧台）
    {"id": "main_whiteboard", "label": "电子白板", "kind": "e_whiteboard",
     "x": 0.935, "y": 0.44, "w": 0.045, "h": 0.17, "rot": 90, "wall": "", "collision": True,
     "interactions": [{"label": "查看任务进度", "action": "open_tasks", "pose": "stand", "default": True}]},
    {"id": "main_proj_screen", "label": "投影屏", "kind": "proj_screen",
     "x": 0.935, "y": 0.62, "w": 0.045, "h": 0.14, "rot": 90, "wall": "", "collision": True,
     "interactions": [{"label": "查看表现评价", "action": "open_metrics", "pose": "stand", "default": True}]},
    {"id": "main_meeting_table", "label": "协作会议桌", "kind": "meeting_table",
     "x": 0.76, "y": 0.50, "w": 0.16, "h": 0.11, "rot": 0, "wall": "", "collision": True,
     "interactions": [{"label": "发起临时会议", "action": "open_meetings", "pose": "stand", "default": True}]},
    {"id": "main_meeting_chair_w", "label": "会议椅", "kind": "meeting_chair",
     "x": 0.62, "y": 0.50, "w": 0.068, "h": 0.068, "rot": 270, "wall": "", "collision": True,
     "poses": ["sit"], "surface": 0.45, "height": 0.86,
     "interactions": [{"label": "就座开会", "action": "sit_chair", "pose": "sit", "default": True}]},
    {"id": "main_coffee_bar", "label": "咖啡水吧", "kind": "coffee_bar",
     "x": 0.80, "y": 0.74, "w": 0.15, "h": 0.08, "rot": 180, "wall": "south", "collision": True,
     "interactions": [{"label": "制作咖啡", "action": "local_make_coffee", "pose": "stand", "default": True}]},
]


# 合并会议和任务入口，保留旧布局用于识别未改动的存档。
_RETIRED = {"main_printer", "main_lounge_chair", "main_proj_screen",
            "main_meeting_table", "main_meeting_chair_w"}
_V2_ITEMS = [copy.deepcopy(it) for it in _ORIGINAL_OFFICE_ITEMS if it["id"] not in _RETIRED]
for _item in _V2_ITEMS:
    if _item["id"] == "main_whiteboard":
        _item.update(label="协作屏", x=0.935, y=0.53, interactions=[
            dict(label="任务中心", action="open_tasks", pose="stand", default=True),
            dict(label="临时会议", action="open_meetings", pose="stand"),
            dict(label="表现评价", action="open_metrics", pose="stand"),
        ])
    elif _item["id"] == "main_file_cabinet":
        _item.update(y=0.29)
    elif _item["id"] == "main_bookshelf":
        _item.update(y=0.455)
# L 形桌沿后缘齐平，电话单放在副台前端。主通道从门口贯穿到会客区，
# 协作屏与茶几在等距投影的横轴 (x-y) 上也留出间隙。
_PLACEMENT = {
    "main_workstation": dict(x=0.432, y=0.185, w=0.292),
    "main_desk_wing": dict(x=0.241, y=0.225, h=0.19),
    "main_chair": dict(x=0.432, y=0.289),
    "main_phone": dict(x=0.241, y=0.284),
    "main_inbox_tray": dict(x=0.544, y=0.20),
    "main_server_rack": dict(x=0.055, y=0.102, w=0.08),
    "main_file_cabinet": dict(y=0.272, h=0.14),
    "main_bookshelf": dict(y=0.462, h=0.15),
    "main_sofa": dict(x=0.81, y=0.115),
    "main_glass_table": dict(x=0.81, y=0.282, w=0.14),
    "main_floor_lamp": dict(x=0.954, y=0.097),
    "main_whiteboard": dict(x=0.908, y=0.59),
    "main_coffee_bar": dict(x=0.64, y=0.705, w=0.18),
}
DEFAULT_MAIN_OFFICE_ITEMS = copy.deepcopy(_V2_ITEMS)
for _item in DEFAULT_MAIN_OFFICE_ITEMS:
    _item.update(_PLACEMENT.get(_item["id"], {}))
    _item["interactions"] = [a for a in _item["interactions"] if a["action"] in ACTION_REGISTRY]
del _item


def default_layout():
    return {
        "version": 3,
        "preset": "urban_main",
        "main_light": True,
        "room_w_m": ROOM_W_M,
        "room_d_m": ROOM_D_M,
        "items": copy.deepcopy(DEFAULT_MAIN_OFFICE_ITEMS),
    }


def default_state():
    from .office_spaces import initial
    spaces = initial()
    return {
        "version": 2, "current": "director", "edit_revision": 0,
        "spaces": spaces, "layout": spaces["director"]["layout"],
        "assignments": {}, "visits": {},
        "prefs": {
            "perspective": "iso",   # "iso" | "plan"
            "light": "auto",        # "auto" | "day" | "dawn" | "dusk" | "night"
        },
        "actor": {
            "xy": list(SPAWN_POINT),
            "facing": list(SPAWN_FACING),
            "posture": "stand",
            "seat_id": "",
            "pose_mode": "idle",    # "idle" | "computer" | "standby" | "sit"
        },
    }


def extent(layout):
    """保持 1 单位为 10 米；扩大房间不放大家具与人物。"""
    return layout.get('room_w_m', ROOM_W_M)/10, layout.get('room_d_m', ROOM_D_M)/10


def item_bounds(it, layout=None):
    hw = float(it.get("w", 0.1)) * 0.5
    hh = float(it.get("h", 0.1)) * 0.5
    cx = float(it.get("x", 0.5))
    cy = float(it.get("y", 0.4))
    width, depth = extent(layout) if layout else (math.inf, math.inf)
    return (max(0.0, cx - hw), min(width, cx + hw), max(0.0, cy - hh), min(depth, cy + hh))


def item_facing(it):
    wall = str(it.get("wall") or "")
    if wall == "north":
        return (0.0, 1.0)
    if wall == "south":
        return (0.0, -1.0)
    if wall == "west":
        return (1.0, 0.0)
    if wall == "east":
        return (-1.0, 0.0)
    rot = int(it.get("rot") or 0) % 360
    if rot == 90:
        return (-1.0, 0.0)
    if rot == 180:
        return (0.0, -1.0)
    if rot == 270:
        return (1.0, 0.0)
    return (0.0, 1.0)


def walkable(layout, x, y, *, ignore_id=""):
    r = ACTOR_RADIUS
    if layout.get("occupied") and any(math.dist((x,y),p) < 2*r for p in layout["occupied"]):
        return False
    width, depth = extent(layout)
    if not (r <= x <= width - r and r <= y <= depth - r):
        return False
    if '_cells' in layout:
        for l,right,t,b in layout['_cells'].get((int(x*10),int(y*10)), ()):
            if math.hypot(max(l-x,0,x-right), max(t-y,0,y-b)) < r-1e-6:
                return False
        return True
    for it in layout.get("items", []):
        if not it.get("collision", True) or it.get("id") == ignore_id:
            continue
        l, right, t, b = item_bounds(it)
        if math.hypot(max(l - x, 0.0, x - right), max(t - y, 0.0, y - b)) < r - 1e-6:
            return False
    return True


def approaches(layout, item):
    """生成家具四向可达交互点，优先正面。"""
    l, r, t, b = item_bounds(item, layout)
    cx, cy = (l + r) * 0.5, (t + b) * 0.5
    hw, hh = (r - l) * 0.5, (b - t) * 0.5
    fx, fy = item_facing(item)
    gap = ACTOR_RADIUS + 0.018
    candidates = []
    for ux, uy in ((fx, fy), (fy, -fx), (-fy, fx), (-fx, -fy)):
        for offset in (0.0, 0.28, -0.28, 0.52, -0.52):
            px = cx + ux * (hw + gap) + uy * offset * hw
            py = cy + uy * (hh + gap) - ux * offset * hh
            if walkable(layout, px, py):
                candidates.append((px, py))
    # 墙边非碰撞家具（如电子白板、落地窗、玻璃门）允许站在近前地带上
    if not item.get("collision", True):
        for extra in (0.05, 0.09, 0.14):
            px = cx + fx * (hw + extra)
            py = cy + fy * (hh + extra)
            if walkable(layout, px, py):
                candidates.append((px, py))
    if not candidates or item.get("kind") in ("glass_door", "curtain_window"):
        # 沿用 OIT 小屋的窄通道、侧向及前角接近点，并用办公室实际纵深复核。
        from comm.room_navigation import approaches as house_approaches
        kind = {"glass_door": "door", "curtain_window": "window", "workstation": "desk"}.get(item["kind"], item["kind"])
        for p in house_approaches(dict(kind=kind, bounds=(l,r,t,b), facing=(fx,fy))):
            if walkable(layout, *p) and p not in candidates:
                candidates.append(p)
    return candidates


def route(layout, start, goal):
    """8 邻接 A* 寻路 + 视距抽稀，斜穿不挤撞障碍角。"""
    # 仅为本次搜索建立 1 米网格，避免大房间每个采样点扫描全部家具。
    cells = {}
    for item in layout['items']:
        if not item.get('collision',True):
            continue
        bounds = item_bounds(item)
        l,r,t,b = bounds
        for x in range(int((l-ACTOR_RADIUS)*10),int((r+ACTOR_RADIUS)*10)+1):
            for y in range(int((t-ACTOR_RADIUS)*10),int((b+ACTOR_RADIUS)*10)+1):
                cells.setdefault((x,y),[]).append(bounds)
    layout = dict(layout,_cells=cells)
    sx, sy = float(start[0]), float(start[1])
    gx, gy = float(goal[0]), float(goal[1])
    if not walkable(layout, gx, gy):
        return []

    def clear_seg(a, b):
        dist = math.hypot(b[0] - a[0], b[1] - a[1])
        steps = max(1, math.ceil(dist / 0.012))
        return all(walkable(layout, a[0] + (b[0] - a[0]) * i / steps, a[1] + (b[1] - a[1]) * i / steps)
                   for i in range(1, steps + 1))

    if clear_seg((sx, sy), (gx, gy)):
        return [(gx, gy)]

    scale = 40
    def to_xy(node):
        return (node[0] / scale, node[1] / scale)

    costs, parents, heap = {}, {}, []
    ix, iy = round(sx * scale), round(sy * scale)
    for dx in range(-1, 2):
        for dy in range(-1, 2):
            cell = (ix + dx, iy + dy)
            pt = to_xy(cell)
            if walkable(layout, *pt) and clear_seg((sx, sy), pt):
                c = math.dist((sx, sy), pt)
                costs[cell] = c
                parents[cell] = None
                heapq.heappush(heap, (c + math.dist(pt, (gx, gy)), c, cell))

    while heap:
        _, cost, node = heapq.heappop(heap)
        if cost != costs.get(node):
            continue
        here = to_xy(node)
        if math.dist(here, (gx, gy)) <= 2.2 / scale and clear_seg(here, (gx, gy)):
            raw = [(gx, gy)]
            cur = node
            while cur is not None:
                raw.append(to_xy(cur))
                cur = parents[cur]
            raw.reverse()
            # 抽稀折线拐点
            out, anchor = [], (sx, sy)
            idx = 0
            while idx < len(raw):
                far = idx
                for j in range(len(raw) - 1, idx - 1, -1):
                    if clear_seg(anchor, raw[j]):
                        far = j
                        break
                anchor = raw[far]
                out.append(anchor)
                idx = far + 1
            return out
        nx, ny = node
        for dx, dy in ((0, 1), (0, -1), (1, 0), (-1, 0), (1, 1), (-1, -1), (1, -1), (-1, 1)):
            nxt = (nx + dx, ny + dy)
            pt = to_xy(nxt)
            if not walkable(layout, *pt):
                continue
            if dx and dy and not (walkable(layout, *to_xy((nx + dx, ny))) and walkable(layout, *to_xy((nx, ny + dy)))):
                continue
            nc = cost + math.hypot(dx, dy) / scale
            if nc < costs.get(nxt, math.inf) and clear_seg(here, pt):
                costs[nxt] = nc
                parents[nxt] = node
                heapq.heappush(heap, (nc + math.dist(pt, (gx, gy)), nc, nxt))
    return []


def _state_path(folder):
    return Path(folder) / "canvas" / "office_state.json"


def _clean_layout(layout, fallback):
    from .office_spaces import setup
    if isinstance(layout, dict) and isinstance(layout.get("items"), list) and layout["items"]:
        valid_items = []
        seen_ids = set()
        for it in layout["items"]:
            if not isinstance(it, dict) or not it.get("id") or it["id"] in seen_ids:
                continue
            # 校验所有绑定动作均来自受控注册表
            acts = []
            for act in it.get("interactions") or []:
                if isinstance(act, dict) and act.get("action") in ACTION_REGISTRY:
                    acts.append(dict(label=str(act.get("label") or ACTION_REGISTRY[act["action"]]["label"])[:40],
                                     action=act["action"], pose=str(act.get("pose") or "stand"),
                                     default=bool(act.get("default"))))
            clean = dict(it, interactions=acts)
            valid_items.append(setup(clean))
            seen_ids.add(clean["id"])
        # 保存时动作已补全 default=False，不能以原始字典直接比较旧版默认布局。
        original = False
        if layout.get("preset") == "urban_main" and layout.get("version", 1) in (1, 2):
            for template in (_ORIGINAL_OFFICE_ITEMS, _V2_ITEMS):
                normalized = [dict(it, interactions=[{"default": False, **a} for a in it["interactions"]])
                              for it in template]
                if layout["items"] in (template, normalized):
                    original = True
                    break
        if valid_items and not original:
            return dict(
                version=3,
                preset=str(layout.get("preset") or "urban_main"),
                main_light=layout.get("main_light") is not False,
                room_w_m=float(layout.get("room_w_m") or ROOM_W_M),
                room_d_m=float(layout.get("room_d_m") or ROOM_D_M),
                items=valid_items, **{k: layout[k] for k in ("floor", "tint")
                                      if re.fullmatch(r"#[a-fA-F0-9]{6}", str(layout.get(k)))},
            )
    return fallback


def _sanitize_state(raw):
    from .office_spaces import restore
    base = default_state()
    if not isinstance(raw, dict):
        return base
    restore(base, raw)
    prefs = raw.get("prefs")
    if isinstance(prefs, dict):
        if prefs.get("perspective") in ("iso", "plan"):
            base["prefs"]["perspective"] = prefs["perspective"]
        if prefs.get("light") in ("auto", "day", "dawn", "dusk", "night"):
            base["prefs"]["light"] = prefs["light"]
    actor = raw.get("actor")
    if isinstance(actor, dict):
        items_by_id = {it["id"]: it for it in base["layout"]["items"]}
        seat_id = str(actor.get("seat_id") or "")
        posture = str(actor.get("posture") or "stand")
        xy = actor.get("xy")
        if posture == "sit" and seat_id in items_by_id and items_by_id[seat_id].get("poses"):
            seat = items_by_id[seat_id]
            fx, fy = item_facing(seat)
            base["actor"] = {
                "xy": [float(seat["x"]), float(seat["y"])],
                "facing": [fx, fy],
                "posture": "sit",
                "seat_id": seat_id,
                "pose_mode": str(actor.get("pose_mode") or "sit"),
            }
        elif isinstance(xy, (list, tuple)) and len(xy) == 2 and all(isinstance(v, (int, float)) for v in xy) and walkable(base["layout"], xy[0], xy[1]):
            facing = actor.get("facing")
            if not (isinstance(facing, (list, tuple)) and len(facing) == 2 and all(isinstance(v, (int, float)) for v in facing) and math.hypot(*facing) > 0.1):
                facing = list(SPAWN_FACING)
            base["actor"] = {
                "xy": [round(float(xy[0]), 4), round(float(xy[1]), 4)],
                "facing": [float(facing[0]), float(facing[1])],
                "posture": "stand",
                "seat_id": "",
                "pose_mode": "idle",
            }
    return base


def load(folder):
    """安全读取画布独立办公室空间状态；旧版缺失或损坏时自动回退有效出生点。"""
    p = _state_path(folder)
    if not p.exists():
        return default_state()
    try:
        raw = json.loads(p.read_text("utf-8"))
        return _sanitize_state(raw)
    except Exception:
        return default_state()


def save(folder, state):
    clean = _sanitize_state(state)
    p = _state_path(folder)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".new")
    tmp.write_text(json.dumps({k:v for k,v in clean.items() if k != "layout"}, ensure_ascii=False), "utf-8")
    tmp.replace(p)
    return clean


def update_actor(folder, patch):
    cur = load(folder)
    actor = dict(cur["actor"])
    if "xy" in patch:
        xy = patch["xy"]
        require(isinstance(xy, (list, tuple)) and len(xy) == 2, "无效坐标")
        if patch.get("posture", actor["posture"]) != "sit":
            require(walkable(cur["layout"], float(xy[0]), float(xy[1])), "目标位置不可通行")
        actor["xy"] = [round(float(xy[0]), 4), round(float(xy[1]), 4)]
    if "facing" in patch:
        f = patch["facing"]
        require(isinstance(f, (list, tuple)) and len(f) == 2 and math.hypot(f[0], f[1]) > 0.05, "无效朝向")
        actor["facing"] = [float(f[0]), float(f[1])]
    if "posture" in patch:
        require(patch["posture"] in ("stand", "sit"), "无效姿态")
        actor["posture"] = patch["posture"]
    if "seat_id" in patch:
        actor["seat_id"] = str(patch["seat_id"] or "")
    if "pose_mode" in patch:
        require(patch["pose_mode"] in ("idle", "sit", "computer", "standby"), "无效动作模式")
        actor["pose_mode"] = patch["pose_mode"]
    cur["actor"] = actor
    return save(folder, cur)


def update_prefs(folder, patch):
    cur = load(folder)
    if "perspective" in patch:
        require(patch["perspective"] in ("iso", "plan"), "无效视角")
        cur["prefs"]["perspective"] = patch["perspective"]
    if "light" in patch:
        require(patch["light"] in ("auto", "day", "dawn", "dusk", "night"), "无效光照模式")
        cur["prefs"]["light"] = patch["light"]
    return save(folder, cur)


def reset_default(folder):
    cur = load(folder)
    from .office_spaces import new_layout
    key = cur["current"]
    layout = cur["layout"]
    if layout["preset"] == 'shared' and (layout['room_w_m'] < 16 or layout['room_d_m'] < 12):
        cur['spaces'][key]['layout'] = new_layout('shared')
    else:
        cur["spaces"][key]["layout"] = new_layout(layout["preset"], layout["room_w_m"], layout["room_d_m"])
    cur["actor"] = {}
    cur["edit_revision"] += 1
    return save(folder, cur)
