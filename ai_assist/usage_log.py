# -*- coding: utf-8 -*-
"""AI 模型用量持久化日志（JSONL）：仅记录脱敏元数据与 token 统计，不写入正文、图片、密钥或地址。"""

from __future__ import annotations

import hashlib
import json
import math
import os
import sys
import threading
from datetime import datetime, timedelta
from typing import Any

# 一次调用可含尝试行及完整耗时行。为万条混合事件留出空间，同时限制轮转后的体积。
MAX_BYTES = 16 * 1024 * 1024
KEEP_LINES = 12000

_lock = threading.Lock()
_override_path: str | None = None

DEFAULT_SETTINGS: dict[str, Any] = {
    "cycle_mode": "days",          # "days" | "monthly"
    "cycle_days": 7,               # cycle_mode=="days" 时的周期天数（1–90）
    "reset_day": 1,                # cycle_mode=="monthly" 时的重置日（1–28）
    "reset_hour": 0,               # 每日重置小时（0–23）
    "daily_token_budget": 0,       # 每日总 token 软预算提醒（0 为关闭）
    "large_context_threshold": 50000,  # 单次异常大输入预警阈值（0 为关闭）
}

CATEGORY_LABELS = {
    "all": "总",
    "comm": "沟通",
    "course": "课程",
    "practice": "刷题",
    "teaching": "教学",
    "memory": "记忆",
    "background": "后台",
    "other": "其他",
}
ORIGIN_LABELS = {"oit": "OIT", "orchestra": "Orchestra", "unknown": "历史未分类", "all": "全部来源"}
_MODULES = {"course", "comm", "practice", "memory", "other", "orchestra"}

CONTEXT_REASON_LABELS = {
    "reused": "会话复用",
    "new_session": "新建会话",
    "model_changed": "切换模型",
    "system_changed": "系统提示变更",
    "resume_failed": "续接失败",
    "resume_attempted": "尝试续接",
    "resume_replaced": "续接后会话已更换",
    "stateless": "无状态调用",
    "profile_changed": "配置变化",
    "history_changed": "历史变化",
    "branch_changed": "分支变化",
    "compressed": "压缩重建",
    "isolated": "主动隔离",
    "expired": "会话失效",
}

_COURSE_EXACT = {"课程", "课程教学", "摘要", "学习工坊", "素养框架", "学习报告", "学习报告评语", "英语素养"}
_COURSE_PREFIXES = ("课程", "刷题", "素养", "Stage 0", "文言", "学习工坊", "英语", "文学", "题库", "阅卷", "微课", "出题", "批改")
_COMM_EXACT = {"日常沟通", "后台沟通", "情景小屋", "长期记忆", "记忆整理", "后台分析", "图片识别", "联网搜索", "音乐复盘"}
_COMM_KEYWORDS = ("沟通", "小屋", "记忆", "分析", "识别", "搜索", "关系", "人设", "共读", "服装")

_BG_EXACT = {"摘要", "长期记忆", "记忆整理", "后台沟通", "后台分析", "音乐复盘", "过程评估", "压缩", "记忆压缩", "学习报告评语"}
_BG_PREFIXES = ("后台", "自动", "压缩", "记忆压缩")

_PLUS_NOTE = "注：Token 统计仅作额度消耗参考，不等同于官方 Plus 剩余额度。"


def set_path(path: str | None) -> None:
    """设置自定义日志路径（主要用于自检隔离）；传 None 恢复默认路径。"""
    global _override_path
    with _lock:
        _override_path = str(path) if path else None


def _is_check_process() -> bool:
    if os.environ.get("OIT_USAGE_LOG_DISABLED") == "1":
        return True
    argv0 = os.path.basename(str(sys.argv[0] if sys.argv else "")).lower()
    return argv0.startswith("_") and argv0.endswith("_check.py")


def log_path() -> str:
    with _lock:
        if _override_path:
            return _override_path
    import config
    return os.path.join(config.app_data_dir(), "ai_usage.jsonl")


def settings_path(path: str | None = None) -> str:
    target = path or log_path()
    base_dir = os.path.dirname(target) or "."
    return os.path.join(base_dir, "ai_usage_settings.json")


def _normalize_settings(raw: dict | None) -> dict[str, Any]:
    src = raw if isinstance(raw, dict) else {}
    mode = str(src.get("cycle_mode") or "days").strip().lower()
    if mode not in ("days", "monthly"):
        mode = "days"

    def _clamped_int(key: str, default: int, lo: int, hi: int) -> int:
        val = src.get(key)
        if isinstance(val, bool) or val is None:
            return default
        try:
            n = int(val)
        except (TypeError, ValueError):
            return default
        return max(lo, min(hi, n))

    return {
        "cycle_mode": mode,
        "cycle_days": _clamped_int("cycle_days", DEFAULT_SETTINGS["cycle_days"], 1, 90),
        "reset_day": _clamped_int("reset_day", DEFAULT_SETTINGS["reset_day"], 1, 28),
        "reset_hour": _clamped_int("reset_hour", DEFAULT_SETTINGS["reset_hour"], 0, 23),
        "daily_token_budget": _clamped_int("daily_token_budget", DEFAULT_SETTINGS["daily_token_budget"], 0, 500_000_000),
        "large_context_threshold": _clamped_int("large_context_threshold", DEFAULT_SETTINGS["large_context_threshold"], 0, 5_000_000),
    }


def load_settings(path: str | None = None) -> dict[str, Any]:
    sp = settings_path(path)
    try:
        with _lock:
            if not os.path.isfile(sp):
                return dict(DEFAULT_SETTINGS)
            with open(sp, "r", encoding="utf-8") as f:
                data = json.load(f)
        return _normalize_settings(data if isinstance(data, dict) else {})
    except (OSError, ValueError):
        return dict(DEFAULT_SETTINGS)


