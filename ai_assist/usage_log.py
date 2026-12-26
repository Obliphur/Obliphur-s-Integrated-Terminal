# -*- coding: utf-8 -*-
"""AI 模型用量持久化日志（JSONL）：仅记录脱敏元数据与 token 统计，不写入正文、图片、密钥或地址。"""

from __future__ import annotations

import json
import os
import sys
import threading
import time
from datetime import datetime, timedelta
from typing import Any

MAX_BYTES = 2 * 1024 * 1024
KEEP_LINES = 2000

_lock = threading.Lock()
_override_path: str | None = None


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


def _num(value: Any) -> int:
    return int(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0 else 0


def parse_usage(usage: dict | None) -> dict[str, int]:
    """统一提取输入 / 缓存命中 / 缓存写入 / 输出 / 推理 token。"""
    if not isinstance(usage, dict):
        return {"input_tokens": 0, "cached_tokens": 0, "cache_write_tokens": 0,
                "output_tokens": 0, "reasoning_tokens": 0}
    # 原生 Gemini usageMetadata
    if "promptTokenCount" in usage or "candidatesTokenCount" in usage or "thoughtsTokenCount" in usage:
        return {
            "input_tokens": _num(usage.get("promptTokenCount")),
            "cached_tokens": _num(usage.get("cachedContentTokenCount")),
            "cache_write_tokens": 0,
            "output_tokens": _num(usage.get("candidatesTokenCount")) + _num(usage.get("thoughtsTokenCount")),
            "reasoning_tokens": _num(usage.get("thoughtsTokenCount")),
        }
    # OpenAI Responses API usage（含 input_tokens_details，区别于 Anthropic）
    if "input_tokens" in usage and isinstance(usage.get("input_tokens_details"), dict):
        in_det = usage.get("input_tokens_details") or {}
        out_det = usage.get("output_tokens_details")
        reasoning = _num(out_det.get("reasoning_tokens") if isinstance(out_det, dict) else 0)
        return {
            "input_tokens": _num(usage.get("input_tokens")),
            "cached_tokens": _num(in_det.get("cached_tokens")),
            "cache_write_tokens": 0,
            "output_tokens": _num(usage.get("output_tokens")),
            "reasoning_tokens": reasoning,
        }
    # Anthropic usage（input_tokens 不含 cache_read/cache_creation，此处合并为总输入口径）
    if "input_tokens" in usage:
        read = _num(usage.get("cache_read_input_tokens"))
        write = _num(usage.get("cache_creation_input_tokens"))
        out_det = usage.get("output_tokens_details")
        reasoning = _num(out_det.get("reasoning_tokens") if isinstance(out_det, dict) else 0)
        return {
            "input_tokens": _num(usage.get("input_tokens")) + read + write,
            "cached_tokens": read,
            "cache_write_tokens": write,
            "output_tokens": _num(usage.get("output_tokens")),
            "reasoning_tokens": reasoning,
        }
    # OpenAI / DeepSeek usage
    prompt_det = usage.get("prompt_tokens_details")
    cached = _num(usage.get("prompt_cache_hit_tokens")) or _num(
        prompt_det.get("cached_tokens") if isinstance(prompt_det, dict) else 0
    )
    comp_det = usage.get("completion_tokens_details") or usage.get("output_tokens_details")
    reasoning = _num(comp_det.get("reasoning_tokens") if isinstance(comp_det, dict) else 0)
    return {
        "input_tokens": _num(usage.get("prompt_tokens")),
        "cached_tokens": cached,
        "cache_write_tokens": 0,
        "output_tokens": _num(usage.get("completion_tokens")),
        "reasoning_tokens": reasoning,
    }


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


CATEGORY_LABELS = {
    "all": "总",
    "comm": "沟通",
    "course": "课程",
}

_COURSE_EXACT = {"课程", "课程教学", "摘要", "学习工坊", "素养框架", "学习报告", "英语素养"}
_COURSE_PREFIXES = ("课程", "刷题", "素养", "Stage 0", "文言", "学习工坊", "英语", "文学", "题库", "阅卷", "微课", "出题", "批改")
_COMM_EXACT = {"日常沟通", "后台沟通", "情景小屋", "长期记忆", "记忆整理", "后台分析", "图片识别", "联网搜索", "音乐复盘"}
_COMM_KEYWORDS = ("沟通", "小屋", "记忆", "分析", "识别", "搜索", "关系", "人设", "共读", "服装")


def category_of(task: str, is_course: bool = False) -> str:
    """将任务归类为 course（课程）、comm（沟通）或 other。"""
    t = str(task or "").strip()
    if is_course or t in _COURSE_EXACT or t.startswith(_COURSE_PREFIXES) or t.endswith("检验"):
        return "course"
    if t in _COMM_EXACT or any(k in t for k in _COMM_KEYWORDS):
        return "comm"
    return "other"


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
    path: str | None = None,
) -> bool:
    """追加一条脱敏用量记录；自检进程未显式指定路径时跳过，避免污染正式数据目录。"""
    target = path
    if target is None:
        with _lock:
            target = _override_path
        if not target:
            if _is_check_process():
                return False
            import config
            target = os.path.join(config.app_data_dir(), "ai_usage.jsonl")
    now = datetime.now()
    stats = parse_usage(usage)
    if isinstance(reasoning_tokens, int) and reasoning_tokens > stats["reasoning_tokens"]:
        stats["reasoning_tokens"] = reasoning_tokens
    cat = category if category in ("comm", "course", "other") else category_of(task, is_course=is_course)
    row = {
        "usage_version": 2,
        "ts": now.isoformat(timespec="seconds"),
        "day": now.strftime("%Y-%m-%d"),
        "category": cat,
        "task": str(task or "模型调用")[:40],
        "model": str(model or "默认").split("?")[0][:80],
        "protocol": str(protocol or "")[:20],
        "effort": str(effort or "默认")[:24],
        "images": max(0, int(images or 0)),
        "elapsed_ms": max(0, int(elapsed_ms or 0)),
        "outcome": str(outcome or "")[:60],
        **stats,
    }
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


