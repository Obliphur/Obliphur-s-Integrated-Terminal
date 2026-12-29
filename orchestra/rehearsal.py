"""排练楼办公室后端：横版剖面双轨楼层/房间管理、分件外观持久化、实时状态聚合与占位。

与工作流画布节点坐标、组织上下级和通信权限完全隔离；默认仅含 1 层 1 间「主管办公室」。
"""
import copy
import json
import re
import secrets
import time
from pathlib import Path

from . import board, metrics, tasks
from .board import require

FILE_NAME = "rehearsal_building.json"
MAX_FLOORS = 12
MAX_ROOMS = 32
MAX_ITEMS_PER_ROOM = 24
MIN_SLOTS = 6
MAX_SLOTS = 16
HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
ID_RE = re.compile(r"^[a-zA-Z0-9_-]{1,48}$")
LIGHTINGS = ("warm", "cool", "dim")

# 统一横版双轨家具目录：lane 为 "main"（主活动轨）或 "back"（后墙装饰轨）。
CATALOG = {
    "workstation": {
        "label": "电脑工位", "lane": "main", "span": 2, "work": True,
        "actions": ["坐下", "打字", "操作终端"],
    },
    "exec_desk": {
        "label": "主管办公桌", "lane": "main", "span": 2, "work": True,
        "actions": ["坐下", "审阅", "派发"],
    },
    "meeting_table": {
        "label": "会议桌", "lane": "main", "span": 3, "work": False,
        "actions": ["讨论", "汇报"],
    },
    "sofa": {
        "label": "双人沙发", "lane": "main", "span": 2, "work": False,
        "actions": ["坐下", "小憩", "交流"],
    },
    "coffee_bar": {
        "label": "咖啡吧台", "lane": "main", "span": 2, "work": False,
        "actions": ["接咖啡", "喝咖啡"],
    },
    "water_cooler": {
        "label": "饮水机", "lane": "main", "span": 1, "work": False,
        "actions": ["接水"],
    },
    "plant": {
        "label": "绿植盆栽", "lane": "main", "span": 1, "work": False,
        "actions": ["照料"],
    },
    "floor_lamp": {
        "label": "落地灯", "lane": "main", "span": 1, "work": False,
        "actions": [],
    },
    "window": {
        "label": "落地窗", "lane": "back", "span": 3, "work": False,
        "actions": ["看窗景"],
    },
    "whiteboard": {
        "label": "协作白板", "lane": "back", "span": 2, "work": False,
        "actions": ["书写", "讲解", "整理思路"],
    },
    "bookshelf": {
        "label": "书架资料架", "lane": "back", "span": 2, "work": False,
        "actions": ["查阅资料"],
    },
    "file_cabinet": {
        "label": "文件柜", "lane": "back", "span": 1, "work": False,
        "actions": ["取资料", "归档"],
    },
    "server_rack": {
        "label": "服务器机柜", "lane": "back", "span": 1, "work": False,
        "actions": ["巡检"],
    },
    "art_frame": {
        "label": "装饰挂画", "lane": "back", "span": 1, "work": False,
        "actions": [],
    },
}

LEISURE_KINDS = ("sofa", "coffee_bar", "bookshelf", "whiteboard", "water_cooler", "window", "plant")

APPEARANCE_OPTIONS = {
    "hair_style": ["short", "bob", "long", "ponytail", "curly"],
    "hair_color": ["#2b303a", "#4a3728", "#6d4c41", "#3a4f7a", "#8d5b4c", "#c9ccd6", "#7a5195", "#2e4038"],
    "skin_tone": ["#f5dcc4", "#efd0b1", "#e5be9b", "#d3a683"],
    "top_style": ["shirt", "hoodie", "blazer", "sweater", "vest"],
    "top_color": ["#4a6b8a", "#3d7a68", "#7c6ae6", "#a85c6b", "#b5893d", "#4f5d6b", "#d9dee8", "#2d3b4e"],
    "bottom_color": ["#28303d", "#363b47", "#48423d", "#2e3d4f", "#3d3345"],
    "accessory": ["none", "round_glasses", "square_glasses", "headphones", "star_clip", "badge"],
    "eye_style": ["bright", "focused", "gentle"],
}

DEFAULT_ACCENTS = ("#7c6ae6", "#4a9eff", "#38b28c", "#d99b38", "#d46a84", "#6b8299")

WORK_STATE_LABELS = {
    "idle": "空闲",
    "thinking": "思考中",
    "working": "执行中",
    "tool": "调用工具",
    "waiting_sub": "等待交付",
    "review": "审阅中",
    "dispatching": "安排分工",
    "done": "已完成",
    "error": "出现异常",
}

ATTENTION_LABELS = {
    "approval": "待审批",
    "reply": "待回复",
    "error": "异常",
    "cooldown": "冷却重试",
}


def _make_item(kind, slot, *, item_id=None, flip=False, label=None, work=None):
    spec = CATALOG[kind]
    return {
        "id": item_id or ("i_" + secrets.token_hex(4)),
        "kind": kind,
        "label": str(label or spec["label"])[:24],
        "lane": spec["lane"],
        "slot": int(slot),
        "span": int(spec["span"]),
        "flip": bool(flip),
        "work": spec["work"] if work is None else bool(work),
    }


