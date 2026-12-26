# -*- coding: utf-8 -*-
"""学习报告统计口径、周期对比、单次老师点评生成与批改提示构造。"""

from __future__ import annotations

import copy
from datetime import date, datetime, timedelta
import json
import re
import time
from typing import Any, Callable
import uuid

from .competency_evidence import (
    _is_independent_ev,
    compute_ability_profile,
    day_bounds_ms,
    local_day_from_ms,
    split_active_spans_by_day,
)
from .competency_framework import (
    candidate_abilities_for_chapter,
    find_ability,
    format_level_roman,
    level_rank,
)


def _parse_day(day_str: str) -> date:
    return datetime.strptime(str(day_str).strip(), "%Y-%m-%d").date()


def _fmt_day(d: date) -> str:
    return d.strftime("%Y-%m-%d")


def _today_date(today: str | date | None = None) -> date:
    if isinstance(today, date) and not isinstance(today, datetime):
        return today
    if isinstance(today, datetime):
        return today.date()
    if isinstance(today, str) and today.strip():
        return _parse_day(today.strip())
    return datetime.now().astimezone().date()


def resolve_period(
    preset: str = "7d",
    *,
    start_day: str = "",
    end_day: str = "",
    session_id: str = "",
    today: str | date | None = None,
) -> dict[str, Any]:
    """解析统计周期预设及上一等长对比周期（支持 session / today / 7d / 30d / custom）。"""
    p = str(preset or "7d").strip().lower()
    if p not in ("session", "today", "7d", "30d", "custom"):
        p = "7d"
    t = _today_date(today)

    if p == "today":
        s_d = e_d = t
    elif p == "30d":
        e_d = t
        s_d = t - timedelta(days=29)
    elif p == "custom" and start_day and end_day:
        d1, d2 = _parse_day(start_day), _parse_day(end_day)
        s_d, e_d = (d1, d2) if d1 <= d2 else (d2, d1)
    elif p == "session":
        if start_day and end_day:
            d1, d2 = _parse_day(start_day), _parse_day(end_day)
            s_d, e_d = (d1, d2) if d1 <= d2 else (d2, d1)
        else:
            s_d = e_d = t
    else:
        e_d = t
        s_d = t - timedelta(days=6)

    length_days = max(1, (e_d - s_d).days + 1)
    prev_e = s_d - timedelta(days=1)
    prev_s = prev_e - timedelta(days=length_days - 1)

    s_str, e_str = _fmt_day(s_d), _fmt_day(e_d)
    ps_str, pe_str = _fmt_day(prev_s), _fmt_day(prev_e)
    s_ms, _ = day_bounds_ms(s_str)
    _, e_ms = day_bounds_ms(e_str)
    ps_ms, _ = day_bounds_ms(ps_str)
    _, pe_ms = day_bounds_ms(pe_str)

    return {
        "preset": p,
        "start_day": s_str,
        "end_day": e_str,
        "prev_start_day": ps_str,
        "prev_end_day": pe_str,
        "start_ms": s_ms,
        "end_ms": e_ms,
        "prev_start_ms": ps_ms,
        "prev_end_ms": pe_ms,
        "length_days": length_days,
        "session_id": str(session_id or "").strip(),
    }


_ERROR_CAUSE_ALIASES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("知识缺失", ("知识缺失", "不会", "没学过", "公式忘了", "定义不清")),
    ("概念误解", ("概念误解", "概念理解错误", "概念混淆", "概念错误", "理解偏差")),
    ("条件遗漏", ("条件遗漏", "漏看条件", "隐含条件", "定义域遗漏", "范围遗漏", "边界遗漏")),
    ("建模困难", ("建模困难", "方法选择错误", "方法选错", "选错方法", "模型建立")),
    ("思路缺失", ("思路缺失", "没思路", "不知从哪入手")),
    ("推理断裂", ("推理断裂", "跳步", "逻辑断裂", "推导断层")),
    ("运算失误", ("运算失误", "运算错误", "计算错误", "计算失误", "算错", "符号错误", "粗心计算")),
    ("表达不规范", ("表达不规范", "书写不规范", "格式不规范", "过程不规范", "单位漏写")),
    ("知识迁移失败", ("知识迁移失败", "迁移失败", "变形不会", "换情境不会")),
    ("时间压力失误", ("时间压力导致失误", "时间压力失误", "时间不够", "超时仓促")),
)

ERROR_CAUSE_ACTIONS: dict[str, str] = {
    "知识缺失": "回补对应概念与核心定理，先做基础辨析再练应用。",
    "概念误解": "用正例与反例对照辨析概念边界，避免套用表面特征。",
    "条件遗漏": "审题先圈出限制条件、定义域与端点，做完逐条核对。",
    "建模困难": "练题型触发信号识别，动笔前先写出选定方法与前提。",
    "思路缺失": "拆解已知到未知的中间子目标，做同构脚手架练习。",
    "推理断裂": "要求写清每一步推导依据，补齐跳步处的等价变形。",
    "运算失误": "重点复核符号、移项与关键节点数值，养成代入检验习惯。",
    "表达不规范": "对照得分点模板修正格式、单位与结论收口。",
    "知识迁移失败": "先抽离原题结构，再做换条件/换情境的同构变式题。",
    "时间压力失误": "按题型分值做限时分段训练，先保稳得分再攻压轴。",
    "待确认": "补充过程截图或口述思路，定位首错步骤。",
}


def normalize_error_cause(raw: Any) -> str:
    """将自由文本错因归一化到标准分类；无法归类时保留原文以便人工追溯。"""
    text = str(raw or "").strip()
    if not text:
        return "未标注错因"
    if text in ERROR_CAUSE_ACTIONS:
        return text
    for canonical, keywords in _ERROR_CAUSE_ALIASES:
        if any(k in text for k in keywords):
            return canonical
    return text


