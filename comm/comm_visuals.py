# -*- coding: utf-8 -*-
"""小屋第一人称场景「立绘」、角色立牌缓存、相对方位计算、自动抠图与 AI 偏移校准。"""

from __future__ import annotations

import datetime
import hashlib
import json
import math
import os
import re
import struct
import time
import uuid
import zlib

import ai_assist
from .room_materials import palette, material_notes
from .room_space import (room_side, ISO, SURFACES, spatial_item, surface, height as furniture_height,
                         choice, poses, blocks_floor)
from .room_perspective import (Camera, HALF_FOV, NEAR, ROOM_M as _ROOM_M, build_parts, visible_columns,
                              furniture_direction, part_colors)

LAMP_MODES = ("off", "lamp", "ceiling")
LAMP_LABELS = {
    "off": "关灯",
    "lamp": "台灯",
    "ceiling": "大灯",
}
LIGHT_PHASE_LABELS = {
    "dawn": "清晨",
    "day": "白昼",
    "dusk": "黄昏",
    "night": "夜晚",
}
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
_EXT_BY_MIME = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/webp": ".webp",
    "image/gif": ".gif",
}


def infer_room_light(ambience: str = "", hour: int | None = None) -> str:
    """旧调用可继续传入描述；光照仅由时钟确定。"""
    from .room_time import phase_at
    return phase_at(hour)


def resolve_light_key(light: str, lamp_mode: str = "off") -> str:
    """白昼/清晨/黄昏强制关灯，仅夜晚区分 off / lamp / ceiling。"""
    phase = str(light or "day").strip().lower()
    if phase not in ("dawn", "day", "dusk", "night"):
        phase = "day"
    if phase != "night":
        return phase
    lm = str(lamp_mode or "off").strip().lower()
    if lm not in LAMP_MODES:
        lm = "off"
    return f"night_{lm}"


def effective_lamp_mode(light: str, lamp_mode: str = "off") -> str:
    """白天与黄昏返回 'off'；夜晚返回有效灯效档位。"""
    if str(light or "").strip().lower() != "night":
        return "off"
    lm = str(lamp_mode or "off").strip().lower()
    return lm if lm in LAMP_MODES else "off"


def sibling_light_key(light_key: str) -> str:
    """台灯与大灯之间优先互相派生以锁定构图和人物姿态。"""
    if light_key == "night_lamp":
        return "night_ceiling"
    if light_key == "night_ceiling":
        return "night_lamp"
    return ""


def pose_bucket(position: str = "", activity: str = "") -> str:
    """将位置与活动归纳为稳定可复用的姿态桶。"""
    act = str(activity or "")
    pos = str(position or "")
    if any(k in act for k in ("弹琴", "演奏", "钢琴")):
        return "playing_piano"
    if any(k in act for k in ("阅读", "看书", "共读", "翻阅")):
        return "reading"
    if any(k in act for k in ("睡眠", "睡觉", "小憩", "躺")):
        return "resting_bed"
    if any(k in pos for k in ("钢琴", "琴")):
        return "playing_piano"
    if any(k in pos for k in ("椅", "凳")):
        return "sitting_chair"
    if any(k in pos for k in ("沙发",)):
        return "lounging_sofa"
    if any(k in pos for k in ("床",)):
        return "resting_bed"
    if any(k in pos for k in ("桌", "书桌")):
        return "at_table"
    if any(k in pos for k in ("窗",)):
        return "by_window"
    if any(k in pos for k in ("墙",)):
        return "by_wall"
    if any(k in pos for k in ("门",)):
        return "by_door"
    return "standing"


def outfit_digest(visible_outfit_text: str) -> str:
    return hashlib.sha1(str(visible_outfit_text or "").encode("utf-8")).hexdigest()[:10]


def room_layout_digest(room: dict) -> str:
    """对房间布局（风格、地板色调、所有家具坐标/旋转/墙面）生成稳定指纹，装修后即失效旧缓存。"""
    layout = (room or {}).get("layout") if isinstance(room, dict) else None
    if not isinstance(layout, dict):
        return ""
    items = []
    for it in layout.get("items") or []:
        if not isinstance(it, dict):
            continue
        items.append({
            "t": str(it.get("token") or ""),
            "label": str(it.get("label") or ""),
            "k": str(it.get("kind") or ""),
            "x": round(float(it.get("x") or 0.0), 3),
            "y": round(float(it.get("y") or 0.0), 3),
            "w": round(float(it.get("w") or 0.0), 3),
            "h": round(float(it.get("h") or 0.0), 3),
            "r": int(it.get("rot") or 0) % 360,
            "wl": str(it.get("wall") or ""),
            "space": it.get("space"),
        })
        if it.get("slots"):
            items[-1]["slots"] = it["slots"]
    items.sort(key=lambda d: (d["t"], d["k"], d["x"], d["y"]))
    payload = {
        "style": str(layout.get("style") or "room"),
        "tone": str(layout.get("floor_tone") or "wood"),
        "colors": palette(layout),
        "items": items,
    }
    if room_side(layout) != _ROOM_M:
        payload['room_m'] = room_side(layout)
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha1(raw).hexdigest()[:12]


# 房间平面使用归一化坐标，高度用米。简化包围盒与等距图共用占地范围。



def _label(it):
    return str(it.get("label") or str(it.get("token") or "").strip("[]")).strip()


def _bounds(it):
    x, y = float(it.get("x", .5)), float(it.get("y", .5))
    w, h = max(.002, float(it.get("w") or 0) / 2), max(.002, float(it.get("h") or 0) / 2)
    return max(0, x-w), min(1, x+w), max(0, y-h), min(1, y+h)


def _items(room):
    return [spatial_item(it) for it in ((room.get("layout") or {}).get("items") or [])
            if isinstance(it, dict) and _label(it)]


def _standing_point(items, x, y, gap=.04):
    """选择最近可站立点，给家具及墙面预留人物半径。"""
    boxes = [(l-gap, r+gap, t-gap, b+gap) for it in items
             if blocks_floor(it)
             for l, r, t, b in [_bounds(it)]]
    def free(a, b):
        return gap <= a <= 1-gap and gap <= b <= 1-gap and not any(
            l < a < r and t < b < bot for l, r, t, bot in boxes)
    x, y = max(gap, min(1-gap, x)), max(gap, min(1-gap, y))
    if free(x, y):
        return x, y
    xs = {x, gap, 1-gap}
    ys = {y, gap, 1-gap}
    for l, r, t, b in boxes:
        xs.update((l, r))
        ys.update((t, b))
    points = sorted(((a-x)**2 + (b-y)**2, a, b) for a in xs for b in ys)
    for _, a, b in points:
        if free(a, b):
            return a, b
    return x, y


def _location(items, label):
    hit = next((it for it in items if _label(it) == label), None)
    if not hit and label in ("门边", "门", "门口"):
        return next((it for it in items if it.get("kind") == "door"), None)
    return hit


