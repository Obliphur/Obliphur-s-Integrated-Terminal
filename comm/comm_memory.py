# -*- coding: utf-8 -*-
"""记忆系统核心纯工具：模板机读块剥离、带短 ID 的实时记忆编辑、本地冷归档 JSONL 与检索、睡眠期 Dreaming 校验。

无状态纯函数模块，不依赖 UI、网络或 Comm 实例，供桌面端功能共用。
"""

from collections import Counter
from datetime import date, datetime
import json
import math
import os
import re
import time

from comm import comm_archive_index as _archive

from comm.comm_persona import MEM_MAX

LIVE_MAX_ITEMS = 20

# 运行时已由 Python/Kotlin 程序解析并按需注入状态标签的纯机读模板块；
# 从发给模型的 System Prompt 中剥离可显著减少上下文噪声，且不改变任何规则解析行为。
MACHINE_TEMPLATE_BLOCKS = (
    "shift",
    "sleep_delay",
    "condition",
    "condition:strict",
    "tension",
    "valence",
    "valence:events",
    "valence:initial",
    "scenario",
    "valence:burst",
    "consent",
    "burst:consent",
    "tension:events",
    "tension:relationship",
    "life:arcs",
    "partner:arc",
    "persona:clock",
    "persona:milestones",
    "trend",
    "callback",
    "anti_repeat",
    "typing",
)

_MACHINE_BLOCK_RE = re.compile(
    r"(?ms)^\[(?:" + "|".join(re.escape(b) for b in MACHINE_TEMPLATE_BLOCKS) + r")\][^\n]*\n.*?^\[/(?:"
    + "|".join(re.escape(b) for b in MACHINE_TEMPLATE_BLOCKS) + r")\][^\n]*\n?"
)
_MULTI_BLANK_RE = re.compile(r"\n{3,}")
_SCHED_LINE_RE = re.compile(
    r"^[ \t]*(?:[-*•][ \t]*)?(?:"
    r"(?:专注时段|初始起点|focus_activity|initial_start|start)[ \t]*[:：]"
    r"|\d+[ \t]*(?:min|mins|分钟|h|小时)[ \t]*[:：]"
    r"|[\[［][ \t]*(?:循环|loop|cycle|repeat)\b"
    r"|\d{1,2}[:：]\d{2}[ \t]*[-–—~～至到][ \t]*\d{1,2}[:：]\d{2}[ \t]*[:：]"
    r")",
    re.I,
)


def extract_schedule_template(text: str) -> str:
    """从 JSON 的 schedule 中仅提取日程模板行，不含张力/效价/概率/数据生成等机读规则。"""
    cleaned = strip_machine_template_blocks(text)
    if not cleaned:
        return ""
    lines = [ln.strip() for ln in cleaned.splitlines() if _SCHED_LINE_RE.match(ln)]
    if not lines:
        return ""
    return (
        "【你的每日日程模板】\n"
        + "\n".join(lines)
        + "\n（说明：以上「循环」时段均为你的专注/休息循环时间，全部可以用于和用户发起或接受合约/联合行动；"
        "若【系统记录】中有日程起点平移，以平移后的起点依次顺推。不要照抄模板原文，用户问起时结合实际作息自然回答。）"
    )

_LIVE_ID_RE = re.compile(r"^\[#([A-Za-z][A-Za-z0-9_-]{0,11})\]\s*(.+)$")
_TARGET_ID_RE = re.compile(r"^\[?#?([A-Za-z][A-Za-z0-9_-]{0,11})\]?$")
_ID_NUM_RE = re.compile(r"^E(\d+)$", re.I)

# 说教跟进类条目硬保护：Dreaming 离线清理不得自动移除未确认完成的说教条目
_LECTURE_PROTECT_RE = re.compile(r"(说教|改变目标|未完成|改造|习惯纠正)")

DREAM_PROMPT = (
    "你是 OIT 沟通模块的离线睡眠期记忆整理器（Dreaming）。\n"
    "给你「当前时间」「对方的人设（仅看记忆保留规则）」「现有长期记忆摘要（mem_auto）」「当前实时事件（mem_live，带 [#E*] 编号）」"
    "「近期新增对话记录」以及可选的「今日学习/专注简况」。请做一次冷静的向后反思与次日预热整合，只输出一个 JSON 对象，不要解释、不要 Markdown 代码块。\n"
    "JSON 字段：\n"
    '  {"mem_auto": "更新后的长期记忆摘要（纯文本，每条以 - 开头，不超过 40 字，最多 15 条）", '
    '"remove_live_ids": ["可安全清理的实时事件编号，如 E1；没有则空数组 []"], '
    '"today_brief": "明天大概率会用到的 3-5 条热记忆卡片（每条以 - 开头，总计不超过 160 字，用于白天省去整段冷记忆注入）", '
    '"yesterday_recap": "今天尾声对话的极简收尾摘要（不超过 140 字，供明天冷启动衔接，避免回放流水账）", '
    '"proactive_pool": [{"slot": "morning|afternoon|evening|any", "text": "符合人设口吻、结合明日钩子的自然主动开场白（不超过 120 字，最多 3 条）"}], '
    '"life_plan": [{"slot": "morning|afternoon|evening", "activity": "角色明天该时段的生活线安排（不超过 60 字，最多 3 条）"}], '
    '"study_warmup": "结合今日学习/课程/练琴记录提炼的明日 1-2 个复习薄弱点（无依据则空字符串，不超过 120 字）", '
    '"focus_guard": "结合今日专注/作息情况提炼的一句明日防分心/作息注意点（无依据则空字符串，不超过 100 字）", '
    '"teacher_notes": [{"course": "music|literature|english|oep|physics|chemistry|biology|chinese|gaokao_english 或空字符串表示通用", "message": "顺手发给家族家教的一两句简短嘱托（符合人设口吻，不超过80字）", "visibility": "shareable|confidential"}], '
    '"tomorrow_hook": "明天主动开口时可自然接续的一条待续话题或小目标（可选，无则空字符串，不超过60字）", '
    '"desk_item": {"title": "顺手留在对方书桌上的小物件/便签标题（可选，平淡之日留空 null）", "content": "物件说明或便签正文（不超过120字）", "kind": "note|letter|item"}, '
    '"observation": "对用户近期状态、作息或心境的一句话冷静观察（可选，无则空字符串，不超过60字）", '
    '"topic_cards": [{"date": "YYYY-MM-DD", "source_uids": ["本次真实消息编号，缺少时留空数组"], "tags": ["2-4个主题或情绪标签"], "topic": "今天值得记住的一句事件/话题摘要（不超过80字，平淡之日可空数组 []，最多 2 条）"}], '
    '"tomorrow_tone": "encourage|strict|gentle|normal"}\n'
    "整理原则：\n"
    "1. 核验与纠错：对照近期原始对话检查现有 mem_auto，修正写错、过期或被新对话推翻的事实；核实带 ? 的不确定条目。\n"
    "2. 跨层晋升：若 mem_live 中某条已沉淀为长期稳定的偏好、约定或身份事实，可晋升进 mem_auto，并把其编号放入 remove_live_ids。\n"
    "3. 清理过期实时事件：仅将已明确解决、已晋升、或已过期超过宽限期的回访编号放入 remove_live_ids；"
    "仍在跟进的说教改造目标（除非对话明确证实已完成改变）与未到期回访绝不要移除。\n"
    "4. 遵循人设【记忆保留】规则；绝不改写、删除或抄入任何【系统记录】。\n"
    "5. 严禁编造对话里没有出现过的事实；没有需要改动时保持原样。次日预热字段（today_brief / yesterday_recap / proactive_pool / life_plan / study_warmup / focus_guard / teacher_notes / tomorrow_hook / desk_item / observation）仅在有真实依据时填写，平淡之日可留空数组/空字符串/null；teacher_notes 最多 2 条，proactive_pool 与 life_plan 各最多 3 条。"
)


