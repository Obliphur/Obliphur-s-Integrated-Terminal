# -*- coding: utf-8 -*-
"""小屋第一人称「生成场景 / 立绘」与「生成立牌」：参考图库管理、服装套装匹配与提示词构建。"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import time
import uuid

import ai_assist
from .comm_visuals import (
    compute_relative_directions, standee_pose, standee_hint,
    compute_viewer_pov,
    effective_lamp_mode,
    infer_room_light,
    outfit_digest,
    pose_bucket,
    room_layout_digest,
)
from .comm_wardrobe import default_items, default_outfit, OUTFIT_PRESET_LABELS, match_outfit_preset, visible_outfit_text

ASPECT_RATIOS = ("16:9", "4:3", "1:1", "3:4", "9:16")
IMAGE_SIZES = ("1K", "2K")
DEFAULT_SNAPSHOT_OPTS = {"aspect_ratio": "16:9", "image_size": "1K"}
BG_TAG = "背景"
REF_PRESET_CHOICES = (
    ("", "通用人设参考"),
    ("preset_default", "常服三视图"),
    ("preset_fantasy", "印象装三视图"),
    ("preset_formal", "礼服三视图"),
    ("portrait_day", "白天常规立绘"),
)

_EXT_BY_MIME = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/webp": ".webp",
    "image/gif": ".gif",
}


class SnapshotRefStore:
    """管理「设置 → 参考图库」中的所有参考图，支持按人设名 + 服装套装（常服/印象装/礼服/白天立绘）或「背景」标注。"""

    def __init__(self, data_dir: str):
        self.dir = os.path.join(data_dir, "room_refs")
        self.meta_path = os.path.join(self.dir, "refs.json")
        self.items: list[dict] = []
        self.load()

    def load(self):
        self.items = []
        try:
            with open(self.meta_path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return
        if not isinstance(data, list):
            return
        valid_presets = {k for k, _lbl in REF_PRESET_CHOICES}
        for row in data:
            if not isinstance(row, dict):
                continue
            rid = str(row.get("id") or "").strip()
            tag = str(row.get("tag") or "").strip()
            filename = os.path.basename(str(row.get("file") or "").strip())
            if not rid or not tag or not filename:
                continue
            preset = str(row.get("outfit_preset") or "").strip()
            if preset not in valid_presets:
                preset = ""
            path = os.path.join(self.dir, filename)
            if os.path.isfile(path):
                self.items.append({
                    "id": rid,
                    "tag": tag,
                    "outfit_preset": preset,
                    "file": filename,
                    "note": str(row.get("note") or "").strip()[:80],
                    "ts": int(row.get("ts") or 0),
                })

    def save(self):
        os.makedirs(self.dir, exist_ok=True)
        tmp = self.meta_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.items, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.meta_path)

    def add_image(self, src_path: str, tag: str, note: str = "", outfit_preset: str = "") -> dict | None:
        tag = str(tag or "").strip()
        if not tag or not src_path or not os.path.isfile(src_path):
            return None
        try:
            with open(src_path, "rb") as f:
                raw = f.read()
        except OSError:
            return None
        mime = ai_assist.image_mime(raw)
        if not mime:
            return None
        valid_presets = {k for k, _lbl in REF_PRESET_CHOICES}
        preset = str(outfit_preset or "").strip()
        if tag in (BG_TAG, "background", "bg") or preset not in valid_presets:
            preset = ""
        ext = _EXT_BY_MIME.get(mime, ".png")
        rid = uuid.uuid4().hex[:12]
        filename = f"ref_{rid}{ext}"
        os.makedirs(self.dir, exist_ok=True)
        dest = os.path.join(self.dir, filename)
        with open(dest, "wb") as f:
            f.write(raw)
        entry = {
            "id": rid,
            "tag": tag,
            "outfit_preset": preset,
            "file": filename,
            "note": str(note or "").strip()[:80],
            "ts": int(time.time() * 1000),
        }
        self.items.append(entry)
        self.save()
        return entry

    def update_ref(self, ref_id: str, *, tag: str | None = None, outfit_preset: str | None = None,
                   note: str | None = None) -> bool:
        valid_presets = {k for k, _lbl in REF_PRESET_CHOICES}
        for row in self.items:
            if row.get("id") != ref_id:
                continue
            if tag is not None and str(tag).strip():
                row["tag"] = str(tag).strip()
            if outfit_preset is not None:
                clean = str(outfit_preset).strip()
                row["outfit_preset"] = "" if row.get("tag") in (BG_TAG, "background", "bg") else (
                    clean if clean in valid_presets else ""
                )
            if note is not None:
                row["note"] = str(note).strip()[:80]
            self.save()
            return True
        return False

    def remove(self, ref_id: str) -> bool:
        target = None
        for row in self.items:
            if row.get("id") == ref_id:
                target = row
                break
        if not target:
            return False
        self.items = [row for row in self.items if row.get("id") != ref_id]
        path = os.path.join(self.dir, target["file"])
        try:
            if os.path.isfile(path):
                os.remove(path)
        except OSError:
            pass
        self.save()
        return True

    def list_refs(self) -> list[dict]:
        return [dict(row) for row in self.items]

    def ref_path(self, ref_id: str) -> str:
        for row in self.items:
            if row.get("id") == ref_id:
                path = os.path.join(self.dir, row["file"])
                return path if os.path.isfile(path) else ""
        return ""

    def portrait_fallback_file(self, persona_name: str) -> dict | None:
        """寻找某角色的「白天常规立绘」参考图，用作左侧立绘栏尚无生成场景图时的默认兜底。"""
        key = str(persona_name or "").strip().casefold()
        if not key:
            return None
        for row in reversed(self.items):
            if str(row.get("tag") or "").strip().casefold() == key and row.get("outfit_preset") == "portrait_day":
                return dict(row)
        return None

    def match_references(self, persona_names: list[str], *, persona_presets: dict[str, dict | str] | None = None,
                         max_per_persona: int = 2, max_bg: int = 2) -> list[tuple[bytes, str]]:
        """挑选当前涉及人设最匹配服装套装的参考图（优先对应三视图，其次通用图）+「背景」参考图。"""
        ordered_names: list[str] = []
        seen_names: set[str] = set()
        for n in (persona_names or ()):
            clean = str(n or "").strip()
            if clean and clean.casefold() not in seen_names:
                seen_names.add(clean.casefold())
                ordered_names.append(clean)

        preset_map: dict[str, dict] = {}
        for k, v in (persona_presets or {}).items():
            ck = str(k or "").strip().casefold()
            if isinstance(v, dict):
                preset_map[ck] = v
            elif isinstance(v, str) and v:
                preset_map[ck] = {"preset_id": v, "exact": True, "coverage": 1.0}

        out: list[tuple[bytes, str]] = []

        # 1) 角色参考图：按 matched preset_id 优先选对应套装三视图 -> 通用人设图 -> 任意非 portrait_day 三视图
        for pname in ordered_names:
            pkey = pname.casefold()
            pinfo = preset_map.get(pkey) or {}
            want_preset = str(pinfo.get("preset_id") or "").strip()
            rows = [r for r in self.items if str(r.get("tag") or "").strip().casefold() == pkey]
            if not rows:
                continue

            exact_preset_rows = [r for r in rows if want_preset and r.get("outfit_preset") == want_preset]
            general_rows = [r for r in rows if not r.get("outfit_preset")]
            other_sheet_rows = [r for r in rows if r.get("outfit_preset") not in ("", "portrait_day", want_preset)]
            portrait_rows = [r for r in rows if r.get("outfit_preset") == "portrait_day"]

            chosen: list[dict] = []
            for bucket in (exact_preset_rows, general_rows, other_sheet_rows, portrait_rows):
                for r in bucket:
                    if len(chosen) >= max_per_persona:
                        break
                    if all(c["id"] != r["id"] for c in chosen):
                        chosen.append(r)
                if exact_preset_rows and chosen:
                    # 命中目标服装套装三视图时直接用对应图，避免混入另一套衣服干扰造型。
                    break
                if len(chosen) >= max_per_persona:
                    break

            for r in chosen:
                path = os.path.join(self.dir, r["file"])
                try:
                    with open(path, "rb") as f:
                        raw = f.read()
                except OSError:
                    continue
                if not raw:
                    continue
                plabel = OUTFIT_PRESET_LABELS.get(r.get("outfit_preset") or "", "")
                note_parts = [plabel] if plabel else []
                if r.get("outfit_preset") == want_preset and pinfo:
                    if pinfo.get("exact"):
                        note_parts.append("EXACT OUTFIT MATCH")
                    else:
                        cov = int(round(float(pinfo.get("coverage") or 0) * 100))
                        note_parts.append(f"BASE OUTFIT {cov}% match — apply listed deltas")
                if r.get("note"):
                    note_parts.append(str(r["note"]))
                label = f"Character: {pname}" + (f" ({'; '.join(note_parts)})" if note_parts else "")
                out.append((raw, label))

        # 2) 背景参考图
        bg_count = 0
        for row in self.items:
            tag = str(row.get("tag") or "").strip()
            if tag not in (BG_TAG, "background", "bg"):
                continue
            if bg_count >= max_bg:
                break
            path = os.path.join(self.dir, row["file"])
            try:
                with open(path, "rb") as f:
                    raw = f.read()
            except OSError:
                continue
            if not raw:
                continue
            bg_count += 1
            label = "Background / Room environment (finishes only, never copy layout)" + (f" ({row['note']})" if row.get("note") else "")
            out.append((raw, label))

        return out


def save_room_snapshot(data_dir: str, data: bytes, mime: str = "") -> str:
    """将生成的小屋记录图片保存到 room_snapshots/ 并返回文件名。"""
    ext = _EXT_BY_MIME.get(mime or ai_assist.image_mime(data), ".png")
    folder = os.path.join(data_dir, "room_snapshots")
    os.makedirs(folder, exist_ok=True)
    name = f"snap_{int(time.time() * 1000)}_{uuid.uuid4().hex[:6]}{ext}"
    with open(os.path.join(folder, name), "wb") as f:
        f.write(data)
    return name


def room_snapshot_path(data_dir: str, filename: str) -> str:
    clean = os.path.basename(str(filename or "").strip())
    if not clean:
        return ""
    return os.path.join(data_dir, "room_snapshots", clean)


def _lighting_prompt_block(light_phase: str, lamp_mode: str) -> str:
    eff_lamp = effective_lamp_mode(light_phase, lamp_mode)
    if light_phase == "dawn":
        return "Early morning soft golden-blue sunlight coming from the window. ALL indoor lamps and ceiling lights are strictly OFF."
    if light_phase == "day":
        return "Bright natural daytime indoor light coming from the window. ALL indoor lamps and ceiling lights are strictly OFF."
    if light_phase == "dusk":
        return "Warm late-afternoon sunset/dusk glow slanting through the window. ALL indoor desk lamps and ceiling lights are strictly OFF."
    if eff_lamp == "lamp":
        return (
            "Nighttime room illuminated PRIMARILY by the warm amber desk lamp on the study desk! "
            "Ceiling light is strictly OFF; corners away from the desk fall into soft deep blue-violet night shadows, "
            "with cool faint moonlight from the window contrasting against the localized golden desk-lamp pool."
        )
    if eff_lamp == "ceiling":
        return (
            "Nighttime room illuminated EVENLY by the overhead ceiling light (warm-white indoor ambient illumination). "
            "The desk lamp is OFF. Dark starry night sky is visible outside the window."
        )
    return (
        "Quiet nighttime room with ALL indoor lights OFF (both desk lamp and ceiling light OFF). "
        "Dim cool moonlight and soft night sky glow from the window only."
    )


def snapshot_formats(profile, size, selected):
    """按实际请求尺寸合并画幅，保留接口使用的参数值。"""
    from math import gcd
    choices = {}
    value = "9:16"
    for ratio in reversed(ASPECT_RATIOS):
        w, h = ai_assist.image_dimensions(profile or {}, ratio, size) if profile else map(int, ratio.split(":"))
        divisor = gcd(w, h)
        option = choices.setdefault((w, h), {"value": ratio, "label": f"{w//divisor}:{h//divisor}"})
        if ratio == selected:
            value = option["value"]
    return list(choices.values()), value


def visual_room(store, room):
    """附加只读画面数据，地图、镜头、立牌共用；不暴露容器或随身库存。"""
    if '_visual' in room:
        return room
    from .room_objects import point, seat_point, _settings
    from .room_space import surface
    rid = room['id']
    items = {it.get('id'): it for it in room.get('layout', {}).get('items', [])}
    held, seats, switches, placed = {}, {}, [], []
    standing = {}
    for actor in store.occupants_in(rid):
        if actor in getattr(store, 'seats', {}) and (xy := seat_point(store, actor)):
            seats[actor] = xy
        elif (fid := getattr(store, 'standing_at', {}).get(actor)) and fid in items:
            if items[fid]['label'] == store.position_of(actor):
                standing[actor] = items[fid]['label']
    for obj in getattr(store, 'objects', {}).values():
        loc = obj['location']
        if loc['state'] == 'in_hand' and loc.get('holder') in store.occupants_in(rid):
            desc = '双手' if len(loc['hands']) == 2 else ('左手' if 'left' in loc['hands'] else '右手')
            title = obj['name']
            if obj.get('template') == 'book':
                title = ('翻开的书' if loc.get('open') else '合上的书') + '《' + title + '》'
            held.setdefault(loc['holder'], []).append(desc + '拿着' + title)
        if loc.get('room_id') != rid or loc['state'] not in ('supported', 'dropped'):
            continue
        row = dict(id=obj['id'], name=obj['name'], position=loc.get('position'), object_type=obj['template'])
        if loc['state'] == 'supported':
            item = items.get(loc['furniture_id'])
            if not item or not (xy := point(item, loc['slot_id'])):
                continue
            row.update(position=item['label'], xy=xy, elevation=surface(item),
                       furniture_id=item['id'], slot_id=loc['slot_id'])
        placed.append(row)
    # 挂放按挂钩定位。连体衣仅绘制一次；不把衣柜里的衣物画在外面。
    seen = set()
    hanging = [(k, loc, loc['item'], 'clothing') for k, loc in getattr(store, 'clothing_locations', {}).items()
               if loc.get('state') == 'hung' and loc.get('room_id') == rid]
    hanging.extend((obj['id'], obj['location'], obj, obj['template']) for obj in getattr(store, 'objects', {}).values()
                   if obj['location']['state'] == 'hung' and obj['location'].get('room_id') == rid)
    for key, loc, obj, kind in hanging:
        item = items.get(loc.get('furniture_id'))
        unit = obj.get('pair') or key
        if unit in seen or not item or not (xy := point(item, loc['slot_id'])):
            continue
        seen.add(unit)
        placed.append(dict(id=key, name=obj['name'], object_type=kind, hung=True, position=item['label'],
                           furniture_id=item['id'], slot_id=loc['slot_id'], xy=xy, elevation=1.15))
    for fid, values in getattr(store, 'switches', {}).get(rid, {}).items():
        item = items.get(fid)
        for sid, enabled in values.items():
            if item and enabled and (xy := point(item, sid)):
                level = _settings(store, rid, fid, sid).get('level', 2)
                switches.append(dict(id=fid, slot=sid, label=item['label'], x=xy[0], y=xy[1], z=surface(item), level=level))
    labels = {aid: store.position_of(aid) for aid in seats}
    floor = {aid: pose for aid, pose in getattr(store, 'actor_poses', {}).items()
             if pose['room_id'] == rid and aid in store.occupants_in(rid) and aid not in seats
             and store.position_of(aid) == pose['label']}
    return dict(room, _visual=dict(**({'floor': floor} if floor else {}), seats=seats, seat_labels=labels, standing=standing,
                                   held=held, switches=switches, placed=placed))


def visual_actor_key(room, actor, clothes):
    visual = room.get('_visual', {})
    details = visual.get('held', {}).get(actor, [])
    if details or visual.get('switches'):
        clothes += repr((details, visual.get('switches')))
    return outfit_digest(clothes)


def build_snapshot_plan(store, names, *, gaze_action=None, extra_note="", light_phase="",
                        lamp_mode="", schedule_map=None, aspect_ratio="9:16", image_size="1K",
                        profile=None, room=None, view_mode="auto"):
    """在界面线程一次性冻结镜头、可见物、角色和缓存条件。后台不再读取房间。"""
    room = visual_room(store, store.current_room() if room is None else room)
    rid = room["id"]
    pos = store.position_of("user")
    phase = light_phase or infer_room_light()
    lamp = effective_lamp_mode(phase, lamp_mode or room.get("lamp_mode") or "off")
    actors = [{"id": aid, "position": store.position_of(aid)}
              for aid in store.occupants_in(rid) if aid != "user"]
    for actor in actors:
        aid = actor["id"]
        actor["activity"] = store.activity_label(aid, schedule_kind=(schedule_map or {}).get(aid, ""))
        actor["lying"] = any(word in actor["activity"] for word in ("睡眠", "睡觉", "小憩", "躺"))
    if gaze_action is None:
        gaze_action = next((a for a in store.pending_of("user")
                            if a.get("hand") == "gaze" or a.get("part") in ("目光注视", "gaze")), {})
    gaze = gaze_action.get("target_id") or ""
    if not any(a["id"] == gaze for a in actors):
        gaze = ""
    ratio = aspect_ratio if aspect_ratio in ASPECT_RATIOS else "9:16"
    w, h = ai_assist.image_dimensions(profile, ratio, image_size) if profile else map(int, ratio.split(":"))
    drops = store.dropped_clothes_at(rid) if hasattr(store, "dropped_clothes_at") else []
    if hasattr(store, "outfit_of"):
        outfit = store.outfit_of("user")
    else:
        # 无衣柜的离线空房间示例使用默认常服。
        outfit = default_outfit("user", {it["id"]: it for it in default_items("user")})
    hands = {side: store.hand_state("user", side) if hasattr(store, "hand_state") else "free"
             for side in ("left", "right")}
    targets = {side: store.holding_of("user",side) for side,state in hands.items()
               if state in ("holding","held") and hasattr(store,"holding_of")}
    for action in store.pending_of("user"):
        if action.get("hand") in hands:
            targets[action["hand"]] = action.get("target_id")
            hands[action["hand"]] = "reaching"
    # 回合占用是操作约束，不是手势；随身物品也不等于手持物。
    objects, held_ids, books = {}, [], {}
    for side, state in hands.items():
        if state == "used":
            hands[side] = "free"
        elif state == "in_hand":
            hands[side] = "carrying"
            hand = store.hands_of("user")[side]
            held_ids.append(hand["item_id"])
            obj = store.objects[hand["item_id"]]
            objects[side] = obj["name"]
            if obj.get('template') == 'book':
                books[side] = bool(obj['location'].get('open'))
    look = str(view_mode).partition(":")[2]
    if look.startswith("actor/"):
        gaze = next((a["id"] for a in actors if a["id"] == look[6:]), "")
    elif (look and look != "auto") or view_mode in ("down","up","left","right"):
        gaze = ""
    view = compute_viewer_pov(room, pos, actors, gaze, f"{w}:{h}", drops,
                              viewer={"outfit": outfit, "hands": hands, "targets":targets, "objects":objects, "books":books,
                                      "two_handed": len(held_ids) == 2 and len(set(held_ids)) == 1}, view_mode=view_mode)
    lines = [
        "Render one realistic first-person photograph through a fixed rectilinear camera.",
        f"CAMERA LOCK: {view['camera']}. Origin NW, X east, Y south. {view['eye_level']}.",
        f"{view['facing_label']}. {view['foreground']}",
        "Do not pan, tilt, shift, mirror or reframe; do NOT zoom out to include any subject. "
        "Keep clipped objects clipped. Draw each listed item once. No UI, text labels or geometry marks.",
        "Visible geometry only, screen x from left to right. Bearing 0 is straight ahead; negative is left. "
        "Depth is along the optical axis. Maintain overlaps, empty regions and fixed heights:",
        *view["projection"],
        "SURFACE LOCK: keep these intrinsic colors, materials and textures across shots. "
        "Lighting changes shading only. Preserve floor contacts. Never print color codes.",
        *view["materials"],
    ]
    if room['_visual']['switches']:
        lines.append('A local light is on. Add a warm glow near the active switch, without changing the framing.')
    if view["desk_visible"]:
        titles = [str(d["title"]) for d in room.get("desk_items") or [] if isinstance(d, dict) and d.get("title")]
        if titles:
            lines.append("Visible desktop items: " + "、".join(titles))
    for obj in view["drops"]:
        where = "hanging" if obj.get("hung") else "supported" if obj["support"] else "floor"
        lines.append(f"Visible {where} item (height {obj['base']:.2f}m): {obj.get('name') or obj.get('id')} at {obj.get('position')}")
    states = {"user": {"pos": pos, "outfit": ""}}
    involved, presets = [], {}
    for a in actors:
        aid = a["id"]
        direction = view["actor_dirs"].get(aid)
        if direction in (None, "out of frame"):
            continue
        name = names.get(aid, aid)
        involved.append(name)
        outfit = store.outfit_of(aid)
        preset = match_outfit_preset(aid, outfit)
        if preset:
            presets[name] = preset
        clothes = store.visible_outfit(aid)
        activity = a["activity"]
        start, end = view["actor_spans"][aid]
        # 活动可能含其他人物和地点，只从中提取镜头内的动作。
        action = next((word for word in ("翻阅乐谱", "看书", "阅读", "演奏", "弹琴", "小憩", "睡觉",
                                         "躺", "写字", "微笑", "专注") if word in activity), "")
        pose = pose_bucket(a["position"], activity)
        if view["actor_kinds"][aid] == "standing":
            pose = "standing"
        elif view["actor_kinds"][aid] == "bed":
            pose = "lying on bed" if a["lying"] else "sitting on bed"
        elif view["actor_kinds"][aid] in ("chair","sofa") and pose == "standing":
            pose = "seated"
        held = room['_visual']['held'].get(aid)
        if held:
            lines.append(name + ' · visible handheld items: ' + '、'.join(held))
        states[aid] = {"pos": a["position"], "outfit": visual_actor_key(room, aid, clothes)}
        focus = " (gaze target)" if aid == gaze else ""
        lines.append(f"{name}{focus}: relative_to_viewer={direction}, x={start:.0%}..{end:.0%}, pose={pose} {action}, visible clothing={clothes}. "
                     "Keep original crop even if reference shows full body.")
    if not involved:
        lines.append("No other people visible.")
    if view["viewer_parts"]:
        body_text = "\n".join(view["viewer_parts"])
        states["user"]["outfit"] = outfit_digest(body_text)
        lines.extend(["VISIBLE FIRST-PERSON BODY (belongs to the camera wearer, never a separate person). "
                      "Retain the listed body parts in the foreground at their projected crop, with continuous limbs and exact worn fabrics. "
                      "Keep the viewer's head and face outside the frame. Never tilt to show clothing.",
                      body_text])
    else:
        lines.append("Do not show the observer or their limbs.")
    # 光照另由 light_key 区分；不把时间戳、画外人物或历史日志纳入签名。
    # 同一横向范围内的动作或高度变化也会改变实际投影。
    visible_geometry = hashlib.sha256(repr(view["perspective"]).encode()).hexdigest()
    key = [room_layout_digest(room), w, h, image_size, gaze, states, lines, visible_geometry]
    digest = hashlib.sha256(json.dumps(key, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:24]
    illumination = {"dawn": "soft gold-blue dawn", "day": "bright diffuse daylight",
                    "dusk": "warm sunset glow"}.get(phase)
    if not illumination:
        illumination = {"lamp": "localized warm amber light, dim blue shadows",
                        "ceiling": "even warm overhead illumination"}.get(lamp, "dim cool ambient moonlight")
    lines.append(f"Lighting: {illumination}. Preserve geometry. Do not add light fixtures.")
    if extra_note:
        lines.append(f"Optional visual detail within this crop only: {extra_note}")
    lines.append("Camera lock and visibility take priority over notes and references. No additional subjects.")
    caption = (f"目光聚焦：{names.get(gaze, gaze)}" if gaze in states else
               f"场景 · {room.get('name', rid)}（{pos}）")
    # 仅用最终相机可见内容决定是否需要深度附件。画外动作不触发生图变化。
    depth_needed = (len(involved)>1 or any(p.key.startswith('self/') and p.key.endswith('Object')
                    for p in view['perspective'][1]) or any(room['_visual']['held'].get(aid) for aid in states if aid!='user'))
    return {"prompt": "\n".join(lines), "names": involved, "presets": presets, "depth_needed":depth_needed,
            "perspective": view["perspective"], "phase": phase, "lamp": lamp,
            "caption": caption, "states": states, "signature": "pov5-" + digest}


def build_snapshot_prompt(store, names, *, has_room_screenshot=False, history_mode="", **options):
    """保留原调用入口。场景不再接收全屋截图。"""
    plan = build_snapshot_plan(store, names, **options)
    return plan["prompt"], plan["names"], plan["caption"]


def build_standee_prompt(store, names: dict[str, str], target_actor_id: str, *,
                         extra_note: str = "", light_phase: str = "", lamp_mode: str = "",
                         schedule_map: dict[str, str] | None = None,
                         has_room_screenshot: bool = False,
                         history_mode: str = "", pose=None) -> tuple[str, dict]:
    """单人立牌：统一灰底白色哑光塑料，人设保留模制发型，脸部完全留白。"""
    room = visual_room(store, store.current_room())
    aid = str(target_actor_id or "")
    target_name = names.get(aid, aid)
    pos = store.position_of(aid)
    occupants = [{"id": actor, "position": store.position_of(actor)} for actor in store.occupants_in(room["id"])]
    rel = next((row for row in compute_relative_directions(room, store.position_of("user"), occupants, include_user=True)
                if row["id"] == aid), {})
    phase = light_phase or infer_room_light()
    ctx = {"light_phase": phase, "now_str": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
           "lamp_mode": effective_lamp_mode(phase, lamp_mode or room.get("lamp_mode") or "off")}
    outfit_obj = store.outfit_of(aid) if hasattr(store, "outfit_of") else {}
    match = match_outfit_preset(aid, outfit_obj)
    outfit_vis = store.visible_outfit(aid) if hasattr(store, "visible_outfit") else visible_outfit_text(outfit_obj)
    skind = str((schedule_map or {}).get(aid) or "")
    act_label = store.activity_label(aid, schedule_kind=skind)
    act_txt = str(act_label or "at rest")
    if held := room['_visual']['held'].get(aid):
        act_txt += ' · ' + '、'.join(held)
    if room['_visual']['switches']:
        act_txt += ' · warm local light: ' + ', '.join(str(x['level']) + '/3' for x in room['_visual']['switches'])
    angle_hint = rel.get("angle_hint") or "three-quarter isometric view matching the room perspective"

    item = next((it for it in room.get("layout", {}).get("items", []) if it.get("label") == pos), {})
    pose = pose or standee_pose(item, rel.get("kind"))
    angle_hint = standee_hint(item, pose, angle_hint)

    if aid == "user":
        lines = [
            "Generate a single clean miniature WHITE MATTE PLASTIC MANNEQUIN standee sprite wearing the viewer's CURRENT CLOTHING for an isometric 2.5D room diorama.",
            "STRICT MATERIAL & CUTOUT RULES:",
            "- The figure's head, neck, hands, and any exposed skin are a minimalist smooth matte WHITE molded plastic mannequin/pawn (blank sculpted head, NO facial features, NO hair detail — clean matte white plastic with soft studio shading).",
            "- Dress this white plastic mannequin FAITHFULLY in the exact VISIBLE CLOTHING listed below (realistic fabric colors, textures, folds, sleeves, shoes, and bags/accessories — do NOT invent or expose hidden/underneath garments!).",
            "- Place the dressed figurine centered on a PURE SOLID UNIFORM MID-GRAY (#707880) flat background with generous empty margin around the entire silhouette. ZERO floor shadow, ZERO scenery, ZERO text, ZERO frame.",
            "- Do NOT draw room furniture (no chair/bed/desk). Match the exact pose and viewing angle below.",
            f"- Location: {pos}. Activity: {act_txt}.",
            f"- Pose & angle to match the isometric room: {angle_hint}.",
            f"CURRENT TIME & LIGHTING: {ctx['now_str']} — {_lighting_prompt_block(ctx['light_phase'], ctx['lamp_mode'])}",
            f"VISIBLE CLOTHING ONLY: {outfit_vis}",
        ]
        if extra_note:
            lines.append(f"EXTRA NOTE: {extra_note}")
        lines.append("FINAL MATERIAL LOCK: one dressed white molded plastic miniature. Blank smooth head, "
                     "no eyes, eyebrows, nose, mouth, hair or flesh tones. Keep the listed clothing colors and "
                     "textile details. No base, stand, hinges, room, outlines or second view. Full figure in frame.")
        meta = {
            "target_name": target_name,
            "position": pos,
            "activity": act_txt,
            "angle_hint": angle_hint,
            "light_phase": ctx["light_phase"],
            "lamp_mode": ctx["lamp_mode"],
            "outfit_vis": outfit_vis,
            "preset_map": {},
            "is_user_mannequin": True,
        }
        return "\n".join(lines), meta

    lines = [
        "Generate ONE full-body WHITE MATTE PLASTIC character miniature for an isometric room diorama. "
        "Orthographic three-quarter view from about 32 degrees above. Keep both shoes and all hair in frame.",
        "- Smooth opaque white molded plastic for the face, neck, hands and all exposed body parts. "
        "Soft diffuse shading, rounded contours, the proportions of a small collectible figurine.",
        "- Preserve the character's hairstyle and hair color as molded plastic locks. Leave the entire face "
        "smooth, blank and featureless, even when a reference shows a face.",
        "- Dress the figure ONLY in the current visible outfit below. Preserve its colors, folds, woven textures, "
        "shoes and accessories. Do not expose hidden layers or copy clothing from a reference.",
        "- Center on PURE SOLID UNIFORM MID-GRAY (#707880) with generous empty margin. "
        "No floor shadow, scenery, text, furniture, base or frame. Keep the requested pose without props for support.",
        f"- Pose & angle to match the isometric room: {angle_hint}.",
    ]
    if has_room_screenshot:
        lines.append("- The attached isometric room screenshot shows the exact room layout and camera angle; match the character's perspective/lighting direction accordingly.")
    if history_mode == "light_sibling":
        lines.append("- A sibling-lighting standee is attached: PRESERVE the exact silhouette, pose, blank face, hair and clothing — adjust ONLY the lighting tint and shading (warm desk-lamp rim light vs even ceiling light).")

    lines.extend([
        "",
        f"TARGET CHARACTER: {target_name}",
        f"LOCATION IN ROOM: 「{pos}」 ({rel.get('rel_dir') or 'room center'})",
        f"CURRENT ACTIVITY / STATE: {act_txt}",
        f"CURRENT TIME & LIGHTING: {ctx['now_str']} — {_lighting_prompt_block(ctx['light_phase'], ctx['lamp_mode'])}",
        f"VISIBLE CLOTHING ONLY: {outfit_vis}",
    ])
    if match:
        if match["exact"]:
            lines.append(f"OUTFIT SET: EXACT preset 「{match['preset_name']}」 ({match['preset_label']})")
        else:
            cov = int(round(match["coverage"] * 100))
            deltas = []
            if match["missing"]:
                deltas.append("missing: " + ", ".join(match["missing"][:6]))
            if match["extra"]:
                deltas.append("added: " + ", ".join(match["extra"][:6]))
            if match["modified"]:
                deltas.append("modified: " + ", ".join(match["modified"][:4]))
            lines.append(f"OUTFIT SET: closest 「{match['preset_name']}」 ({cov}% worn" + (f"; {'; '.join(deltas)}" if deltas else "") + ")")
    if extra_note:
        lines.append(f"EXTRA NOTE: {extra_note}")
    lines.append("FINAL MATERIAL LOCK: one miniature with a white matte plastic body, colored molded hair "
                 "and a blank white face. No eyes, eyebrows, nose, mouth, ears, painted or sculpted facial features, "
                 "flesh tones, skin pores, individual hair strands, "
                 "glossy finish, visible joints, pedestal, or duplicate views.")
    meta = {
        "target_name": target_name,
        "position": pos,
        "activity": act_txt,
        "angle_hint": angle_hint,
        "light_phase": ctx["light_phase"],
        "lamp_mode": ctx["lamp_mode"],
        "outfit_vis": outfit_vis,
        "preset_map": {target_name: match} if match else {},
    }
    return "\n".join(lines), meta