def actor_positions(room, positions):
    """地图、立牌与镜头共用落点。优先保留观察者的位置，同点角色按固定顺序分开。"""
    items = _items(room)
    gap = .04 * _ROOM_M / room_side(room.get('layout'))
    assigned = room.get('_visual', {}).get('seats', {})
    placed = {aid: (*xy, _item_anchor(room, positions[aid])[2])
              for aid, xy in assigned.items() if aid in positions}
    for aid, pose in room.get('_visual', {}).get('floor', {}).items():
        if aid in positions and aid not in placed and positions[aid] == pose['label']:
            x, y = pose['xy']
            if all(math.hypot(max(l-x,0,x-r),max(t-y,0,y-b)) >= gap-1e-9
                   for it in items if blocks_floor(it) for l,r,t,b in [_bounds(it)]):
                placed[aid] = (x, y, 'standing')
    for aid in sorted(positions, key=lambda key: (key != "user", key)):
        if aid in placed:
            continue
        label = positions[aid]
        x, y, kind = _item_anchor(room, label)
        seat = _location(items, label) or {}
        if (room.get('_visual', {}).get('standing', {}).get(aid) == label
                or any(s.get('type') == 'seat' for s in seat.get('slots', []))
                or any(positions.get(k) == label for k in assigned)):
            x, y = _standing_point(items, x, y, gap)
            kind = 'standing'
        def clear(a, b):
            return all(math.hypot(a-u, b-v) >= 1.95*gap for u, v, _ in placed.values())
        if not clear(x, y):
            seat = _location(items, label) or {}
            capacity = seat.get("space", {}).get("capacity", 6)
            used = sum(positions[who] == label and point[2] == kind for who, point in placed.items())
            if kind in ("bed", "sofa") and used < capacity:
                l, r, t, b = _bounds(seat)
                horizontal = furniture_direction(seat)[1] != 0
                candidates = [(x+d, y) if horizontal else (x, y+d) for d in (.08, -.08, .16, -.16)]
                spot = next(((a, c) for a, c in candidates
                             if l+.018 <= a <= r-.018 and t+.018 <= c <= b-.018 and clear(a, c)), None)
            else:
                spot = None
            if spot is None:
                # 从前方向两侧搜索，避开墙体、家具和已分配的人物。
                for radius in (.16, .24, .32, .48):
                    for step in (0, 1, -1, 2, -2, 3, -3, 4, -4, 5, -5, 6):
                        angle = step*math.pi/6
                        a, c = _standing_point(items, x+radius*math.sin(angle), y-radius*math.cos(angle), gap)
                        if clear(a, c):
                            spot = a, c
                            break
                    if spot:
                        break
                kind = "standing"
            x, y = spot or (x, y)
        placed[aid] = (x, y, kind)
    return placed


def map_anchor(point, item=None):
    x, y, kind = point
    z = {"chair":22, "bed":30, "sofa":20}.get(kind, 4)
    if item and item.get("space") and kind in ("chair","sofa","bed"):
        z = surface(item)*ISO["pixelsPerMetre"]
    return {"x": x, "y": y, "z": z}


def _item_anchor(room: dict, label: str) -> tuple[float, float, str]:
    """座位保留座面中心，其他交互点在家具外侧。"""
    items = _items(room)
    hit = _location(items, label)
    gap = .04 * _ROOM_M / room_side(room.get('layout'))
    if not hit:
        return (*_standing_point(items, .5, .56, gap), "center")
    x, y = float(hit["x"]), float(hit["y"])
    kind = hit.get("kind", "custom")
    if kind in ("chair", "sofa", "bed"):
        if "space" in hit:
            from .room_objects import local_point
            return (*local_point(hit, hit["space"]["anchor"]), kind)
        return x, y + (min(.03, hit.get("h", 0)/3) if kind == "bed" else 0), kind
    l, r, t, b = _bounds(hit)
    wall = hit.get("wall")
    if wall == "west":
        x = r + .09
    elif wall == "east":
        x = l - .09
    elif wall == "south":
        y = t - .09
    elif wall == "north":
        y = b + .09
    else:
        dx, dy = _facing_from_rot(hit.get("rot", 0))
        x += dx * ((r-l)/2 + .09)
        y += dy * ((b-t)/2 + .09)
    # 书桌椅、钢琴凳会占据正前方，走近时应站在工作面侧前方，而非椅背外。
    if kind in ('desk', 'piano'):
        fx, fy = furniture_direction(hit)
        for other in items:
            if other.get('kind') != 'chair':
                continue
            l2, r2, t2, b2 = _bounds(other)
            if l2-.04 < x < r2+.04 and t2-.04 < y < b2+.04:
                ends = [(l2-.045, y), (r2+.045, y)] if fy else [(x, t2-.045), (x, b2+.045)]
                x, y = min((_standing_point(items, *p, gap) for p in ends),
                           key=lambda p: math.hypot(p[0]-x, p[1]-y))
                break
    return (*_standing_point(items, x, y, gap), kind)


def _facing_from_rot(rot: int) -> tuple[float, float]:
    """rot=0 朝南(+y), 90 朝西(-x), 180 朝北(-y), 270 朝东(+x)。"""
    r = int(rot or 0) % 360
    if r == 90:
        return (-1.0, 0.0)
    if r == 180:
        return (0.0, -1.0)
    if r == 270:
        return (1.0, 0.0)
    return (0.0, 1.0)


def room_poses(room, position, *, actor="user"):
    visual = room.get('_visual', {})
    if visual:
        positions = dict(visual.get('seat_labels', {}))
        positions[actor] = position
        if actor_positions(room, positions)[actor][2] == 'standing':
            return ()
    return poses(_location(_items(room), position) or {})


