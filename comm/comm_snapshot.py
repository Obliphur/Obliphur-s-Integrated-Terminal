# -*- coding: utf-8 -*-
"""小屋第一人称「生成场景 / 立绘」与「生成立牌」：参考图库管理、服装套装匹配与提示词构建。"""

from __future__ import annotations

import datetime
import json
import os
import time
import uuid

import ai_assist
from .comm_visuals import (
    LAMP_LABELS,
    LIGHT_PHASE_LABELS,
    compute_relative_directions,
    compute_viewer_pov,
    effective_lamp_mode,
    infer_room_light,
)
from .comm_wardrobe import OUTFIT_PRESET_LABELS, match_outfit_preset, visible_outfit_text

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
            label = "Background / Room environment" + (f" ({row['note']})" if row.get("note") else "")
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


def _gather_room_context(store, names: dict[str, str], *, gaze_action: dict | None = None,
                         light_phase: str = "", lamp_mode: str = "",
                         schedule_map: dict[str, str] | None = None) -> dict:
    """统一收集场景图与立牌共用的完整房间上下文包。"""
    room = store.current_room()
    rid = room["id"]
    occ_ids = store.occupants_in(rid)
    user_pos = store.position_of("user")
    user_hands = store.hands_brief("user")
    now_dt = datetime.datetime.now()
    resolved_light = light_phase if light_phase in LIGHT_PHASE_LABELS else infer_room_light(room.get("ambience") or "", now_dt.hour)
    eff_lamp = effective_lamp_mode(resolved_light, lamp_mode or room.get("lamp_mode") or "off")
    sched = schedule_map or {}

    # 目光聚焦对象
    gaze = gaze_action
    if gaze is None:
        for act in store.pending_of("user"):
            if act.get("hand") == "gaze" or act.get("part") in ("gaze", "目光注视"):
                gaze = act
                break

    gaze_target_id = str((gaze or {}).get("target_id") or "").strip()
    gaze_target_name = str((gaze or {}).get("target_name") or "").strip()
    gaze_text = str((gaze or {}).get("text") or "").strip()

    # 构建基础在场列表以计算相对方位与第一人称视角罗盘
    occ_basic = [{"id": aid, "name": names.get(aid, aid), "position": store.position_of(aid)} for aid in occ_ids]
    rel_map = {r["id"]: r for r in compute_relative_directions(room, user_pos, occ_basic)}
    pov = compute_viewer_pov(room, user_pos, occupants=occ_basic, gaze_target_id=gaze_target_id)

    now_ms = int(time.time() * 1000)
    involved_names: list[str] = []
    persona_presets: dict[str, dict] = {}
    char_lines: list[str] = []

    for aid in occ_ids:
        if aid == "user":
            continue
        cname = names.get(aid, aid)
        involved_names.append(cname)
        pos = store.position_of(aid)
        rel = rel_map.get(aid) or {}
        skind = str(sched.get(aid) or "")
        act_label = store.activity_label(aid, now_ms=now_ms, schedule_kind=skind)
        raw_act = (getattr(store, "activities", None) or {}).get(aid) or {}
        act_detail = ""
        if raw_act and int(raw_act.get("until") or 0) > now_ms and raw_act.get("label"):
            rem_min = max(1, int((int(raw_act["until"]) - now_ms) / 60000))
            act_detail = f"{raw_act['label']} (system auto activity, ~{rem_min}m remaining)"
        mood = store.mood_of(aid, now_ms) if hasattr(store, "mood_of") else {}
        hands = store.hands_brief(aid)
        follow = (getattr(store, "following", None) or {}).get(aid) or ""
        listen_door = store.listening_door_of(aid) if hasattr(store, "listening_door_of") else ""
        speak_door = store.speaking_door_of(aid) if hasattr(store, "speaking_door_of") else ""
        pend_acts = store.pending_of(aid) if hasattr(store, "pending_of") else []

        outfit_obj = store.outfit_of(aid) if hasattr(store, "outfit_of") else {}
        match = match_outfit_preset(aid, outfit_obj)
        if match:
            persona_presets[cname] = match
        outfit_vis = store.visible_outfit(aid) if hasattr(store, "visible_outfit") else visible_outfit_text(outfit_obj)

        parts = [f"- {cname}: position=「{pos}」"]
        if rel:
            parts.append(f"relative_to_viewer={rel.get('rel_dir')} (~{rel.get('distance_m')}m), suggested_angle={rel.get('angle_hint')}")
        if act_detail:
            parts.append(f"auto_activity={act_detail}")
        elif act_label:
            parts.append(f"activity={act_label}")
        if mood and mood.get("label"):
            parts.append(f"mood={mood['label']}")
        if skind:
            parts.append(f"schedule={skind}")
        if hands:
            parts.append(f"hands={hands}")
        if follow:
            parts.append(f"following={names.get(follow, follow)}")
        if listen_door:
            parts.append(f"listening_at_door_to={listen_door}")
        if speak_door:
            parts.append(f"speaking_toward_door_to={speak_door}")
        if pend_acts:
            ptxt = "; ".join(f"{a.get('hand')}:{a.get('part')}->{a.get('target_name') or a.get('text') or ''}" for a in pend_acts[:3])
            parts.append(f"active_interactions={ptxt}")
        if match:
            if match["exact"]:
                parts.append(f"outfit_set=EXACT preset 「{match['preset_name']}」 ({match['preset_label']})")
            else:
                cov = int(round(match["coverage"] * 100))
                deltas = []
                if match["missing"]:
                    deltas.append("missing: " + ", ".join(match["missing"][:6]))
                if match["extra"]:
                    deltas.append("added: " + ", ".join(match["extra"][:6]))
                if match["modified"]:
                    deltas.append("modified: " + ", ".join(match["modified"][:4]))
                delta_str = "; ".join(deltas)
                parts.append(f"outfit_set=closest 「{match['preset_name']}」 ({cov}% worn" + (f"; {delta_str}" if delta_str else "") + ")")
        if outfit_vis:
            parts.append(f"visible clothing ONLY: {outfit_vis}")
        if gaze_target_id == aid:
            parts.append("【PRIMARY GAZE FOCUS】")
        char_lines.append("; ".join(parts))

    # 用户本人待发交互与门边状态
    user_pending = store.pending_of("user")
    user_listen = store.listening_door_of("user") if hasattr(store, "listening_door_of") else ""
    user_speak = store.speaking_door_of("user") if hasattr(store, "speaking_door_of") else ""

    # 地面掉落衣物 & 书桌物件
    dropped = store.dropped_clothes_at(rid) if hasattr(store, "dropped_clothes_at") else []
    dropped_text = "、".join(
        f"{d.get('name') or d.get('id')}({d.get('position') or '地面'})" for d in dropped[:8] if isinstance(d, dict)
    )
    desk_items = room.get("desk_items") or []
    desk_text = "、".join(str(x.get("title") or "").strip() for x in desk_items[:6] if isinstance(x, dict) and x.get("title"))

    # 近期对话、动作及系统人设自动活动日志
    recent_lines: list[str] = []
    for entry in store.visible_logs_for("user", rid, limit=12):
        kind = entry.get("kind")
        txt = str(entry.get("text") or "").strip()
        if not txt:
            continue
        if kind in ("say", "speech", "action"):
            who = entry.get("sender_name") or entry.get("sender") or ""
            recent_lines.append(f"{who}: {txt[:90]}")
        elif kind == "sys" and any(n and n in txt for n in involved_names):
            recent_lines.append(f"[auto] {txt[:90]}")

    facs = [str(f.get("label") or "").strip() for f in (room.get("facilities") or []) if f.get("label")]
    fac_text = "、".join(facs[:12]) if facs else "室内常规陈设"

    if gaze_target_name:
        gaze_desc = f"Looking directly at {gaze_target_name}" + (f" ({gaze_text})" if gaze_text else "")
        caption = f"目光聚焦：{gaze_target_name}" + (f" · {gaze_text[:28]}" if gaze_text else "")
    elif gaze_text:
        gaze_desc = f"Gaze direction / focus: {gaze_text}"
        caption = f"场景：{gaze_text[:32]}"
    else:
        gaze_desc = f"Looking naturally across the room from 「{user_pos}」"
        caption = f"场景 · {room.get('name', rid)}（{user_pos}）"

    return {
        "room": room,
        "rid": rid,
        "now_str": now_dt.strftime("%Y-%m-%d %H:%M"),
        "light_phase": resolved_light,
        "lamp_mode": eff_lamp,
        "user_pos": user_pos,
        "user_hands": user_hands,
        "user_pending": user_pending,
        "user_listen": user_listen,
        "user_speak": user_speak,
        "gaze_desc": gaze_desc,
        "caption": caption,
        "involved_names": involved_names,
        "persona_presets": persona_presets,
        "char_lines": char_lines,
        "rel_map": rel_map,
        "pov": pov,
        "dropped_text": dropped_text,
        "desk_text": desk_text,
        "fac_text": fac_text,
        "recent_lines": recent_lines[-6:],
    }