def _template_room(template, room_id, name, slots=None, accent=None, locked=False):
    tpl = template if template in ("empty", "office", "meeting", "lounge") else "empty"
    if tpl == "office":
        w = max(8, min(MAX_SLOTS, int(slots or 10)))
        items = [
            _make_item("whiteboard", 1, item_id="i_wb_" + secrets.token_hex(2)),
            _make_item("file_cabinet", 0, item_id="i_fc_" + secrets.token_hex(2)),
            _make_item("workstation", 1, item_id="i_ws1_" + secrets.token_hex(2)),
            _make_item("workstation", 4, item_id="i_ws2_" + secrets.token_hex(2)),
        ]
        if w >= 10:
            items.append(_make_item("workstation", 7, item_id="i_ws3_" + secrets.token_hex(2)))
        if w >= 8:
            items.append(_make_item("plant", w - 1, item_id="i_pl_" + secrets.token_hex(2)))
        style = {"wall": "#222936", "floor": "#3e3732", "accent": accent or "#4a9eff", "lighting": "cool"}
    elif tpl == "meeting":
        w = max(7, min(MAX_SLOTS, int(slots or 8)))
        items = [
            _make_item("window", max(1, (w - 3) // 2)),
            _make_item("whiteboard", max(0, w - 2)),
            _make_item("meeting_table", max(1, (w - 3) // 2)),
            _make_item("plant", 0),
        ]
        style = {"wall": "#242b38", "floor": "#443c35", "accent": accent or "#38b28c", "lighting": "warm"}
    elif tpl == "lounge":
        w = max(7, min(MAX_SLOTS, int(slots or 8)))
        items = [
            _make_item("bookshelf", 0),
            _make_item("art_frame", w - 2),
            _make_item("sofa", 1),
            _make_item("coffee_bar", max(3, w - 3)),
            _make_item("floor_lamp", w - 1),
        ]
        style = {"wall": "#2b2733", "floor": "#4c3f34", "accent": accent or "#d99b38", "lighting": "warm"}
    else:
        w = max(MIN_SLOTS, min(MAX_SLOTS, int(slots or 8)))
        items = []
        style = {"wall": "#222834", "floor": "#3f3834", "accent": accent or "#6b8299", "lighting": "warm"}
    return {
        "id": room_id,
        "name": name,
        "locked": bool(locked),
        "slots": w,
        "style": style,
        "items": items,
    }


ROOM_TEMPLATES = {
    "empty": {"label": "空房间", "default_slots": 8},
    "office": {"label": "办公部门", "default_slots": 10},
    "meeting": {"label": "会议室", "default_slots": 8},
    "lounge": {"label": "休息室", "default_slots": 8},
}


def default_building():
    """默认仅 1 层 1 间「主管办公室」，无自动建房、无自动排人。"""
    director = {
        "id": "director",
        "name": "主管办公室",
        "locked": True,
        "slots": 8,
        "style": {
            "wall": "#232b38",
            "floor": "#463c34",
            "accent": "#7c6ae6",
            "lighting": "warm",
        },
        "items": [
            _make_item("file_cabinet", 0, item_id="dir_cabinet"),
            _make_item("whiteboard", 5, item_id="dir_board"),
            _make_item("exec_desk", 2, item_id="dir_desk"),
            _make_item("plant", 7, item_id="dir_plant"),
        ],
    }
    return {
        "version": 1,
        "edit_revision": 0,
        "floors": [{"id": "f1", "label": "1F", "rooms": [director]}],
        "assignments": {},
        "appearances": {},
    }


def _path(folder):
    return Path(folder) / "canvas" / FILE_NAME


def _clean_style(raw, fallback=None):
    base = dict(fallback or {"wall": "#232b38", "floor": "#463c34", "accent": "#7c6ae6", "lighting": "warm"})
    if not isinstance(raw, dict):
        return base
    for key in ("wall", "floor", "accent"):
        val = raw.get(key)
        if isinstance(val, str) and HEX_COLOR_RE.fullmatch(val.strip()):
            base[key] = val.strip().lower()
    lighting = raw.get("lighting")
    if lighting in LIGHTINGS:
        base["lighting"] = lighting
    return base


def _clean_item(raw, slots):
    if not isinstance(raw, dict):
        return None
    kind = raw.get("kind")
    if kind not in CATALOG:
        return None
    spec = CATALOG[kind]
    span = spec["span"]
    try:
        slot = int(raw.get("slot", 0))
    except (TypeError, ValueError):
        return None
    if slot < 0 or slot + span > slots:
        return None
    iid = str(raw.get("id") or ("i_" + secrets.token_hex(4)))
    if not ID_RE.fullmatch(iid):
        iid = "i_" + secrets.token_hex(4)
    return {
        "id": iid,
        "kind": kind,
        "label": str(raw.get("label") or spec["label"]).strip()[:24] or spec["label"],
        "lane": spec["lane"],
        "slot": slot,
        "span": span,
        "flip": bool(raw.get("flip", False)),
        "work": bool(raw.get("work", spec["work"])),
    }


def lane_overlap(items, lane, slot, span, *, exclude_id=None):
    start, end = slot, slot + span
    for it in items:
        if it["lane"] != lane or (exclude_id and it["id"] == exclude_id):
            continue
        if max(start, it["slot"]) < min(end, it["slot"] + it["span"]):
            return it
    return None


def find_free_slot(items, lane, span, slots, prefer=0, *, exclude_id=None):
    if 0 <= prefer <= slots - span and not lane_overlap(items, lane, prefer, span, exclude_id=exclude_id):
        return prefer
    candidates = [s for s in range(0, slots - span + 1) if not lane_overlap(items, lane, s, span, exclude_id=exclude_id)]
    if not candidates:
        return None
    return min(candidates, key=lambda s: abs(s - prefer))


def check_item_fit(room, candidate, *, exclude_id=None):
    slots = room["slots"]
    span = candidate["span"]
    slot = candidate["slot"]
    require(type(slot) is int and 0 <= slot and slot + span <= slots,
            f"「{candidate['label']}」超出房间宽度（0–{slots - span}）")
    hit = lane_overlap(room["items"], candidate["lane"], slot, span, exclude_id=exclude_id)
    require(hit is None, f"与同轨家具「{hit['label']}」重叠" if hit else "")


def _clean_appearance(raw):
    if not isinstance(raw, dict):
        return None
    out = {}
    for key, allowed in APPEARANCE_OPTIONS.items():
        val = raw.get(key)
        if val in allowed:
            out[key] = val
    return out or None


def load(folder):
    path = _path(folder)
    if not path.exists():
        return default_building()
    try:
        raw = json.loads(path.read_text("utf-8"))
    except Exception:
        return default_building()
    if not isinstance(raw, dict):
        return default_building()
    floors = []
    seen_rooms = set()
    has_director = False
    for fl in raw.get("floors") or []:
        if not isinstance(fl, dict):
            continue
        fid = str(fl.get("id") or ("f_" + secrets.token_hex(3)))
        if not ID_RE.fullmatch(fid):
            fid = "f_" + secrets.token_hex(3)
        rooms = []
        for rm in fl.get("rooms") or []:
            if not isinstance(rm, dict) or len(seen_rooms) >= MAX_ROOMS:
                continue
            rid = str(rm.get("id") or ("r_" + secrets.token_hex(4)))
            if not ID_RE.fullmatch(rid) or rid in seen_rooms:
                continue
            slots = max(MIN_SLOTS, min(MAX_SLOTS, int(rm.get("slots", 8))))
            cleaned_items = []
            seen_items = set()
            for it in rm.get("items") or []:
                c = _clean_item(it, slots)
                if not c or c["id"] in seen_items:
                    continue
                if lane_overlap(cleaned_items, c["lane"], c["slot"], c["span"]) is None:
                    cleaned_items.append(c)
                    seen_items.add(c["id"])
            room = {
                "id": rid,
                "name": str(rm.get("name") or "房间").strip()[:30] or "房间",
                "locked": bool(rm.get("locked") or rid == "director"),
                "slots": slots,
                "style": _clean_style(rm.get("style")),
                "items": cleaned_items,
            }
            if rid == "director":
                has_director = True
            rooms.append(room)
            seen_rooms.add(rid)
        floors.append({
            "id": fid,
            "label": str(fl.get("label") or f"{len(floors) + 1}F").strip()[:12] or f"{len(floors) + 1}F",
            "rooms": rooms,
        })
    if not floors or not has_director:
        return default_building()
    room_map = {r["id"]: r for f in floors for r in f["rooms"]}
    assignments = {}
    for emp_id, entry in (raw.get("assignments") or {}).items():
        if not isinstance(entry, dict):
            continue
        rid = entry.get("room")
        if rid not in room_map:
            continue
        fac = str(entry.get("facility") or "")
        if fac and not any(it["id"] == fac and it.get("work") for it in room_map[rid]["items"]):
            fac = ""
        assignments[str(emp_id)] = {"room": rid, "facility": fac}
    appearances = {}
    for emp_id, ap in (raw.get("appearances") or {}).items():
        cleaned = _clean_appearance(ap)
        if cleaned:
            appearances[str(emp_id)] = cleaned
    return {
        "version": 1,
        "edit_revision": int(raw.get("edit_revision", 0)),
        "floors": floors,
        "assignments": assignments,
        "appearances": appearances,
    }


def save(folder, building):
    path = _path(folder)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".new")
    tmp.write_text(json.dumps(building, ensure_ascii=False, indent=2), "utf-8")
    tmp.replace(path)
    return building


def all_rooms(building):
    for fl in building["floors"]:
        for rm in fl["rooms"]:
            yield fl, rm


def find_room(building, room_id):
    for fl, rm in all_rooms(building):
        if rm["id"] == room_id:
            return fl, rm
    return None, None


def find_floor(building, floor_id):
    for idx, fl in enumerate(building["floors"]):
        if fl["id"] == floor_id:
            return idx, fl
    return -1, None


def _relabel_floors(building):
    """若楼层名是标准 NN F 格式，在增删时保持自下而上的整齐标高。"""
    total = len(building["floors"])
    for idx, fl in enumerate(building["floors"]):
        if re.fullmatch(r"\d+F", fl["label"]):
            fl["label"] = f"{total - idx}F"


def _room_name_exists(building, name, *, exclude_id=None):
    return any(rm["name"] == name and rm["id"] != exclude_id for _, rm in all_rooms(building))


def _bound_employees(building, room_id, facility_id=None):
    out = []
    for emp_id, a in building["assignments"].items():
        if a["room"] == room_id and (facility_id is None or a.get("facility") == facility_id):
            out.append(emp_id)
    return out


def apply_edit(folder, req, valid_emp_ids):
    """校验乐观锁并执行排练楼编辑操作，原子写盘。"""
    building = load(folder)
    rev = req.get("edit_revision")
    require(type(rev) is int and rev == building["edit_revision"], "排练楼布局已更新，请刷新后重试")
    action = req.get("action")
    # 清理已不存在员工的历史入驻绑定
    valid = set(valid_emp_ids)
    building["assignments"] = {k: v for k, v in building["assignments"].items() if k in valid}

    if action == "add_floor":
        require(len(building["floors"]) < MAX_FLOORS, f"楼层最多 {MAX_FLOORS} 层")
        pos = req.get("position", "top")
        require(pos in ("top", "bottom"), "无效楼层位置")
        custom_label = str(req.get("label") or "").strip()[:12]
        fl = {
            "id": "f_" + secrets.token_hex(4),
            "label": custom_label or f"{len(building['floors']) + 1}F",
            "rooms": [],
        }
        if pos == "top":
            building["floors"].insert(0, fl)
        else:
            building["floors"].append(fl)
        if not custom_label:
            _relabel_floors(building)

    elif action == "remove_floor":
        require(len(building["floors"]) > 1, "至少保留 1 个楼层")
        idx, fl = find_floor(building, req.get("floor_id"))
        require(fl is not None, "楼层不存在")
        require(not fl["rooms"], "请先移除或迁移该楼层的所有房间")
        building["floors"].pop(idx)
        _relabel_floors(building)

    elif action == "add_room":
        total_rooms = sum(len(f["rooms"]) for f in building["floors"])
        require(total_rooms < MAX_ROOMS, f"房间数量已达上限（{MAX_ROOMS}）")
        _, fl = find_floor(building, req.get("floor_id"))
        require(fl is not None, "目标楼层不存在")
        name = str(req.get("name") or "").strip()[:30]
        require(bool(name), "请填写房间名称")
        require(not _room_name_exists(building, name), f"房间「{name}」已存在")
        accent = req.get("accent")
        if accent and not HEX_COLOR_RE.fullmatch(str(accent)):
            accent = None
        slots = req.get("slots")
        if slots is not None:
            require(type(slots) is int and MIN_SLOTS <= slots <= MAX_SLOTS, f"房间宽度须为 {MIN_SLOTS}–{MAX_SLOTS} 格")
        tpl = str(req.get("template") or "office")
        require(tpl in ROOM_TEMPLATES, "无效房型模板")
        rid = "r_" + secrets.token_hex(4)
        fl["rooms"].append(_template_room(tpl, rid, name, slots=slots, accent=accent))

    elif action == "update_room":
        _, rm = find_room(building, req.get("room_id"))
        require(rm is not None, "房间不存在")
        if "name" in req:
            name = str(req["name"] or "").strip()[:30]
            require(bool(name), "房间名称不能为空")
            require(not _room_name_exists(building, name, exclude_id=rm["id"]), f"房间「{name}」已存在")
            rm["name"] = name
        if "slots" in req:
            slots = req["slots"]
            require(type(slots) is int and MIN_SLOTS <= slots <= MAX_SLOTS, f"房间宽度须为 {MIN_SLOTS}–{MAX_SLOTS} 格")
            for it in rm["items"]:
                require(it["slot"] + it["span"] <= slots, f"缩减宽度会截断家具「{it['label']}」，请先移动或移除")
            rm["slots"] = slots
        style_patch = {k: req[k] for k in ("wall", "floor", "accent", "lighting") if k in req}
        if isinstance(req.get("style"), dict):
            style_patch = {**req["style"], **style_patch}
        for key in ("wall", "floor", "accent"):
            if key in style_patch:
                require(isinstance(style_patch[key], str) and HEX_COLOR_RE.fullmatch(style_patch[key]), "颜色格式无效")
        if "lighting" in style_patch:
            require(style_patch["lighting"] in LIGHTINGS, "灯光模式无效")
        rm["style"] = _clean_style(style_patch, rm["style"])

    elif action == "move_room":
        src_fl, rm = find_room(building, req.get("room_id"))
        require(rm is not None, "房间不存在")
        _, dst_fl = find_floor(building, req.get("target_floor_id") or src_fl["id"])
        require(dst_fl is not None, "目标楼层不存在")
        src_fl["rooms"].remove(rm)
        target_index = req.get("target_index")
        if type(target_index) is not int:
            target_index = len(dst_fl["rooms"])
        target_index = max(0, min(len(dst_fl["rooms"]), target_index))
        dst_fl["rooms"].insert(target_index, rm)

    elif action == "demolish_room":
        fl, rm = find_room(building, req.get("room_id"))
        require(rm is not None, "房间不存在")
        require(not rm.get("locked"), "主管办公室不可拆除")
        residents = _bound_employees(building, rm["id"])
        if residents:
            require(req.get("force_unassign") is True, f"房间内仍有 {len(residents)} 名常驻员工，请确认退回未入驻")
            for emp_id in residents:
                building["assignments"].pop(emp_id, None)
        fl["rooms"].remove(rm)

    elif action == "add_item":
        _, rm = find_room(building, req.get("room_id"))
        require(rm is not None, "房间不存在")
        require(len(rm["items"]) < MAX_ITEMS_PER_ROOM, "该房间家具数量已达上限")
        kind = req.get("kind")
        require(kind in CATALOG, "无效家具类型")
        spec = CATALOG[kind]
        slot = req.get("slot")
        if type(slot) is int:
            candidate = _make_item(kind, slot, flip=bool(req.get("flip", False)), label=req.get("label"))
            check_item_fit(rm, candidate)
        else:
            free = find_free_slot(rm["items"], spec["lane"], spec["span"], rm["slots"], 0)
            require(free is not None, f"房间「{rm['name']}」的{ '后墙' if spec['lane'] == 'back' else '主轨' }已无空位")
            candidate = _make_item(kind, free, flip=bool(req.get("flip", False)), label=req.get("label"))
        rm["items"].append(candidate)

    elif action == "move_item":
        _, rm = find_room(building, req.get("room_id"))
        require(rm is not None, "房间不存在")
        it = next((i for i in rm["items"] if i["id"] == req.get("item_id")), None)
        require(it is not None, "家具不存在")
        slot = req.get("slot", it["slot"])
        require(type(slot) is int, "无效槽位编号")
        candidate = dict(it, slot=slot, flip=bool(req.get("flip", it["flip"])))
        check_item_fit(rm, candidate, exclude_id=it["id"])
        it["slot"] = slot
        it["flip"] = candidate["flip"]

    elif action == "update_item":
        _, rm = find_room(building, req.get("room_id"))
        require(rm is not None, "房间不存在")
        it = next((i for i in rm["items"] if i["id"] == req.get("item_id")), None)
        require(it is not None, "家具不存在")
        if "label" in req:
            it["label"] = str(req["label"] or "").strip()[:24] or it["label"]
        if "flip" in req:
            it["flip"] = bool(req["flip"])
        if "work" in req:
            is_work = req["work"] is True
            if not is_work:
                bound = _bound_employees(building, rm["id"], it["id"])
                require(not bound, "该工位已绑定员工，请先解绑")
            it["work"] = is_work

    elif action == "remove_item":
        _, rm = find_room(building, req.get("room_id"))
        require(rm is not None, "房间不存在")
        it = next((i for i in rm["items"] if i["id"] == req.get("item_id")), None)
        require(it is not None, "家具不存在")
        bound = _bound_employees(building, rm["id"], it["id"])
        require(not bound, "该工位已绑定员工，请先解绑")
        rm["items"].remove(it)

    elif action == "assign_employee":
        emp_id = str(req.get("employee_id") or "")
        require(emp_id in valid, "员工不存在")
        room_id = str(req.get("room_id") or "")
        _, rm = find_room(building, room_id)
        require(rm is not None, "目标房间不存在")
        fac = str(req.get("facility") or "")
        if fac:
            it = next((i for i in rm["items"] if i["id"] == fac), None)
            require(it is not None and it.get("work"), "所选设施不是可用工位")
            for other_emp, a in building["assignments"].items():
                if other_emp != emp_id and a["room"] == room_id and a.get("facility") == fac:
                    raise ValueError("该工位已绑定其他员工")
        building["assignments"][emp_id] = {"room": room_id, "facility": fac}

    elif action == "unassign_employee":
        emp_id = str(req.get("employee_id") or "")
        building["assignments"].pop(emp_id, None)

    elif action == "set_appearance":
        emp_id = str(req.get("employee_id") or "")
        require(emp_id in valid, "员工不存在")
        ap = req.get("appearance")
        if ap is None:
            building["appearances"].pop(emp_id, None)
        else:
            cleaned = _clean_appearance(ap)
            require(cleaned is not None, "外观参数无效")
            building["appearances"][emp_id] = cleaned

    else:
        raise ValueError(f"未知排练楼操作：{action}")

    building["edit_revision"] += 1
    return save(folder, building)


def _usage_by_room(desk, graph):
    """只读轻量聚合各员工的调用、Token、费用与成果数；缺表时优雅回退。"""
    stats = {}
    try:
        with desk.tasks.open() as db:
            for room_id, calls, in_tok, out_tok, cost in db.execute(
                "SELECT room_id, count(*), coalesce(sum(in_tokens),0), coalesce(sum(out_tokens),0), "
                "coalesce(sum(cost_est),0.0) FROM turns WHERE room_id != '' GROUP BY room_id"
            ).fetchall():
                stats[room_id] = {
                    "calls": int(calls or 0),
                    "tokens": int((in_tok or 0) + (out_tok or 0)),
                    "cost": round(float(cost or 0.0), 4),
                    "artifacts": 0,
                }
            for room_id, cnt in db.execute("SELECT room, count(*) FROM artifacts GROUP BY room").fetchall():
                entry = stats.setdefault(room_id, {"calls": 0, "tokens": 0, "cost": 0.0, "artifacts": 0})
                entry["artifacts"] = int(cnt or 0)
    except Exception:
        pass
    return stats


def _profile_labels(desk, graph):
    labels = {}
    try:
        view = desk.catalog.view()
        for row in view.get("rows", []):
            labels[row["id"]] = (row.get("name") or row["id"], row.get("model") or row.get("provider") or "")
    except Exception:
        pass
    for p in graph.get("profiles", []):
        labels[p["id"]] = (p.get("name") or p["id"], p.get("model") or p.get("provider") or "")
    return labels


def _collect_employee_states(hub, desk, graph):
    """从实时任务态推导每个非 portal 成员（含 main）的精细工作态与因果等待链。"""
    now = time.time()
    usage = _usage_by_room(desk, graph)
    profile_map = _profile_labels(desk, graph)
    children = {}
    for src, dst in graph.get("edges", []):
        children.setdefault(src, []).append(dst)
    for rel in graph.get("relations", []):
        if isinstance(rel, dict) and rel.get("kind") in ("supervise", "delegate"):
            children.setdefault(rel.get("from", ""), []).append(rel.get("to", ""))

    # 为每个员工收集活跃任务状态
    by_emp = {}
    attention_items = []
    seen_attention = set()

    for ident in list(desk.states):
        st = hub._job_state(desk, ident)
        if not st or st.get("finished"):
            continue
        status = str(st.get("status") or "")
        title = str(st.get("title") or st.get("task") or st.get("message") or ident[:8]).strip()[:60]
        created = float(st.get("created") or st.get("started_at") or now)
        elapsed = max(0, int(now - created))
        approval = st.get("approval") if isinstance(st.get("approval"), dict) else None
        focus = str(st.get("active") or st.get("target") or "")
        signals = dict(st.get("room_states") or {})
        active_rooms = list(st.get("active_rooms") or ([] if not focus else [focus]))

        # 确定该任务的精细待处理类型
        job_attn = ""
        if approval and approval.get("id"):
            job_attn = "approval"
        elif status == "等待授权":
            job_attn = "approval"
        elif status in ("待确认",) or st.get("question") or st.get("confirmation"):
            job_attn = "reply"
        elif status in ("失败", "已中断", "超时", "预算挂起"):
            job_attn = "error"
        elif status in ("冷却重试中", "排队中", "已暂停"):
            job_attn = "cooldown"

        if focus and job_attn in ("approval", "reply", "error"):
            key_t = (ident, focus, job_attn)
            if key_t not in seen_attention:
                seen_attention.add(key_t)
                attention_items.append({
                    "task_id": ident,
                    "employee_id": focus,
                    "kind": job_attn,
                    "label": ATTENTION_LABELS[job_attn],
                    "status": status,
                    "title": title,
                    "approval_id": approval.get("id", "") if approval else "",
                })

        # 补充 signal 中的异常
        if focus and focus not in signals:
            if job_attn == "error":
                signals[focus] = {"kind": "error", "op": status}
            elif job_attn in ("approval", "reply"):
                signals[focus] = {"kind": "waiting_user", "op": status}
            elif status == "执行中":
                signals[focus] = {"kind": "working", "op": "执行中"}
            elif status == "已完成":
                signals[focus] = {"kind": "done", "op": "已完成"}

        # 计算该任务下的等待关系（因果连线）
        blockers = [
            rid for rid, sig in signals.items()
            if sig.get("kind") in ("error", "waiting_user", "working", "thinking", "tool", "review")
        ]
        if focus and focus not in blockers and job_attn in ("approval", "reply", "error"):
            blockers.append(focus)

        for rid, sig in signals.items():
            raw_kind = str(sig.get("kind") or "idle")
            if raw_kind == "idle":
                continue
            attn = ""
            if rid == focus and job_attn:
                attn = job_attn
            elif raw_kind == "error":
                attn = "error"
            elif raw_kind == "waiting_user":
                attn = "reply"
            elif status in ("冷却重试中", "排队中", "已暂停") and raw_kind in ("error", "thinking", "working"):
                attn = "cooldown"

            if raw_kind == "waiting_user":
                ws = "thinking"
            elif raw_kind in WORK_STATE_LABELS:
                ws = raw_kind
            elif raw_kind == "waiting":
                ws = "waiting_sub" if status == "执行中" else "idle"
            else:
                ws = "working"

            waiting_on = []
            if ws == "waiting_sub" or (rid == "main" and active_rooms and rid not in active_rooms):
                waiting_on = [b for b in blockers if b != rid]
                if not waiting_on and focus and focus != rid:
                    waiting_on = [focus]

            prio = tasks._room_state_priority(raw_kind)
            if attn == "approval":
                prio = max(prio, 95)
            elif attn == "error":
                prio = max(prio, 92)
            elif attn == "reply":
                prio = max(prio, 90)

            bucket = by_emp.setdefault(rid, {"tasks": [], "best": None, "waiting_on": []})
            bucket["tasks"].append({
                "id": ident, "title": title, "status": status,
                "elapsed_sec": elapsed, "attention_kind": attn,
                "approval_id": approval.get("id", "") if approval and rid == focus else "",
            })
            for w in waiting_on:
                if w not in bucket["waiting_on"]:
                    bucket["waiting_on"].append(w)
            if bucket["best"] is None or prio > bucket["best"][0]:
                bucket["best"] = (prio, ws, attn, ident, title, status, elapsed,
                                  approval.get("id", "") if approval and rid == focus else "")

    # 对活跃任务中的下游阻塞节点补充 main 等待链
    employees = []
    for r in graph["rooms"]:
        if r.get("portal"):
            continue
        rid = r["id"]
        is_main = rid == "main"
        is_supervisor = is_main or bool(r.get("delegate")) or bool(children.get(rid))
        info = by_emp.get(rid)
        if info and info["best"]:
            _, ws, attn, tid, ttitle, tstatus, elapsed, app_id = info["best"]
            waiting_on = list(info["waiting_on"])
            emp_tasks = info["tasks"]
        else:
            ws, attn, tid, ttitle, tstatus, elapsed, app_id = "idle", "", "", "", "", 0, ""
            waiting_on = []
            emp_tasks = []
        # 如果某个普通/主管员工正在等待且自身没记录 waiting_on，而其下属正在异常/审批，则关联因果弧线
        if not waiting_on and is_supervisor and ws in ("idle", "waiting_sub", "review"):
            for child_id in children.get(rid, []):
                c_info = by_emp.get(child_id)
                if c_info and c_info["best"] and c_info["best"][2] in ("approval", "reply", "error"):
                    waiting_on.append(child_id)
        if attn in ("approval", "reply", "error") and not any(
            x["employee_id"] == rid and x["task_id"] == tid for x in attention_items
        ):
            attention_items.append({
                "task_id": tid, "employee_id": rid, "kind": attn,
                "label": ATTENTION_LABELS[attn], "status": tstatus, "title": ttitle, "approval_id": app_id,
            })
        prof = profile_map.get(r.get("profile", ""), ("", ""))
        u = usage.get(rid, {"calls": 0, "tokens": 0, "cost": 0.0, "artifacts": 0})
        employees.append({
            "id": rid,
            "name": r.get("name") or rid,
            "color": r.get("color", "jade"),
            "is_main": is_main,
            "is_supervisor": is_supervisor,
            "paused": bool(r.get("paused")),
            "profile_name": "主管中枢" if is_main else (prof[0] or "未配置"),
            "model_name": "" if is_main else prof[1],
            "work_state": ws,
            "work_label": WORK_STATE_LABELS.get(ws, "工作中"),
            "attention_kind": attn,
            "attention_label": ATTENTION_LABELS.get(attn, ""),
            "needs_attention": attn in ("approval", "reply", "error"),
            "busy": ws in ("thinking", "working", "tool", "review", "dispatching", "waiting_sub") and attn not in ("error", "approval", "reply"),
            "task_id": tid,
            "task_title": ttitle,
            "task_status": tstatus,
            "elapsed_sec": elapsed,
            "approval_id": app_id,
            "active_tasks": emp_tasks,
            "waiting_on": waiting_on,
            "calls_count": u["calls"],
            "tokens_total": u["tokens"],
            "cost_est": u["cost"],
            "artifacts_count": u["artifacts"],
        })
    return employees, attention_items


def _pose_for(emp, seated):
    attn = emp["attention_kind"]
    ws = emp["work_state"]
    if attn == "error" or ws == "error":
        return "alert"
    if attn == "approval":
        return "raise_hand"
    if attn == "reply":
        return "ask"
    if attn == "cooldown":
        return "stand_wait" if not seated else "sit_idle"
    if ws in ("working", "tool"):
        return "sit_tool" if (seated and ws == "tool") else ("sit_type" if seated else "stand_think")
    if ws in ("thinking", "review"):
        return "sit_review" if seated else "stand_think"
    if ws == "dispatching":
        return "sit_review" if seated else "stand_talk"
    if ws == "waiting_sub":
        return "sit_idle" if seated else "stand_wait"
    if ws == "done":
        return "celebrate"
    return "sit_idle" if seated else "stand_idle"


def _place_in_building(building, employees):
    emp_map = {e["id"]: e for e in employees}
    assignments = building["assignments"]
    unassigned_ids = []
    by_room = {}
    for emp in employees:
        a = assignments.get(emp["id"])
        if not a:
            emp["room_id"] = ""
            emp["facility_id"] = ""
            emp["pose"] = _pose_for(emp, False)
            emp["slot_x"] = 0.0
            emp["flip"] = False
            unassigned_ids.append(emp["id"])
        else:
            emp["room_id"] = a["room"]
            emp["facility_id"] = a.get("facility", "")
            by_room.setdefault(a["room"], []).append(emp)

    room_summaries = {}
    tick = int(time.time())
    for _, rm in all_rooms(building):
        rid = rm["id"]
        residents = by_room.get(rid, [])
        items = rm["items"]
        work_items = {it["id"]: it for it in items if it.get("work")}
        reserved = {e["facility_id"]: e["id"] for e in residents if e["facility_id"] in work_items}
        taken = set()
        leisure_items = [it for kind in LEISURE_KINDS for it in items if it["kind"] == kind and not it.get("work")]

        # 先安排固定工位与忙碌员工，再安排空闲员工
        ordered = sorted(residents, key=lambda e: (not e["busy"], not bool(e["facility_id"]), e["id"]))
        for idx, emp in enumerate(ordered):
            seated = False
            slot_x = rm["slots"] * (0.2 + 0.6 * ((idx + 0.5) / max(1, len(ordered))))
            flip = False
            used_fac = ""

            if emp["facility_id"] in work_items and emp["facility_id"] not in taken:
                it = work_items[emp["facility_id"]]
                slot_x = it["slot"] + it["span"] * 0.5
                flip = bool(it["flip"])
                seated = True
                used_fac = it["id"]
                taken.add(it["id"])
            elif emp["busy"] or emp["needs_attention"]:
                for fid, it in work_items.items():
                    if fid in taken or reserved.get(fid, emp["id"]) != emp["id"]:
                        continue
                    slot_x = it["slot"] + it["span"] * 0.5
                    flip = bool(it["flip"])
                    seated = True
                    used_fac = fid
                    taken.add(fid)
                    break

            if not used_fac and leisure_items and not emp["needs_attention"]:
                pick = leisure_items[(tick // 45 + idx) % len(leisure_items)]
                slot_x = pick["slot"] + pick["span"] * 0.5
                flip = bool(pick["flip"])
                if pick["kind"] == "sofa":
                    seated = True
                used_fac = pick["id"]

            emp["slot_x"] = round(float(slot_x), 2)
            emp["flip"] = flip
            emp["active_facility"] = used_fac
            emp["pose"] = _pose_for(emp, seated)

        working_cnt = sum(1 for e in residents if e["busy"])
        attn_cnt = sum(1 for e in residents if e["needs_attention"])
        error_cnt = sum(1 for e in residents if e["attention_kind"] == "error")
        tokens_sum = sum(e["tokens_total"] for e in residents)
        cost_sum = round(sum(e["cost_est"] for e in residents), 4)
        room_summaries[rid] = {
            "count": len(residents),
            "working": working_cnt,
            "attention": attn_cnt,
            "errors": error_cnt,
            "tokens": tokens_sum,
            "cost": cost_sum,
            "lit": working_cnt > 0 or attn_cnt > 0,
            "alert": error_cnt > 0,
        }

    return room_summaries, unassigned_ids


def live_snapshot(hub, key="default"):
    """轻量高频实时状态快照，不含静态家具拓扑。"""
    desk = hub.desk(key)
    graph = board.load(desk.folder)
    building = load(desk.folder)
    employees, attention_items = _collect_employee_states(hub, desk, graph)
    # 清理内存中已离职的临时投影（不写盘）
    valid_ids = {e["id"] for e in employees}
    building_view = copy.deepcopy(building)
    building_view["assignments"] = {k: v for k, v in building_view["assignments"].items() if k in valid_ids}
    room_summaries, unassigned_ids = _place_in_building(building_view, employees)
    unread = desk.tasks.unread(graph)
    return {
        "canvas": key,
        "edit_revision": building["edit_revision"],
        "board_revision": graph.get("revision", 0),
        "employees": employees,
        "unassigned_ids": unassigned_ids,
        "room_summaries": room_summaries,
        "attention_items": attention_items,
        "attention_count": len(attention_items),
        "unread": unread,
        "paused": bool(desk.paused),
    }


def building_payload(hub, key="default"):
    """完整排练楼数据（静态结构 + 目录 + 实时快照）。"""
    desk = hub.desk(key)
    building = load(desk.folder)
    live = live_snapshot(hub, key)
    # 剔除已不存在的员工绑定（仅在返回视图中保持一致）
    valid_ids = {e["id"] for e in live["employees"]}
    building["assignments"] = {k: v for k, v in building["assignments"].items() if k in valid_ids}
    return {
        "canvas": key,
        "canvas_name": hub.index.get(key, "主画布"),
        "building": building,
        "catalog": CATALOG,
        "templates": ROOM_TEMPLATES,
        "appearance_options": APPEARANCE_OPTIONS,
        "accents": DEFAULT_ACCENTS,
        "live": live,
    }