def placed_geometry(room, dropped):
    """落物使用同一支撑面与地图坐标；同处物品横向分开，溢出后逐层叠放。"""
    items = _items(room)
    counts = {}
    result = []
    for obj in [*dropped, *room.get('_visual', {}).get('placed', [])]:
        pos = obj.get("position")
        if obj.get('xy'):
            x, y = obj['xy']
            n = counts.get((x, y), 0)
            counts[x, y] = n + 1
            base = obj['elevation'] + (.32 if obj.get('hung') else .09)*n
            result.append(dict(obj, anchor=dict(x=x, y=y, z=4+base*50), base=base,
                               radius=.023, support=obj['elevation']))
            continue
        it = _location(items, pos) or {}
        if not it and pos != "房间中央" and not obj.get('object_type'):
            continue
        z = 0 if obj.get('object_type') else surface(it)
        x, y, _ = _item_anchor(room, pos)
        key = _label(it) or pos
        n = counts.get(key, 0)
        counts[key] = n+1
        if z:
            fx, fy = furniture_direction(it)
            w, h = it["w"], it["h"]
            along = abs(fx)*w+abs(fy)*h
            across = abs(fy)*w+abs(fx)*h
            depth = .21*along if it["kind"] == "bed" else .17*along
            offset = (1 if n%2 == 0 else -1)*.265*across
            x = it["x"] + fx*depth - fy*offset
            y = it["y"] + fy*depth + fx*offset
            size = min(.03, .2*min(w,h))
        else:
            size = .03
            dx, dy = .5-x, .52-y
            length = max(.001, math.hypot(dx,dy))
            dx, dy = dx/length, dy/length
            shift = .04 if n%2 else -.04
            x, y = _standing_point(items, x+.115*dx-shift*dy, y+.115*dy+shift*dx)
        base = z + .09*(n//2)
        result.append(dict(obj, anchor={"x":x, "y":y, "z":4+base*50},
                           base=base, radius=size, support=z))
    return result


def furniture_boxes(items, skip=None):
    """第一人称与局部姿态图共享同一套家具几何入口。"""
    boxes = []
    for i, it in enumerate(items):
        k = it.get("kind")
        if k == "wall" or it is skip:
            continue
        bottom = {"window": .18 if "落地" in _label(it) else .78, "board": 1.15}.get(k, 0.)
        boxes.append((f"i{i}", _bounds(it), bottom, furniture_height(it)))
        if k == "desk":
            l, r, t, b = _bounds(it)
            x, y = it["x"], it["y"]
            boxes.append((f"book{i}", (x-.045, x+.035, y-.025, y+.032), .765, .79))
            boxes.append((f"lamp{i}", (l+.032, l+.064, t+.02, t+.052), .765, 1.28))
    return boxes


def _viewer_eye(items, anchor, ux, uy, kind, pose, *, keep_slot=False):
    """由支撑面推算自然眼点。座面高度差只加一次，不叠加骨架锚点自身的 z。"""
    height = {"chair": 1.15, "piano": 1.15, "bed": 1.17, "sofa": 1.05}.get(kind, 1.60)
    lift = surface(anchor) - SURFACES[kind] if kind in ("chair", "sofa", "bed") else 0.
    height += lift
    if pose in ("lean", "recline"):
        height -= .09 if pose == "lean" else .18
    if pose == "lie" or (keep_slot and kind == 'bed' and pose == 'recline'):
        bx, by = furniture_direction(anchor)
        l, r, t, b = _bounds(anchor)
        length = abs(bx)*(r-l) + abs(by)*(b-t)
        # 生图沿用居中构图；实际床位仅沿纵轴移到枕头，保留多人床上的横向偏移。
        shift = (.34 if pose == 'lie' else .20)*length
        if not keep_slot or bx:
            ux = (l+r)/2 - bx*shift
        if not keep_slot or by:
            uy = (t+b)/2 - by*shift
        if pose == 'lie':
            height = .97 + lift
    # 异常布局中的实体若占据眼点，先移到相邻空地，避免镜头从柜内向外看。
    if any(it is not anchor and blocks_floor(it) and furniture_height(it) >= height
           and l < ux < r and t < uy < b for it in items for l,r,t,b in [_bounds(it)]):
        ux, uy = _standing_point(items, ux, uy)
    return (ux, uy, height), lift


def _natural_view(items, anchor, ux, uy, kind, reclining):
    """无主动注视、无人体入镜修正时的基本取景。"""
    desk = None
    choices = []
    fx, fy = 0., -1.
    pitch = 6.
    close = False
    aim = "fixed forward view"
    if reclining:
        fx, fy = furniture_direction(anchor)
        pitch = 16.
        aim = "reclining on the pillow, looking along the mattress toward the foot of the bed"
    elif kind == "chair":
        fx, fy = furniture_direction(anchor)
    elif kind == "sofa":
        fx, fy = furniture_direction(anchor)
        aim = "seated facing out from the sofa backrest"
    elif kind in ("bed", "door", "wall"):
        d = math.hypot(.5-ux, .52-uy)
        if d > .001:
            fx, fy = (.5-ux)/d, (.52-uy)/d
        aim = "inward view"
    elif anchor:
        d = math.hypot(anchor["x"]-ux, anchor["y"]-uy)
        if d > .001:
            fx, fy = (anchor["x"]-ux)/d, (anchor["y"]-uy)/d
    if kind == "chair":
        for it in items:
            if it.get("kind") not in ("desk", "table"):
                continue
            dx, dy = it["x"]-ux, it["y"]-uy
            d = math.hypot(dx, dy)
            if .02 < d <= .34 and dx*fx + dy*fy > d*.5:
                choices.append((d, it))
        if choices:
            d, desk = min(choices, key=lambda pair: pair[0])
            fx, fy = (desk["x"]-ux)/d, (desk["y"]-uy)/d
            pitch, close = 21., True
    elif anchor and kind not in ("bed", "sofa", "door", "wall"):
        pitch = {"desk": 30., "piano": 25., "window": 0., "table": 30.}.get(kind, 6.)
        close = True
        if kind in ("desk", "table"):
            desk = anchor

    return (fx, fy), pitch, desk, close, aim


def _scene_parts(room, items, dropped, *, skip=None, actors=None, actor_seats=None):
    """先建完整简模，再由调用方决定是否裁剪。只有生图路径附加人物和门边取景特例。"""
    boxes = furniture_boxes(items, skip=skip)
    for aid, (x, y, k) in (actors or {}).items():
        top = {"bed": 1.1, "chair": 1.3, "sofa": 1.2, "piano": 1.3}.get(k, 1.72)
        boxes.append(("a"+aid, (x-.04,x+.04,y-.04,y+.04), .45, top))
    boxes.extend(_object_boxes(room, dropped))
    return build_parts(boxes, items, room.get("layout") or {}, bool(room.get("desk_items")), actor_seats or {},
                       dropped=dropped)


def _object_boxes(room, dropped):
    boxes = []
    for i, obj in enumerate(dropped):
        x, y, size, z = obj["anchor"]["x"], obj["anchor"]["y"], obj["radius"], obj["base"]
        boxes.append((f"d{i}", (x-size,x+size,y-size,y+size), z, z+(.30 if obj.get('hung') else .09)))
    for i, light in enumerate(room.get('_visual', {}).get('switches', [])):
        x, y, z = light['x'], light['y'], light['z']
        boxes.append((f"bulb{i}:{light.get('level', 2)}", (x-.017, x+.017, y-.017, y+.017), z, z+.29))
    return boxes


def live_room_camera(room: dict, user: dict, *, items=None) -> dict:
    """单独计算自然眼点，走动回执和换姿不必重新构建整间屋子。"""
    if items is None:
        items = _items(room)
    loc = user['location']
    ux, uy = user['anchor'][:2]
    pose = user['posture']
    if loc['kind'] == 'support':
        anchor = next((it for it in items if it.get('id') == loc['furniture_id']), None)
        if not anchor or pose not in poses(anchor):
            raise ValueError('座位已变化')
        kind = anchor['kind']
    elif loc['kind'] == 'floor' and pose == 'stand':
        kind, anchor = 'standing', {}
    else:
        raise ValueError('无法确定当前视点')
    eye, _ = _viewer_eye(items, anchor, ux, uy, kind, pose, keep_slot=True)
    # 旧标签只有位置，骨架朝向并非行走方向。仅恢复取景锚点，不改变站立眼高或落点。
    if kind == 'standing':
        kind = user.get('map_kind', 'center')
        if kind not in ('standing', 'center'):
            anchor = _location(items, user.get('position')) or {}
    forward, pitch, _, _, _ = _natural_view(items, anchor, eye[0], eye[1], kind, pose == 'lie')
    if kind == 'standing':
        forward = user['facing']
    elif pose in ('lean', 'recline'):
        forward, pitch = furniture_direction(anchor), (9. if pose == 'recline' else 1.)
    if (user.get('work') or {}).get('kind') == 'piano':
        forward, pitch = user['facing'], 25.
    return dict(eye=eye, forward=forward, pitch=pitch)


def live_room_scene(room: dict, user: dict, drops, phase: str, lamp: str, *, cache=None, known=None) -> dict:
    """只保留当前房间的固定简模；新画布总取全量，之后拾放只传活动部件，换光补传面色。"""
    items = _items(room)
    camera = live_room_camera(room, user, items=items)
    dropped = placed_geometry(room, drops)
    layout = room.get('layout') or {}
    desk = bool(room.get('desk_items'))
    lights = room.get('_visual', {}).get('switches', [])
    lamp = effective_lamp_mode(phase, lamp)

    def stamp(*values):
        return hashlib.sha256(json.dumps(values, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:24]

    # 不能复用生图的近似布局签名：这里须区分精确坐标、排列顺序与设施 ID。
    geometry = stamp(room.get('id'), layout, desk)
    lighting = stamp(geometry, phase, lamp, lights)
    if cache is None:
        cache = {}
    if cache.get('geometry') != geometry:
        cache.clear()
        cache.update(room=room.get('id'), geometry=geometry,
                     fixed=build_parts(furniture_boxes(items), items, layout, desk, {}))
    fixed = cache['fixed']
    moving = build_parts(_object_boxes(room, dropped), items, layout, False, {}, dropped=dropped, include_shell=False)
    def face_rgb(stream, parts):
        return [[int.from_bytes(c, 'big') for c in next(stream)] for _ in parts]

    if cache.get('lighting') != lighting:
        colors = part_colors(fixed + moving, phase, lamp)
        cache.update(lighting=lighting, colors=face_rgb(colors, fixed))
    else:
        # 只有灯罩贡献局部光源；物品改变时不必为固定部件再算一次光照。
        sources = tuple(p for p in fixed if p.material == 'light')
        colors = part_colors(moving + sources, phase, lamp)
    dynamic_colors = face_rgb(colors, moving)
    reuse = isinstance(known, dict) and known.get('geometry') == geometry
    parts = moving if reuse else fixed + moving
    face_colors = dynamic_colors if reuse else cache['colors'] + dynamic_colors
    # 部件索引仅在本次建模内有效。共享同一目标的桌腿、抽屉等只发送一次交互标识。
    targets = {}
    for index, item in enumerate(items):
        if not item.get('id') or item['kind'] == 'wall':
            continue
        target = dict(kind='furniture', id=item['id'])
        targets[f'i{index}'] = target
        if item['kind'] == 'desk':
            targets[f'book{index}'] = target
            targets[f'lamp{index}'] = dict(kind='lamp', id=item['id'])
    for index, light in enumerate(lights):
        if light.get('id') and light.get('slot'):
            targets[f"bulb{index}:{light.get('level', 2)}"] = dict(
                kind='switch', id=light['id'], slot_id=light['slot'])
    for index, item in enumerate(dropped):
        if item.get('id'):
            targets[f'd{index}'] = dict(kind='drop', id=item['id'], object_type=item.get('object_type'))
    return dict(room_m=room_side(room.get('layout')), **camera,
                half_fov=HALF_FOV, near=NEAR, targets=targets, fixed_count=len(fixed), reuse=reuse,
                stamps=dict(geometry=geometry, lighting=lighting),
                relight=cache['colors'] if reuse and known.get('lighting') != lighting else None,
                parts=[dict(key=p.key, bounds=p.bounds, color=p.color, material=p.material, colors=faces)
                       for p, faces in zip(parts, face_colors)])


def compute_viewer_pov(room: dict, user_pos: str, occupants: list[dict] | None = None,
                       gaze_target_id: str = "", aspect_ratio: str = "", dropped=(), *, viewer=None, view_mode="auto") -> dict:
    """仅输出当前镜头可见的部分。画外目标不参与默认镜头的选择。"""
    items = _items(room)
    side_m = room_side(room.get('layout'))
    anchor = _location(items, user_pos) or {}
    positions = {o["id"]: o.get("position") or "房间中央" for o in occupants or () if o.get("id")}
    positions["user"] = user_pos
    actors = actor_positions(room, positions)
    ux, uy, kind = actors.pop("user")
    if kind == 'standing':
        anchor = {}
    pose, look = choice(anchor, view_mode)
    reclining = pose == "lie"
    (ux, uy, height), lift = _viewer_eye(items, anchor, ux, uy, kind, pose)
    actor_seats = {}
    for o in occupants or ():
        aid = o.get("id")
        if aid not in actors:
            continue
        x, y, k = actors[aid]
        seat = _location(items, positions[aid]) or {}
        if k == "standing":
            seat = {}
        elif k == "bed" and o.get("lying"):
            ax, ay, _ = _item_anchor(room, positions[aid])
            seat = dict(seat, x=seat["x"]+x-ax, y=seat["y"]+y-ay)
        actor_seats["a"+aid] = (seat, bool(o.get("lying")))
    target = actors.get(gaze_target_id)
    (fx, fy), pitch, desk, close, aim = _natural_view(items, anchor, ux, uy, kind, reclining)
    at_desk = kind == 'chair' and desk is not None
    floor = room.get("_visual", {}).get("floor", {}).get("user")
    if kind == "standing" and floor:
        fx, fy = floor["facing"]
        aim = "standing along the current walking direction"
    # 头部转动不带动身体和家具旋转。
    body_axis = (fx, fy)
    dropped = placed_geometry(room, dropped)
    focus_z = None
    if look.startswith("item/"):
        item = _location(items, look[5:])
        if item:
            target = item["x"], item["y"], item["kind"]
            focus_z = surface(item) or furniture_height(item)*.6
    elif look.startswith("drop/"):
        obj = next((d for d in dropped if str(d.get("id")) == look[5:]), None)
        if obj:
            target = obj["anchor"]["x"], obj["anchor"]["y"], "drop"
            focus_z = obj["base"]+.05
    if target:
        desk, close = None, False
        tx, ty, tk = target
        dist = math.hypot(tx-ux, ty-uy)
        if dist > .001:
            fx, fy = (tx-ux)/dist, (ty-uy)/dist
            z = {"chair": 1.15, "piano": 1.15, "bed": 1.17, "sofa": 1.05}.get(tk, 1.55)
            if focus_z is not None:
                z = focus_z
            elif tk in ("chair","sofa","bed"):
                seat, lying = actor_seats["a"+gaze_target_id]
                if tk == "bed":
                    z = .73 if lying else 1.17
                z += surface(seat)-{"bed":.55,"chair":.495,"sofa":.47}[tk]
            pitch = max(-65., min(85. if focus_z is not None else 48., math.degrees(math.atan2(height-z, max(.35, dist*side_m)))))
        elif focus_z is not None:
            pitch = 75.
        aim = "fixed gaze at the specified bearing"
    if look == "down":
        pitch = 36. if reclining else 68.
        aim = "explicit downward glance from the same eye point"

    elif look == "up":
        pitch, aim = -27., "look up"
    elif look in ("left", "right"):
        angle = math.radians(55 if look == "right" else -55)
        fx, fy = fx*math.cos(angle)-fy*math.sin(angle), fy*math.cos(angle)+fx*math.sin(angle)
        aim = "head turned " + look

    # 坐姿同时保留室内远景与膝上近景。桌前优先保留工作面，注视或低头时服从主动镜头。
    half_fov = HALF_FOV
    if not target and not reclining and look == "auto" and not desk and kind in ("sofa", "chair", "bed"):
        half_fov = 44
        pitch = {"sofa": 32., "chair": 38., "bed": 29.}[kind]

    w, h = map(float, (aspect_ratio or "1:1").split(":"))
    slope = math.tan(math.radians(half_fov)) * w/h
    fov = math.degrees(2*math.atan(slope))
    parts = _scene_parts(room, items, dropped, skip=anchor if kind == 'door' else None,
                         actors=actors, actor_seats=actor_seats)
    camera = Camera((ux, uy, height), (fx, fy), pitch, w/h, half_fov, side_m)
    labels = {}
    if viewer is not None:
        from .room_body import viewer_parts
        offsets = {}
        for hand, aid in viewer.get("targets", {}).items():
            if aid in actors:
                x, y, _ = actors[aid]
                dx, dy = x-ux, y-uy
                offsets[hand] = (dy*body_axis[0]-dx*body_axis[1])/max(.001, math.hypot(dx,dy))
        body, labels = viewer_parts(camera, body_axis, kind, reclining,
                                    dict(viewer, at_desk=at_desk, lift=lift, pose=pose, offsets=offsets))
        parts += body
    seen = visible_columns(camera, parts)
    # 只有自然视角可自动纠正。候选镜头必须改善缺失部位，且不能丢失原本可见的人物。
    if viewer and not target and look == "auto":
        needed = {"self/"+side+"Hand" for side, state in viewer["hands"].items()
                  if state in ("reaching","holding","held","carrying")}
        if not desk and kind in ("bed","chair","sofa"):
            needed.add("i"+str(items.index(anchor)))
            if "self/leftLeg" in labels:
                needed.add("self/leftLeg")
        def missing(columns):
            return {key for key in needed if key not in columns or columns[key][1]-columns[key][0] < 3}

        for tilt in (8, 16):
            if not missing(seen):
                break
            trial = Camera(camera.eye, camera.forward, min(65.,pitch+tilt), camera.aspect, half_fov, side_m)
            sample = visible_columns(trial, parts)
            if missing(sample) < missing(seen) and all(
                    "a"+aid in sample for aid in actors if "a"+aid in seen):
                camera, seen = trial, sample
        pitch = camera.pitch
    visible_parts = tuple(part for part in parts if part.key == "shell" or part.key in seen)

    def side(cols):
        mid = (cols[0]+cols[-1])/2
        return "left" if mid < 24 else "right" if mid > 56 else "center"

    groups = {"left": [], "center": [], "right": []}
    projected = []
    desk_visible = False
    support = ""
    for i, it in enumerate(items):
        cols = seen.get(f"i{i}")
        if not cols:
            continue
        label, k = _label(it), it.get("kind")
        if it is anchor and kind in ("sofa", "chair"):
            # 座面在眼下，中心点没有水平角度，不能当成前方另一件家具。
            seat = "sofa cushion" if kind == "sofa" else "chair seat"
            support = (f"Keep the visible {seat} of 「{label}」 directly beneath the viewer "
                       f"in the lower foreground (x={cols[0]/80:.0%}..{cols[-1]/80:.0%}). "
                       "Do not replace this seat with floor or draw another seat across the room.")
            continue
        if it is not desk:
            groups[side(cols)].append(label)
        l, r, t, b = _bounds(it)
        dx, dy = it["x"]-ux, it["y"]-uy
        angle = math.degrees(math.atan2(-dx*fy + dy*fx, dx*fx + dy*fy))
        depth = (dx*fx + dy*fy) * side_m
        desc = (f"{label} ({k}, {it.get('wall') or 'interior'}, center depth={depth:.2f}m, footprint={r-l:.3f}x{b-t:.3f}, "
                f"top={furniture_height(it):.2f}m, rot={it.get('rot', 0)}°, bearing={angle:+.1f}°, visible x={cols[0]/80:.0%}..{cols[-1]/80:.0%})")
        if abs(angle) > fov/2:
            desc += " cropped edge only; keep center outside frame"
        if it.get("space"):
            desc += f" {it['space']['material']}, support height {surface(it):.2f}m"
        for light in room.get('_visual', {}).get('switches', []):
            if light['id'] == it.get('id'):
                desc += f"; local light on at {light['slot']}, brightness {light.get('level', 2)}/3"
        if k == "desk":
            desc += " wood top 0.76m"
            if f"book{i}" in seen:
                desk_visible = True
                desc += "; one open notebook at center"
            if f"lamp{i}" in seen:
                desc += "; one small lamp on " + side(seen[f"lamp{i}"])
        if k == "window":
            desc += " floor window" if "落地" in label else " sill 0.78m"
            if desk and desk.get("wall") and desk.get("wall") == it.get("wall") and any(
                    row is desk and f"i{j}" in seen for j, row in enumerate(items)):
                axis = "x" if it["wall"] in ("north", "south") else "y"
                if abs(desk[axis]-it[axis]) < .01 and "落地" not in label:
                    desc += f" centered behind 「{_label(desk)}」; sill just above desktop, no tall wall gap"
        projected.append((cols[0]+cols[-1], dx*fx+dy*fy, desc))

    dirs = {aid: side(seen["a"+aid]) if "a"+aid in seen else "out of frame" for aid in actors}
    foreground = "Keep the natural crop and existing occlusion."
    if kind == "bed" and any(it is anchor and f"i{i}" in seen for i,it in enumerate(items)):
        foreground = ("The same bed supporting the viewer continues into the bottom foreground. "
                      "Keep the near bedding and blanket visible, never replace them with floor or add another bed.")
    if desk and any(it is desk and f"i{i}" in seen for i,it in enumerate(items)):
        foreground = f"One 「{_label(desk)}」 in the lower foreground; keep its visible edges fixed."
    return {
        "camera": (f"eye XY=({ux:.3f},{uy:.3f}), forward=({fx:.3f},{fy:.3f}), "
                   f"pitch down={pitch:.1f}°, horizontal FOV={fov:.1f}°, vertical FOV={2*half_fov}°, near=0.08m"),
        "perspective": (camera, visible_parts),
        "viewer_parts": [f"{label} (x={seen[key][0]/80:.0%}..{seen[key][1]/80:.0%})"
                         for key, label in labels.items() if key in seen],
        "reclining": reclining, "pose": pose,
        "eye": (ux, uy, height), "forward": (fx, fy), "pitch": pitch,
        "actor_dirs": dirs, "actor_kinds": {aid: point[2] for aid, point in actors.items()}, "desk_visible": desk_visible,
        "actor_spans": {aid: (cols[0]/80, cols[-1]/80) for aid in actors
                        if (cols := seen.get("a"+aid))},
        "drops": [d for i,d in enumerate(dropped) if f"d{i}" in seen],
        "materials": material_notes(room.get("layout") or {}, items, seen),
        "projection": [desc for _,_,desc in sorted(projected)],
        "facing_label": aim + " / posture " + pose, "foreground": (foreground + " " + support).strip(),
        "eye_level": ("RECLINING" if reclining else "SEATED" if kind in ("chair", "bed", "sofa", "piano") else "STANDING")
                     + (" CLOSE-UP" if close else "") + f" at {height:.2f}m",
        "front": groups["center"], "left": groups["left"], "right": groups["right"],
        "view_mode": "close" if close else "wide",
    }


def _facing_angle_hint(target_pos: str, target_kind: str, dx: float, dy: float) -> str:
    """根据家具类型与相对方向给出适合生图模型的朝向/角度建议。"""
    if target_kind == "standing":
        return "standing beside the furniture in a natural three-quarter view"
    if (target_kind == "chair" or "椅" in target_pos) and "琴凳" not in target_pos:
        return "sitting naturally on the chair, three-quarter 45-degree rear/side view turned slightly toward the desk/room"
    if target_kind == "piano" or "琴" in target_pos:
        return "seated at the piano bench facing the keyboard, three-quarter side-rear view"
    if target_kind == "bed" or "床" in target_pos:
        return "resting comfortably on or beside the bed, natural relaxed posture"
    if target_kind == "sofa" or "沙发" in target_pos:
        return "sitting relaxed on the sofa facing slightly toward the center of the room"
    if target_kind == "window" or "窗" in target_pos:
        return "standing near the window looking partly outside with a side-three-quarter profile"
    if target_kind == "wall" or "墙" in target_pos:
        return "leaning calmly against the wall facing into the room"
    if target_kind == "desk" or "桌" in target_pos:
        return "standing or leaning lightly beside the desk in a three-quarter view"
    dist = math.hypot(dx, dy)
    if dist < 0.14:
        return "close front-facing view looking gently toward the viewer"
    return "natural standing posture facing slightly toward the center of the room"


def compute_relative_directions(room: dict, user_pos: str, occupants: list[dict], *, include_user=False) -> list[dict]:
    """根据房间 layout 坐标计算各角色相对用户的方向、距离与推荐角度。"""
    positions = {o["id"]: o.get("position") or "房间中央" for o in occupants or () if o.get("id")}
    positions["user"] = user_pos
    points = actor_positions(room, positions)
    up = points["user"]
    ux, uy, _uk = up
    out: list[dict] = []
    for occ in occupants or ():
        aid = str(occ.get("id") or "")
        if not aid or (aid == "user" and not include_user):
            continue
        pos = str(occ.get("position") or "房间中央")
        ap = points[aid]
        ax, ay, kind = ap
        dx, dy = ax - ux, ay - uy
        dist_m = round(max(0.4, math.hypot(dx, dy) * room_side(room.get('layout'))), 1)
        if abs(dx) < 0.08 and abs(dy) < 0.08:
            rel_dir = "就在用户身旁"
        else:
            # 在标准平面坐标里：x 右增大，y 下增大（偏门侧）
            horiz = "左" if dx < -0.10 else ("右" if dx > 0.10 else "")
            vert = "前" if dy < -0.10 else ("后" if dy > 0.10 else "")
            rel_dir = f"在用户{horiz}{vert}方" if (horiz or vert) else "在用户近旁"
        out.append({
            "id": aid,
            "name": str(occ.get("name") or aid),
            "position": pos,
            "kind": kind,
            "distance_m": dist_m,
            "rel_dir": rel_dir,
            "dx": round(dx, 3),
            "dy": round(dy, 3),
            "angle_hint": _facing_angle_hint(pos, kind, dx, dy) if aid != "user" or kind != "center" else "standing naturally in isometric three-quarter view",
        })
    return out


# ══════════════ 轻量 PNG 边缘泛洪透明化（零外部依赖，仅用 numpy） ══════════════

def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    if pb <= pc:
        return b
    return c


def _decode_png_rgba(data: bytes):
    """解码 8-bit RGB/RGBA/Grayscale 非隔行 PNG 为 numpy uint8 (H, W, 4)；失败返回 None。"""
    if not data or data[:8] != PNG_MAGIC:
        return None
    try:
        import numpy as np
    except ImportError:
        return None
    pos = 8
    width = height = bit_depth = color_type = interlace = 0
    idat = bytearray()
    while pos + 8 <= len(data):
        length = struct.unpack(">I", data[pos:pos + 4])[0]
        ctype = data[pos + 4:pos + 8]
        chunk = data[pos + 8:pos + 8 + length]
        pos += 12 + length
        if ctype == b"IHDR" and len(chunk) >= 13:
            width, height, bit_depth, color_type, _comp, _flt, interlace = struct.unpack(">IIBBBBB", chunk[:13])
        elif ctype == b"IDAT":
            idat.extend(chunk)
        elif ctype == b"IEND":
            break
    if width <= 0 or height <= 0 or bit_depth != 8 or interlace != 0:
        return None
    if width * height > 12_000_000:
        return None
    bpp = {0: 1, 2: 3, 4: 2, 6: 4}.get(color_type)
    if not bpp:
        return None
    raw = zlib.decompress(bytes(idat))
    stride = width * bpp
    if len(raw) < height * (stride + 1):
        return None
    out = np.zeros((height, width, bpp), dtype=np.uint8)
    prev = np.zeros(stride, dtype=np.uint8)
    offset = 0
    for y in range(height):
        flt = raw[offset]
        row = np.frombuffer(raw, dtype=np.uint8, count=stride, offset=offset + 1).copy()
        offset += stride + 1
        if flt == 1:
            for i in range(bpp, stride):
                row[i] = (int(row[i]) + int(row[i - bpp])) & 0xFF
        elif flt == 2:
            row = ((row.astype(np.int16) + prev.astype(np.int16)) & 0xFF).astype(np.uint8)
        elif flt == 3:
            for i in range(stride):
                a = int(row[i - bpp]) if i >= bpp else 0
                b = int(prev[i])
                row[i] = (int(row[i]) + ((a + b) >> 1)) & 0xFF
        elif flt == 4:
            for i in range(stride):
                a = int(row[i - bpp]) if i >= bpp else 0
                b = int(prev[i])
                c = int(prev[i - bpp]) if i >= bpp else 0
                row[i] = (int(row[i]) + _paeth(a, b, c)) & 0xFF
        prev = row
        out[y] = row.reshape(width, bpp)
    if color_type == 6:
        return out
    rgba = np.empty((height, width, 4), dtype=np.uint8)
    if color_type == 2:
        rgba[:, :, :3] = out
        rgba[:, :, 3] = 255
    elif color_type == 0:
        rgba[:, :, :3] = out[:, :, :1]
        rgba[:, :, 3] = 255
    elif color_type == 4:
        rgba[:, :, :3] = out[:, :, :1]
        rgba[:, :, 3] = out[:, :, 1]
    return rgba


def _encode_png_rgba(rgba) -> bytes:
    height, width, _ = rgba.shape
    raw = bytearray()
    for y in range(height):
        raw.append(0)
        raw.extend(rgba[y].tobytes())

    def chunk(ctype: bytes, payload: bytes) -> bytes:
        crc = zlib.crc32(ctype + payload) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + ctype + payload + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return PNG_MAGIC + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(bytes(raw), 6)) + chunk(b"IEND", b"")


def remove_standee_background(data: bytes, *, tolerance: int = 34, pose: str = "") -> tuple[bytes, bool]:
    """用四角采样 + 边缘泛洪移除纯色/浅底背景并紧裁留白；失败时原样返回 (data, False)。"""
    rgba = _decode_png_rgba(data)
    if rgba is None:
        return data, False
    try:
        import numpy as np
    except ImportError:
        return data, False
    h, w, _ = rgba.shape
    # 若本身已经含有大量透明像素，仅做紧裁
    if float((rgba[:, :, 3] < 200).mean()) > 0.08:
        ys, xs = np.where(rgba[:, :, 3] > 24)
        if len(xs) > 20 and len(ys) > 20:
            pad = max(6, int(min(h, w) * 0.018))
            x0, x1 = max(0, int(xs.min()) - pad), min(w, int(xs.max()) + pad + 1)
            y0, y1 = max(0, int(ys.min()) - pad), min(h, int(ys.max()) + pad + 1)
            rgba = rgba[y0:y1, x0:x1]
        return _encode_png_rgba(rgba), True

    # 在原分辨率按水平连续区段做连通域，避免缩小再放大切穿细小轮廓。
    rgb = rgba[:, :, :3].astype(np.int16)
    border = np.concatenate([rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]])
    bg = np.median(border, axis=0).astype(np.int16)
    noise = np.percentile(np.abs(border-bg).max(axis=1), 95)
    tolerance = min(tolerance, max(9, int(noise)+6))
    near_dist = np.abs(rgb-bg).max(axis=2)
    candidate = near_dist <= tolerance
    full_mask = np.zeros((h, w), dtype=bool)
    # 沿边缘去除背景；坐姿双腿闭合时，中下部也可能有狭长的独立背景缝隙。
    seeds = np.zeros_like(candidate)
    seeds[0] = seeds[-1] = True
    seeds[:, 0] = seeds[:, -1] = True
    check_gap = pose in ("sit", "lean", "stand") and min(w, h) >= 180
    if check_gap:
        seeds[int(.56*h):int(.92*h):8, int(.15*w):int(.85*w):8] = True
    for y, x in zip(*np.where(seeds & candidate)):
        if not candidate[y, x]:
            continue
        stack, runs = [(y, x)], []
        x0 = x1 = x
        y0 = y1 = y
        while stack:
            cy, cx = stack.pop()
            row = candidate[cy]
            if not row[cx]:
                continue
            before, after = row[:cx+1], row[cx:]
            left = 0 if before.all() else cx + 1 - np.argmax(~before[::-1])
            right = w if after.all() else cx + np.argmax(~after)
            row[left:right] = False
            runs.append((cy, left, right))
            x0, x1 = min(x0, left), max(x1, right)
            y0, y1 = min(y0, cy), max(y1, cy)
            for ny in (cy-1, cy+1):
                if 0 <= ny < h:
                    stripe = candidate[ny, left:right]
                    if stripe[0]:
                        stack.append((ny, left))
                    stack.extend((ny, left+i+1) for i in np.flatnonzero(stripe[1:] & ~stripe[:-1]))
        edge_region = x0 == 0 or x1 == w or y0 == 0 or y1 == h-1
        gap = (check_gap and y0 > .51*h and y1 > .76*h and y1-y0 > .075*h
               and y1-y0 > 1.6*(x1-x0) and x1-x0 < .16*w)
        if edge_region or gap:
            for cy, left, right in runs:
                full_mask[cy,left:right] = True
    if not .06 <= float(full_mask.mean()) <= .96:
        return data, False

    out = rgba.copy()
    # 边缘柔化 1px：与背景接近且紧邻透明区的像素半透明过渡
    out[full_mask, 3] = 0
    edge = (~full_mask) & (near_dist <= tolerance + 16)
    edge_nbr = np.zeros((h, w), dtype=bool)
    edge_nbr[1:, :] |= full_mask[:-1, :]
    edge_nbr[:-1, :] |= full_mask[1:, :]
    edge_nbr[:, 1:] |= full_mask[:, :-1]
    edge_nbr[:, :-1] |= full_mask[:, 1:]
    feather = edge & edge_nbr
    if feather.any():
        alpha_f = np.clip((near_dist[feather] - tolerance * 0.6) / max(1.0, float(tolerance + 16 - tolerance * 0.6)), 0.0, 1.0)
        out[feather, 3] = (alpha_f * 255).astype(np.uint8)

    ys, xs = np.where(out[:, :, 3] > 28)
    if len(xs) > 20 and len(ys) > 20:
        pad = max(6, int(min(h, w) * 0.02))
        x0, x1 = max(0, int(xs.min()) - pad), min(w, int(xs.max()) + pad + 1)
        y0, y1 = max(0, int(ys.min()) - pad), min(h, int(ys.max()) + pad + 1)
        out = out[y0:y1, x0:x1]
    return _encode_png_rgba(out), True