def _viewer_foreground_clothing(outfit_vis: str) -> str:
    """第一人称视角前景仅保留可能入镜的上衣袖口/手腕配饰，剔除下装/鞋子/包袋/道具以免生图模型把它们堆在书桌上。"""
    s = str(outfit_vis or "").strip()
    if not s:
        return ""
    keep: list[str] = []
    for part in s.replace("；", ";").split(";"):
        p = part.strip()
        if not p:
            continue
        if p.startswith(("身体：", "身体:", "手臂：", "手臂:")):
            keep.append(p)
    return "；".join(keep)


def build_snapshot_prompt(store, names: dict[str, str], *, gaze_action: dict | None = None,
                          extra_note: str = "", light_phase: str = "", lamp_mode: str = "",
                          schedule_map: dict[str, str] | None = None,
                          has_room_screenshot: bool = False,
                          history_mode: str = "",
                          aspect_ratio: str = "") -> tuple[str, list[str], str]:
    """根据小屋完整状态构建第一人称场景（「立绘」）生图提示词。

    返回 (prompt_text, involved_persona_names, short_caption)。
    """
    ctx = _gather_room_context(
        store, names, gaze_action=gaze_action, light_phase=light_phase,
        lamp_mode=lamp_mode, schedule_map=schedule_map,
    )
    room = ctx["room"]
    lock_note = "Door is LOCKED from inside." if room.get("locked_inside") else "Door is unlocked."

    pov = ctx["pov"]
    is_close = pov.get("view_mode") == "close"
    ambience_text = str(room.get("ambience") or "").strip()
    if ambience_text and ctx["light_phase"] == "night":
        if any(k in ambience_text for k in ("阳光", "日光", "晨光", "艳阳", "午后")):
            ambience_text = ""
    if ambience_text and is_close:
        if any(k in ambience_text for k in ("家具沿墙", "房间中央宽敞", "中央宽敞", "宽敞舒适")):
            ambience_text = ""
    gaze_desc = ctx["gaze_desc"]
    if is_close and gaze_desc.startswith("Looking naturally across the room"):
        gaze_desc = f"Looking straight ahead at close range from 「{ctx['user_pos']}」 (tight close-up)"
    lines = [
        "CRITICAL — THIS IS A STRICT FIRST-PERSON POV PHOTOGRAPH SEEN DIRECTLY THROUGH THE VIEWER'S OWN EYES!",
        f"CAMERA ANCHOR & FACING: {pov['facing_label']}.",
        f"CAMERA HEIGHT & FRAMING: {pov['eye_level']}.",
        f"FOREGROUND RULE: {pov['foreground']}",
        "VISIBLE ITEMS INSIDE THIS CAMERA CROP (ONLY draw these — crop tightly, do NOT pull back to show the rest of the room!):",
        f"- DIRECTLY AHEAD (center wall): {'、'.join(pov['front']) or 'wall'}",
        f"- LEFT FRAME EDGE (only edge/corner visible): {'、'.join(pov['left']) or 'plain wall'}",
        f"- RIGHT FRAME EDGE (only edge/corner visible): {'、'.join(pov['right']) or 'plain wall'}",
    ]
    if not is_close and pov.get("behind"):
        lines.append(f"- BEHIND THE VIEWER (out of frame): {'、'.join(pov['behind'])}")
    if aspect_ratio in ("9:16", "3:4"):
        lines.append("Vertical tall framing: keep the main visual focus cleanly centered inside the middle 70% width.")
    lines.extend([
        "",
        "STRICT CONSISTENCY RULES:",
        "- Strictly first-person POV. NEVER show the viewer's face, head, or full body.",
        "- If the viewer's hands rest on the desk/piano, show only the hands/forearms at the bottom foreground edge.",
        "- Each piece of furniture in the room exists EXACTLY ONCE.",
        "- Depict ONLY the visible outer clothing listed below; preserve character faces/hair/eyes/ears strictly from matched reference sheets.",
    ])
    if has_room_screenshot:
        if is_close:
            lines.append(
                "- Carefully follow the attached 3D isometric cutaway ONLY for exact furniture/window height proportions (specifically how low the window sill sits right above the desk!), "
                "desk lamp style & left-corner placement, wood/wall materials, colors, and the immediate left/right adjacent edges right next to the viewer! "
                "DO NOT zoom out to fit the whole cutaway into the image!"
            )
        else:
            lines.append(
                "- STRICTLY FOLLOW the attached 3D isometric cutaway for EVERY visible piece of furniture's wall, height proportion, adjacency, and left-to-right order! "
                "Place the camera inside the room at the viewer's exact eye level above (NOT the elevated isometric corner angle!)."
            )
    if pov.get("wall_order"):
        lines.append("EXACT WALL-BY-WALL FURNITURE ORDER FROM THE ROOM LAYOUT DIAGRAM:")
        for wline in pov["wall_order"]:
            lines.append(f"- {wline}")
    if history_mode == "light_sibling":
        lines.append("- A sibling-lighting render (lamp vs ceiling light) is attached: PRESERVE the exact camera angle, furniture placement, character pose, expression, and clothing — change ONLY the illumination, shadows, and lamp/ceiling light state.")
    elif history_mode == "position_history":
        lines.append("- A previous render from this exact viewer position is attached: keep consistent room architecture, wall/floor materials, and perspective while updating characters, poses, lighting, and objects to the CURRENT state below.")

    lines.extend([
        "",
        f"CURRENT TIME: {ctx['now_str']} ({LIGHT_PHASE_LABELS.get(ctx['light_phase'], '白昼')} / 照明：{LAMP_LABELS.get(ctx['lamp_mode'], '关灯')})",
        f"LIGHTING: {_lighting_prompt_block(ctx['light_phase'], ctx['lamp_mode'])}",
        f"ROOM: {room.get('name', ctx['rid'])} [{room.get('theme', '')}]"
        + (f" — {ambience_text}" if ambience_text else "")
        + f" ({lock_note})",
    ])
    if not is_close:
        lines.append(f"FACILITIES: {ctx['fac_text']}")
    if ctx["desk_text"]:
        lines.append(f"ITEMS ON DESK: {ctx['desk_text']}")
    elif is_close:
        lines.append("ITEMS ON DESK: none — keep the tabletop clean and bare except for the small desk lamp on the far left corner (do NOT invent pen cups, wooden boxes, extra books, bags, or clutter).")
    if ctx["dropped_text"]:
        lines.append(f"CLOTHING DROPPED IN ROOM: {ctx['dropped_text']}")

    user_extra = []
    if ctx["user_listen"]:
        user_extra.append(f"listening closely at the door to {ctx['user_listen']}")
    if ctx["user_speak"]:
        user_extra.append(f"speaking toward the door to {ctx['user_speak']}")
    if ctx["user_pending"]:
        user_extra.append("pending: " + "; ".join(f"{a.get('hand')}:{a.get('part')}->{a.get('target_name') or a.get('text')}" for a in ctx["user_pending"][:3]))
    user_outfit_vis = _viewer_foreground_clothing(store.visible_outfit("user") if hasattr(store, "visible_outfit") else "")
    lines.append(
        f"VIEWER POSITION: 「{ctx['user_pos']}」; VIEWER HANDS: {ctx['user_hands']}"
        + (f"; VIEWER FOREGROUND SLEEVES/WRIST ONLY (do NOT place bags/props/items on desk): {user_outfit_vis}" if user_outfit_vis else "")
        + (f"; {'; '.join(user_extra)}" if user_extra else "")
    )
    lines.append(f"CAMERA GAZE / FOCUS: {gaze_desc}")
    if extra_note:
        lines.append(f"USER EXTRA NOTE: {extra_note}")
    if ctx["char_lines"]:
        lines.append("CHARACTERS PRESENT IN ROOM (match exact pose, angle, activity, and outfit):")
        lines.extend(ctx["char_lines"])
    elif is_close:
        lines.append("NO OTHER CHARACTERS PRESENT: compose a serene, lived-in tight close-up first-person view directly from the viewer's seat/spot (NO wide room view, NO second desk!).")
    else:
        lines.append("NO OTHER CHARACTERS PRESENT: compose a serene, lived-in first-person view of the empty room from the viewer's position.")
    if ctx["recent_lines"]:
        lines.append("RECENT MOMENT & AUTO-ACTIVITY LOGS:")
        lines.extend(ctx["recent_lines"])

    return "\n".join(x for x in lines if x is not None and (x != "" or True)), ctx["involved_names"], ctx["caption"]