def save_settings(updates: dict[str, Any], path: str | None = None) -> dict[str, Any]:
    cur = load_settings(path)
    merged = {**cur, **(updates if isinstance(updates, dict) else {})}
    clean = _normalize_settings(merged)
    sp = settings_path(path)
    try:
        with _lock:
            parent = os.path.dirname(sp)
            if parent:
                os.makedirs(parent, exist_ok=True)
            tmp = sp + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(clean, f, ensure_ascii=False, indent=2)
            os.replace(tmp, sp)
    except OSError:
        pass
    return clean


def current_cycle_start(settings: dict[str, Any] | None = None, now: datetime | None = None) -> datetime:
    cfg = _normalize_settings(settings if settings is not None else load_settings())
    cur = now or datetime.now()
    hour = cfg["reset_hour"]
    if cfg["cycle_mode"] == "monthly":
        day = cfg["reset_day"]
        anchor = cur.replace(day=day, hour=hour, minute=0, second=0, microsecond=0)
        if cur < anchor:
            prev_month_end = cur.replace(day=1, hour=0, minute=0, second=0, microsecond=0) - timedelta(days=1)
            anchor = prev_month_end.replace(day=min(day, prev_month_end.day), hour=hour, minute=0, second=0, microsecond=0)
        return anchor
    cycle_days = cfg["cycle_days"]
    anchor = cur.replace(hour=hour, minute=0, second=0, microsecond=0)
    if cur < anchor:
        anchor -= timedelta(days=1)
    return anchor - timedelta(days=max(0, cycle_days - 1))


def _num(value: Any) -> int:
    if type(value) is int:
        return max(value, 0)
    return int(value) if type(value) is float and math.isfinite(value) and value >= 0 else 0


def agy_usage(previous: dict | None, current: dict, usage: dict | None) -> dict | None:
    """仅在同一会话的完整终态间取差；旧版会话仍沿用三项基线，独立缓存读取不抵扣输入。"""
    baseline = previous.get('agy_totals') if previous else None
    extras = previous.get('agy_extra') if previous else None
    if isinstance(usage, dict) and '_agy_cumulative' in usage:
        return usage
    current.pop('agy_totals', None)
    current.pop('agy_extra', None)
    if not current.get('id') or not isinstance(usage, dict):
        return usage

    def valid(n):
        return type(n) is int and n >= 0

    if not (any(valid(usage.get(k)) for k in ('input_tokens', 'prompt_tokens', 'promptTokenCount'))
            and any(valid(usage.get(k)) for k in ('output_tokens', 'completion_tokens', 'candidatesTokenCount'))):
        return usage
    parsed = parse_usage(usage)
    # 缓存缺失时基线留空；下轮重新上报的累计值不能全部算到当轮。
    cached = parsed['cached_tokens'] if parsed['cache_reported'] else None
    totals = [parsed['input_tokens'], parsed['output_tokens'], cached]
    current['agy_totals'] = totals
    extra = {k: usage[k] for k in ('cache_read_tokens', 'thinking_tokens') if valid(usage.get(k))}
    if 'thinking_tokens' not in extra and parsed['reasoning_tokens']:
        extra['thinking_tokens'] = parsed['reasoning_tokens']
    # 输入或输出回退代表会话计数重置；可选明细缺失或单项回退不能误清主计数。
    same = (previous and current['id'] == previous.get('id') and isinstance(baseline, list)
            and len(baseline) == 3 and all(map(valid, baseline[:2]))
            and totals[0] >= baseline[0] and totals[1] >= baseline[1])
    if not same:
        baseline = [0, 0, 0]
    if not same or not isinstance(extras, dict):
        extras = {}
    # 某轮不返回明细时不补零；下次出现再与最后一次已上报的数值相比。
    if extra or extras:
        current['agy_extra'] = {**extras, **extra}
    keys = ('input_tokens', 'output_tokens', 'cached_tokens')
    cumulative = dict(zip(keys, totals), **extra)
    if cached is None:
        cumulative.pop('cached_tokens')
    prior = dict(zip(keys, baseline))
    for k in extra:
        prior[k] = extras.get(k)
    delta = {k: n - prior[k] if valid(prior[k]) and n >= prior[k] else n for k, n in cumulative.items()}
    if not valid(baseline[2]) or cached is None or cached < baseline[2] or delta['cached_tokens'] > delta['input_tokens']:
        delta.pop('cached_tokens', None)
    delta['total_tokens'] = delta['input_tokens'] + delta['output_tokens']
    delta['_agy_cumulative'] = cumulative
    return delta


def _valid_tokens(n: Any) -> bool:
    return type(n) is int and 0 <= n <= 2**63 - 1