# ══════════════ AI 立牌偏移量校准 ══════════════

DEFAULT_STANDEE_OFFSET = {
    "offset_x": 0.0,
    "offset_y": 0.0,
    "scale": 1.0,
    "z_bias": 0.0,
    "flip_x": False,
    "anchor": "bottom_center",
    "reason": "默认锚点居中",
}


_POSE_HINTS = {
    "sit": "MANDATORY SEATED POSE, hips and knees bent about 90 degrees, thighs forward and lower legs down.",
    "lean": "SEATED LEANING BACK, pelvis supported, torso tilted slightly back, bent knees.",
    "recline": "SEMI-RECLINED, back tilted far back, pelvis supported, legs stretched forward.",
    "lie": "LYING FLAT, head, torso and feet aligned horizontally along the support, legs extended.",
}


def standee_material(actor_id: str) -> str:
    """用户立牌样式未变；旧真人、带五官和无材质记录的人设图不再参与显示或派生。"""
    return "plastic-v1" if actor_id == "user" else "character-plastic-v2"


def standee_pose(item, kind, mode="auto"):
    """与第一人称共用可用姿势及默认值，满员后分流到地面的角色保持站立。"""
    if kind == "standing":
        return "stand"
    return choice(spatial_item(item or {}), mode)[0]


