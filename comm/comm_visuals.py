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
from collections import deque

import ai_assist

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
    """与前端 roomLight() 一致地推断当前光影档位（dawn / day / dusk / night）。"""
    txt = str(ambience or "")
    if re.search(r"夜色|深夜|夜幕|月光|夜空", txt):
        return "night"
    if re.search(r"黄昏|夕阳|落日|晚霞", txt):
        return "dusk"
    if re.search(r"清晨|晨光|黎明|朝霞", txt):
        return "dawn"
    if re.search(r"正午|午后|白昼|烈日", txt):
        return "day"
    h = datetime.datetime.now().hour if hour is None else int(hour)
    if 5 <= h < 8:
        return "dawn"
    if 8 <= h < 17:
        return "day"
    if 17 <= h < 19:
        return "dusk"
    return "night"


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
            "k": str(it.get("kind") or ""),
            "x": round(float(it.get("x") or 0.0), 3),
            "y": round(float(it.get("y") or 0.0), 3),
            "w": round(float(it.get("w") or 0.0), 3),
            "h": round(float(it.get("h") or 0.0), 3),
            "r": int(it.get("rot") or 0) % 360,
            "wl": str(it.get("wall") or ""),
        })
    items.sort(key=lambda d: (d["t"], d["k"], d["x"], d["y"]))
    payload = {
        "style": str(layout.get("style") or "room"),
        "tone": str(layout.get("floor_tone") or "wood"),
        "items": items,
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha1(raw).hexdigest()[:12]


def _item_anchor(room: dict, label: str) -> tuple[float, float, str] | None:
    """在 layout.items 中定位某位置标签对应的归一化中心坐标 (cx, cy, kind)。"""
    target = str(label or "").strip()
    if not target or target == "房间中央":
        return (0.5, 0.56, "center")
    items = ((room or {}).get("layout") or {}).get("items") or []
    exact = None
    fuzzy = None
    for it in items:
        if not isinstance(it, dict):
            continue
        it_label = str(it.get("label") or str(it.get("token") or "").strip("[]")).strip()
        if it_label == target:
            exact = it
            break
        if fuzzy is None and (target in it_label or it_label in target):
            fuzzy = it
    hit = exact or fuzzy
    if not hit:
        return (0.5, 0.56, "center")
    # layout.items 的 x / y 本身就是家具中心点坐标
    cx = float(hit.get("x") if hit.get("x") is not None else 0.5)
    cy = float(hit.get("y") if hit.get("y") is not None else 0.56)
    kind = str(hit.get("kind") or "custom")
    return (max(0.02, min(0.98, cx)), max(0.02, min(0.98, cy)), kind)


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


def compute_viewer_pov(room: dict, user_pos: str, occupants: list[dict] | None = None,
                       gaze_target_id: str = "") -> dict:
    """根据用户当前位置与房间真实坐标，生成第一人称视角的朝向、眼高、前景与前/左/右/后方物体清单。"""
    items = ((room or {}).get("layout") or {}).get("items") or []
    up = _item_anchor(room, user_pos) or (0.5, 0.56, "center")
    ux, uy, ukind = up

    def _center_of(it: dict) -> tuple[float, float]:
        return (float(it.get("x") if it.get("x") is not None else 0.5),
                float(it.get("y") if it.get("y") is not None else 0.5))

    def _label_of(it: dict) -> str:
        return str(it.get("label") or str(it.get("token") or "").strip("[]")).strip()

    # 若用户正在目光注视某个在场角色，优先朝向对方
    fx, fy = (0.0, -1.0)
    target_hint = ""
    if gaze_target_id and occupants:
        for occ in occupants:
            if occ.get("id") == gaze_target_id:
                op = _item_anchor(room, str(occ.get("position") or "房间中央")) or (0.5, 0.56, "center")
                vx, vy = op[0] - ux, op[1] - uy
                ln = math.hypot(vx, vy)
                if ln > 0.04:
                    fx, fy = vx / ln, vy / ln
                    target_hint = f"looking directly at {occ.get('name') or gaze_target_id}"
                break

    if not target_hint:
        if ukind == "chair" or "椅" in user_pos:
            # 坐在椅子上优先面朝最近的书桌或餐桌
            desks = [it for it in items if it.get("kind") in ("desk", "table")]
            if desks:
                nearest = min(desks, key=lambda it: math.hypot(_center_of(it)[0] - ux, _center_of(it)[1] - uy))
                tx, ty = _center_of(nearest)
                ln = math.hypot(tx - ux, ty - uy)
                if ln > 0.02:
                    fx, fy = (tx - ux) / ln, (ty - uy) / ln
                    target_hint = f"seated on 「{user_pos}」 facing straight at 「{_label_of(nearest)}」"
        elif ukind == "piano" or "琴" in user_pos:
            # 靠墙的钢琴面朝钢琴本身（即朝向墙侧）
            p_it = next((it for it in items if it.get("kind") == "piano"), None)
            if p_it and p_it.get("wall") == "west":
                fx, fy = (-1.0, 0.0)
            elif p_it and p_it.get("wall") == "east":
                fx, fy = (1.0, 0.0)
            target_hint = f"seated at 「{user_pos}」 facing the piano keys up close"
        elif ukind == "window" or "窗" in user_pos:
            w_it = next((it for it in items if it.get("kind") == "window"), None)
            wl = str((w_it or {}).get("wall") or "north")
            fx, fy = {"north": (0.0, -1.0), "south": (0.0, 1.0), "west": (-1.0, 0.0), "east": (1.0, 0.0)}.get(wl, (0.0, -1.0))
            target_hint = f"standing close in front of 「{user_pos}」 looking out through the glass"
        elif ukind in ("bed", "sofa", "door", "wall"):
            vx, vy = 0.5 - ux, 0.52 - uy
            ln = math.hypot(vx, vy)
            if ln > 0.04:
                fx, fy = vx / ln, vy / ln
            verb = "seated/reclining on" if ukind in ("bed", "sofa") else "standing right at"
            target_hint = f"{verb} 「{user_pos}」 looking inward into the room"
        else:
            # 站立在某个家具旁（书架 / 衣柜 / 储物柜 / 书桌），或房间中央
            hit_it = next((it for it in items if _label_of(it) == user_pos), None)
            if hit_it and hit_it.get("wall") in ("north", "south", "west", "east"):
                fx, fy = {"north": (0.0, -1.0), "south": (0.0, 1.0), "west": (-1.0, 0.0), "east": (1.0, 0.0)}[hit_it["wall"]]
                target_hint = f"standing right in front of 「{user_pos}」"
            else:
                fx, fy = (0.0, -1.0)
                target_hint = f"standing at 「{user_pos}」 looking forward"

    # 右手法则（平面 +x 右, +y 下）：right = (-fy, fx)
    rx, ry = (-fy, fx)

    # 判定镜位景别：坐在书桌椅子 / 弹钢琴 / 站在窗前 / 面向书架衣柜等属于「近距特写」——
    # 绝不能在提示词里塞入全屋远处的钢琴/床/门，否则生图模型会为了塞进所有家具而被迫拉远并多画一张假书桌！
    is_close_desk = (ukind == "chair" or "椅" in user_pos) and any(it.get("kind") == "desk" for it in items)
    is_close_up = is_close_desk or ukind in ("piano", "window", "bookshelf", "wardrobe", "cabinet", "desk")
    view_mode = "close" if is_close_up else "wide"

    if is_close_desk:
        eye_level = "TIGHT SEATED CLOSE-UP (~0.55m from the wall behind the desk, eye level ~1.12m)"
        foreground = (
            "CLOSE-UP FRAMING & EXACT WINDOW HEIGHT (match the 3D isometric cutaway!): "
            "The LOWER 32% of the image is the clean, uncluttered wooden tabletop surface of the desk directly beneath the viewer "
            "(ONLY the small desk lamp on the far left corner — do NOT scatter extra pen cups, wooden boxes, stacked books, bags, or random clutter unless listed in ITEMS ON DESK!). "
            "The FAR edge of the wooden tabletop sits DIRECTLY FLUSH against the bottom window sill (NO tall blank wall strip between the desktop and the window frame — just the thin sill trim, ~2–5cm!). "
            "The UPPER 68% of the image is that wide, tall window starting immediately above desktop level and spanning roughly the width of the desk. "
            "Only the narrow nearest side edges of immediate left/right neighbors may peek in at the outer frame borders."
        )
    elif ukind == "chair" or "椅" in user_pos:
        eye_level = "SEATED EYE LEVEL (~1.12m high)"
        foreground = "Seated close-up perspective facing straight ahead from the chair."
    elif ukind == "piano" or "琴" in user_pos:
        eye_level = "TIGHT SEATED CLOSE-UP (~0.4m from the piano keys, ~1.10m high)"
        foreground = "The black-and-white piano keyboard fills the lower foreground close beneath the camera, sheet music stand directly ahead."
    elif ukind == "bed" or "床" in user_pos:
        eye_level = "LOW BED EYE LEVEL (~0.80m high, wide inward room view)"
        foreground = "The blanket/bedsheet edge sits softly at the bottom edge of the frame; looking across the room from the bed."
    elif ukind == "sofa" or "沙发" in user_pos:
        eye_level = "LOW SEATED SOFA EYE LEVEL (~1.05m high, inward room view)"
        foreground = "Only the sofa cushion edge or armrests may graze the bottom edge of the frame."
    else:
        eye_level = "STANDING EYE LEVEL (~1.62m high)"
        foreground = "Natural first-person field of view from right where the viewer stands (60° human lens)."

    front, left, right, behind = [], [], [], []
    # 近距景别只保留真正能入镜的紧邻物体（防止粉色大象效应引发模型拉远造假家具）
    for it in items:
        if not isinstance(it, dict):
            continue
        lbl = _label_of(it)
        if not lbl or lbl == user_pos or it.get("kind") == "wall":
            continue
        if is_close_desk and it.get("kind") == "desk":
            # 唯一书桌已经在 foreground 描述过了，不要再重复写进 front！
            continue
        ix, iy = _center_of(it)
        dx, dy = ix - ux, iy - uy
        fwd = dx * fx + dy * fy
        lat = dx * rx + dy * ry
        dist = math.hypot(dx, dy)
        if is_close_up and dist > 0.34 and it.get("kind") not in ("window",):
            continue
        if fwd < -0.10:
            if not is_close_up:
                behind.append(lbl)
        elif abs(lat) <= max(0.14, abs(fwd) * 0.60) and fwd > -0.02:
            front.append(lbl)
        elif lat < -0.08:
            left.append(lbl)
        elif lat > 0.08:
            right.append(lbl)
        else:
            front.append(lbl)

    # 同样把其他在场角色投影到前/左/右/后
    for occ in occupants or ():
        if occ.get("id") == "user":
            continue
        opos = str(occ.get("position") or "房间中央")
        oname = str(occ.get("name") or occ.get("id"))
        op = _item_anchor(room, opos) or (0.5, 0.56, "center")
        dx, dy = op[0] - ux, op[1] - uy
        fwd = dx * fx + dy * fy
        lat = dx * rx + dy * ry
        tag = f"{oname}（在{opos}）"
        if fwd < -0.10:
            behind.append(tag)
        elif abs(lat) <= max(0.16, abs(fwd) * 0.60):
            front.append(tag)
        elif lat < 0:
            left.append(tag)
        else:
            right.append(tag)

    # 逐墙有序家具清单：仅在宽景视角下输出全屋逐墙清单
    wall_order = []
    if not is_close_up:
        wall_groups: dict[str, list[tuple[float, str]]] = {"north": [], "south": [], "west": [], "east": [], "floor": []}
        for it in items:
            if not isinstance(it, dict) or it.get("kind") == "wall":
                continue
            lbl = _label_of(it)
            if not lbl:
                continue
            ix, iy = _center_of(it)
            wl = str(it.get("wall") or "").strip().lower()
            if wl in ("north", "south"):
                wall_groups[wl].append((ix, lbl))
            elif wl in ("west", "east"):
                wall_groups[wl].append((iy, lbl))
            else:
                wall_groups["floor"].append((ix + iy, lbl))

        for key, title in (
            ("north", "North wall (left→right)"),
            ("west", "West wall (back→front)"),
            ("east", "East wall (back→front)"),
            ("south", "South wall (left→right)"),
        ):
            entries = sorted(wall_groups[key], key=lambda t: t[0])
            if entries:
                wall_order.append(f"{title}: " + " → ".join(lbl for _, lbl in entries))
        if wall_groups["floor"]:
            wall_order.append("Interior floor items: " + "、".join(lbl for _, lbl in sorted(wall_groups["floor"])))

    return {
        "facing_label": target_hint,
        "eye_level": eye_level,
        "foreground": foreground,
        "front": front,
        "left": left,
        "right": right,
        "behind": behind,
        "wall_order": wall_order,
        "view_mode": view_mode,
    }


def _facing_angle_hint(target_pos: str, target_kind: str, dx: float, dy: float) -> str:
    """根据家具类型与相对方向给出适合生图模型的朝向/角度建议。"""
    if target_kind == "chair" or "椅" in target_pos:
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


def compute_relative_directions(room: dict, user_pos: str, occupants: list[dict]) -> list[dict]:
    """根据房间 layout 坐标计算各角色相对用户的方向、距离与推荐角度。"""
    up = _item_anchor(room, user_pos) or (0.5, 0.56, "center")
    ux, uy, _uk = up
    out: list[dict] = []
    for occ in occupants or ():
        aid = str(occ.get("id") or "")
        if not aid or aid == "user":
            continue
        pos = str(occ.get("position") or "房间中央")
        ap = _item_anchor(room, pos) or (0.5, 0.56, "center")
        ax, ay, kind = ap
        dx, dy = ax - ux, ay - uy
        dist_m = round(max(0.4, math.hypot(dx, dy) * 5.2), 1)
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
            "angle_hint": _facing_angle_hint(pos, kind, dx, dy),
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


def remove_standee_background(data: bytes, *, tolerance: int = 34) -> tuple[bytes, bool]:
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

    # 从四条边采样背景主色，仅允许从图像边缘连通的近背景像素被抠除，保护人物内部白色衣物！
    # 先降采样做泛洪判断提速，再回映到全分辨率
    step = max(1, max(h, w) // 512)
    small = rgba[::step, ::step, :3].astype(np.int16)
    sh, sw, _ = small.shape
    border = np.concatenate([small[0, :], small[-1, :], small[:, 0], small[:, -1]], axis=0)
    bg = np.median(border, axis=0)
    dist = np.abs(small - bg).max(axis=2)
    is_cand = dist <= tolerance
    visited = np.zeros((sh, sw), dtype=bool)
    q = deque()
    for x in range(sw):
        if is_cand[0, x]:
            visited[0, x] = True
            q.append((0, x))
        if is_cand[sh - 1, x] and not visited[sh - 1, x]:
            visited[sh - 1, x] = True
            q.append((sh - 1, x))
    for y in range(sh):
        if is_cand[y, 0] and not visited[y, 0]:
            visited[y, 0] = True
            q.append((y, 0))
        if is_cand[y, sw - 1] and not visited[y, sw - 1]:
            visited[y, sw - 1] = True
            q.append((y, sw - 1))
    while q:
        cy, cx = q.popleft()
        for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
            if 0 <= ny < sh and 0 <= nx < sw and not visited[ny, nx] and is_cand[ny, nx]:
                visited[ny, nx] = True
                q.append((ny, nx))

    bg_ratio = float(visited.mean())
    if bg_ratio < 0.06 or bg_ratio > 0.96:
        return data, False

    full_mask = np.repeat(np.repeat(visited, step, axis=0), step, axis=1)[:h, :w]
    out = rgba.copy()
    # 边缘柔化 1px：与背景接近且紧邻透明区的像素半透明过渡
    out[full_mask, 3] = 0
    near_dist = np.abs(out[:, :, :3].astype(np.int16) - bg).max(axis=2)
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


def build_offset_prompt(room: dict, actor_name: str, position: str, activity: str, angle_hint: str) -> str:
    """让默认聊天/视觉 AI 根据房间截图 + 立牌图输出合理 SVG 偏移参数 JSON。"""
    anchor = _item_anchor(room, position) or (0.5, 0.56, "center")
    kind = anchor[2]
    return (
        "你将看到两张图片：\n"
        "1. 当前情景房间的等距剖面截图（高亮标出目标家具/位置，以及人物当前的锚点）；\n"
        "2. 刚刚生成的角色立牌图（透明或浅底，需要贴合放到这个锚点上）。\n\n"
        f"角色：{actor_name}\n"
        f"所在位置：{position}（家具类型：{kind}）\n"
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


def parse_standee_offset(text: str) -> dict:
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
                if row.get("room_id") != rid and (not lsig or row.get("layout_sig") == lsig):
                    continue
                if row.get("room_id") == rid and (not lk or row.get("light_key") == lk):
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
                     layout_sig: str = "") -> dict:
        fname = self._save_image(self.standees_dir, "std", raw, mime)
        off = dict(DEFAULT_STANDEE_OFFSET)
        if isinstance(offset, dict):
            off.update({k: v for k, v in offset.items() if k in off})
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
            "offset": off,
            "file": fname,
            "ts": int(time.time() * 1000),
        }
        self.standees.append(entry)
        self.save()
        return entry

    def match_standee(self, room_id: str, actor_id: str, pose_key: str,
                      outfit_key: str = "", light_key: str = "",
                      layout_sig: str = "") -> dict | None:
        """仅在条件完全一致（同房间 + 未重新装修 + 同角色 + 同姿态 + 同服装 + 同光影与灯光模式）时复用立牌。"""
        rid = str(room_id or "")
        aid = str(actor_id or "")
        pk = str(pose_key or "standing")
        ok = str(outfit_key or "")
        lk = str(light_key or "")
        lsig = str(layout_sig or "")
        for row in reversed(self.standees):
            if (row.get("room_id") == rid and row.get("actor_id") == aid
                    and row.get("pose_key") == pk and row.get("outfit_key") == ok
                    and row.get("light_key") == lk and row.get("layout_sig") == lsig):
                return dict(row)
        return None

    def find_standee_for_derivation(self, room_id: str, actor_id: str, pose_key: str,
                                    outfit_key: str, light_key: str,
                                    *, layout_sig: str = "") -> tuple[dict | None, str]:
        sib = sibling_light_key(light_key)
        if sib:
            for row in reversed(self.standees):
                if (row.get("room_id") == room_id and row.get("actor_id") == actor_id
                        and row.get("pose_key") == pose_key and row.get("light_key") == sib
                        and row.get("layout_sig") == layout_sig
                        and (not outfit_key or row.get("outfit_key") == outfit_key)):
                    return dict(row), "light_sibling"
        return None, ""
