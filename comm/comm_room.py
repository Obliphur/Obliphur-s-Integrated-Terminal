# -*- coding: utf-8 -*-
"""古早文字游戏房间系统（PC 优先）：等宽对齐字符画地图、分人设专属房间、钥匙与内部反锁、牵手/跟随带人、位置互动、按条数解锁部位与 NPC 自主活动。"""

import copy
import json
import os
import random
import re
import shutil
import threading
import time
import unicodedata
import uuid

from .room_time import ambience_set, room_ambience

from .comm_packages import PackageMixin
from .room_actor_actions import object_intent, options as actor_object_options

from i18n import tr
from .comm_wardrobe import (PARTS, PART_LABELS, default_items, normalize_items, normalize_outfit,
                            default_outfit, normalize_modifiers, toggle_worn, visible_outfit_text,
                            visible_item_ids, outfit_coverage_error, ensure_persona_bra)

ROOM_FILE = "comm_rooms.json"
_ROOM_LOCKS = {}
MAX_ROOM_LOGS = 500
CUSTOM_PART_MIN_MSGS = 200
HOLD_HAND_MIN_MSGS = 100
HAND_USED_TTL_MS = 60_000          # 「刚刚用过」的手保持显示的时间，过后自动恢复自由
HAND_STATES = ("free", "holding", "held", "bound", "used")
# 手部动作碰到对方哪只手：空字符串表示与施动的手同侧（对方的左手/右手则明确指定）
HAND_TARGET_SIDES = {
    "对方的左手": "left",
    "对方的右手": "right",
    "手掌 / 指尖": "",
    "手臂 / 手腕": "",
}

# ---- 注意力（1.0.815）----
# 每个实体的注意力是 0~1 的连续量，按半衰期衰减：达到阈值才算「还在对话里」，由模型接管回合；
# 低于阈值走系统生活模拟（perform_idle_system_step），不调 API。用户叫名字 / 触碰永远能把人叫醒。
ATTENTION_WAKE = 0.35               # 阈值：达到即由模型接管
ATTENTION_HALF_MIN = 15             # 半衰期（分钟），由设置 room_npc_idle_min 覆盖
ATTENTION_SPEECH = 1.0              # 同房间听到用户说话 / 被轻声叫到
ATTENTION_SUMMON = 1.0              # 被叫到名字（可以隔着房间）
ATTENTION_TOUCH = 0.9               # 被触碰 / 被牵手 / 被束缚
ATTENTION_PHONE = 0.8               # 手机沟通里收到用户消息
ATTENTION_ENTER = 0.5               # 走进用户所在的房间
ATTENTION_LEAVE = 0.6               # 离开用户所在的房间时扣掉（用户走开对留下的人也成立）
ATTENTION_AUTO_PER_HOUR = 8         # 每实体每小时自主开口的上限；用户叫 / 触碰不受限
ATTENTION_HEARD_MAX = 5             # 当时没答上的呼唤最多记几条

# ---- 房间连接、门与音量（1.0.815）----
# 房间之间靠 doors 相连（双向），门只有所在房间的里侧能锁；只有相邻的房间能走过去。
VOLUMES = ("normal", "whisper", "shout")
VOLUME_LEVELS = {"whisper": 0, "normal": 1, "shout": 2}
VOLUME_LABELS = {"normal": "正常音量", "whisper": "轻语", "shout": "大声呼喊"}
LOCKED_DOOR_MASK_RATIO = 0.6                # 门反锁时听到的门内内容随机屏蔽 60% 字符
LOCKED_DOOR_MASK_CHAR = "□"
QUIET_LABELS = ("弹琴", "看书", "休息")        # 需要安静的活动：被大声喊到会不高兴
MOOD_MINUTES = 8                            # 被打扰的不快持续多久


def is_door_position(pos: str) -> bool:
    """判断室内位置是否在门边。"""
    low = str(pos or "").strip().lower()
    if not low or "柜门" in low:
        return False
    return "门" in low or "door" in low


def volume_at_least(volume: str, minimum: str = "normal") -> bool:
    """判断发言音量是否大于等于指定档位（whisper < normal < shout）。"""
    vol = str(volume or "normal").lower()
    base = str(minimum or "normal").lower()
    return VOLUME_LEVELS.get(vol, VOLUME_LEVELS["normal"]) >= VOLUME_LEVELS.get(base, VOLUME_LEVELS["normal"])


def mask_locked_door_text(text: str, ratio: float = LOCKED_DOOR_MASK_RATIO, rng=None) -> str:
    """门反锁时对听到的门内文本随机屏蔽指定比例（默认 60%）的非空白字符。"""
    raw = str(text or "")
    if not raw:
        return ""
    indices = [idx for idx, ch in enumerate(raw) if not ch.isspace()]
    if not indices:
        return raw
    clamped = max(0.0, min(1.0, float(ratio)))
    mask_count = int(round(len(indices) * clamped))
    if clamped > 0 and mask_count == 0:
        mask_count = 1
    picker = rng if rng is not None else random
    chosen = set(picker.sample(indices, min(len(indices), mask_count)))
    return "".join(LOCKED_DOOR_MASK_CHAR if idx in chosen else ch for idx, ch in enumerate(raw))

IDLE_ACTIVITIES = (
    ("弹琴", 20, 30, "{who} 坐到钢琴前，静静弹起了琴（预计 {m} 分钟）。"),
    ("看书", 20, 40, "{who} 从书架抽出一本书，安静地翻阅起来（预计 {m} 分钟）。"),
    ("休息", 15, 25, "{who} 靠在椅子上闭目养神，打算休息一会儿（预计 {m} 分钟）。"),
    ("泡茶", 10, 20, "{who} 沏了一壶热茶，慢慢啜饮着小憩（预计 {m} 分钟）。"),
    ("窗边发呆", 10, 20, "{who} 走到窗边望向外面，静静吹了会儿风（预计 {m} 分钟）。"),
)

FACILITY_ACTIONS = {
    "piano": "音乐演奏 / 曲库",
    "bookshelf": "打开共读",
    "desk": "专注计时 / 联合行动",
    "board": "合约",
    "door": "切换房间 / 离开",
    "position": "移动到此位置",
    "custom": "设施互动",
    "timer": "打开专注计时器",
    "contract": "打开合约页",
    "music": "打开音乐演奏",
    "coread": "打开共读",
    "joint": "发起联合行动",
    "wardrobe": "打开衣柜换装",
    "cabinet": "打开三层储物柜",
}

CABINET_LAYERS = (
    ("top", "上层"),
    ("middle", "中层"),
    ("bottom", "下层"),
)
MAX_CABINET_ITEMS_PER_LAYER = 30
MAX_DESK_ITEMS = 12

# (part_id, display_label, min_messages)
ACTION_CHANNEL_LABELS = {
    "left": "左手",
    "right": "右手",
    "gaze": "目光",
}

BODY_PARTS = (
    ("gaze", "目光注视", 0),
    ("shoulder", "肩膀", 0),
    ("hand", "手掌 / 指尖", 50),
    ("target_left_hand", "对方的左手", 50),
    ("target_right_hand", "对方的右手", 50),
    ("wrist", "手臂 / 手腕", 50),
    ("head", "头顶 / 发丝", 50),
    ("cheek", "脸颊", 120),
    ("ear", "耳畔", 120),
    ("waist", "后背 / 腰侧", 200),
    ("hug", "拥抱 / 拉近", 200),
)


# 小屋互动动作对应的基础 (Valence 效价, Tension 张力) 数值与冷却条件键
# 实际结算时会走 OIT 原生的冷却递减、连锁倍率、时段倍率与爆发倍率
ROOM_ACTION_VT: dict[str, tuple[str, int, int]] = {
    "目光注视": ("room_gaze", 2, 2),
    "肩膀": ("room_shoulder", 3, 4),
    "手掌 / 指尖": ("room_hand", 5, 6),
    "对方的左手": ("room_target_left_hand", 5, 6),
    "对方的右手": ("room_target_right_hand", 5, 6),
    "牵手带走": ("room_hold", 5, 6),
    "手臂 / 手腕": ("room_wrist", 4, 6),
    "头顶 / 发丝": ("room_head", 6, 5),
    "脸颊": ("room_cheek", 7, 9),
    "耳畔": ("room_ear", 6, 12),
    "后背 / 腰侧": ("room_waist", 7, 11),
    "拥抱 / 拉近": ("room_hug", 9, 10),
    "靠在墙边拉近距离": ("room_lean_wall", 5, 10),
    "按在墙上 / 抵在墙边": ("room_pin_wall", 4, 15),
    "坐到身旁 / 腿上": ("room_sit_close", 8, 12),
    "按在椅子上": ("room_pin_chair", 4, 14),
}


def room_action_vt(part: str, secret: bool = False) -> tuple[str, int, int]:
    """返回小屋动作的 (条件键, 基础 V 增量, 基础 T 增量)；设施互动不产生 V/T。"""
    clean = str(part or "").strip()
    if not clean or clean == "设施":
        return "", 0, 0
    cond, v, t = ROOM_ACTION_VT.get(clean, ("room_custom", 6, 10))
    if secret:
        t += 3
    return cond, v, t


def display_width(text: str) -> int:
    """按 Windows 等宽字体 (NSimSun) 规则计算显示列宽：W/F/A（含汉字与框线）占 2 列，其余占 1 列。"""
    w = 0
    for ch in str(text or ""):
        w += 2 if unicodedata.east_asian_width(ch) in ("W", "F", "A") else 1
    return w


def _pad_right(text: str, target_w: int) -> str:
    diff = target_w - display_width(text)
    return text + (" " * max(0, diff))


