# -*- coding: utf-8 -*-
"""动态关键词世界书（Lorebook）纯引擎：按近期对话动态触发设定条目，贴入尾部动态区而不破坏静态 System Prompt 缓存。

文件约定（与人设同目录 personas/ 下，不进入人设列表，也不拼进静态 System）：
- 全局世界书：lorebook.json（可选用 entries[].personas 白名单限定生效人设）
- 人设专属世界书：<人设去后缀名>_lorebook.json（如 Claudia_lorebook.json）

兼容简洁 OIT JSON 与 SillyTavern World Info / Character Book JSON 结构。
"""

from __future__ import annotations

import json
import os
import random
import re
from typing import Any

DEFAULT_SCAN_DEPTH = 6
DEFAULT_BUDGET_CHARS = 1800
DEFAULT_MAX_ENTRIES = 6
DEFAULT_RECURSIVE_DEPTH = 2
LOREBOOK_GLOBAL_NAME = "lorebook.json"
LOREBOOK_SUFFIX = "_lorebook.json"

_FILE_CACHE: dict[str, tuple[tuple[int, int], dict[str, Any]]] = {}
_REGEX_KEY_RE = re.compile(r"^/(.*)/([ims]*)$")


def _parse_key_list(raw: Any) -> list[str]:
    if isinstance(raw, str):
        parts = re.split(r"[,，\n]+", raw)
        return [p.strip() for p in parts if p.strip()]
    if isinstance(raw, (list, tuple)):
        out: list[str] = []
        for item in raw:
            s = str(item or "").strip()
            if s:
                out.append(s)
        return out
    return []


def _parse_logic(raw: Any) -> str:
    if isinstance(raw, int):
        # 兼容 SillyTavern selectiveLogic 数字枚举：0=AND_ANY, 1=NOT_ALL, 2=NOT_ANY, 3=AND_ALL
        return {0: "and_any", 1: "not_all", 2: "not_any", 3: "and_all"}.get(raw, "and_any")
    s = str(raw or "").strip().lower().replace("-", "_")
    if s in ("and_any", "and_all", "not_any", "not_all"):
        return s
    return "and_any"


def _int_opt(val: Any, default: int, lo: int, hi: int) -> int:
    try:
        if val is None or val == "":
            return default
        return max(lo, min(hi, int(val)))
    except (TypeError, ValueError):
        return default


def _normalize_entry(raw: Any, fallback_id: str) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    content = str(raw.get("content") or "").strip()
    if not content:
        return None
    if raw.get("disable") is True or raw.get("enabled") is False:
        return None
    eid = str(raw.get("id") or raw.get("uid") or fallback_id).strip()[:64] or fallback_id
    title = str(raw.get("title") or raw.get("comment") or "").strip()[:80]
    keys = _parse_key_list(raw.get("keys") if "keys" in raw else raw.get("key"))
    secondary_keys = _parse_key_list(
        raw.get("secondary_keys") if "secondary_keys" in raw else raw.get("keysecondary")
    )
    logic = _parse_logic(
        raw.get("selective_logic")
        if "selective_logic" in raw
        else raw.get("selectiveLogic", raw.get("logic"))
    )
    constant = bool(raw.get("constant"))
    semantic_flag = bool(raw.get("semantic", False))
    if not constant and not keys and not semantic_flag:
        return None
    order = _int_opt(raw.get("order", raw.get("priority", raw.get("insertion_order"))), 100, -10000, 10000)
    scan_depth_raw = raw.get("scan_depth", raw.get("scanDepth"))
    scan_depth = _int_opt(scan_depth_raw, 0, 0, 50) if scan_depth_raw not in (None, "") else 0
    sticky = _int_opt(raw.get("sticky"), 0, 0, 30)
    cooldown = _int_opt(raw.get("cooldown"), 0, 0, 50)
    prob_raw = raw.get("probability", 100)
    probability = _int_opt(prob_raw, 100, 0, 100)
    if raw.get("useProbability") is False:
        probability = 100
    case_sensitive = bool(raw.get("case_sensitive", raw.get("caseSensitive", False)))
    prevent_recursion = bool(raw.get("prevent_recursion", raw.get("preventRecursion", False)))
    exclude_recursion = bool(raw.get("exclude_recursion", raw.get("excludeRecursion", False)))
    personas = _parse_key_list(raw.get("personas"))
    raw_cond = raw.get("conditions")
    conditions = _normalize_conditions(raw_cond) if isinstance(raw_cond, dict) else {}
    semantic = bool(raw.get("semantic", False))
    try:
        sem_th = float(raw.get("semantic_threshold", 0.72))
    except (TypeError, ValueError):
        sem_th = 0.72
    sem_th = max(0.3, min(0.99, sem_th))
    if not constant and not keys and not semantic:
        return None
    return {
        "id": eid,
        "title": title,
        "keys": keys,
        "secondary_keys": secondary_keys,
        "logic": logic,
        "content": content,
        "constant": constant,
        "order": order,
        "scan_depth": scan_depth,
        "sticky": sticky,
        "cooldown": cooldown,
        "probability": probability,
        "case_sensitive": case_sensitive,
        "prevent_recursion": prevent_recursion,
        "exclude_recursion": exclude_recursion,
        "personas": [p.casefold() for p in personas],
        "conditions": conditions,
        "semantic": semantic,
        "semantic_threshold": sem_th,
    }


