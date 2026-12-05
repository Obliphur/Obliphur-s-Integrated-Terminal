# -*- coding: utf-8 -*-
"""小屋第一人称「记录」拍照：参考图库管理、场景提示词构建与照片存储。"""

from __future__ import annotations

import datetime
import json
import os
import time
import uuid

import ai_assist
from .comm_wardrobe import visible_outfit_text

ASPECT_RATIOS = ("16:9", "4:3", "1:1", "3:4", "9:16")
IMAGE_SIZES = ("1K", "2K")
DEFAULT_SNAPSHOT_OPTS = {"aspect_ratio": "16:9", "image_size": "1K"}
BG_TAG = "背景"

_EXT_BY_MIME = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/webp": ".webp",
    "image/gif": ".gif",
}


class SnapshotRefStore:
    """管理用户在设置里自行添加的参考图，每张标注为 [人设名] 或「背景」。"""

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
        for row in data:
            if not isinstance(row, dict):
                continue
            rid = str(row.get("id") or "").strip()
            tag = str(row.get("tag") or "").strip()
            filename = os.path.basename(str(row.get("file") or "").strip())
            if not rid or not tag or not filename:
                continue
            path = os.path.join(self.dir, filename)
            if os.path.isfile(path):
                self.items.append({
                    "id": rid,
                    "tag": tag,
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

    def add_image(self, src_path: str, tag: str, note: str = "") -> dict | None:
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
            "file": filename,
            "note": str(note or "").strip()[:80],
            "ts": int(time.time() * 1000),
        }
        self.items.append(entry)
        self.save()
        return entry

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

    def match_references(self, persona_names: list[str], *, max_per_persona: int = 2,
                         max_bg: int = 2) -> list[tuple[bytes, str]]:
        """只挑选当前涉及人设的参考图 + 标注为「背景」的参考图。"""
        want = {str(n).strip().casefold() for n in (persona_names or ()) if str(n).strip()}
        out: list[tuple[bytes, str]] = []
        per_counts: dict[str, int] = {}
        bg_count = 0
        for row in self.items:
            tag = str(row.get("tag") or "").strip()
            if not tag:
                continue
            is_bg = tag in (BG_TAG, "background", "bg")
            if is_bg:
                if bg_count >= max_bg:
                    continue
                bg_count += 1
                label = "Background / Room environment" + (f" ({row['note']})" if row.get("note") else "")
            else:
                key = tag.casefold()
                if key not in want:
                    continue
                if per_counts.get(key, 0) >= max_per_persona:
                    continue
                per_counts[key] = per_counts.get(key, 0) + 1
                label = f"Character: {tag}" + (f" ({row['note']})" if row.get("note") else "")
            path = os.path.join(self.dir, row["file"])
            try:
                with open(path, "rb") as f:
                    raw = f.read()
                if raw:
                    out.append((raw, label))
            except OSError:
                continue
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


def _time_lighting_hint() -> str:
    hour = datetime.datetime.now().hour
    if 5 <= hour < 8:
        return "early morning soft golden light through the window"
    if 8 <= hour < 16:
        return "natural daytime indoor lighting"
    if 16 <= hour < 19:
        return "warm late afternoon / sunset light"
    if 19 <= hour < 23:
        return "warm cozy indoor evening lamp lighting"
    return "quiet late-night dim warm lamp lighting"


def build_snapshot_prompt(store, names: dict[str, str], *, gaze_action: dict | None = None,
                          extra_note: str = "") -> tuple[str, list[str], str]:
    """根据小屋当前状态、目光方向与可见衣物构建第一人称生图提示词。

    返回 (prompt_text, involved_persona_names, short_caption)。
    """
    room = store.current_room()
    rid = room["id"]
    occ_ids = store.occupants_in(rid)
    user_pos = store.position_of("user")
    user_hands = store.hands_brief("user")

    # 确定目光聚焦对象与描述
    gaze = gaze_action
    if gaze is None:
        for act in store.pending_of("user"):
            if act.get("hand") == "gaze" or act.get("part") in ("gaze", "目光注视"):
                gaze = act
                break

    gaze_target_id = str((gaze or {}).get("target_id") or "").strip()
    gaze_target_name = str((gaze or {}).get("target_name") or "").strip()
    gaze_text = str((gaze or {}).get("text") or "").strip()

    # 仅收集当前在场（且优先目光聚焦）的角色信息；衣物严格只取可见衣物
    involved_names: list[str] = []
    char_lines: list[str] = []
    for aid in occ_ids:
        if aid == "user":
            continue
        cname = names.get(aid, aid)
        involved_names.append(cname)
        pos = store.position_of(aid)
        act_label = store.activity_label(aid)
        hands = store.hands_brief(aid)
        outfit_vis = ""
        if hasattr(store, "visible_outfit"):
            outfit_vis = store.visible_outfit(aid)
        elif hasattr(store, "outfits") and aid in store.outfits:
            outfit_vis = visible_outfit_text(store.outfits[aid])
        parts = [f"- {cname}: located at 「{pos}」"]
        if act_label:
            parts.append(f"activity: {act_label}")
        if hands:
            parts.append(f"hands: {hands}")
        if outfit_vis:
            parts.append(f"visible clothing ONLY: {outfit_vis}")
        if gaze_target_id == aid:
            parts.append("【PRIMARY GAZE FOCUS】")
        char_lines.append("; ".join(parts))

    # 最近几条同房间日志作为氛围参考（不含隐私或未见衣物）
    recent_lines: list[str] = []
    for entry in store.visible_logs_for("user", rid, limit=6):
        kind = entry.get("kind")
        if kind in ("speech", "action"):
            who = entry.get("sender_name") or entry.get("sender") or ""
            txt = str(entry.get("text") or "").strip()
            if txt:
                recent_lines.append(f"{who}: {txt[:80]}")

    facs = [str(f.get("label") or "").strip() for f in (room.get("facilities") or []) if f.get("label")]
    fac_text = "、".join(facs[:10]) if facs else "室内常规陈设"

    if gaze_target_name:
        gaze_desc = f"Looking directly at {gaze_target_name}" + (f" ({gaze_text})" if gaze_text else "")
        caption = f"目光聚焦：{gaze_target_name}" + (f" · {gaze_text[:28]}" if gaze_text else "")
    elif gaze_text:
        gaze_desc = f"Gaze direction / focus: {gaze_text}"
        caption = f"记录：{gaze_text[:32]}"
    else:
        gaze_desc = f"Looking naturally across the room from 「{user_pos}」"
        caption = f"记录 · {room.get('name', rid)}（{user_pos}）"

    lines = [
        "Generate a single immersive FIRST-PERSON POV photograph/illustration seen directly through the viewer's own eyes.",
        "STRICT CAMERA RULES:",
        "- Strictly first-person POV. NEVER show the viewer's face, head, or full body.",
        "- If the viewer's hands are holding someone or interacting nearby, only show the viewer's hand/forearm naturally at the bottom foreground edge.",
        "- Follow the character reference images and background reference images faithfully when provided.",
        "- Depict ONLY the visible outer clothing listed below; do not invent or expose hidden/underneath garments.",
        "",
        f"ROOM: {room.get('name', rid)} — {room.get('ambience', '')}",
        f"NEARBY FACILITIES: {fac_text}",
        f"LIGHTING: {_time_lighting_hint()}",
        f"VIEWER POSITION: 「{user_pos}」; VIEWER HANDS: {user_hands}",
        f"CAMERA GAZE / FOCUS: {gaze_desc}",
    ]
    if extra_note:
        lines.append(f"EXTRA COMPOSITION NOTE: {extra_note}")
    if char_lines:
        lines.append("CHARACTERS PRESENT IN ROOM:")
        lines.extend(char_lines)
    if recent_lines:
        lines.append("RECENT MOMENT CONTEXT:")
        lines.extend(recent_lines[-4:])

    return "\n".join(lines), involved_names, caption