def error_cause_action(cause: str) -> str:
    """返回错因对应的可执行训练处方。"""
    norm = normalize_error_cause(cause)
    return ERROR_CAUSE_ACTIONS.get(norm, "复盘首错步骤并完成 1 道同类纠偏练习。")


def detect_learning_stagnation(
    ev_rows: list[dict[str, Any]],
    *,
    course_id: str = "all",
    start_day: str = "",
    end_day: str = "",
    session_id: str = "",
) -> list[dict[str, Any]]:
    """纯本地跨学科学习停滞检测（0 模型调用，不涉及复习调度）。

    规则：
    - repeated_cause：近 6 条未通过记录中同一标准错因出现 ≥ 3 次；
    - low_pass_plateau：近 ≥ 5 条独立作答通过率 ≤ 35%，且未高于上一批同规模作答；
    - hint_dependency：近 ≥ 5 道题提示/转辅助占比 ≥ 60%，且未低于上一批；
    - duration_spike：近 3 条有耗时记录的平均耗时 ≥ 此前基线均值 1.5 倍且近 3 条通过率 ≤ 50%。
    """
    cid = str(course_id or "all").strip()
    rows = []
    for ev in ev_rows:
        if not isinstance(ev, dict) or bool(ev.get("voided")):
            continue
        if cid != "all" and str(ev.get("course_id") or "") != cid:
            continue
        if session_id:
            if str(ev.get("session_id") or "") != session_id:
                continue
        elif start_day or end_day:
            sday = str(ev.get("submitted_day") or local_day_from_ms(ev.get("submitted_at") or 0))
            if (start_day and sday < start_day) or (end_day and sday > end_day):
                continue
        rows.append(ev)
    if not rows:
        return []
    rows.sort(key=lambda r: (int(r.get("submitted_at") or 0), str(r.get("submitted_day") or ""), str(r.get("id") or "")))

    alerts: list[dict[str, Any]] = []
    by_scope: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        by_scope.setdefault(str(r.get("course_id") or "unknown"), []).append(r)

    for scope_cid, s_rows in sorted(by_scope.items()):
        # 1. 同错因高频重复
        recent_fails = [r for r in s_rows if not bool(r.get("passed"))][-6:]
        cause_counts: dict[str, int] = {}
        for r in recent_fails:
            raw_c = str(r.get("cause") or "").strip()
            if not raw_c:
                continue
            nc = normalize_error_cause(raw_c)
            cause_counts[nc] = cause_counts.get(nc, 0) + 1
        for nc, cnt in sorted(cause_counts.items(), key=lambda kv: (-kv[1], kv[0])):
            if cnt >= 3:
                alerts.append({
                    "kind": "repeated_cause",
                    "severity": "high" if cnt >= 4 else "medium",
                    "course_id": scope_cid,
                    "cause": nc,
                    "count": cnt,
                    "summary": f"{nc}在近 {len(recent_fails)} 次失误中重复 {cnt} 次",
                    "action": error_cause_action(nc),
                })
                break

        # 2. 低通过率平台期
        indep = [r for r in s_rows if _is_independent_ev(r)]
        if len(indep) >= 5:
            win = 5
            tail = indep[-win:]
            tail_rate = sum(1 for r in tail if bool(r.get("passed"))) / len(tail)
            prev_chunk = indep[-2 * win:-win] if len(indep) >= 2 * win else []
            prev_rate = (sum(1 for r in prev_chunk if bool(r.get("passed"))) / len(prev_chunk)) if prev_chunk else None
            if tail_rate <= 0.35 and (prev_rate is None or tail_rate <= prev_rate + 0.01):
                alerts.append({
                    "kind": "low_pass_plateau",
                    "severity": "high" if tail_rate <= 0.2 else "medium",
                    "course_id": scope_cid,
                    "recent_pass_rate": round(tail_rate, 4),
                    "prev_pass_rate": round(prev_rate, 4) if prev_rate is not None else None,
                    "summary": f"近 {len(tail)} 次独立检验通过率仅 {tail_rate * 100:.0f}%，出现停滞",
                    "action": "暂停刷难题，退回前置关键点补底并改用直观例证重讲。",
                })

        # 3. 提示依赖停滞（按题聚合）
        q_order: list[tuple[int, bool]] = []
        q_map: dict[str, list[dict[str, Any]]] = {}
        for r in s_rows:
            qid = str(r.get("question_id") or r.get("id") or "")
            q_map.setdefault(qid, []).append(r)
        for q_rows in q_map.values():
            ts_q = max(int(r.get("submitted_at") or 0) for r in q_rows)
            used_hint = any(int(r.get("hint_count") or 0) > 0 or bool(r.get("converted_to_practice")) for r in q_rows)
            q_order.append((ts_q, used_hint))
        q_order.sort(key=lambda x: x[0])
        if len(q_order) >= 5:
            tail_h = q_order[-5:]
            h_rate = sum(1 for _, h in tail_h if h) / len(tail_h)
            prev_h = q_order[-10:-5] if len(q_order) >= 10 else []
            prev_h_rate = (sum(1 for _, h in prev_h if h) / len(prev_h)) if prev_h else None
            if h_rate >= 0.6 and (prev_h_rate is None or h_rate >= prev_h_rate - 0.01):
                alerts.append({
                    "kind": "hint_dependency",
                    "severity": "medium",
                    "course_id": scope_cid,
                    "recent_hint_rate": round(h_rate, 4),
                    "summary": f"近 {len(tail_h)} 题提示/转辅助占比达 {h_rate * 100:.0f}%",
                    "action": "先独立写出第一步切入点与思路草稿，再申请分步提示。",
                })

        # 4. 耗时异常拉长
        timed = []
        for r in s_rows:
            dur = int(r.get("answer_ms") or r.get("elapsed_ms") or 0)
            if dur > 0:
                timed.append((dur, bool(r.get("passed"))))
        if len(timed) >= 6:
            recent_t = timed[-3:]
            base_t = timed[:-3]
            avg_recent = sum(d for d, _ in recent_t) / len(recent_t)
            avg_base = sum(d for d, _ in base_t) / len(base_t)
            rec_pass = sum(1 for _, ok in recent_t if ok) / len(recent_t)
            if avg_base > 0 and avg_recent >= avg_base * 1.5 and rec_pass <= 0.5:
                alerts.append({
                    "kind": "duration_spike",
                    "severity": "medium",
                    "course_id": scope_cid,
                    "ratio": round(avg_recent / avg_base, 2),
                    "summary": f"近 3 次耗时达基线 {avg_recent / avg_base:.2f} 倍且通过率偏低",
                    "action": "拆短单步难度，检查是否卡在概念或运算瓶颈。",
                })
    return alerts