def strip_machine_template_blocks(text: str) -> str:
    """从发给模型的 System Prompt 中剥离纯机读模板块，保留 [tension]/[valence] 与日程正文。"""
    src = str(text or "")
    if not src:
        return ""
    cleaned = _MACHINE_BLOCK_RE.sub("", src)
    cleaned = _MULTI_BLANK_RE.sub("\n\n", cleaned)
    return cleaned.strip()


def parse_live_entries(mem_live: str) -> list[tuple[str, str]]:
    """解析实时记忆列表 -> [(id, body), ...]。兼容旧版无 ID 行（id 为 ""）。"""
    out: list[tuple[str, str]] = []
    for raw in str(mem_live or "").splitlines():
        s = raw.strip()
        if not s.startswith("- "):
            continue
        item = s[2:].strip()
        if not item:
            continue
        m = _LIVE_ID_RE.match(item)
        if m:
            out.append((m.group(1).upper(), m.group(2).strip()))
        else:
            out.append(("", item))
    return out


def format_live_entries(entries: list[tuple[str, str]]) -> str:
    lines = []
    for eid, body in entries:
        if eid:
            lines.append(f"- [#{eid}] {body}")
        else:
            lines.append(f"- {body}")
    return "\n".join(lines)


ROOM_MAP_MARKER = "- 【房间地图】"


def upsert_room_map_memory(mem_live: str, description: str, max_chars: int = MEM_MAX) -> str:
    """Replace the generated room-map entry while preserving other live memories."""
    rows = []
    for raw in str(mem_live or "").splitlines():
        if raw.strip().startswith(ROOM_MAP_MARKER):
            continue
        if raw.strip():
            rows.append(raw.strip())
    user_block = "\n".join(rows)
    text = str(description or "").strip().replace("\r", " ").replace("\n", " ")
    if not text:
        return user_block[:max_chars] if len(user_block) > max_chars else user_block
    map_line = f"{ROOM_MAP_MARKER}{text}"
    if not user_block:
        return map_line[:max_chars]
    budget = max_chars - len(user_block) - 1
    if budget <= len(ROOM_MAP_MARKER):
        return user_block
    return map_line[:budget] + "\n" + user_block


def _next_live_id(entries: list[tuple[str, str]]) -> str:
    used = {eid.upper() for eid, _ in entries if eid}
    max_n = 0
    for eid in used:
        m = _ID_NUM_RE.match(eid)
        if m:
            max_n = max(max_n, int(m.group(1)))
    cand = max_n + 1
    while f"E{cand}" in used:
        cand += 1
    return f"E{cand}"


def _find_live_index(entries: list[tuple[str, str]], target: str) -> int:
    """支持按短 ID（E1 / #E1 / [#E1]）、完整行（[#E1] 正文）或纯正文匹配。"""
    t = str(target or "").strip()
    if not t:
        return -1
    if t.startswith("- "):
        t = t[2:].strip()
    m_id = _TARGET_ID_RE.match(t)
    if m_id:
        want = m_id.group(1).upper()
        for idx, (eid, _body) in enumerate(entries):
            if eid.upper() == want:
                return idx
    m_full = _LIVE_ID_RE.match(t)
    if m_full:
        want_id = m_full.group(1).upper()
        want_body = m_full.group(2).strip()
        for idx, (eid, body) in enumerate(entries):
            if eid.upper() == want_id or body == want_body:
                return idx
    for idx, (eid, body) in enumerate(entries):
        full = f"[#{eid}] {body}" if eid else body
        if t == body or t == full:
            return idx
    return -1


def apply_live_edit(
    mem_live: str,
    action: str,
    target: str,
    text: str,
    *,
    max_items: int = LIVE_MAX_ITEMS,
    max_chars: int = MEM_MAX,
) -> tuple[bool, str, list[str], str]:
    """执行实时记忆 add/correct/remove；返回 (ok, new_mem_live, display_entries, error_msg)。"""
    map_rows = []
    user_rows = []
    for raw in str(mem_live or "").splitlines():
        s = raw.strip()
        if not s:
            continue
        if s.startswith(ROOM_MAP_MARKER):
            map_rows.append(s)
        else:
            user_rows.append(s)
    entries = parse_live_entries("\n".join(user_rows))
    act = str(action or "").strip().lower()
    tgt = str(target or "").strip()
    content = str(text or "").strip()
    # 若模型误在 text 开头重复写了 [#E1] 前缀，自动剥离，避免双重前缀
    m_dup = _LIVE_ID_RE.match(content)
    if m_dup:
        content = m_dup.group(2).strip()
    valid_text = isinstance(content, str) and "\n" not in content and "\r" not in content and "【系统记录】" not in content

    if act == "add":
        if tgt or not content or not valid_text or len(entries) >= max_items:
            return False, mem_live, [], "记忆事件不匹配或已达到数量上限"
        if any(body == content for _, body in entries):
            return False, mem_live, [], "记忆事件已存在"
        eid = _next_live_id(entries)
        entries.append((eid, content))
    elif act == "correct":
        idx = _find_live_index(entries, tgt)
        if idx < 0 or not content or not valid_text:
            return False, mem_live, [], "记忆事件不匹配或内容无效"
        eid = entries[idx][0] or _next_live_id(entries)
        entries[idx] = (eid, content)
    elif act == "remove":
        idx = _find_live_index(entries, tgt)
        if idx < 0:
            return False, mem_live, [], "未找到匹配的记忆事件"
        entries.pop(idx)
    else:
        return False, mem_live, [], "不支持的记忆操作"

    formatted_user = format_live_entries(entries)
    parts = [*map_rows, *([formatted_user] if formatted_user else [])]
    new_text = "\n".join(parts)
    if len(new_text) > max_chars:
        return False, mem_live, [], "实时记忆总字数已达到上限"
    display = [f"[#{eid}] {body}" if eid else body for eid, body in entries]
    return True, new_text, display, ""


# ══════════════ 本地冷归档 JSONL 与按需检索 ══════════════