def standee_pose_key(kind, position, activity, pose):
    if kind == "standing":
        return "standing"
    return f"pose3:{kind}:{pose}:{pose_bucket(position, activity)}"


def standee_hint(item, pose, fallback):
    if pose == "stand":
        if item and item.get("kind") == "custom":
            return "Standing on the floor beside the object, isometric three-quarter view."
        return fallback
    item = spatial_item(item)
    direction = {(0, 1): "south", (-1, 0): "west", (0, -1): "north", (1, 0): "east"}[furniture_direction(item)]
    if item.get("kind") == "piano":
        return _POSE_HINTS[pose] + " Facing the piano keyboard, isometric side-rear view."
    return (f"{_POSE_HINTS[pose]} Invisible support at {surface(item):.2f} m above floor. "
            f"Legs point {direction} in room coordinates. Isometric view from above. "
            "No standing, no furniture. Ignore poses in appearance references.")


def build_offset_prompt(room: dict, actor_name: str, position: str, activity: str, angle_hint: str, *, anchor=None, pose=None) -> str:
    """让默认聊天/视觉 AI 根据房间截图 + 立牌图输出合理 SVG 偏移参数 JSON。"""
    anchor = anchor or _item_anchor(room, position)
    kind = anchor[2]
    if pose is None:
        pose = standee_pose(_location(_items(room), position), kind)
    if pose in _POSE_HINTS and kind != "piano":
        contact = "躯干与床面接触区域的中心" if pose == "lie" else "臀部下缘与支撑面接触点的中心"
        return (
            f"图一是等距房间，{actor_name} 在「{position}」支撑面锚点。图二是独立人物。目标姿态：{angle_hint}。"
            "先检查图二是否符合目标姿态。不符合时返回 pose_ok=false，禁止用移动冒充正确姿态。"
            f"通过后只在图二原图上定位{contact}，包含图片留白，左上角为(0,0)，右下角为(1,1)，镜像前测量。"
            "scale 是相对96像素站姿高度的比例，坐姿通常约0.8。flip_x 为是否需要水平镜像。只返回 JSON："
            '{"pose_ok":true,"contact_x":0.5,"contact_y":0.62,"scale":0.8,"flip_x":false}'
        )
    return (
        "你将看到两张图片：\n"
        "1. 当前情景房间的等距剖面截图（按下方位置与坐标定位人物，忽略无关标记）；\n"
        "2. 刚刚生成的角色立牌图（透明或浅底，需要贴合放到这个锚点上）。\n\n"
        f"角色：{actor_name}\n"
        f"所在位置：{position}（家具类型：{kind}，平面西北角为原点，向东、向南的归一化坐标为 {anchor[0]:.3f}, {anchor[1]:.3f}）\n"
        f"当前活动：{activity or '正常在场'}\n"
        f"立牌姿态提示：{angle_hint}\n\n"
        "请在房间 SVG 等距坐标系下计算该立牌的微调偏移量，使人物自然地站在地板上、坐在椅子上或靠在墙边：\n"
        "- offset_x：水平微调像素（右为正，范围 -90 到 90）\n"
        "- offset_y：垂直微调像素（下为正、上为负，范围 -110 到 60；例如坐椅子或靠床常需稍微上移或下移贴合座面）\n"
        "- scale：相对默认立牌高度（约 96px）的缩放比例（范围 0.65 到 1.45）\n"
        "- z_bias：深度排序微调（正值更靠前、负值更靠后，范围 -1.0 到 1.0）\n"
        "- flip_x：是否需要水平镜像以符合朝向（true/false）\n"
        "- reason：一句话中文理由\n\n"
        "只输出一个 JSON 对象，不要包含 Markdown 代码块或多余文字：\n"
        '{"offset_x": 0, "offset_y": -8, "scale": 1.0, "z_bias": 0.0, "flip_x": false, "reason": "..."}'
    )