def _bucket_0_100(val: int | float) -> str:
    v = max(0, min(100, int(val)))
    if v <= 20:
        return "0-20"
    if v <= 40:
        return "21-40"
    if v <= 60:
        return "41-60"
    if v <= 80:
        return "61-80"
    return "81-100"


def _compute_window_stats(
    ev_rows: list[dict[str, Any]],
    sessions_map: dict[str, dict[str, Any]],
    *,
    course_id: str,
    start_day: str,
    end_day: str,
    session_id: str = "",
) -> dict[str, Any]:
    cid = str(course_id or "all").strip()
    filtered: list[dict[str, Any]] = []
    for ev in ev_rows:
        if not isinstance(ev, dict) or bool(ev.get("voided")):
            continue
        if cid != "all" and str(ev.get("course_id") or "") != cid:
            continue
        if session_id:
            if str(ev.get("session_id") or "") != session_id:
                continue
        else:
            sday = str(ev.get("submitted_day") or local_day_from_ms(ev.get("submitted_at") or 0))
            if not (start_day <= sday <= end_day):
                continue
        filtered.append(ev)

    # 按 question_id 聚合（综合3小问、拓展5小问各计 1 道完成题；重判不增加题量）
    q_groups: dict[str, list[dict[str, Any]]] = {}
    for ev in filtered:
        qid = str(ev.get("question_id") or ev.get("id") or "").strip()
        q_groups.setdefault(qid, []).append(ev)

    completed_questions = len(q_groups)
    independent_qids: list[str] = []
    assisted_qids: list[str] = []
    hint_used_qids: list[str] = []

    diff_buckets: dict[str, dict[str, Any]] = {}
    nov_buckets: dict[str, dict[str, Any]] = {}
    daily_volume: dict[str, dict[str, Any]] = {}
    causes_map: dict[str, dict[str, Any]] = {}
    subject_counts: dict[str, int] = {}
    part_type_counts: dict[str, int] = {}
    diff_vals: list[float] = []

    for qid, rows in q_groups.items():
        all_indep = all(_is_independent_ev(r) for r in rows)
        if all_indep:
            independent_qids.append(qid)
        else:
            assisted_qids.append(qid)
        if any(int(r.get("hint_count") or 0) > 0 or bool(r.get("converted_to_practice")) for r in rows):
            hint_used_qids.append(qid)

        rep = rows[0]
        q_diff = sum(float(r.get("difficulty") or 50) for r in rows) / len(rows)
        q_nov = sum(float(r.get("novelty") or 40) for r in rows) / len(rows)
        diff_vals.append(q_diff)
        q_cid = str(rep.get("course_id") or "unknown")
        subject_counts[q_cid] = subject_counts.get(q_cid, 0) + 1
        pc = max(int(r.get("part_count") or 1) for r in rows)
        pt_key = "extended" if pc >= 5 else ("composite" if pc >= 3 else "normal")
        part_type_counts[pt_key] = part_type_counts.get(pt_key, 0) + 1

        db_key = _bucket_0_100(q_diff)
        db = diff_buckets.setdefault(db_key, {"bucket": db_key, "count": 0, "question_ids": [], "evidence_ids": []})
        db["count"] += 1
        db["question_ids"].append(qid)
        db["evidence_ids"].extend(str(r.get("id") or "") for r in rows if r.get("id"))

        nb_key = _bucket_0_100(q_nov)
        nb = nov_buckets.setdefault(nb_key, {"bucket": nb_key, "count": 0, "question_ids": [], "evidence_ids": []})
        nb["count"] += 1
        nb["question_ids"].append(qid)
        nb["evidence_ids"].extend(str(r.get("id") or "") for r in rows if r.get("id"))

        q_day = str(rep.get("submitted_day") or local_day_from_ms(rep.get("submitted_at") or 0))
        dv = daily_volume.setdefault(q_day, {"day": q_day, "count": 0, "independent_count": 0, "assisted_count": 0, "question_ids": []})
        dv["count"] += 1
        dv["independent_count" if all_indep else "assisted_count"] += 1
        dv["question_ids"].append(qid)

    indep_part_rows = [r for r in filtered if _is_independent_ev(r)]
    indep_part_total = len(indep_part_rows)
    indep_part_passed = sum(1 for r in indep_part_rows if bool(r.get("passed")))
    indep_part_rate = round(indep_part_passed / indep_part_total, 4) if indep_part_total > 0 else None

    review_part_rows = [r for r in filtered if str(r.get("effective_mode") or "") == "review"]
    review_part_total = len(review_part_rows)
    review_part_passed = sum(1 for r in review_part_rows if bool(r.get("passed")))
    review_part_rate = round(review_part_passed / review_part_total, 4) if review_part_total > 0 else None

    hint_usage_rate = round(len(hint_used_qids) / completed_questions, 4) if completed_questions > 0 else None

    # 四项轻量视觉闭环指标（纯本地聚合，旧无图数据自动退化为 None/0）
    norm_tags = {"跳步失分", "单位/条件漏写", "作图不规范", "书写/错别字", "标点/占格"}
    norm_issue_qids = set()
    draft_upload_qids = set()
    retry_qids = set()
    retry_passed_qids = set()
    unreadable_count = 0
    for qid, rows in q_groups.items():
        if any(bool(set(r.get("sub_tags") or ()) & norm_tags) for r in rows if isinstance(r.get("sub_tags"), list)):
            norm_issue_qids.add(qid)
        if any(bool(r.get("has_draft_image") or r.get("submission_mode") in ("image_only", "image_with_text") and int(r.get("image_count") or 0) >= 2) for r in rows):
            draft_upload_qids.add(qid)
        if any(bool(r.get("is_retry")) for r in rows):
            retry_qids.add(qid)
            if all(bool(r.get("passed")) for r in rows):
                retry_passed_qids.add(qid)
        if any(str(r.get("verdict") or "") == "UNREADABLE" or ("模糊待核" in (r.get("sub_tags") or ())) for r in rows):
            unreadable_count += 1
    norm_issue_rate = round(len(norm_issue_qids) / completed_questions, 4) if completed_questions > 0 else None
    correction_rate = round(len(retry_passed_qids) / len(retry_qids), 4) if retry_qids else None
    draft_upload_rate = round(len(draft_upload_qids) / completed_questions, 4) if completed_questions > 0 else None
    unreadable_rate = round(unreadable_count / max(1, completed_questions), 4) if completed_questions > 0 else None

    total_fails = sum(1 for r in filtered if not bool(r.get("passed")))
    for r in filtered:
        if not bool(r.get("passed")):
            raw_cause = str(r.get("cause") or "").strip()
            cause = normalize_error_cause(raw_cause)
            cm = causes_map.setdefault(
                cause,
                {
                    "cause": cause,
                    "count": 0,
                    "share_pct": 0.0,
                    "action": error_cause_action(cause),
                    "question_ids": [],
                    "evidence_ids": [],
                    "raw_causes": [],
                },
            )
            cm["count"] += 1
            if raw_cause and raw_cause != cause and raw_cause not in cm["raw_causes"]:
                cm["raw_causes"].append(raw_cause)
            qid = str(r.get("question_id") or r.get("id") or "")
            if qid and qid not in cm["question_ids"]:
                cm["question_ids"].append(qid)
            eid = str(r.get("id") or "")
            if eid and eid not in cm["evidence_ids"]:
                cm["evidence_ids"].append(eid)
    for cm in causes_map.values():
        cm["share_pct"] = round(cm["count"] * 100.0 / total_fails, 1) if total_fails > 0 else 0.0

    # 活跃时长按本地午夜切分
    by_subject_duration: dict[str, int] = {}
    active_duration_ms = 0
    matched_span_count = 0
    for sid, ses in sessions_map.items():
        if not isinstance(ses, dict):
            continue
        s_cid = str(ses.get("course_id") or "")
        if cid != "all" and s_cid != cid:
            continue
        if session_id and sid != session_id:
            continue
        spans = ses.get("active_spans") or []
        per_day = split_active_spans_by_day(spans)
        for day_k, ms in per_day.items():
            if session_id or (start_day <= day_k <= end_day):
                active_duration_ms += ms
                by_subject_duration[s_cid] = by_subject_duration.get(s_cid, 0) + ms
                matched_span_count += 1

    duration_missing = completed_questions > 0 and matched_span_count == 0

    return {
        "completed_questions": completed_questions,
        "independent_questions": len(independent_qids),
        "assisted_questions": len(assisted_qids),
        "independent_part_passed": indep_part_passed,
        "independent_part_total": indep_part_total,
        "independent_part_rate": indep_part_rate,
        "independent_part_rate_display": f"{indep_part_rate * 100:.1f}%" if indep_part_rate is not None else "暂无独立检验",
        "hint_used_questions": len(hint_used_qids),
        "hint_usage_rate": hint_usage_rate,
        "review_part_passed": review_part_passed,
        "review_part_total": review_part_total,
        "review_part_rate": review_part_rate,
        "review_part_rate_display": f"{review_part_rate * 100:.1f}%" if review_part_rate is not None else "暂无延迟复验",
        "norm_issue_rate": norm_issue_rate,
        "correction_rate": correction_rate,
        "draft_upload_rate": draft_upload_rate,
        "unreadable_rate": unreadable_rate,
        "active_duration_ms": active_duration_ms,
        "duration_missing": duration_missing,
        "by_subject_duration": by_subject_duration,
        "daily_volume": sorted(daily_volume.values(), key=lambda x: x["day"]),
        "difficulty_distribution": [
            diff_buckets[k] for k in ("0-20", "21-40", "41-60", "61-80", "81-100") if k in diff_buckets
        ],
        "novelty_distribution": [
            nov_buckets[k] for k in ("0-20", "21-40", "41-60", "61-80", "81-100") if k in nov_buckets
        ],
        "common_causes": sorted(causes_map.values(), key=lambda x: (-x["count"], x["cause"])),
        "_meta_mix": {
            "subject_counts": subject_counts,
            "part_type_counts": part_type_counts,
            "mean_difficulty": (sum(diff_vals) / len(diff_vals)) if diff_vals else None,
        },
        "_filtered_evidence": filtered,
    }