def archive_path(data_dir: str, pid: str) -> str:
    safe_pid = re.sub(r"[^A-Za-z0-9_-]", "", str(pid or ""))
    if not data_dir or not safe_pid:
        return ""
    return os.path.join(data_dir, "chat_archive", f"{safe_pid}.jsonl")


def archive_append(data_dir: str, pid: str, messages: list) -> int:
    """将超出 KEEP 窗口的旧消息追加写入本地冷归档 JSONL（仅保留可见 me/ai 对话）。"""
    path = archive_path(data_dir, pid)
    if not path:
        return -1                                        # 路径非法也算写失败: 调用方才会保留原消息
    if not messages:
        return 0
    rows = []
    for m in messages:
        if not isinstance(m, dict):
            continue
        role = m.get("role")
        if role not in ("me", "ai"):
            continue
        if m.get("hold") or "pending_reply" in m:
            continue
        text = str(m.get("text") or "").strip()
        if not text:
            continue
        ts = int(m.get("ts") or 0)
        at = str(m.get("at") or "")
        if not at and ts > 0:
            try:
                at = datetime.fromtimestamp(ts / 1000).isoformat(timespec="seconds")
            except (OSError, OverflowError, ValueError):
                at = ""
        rows.append({
            "uid": str(m.get("uid") or ""),
            "ts": ts,
            "at": at,
            "role": role,
            "text": text[:2000],
        })
    if not rows:
        return 0
    return _archive.append(path, rows)


def quick_recall(data_dir: str, pid: str, query: str, limit: int = 3, exclude_uids=()) -> list[dict]:
    """对话前的轻量预取，不调用模型或加载完整对话。"""
    return _archive.recall(archive_path(data_dir, pid), query, limit, set(exclude_uids or ()))


def archive_evidence(data_dir: str, pid: str, uids) -> list[dict]:
    """按消息编号读取原文，忽略不存在和已清空的记录。"""
    return _archive.evidence(archive_path(data_dir, pid), [uids] if isinstance(uids, str) else uids or ())


def _card_uids(card: dict) -> list[str]:
    values = card.get("source_uids")
    if not isinstance(values, list):
        return []
    return list(dict.fromkeys(u.strip() for u in values if isinstance(u, str) and 0 < len(u.strip()) <= 128))[:12]


def archive_index_path(data_dir: str, pid: str) -> str:
    """每个对象的 Dreaming 每日主题索引卡路径（JSONL，用于冷归档语义召回）。"""
    if not data_dir or not pid:
        return ""
    safe = re.sub(r"[^A-Za-z0-9_-]", "", str(pid))
    return os.path.join(data_dir, f"archive_index_{safe}.jsonl") if safe else ""


def append_archive_index(data_dir: str, pid: str, cards: list[dict] | None, default_day: str = "") -> int:
    """将 Dreaming 提炼的每日主题索引卡追加写入本地 JSONL（按 date+topic 去重）。"""
    path = archive_index_path(data_dir, pid)
    if not path or not cards:
        return 0
    with _archive.LOCK:
        return _append_cards(data_dir, pid, path, cards, default_day)


def _append_cards(data_dir, pid, path, cards, default_day):
    floor = _archive.barrier(archive_path(data_dir, pid))
    existing = _load_archive_index(data_dir, pid)
    seen = {(str(r.get("date") or ""), str(r.get("topic") or "")) for r in existing}
    rows_to_add: list[dict] = []
    for c in cards[:4]:
        if not isinstance(c, dict):
            continue
        day = str(c.get("date") or default_day or "").strip()[:10]
        topic = str(c.get("topic") or "").strip()[:120]
        raw_tags = c.get("tags")
        tags = [str(t).strip()[:24] for t in (raw_tags if isinstance(raw_tags, list) else []) if str(t or "").strip()][:6]
        if not topic:
            continue
        key = (day, topic)
        if key in seen:
            continue
        seen.add(key)
        row = {"date": day, "tags": tags, "topic": topic, "source_uids": _card_uids(c)}
        # 有真实消息时间戳时按记录时间判定，否则以派生时的清空代次兜底。
        if not c.get("ts"):
            row["clear_gen"] = floor
        row["ts"] = int(c.get("ts") or max(floor + 1, int(time.time() * 1000)))
        if row["ts"] > floor:
            rows_to_add.append(row)
    if not rows_to_add:
        return 0
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            for r in rows_to_add:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        return len(rows_to_add)
    except OSError:
        return 0


def _load_archive_index(data_dir: str, pid: str) -> list[dict]:
    with _archive.LOCK:
        return _archive.load(archive_index_path(data_dir, pid), _archive.barrier(archive_path(data_dir, pid)), cards=True)


def archive_clear(data_dir: str, pid: str, clear_ts: int = 0):
    """清空至指定时间（含），旧接口无时间参数时清掉全部归档。"""
    cutoff = int(clear_ts or time.time() * 1000)
    _archive.clear(archive_path(data_dir, pid), archive_index_path(data_dir, pid), cutoff, full=not clear_ts)
    try:
        from comm.comm_semantic import clear_vec_cache
        clear_vec_cache(data_dir, pid)
    except (ImportError, OSError):
        pass


def _load_archive_rows(data_dir: str, pid: str) -> list[dict]:
    path = archive_path(data_dir, pid)
    with _archive.LOCK:
        return _archive.load(path, _archive.barrier(path))


def archive_summary_line(data_dir: str, pid: str) -> str:
    """目录只查元数据，原有 JSONL 首次使用时自动建索引。"""
    count, first_at = _archive.summary(archive_path(data_dir, pid))
    if not count:
        return ""
    since = f"自 {first_at} 起" if first_at else ""
    return f"- 【可检索档案】本地归档了{since}共 {count} 条更早聊天记录；回忆往事时可用 oit_memory_search 按关键词或日期检索。"


def _row_day(row: dict) -> str:
    at = str(row.get("at") or "")
    if len(at) >= 10 and at[4:5] == "-" and at[7:8] == "-":
        return at[:10]
    ts = int(row.get("ts") or 0)
    if ts > 0:
        try:
            return datetime.fromtimestamp(ts / 1000).strftime("%Y-%m-%d")
        except (OSError, OverflowError, ValueError):
            pass
    return ""


_EN_STOP = frozenset({
    "the", "a", "an", "is", "are", "was", "were", "be", "to", "of", "in", "on", "at", "for",
    "and", "or", "my", "me", "you", "your", "it", "that", "this", "with", "as", "by", "from",
})
_ZH_STOP_CHAR = frozenset("的了呢吗啊吧呀哦嘛哈我你他她它这那在是有就不也都还把被让给和与跟对从到说")
_EN_TOKEN_RE = re.compile(r"[a-z0-9_]+")
_ZH_RUN_RE = re.compile(r"[\u4e00-\u9fff]+")

