# -*- coding: utf-8 -*-
"""自适应选题与训练模式调度器（智能 / 练习 / 独立 / 诊断）。"""

from __future__ import annotations

import random
import time
from typing import Any

from .competency_evidence import compute_ability_profile, local_day_from_ms


def _parts_for_type(qtype: str, rng: random.Random) -> tuple[str, int]:
    qt = str(qtype or "auto").strip().lower()
    if qt == "normal":
        return "normal", 1
    if qt == "composite":
        return "composite", 3
    if qt == "extended":
        return "extended", 5
    # auto 模式默认倾向单问，偶发综合题
    pick = rng.choices(["normal", "composite"], weights=[0.7, 0.3], k=1)[0]
    return pick, (3 if pick == "composite" else 1)


def _mid_target(rng_pair: list | tuple | None, default_lo: int, default_hi: int, rng: random.Random) -> int:
    if isinstance(rng_pair, (list, tuple)) and len(rng_pair) >= 2:
        try:
            lo = max(0, min(100, int(rng_pair[0])))
            hi = max(0, min(100, int(rng_pair[1])))
            lo, hi = min(lo, hi), max(lo, hi)
        except (TypeError, ValueError):
            lo, hi = default_lo, default_hi
    else:
        lo, hi = default_lo, default_hi
    return rng.randint(lo, hi) if hi > lo else lo


def _scope_filter_abilities(fw: dict[str, Any], session: dict[str, Any]) -> list[dict[str, Any]]:
    scope = str(session.get("scope") or "chapter").strip()
    scope_ids = {str(x).strip() for x in (session.get("scope_ids") or []) if str(x).strip()}
    targets = fw.get("chapter_targets") if isinstance(fw.get("chapter_targets"), dict) else {}
    chapter_target_aids: set[str] = set()
    if scope in ("chapter", "chapters") and scope_ids:
        for ch in scope_ids:
            t = targets.get(ch)
            if isinstance(t, dict):
                chapter_target_aids.update(str(a) for a in (t.get("ability_ids") or []) if a)

    all_abs: list[dict[str, Any]] = []
    filtered: list[dict[str, Any]] = []
    for dim in fw.get("dimensions") or []:
        if not isinstance(dim, dict):
            continue
        did = str(dim.get("id") or "")
        dname = str(dim.get("name") or "")
        for ab in dim.get("sub_abilities") or []:
            if not isinstance(ab, dict) or not ab.get("id"):
                continue
            aid = str(ab["id"])
            ch_list = [str(c) for c in (ab.get("chapter_ids") or []) if c]
            row = {
                "id": aid,
                "name": str(ab.get("name") or ""),
                "dimension_id": did,
                "dimension_name": dname,
                "chapter_ids": ch_list,
            }
            all_abs.append(row)
            if not scope_ids or scope in ("subject", "diagnosis"):
                filtered.append(row)
            elif scope == "ability" and aid in scope_ids:
                filtered.append(row)
            elif scope in ("chapter", "chapters") and (aid in chapter_target_aids or (scope_ids & set(ch_list))):
                filtered.append(row)

    return filtered or all_abs