def _l1_dist_shift(c1: dict[str, int], c2: dict[str, int]) -> float:
    t1 = sum(c1.values())
    t2 = sum(c2.values())
    if t1 <= 0 or t2 <= 0:
        return 0.0
    keys = set(c1.keys()) | set(c2.keys())
    return sum(abs(c1.get(k, 0) / t1 - c2.get(k, 0) / t2) for k in keys) / 2.0


def _pp_delta(cur: float | None, prev: float | None) -> float | None:
    if cur is None or prev is None:
        return None
    return round((cur - prev) * 100.0, 1)


def compute_overview_stats(
    comp_state: dict[str, Any],
    *,
    course_id: str = "all",
    preset: str = "7d",
    start_day: str = "",
    end_day: str = "",
    session_id: str = "",
    sessions_override: dict[str, dict[str, Any]] | None = None,
    today: str | date | None = None,
    adaptive_enabled: bool = True,
) -> dict[str, Any]:
    """计算学习总览统计、分布（支持下钻）及上一等长周期对比。"""
    period = resolve_period(preset, start_day=start_day, end_day=end_day, session_id=session_id, today=today)
    ev_map = comp_state.get("evidence") if isinstance(comp_state.get("evidence"), dict) else {}
    ev_rows = list(ev_map.values())
    sessions_map = (
        sessions_override
        if isinstance(sessions_override, dict)
        else (comp_state.get("sessions") if isinstance(comp_state.get("sessions"), dict) else {})
    )

    if period["preset"] == "session" and not period["session_id"]:
        # 空场次不能按日期兜底，普通练习和其他场次的时长也不应计入。
        ev_rows, sessions_map = [], {}

    cur = _compute_window_stats(
        ev_rows,
        sessions_map,
        course_id=course_id,
        start_day=period["start_day"],
        end_day=period["end_day"],
        session_id=period["session_id"],
    )
    prev = _compute_window_stats(
        ev_rows,
        sessions_map,
        course_id=course_id,
        start_day=period["prev_start_day"],
        end_day=period["prev_end_day"],
        session_id="",
    )

    composition_shifted = False
    if not period["session_id"] and cur["completed_questions"] >= 2 and prev["completed_questions"] >= 2:
        cm = cur["_meta_mix"]
        pm = prev["_meta_mix"]
        sub_shift = _l1_dist_shift(cm["subject_counts"], pm["subject_counts"])
        pt_shift = _l1_dist_shift(cm["part_type_counts"], pm["part_type_counts"])
        diff_shift = (
            abs(cm["mean_difficulty"] - pm["mean_difficulty"])
            if cm["mean_difficulty"] is not None and pm["mean_difficulty"] is not None
            else 0.0
        )
        if sub_shift >= 0.4 or pt_shift >= 0.35 or diff_shift >= 15.0:
            composition_shifted = True

    neutral_notice = (
        "两期题量构成（学科、难度或题型分布）差异较大，此处仅列出原始数据，不直接判断能力升降。"
        if composition_shifted
        else ""
    )

    prev_cause_counts = {c["cause"]: int(c.get("count") or 0) for c in prev.get("common_causes") or []}
    for cm in cur.get("common_causes") or []:
        pc = prev_cause_counts.get(cm["cause"], 0)
        cm["prev_count"] = pc
        cm["delta"] = int(cm.get("count") or 0) - pc

    cur["stagnation_alerts"] = detect_learning_stagnation(
        ev_rows,
        course_id=course_id,
        start_day="" if period["session_id"] else period["start_day"],
        end_day="" if period["session_id"] else period["end_day"],
        session_id=period["session_id"],
    )
    top_causes = cur.get("common_causes") or []
    cur["error_cause_summary"] = {
        "total_failures": sum(int(c.get("count") or 0) for c in top_causes),
        "top_cause": top_causes[0]["cause"] if top_causes else "",
        "top_action": top_causes[0]["action"] if top_causes else "",
        "categories": len(top_causes),
    }

    from .learning_analytics import build_analytics_summary
    cur["analytics"] = build_analytics_summary(
        cur.get("_filtered_evidence") or [],
        sessions_map=sessions_map,
        course_id=course_id,
        adaptive_enabled=adaptive_enabled,
    )

    cur.pop("_meta_mix", None)
    cur.pop("_filtered_evidence", None)
    prev.pop("_meta_mix", None)

    cur["course_id"] = str(course_id or "all")
    cur["period"] = {
        "preset": period["preset"],
        "start_day": period["start_day"],
        "end_day": period["end_day"],
        "prev_start_day": period["prev_start_day"],
        "prev_end_day": period["prev_end_day"],
        "session_id": period["session_id"],
    }
    cur["comparison"] = {
        "prev_completed_questions": prev["completed_questions"],
        "completed_questions_delta": cur["completed_questions"] - prev["completed_questions"],
        "independent_part_rate_pp": _pp_delta(cur["independent_part_rate"], prev["independent_part_rate"]),
        "hint_usage_rate_pp": _pp_delta(cur["hint_usage_rate"], prev["hint_usage_rate"]),
        "review_part_rate_pp": _pp_delta(cur["review_part_rate"], prev["review_part_rate"]),
        "active_duration_delta_ms": cur["active_duration_ms"] - prev["active_duration_ms"],
        "composition_shifted": composition_shifted,
        "neutral_notice": neutral_notice,
    }
    return cur