# 高频陪伴/情绪/学习/作息/关系同义词簇（纯本地零额度语义召回）
_SYNONYM_CLUSTERS: tuple[tuple[str, ...], ...] = (
    ("难过", "受挫", "伤心", "低落", "沮丧", "崩溃", "心态崩", "委屈", "哭", "流泪", "郁闷", "绝望", "心碎", "sad", "cry"),
    ("开心", "高兴", "快乐", "兴奋", "愉悦", "好心情", "喜悦", "满足", "happy", "excited"),
    ("焦虑", "紧张", "不安", "压力", "内耗", "烦躁", "恐慌", "崩溃", "头大", "anxiety", "stress"),
    ("熬夜", "失眠", "睡不着", "晚睡", "通宵", "没睡好", "困", "犯困", "早睡", "睡觉", "insomnia", "sleep"),
    ("吵架", "生气", "冒犯", "道歉", "对不起", "原谅", "和好", "冷战", "误会", "赔罪"),
    ("练琴", "弹琴", "钢琴", "乐谱", "曲子", "演奏", "肖邦", "练习", "midi", "piano", "music"),
    ("读书", "看书", "共读", "小说", "章节", "批注", "书单", "文学", "reading", "book"),
    ("告白", "表白", "喜欢", "恋爱", "在一起", "亲密", "约会", "恋人", "心动", "love", "confess"),
    ("学习", "复习", "考试", "成绩", "作业", "写题", "专注", "刷题", "期末", "模考", "study", "exam"),
    ("生病", "感冒", "发烧", "头疼", "头痛", "不舒服", "医院", "吃药", "咳嗽", "sick", "fever"),
    ("吃饭", "晚饭", "午饭", "早饭", "早餐", "午餐", "晚餐", "饿了", "美食", "外卖", "做饭"),
    ("孤独", "寂寞", "孤单", "陪我", "陪伴", "想你", "想念", "lonely", "miss"),
    ("拖延", "自律", "说教", "习惯", "计划", "摆烂", "坚持", "目标", "打卡", "合约"),
    ("运动", "跑步", "健身", "散步", "锻炼", "体育", "workout", "run"),
    ("天气", "下雨", "下雪", "晴天", "降温", "冷", "热", "台风", "雨天"),
    ("旅行", "旅游", "出游", "出门", "外出", "逛街", "风景", "拍照"),
    ("朋友", "同学", "室友", "舍友", "老师", "家人", "父母", "爸妈"),
    ("音乐", "听歌", "歌单", "旋律", "耳机", "原声", "钢琴曲", "作曲"),
    ("天文", "星空", "星星", "流星", "月亮", "望远镜", "星座", "夜空"),
    ("画画", "绘画", "设计", "配色", "排版", "数位板", "插画", "美术"),
    ("编程", "写代码", "代码", "bug", "调试", "开发", "程序", "python", "kotlin"),
    ("梦", "做梦", "噩梦", "梦到", "梦见", "美梦", "dream"),
    ("约定", "承诺", "拉钩", "答应", "放鸽子", "失约", "纪念日", "生日"),
    ("累", "疲惫", "好累", "疲倦", "耗尽", "休息", "放松", "喘口气", "tired"),
)


def _extract_bm25_terms(text: str) -> list[str]:
    """提取中英文 BM25 词项：英文单词 + 中文 2-gram（及短词/非停用单字）。"""
    low = str(text or "").lower()
    out: list[str] = []
    for tok in _EN_TOKEN_RE.findall(low):
        if tok in _EN_STOP:
            continue
        if len(tok) == 1 and not tok.isdigit():
            continue
        out.append(tok)
    for run in _ZH_RUN_RE.findall(low):
        n = len(run)
        if n == 1:
            if run not in _ZH_STOP_CHAR:
                out.append(run)
        else:
            for i in range(n - 1):
                bg = run[i:i + 2]
                if not (bg[0] in _ZH_STOP_CHAR and bg[1] in _ZH_STOP_CHAR):
                    out.append(bg)
            if 2 <= n <= 4:
                out.append(run)
    return out


def _extract_ngram_vec(text: str) -> Counter:
    """提取中英文字符 n-gram 稀疏计数向量（用于本地 TF-IDF 余弦相似度）。"""
    low = str(text or "").lower()
    vec: Counter = Counter()
    for tok in _EN_TOKEN_RE.findall(low):
        if tok in _EN_STOP or (len(tok) == 1 and not tok.isdigit()):
            continue
        vec[f"e:{tok}"] += 1.0
        if len(tok) >= 4:
            for i in range(len(tok) - 2):
                vec[f"e3:{tok[i:i + 3]}"] += 0.6
    for run in _ZH_RUN_RE.findall(low):
        n = len(run)
        if n == 1:
            if run not in _ZH_STOP_CHAR:
                vec[f"z1:{run}"] += 0.7
            continue
        for i in range(n - 1):
            bg = run[i:i + 2]
            if not (bg[0] in _ZH_STOP_CHAR and bg[1] in _ZH_STOP_CHAR):
                vec[f"z2:{bg}"] += 1.0
        for i in range(n - 2):
            vec[f"z3:{run[i:i + 3]}"] += 0.8
    return vec


def _expand_query_synonyms(query_low: str, raw_terms: list[str]) -> list[str]:
    """按高频同义词簇扩展查询词（仅返回未在原查询中直接出现的同簇词）。"""
    expanded: list[str] = []
    seen: set[str] = set()
    for cluster in _SYNONYM_CLUSTERS:
        if any(w in query_low for w in cluster):
            for w in cluster:
                if w not in query_low and w not in seen:
                    seen.add(w)
                    expanded.append(w)
    # 兜底检查拆出的短语词
    if not expanded and raw_terms:
        for cluster in _SYNONYM_CLUSTERS:
            if any(any(w == t or (len(w) >= 2 and w in t) for t in raw_terms) for w in cluster):
                for w in cluster:
                    if w not in query_low and w not in seen:
                        seen.add(w)
                        expanded.append(w)
    return expanded


def _rrf_add(acc: dict[int, float], pairs: list[tuple[float, int]], weight: float, k: float = 20.0) -> None:
    """将一路 (score, idx) 列表按降序排名累加进 RRF 融合分。"""
    if not pairs or weight <= 0.0:
        return
    pairs.sort(key=lambda x: -x[0])
    for rank, (val, idx) in enumerate(pairs, start=1):
        if val <= 0.0:
            break
        acc[idx] = acc.get(idx, 0.0) + weight / (k + rank)


def _session_chunk_text(combined: list[dict], idx: int, gap_ms: int = 5 * 60 * 1000) -> str:
    """将同一轮的直接问答拼成上下文块，避免远距离或同角色邻句污染检索。"""
    cur = combined[idx]
    cur_ts = int(cur.get("ts") or 0)
    parts: list[str] = []
    if idx > 0:
        prev = combined[idx - 1]
        prev_ts = int(prev.get("ts") or 0)
        if prev.get("role") != cur.get("role") and (cur_ts <= 0 or prev_ts <= 0 or abs(cur_ts - prev_ts) <= gap_ms):
            pt = str(prev.get("text") or "").strip()
            if pt:
                parts.append(pt[:400])
    ct = str(cur.get("text") or "").strip()
    if ct:
        parts.append(ct[:800])
    if idx + 1 < len(combined):
        nxt = combined[idx + 1]
        nxt_ts = int(nxt.get("ts") or 0)
        if nxt.get("role") != cur.get("role") and (cur_ts <= 0 or nxt_ts <= 0 or abs(nxt_ts - cur_ts) <= gap_ms):
            nt = str(nxt.get("text") or "").strip()
            if nt:
                parts.append(nt[:400])
    return "\n".join(parts)