def _clamp_num(val, lo: float, hi: float, default: float) -> float:
    try:
        num = float(val)
    except (TypeError, ValueError):
        return default
    if math.isnan(num) or math.isinf(num):
        return default
    return round(max(lo, min(hi, num)), 3)


class StandeePoseMismatch(ValueError):
    """视觉检查发现立牌姿势与座位不符。"""


def parse_standee_offset(text: str, *, pose="stand", image=b"") -> dict:
    """稳健解析 AI 返回的立牌偏移 JSON，超出安全区间则自动钳制。"""
    raw = str(text or "").strip()
    m = re.search(r"\{[^{}]*\}", raw, flags=re.S)
    data = {}
    if m:
        try:
            obj = json.loads(m.group(0))
            if isinstance(obj, dict):
                data = obj
        except ValueError:
            pass
    if pose in _POSE_HINTS:
        if data.get("pose_ok") is False:
            raise StandeePoseMismatch("检测到人物姿势与家具不符，已放弃这张立牌，请重新生成。")
        valid = data.get("pose_ok") is True and all(
            isinstance(data.get(k), (float, int)) and 0 < data[k] < 1 for k in ("contact_x", "contact_y"))
        if not valid:
            data = {}
        scale = _clamp_num(data.get("scale"), .65, 1.45, 1.2 if pose == "lie" else .8)
        flip = data.get("flip_x") is True
        # 对应 room_scene 的 76×96、xMidYMax meet 和底边 +6，按抠图后的宽高比还原。
        ratio = .75
        if image.startswith(b"\x89PNG\r\n\x1a\n") and len(image) >= 24:
            w, h = struct.unpack(">II", image[16:24])
            if w and h:
                ratio = w / h
        height = min(96, 76 / ratio) * scale
        return dict(DEFAULT_STANDEE_OFFSET, scale=scale, flip_x=flip,
                    offset_x=(.5 - data.get("contact_x", .5)) * height * ratio * (-1 if flip else 1),
                    offset_y=(1 - data.get("contact_y", .5 if pose == "lie" else .62)) * height - 6,
                    reason="支撑面视觉定位" if valid else "默认支撑面定位")
    if not data:
        return dict(DEFAULT_STANDEE_OFFSET)
    return {
        "offset_x": _clamp_num(data.get("offset_x"), -90.0, 90.0, 0.0),
        "offset_y": _clamp_num(data.get("offset_y"), -110.0, 60.0, 0.0),
        "scale": _clamp_num(data.get("scale"), 0.65, 1.45, 1.0),
        "z_bias": _clamp_num(data.get("z_bias"), -1.0, 1.0, 0.0),
        "flip_x": bool(data.get("flip_x", False)),
        "anchor": "bottom_center",
        "reason": str(data.get("reason") or "AI 自动校准")[:80],
    }