def _extract_json_dict(raw: Any) -> dict[str, Any] | None:
    if isinstance(raw, dict):
        return copy.deepcopy(raw)
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    if not text:
        return None
    m = re.search(r"```(?:json)?\s*([\s\S]*?)```", text, re.IGNORECASE)
    if m:
        text = m.group(1).strip()
    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        pass
    s = text.find("{")
    e = text.rfind("}")
    if s >= 0 and e > s:
        try:
            parsed = json.loads(text[s : e + 1])
            return parsed if isinstance(parsed, dict) else None
        except json.JSONDecodeError:
            return None
    return None


def _find_matching_report(
    reports_map: dict[str, Any],
    *,
    course_id: str,
    report_type: str,
    start_day: str,
    end_day: str,
    session_id: str,
) -> dict[str, Any] | None:
    matches = []
    for rep in reports_map.values():
        if not isinstance(rep, dict):
            continue
        if (
            str(rep.get("course_id") or "") == str(course_id)
            and str(rep.get("report_type") or "") == str(report_type)
            and str(rep.get("start_day") or "") == str(start_day)
            and str(rep.get("end_day") or "") == str(end_day)
            and str(rep.get("session_id") or "") == str(session_id or "")
        ):
            matches.append(rep)
    if not matches:
        return None
    matches.sort(key=lambda r: int(r.get("created_at") or 0), reverse=True)
    return copy.deepcopy(matches[0])