def search_memory_archive(
    data_dir: str,
    pid: str,
    mem_msgs: list,
    *,
    query: str = "",
    queries: list[str] | None = None,
    date_from: str = "",
    date_to: str = "",
    limit: int = 8,
    exclude_uids=(),
) -> dict:
    """本地进阶混合检索：对话回合分块 + RRF 倒数排名融合（精确/BM25/n-gram余弦/同义词簇/Dreaming话题卡/可选ONNX向量与重排）。"""
    q = str(query or "").strip()
    extra_qs = [str(x).strip()[:80] for x in (queries or []) if str(x or "").strip()][:6]
    all_queries = ([q] if q else []) + [x for x in extra_qs if x != q]
    q_combined = " ".join(all_queries).strip()
    d_from = str(date_from or "").strip()[:10]
    d_to = str(date_to or "").strip()[:10]
    lim = max(1, min(15, int(limit or 8)))
    if not q_combined and not d_from and not d_to:
        return {"ok": False, "error": "query、queries、date_from、date_to 至少提供一项"}

    path = archive_path(data_dir, pid)
    floor = _archive.barrier(path)
    excluded = set(exclude_uids or ())
    archive_rows = [r for r in _load_archive_rows(data_dir, pid) if r.get("uid") not in excluded]
    combined: list[dict] = []
    seen_uids = set()
    for r in archive_rows:
        uid = str(r.get("uid") or "")
        if uid:
            seen_uids.add(uid)
        combined.append({**r, "_src": "archive"})
    for m in (mem_msgs or []):
        if not isinstance(m, dict) or m.get("role") not in ("me", "ai"):
            continue
        if m.get("hold") or "pending_reply" in m:
            continue
        text = str(m.get("text") or "").strip()
        if not text:
            continue
        uid = str(m.get("uid") or "")
        if uid in excluded or (uid and uid in seen_uids) or (floor and int(m.get("ts") or 0) <= floor):
            continue
        if uid:
            seen_uids.add(uid)
        combined.append({
            "uid": uid,
            "ts": int(m.get("ts") or 0),
            "at": str(m.get("at") or ""),
            "role": m["role"],
            "text": text[:2000],
            "_src": "recent",
        })
    combined.sort(key=lambda r: (int(r.get("ts") or 0), str(r.get("uid") or "")))

    candidates: list[int] = []
    for idx, row in enumerate(combined):
        day = _row_day(row)
        if d_from and (not day or day < d_from):
            continue
        if d_to and (not day or day > d_to):
            continue
        candidates.append(idx)

    # 加载并按日期过滤 Dreaming 每日话题索引卡
    topic_cards_all = [c for c in _load_archive_index(data_dir, pid)
                       if not excluded or (_card_uids(c) and excluded.isdisjoint(_card_uids(c)))]
    matched_cards: list[dict] = []
    boosted_uids: dict[str, int] = {}
    used_semantic = False
    used_reranker = False

    scored: list[tuple[float, int, int]] = []
    if not q_combined:
        for idx in candidates:
            scored.append((1.0, int(combined[idx].get("ts") or 0), idx))
        for card in topic_cards_all:
            cday = str(card.get("date") or "")[:10]
            if d_from and (not cday or cday < d_from):
                continue
            if d_to and (not cday or cday > d_to):
                continue
            matched_cards.append(card)
        matched_cards = matched_cards[-4:]
    elif candidates or topic_cards_all:
        q_low = q_combined.lower()
        raw_parts: list[str] = []
        seen_raw: set[str] = set()
        for q_item in all_queries:
            for t in re.split(r"[\s,，、;；]+", q_item):
                tl = t.strip().lower()
                if tl and tl not in seen_raw:
                    seen_raw.add(tl)
                    raw_parts.append(tl)
        syn_words = _expand_query_synonyms(q_low, raw_parts)

        # 构建加权查询词项（BM25）与查询 n-gram 向量（余弦）
        q_bm25_weights: dict[str, float] = {}
        for t in _extract_bm25_terms(q_low):
            q_bm25_weights[t] = max(q_bm25_weights.get(t, 0.0), 1.0)
        for p in raw_parts:
            if len(p) >= 2:
                q_bm25_weights[p] = max(q_bm25_weights.get(p, 0.0), 1.2)
        for sw in syn_words:
            for t in _extract_bm25_terms(sw):
                if t not in q_bm25_weights:
                    q_bm25_weights[t] = 0.45
            if sw not in q_bm25_weights:
                q_bm25_weights[sw] = 0.45

        q_vec: dict[str, float] = dict(_extract_ngram_vec(q_low))
        for sw in syn_words:
            for feat, cnt in _extract_ngram_vec(sw).items():
                if feat not in q_vec:
                    q_vec[feat] = cnt * 0.45

        # 0) 话题卡只关联明确的来源编号，日期相同不足以证明消息相关。
        card_scored: list[tuple[float, dict]] = []
        for card in topic_cards_all:
            cday = str(card.get("date") or "")[:10]
            if d_from and (not cday or cday < d_from):
                continue
            if d_to and (not cday or cday > d_to):
                continue
            ctext = " ".join(card.get("tags") or []) + " " + str(card.get("topic") or "")
            clow = ctext.lower()
            c_score = sum(2.0 for p in raw_parts if p in clow) + sum(0.8 for sw in syn_words if sw in clow)
            c_terms = set(_extract_bm25_terms(ctext))
            c_score += sum(w * 0.9 for t, w in q_bm25_weights.items() if t in c_terms)
            if c_score >= 0.8:
                card_scored.append((c_score, card))
        card_scored.sort(key=lambda x: (x[0], str(x[1].get("date") or "")), reverse=True)
        for rank, (_cs, card) in enumerate(card_scored[:4], start=1):
            matched_cards.append(card)
            for uid in _card_uids(card):
                boosted_uids.setdefault(uid, rank)

        if candidates:
            n_docs = len(candidates)
            doc_tfs: list[Counter] = []
            doc_lens: list[int] = []
            doc_vecs: list[Counter] = []
            chunk_texts: list[str] = []
            chunk_tfs: list[Counter] = []
            chunk_lens: list[int] = []
            chunk_vecs: list[Counter] = []
            df_bm25: Counter = Counter()
            df_vec: Counter = Counter()
            df_chunk_bm25: Counter = Counter()
            df_chunk_vec: Counter = Counter()

            for idx in candidates:
                txt = str(combined[idx].get("text") or "")
                terms = _extract_bm25_terms(txt)
                tf = Counter(terms)
                doc_tfs.append(tf)
                doc_lens.append(max(1, len(terms)))
                for t in tf:
                    df_bm25[t] += 1
                vec = _extract_ngram_vec(txt)
                doc_vecs.append(vec)
                for feat in vec:
                    df_vec[feat] += 1

                ctext = _session_chunk_text(combined, idx)
                chunk_texts.append(ctext)
                cterms = _extract_bm25_terms(ctext)
                ctf = Counter(cterms)
                chunk_tfs.append(ctf)
                chunk_lens.append(max(1, len(cterms)))
                for t in ctf:
                    df_chunk_bm25[t] += 1
                cvec = _extract_ngram_vec(ctext)
                chunk_vecs.append(cvec)
                for feat in cvec:
                    df_chunk_vec[feat] += 1

            avg_dl = sum(doc_lens) / max(1, n_docs)
            avg_cdl = sum(chunk_lens) / max(1, n_docs)
            k1, b = 1.5, 0.75

            def _prep_q_tfidf(df_map: Counter) -> tuple[dict[str, float], float]:
                qt: dict[str, float] = {}
                for feat, w in q_vec.items():
                    df = df_map.get(feat, 0)
                    if df <= 0:
                        continue
                    idf = math.log(1.0 + (n_docs + 1.0) / (df + 1.0))
                    qt[feat] = w * idf
                qn = math.sqrt(sum(v * v for v in qt.values()))
                return qt, qn

            q_tfidf, q_norm = _prep_q_tfidf(df_vec)
            cq_tfidf, cq_norm = _prep_q_tfidf(df_chunk_vec)

            exact_list: list[tuple[float, int]] = []
            bm25_list: list[tuple[float, int]] = []
            chunk_bm25_list: list[tuple[float, int]] = []
            cos_list: list[tuple[float, int]] = []
            chunk_cos_list: list[tuple[float, int]] = []

            for pos, idx in enumerate(candidates):
                row = combined[idx]
                text_low = str(row.get("text") or "").lower()
                chunk_low = chunk_texts[pos].lower()

                exact_hits = sum(1 for p in raw_parts if p in text_low)
                chunk_hits = sum(1 for p in raw_parts if p in chunk_low)
                ex = exact_hits * 2.0 + (chunk_hits - exact_hits) * 0.9 + (3.0 if q_low in text_low else (1.5 if q_low in chunk_low else 0.0))
                if exact_hits == 0 and syn_words:
                    syn_direct = sum(1 for sw in syn_words if sw in text_low)
                    if syn_direct > 0:
                        ex += min(2.0, syn_direct * 0.9)
                if ex > 0.0:
                    exact_list.append((ex, idx))

                tf = doc_tfs[pos]
                dl = doc_lens[pos]
                bm25 = 0.0
                for term, qw in q_bm25_weights.items():
                    f = tf.get(term, 0)
                    if f <= 0:
                        continue
                    df = df_bm25.get(term, 0)
                    idf = math.log(1.0 + (n_docs - df + 0.5) / (df + 0.5))
                    bm25 += qw * idf * (f * (k1 + 1.0)) / max(1e-9, f + k1 * (1.0 - b + b * dl / avg_dl))
                if bm25 > 0.15:
                    bm25_list.append((bm25, idx))

                ctf = chunk_tfs[pos]
                cdl = chunk_lens[pos]
                cbm25 = 0.0
                for term, qw in q_bm25_weights.items():
                    f = ctf.get(term, 0)
                    if f <= 0:
                        continue
                    df = df_chunk_bm25.get(term, 0)
                    idf = math.log(1.0 + (n_docs - df + 0.5) / (df + 0.5))
                    cbm25 += qw * idf * (f * (k1 + 1.0)) / max(1e-9, f + k1 * (1.0 - b + b * cdl / avg_cdl))
                if cbm25 > 0.15:
                    chunk_bm25_list.append((cbm25, idx))

                if q_norm > 0.0:
                    vec = doc_vecs[pos]
                    dot = 0.0
                    d_sq = 0.0
                    for feat, cnt in vec.items():
                        idf = math.log(1.0 + (n_docs + 1.0) / (df_vec[feat] + 1.0))
                        dv = cnt * idf
                        d_sq += dv * dv
                        qv = q_tfidf.get(feat)
                        if qv:
                            dot += qv * dv
                    if dot > 0.0 and d_sq > 0.0:
                        cs = dot / (q_norm * math.sqrt(d_sq))
                        if cs > 0.05:
                            cos_list.append((cs, idx))

                if cq_norm > 0.0:
                    cvec = chunk_vecs[pos]
                    dot = 0.0
                    d_sq = 0.0
                    for feat, cnt in cvec.items():
                        idf = math.log(1.0 + (n_docs + 1.0) / (df_chunk_vec[feat] + 1.0))
                        dv = cnt * idf
                        d_sq += dv * dv
                        qv = cq_tfidf.get(feat)
                        if qv:
                            dot += qv * dv
                    if dot > 0.0 and d_sq > 0.0:
                        ccs = dot / (cq_norm * math.sqrt(d_sq))
                        if ccs > 0.05:
                            chunk_cos_list.append((ccs, idx))

            # RRF 多路融合
            rrf: dict[int, float] = {}
            _rrf_add(rrf, exact_list, weight=1.35)
            _rrf_add(rrf, bm25_list, weight=1.0)
            _rrf_add(rrf, chunk_bm25_list, weight=0.75)
            _rrf_add(rrf, cos_list, weight=0.9)
            _rrf_add(rrf, chunk_cos_list, weight=0.7)

            # 没有消息编号的旧卡片单独返回，绝不提升同天无关消息的排名。
            if boosted_uids:
                for idx in candidates:
                    rank = boosted_uids.get(combined[idx].get("uid"))
                    if rank is not None:
                        rrf[idx] = rrf.get(idx, 0.0) + 0.65 / (20.0 + rank)

            # 可选本地 ONNX 真语义向量召回（未安装/无模型时自动跳过）
            try:
                from comm import comm_semantic
                if comm_semantic.embedding_available(data_dir):
                    q_vecs = comm_semantic.embed_texts([q_combined], data_dir=data_dir)
                    doc_embs = comm_semantic.embed_texts_cached(data_dir, pid, chunk_texts)
                    if q_vecs and q_vecs[0] and doc_embs and len(doc_embs) == len(candidates):
                        qv0 = q_vecs[0]
                        sem_list: list[tuple[float, int]] = []
                        for pos, idx in enumerate(candidates):
                            sim = comm_semantic.cosine_sim(qv0, doc_embs[pos])
                            if sim >= 0.35:
                                sem_list.append((sim, idx))
                        if sem_list:
                            used_semantic = True
                            _rrf_add(rrf, sem_list, weight=1.55)
            except Exception:
                pass

            # 可选本地 Cross-Encoder 两阶段精排（仅对粗召回 Top 20 打分）
            if rrf:
                try:
                    from comm import comm_semantic
                    if comm_semantic.reranker_available(data_dir):
                        top_ids = [idx for idx, _ in sorted(rrf.items(), key=lambda kv: -kv[1])[:20]]
                        idx_to_pos = {idx: pos for pos, idx in enumerate(candidates)}
                        passages = [chunk_texts[idx_to_pos[idx]] for idx in top_ids]
                        rr_scores = comm_semantic.rerank_passages(q_combined, passages, data_dir=data_dir)
                        if rr_scores and len(rr_scores) == len(top_ids):
                            used_reranker = True
                            rr_pairs = [(float(s), idx) for s, idx in zip(rr_scores, top_ids) if float(s) > 0.1]
                            _rrf_add(rrf, rr_pairs, weight=2.2, k=10.0)
                except Exception:
                    pass

            for idx, val in rrf.items():
                if val > 0.005:
                    scored.append((round(val * 100.0, 4), int(combined[idx].get("ts") or 0), idx))

    scored.sort(key=lambda x: (-x[0], -x[1]))
    results = []
    for score, _ts, idx in scored[:lim]:
        row = combined[idx]
        item = {
            "uid": str(row.get("uid") or ""),
            "at": str(row.get("at") or _row_day(row))[:16].replace("T", " "),
            "who": "用户" if row.get("role") == "me" else "你",
            "text": str(row.get("text") or "")[:360],
            "source": row.get("_src", "recent"),
            "score": round(float(score), 2),
        }
        def _is_turn_neighbor(other: dict) -> bool:
            ots = int(other.get("ts") or 0)
            rts = int(row.get("ts") or 0)
            return (other.get("role") != row.get("role")
                    and (rts <= 0 or ots <= 0 or abs(rts - ots) <= 5 * 60 * 1000))
        if idx > 0 and _is_turn_neighbor(combined[idx - 1]):
            prev = combined[idx - 1]
            item["before"] = ("用户: " if prev.get("role") == "me" else "你: ") + str(prev.get("text") or "")[:180]
        if idx + 1 < len(combined) and _is_turn_neighbor(combined[idx + 1]):
            nxt = combined[idx + 1]
            item["after"] = ("用户: " if nxt.get("role") == "me" else "你: ") + str(nxt.get("text") or "")[:180]
        results.append(item)

    mode = "hybrid_rrf"
    if used_semantic and used_reranker:
        mode = "hybrid_rrf+onnx+rerank"
    elif used_semantic:
        mode = "hybrid_rrf+onnx"
    elif used_reranker:
        mode = "hybrid_rrf+rerank"

    out = {
        "ok": True,
        "mode": mode,
        "total_searched": len(combined),
        "archive_count": len(archive_rows),
        "matched": len(scored),
        "results": results,
    }
    if matched_cards:
        out["topic_cards"] = [
            {"date": str(c.get("date") or "")[:10], "tags": c.get("tags") or [], "topic": str(c.get("topic") or ""),
             "source_uids": _card_uids(c)}
            for c in matched_cards[:4]
        ]
    if _archive.barrier(path) != floor:
        # 混合检索或本地重排期间收到清空指令，丢弃本轮快照和迟到的向量缓存。
        from comm.comm_semantic import clear_vec_cache
        clear_vec_cache(data_dir, pid)
        return {"ok": True, "mode": mode, "total_searched": 0, "archive_count": 0, "matched": 0, "results": []}
    return out