# ══════════════ 场景图 / 立牌缓存仓库 ══════════════

class RoomVisualStore:
    """管理 <data_dir>/room_visuals/ 下的场景立绘、位置历史索引与角色立牌（含偏移量）。"""

    def __init__(self, data_dir: str):
        self.data_dir = data_dir
        self.root = os.path.join(data_dir, "room_visuals")
        self.scenes_dir = os.path.join(self.root, "scenes")
        self.standees_dir = os.path.join(self.root, "standees")
        self.meta_path = os.path.join(self.root, "meta.json")
        self.scenes: list[dict] = []
        self.standees: list[dict] = []
        self.load()

    def load(self):
        self.scenes = []
        self.standees = []
        try:
            with open(self.meta_path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return
        if not isinstance(data, dict):
            return
        for row in data.get("scenes") or []:
            if isinstance(row, dict) and row.get("file"):
                fname = os.path.basename(str(row["file"]))
                if os.path.isfile(os.path.join(self.scenes_dir, fname)):
                    row["file"] = fname
                    self.scenes.append(row)
        for row in data.get("standees") or []:
            if isinstance(row, dict) and row.get("file"):
                fname = os.path.basename(str(row["file"]))
                if os.path.isfile(os.path.join(self.standees_dir, fname)):
                    row["file"] = fname
                    self.standees.append(row)

    def save(self):
        os.makedirs(self.root, exist_ok=True)
        tmp = self.meta_path + ".tmp"
        payload = {"scenes": self.scenes[-120:], "standees": self.standees[-180:]}
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.meta_path)

    def _save_image(self, folder: str, prefix: str, raw: bytes, mime: str = "") -> str:
        os.makedirs(folder, exist_ok=True)
        ext = _EXT_BY_MIME.get(mime or ai_assist.image_mime(raw), ".png")
        name = f"{prefix}_{int(time.time() * 1000)}_{uuid.uuid4().hex[:6]}{ext}"
        with open(os.path.join(folder, name), "wb") as f:
            f.write(raw)
        return name

    def file_path(self, kind: str, filename: str) -> str:
        clean = os.path.basename(str(filename or "").strip())
        if not clean:
            return ""
        base = self.scenes_dir if kind == "scene" else self.standees_dir
        path = os.path.join(base, clean)
        return path if os.path.isfile(path) else ""

    def save_scene(self, room_id: str, position: str, light_key: str, raw: bytes, mime: str = "",
                   *, caption: str = "", outfit_key: str = "", actor_ids: list[str] | None = None,
                   layout_sig: str = "", actor_states: dict[str, dict] | None = None) -> dict:
        fname = self._save_image(self.scenes_dir, "scene", raw, mime)
        clean_states = {}
        if isinstance(actor_states, dict):
            for aid, info in actor_states.items():
                if isinstance(info, dict):
                    clean_states[str(aid)] = {
                        "pos": str(info.get("pos") or "房间中央"),
                        "outfit": str(info.get("outfit") or ""),
                    }
        entry = {
            "id": uuid.uuid4().hex[:12],
            "room_id": str(room_id or ""),
            "position": str(position or "房间中央"),
            "light_key": str(light_key or "day"),
            "layout_sig": str(layout_sig or ""),
            "actor_states": clean_states,
            "outfit_key": str(outfit_key or ""),
            "actors": sorted(clean_states.keys()) if clean_states else list(actor_ids or []),
            "caption": str(caption or "")[:120],
            "file": fname,
            "ts": int(time.time() * 1000),
        }
        self.scenes.append(entry)
        self.save()
        return entry

    def match_scene(self, room_id: str, light_key: str, layout_sig: str,
                    actor_states: dict[str, dict]) -> dict | None:
        """严格/大致相同才复用场景图：同房间 + 同光影与灯光模式 + 未重新装修 + 人员集合一致 + 全员位置与服装一致。"""
        rid = str(room_id or "")
        lk = str(light_key or "")
        lsig = str(layout_sig or "")
        cur_keys = set((actor_states or {}).keys())
        for row in reversed(self.scenes):
            if row.get("room_id") != rid:
                continue
            if row.get("light_key") != lk:
                continue
            if row.get("layout_sig") != lsig:
                continue
            saved_states = row.get("actor_states")
            if not isinstance(saved_states, dict) or set(saved_states.keys()) != cur_keys:
                continue
            all_same = True
            for aid in cur_keys:
                sc = actor_states[aid]
                sr = saved_states[aid]
                if (str(sr.get("pos") or "房间中央") != str(sc.get("pos") or "房间中央")
                        or str(sr.get("outfit") or "") != str(sc.get("outfit") or "")):
                    all_same = False
                    break
            if all_same:
                return dict(row)
        return None

    def latest_scene(self, room_id: str, position: str = "", light_key: str = "",
                     layout_sig: str = "") -> dict | None:
        """按 (房间, 未重新装修签名, 位置, 光影) 查找参考图；用于生成时的构图派生参考。"""
        rid = str(room_id or "")
        pos = str(position or "")
        lk = str(light_key or "")
        lsig = str(layout_sig or "")
        best = None
        for row in reversed(self.scenes):
            if row.get("room_id") != rid:
                continue
            if lsig and row.get("layout_sig") != lsig:
                continue
            if pos and row.get("position") == pos and lk and row.get("light_key") == lk:
                return dict(row)
            if best is None and pos and row.get("position") == pos:
                best = row
        if best:
            return dict(best)
        if not pos:
            for row in reversed(self.scenes):
                if row.get("room_id") != rid or (lsig and row.get("layout_sig") != lsig):
                    continue
                if not lk or row.get("light_key") == lk:
                    return dict(row)
        return None

    def find_scene_for_derivation(self, room_id: str, position: str, light_key: str,
                                  *, layout_sig: str = "") -> tuple[dict | None, str]:
        """寻找用于图生图派生的底图：仅在同一装修布局下，先找 sibling 灯效 (lamp<->ceiling)，再找同位置上次场景。"""
        sib = sibling_light_key(light_key)
        if sib:
            hit = self.latest_scene(room_id, position, sib, layout_sig=layout_sig)
            if hit and hit.get("light_key") == sib:
                return hit, "light_sibling"
        prev = self.latest_scene(room_id, position, "", layout_sig=layout_sig)
        if prev:
            return prev, "position_history"
        return None, ""

    def save_standee(self, room_id: str, actor_id: str, position: str, pose_key: str,
                     outfit_key: str, light_key: str, raw: bytes, mime: str = "",
                     *, offset: dict | None = None, cutout: bool = False,
                     layout_sig: str = "", material: str = "") -> dict:
        fname = self._save_image(self.standees_dir, "std", raw, mime)
        off = dict(DEFAULT_STANDEE_OFFSET)
        if isinstance(offset, dict):
            off.update({k: v for k, v in offset.items() if k in off})
            depth = offset.get('depth_v1')
            if isinstance(depth, str) and len(depth) == 21888:
                off['depth_v1'] = depth
        entry = {
            "id": uuid.uuid4().hex[:12],
            "room_id": str(room_id or ""),
            "actor_id": str(actor_id or ""),
            "position": str(position or "房间中央"),
            "pose_key": str(pose_key or "standing"),
            "outfit_key": str(outfit_key or ""),
            "light_key": str(light_key or "day"),
            "layout_sig": str(layout_sig or ""),
            "cutout": bool(cutout),
            "material": material or standee_material(actor_id),
            "offset": off,
            "file": fname,
            "ts": int(time.time() * 1000),
        }
        self.standees.append(entry)
        self.save()
        return entry

    def match_standee(self, room_id: str, actor_id: str, pose_key: str,
                      outfit_key: str = "", light_key: str = "",
                      layout_sig: str = "", *, position: str = "") -> dict | None:
        """仅在条件完全一致（同房间 + 未重新装修 + 同角色 + 同姿态 + 同服装 + 同光影与灯光模式）时复用立牌。"""
        rid = str(room_id or "")
        aid = str(actor_id or "")
        pk = str(pose_key or "standing")
        ok = str(outfit_key or "")
        lk = str(light_key or "")
        lsig = str(layout_sig or "")
        material = standee_material(aid)
        for row in reversed(self.standees):
            if (row.get("material") == material and row.get("room_id") == rid and row.get("actor_id") == aid
                    and (not position or row.get("position") == position)
                    and row.get("pose_key") == pk and row.get("outfit_key") == ok
                    and row.get("light_key") == lk and row.get("layout_sig") == lsig):
                return dict(row)
        return None

    def find_standee_for_derivation(self, room_id: str, actor_id: str, pose_key: str,
                                    outfit_key: str, light_key: str,
                                    *, layout_sig: str = "", position: str = "") -> tuple[dict | None, str]:
        sib = sibling_light_key(light_key)
        if sib:
            material = standee_material(actor_id)
            for row in reversed(self.standees):
                if (row.get("material") == material and row.get("room_id") == room_id and row.get("actor_id") == actor_id
                        and (not position or row.get("position") == position)
                        and row.get("pose_key") == pose_key and row.get("light_key") == sib
                        and row.get("layout_sig") == layout_sig
                        and (not outfit_key or row.get("outfit_key") == outfit_key)):
                    return dict(row), "light_sibling"
        return None, ""