def generate_teacher_commentary(
    comp_state: dict[str, Any],
    *,
    course_id: str,
    report_type: str,
    start_day: str,
    end_day: str,
    session_id: str = "",
    focus_question: str = "",
    teacher_style: str = "",
    chat_fn: Callable[[str, str], Any] | None = None,
    force_regenerate: bool = False,
) -> tuple[dict[str, Any] | None, bool, str]:
    """按需发起最多 1 次老师点评请求；有缓存直接复用，无有效记录直接跳过（0 次请求）。"""
    cid = str(course_id or "all").strip()
    rtype = str(report_type or "weekly").strip()
    if rtype == "session" and not str(session_id or "").strip():
        return None, False, "暂无训练场次，未发起请求。"
    reports_map = comp_state.setdefault("reports", {})

    if not force_regenerate:
        existing = _find_matching_report(
            reports_map,
            course_id=cid,
            report_type=rtype,
            start_day=start_day,
            end_day=end_day,
            session_id=session_id,
        )
        if existing is not None:
            return existing, False, ""

    ev_map = comp_state.get("evidence") if isinstance(comp_state.get("evidence"), dict) else {}
    sessions_map = comp_state.get("sessions") if isinstance(comp_state.get("sessions"), dict) else {}
    raw_stats = _compute_window_stats(
        list(ev_map.values()),
        sessions_map,
        course_id=cid,
        start_day=start_day,
        end_day=end_day,
        session_id=session_id,
    )
    filtered_ev = raw_stats.pop("_filtered_evidence", [])
    raw_stats.pop("_meta_mix", None)

    if not filtered_ev:
        return None, False, "当前筛选范围内无有效训练记录，未发起请求"

    if chat_fn is None:
        return None, False, "未配置模型调用函数，无法生成点评"

    # 仅挑选最多 12 条代表性证据摘要，绝不携带聊天原文/图片/全量历史
    rep_ev = sorted(
        filtered_ev,
        key=lambda e: (1 if not bool(e.get("passed")) else 0, int(e.get("submitted_at") or 0)),
        reverse=True,
    )[:12]
    cited_ids = [str(e["id"]) for e in rep_ev if e.get("id")]
    cited_revs = {str(e["id"]): int(e.get("rev") or 1) for e in rep_ev if e.get("id")}
    evidence_summaries = [
        {
            "id": str(e.get("id") or ""),
            "course_id": str(e.get("course_id") or ""),
            "chapter_id": str(e.get("chapter_id") or ""),
            "ability_id": str(e.get("ability_id") or ""),
            "effective_mode": str(e.get("effective_mode") or "test"),
            "passed": bool(e.get("passed")),
            "difficulty": int(e.get("difficulty") or 50),
            "cause": str(e.get("cause") or "")[:80],
            "note": str(e.get("evidence_text") or "")[:120],
        }
        for e in rep_ev
    ]

    # 上一份同科报告仅附简短结论
    prev_reports = list_reports(comp_state, course_id=cid)
    prev_conclusion = ""
    if prev_reports:
        tc = prev_reports[0].get("teacher_commentary") or {}
        prev_conclusion = str(tc.get("issues") or tc.get("full_text") or "")[:160]

    fw_map = comp_state.get("frameworks") if isinstance(comp_state.get("frameworks"), dict) else {}
    fw_versions: dict[str, int] = {}
    for e in rep_ev:
        ecid = str(e.get("course_id") or "")
        if ecid and ecid not in fw_versions:
            fw_versions[ecid] = int((fw_map.get(ecid) or {}).get("version") or e.get("framework_version") or 1)

    style_line = f"教学风格：{teacher_style[:200]}。" if teacher_style else ""
    system_prompt = (
        f"你是严格务实的学科指导老师。{style_line}"
        "请只根据给定的结构化统计与证据摘要，输出唯一一个合法 JSON 对象，格式："
        '{"teacher_commentary":{"progress":"...","issues":"...","suggestion":"...","full_text":"..."},'
        '"recommended_training":{"course_id":"...","scope":"ability","scope_ids":[],"ability_ids":[],'
        '"difficulty_range":[30,70],"novelty_range":[20,60],"mode":"independent","reason":"..."}}'
    )
    def _strip_drilldown_ids(obj):
        if isinstance(obj, dict):
            return {k: _strip_drilldown_ids(v) for k, v in obj.items() if k not in ("question_ids", "evidence_ids")}
        if isinstance(obj, list):
            return [_strip_drilldown_ids(x) for x in obj]
        return obj

    user_payload = {
        "course_id": cid,
        "report_type": rtype,
        "start_day": start_day,
        "end_day": end_day,
        "focus_question": str(focus_question or "")[:200],
        "stats_snapshot": _strip_drilldown_ids(raw_stats),
        "representative_evidence": evidence_summaries,
        "previous_conclusion": prev_conclusion,
    }

    # 严格只调用 1 次模型，失败不自动重试
    try:
        reply = chat_fn(system_prompt, json.dumps(user_payload, ensure_ascii=False))
    except Exception as exc:
        return None, False, f"生成点评失败，已保留原统计与旧报告：{exc}"

    parsed = _extract_json_dict(reply)
    if not isinstance(parsed, dict):
        return None, False, "点评返回内容不是合法 JSON，已保留原统计与旧报告"

    tc_raw = parsed.get("teacher_commentary") if isinstance(parsed.get("teacher_commentary"), dict) else {}
    rec_raw = parsed.get("recommended_training") if isinstance(parsed.get("recommended_training"), dict) else {}

    def _safe_rng(val, default):
        if isinstance(val, (list, tuple)) and len(val) >= 2:
            try:
                lo = max(0, min(100, int(val[0])))
                hi = max(0, min(100, int(val[1])))
                return [min(lo, hi), max(lo, hi)]
            except (TypeError, ValueError):
                pass
        return list(default)

    rid = f"lrep_{uuid.uuid4().hex[:12]}"
    report = {
        "id": rid,
        "course_id": cid,
        "report_type": rtype,
        "start_day": start_day,
        "end_day": end_day,
        "session_id": str(session_id or ""),
        "focus_question": str(focus_question or ""),
        "stats_snapshot": raw_stats,
        "teacher_commentary": {
            "progress": str(tc_raw.get("progress") or ""),
            "issues": str(tc_raw.get("issues") or ""),
            "suggestion": str(tc_raw.get("suggestion") or ""),
            "full_text": str(tc_raw.get("full_text") or ""),
        },
        "recommended_training": {
            "course_id": str(rec_raw.get("course_id") or ("" if cid == "all" else cid)),
            "scope": str(rec_raw.get("scope") or "ability"),
            "scope_ids": [str(x) for x in (rec_raw.get("scope_ids") or []) if x],
            "ability_ids": [str(x) for x in (rec_raw.get("ability_ids") or []) if x],
            "difficulty_range": _safe_rng(rec_raw.get("difficulty_range"), [30, 70]),
            "novelty_range": _safe_rng(rec_raw.get("novelty_range"), [20, 60]),
            "mode": str(rec_raw.get("mode") or "independent"),
            "reason": str(rec_raw.get("reason") or ""),
        },
        "cited_evidence_ids": cited_ids,
        "cited_evidence_revs": cited_revs,
        "framework_version": fw_versions,
        "created_at": int(time.time() * 1000),
        "stale_by_regrade": False,
    }
    reports_map[rid] = report
    return copy.deepcopy(report), True, ""


