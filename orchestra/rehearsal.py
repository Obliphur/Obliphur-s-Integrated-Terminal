"""排练楼办公室后端：横版剖面双轨楼层/房间管理、分件外观持久化、实时状态聚合与占位。

与工作流画布节点坐标、组织上下级和通信权限完全隔离；默认仅含 1 层 1 间「主管办公室」。
"""
import copy
import json
import re
import secrets
import time
from datetime import date
from pathlib import Path
from zlib import crc32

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
    "wardrobe": {
        "label": "公共衣柜", "lane": "back", "span": 1, "work": False,
        "actions": ["试衣", "统一着装"],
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
    "outer_style": ["none", "jacket", "trench", "cardigan"],
    "outer_color": ["#526887", "#bd9269", "#57786f", "#874b62", "#ddd5c4"],
    "bottom_style": ["straight", "wide", "pleated"],
    "shoe_style": ["loafers", "sneakers", "boots"],
    "shoe_color": ["#1c222d", "#764c39", "#dddfe4", "#954451"],
    "headwear": ["none", "headphones", "star_clip"],
    "headwear_color": ["#d9e7ff", "#79a8f2", "#93506a", "#e4b46a", "#34455e"],
    "neckwear": ["none", "badge", "tie", "bow"],
    "neckwear_color": ["#bc5360", "#eef4ff", "#daa655", "#41605c", "#414c7d"],
    "accessory_color": ["#c7d3e6", "#edd3a4", "#253043", "#80524e", "#7b9489"],
    "build": ["regular", "slim", "broad"],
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
    tpl = template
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
    elif tpl in ("engineering", "library", "design", "archive"):
        w = max(9, min(MAX_SLOTS, int(slots or 10)))
        wall, floor, color, lighting, layout = {
            "engineering": ("#192b40", "#334053", "#5faeff", "cool",
                [("server_rack",0), ("window",2), ("whiteboard",6), ("workstation",1), ("workstation",4), ("workstation",7)]),
            "library": ("#283c3a", "#574433", "#69bd99", "warm",
                [("bookshelf",0), ("whiteboard",3), ("bookshelf",6), ("workstation",2), ("sofa",5), ("floor_lamp",8)]),
            "design": ("#3a3049", "#554352", "#ce94ec", "warm",
                [("art_frame",0), ("window",2), ("art_frame",6), ("art_frame",7), ("workstation",1), ("workstation",5), ("plant",8)]),
            "archive": ("#303744", "#473c36", "#ddaf73", "dim",
                [("file_cabinet",0), ("file_cabinet",1), ("bookshelf",2), ("bookshelf",5), ("file_cabinet",8), ("workstation",4), ("floor_lamp",7)]),
        }[tpl]
        items = [_make_item(kind, slot) for kind, slot in layout]
        style = dict(wall=wall, floor=floor, accent=accent or color, lighting=lighting)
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
    "engineering": {"label": "开发部", "accent":"#5faeff", "default_slots": 10},
    "library": {"label": "研究室", "accent":"#69bd99", "default_slots": 10},
    "design": {"label": "设计部", "accent":"#ce94ec", "default_slots": 10},
    "archive": {"label": "档案室", "accent":"#ddaf73", "default_slots": 10},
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
            _make_item("wardrobe", 1, item_id="dir_wardrobe"),
            _make_item("whiteboard", 5, item_id="dir_board"),
            _make_item("exec_desk", 2, item_id="dir_desk"),
            _make_item("plant", 7, item_id="dir_plant"),
        ],
    }
    return {
        "version": 2,
        "edit_revision": 0,
        "floors": [{"id": "f1", "label": "1F", "rooms": [director]}],
        "assignments": {},
        "appearances": {},
        "wardrobe": _wardrobe(None),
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
        "work": kind != "wardrobe" and bool(raw.get("work", spec["work"])),
        **({"fixed": True} if raw.get("fixed") else {}),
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


# 旧版原创上装没有 slot 字段。版型只允许在对应身体部位的安全范围内变化。
DESIGN_COLORS = {"top_style": "top_color", "outer_style": "outer_color", "bottom_style": "bottom_color",
                 "headwear": "headwear_color", "neckwear": "neckwear_color", "accessory": "accessory_color"}
DESIGN_RANGES = {
    "top_style": (("waist", 8, 11), ("hem", 9, 12), ("length", 15, 19)),
    "outer_style": (("waist", 9, 12), ("hem", 10, 13), ("length", 16, 21), ("opening", 2, 5)),
    "bottom_style": (("hem", 6, 11), ("length", 7, 11)),
    "accessory": (("radius", 1, 4), ("rim", 1, 2)),
}
DESIGN_CUTS = {"bottom_style": ("pants", "skirt"), "headwear": ("hat", "clip"),
               "neckwear": ("pin", "collar")}


def clean_design(raw, slot=None):
    """20×16 网格上的闭合色块，禁止模型提供 SVG、样式或链接。"""
    if not isinstance(raw, dict):
        return None
    if slot is None:
        slot = raw.get("slot", "top_style")
    if not isinstance(slot, str) or slot not in DESIGN_COLORS or raw.get("slot", slot) != slot:
        return None
    name, color = raw.get("name"), raw.get("color")
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 24:
        return None
    if not isinstance(color, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
        return None
    design = dict(name=name.strip(), color=color.lower())
    if slot != "top_style":
        design["slot"] = slot
    if slot in DESIGN_CUTS:
        if raw.get("cut") not in DESIGN_CUTS[slot]:
            return None
        design["cut"] = raw["cut"]
    for key, lo, hi in DESIGN_RANGES.get(slot, ()):
        value = raw.get(key)
        if type(value) is not int or not lo <= value <= hi:
            return None
        design[key] = value
    for side in (("front",) if slot in ("neckwear", "accessory") else ("front", "back")):
        layers = raw.get(side)
        if not isinstance(layers, list) or not 1 <= len(layers) <= 12:
            return None
        design[side] = []
        for layer in layers:
            if not isinstance(layer, list) or not 7 <= len(layer) <= 33 or len(layer) % 2 != 1:
                return None
            ink, *points = layer
            if not isinstance(ink, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", ink):
                return None
            if any(type(v) is not int or not 0 <= v <= (16 if i % 2 else 20)
                   for i, v in enumerate(points)):
                return None
            pairs = list(zip(points[::2], points[1::2]))
            if not sum(x*b-y*a for (x,y),(a,b) in zip(pairs, pairs[1:]+pairs[:1])):
                return None
            design[side].append([ink.lower(), *points])
        if slot in ("headwear", "neckwear") and design[side][0][0] != design["color"]:
            return None
    return design


def _clean_appearance(raw, designs=None):
    if not isinstance(raw, dict):
        return None
    out = {}
    for key, allowed in APPEARANCE_OPTIONS.items():
        val = raw.get(key)
        if key.endswith("_color") and isinstance(val, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", val):
            out[key] = val.lower()
        elif val in allowed:
            out[key] = val
        elif (key in DESIGN_COLORS and isinstance(val, str) and designs and val in designs
              and designs[val].get("slot", "top_style") == key):
            out[key] = val
    return out or None


OUTFIT_OPTIONS = {k: v for k, v in APPEARANCE_OPTIONS.items()
                  if k not in ("hair_style", "hair_color", "skin_tone", "eye_style", "build")}
OUTFIT_OPTIONS["accessory"] = ["none", "round_glasses", "square_glasses"]
ITEM_IDS = {f"{k}:{v}" for k, values in OUTFIT_OPTIONS.items()
            if not k.endswith("_color") for v in values if v != "none"}


def clean_outfit(raw, designs=None):
    # 老存档的头饰和工牌可能仍在眼镜槽；套装不接受这些错位引用。
    return {k: v for k, v in (_clean_appearance(raw, designs) or {}).items()
            if k in OUTFIT_OPTIONS and (k != "accessory" or v in OUTFIT_OPTIONS[k] or v.startswith("art_"))}


OUTFIT_SCENES = ('daily', 'work', 'meeting', 'night')


def _rotation(values, names):
    """按名称而非列表下标引用公共套装；缺失或重名时不猜测授权对象。"""
    raw = values.get('rotation')
    result = {}
    if isinstance(raw, dict):
        for scene in OUTFIT_SCENES:
            rows = raw.get(scene)
            if isinstance(rows, list):
                chosen = list(dict.fromkeys(k for k in rows if isinstance(k, str) and k in names))
                if chosen:
                    result[scene] = chosen
    return result


def _wardrobe(raw):
    raw = raw if isinstance(raw, dict) else {}
    designs = {}
    source = raw.get("designs")
    if isinstance(source, dict):
        for key, value in source.items():
            if len(designs) >= 48:
                break
            if isinstance(key, str) and re.fullmatch(r"art_[a-f0-9]{16}", key):
                design = clean_design(value)
                if design:
                    designs[key] = design
    item_ids = ITEM_IDS | {row.get("slot", "top_style") + ":" + key for key, row in designs.items()}
    suits = []
    for row in (raw.get("suits") or []) if isinstance(raw.get("suits"), list) else []:
        if not isinstance(row, dict):
            continue
        name, clothes = row.get("name"), clean_outfit(row.get("clothes"), designs)
        if isinstance(name, str) and 0 < len(name.strip()) <= 32 and clothes and len(suits) < 48:
            suits.append(dict(name=name.strip(), clothes=clothes))
    names = [row['name'] for row in suits]
    unique = {name for name in names if names.count(name) == 1}
    prefs = {}
    people = raw.get("people")
    for employee, values in (people.items() if isinstance(people, dict) else ()):
        if not isinstance(values, dict):
            continue
        prefs[employee] = {key: sorted({v for v in values[key] if isinstance(v, str) and v in item_ids})
                           if isinstance(values.get(key), list) else [] for key in ("stars", "hidden")}
        rotation = _rotation(values, unique)
        if rotation:
            prefs[employee]['rotation'] = rotation
            if values.get('rotation_paused') is True:
                prefs[employee]['rotation_paused'] = True
    return dict(suits=suits, people=prefs, designs=designs)


def _update_wardrobe(building, req, emp_id, valid):
    update = req["wardrobe"]
    require(isinstance(update, dict) and isinstance(update.get("suits"), list)
            and len(update["suits"]) <= 48 and isinstance(update.get("prefs"), dict), "衣柜数据无效")
    current = building["wardrobe"]
    additions, removed = update.get("designs", {}), update.get("removed", [])
    require(isinstance(additions, dict) and isinstance(removed, list) and len(removed) <= 48, "原创单品格式无效")
    people = {k: v for k, v in current["people"].items() if k in valid}
    prefs = dict(update['prefs'])
    previous = people.get(emp_id, {})
    if 'rotation' not in prefs and previous.get('rotation'):
        # 旧版试衣间提交不应丢失授权，也不能覆盖刚刚手动选择的衣着。
        prefs.update(rotation=previous['rotation'], rotation_paused=True)
    people[emp_id] = prefs
    designs = {**additions, **current["designs"]}
    # 归档只影响本人；从公共衣柜移除前，按本次变更后的全员穿着、收藏和套装检查引用。
    if removed:
        outfits = [v for k, v in building["appearances"].items() if k in valid and k != emp_id]
        outfits.append(req.get("appearance"))
        outfits.extend(row.get("clothes") for row in update["suits"] if isinstance(row, dict))
        for key in removed:
            require(isinstance(key, str) and key in current["designs"] and key in designs and key not in additions,
                    "待移除的原创单品无效")
            slot = designs[key].get("slot", "top_style")
            require(not any(isinstance(row, dict) and row.get(slot) == key for row in outfits),
                    "仍有员工穿着或公共套装使用该单品")
            require(not any(isinstance(p.get("stars"), list) and slot+":"+key in p["stars"] for p in people.values()),
                    "仍有员工收藏该单品")
            del designs[key]
    require(len(designs) <= 48, "原创单品已达 48 件上限")
    closet = _wardrobe(dict(suits=update["suits"], people=people, designs=designs))
    require(len(closet["designs"]) == len(designs), "原创单品未通过校验")
    require(len(closet["suits"]) == len(update["suits"]), "套装内容无效")
    saved = closet['people'][emp_id]
    if 'rotation' in update['prefs']:
        require(saved.get('rotation', {}) == prefs['rotation'] and type(prefs.get('rotation_paused', False)) is bool,
                '换装场景或授权套装无效')
    # 删除后同名重建不是原套装。其他员工必须重新授权，不能继承旧引用。
    unchanged = {row['name'] for row in closet['suits'] if row in current['suits']}
    for eid, person in closet['people'].items():
        if eid == emp_id or 'rotation' not in person:
            continue
        person['rotation'] = _rotation(person, unchanged)
        if not person['rotation']:
            del person['rotation']
            person.pop('rotation_paused', None)
    return closet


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
    # 旧布局仅利用主管室的空位，绝不搬动原家具；保存新版后主动移除的衣柜不会再生。
    if raw.get("version", 1) == 1 and not any(it["kind"] == "wardrobe" for r in room_map.values() for it in r["items"]):
        room = room_map["director"]
        items = room["items"]
        if len(items) < MAX_ITEMS_PER_ROOM and not any(i["id"] == "dir_wardrobe" for i in items):
            for i in range(room["slots"]):
                if not any(lane_overlap(items, lane, i, 1) for lane in ("main", "back")):
                    items.append(_make_item("wardrobe", i, item_id="dir_wardrobe"))
                    break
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
    wardrobe = _wardrobe(raw.get("wardrobe"))
    appearances = {}
    for emp_id, ap in (raw.get("appearances") or {}).items():
        cleaned = _clean_appearance(ap, wardrobe["designs"])
        if cleaned:
            appearances[str(emp_id)] = cleaned
    return {
        "version": 2,
        "edit_revision": int(raw.get("edit_revision", 0)),
        "floors": floors,
        "assignments": assignments,
        "appearances": appearances,
        "wardrobe": wardrobe,
        "saved_rooms": raw.get("saved_rooms", {}) if isinstance(raw.get("saved_rooms"), dict) else {},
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


def _insert_room(fl, room, req, *, after_id=None):
    pos = req.get("position")
    if pos == "left":
        fl["rooms"].insert(0, room)
    elif pos == "adjacent" and after_id:
        idx = next((i for i, r in enumerate(fl["rooms"]) if r["id"] == after_id), -1)
        if idx >= 0:
            fl["rooms"].insert(idx + 1, room)
        else:
            fl["rooms"].append(room)
    elif type(req.get("index")) is int:
        idx = max(0, min(len(fl["rooms"]), req["index"]))
        fl["rooms"].insert(idx, room)
    else:
        fl["rooms"].append(room)


def _room_name_exists(building, name, *, exclude_id=None):
    return any(rm["name"] == name and rm["id"] != exclude_id for _, rm in all_rooms(building))


def _bound_employees(building, room_id, facility_id=None):
    out = []
    for emp_id, a in building["assignments"].items():
        if a["room"] == room_id and (facility_id is None or a.get("facility") == facility_id):
            out.append(emp_id)
    return out


def draft_view(hub, key, req):
    token = req.get("draft_id")
    if not token:
        return load(hub.desk(key).folder)
    entry = hub.office_drafts.get(token)
    require(entry and entry["canvas"] == key, "布局草稿已过期，请取消后重新编辑")
    return copy.deepcopy(entry["current"])


def stage(hub, key, req, building):
    """只接收后端通过校验的布局快照，历史和版本均按编辑会话隔离。"""
    token = req.get("draft_id")
    if not token:
        token = secrets.token_urlsafe(24)
        base = load(hub.desk(key).folder)
        require(base["edit_revision"] == req["edit_revision"], "布局已更新，请重新编辑")
        while len(hub.office_drafts) >= 12:
            hub.office_drafts.pop(next(iter(hub.office_drafts)))
        hub.office_drafts[token] = dict(canvas=key, base=base["edit_revision"], current=base, undo=[], redo=[])
    entry = hub.office_drafts[token]
    entry["undo"] = (entry["undo"] + [entry["current"]])[-40:]
    entry["redo"].clear()
    entry["current"] = building
    return draft_payload(hub, key, token)


def draft_payload(hub, key, token):
    entry = hub.office_drafts[token]
    return dict(building_payload(hub, key, copy.deepcopy(entry["current"])), draft_id=token,
                can_undo=bool(entry["undo"]), can_redo=bool(entry["redo"]))


def draft_action(hub, key, req):
    token = req.get("draft_id")
    action = req.get("action")
    entry = hub.office_drafts.get(token)
    if action == "resume":
        if entry and entry["canvas"] == key:
            return draft_payload(hub, key, token)
        return building_payload(hub, key)
    if action == "cancel":
        if entry and entry["canvas"] == key:
            del hub.office_drafts[token]
        return building_payload(hub, key)
    current = draft_view(hub, key, req)
    require(entry and current["edit_revision"] == req.get("edit_revision"), "草稿已变化")
    if action in ("undo", "redo"):
        require(entry[action], "没有可恢复的步骤")
        entry["redo" if action == "undo" else "undo"].append(current)
        restored = entry[action].pop()
        restored["edit_revision"] = current["edit_revision"] + 1
        entry["current"] = restored
        return draft_payload(hub, key, token)
    require(action == "commit", "无效草稿操作")
    folder = hub.desk(key).folder
    require(load(folder)["edit_revision"] == entry["base"], "其他窗口已更新布局，未覆盖。请取消草稿后重新编辑")
    valid = {r["id"] for r in board.load(folder)["rooms"] if not r.get("portal")}
    current["assignments"] = {k:v for k,v in current["assignments"].items() if k in valid}
    current["edit_revision"] = entry["base"] + 1
    save(folder, current)
    del hub.office_drafts[token]
    return building_payload(hub, key)


def apply_edit(folder, req, valid_emp_ids, draft=None):
    """校验乐观锁并执行排练楼编辑操作，原子写盘。"""
    building = draft if draft is not None else load(folder)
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
        require(not any(r.get("locked") for r in fl["rooms"]), "含主管办公室的楼层不可删除")
        if fl["rooms"]:
            require(req.get("force_demolish") is True, "请先移除或迁移该楼层的所有房间")
            removed_ids = {r["id"] for r in fl["rooms"]}
            building["assignments"] = {
                eid: a for eid, a in building["assignments"].items() if a["room"] not in removed_ids
            }
        building["floors"].pop(idx)
        _relabel_floors(building)

    elif action == "move_floor":
        idx, fl = find_floor(building, req.get("floor_id"))
        pos = req.get("target_index")
        require(fl and type(pos) is int and 0 <= pos < len(building["floors"]), "无效楼层位置")
        building["floors"].insert(pos, building["floors"].pop(idx))
        _relabel_floors(building)

    elif action in ("save_template", "delete_template"):
        templates = building.setdefault("saved_rooms", {})
        name = str(req.get("name") or "").strip()[:30]
        require(name, "请填写模板名称")
        if action == "delete_template":
            require(name in templates, "模板不存在")
            del templates[name]
        else:
            _, room = find_room(building, req.get("room_id"))
            require(room is not None, "房间不存在")
            require(name not in templates, "模板名称已存在")
            require(len(templates) < 32, "最多保存 32 个模板")
            templates[name] = copy.deepcopy(room)

    elif action in ("copy_room", "copy_floor", "use_template"):
        _, fl = find_floor(building, req.get("floor_id"))
        require(fl is not None, "楼层不存在")
        rooms = fl["rooms"] if action == "copy_floor" else [find_room(building, req.get("room_id"))[1]]
        if action == "use_template":
            rooms = [building.get("saved_rooms", {}).get(req.get("template"))]
        require(len(list(all_rooms(building))) + len(rooms) <= MAX_ROOMS, "房间数量已达上限")
        if action == "copy_floor":
            require(len(building["floors"]) < MAX_FLOORS, "楼层数量已达上限")
            fl = dict(id="f_" + secrets.token_hex(4), rooms=[], label="1F")
            building["floors"].insert(0, fl)
            _relabel_floors(building)
        for source in rooms:
            require(source is not None, "房间不存在")
            clone = copy.deepcopy(source)
            name = str(req.get("name") or source["name"]).strip()[:26]
            if _room_name_exists(building, name):
                name = next(f"{name} {i}" for i in range(2, MAX_ROOMS+3) if not _room_name_exists(building, f"{name} {i}"))
            clone.update(id="r_" + secrets.token_hex(4), name=name, locked=False)
            for item in clone["items"]:
                item["id"] = "i_" + secrets.token_hex(4)
            _insert_room(fl, clone, req, after_id=source["id"] if action == "copy_room" else None)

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
        _insert_room(fl, _template_room(tpl, rid, name, slots=slots, accent=accent), req)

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
        require(not it.get("fixed"), "请先解锁家具")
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
        if it.get("fixed"):
            require(req.get("fixed") is False and not any(k in req for k in ("label","flip","work")), "请先解锁家具")
        if "fixed" in req:
            it["fixed"] = req["fixed"] is True
        if "label" in req:
            it["label"] = str(req["label"] or "").strip()[:24] or it["label"]
        if "flip" in req:
            it["flip"] = bool(req["flip"])
        if "work" in req:
            is_work = req["work"] is True
            require(not is_work or it["kind"] != "wardrobe", "衣柜不能设为工位")
            if not is_work:
                bound = _bound_employees(building, rm["id"], it["id"])
                require(not bound, "该工位已绑定员工，请先解绑")
            it["work"] = is_work

    elif action == "remove_item":
        _, rm = find_room(building, req.get("room_id"))
        require(rm is not None, "房间不存在")
        it = next((i for i in rm["items"] if i["id"] == req.get("item_id")), None)
        require(it is not None, "家具不存在")
        require(not it.get("fixed"), "请先解锁家具")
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

    elif action == "set_outfits":
        # 与单人衣柜共享草稿历史；整批先校验，再一次合并，不接收身形等个人外观字段。
        require(draft is not None, "批量换装请先加入草稿")
        patches = req.get("outfits")
        require(isinstance(patches, dict) and patches and patches.keys() <= valid, "请选择在职员工")
        outfits = {}
        for eid, patch in patches.items():
            clothes = clean_outfit(patch, building["wardrobe"]["designs"])
            require(clothes and clothes == patch, "批量装扮含无效单品或非服装字段")
            outfits[eid] = {**building["appearances"].get(eid, {}), **clothes}
        building["appearances"].update(outfits)
        for eid in outfits:
            person = building['wardrobe']['people'].get(eid, {})
            if person.get('rotation'):
                person['rotation_paused'] = True

    elif action == "set_appearance":
        emp_id = str(req.get("employee_id") or "")
        require(emp_id in valid, "员工不存在")
        if "wardrobe" in req:
            building["wardrobe"] = _update_wardrobe(building, req, emp_id, valid)
        else:
            person = building['wardrobe']['people'].get(emp_id, {})
            if person.get('rotation'):
                person['rotation_paused'] = True
        ap = req.get("appearance")
        if ap is None:
            building["appearances"].pop(emp_id, None)
        else:
            cleaned = _clean_appearance(ap, building.get("wardrobe", {}).get("designs"))
            require(cleaned is not None, "外观参数无效")
            building["appearances"][emp_id] = cleaned

    else:
        raise ValueError(f"未知排练楼操作：{action}")

    building["edit_revision"] += 1
    return building if draft is not None else save(folder, building)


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


_SETTLED = {"已完成", "已接收", "已取消", "已改派", "已接管"}


def _office_progress(st, sig, ws, attn, focused, now):
    """进度和等待对象严格取自同一个任务节点，只有明确的等待时间才展示计时。"""
    op = str(sig.get("op") or "")[:120]
    recent = [str(x)[:120] for x in (sig.get("recent_ops") or [])[-6:]]
    label = WORK_STATE_LABELS.get(ws, "工作中")
    activity = ws
    deps = []
    if ws == "waiting_sub":
        for child in sig.get("waiting_targets") or []:
            if not child.get("room_id"):
                continue
            deps.append(dict(node=child.get("id", ""), room_id=child["room_id"], state=child.get("state", ""),
                             op=str(child.get("op") or "")[:100], settled=child.get("state") in _SETTLED))
        if deps:
            left = sum(not c["settled"] for c in deps)
            label = f"等待 {left} 项" if left else "等待汇总"
            op = f"已结束 {len(deps) - left}/{len(deps)}"
    elif ws in ("working", "tool", "thinking"):
        if "级自动压缩重建" in op:
            activity, label = "compact", "整理上下文"
        for prefix, kind, text in (
            (("处理中", "思考中"), "thinking", "思考中"),
            (("读取", "查阅", "搜索文件", "查找文件", "搜索代码", "列目录"), "read", "查阅资料"),
            (("运行测试", "项目测试", "执行测试", "测试项目", "项目检查"), "test", "执行测试"),
            (("自动压缩", "上下文压缩", "压缩上下文", "折叠上下文"), "compact", "整理上下文"),
            (("重试连接", "自动重试"), "retry", "重试中"),
        ):
            if op.startswith(prefix):
                activity, label = kind, text
                break
    if attn == "cooldown":
        label = str(st.get("status") or "冷却重试中")
        activity = "retry" if label == "冷却重试中" else "paused"
    stall = sig.get("stall") or (st.get("stall_report") if focused else None) or {}
    since = sig.get("waiting_since") if deps and any(not c["settled"] for c in deps) else None
    return dict(work_label=label, activity=activity, operation=op, recent_ops=recent,
                waiting_targets=deps, wait_seconds=max(0, int(now - since)) if since else None,
                waiting_on=list(dict.fromkeys(c["room_id"] for c in deps if not c["settled"])),
                issue=str(sig.get("error") or (st.get("error") if focused else "") or "")[:300],
                stall_reason=str(stall.get("reason") or "")[:240], stall_count=stall.get("count") or 0,
                recoveries=int(st.get("auto_recoveries") or 0), node_id=sig.get("node_id", ""),
                task_rev=st.get("rev"))


def _collect_employee_states(hub, desk, graph):
    """从实时任务态推导每个非 portal 成员（含 main）的精细工作态与因果等待链。"""
    now = time.time()
    usage = _usage_by_room(desk, graph)
    profile_map = _profile_labels(desk, graph)
    children = {}
    for rel in graph.get("relations", []):
        if "supervise" in rel.get("actions", []):
            children.setdefault(rel["source"], []).append(rel["target"])

    # 为每个员工收集活跃任务状态
    by_emp = {}
    completed = {}
    attention_items = []
    seen_attention = set()

    for ident in list(desk.states):
        st = hub._job_state(desk, ident)
        if not st:
            continue
        if st.get("finished"):
            # 仅记录已明确交付的任务，按发起时间选取，不把取消或失败当作完成。
            target = st.get("target")
            if target and st.get("status") in ("已完成", "已接收"):
                created = float(st.get("created") or 0)
                if target not in completed or created > completed[target]["created"]:
                    completed[target] = {
                        "id": ident, "created": created,
                        "title": str(st.get("title") or st.get("task") or ident[:8])[:60],
                    }
            continue
        status = str(st.get("status") or "")
        title = str(st.get("title") or st.get("task") or st.get("message") or ident[:8]).strip()[:60]
        created = float(st.get("created") or st.get("started_at") or now)
        elapsed = max(0, int(now - created))
        approval = st.get("approval") if isinstance(st.get("approval"), dict) else None
        focus = str(st.get("active") or st.get("target") or "")
        signals = dict(st.get("room_states") or {})
        if st.get("batch_wait"):
            signals["main"] = dict(kind="waiting_sub", waiting_targets=st["batch_wait"],
                                   waiting_since=st.get("created"))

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
            elif job_attn == "cooldown":
                signals[focus] = {"kind": "working", "op": status}
            elif status == "执行中":
                signals[focus] = {"kind": "working", "op": "执行中"}
            elif status == "已完成":
                signals[focus] = {"kind": "done", "op": "已完成"}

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

            progress = _office_progress(st, sig, ws, attn, rid == focus, now)
            prio = tasks._room_state_priority(raw_kind)
            if attn == "cooldown":
                prio = -1
            elif attn == "approval":
                prio = max(prio, 95)
            elif attn == "error":
                prio = max(prio, 92)
            elif attn == "reply":
                prio = max(prio, 90)

            bucket = by_emp.setdefault(rid, {"tasks": [], "best": None})
            bucket["tasks"].append({
                "id": ident, "title": title, "status": status,
                "elapsed_sec": elapsed, "attention_kind": attn,
                "approval_id": approval.get("id", "") if approval and rid == focus else "",
            })
            if bucket["best"] is None or prio > bucket["best"][0]:
                bucket["progress"] = progress
                bucket["best"] = (prio, ws, attn, ident, title, status, elapsed,
                                  approval.get("id", "") if approval and rid == focus else "")

    # 详情和因果线使用同一条最高优先级任务，避免跨任务串线。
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
            progress = info["progress"]
            emp_tasks = info["tasks"]
        else:
            ws, attn, tid, ttitle, tstatus, elapsed, app_id = "idle", "", "", "", "", 0, ""
            progress = _office_progress({}, {}, ws, attn, False, now)
            emp_tasks = []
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
            **progress,
            "attention_kind": attn,
            "attention_label": progress["work_label"] if attn == "cooldown" else ATTENTION_LABELS.get(attn, ""),
            "needs_attention": attn in ("approval", "reply", "error"),
            "busy": ws in ("thinking", "working", "tool", "review", "dispatching", "waiting_sub") and not attn,
            "task_id": tid,
            "task_title": ttitle,
            "task_status": tstatus,
            "elapsed_sec": elapsed,
            "approval_id": app_id,
            "active_tasks": emp_tasks,
            "completed_task": completed.get(rid),
            "supervisors": [src for src, targets in children.items() if rid in targets and src != rid],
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
    if emp.get("activity") == "thinking":
        return "sit_review" if seated else "stand_think"
    if emp.get("activity") in ("read", "compact"):
        return "sit_review" if seated else "stand_think"
    if emp.get("activity") in ("test", "retry"):
        return "sit_idle" if seated else "stand_wait"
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


def _place_in_building(building, employees, *, now=None, paused=False, participants=()):
    assignments = building["assignments"]
    unassigned_ids = []
    by_room = {}
    for emp in employees:
        emp.pop("visit", None)
        emp.pop("outing", None)
        emp.pop("break_label", None)
        emp["active_facility"] = ""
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
    tick = int(time.time() if now is None else now)
    for _, rm in all_rooms(building):
        rid = rm["id"]
        residents = by_room.get(rid, [])
        items = rm["items"]
        work_items = {it["id"]: it for it in items if it.get("work")}
        reserved = {e["facility_id"]: e["id"] for e in residents if e["facility_id"] in work_items}
        taken = set()
        leisure_items = [it for kind in LEISURE_KINDS for it in items if it["kind"] == kind and not it.get("work")]

        # 先占用专属工位，再分配共享工位和休闲点；跨轨家具也不能共用同一站位。
        occupied = []
        gaps = {}
        def free(x):
            return all(abs(x - other) >= 0.82 for other in occupied)

        def anchor(item):
            offset = 0.39 if item["kind"] in ("workstation", "exec_desk") else 0.5
            return item["slot"] + item["span"] * (1 - offset if item["flip"] else offset)

        reserved_x = [anchor(work_items[fid]) for fid in reserved]
        ordered = sorted(residents, key=lambda e: (not bool(e["facility_id"]), not e["busy"], e["id"]))
        for emp in ordered:
            seed = int.from_bytes(emp["id"].encode("utf8"), "little") % 65521
            active = (emp["busy"] or emp["needs_attention"] or emp.get("task_id")
                      or emp.get("attention_kind") or emp["id"] in participants)
            desk = work_items.get(emp["facility_id"])
            chosen = desk
            if not chosen and active:
                chosen = next((it for fid, it in work_items.items()
                               if fid not in taken and fid not in reserved and free(anchor(it))), None)
            # 仅用当前时间和人员编号推算休息窗口，多个客户端看到相同站位。
            cycle, phase = divmod(tick + seed * 73, 240 + seed % 121)
            rest = (not active and not paused and not emp.get("paused")
                    and emp.get("work_state") == "idle" and leisure_items)
            if rest and (not desk or phase < 30):
                start = (cycle if desk else (tick + seed) // (17 + seed % 7)) + seed
                start %= len(leisure_items)
                chosen = next((it for it in leisure_items[start:] + leisure_items[:start]
                               if it["id"] not in taken and free(anchor(it))
                               and all(abs(anchor(it) - x) >= .82 for x in reserved_x)), desk)
                if chosen and desk and chosen is not desk:
                    emp["break_label"] = {"sofa": "小憩", "coffee_bar": "喝咖啡", "bookshelf": "阅读",
                                          "whiteboard": "整理思路", "water_cooler": "取水",
                                          "window": "看窗外", "plant": "休息"}[chosen["kind"]]
            if chosen:
                taken.add(chosen["id"])
                x = anchor(chosen)
            else:
                points = [i + 0.5 for i in range(rm["slots"])]
                preferred = points[seed % len(points)]
                x = min(points, key=lambda p: abs(p - preferred) if free(p) else 1000)
                if not free(x):
                    # 拥挤时缓存每个候选点的最近距离，后续只需计入新站位。
                    if not gaps:
                        gaps = {i / 10: min(abs(i / 10 - q) for q in occupied)
                                for i in range(4, rm["slots"] * 10 - 3)}
                    x = max(gaps, key=gaps.get)
            for point, distance in gaps.items():
                gaps[point] = min(distance, abs(point - x))
            occupied.append(x)
            seated = bool(chosen and (chosen["work"] or chosen["kind"] == "sofa"))
            emp["slot_x"] = round(x, 2)
            emp["flip"] = bool(chosen and chosen["flip"])
            emp["active_facility"] = chosen["id"] if chosen else ""
            emp["pose"] = _pose_for(emp, seated)
            if chosen and not active and not chosen["work"] and emp["pose"] == "stand_idle":
                emp["pose"] = {
                    "window": "back", "whiteboard": "stand_write", "bookshelf": "stand_read",
                    "coffee_bar": "stand_coffee", "water_cooler": "stand_water",
                }.get(chosen["kind"], emp["pose"])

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


def office_artifacts(desk, room_id, offset=0):
    """按当前入驻人员查询成果目录，内容仍经原任务详情读取。"""
    require(type(offset) is int and offset >= 0, "无效的成果页码")
    building = load(desk.folder)
    require(find_room(building, room_id)[1] is not None, "房间不存在")
    members = [r["id"] for r in board.load(desk.folder)["rooms"] if not r.get("portal") and
               (room_id == "director" or building["assignments"].get(r["id"], {}).get("room") == room_id)]
    if not members:
        return dict(rows=[], more=False)
    with desk.tasks.open() as db:
        rows = db.execute(
            "SELECT task,room,name,version,status FROM artifacts WHERE room IN ("
            + ",".join("?" for _ in members) + ") ORDER BY stamp DESC,rowid DESC LIMIT 21 OFFSET ?",
            [*members, offset]).fetchall()
    return dict(rows=[dict(zip(("task", "room", "name", "version", "status"), row))
                      for row in rows[:20]], more=len(rows) > 20)


def office_replay(desk, task_id):
    """回放只读取时间线和节点关系，不调度、续办或写入任务。"""
    with desk.tasks.open() as db:
        if not task_id:
            rows = db.execute("SELECT id FROM tasks WHERE EXISTS "
                              "(SELECT 1 FROM timeline WHERE task=tasks.id) ORDER BY updated DESC LIMIT 100").fetchall()
            return [dict(id=k, title=str((desk.states.get(k) or {}).get("title") or k[:10])[:72]) for k, in rows]
        snapshot = db.execute("SELECT snapshot FROM tasks WHERE id=?", (task_id,)).fetchone()
        require(snapshot, "任务不存在或已归档")
        nodes = {n["id"]: n for n in json.loads(snapshot[0])["nodes"]}
        events = []
        for room, actor, kind, summary, ref, stamp in db.execute(
                "SELECT room,actor,kind,summary,ref,stamp FROM timeline WHERE task=? ORDER BY stamp,rowid", (task_id,)):
            node = nodes.get(ref, {})
            target = ""
            if kind == "delivered" and actor:
                room, target = actor, room
            elif kind == "progress_report":
                room, target = node.get("target") or room, room
            elif kind in ("subtask_done", "branch_done"):
                target = node.get("source", "")
            elif kind in ("delegated", "dispatched", "batch_dispatched"):
                target = node.get("target", "")
            events.append(dict(room=room, actor=actor, kind=kind, summary=summary[:240], stamp=stamp, target=target))
        return events


def _seat_meetings(building, employees, meetings):
    """只投影参会位置。工位、部门汇总与群发名单始终按常驻关系计算。"""
    people = {e["id"]: e for e in employees if e["room_id"]}
    halls = [(rm, it) for _, rm in all_rooms(building) for it in rm["items"]
             if it["kind"] == "meeting_table" and not it.get("work")]
    occupied = {}
    for emp in people.values():
        occupied.setdefault(emp["room_id"], []).append(emp["slot_x"])
    for meeting, (room, table) in zip(meetings, halls):
        rid = room["id"]
        meeting["room_id"] = rid
        used = occupied.setdefault(rid, [])
        middle = table["slot"] + table["span"] / 2
        # 从桌子两端向外排，满座或同时参加其他会议的成员留在原位。
        seats = [middle + sign * (.9 + n) for n in range(2) for sign in (-1, 1)]
        for ident in meeting["participants"]:
            emp = people.get(ident)
            if (not emp or "visit" in emp or emp["needs_attention"] or emp.get("paused")
                    or emp["busy"] or emp.get("task_id") or emp.get("attention_kind")):
                continue
            x = next((x for x in seats if .45 <= x <= room["slots"] - .45
                      and all(abs(x - other) >= .82 for other in used)), None)
            if x is None:
                break
            used.append(x)
            emp["visit"] = dict(room_id=rid, slot_x=x, flip=x > middle, pose="stand_talk",
                                active_facility=table["id"])


def _daily_walks(building, employees, participants, now=None):
    """日常视图使用独立的临时站位，工作视图与部门名单不受影响。"""
    tick = int(time.time() if now is None else now)
    rooms = {rm["id"]: rm for _, rm in all_rooms(building)}
    destinations = [rid for rid, rm in rooms.items() if rid != "director"
                    and rm.get("name") != "主管办公室" and not rm.get("locked")]
    occupied = {rid: [] for rid in rooms}
    for emp in employees:
        emp.pop("outing", None)
        if emp["room_id"] in rooms:
            occupied[emp["room_id"]].append(emp["slot_x"])
        if emp.get("visit"):
            occupied[emp["visit"]["room_id"]].append(emp["visit"]["slot_x"])
    for emp in sorted(employees, key=lambda e: e["id"]):
        home = emp["room_id"]
        if (home not in rooms or emp["id"] in participants or emp.get("visit") or emp.get("paused")
                or emp["busy"] or emp.get("task_id") or emp.get("attention_kind") or emp["needs_attention"]
                or emp["work_state"] != "idle" or emp.get("break_label")):
            continue
        seed = int.from_bytes(emp["id"].encode("utf8"), "little") % 65521
        turn = (tick + seed * 13) // (14 + seed % 7)
        # 回到本职位置后再出发。同一时间只占一个临时位置，避免往返时迎面重叠。
        if turn % 2 == 0:
            continue
        others = [rid for rid in destinations if rid != home]
        away = turn % 4 == 3 and others
        if away:
            start = (seed + turn // 4) % len(others)
            others = others[start:] + others[:start]
        for rid in (others if away else []) + [home]:
            slots = rooms[rid]["slots"]
            choices = [i + .5 for i in range(slots)]
            offset = (seed + turn // 2) % slots
            choices = choices[offset:] + choices[:offset]
            x = next((p for p in choices if all(abs(p-q) >= .9 for q in occupied[rid])), None)
            if x is None:
                continue
            occupied[rid].append(x)
            emp["outing"] = dict(room_id=rid, slot_x=x, flip=x > slots / 2,
                                 pose="stand_idle", active_facility="")
            break


def _daily_outfits(building, employees, participants, now=None):
    """实时快照只投影已获准的套装，不保存穿着、占用工位或触发写盘。"""
    wardrobe = building['wardrobe']
    if not wardrobe['suits'] or not any(p.get('rotation') for p in wardrobe['people'].values()):
        return
    if not any(it['kind'] == 'wardrobe' for _, room in all_rooms(building) for it in room['items']):
        return
    local = time.localtime(time.time() if now is None else now)
    # 凌晨仍沿用前一晚，不在零点或跨年时换第二套。
    day = date(*local[:3]).toordinal() - int(local.tm_hour < 6)
    night = local.tm_hour < 6 or local.tm_hour >= 20
    suits = {row['name']: (i, row['clothes']) for i, row in enumerate(wardrobe['suits'])}
    for emp in employees:
        eid = emp['id']
        prefs = wardrobe['people'].get(eid, {})
        rotation = prefs.get('rotation')
        if (not rotation or prefs.get('rotation_paused') or not emp.get('room_id') or emp.get('paused')
                or emp.get('attention_kind') or emp.get('needs_attention')):
            continue
        if eid in participants:
            scene = 'meeting'
        elif emp.get('busy') or emp.get('task_id'):
            scene = 'work'
        else:
            scene = 'night' if night and rotation.get('night') else 'daily'
        hidden = set(prefs['hidden'])
        choices = []
        for name in rotation.get(scene, []):
            if name not in suits:
                continue
            idx, clothes = suits[name]
            if not any(f'{part}:{key}' in hidden for part, key in clothes.items()):
                choices.append(idx)
        if choices:
            pick = (day + crc32(eid.encode('utf-8'))) % len(choices)
            emp['outfit'] = dict(scene=scene, suit=choices[pick])


def _collaboration(desk):
    with desk.tasks.open() as db:
        events = db.execute("SELECT rowid,room,kind,ref,actor,task FROM timeline ORDER BY rowid DESC LIMIT 24").fetchall()
        meetings = db.execute("SELECT id,topic,host,participants FROM meetings WHERE status='执行中' "
                              "ORDER BY created,id LIMIT 8").fetchall()
        # 使用任务和节点共同匹配送达回执，等待链移除后仍能确定交付方向。
        signals = []
        for seq, room, kind, ref, actor, task in reversed(events):
            sender = actor if kind == "delivered" else ""
            target = ""
            if ref and kind in ("subtask_done", "branch_done", "progress_report", "delegated"):
                receipt = db.execute("SELECT actor,room FROM timeline WHERE ref=? AND kind='delivered' "
                                     "AND task=? ORDER BY rowid DESC LIMIT 1", (ref, task)).fetchone()
                if receipt:
                    source, dest = receipt
                    if kind == "progress_report":
                        sender, target = dest, room
                    else:
                        target = dest if kind == "delegated" else source
            signals.append(dict(seq=seq, room=room, kind=kind, ref=ref, sender=sender, target=target, task=task))
    return dict(events=signals,
                meetings=[dict(id=i, topic=t[:60], host=h, participants=json.loads(p)) for i,t,h,p in meetings])


def live_snapshot(hub, key="default", building=None):
    """轻量高频实时状态快照，不含静态家具拓扑。"""
    desk = hub.desk(key)
    graph = board.load(desk.folder)
    building = building or load(desk.folder)
    employees, attention_items = _collect_employee_states(hub, desk, graph)
    # 只遍历在职人员并写入本轮人员快照，离职人员的旧分配自然跳过。
    collaboration = _collaboration(desk)
    meetings = collaboration["meetings"]
    participants = {ident for m in meetings for ident in m["participants"]}
    now = time.time()
    room_summaries, unassigned_ids = _place_in_building(
        building, employees, now=now, paused=desk.paused, participants=participants)
    if meetings and not desk.paused:
        _seat_meetings(building, employees, meetings)
    if not desk.paused:
        _daily_walks(building, employees, participants, now)
        _daily_outfits(building, employees, participants, now)
    unread = desk.tasks.unread(graph)
    return {
        "canvas": key,
        "edit_revision": building["edit_revision"],
        "board_revision": graph.get("revision", 0),
        "employees": employees,
        "unassigned_ids": unassigned_ids,
        "room_summaries": room_summaries,
        "collaboration": collaboration,
        "attention_items": attention_items,
        "attention_count": len(attention_items),
        "unread": unread,
        "paused": bool(desk.paused),
    }


def building_payload(hub, key="default", building=None):
    """完整排练楼数据（静态结构 + 目录 + 实时快照）。"""
    desk = hub.desk(key)
    building = building or load(desk.folder)
    live = live_snapshot(hub, key, building)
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