# ══════════════ 睡眠期 Dreaming 解析与安全过滤 ══════════════

def parse_dream_result(raw: str) -> dict | None:
    """解析 Dreaming 返回的 JSON 结果，容错去掉代码块包裹。"""
    s = str(raw or "").strip()
    if not s:
        return None
    s = re.sub(r"^```[a-zA-Z]*\s*", "", s)
    s = re.sub(r"\s*```$", "", s).strip()
    start = s.find("{")
    end = s.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        obj = json.loads(s[start:end + 1])
    except json.JSONDecodeError:
        return None
    if not isinstance(obj, dict):
        return None
    text_keys = ('mem_auto', 'tomorrow_hook', 'observation', 'tomorrow_tone', 'today_brief',
                 'yesterday_recap', 'study_warmup', 'focus_guard')
    list_keys = ('memories', 'remove_live_ids', 'teacher_notes', 'proactive_pool', 'life_plan', 'topic_cards')
    if not (set(obj).intersection((*text_keys, *list_keys, 'desk_item')) or obj.get('no_change') is True):
        return None
    if (any(k in obj and not isinstance(obj[k], str) for k in text_keys)
            or any(k in obj and not isinstance(obj[k], list) for k in list_keys)
            or not isinstance(obj.get('desk_item'), (dict, type(None)))):
        return None
    mem_auto = str(obj.get("mem_auto") or "").strip()
    raw_ids = obj.get("remove_live_ids")
    remove_ids = []
    if isinstance(raw_ids, list):
        for item in raw_ids:
            m = _TARGET_ID_RE.match(str(item or "").strip())
            if m:
                remove_ids.append(m.group(1).upper())

    teacher_notes = []
    raw_notes = obj.get("teacher_notes")
    if isinstance(raw_notes, list):
        for row in raw_notes[:2]:
            if not isinstance(row, dict):
                continue
            msg = str(row.get("message") or "").strip()[:160]
            if not msg:
                continue
            vis = str(row.get("visibility") or "shareable").strip().lower()
            if vis not in ("shareable", "confidential"):
                vis = "shareable"
            teacher_notes.append({
                "course": str(row.get("course") or "").strip().lower()[:40],
                "message": msg,
                "visibility": vis,
            })

    tomorrow_hook = str(obj.get("tomorrow_hook") or "").strip()[:120]
    observation = str(obj.get("observation") or "").strip()[:120]
    tone = str(obj.get("tomorrow_tone") or "normal").strip().lower()
    if tone not in ("encourage", "strict", "gentle", "normal"):
        tone = "normal"

    desk_item = None
    raw_desk = obj.get("desk_item")
    if isinstance(raw_desk, dict):
        title = str(raw_desk.get("title") or "").strip()[:60]
        content = str(raw_desk.get("content") or "").strip()[:240]
        kind = str(raw_desk.get("kind") or "note").strip().lower()
        if kind not in ("note", "letter", "item"):
            kind = "note"
        if title and content:
            desk_item = {"title": title, "content": content, "kind": kind}

    today_brief = str(obj.get("today_brief") or "").strip()[:240]
    yesterday_recap = str(obj.get("yesterday_recap") or "").strip()[:200]
    study_warmup = str(obj.get("study_warmup") or "").strip()[:180]
    focus_guard = str(obj.get("focus_guard") or "").strip()[:160]

    proactive_pool = []
    raw_pool = obj.get("proactive_pool")
    if isinstance(raw_pool, list):
        for row in raw_pool[:3]:
            if not isinstance(row, dict):
                continue
            txt = str(row.get("text") or "").strip()[:160]
            if not txt:
                continue
            slot = str(row.get("slot") or "any").strip().lower()
            if slot not in ("morning", "afternoon", "evening", "any"):
                slot = "any"
            proactive_pool.append({"slot": slot, "text": txt, "used": False})

    life_plan = []
    raw_plan = obj.get("life_plan")
    if isinstance(raw_plan, list):
        for row in raw_plan[:3]:
            if not isinstance(row, dict):
                continue
            act = str(row.get("activity") or "").strip()[:100]
            if not act:
                continue
            slot = str(row.get("slot") or "morning").strip().lower()
            if slot not in ("morning", "afternoon", "evening"):
                slot = "morning"
            life_plan.append({"slot": slot, "activity": act})

    topic_cards = []
    raw_cards = obj.get("topic_cards")
    if isinstance(raw_cards, list):
        for row in raw_cards[:2]:
            if not isinstance(row, dict):
                continue
            topic = str(row.get("topic") or "").strip()[:120]
            if not topic:
                continue
            cdate = str(row.get("date") or "").strip()[:10]
            raw_tags = row.get("tags")
            tags = [str(t).strip()[:24] for t in (raw_tags if isinstance(raw_tags, list) else []) if str(t or "").strip()][:6]
            topic_cards.append({"date": cdate, "tags": tags, "topic": topic, "source_uids": _card_uids(row)})

    return {
        "mem_auto": mem_auto,
        "remove_live_ids": remove_ids,
        "today_brief": today_brief,
        "yesterday_recap": yesterday_recap,
        "proactive_pool": proactive_pool,
        "life_plan": life_plan,
        "study_warmup": study_warmup,
        "focus_guard": focus_guard,
        "teacher_notes": teacher_notes,
        "tomorrow_hook": tomorrow_hook,
        "desk_item": desk_item,
        "observation": observation,
        "topic_cards": topic_cards,
        "tomorrow_tone": tone,
    }