def list_reports(
    comp_state: dict[str, Any],
    *,
    course_id: str = "all",
    report_type: str = "",
    start_day: str = "",
    end_day: str = "",
) -> list[dict[str, Any]]:
    """按创建时间倒序筛选已存档学习报告。"""
    reports_map = comp_state.get("reports") if isinstance(comp_state.get("reports"), dict) else {}
    cid = str(course_id or "all").strip()
    rtype = str(report_type or "").strip()
    out = []
    for rep in reports_map.values():
        if not isinstance(rep, dict):
            continue
        if cid != "all" and str(rep.get("course_id") or "") != cid:
            continue
        if rtype and str(rep.get("report_type") or "") != rtype:
            continue
        if start_day and str(rep.get("end_day") or "") < start_day:
            continue
        if end_day and str(rep.get("start_day") or "") > end_day:
            continue
        out.append(copy.deepcopy(rep))
    out.sort(key=lambda r: (int(r.get("created_at") or 0), str(r.get("id") or "")), reverse=True)
    return out


def compare_reports(report_a: dict[str, Any], report_b: dict[str, Any]) -> dict[str, Any]:
    """纯本地对比两份已生成报告（0 次模型请求），report_b 为较新方计算 B - A 差值。"""
    sa = report_a.get("stats_snapshot") if isinstance(report_a.get("stats_snapshot"), dict) else {}
    sb = report_b.get("stats_snapshot") if isinstance(report_b.get("stats_snapshot"), dict) else {}
    ca = report_a.get("teacher_commentary") if isinstance(report_a.get("teacher_commentary"), dict) else {}
    cb = report_b.get("teacher_commentary") if isinstance(report_b.get("teacher_commentary"), dict) else {}

    ca_map = {str(c.get("cause") or ""): int(c.get("count") or 0) for c in (sa.get("common_causes") or []) if isinstance(c, dict)}
    cb_map = {str(c.get("cause") or ""): int(c.get("count") or 0) for c in (sb.get("common_causes") or []) if isinstance(c, dict)}
    causes_delta = {
        k: cb_map.get(k, 0) - ca_map.get(k, 0)
        for k in sorted(set(ca_map) | set(cb_map))
        if cb_map.get(k, 0) - ca_map.get(k, 0) != 0
    }
    stag_a = len(sa.get("stagnation_alerts") or [])
    stag_b = len(sb.get("stagnation_alerts") or [])

    return {
        "report_a_id": str(report_a.get("id") or ""),
        "report_b_id": str(report_b.get("id") or ""),
        "completed_questions_delta": int(sb.get("completed_questions") or 0) - int(sa.get("completed_questions") or 0),
        "independent_part_rate_pp": _pp_delta(sb.get("independent_part_rate"), sa.get("independent_part_rate")),
        "hint_usage_rate_pp": _pp_delta(sb.get("hint_usage_rate"), sa.get("hint_usage_rate")),
        "review_part_rate_pp": _pp_delta(sb.get("review_part_rate"), sa.get("review_part_rate")),
        "active_duration_delta_ms": int(sb.get("active_duration_ms") or 0) - int(sa.get("active_duration_ms") or 0),
        "common_causes_delta": causes_delta,
        "stagnation_count_delta": stag_b - stag_a,
        "stale_a": bool(report_a.get("stale_by_regrade")),
        "stale_b": bool(report_b.get("stale_by_regrade")),
        "commentary_a": str(ca.get("full_text") or ca.get("issues") or ""),
        "commentary_b": str(cb.get("full_text") or cb.get("issues") or ""),
    }


def build_grading_competency_hint(fw: dict[str, Any] | None, chapter_id: str) -> str:
    """生成附着在现有批改请求中的精简能力标注指令（零额外请求）。"""
    cands = candidate_abilities_for_chapter(fw, chapter_id, limit=12)
    if not cands:
        return ""
    compact = [
        {"id": c["id"], "dimension_id": c["dimension_id"], "name": c["name"]}
        for c in cands
    ]
    return (
        "请在批改 JSON 中附加 competency_evidence 数组，每项仅从以下候选子能力中选择 id："
        + json.dumps(compact, ensure_ascii=False)
        + "；每项格式：{\"ability_id\":\"...\",\"dimension_id\":\"...\",\"passed\":true,"
        "\"cause\":\"错因简述\",\"evidence_text\":\"关键依据\",\"target_level\":\"I..V\"}。"
    )