def read_entries(days: int = 7, path: str | None = None) -> list[dict[str, Any]]:
    target = path or log_path()
    if not os.path.isfile(target):
        return []
    cutoff = ""
    if days and days > 0:
        cutoff = (datetime.now() - timedelta(days=days - 1)).strftime("%Y-%m-%d")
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
                    if cutoff and str(row.get("day") or "") < cutoff:
                        continue
                    # 旧版 Gemini 输出仅含正文，读取时统一口径，不改写原始日志。
                    if "usage_version" not in row and row.get("protocol") == "gemini":
                        row["output_tokens"] = _num(row.get("output_tokens")) + _num(row.get("reasoning_tokens"))
                    out.append(row)
    except OSError:
        return []
    return out


def _empty_bucket() -> dict[str, int]:
    return {
        "calls": 0,
        "ok": 0,
        "input_tokens": 0,
        "cached_tokens": 0,
        "cache_write_tokens": 0,
        "output_tokens": 0,
        "reasoning_tokens": 0,
        "elapsed_ms": 0,
    }


def _add_bucket(bucket: dict[str, int], row: dict[str, Any]) -> None:
    bucket["calls"] += 1
    outcome = str(row.get("outcome") or "")
    if outcome == "成功" or outcome.startswith("降级"):
        bucket["ok"] += 1
    for k in ("input_tokens", "cached_tokens", "cache_write_tokens", "output_tokens", "reasoning_tokens", "elapsed_ms"):
        bucket[k] += _num(row.get(k))


def _row_category(row: dict[str, Any]) -> str:
    raw = str(row.get("category") or "")
    if raw in ("comm", "course", "other"):
        return raw
    return category_of(str(row.get("task") or ""))


def summary(days: int = 7, category: str = "all", path: str | None = None) -> dict[str, Any]:
    all_rows = read_entries(days=days, path=path)
    cat_filter = category if category in ("all", "comm", "course") else "all"
    by_category = {k: _empty_bucket() for k in ("comm", "course", "other")}
    rows: list[dict[str, Any]] = []
    for row in all_rows:
        rc = _row_category(row)
        _add_bucket(by_category[rc], row)
        if cat_filter == "all" or rc == cat_filter:
            rows.append(row)
    today = datetime.now().strftime("%Y-%m-%d")
    total = _empty_bucket()
    today_b = _empty_bucket()
    by_task: dict[str, dict[str, int]] = {}
    by_model: dict[str, dict[str, int]] = {}
    for row in rows:
        _add_bucket(total, row)
        if str(row.get("day") or "") == today:
            _add_bucket(today_b, row)
        tk = str(row.get("task") or "模型调用")
        mk = str(row.get("model") or "默认")
        _add_bucket(by_task.setdefault(tk, _empty_bucket()), row)
        _add_bucket(by_model.setdefault(mk, _empty_bucket()), row)
    return {
        "days": days,
        "category": cat_filter,
        "path": path or log_path(),
        "total": total,
        "today": today_b,
        "by_category": by_category,
        "by_task": by_task,
        "by_model": by_model,
        "entries": rows,
    }