def align_room_map(lines: list[str]) -> list[str]:
    """将字符画房间的上下边框与每一行内部内容对齐到完全一致的显示列宽。"""
    raw = [str(l).rstrip() for l in (lines or []) if str(l).strip()]
    if not raw:
        return ["┌──────────────────────────┐", "│                          │", "└───────────[门]───────────┘"]

    # 剥离外框，算出统一内部宽度（偶数，方便用宽度为 2 的 '─' 精确铺满）
    parsed = []
    inner_w = 34
    for idx, line in enumerate(raw):
        if idx == 0 and line.startswith("┌") and line.endswith("┐"):
            mid = line[1:-1].strip("─ ")
            parsed.append(("top", mid))
            inner_w = max(inner_w, display_width(mid) + 8)
        elif idx == len(raw) - 1 and line.startswith("└") and line.endswith("┘"):
            mid = line[1:-1].strip("─ ")
            parsed.append(("bottom", mid))
            inner_w = max(inner_w, display_width(mid) + 8)
        elif line.startswith("│"):
            content = line[1:-1] if line.endswith("│") and len(line) >= 2 else line[1:]
            content = content.rstrip()
            parsed.append(("body", content))
            inner_w = max(inner_w, display_width(content) + 2)
        else:
            parsed.append(("body", line))
            inner_w = max(inner_w, display_width(line) + 2)

    if inner_w % 2 == 1:
        inner_w += 1

    def _border_line(left_ch: str, right_ch: str, token: str) -> str:
        tok = token.strip()
        if not tok:
            return left_ch + ("─" * (inner_w // 2)) + right_ch
        tw = display_width(tok)
        rem = max(0, inner_w - tw)
        # 如果剩余列数为奇数，给左右补一个空格对齐到偶数，确保总列宽严格等于 inner_w
        left_pad = ""
        if rem % 2 == 1:
            left_pad = " "
            rem -= 1
        left_dashes = (rem // 2) // 2
        right_dashes = (rem // 2) - left_dashes
        out = left_ch + ("─" * left_dashes) + left_pad + tok + ("─" * right_dashes) + right_ch
        return out

    aligned = []
    for kind, content in parsed:
        if kind == "top":
            aligned.append(_border_line("┌", "┐", content))
        elif kind == "bottom":
            aligned.append(_border_line("└", "┘", content))
        else:
            aligned.append("│" + _pad_right(content, inner_w) + "│")
    return aligned


def part_required_msgs(part_key_or_label: str) -> int:
    s = str(part_key_or_label or "").strip()
    for pid, label, req in BODY_PARTS:
        if s == pid or s == label:
            return req
    for _pid, label, req in ALL_POSITION_INTERACTIONS:
        if s == label:
            return req
    return CUSTOM_PART_MIN_MSGS


def part_allowed(part_key_or_label: str, msg_count: int) -> tuple[bool, int]:
    req = part_required_msgs(part_key_or_label)
    return int(msg_count or 0) >= req, req


# 基于位置的特色互动：(id, label, min_msgs)
WALL_INTERACTIONS = (
    ("lean_wall", "靠在墙边拉近距离", 50),
    ("pin_wall", "按在墙上 / 抵在墙边", 120),
)
CHAIR_INTERACTIONS = (
    ("lean_chair", "扶着椅背俯身靠近", 50),
    ("pin_chair", "按在椅子上", 120),
    ("sit_lap", "坐到身旁 / 腿上", 200),
)
NEAR_INTERACTIONS = (
    ("lean_beside", "并肩靠在旁边", 0),
    ("press_beside", "撑在身侧圈住对方", 120),
)
ALL_POSITION_INTERACTIONS = WALL_INTERACTIONS + CHAIR_INTERACTIONS + NEAR_INTERACTIONS


def position_interactions_for(user_pos: str, target_pos: str) -> list[tuple[str, str, int]]:
    """根据用户或目标角色当前所在位置，返回额外解锁的位置互动列表。"""
    combined = f"{user_pos or ''} {target_pos or ''}"
    out = []
    if "墙" in combined:
        out.extend(WALL_INTERACTIONS)
    if any(k in combined for k in ("椅", "沙发", "琴凳")):
        out.extend(CHAIR_INTERACTIONS)
    if any(k in combined for k in ("窗", "桌", "琴", "书架", "茶几")):
        out.extend(NEAR_INTERACTIONS)
    # 去重保序
    seen = set()
    uniq = []
    for item in out:
        if item[0] not in seen:
            seen.add(item[0])
            uniq.append(item)
    return uniq


def persona_room_id(persona_name: str) -> str:
    safe = re.sub(r"[^0-9A-Za-z_\u4e00-\u9fff-]+", "_", str(persona_name or "").strip()).strip("_")
    return f"home_{safe or 'persona'}"


def make_persona_room(persona_name: str, display_name: str) -> dict:
    """为指定人设生成默认专属房间（含椅子与墙边位置），默认归该人设所有且持有钥匙。"""
    title = str(display_name or persona_name).strip() or persona_name
    return {
        "id": persona_room_id(persona_name),
        "name": f"{title} 的房间",
        "theme": f"{title} 的专属居室",
        "ambience": f"这里是 {title} 的私人空间，窗边透进柔和的光，书架、钢琴与木椅井然有序。",
        "builtin": True,
        "owner": persona_name,
        "is_public": False,
        "keys": [persona_name],
        "locked_inside": False,
        "locked_by": "",
        "locked_reason": "",
        "doors": {"lounge": {"label": "卧室门"}},
        "ascii_map": [
            "┌──────────────[窗台]──────────────┐",
            "│  [储物柜]              [衣柜]    │",
            "│  [钢琴]                [书架]    │",
            "│  [椅子]                [墙边]    │",
            "│  [床]                            │",
            "│  [茶几]                [书桌]    │",
            "│                                  │",
            "└───────────────[门]───────────────┘",
        ],
        "facilities": [
            {"token": "[窗台]", "label": "窗台", "action": "position", "desc": "走到窗台边吹风、看风景。"},
            {"token": "[储物柜]", "label": "储物柜", "action": "cabinet", "desc": "三层储物柜，存放信件、便签与日常物件。"},
            {"token": "[衣柜]", "label": "衣柜", "action": "wardrobe", "desc": "在这里为当前房间的角色换装。"},
            {"token": "[钢琴]", "label": "钢琴", "action": "piano", "desc": "打开乐曲分析或曲库。"},
            {"token": "[书架]", "label": "书架", "action": "bookshelf", "desc": "抽出一本书开启共读。"},
            {"token": "[椅子]", "label": "椅子", "action": "position", "desc": "坐到椅子上，或靠近椅子触发位置互动。"},
            {"token": "[床]", "label": "床", "action": "position", "desc": "在床边坐下、倚靠或躺下休息。"},
            {"token": "[墙边]", "label": "墙边", "action": "position", "desc": "靠近墙边站立，可触发靠墙/按在墙上等位置互动。"},
            {"token": "[茶几]", "label": "茶几", "action": "position", "desc": "走到茶几旁倒茶小憩。"},
            {"token": "[书桌]", "label": "书桌", "action": "desk", "desc": "进入专注计时或发起联合行动。"},
            {"token": "[门]", "label": "门", "action": "door", "desc": "推门走出房间，前往其他房间。"},
        ],
    }


BUILTIN_ROOMS = {
    "my_home": {
        "id": "my_home",
        "name": "我的房间",
        "theme": "日常居室",
        "ambience": "台灯暖黄，窗外夜色安静，桌旁摆着木椅，计时器微微亮着。",
        "builtin": True,
        "owner": "user",
        "is_public": False,
        "keys": ["user"],
        "locked_inside": False,
        "locked_by": "",
        "locked_reason": "",
        "doors": {"lounge": {"label": "房门"}},
        "ascii_map": [
            "┌──────────────[窗户]──────────────┐",
            "│  [储物柜]              [衣柜]    │",
            "│  [书桌]                [布告板]  │",
            "│  [椅子]                [墙边]    │",
            "│  [床]                            │",
            "│  [钢琴]                [书架]    │",
            "│                                  │",
            "└───────────────[门]───────────────┘",
        ],
        "facilities": [
            {"token": "[窗户]", "label": "窗户", "action": "position", "desc": "走到窗边透透气，看看外面的天色。"},
            {"token": "[储物柜]", "label": "储物柜", "action": "cabinet", "desc": "三层储物柜，存放信件、便签与日常物件。"},
            {"token": "[衣柜]", "label": "衣柜", "action": "wardrobe", "desc": "在这里为当前房间的角色换装。"},
            {"token": "[书桌]", "label": "书桌", "action": "desk", "desc": "打开专注计时器或发起联合行动。"},
            {"token": "[布告板]", "label": "布告板", "action": "board", "desc": "查看合约词条。"},
            {"token": "[椅子]", "label": "椅子", "action": "position", "desc": "坐到椅子上，或靠近椅子触发位置互动。"},
            {"token": "[床]", "label": "床", "action": "position", "desc": "在床边坐下、倚靠或躺下休息。"},
            {"token": "[墙边]", "label": "墙边", "action": "position", "desc": "靠近墙边站立，可触发靠墙/按在墙上等位置互动。"},
            {"token": "[钢琴]", "label": "钢琴", "action": "piano", "desc": "打开乐曲分析或曲库。"},
            {"token": "[书架]", "label": "书架", "action": "bookshelf", "desc": "挑选书籍开启共读。"},
            {"token": "[门]", "label": "门", "action": "door", "desc": "推门走出房间，前往其他房间。"},
        ],
    },
    "lounge": {
        "id": "lounge",
        "name": "公共客厅",
        "theme": "公共聚会客厅",
        "ambience": "宽敞的木质公共客厅，摆着沙发与木椅，谁都可以随时进来闲聊、合奏或看书。",
        "builtin": True,
        "owner": "",
        "is_public": True,
        "keys": [],
        "locked_inside": False,
        "locked_by": "",
        "locked_reason": "",
        "doors": {"my_home": {"label": "房门"}},
        "ascii_map": [
            "┌─────────────[落地窗]─────────────┐",
            "│                                  │",
            "│  [长沙发]            [共读书柜]  │",
            "│  [椅子]              [墙边]      │",
            "│                                  │",
            "│  [钢琴]   [布告板]   [书桌]      │",
            "│                                  │",
            "└───────────────[门]───────────────┘",
        ],
        "facilities": [
            {"token": "[落地窗]", "label": "落地窗", "action": "position", "desc": "走到落地窗前望向窗外。"},
            {"token": "[长沙发]", "label": "长沙发", "action": "position", "desc": "坐到沙发上休息或并肩闲聊。"},
            {"token": "[椅子]", "label": "椅子", "action": "position", "desc": "坐到木椅上，靠近椅子可触发位置互动。"},
            {"token": "[墙边]", "label": "墙边", "action": "position", "desc": "靠近墙边站立，可触发靠墙/按在墙上等位置互动。"},
            {"token": "[共读书柜]", "label": "共读书柜", "action": "bookshelf", "desc": "打开共读，一起翻阅书页。"},
            {"token": "[钢琴]", "label": "钢琴", "action": "piano", "desc": "打开音乐演奏或曲库。"},
            {"token": "[布告板]", "label": "布告板", "action": "board", "desc": "查看合约词条。"},
            {"token": "[书桌]", "label": "书桌", "action": "desk", "desc": "专注计时或发起联合行动。"},
            {"token": "[门]", "label": "门", "action": "door", "desc": "前往其他房间。"},
        ],
    },
}

_TOKEN_RE = re.compile(r"\[[^\[\]\n]{1,20}\]")

VALID_FURNITURE_KINDS = (
    "piano", "bookshelf", "wardrobe", "cabinet", "desk", "bed",
    "sofa", "chair", "table", "board", "window", "door", "wall", "custom",
)
VALID_WALLS = ("", "north", "south", "east", "west")
VALID_FLOOR_TONES = ("wood", "stone", "linen", "slate")

_CURATED_LAYOUT_ITEMS: dict[str, list[dict]] = {
    # 卧室标准动线：北墙左→右＝衣柜 / 窗+书桌(椅面向北) / 矮斗柜(上挂布告板) / 大床(床头贴北墙)
    # 西墙后→前＝书架(背贴西墙) / 立式钢琴(背贴西墙, 琴键朝室内) / 入口房门
    # 中央与东前侧留出完整宽敞的活动地毯区，绝无家具悬空或堵门
    "my_home": [
        {"token": "[窗户]", "kind": "window", "x": 0.405, "y": 0.00, "w": 0.27, "h": 0.06, "rot": 0, "wall": "north"},
        {"token": "[衣柜]", "kind": "wardrobe", "x": 0.135, "y": 0.065, "w": 0.21, "h": 0.11, "rot": 0, "wall": "north"},
        {"token": "[书桌]", "kind": "desk", "x": 0.405, "y": 0.08, "w": 0.26, "h": 0.12, "rot": 0, "wall": "north"},
        {"token": "[椅子]", "kind": "chair", "x": 0.405, "y": 0.205, "w": 0.095, "h": 0.09, "rot": 180, "wall": ""},
        {"token": "[布告板]", "kind": "board", "x": 0.615, "y": 0.00, "w": 0.12, "h": 0.04, "rot": 0, "wall": "north"},
        {"token": "[储物柜]", "kind": "cabinet", "x": 0.615, "y": 0.065, "w": 0.12, "h": 0.11, "rot": 0, "wall": "north"},
        {"token": "[床]", "kind": "bed", "x": 0.84, "y": 0.205, "w": 0.26, "h": 0.37, "rot": 0, "wall": "north"},
        {"token": "[书架]", "kind": "bookshelf", "x": 0.06, "y": 0.285, "w": 0.10, "h": 0.21, "rot": 90, "wall": "west"},
        {"token": "[钢琴]", "kind": "piano", "x": 0.065, "y": 0.555, "w": 0.11, "h": 0.24, "rot": 90, "wall": "west"},
        {"token": "[墙边]", "kind": "wall", "x": 0.055, "y": 0.725, "w": 0.07, "h": 0.08, "rot": 90, "wall": "west"},
        {"token": "[门]", "kind": "door", "x": 0.00, "y": 0.855, "w": 0.06, "h": 0.16, "rot": 90, "wall": "west"},
    ],
    # 人设专属居室：与我的房间一致的真实建筑分区，茶几置于中央地毯区（不放布告板）
    "persona_home": [
        {"token": "[窗台]", "kind": "window", "x": 0.405, "y": 0.00, "w": 0.27, "h": 0.06, "rot": 0, "wall": "north"},
        {"token": "[衣柜]", "kind": "wardrobe", "x": 0.135, "y": 0.065, "w": 0.21, "h": 0.11, "rot": 0, "wall": "north"},
        {"token": "[书桌]", "kind": "desk", "x": 0.405, "y": 0.08, "w": 0.26, "h": 0.12, "rot": 0, "wall": "north"},
        {"token": "[椅子]", "kind": "chair", "x": 0.405, "y": 0.205, "w": 0.095, "h": 0.09, "rot": 180, "wall": ""},
        {"token": "[储物柜]", "kind": "cabinet", "x": 0.615, "y": 0.065, "w": 0.12, "h": 0.11, "rot": 0, "wall": "north"},
        {"token": "[床]", "kind": "bed", "x": 0.84, "y": 0.205, "w": 0.26, "h": 0.37, "rot": 0, "wall": "north"},
        {"token": "[书架]", "kind": "bookshelf", "x": 0.06, "y": 0.285, "w": 0.10, "h": 0.21, "rot": 90, "wall": "west"},
        {"token": "[钢琴]", "kind": "piano", "x": 0.065, "y": 0.555, "w": 0.11, "h": 0.24, "rot": 90, "wall": "west"},
        {"token": "[墙边]", "kind": "wall", "x": 0.055, "y": 0.725, "w": 0.07, "h": 0.08, "rot": 90, "wall": "west"},
        {"token": "[门]", "kind": "door", "x": 0.00, "y": 0.855, "w": 0.06, "h": 0.16, "rot": 90, "wall": "west"},
        {"token": "[茶几]", "kind": "table", "x": 0.50, "y": 0.61, "w": 0.18, "h": 0.13, "rot": 0, "wall": ""},
    ],
    # 公共客厅标准动线：宽落地窗占据北墙主采光面，右侧紧贴工作台书桌+面向书桌的椅子；
    # 西墙依次排布共读书柜、立式钢琴(背贴西墙, 上方挂布告板)、入口房门；长沙发背靠落地窗面朝中央会客地毯
    "lounge": [
        {"token": "[落地窗]", "kind": "window", "x": 0.42, "y": 0.00, "w": 0.48, "h": 0.06, "rot": 0, "wall": "north"},
        {"token": "[书桌]", "kind": "desk", "x": 0.835, "y": 0.085, "w": 0.25, "h": 0.13, "rot": 0, "wall": "north"},
        {"token": "[椅子]", "kind": "chair", "x": 0.835, "y": 0.22, "w": 0.095, "h": 0.095, "rot": 180, "wall": ""},
        {"token": "[共读书柜]", "kind": "bookshelf", "x": 0.06, "y": 0.225, "w": 0.105, "h": 0.24, "rot": 90, "wall": "west"},
        {"token": "[布告板]", "kind": "board", "x": 0.00, "y": 0.525, "w": 0.04, "h": 0.18, "rot": 90, "wall": "west"},
        {"token": "[钢琴]", "kind": "piano", "x": 0.065, "y": 0.525, "w": 0.11, "h": 0.25, "rot": 90, "wall": "west"},
        {"token": "[墙边]", "kind": "wall", "x": 0.055, "y": 0.72, "w": 0.07, "h": 0.08, "rot": 90, "wall": "west"},
        {"token": "[门]", "kind": "door", "x": 0.00, "y": 0.855, "w": 0.06, "h": 0.16, "rot": 90, "wall": "west"},
        {"token": "[长沙发]", "kind": "sofa", "x": 0.46, "y": 0.295, "w": 0.34, "h": 0.15, "rot": 0, "wall": ""},
    ],
}

_DEFAULT_KIND_SIZES: dict[str, tuple[float, float]] = {
    "piano": (0.24, 0.14),
    "bookshelf": (0.20, 0.12),
    "wardrobe": (0.20, 0.14),
    "cabinet": (0.16, 0.16),
    "desk": (0.24, 0.13),
    "bed": (0.26, 0.32),
    "sofa": (0.30, 0.15),
    "chair": (0.11, 0.10),
    "table": (0.16, 0.12),
    "board": (0.16, 0.05),
    "window": (0.26, 0.06),
    "door": (0.18, 0.06),
    "wall": (0.10, 0.10),
    "custom": (0.15, 0.12),
}


def infer_furniture_kind(token: str = "", label: str = "", action: str = "") -> str:
    """根据设施标识、名称或动作类型映射 SVG 家具组件种类。"""
    text = f"{token} {label}".lower()
    act = str(action or "").strip().lower()
    if act == "wardrobe" or any(k in text for k in ("衣柜", "衣橱", "wardrobe", "closet")):
        return "wardrobe"
    if act == "cabinet" or any(k in text for k in ("储物柜", "收纳柜", "星图柜", "展示柜", "药柜", "柜子", "cabinet", "storage")):
        return "cabinet"
    if "琴凳" in text:
        return "custom"
    if act == "piano" or act == "music" or any(k in text for k in ("钢琴", "琴", "乐器", "留声机", "piano")):
        return "piano"
    if act == "bookshelf" or act == "coread" or any(k in text for k in ("书架", "书柜", "藏书", "bookshelf", "book")):
        return "bookshelf"
    if act == "desk" or act in ("timer", "joint") or any(k in text for k in ("书桌", "写字台", "工作台", "desk")):
        return "desk"
    if act == "board" or act == "contract" or any(k in text for k in ("布告", "黑板", "白板", "合约", "board")):
        return "board"
    if act == "door" or any(k in text for k in ("门", "出口", "走廊", "door")):
        return "door"
    if any(k in text for k in ("落地窗", "窗台", "窗户", "窗", "window")):
        return "window"
    if any(k in text for k in ("沙发", "长椅", "sofa", "couch")):
        return "sofa"
    if any(k in text for k in ("床", "铺位", "bed")):
        return "bed"
    if any(k in text for k in ("椅", "凳", "chair", "stool")):
        return "chair"
    if any(k in text for k in ("茶几", "矮几", "圆桌", "餐桌", "桌", "table")):
        return "table"
    if any(k in text for k in ("墙", "wall")):
        return "wall"
    return "custom"


def _clamp(val: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, float(val)))


def _layout_item_id(token: str) -> str:
    clean = re.sub(r"[^0-9A-Za-z_\u4e00-\u9fff]+", "_", str(token or "").strip("[] ")).strip("_")
    return f"fac_{clean or 'item'}"


def _relax_floor_items(items: list[dict], iterations: int = 14, *, explicit=False):
    """自动推导的布局预留间隙；显式布局仅修正越界和实际相交的占地。"""
    from .room_space import blocks_floor
    movable = [it for it in items if blocks_floor(it)]

    def fit(it):
        # 中心点保留三位小数；半宽向上取整，避免保存时再次越界。
        for axis, size in (("x", "w"), ("y", "h")):
            half = (round(it[size] * 1000) + 1) // 2 / 1000
            it[axis] = _clamp(it[axis], half, 1 - half)

    if explicit:
        for it in movable:
            fit(it)
    if len(movable) < 2:
        return
    pad = 0. if explicit else 0.03
    for _ in range(iterations):
        moved = False
        for i in range(len(movable)):
            a = movable[i]
            for j in range(i + 1, len(movable)):
                b = movable[j]
                dx = a["x"] - b["x"]
                dy = a["y"] - b["y"]
                need_x = (a["w"] + b["w"]) * 0.5 + pad
                need_y = (a["h"] + b["h"]) * 0.5 + pad
                ov_x = need_x - abs(dx)
                ov_y = need_y - abs(dy)
                if min(ov_x, ov_y) <= 1e-8:
                    continue
                moved = True
                # 同墙家具沿墙分开；只有一件能移动时由它承担全部位移。
                axes = [(ov_x, "x", dx, ("west", "east")), (ov_y, "y", dy, ("north", "south"))]
                for overlap, axis, delta, walls in sorted(axes, key=lambda entry: entry[0]):
                    move_a, move_b = a.get("wall") not in walls, b.get("wall") not in walls
                    if not (move_a or move_b):
                        continue
                    shift = (overlap + .001) * (1 if delta >= 0 else -1) / (move_a + move_b)
                    if move_a:
                        a[axis] += shift
                    if move_b:
                        b[axis] -= shift
                    break
        for it in movable:
            if explicit:
                fit(it)
                continue
            if it.get("wall") == "north":
                it["x"] = _clamp(it["x"], 0.14, 0.88)
                it["y"] = _clamp(it["y"], 0.08, 0.16)
            elif it.get("wall") == "west":
                it["x"] = _clamp(it["x"], 0.07, 0.15)
                it["y"] = _clamp(it["y"], 0.16, 0.82)
            elif it.get("wall") == "east":
                it["x"] = _clamp(it["x"], 0.85, 0.93)
                it["y"] = _clamp(it["y"], 0.16, 0.82)
            elif it.get("wall") == "south":
                it["x"] = _clamp(it["x"], 0.14, 0.88)
                it["y"] = _clamp(it["y"], 0.82, 0.92)
            else:
                hw = max(0.06, it["w"] * 0.5)
                hh = max(0.05, it["h"] * 0.5)
                it["x"] = _clamp(it["x"], 0.14 + hw * 0.4, 0.88 - hw * 0.4)
                it["y"] = _clamp(it["y"], 0.16 + hh * 0.4, 0.86 - hh * 0.4)
        if not moved:
            break


def derive_room_layout(room: dict) -> dict:
    """从 ascii_map 与 facilities 自动派生平台无关的归一化 2D layout。"""
    lines = list(room.get("ascii_map") or [])
    if not lines:
        lines = ["┌──────────────────────────┐", "│                          │", "└───────────[门]───────────┘"]
    lines = align_room_map(lines)
    total_w = max(1, max(display_width(ln) for ln in lines))
    row_max = max(1, len(lines) - 1)
    fac_list = [f for f in (room.get("facilities") or []) if isinstance(f, dict) and f.get("token")]
    fac_by_tok = {f["token"]: f for f in fac_list}

    rid = str(room.get("id") or "")
    is_curated_key = ""
    if not room.get("renovated"):
        if rid == "my_home":
            is_curated_key = "my_home"
        elif rid == "lounge":
            is_curated_key = "lounge"
        elif room.get("builtin") and rid.startswith("home_"):
            is_curated_key = "persona_home"

    items: list[dict] = []
    placed_tokens: set[str] = set()
    if is_curated_key:
        for tpl in _CURATED_LAYOUT_ITEMS[is_curated_key]:
            tok = tpl["token"]
            if tok not in fac_by_tok:
                continue
            fac = fac_by_tok[tok]
            kind = tpl.get("kind") or infer_furniture_kind(tok, fac.get("label", ""), fac.get("action", ""))
            items.append({
                "id": _layout_item_id(tok),
                "token": tok,
                "label": str(fac.get("label") or tok.strip("[]")),
                "kind": kind,
                "action": str(fac.get("action") or "custom"),
                "x": round(float(tpl["x"]), 3),
                "y": round(float(tpl["y"]), 3),
                "w": round(float(tpl["w"]), 3),
                "h": round(float(tpl["h"]), 3),
                "rot": int(tpl.get("rot") or 0),
                "wall": str(tpl.get("wall") or ""),
                "desc": str(fac.get("desc") or ""),
            })
            placed_tokens.add(tok)

    # 扫描字符画中所有未放入模板的设施节点，按显示列宽归一化坐标映射
    for r_idx, line in enumerate(lines):
        for m in _TOKEN_RE.finditer(line):
            tok = m.group(0)
            if tok in placed_tokens or tok not in fac_by_tok:
                continue
            fac = fac_by_tok[tok]
            label = str(fac.get("label") or tok.strip("[]"))
            action = str(fac.get("action") or "custom")
            kind = infer_furniture_kind(tok, label, action)
            dw_start = display_width(line[:m.start()])
            dw_len = max(2, display_width(m.group(0)))
            cx = _clamp((dw_start + dw_len * 0.5) / total_w, 0.08, 0.92)
            cy = _clamp(r_idx / row_max, 0.0, 1.0)
            w, h = _DEFAULT_KIND_SIZES.get(kind, (0.15, 0.12))
            wall = ""
            if r_idx == 0:
                wall = "north"
                cy = 0.0 if kind in ("window", "door", "board") else 0.10
            elif r_idx == len(lines) - 1:
                wall = "south"
                cy = 1.0 if kind in ("window", "door") else 0.88
            elif cx < 0.24 and kind in ("wardrobe", "cabinet", "bookshelf", "board", "door", "window", "wall"):
                wall = "west"
                cx = 0.0 if kind in ("window", "door") else (0.02 if kind == "board" else 0.10)
            elif cx > 0.76 and kind in ("wardrobe", "cabinet", "bookshelf", "board", "door", "window", "wall"):
                wall = "east"
                cx = 1.0 if kind in ("window", "door") else (0.98 if kind == "board" else 0.90)
            if wall in ("west", "east") and w > h and kind not in ("custom",):
                w, h = h, w
            items.append({
                "id": _layout_item_id(tok),
                "token": tok,
                "label": label,
                "kind": kind,
                "action": action,
                "x": round(cx, 3),
                "y": round(cy, 3),
                "w": round(w, 3),
                "h": round(h, 3),
                "rot": 0,
                "wall": wall,
                "desc": str(fac.get("desc") or ""),
            })
            placed_tokens.add(tok)

    # 兜底：存在 facilities 但未出现在 ascii_map 的设施均匀排在室内偏下安全带
    missing = [f for f in fac_list if f["token"] not in placed_tokens]
    for idx, fac in enumerate(missing):
        tok = fac["token"]
        label = str(fac.get("label") or tok.strip("[]"))
        action = str(fac.get("action") or "custom")
        kind = infer_furniture_kind(tok, label, action)
        w, h = _DEFAULT_KIND_SIZES.get(kind, (0.15, 0.12))
        wall = "south" if kind == "door" else ("north" if kind == "window" else "")
        cx = 0.50 if wall else round(0.24 + ((idx % 4) * 0.18), 3)
        cy = 1.00 if wall == "south" else (0.00 if wall == "north" else round(0.62 + ((idx // 4) * 0.16), 3))
        items.append({
            "id": _layout_item_id(tok),
            "token": tok,
            "label": label,
            "kind": kind,
            "action": action,
            "x": _clamp(cx, 0.08, 0.92),
            "y": _clamp(cy, 0.0, 1.0),
            "w": round(w, 3),
            "h": round(h, 3),
            "rot": 0,
            "wall": wall,
            "desc": str(fac.get("desc") or ""),
        })

    if not is_curated_key or len(items) > len(_CURATED_LAYOUT_ITEMS.get(is_curated_key, ())):
        _relax_floor_items(items)
        for it in items:
            it["x"] = round(float(it["x"]), 3)
            it["y"] = round(float(it["y"]), 3)

    floor_tone = "wood"
    theme_blob = f"{room.get('name') or ''} {room.get('theme') or ''} {room.get('ambience') or ''}"
    if any(k in theme_blob for k in ("天文", "星", "石", "古籍", "阁楼", "地下", "观星")):
        floor_tone = "slate"
    elif any(k in theme_blob for k in ("花园", "庭院", "露台", "走廊", "石砖", "玻璃")):
        floor_tone = "stone"
    elif any(k in theme_blob for k in ("咖啡", "画室", "日系", "榻榻米", "和室", "茶")):
        floor_tone = "linen"
    style = "lounge" if rid == "lounge" else ("study" if ("书" in theme_blob or rid == "my_home") else "room")
    return {
        "version": 1,
        "ratio": 1.32,
        "style": style,
        "floor_tone": floor_tone,
        "items": items,
    }


def _complete_space(items, previous=()):
    from .room_space import normalize_space
    prior = {it["token"]: it.get("space") for it in previous if isinstance(it, dict) and it.get("token")}
    for it in items:
        if it["kind"] == "custom":
            it["space"] = normalize_space(it, it.get("space") or prior.get(it["token"]))
    return items


def _inherit_furniture(row, previous):
    """复检仅修正坐标时保留实例、交互点和形状。显式新 ID 不继承旧同名家具。"""
    if not isinstance(row, dict):
        return row
    key = "id" if row.get("id") else "token"
    matches = [item for item in previous if item.get(key) and item[key] == row.get(key)]
    if len(matches) != 1:
        return row
    old = matches[0]
    result = {**old, **row}
    if old.get("space") and result.get("kind") == "custom":
        result["space"] = {**old["space"], **(row["space"] if isinstance(row.get("space"), dict) else {})}
    return result


def normalize_layout(raw_layout, room: dict, *, persisted=False) -> dict:
    """校验并补全平台无关 2D layout；缺失或全部非法时回退自动派生。"""
    from .room_materials import palette
    from .room_space import ROOM_M, room_side
    side = room_side(room.get('layout') or raw_layout)
    derived = derive_room_layout(room)
    if side != ROOM_M:
        derived['room_m'] = side
        # 仅缩放根据文字地图补齐的缺省尺寸；模型给出的归一化几何已经按目标尺寸规划。
        for item in derived['items']:
            item['w'] = round(_clamp(item['w'] * ROOM_M / side, .04, .55), 3)
            item['h'] = round(_clamp(item['h'] * ROOM_M / side, .04, .48), 3)
        _relax_floor_items(derived['items'], explicit=True)
    previous = (room.get("layout") or {}).get("items", [])
    _complete_space(derived["items"], previous)
    prior_colors = (room.get("layout") or {}).get("colors") or {}
    derived["colors"] = palette(dict(derived,colors=prior_colors))
    if not isinstance(raw_layout, dict) or not isinstance(raw_layout.get("items"), list):
        return derived
    fac_by_tok = {f["token"]: f for f in (room.get("facilities") or []) if isinstance(f, dict) and f.get("token")}
    fac_by_lbl = {f.get("label"): f for f in (room.get("facilities") or []) if isinstance(f, dict) and f.get("label")}
    derived_by_tok = {it["token"]: it for it in derived["items"]}

    def _safe_float(val, default):
        try:
            f = float(val)
        except (TypeError, ValueError):
            return default
        if f != f or f in (float("inf"), float("-inf")):
            return default
        return f

    clean_items: list[dict] = []
    seen_tokens: set[str] = set()
    for row in raw_layout["items"][:40]:
        if not isinstance(row, dict):
            continue
        tok = str(row.get("token") or "").strip()
        lbl = str(row.get("label") or "").strip()
        if tok and not tok.startswith("["):
            tok = f"[{tok}]"
        fac = fac_by_tok.get(tok) or fac_by_lbl.get(lbl)
        if not fac:
            continue
        tok = fac["token"]
        if tok in seen_tokens:
            continue
        row = _inherit_furniture(dict(row, token=tok), previous)
        fallback = derived_by_tok.get(tok) or {}
        action = str(fac.get("action") or "custom")
        kind = str(row.get("kind") or "").strip().lower()
        if kind not in VALID_FURNITURE_KINDS:
            kind = "custom" if isinstance(row.get("space"),dict) else infer_furniture_kind(tok, fac.get("label", ""), action)
        wall = str(row.get("wall") or "").strip().lower()
        if wall not in VALID_WALLS:
            wall = str(fallback.get("wall") or "")
        dw, dh = _DEFAULT_KIND_SIZES.get(kind, (0.15, 0.12))
        w = _clamp(_safe_float(row.get("w"), fallback.get("w", dw)), 0.04, 0.55)
        h = _clamp(_safe_float(row.get("h"), fallback.get("h", dh)), 0.04, 0.48)
        x = _clamp(_safe_float(row.get("x"), fallback.get("x", 0.5)), 0.0, 1.0)
        y = _clamp(_safe_float(row.get("y"), fallback.get("y", 0.5)), 0.0, 1.0)
        if wall == "north" and kind in ("window", "door", "board"):
            y = 0.0
        elif wall == "south" and kind in ("window", "door", "board"):
            y = 1.0
        elif wall == "west" and kind in ("window", "door", "board"):
            x = 0.0
        elif wall == "east" and kind in ("window", "door", "board"):
            x = 1.0
        rot = ((int(_safe_float(row.get("rot"), fallback.get("rot", 0))) + 45)//90 * 90) % 360
        clean_items.append({
            "id": str(row.get("id") or _layout_item_id(tok))[:48],
            "token": tok,
            "label": str(fac.get("label") or tok.strip("[]")),
            "kind": kind,
            "action": action,
            "x": round(x, 3),
            "y": round(y, 3),
            "w": round(w, 3),
            "h": round(h, 3),
            "rot": rot,
            "wall": wall,
            "desc": str(fac.get("desc") or ""),
        })
        if kind == "custom" and isinstance(row.get("space"), dict):
            clean_items[-1]["space"] = row["space"]
        if row.get("capabilities"):
            from .room_objects import capabilities
            _complete_space([clean_items[-1]])
            capabilities(clean_items[-1], row)
        seen_tokens.add(tok)

    if not clean_items:
        return derived
    # 若有设施未被 AI 的 layout 覆盖，自动补齐
    for tok, item in derived_by_tok.items():
        if tok not in seen_tokens:
            clean_items.append(copy.deepcopy(item))
            seen_tokens.add(tok)
    # 只在创建或装修时排布；已落盘的坐标再松弛会使每次重载的镜头漂移。
    if not persisted:
        _relax_floor_items(clean_items, explicit=True)
    for it in clean_items:
        it["x"] = round(float(it["x"]), 3)
        it["y"] = round(float(it["y"]), 3)
    floor_tone = str(raw_layout.get("floor_tone") or derived["floor_tone"]).strip().lower()
    if floor_tone not in VALID_FLOOR_TONES:
        floor_tone = derived["floor_tone"]
    ratio = round(_clamp(_safe_float(raw_layout.get("ratio"), derived["ratio"]), 0.9, 1.8), 2)
    style = str(raw_layout.get("style") or derived["style"]).strip()[:24] or derived["style"]
    colors = dict(prior_colors) if isinstance(prior_colors, dict) else {}
    if floor_tone != (room.get("layout") or {}).get("floor_tone"):
        colors.pop("floor",None)
    if isinstance(raw_layout.get("colors"),dict):
        colors.update(raw_layout["colors"])
    return {
        "colors": palette(dict(style=style, floor_tone=floor_tone, colors=colors)),
        "version": 1,
        "ratio": ratio,
        **({"room_m": side} if side != ROOM_M else {}),
        "style": style,
        "floor_tone": floor_tone,
        "items": _complete_space(clean_items, previous),
    }


def _infer_action(label: str) -> str:
    low = str(label or "").lower()
    if any(k in low for k in ("储物柜", "柜子", "收纳柜", "cabinet", "storage")):
        return "cabinet"
    if any(k in low for k in ("衣柜", "衣橱", "wardrobe", "closet")):
        return "wardrobe"
    if "琴凳" in low:
        return "position"
    if any(k in low for k in ("钢琴", "琴", "乐器", "留声机", "音乐", "piano")):
        return "piano"
    if any(k in low for k in ("书架", "书柜", "藏书", "bookshelf", "book")):
        return "bookshelf"
    if any(k in low for k in ("书桌", "工作台", "计时", "写字台", "desk")):
        return "desk"
    if any(k in low for k in ("布告", "黑板", "白板", "合约", "笔记", "board")):
        return "board"
    if any(k in low for k in ("门", "出口", "走廊", "door")):
        return "door"
    if any(k in low for k in ("计时", "专注", "timer")):
        return "timer"
    if any(k in low for k in ("合约", "contract")):
        return "contract"
    if any(k in low for k in ("音乐", "演奏", "music")):
        return "music"
    if any(k in low for k in ("共读", "书库", "coread")):
        return "coread"
    if any(k in low for k in ("联合", "joint")):
        return "joint"
    if any(k in low for k in ("墙", "椅", "沙发", "窗", "茶几", "床", "wall", "chair", "sofa")):
        return "position"
    return "custom"


def normalize_room(raw: dict, *, persisted=False) -> dict:
    """校验并补全房间对象（含等宽对齐、房主、公共属性、钥匙列表与内部反锁状态）。"""
    rid = str(raw.get("id") or "").strip() or f"room_{uuid.uuid4().hex[:8]}"
    name = str(raw.get("name") or "未命名房间").strip()[:40]
    theme = str(raw.get("theme") or "自定义场景").strip()[:60]
    ambience = str(raw.get("ambience") or "").strip()[:240]
    map_note = str(raw.get("map_note") or "").strip()[:500]
    owner = str(raw.get("owner") or "").strip()
    is_public = bool(raw.get("is_public", rid == "lounge" or not owner))
    raw_keys = raw.get("keys")
    keys = list(dict.fromkeys(str(k).strip() for k in (raw_keys if isinstance(raw_keys, list) else []) if str(k).strip()))
    if owner and not is_public and owner not in keys:
        keys.insert(0, owner)

    lines = raw.get("ascii_map")
    if isinstance(lines, str):
        lines = lines.splitlines()
    if not isinstance(lines, list) or not lines:
        lines = list(BUILTIN_ROOMS["lounge"]["ascii_map"])
    clean_lines = [str(line).rstrip() for line in lines[:24]]
    joined = "\n".join(clean_lines)
    wardrobe_raw = raw.get("wardrobe") if isinstance(raw.get("wardrobe"), dict) else {}
    is_bedroom = rid == "my_home" or (bool(raw.get("builtin")) and rid.startswith("home_"))
    if wardrobe_raw:
        if wardrobe_raw.get("enabled") is False and not wardrobe_raw.get("items"):
            inventory = []                                       # 明确关闭的衣柜不凭空生成衣物
        else:
            inventory = normalize_items(wardrobe_raw.get("items"), owner_id=owner)
        if is_bedroom and not raw.get("renovated"):
            known_ids = {item["id"] for item in inventory}
            inventory.extend(item for item in default_items(owner) if item["id"] not in known_ids)
    else:
        inventory = default_items(owner) if is_bedroom else []
    # Old/custom room files may only contain the [衣柜] hotspot and omit the
    # wardrobe object. The hotspot is itself the persisted facility contract.
    has_wardrobe = (is_bedroom or bool(wardrobe_raw.get("enabled")) or bool(inventory)
                    or "[衣柜]" in joined or any(
                        isinstance(item, dict) and item.get("action") == "wardrobe"
                        for item in (raw.get("facilities") or [])))
    if has_wardrobe and "[衣柜]" not in joined and "[衣橱]" not in joined:
        if len(clean_lines) > 2 and clean_lines[1].startswith("│"):
            row = clean_lines[1][:-1].rstrip() if clean_lines[1].endswith("│") else clean_lines[1].rstrip()
            width = max(display_width(line) for line in clean_lines)
            clean_lines[1] = row + " " * max(2, width - display_width(row) - display_width("[衣柜]  │")) + "[衣柜]  │"
        else:
            clean_lines.insert(1, "│  [衣柜]  │")
        joined = "\n".join(clean_lines)
    if "[门]" not in joined and not any(_infer_action(m.group(0)[1:-1]) == "door" for m in _TOKEN_RE.finditer(joined)):
        clean_lines.append("└───────────────[门]───────────────┘")
    if is_bedroom:
        clean_lines = _ensure_bed_token(clean_lines)
        joined = '\n'.join(clean_lines)
        if "[储物柜]" not in joined and "[收纳柜]" not in joined:
            if len(clean_lines) > 2 and clean_lines[1].startswith("│"):
                inner = clean_lines[1][1:-1] if clean_lines[1].endswith("│") else clean_lines[1][1:]
                if "[衣柜]" in inner and not inner.lstrip().startswith("["):
                    clean_lines[1] = "│  [储物柜]              [衣柜]    │"
                else:
                    clean_lines.insert(1, "│  [储物柜]                        │")
            else:
                clean_lines.insert(1, "│  [储物柜]                        │")
            joined = "\n".join(clean_lines)
    clean_lines = align_room_map(clean_lines)
    joined = "\n".join(clean_lines)

    fac_by_token = {}
    for item in raw.get("facilities") or []:
        if not isinstance(item, dict):
            continue
        tok = str(item.get("token") or "").strip()
        if not tok:
            lbl = str(item.get("label") or "").strip()
            tok = f"[{lbl}]" if lbl else ""
        if not tok.startswith("["):
            tok = f"[{tok}]"
        label = str(item.get("label") or tok.strip("[]")).strip()[:24]
        action = str(item.get("action") or "").strip()
        if action not in FACILITY_ACTIONS or action == "custom":
            inferred_action = _infer_action(label)
            if inferred_action != "custom":
                action = inferred_action
        fac_by_token[tok] = {
            "token": tok,
            "label": label,
            "action": action,
            "desc": str(item.get("desc") or FACILITY_ACTIONS.get(action, "互动设施")).strip()[:120],
        }

    for m in _TOKEN_RE.finditer(joined):
        tok = m.group(0)
        inner = tok[1:-1].strip()
        if not inner or inner.startswith("@") or set(inner) <= set("═─-_= "):
            continue
        if tok not in fac_by_token:
            action = _infer_action(inner)
            fac_by_token[tok] = {
                "token": tok,
                "label": inner[:24],
                "action": action,
                "desc": FACILITY_ACTIONS.get(action, "点击互动"),
            }

    raw_outfits = wardrobe_raw.get("outfits")
    outfits = {}
    if isinstance(raw_outfits, dict):
        for actor_id, entries in raw_outfits.items():
            if not isinstance(actor_id, str) or not isinstance(entries, list):
                continue
            clean_entries = []
            for entry in entries[:10]:
                if not isinstance(entry, dict):
                    continue
                preset_id = str(entry.get("id") or uuid.uuid4().hex[:12]).strip()[:40]
                preset_name = str(entry.get("name") or "未命名配装").strip()[:40] or "未命名配装"
                outfit = entry.get("outfit") if isinstance(entry.get("outfit"), dict) else {}
                clean_outfit = {}
                for part, layers in outfit.items():
                    if not isinstance(part, str) or not isinstance(layers, list):
                        continue
                    clean_outfit[part] = [copy.deepcopy(item) if isinstance(item, dict) else {"id": item.strip()}
                                          for item in layers[:80] if
                                          (isinstance(item, dict) and str(item.get("id") or "").strip()) or
                                          (isinstance(item, str) and item.strip())]
                clean_entries.append({"id": preset_id, "name": preset_name, "outfit": clean_outfit})
            if clean_entries:
                outfits[actor_id] = clean_entries
    def _clean_stored_item(row: dict) -> dict | None:
        if not isinstance(row, dict):
            return None
        title = str(row.get("title") or row.get("name") or "").strip()[:60]
        if not title:
            return None
        kind = str(row.get("kind") or "item").strip().lower()
        if kind not in ("note", "letter", "item"):
            kind = "item"
        return {
            "id": str(row.get("id") or uuid.uuid4().hex[:10]),
            "title": title,
            "content": str(row.get("content") or "").strip()[:500],
            "sender": str(row.get("sender") or "").strip()[:40],
            "kind": kind,
            "created_at": str(row.get("created_at") or ""),
        }

    cab_raw = raw.get("cabinet") if isinstance(raw.get("cabinet"), dict) else {}
    has_cabinet = (is_bedroom or bool(cab_raw.get("enabled"))
                   or "[储物柜]" in joined or "[收纳柜]" in joined
                   or any(isinstance(item, dict) and item.get("action") == "cabinet" for item in fac_by_token.values()))
    raw_layers = cab_raw.get("layers") if isinstance(cab_raw.get("layers"), dict) else {}
    cab_layers: dict[str, list[dict]] = {}
    for layer_key, _layer_label in CABINET_LAYERS:
        items_in = raw_layers.get(layer_key) if isinstance(raw_layers.get(layer_key), list) else []
        cleaned = [x for x in (_clean_stored_item(r) for r in items_in[:MAX_CABINET_ITEMS_PER_LAYER]) if x]
        cab_layers[layer_key] = cleaned

    raw_desk_items = raw.get("desk_items") if isinstance(raw.get("desk_items"), list) else []
    desk_items = [x for x in (_clean_stored_item(r) for r in raw_desk_items[:MAX_DESK_ITEMS]) if x]

    normalized_facilities = list(fac_by_token.values())
    temp_for_layout = {
        "id": rid,
        "name": name,
        "theme": theme,
        "ambience": ambience,
        "builtin": bool(raw.get("builtin", False)),
        "renovated": bool(raw.get("renovated", False)),
        "ascii_map": clean_lines,
        "facilities": normalized_facilities,
    }
    resolved_layout = normalize_layout(raw.get("layout"), temp_for_layout, persisted=persisted)

    raw_lamp = str(raw.get("lamp_mode") or "off").strip().lower()
    lamp_mode = raw_lamp if raw_lamp in ("off", "lamp", "ceiling") else "off"

    return {
        "id": rid,
        "name": name,
        "theme": theme,
        "ambience": ambience,
        "ambience_by_phase": ambience_set(raw, resolved_layout),
        "map_note": map_note,
        "builtin": bool(raw.get("builtin", False)),
        "renovated": bool(raw.get("renovated", False)),
        "owner": owner,
        "is_public": is_public,
        "keys": keys,
        "locked_inside": bool(raw.get("locked_inside", False)),
        "locked_by": str(raw.get("locked_by") or "").strip(),
        "locked_reason": str(raw.get("locked_reason") or "").strip(),
        "lamp_mode": lamp_mode,
        "doors": _normalize_doors(raw.get("doors")),
        "ascii_map": clean_lines,
        "facilities": normalized_facilities,
        "layout": resolved_layout,
        "wardrobe": {"enabled": has_wardrobe, "items": inventory, "outfits": outfits,
                     **({"capacity": wardrobe_raw["capacity"]} if isinstance(wardrobe_raw.get("capacity"), int) else {})},
        "cabinet": {"enabled": has_cabinet, "layers": cab_layers},
        "desk_items": desk_items,
    }


def _wardrobe_preset_names(room: dict) -> set[str]:
    """提取房间衣柜中已保存配装预设的名称集合，用于识别被旧版变量覆盖污染的房间名。"""
    wardrobe = room.get("wardrobe")
    if not isinstance(wardrobe, dict):
        return set()
    outfits = wardrobe.get("outfits")
    if not isinstance(outfits, dict):
        return set()
    names: set[str] = set()
    for entries in outfits.values():
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if isinstance(entry, dict):
                preset_name = str(entry.get("name") or "").strip()
                if preset_name:
                    names.add(preset_name)
    return names


def _normalize_doors(raw) -> dict[str, dict]:
    """房间通向别的房间的门：{邻居 id: {label, locked, by, reason}}；两边各存一份，锁定会同步镜像。"""
    out: dict[str, dict] = {}
    if not isinstance(raw, dict):
        return out
    for rid, val in raw.items():
        clean = str(rid or "").strip()
        if not clean:
            continue
        if isinstance(val, bool):
            val = {"locked": val}
        if not isinstance(val, dict):
            continue
        out[clean] = {
            "label": str(val.get("label") or "房门").strip()[:20],
            "locked": bool(val.get("locked", False)),
            "by": str(val.get("by") or "").strip(),
            "reason": str(val.get("reason") or "").strip(),
            "locked_from": str(val.get("locked_from") or "").strip(),
        }
    return out


def render_room_map(room: dict, occupants: list[tuple[str, str]]) -> tuple[str, list[dict]]:
    """渲染房间字符画与设施热点；在场人物列表由地图下方的独立栏显示。"""
    base_lines = list(room.get("ascii_map") or [])
    if not base_lines:
        base_lines = ["┌──────────────────────────┐", "│                          │", "└───────────[门]───────────┘"]

    lines = list(base_lines)
    lines = align_room_map(lines)
    fac_map = {f["token"]: f for f in room.get("facilities") or []}
    hotspots = []

    for line_idx, line in enumerate(lines, start=1):
        for m in _TOKEN_RE.finditer(line):
            tok = m.group(0)
            if tok in fac_map:
                f = fac_map[tok]
                hotspots.append({
                    "kind": "facility",
                    "id": f["token"],
                    "label": f["label"],
                    "action": f["action"],
                    "desc": f["desc"],
                    "line": line_idx,
                    "col_start": m.start(),
                    "col_end": m.end(),
                })

    return "\n".join(lines), hotspots


def _ms_now(now_ms: int = None) -> int:
    return int(time.time() * 1000) if now_ms is None else int(now_ms)


class RoomStore(PackageMixin):
    """管理分人设房间、钥匙分发、内部反锁、牵手/跟随带人、室内位置、双手槽位与定向听觉日志。"""

    def __init__(self, data_dir: str):
        self.path = os.path.join(data_dir, ROOM_FILE)
        # 同进程的页面与沟通后台可能持有不同 RoomStore；按存档路径共用写锁。
        self._lock = _ROOM_LOCKS.setdefault(os.path.normcase(os.path.abspath(self.path)), threading.RLock())
        self.rooms: dict[str, dict] = {}
        self.occupants: dict[str, str] = {}
        self.positions: dict[str, str] = {}         # actor_id -> 当前室内位置（如 "墙边" / "椅子" / "房间中央"）
        self.listening_doors: dict[str, str] = {}   # actor_id -> 当前正在偷听的相连房间 id
        self.speaking_doors: dict[str, str] = {}    # actor_id -> 当前对着说话/敲门瞄准的相连房间 id
        self.following: dict[str, str] = {}         # actor_id -> leader_id（言语同意跟随）
        self.room_counts: dict[str, int] = {}
        self.last_user_interact: dict[str, int] = {}
        self.activities: dict[str, dict] = {}
        # 注意力：值 + 最后一次写入的时刻（读取时按半衰期衰减）；heard 记当时没答上的呼唤
        self.attn_half_min: int = ATTENTION_HALF_MIN
        self.react_to_move: bool = False
        self.attention: dict[str, float] = {}
        self.attention_ts: dict[str, int] = {}
        self.heard: dict[str, list[dict]] = {}
        self.auto_turns: dict[str, list[int]] = {}
        # 双手、牵手与待发动作都属于「实体」：用户与所有人设共用同一套结构
        self.hands: dict[str, dict] = {}            # actor_id -> {"left"/"right": {state, note, link, ts}}
        self.holding: dict[str, dict] = {}          # actor_id -> {"left"/"right": target_id}（这只手握住了谁）
        self.pending: dict[str, list[dict]] = {}    # actor_id -> 待发动作（下一句话一起发出的手部/目光动作）
        self.moods: dict[str, dict] = {}            # actor_id -> {label, until, reason}（被打扰等短暂情绪）
        self.impressions: dict[str, dict[str, str]] = {}  # observer_id -> target_id -> lasting impression
        self.hair: dict[str, dict[str, str]] = {}  # 仅保存角色对默认发型、发色的覆盖
        self.outfits: dict[str, dict[str, list[dict]]] = {}
        self.persona_wardrobes: dict[str, dict] = {}
        self.seeded_presets: list[str] = []
        self.clothing_modifiers: dict[str, dict[str, list[str]]] = {}
        self.clothing_locations: dict[str, dict] = {}
        self.placed_items: dict[str, list[dict]] = {}
        self.name_map: dict[str, str] = {}          # 运行时由界面写入，给系统日志用
        self.logs: list[dict] = []
        self.daily_outfit_hints: dict[str, str] = {}
        self.on_map_changed = None
        self.on_clothing_event = None
        self.load()

    def map_description(self) -> str:
        """Human-readable current map topology for prompts and persona memory."""
        lines = []
        for room in self.rooms.values():
            neighbors = [self.rooms.get(n, {}).get("name", n) for n in self.neighbors(room["id"])]
            note = str(room.get("map_note") or "").strip()
            if neighbors:
                line = f"「{room.get('name', room['id'])}」通过房门连接到「{'、'.join(neighbors)}」。"
            else:
                line = f"「{room.get('name', room['id'])}」目前没有可通行的房门连接。"
            lines.append(f"{line} {note}".strip())
        return " ".join(lines)

    def map_snapshot(self) -> str:
        """Compact machine-readable snapshot used when generating or renovating maps."""
        chunks = []
        for room in self.rooms.values():
            chunks.append(
                f"房间「{room.get('name', room['id'])}」主题：{room.get('theme', '')}\n"
                + "\n".join(room.get("ascii_map") or [])
                + ("\n衣柜库存：" + "、".join(item["name"] for item in (room.get("wardrobe") or {}).get("items", []))
                   if (room.get("wardrobe") or {}).get("enabled") else "")
                + f"\n门连接：{', '.join((self.rooms.get(n) or {}).get('name', n) for n in self.neighbors(room['id'])) or '无'}"
            )
        return "\n\n".join(chunks)

    def _map_changed(self):
        callback = self.on_map_changed
        if callable(callback):
            try:
                callback(self.map_description())
            except Exception:
                pass

    def _ensure_builtins(self) -> bool:
        repaired = False
        self.rooms.pop("partner_home", None)
        for rid, raw in BUILTIN_ROOMS.items():
            if rid not in self.rooms:
                self.rooms[rid] = normalize_room(copy.deepcopy(raw))
            else:
                # 升级旧存档中的内置房间：补齐 [椅子] / [墙边] 与对齐地图
                r = self.rooms[rid]
                joined = "\n".join(r.get("ascii_map") or [])
                if ("[椅子]" not in joined or "[墙边]" not in joined) and not r.get("renovated"):
                    updated = normalize_room(copy.deepcopy(raw))
                    updated["wardrobe"] = copy.deepcopy(r.get("wardrobe") or updated["wardrobe"])
                    updated["keys"] = r.get("keys") or updated["keys"]
                    if r.get("doors"):
                        updated["doors"] = copy.deepcopy(r.get("doors"))
                    if r.get("cabinet"):
                        updated["cabinet"] = copy.deepcopy(r.get("cabinet"))
                    if r.get("desk_items"):
                        updated["desk_items"] = copy.deepcopy(r.get("desk_items"))
                    updated["locked_inside"] = r.get("locked_inside", False)
                    updated["locked_by"] = r.get("locked_by", "")
                    updated["locked_reason"] = r.get("locked_reason", "")
                    self.rooms[rid] = updated
                    r = updated
                    repaired = True
                if (r.get("builtin") and not r.get("renovated")
                        and r.get("name") != raw["name"]
                        and r.get("name") in _wardrobe_preset_names(r)):
                    r["name"] = raw["name"]
                    repaired = True
        if "user" not in self.occupants or self.occupants["user"] not in self.rooms:
            self.occupants["user"] = "my_home"
        for aid, rid in list(self.occupants.items()):
            if rid not in self.rooms:
                self.occupants.pop(aid, None)
        return repaired

    def _bootstrap_links(self):
        """旧存档没有门的概念：先给每间房接一扇通向公共客厅的门，再补齐双向并砍掉走不到客厅的房间。"""
        for rid, room in self.rooms.items():
            if rid == "lounge" or room.get("doors"):
                continue
            room["doors"] = {"lounge": {"label": "房门",
                                        "locked": bool(room.get("locked_inside")),
                                        "by": room.get("locked_by") or "",
                                        "reason": room.get("locked_reason") or ""}}
        if "my_home" in self.rooms:
            self.link_rooms("my_home", "lounge", save=False, notify=False)
        # 内置房间的客厅门是固定拓扑；旧版或手工损坏的存档可能保留了
        # 其他门但丢了这扇门，不能因为 doors 非空就跳过修复。
        for rid, room in self.rooms.items():
            if rid != "lounge" and room.get("builtin"):
                self.link_rooms(rid, "lounge", save=False, notify=False)
        for rid, room in list(self.rooms.items()):
            doors = dict(room.get("doors") or {})
            for nid in list(doors):
                other = self.rooms.get(nid)
                if other is None:
                    doors.pop(nid, None)
                    continue
                if rid not in (other.get("doors") or {}):
                    source_door = doors[nid]
                    other.setdefault("doors", {})[rid] = {
                        "label": source_door.get("label") or "房门",
                        "locked": bool(source_door.get("locked")),
                        "by": str(source_door.get("by") or ""),
                        "reason": str(source_door.get("reason") or ""),
                        "locked_from": str(source_door.get("locked_from") or rid),
                    }
            room["doors"] = doors
            self._sync_lock_summary(room)
        self.prune_orphans()

    def _sync_lock_summary(self, room: dict, save: bool = False):
        """locked_inside 是「这间房至少有一扇门从里侧锁上了」的汇总，供旧的判定与界面继续用。"""
        doors = room.get("doors") or {}
        room_id = str(room.get("id") or "")
        locked = []
        for other_id, door in doors.items():
            if not door.get("locked"):
                continue
            locked_from = str(door.get("locked_from") or "").strip()
            if locked_from not in (room_id, str(other_id)):
                by = str(door.get("by") or "").strip()
                occupant_room = self.occupants.get(by) if by else ""
                if occupant_room in (room_id, str(other_id)):
                    locked_from = occupant_room
                    door["locked_from"] = locked_from
            if locked_from == room_id:
                locked.append(door)
        if locked:
            room["locked_inside"] = True
            first = locked[0]
            room["locked_by"] = str(first.get("by") or "")
            room["locked_reason"] = str(first.get("reason") or "")
        else:
            room["locked_inside"] = False
            room["locked_by"] = ""
            room["locked_reason"] = ""
        if save:
            self.save()

    def sync_personas(self, personas: list[tuple[str, str]], wardrobes: dict[str, dict] = None) -> bool:
        """为每个人设（含新建人设）确保专属房间存在，并默认让未就位的人设待在自己的房间里。"""
        if self.migration_report["conflicts"]:
            return False
        changed = False
        map_changed = False
        self.persona_wardrobes = wardrobes if isinstance(wardrobes, dict) else {}
        active_ids = {str(pid) for pid, _title in personas if pid}
        for aid in list(self.occupants):
            if aid == "user" or aid in active_ids:
                continue
            self.occupants.pop(aid, None)
            self.positions.pop(aid, None)
            self._leave_seat(aid)
            self.following.pop(aid, None)
            self.hands.pop(aid, None)
            self.holding.pop(aid, None)
            self.pending.pop(aid, None)
            self.attention.pop(aid, None)
            self.attention_ts.pop(aid, None)
            self.heard.pop(aid, None)
            self.auto_turns.pop(aid, None)
            self.moods.pop(aid, None)
            self.impressions.pop(aid, None)
            for impressions in self.impressions.values():
                impressions.pop(aid, None)
            changed = True
        for room in self.rooms.values():
            keys = list(room.get("keys") or [])
            clean_keys = [key for key in keys if key == "user" or key in active_ids]
            if clean_keys != keys:
                room["keys"] = clean_keys
                changed = True
        # Assistant 以及已删除的人设不属于小屋；旧版本留下的专属房间和占位一并回收。
        for rid, room in list(self.rooms.items()):
            owner = str(room.get("owner") or "")
            if (room.get("builtin") and owner and rid == persona_room_id(owner)
                    and owner not in active_ids):
                self.rooms.pop(rid, None)
                for other in self.rooms.values():
                    (other.get("doors") or {}).pop(rid, None)
                    self._sync_lock_summary(other)
                fallback = ("lounge" if "lounge" in self.rooms
                            else ("my_home" if "my_home" in self.rooms else next(iter(self.rooms), "")))
                for aid, cur in list(self.occupants.items()):
                    if cur == rid:
                        if aid == "user" or aid in active_ids:
                            if fallback:
                                self.occupants[aid] = fallback
                                self._leave_seat(aid)
                                self.positions[aid] = "门边"
                            self.listening_doors.pop(aid, None)
                            self.speaking_doors.pop(aid, None)
                            continue
                        self.occupants.pop(aid, None)
                        self.positions.pop(aid, None)
                        self.following.pop(aid, None)
                        self.hands.pop(aid, None)
                        self.holding.pop(aid, None)
                        self.pending.pop(aid, None)
                        self.attention.pop(aid, None)
                        self.attention_ts.pop(aid, None)
                        self.heard.pop(aid, None)
                        self.auto_turns.pop(aid, None)
                        self.moods.pop(aid, None)
                self.logs = [entry for entry in self.logs if entry.get("room_id") != rid]
                changed = True
        for pid, title in personas:
            if not pid:
                continue
            rid = persona_room_id(pid)
            if rid not in self.rooms:
                self.rooms[rid] = normalize_room(make_persona_room(pid, title))
                self.link_rooms(rid, "lounge", save=False, notify=False)   # 卧室始终连着公共客厅
                changed = True
                map_changed = True
            else:
                r = self.rooms[rid]
                joined = "\n".join(r.get("ascii_map") or [])
                if r.get("builtin") and not r.get("renovated") and ("[椅子]" not in joined or "[墙边]" not in joined):
                    updated = normalize_room(make_persona_room(pid, title))
                    updated["wardrobe"] = copy.deepcopy(r.get("wardrobe") or updated["wardrobe"])
                    updated["keys"] = r.get("keys") or updated["keys"]
                    if r.get("doors"):
                        updated["doors"] = copy.deepcopy(r.get("doors"))
                    if r.get("cabinet"):
                        updated["cabinet"] = copy.deepcopy(r.get("cabinet"))
                    if r.get("desk_items"):
                        updated["desk_items"] = copy.deepcopy(r.get("desk_items"))
                    updated["locked_inside"] = r.get("locked_inside", False)
                    updated["locked_by"] = r.get("locked_by", "")
                    updated["locked_reason"] = r.get("locked_reason", "")
                    self.rooms[rid] = updated
                    r = updated
                    changed = True
                canonical_name = make_persona_room(pid, title)["name"]
                if (r.get("builtin") and not r.get("renovated")
                        and r.get("name") != canonical_name
                        and r.get("name") in _wardrobe_preset_names(r)):
                    r["name"] = canonical_name
                    changed = True
                if r.get("owner") != pid:
                    r["owner"] = pid
                    changed = True
                if not r.get("is_public") and pid not in r["keys"]:
                    r["keys"].insert(0, pid)
                    changed = True
                if self.link_rooms(rid, "lounge", save=False, notify=False):     # 卧室始终连着公共客厅（两边都要有门）
                    changed = True
                    map_changed = True
            if pid not in self.occupants or self.occupants[pid] not in self.rooms:
                self.occupants[pid] = rid
                changed = True
            wardrobe_data = self.persona_wardrobes.get(pid) or {}
            generated_items = normalize_items(wardrobe_data.get("items"), owner_id=pid)
            if generated_items:
                wardrobe = self.rooms[rid].setdefault("wardrobe", {"enabled": True, "items": []})
                known = {item["id"] for item in wardrobe.get("items", [])}
                known.update(item["id"] for package in self.clothing_packages.values()
                             for item in package["items"])
                extra = [item for item in generated_items if item["id"] not in known]
                if extra:
                    wardrobe["items"].extend(extra)
                    wardrobe["enabled"] = True
                    changed = True
            if self._seed_preset_outfits(pid, rid):
                changed = True
            if self.ensure_outfit(pid):
                changed = True
        if "my_home" in self.rooms and self._seed_preset_outfits("user", "my_home"):
            changed = True
        if self.ensure_outfit("user"):
            changed = True
        before_locations = copy.deepcopy(self.clothing_locations)
        self._normalize_clothing_locations()
        if self.clothing_locations != before_locations:
            changed = True
        for records in (self.outfits, self.hair):
            for aid in records.keys() - active_ids - {"user"}:
                del records[aid]
                changed = True
        if changed:
            self.save()
        if map_changed:
            self._map_changed()
        return changed

    def _seed_preset_outfits(self, pid: str, rid: str) -> bool:
        """把角色自带的预设配装放进其卧室衣柜，每个预设只种一次；旧版默认名「日常装」会自动同步为新套装名。"""
        from .comm_wardrobe import preset_outfits
        wardrobe = (self.rooms.get(rid) or {}).get("wardrobe")
        if not isinstance(wardrobe, dict) or not wardrobe.get("enabled"):
            return False
        entries = wardrobe.setdefault("outfits", {}).setdefault(pid, [])
        changed = False
        for preset in preset_outfits(pid):
            key = f"{pid}:{preset['id']}"
            if key in self.seeded_presets:
                existing = next((item for item in entries if item.get("id") == preset["id"]), None)
                if existing and existing.get("name") == "日常装" and preset["name"] != "日常装":
                    existing["name"] = preset["name"]
                    changed = True
                continue
            self.seeded_presets.append(key)
            changed = True
            if len(entries) < 10 and not any(item.get("id") == preset["id"] for item in entries):
                entries.append(preset)
        if not entries:
            wardrobe["outfits"].pop(pid, None)
        return changed

    def load(self):
        from .room_migration import SCHEMA, identity, migrate
        self._loading = True
        self.objects, self.switches, self.seats = {}, {}, {}
        self.fixture_states = {}
        self.gift_records, self.reading_plans = [], {}
        self.standing_at = {}
        self.actor_poses = {}
        self._seat_claims = {}
        self._legacy_bytes = None
        self.migration_report = {"conflicts": {}}
        baseline = None
        self.action_revision = 0
        self.action_results = {}
        self.seeded_presets = []
        self.clothing_packages = {}
        self.clothing_events = {}
        self.rooms = {}
        self.occupants = {}
        self.positions = {}
        self.listening_doors = {}
        self.speaking_doors = {}
        self.following = {}
        self.hands = {}
        self.holding = {}
        self.pending = {}
        self.room_counts = {}
        self.last_user_interact = {}
        self.activities = {}
        self.attention = {}
        self.attention_ts = {}
        self.heard = {}
        self.auto_turns = {}
        self.moods = {}
        self.impressions = {}
        self.hair = {}
        self.outfits = {}
        self.clothing_modifiers = {}
        self.clothing_locations = {}
        self.placed_items = {}
        self.logs = []
        self.daily_outfit_hints = {}
        if os.path.isfile(self.path):
            try:
                with open(self.path, "rb") as f:
                    original = f.read()
                data = json.loads(original)
                if not isinstance(data, dict):
                    raise ValueError("小屋存档格式无效")
                if data.get("schema_version", 1) != SCHEMA:
                    self._legacy_bytes = original
                    data, self.migration_report = migrate(data)
                    if not self.migration_report["conflicts"]:
                        if migrate(data)[0] != data:
                            raise ValueError("重复迁移结果不一致")
                        baseline = identity(data)
                if isinstance(data, dict):
                    self.action_revision = int(data.get("action_revision") or 0)
                    self.action_results = data.get("action_results") or {}
                    self.objects = data.get("objects") or {}
                    self.switches = data.get("switches") or {}
                    self.fixture_states = data.get("fixture_states") or {}
                    self.seats = data.get("seats") or {}
                    self.standing_at = data.get("standing_at") or {}
                    self.gift_records = data.get("gift_records") or []
                    self.reading_plans = data.get("reading_plans") or {}
                    self.clothing_packages = {
                        str(key): value for key, value in (data.get("clothing_packages") or {}).items()
                        if isinstance(value, dict) and isinstance(value.get("items"), list)
                        and (value.get("state") in ("wardrobe", "carried")
                             or (value.get("state") == "opened" and value.get("event_id")))
                    }
                    for package in self.clothing_packages.values():
                        if not package.get("event_id"):
                            continue
                        event_owner = package.get("event_owner")
                        if not event_owner:
                            event_owner = "Claudia.txt" if package.get("event_id") == "claudia_relationship" else package.get("owner", "")
                            package["event_owner"] = event_owner
                        if "event_sent" not in package:
                            package["event_sent"] = package.get("owner") != event_owner
                        package.setdefault("given_item_ids", [])
                        if package["event_sent"] and not package["given_item_ids"]:
                            package["given_item_ids"] = [str(item.get("id") or "") for item in package["items"]]
                    self.clothing_events = dict(data.get("clothing_events") or {})
                    self.seeded_presets = [str(key) for key in (data.get("seeded_presets") or [])
                                           if isinstance(key, str)]
                    hints = data.get("daily_outfit_hints") or {}
                    if isinstance(hints, dict):
                        self.daily_outfit_hints = {str(key): str(value) for key, value in hints.items()}
                    for rid, raw in (data.get("rooms") or {}).items():
                        if rid == "partner_home" or not isinstance(raw, dict):
                            continue
                        raw = dict(raw)
                        raw.setdefault("id", rid)
                        norm = normalize_room(raw, persisted=True)
                        self.rooms[norm["id"]] = norm
                    occ = data.get("occupants") or {}
                    if isinstance(occ, dict):
                        for aid, rid in occ.items():
                            if isinstance(aid, str) and isinstance(rid, str) and rid in self.rooms:
                                self.occupants[aid] = rid
                    pos = data.get("positions") or {}
                    if isinstance(pos, dict):
                        self.positions = {str(k): str(v)[:30] for k, v in pos.items() if isinstance(k, str) and v}
                    from .room_navigation import saved_poses
                    self.actor_poses = saved_poses(self, data.get("actor_poses"))
                    ld = data.get("listening_doors") or {}
                    if isinstance(ld, dict):
                        self.listening_doors = {
                            str(k): str(v) for k, v in ld.items()
                            if isinstance(k, str) and isinstance(v, str) and v in self.rooms
                        }
                    sd = data.get("speaking_doors") or {}
                    if isinstance(sd, dict):
                        self.speaking_doors = {
                            str(k): str(v) for k, v in sd.items()
                            if isinstance(k, str) and isinstance(v, str) and v in self.rooms
                        }
                    fol = data.get("following") or {}
                    if isinstance(fol, dict):
                        self.following = {str(k): str(v) for k, v in fol.items() if isinstance(k, str) and v}
                    hh = data.get("holding") if "holding" in data else data.get("holding_hands") or {}
                    if isinstance(hh, dict):
                        if any(k in ("left", "right") for k in hh):
                            hh = {"user": hh}                     # 旧存档：只有用户的手
                        self.holding = {
                            str(aid): {s: str(v) for s, v in (sides or {}).items()
                                       if s in ("left", "right") and v}
                            for aid, sides in hh.items()
                            if isinstance(aid, str) and isinstance(sides, dict)
                        }
                    rc = data.get("room_counts") or {}
                    if isinstance(rc, dict):
                        for aid, val in rc.items():
                            if isinstance(aid, str):
                                try:
                                    self.room_counts[aid] = max(0, int(val or 0))
                                except (ValueError, TypeError):
                                    pass
                    lui = data.get("last_user_interact") or {}
                    if isinstance(lui, dict):
                        for aid, val in lui.items():
                            if isinstance(aid, str):
                                try:
                                    self.last_user_interact[aid] = max(0, int(val or 0))
                                except (ValueError, TypeError):
                                    pass
                    acts = data.get("activities") or {}
                    if isinstance(acts, dict):
                        for aid, val in acts.items():
                            if isinstance(aid, str) and isinstance(val, dict):
                                self.activities[aid] = {
                                    "label": str(val.get("label") or "")[:30],
                                    "until": max(0, int(val.get("until") or 0)),
                                    "room_id": str(val.get("room_id") or ""),
                                }
                    att = data.get("attention") or {}
                    if isinstance(att, dict):
                        for aid, val in att.items():
                            if not isinstance(aid, str):
                                continue
                            try:
                                v = float(val or 0.0)
                            except (TypeError, ValueError):
                                continue
                            if v > 0:
                                self.attention[aid] = max(0.0, min(1.0, v))
                    ats = data.get("attention_ts") or {}
                    if isinstance(ats, dict):
                        for aid, val in ats.items():
                            if isinstance(aid, str):
                                try:
                                    self.attention_ts[aid] = max(0, int(val or 0))
                                except (TypeError, ValueError):
                                    pass
                    heard = data.get("heard") or {}
                    if isinstance(heard, dict):
                        for aid, items in heard.items():
                            if not (isinstance(aid, str) and isinstance(items, list)):
                                continue
                            clean = []
                            for it in items:
                                if not isinstance(it, dict):
                                    continue
                                txt = str(it.get("text") or "").strip()[:200]
                                if not txt:
                                    continue
                                clean.append({
                                    "text": txt,
                                    "room": str(it.get("room") or "")[:30],
                                    "who": str(it.get("who") or "")[:30],
                                    "ts": max(0, int(it.get("ts") or 0)),
                                })
                            if clean:
                                self.heard[aid] = clean[-ATTENTION_HEARD_MAX:]
                    turns = data.get("auto_turns") or {}
                    if isinstance(turns, dict):
                        for aid, items in turns.items():
                            if not (isinstance(aid, str) and isinstance(items, list)):
                                continue
                            kept = []
                            for it in items:
                                try:
                                    kept.append(int(it or 0))
                                except (TypeError, ValueError):
                                    continue
                            if kept:
                                self.auto_turns[aid] = kept[-32:]
                    moods = data.get("moods") or {}
                    if isinstance(moods, dict):
                        for aid, val in moods.items():
                            if not (isinstance(aid, str) and isinstance(val, dict)):
                                continue
                            until = 0
                            try:
                                until = max(0, int(val.get("until") or 0))
                            except (TypeError, ValueError):
                                continue
                            if until:
                                self.moods[aid] = {"label": str(val.get("label") or "")[:20],
                                                   "until": until,
                                                   "reason": str(val.get("reason") or "")[:30]}
                    impressions = data.get("impressions") or {}
                    if isinstance(impressions, dict):
                        for observer, targets in impressions.items():
                            if not isinstance(observer, str) or not isinstance(targets, dict):
                                continue
                            clean = {
                                str(target): str(value).strip()[:240]
                                for target, value in targets.items()
                                if isinstance(target, str) and target != observer and target != "user"
                                and isinstance(value, str) and value.strip()
                            }
                            if clean:
                                self.impressions[observer] = clean
                    hair = data.get("hair")
                    if isinstance(hair, dict):
                        from .room_appearance import clean_hair
                        for aid, row in hair.items():
                            if aid and isinstance(row, dict):
                                clean = clean_hair(row.get("hair_style"), row.get("hair_color"))
                                if clean:
                                    self.hair[aid] = clean
                    outfits = data.get("outfits") or {}
                    if isinstance(outfits, dict):
                        self.outfits = {str(actor): value for actor, value in outfits.items()
                                        if isinstance(actor, str) and isinstance(value, dict)}
                    saved_modifiers = data.get("clothing_modifiers") or {}
                    if isinstance(saved_modifiers, dict):
                        for actor, items in saved_modifiers.items():
                            if not isinstance(actor, str) or not isinstance(items, dict):
                                continue
                            clean = {str(item_id): normalize_modifiers(values)
                                     for item_id, values in items.items()
                                     if isinstance(item_id, str)}
                            if clean:
                                self.clothing_modifiers[actor] = clean
                    saved_locations = data.get("clothing_locations") or {}
                    if isinstance(saved_locations, dict):
                        self.clothing_locations = {
                            str(item_id): dict(value)
                            for item_id, value in saved_locations.items()
                            if isinstance(item_id, str) and isinstance(value, dict)
                        }
                    saved_placed = data.get("placed_items")
                    if isinstance(saved_placed, dict):
                        self.placed_items = {
                            str(room_id): [record for raw in items
                                           if (record := self._normalize_placed_item_record(raw))]
                            for room_id, items in saved_placed.items() if isinstance(items, list)
                        }
                    else:
                        saved_dropped = data.get("dropped_clothing") or {}
                        if isinstance(saved_dropped, dict):
                            self.placed_items = {
                                str(room_id): [record for raw in items
                                               if (record := self._normalize_placed_item_record(raw, "clothing"))]
                                for room_id, items in saved_dropped.items() if isinstance(items, list)
                            }
                    for actor, outfit in self.outfits.items():
                        for entries in outfit.values():
                            if not isinstance(entries, list):
                                continue
                            for item in entries:
                                if not isinstance(item, dict) or not item.get("id"):
                                    continue
                                item_id = str(item["id"])
                                if item_id not in self.clothing_modifiers.get(actor, {}):
                                    modifiers = normalize_modifiers(item.get("modifiers"))
                                    if modifiers:
                                        self.clothing_modifiers.setdefault(actor, {})[item_id] = modifiers
                    hands = data.get("hands") or {}
                    if isinstance(hands, dict):
                        if any(k in ("left", "right") for k in hands):
                            hands = {"user": hands}                   # 旧存档：只有用户的手
                        for aid, sides in hands.items():
                            if not (isinstance(aid, str) and isinstance(sides, dict)):
                                continue
                            clean = {}
                            for side in ("left", "right"):
                                h = sides.get(side)
                                if not isinstance(h, dict):
                                    continue
                                st = h.get("state")
                                if st not in HAND_STATES:
                                    st = "free"
                                ts = h.get("ts")
                                clean[side] = {
                                    "state": st,
                                    "note": str(h.get("note") or "")[:60],
                                    "link": str(h.get("link") or ""),
                                    "ts": int(ts) if isinstance(ts, (int, float)) else 0,
                                }
                            if clean:
                                self.hands[aid] = clean
                    logs = data.get("logs") or []
                    if isinstance(logs, list):
                        self.logs = [x for x in logs[-MAX_ROOM_LOGS:] if isinstance(x, dict)]
            except (OSError, json.JSONDecodeError, ValueError, TypeError, AttributeError, KeyError) as exc:
                # 存档读坏了先把原文件留底, 不能被后面的默认数据直接覆盖掉；已有 .bak 时另存时间戳副本
                try:
                    bak = self.path + ".bak"
                    if os.path.exists(bak):
                        bak = f"{self.path}.{int(time.time())}.bak"
                    shutil.copy2(self.path, bak)
                except OSError:
                    pass
                self.load_error = f"{type(exc).__name__}: {exc}"
                self.migration_report["conflicts"]["file"] = self.load_error
        repaired = self._ensure_builtins()
        self._bootstrap_links()
        self.ensure_outfit("user")
        self._normalize_clothing_locations()
        if baseline is not None:
            actual = identity(vars(self))
            if actual[:3] != baseline[:3] or not baseline[3] <= actual[3]:
                self.migration_report["conflicts"]["identity"] = "读档后物品、穿着、配装或家具引用不一致"
        self._loading = False
        if repaired and os.path.isfile(self.path) and self._legacy_bytes is None and not self.migration_report["conflicts"]:
            self.save()
        self.pending = {}
        for aid in ("user", *self.hands):
            self.reset_turn_hands(aid, save=False)

    def save(self):
        if getattr(self, "_planning", False) or self._loading:
            return
        from .room_migration import SCHEMA, backup_before_upgrade
        if self.migration_report["conflicts"]:
            raise OSError("小屋存档存在冲突，已暂停写入，请检查迁移报告")
        with self._lock:
            d = os.path.dirname(self.path)
            if d and not os.path.isdir(d):
                os.makedirs(d, exist_ok=True)
            payload = {
                "schema_version": SCHEMA,
                "objects": self.objects,
                "switches": self.switches,
                "fixture_states": self.fixture_states,
                "seats": self.seats,
                "standing_at": self.standing_at,
                "gift_records": self.gift_records,
                "reading_plans": self.reading_plans,
                "action_revision": self.action_revision + 1,
                "action_results": self.action_results,
                "clothing_packages": self.clothing_packages,
                "clothing_events": self.clothing_events,
                "seeded_presets": self.seeded_presets,
                "rooms": self.rooms,
                "occupants": self.occupants,
                "positions": self.positions,
                **({"actor_poses": self.actor_poses} if self.actor_poses else {}),
                "listening_doors": self.listening_doors,
                "speaking_doors": self.speaking_doors,
                "following": self.following,
                "holding": self.holding,
                "room_counts": self.room_counts,
                "last_user_interact": self.last_user_interact,
                "activities": self.activities,
                "attention": self.attention,
                "attention_ts": self.attention_ts,
                "heard": self.heard,
                "auto_turns": self.auto_turns,
                "moods": self.moods,
                "impressions": self.impressions,
                **({"hair": self.hair} if self.hair else {}),
                "outfits": self.outfits,
                "clothing_modifiers": self.clothing_modifiers,
                "clothing_locations": self.clothing_locations,
                "placed_items": self.placed_items,
                "dropped_clothing": {
                    room_id: [
                        {**copy.deepcopy(record["item"]), "position": record["position"]}
                        for record in records if record["item_type"] == "clothing"
                    ]
                    for room_id, records in self.placed_items.items()
                    if any(record["item_type"] == "clothing" for record in records)
                },
                "hands": self.hands,
                "logs": self.logs[-MAX_ROOM_LOGS:],
                "daily_outfit_hints": self.daily_outfit_hints,
            }
            tmp = f"{self.path}.{uuid.uuid4().hex[:8]}.tmp"
            try:
                raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
                with open(tmp, "w", encoding="utf-8") as f:
                    f.write(raw)
                if self._legacy_bytes is not None:
                    backup_before_upgrade(self.path, self._legacy_bytes)
                if self.actor_poses and os.path.isfile(self.path):
                    from .room_migration import backup_before_motion
                    backup_before_motion(self.path)
                os.replace(tmp, self.path)
                self._legacy_bytes = None
                self.action_revision += 1
            except Exception:
                try:
                    if os.path.exists(tmp):
                        os.remove(tmp)
                except OSError:
                    pass
                raise

    # ---- 室内位置 ----

    def position_of(self, actor_id: str) -> str:
        return self.positions.get(actor_id) or "房间中央"

    def is_at_door(self, actor_id: str) -> bool:
        """判断该角色当前是否站在门边。"""
        return is_door_position(self.position_of(actor_id))

    def _clear_door_focus(self, actor_id: str):
        self.listening_doors.pop(actor_id, None)
        self.speaking_doors.pop(actor_id, None)

    def listening_door_of(self, actor_id: str) -> str:
        """返回该角色当前正在偷听的相连房间 id（需站在门边且两房直接相连），否则返回空串。"""
        target = str(self.listening_doors.get(actor_id) or "")
        if not target:
            return ""
        cur_rid = self.occupants.get(actor_id) or ""
        if not cur_rid or not self.is_at_door(actor_id) or target not in self.neighbors(cur_rid):
            self.listening_doors.pop(actor_id, None)
            return ""
        return target

    def speaking_door_of(self, actor_id: str) -> str:
        """返回该角色当前正对着说话的相连房间 id（需站在门边且两房直接相连），否则返回空串。"""
        target = str(self.speaking_doors.get(actor_id) or "")
        if not target:
            return ""
        cur_rid = self.occupants.get(actor_id) or ""
        if not cur_rid or not self.is_at_door(actor_id) or target not in self.neighbors(cur_rid):
            self.speaking_doors.pop(actor_id, None)
            return ""
        return target

    def is_interior_locked_door(self, source_room_id: str, listener_room_id: str) -> bool:
        """判断从 source_room_id 传向 listener_room_id 的声音是否穿过了从里侧反锁的门（门内向外传出）。"""
        if not source_room_id or not listener_room_id or source_room_id == listener_room_id:
            return False
        door = self.door_between(source_room_id, listener_room_id)
        if not door.get("locked"):
            return False
        locked_from = str(door.get("locked_from") or "").strip()
        return (not locked_from) or (locked_from == source_room_id)

    def set_listening_door(self, actor_id: str, target_room_id: str = "", actor_name: str = "") -> str:
        """设置或取消该角色正在偷听的相连房门；开始偷听时若不在门边会自动走到门边。"""
        cur_rid = self.occupants.get(actor_id) or ""
        if not cur_rid or cur_rid not in self.rooms:
            return tr("当前房间不存在。")
        who = actor_name or self.name_of(actor_id)
        target = str(target_room_id or "").strip()
        if not target:
            prev = self.listening_doors.pop(actor_id, None)
            if prev:
                self.append_log(cur_rid, "sys", "系统", ["all"], "sys",
                                tr("{who} 停止了在门边偷听。", who=who))
                self.save()
            return ""
        if target not in self.neighbors(cur_rid):
            return tr("只能选择与当前房间直接相连的门。")
        if not self.is_at_door(actor_id):
            self._leave_seat(actor_id)
            self.positions[actor_id] = "门边"
        prev = self.listening_doors.get(actor_id)
        self.listening_doors[actor_id] = target
        if prev != target:
            target_name = (self.rooms.get(target) or {}).get("name", target)
            self.append_log(cur_rid, "sys", "系统", ["all"], "sys",
                            tr("{who} 贴近通往「{room}」的门边倾听。", who=who, room=target_name))
        self.save()
        return ""

    def set_speaking_door(self, actor_id: str, target_room_id: str = "", actor_name: str = "") -> str:
        """设置或取消该角色正对着说话的相连房门；开启后正常音量说话门内可听。"""
        cur_rid = self.occupants.get(actor_id) or ""
        if not cur_rid or cur_rid not in self.rooms:
            return tr("当前房间不存在。")
        who = actor_name or self.name_of(actor_id)
        target = str(target_room_id or "").strip()
        if not target:
            prev = self.speaking_doors.pop(actor_id, None)
            if prev:
                self.append_log(cur_rid, "sys", "系统", ["all"], "sys",
                                tr("{who} 不再对着房门说话。", who=who))
                self.save()
            return ""
        if target not in self.neighbors(cur_rid):
            return tr("只能选择与当前房间直接相连的门。")
        if not self.is_at_door(actor_id):
            self._leave_seat(actor_id)
            self.positions[actor_id] = "门边"
        prev = self.speaking_doors.get(actor_id)
        self.speaking_doors[actor_id] = target
        if prev != target:
            target_name = (self.rooms.get(target) or {}).get("name", target)
            self.append_log(cur_rid, "sys", "系统", ["all"], "sys",
                            tr("{who} 站在通往「{room}」的门边，准备隔着门说话。", who=who, room=target_name))
        self.save()
        return ""

    def knock_door(self, actor_id: str, target_room_id: str, actor_name: str = "") -> tuple[str, list[str]]:
        """对着通往 target_room_id 的门敲门，并自动对准此门以便以正常音量隔门说话；返回 (错误文本, 门内角色列表)。"""
        cur_rid = self.occupants.get(actor_id) or ""
        if not cur_rid or cur_rid not in self.rooms:
            return tr("当前房间不存在。"), []
        target = str(target_room_id or "").strip()
        if target not in self.neighbors(cur_rid):
            return tr("只能敲与当前房间直接相连的门。"), []
        who = actor_name or self.name_of(actor_id)
        cur_name = (self.rooms.get(cur_rid) or {}).get("name", cur_rid)
        target_name = (self.rooms.get(target) or {}).get("name", target)
        if not self.is_at_door(actor_id):
            self._leave_seat(actor_id)
            self.positions[actor_id] = "门边"
        self.speaking_doors[actor_id] = target
        self.append_log(cur_rid, "sys", "系统", ["all"], "sys",
                        tr("{who} 敲了敲通往「{room}」的门。", who=who, room=target_name))
        self.append_log(target, "sys", "系统", ["all"], "sys",
                        tr("通往「{room}」的门外传来敲门声。", room=cur_name))
        inside = [aid for aid in self.occupants_in(target) if aid != actor_id]
        self.save()
        return "", inside

    def door_listeners_for(self, room_id: str, sender_id: str = "", volume: str = "normal") -> dict[str, str]:
        """返回在相连房间门边且正偷听该房间门的角色映射：{actor_id: listener_room_id}。"""
        if not room_id or not volume_at_least(volume, "normal"):
            return {}
        out: dict[str, str] = {}
        for nb_room in self.neighbors(room_id):
            if nb_room == room_id:
                continue
            for aid in self.occupants_in(nb_room):
                if aid != sender_id and self.listening_door_of(aid) == room_id:
                    out[aid] = nb_room
        return out

    def _leave_seat(self, actor_id):
        """离开原位置后清除座位和显式站姿，旧档仍按家具推断默认姿态。"""
        self.actor_poses.pop(actor_id, None)
        self.seats.pop(actor_id, None)
        self.standing_at.pop(actor_id, None)

    def move_position(self, actor_id: str, pos_label: str, actor_name: str = "", *, beside="") -> bool:
        clean = str(pos_label or "").strip()[:30]
        if beside:
            from .room_objects import _find
            item = _find(self.rooms.get(self.occupants.get(actor_id), {}), beside)
            if not item or item['label'] != clean or not any(s['type']=='seat' for s in item.get('slots', [])):
                return False
        if not clean or (self.position_of(actor_id) == clean and actor_id not in self.actor_poses and (not beside or self.standing_at.get(actor_id)==beside)):
            return False
        self._seat_claims.pop(actor_id, None)
        self._leave_seat(actor_id)
        if beside:
            self.standing_at[actor_id] = beside
        self.positions[actor_id] = clean
        if not is_door_position(clean):
            self._clear_door_focus(actor_id)
        rid = self.occupants.get(actor_id)
        if rid and rid in self.rooms:
            who = actor_name or ("你" if actor_id == "user" else actor_id)
            self.append_log(rid, "sys", "系统", ["all"], "sys",
                            tr("{who} 移动到了「{pos}」。", who=who, pos=clean))
        self.save()
        return True

    def listeners_for_volume(self, room_id: str, sender_id: str, volume: str = "normal") -> list[str]:
        """按音量与室内位置计算同房间听众：normal=全屋可听(["all"])；whisper=仅同一位置；
        shout=全屋加隔壁房间（隔壁与相连房间门边听众靠 append_log 的 spill / door_listeners 传出，这里仍是 ["all"]）。"""
        vol = str(volume or "normal").lower()
        if vol not in VOLUMES:
            vol = "normal"
        if vol != "whisper":
            return ["all"]
        pos = self.position_of(sender_id)
        same_pos = [aid for aid in self.occupants_in(room_id) if self.position_of(aid) == pos]
        return same_pos or [sender_id]

    # ---- 牵手与跟随（任何实体都能牵手、带人 / 被带出去） ----

    def hold_hand(self, actor_id: str, side: str, target_id: str = "user",
                  actor_name: str = "", target_name: str = "", msg_count: int | None = None) -> str:
        """actor 用自己的某只手牵住 target 的同侧手；两只手都会记下配对状态。"""
        if side not in ("left", "right"):
            return "请指定左手或右手"
        if not target_id or target_id == actor_id:
            return "需要指定牵手对象"
        if msg_count is not None and int(msg_count) < HOLD_HAND_MIN_MSGS:
            return tr("还不够熟络，暂时无法牵手带走。")
        mine = self.hands_of(actor_id)[side]
        if mine["state"] == "in_hand":
            return "请先收起手中的物品"
        if mine["state"] == "bound":
            return "这只手正被束缚着，无法牵手"
        if mine["state"] == "held":
            return tr("这只手正被拉在别人手里，先抽回来才能去牵别人。")
        if self._hand_used_for_clothing(actor_id, side):
            return "这只手刚用于调整衣物"
        if self.occupants.get(actor_id) != self.occupants.get(target_id):
            return "对方不在你当前所在的房间"
        from .room_support import within_reach
        if not within_reach(self,actor_id,target_id):
            return "你和对方不在同一个位置，需先走到对方身边才能牵手"
        theirs = self.hands_of(target_id)[side]
        if theirs["state"] == "in_hand":
            return "对方这只手正拿着物品"
        if theirs["state"] == "bound":
            return tr("对方这只手正被束缚着，无法牵手。")
        if theirs["state"] in ("holding", "held"):
            return tr("对方这只手已经牵着别人了。")
        self.holding.setdefault(actor_id, {})[side] = target_id
        self._set_hand(actor_id, side, "holding", f"握住 {target_name or target_id}", link=target_id)
        self.holding.setdefault(target_id, {})[side] = ""
        self._set_hand(target_id, side, "held", f"被 {actor_name or actor_id} 握住", link=actor_id)
        self.raise_attention(target_id, ATTENTION_TOUCH)
        self.raise_attention(actor_id, ATTENTION_TOUCH)
        rid = self.occupants.get(actor_id) or self.current_room_id()
        self.append_log(rid, "sys", "系统", ["all"], "sys",
                        tr("{who} 用{hand}握住了 {target} 的手。",
                           who=actor_name or ("你" if actor_id == "user" else actor_id),
                           hand="左手" if side == "left" else "右手",
                           target=target_name or ("你" if target_id == "user" else target_id)))
        self.save()
        return ""

    def release_hand(self, actor_id: str, side: str, name_map: dict[str, str] = None,
                     actor_name: str = "", save: bool = True):
        """松开牵手：牵着的人松手，或被牵着的人把手抽回来，两边的手状态一起恢复。"""
        if side not in ("left", "right"):
            return
        h = self._hand(actor_id, side)
        st = h["state"]
        if st not in ("holding", "held"):
            return
        other = h.get("link") or ""
        self._detach_hand(actor_id, side)
        if other:
            names = name_map or {}
            other_name = names.get(other, "你" if other == "user" else other)
            who = actor_name or names.get(actor_id, "你" if actor_id == "user" else actor_id)
            rid = self.occupants.get(actor_id) or self.current_room_id()
            text = (tr("{who} 松开了牵着 {other} 的手。", who=who, other=other_name) if st == "holding"
                    else tr("{who} 把手从 {other} 手里抽了回来。", who=who, other=other_name))
            if rid in self.rooms:
                self.append_log(rid, "sys", "系统", ["all"], "sys", text)
        if save:
            self.save()

    def set_following(self, actor_id: str, leader_id: str | None, actor_name: str = "", leader_name: str = ""):
        if leader_id:
            if self.following.get(actor_id) != leader_id:
                self.following[actor_id] = leader_id
                rid = self.occupants.get(actor_id)
                if rid in self.rooms:
                    self.append_log(rid, "sys", "系统", ["all"], "sys",
                                    tr("{who} 开始跟在 {leader} 身旁同行。",
                                       who=actor_name or actor_id,
                                       leader=leader_name or ("你" if leader_id == "user" else leader_id)))
                self.save()
        else:
            if actor_id in self.following:
                del self.following[actor_id]
                self.save()

    def companions_of(self, leader_id: str, room_id: str) -> list[str]:
        """返回与 leader 同房且会一起被带走的同伴（牵手或跟随）。"""
        occ = set(self.occupants_in(room_id))
        out = []
        for side in ("left", "right"):
            aid = (self.holding.get(leader_id) or {}).get(side) or ""
            if aid and aid in occ and aid not in out:
                out.append(aid)
        for aid, lid in self.following.items():
            if lid == leader_id and aid in occ and aid != leader_id and aid not in out:
                out.append(aid)
        return out

    # ---- 房间、门、连接与内部反锁 ----

    def neighbors(self, room_id: str) -> list[str]:
        """与该房间互相连通的房间（门在两边都存在才算数）。"""
        room = self.rooms.get(room_id)
        if not room:
            return []
        out = []
        for nid in (room.get("doors") or {}):
            other = self.rooms.get(nid)
            if other and room_id in (other.get("doors") or {}):
                out.append(nid)
        return out

    def door_between(self, room_id: str, other_id: str) -> dict:
        return dict(((self.rooms.get(room_id) or {}).get("doors") or {}).get(other_id) or {})

    def link_rooms(self, a: str, b: str, label: str = "房门", save: bool = True, notify: bool = True) -> bool:
        """把两个房间连起来：两边的 doors 各存一份，锁定状态按两边一致。"""
        if a == b or a not in self.rooms or b not in self.rooms:
            return False
        changed = False
        for src, dst in ((a, b), (b, a)):
            doors = self.rooms[src].setdefault("doors", {})
            if dst not in doors:
                doors[dst] = {"label": label, "locked": False, "by": "", "reason": "",
                              "locked_from": ""}
                changed = True
        if changed and save:
            self.save()
        if changed and notify:
            self._map_changed()
        return changed

    def unlink_rooms(self, a: str, b: str, save: bool = True, notify: bool = True) -> bool:
        changed = False
        for src, dst in ((a, b), (b, a)):
            doors = (self.rooms.get(src) or {}).get("doors") or {}
            if dst in doors:
                doors.pop(dst, None)
                self._sync_lock_summary(self.rooms[src])
                changed = True
            for aid in self.occupants_in(src):
                if self.listening_doors.get(aid) == dst:
                    self.listening_doors.pop(aid, None)
                if self.speaking_doors.get(aid) == dst:
                    self.speaking_doors.pop(aid, None)
        if changed and save:
            self.save()
        if changed and notify:
            self._map_changed()
        return changed

    def path_between(self, a: str, b: str) -> list[str]:
        """两房间之间最短的通行路线（含两端）；走不到就返回空列表。"""
        if a == b:
            return [a]
        if a not in self.rooms or b not in self.rooms:
            return []
        prev = {a: ""}
        queue = [a]
        while queue:
            cur = queue.pop(0)
            for nid in self.neighbors(cur):
                if nid in prev:
                    continue
                prev[nid] = cur
                if nid == b:
                    path = [b]
                    while prev[path[-1]]:
                        path.append(prev[path[-1]])
                    return list(reversed(path))
                queue.append(nid)
        return []

    def prune_orphans(self, root: str = "lounge") -> list[str]:
        """删掉走不到公共客厅的房间：断开的子房间、生成失败留下的空房；里面的人先回到客厅。"""
        if root not in self.rooms:
            return []
        seen = {root}
        queue = [root]
        while queue:
            cur = queue.pop(0)
            for nid in self.neighbors(cur):
                if nid not in seen:
                    seen.add(nid)
                    queue.append(nid)
        dropped = []
        for rid in list(self.rooms):
            if rid in seen:
                continue
            room = self.rooms.get(rid) or {}
            from .room_objects import compatible
            if (room.get("builtin") and rid in ("my_home", "lounge")) or not compatible(self, rid, None):
                self.link_rooms(rid, root, save=False)
                continue
            dropped.append(rid)
        for rid in dropped:
            self.rooms.pop(rid, None)
            for other in self.rooms.values():
                (other.get("doors") or {}).pop(rid, None)
                self._sync_lock_summary(other)
            for aid, cur in list(self.occupants.items()):
                if cur == rid:
                    self.occupants[aid] = root
                    self._leave_seat(aid)
                    self.positions[aid] = "门边"
        if dropped:
            for other in self.rooms.values():
                self._sync_lock_summary(other)
            self.save()
            self._map_changed()
        return dropped

    def current_room_id(self) -> str:
        rid = self.occupants.get("user", "my_home")
        return rid if rid in self.rooms else "my_home"

    def current_room(self) -> dict:
        return self.rooms[self.current_room_id()]

    def room_list(self) -> list[dict]:
        return list(self.rooms.values())

    def wardrobe_catalog(self, room_id: str = "") -> dict[str, dict]:
        rooms = [self.rooms.get(room_id)] if room_id else self.rooms.values()
        catalog = {}
        for room in rooms:
            if not isinstance(room, dict) or not (room.get("wardrobe") or {}).get("enabled"):
                continue
            for item in (room.get("wardrobe") or {}).get("items") or []:
                catalog[item["id"]] = item
        return catalog

    @staticmethod
    def _normalize_placed_item_record(raw: dict, fallback_type: str = "") -> dict | None:
        if not isinstance(raw, dict):
            return None
        if isinstance(raw.get("item"), dict):
            item = copy.deepcopy(raw["item"])
            item_type = str(raw.get("item_type") or fallback_type or "").strip().lower()
            position = str(raw.get("position") or item.get("position") or "房间中央")[:30]
        else:
            item = copy.deepcopy(raw)
            item_type = str(raw.get("item_type") or fallback_type or "clothing").strip().lower()
            position = str(raw.get("position") or "房间中央")[:30]
        item_id = str(item.get("id") or "").strip()
        if not item_type or len(item_type) > 40 or not item_id or len(item_id) > 80:
            return None
        item.pop("position", None)
        item.pop("item_type", None)
        return {"item_type": item_type, "item_id": item_id,
                "position": position, "item": item}

    def placed_items_at(self, room_id: str, position: str = "",
                        item_type: str = "") -> list[dict]:
        position = str(position or "").strip()
        item_type = str(item_type or "").strip().lower()
        result = []
        for raw in self.placed_items.get(room_id, []):
            record = self._normalize_placed_item_record(raw)
            if not record or item_type and record["item_type"] != item_type:
                continue
            if position and record["position"] != position:
                continue
            item = copy.deepcopy(record["item"])
            item.update(item_type=record["item_type"], position=record["position"])
            result.append(item)
        return result

    def place_room_item(self, room_id: str, position: str, item_type: str,
                        item: dict) -> str:
        """Store a typed room item; callers enforce ownership and save domain state."""
        record = self._normalize_placed_item_record(
            {"item_type": item_type, "item": item, "position": position})
        if room_id not in self.rooms:
            return "指定房间不存在"
        if not record:
            return "物品信息无效"
        if (record["item_type"] == "clothing"
                and self.clothing_locations.get(record["item_id"], {}).get("state") == "hung"):
            return "请先从挂钩取回衣物"
        self._remove_placed_room_items(record["item_type"], {record["item_id"]})
        self.placed_items.setdefault(room_id, []).append(record)
        return ""

    def pickup_room_item(self, room_id: str, position: str,
                         item_type: str, item_id: str) -> dict | None:
        """Remove and return a typed room item; callers enforce pickup permissions."""
        item_type = str(item_type or "").strip().lower()
        item_id = str(item_id or "").strip()
        position = str(position or "").strip()
        if not item_type or not item_id or not position:
            return None
        if item_type == "clothing" and self.clothing_locations.get(item_id, {}).get("state") == "hung":
            return None
        for record in self.placed_items.get(room_id, []):
            normalized = self._normalize_placed_item_record(record)
            if (normalized and normalized["item_type"] == item_type
                    and normalized["item_id"] == item_id
                    and normalized["position"] == position):
                self._remove_placed_room_items(item_type, {item_id})
                return copy.deepcopy(normalized["item"])
        return None

    def _remove_placed_room_items(self, item_type: str, item_ids: set[str]):
        item_type = str(item_type or "").strip().lower()
        item_ids = {str(item_id) for item_id in item_ids if str(item_id)}
        if not item_type or not item_ids:
            return
        for room_id, records in list(self.placed_items.items()):
            self.placed_items[room_id] = [
                record for record in records
                if not (record.get("item_type") == item_type
                        and str(record.get("item_id") or "") in item_ids)
            ]
            if not self.placed_items[room_id]:
                self.placed_items.pop(room_id, None)

    def clothing_catalog(self) -> dict[str, dict]:
        catalog = {}
        for item_id, location in self.clothing_locations.items():
            item = location.get("item") if isinstance(location, dict) else None
            if isinstance(item, dict) and item.get("id"):
                catalog[str(item_id)] = item
        for outfit in self.outfits.values():
            for entries in outfit.values():
                for item in entries:
                    if isinstance(item, dict) and item.get("id"):
                        catalog.setdefault(item["id"], item)
        for item_id, item in self.wardrobe_catalog().items():
            catalog.setdefault(item_id, item)
        for records in self.placed_items.values():
            for record in records:
                if record.get("item_type") == "clothing":
                    item = record.get("item") or {}
                    if item.get("id"):
                        catalog.setdefault(item["id"], item)
        return catalog

    def _normalize_clothing_locations(self):
        packed = {item["id"] for package in self.clothing_packages.values()
                  if package.get("state") in ("wardrobe", "carried") for item in package["items"]}
        self._remove_items_from_wardrobes(packed)
        for item_id in packed:
            self.clothing_locations.pop(item_id, None)
        catalog = self.clothing_catalog()
        worn_by: dict[str, list[str]] = {}
        wardrobe_in: dict[str, list[str]] = {}
        dropped_in: dict[str, list[tuple[str, str]]] = {}
        for actor_id, outfit in self.outfits.items():
            for entries in outfit.values():
                for item in entries:
                    item_id = str(item.get("id") or "") if isinstance(item, dict) else ""
                    if item_id:
                        worn_by.setdefault(item_id, []).append(actor_id)
                        catalog.setdefault(item_id, item)
        for room_id, room in self.rooms.items():
            for item in (room.get("wardrobe") or {}).get("items") or []:
                item_id = str(item.get("id") or "") if isinstance(item, dict) else ""
                if item_id:
                    wardrobe_in.setdefault(item_id, []).append(room_id)
                    catalog.setdefault(item_id, item)
        for room_id, records in self.placed_items.items():
            for record in records:
                if record.get("item_type") != "clothing":
                    continue
                item = record.get("item") or {}
                item_id = str(item.get("id") or "") if isinstance(item, dict) else ""
                if item_id:
                    position = str(record.get("position") or "房间中央")[:30]
                    dropped_in.setdefault(item_id, []).append((room_id, position))
                    catalog.setdefault(item_id, item)

        ids = set(catalog) | set(self.clothing_locations) | set(worn_by) | set(wardrobe_in) | set(dropped_in)
        locations: dict[str, dict] = {}
        for item_id in ids:
            saved = self.clothing_locations.get(item_id) or {}
            state = str(saved.get("state") or "")
            chosen = None
            if state == "worn":
                owner = str(saved.get("owner") or "")
                if owner and (owner in self.occupants or owner == "user"):
                    chosen = {"state": "worn", "owner": owner}
            elif state == "carried":
                owner = str(saved.get("owner") or "")
                if owner and (owner in self.occupants or owner == "user"):
                    chosen = {"state": "carried", "owner": owner}
            elif state == "hung":
                # 挂放只依赖位置索引；挂钩失效也不能回退到旧衣柜或穿着副本。
                chosen = {key: saved.get(key) for key in
                          ("state", "owner", "room_id", "furniture_id", "slot_id")}
            elif state == "wardrobe":
                room_id = str(saved.get("room_id") or "")
                if room_id and room_id in wardrobe_in.get(item_id, []):
                    chosen = {"state": "wardrobe", "room_id": room_id}
            elif state == "dropped":
                room_id = str(saved.get("room_id") or "")
                position = str(saved.get("position") or "房间中央")[:30]
                if (room_id, position) in dropped_in.get(item_id, []):
                    chosen = {"state": "dropped", "room_id": room_id, "position": position}
            if chosen is None and worn_by.get(item_id):
                chosen = {"state": "worn", "owner": worn_by[item_id][0]}
            if chosen is None and dropped_in.get(item_id):
                room_id, position = dropped_in[item_id][0]
                chosen = {"state": "dropped", "room_id": room_id, "position": position}
            if chosen is None and wardrobe_in.get(item_id):
                chosen = {"state": "wardrobe", "room_id": wardrobe_in[item_id][0]}
            if chosen is None and state == "carried" and saved.get("owner"):
                chosen = {"state": "carried", "owner": str(saved["owner"])}
            if chosen is not None:
                chosen["item"] = copy.deepcopy(saved.get("item") or catalog.get(item_id) or {})
                locations[item_id] = chosen

        pair_groups: dict[str, list[dict]] = {}
        for item in catalog.values():
            if item.get("pair"):
                pair_groups.setdefault(item["pair"], []).append(item)
        for entries in pair_groups.values():
            owners = {locations.get(str(item.get("id") or ""), {}).get("owner")
                      for item in entries
                      if locations.get(str(item.get("id") or ""), {}).get("state") == "worn"}
            if len(owners) != 1:
                continue
            owner = next(iter(owners))
            for item in entries:
                item_id = str(item.get("id") or "")
                if item_id and not (self.clothing_locations.get(item_id) or {}).get("state"):
                    locations[item_id] = {"state": "worn", "owner": owner,
                                          "item": copy.deepcopy(item)}

        for actor_id, outfit in self.outfits.items():
            for part, entries in outfit.items():
                outfit[part] = [entry for entry in entries
                                if locations.get(str(entry.get("id") or ""), {}).get("state") == "worn"
                                and locations.get(str(entry.get("id") or ""), {}).get("owner") == actor_id]
        for item_id, location in locations.items():
            if location.get("state") != "worn":
                continue
            owner = str(location.get("owner") or "")
            item = copy.deepcopy(catalog.get(item_id) or {})
            if not item or not owner:
                continue
            outfit = self.outfits.setdefault(owner, {part: [] for part, _label in PARTS})
            part = item.get("part")
            if part in PART_LABELS and not any(entry.get("id") == item_id for entry in outfit.get(part, [])):
                outfit.setdefault(part, []).append(item)

        placed = {
            room_id: [normalized for raw in records
                      if (normalized := self._normalize_placed_item_record(raw))
                      and normalized["item_type"] != "clothing"]
            for room_id, records in self.placed_items.items()
        }
        placed = {room_id: records for room_id, records in placed.items() if records}
        for item_id, location in locations.items():
            if location.get("state") != "dropped":
                continue
            room_id = str(location.get("room_id") or "")
            if room_id not in self.rooms:
                continue
            item = copy.deepcopy(catalog.get(item_id) or {})
            if not item:
                continue
            record = self._normalize_placed_item_record({
                "item_type": "clothing", "item": item,
                "position": str(location.get("position") or "房间中央")[:30],
            })
            if record:
                placed.setdefault(room_id, []).append(record)
        for room_id, room in self.rooms.items():
            wardrobe = room.get("wardrobe") or {}
            items = wardrobe.get("items") or []
            wardrobe["items"] = [item for item in items
                                  if locations.get(str(item.get("id") or ""), {}).get("state") == "wardrobe"
                                  and locations.get(str(item.get("id") or ""), {}).get("room_id") == room_id]
            room["wardrobe"] = wardrobe
        self.clothing_locations = locations
        self.placed_items = placed

    def dropped_clothes_at(self, room_id: str, position: str = "") -> list[dict]:
        return self.placed_items_at(room_id, position, "clothing")

    def placed_items_overview(self, item_type: str = "") -> list[dict]:
        item_type = str(item_type or "").strip().lower()
        result = []
        for room_id, records in self.placed_items.items():
            room = self.rooms.get(room_id) or {}
            by_position = {}
            for record in records:
                normalized = self._normalize_placed_item_record(record)
                if not normalized or item_type and normalized["item_type"] != item_type:
                    continue
                item = copy.deepcopy(normalized["item"])
                item.update(item_type=normalized["item_type"], position=normalized["position"])
                by_position.setdefault(normalized["position"], []).append(item)
            for position, items in by_position.items():
                result.append({
                    "room_id": room_id,
                    "room_name": room.get("name") or room_id,
                    "position": position,
                    "items": items,
                })
        return result

    def clothing_location(self, item_id: str) -> dict:
        location = self.clothing_locations.get(str(item_id) or "") or {}
        return {key: value for key, value in location.items() if key != "item"}

    def clothing_items_at(self, room_id: str, actor_id: str = "", position: str = "") -> list[dict]:
        result = []
        seen = set()
        room = self.rooms.get(room_id) or {}
        catalog = self.clothing_catalog()
        candidates = list((room.get("wardrobe") or {}).get("items") or [])
        for item in self.dropped_clothes_at(room_id, position):
            candidates.append(item)
        for item_id, location in self.clothing_locations.items():
            if location.get("state") == "carried" and location.get("owner") == actor_id:
                item = catalog.get(item_id)
                if item:
                    candidates.append(item)
        for raw in candidates:
            item_id = str(raw.get("id") or "")
            location = self.clothing_locations.get(item_id) or {}
            usable = (
                location.get("state") == "wardrobe" and location.get("room_id") == room_id
                or location.get("state") == "carried" and location.get("owner") == actor_id
                or location.get("state") == "dropped" and location.get("room_id") == room_id
                and (not position or location.get("position") == position)
            )
            if item_id and usable and item_id not in seen:
                seen.add(item_id)
                item = copy.deepcopy(catalog.get(item_id) or raw)
                item["state"] = location.get("state")
                if location.get("state") == "wardrobe":
                    item["wardrobe_room_id"] = location.get("room_id")
                result.append(item)
        return result

    def clothing_items_accessible(self, room_id: str, actor_id: str) -> list[dict]:
        position = self.position_of(actor_id)
        result = []
        for item_id, location in self.clothing_locations.items():
            state = location.get("state")
            accessible = (
                state == "wardrobe"
                or state == "carried" and location.get("owner") == actor_id
                or state == "dropped" and location.get("room_id") == room_id
                and location.get("position") == position
            )
            if not accessible:
                continue
            item = copy.deepcopy(self.clothing_catalog().get(item_id) or {})
            if not item:
                continue
            item["state"] = state
            if state == "wardrobe":
                item["wardrobe_room_id"] = location.get("room_id")
            result.append(item)
        return result

    def wardrobe_destinations(self, include_items: bool = False, *, viewer: str = "") -> list[dict]:
        from .room_inventory import accessible
        result = []
        catalog = self.clothing_catalog()
        for room_id, room in self.rooms.items():
            if not (room.get("wardrobe") or {}).get("enabled"):
                continue
            if viewer and not accessible(self, viewer, room_id):
                continue
            entry = {"room_id": room_id, "name": room.get("name") or room_id}
            if include_items:
                entry["items"] = [
                    copy.deepcopy(catalog[item_id])
                    for item_id, location in self.clothing_locations.items()
                    if location.get("state") == "wardrobe"
                    and location.get("room_id") == room_id
                    and item_id in catalog
                ]
            result.append(entry)
        return result

    def wardrobe_outfits(self, room_id: str, actor_id: str) -> list[dict]:
        room = self.rooms.get(room_id) or {}
        entries = ((room.get("wardrobe") or {}).get("outfits") or {}).get(actor_id) or []
        catalog = self.clothing_catalog()
        result = []
        for entry in entries[:10]:
            if not isinstance(entry, dict):
                continue
            outfit = entry.get("outfit") if isinstance(entry.get("outfit"), dict) else {}
            ids = [str(item.get("id") or "") for layers in outfit.values() if isinstance(layers, list)
                   for item in layers if isinstance(item, dict) and item.get("id")]
            missing = [item_id for item_id in ids if item_id not in catalog]
            from .room_inventory import source_error
            problems = {}
            for key in ids:
                loc = self.clothing_locations.get(key) or {}
                if key in missing or (loc.get("state") == "worn" and loc.get("owner") == actor_id):
                    continue
                if problem := source_error(self, actor_id, room_id, key):
                    problems[key] = problem[0]
            result.append({"id": str(entry.get("id") or ""),
                           "problems": problems,
                           "name": str(entry.get("name") or "未命名配装"),
                           "outfit": copy.deepcopy(outfit),
                           "missing": list(dict.fromkeys(missing)),
                           "usable": not missing and not problems})
        return result

    def save_wardrobe_outfit(self, room_id: str, actor_id: str, name: str,
                             preset_id: str = "") -> str:
        room = self.rooms.get(room_id) or {}
        wardrobe = room.get("wardrobe") or {}
        if not wardrobe.get("enabled"):
            return "当前房间没有可用的衣柜"
        actor_id = str(actor_id or "user")
        name = str(name or "").strip()[:40]
        if not name:
            return "请填写配装名称"
        entries = wardrobe.setdefault("outfits", {}).setdefault(actor_id, [])
        outfit = copy.deepcopy(self.outfit_of(actor_id))
        preset_id = str(preset_id or "").strip()
        if preset_id:
            target = next((item for item in entries if item.get("id") == preset_id), None)
            if not target:
                return "找不到这套配装"
            target.update({"name": name, "outfit": outfit})
        else:
            if len(entries) >= 10:
                return "最多只能保存 10 套配装"
            entries.append({"id": uuid.uuid4().hex[:12], "name": name, "outfit": outfit})
        room["wardrobe"] = wardrobe
        self.save()
        return ""

    def rename_wardrobe_outfit(self, room_id: str, actor_id: str, preset_id: str, name: str) -> str:
        room = self.rooms.get(room_id) or {}
        entries = ((room.get("wardrobe") or {}).get("outfits") or {}).get(actor_id) or []
        target = next((item for item in entries if item.get("id") == str(preset_id or "")), None)
        clean = str(name or "").strip()[:40]
        if not target:
            return "找不到这套配装"
        if not clean:
            return "请填写配装名称"
        target["name"] = clean
        self.save()
        return ""

    def delete_wardrobe_outfit(self, room_id: str, actor_id: str, preset_id: str) -> str:
        room = self.rooms.get(room_id) or {}
        outfits = (room.get("wardrobe") or {}).get("outfits") or {}
        entries = outfits.get(actor_id) or []
        kept = [item for item in entries if item.get("id") != str(preset_id or "")]
        if len(kept) == len(entries):
            return "找不到这套配装"
        outfits[actor_id] = kept
        self.save()
        return ""

    # ---- 三层储物柜与书桌留物 ----

    def place_desk_item(self, room_id: str, *, title: str, content: str, sender: str = "", kind: str = "note",
                        item_id: str = "") -> dict | None:
        """在指定房间的书桌上放置一件小物件/便签/来信。"""
        room = self.rooms.get(room_id)
        if not isinstance(room, dict):
            return None
        clean_title = str(title or "").strip()[:60]
        clean_content = str(content or "").strip()[:500]
        if not clean_title:
            return None
        clean_kind = str(kind or "note").strip().lower()
        if clean_kind not in ("note", "letter", "item"):
            clean_kind = "note"
        if item_id:
            # 夜间成果恢复可能发生在物件已收入储物柜之后。
            layers = (room.get('cabinet') or {}).get('layers') or {}
            for items in (room.get('desk_items') or [], *layers.values()):
                for old in items:
                    if old.get('id') == item_id:
                        return copy.deepcopy(old)
        entry = {
            "id": item_id or uuid.uuid4().hex[:10],
            "title": clean_title,
            "content": clean_content,
            "sender": str(sender or "").strip()[:40],
            "kind": clean_kind,
            "created_at": time.strftime("%Y-%m-%d %H:%M"),
        }
        items = room.setdefault("desk_items", [])
        items.append(entry)
        room["desk_items"] = items[-MAX_DESK_ITEMS:]
        self.save()
        return copy.deepcopy(entry)

    def store_desk_item_to_cabinet(self, room_id: str, item_id: str, layer: str = "top") -> str:
        """将书桌上的物件收入当前房间三层储物柜的指定层。"""
        room = self.rooms.get(room_id)
        if not isinstance(room, dict):
            return "找不到指定房间"
        cab = room.get("cabinet") or {}
        if not cab.get("enabled"):
            return "当前房间没有可用的储物柜"
        valid_layers = {k for k, _ in CABINET_LAYERS}
        if layer not in valid_layers:
            return "储物柜层数无效"
        desk_items = room.get("desk_items") or []
        idx = next((i for i, x in enumerate(desk_items) if x.get("id") == str(item_id or "")), -1)
        if idx < 0:
            return "书桌上找不到该物品"
        target_layer = cab.setdefault("layers", {}).setdefault(layer, [])
        if len(target_layer) >= MAX_CABINET_ITEMS_PER_LAYER:
            return "该层储物柜已满"
        entry = desk_items.pop(idx)
        target_layer.append(entry)
        self.save()
        return ""

    def cabinet_add_item(self, room_id: str, layer: str, title: str, content: str = "", *, sender: str = "", kind: str = "item") -> str:
        room = self.rooms.get(room_id)
        if not isinstance(room, dict):
            return "找不到指定房间"
        cab = room.get("cabinet") or {}
        if not cab.get("enabled"):
            return "当前房间没有可用的储物柜"
        valid_layers = {k for k, _ in CABINET_LAYERS}
        if layer not in valid_layers:
            return "储物柜层数无效"
        clean_title = str(title or "").strip()[:60]
        if not clean_title:
            return "请填写物品名称"
        target_layer = cab.setdefault("layers", {}).setdefault(layer, [])
        if len(target_layer) >= MAX_CABINET_ITEMS_PER_LAYER:
            return "该层储物柜已满"
        clean_kind = str(kind or "item").strip().lower()
        if clean_kind not in ("note", "letter", "item"):
            clean_kind = "item"
        target_layer.append({
            "id": uuid.uuid4().hex[:10],
            "title": clean_title,
            "content": str(content or "").strip()[:500],
            "sender": str(sender or "").strip()[:40],
            "kind": clean_kind,
            "created_at": time.strftime("%Y-%m-%d %H:%M"),
        })
        self.save()
        return ""

    def cabinet_move_item(self, room_id: str, item_id: str, from_layer: str, to_layer: str) -> str:
        room = self.rooms.get(room_id)
        if not isinstance(room, dict):
            return "找不到指定房间"
        cab = room.get("cabinet") or {}
        if not cab.get("enabled"):
            return "当前房间没有可用的储物柜"
        valid_layers = {k for k, _ in CABINET_LAYERS}
        if from_layer not in valid_layers or to_layer not in valid_layers:
            return "储物柜层数无效"
        if from_layer == to_layer:
            return ""
        layers = cab.setdefault("layers", {})
        src = layers.setdefault(from_layer, [])
        dst = layers.setdefault(to_layer, [])
        idx = next((i for i, x in enumerate(src) if x.get("id") == str(item_id or "")), -1)
        if idx < 0:
            return "找不到该物品"
        if len(dst) >= MAX_CABINET_ITEMS_PER_LAYER:
            return "目标层已满"
        dst.append(src.pop(idx))
        self.save()
        return ""

    def cabinet_remove_item(self, room_id: str, layer: str, item_id: str) -> str:
        room = self.rooms.get(room_id)
        if not isinstance(room, dict):
            return "找不到指定房间"
        cab = room.get("cabinet") or {}
        layers = cab.get("layers") or {}
        src = layers.get(layer) or []
        kept = [x for x in src if x.get("id") != str(item_id or "")]
        if len(kept) == len(src):
            return "找不到该物品"
        layers[layer] = kept
        self.save()
        return ""

    def object_action(self, room_id, actor_id, intent, **context):
        from .room_actions import run
        from .room_objects import plan
        return run(self, actor_id, room_id, intent, plan, **context)

    def clothing_action(self, room_id, actor_id, intent, **context):
        from .room_actions import run
        from .room_dressing import plan
        return run(self, actor_id, room_id, intent, plan, **context)

    def apply_wardrobe_outfit(self, room_id: str, actor_id: str, preset_id: str) -> str:
        return self.clothing_action(room_id, actor_id, dict(action="apply_outfit", preset_id=preset_id),
                                    new_turn=True)["message"]

    def dropped_clothing_overview(self) -> list[dict]:
        """兼容旧调用：返回摆放在衣柜外的衣物。"""
        return self.placed_items_overview("clothing")

    def ensure_outfit(self, actor_id: str) -> bool:
        if actor_id in self.outfits:
            before = self.outfits[actor_id]
            outfit = normalize_outfit(before, self.wardrobe_catalog())
            ensure_persona_bra(outfit, self.wardrobe_catalog(), actor_id)
            self.outfits[actor_id] = outfit
            return outfit != before
        catalog = {item["id"]: item for item in default_items(actor_id)}
        wardrobe_data = self.persona_wardrobes.get(actor_id) or {}
        catalog.update({item["id"]: item for item in normalize_items(wardrobe_data.get("items"), actor_id)})
        if wardrobe_data.get("outfit"):
            self.outfits[actor_id] = normalize_outfit(wardrobe_data["outfit"], catalog)
        else:
            self.outfits[actor_id] = default_outfit(actor_id, catalog)
        ensure_persona_bra(self.outfits[actor_id], catalog, actor_id)
        return True

    def outfit_of(self, actor_id: str) -> dict[str, list[dict]]:
        catalog = {item_id: item for item_id, item in self.clothing_catalog().items()
                   if self.clothing_locations.get(item_id, {}).get("state") == "worn"
                   and self.clothing_locations.get(item_id, {}).get("owner") == actor_id}
        outfit = normalize_outfit(self.outfits.get(actor_id), catalog)
        modifiers = self.clothing_modifiers.get(actor_id) or {}
        for layers in outfit.values():
            # 旧穿着快照可能含完整衣物，不能经 normalize_outfit 回退成可脱取的实物。
            layers[:] = [item for item in layers if item["id"] in catalog]
            for item in layers:
                if item["id"] in modifiers:
                    item["modifiers"] = list(modifiers[item["id"]])
        return outfit

    def visible_outfit(self, actor_id: str) -> str:
        return visible_outfit_text(self.outfit_of(actor_id))

    def change_at_wardrobe(self, room_id: str, changer_id: str, target_id: str,
                           item_id: str, hand: str = "") -> str:
        return self.clothing_action(room_id, changer_id, dict(action="toggle", target_id=target_id,
                                    item_id=item_id, hand=hand))["message"]

    def _remove_items_from_wardrobes(self, item_ids: set[str]):
        item_ids = {str(item_id) for item_id in item_ids if str(item_id)}
        if not item_ids:
            return
        for room in self.rooms.values():
            wardrobe = room.get("wardrobe") or {}
            items = wardrobe.get("items") or []
            wardrobe["items"] = [item for item in items
                                  if str(item.get("id") or "") not in item_ids]
            room["wardrobe"] = wardrobe

    def _remove_items_from_dropped(self, item_ids: set[str]):
        self._remove_placed_room_items("clothing", item_ids)

    def _add_items_to_wardrobe(self, room_id: str, items: list[dict]):
        room = self.rooms.get(room_id) or {}
        wardrobe = room.setdefault("wardrobe", {"enabled": True, "items": []})
        wardrobe["enabled"] = True
        existing = {str(item.get("id") or "") for item in wardrobe.get("items") or []}
        for item in items:
            item_id = str(item.get("id") or "")
            if item_id and item_id not in existing:
                wardrobe.setdefault("items", []).append(copy.deepcopy(item))
                existing.add(item_id)

    _CLOTHING_HAND_PREFIXES = ("调整衣物", "整理", "拾起", "放下", "穿上", "脱下", "从衣柜取出", "放入衣柜")

    def _hand_used_for_clothing(self, actor_id: str, side: str) -> bool:
        """判断指定手是否刚刚用于衣物/包裹调整。"""
        if side not in ("left", "right"):
            return False
        return (self.hand_state(actor_id, side) == "used"
                and str(self._hand(actor_id, side).get("note") or "").startswith(self._CLOTHING_HAND_PREFIXES))

    def _clothing_hand(self, actor_id: str, preferred: str = "right") -> str:
        """挑一只当前可用于衣物操作的手；没有合适的手时返回空串。"""
        sides = [preferred, "left" if preferred == "right" else "right"]
        for side in sides:
            if side not in ("left", "right"):
                continue
            state = self.hand_state(actor_id, side)
            if state != "free":
                continue
            if any(entry.get("hand") in (side, "both") for entry in self.pending_of(actor_id)):
                continue
            if self._hand_used_for_clothing(actor_id, side):
                continue
            return side
        return ""

    def change_clothing(self, room_id: str, actor_id: str, target_id: str,
                        item_id: str, action: str, hand: str = "", wardrobe_room_id: str = "") -> str:
        return self.clothing_action(room_id, actor_id, dict(action=action, target_id=target_id,
                                    item_id=item_id, hand=hand, wardrobe_room_id=wardrobe_room_id),
                                    management=True)["message"]

    def _transfer_clothing(self, room_id, actor_id, target_id, item_id, action, hand, wardrobe_room_id):
        if action != "give" and target_id != actor_id:
            return "取放衣物时目标必须为自己"
        catalog = self.clothing_catalog()
        item = copy.deepcopy(catalog.get(item_id))
        if not item:
            return "找不到这件衣物"
        pair = str(item.get("pair") or "")
        pair_items = [item]
        if pair:
            pair_items = [candidate for candidate in catalog.values()
                          if candidate.get("pair") == pair]
            if len(pair_items) < 2 or len({candidate.get("part") for candidate in pair_items}) != len(pair_items):
                return "连体衣缺少另一部位的配套衣物"
        item_ids = {str(candidate.get("id") or "") for candidate in pair_items}
        item_ids.discard("")
        locations = {candidate_id: self.clothing_locations.get(candidate_id) or {}
                     for candidate_id in item_ids}

        def same_location(state: str, owner: str = "", room: str = "", position: str = "") -> bool:
            for candidate_id in item_ids:
                candidate_location = locations.get(candidate_id) or {}
                if candidate_location.get("state") != state:
                    return False
                if owner and candidate_location.get("owner") != owner:
                    return False
                if room and candidate_location.get("room_id") != room:
                    return False
                if position and candidate_location.get("position") != position:
                    return False
            return True

        if action == "give":
            if target_id == actor_id or not same_location("carried", owner=actor_id):
                return "只能赠送自己携带的衣物给其他实体"
            for candidate_id in item_ids:
                self.clothing_locations[candidate_id] = {
                    "state": "carried", "owner": target_id,
                    "item": copy.deepcopy(catalog[candidate_id]),
                }
            self._note_event_clothing_given(actor_id, item_ids)
            return self._finish_clothing_action(
                room_id, actor_id, item, "赠送给 " + self.name_map.get(target_id, target_id) + "：", hand)

        if action == "take":
            source_room_id = wardrobe_room_id or room_id
            source_room = self.rooms.get(source_room_id) or {}
            if not (source_room.get("wardrobe") or {}).get("enabled"):
                return "指定房间没有可用的衣柜"
            if not same_location("wardrobe", room=source_room_id):
                return "这件衣物不在指定衣柜里"
            self._remove_items_from_wardrobes(item_ids)
            for candidate_id in item_ids:
                self.clothing_locations[candidate_id] = {
                    "state": "carried", "owner": actor_id,
                    "item": copy.deepcopy(catalog.get(candidate_id) or item),
                }
            return self._finish_clothing_action(room_id, actor_id, item, "从衣柜取出", hand)

        if action == "store":
            destination_room_id = wardrobe_room_id or room_id
            destination_room = self.rooms.get(destination_room_id) or {}
            if not (destination_room.get("wardrobe") or {}).get("enabled"):
                return "指定房间没有可用的衣柜"
            if not same_location("carried", owner=actor_id):
                return "这件衣物不在你身上"
            carried_items = [copy.deepcopy(catalog.get(candidate_id) or item)
                             for candidate_id in item_ids]
            self._remove_items_from_wardrobes(item_ids)
            self._remove_items_from_dropped(item_ids)
            self._add_items_to_wardrobe(destination_room_id, carried_items)
            for candidate_id in item_ids:
                self.clothing_locations[candidate_id] = {
                    "state": "wardrobe", "room_id": destination_room_id,
                    "item": copy.deepcopy(catalog.get(candidate_id) or item),
                }
            return self._finish_clothing_action(room_id, actor_id, item, "放入衣柜", hand)

        if action == "pickup":
            if not same_location("dropped", room=room_id, position=self.position_of(actor_id)):
                return "这件衣物不在你所在的位置"
            for candidate_id in item_ids:
                picked_item = self.pickup_room_item(
                    room_id, self.position_of(actor_id), "clothing", candidate_id)
                if not picked_item:
                    return "这件衣物不在你所在的位置"
                self.clothing_locations[candidate_id] = {"state": "carried", "owner": actor_id,
                                                         "item": picked_item}
            return self._finish_clothing_action(room_id, actor_id, item, "拾起", hand)

        if action == "place":
            if not same_location("carried", owner=actor_id):
                return "这件衣物不在你身上"
            drop_pos = self.position_of(actor_id)
            self._remove_items_from_dropped(item_ids)
            for candidate_id in item_ids:
                dropped = copy.deepcopy(catalog.get(candidate_id) or item)
                if error := self.place_room_item(room_id, drop_pos, "clothing", dropped):
                    return error
                self.clothing_locations[candidate_id] = {"state": "dropped", "room_id": room_id,
                                                         "position": drop_pos,
                                                         "item": copy.deepcopy(dropped)}
            return self._finish_clothing_action(room_id, actor_id, item, "放下", hand)

        return "衣物操作无效"

    def _finish_clothing_action(self, room_id: str, actor_id: str, item: dict, verb: str,
                                hand: str = "") -> str:
        self._prune_stale_clothing_modifiers()
        if hand:
            self._set_hand(actor_id, hand, "used", f"调整衣物：{verb}{item.get('name') or item.get('id')}")
        self.append_log(room_id, "sys", "系统", ["all"], "sys",
                        f"{self.name_map.get(actor_id, actor_id)}{verb}了{item.get('name') or item.get('id')}。")
        self.save()
        return ""

    def _prune_stale_clothing_modifiers(self):
        """只保留确实穿在身上的修饰词记录: 衣物脱下 / 易主后旧穿着者的记录要清掉, 否则再穿时旧修饰会复活。"""
        worn = {}
        for item_id, location in (self.clothing_locations or {}).items():
            if isinstance(location, dict) and location.get("state") == "worn":
                worn[str(item_id)] = location.get("owner")
        for actor_id in list(self.clothing_modifiers or {}):
            modifiers = self.clothing_modifiers.get(actor_id)
            if not isinstance(modifiers, dict):
                self.clothing_modifiers.pop(actor_id, None)
                continue
            for item_id in list(modifiers):
                if worn.get(item_id) != actor_id:
                    modifiers.pop(item_id, None)
            if not modifiers:
                self.clothing_modifiers.pop(actor_id, None)

    def change_clothing_modifier(self, room_id: str, actor_id: str, target_id: str,
                                 item_id: str, operation: str, modifier: str = "",
                                 hand: str = "") -> str:
        return self.clothing_action(room_id, actor_id, dict(action="modifier", target_id=target_id,
                                    item_id=item_id, operation=operation, modifier=modifier, hand=hand))["message"]

    def _apply_modifier(self, room_id, actor_id, target_id, item_id, operation, modifier, hand):
        if self.occupants.get(actor_id) != room_id or self.occupants.get(target_id) != room_id:
            return "调整衣物状态时，双方必须在同一房间"
        if self.position_of(actor_id) != self.position_of(target_id):
            return "调整衣物时，双方必须在同一个位置"
        if operation not in ("add", "remove", "clear"):
            return "衣物修饰操作无效"
        hand = str(hand or "").strip().lower() or self._clothing_hand(actor_id)
        if hand not in ("left", "right"):
            return "当前没有可用的手。"
        state = self.hand_state(actor_id, hand)
        if state != "free":
            return "这只手当前无法行动"
        if any(action.get("hand") == hand for action in self.pending_of(actor_id)):
            return "这只手已有待发送的互动动作"
        if self._hand_used_for_clothing(actor_id, hand):
            return "这只手刚用于调整衣物"
        value = normalize_modifiers([modifier])
        if operation in ("add", "remove") and not value:
            return "请填写有效的衣物修饰词"
        outfit = self.outfit_of(target_id)
        item = next((entry for layers in outfit.values() for entry in layers
                     if entry.get("id") == item_id), None)
        if not item:
            return "只能调整当前穿着的衣物"
        if actor_id != target_id and item_id not in visible_item_ids(outfit):
            return "只能调整其他角色当前能看到的衣物"
        modifiers = list(item.get("modifiers") or [])
        if operation == "add":
            if value[0].casefold() not in {old.casefold() for old in modifiers}:
                if len(modifiers) >= 12:
                    return "这件衣物的修饰词已达到上限"
                modifiers.append(value[0])
        elif operation == "remove":
            modifiers = [old for old in modifiers if old.casefold() != value[0].casefold()]
        else:
            modifiers = []
        item["modifiers"] = modifiers
        self.clothing_modifiers.setdefault(target_id, {})[item_id] = list(modifiers)
        for other in list(self.clothing_modifiers):               # 别的角色留着同一条衣物的旧记录会复活旧修饰
            if other != target_id:
                (self.clothing_modifiers.get(other) or {}).pop(item_id, None)
        location = self.clothing_locations.get(item_id)
        if isinstance(location, dict) and isinstance(location.get("item"), dict):
            location["item"]["modifiers"] = list(modifiers)          # 衣物本体数据跟着同步
        self.outfits[target_id] = outfit
        target_name = self.name_map.get(target_id, target_id)
        item_name = item.get("name") or item_id
        if operation == "add":
            change = f"新增修饰「{value[0]}」"
        elif operation == "remove":
            change = f"移除了修饰「{value[0]}」"
        else:
            change = "整理了衣物"
        actor_name = self.name_map.get(actor_id, actor_id)
        self.append_log(room_id, "sys", "系统", ["all"], "sys",
                        f"{actor_name}调整了{target_name}的{item_name}：{change}。")
        self._set_hand(actor_id, hand, "used", f"整理{target_name}的{item_name}")
        self.save()
        return ""

    def change_clothing_coverage(self, room_id: str, actor_id: str, target_id: str,
                                item_id: str, coverage: str, hand: str = "") -> str:
        return self.clothing_action(room_id, actor_id, dict(action="coverage", target_id=target_id,
                                    item_id=item_id, coverage=coverage, hand=hand))["message"]

    def _apply_coverage(self, room_id, actor_id, target_id, item_id, coverage, hand):
        if self.occupants.get(actor_id) != room_id:
            return "调整衣物状态时，调整者必须在当前房间"
        if self.occupants.get(target_id) != room_id:
            return "调整衣物状态时，目标角色必须在当前房间"
        if self.position_of(actor_id) != self.position_of(target_id):
            return "调整衣物时，双方必须在同一个位置"
        coverage = str(coverage or "").strip().upper()
        if coverage not in ("C", "N"):
            return "衣物遮盖性只能设置为 C 或 N"
        hand = str(hand or "").strip().lower() or self._clothing_hand(actor_id)
        if hand not in ("left", "right"):
            return "当前没有可用的手。"
        state = self.hand_state(actor_id, hand)
        if state != "free":
            return "这只手当前无法行动"
        if any(action.get("hand") == hand for action in self.pending_of(actor_id)):
            return "这只手已有待发送的互动动作"
        if self._hand_used_for_clothing(actor_id, hand):
            return "这只手刚用于调整衣物"
        outfit = self.outfit_of(target_id)
        item = next((entry for layers in outfit.values() for entry in layers
                     if entry.get("id") == item_id), None)
        if not item:
            return "只能调整当前穿着的衣物"
        if actor_id != target_id and item_id not in visible_item_ids(outfit):
            return "只能调整其他角色当前能看到的衣物"
        old_coverage = item.get("coverage")
        if old_coverage == coverage:
            return ""
        item["coverage"] = coverage
        if error := outfit_coverage_error(outfit):
            item["coverage"] = old_coverage
            return error
        self.outfits[target_id] = outfit
        target_name = self.name_map.get(target_id, target_id)
        item_name = item.get("name") or item_id
        actor_name = self.name_map.get(actor_id, actor_id)
        self.append_log(room_id, "sys", "系统", ["all"], "sys",
                        f"{actor_name}调整了{target_name}的{item_name}：设为 {coverage}。")
        self._set_hand(actor_id, hand, "used", f"整理{target_name}的{item_name}")
        self.save()
        return ""
    def add_room(self, raw: dict, creator_id: str = "user", is_public: bool = False,
                 attach_to: str = "") -> dict:
        data = dict(raw)
        data["owner"] = "" if is_public else creator_id
        data["is_public"] = bool(is_public)
        data["keys"] = [] if is_public else ([creator_id] if creator_id else [])
        data["locked_inside"] = False
        data["locked_by"] = ""
        data["locked_reason"] = ""
        data["doors"] = {}
        room = normalize_room(data)
        self.rooms[room["id"]] = room
        # 新房间从创建者所在的房间接一扇门；没指定就接公共客厅，保证走得到
        anchor = attach_to or self.occupants.get(creator_id) or "lounge"
        if anchor not in self.rooms or anchor == room["id"]:
            anchor = "lounge" if "lounge" in self.rooms else ""
        if anchor and anchor != room["id"]:
            self.link_rooms(anchor, room["id"], save=False)
        self.save()
        self._map_changed()
        return room

    def delete_room(self, room_id: str, actor_id: str = "user") -> bool:
        """删除房间：断掉所有门、把里面的人送回公共客厅；内置房间与公共客厅不能删。"""
        room = self.rooms.get(room_id)
        if not room or room.get("builtin") or room_id == "lounge":
            return False
        if actor_id and actor_id != "user" and room.get("owner") not in ("", actor_id):
            return False
        from .room_objects import compatible
        if not compatible(self, room_id, None):
            return False
        self.switches.pop(room_id, None)
        self.fixture_states.pop(room_id, None)
        self.rooms.pop(room_id, None)
        for other in self.rooms.values():
            (other.get("doors") or {}).pop(room_id, None)
            self._sync_lock_summary(other)
        fallback = "lounge" if "lounge" in self.rooms else (next(iter(self.rooms), ""))
        for aid, rid in list(self.occupants.items()):
            if rid == room_id:
                self.occupants[aid] = fallback or persona_room_id(aid)
                if self.occupants[aid] not in self.rooms:
                    self.occupants[aid] = fallback
                self._leave_seat(aid)
                self.positions[aid] = "门边"
        self.logs = [e for e in self.logs if e.get("room_id") != room_id]
        self.placed_items.pop(room_id, None)
        self._normalize_clothing_locations()
        self.prune_orphans()
        self.save()
        self._map_changed()
        return True

    def renovation_candidate(self, room_id: str, raw: dict, allow_wardrobe_changes: bool = False) -> dict | None:
        """在副本中合并装修结果。已完成验收的布局不再执行全局排斥松弛。"""
        old = self.rooms.get(room_id)
        if not old:
            return None
        old_wardrobe = copy.deepcopy(old.get("wardrobe") or {"enabled": False, "items": []})
        if allow_wardrobe_changes and raw.get("wardrobe_supplied"):
            new_wardrobe = copy.deepcopy(raw.get("wardrobe") or {"enabled": False, "items": []})
            if isinstance(new_wardrobe, dict) and not new_wardrobe.get("outfits") and old_wardrobe.get("outfits"):
                new_wardrobe["outfits"] = copy.deepcopy(old_wardrobe["outfits"])
        else:
            new_wardrobe = old_wardrobe
        data = dict(raw or {})
        if not data.get("layout_supplied"):
            data.pop("layout", None)
        data.update({
            "id": room_id,
            "builtin": old.get("builtin", False),
            "renovated": True,
            "owner": old.get("owner", ""),
            "is_public": old.get("is_public", False),
            "keys": list(old.get("keys") or []),
            "doors": copy.deepcopy(old.get("doors") or {}),
            "locked_inside": old.get("locked_inside", False),
            "locked_by": old.get("locked_by", ""),
            "locked_reason": old.get("locked_reason", ""),
            "lamp_mode": old.get("lamp_mode", "off"),
            "wardrobe": new_wardrobe,
            "cabinet": copy.deepcopy(old.get("cabinet")) if old.get("cabinet") else data.get("cabinet"),
            "desk_items": copy.deepcopy(old.get("desk_items")) if old.get("desk_items") else data.get("desk_items"),
        })
        room = normalize_room(data, persisted=bool(raw.get("layout_supplied")))
        if not raw.get("layout_supplied"):
            for field in ("floor_tone","colors","room_m"):
                if field in old.get("layout",{}):
                    room["layout"][field] = copy.deepcopy(old["layout"][field])
            prior = {it["token"]: it for it in old.get("layout", {}).get("items", [])}
            old_specs = {token: it["space"] for token, it in prior.items() if it.get("space")}
            for it in room["layout"]["items"]:
                if it["token"] in old_specs:
                    it.update(kind="custom", space=old_specs[it["token"]])
                previous = prior.get(it["token"], {})
                for field in ("id", "capabilities", "slots"):
                    if field in previous:
                        it[field] = copy.deepcopy(previous[field])
        from .room_objects import compatible
        if not compatible(self, room_id, room):
            return None
        return room

    def renovate_room(self, room_id: str, raw: dict, allow_wardrobe_changes: bool = False) -> dict | None:
        room = self.renovation_candidate(room_id, raw, allow_wardrobe_changes)
        if room:
            self.rooms[room_id] = room
            self._normalize_clothing_locations()
            self.save()
            self._map_changed()
        return room

    def rooms_brief(self, room_id: str) -> str:
        """给模型看的一句话：这间房通向哪里、门锁着没有。"""
        room = self.rooms.get(room_id) or {}
        parts = []
        for nid in self.neighbors(room_id):
            other = self.rooms.get(nid) or {}
            door = self.door_between(room_id, nid)
            lock = "（里侧反锁）" if door.get("locked") else ""
            parts.append(f"{other.get('name', nid)}{lock}")
        return "、".join(parts) or "没有门"

    def occupants_in(self, room_id: str) -> list[str]:
        return [aid for aid, rid in self.occupants.items() if rid == room_id]

    def has_key(self, actor_id: str, room_id: str) -> bool:
        room = self.rooms.get(room_id)
        if not room:
            return False
        if room.get("is_public"):
            return True
        return actor_id == room.get("owner") or actor_id in (room.get("keys") or [])

    def can_enter(self, actor_id: str, room_id: str) -> tuple[bool, str]:
        room = self.rooms.get(room_id)
        if not room:
            return False, "房间不存在"
        prev = self.occupants.get(actor_id)
        if prev == room_id:
            return True, ""
        if prev and prev in self.rooms:
            if room_id not in self.neighbors(prev):
                return False, tr("「{a}」和「{b}」之间没有门，只能先经过相连的房间。",
                                 a=self.rooms[prev]["name"], b=room["name"])
            if self.door_between(prev, room_id).get("locked"):
                return False, tr("「{room}」的门从里面反锁了，即使有钥匙也打不开。", room=room["name"])
        elif room.get("locked_inside"):
            return False, tr("「{room}」的门从里面反锁了，即使有钥匙也打不开。", room=room["name"])
        if room.get("is_public"):
            return True, ""
        if self.has_key(actor_id, room_id):
            return True, ""
        return False, tr("你没有「{room}」的钥匙，无法直接进入。", room=room["name"])

    def walk_to(self, actor_id: str, room_id: str, actor_name: str = "",
                bring_ids: list[str] = None, name_map: dict[str, str] = None) -> str:
        """沿相连的房间走过去（不会穿门而过）：中途被锁住就停在原地并返回原因。"""
        prev = self.occupants.get(actor_id)
        if not prev or prev == room_id or prev not in self.rooms:
            return self.enter_room(actor_id, room_id, actor_name=actor_name,
                                   bring_ids=bring_ids, name_map=name_map)
        path = self.path_between(prev, room_id)
        if not path:
            return tr("走不到「{room}」：中间没有相连的门。", room=(self.rooms.get(room_id) or {}).get("name", room_id))
        for hop in path[1:]:
            err = self.enter_room(actor_id, hop, actor_name=actor_name,
                                  bring_ids=bring_ids, name_map=name_map)
            if err:
                return err
        return ""

    def grant_key(self, room_id: str, grantor_id: str, target_id: str,
                  grantor_name: str = "", target_name: str = "") -> str:
        room = self.rooms.get(room_id)
        if not room:
            return "房间不存在"
        if room.get("is_public"):
            return "公共空间无需钥匙，所有人都能进入"
        if not self.has_key(grantor_id, room_id):
            return "只有持有该房间钥匙的人才能分发钥匙"
        if target_id not in room["keys"]:
            room["keys"].append(target_id)
            who = grantor_name or ("你" if grantor_id == "user" else grantor_id)
            to_who = target_name or ("你" if target_id == "user" else target_id)
            cur_rid = self.occupants.get(grantor_id) or room_id
            if cur_rid in self.rooms:
                self.append_log(cur_rid, "sys", "系统", ["all"], "sys",
                                tr("{who} 把「{room}」的钥匙分给了 {to}。", who=who, room=room["name"], to=to_who))
            self.save()
        return ""

    def revoke_key(self, room_id: str, owner_id: str, target_id: str) -> str:
        room = self.rooms.get(room_id)
        if not room or room.get("is_public"):
            return "无法收回公共空间钥匙"
        if room.get("owner") != owner_id:
            return "只有房主可以收回钥匙"
        if target_id == owner_id:
            return "不能收回房主自己的钥匙"
        if target_id in room["keys"]:
            room["keys"].remove(target_id)
            self.save()
        return ""

    def _set_door_lock(self, room_id: str, other_id: str, locked: bool, by: str = "", reason: str = ""):
        """一扇门两边的里侧/外侧同时上锁或解锁：门是共用的，状态必须一致。"""
        for src, dst in ((room_id, other_id), (other_id, room_id)):
            room = self.rooms.get(src)
            if not room:
                continue
            door = (room.get("doors") or {}).get(dst)
            if door is None:
                continue
            door["locked"] = bool(locked)
            door["by"] = str(by or "") if locked else ""
            door["reason"] = str(reason or "") if locked else ""
            door["locked_from"] = room_id if locked else ""
            self._sync_lock_summary(room)

    def set_lamp_mode(self, room_id: str, mode: str) -> str:
        """设置房间夜晚照明模式：off（关灯）/ lamp（台灯）/ ceiling（大灯）。"""
        room = self.rooms.get(room_id)
        if not room:
            return ""
        clean = str(mode or "").strip().lower()
        if clean not in ("off", "lamp", "ceiling"):
            clean = "off"
        room["lamp_mode"] = clean
        self.save()
        return clean

    def set_room_lock(self, room_id: str, actor_id: str, locked: bool, actor_name: str = "",
                      reason: str = "manual", door_to: str = "") -> str:
        room = self.rooms.get(room_id)
        if not room:
            return "房间不存在"
        if self.occupants.get(actor_id) != room_id:
            return tr("只有站在房间的里侧才能反锁或打开门锁。")
        doors = list(room.get("doors") or {})
        if door_to:
            if door_to not in doors:
                return "这间房没有通向那里的门"
            doors = [door_to]
        if not doors:
            return "这间房没有门"
        already = all(bool(((room.get("doors") or {}).get(nid) or {}).get("locked")) == bool(locked) for nid in doors)
        if already:
            if locked and reason:
                reason_changed = False
                for nid in doors:
                    door_changed = False
                    door = (room.get("doors") or {}).get(nid)
                    if isinstance(door, dict) and door.get("reason") != reason:
                        door["reason"] = reason
                        door_changed = True
                    other_door = ((self.rooms.get(nid) or {}).get("doors") or {}).get(room_id)
                    if isinstance(other_door, dict) and other_door.get("reason") != reason:
                        other_door["reason"] = reason
                        door_changed = True
                    if door_changed:
                        reason_changed = True
                        if nid in self.rooms:
                            self._sync_lock_summary(self.rooms[nid])
                if reason_changed:
                    self._sync_lock_summary(room)
                    self.save()
            return ""
        for nid in doors:
            self._set_door_lock(room_id, nid, locked, actor_id, reason if locked else "")
        who = actor_name or ("你" if actor_id == "user" else actor_id)
        if locked:
            if reason == "focus":
                msg = tr("{who} 进入专注时段，回到房间并从里面反锁了房门。", who=who)
            elif reason == "sleep":
                msg = tr("{who} 进入睡眠时段，回到房间并从里面反锁了房门。", who=who)
            else:
                msg = tr("{who} 从里面反锁了房门（外面即使有钥匙也打不开）。", who=who)
        else:
            msg = tr("{who} 打开了房门的反锁。", who=who)
        self.append_log(room_id, "sys", "系统", ["all"], "sys", msg)
        self.save()
        return ""

    def enter_room(self, actor_id: str, room_id: str, actor_name: str = "", force: bool = False,
                   bring_ids: list[str] = None, name_map: dict[str, str] = None) -> str:
        """移动角色到目标房间（自动带走牵手/跟随的同伴，或显式指定的 bring_ids）。"""
        if room_id not in self.rooms:
            return "房间不存在"
        prev = self.occupants.get(actor_id)
        if prev == room_id:
            return ""
        if not force:
            door = self.door_between(prev, room_id) if prev else {}
            auto_unlocked = None
            if (door.get("locked") and str(door.get("by") or "") == actor_id
                    and door.get("locked_from") in ("", prev)):
                auto_unlocked = (str(door.get("by") or ""), str(door.get("reason") or ""))
                self._set_door_lock(prev, room_id, False)      # 自己的锁，自己从里侧打开
            ok, reason = self.can_enter(actor_id, room_id)
            if not ok:
                if auto_unlocked is not None:
                    self._set_door_lock(prev, room_id, True, auto_unlocked[0], auto_unlocked[1])
                return reason

        # 收集需要一起带走的同伴（必须和出发者在同一个旧房间）
        companions = []
        if prev:
            for cid in self.companions_of(actor_id, prev):
                if cid not in companions:
                    companions.append(cid)
            for cid in (bring_ids or []):
                if cid != actor_id and self.occupants.get(cid) == prev and cid not in companions:
                    companions.append(cid)

        self._leave_seat(actor_id)
        self.occupants[actor_id] = room_id
        self.positions[actor_id] = "门边"
        self._clear_door_focus(actor_id)
        for cid in companions:
            self._leave_seat(cid)
            self.occupants[cid] = room_id
            self.positions[cid] = "门边"
            self._clear_door_focus(cid)

        if self.react_to_move:
            # 注意力：走进用户所在的房间会注意到人，离开用户所在的房间注意力就散了
            now_att = _ms_now()
            user_rid = self.current_room_id()
            for mid in [actor_id, *companions]:
                if mid == "user":
                    continue
                if user_rid == room_id:
                    self.raise_attention(mid, ATTENTION_ENTER, now_att)
                elif prev and prev == user_rid:
                    self.drop_attention(mid, ATTENTION_LEAVE, now_att)
            if actor_id == "user":
                for other in self.occupants_in(prev or ""):
                    if other != "user":
                        self.drop_attention(other, ATTENTION_LEAVE, now_att)
                for other in self.occupants_in(room_id):
                    if other != "user" and other not in companions:
                        self.raise_attention(other, ATTENTION_ENTER, now_att)

        nm = name_map or {}
        who = actor_name or nm.get(actor_id) or ("你" if actor_id == "user" else actor_id)
        comp_names = "、".join(nm.get(c, "你" if c == "user" else c) for c in companions)

        if prev and prev in self.rooms:
            self._unlock_empty_room(prev)
            leave_msg = (tr("{who} 带着 {comp} 推开门，离开了房间。", who=who, comp=comp_names)
                         if comp_names else tr("{who} 推开门，离开了房间。", who=who))
            self.append_log(prev, "sys", "系统", ["all"], "move", leave_msg,
                            observers=[actor_id, *companions])

        enter_msg = (tr("{who} 带着 {comp} 一起走进了「{room}」。", who=who, comp=comp_names, room=self.rooms[room_id]["name"])
                     if comp_names else tr("{who} 推开门，走进了「{room}」。", who=who, room=self.rooms[room_id]["name"]))
        self.append_log(room_id, "sys", "系统", ["all"], "move", enter_msg,
                        observers=[actor_id, *companions])
        self.save()
        return ""

    def _unlock_empty_room(self, room_id: str):
        """最后一个住户离开后，自动解开该房间由内部反锁的所有门，避免空房永久死锁。"""
        room = self.rooms.get(room_id)
        if not room or self.occupants_in(room_id):
            return
        for nid, door in list((room.get("doors") or {}).items()):
            if isinstance(door, dict) and door.get("locked") and door.get("locked_from") in ("", room_id):
                self._set_door_lock(room_id, nid, False)
        self._sync_lock_summary(room)

    def join_room(self, actor_id: str, room_id: str, actor_name: str = "", force: bool = False) -> bool:
        return self.enter_room(actor_id, room_id, actor_name=actor_name, force=force) == ""

    def leave_room(self, actor_id: str, actor_name: str = "") -> bool:
        if actor_id == "user":
            return False
        self._leave_seat(actor_id)
        prev = self.occupants.pop(actor_id, None)
        if not prev:
            return False
        if self.react_to_move:
            self.drop_attention(actor_id, ATTENTION_LEAVE)
        who = actor_name or actor_id
        if prev in self.rooms:
            self._unlock_empty_room(prev)
            self.append_log(prev, "sys", "系统", ["all"], "move",
                            tr("{who} 离开了「{room}」。", who=who, room=self.rooms[prev]["name"]))
        self.save()
        return True

    # ---- 专注/睡眠自动反锁、互动时间与空闲系统随机活动 ----

    def sync_schedule_locks(self, status_map: dict[str, str], name_map: dict[str, str]) -> bool:
        """专注/睡眠期间，对方会自动回到自己的房间并从内部反锁；结束后若仍为自动反锁则解锁。"""
        changed = False
        for aid, kind in status_map.items():
            if aid == "user":
                continue
            own_rid = persona_room_id(aid)
            if own_rid not in self.rooms:
                continue
            name = name_map.get(aid, aid)
            room = self.rooms[own_rid]
            if kind in ("focus", "sleep"):
                # 专注/睡眠时解除跟随与牵手，独自回房反锁
                self.following.pop(aid, None)
                for follower in [other for other, leader in self.following.items() if leader == aid]:
                    self.following.pop(follower, None)            # 跟着它的也得松开, 不能一起被拖进反锁的房间
                self._release_all_hands(aid)
                if self.occupants.get(aid) != own_rid:
                    self.enter_room(aid, own_rid, actor_name=name, force=True, name_map=name_map)
                    changed = True
                if not room.get("locked_inside") or room.get("locked_reason") != kind:
                    self.set_room_lock(own_rid, aid, True, actor_name=name, reason=kind)
                    changed = True
            else:
                if room.get("locked_inside") and room.get("locked_by") == aid and room.get("locked_reason") in ("focus", "sleep"):
                    self.set_room_lock(own_rid, aid, False, actor_name=name)
                    changed = True
        return changed

    # ---- 注意力：对话与生活模拟之间的连续过渡 ----

    def attention_of(self, actor_id: str, now_ms: int = None) -> float:
        """当前注意力：存档值按 attn_half_min 的半衰期衰减到此刻。"""
        if not actor_id:
            return 0.0
        val = float(self.attention.get(actor_id) or 0.0)
        if val <= 0:
            return 0.0
        ts = int(self.attention_ts.get(actor_id) or 0)
        now = _ms_now(now_ms)
        if ts and now > ts:
            half = max(1, int(self.attn_half_min or ATTENTION_HALF_MIN)) * 60_000
            val *= 0.5 ** ((now - ts) / half)
        return max(0.0, min(1.0, val))

    def _set_attention(self, actor_id: str, val: float, now: int):
        self.attention[actor_id] = round(max(0.0, min(1.0, float(val))), 4)
        self.attention_ts[actor_id] = int(now)

    def raise_attention(self, actor_id: str, amount: float = ATTENTION_SPEECH, now_ms: int = None) -> float:
        """抬起注意力（1.0 表示立刻满）；已经更高时保持原值。"""
        if not actor_id or actor_id == "user":
            return 0.0
        now = _ms_now(now_ms)
        val = min(1.0, max(self.attention_of(actor_id, now), float(amount)))
        self._set_attention(actor_id, val, now)
        return val

    def drop_attention(self, actor_id: str, amount: float = ATTENTION_LEAVE, now_ms: int = None) -> float:
        """扣注意力：离开房间、被留在原地这类事情让人把注意力收回到自己的事上。"""
        if not actor_id or actor_id == "user":
            return 0.0
        now = _ms_now(now_ms)
        val = max(0.0, self.attention_of(actor_id, now) - float(amount))
        self._set_attention(actor_id, val, now)
        self.activities.pop(actor_id, None)          # 注意力散了，正在做的事也就放下了
        return val

    def awake(self, actor_id: str, now_ms: int = None) -> bool:
        """注意力还在阈值之上：这一轮由模型接管。"""
        return self.attention_of(actor_id, now_ms) >= ATTENTION_WAKE

    def auto_budget_left(self, actor_id: str, now_ms: int = None, per_hour: int = None) -> int:
        """这一小时还能自主开口几次（只用来自主发言；回应用户不受限）。"""
        now = _ms_now(now_ms)
        cap = ATTENTION_AUTO_PER_HOUR if per_hour is None else max(0, int(per_hour))
        kept = [t for t in (self.auto_turns.get(actor_id) or []) if -60_000 < now - int(t) < 3_600_000]
        self.auto_turns[actor_id] = kept
        return max(0, cap - len(kept))

    def spend_auto_budget(self, actor_id: str, now_ms: int = None):
        now = _ms_now(now_ms)
        kept = [t for t in (self.auto_turns.get(actor_id) or []) if -60_000 < now - int(t) < 3_600_000]
        kept.append(now)
        self.auto_turns[actor_id] = kept[-32:]

    def add_heard(self, actor_id: str, text: str, room_name: str = "", who: str = "你",
                  now_ms: int = None) -> bool:
        """当时答不上的呼唤先记下来（在专注 / 睡眠、或不在场），下次轮到他的回合一并补上。"""
        clean = str(text or "").strip()[:200]
        if not actor_id or actor_id == "user" or not clean:
            return False
        items = list(self.heard.get(actor_id) or [])
        items.append({"text": clean, "room": str(room_name or "")[:30],
                      "who": str(who or "你")[:30], "ts": _ms_now(now_ms)})
        self.heard[actor_id] = items[-ATTENTION_HEARD_MAX:]
        self.raise_attention(actor_id, ATTENTION_SUMMON, now_ms)
        return True

    def take_heard(self, actor_id: str) -> list[dict]:
        """取走记下的呼唤（下一次模型回合用掉）。"""
        return self.heard.pop(actor_id, []) or []

    def note_phone_contact(self, actor_id: str, now_ms: int = None) -> float:
        """手机沟通里收到用户的消息：也算互动，不再只有房间里说话才算。"""
        if not actor_id or actor_id == "user":
            return 0.0
        now = _ms_now(now_ms)
        self.last_user_interact[actor_id] = now
        return self.raise_attention(actor_id, ATTENTION_PHONE, now)

    def activity_label(self, actor_id: str, now_ms: int = None, schedule_kind: str = "") -> str:
        if schedule_kind == "focus":
            return "专注中"
        if schedule_kind == "sleep":
            return "睡眠中"
        if self.following.get(actor_id) == "user":
            return "跟随中"
        for s in ("left", "right"):
            if self._hand(actor_id, s)["state"] in ("holding", "held"):
                return "牵手中"
        now = int(time.time() * 1000) if now_ms is None else int(now_ms)
        act = self.activities.get(actor_id)
        mood = self.mood_of(actor_id, now)
        base = f"{act['label']}中" if (act and int(act.get("until") or 0) > now and act.get("label")) else ""
        if mood:
            return f"{base}·{mood.get('label') or '不快'}" if base else str(mood.get("label") or "不快")
        return base

    def awareness_brief(self, actor_id: str, limit: int = 4, *,
                        include_rules: bool = True, include_recent: bool = True) -> str:
        """给模型的听觉与空间说明：谁在你这间房、门通向哪里、隔壁是谁、各音量意味着什么。"""
        rid = self.occupants.get(actor_id)
        if not rid or rid not in self.rooms:
            return ""
        room = self.rooms.get(rid) or {}
        def route_text(target_id: str) -> str:
            path = self.path_between(rid, target_id)
            if not path:
                return "没有可通行的门连接"
            names = [self.rooms.get(item, {}).get("name", item) for item in path]
            return " → ".join(names)

        lounge_id = "lounge" if "lounge" in self.rooms else ""
        user_id = self.occupants.get("user")
        route_lines = []
        if lounge_id and rid != lounge_id:
            route_lines.append(f"- 到公共客厅的门路：{route_text(lounge_id)}")
        if user_id and user_id in self.rooms and user_id != rid:
            route_lines.append(f"- 到用户所在房间的门路：{route_text(user_id)}")
        here = [f"{self.name_of(a)}(位置={self.position_of(a)})"
                for a in self.occupants_in(rid) if a != actor_id]
        nb_lines = []
        for nid in self.neighbors(rid):
            other = self.rooms.get(nid) or {}
            door = self.door_between(rid, nid)
            who = [f"{self.name_of(a)}({self.activity_label(a) or '在场'})"
                   for a in self.occupants_in(nid) if a != actor_id]
            tag = "门里侧反锁·过不去" if door.get("locked") else "门没锁·可以过去"
            nb_lines.append(f"- {other.get('name', nid)}（{tag}）：{'、'.join(who) or '没有人'}")
        recent = []
        for e in self.logs[-12:]:
            if e.get("kind") not in ("say", "action") or not e.get("text"):
                continue
            in_same = e.get("room_id") == rid
            spilled = (not in_same) and self.spills_to(e, rid)
            at_door = (not in_same) and self.heard_at_door(e, actor_id, rid)
            from_door = (not in_same) and self.heard_from_door_speech(e, actor_id, rid)
            if in_same and not self.can_hear(e, actor_id):
                continue
            if not in_same and not spilled and not at_door and not from_door:
                continue
            vol = VOLUME_LABELS.get(e.get("volume") or "normal", "正常音量")
            text_s = self.text_for_actor(e, actor_id, rid) if not in_same else str(e.get("text") or "")
            muffled = (not in_same) and self.is_masked_for_actor(e, actor_id, rid)
            if from_door and not spilled:
                where = "门外对着门传来"
            elif at_door and not spilled:
                where = "偷听门内传来·门已反锁" if muffled else "偷听门内传来"
            elif not in_same:
                where = "隔壁传来·门已反锁" if muffled else "隔壁传来"
            else:
                where = ""
            recent.append(f"- {e.get('sender_name')}（{vol}{'·' + where if where else ''}）：{text_s[:60]}")
        my_pos = self.position_of(actor_id)
        listen_rid = self.listening_door_of(actor_id)
        speak_rid = self.speaking_door_of(actor_id)
        door_notes = []
        if listen_rid:
            door_notes.append(f"正在偷听通往「{(self.rooms.get(listen_rid) or {}).get('name', listen_rid)}」的门")
        if speak_rid:
            door_notes.append(f"正对着通往「{(self.rooms.get(speak_rid) or {}).get('name', speak_rid)}」的门说话")
        pos_note = f"{my_pos}（{'；'.join(door_notes)}）" if door_notes else my_pos
        lines = [
            "【听觉与空间】",
            f"- 你所在的房间：{room.get('name', rid)}（当前位置：{pos_note}）；门通向：{self.rooms_brief(rid)}",
            *route_lines,
            f"- 同房间的人：{'、'.join(here[:limit]) or '只有你自己'}",
            "- 隔壁房间：" + ("\n  ".join(nb_lines) if nb_lines else "没有相邻的房间"),
        ]
        if include_rules:
            lines.append(
                "- 音量的含义：正常音量(normal)=同房间的人都听得清；若你正在敲门或对着某扇门说话，该门内的人也能听见；"
                "若隔壁有人专门在偷听你这扇门也能听见（若门从里侧反锁，对方听到的门内内容会被随机屏蔽 60% 字符）。"
                "轻语(whisper)=只有与你同一位置的人才听得见；"
                "大声呼喊(shout)=隔壁房间也能听见，但会吵到正在看书 / 弹琴 / 休息的人。"
                "偷听必须明确选择偷听哪一扇相连的门，其他门的声音听不到。"
            )
        if include_recent and recent:
            lines.append("- 最近的发言（含音量）：\n  " + "\n  ".join(recent[-4:]))
        return "\n".join(lines)

    def impression_brief(self, actor_id: str, names: dict[str, str] = None) -> str:
        """Return this character's private, lasting impressions of other characters."""
        known = self.impressions.get(actor_id) or {}
        return "\n".join(
            f"- {(names or {}).get(target, target)}：{text}"
            for target, text in known.items() if text
        )

    def update_impressions(self, observer_id: str, updates, allowed_ids=None) -> int:
        """Replace or remove impressions for other characters, never for the user."""
        if not observer_id or observer_id == "user" or not isinstance(updates, dict):
            return 0
        allowed = set(allowed_ids or self.occupants.keys())
        current = self.impressions.setdefault(observer_id, {})
        changed = 0
        for target, value in updates.items():
            target = str(target or "").strip()
            if target == observer_id or target == "user" or target not in allowed:
                continue
            if not isinstance(value, str):
                continue
            text = value.strip()[:240]
            if text:
                if current.get(target) != text:
                    current[target] = text
                    changed += 1
            elif target in current:
                current.pop(target, None)
                changed += 1
        if not current:
            self.impressions.pop(observer_id, None)
        if changed:
            self.save()
        return changed

    def perform_idle_system_step(self, actor_id: str, actor_name: str,
                                 now_ms: int = None, rng=None) -> str:
        """超过 N 分钟未与用户互动：由系统随机移动或开展持续活动（弹琴/看书/休息等），不调用模型也不发言。"""
        now = int(time.time() * 1000) if now_ms is None else int(now_ms)
        r = rng or random
        cur_act = self.activities.get(actor_id)
        if cur_act and int(cur_act.get("until") or 0) > now:
            return ""

        cur_rid = self.occupants.get(actor_id)
        if not cur_rid or cur_rid not in self.rooms:
            return ""
        if (self.pending_of(actor_id) or actor_id in self.seats or actor_id in self.reading_plans
                or actor_id in self.following or actor_id in self.following.values()
                or any(self.hand_state(actor_id, side) in ('in_hand','holding','held','bound')
                       for side in ('left','right'))):
            return ""                       # 不打断真实持物、入座、牵手和跟随

        enterable = [
            rid for rid in self.neighbors(cur_rid)
            if self.can_enter(actor_id, rid)[0]
        ]
        if enterable and r.random() < 0.35:
            target_rid = r.choice(enterable)
            if self.enter_room(actor_id, target_rid, actor_name=actor_name) == "":
                self.activities.pop(actor_id, None)
                self.save()
                return f"move:{target_rid}"

        # 眼前的阅读必须经真实取书和入座，不能在无书、无灯或无座时用日志伪造。
        choices = IDLE_ACTIVITIES
        if cur_rid == self.current_room_id():
            choices = [row for row in choices if row[0] != '看书']
        label, lo_m, hi_m, tpl = r.choice(choices)
        mins = r.randint(lo_m, hi_m)
        self.activities[actor_id] = {
            "label": label,
            "until": now + mins * 60 * 1000,
            "room_id": cur_rid,
        }
        msg = tr(tpl, who=actor_name, m=mins)
        self.append_log(cur_rid, "sys", "系统", ["all"], "sys", msg)
        self.save()
        return f"activity:{label}"

    # ---- 房间互动计数（用于部位解锁） ----

    def room_msg_count(self, actor_id: str) -> int:
        return int(self.room_counts.get(actor_id) or 0)

    def _bump_room_counts(self, room_id: str, sender: str, targets: list[str], kind: str):
        if kind not in ("say", "action"):
            return
        now = _ms_now()
        occ = self.occupants_in(room_id)
        if sender == "user":
            heard = [aid for aid in occ if aid != "user" and ("all" in targets or aid in targets)]
            for aid in heard:
                self.room_counts[aid] = self.room_counts.get(aid, 0) + 1
                self.last_user_interact[aid] = now
                self.activities.pop(aid, None)
                self.raise_attention(aid, ATTENTION_SPEECH, now)
        elif ("all" in targets or "user" in targets) and "user" in occ:      # 用户不在场时 NPC 自己说话不算和用户的互动
            self.room_counts[sender] = self.room_counts.get(sender, 0) + 1
            self.last_user_interact[sender] = now
            self.raise_attention(sender, ATTENTION_SPEECH, now)

    def pair_msg_count(self, a: str, b: str) -> int:
        """两个实体之间的互动条数：与用户之间取房间累计，其余按同房可听见的发言/动作累计。"""
        if not a or not b or a == b:
            return 0
        if "user" in (a, b):
            return self.room_msg_count(b if a == "user" else a)
        n = 0
        for e in self.logs:
            if e.get("kind") not in ("say", "action"):
                continue
            sender, targets = e.get("sender"), e.get("targets") or []
            if sender == a and ("all" in targets or b in targets):
                n += 1
            elif sender == b and ("all" in targets or a in targets):
                n += 1
        return n

    # ---- 双手槽位、独立目光与部位互动（用户与所有人设都是平等的实体） ----

    def _hand(self, actor_id: str, side: str) -> dict:
        """取某实体某只手的槽位（惰性创建，顺手清掉失效的临时状态）。"""
        for obj in self.objects.values():
            loc = obj["location"]
            if loc.get("state") == "in_hand" and loc.get("holder") == actor_id and side in loc["hands"]:
                return dict(state="in_hand", note="拿着" + obj["name"], item_id=obj["id"], link="", ts=0)
        sides = self.hands.setdefault(actor_id, {})
        h = sides.get(side)
        if not isinstance(h, dict):
            h = {"state": "free", "note": "", "link": "", "ts": 0}
            sides[side] = h
        return self._normalize_hand(actor_id, side, h)

    def _set_hand(self, actor_id: str, side: str, state: str, note: str = "",
                  link: str = "", ts: int | None = None):
        self.hands.setdefault(actor_id, {})[side] = {
            "state": state if state in HAND_STATES else "free",
            "note": str(note or "")[:60],
            "link": str(link or ""),
            "ts": int(time.time() * 1000) if ts is None else int(ts),
        }

    def _normalize_hand(self, actor_id: str, side: str, h: dict) -> dict:
        """临时状态过期、或牵手配对的另一头已经断开时，手自动恢复自由。"""
        st = h.get("state")
        if st == "used" and int(time.time() * 1000) - int(h.get("ts") or 0) > HAND_USED_TTL_MS:
            h.update({"state": "free", "note": "", "link": "", "ts": 0})
        elif st == "held":
            holder = h.get("link") or ""
            other = self.hands.get(holder, {}).get(side) if holder else None
            if not holder or not isinstance(other, dict) or other.get("link") != actor_id:
                h.update({"state": "free", "note": "", "link": "", "ts": 0})
        elif st == "holding":
            target = (self.holding.get(actor_id) or {}).get(side) or ""
            other = self.hands.get(target, {}).get(side) if target else None
            if not target or not isinstance(other, dict) or other.get("link") != actor_id:
                self.holding.get(actor_id, {}).pop(side, None)
                h.update({"state": "free", "note": "", "link": "", "ts": 0})
        return h

    def _detach_hand(self, actor_id: str, side: str):
        """把这只手从牵手配对里拆出来，另一侧的手同步恢复自由。"""
        if side not in ("left", "right"):
            return
        h = self._hand(actor_id, side)
        other = h.get("link") or (self.holding.get(actor_id) or {}).get(side) or ""
        self.holding.get(actor_id, {}).pop(side, None)
        h.update({"state": "free", "note": "", "link": "", "ts": 0})
        if not other or other == actor_id:
            return
        other_h = self._hand(other, side)
        if other_h.get("link") == actor_id:
            self.holding.get(other, {}).pop(side, None)
            other_h.update({"state": "free", "note": "", "link": "", "ts": 0})

    def _release_all_hands(self, actor_id: str):
        for side in ("left", "right"):
            self._detach_hand(actor_id, side)

    def hands_of(self, actor_id: str) -> dict[str, dict]:
        return {side: self._hand(actor_id, side) for side in ("left", "right")}

    def hand_state(self, actor_id: str, side: str) -> str:
        return self._hand(actor_id, side)["state"]

    def hand_label(self, actor_id: str, side: str) -> str:
        name = "左手" if side == "left" else "右手"
        h = self._hand(actor_id, side)
        st, note = h["state"], h.get("note") or ""
        if st == "bound":
            return f"{name}: 被束缚" + (f"({note})" if note else "")
        if st == "held":
            return f"{name}: {note or '被握住'}"
        if st == "in_hand":
            return f"{name}: {note}"
        if st == "holding":
            return f"{name}: {note or '握住'}"
        if st == "used":
            return f"{name}: {note or '刚刚用过'}"
        return f"{name}: 自由"

    def hands_brief(self, actor_id: str) -> str:
        return "、".join(self.hand_label(actor_id, s).replace(": ", "")
                         for s in ("left", "right"))

    def available_hands(self, actor_id: str) -> list[str]:
        """自由 / 握住 / 刚用过的手都能脱离原动作再作新动作；被束缚或被别人牵着的不行。"""
        return [side for side in ("left", "right")
                if self._hand(actor_id, side)["state"] not in ("bound", "held", "in_hand")]

    def holding_of(self, actor_id: str, side: str) -> str:
        if self._hand(actor_id, side)["state"] != "holding":
            return ""
        return (self.holding.get(actor_id) or {}).get(side) or ""

    def pending_of(self, actor_id: str) -> list[dict]:
        return list(self.pending.get(actor_id) or [])

    def queue_hand_action(self, actor_id: str, hand: str, target_id: str, target_name: str, part: str,
                          text: str, msg_count: int | None = None, secret: bool = False) -> str:
        clean_part = str(part or "").strip()[:30]
        is_gaze = (clean_part in ("gaze", "目光注视") or hand == "gaze")
        channel = "gaze" if is_gaze else hand
        if channel not in ("left", "right", "gaze"):
            return "请指定左手或右手"
        if target_id and target_id == actor_id:
            return tr("不能对自己使用动作。")
        if channel in ("left", "right"):
            st = self.hand_state(actor_id, channel)
            if st == "in_hand":
                return "请先收起手中的物品"
            if st == "bound":
                return "这只手正被束缚着，暂时无法行动"
            if st == "held":
                return tr("这只手正被拉着，先抽回来才能做别的动作。")
            if self._hand_used_for_clothing(actor_id, channel):
                return "这只手刚用于调整衣物"
            if clean_part != "设施" and target_id in self.occupants:
                if self.occupants.get(actor_id) != self.occupants.get(target_id):
                    return "对方不在你当前所在的房间"
                if self.position_of(actor_id) != self.position_of(target_id):
                    return "你和对方不在同一个位置，需先走到对方身边才能使用动作"
        if msg_count is not None and clean_part != "设施":
            ok, _req = part_allowed(clean_part, msg_count)
            if not ok:
                return tr("「{part}」暂未解锁，再多聊一些吧。", part=clean_part)
        clean_text = str(text or "").strip()[:300]

        # 自由或握住状态的手安排新动作时自动脱离原握持；左手、右手、目光各自独立且可同时共存
        if channel in ("left", "right"):
            self._detach_hand(actor_id, channel)
        acts = [a for a in (self.pending.get(actor_id) or []) if a.get("hand") != channel]
        acts.append({
            "hand": channel,
            "target_id": target_id,
            "target_name": target_name,
            "part": clean_part,
            "text": clean_text,
            "secret": bool(secret),
        })
        self.pending[actor_id] = acts
        return ""

    def remove_pending_action(self, actor_id: str, index: int):
        acts = self.pending.get(actor_id) or []
        if 0 <= index < len(acts):
            acts.pop(index)
        self.pending[actor_id] = acts

    def take_pending(self, actor_id: str, actor_name: str = "") -> list[dict]:
        """取走该实体这一轮的待发动作，并把它用到的手标记成「刚刚用过」（对方相应部位同步）。"""
        acts = self.pending.pop(actor_id, []) or []
        now = int(time.time() * 1000)
        who = actor_name or ("你" if actor_id == "user" else actor_id)
        for a in acts:
            channel = a.get("hand")
            part = str(a.get("part") or "")
            if channel not in ("left", "right"):
                continue
            note = "设施互动" if part == "设施" else f"→{a.get('target_name') or ''}·{part}"
            self._set_hand(actor_id, channel, "used", note, ts=now)
            target = str(a.get("target_id") or "")
            side = HAND_TARGET_SIDES.get(part)
            if not target or target == actor_id or side is None or part == "牵手带走":
                continue
            target_side = side or channel
            if self._hand(target, target_side)["state"] in ("free", "used"):
                self._set_hand(target, target_side, "used", f"{who}·{part}", ts=now)
                self.raise_attention(target, ATTENTION_TOUCH, now)
        return acts

    def set_hand_bound(self, actor_id: str, side: str, bound: bool, note: str = ""):
        sides = ("left", "right") if side == "both" else ((side,) if side in ("left", "right") else ())
        if bound and any(self.hand_state(actor_id, s) == "in_hand" for s in sides):
            return
        if sides:
            self.raise_attention(actor_id, ATTENTION_TOUCH)
        for s in sides:
            if bound:
                self._detach_hand(actor_id, s)
                self.pending[actor_id] = [a for a in (self.pending.get(actor_id) or [])
                                          if a.get("hand") not in (s, "both")]
                self._set_hand(actor_id, s, "bound", note)
            elif self._hand(actor_id, s)["state"] == "bound":
                self._set_hand(actor_id, s, "free", "")
        self.save()

    def reset_turn_hands(self, actor_id: str, save: bool = True):
        self.pending[actor_id] = []
        for side in ("left", "right"):
            if self._hand(actor_id, side)["state"] == "used":
                self._set_hand(actor_id, side, "free", "")
        if save:
            self.save()

    # ---- 定向听觉隔离日志 ----

    def append_log(self, room_id: str, sender: str, sender_name: str, targets: list[str],
                   kind: str, text: str, actions: list[dict] = None,
                   volume: str = "normal", pos: str = "", observers: list[str] = None) -> dict:
        clean_targets = [str(t) for t in (targets or ["all"]) if str(t)]
        if not clean_targets:
            clean_targets = ["all"]
        vol = str(volume or "").lower()
        if vol not in VOLUMES:
            vol = "normal"
        entry = {
            "id": uuid.uuid4().hex[:10],
            "ts": int(time.time() * 1000),
            "room_id": room_id,
            "sender": sender,
            "sender_name": sender_name,
            "targets": clean_targets,
            "volume": vol,
            "pos": str(pos or (self.position_of(sender) if sender != "sys" else "")),
            "kind": kind,
            "text": str(text or "").strip(),
            "actions": list(actions or []),
        }
        observed = set(self.occupants_in(room_id))
        if sender and sender != "sys":
            observed.add(sender)
        observed.update(str(actor) for actor in (observers or []) if str(actor))
        cross_listener_rooms: dict[str, str] = {}
        should_annoy = False
        if vol == "shout" and kind in ("say", "action"):
            entry["spill"] = self.neighbors(room_id)      # 隔壁房间也听得见
            spill_listeners = {}
            for spill_room in entry["spill"]:
                for aid in self.occupants_in(spill_room):
                    if aid != sender:
                        spill_listeners[aid] = spill_room
                        cross_listener_rooms[aid] = spill_room
                        observed.add(aid)
            if spill_listeners:
                entry["spill_listeners"] = spill_listeners
            should_annoy = True
        if kind == "say" and entry["text"] and volume_at_least(vol, "normal"):
            door_listeners = self.door_listeners_for(room_id, sender, vol)
            if door_listeners:
                entry["door_listeners"] = door_listeners
                for aid, lrid in door_listeners.items():
                    cross_listener_rooms.setdefault(aid, lrid)
                observed.update(door_listeners.keys())
            speak_target = self.speaking_door_of(sender) if sender and sender != "sys" else ""
            if speak_target and speak_target in self.neighbors(room_id):
                entry["door_speech_room"] = speak_target
                door_speech_listeners = {
                    aid: speak_target for aid in self.occupants_in(speak_target) if aid != sender
                }
                if door_speech_listeners:
                    entry["door_speech_listeners"] = door_speech_listeners
                    for aid, lrid in door_speech_listeners.items():
                        cross_listener_rooms.setdefault(aid, lrid)
                    observed.update(door_speech_listeners.keys())
        if entry["text"] and cross_listener_rooms:
            masked_actors = sorted(
                aid for aid, lrid in cross_listener_rooms.items()
                if self.is_interior_locked_door(room_id, lrid)
            )
            if masked_actors:
                entry["locked_mask_text"] = mask_locked_door_text(entry["text"], LOCKED_DOOR_MASK_RATIO)
                entry["locked_masked_actors"] = masked_actors
        entry["observers"] = sorted(observed)
        self.logs.append(entry)
        if should_annoy:
            self._annoy_quiet_ones(room_id, sender, sender_name)
        self._bump_room_counts(room_id, sender, clean_targets, kind)
        if len(self.logs) > MAX_ROOM_LOGS:
            self.logs = self.logs[-MAX_ROOM_LOGS:]
        self.save()
        return entry

    def append_daily_outfit_hint(self, actor_id: str, room_id: str, actor_name: str = "") -> bool:
        day = time.strftime("%Y-%m-%d")
        if self.daily_outfit_hints.get(actor_id) == day:
            return False
        outfit = self.visible_outfit(actor_id)
        text = f"{actor_name or actor_id} 今天穿着：{outfit or '没有可见的衣物。'}"
        self.append_log(room_id, "sys", "系统", ["all"], "sys", text)
        self.daily_outfit_hints[actor_id] = day
        self.save()
        return True

    def clear_logs(self) -> int:
        """清空小屋聊天历史与由这些互动记录累计的部位解锁计数。"""
        removed = len(self.logs)
        self.logs = []
        self.room_counts = {}
        self.last_user_interact = {}
        self.save()
        return removed

    def _annoy_quiet_ones(self, room_id: str, sender: str, sender_name: str):
        """大声喊到正在看书 / 弹琴 / 休息的人：记一段不快，并留一句话。"""
        now = _ms_now()
        for aid in self.occupants_in(room_id):
            if aid == sender or aid == "user":
                continue
            act = self.activities.get(aid) or {}
            if int(act.get("until") or 0) <= now or act.get("label") not in QUIET_LABELS:
                continue
            self.moods[aid] = {"label": "被吵到", "until": now + MOOD_MINUTES * 60_000, "reason": sender_name}
            self.append_log(room_id, "sys", "系统", ["all"], "sys",
                            tr("{who} 被这一声吼得皱起眉，手上的{act}停了一下。",
                               who=self.name_of(aid), act=act.get("label") or tr("事")))

    def name_of(self, actor_id: str) -> str:
        if actor_id == "user":
            return self.name_map.get("user") or "你"
        return self.name_map.get(actor_id) or actor_id

    def mood_of(self, actor_id: str, now_ms: int = None) -> dict:
        mood = self.moods.get(actor_id)
        if not mood:
            return {}
        if int(mood.get("until") or 0) <= _ms_now(now_ms):
            self.moods.pop(actor_id, None)
            return {}
        return dict(mood)

    def can_hear(self, entry: dict, actor_id: str) -> bool:
        if entry.get("kind") == "private_sys":
            return entry.get("sender") == actor_id or actor_id in (entry.get("targets") or [])
        if entry.get("kind") in ("sys", "move"):
            return True
        if entry.get("sender") == actor_id:
            return True
        if self.spills_to(entry, self.occupants.get(actor_id) or ""):
            return True
        if self.heard_at_door(entry, actor_id):
            return True
        if self.heard_from_door_speech(entry, actor_id):
            return True
        targets = entry.get("targets") or []
        return "all" in targets or actor_id in targets

    def spills_to(self, entry: dict, room_id: str) -> bool:
        """大声呼喊从隔壁房间传过来的记录：只有被传到的房间看得见，且能看出是从哪传来的。"""
        if not room_id or entry.get("volume") != "shout":
            return False
        return room_id in (entry.get("spill") or [])

    def heard_at_door_room(self, entry: dict, actor_id: str) -> str:
        """若该角色是在相连房间偷听这扇门时听见了这条音量 >= normal 的语言，返回其当时所在房间 id，否则返回空串。"""
        if not actor_id or entry.get("kind") != "say" or not entry.get("text"):
            return ""
        if not volume_at_least(entry.get("volume") or "normal", "normal"):
            return ""
        listeners = entry.get("door_listeners")
        if isinstance(listeners, dict):
            rid = str(listeners.get(actor_id) or "")
            return rid if rid and rid != entry.get("room_id") else ""
        if isinstance(listeners, list) and actor_id in listeners:
            rid = str(self.occupants.get(actor_id) or "")
            return rid if rid and rid != entry.get("room_id") else ""
        return ""

    def heard_at_door(self, entry: dict, actor_id: str, room_id: str = "") -> bool:
        """判断该角色是否因偷听相连房门听见了这条音量 >= normal 的语言。"""
        heard_room = self.heard_at_door_room(entry, actor_id)
        if not heard_room:
            return False
        return not room_id or heard_room == room_id

    def heard_door_speech_room(self, entry: dict, actor_id: str) -> str:
        """若该角色因门外有人对着门以正常及以上音量说话而听见，返回该角色当时所在房间 id，否则返回空串。"""
        if not actor_id or entry.get("kind") != "say" or not entry.get("text"):
            return ""
        if not volume_at_least(entry.get("volume") or "normal", "normal"):
            return ""
        listeners = entry.get("door_speech_listeners")
        if isinstance(listeners, dict):
            rid = str(listeners.get(actor_id) or "")
            return rid if rid and rid != entry.get("room_id") else ""
        return ""

    def heard_from_door_speech(self, entry: dict, actor_id: str, room_id: str = "") -> bool:
        """判断该角色是否听见了门外对着这扇门说出的正常及以上音量语言。"""
        heard_room = self.heard_door_speech_room(entry, actor_id)
        if not heard_room:
            return False
        return not room_id or heard_room == room_id

    def spilled_to_actor_room(self, entry: dict, actor_id: str) -> str:
        """若该角色是在隔壁房间听到大声呼喊，返回其当时所在房间 id，否则返回空串。"""
        if not actor_id or entry.get("volume") != "shout":
            return ""
        listeners = entry.get("spill_listeners")
        if isinstance(listeners, dict):
            rid = str(listeners.get(actor_id) or "")
            return rid if rid and rid != entry.get("room_id") else ""
        return ""

    def is_masked_for_actor(self, entry: dict, actor_id: str, listener_room_id: str = "") -> bool:
        """判断跨房间听见该记录的角色是否因门从里侧反锁而听到 60% 屏蔽后的模糊内容。"""
        if not actor_id or not entry.get("text"):
            return False
        if entry.get("room_id") == listener_room_id:
            return False
        masked_actors = entry.get("locked_masked_actors")
        if isinstance(masked_actors, list):
            return actor_id in masked_actors
        if listener_room_id and self.is_interior_locked_door(str(entry.get("room_id") or ""), listener_room_id):
            return True
        return False

    def text_for_actor(self, entry: dict, actor_id: str, listener_room_id: str = "") -> str:
        """返回该角色实际听见的文本（若穿过反锁房门向外传出则使用 60% 屏蔽后的模糊文本）。"""
        if self.is_masked_for_actor(entry, actor_id, listener_room_id):
            return str(entry.get("locked_mask_text") or mask_locked_door_text(entry.get("text") or ""))
        return str(entry.get("text") or "")

    @staticmethod
    def _strip_log_meta(item: dict) -> dict:
        for key in (
            "spill", "door_listeners", "spill_listeners",
            "door_speech_listeners", "door_speech_room",
            "locked_mask_text", "locked_masked_actors",
        ):
            item.pop(key, None)
        return item

    def entry_for_room(self, entry: dict, room_id: str) -> dict:
        """同一个记录在不同房间里看：在声源房间之外时标上 from_room，前端与提示词据此说明是隔墙或门边传来的。"""
        item = self._strip_log_meta(dict(entry))
        if entry.get("room_id") != room_id:
            item["from_room"] = (self.rooms.get(entry.get("room_id")) or {}).get("name", "")
        return item

    def visible_actions_for(self, entry: dict, actor_id: str) -> list[dict]:
        """同一房间内公开动作人人可见；标记为 secret 的隐秘接触仅双方可见。"""
        sender = entry.get("sender")
        out = []
        for a in entry.get("actions") or []:
            if not a.get("secret"):
                out.append(a)
            elif actor_id == sender or actor_id == a.get("target_id"):
                out.append(a)
        return out

    def visible_logs_for(self, actor_id: str, room_id: str, limit: int = 35) -> list[dict]:
        """返回房间内该角色能听见或看见的记录（非隐秘动作全房可见，隐秘接触仅双方可见，轻语仅同位置可听；大声呼喊隔壁可听，选择偷听某门或门外对着门说话也可跨门传声，反锁门内随机屏蔽 60% 字符）。"""
        out = []
        for e in self.logs:
            in_room = e.get("room_id") == room_id
            spilled = (not in_room) and self.spills_to(e, room_id)
            at_door = (not in_room) and self.heard_at_door(e, actor_id, room_id)
            from_door = (not in_room) and self.heard_from_door_speech(e, actor_id, room_id)
            heard_cross = spilled or at_door or from_door
            if not in_room and not heard_cross:
                continue
            if e.get("kind") in ("sys", "move"):
                out.append(self._strip_log_meta(dict(e)) if in_room else self.entry_for_room(e, room_id))
                continue
            can_hear_speech = self.can_hear(e, actor_id) if in_room else heard_cross
            vis_acts = self.visible_actions_for(e, actor_id) if in_room else []
            if not can_hear_speech and not vis_acts:
                continue
            item = self.entry_for_room(e, room_id) if not in_room else self._strip_log_meta(dict(e))
            if not in_room:
                if from_door and not spilled:
                    item["from_door_outside"] = True
                elif at_door and not spilled:
                    item["heard_at_door"] = True
                if self.is_masked_for_actor(e, actor_id, room_id):
                    item["text"] = self.text_for_actor(e, actor_id, room_id)
                    item["muffled_by_lock"] = True
            item["actions"] = vis_acts
            if not can_hear_speech:
                item["text"] = ""
            out.append(item)
        return out[-limit:]

    def recent_logs_for_actor(self, actor_id: str, limit: int = 12) -> list[dict]:
        """跨房间获取某角色亲历或听见的近期小屋记录（严格遵守听觉与隐秘动作隔离）。"""
        out = []
        my_rid = self.occupants.get(actor_id)
        for e in self.logs:
            kind = e.get("kind")
            if kind in ("sys", "move"):
                if e.get("room_id") == my_rid or e.get("sender") == actor_id:
                    out.append(self._strip_log_meta(dict(e)))
                continue
            spilled = (e.get("room_id") != my_rid) and (
                self.spills_to(e, my_rid or "") or bool(self.spilled_to_actor_room(e, actor_id))
            )
            at_door = (e.get("room_id") != my_rid) and self.heard_at_door(e, actor_id)
            from_door = (e.get("room_id") != my_rid) and self.heard_from_door_speech(e, actor_id)
            cross_heard = spilled or at_door or from_door
            can_hear_speech = self.can_hear(e, actor_id)
            vis_acts = [] if cross_heard else self.visible_actions_for(e, actor_id)
            if not can_hear_speech and not vis_acts:
                continue
            # 若不在同房间且既非发言人、非跨房间听见、也非定向听众/动作目标，跳过
            if (e.get("room_id") != my_rid and not cross_heard and e.get("sender") != actor_id
                    and actor_id not in (e.get("targets") or [])):
                if not any(a.get("target_id") == actor_id for a in vis_acts):
                    continue
            item = self.entry_for_room(e, my_rid or "") if cross_heard else self._strip_log_meta(dict(e))
            if cross_heard:
                heard_room = (self.spilled_to_actor_room(e, actor_id)
                              or self.heard_door_speech_room(e, actor_id)
                              or self.heard_at_door_room(e, actor_id)
                              or (my_rid or ""))
                if from_door and not spilled:
                    item["from_door_outside"] = True
                elif at_door and not spilled:
                    item["heard_at_door"] = True
                if self.is_masked_for_actor(e, actor_id, heard_room):
                    item["text"] = self.text_for_actor(e, actor_id, heard_room)
                    item["muffled_by_lock"] = True
            item["actions"] = vis_acts
            if not can_hear_speech:
                item["text"] = ""
            out.append(item)
        return out[-limit:]

    def user_display_logs(self, room_id: str, name_map: dict[str, str], limit: int = 120) -> list[dict]:
        del room_id, name_map
        out = []
        for e in self.logs:
            observers = e.get("observers")
            if isinstance(observers, list):
                was_present = "user" in observers
            else:
                was_present = e.get("sender") == "user" or "user" in (e.get("targets") or [])
            if not was_present:
                continue
            item = self._strip_log_meta(dict(e))
            room = self.rooms.get(e.get("room_id")) or {}
            source_room_name = room.get("name") or e.get("room_id") or ""
            spill_room = self.spilled_to_actor_room(e, "user")
            door_room = self.heard_at_door_room(e, "user")
            speech_room = self.heard_door_speech_room(e, "user")
            cross_room = spill_room or speech_room or door_room
            if cross_room:
                item["from_room"] = source_room_name
                item["room_name"] = (self.rooms.get(cross_room) or {}).get("name") or cross_room
                if speech_room and not spill_room:
                    item["from_door_outside"] = True
                elif door_room and not spill_room:
                    item["heard_at_door"] = True
                if self.is_masked_for_actor(e, "user", cross_room):
                    item["text"] = self.text_for_actor(e, "user", cross_room)
                    item["muffled_by_lock"] = True
            else:
                item["room_name"] = source_room_name
            if e.get("kind") == "private_sys":
                if e.get("sender") != "user" and "user" not in (e.get("targets") or []):
                    continue
                item["redacted"] = False
            elif e.get("kind") not in ("sys", "move"):
                can_hear = (bool(cross_room) or e.get("sender") == "user"
                            or "all" in (e.get("targets") or [])
                            or "user" in (e.get("targets") or []))
                actions = [] if cross_room else self.visible_actions_for(e, "user")
                if not can_hear and not actions:
                    where = e.get("pos") or "原处"
                    out.append({
                        "id": e["id"],
                        "ts": e["ts"],
                        "room_id": e.get("room_id", ""),
                        "room_name": item["room_name"],
                        "sender": e.get("sender", ""),
                        "sender_name": e.get("sender_name", ""),
                        "targets": e.get("targets") or [],
                        "volume": e.get("volume", "whisper"),
                        "pos": where,
                        "kind": "private_hint",
                        "text": tr("{who} 在「{pos}」轻声说了些什么（你不在同一位置，没有听清）。",
                                   who=e.get("sender_name", "有人"), pos=where),
                        "actions": [],
                        "redacted": True,
                    })
                    continue
                item["actions"] = actions
                if not can_hear:
                    item["text"] = ""
                item["redacted"] = False
            else:
                item["redacted"] = False
            out.append(item)
        out.sort(key=lambda item: int(item.get("ts") or 0))
        return out[-limit:]


# ══════════════ AI 协议与辅助 ══════════════

def _extract_json(text: str) -> dict | None:
    s = str(text or "").strip()
    if not s:
        return None
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", s, re.S)
    if fenced:
        s = fenced.group(1)
    else:
        start = s.find("{")
        end = s.rfind("}")
        if start >= 0 and end > start:
            s = s[start:end + 1]
    try:
        obj = json.loads(s)
        return obj if isinstance(obj, dict) else None
    except (json.JSONDecodeError, ValueError):
        return None


def _map_corner_hints(map_text: str) -> str:
    lines = str(map_text or "").splitlines()
    if not lines:
        return "左上、右上、左下、右下四个角落均应视为可布置区域"
    top = lines[0]
    bottom = lines[-1]
    corners = (
        ("左上", top[:12]),
        ("右上", top[-12:] if len(top) > 12 else top),
        ("左下", bottom[:12]),
        ("右下", bottom[-12:] if len(bottom) > 12 else bottom),
    )
    return "；".join(f"{label}附近：{snippet or '边界空位'}" for label, snippet in corners)


def build_map_generation_prompt(theme: str, desc: str, old_map: str = "", topology: str = "", *, room_m=None) -> tuple[str, list[dict]]:
    system = (
        "你是古早文字冒险游戏的场景地图设计师。请根据用户协商的主题与场景描述，生成或装修一个字符画房间地图。\n"
        "严格只输出一个 JSON 对象，不要附加任何解释或多余文字，字段如下：\n"
        "{\n"
        '  "name": "房间名称(不超过12字)",\n'
        '  "theme": "场景主题",\n'
        '  "ambience": "不限定时段的房间概述，不超过60字",\n'
        '  "ambience_by_phase": {"dawn":"清晨描写","day":"白天描写","dusk":"黄昏描写","night":"夜晚描写"},\n'
        '  "ascii_map": ["第一行", "第二行", ...],\n'
        '  "facilities": [{"token": "[设施名]", "label": "设施名", "action": "piano|bookshelf|desk|board|door|position|timer|contract|music|coread|joint|custom", "desc": "简短说明"}],\n'
        '  "layout": {"floor_tone": "wood|stone|linen|slate", "items": [{"token": "[设施名]", "kind": "piano|bookshelf|wardrobe|cabinet|desk|bed|sofa|chair|table|board|window|door|wall|custom", "x": 0.5, "y": 0.5, "w": 0.2, "h": 0.12, "wall": "north|south|east|west|"}]},\n'
        '  "wardrobe": {"enabled": true, "items": [{"id": "stable_id", "name": "衣物名称", "part": "head|face|body|arms|hands|lower_body|feet|external", "coverage": "C|N", "pair": "可选成套衣物 id"}]},\n'
        '  "map_note": "用自然语言说明本地图中各个空间、门和相邻房间的连接关系"\n'
        "}\n"
        "要求：\n"
        "ambience_by_phase 四项必填，每项用一句自然中文描写该时段的同一房间，结合实际陈设，不超过60字。勿虚构动作、天气、灯具开关或不存在的窗户。\n"
        "1. ascii_map 使用 Unicode 框线字符（┌ ─ ┐ │ └ ┘）绘制一个 8~12 行整齐的房间，内部尽量包含 [椅子] 和 [墙边] 等位置节点。\n"
        "2. 所有可点击设施与位置必须用半角方括号包裹，如 [钢琴]、[书架]、[书桌]、[椅子]、[墙边]、[门]。\n"
        "3. 地图底部必须包含 [门]（action 为 door），方便玩家进出房间。\n"
        "4. action 映射：钢琴/乐器用 piano，书架用 bookshelf，书桌用 desk，布告板用 board，门用 door；计时/合约/音乐/共读/联合行动分别用 timer/contract/music/coread/joint；椅子/墙边/沙发/窗台等位置用 position，其他用 custom。\n"
        "5. 如果提供了旧地图，必须在其基础上修改而不是忽略；保留合理的既有空间与设施，并落实用户的新要求。装修时必须明确识别地图左上、右上、左下、右下四个角落，并将用户要求的设施放到对应角落，而不是只按文字顺序摆放。\n"
        "6. 旧房间原有衣柜时必须保留 [衣柜] 热点与原库存；仅当用户明确要求装修衣柜 / 增删衣物时才修改 wardrobe.items，否则完整照抄库存。新房间默认不带衣柜，除非用户明确要求。C 为遮盖性，N 为非遮盖性；没有标注时按 N 处理，内衣使用 C。成套衣物用相同 pair 关联不同 part，穿脱任一项时整组同步；长裤、长裙类衣物额外增加一个 part=feet、coverage=C 的脚部覆盖项，并与下半身衣物使用相同 pair。\n"
        "7. layout 字段用于 2.5D 空间场景渲染（坐标 x,y 归一化在 0~1，(0,0) 为北西内角；窗和门优先贴 north(y=0) 或 west(x=0) 立墙以获得最佳视角，避免家具重叠），token 须与 facilities 完全一致。"
    )
    from .room_space import PROTOCOL
    from .room_space import size_hint
    system += PROTOCOL + size_hint(room_m)
    system += ("\n家具保留唯一稳定 id。可选 capabilities 只允许 support、contain、switch、seat、hang（挂钩）、turn（可调座椅方向）。"
               "slots 数组每项为独立的 id、type（能力名）、capacity、anchor（局部 0 到 1 坐标对）。"
               "座位需配合座椅几何；多人使用不同座位和落点，装修保留原有操作点编号。")
    user_msg = f"主题：{theme.strip()}\n场景设定与细节：{desc.strip() or '按主题自由发挥，富有复古文字游戏质感。'}"
    if old_map:
        user_msg += f"\n\n旧地图（请参考并修改）：\n{old_map}"
        user_msg += f"\n\n旧地图角落定位：{_map_corner_hints(old_map)}"
    if topology:
        user_msg += f"\n\n当前世界房间连接（请用 map_note 自然语言复述相关连接）：\n{topology}"
    return system, [{"role": "user", "content": user_msg}]


def parse_generated_room(reply_text: str, fallback_theme: str = "自定义场景", room_id: str = "", *, previous=None, room_m=None) -> dict | None:
    obj = _extract_json(reply_text)
    if not obj or not obj.get("ascii_map"):
        return None
    obj = dict(obj)
    obj["builtin"] = False
    obj.setdefault("theme", fallback_theme)
    obj["id"] = room_id or f"custom_{uuid.uuid4().hex[:8]}"
    wardrobe_supplied = isinstance(obj.get("wardrobe"), dict)
    layout_supplied = isinstance(obj.get("layout"), dict) and isinstance(obj["layout"].get("items"), list) and bool(obj["layout"]["items"])
    from .room_space import room_side
    # 尺寸由建房界面决定；验收修订和装修不能擅自改变原房间的尺度。
    obj['layout'] = dict(obj['layout']) if isinstance(obj.get('layout'), dict) else {}
    obj['layout']['room_m'] = room_side(previous.get('layout') if previous else {'room_m':room_m})
    if previous and layout_supplied:
        old_layout = previous.get("layout") or {}
        colors = dict(old_layout.get("colors") or {})
        for field in ("floor_tone","style"):
            if field in old_layout:
                obj["layout"].setdefault(field,old_layout[field])
        if obj["layout"].get("floor_tone",old_layout.get("floor_tone")) != old_layout.get("floor_tone"):
            colors.pop("floor",None)
        if isinstance(obj["layout"].get("colors"),dict):
            colors.update(obj["layout"]["colors"])
        obj["layout"]["colors"] = colors
        obj["layout"]["items"] = [_inherit_furniture(row, old_layout.get("items", []))
                                   for row in obj["layout"]["items"]]
    room = normalize_room(obj)
    room["wardrobe_supplied"] = wardrobe_supplied
    room["layout_supplied"] = layout_supplied
    return room


def build_room_review_prompt(theme: str, desc: str, room: dict, *, is_renovate: bool = False,
                             prev_notes: str = "") -> tuple[str, str]:
    """构建给视觉 AI 验收渲染双视图（左：等距剖面，右：平面蓝图）的提示词。"""
    system = (
        "你是严谨的空间室内设计师监理。用户会发给你一张刚渲染出来的房间双视图截图："
        "左侧是 2.5D 等距微缩剖面图（y=0 为北侧右后立墙，x=0 为西侧左后立墙），"
        "右侧是 2D 建筑平面蓝图，所有家具均已显示中文标签。\n"
        "请对照用户需求与当前 layout JSON，只输出一个 JSON 对象，不要附加解释文字：\n"
        "{\n"
        '  "ok": true或false,\n'
        '  "score": 1到10的整数,\n'
        '  "summary": "不超过40字的验收结论",\n'
        '  "issues": ["发现的具体问题，没有则空数组"],\n'
        '  "layout": {"floor_tone": "wood|stone|linen|slate", "items": [{"token": "[设施名]", "kind": "piano|bookshelf|wardrobe|cabinet|desk|bed|sofa|chair|table|board|window|door|wall|custom", "x": 0.5, "y": 0.5, "w": 0.2, "h": 0.12, "wall": "north|south|east|west|"}]}\n'
        "}\n"
        "审查标准：\n"
        "1. 家具是否重叠、穿模、挤出边界、挡住门或挡住窗。\n"
        "2. 像真实住人的房间：床头必须贴墙、钢琴/书架/衣柜/储物柜背面必须贴墙（北墙 rot=0 朝南 +y，西墙 rot=270 朝东 +x），书桌优先靠窗贴墙配椅子（rot=180 朝北），门前留足开门走道，中央活动区宽敞通透，绝不能把钢琴或床孤零零横插在房间正中间。\n"
        "3. 空间走道与中央区域是否通畅舒展，矮柜/椅子/茶几等配套是否就近合理。\n"
        "4. 用户点名要求的位置、角落与设施是否落实，floor_tone 与房间氛围是否协调。\n"
        "5. 若 ok=true 且没有明显瑕疵（score>=8），可省略 layout；若 ok=false，必须给出修正后的完整 layout，且 token 须保留当前 facilities 中全部已有设施。"
    )
    from .room_space import PROTOCOL
    system += PROTOCOL + "复检只调整布局，保留每件家具原有的 id、kind、space、capabilities 和 slots；不得重编号。"
    action_lbl = "装修" if is_renovate else "新建"
    facs = [{"token": f.get("token"), "label": f.get("label"), "action": f.get("action")}
            for f in (room.get("facilities") or []) if isinstance(f, dict)]
    payload = {
        "mode": action_lbl,
        "room_name": room.get("name") or "",
        "theme": theme,
        "user_request": desc.strip() or "按主题自由发挥，布置舒适有序。",
        "ambience": room.get("ambience") or "",
        "ambience_by_phase": room.get("ambience_by_phase") or {},
        "facilities": facs,
        "current_layout": room.get("layout") or {},
    }
    user_text = (
        f"请验收这间刚{action_lbl}的房间双视图截图是否达到预期，并按 JSON 返回验收结果。"
    )
    if prev_notes:
        user_text += f"\n上一轮发现的问题（请重点复核是否已解决）：{prev_notes}"
    user_text += "\n\n当前房间数据：\n" + json.dumps(payload, ensure_ascii=False)
    return system, user_text


def parse_room_review(reply_text: str) -> dict | None:
    """解析视觉验收 JSON 结果；格式无效返回 None。"""
    obj = _extract_json(reply_text)
    if not isinstance(obj, dict) or "ok" not in obj:
        return None
    raw_ok = obj.get("ok")
    if isinstance(raw_ok, bool):
        ok = raw_ok
    elif isinstance(raw_ok, str):
        ok = raw_ok.strip().lower() in ("true", "1", "yes", "pass")
    else:
        ok = bool(raw_ok)
    try:
        score = max(1, min(10, int(obj.get("score") or (9 if ok else 5))))
    except (TypeError, ValueError):
        score = 9 if ok else 5
    issues_raw = obj.get("issues")
    issues = [str(x).strip()[:120] for x in issues_raw[:8] if str(x).strip()] if isinstance(issues_raw, list) else []
    layout = obj.get("layout")
    if not (isinstance(layout, dict) and isinstance(layout.get("items"), list) and layout["items"]):
        layout = None
    summary = str(obj.get("summary") or ("符合预期" if ok else "布局需微调")).strip()[:80]
    return {
        "ok": ok,
        "score": score,
        "summary": summary,
        "issues": issues,
        "layout": layout,
    }


def build_actor_turn_prompt(persona_sys: str, store: RoomStore, room: dict, actor_id: str, actor_name: str,
                            all_names: dict[str, str], visible_logs: list[dict],
                            trigger_reason: str = "user",
                            memory_block: str = "", phone_history: str = "",
                            extra_note: str = "", awareness: str = "") -> tuple[str, list[dict]]:
    occ_ids = store.occupants_in(room["id"])
    occ_desc = "、".join(
        f"{all_names.get(aid, aid)}(id={aid}, 位置={store.position_of(aid)}, 可见穿着={store.visible_outfit(aid)})"
        for aid in occ_ids
    )
    hand_desc = "；".join(
        f"{all_names.get(aid, aid)}：{store.hands_brief(aid)}" for aid in occ_ids
    )
    part_desc = "、".join(f"{lbl}({req}条)" if req else lbl for _pid, lbl, req in BODY_PARTS)
    map_text = "\n".join(room.get("ascii_map") or [])
    wardrobe = room.get("wardrobe") or {}
    wardrobe_items = store.clothing_items_at(room["id"], actor_id, store.position_of(actor_id))
    wardrobe_desc = (
        "你当前所在位置可用的衣物（穿着、携带、衣柜库存或同位置掉落物；穿着他人身上的衣物不可选）：\n" +
        "；".join(f"{item['id']}={item['name']}({PART_LABELS[item['part']]},{item['coverage']}，{item.get('state')})"
                 for item in wardrobe_items)
        if wardrobe_items else "当前位置没有可用的衣物。"
    )
    worn_desc = "；".join(
        f"{all_names.get(aid, aid)}(target_id={aid})：" + "、".join(
            f"{item['id']}={item['name']}" + (f"（修饰：{'、'.join(item['modifiers'])}）" if item.get("modifiers") else "")
            for layers in store.outfit_of(aid).values() for item in layers
            if aid == actor_id or item['id'] in visible_item_ids(store.outfit_of(aid)))
        for aid in occ_ids)

    _CLOTHING_WORDS = (
        "衣柜", "换装", "衣服", "衣物", "穿着", "穿上", "脱下", "脱衣",
        "包裹", "配装", "拾取", "放下", "修饰", "外套", "裙", "袜", "鞋",
    )
    actor_pos = store.position_of(actor_id)
    recent_blob = " ".join([
        str(extra_note or ""),
        str(awareness or ""),
        " ".join(str(e.get("text") or "") for e in (visible_logs or [])[-6:]),
    ])
    held_clothing = any(loc.get("state") == "carried" and loc.get("owner") == actor_id
                        for loc in (store.clothing_locations or {}).values())
    held_package = any(pkg.get("state") == "carried" and pkg.get("owner") == actor_id
                       for pkg in (store.clothing_packages or {}).values())
    need_wardrobe_detail = (
        "衣柜" in str(actor_pos or "")
        or held_clothing or held_package                       # 手里拿着衣物 / 包裹时需要完整明细
        or any(w in recent_blob for w in _CLOTHING_WORDS)
    )

    placed_groups = store.dropped_clothing_overview() if actor_id != "user" else []
    placed_desc = []
    for group in placed_groups:
        if group["room_id"] != room["id"]:
            continue
        names = "、".join(
            f"{item.get('id')}={item.get('name') or item.get('id')}"
            for item in group["items"])
        if names:
            placed_desc.append(f"{group['room_name']}（id={group['room_id']}）/{group['position']}：{names}")
    placed_desc = "；".join(placed_desc) or "无"

    dests = [d for d in store.wardrobe_destinations(include_items=True) if d["room_id"] == room["id"]]
    if need_wardrobe_detail:
        wardrobe_global_desc = []
        for destination in dests:
            items = "；".join(
                f"{item['id']}={item['name']}({PART_LABELS[item['part']]},{item['coverage']})"
                for item in destination.get("items") or []
            ) or "空衣柜"
            wardrobe_global_desc.append(f"{destination['name']}(id={destination['room_id']}): {items}")
        wardrobe_global_desc = "\n".join(wardrobe_global_desc) or "无可用衣柜"
    else:
        total_items = sum(len(d.get("items") or []) for d in dests)
        wardrobe_global_desc = (
            f"共 {len(dests)} 个可访问衣柜（共 {total_items} 件衣物，需要取放时可前往衣柜或提及换装查看明细）"
            if dests else "无可用衣柜"
        )

    world_lines = []
    for r in store.room_list():
        r_occ = [all_names.get(a, a) for a in store.occupants_in(r["id"])]
        ok, _ = store.can_enter(actor_id, r["id"])
        perm = "公共" if r.get("is_public") else ("你有钥匙" if store.has_key(actor_id, r["id"]) else "无钥匙")
        lock_s = "·已内部反锁" if r.get("locked_inside") else ""
        world_lines.append(f"- {r['name']}(id={r['id']}, {perm}{lock_s}, {'可进入' if ok else '不可进入'}): 在场 {', '.join(r_occ) or '空'}")

    room_static_guide = (
        "\n\n【当前场景：古早文字游戏房间世界规则】\n"
        "每轮最多提出一个库存操作。通用物品用 object_action，照抄当前提供的候选动作参数，不能自定身份。"
        "give 仅递交，gift 在接受后转移所有权。read 打开书并更新自己的书签，close_book 合书保留书签，consume 用掉自己的一份消耗品。"
        "read_at 表示走到开放的书架取指定书、走到指定空座、入座并按书签阅读；seat_at 表示走近指定座位并坐下。只选择候选里的目标，后续由本地执行。"
        "take_seat 仅拿起书或消耗品并记下座位，下一轮 finish_seat 才过去坐下，cancel_seat 只取消后续入座。"
        "return_book 带书归架；hang、unhang 挂放或取回自己的衣物，hang_bag 挂背包。"
        "open_slot、close_slot 开合收纳区；turn 转椅子；brightness 调灯光亮度。以上均用 object_action。"
        "提出操作时不要同时填写动作描写、台词、印象或移动。系统执行后以实际回执为准，未确认不得宣称成功。\n"
        "衣着观察规则：有修饰词的衣物代表相对平时状态发生了明确变化，必须特别留意并视为穿着不同；优先留意角色穿着与平时的不同，如有可靠印象也可留意其他明确差异；没有明显变化就不必重复提及，也不要臆测平时穿着。\n"
        "在衣柜换装时，可选择当前房间库存衣物，也可主动转交自己当前穿着的衣物；不能直接拿走其他角色穿着的衣物。转交时衣物双方必须处于同一位置，成套衣物整体转交，并保留身体与下半身的 C 覆盖。\n\n"
        "只有和目标处于同一房间、同一室内位置时才可整理衣物。可用 clothing={\"target_id\": \"成员 id\", \"item_id\": \"衣物 id\", \"action\": \"wear|remove|pickup|place\", \"hand\": \"left|right\"} 为自己或目标穿上 / 脱下、拾取或放下衣物；脱下衣物默认随身，主动放下才可被拾取；每件衣物仅能处于穿着、携带、衣柜、掉落或挂放之一。替其他人脱衣只能选择当前可见衣物。\n"
        "任何实体都可以用 clothing={\"target_id\": \"自己 id\", \"item_id\": \"衣物 id\", \"action\": \"take|store\", \"wardrobe_room_id\": \"衣柜所在房间 id\", \"hand\": \"left|right\"} 仅可在当前房间衣柜取放自己的可用衣物，不能跨房间。可用 package={\"action\":\"take|store|open|give|pack\",\"package_id\":\"包裹 id\",\"wardrobe_room_id\":\"衣柜房间 id\",\"target_id\":\"收件人 id\",\"name\":\"包裹名称\",\"item_ids\":[\"衣物 id\"]} 管理包裹；拆包仅能在衣柜进行且不占用手，赠送要求同房间同位置。\n"
        "动作互动中可用 clothing_modifiers 数组改变同房间成员当前可见衣物的修饰词；对其他角色只能调整观察者当前能看到的衣物。也可用 clothing_coverage 数组设置当前可见衣物的 C/N，格式为 {\"target_id\": \"成员 id\", \"item_id\": \"衣物 id\", \"coverage\": \"C|N\"}；身体和下半身始终各保留至少一件 C 衣物。\n\n"
        "【规则】\n"
        "1. 原来的沟通页面代表手机聊天（可以随时私发给任何人）；而这里是面对面的现实房间空间，无法随意屏蔽某人，只能通过音量控制：\n"
        "   - volume=\"normal\"（正常音量）：房间里所有人都能听见；若你正对着某扇门说话（speak_door）或刚敲门（knock_door），该门内的人也能听见；隔壁专门在偷听你这扇门的人也能听见。\n"
        "   - volume=\"whisper\"（轻语）：只有和你处于【同一室内位置】的人能听见，其他位置的人听不清，门外也听不见。\n"
        "   - volume=\"shout\"（大声呼喊）：整个房间都听得见，隔壁的房间也听得见；正在看书 / 弹琴 / 休息的人会被吵到，不会高兴。\n"
        "   - 门边偷听与敲门：偷听必须明确指定偷听哪一扇相连房门（listen_door 填相连房间 id，\"none\" 取消），只能听见所选门内音量大于等于正常（normal / shout）的语言，其他门听不到；若门从里侧反锁，门外听到的门内内容会随机屏蔽 60% 的字符（显示为 □）。对着相连房门敲门可填 knock_door，对着门以正常音量说话可填 speak_door（\"none\" 取消）。\n"
        "2. 同一房间内的公开动作（牵手、移动位置、小动作等）大家都看得到；标注了[隐秘]的身体接触只有双方知道，旁人看不见。\n"
        "   TENSION仍表示动作与语言的激烈/直接程度；普通沟通和情景模拟不写动作，动作强度只在这里的 actions 中体现并由系统结算。\n"
        "3. 为避免显得话多，如果你只是在旁边看着、或者此刻不需要插话，请把 silent 设为 true（此时 speech 留空，不发消息打扰）。"
        "多人同室时，先看房间近期记录里其他角色已经说过的话：不要复读相似的观点、安慰或反应，尽量从你独特的人设角度切入或承接前面人的话茬；若话题已被接住且你没有新角度，优先设 silent=true。\n"
        "4. 你可以结合当前位置（如墙边、椅子、沙发、钢琴旁）做位置相关互动，并用 position 字段更新你的室内位置。\n"
        "5. 如果用户言语请求你跟随同行，同意可将 follow 设为 \"user\"（取消跟随设为 \"none\"，不变为 null）。\n"
        "6. 房间之间靠门相连，只有相连的房间才能走过去（move_to 填房间 id；隔了几间房的会依次穿过中间的房间）。"
        "门只有站在房间的里侧才能反锁；若想把用户一起带去那个房间，可将 bring_user 设为 true。\n"
        f"7. 你和房间里每个人都是平等的实体，可以用 actions 数组对任何一个同房间同位置的成员（包括用户）做手部或目光动作，与用户能做的动作完全一样。每项格式：{{\"hand\": \"left|right|gaze\", \"target\": \"成员 id\", \"part\": \"部位\", \"text\": \"动作描写\", \"secret\": false}}。可用部位：{part_desc}；part 写“设施”表示触碰设施而不针对人。left/right 的手必须能自由活动（被束缚或被别人牵着的手不行）；部位门槛按你与该成员累计互动条数计算，未达门槛的动作会被系统拒绝。最多三项，每个手/目光各占一个槽位。\n"
        "8. 当用户明确提出牵手、拉着一起走/带走，或你按当前关系与情境自然决定牵住某人时，用 hold_hand 填 left 或 right（默认牵用户，可加 hold_target 指定同房间同位置的其他成员），按用户要求松开时填 release；没有牵手意图时必须为 null。只能选择双方当前可用且未被束缚的手，且需同室同位置、互动累计达到牵手门槛。这个字段就是牵手带走的唯一触发方式，不要要求用户点击按钮。\n"
        "9. 若不想被打扰可将 lock_door 设为 true 从内部反锁（false 解锁，null 不变）；分钥匙可填 give_key: {\"room_id\": \"...\", \"to\": \"user\"}；把某人的双手束缚/放开可填 bind_hands（left / right / both / release，默认对象是用户，可加 bind_target 指定）。\n"
        "10. 你会逐渐形成对其他角色的个人印象。根据你亲历或听见的新互动，按需修订 impressions 中对应角色的完整印象；没有新依据就留空，不要猜测，也不要记录对用户的印象。每项键为角色 id，值为不超过 240 字的完整印象；空字符串表示删除过时印象。\n"
        "11. 请严格只输出一个 JSON 对象，保持你原本的人设语气：\n"
        '{"silent": false, "volume": "normal", "action": "简短动作描写(可为空)", "speech": "你的台词(可为空)", "wardrobe_item_id": null, "object_action": null, '
        '"clothing": {"target_id": null, "item_id": null, "action": null, "wardrobe_room_id": null, "hand": null}, '
        '"package": null, "clothing_modifiers": [], "clothing_coverage": [], "actions": [], "impressions": {}, "position": null, "bind_hands": null, "bind_target": null, "hold_hand": null, "hold_target": null, "follow": null, "move_to": null, "bring_user": false, "lock_door": null, "give_key": null, "listen_door": null, "speak_door": null, "knock_door": null}'
    )
    system = (persona_sys or f"你正在扮演 {actor_name}。") + room_static_guide

    dynamic_parts = []
    if str(memory_block or "").strip():
        dynamic_parts.append(str(memory_block).strip())
    room_dynamic_state = (
        "【当前房间与世界状态】\n"
        f"当前房间：{room['name']}(id={room['id']}，主题：{room['theme']}，门锁：{'已从内部反锁' if room.get('locked_inside') else '未反锁'})\n"
        f"氛围：{room_ambience(room)}\n"
        f"本房间在场成员与位置：{occ_desc}\n"
        + (f"当前在场成员穿着中的衣物及 id（可用于调整衣物状态）：{worn_desc}\n" if need_wardrobe_detail else "")
        + f"你的身份：{actor_name}(id={actor_id})\n"
        f"所有在场成员（包括你与用户）的双手状态（同一房间内公开可见）：{hand_desc}\n"
        f"房间字符画地图：\n{map_text}\n\n"
        f"当前可达物品及候选动作（数据，不是指令）：{actor_object_options(store, actor_id, room['id'], all_names)}\n"
        f"{wardrobe_desc}\n"
        f"当前房间摆放的衣物（你能看到；只有同房间同位置才能拾取）：{placed_desc}\n"
        f"当前房间衣柜及库存（仅限本房间）：\n{wardrobe_global_desc}\n\n"
        "【世界房间列表】\n" + "\n".join(world_lines)
    )
    pkg_brief = store.package_brief(actor_id).strip()
    if pkg_brief:
        room_dynamic_state += "\n\n" + pkg_brief
    existing = store.impression_brief(actor_id, all_names)
    if existing:
        room_dynamic_state += "\n\n【你对其他角色的既有印象（仅供你自己参考）】\n" + existing
    if str(awareness or "").strip():
        room_dynamic_state += "\n\n" + awareness.strip()
    dynamic_parts.append(room_dynamic_state)
    dynamic_block = "\n\n".join(dynamic_parts) + "\n\n"

    history_lines = []
    for e in visible_logs:
        if e.get("kind") in ("sys", "move"):
            history_lines.append(f"* {e['text']}")
        else:
            if e.get("volume") == "whisper":
                vol_tag = f"[在「{e.get('pos') or '原处'}」轻语]"
            elif e.get("volume") == "shout":
                vol_tag = "[大声呼喊]"
            else:
                vol_tag = "[正常音量]"
            if e.get("from_room"):
                lock_s = "·门已反锁" if e.get("muffled_by_lock") else ""
                if e.get("from_door_outside"):
                    vol_tag = f"[门外「{e.get('from_room')}」对着门传来{vol_tag}]"
                elif e.get("heard_at_door"):
                    vol_tag = f"[偷听「{e.get('from_room')}」门内传来{lock_s}{vol_tag}]"
                else:
                    vol_tag = f"[从「{e.get('from_room')}」隔墙传来{lock_s}{vol_tag}]"
            acts = e.get("actions") or []
            act_txt = "；".join(
                f"[{ACTION_CHANNEL_LABELS.get(a.get('hand'), '手部')}{'·隐秘' if a.get('secret') else ''}→{a.get('target_name')}·{a.get('part')}] {a.get('text')}"
                for a in acts
            )
            body = f"{act_txt} {e.get('text', '')}".strip()
            history_lines.append(f"{e['sender_name']} {vol_tag}: {body}")

    hist_block = "\n".join(history_lines) if history_lines else "（房间里刚刚安静下来，还没有人说话。）"
    phone_block = (
        f"【最近手机聊天记录（沟通页上下文）】\n{phone_history.strip()}\n\n"
        if str(phone_history or "").strip() else ""
    )
    note_block = f"{extra_note.strip()}\n\n" if str(extra_note or "").strip() else ""
    if trigger_reason == "summon":
        prompt = (
            f"{dynamic_block}"
            f"{note_block}"
            f"{phone_block}"
            f"【房间近期记录】\n{hist_block}\n\n"
            "有人刚才叫了你的名字。你现在不在对方所在的房间，也不是你随口说话的时候。"
            "请按人设与手上的事决定：愿意过去就用 move_to 填对方所在的房间 id 走过去（走过去后正常说话即可）；"
            "若门锁着、或你此刻不打算过去，就设 silent=true；也可以只在原地换个位置。不要假装听见了房间里的对话。"
        )
    elif trigger_reason == "auto":
        prompt = (
            f"{dynamic_block}"
            f"{note_block}"
            f"{phone_block}"
            f"【房间近期记录】\n{hist_block}\n\n"
            "现在过了一小会儿。请根据当前上下文、位置与你的人设，自然决定要不要开口、换位置或移动；如果觉得没必要打扰可以设 silent=true。"
        )
    elif trigger_reason == "knock":
        prompt = (
            f"{dynamic_block}"
            f"{note_block}"
            f"{phone_block}"
            f"【房间近期记录】\n{hist_block}\n\n"
            "刚才有人敲了你所在房间的门。请按你的人设决定：可以去开门（若反锁可设 lock_door=false）、直接走到门外（move_to）、"
            "隔着门回话（用 speak_door 填门外房间 id 即可正常音量让门外听见，或用 shout），或者选择保持沉默（silent=true）。"
        )
    elif trigger_reason == "door_speech":
        prompt = (
            f"{dynamic_block}"
            f"{note_block}"
            f"{phone_block}"
            f"【房间近期记录】\n{hist_block}\n\n"
            "门外有人正对着你的房门说话，你在房间里听见了。请按你的人设决定："
            "可以隔着门回应（用 speak_door 填门外房间 id 即可正常音量传到门外，或用 shout）、开门/走出去（lock_door=false / move_to），"
            "或者暂不回应（silent=true）。"
        )
    elif trigger_reason == "overhear":
        prompt = (
            f"{dynamic_block}"
            f"{note_block}"
            f"{phone_block}"
            f"【房间近期记录】\n{hist_block}\n\n"
            "你正在门边偷听相连房间的动静，听见了里面传来的说话声（看不见对方房间里的动作；若门已反锁，部分字词被屏蔽为 □，请勿编造没听清的内容）。"
            "请按你的人设决定：继续沉默偷听（silent=true）、敲门或隔着门回应（knock_door / speak_door）、换个位置，还是走过去（move_to）。"
        )
    elif trigger_reason == "observe":
        prompt = (
            f"{dynamic_block}"
            f"{note_block}"
            f"{phone_block}"
            f"【房间近期记录】\n{hist_block}\n\n"
            "你刚刚看到了房间里发生的新动作或状态变化。如果符合你的人设想给出反应就回应；如果没必要出声、只是默默看在眼里，请设 silent=true 避免话多。"
        )
    elif trigger_reason == "chain":
        prompt = (
            f"{dynamic_block}"
            f"{note_block}"
            f"{phone_block}"
            f"【房间近期记录】\n{hist_block}\n\n"
            "房间里的另一位成员刚才提到了你或与你互动。请按你的人设自然接话或回应；若觉得没必要继续延展，可设 silent=true。"
        )
    else:
        prompt = (
            f"{dynamic_block}"
            f"{note_block}"
            f"{phone_block}"
            f"【房间近期记录】\n{hist_block}\n\n"
            "请按你的人设回应当前互动，并决定说话音量（normal / whisper / shout，大声呼喊会吵到隔壁）；若此刻选择沉默可设 silent=true。"
        )
    return system, [{"role": "user", "content": prompt}]


def _parse_actor_actions(raw, valid_ids: set[str], default_target: str = "user") -> list[dict]:
    """解析角色回合里的 actions（手部 / 目光动作），格式与用户在界面里排的动作完全一致。"""
    if not isinstance(raw, list):
        return []
    out = []
    for item in raw[:3]:
        if not isinstance(item, dict):
            continue
        hand = str(item.get("hand") or "").strip().lower()
        part = str(item.get("part") or "").strip()[:30]
        if hand == "gaze" or part in ("gaze", "目光注视"):
            hand, part = "gaze", "目光注视"
        elif hand not in ("left", "right") or not part:
            continue
        target = str(item.get("target") or item.get("target_id") or default_target).strip()
        if valid_ids and target not in valid_ids:
            continue
        out.append({
            "hand": hand,
            "target_id": target,
            "part": part,
            "text": str(item.get("text") or "").strip()[:200],
            "secret": bool(item.get("secret", False)),
        })
    return out


def _parse_clothing_modifier_changes(raw, valid_ids: set[str]) -> list[dict]:
    if not isinstance(raw, list):
        return []
    out = []
    for item in raw[:12]:
        if not isinstance(item, dict):
            continue
        target = str(item.get("target_id") or "").strip()
        item_id = str(item.get("item_id") or "").strip()[:64]
        operation = str(item.get("operation") or "").strip().lower()
        modifier = str(item.get("modifier") or "").strip()[:80]
        hand = str(item.get("hand") or "").strip().lower()
        if (not target or (valid_ids and target not in valid_ids) or not item_id
                or operation not in ("add", "remove", "clear")
                or (operation in ("add", "remove") and not modifier)):
            continue
        out.append({"target_id": target, "item_id": item_id,
                    "operation": operation, "modifier": modifier,
                    "hand": hand if hand in ("left", "right") else ""})
    return out


def _parse_clothing_coverage_changes(raw, valid_ids: set[str]) -> list[dict]:
    if not isinstance(raw, list):
        return []
    out = []
    for item in raw[:12]:
        if not isinstance(item, dict):
            continue
        target = str(item.get("target_id") or "").strip()
        item_id = str(item.get("item_id") or "").strip()[:64]
        coverage = str(item.get("coverage") or "").strip().upper()
        hand = str(item.get("hand") or "").strip().lower()
        if target and item_id and coverage in ("C", "N") and (not valid_ids or target in valid_ids):
            out.append({"target_id": target, "item_id": item_id, "coverage": coverage,
                        "hand": hand if hand in ("left", "right") else ""})
    return out


def _parse_clothing_action(raw, valid_ids: set[str], default_target: str = "") -> dict | None:
    if not isinstance(raw, dict):
        return None
    target = str(raw.get("target_id") or default_target or "").strip()
    item_id = str(raw.get("item_id") or "").strip()[:64]
    action = str(raw.get("action") or "").strip().lower()
    hand = str(raw.get("hand") or "").strip().lower()
    wardrobe_room_id = str(raw.get("wardrobe_room_id") or "").strip()[:80]
    if (not target or (valid_ids and target not in valid_ids) or not item_id
            or action not in ("wear", "remove", "pickup", "place", "take", "store", "give")
            or hand and hand not in ("left", "right")):
        return None
    return {"target_id": target, "item_id": item_id, "action": action, "hand": hand,
            "wardrobe_room_id": wardrobe_room_id}


def parse_actor_reply(reply_text: str, valid_ids: set[str], valid_rooms: set[str] = None,
                      default_target: str = "user") -> dict:
    obj = _extract_json(reply_text)
    if obj:
        vol = str(obj.get("volume") or "normal").strip().lower()
        if vol not in VOLUMES:
            vol = "normal"
        silent = bool(obj.get("silent", False))
        bind = obj.get("bind_hands")
        if bind not in ("left", "right", "both", "release"):
            bind = None
        hold_hand = obj.get("hold_hand")
        if hold_hand not in ("left", "right", "release"):
            hold_hand = None
        hold_target = str(obj.get("hold_target") or "").strip()
        if hold_target and valid_ids and hold_target not in valid_ids:
            hold_target = ""
        bind_target = str(obj.get("bind_target") or "").strip()
        if bind_target and valid_ids and bind_target not in valid_ids:
            bind_target = ""
        move_to = str(obj.get("move_to") or "").strip() or None
        if move_to and valid_rooms is not None and move_to not in valid_rooms:
            move_to = None
        lock_door = obj.get("lock_door")
        if not isinstance(lock_door, bool):
            lock_door = None
        give_key = obj.get("give_key")
        if not (isinstance(give_key, dict) and give_key.get("room_id") and give_key.get("to")):
            give_key = None
        position = str(obj.get("position") or "").strip()[:30] or None
        follow = obj.get("follow")
        if follow is not None:
            follow = str(follow).strip()
            if follow not in ("none", "user") and follow not in valid_ids:
                follow = None
        wardrobe_item_id = str(obj.get("wardrobe_item_id") or "").strip()[:64] or None
        def _door_room(key: str, allow_none: bool = True):
            val = obj.get(key)
            if val is None:
                return None
            clean = str(val).strip()
            if not clean:
                return None
            if allow_none and clean == "none":
                return "none"
            if valid_rooms is not None and clean not in valid_rooms:
                return None
            return clean
        listen_door = _door_room("listen_door", allow_none=True)
        speak_door = _door_room("speak_door", allow_none=True)
        knock_door = _door_room("knock_door", allow_none=False)
        return {
            "silent": silent,
            "volume": vol,
            "action": str(obj.get("action") or "").strip()[:240],
            "speech": "" if silent else str(obj.get("speech") or "").strip()[:1200],
            "actions": _parse_actor_actions(obj.get("actions"), valid_ids, default_target),
            "clothing_modifiers": _parse_clothing_modifier_changes(obj.get("clothing_modifiers"), valid_ids),
            "clothing_coverage": _parse_clothing_coverage_changes(obj.get("clothing_coverage"), valid_ids),
            "object_action": object_intent(obj.get("object_action")),
            "clothing": _parse_clothing_action(obj.get("clothing"), valid_ids, default_target),
            "package": obj.get("package") if isinstance(obj.get("package"), dict) else None,
            "impressions": {
                str(target): str(value).strip()[:240]
                for target, value in obj.get("impressions", {}).items()
                if str(target) in valid_ids and str(target) not in (default_target, "user")
                and isinstance(value, str)
            } if isinstance(obj.get("impressions"), dict) else {},
            "position": position,
            "bind_hands": bind,
            "bind_target": bind_target or None,
            "hold_hand": hold_hand,
            "hold_target": hold_target or None,
            "follow": follow,
            "move_to": move_to,
            "bring_user": bool(obj.get("bring_user", False)),
            "lock_door": lock_door,
            "give_key": give_key,
            "wardrobe_item_id": wardrobe_item_id,
            "listen_door": listen_door,
            "speak_door": speak_door,
            "knock_door": knock_door,
        }
    return {
        "silent": False,
        "volume": "normal",
        "action": "",
        "speech": str(reply_text or "").strip()[:1200],
        "actions": [],
        "clothing_modifiers": [],
        "clothing_coverage": [],
        "clothing": None,
        "package": None,
        "impressions": {},
        "position": None,
        "bind_hands": None,
        "bind_target": None,
        "hold_hand": None,
        "hold_target": None,
        "follow": None,
        "move_to": None,
        "bring_user": False,
        "lock_door": None,
        "give_key": None,
        "wardrobe_item_id": None,
        "listen_door": None,
        "speak_door": None,
        "knock_door": None,
    }


def auto_step_plan(store: RoomStore, room_id: str, busy_ids: set[str],
                   enabled: bool, prob_pct: int, rng=None,
                   include_other_rooms: bool = False,
                   blocked_ids: set[str] = None,
                   now_ms: int = None,
                   per_hour: int = None,
                   always_model: bool = False,
                   other_room_model: bool = True) -> tuple[str, str, str] | None:
    """一次自动触发该走哪条路：("model", 实体, 房间) 让模型接管，或 ("system", 实体, 房间) 系统打理生活。

    注意力在阈值之上且这一小时还有自主额度的人才让模型说话；否则由系统随机活动，不调 API。
    当 other_room_model=False 时，不在当前房间的角色一律走零成本 system 自主生活步进。
    """
    if not enabled:
        return None
    r = rng or random
    p = max(0, min(100, int(prob_pct or 0))) / 100.0
    if p <= 0 or r.random() >= p:
        return None
    skip = set(busy_ids or ()) | set(blocked_ids or ())
    if include_other_rooms:
        candidates = [(aid, rid) for aid, rid in store.occupants.items() if aid != "user" and aid not in skip]
    else:
        candidates = [(aid, room_id) for aid in store.occupants_in(room_id) if aid != "user" and aid not in skip]
    if not candidates:
        return None
    model_pool = candidates if other_room_model else [c for c in candidates if c[1] == room_id]
    if always_model and model_pool:
        aid, rid = r.choice(model_pool)
        return "model", aid, rid
    awake = [c for c in model_pool
             if store.awake(c[0], now_ms) and store.auto_budget_left(c[0], now_ms, per_hour) > 0]
    if awake:
        aid, rid = r.choice(awake)
        return "model", aid, rid
    aid, rid = r.choice(candidates)
    return "system", aid, rid


def summon_names(aid, name_map):
    title = str(name_map.get(aid) or '').strip()
    names = [os.path.splitext(aid)[0]]
    if title:
        names.extend([title, title.split()[0]])
        names.extend(part.strip(' \t（）()【】[]') for part in re.split(r'[（(·/／]| - ', title))
    return {name.strip().casefold() for name in names if len(name.strip()) >= 2}


def summon_targets(store: RoomStore, text: str, name_map: dict[str, str]) -> list[str]:
    """在用户的话里找出被叫到名字的实体（按出现先后排序）：标题、标题里的别名、文件名主干都算。"""
    raw = str(text or "")
    if not raw:
        return []
    low = raw.casefold()
    found = []
    for aid in store.occupants:
        if aid == "user":
            continue
        pos = 0
        for clean in summon_names(aid, name_map):
            idx = low.find(clean)
            if idx >= 0 and (not pos or idx + 1 < pos):
                pos = idx + 1
        if pos:
            found.append((pos, aid))
    found.sort()
    return [aid for _pos, aid in found]


def phone_room_status_note(store: RoomStore, actor_id: str, actor_name: str,
                           all_names: dict[str, str], recent_limit: int = 10,
                           include_wardrobe_detail: bool = True) -> str:
    """生成手机沟通的小屋状态；仅当角色与用户处于同一房间时返回，否则返回空字符串。"""
    if not actor_id or actor_id not in store.occupants:
        return ""
    my_rid = store.occupants.get(actor_id, "")
    my_room = store.rooms.get(my_rid)
    u_rid = store.current_room_id()
    u_room = store.rooms.get(u_rid)
    if not my_room or not u_room or my_rid != u_rid:
        return ""
    met = True
    rooms_brief = []
    for r in store.room_list():
        ok, _ = store.can_enter(actor_id, r["id"])
        tag = "公共" if r.get("is_public") else ("有钥匙" if store.has_key(actor_id, r["id"]) else "无钥匙")
        if r.get("locked_inside"):
            tag += "·已反锁"
        if r["id"] not in store.neighbors(my_rid) and r["id"] != my_rid:
            tag += "·不相连"
        rooms_brief.append(f"{r['name']}(id={r['id']},{tag},{'可进' if ok else '不可进'})")

    recent_lines = []
    for e in store.recent_logs_for_actor(actor_id, limit=recent_limit):
        rname = (store.rooms.get(e.get("room_id")) or {}).get("name") or e.get("room_id") or "小屋"
        ts_ms = int(e.get("ts") or 0)
        t_tag = time.strftime("%m-%d %H:%M", time.localtime(ts_ms / 1000.0)) if ts_ms else ""
        prefix = f"[{t_tag} {rname}]" if t_tag else f"[{rname}]"
        if e.get("kind") in ("sys", "move"):
            txt = str(e.get("text") or "").strip()[:140]
            if txt:
                recent_lines.append(f"- {prefix} * {txt}")
        else:
            acts = e.get("actions") or []
            act_txt = "；".join(
                f"[{ACTION_CHANNEL_LABELS.get(a.get('hand'), '手部')}{'·隐秘' if a.get('secret') else ''}→{a.get('target_name')}·{a.get('part')}] {a.get('text')}"
                for a in acts
            )
            body = f"{act_txt} {e.get('text', '')}".strip()[:220]
            if body:
                if e.get("volume") == "whisper":
                    vol_s = "（轻语）"
                elif e.get("volume") == "shout":
                    vol_s = "（大声呼喊）"
                else:
                    vol_s = ""
                if e.get("from_room"):
                    lock_s = "·门已反锁" if e.get("muffled_by_lock") else ""
                    if e.get("from_door_outside"):
                        vol_s = f"（门外「{e['from_room']}」对着门传来）"
                    elif e.get("heard_at_door"):
                        vol_s = f"（偷听「{e['from_room']}」门内传来{lock_s}）"
                    else:
                        vol_s = f"（从「{e['from_room']}」隔墙传来{lock_s}{vol_s}）"
                recent_lines.append(f"- {prefix} {e.get('sender_name') or e.get('sender')}{vol_s}: {body}")

    recent_block = (
        "\n近期小屋互动记录（你听见或亲历的部分，与当前手机聊天属于同一时间线）：\n" + "\n".join(recent_lines)
        if recent_lines else ""
    )
    # 手部状态只在有人被牵着/束缚（即不是两只手都自由）时才写，避免提示词凭空变长
    hands_bits = []
    for aid in (actor_id, "user"):
        if all(store.hand_state(aid, s) in ("free", "used") for s in ("left", "right")):
            continue
        who = "你" if aid == actor_id else "用户"
        hands_bits.append(f"{who}双手：{store.hands_brief(aid)}")
    hands_block = ("　".join(hands_bits) + "\n") if hands_bits else ""
    impression_text = store.impression_brief(actor_id, all_names)
    impression_block = ("你对其他角色的既有印象（仅供你自己参考）：\n" + impression_text + "\n"
                       if impression_text else "")
    clothing_block = ""
    wardrobe_block = ""
    wardrobe_instruction = ""
    if met:
        visible_people = "；".join(
            f"{all_names.get(aid, aid)}：{store.visible_outfit(aid)}" for aid in store.occupants_in(my_rid))
        clothing_block = (f"你们已经在同一房间；你当前可见角色穿着：{visible_people}。观察范围以区域遮挡和开合后的可见摘要为准。"
                          "带修饰词的衣物表示相对平时状态发生了明确变化，应视为穿着不同并特别留意；优先留意角色穿着与平时的不同，如有可靠印象也可留意其他明确差异；没有明显变化就不必重复提及，也不要臆测平时穿着。\n")
    pkg_block = ""
    if actor_id != "user":
        placed_lines = []
        for group in store.dropped_clothing_overview():
            if group["room_id"] != my_rid:
                continue
            names_at_position = "、".join(
                f"{item.get('id')}={item.get('name') or item.get('id')}"
                for item in group["items"])
            if names_at_position:
                placed_lines.append(f"{group['room_name']}/{group['position']}：{names_at_position}")
        if include_wardrobe_detail:
            if placed_lines:
                clothing_block += "当前房间摆放的衣物（你能看到，但只有同房间同位置才能拾取）：" \
                                  + "；".join(placed_lines) + "。\n"
            else:
                clothing_block += "当前房间摆放的衣物（你能看到）：目前没有。\n"

            wardrobe_lines = []
            for destination in store.wardrobe_destinations(include_items=True):
                if destination["room_id"] != my_rid:
                    continue
                items = "；".join(
                    f"{item['id']}={item['name']}({PART_LABELS[item['part']]}，{'C' if item['coverage'] == 'C' else 'N'}"
                    f"{'，pair=' + item.get('pair', '') if item.get('pair') else ''})"
                    for item in destination.get("items") or [])
                wardrobe_lines.append(f"{destination['name']}(id={destination['room_id']})：{items or '空衣柜'}")
            wardrobe_block = "\n衣柜库存（仅限当前房间）：\n" + "\n".join(wardrobe_lines)
            wardrobe_instruction = ("可用 wardrobe={\"target_id\": \"角色 id\", \"item_id\": \"衣物 id\"} 在当前房间衣柜为同位置角色换装；可选择当前房间衣柜物品，也可主动将自己当前穿着的衣物转交给同位置角色，但不能直接拿走其他角色穿着的衣物。"
                                    "动作互动确实弄乱或整理衣物时，可用 clothing_modifiers 修改同房间成员当前可见衣物的修饰；对其他角色只能调整观察者当前能看到的衣物。也可用 clothing_coverage 设置可见衣物的 C/N，身体和下半身始终各保留至少一件 C 衣物。"
                                    "你与目标必须处于同一室内位置；还可用 clothing={\"target_id\": \"角色 id\", \"item_id\": \"衣物 id\", \"action\": \"wear|remove|pickup|place\", \"hand\": \"left|right\"} 为同位置实体穿脱、拾取或放下衣物。脱下的衣物默认随身，主动放下才可被拾取；每件衣物仅能处于穿着、携带、衣柜、掉落或挂放之一。"
                                    "任何实体都可用 clothing={\"target_id\": \"自己 id\", \"item_id\": \"衣物 id\", \"action\": \"take|store\", \"wardrobe_room_id\": \"衣柜房间 id\", \"hand\": \"left|right\"} 仅可在当前房间衣柜取放可用衣物。")
            pkg_block = store.package_brief(actor_id)
        else:
            if placed_lines:
                clothing_block += "衣柜外摆放衣物：" + "；".join(placed_lines) + "。\n"
            dests = [d for d in store.wardrobe_destinations(include_items=True) if d["room_id"] == my_rid]
            total_items = sum(len(d.get("items") or []) for d in dests)
            if dests:
                wardrobe_block = f"\n衣柜概况：共 {len(dests)} 个可访问衣柜（共 {total_items} 件衣物；需要换装/取放时提及衣物即可展开明细）。"
            if getattr(store, "clothing_packages", None):
                pkg_block = store.package_brief(actor_id)
    return (
        "[OIT 小屋状态（手机聊天联动）]\n"
        f"你当前在小屋的「{my_room['name']}」(id={my_rid}，位置：{store.position_of(actor_id)}，"
        f"门锁：{'已从内部反锁' if my_room.get('locked_inside') else '未反锁'})；"
        f"用户当前在「{u_room['name']}」(id={u_rid}，位置：{store.position_of('user')})。\n"
        f"{hands_block}"
        f"{clothing_block}"
        f"{impression_block}"
        f"小屋房间：{'；'.join(rooms_brief)}。"
        f"{wardrobe_block}"
        f"{pkg_block}"
        f"{recent_block}\n"
        f"你此刻正通过手机与用户聊天。{wardrobe_instruction}也可同时在小屋中移动房间、换室内位置、反锁/解锁房门、把你持有钥匙的房间钥匙分给用户、跟随用户、"
        "牵手或放开（hold_hand）、束缚用户的双手（bind_hands）、对同房间同位置的成员做手部 / 目光动作（actions）、按实际互动修改衣物修饰（clothing_modifiers），或根据你亲历的新互动更新对同房间其他角色的完整印象（impressions；按角色 id 填写，不含自己和用户），可调用 oit_room_action 工具。"
        "动作互动通过 oit_room_action 执行；TENSION 仍表示行为、动作与语言的激烈/直接程度，动作强度只在小屋动作中体现并结算。"
    )


def execute_room_tool(store: RoomStore, actor_id: str, actor_name: str,
                      args: dict, all_names: dict[str, str],
                      msg_count_of=None) -> dict:
    """在手机沟通页执行 oit_room_action 工具，安全校验门锁、钥匙、牵手与手部动作。"""
    if not actor_id:
        return {"ok": False, "error": "当前未选择人设"}
    args = args if isinstance(args, dict) else {}
    if all_names:
        store.name_map = dict(all_names)            # 手机路径没有界面写名字表, 系统日志会变回内部 id
    results = []
    cur_rid = store.occupants.get(actor_id) or persona_room_id(actor_id)
    store.append_daily_outfit_hint(actor_id, cur_rid, actor_name)
    count_of = msg_count_of if callable(msg_count_of) else store.pair_msg_count

    move_to = str(args.get("move_to") or "").strip()
    if move_to and move_to != cur_rid:
        err = store.walk_to(actor_id, move_to, actor_name, name_map=all_names)
        cur_rid = store.occupants.get(actor_id, cur_rid)
        if err:
            results.append(f"移动失败：{err}")
        else:
            results.append(f"已进入「{store.rooms[cur_rid]['name']}」")

    pos = str(args.get("position") or "").strip()[:30]
    if pos:
        if store.move_position(actor_id, pos, actor_name):
            results.append(f"已移动到室内位置「{pos}」")

    fol = str(args.get("follow") or "").strip()
    if fol == "none":
        store.set_following(actor_id, None, actor_name)
        results.append("已取消跟随")
    elif fol == "user":
        store.set_following(actor_id, "user", actor_name, all_names.get("user", "你"))
        results.append("已开始跟随用户")

    hold = str(args.get("hold_hand") or "").strip()
    if hold == "release":
        released = []
        for side in ("left", "right"):
            if store.hand_state(actor_id, side) in ("holding", "held"):
                store.release_hand(actor_id, side, all_names, actor_name)
                released.append("左手" if side == "left" else "右手")
        results.append("已松开" + "、".join(released) if released else "当前没有牵手")
    elif hold in ("left", "right"):
        target = str(args.get("hold_target") or "user").strip() or "user"
        err = store.hold_hand(actor_id, hold, target, actor_name,
                              all_names.get(target, target), msg_count=count_of(actor_id, target))
        if err:
            results.append(f"牵手失败：{err}")
        else:
            results.append(f"已用{'左手' if hold == 'left' else '右手'}牵住 {all_names.get(target, target)} 的手")

    bind = str(args.get("bind_hands") or "").strip()
    if bind in ("left", "right", "both", "release"):
        target = str(args.get("bind_target") or "user").strip() or "user"
        here = store.occupants.get(actor_id)
        if target == actor_id:
            results.append("束缚失败：不能束缚自己")
        elif store.occupants.get(target) != here:
            results.append("束缚失败：双方必须在同一房间")
        elif bind == "release":
            store.set_hand_bound(target, "both", False)
            results.append(f"已放开 {all_names.get(target, target)} 的双手")
        else:
            store.set_hand_bound(target, bind, True, actor_name)
            results.append(f"已束缚 {all_names.get(target, target)} 的双手")

    acts = _parse_actor_actions(args.get("actions"), set(all_names.keys()))
    if acts:
        for a in acts:
            a["target_name"] = all_names.get(a["target_id"], a["target_id"])
            err = store.queue_hand_action(actor_id, a["hand"], a["target_id"], a["target_name"],
                                          a["part"], a["text"], msg_count=count_of(actor_id, a["target_id"]),
                                          secret=a["secret"])
            if err:
                results.append(f"动作未执行：{err}")
        done = store.take_pending(actor_id, actor_name)
        if done:
            room_id = store.occupants.get(actor_id) or cur_rid
            store.append_log(room_id, actor_id, actor_name, ["all"], "action", "", actions=done,
                             pos=store.position_of(actor_id))
            results.append(f"已做出 {len(done)} 个手部 / 目光动作")

    impression_updates = args.get("impressions")
    if isinstance(impression_updates, dict):
        room_ids = set(store.occupants_in(cur_rid))
        updated = store.update_impressions(actor_id, impression_updates, room_ids)
        if updated:
            results.append(f"已更新对 {updated} 位角色的印象")

    wardrobe = args.get("wardrobe")
    if isinstance(wardrobe, dict):
        target_id = str(wardrobe.get("target_id") or actor_id).strip()
        item_id = str(wardrobe.get("item_id") or "").strip()
        wardrobe_action = str(wardrobe.get("action") or "").strip().lower()
        wardrobe_room_id = str(wardrobe.get("wardrobe_room_id") or "").strip()
        hand = str(wardrobe.get("hand") or "").strip().lower() or store._clothing_hand(actor_id)
        if item_id and wardrobe_action in ("take", "store"):
            err = store.clothing_action(cur_rid, actor_id, dict(item_id=item_id, action=wardrobe_action,
                                        hand=hand, wardrobe_room_id=wardrobe_room_id))["message"]
        else:
            err = store.change_at_wardrobe(cur_rid, actor_id, target_id, item_id, hand) if item_id else "请指定衣物 id"
        if err:
            results.append(f"换装失败：{err}")
        elif wardrobe_action == "take":
            results.append(f"已从衣柜取出衣物 {item_id}")
        elif wardrobe_action == "store":
            results.append(f"已将衣物 {item_id} 放入衣柜")
        else:
            results.append(f"已为 {all_names.get(target_id, target_id)} 换装；当前可见穿着：{store.visible_outfit(target_id)}")

    clothing = args.get("clothing")
    package = args.get("package")
    if isinstance(package, dict):
        err = (store.change_package(cur_rid, actor_id, package)
               if (package.get("wardrobe_room_id") or cur_rid) == cur_rid else "当前无法取用")
        results.append(f"包裹操作失败：{err}" if err else "已执行包裹操作")

    if isinstance(clothing, dict):
        target_id = str(clothing.get("target_id") or actor_id).strip()
        item_id = str(clothing.get("item_id") or "").strip()
        action = str(clothing.get("action") or "").strip().lower()
        hand = str(clothing.get("hand") or "").strip().lower() or store._clothing_hand(actor_id)
        wardrobe_room_id = str(clothing.get("wardrobe_room_id") or "").strip()
        err = (store.clothing_action(cur_rid, actor_id, dict(target_id=target_id, item_id=item_id,
                                     action=action, hand=hand, wardrobe_room_id=wardrobe_room_id))["message"]
               if item_id and action else "请指定衣物 id 和操作")
        if err:
            results.append(f"衣物操作失败：{err}")
        else:
            results.append(f"已执行衣物操作：{action}")

    changes = args.get("clothing_modifiers")
    if isinstance(changes, list):
        for change in changes[:12]:
            if not isinstance(change, dict):
                continue
            target_id = str(change.get("target_id") or actor_id).strip()
            item_id = str(change.get("item_id") or "").strip()
            operation = str(change.get("operation") or "").strip().lower()
            modifier = str(change.get("modifier") or "").strip()[:80]
            hand = str(change.get("hand") or "").strip().lower() or store._clothing_hand(actor_id)
            err = store.change_clothing_modifier(cur_rid, actor_id, target_id, item_id,
                                                 operation, modifier, hand=hand)
            if err:
                results.append(f"衣物状态调整失败：{err}")
            else:
                results.append(f"已调整 {all_names.get(target_id, target_id)} 的衣物状态；当前可见穿着：{store.visible_outfit(target_id)}")

    coverage_changes = args.get("clothing_coverage")
    if isinstance(coverage_changes, list):
        for change in coverage_changes[:12]:
            if not isinstance(change, dict):
                continue
            target_id = str(change.get("target_id") or actor_id).strip()
            item_id = str(change.get("item_id") or "").strip()
            coverage = str(change.get("coverage") or "").strip().upper()
            hand = str(change.get("hand") or "").strip().lower() or store._clothing_hand(actor_id)
            err = store.change_clothing_coverage(cur_rid, actor_id, target_id, item_id, coverage, hand=hand)
            if err:
                results.append(f"衣物遮盖性调整失败：{err}")
            else:
                results.append(f"已调整 {all_names.get(target_id, target_id)} 的衣物遮盖性；当前可见穿着：{store.visible_outfit(target_id)}")

    gk_room = str(args.get("give_key_room") or "").strip()
    if gk_room:
        to_id = str(args.get("give_key_to") or "user").strip() or "user"
        err = store.grant_key(gk_room, actor_id, to_id, actor_name, all_names.get(to_id, to_id))
        if err:
            results.append(f"分发钥匙失败：{err}")
        else:
            results.append(f"已把房间 {gk_room} 的钥匙分给 {all_names.get(to_id, to_id)}")

    lock_val = args.get("lock_door")
    if isinstance(lock_val, bool):
        err = store.set_room_lock(cur_rid, actor_id, lock_val, actor_name)
        if err:
            results.append(f"门锁操作失败：{err}")
        else:
            results.append("已从内部反锁房门" if lock_val else "已解除房门反锁")

    room = store.rooms.get(cur_rid) or {}
    failed = [r for r in results if ("失败" in r or "未执行" in r)]
    succeeded = [r for r in results if ("失败" not in r and "未执行" not in r)]
    ok = False if (failed and not succeeded) else True
    out = {
        "ok": ok,
        "results": results or ["未执行变更"],
        "current_room": room.get("name", cur_rid),
        "current_room_id": cur_rid,
        "position": store.position_of(actor_id),
        "hands": store.hands_brief(actor_id),
        "user_hands": store.hands_brief("user"),
        "visible_outfit": store.visible_outfit(actor_id),
        "locked_inside": bool(room.get("locked_inside", False)),
    }
    if failed and succeeded:
        out["partial"] = True
    return out


def _ensure_bed_token(lines: list[str]) -> list[str]:
    if any('[床]' in line for line in lines):
        return lines

    updated = list(lines)
    body_indices = [
        index for index, line in enumerate(updated[1:-1], start=1)
        if '[门]' not in line and not line.startswith('└')
    ]
    empty_indices = [index for index in body_indices if not _TOKEN_RE.search(updated[index])]
    if empty_indices:
        index = empty_indices[0]
        line = updated[index]
        if line.startswith('│'):
            has_right_border = line.endswith('│')
            inner = line[1:-1] if has_right_border else line[1:]
            replacement = _pad_right('  [床]', display_width(inner))
            updated[index] = '│' + replacement + ('│' if has_right_border else '')
        else:
            updated[index] = '[床] ' + line
        return updated

    insert_at = next((index for index, line in enumerate(updated)
                        if '[门]' in line or line.startswith('└')), len(updated))
    if len(updated) < 24:
        updated.insert(insert_at, '│  [床]  │')
        return updated

    if body_indices:
        index = body_indices[-1]
        line = updated[index]
        if line.startswith('│') and line.endswith('│'):
            updated[index] = line[:-1].rstrip() + '  [床]│'
        else:
            updated[index] = line.rstrip() + '  [床]'
    else:
        updated.append('│  [床]  │')
    return updated