def decide_next_item(
    fw: dict[str, Any],
    evidence_list: list[dict[str, Any]],
    session: dict[str, Any],
    *,
    today_day: str = "",
    rng_seed: int | None = None,
) -> dict[str, Any]:
    """根据当前能力画像、会话模式与诊断预算决定下一题参数，始终给出显式模式标签。"""
    rng = random.Random(rng_seed)
    now_ms = int(time.time() * 1000)
    eff_today = str(today_day or "").strip() or local_day_from_ms(now_ms)
    mode = str(session.get("mode") or "smart").strip()
    scope = str(session.get("scope") or "chapter").strip()

    # 诊断模式预算检查
    if scope == "diagnosis":
        bq = max(0, int(session.get("budget_questions") or 0))
        bm = max(0, int(session.get("budget_minutes") or 0))
        done_q = len(set(str(q) for q in (session.get("question_ids") or []) if q))
        started_at = int(session.get("started_at") or 0)
        elapsed_min = ((now_ms - started_at) / 60000.0) if started_at > 0 else 0.0
        if (bq > 0 and done_q >= bq) or (bm > 0 and elapsed_min >= bm):
            return {
                "stop": True,
                "reason": "已达到诊断上限",
                "planned_mode": "",
                "effective_mode": "",
                "display_mode_label": "",
                "label": "",
                "target_ability_id": "",
                "target_ability_name": "",
                "target_dimension_id": "",
                "target_dimension_name": "",
                "chapter_id": "",
                "difficulty_target": 50,
                "novelty_target": 40,
                "parts": 0,
                "question_type": str(session.get("question_type") or "auto"),
            }

    candidates = _scope_filter_abilities(fw, session)
    if not candidates:
        return {
            "stop": True,
            "reason": "当前范围内无可用子能力",
            "planned_mode": "",
            "effective_mode": "",
            "display_mode_label": "",
            "label": "",
            "target_ability_id": "",
            "target_ability_name": "",
            "target_dimension_id": "",
            "target_dimension_name": "",
            "chapter_id": "",
            "difficulty_target": 50,
            "novelty_target": 40,
            "parts": 0,
            "question_type": str(session.get("question_type") or "auto"),
        }

    prof = compute_ability_profile(evidence_list, fw, today_day=eff_today)
    ab_stats = prof.get("abilities") or {}

    chosen: dict[str, Any]
    planned_mode = "test"
    eff_mode = "test"
    label = "独立检验"
    reason = ""

    if mode == "practice":
        planned_mode = "practice"
        eff_mode = "practice"
        label = "辅助练习"
        chosen = sorted(
            candidates,
            key=lambda c: (
                0 if (ab_stats.get(c["id"]) or {}).get("status") == "有失误记录" else 1,
                int((ab_stats.get(c["id"]) or {}).get("sample_size") or 0),
                c["id"],
            ),
        )[0]
        reason = "练习模式：提供引导与分步反馈"
    elif mode == "independent":
        planned_mode = "test"
        eff_mode = "test"
        label = "独立检验"
        chosen = sorted(
            candidates,
            key=lambda c: (
                0 if (ab_stats.get(c["id"]) or {}).get("status") == "待测" else (
                    1 if (ab_stats.get(c["id"]) or {}).get("status") == "待复验" else 2
                ),
                int((ab_stats.get(c["id"]) or {}).get("sample_size") or 0),
                c["id"],
            ),
        )[0]
        reason = "独立模式：严格检验无提示表现"
    elif scope == "diagnosis":
        unmeasured = [c for c in candidates if (ab_stats.get(c["id"]) or {}).get("sample_size", 0) == 0]
        if unmeasured:
            chosen = unmeasured[0]
            reason = "诊断优先覆盖待测子能力"
        else:
            chosen = sorted(candidates, key=lambda c: (int((ab_stats.get(c["id"]) or {}).get("sample_size") or 0), c["id"]))[0]
            reason = "诊断补测薄弱子能力"
        planned_mode = "test"
        eff_mode = "test"
        label = "独立检验"
    else:
        # smart 智能模式：到期延迟复验 -> 近期失误/遗漏错因变式 -> 待测/初步独立检验 -> 巩固
        due_reviews = [
            c for c in candidates
            if (ab_stats.get(c["id"]) or {}).get("due_day")
            and str((ab_stats.get(c["id"]) or {}).get("due_day")) <= eff_today
        ]
        recent_fails = [
            c for c in candidates
            if (ab_stats.get(c["id"]) or {}).get("status") == "有失误记录"
        ]
        unmeasured = [
            c for c in candidates
            if (ab_stats.get(c["id"]) or {}).get("status") == "待测"
        ]
        preliminary = [
            c for c in candidates
            if (ab_stats.get(c["id"]) or {}).get("status") == "待复验"
        ]
        if due_reviews:
            chosen = sorted(due_reviews, key=lambda c: str((ab_stats.get(c["id"]) or {}).get("due_day") or ""))[0]
            planned_mode = "review"
            eff_mode = "review"
            label = "延迟复验"
            reason = "存在到期复验能力项，优先安排跨日检验"
        elif recent_fails:
            chosen = sorted(
                recent_fails,
                key=lambda c: (-int((ab_stats.get(c["id"]) or {}).get("independent_fail_count") or 0), c["id"]),
            )[0]
            planned_mode = "variant"
            eff_mode = "variant"
            label = "错因变式"
            reason = "针对近期失误记录生成变式纠偏"
        elif unmeasured:
            chosen = unmeasured[0]
            planned_mode = "test"
            eff_mode = "test"
            label = "独立检验"
            reason = "优先补齐待测子能力的首条独立证据"
        elif preliminary:
            chosen = preliminary[0]
            planned_mode = "test"
            eff_mode = "test"
            label = "独立检验"
            reason = "已有初步通过记录，安排不同情境题确认等级"
        else:
            chosen = sorted(
                candidates,
                key=lambda c: (int((ab_stats.get(c["id"]) or {}).get("last_tested_at") or 0), c["id"]),
            )[0]
            planned_mode = "test"
            eff_mode = "test"
            label = "独立检验"
            reason = "维持已确认能力的稳定性检验"

    scope_ids = [str(x) for x in (session.get("scope_ids") or []) if x]
    ch_id = ""
    if scope in ("chapter", "chapters") and scope_ids:
        inter = [c for c in scope_ids if c in chosen["chapter_ids"]]
        ch_id = inter[0] if inter else scope_ids[0]
    elif chosen["chapter_ids"]:
        ch_id = chosen["chapter_ids"][0]

    qtype, parts = _parts_for_type(str(session.get("question_type") or "auto"), rng)
    diff_target = _mid_target(session.get("difficulty_range"), 20, 80, rng)
    nov_target = _mid_target(session.get("novelty_range"), 20, 80, rng)
    # 若该学科已有校准题目样本，则按实测偏差微调出题难度（限幅 ±10，0 模型调用）。
    try:
        from .learning_analytics import calibrate_question_difficulty
        calib = calibrate_question_difficulty(evidence_list, course_id=str(fw.get("course_id") or "all"))
        matched = [
            float(it["delta"]) for it in (calib.get("items") or [])
            if isinstance(it, dict) and it.get("delta") is not None
        ]
        if matched:
            nudge = max(-10, min(10, round((sum(matched) / len(matched)) * -0.35)))
            diff_target = max(10, min(95, diff_target + nudge))
    except Exception:
        pass

    return {
        "stop": False,
        "reason": reason,
        "planned_mode": planned_mode,
        "effective_mode": eff_mode,
        "display_mode_label": label,
        "label": label,
        "target_ability_id": chosen["id"],
        "target_ability_name": chosen["name"],
        "target_dimension_id": chosen["dimension_id"],
        "target_dimension_name": chosen["dimension_name"],
        "chapter_id": ch_id,
        "difficulty_target": diff_target,
        "novelty_target": nov_target,
        "parts": parts,
        "question_type": qtype,
    }