def _pct(num: int, den: int) -> str:
    return f"{(num * 100.0 / den):.1f}%" if den > 0 else "0.0%"


def _fmt_bucket(b: dict[str, int]) -> str:
    return (
        f"调用 {b['calls']}（成功 {b['ok']}）  "
        f"输入 {b['input_tokens']:,}（缓存命中 {b['cached_tokens']:,} / {_pct(b['cached_tokens'], b['input_tokens'])}，"
        f"写缓存 {b['cache_write_tokens']:,}）  "
        f"输出 {b['output_tokens']:,}（推理 {b['reasoning_tokens']:,} / {_pct(b['reasoning_tokens'], b['output_tokens'])}）"
    )


def format_report(days: int = 7, recent_limit: int = 40, category: str = "all", path: str | None = None) -> str:
    s = summary(days=days, category=category, path=path)
    label = CATEGORY_LABELS.get(s["category"], "总")
    lines = [
        f"视图：{label}  |  日志文件：{s['path']}",
        f"今日汇总：{_fmt_bucket(s['today'])}",
        f"近 {days} 天：{_fmt_bucket(s['total'])}",
    ]
    if s["category"] == "all":
        bc = s["by_category"]
        lines.append("\n【三大类汇总（近 {} 天）】".format(days))
        for key, title in (("comm", "沟通"), ("course", "课程"), ("other", "其他")):
            b = bc[key]
            if b["calls"] or key != "other":
                lines.append(
                    f"  {title}：{_pct(b['cached_tokens'], b['input_tokens'])} 命中 | "
                    f"输入 {b['input_tokens']:,} | 输出 {b['output_tokens']:,}（推理 {b['reasoning_tokens']:,}）| {b['calls']} 次"
                )
    if s["by_task"]:
        lines.append("\n【按模块汇总】")
        for name, b in sorted(s["by_task"].items(), key=lambda kv: -(kv[1]["input_tokens"] + kv[1]["output_tokens"])):
            lines.append(
                f"  {name}：{_pct(b['cached_tokens'], b['input_tokens'])} 命中 | "
                f"输入 {b['input_tokens']:,} | 输出 {b['output_tokens']:,}（推理 {b['reasoning_tokens']:,}）| {b['calls']} 次"
            )
    if s["by_model"]:
        lines.append("\n【按模型汇总】")
        for name, b in sorted(s["by_model"].items(), key=lambda kv: -(kv[1]["input_tokens"] + kv[1]["output_tokens"])):
            lines.append(
                f"  {name}：{_pct(b['cached_tokens'], b['input_tokens'])} 命中 | "
                f"输入 {b['input_tokens']:,} | 输出 {b['output_tokens']:,}（推理 {b['reasoning_tokens']:,}）| {b['calls']} 次"
            )
    entries = s["entries"]
    if not entries:
        lines.append("\n暂无用量记录。")
        return "\n".join(lines)
    lines.append(f"\n【最近 {min(recent_limit, len(entries))} 条请求】")
    for row in reversed(entries[-recent_limit:]):
        ts = str(row.get("ts") or "")[5:].replace("T", " ")
        inp = _num(row.get("input_tokens"))
        cac = _num(row.get("cached_tokens"))
        out = _num(row.get("output_tokens"))
        rea = _num(row.get("reasoning_tokens"))
        ms = _num(row.get("elapsed_ms"))
        img = _num(row.get("images"))
        img_s = f" {img}图" if img else ""
        lines.append(
            f"  {ts}  {row.get('task')} · {row.get('model')} ({row.get('effort')}){img_s}  "
            f"入 {inp:,}/缓 {cac:,}  出 {out:,}/推 {rea:,}  {ms / 1000.0:.2f}s  {row.get('outcome')}"
        )
    return "\n".join(lines)


def clear(path: str | None = None) -> bool:
    target = path or log_path()
    try:
        with _lock:
            if os.path.isfile(target):
                os.remove(target)
        return True
    except OSError:
        return False