def dream_slot_for_hour(hour: int) -> str:
    """将 0-23 小时映射到 Dreaming 时段标签。"""
    h = int(hour) % 24
    if 5 <= h < 12:
        return "morning"
    if 12 <= h < 18:
        return "afternoon"
    return "evening"


def pop_dream_proactive(dream_notes: dict, today: str, hour: int) -> str:
    """从次日预热主动开口池中取出一条匹配当前时段且未使用的候选文本，原地标记 used=True。"""
    if not isinstance(dream_notes, dict):
        return ""
    # 仅对昨日或今日 Dreaming 产出的池子生效（跨天凌晨与次日白天均可命中）
    note_day = str(dream_notes.get("day") or "")[:10]
    if note_day and today:
        try:
            diff = (date.fromisoformat(today[:10]) - date.fromisoformat(note_day)).days
            if diff < 0 or diff > 1:
                return ""
        except ValueError:
            return ""
    pool = dream_notes.get("proactive_pool")
    if not isinstance(pool, list) or not pool:
        return ""
    want = dream_slot_for_hour(hour)
    for target_slot in (want, "any"):
        for item in pool:
            if isinstance(item, dict) and not item.get("used") and str(item.get("slot") or "any") == target_slot:
                txt = str(item.get("text") or "").strip()
                if txt:
                    item["used"] = True
                    return txt
    return ""