def _normalize_conditions(raw: dict[str, Any]) -> dict[str, Any]:
    """规范化 OIT 专属状态门控条件。"""
    out: dict[str, Any] = {}
    for bkey in ("related", "burst", "same_room"):
        if bkey in raw and raw[bkey] is not None:
            out[bkey] = bool(raw[bkey])
    for fkey in ("valence_min", "valence_max", "tension_min", "tension_max"):
        if fkey in raw and raw[fkey] is not None:
            try:
                out[fkey] = float(raw[fkey])
            except (TypeError, ValueError):
                pass
    if "hours" in raw and isinstance(raw["hours"], (list, tuple)) and len(raw["hours"]) == 2:
        try:
            h0 = int(raw["hours"][0]) % 24
            h1 = int(raw["hours"][1]) % 24
            out["hours"] = (h0, h1)
        except (TypeError, ValueError):
            pass
    if "status" in raw:
        st_list = [s.lower() for s in _parse_key_list(raw["status"])]
        if st_list:
            out["status"] = st_list
    return out


def _conditions_met(entry: dict[str, Any], ctx: dict[str, Any] | None) -> bool:
    """检查条目是否满足 OIT 实时状态门控（未配置 conditions 直接放行）。"""
    cond = entry.get("conditions") or {}
    if not cond:
        return True
    if not ctx:
        return False
    for bkey in ("related", "burst", "same_room"):
        if bkey in cond and bool(ctx.get(bkey, False)) != cond[bkey]:
            return False
    val = ctx.get("valence")
    if "valence_min" in cond and (val is None or float(val) < cond["valence_min"]):
        return False
    if "valence_max" in cond and (val is None or float(val) > cond["valence_max"]):
        return False
    ten = ctx.get("tension")
    if "tension_min" in cond and (ten is None or float(ten) < cond["tension_min"]):
        return False
    if "tension_max" in cond and (ten is None or float(ten) > cond["tension_max"]):
        return False
    if "hours" in cond:
        hour = ctx.get("hour")
        if hour is None:
            return False
        h = int(hour) % 24
        h0, h1 = cond["hours"]
        if h0 <= h1:
            if not (h0 <= h <= h1):
                return False
        else:
            # 跨午夜区间，如 [22, 4]
            if not (h >= h0 or h <= h1):
                return False
    if "status" in cond:
        cur_st = str(ctx.get("status") or "").strip().lower()
        if not cur_st or cur_st not in cond["status"]:
            return False
    return True