def parse_usage(usage: dict | None) -> dict[str, Any]:
    """统一解析原始协议、累计差分和账本行。数值字段保留兼容零值，有效性由标记表达。"""
    u = usage if isinstance(usage, dict) else {}
    for key in ("usageMetadata", "usage"):
        if isinstance(u.get(key), dict):
            u = u[key]
            break

    def amount(*names):
        return next((u[k] for k in names if _valid_tokens(u.get(k))), None)

    def detail(key, field):
        block = u.get(key)
        return block.get(field) if isinstance(block, dict) else None

    inp = amount("promptTokenCount", "input_tokens", "prompt_tokens")
    out = amount("candidatesTokenCount", "output_tokens", "completion_tokens")
    reasoning = amount("thoughtsTokenCount", "thinking_tokens", "reasoning_tokens")
    if reasoning is None:
        for key in ("output_tokens_details", "completion_tokens_details"):
            value = detail(key, "reasoning_tokens")
            if _valid_tokens(value):
                reasoning = value
                break
    # Gemini 的思考独立于正文，其他协议的思考已计入输出。
    gemini = "thoughtsTokenCount" in u
    output = (out or 0) + ((reasoning or 0) if gemini else 0)
    # 只有 Anthropic 原始输入不含缓存读写。AGY 独立读取不抵扣输入。
    write = amount("cache_creation_input_tokens", "cache_write_tokens") or 0
    size = inp or 0
    components = ("cache_read_input_tokens", "cache_creation_input_tokens")
    if "input_tokens" in u and any(key in u for key in components):
        size += (amount("cache_read_input_tokens") or 0) + write
        if inp is None or any(key in u and not _valid_tokens(u[key]) for key in components) or not _valid_tokens(size):
            size, inp = 0, None
    # 协议专属字段优先；冲突时不能把一个真实 0 被动抬高到其他别名的值。
    if "promptTokenCount" in u:
        hits = amount("cachedContentTokenCount")
    elif "cache_read_input_tokens" in u:
        hits = amount("cache_read_input_tokens")
    elif "prompt_cache_hit_tokens" in u:
        hits = amount("prompt_cache_hit_tokens")
    else:
        values = [detail(k, "cached_tokens") for k in ("input_tokens_details", "prompt_tokens_details")]
        values += [u.get("cached_input_tokens"), u.get("cached_tokens")]
        hits = next((v for v in values if _valid_tokens(v)), None)
    if hits is not None and hits > size:
        hits = None
    # v1–3 曾在缺失时写 0，不能逆推成已上报。只有原始协议值或带标记的零值可信。
    if hits == 0 and "cache_reported" not in u and "cached_tokens" in u and ("usage_version" in u or "event_type" in u):
        hits = None
    estimated = u.get("estimated") is True or u.get("usage_mode") == "estimated"
    reported = (inp is not None or out is not None or (gemini and reasoning is not None))
    reported = bool(reported and not estimated and u.get("usage_reported") is not False)
    input_ok = reported and inp is not None and u.get("input_reported") is not False
    cache_ok = input_ok and hits is not None and u.get("cache_reported") is not False
    cumulative = "_agy_cumulative" in u or u.get("usage_mode") == "delta"
    return {
        "input_tokens": size, "cached_tokens": hits if cache_ok else 0,
        "cache_read_tokens": amount("cache_read_tokens") or 0, "cache_write_tokens": write,
        "output_tokens": output, "reasoning_tokens": reasoning or 0,
        "usage_reported": reported, "input_reported": input_ok, "cache_reported": cache_ok,
        "estimated": estimated,
        "usage_mode": "estimated" if estimated else "delta" if cumulative else "single" if reported else "unknown",
    }


def usage_pair(usage: dict | None) -> tuple[int | None, int | None]:
    """实时回调复用账本解析；缺失或估算数据不伪装成服务商实测。"""
    stats = parse_usage(usage)
    return (stats["input_tokens"] if stats["input_reported"] else None,
            stats["cached_tokens"] if stats["cache_reported"] else None)


def cache_counts(events) -> dict[str, int]:
    """按实测输入 Token 加权；缺失缓存和完全无输入计量分开计次。"""
    counts = dict(measured=0, covered=0, hits=0, missing=0, zero=0, positive=0, unmetered=0)
    for event in events:
        size, hits = usage_pair(event)
        if not size:
            counts["unmetered"] += 1
            continue
        counts["measured"] += size
        if hits is None:
            counts["missing"] += 1
            continue
        counts["covered"] += size
        counts["hits"] += hits
        counts["positive" if hits else "zero"] += 1
    return counts


def _rotate_if_needed(target: str) -> None:
    try:
        if os.path.getsize(target) <= MAX_BYTES:
            return
        with open(target, "r", encoding="utf-8", errors="ignore") as f:
            lines = f.readlines()[-KEEP_LINES:]
        tmp = target + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.writelines(lines)
        os.replace(tmp, target)
    except OSError:
        pass


def category_of(task: str, is_course: bool = False) -> str:
    """将任务归类为 course（课程）、comm（沟通）或 other。"""
    t = str(task or "").strip()
    if is_course or t in _COURSE_EXACT or t.startswith(_COURSE_PREFIXES) or t.endswith("检验"):
        return "course"
    if t in _COMM_EXACT or any(k in t for k in _COMM_KEYWORDS):
        return "comm"
    return "other"


def is_background_task(task: str) -> bool:
    t = str(task or "").strip()
    return t in _BG_EXACT or t.startswith(_BG_PREFIXES)


def _is_ok_outcome(outcome: str) -> bool:
    out = str(outcome or "")
    return out == "成功" or out.startswith("降级")


def _is_retry_or_fail_row(row: dict[str, Any]) -> bool:
    out = str(row.get("outcome") or "")
    if row.get("is_retry") or out.startswith("降级"):
        return True
    return out not in ("", "成功")


def _resolve_write_target(path: str | None) -> str | None:
    if path is not None:
        return str(path)
    with _lock:
        if _override_path:
            return _override_path
    if _is_check_process():
        return None
    import config
    return os.path.join(config.app_data_dir(), "ai_usage.jsonl")


def _append_row(row: dict[str, Any], path: str | None = None) -> bool:
    target = _resolve_write_target(path)
    if not target:
        return False
    line = json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n"
    try:
        with _lock:
            parent = os.path.dirname(target)
            if parent:
                os.makedirs(parent, exist_ok=True)
            with open(target, "a", encoding="utf-8") as f:
                f.write(line)
            _rotate_if_needed(target)
        return True
    except OSError:
        return False


def _origin(row):
    origin = row.get("origin")
    if origin in ("oit", "orchestra"):
        return origin
    # 旧版本题目、学习时长事件不是模型请求，可以确定属于本体。
    return "oit" if row.get("event_type") in ("question_done", "study_time") else "unknown"


def _module(row):
    if _origin(row) == "orchestra":
        return "orchestra"
    module = row.get("module")
    if isinstance(module, str) and module in _MODULES and module != "orchestra":
        return module
    task = str(row.get("task") or "")
    if task in ("长期记忆", "记忆整理", "Dreaming", "记忆压缩"):
        return "memory"
    if task.startswith(("刷题", "沉浸刷题", "沉浸式刷题")) or row.get("event_type") == "question_done":
        return "practice"
    cat = row.get("category")
    return cat if cat in ("comm", "course", "other") else category_of(task)