def build_standee_prompt(store, names: dict[str, str], target_actor_id: str, *,
                         extra_note: str = "", light_phase: str = "", lamp_mode: str = "",
                         schedule_map: dict[str, str] | None = None,
                         has_room_screenshot: bool = False,
                         history_mode: str = "") -> tuple[str, dict]:
    """构建单个角色立牌（纯白干净背景、匹配当前动作与 45°/背向等距角度）的生图提示词。"""
    ctx = _gather_room_context(
        store, names, light_phase=light_phase, lamp_mode=lamp_mode, schedule_map=schedule_map,
    )
    room = ctx["room"]
    aid = str(target_actor_id or "")
    target_name = names.get(aid, aid)
    pos = store.position_of(aid)
    rel = ctx["rel_map"].get(aid) or {}
    outfit_obj = store.outfit_of(aid) if hasattr(store, "outfit_of") else {}
    match = match_outfit_preset(aid, outfit_obj)
    outfit_vis = store.visible_outfit(aid) if hasattr(store, "visible_outfit") else visible_outfit_text(outfit_obj)
    skind = str((schedule_map or {}).get(aid) or "")
    act_label = store.activity_label(aid, schedule_kind=skind)
    raw_act = (getattr(store, "activities", None) or {}).get(aid) or {}
    act_txt = str(raw_act.get("label") or act_label or "standing calmly")
    angle_hint = rel.get("angle_hint") or "three-quarter isometric view matching the room perspective"

    if aid == "user":
        lines = [
            "Generate a single clean miniature WHITE MATTE PLASTIC MANNEQUIN standee sprite wearing the viewer's CURRENT CLOTHING for an isometric 2.5D room diorama.",
            "STRICT MATERIAL & CUTOUT RULES:",
            "- The figure's head, neck, hands, and any exposed skin are a minimalist smooth matte WHITE molded plastic mannequin/pawn (blank sculpted head, NO facial features, NO hair detail — clean matte white plastic with soft studio shading).",
            "- Dress this white plastic mannequin FAITHFULLY in the exact VISIBLE CLOTHING listed below (realistic fabric colors, textures, folds, sleeves, shoes, and bags/accessories — do NOT invent or expose hidden/underneath garments!).",
            "- Place the dressed figurine centered on a PURE SOLID UNIFORM MID-GRAY (#707880) flat background with generous empty margin around the entire silhouette. ZERO floor shadow, ZERO scenery, ZERO text, ZERO frame.",
            "- Do NOT draw room furniture (no chair/bed/desk). Match the exact pose and viewing angle below.",
            f"- Pose & angle to match the isometric room: {angle_hint}.",
            f"CURRENT TIME & LIGHTING: {ctx['now_str']} — {_lighting_prompt_block(ctx['light_phase'], ctx['lamp_mode'])}",
            f"VISIBLE CLOTHING ONLY: {outfit_vis}",
        ]
        if extra_note:
            lines.append(f"EXTRA NOTE: {extra_note}")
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
        "Generate a single clean full-body REALISTIC / LIFELIKE HUMAN TEXTURED CHARACTER STANDEE sprite for an isometric 2.5D room diorama.",
        "STRICT STANDEE / REALISM / CUTOUT RULES:",
        "- Render with LIFELIKE REALISTIC HUMAN TEXTURE (natural skin tone and subtle shading, individual realistic hair strands, real woven fabric folds, realistic leather/cotton/velvet material sheen, natural physically based lighting — like a lifelike realistic-textured photographic cutout standee, NOT flat cel-shaded cartoon!).",
        "- Strictly preserve the character's exact facial likeness, hair color/style, eye color, body proportions, and outfit design from the matched outfit turnaround reference (casual/formal outfits have strictly normal human ears — NO cat ears/dragon horns unless wearing their impression outfit!).",
        "- Place the character centered with generous pure SOLID FLAT WHITE (#FFFFFF) empty margin around the entire silhouette, hair tips, and shoes. ZERO floor shadow, ZERO scenery, ZERO text, ZERO frame.",
        "- Do NOT draw room furniture (no full bed/desk/walls). If seated (e.g., on a chair or piano bench), show the seated posture cleanly with legs/skirt poised naturally so the sprite can sit onto the room's furniture.",
        f"- Pose & angle to match the isometric room: {angle_hint}.",
    ]
    if has_room_screenshot:
        lines.append("- The attached isometric room screenshot shows the exact room layout and camera angle; match the character's perspective/lighting direction accordingly.")
    if history_mode == "light_sibling":
        lines.append("- A sibling-lighting standee is attached: PRESERVE the exact silhouette, pose, face, and clothing — adjust ONLY the lighting tint and shading (warm desk-lamp rim light vs even ceiling light).")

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
    if ctx["recent_lines"]:
        lines.append("RECENT ROOM CONTEXT:")
        lines.extend(ctx["recent_lines"][-4:])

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