def build_competency_teaching_guidance(
    comp: dict[str, Any] | None,
    course_id: str,
    chapter_id: str = "",
    as_of_day: str = "",
) -> str:
    """基于已保存素养框架与全章节有效证据生成教学侧指导（0 次模型请求，绝不读取旧课时掌握度）。"""
    if not isinstance(comp, dict):
        return ""
    cid = str(course_id or "").strip()
    if not cid or cid == "all":
        return ""
    frameworks = comp.get("frameworks") if isinstance(comp.get("frameworks"), dict) else {}
    fw = frameworks.get(cid)
    if not isinstance(fw, dict) or not fw.get("dimensions"):
        return ""

    ev_map = comp.get("evidence") if isinstance(comp.get("evidence"), dict) else {}
    course_ev = [
        e for e in ev_map.values()
        if isinstance(e, dict)
        and str(e.get("course_id") or "") == cid
        and not e.get("voided")
        and str(e.get("ability_id") or "").strip()
    ]
    if not course_ev:
        return ""

    eff_today = str(as_of_day or "").strip() or local_day_from_ms(int(time.time() * 1000))
    as_of_ms = day_bounds_ms(eff_today)[1] if as_of_day else None
    prof = compute_ability_profile(course_ev, fw, as_of_ms=as_of_ms, today_day=eff_today)
    abilities = prof.get("abilities") if isinstance(prof.get("abilities"), dict) else {}
    measured = [a for a in abilities.values() if isinstance(a, dict) and int(a.get("sample_size") or 0) > 0]
    if not measured:
        return ""

    ch_id = str(chapter_id or "").strip()
    linked_ids: set[str] = set()
    if ch_id:
        for cand in candidate_abilities_for_chapter(fw, ch_id, limit=50, strict=True):
            aid = str(cand.get("id") or "").strip()
            if aid:
                linked_ids.add(aid)

    stable_items: list[dict[str, Any]] = []
    weak_linked: list[dict[str, Any]] = []
    weak_cross: list[dict[str, Any]] = []
    for ab_stat in measured:
        aid = str(ab_stat.get("id") or "")
        conf_rank = level_rank(ab_stat.get("confirmed_level"))
        status = str(ab_stat.get("status") or "")
        indep_fails = int(ab_stat.get("independent_fail_count") or 0)
        is_weak = status in ("有失误记录", "待复验") or indep_fails > 0 or (conf_rank > 0 and conf_rank <= 2)
        if conf_rank >= 3 and not is_weak:
            stable_items.append(ab_stat)
        elif is_weak:
            if aid in linked_ids:
                weak_linked.append(ab_stat)
            else:
                weak_cross.append(ab_stat)

    def _weak_sort_key(row: dict[str, Any]) -> tuple:
        st = str(row.get("status") or "")
        st_rank = 0 if st == "有失误记录" else (1 if st == "待复验" else 2)
        return (st_rank, -int(row.get("independent_fail_count") or 0), str(row.get("name") or ""))

    weak_linked.sort(key=_weak_sort_key)
    weak_cross.sort(key=_weak_sort_key)
    stable_items.sort(key=lambda r: (-level_rank(r.get("confirmed_level")), str(r.get("name") or "")))

    lines: list[str] = []
    if stable_items:
        st_desc = "、".join(
            f"《{r['name']}》({format_level_roman(r.get('confirmed_level'))})"
            for r in stable_items[:4]
        )
        lines.append(f"跨章节已稳定素养：{st_desc}——可精简重复基础讲解，直接切入变式或高阶迁移。")

    weak_selected = (weak_linked[:4] + weak_cross[:3])[:5]
    if weak_selected:
        lines.append("重点补强与防错素养（含跨章节关联）：")
        for r in weak_selected:
            aid = str(r.get("id") or "")
            tag = "本章相关" if aid in linked_ids else "跨章节薄弱"
            lvl_label = r.get("display_level") or "待测"
            detail = f"- [{tag}]《{r['name']}》({lvl_label}，{r.get('status') or '需巩固'})"
            cause = str(r.get("recent_cause") or "").strip()
            if cause:
                detail += f"；近期错因：{cause[:80]}"
            _, ab_def = find_ability(fw, aid)
            mistakes = [
                str(x).strip()
                for x in ((ab_def or {}).get("typical_mistakes") or [])
                if str(x or "").strip()
            ][:2]
            if mistakes:
                detail += f"；典型失误：{' / '.join(mistakes)}"
            lines.append(detail)

    # 追加全局错因处方与学习停滞提醒（0 额外模型调用）
    stag_alerts = detect_learning_stagnation(course_ev, course_id=cid, end_day=eff_today if as_of_day else "")
    if stag_alerts:
        lines.append("停滞信号预警：")
        for al in stag_alerts[:2]:
            lines.append(f"- {al['summary']} → 建议：{al['action']}")
    fail_cause_freq: dict[str, int] = {}
    for ev in course_ev:
        if not bool(ev.get("passed")) and str(ev.get("cause") or "").strip():
            nc = normalize_error_cause(ev.get("cause"))
            fail_cause_freq[nc] = fail_cause_freq.get(nc, 0) + 1
    if fail_cause_freq:
        top_c, top_n = sorted(fail_cause_freq.items(), key=lambda kv: (-kv[1], kv[0]))[0]
        if top_n >= 2:
            lines.append(f"高频错因主攻：{top_c}（累计 {top_n} 次）→ {error_cause_action(top_c)}")

    return "\n".join(lines)