def _parse_book_obj(obj: Any, source_tag: str) -> dict[str, Any]:
    defaults = {
        "scan_depth": DEFAULT_SCAN_DEPTH,
        "budget_chars": DEFAULT_BUDGET_CHARS,
        "max_entries": DEFAULT_MAX_ENTRIES,
        "recursive_depth": DEFAULT_RECURSIVE_DEPTH,
        "entries": [],
    }
    raw_entries: list[tuple[str, Any]] = []
    if isinstance(obj, list):
        raw_entries = [(f"{source_tag}:{i}", item) for i, item in enumerate(obj)]
    elif isinstance(obj, dict):
        defaults["scan_depth"] = _int_opt(obj.get("scan_depth", obj.get("scanDepth")), DEFAULT_SCAN_DEPTH, 1, 50)
        defaults["budget_chars"] = _int_opt(obj.get("budget_chars", obj.get("budgetChars")), DEFAULT_BUDGET_CHARS, 200, 12000)
        defaults["max_entries"] = _int_opt(obj.get("max_entries", obj.get("maxEntries")), DEFAULT_MAX_ENTRIES, 1, 24)
        defaults["recursive_depth"] = _int_opt(obj.get("recursive_depth", obj.get("recursiveDepth")), DEFAULT_RECURSIVE_DEPTH, 0, 5)
        ent = obj.get("entries")
        if isinstance(ent, list):
            raw_entries = [(f"{source_tag}:{i}", item) for i, item in enumerate(ent)]
        elif isinstance(ent, dict):
            for k, item in ent.items():
                raw_entries.append((f"{source_tag}:{k}", item))
    entries: list[dict[str, Any]] = []
    for fid, item in raw_entries:
        norm = _normalize_entry(item, fid)
        if norm:
            entries.append(norm)
    defaults["entries"] = entries
    return defaults


def _load_book_file(path: str, source_tag: str) -> dict[str, Any] | None:
    if not path or not os.path.isfile(path):
        return None
    try:
        st = os.stat(path)
        sig = (st.st_mtime_ns, st.st_size)
    except OSError:
        return None
    cached = _FILE_CACHE.get(path)
    if cached and cached[0] == sig:
        return cached[1]
    try:
        with open(path, "r", encoding="utf-8") as f:
            obj = json.load(f)
    except (OSError, ValueError, TypeError):
        return None
    parsed = _parse_book_obj(obj, source_tag)
    _FILE_CACHE[path] = (sig, parsed)
    return parsed


def lorebook_paths(folder: str, persona_name: str) -> list[tuple[str, str]]:
    """返回应加载的世界书文件列表：[(path, tag), ...]（先全局、后角色专属）。"""
    if not folder or not os.path.isdir(folder):
        return []
    out: list[tuple[str, str]] = []
    global_path = os.path.join(folder, LOREBOOK_GLOBAL_NAME)
    if os.path.isfile(global_path):
        out.append((global_path, "global"))
    base = os.path.basename(str(persona_name or "").strip())
    stem = os.path.splitext(base)[0] if base else ""
    if stem:
        personal = os.path.join(folder, stem + LOREBOOK_SUFFIX)
        if os.path.isfile(personal):
            out.append((personal, "persona"))
    return out


def _key_matches(key: str, text: str, text_low: str, case_sensitive: bool) -> bool:
    if not key:
        return False
    m = _REGEX_KEY_RE.match(key)
    if m:
        pattern, flag_str = m.group(1), m.group(2)
        flags = 0
        if "i" in flag_str or not case_sensitive:
            flags |= re.IGNORECASE
        if "m" in flag_str:
            flags |= re.MULTILINE
        if "s" in flag_str:
            flags |= re.DOTALL
        try:
            return bool(re.search(pattern, text, flags))
        except re.error:
            return False
    if case_sensitive:
        return key in text
    return key.lower() in text_low


def _entry_matches_text(entry: dict[str, Any], text: str, text_low: str) -> bool:
    if not text:
        return False
    cs = bool(entry.get("case_sensitive"))
    if not any(_key_matches(k, text, text_low, cs) for k in entry["keys"]):
        return False
    sec = entry.get("secondary_keys") or []
    if not sec:
        return True
    logic = entry.get("logic") or "and_any"
    hits = [_key_matches(k, text, text_low, cs) for k in sec]
    if logic == "and_any":
        return any(hits)
    if logic == "and_all":
        return all(hits)
    if logic == "not_any":
        return not any(hits)
    if logic == "not_all":
        return not all(hits)
    return any(hits)


def _persona_allowed(entry: dict[str, Any], persona_name: str) -> bool:
    allow = entry.get("personas") or []
    if not allow:
        return True
    base = os.path.basename(str(persona_name or "").strip())
    stem = os.path.splitext(base)[0]
    cands = {base.casefold(), stem.casefold()}
    return any(p in cands for p in allow)