def _matches(row, origin, category):
    if origin != "all" and _origin(row) != origin:
        return False
    if category == "all":
        return True
    if category == "background":
        return _row_is_bg(row)
    if category in ("course", "comm", "other"):
        return _row_category(row) == category
    return _module(row) == ("course" if category == "teaching" else category)


def _trace_fields(trace):
    if not isinstance(trace, dict):
        return {}
    fields = {}
    for k in ("call_id", "request_id", "attempt_id"):
        v = trace.get(k)
        if isinstance(v, str) and 0 < len(v) <= 96 and all(c.isascii() and (c.isalnum() or c in "-_.:") for c in v):
            fields[k] = v
    if type(trace.get('probe_cached')) is bool:
        fields['probe_cached'] = trace['probe_cached']
    for k in ("prepare_ms", "probe_ms", "spawn_ms", "first_ms", "generation_ms", "parse_ms", "send_ms", "tool_ms"):
        if _valid_tokens(trace.get(k)):
            fields[k] = trace[k]
    return fields


def record_entry(
    *,
    task: str,
    model: str,
    protocol: str,
    effort: str,
    outcome: str,
    elapsed_ms: int,
    usage: dict | None = None,
    reasoning_tokens: int | None = None,
    images: int = 0,
    is_course: bool = False,
    category: str = "",
    context_reason: str = "",
    is_bg: bool | None = None,
    is_retry: bool | None = None,
    origin: str = "oit",
    module: str = "",
    trace: dict | None = None,
    path: str | None = None,
) -> bool:
    """追加一条脱敏用量记录；自检进程未显式指定路径时跳过，避免污染正式数据目录。"""
    now = datetime.now()
    clean_task = str(task or "模型调用")[:40]
    stats = parse_usage(usage)
    if _valid_tokens(reasoning_tokens) and reasoning_tokens > stats["reasoning_tokens"]:
        stats["reasoning_tokens"] = reasoning_tokens
    cat = category if category in ("comm", "course", "other") else category_of(clean_task, is_course=is_course)
    bg_flag = is_background_task(clean_task) if is_bg is None else bool(is_bg)
    retry_flag = str(outcome or "").startswith("降级") if is_retry is None else bool(is_retry)
    row: dict[str, Any] = {
        "usage_version": 4,
        "event_type": "call",
        "origin": origin if origin in ("oit", "orchestra") else "unknown",
        "module": module,
        **_trace_fields(trace),
        "ts": now.isoformat(timespec="seconds"),
        "day": now.strftime("%Y-%m-%d"),
        "category": cat,
        "task": clean_task,
        "model": str(model or "默认").split("?")[0][:80],
        "protocol": str(protocol or "")[:20],
        "effort": str(effort or "默认")[:24],
        "images": max(0, int(images or 0)),
        "elapsed_ms": max(0, int(elapsed_ms or 0)),
        "outcome": str(outcome or "")[:60],
        "is_bg": bg_flag,
        "is_retry": retry_flag,
        **stats,
    }
    row["module"] = _module(row)
    row["category"] = _row_category(row)
    if is_bg is None and row["module"] == "memory":
        row["is_bg"] = True
    if protocol == 'cli' and isinstance(usage, dict) and isinstance(usage.get('_agy_cumulative'), dict):
        # 仅留原始计数用于对账，不保存会话编号、原始消息或未知扩展字段。
        raw = usage['_agy_cumulative']
        row['agy_cumulative'] = {k: _num(raw[k]) for k in ('input_tokens', 'output_tokens', 'cached_tokens',
                                                           'cache_read_tokens', 'thinking_tokens') if k in raw}
    if context_reason:
        row["context_reason"] = str(context_reason)[:40]
    return _append_row(row, path=path)


def record_question_done(
    *,
    course: str = "",
    task: str = "刷题完成",
    question_id: str = "",
    path: str | None = None,
) -> bool:
    """记录一道题完成（不含题面与答案，仅保存脱敏哈希用于单题平均消耗核算）。"""
    now = datetime.now()
    row: dict[str, Any] = {
        "usage_version": 4,
        "origin": "oit",
        "module": "practice",
        "event_type": "question_done",
        "ts": now.isoformat(timespec="seconds"),
        "day": now.strftime("%Y-%m-%d"),
        "category": "course",
        "course": str(course or "")[:32],
        "task": str(task or "刷题完成")[:40],
    }
    if question_id:
        row["qid_hash"] = hashlib.sha256(str(question_id).encode("utf-8")).hexdigest()[:12]
    return _append_row(row, path=path)


def record_study_seconds(
    seconds: float,
    *,
    course: str = "",
    source: str = "course",
    path: str | None = None,
) -> bool:
    """记录一段有效学习时长（秒），用于核算每有效学习小时消耗。"""
    sec = int(max(0.0, float(seconds or 0.0)))
    if sec <= 0:
        return False
    now = datetime.now()
    row: dict[str, Any] = {
        "usage_version": 4,
        "origin": "oit",
        "module": "course",
        "event_type": "study_time",
        "ts": now.isoformat(timespec="seconds"),
        "day": now.strftime("%Y-%m-%d"),
        "category": "course",
        "course": str(course or "")[:32],
        "source": str(source or "course")[:24],
        "seconds": sec,
    }
    return _append_row(row, path=path)


def _row_in_window(row: dict[str, Any], cutoff_day: str, cutoff_dt: datetime | None) -> bool:
    if cutoff_dt is not None:
        ts_raw = str(row.get("ts") or "")
        if ts_raw:
            try:
                return datetime.fromisoformat(ts_raw[:19]) >= cutoff_dt
            except ValueError:
                pass
        return str(row.get("day") or "") >= cutoff_dt.strftime("%Y-%m-%d")
    if cutoff_day and str(row.get("day") or "") < cutoff_day:
        return False
    return True