def dream_life_plan_line(dream_notes: dict, today: str, hour: int) -> str:
    """读取夜间预排的角色当日生活线，供白天拟真推进直接复用，省去临时编排。"""
    if not isinstance(dream_notes, dict):
        return ""
    note_day = str(dream_notes.get("day") or "")[:10]
    if note_day and today:
        try:
            diff = (date.fromisoformat(today[:10]) - date.fromisoformat(note_day)).days
            if diff < 0 or diff > 1:
                return ""
        except ValueError:
            return ""
    plan = dream_notes.get("life_plan")
    if not isinstance(plan, list) or not plan:
        return ""
    want = dream_slot_for_hour(hour)
    cur = next((str(x.get("activity") or "").strip() for x in plan if isinstance(x, dict) and x.get("slot") == want and x.get("activity")), "")
    summary = " / ".join(
        f"{x.get('slot')}:{str(x.get('activity') or '').strip()}"
        for x in plan if isinstance(x, dict) and x.get("activity")
    )
    if cur:
        return f"【昨日预排生活线】当前时段({want})：{cur}（全天安排：{summary}）"
    return f"【昨日预排生活线】{summary}" if summary else ""


def format_dream_brief_block(dream_notes: dict, today: str) -> str:
    """将 Dreaming 产出的次日热记忆、昨日收尾、学习预热与专注防线拼成紧凑 Prompt 块。"""
    if not isinstance(dream_notes, dict):
        return ""
    note_day = str(dream_notes.get("day") or "")[:10]
    if note_day and today:
        try:
            diff = (date.fromisoformat(today[:10]) - date.fromisoformat(note_day)).days
            if diff < 0 or diff > 1:
                return ""
        except ValueError:
            return ""
    parts = []
    if str(dream_notes.get("today_brief") or "").strip():
        parts.append("【今日热记忆】\n" + str(dream_notes["today_brief"]).strip())
    if str(dream_notes.get("yesterday_recap") or "").strip():
        parts.append("【昨日收尾摘要】" + str(dream_notes["yesterday_recap"]).strip())
    if str(dream_notes.get("study_warmup") or "").strip():
        parts.append("【今日复习预热】" + str(dream_notes["study_warmup"]).strip())
    if str(dream_notes.get("focus_guard") or "").strip():
        parts.append("【今日专注防线】" + str(dream_notes["focus_guard"]).strip())
    if str(dream_notes.get("tomorrow_hook") or "").strip():
        parts.append("【待续话题钩子】" + str(dream_notes["tomorrow_hook"]).strip())
    if str(dream_notes.get("observation") or "").strip():
        parts.append("【近期观察】" + str(dream_notes["observation"]).strip())
    tone = str(dream_notes.get("tomorrow_tone") or "normal").strip()
    if tone and tone != "normal":
        parts.append(f"【今日建议基调】{tone}")
    return "\n".join(parts)


def apply_dream_live_removals(mem_live: str, remove_ids: list[str], *, today: str = '') -> tuple[str, list[str]]:
    """安全应用 Dreaming 建议清理的实时事件编号：硬保护说教未完成类条目。"""
    if not remove_ids or not mem_live:
        return mem_live, []
    want = {str(x).upper() for x in remove_ids if x}
    entries = parse_live_entries(mem_live)
    kept = []
    removed = []
    for eid, body in entries:
        future = re.search(r'\[回访[:：](\d{4}-\d\d-\d\d)\]', body) if today else None
        if eid and eid.upper() in want and not _LECTURE_PROTECT_RE.search(body) and not (future and future[1] > today):
            removed.append(eid.upper())
            continue
        kept.append((eid, body))
    if not removed:
        return mem_live, []
    return format_live_entries(kept), removed