def build_lorebook_note(
    folder: str,
    persona_name: str,
    messages: list[dict],
    *,
    extra_text: str = "",
    state: dict[str, Any] | None = None,
    context: dict[str, Any] | None = None,
    data_dir: str = "",
    rng: random.Random | None = None,
) -> str:
    """按近期对话、OIT 实时状态门控与可选语义相似度匹配世界书条目，返回贴入尾部动态区的 [OIT_LOREBOOK] 块。

    - 若无世界书文件或无命中条目，返回空字符串；
    - state（可选，按 pid 持有）用于维护 sticky 粘性与 cooldown 冷却计数；
    - context（可选）提供 related / valence / tension / burst / hour / status / same_room 状态门控。
    """
    paths = lorebook_paths(folder, persona_name)
    if not paths:
        return ""

    scan_depth = DEFAULT_SCAN_DEPTH
    budget_chars = DEFAULT_BUDGET_CHARS
    max_entries = DEFAULT_MAX_ENTRIES
    recursive_depth = DEFAULT_RECURSIVE_DEPTH
    entries: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    for path, tag in paths:
        book = _load_book_file(path, tag)
        if not book:
            continue
        # 角色专属世界书的顶层配置可覆盖默认/全局配置
        if tag == "persona" or not entries:
            scan_depth = book["scan_depth"]
            budget_chars = book["budget_chars"]
            max_entries = book["max_entries"]
            recursive_depth = book["recursive_depth"]
        for e in book["entries"]:
            if not _persona_allowed(e, persona_name):
                continue
            eid = f"{tag}:{e['id']}"
            if eid in seen_ids:
                continue
            seen_ids.add(eid)
            entries.append({**e, "_key": eid, "_idx": len(entries)})

    if not entries:
        return ""

    # 收集近期可见对话文本
    visible_texts: list[str] = []
    for m in (messages or []):
        if not isinstance(m, dict):
            continue
        if m.get("role") not in ("me", "ai"):
            continue
        if m.get("hold") or "pending_reply" in m:
            continue
        t = str(m.get("text") or "").strip()
        if t:
            visible_texts.append(t)
    extra = str(extra_text or "").strip()

    # 运行时状态（turn / sticky_until / cooldown_until）
    if state is None:
        state = {}
    turn = int(state.get("turn") or 0) + 1
    state["turn"] = turn
    sticky_until: dict[str, int] = state.setdefault("sticky_until", {})
    cooldown_until: dict[str, int] = state.setdefault("cooldown_until", {})
    rand = rng or random

    corpus_cache: dict[int, tuple[str, str]] = {}

    def scan_corpus(depth: int) -> tuple[str, str]:
        d = depth if depth > 0 else scan_depth
        hit = corpus_cache.get(d)
        if hit is not None:
            return hit
        chunks = visible_texts[-d:] if d > 0 else []
        if extra:
            chunks = chunks + [extra]
        joined = "\n".join(chunks)
        pair = (joined, joined.lower())
        corpus_cache[d] = pair
        return pair

    activated: dict[str, tuple[dict[str, Any], bool]] = {}  # _key -> (entry, from_sticky)

    # 1. 仍在粘性期内的条目优先续挂（仍须满足 OIT 状态门控）
    for e in entries:
        ek = e["_key"]
        if int(sticky_until.get(ek) or 0) >= turn and _conditions_met(e, context):
            activated[ek] = (e, True)

    # 2. 常驻条目 + 聊天正文首轮扫描
    newly_triggered: list[dict[str, Any]] = []
    for e in entries:
        ek = e["_key"]
        if ek in activated:
            continue
        if int(cooldown_until.get(ek) or 0) >= turn:
            continue
        if not _conditions_met(e, context):
            continue
        matched = False
        if e["constant"]:
            matched = True
        elif e["keys"]:
            text, text_low = scan_corpus(e["scan_depth"])
            if _entry_matches_text(e, text, text_low):
                matched = True
        if matched:
            prob = e["probability"]
            if prob < 100 and rand.randint(1, 100) > prob:
                continue
            activated[ek] = (e, False)
            newly_triggered.append(e)

    # 2b. 可选本地 ONNX 语义兜底触发（针对开启 semantic=true 且尚未被关键词命中的条目）
    sem_candidates = [
        e for e in entries
        if e.get("semantic") and e["_key"] not in activated
        and int(cooldown_until.get(e["_key"]) or 0) < turn
        and _conditions_met(e, context)
    ]
    if sem_candidates:
        try:
            from comm import comm_semantic
            if comm_semantic.embedding_available(data_dir):
                recent_q, _ = scan_corpus(min(3, scan_depth))
                if recent_q.strip():
                    entry_texts = [((e["title"] + "：" + e["content"]) if e["title"] else e["content"]) for e in sem_candidates]
                    vecs = comm_semantic.embed_texts([recent_q] + entry_texts, data_dir=data_dir)
                    if vecs and len(vecs) == len(entry_texts) + 1:
                        qv = vecs[0]
                        for e, ev in zip(sem_candidates, vecs[1:]):
                            sim = comm_semantic.cosine_sim(qv, ev)
                            if sim >= float(e.get("semantic_threshold") or 0.72):
                                prob = e["probability"]
                                if prob < 100 and rand.randint(1, 100) > prob:
                                    continue
                                activated[e["_key"]] = (e, False)
                                newly_triggered.append(e)
        except Exception:
            pass

    # 3. 递归扫描（已触发条目的正文可继续激活其他设定）
    frontier = [e for e in newly_triggered if not e["prevent_recursion"]]
    for _ in range(recursive_depth):
        if not frontier:
            break
        rec_text = "\n".join(e["content"] for e in frontier)
        rec_low = rec_text.lower()
        next_frontier: list[dict[str, Any]] = []
        for e in entries:
            ek = e["_key"]
            if ek in activated or e["exclude_recursion"] or not e["keys"]:
                continue
            if int(cooldown_until.get(ek) or 0) >= turn:
                continue
            if not _conditions_met(e, context):
                continue
            if _entry_matches_text(e, rec_text, rec_low):
                prob = e["probability"]
                if prob < 100 and rand.randint(1, 100) > prob:
                    continue
                activated[ek] = (e, False)
                if not e["prevent_recursion"]:
                    next_frontier.append(e)
        frontier = next_frontier

    if not activated:
        return ""

    # 4. 按优先级排序并执行预算截断
    ranked = sorted(
        activated.values(),
        key=lambda pair: (0 if pair[0]["constant"] else 1, -pair[0]["order"], pair[0]["_idx"]),
    )
    chosen: list[tuple[dict[str, Any], bool]] = []
    used_chars = 0
    for e, from_sticky in ranked:
        if len(chosen) >= max_entries:
            break
        line = f"- {e['title']}：{e['content']}" if e["title"] else f"- {e['content']}"
        if chosen and used_chars + len(line) > budget_chars:
            continue
        if not chosen and len(line) > budget_chars:
            line = line[: max(60, budget_chars - 1)] + "…"
        chosen.append((e, from_sticky))
        used_chars += len(line) + 1

    if not chosen:
        return ""

    # 5. 更新粘性与冷却状态（仅对最终入选的条目生效）
    lines: list[str] = []
    for e, from_sticky in chosen:
        ek = e["_key"]
        if not from_sticky and not e["constant"]:
            if e["sticky"] > 0:
                sticky_until[ek] = turn + e["sticky"] - 1
            if e["cooldown"] > 0:
                cd_start = (turn + e["sticky"] - 1) if e["sticky"] > 0 else turn
                cooldown_until[ek] = cd_start + e["cooldown"]
        line = f"- {e['title']}：{e['content']}" if e["title"] else f"- {e['content']}"
        if len(line) > budget_chars:
            line = line[: max(60, budget_chars - 1)] + "…"
        lines.append(line)

    # 清理过期的运行时键，避免长期堆积
    for d in (sticky_until, cooldown_until):
        stale = [k for k, v in d.items() if int(v or 0) < turn]
        for k in stale:
            d.pop(k, None)

    return "[OIT_LOREBOOK]\n【相关设定参考（仅与当前话题相关时自然融入，不要生硬背诵或复述设定原文）】\n" + "\n".join(lines)