def _read_all_rows(days: int = 7, path: str | None = None, since_dt: datetime | None = None) -> list[dict[str, Any]]:
    target = path or log_path()
    if not os.path.isfile(target):
        return []
    cutoff_day = ""
    if since_dt is None and days and days > 0:
        cutoff_day = (datetime.now() - timedelta(days=days - 1)).strftime("%Y-%m-%d")
    out: list[dict[str, Any]] = []
    try:
        with _lock:
            with open(target, "r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        row = json.loads(line)
                    except ValueError:
                        continue
                    if not isinstance(row, dict):
                        continue
                    if not _row_in_window(row, cutoff_day, since_dt):
                        continue
                    # 旧版 Gemini 输出仅含正文，读取时统一口径，不改写原始日志。
                    if "usage_version" not in row and row.get("protocol") == "gemini":
                        row["output_tokens"] = _num(row.get("output_tokens")) + _num(row.get("reasoning_tokens"))
                    row["origin"] = _origin(row)
                    row["module"] = _module(row)
                    if (row.get("event_type") or "call") == "call":
                        # 历史账本没有缓存在场标记；未知的 0 只作兼容占位。
                        if "cache_reported" not in row and not _num(row.get("cached_tokens")):
                            row["cache_reported"] = False
                        if "usage_reported" not in row:
                            row["usage_reported"] = bool(_num(row.get("input_tokens")) or _num(row.get("output_tokens")))
                        row.update(parse_usage(row))
                    out.append(row)
    except OSError:
        return []
    return out


def read_entries(days: int = 7, path: str | None = None, since_dt: datetime | None = None,
                 *, origin: str = "all", category: str = "all") -> list[dict[str, Any]]:
    """读取 LLM 调用记录（排除 question_done / study_time 等统计事件）。"""
    return [
        row for row in _read_all_rows(days=days, path=path, since_dt=since_dt)
        if str(row.get("event_type") or "call") == "call" and _matches(row, origin, category)
    ]


def _read_focus_study_seconds_by_day(target_log_path: str, cutoff_day: str, since_dt: datetime | None) -> dict[str, float]:
    """从同目录 focus_log.json 汇总各天有效专注时长（秒），仅统计 study 段并扣除 idle。"""
    base_dir = os.path.dirname(target_log_path) or "."
    focus_file = os.path.join(base_dir, "focus_log.json")
    if not os.path.isfile(focus_file):
        return {}
    try:
        import securefile
        with securefile.open(focus_file, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        try:
            with open(focus_file, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            return {}
    recs = data.get("sessions", []) if isinstance(data, dict) else []
    if not isinstance(recs, list):
        return {}
    fmt = "%Y-%m-%d %H:%M:%S"
    study_segs: list[tuple[datetime, datetime]] = []
    idle_segs: dict[str, list[tuple[datetime, datetime]]] = {}
    for r in recs:
        if not isinstance(r, dict):
            continue
        k = r.get("k")
        try:
            st = datetime.strptime(str(r["s"]), fmt)
            en = datetime.strptime(str(r["e"]), fmt)
        except (KeyError, TypeError, ValueError):
            continue
        if en <= st:
            continue
        if k == "idle":
            idle_segs.setdefault(str(r.get("f") or ""), []).append((st, en))
        elif k == "study":
            study_segs.append((st, en))
    floor_dt = since_dt or (datetime.strptime(cutoff_day, "%Y-%m-%d") if cutoff_day else None)
    by_day: dict[str, float] = {}
    for st, en in study_segs:
        if floor_dt is not None:
            if en <= floor_dt:
                continue
            if st < floor_dt:
                st = floor_dt
        dur = (en - st).total_seconds()
        holes = idle_segs.get(st.strftime(fmt), [])
        for hs, he in holes:
            a, b = max(st, hs), min(en, he)
            if b > a:
                dur -= (b - a).total_seconds()
        if dur <= 0:
            continue
        day_key = st.strftime("%Y-%m-%d")
        by_day[day_key] = by_day.get(day_key, 0.0) + dur
    return by_day


def _empty_bucket() -> dict[str, int]:
    return {
        "calls": 0,
        "ok": 0,
        "measured_tokens": 0,
        "covered_tokens": 0,
        "unmetered": 0,
        "missing": 0,
        "positive": 0,
        "zero": 0,
        "estimated_calls": 0,
        "input_tokens": 0,
        "cached_tokens": 0,
        "cache_read_tokens": 0,
        "cache_write_tokens": 0,
        "output_tokens": 0,
        "reasoning_tokens": 0,
        "elapsed_ms": 0,
    }


def _add_bucket(bucket: dict[str, int], row: dict[str, Any]) -> None:
    bucket["calls"] += 1
    size = row.get("input_tokens") if row.get("input_reported") else None
    bucket["estimated_calls"] += int(bool(row.get("estimated")))
    if not size:
        bucket["unmetered"] += 1
    else:
        bucket["measured_tokens"] += size
        if row.get("cache_reported"):
            bucket["covered_tokens"] += size
            bucket["positive" if row.get("cached_tokens") else "zero"] += 1
        else:
            bucket["missing"] += 1
    if _is_ok_outcome(str(row.get("outcome") or "")):
        bucket["ok"] += 1
    for k in ("input_tokens", "cached_tokens", "cache_read_tokens", "cache_write_tokens", "output_tokens", "reasoning_tokens", "elapsed_ms"):
        bucket[k] += _num(row.get(k))


def _bucket_tokens(bucket: dict[str, int]) -> int:
    return bucket["input_tokens"] + bucket["output_tokens"]


def _row_category(row: dict[str, Any]) -> str:
    module = _module(row)
    if module in ("course", "practice"):
        return "course"
    return "comm" if module in ("comm", "memory") else "other"


def _row_is_bg(row: dict[str, Any]) -> bool:
    if isinstance(row.get("is_bg"), bool):
        return row["is_bg"]
    return _module(row) == "memory" or is_background_task(str(row.get("task") or ""))


def summary(
    days: int = 7,
    category: str = "all",
    path: str | None = None,
    *,
    cycle: bool = False,
    origin: str = "all",
    study_hours: float | None = None,
    questions_done: int | None = None,
) -> dict[str, Any]:
    target = path or log_path()
    cfg = load_settings(target)
    since_dt: datetime | None = None
    cutoff_day = ""
    if cycle:
        since_dt = current_cycle_start(cfg)
        window_label = f"当前重置周期（自 {since_dt.strftime('%m-%d %H:%M')} 起）"
    elif days and days > 0:
        cutoff_day = (datetime.now() - timedelta(days=days - 1)).strftime("%Y-%m-%d")
        window_label = f"近 {days} 天"
    else:
        window_label = "全部记录"

    raw_rows = _read_all_rows(days=days, path=target, since_dt=since_dt)
    if origin not in ORIGIN_LABELS:
        raise ValueError("无效用量来源")
    all_calls: list[dict[str, Any]] = []
    durations = []
    seen = set()
    budget_today = 0
    today = datetime.now().date().isoformat()
    q_seen: set[str] = set()
    q_count_events = 0
    event_study_by_day: dict[str, float] = {}
    for r in raw_rows:
        et = str(r.get("event_type") or "call")
        if et == "call":
            # 仅在有完整的尝试身份时去重；不以时间、模型、Token 数推断。
            identity = tuple(r.get(k) for k in ("call_id", "request_id", "attempt_id"))
            if all(isinstance(part, str) and part for part in identity):
                if identity in seen:
                    continue
                seen.add(identity)
            if r.get("day") == today:
                budget_today += _bucket_tokens(r)
        if origin != "all" and r["origin"] != origin:
            continue
        if et == "question_done":
            qh = str(r.get("qid_hash") or "")
            if qh:
                key = f"{r.get('day') or ''}:{qh}"
                if key not in q_seen:
                    q_seen.add(key)
                    q_count_events += 1
            else:
                q_count_events += 1
        elif et == "study_time":
            dk = str(r.get("day") or "")
            event_study_by_day[dk] = event_study_by_day.get(dk, 0.0) + float(_num(r.get("seconds")))
        elif et == "call":
            all_calls.append(r)
        elif et == "duration":
            durations.append(r)

    cat_filter = category if category in CATEGORY_LABELS else "all"
    by_category = {k: _empty_bucket() for k in ("comm", "course", "other")}
    rows: list[dict[str, Any]] = []
    for row in all_calls:
        rc = _row_category(row)
        _add_bucket(by_category[rc], row)
        if _matches(row, origin, cat_filter):
            rows.append(row)

    by_origin: dict[str, dict[str, int]] = {}
    by_module: dict[str, dict[str, int]] = {}
    duration_ms = duration_count = 0
    seen_duration = set()
    for r in durations:
        if not _matches(r, origin, cat_filter) or not _valid_tokens(r.get("elapsed_ms")):
            continue
        cid = r.get("call_id")
        if isinstance(cid, str) and cid:
            if cid in seen_duration:
                continue
            seen_duration.add(cid)
        duration_ms += r["elapsed_ms"]
        duration_count += 1
    total = _empty_bucket()
    today_b = _empty_bucket()
    retry_failed = _empty_bucket()
    background = _empty_bucket()
    by_task: dict[str, dict[str, int]] = {}
    by_model: dict[str, dict[str, int]] = {}
    by_day: dict[str, dict[str, int]] = {}
    context_reasons: dict[str, int] = {}
    large_thr = cfg["large_context_threshold"]
    large_calls: list[dict[str, Any]] = []

    for row in rows:
        _add_bucket(total, row)
        _add_bucket(by_origin.setdefault(row["origin"], _empty_bucket()), row)
        _add_bucket(by_module.setdefault(row["module"], _empty_bucket()), row)
        day_k = str(row.get("day") or "")
        if day_k == today:
            _add_bucket(today_b, row)
        if _is_retry_or_fail_row(row):
            _add_bucket(retry_failed, row)
        if _row_is_bg(row):
            _add_bucket(background, row)
        tk = str(row.get("task") or "模型调用")
        mk = str(row.get("model") or "默认")
        _add_bucket(by_task.setdefault(tk, _empty_bucket()), row)
        _add_bucket(by_model.setdefault(mk, _empty_bucket()), row)
        if day_k:
            _add_bucket(by_day.setdefault(day_k, _empty_bucket()), row)
        cr = str(row.get("context_reason") or "").strip()
        if cr:
            context_reasons[cr] = context_reasons.get(cr, 0) + 1
        if large_thr > 0 and _num(row.get("input_tokens")) >= large_thr:
            large_calls.append({
                "ts": str(row.get("ts") or ""),
                "task": tk,
                "model": mk,
                "input_tokens": _num(row.get("input_tokens")),
                "cached_tokens": _num(row.get("cached_tokens")),
            })

    total_tok = _bucket_tokens(total)
    course_tok = sum(_bucket_tokens(by_module[key]) for key in ("course", "practice") if key in by_module)

    q_total = int(questions_done) if questions_done is not None else q_count_events
    avg_per_question = round(course_tok / q_total, 1) if q_total > 0 and cat_filter != "teaching" else None

    if origin not in ("oit", "all") or cat_filter not in ("all", "course", "teaching", "practice"):
        eff_hours, q_total, avg_per_question = 0.0, 0, None
    elif study_hours is not None:
        eff_hours = max(0.0, float(study_hours))
    else:
        focus_by_day = _read_focus_study_seconds_by_day(target, cutoff_day, since_dt)
        merged_days = set(focus_by_day) | set(event_study_by_day)
        total_sec = sum(max(focus_by_day.get(d, 0.0), event_study_by_day.get(d, 0.0)) for d in merged_days)
        eff_hours = round(total_sec / 3600.0, 2)
    avg_per_hour = round(course_tok / eff_hours, 1) if eff_hours > 0 else None

    cache_trend = [
        {
            "day": dk,
            "input_tokens": b["input_tokens"],
            "cached_tokens": b["cached_tokens"],
            "hit_rate": _rate(b["cached_tokens"], b["covered_tokens"]),
            "coverage": _rate(b["covered_tokens"], b["measured_tokens"]),
        }
        for dk, b in sorted(by_day.items())
        if b["input_tokens"] > 0
    ]
    cache_delta = None
    if len(cache_trend) >= 2 and cache_trend[-1]["hit_rate"] is not None and cache_trend[0]["hit_rate"] is not None:
        cache_delta = round(cache_trend[-1]["hit_rate"] - cache_trend[0]["hit_rate"], 1)

    warnings: list[str] = []
    daily_budget = cfg["daily_token_budget"]
    if daily_budget > 0 and budget_today >= daily_budget:
        warnings.append(f"今日全局消耗 {budget_today:,} tokens，已达软预算 {daily_budget:,}。")
    if large_calls:
        max_in = max(c["input_tokens"] for c in large_calls)
        warnings.append(f"检测到 {len(large_calls)} 次大上下文请求（单次阈值 {large_thr:,}，最高 {max_in:,} 输入 tokens）。")

    return {
        "days": days,
        "cycle": cycle,
        "window_label": window_label,
        "category": cat_filter,
        "origin": origin,
        "by_origin": by_origin,
        "by_module": by_module,
        "request_count": len({r['request_id'] for r in rows if isinstance(r.get('request_id'), str) and r['request_id']}),
        "attempt_count": sum(bool(r.get('attempt_id')) for r in rows),
        "duration_count": duration_count,
        "duration_ms": duration_ms,
        "avg_duration_ms": round(duration_ms / duration_count, 1) if duration_count else None,
        "hit_rate": _rate(total["cached_tokens"], total["covered_tokens"]),
        "coverage": _rate(total["covered_tokens"], total["measured_tokens"]),
        "path": target,
        "settings": cfg,
        "total": total,
        "today": today_b,
        "by_category": by_category,
        "by_task": by_task,
        "by_model": by_model,
        "retry_failed": {
            **retry_failed,
            "token_share_pct": round(_bucket_tokens(retry_failed) * 100.0 / total_tok, 1) if total_tok > 0 else 0.0,
            "call_share_pct": round(retry_failed["calls"] * 100.0 / total["calls"], 1) if total["calls"] > 0 else 0.0,
        },
        "background": {
            **background,
            "token_share_pct": round(_bucket_tokens(background) * 100.0 / total_tok, 1) if total_tok > 0 else 0.0,
            "call_share_pct": round(background["calls"] * 100.0 / total["calls"], 1) if total["calls"] > 0 else 0.0,
        },
        "questions_done": q_total,
        "avg_tokens_per_question": avg_per_question,
        "study_hours": eff_hours,
        "avg_tokens_per_study_hour": avg_per_hour,
        "cache_trend": cache_trend,
        "cache_trend_delta": cache_delta,
        "context_reasons": context_reasons,
        "large_context_calls": large_calls,
        "warnings": warnings,
        "entries": rows,
    }


def _rate(num: int, den: int) -> float | None:
    return round(num * 100.0 / den, 1) if den > 0 else None


def _hit(b: dict[str, int]) -> str:
    return _pct(b["cached_tokens"], b["covered_tokens"]) if b["covered_tokens"] else "未提供"


def _pct(num: int, den: int) -> str:
    return f"{(num * 100.0 / den):.1f}%" if den > 0 else "0.0%"


def _extra_reads(b: dict[str, int]) -> str:
    n = _num(b.get('cache_read_tokens'))
    return f"独立缓存读取 {n:,}  " if n else ""


def _fmt_bucket(b: dict[str, int]) -> str:
    coverage = _pct(b["covered_tokens"], b["measured_tokens"]) if b["measured_tokens"] else "未提供"
    hits = f"{b['cached_tokens']:,} / {_hit(b)}" if b["covered_tokens"] else "未提供"
    return (
        f"调用 {b['calls']}（成功 {b['ok']}）  "
        f"输入 {b['input_tokens']:,}（缓存命中 {hits}，覆盖 {coverage}，"
        f"写缓存 {b['cache_write_tokens']:,}）  {_extra_reads(b)}"
        f"输出 {b['output_tokens']:,}（推理 {b['reasoning_tokens']:,} / {_pct(b['reasoning_tokens'], b['output_tokens'])}）"
    )


def format_report(
    days: int = 7,
    recent_limit: int = 40,
    category: str = "all",
    path: str | None = None,
    *,
    cycle: bool = False,
    origin: str = "all",
) -> str:
    s = summary(days=days, category=category, path=path, cycle=cycle, origin=origin)
    label = CATEGORY_LABELS.get(s["category"], "总")
    lines = [
        f"视图：{label}  |  来源：{ORIGIN_LABELS[origin]}  |  范围：{s['window_label']}  |  日志文件：{s['path']}",
        _PLUS_NOTE,
    ]
    for w in s["warnings"]:
        lines.append(f"[预警] {w}")
    lines.append(f"今日汇总：{_fmt_bucket(s['today'])}")
    lines.append(f"{s['window_label']}：{_fmt_bucket(s['total'])}")

    total = s["total"]
    if total["missing"] or total["unmetered"]:
        lines.append(f"无输入计量 {total['unmetered']} 次（含估算 {total['estimated_calls']} 次） · 未提供缓存 {total['missing']} 次")
    if s["duration_count"]:
        lines.append(f"全链路平均耗时 {s['avg_duration_ms']/1000:.2f} 秒（{s['duration_count']} 次完整调用）")
    if s["attempt_count"] and s["attempt_count"] != s["duration_count"]:
        lines.append(f"已追踪 {s['request_count']} 个模型请求 · {s['attempt_count']} 次发送尝试")
    if origin == "all" and s["by_origin"]:
        lines.append("按来源：" + " · ".join(f"{ORIGIN_LABELS[k]} {_bucket_tokens(b):,} Token" for k, b in s["by_origin"].items()))

    rf = s["retry_failed"]
    bg = s["background"]
    lines.append("\n【效率与损耗指标】")
    if s["avg_tokens_per_question"] is not None:
        lines.append(f"  单道题平均消耗：{s['avg_tokens_per_question']:,.1f} tokens/题（样本 {s['questions_done']} 题）")
    elif origin in ("oit", "all") and category in ("all", "course", "practice"):
        lines.append("  单道题平均消耗：暂无完成题目样本")
    if s["avg_tokens_per_study_hour"] is not None:
        lines.append(f"  有效学习小时消耗：{s['avg_tokens_per_study_hour']:,.1f} tokens/小时（样本 {s['study_hours']:.2f} 小时）")
    elif origin in ("oit", "all") and category in ("all", "course", "practice", "teaching"):
        lines.append("  有效学习小时消耗：暂无有效学习时长样本")
    lines.append(
        f"  重试与失败消耗：{_bucket_tokens(rf):,} tokens（占总 {rf['token_share_pct']:.1f}%）| "
        f"{rf['calls']} 次（占调用 {rf['call_share_pct']:.1f}%）"
    )
    lines.append(
        f"  后台任务消耗：{_bucket_tokens(bg):,} tokens（占总 {bg['token_share_pct']:.1f}%）| "
        f"{bg['calls']} 次（占调用 {bg['call_share_pct']:.1f}%）"
    )

    if s["cache_trend"]:
        trend_s = "  ".join(f"{t['day'][5:]}:{t['hit_rate']:.1f}%" if t["hit_rate"] is not None else
                            f"{t['day'][5:]}:未提供" for t in s["cache_trend"][-7:])
        delta = s["cache_trend_delta"]
        delta_s = f"（首末变化 {delta:+.1f}pp）" if delta is not None else ""
        lines.append(f"  缓存命中率趋势：{trend_s}{delta_s}")

    if s["context_reasons"]:
        parts = [
            f"{CONTEXT_REASON_LABELS.get(k, k)} {v}"
            for k, v in sorted(s["context_reasons"].items(), key=lambda kv: -kv[1])
        ]
        lines.append("  上下文重建/复用诊断：" + " | ".join(parts))

    if s["category"] == "all" and origin in ("all", "oit"):
        bc = s["by_category"]
        lines.append(f"\n【三大类汇总（{s['window_label']}）】")
        for key, title in (("comm", "沟通"), ("course", "课程"), ("other", "其他")):
            b = bc[key]
            if b["calls"] or key != "other":
                lines.append(
                    f"  {title}：{_hit(b)} 命中 | "
                    f"输入 {b['input_tokens']:,} | 输出 {b['output_tokens']:,}（推理 {b['reasoning_tokens']:,}）| {b['calls']} 次"
                )
    if s["by_task"]:
        lines.append("\n【按模块汇总】")
        for name, b in sorted(s["by_task"].items(), key=lambda kv: -(kv[1]["input_tokens"] + kv[1]["output_tokens"])):
            lines.append(
                f"  {name}：{_hit(b)} 命中 | "
                f"输入 {b['input_tokens']:,} | 输出 {b['output_tokens']:,}（推理 {b['reasoning_tokens']:,}）| {b['calls']} 次"
            )
    if s["by_model"]:
        lines.append("\n【按模型汇总】")
        for name, b in sorted(s["by_model"].items(), key=lambda kv: -(kv[1]["input_tokens"] + kv[1]["output_tokens"])):
            lines.append(
                f"  {name}：{_hit(b)} 命中 | "
                f"输入 {b['input_tokens']:,} | 输出 {b['output_tokens']:,}（推理 {b['reasoning_tokens']:,}）| {b['calls']} 次"
            )
    entries = s["entries"]
    if not entries:
        lines.append("\n暂无用量记录。")
        return "\n".join(lines)
    lines.append(f"\n【最近 {min(recent_limit, len(entries))} 条请求】")
    for row in reversed(entries[-recent_limit:] if recent_limit > 0 else []):
        ts = str(row.get("ts") or "")[5:].replace("T", " ")
        source = f"[{ORIGIN_LABELS[row['origin']]}] " if origin == "all" else ""
        inp = _num(row.get("input_tokens"))
        inp = f"{inp:,}" if row.get("input_reported") else (f"约{inp:,}" if row.get("estimated") else "未提供")
        cac = f"{row['cached_tokens']:,}" if row.get("cache_reported") else "未提供"
        out = _num(row.get("output_tokens"))
        rea = _num(row.get("reasoning_tokens"))
        ms = _num(row.get("elapsed_ms"))
        img = _num(row.get("images"))
        img_s = f" {img}图" if img else ""
        cr = str(row.get("context_reason") or "").strip()
        cr_s = f" [{CONTEXT_REASON_LABELS.get(cr, cr)}]" if cr else ""
        lines.append(
            f"  {ts}  {source}{row.get('task')} · {row.get('model')} ({row.get('effort')}){img_s}{cr_s}  "
            f"入 {inp}/缓 {cac}  {_extra_reads(row)}出 {out:,}/推 {rea:,}  {ms / 1000.0:.2f}s  {row.get('outcome')}"
        )
    return "\n".join(lines)


def clear(path: str | None = None, *, origin: str = "all", category: str = "all") -> bool:
    """按来源与业务筛选清空；保留无关原始行和损坏行，写完再原子替换。"""
    if origin not in ORIGIN_LABELS or category not in CATEGORY_LABELS:
        return False
    target = str(path or log_path())
    with _lock:
        if not os.path.isfile(target):
            return True
        tmp = target + ".clear.tmp"
        try:
            if origin == category == "all":
                os.remove(target)
                return True
            with open(target, "rb") as src, open(tmp, "wb") as dest:
                for line in src:
                    try:
                        row = json.loads(line)
                    except (ValueError, UnicodeError):
                        row = None
                    if not isinstance(row, dict) or not _matches(row, origin, category):
                        dest.write(line)
            os.replace(tmp, target)
            return True
        except OSError:
            return False
        finally:
            try:
                os.remove(tmp)
            except OSError:
                pass
