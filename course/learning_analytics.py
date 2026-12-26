# -*- coding: utf-8 -*-
"""教学实证与进阶分析（纯本地计算，0 模型调用，不涉及复习/遗忘曲线调度）：

- 学习速度实测（首次接触 → 首次独立掌握，记录有效耗时、提示次数、难度与跨情境迁移）
- 教师教学策略效果评估（按独立检验通过率、提示次数与迁移率客观对比策略）
- 题目实际难度动态校准（对比预设难度与实测表现）
- 同构变式题定向提示词构造（结合错因与难度偏移）
- 考试时间分配节奏分析（预算 vs 实测、超支/仓促与失误关联）
"""

from __future__ import annotations

from typing import Any

from .competency_evidence import _is_independent_ev
from .learning_report import error_cause_action, normalize_error_cause

VELOCITY_BENCHMARK_NOTE = "当前仅汇总 OIT 内部实测样本；与学校教育效率比较仍需独立外部对照基准。"

TEACHING_STRATEGIES: dict[str, dict[str, Any]] = {
    "counterexample_first": {
        "label": "先反例后定义",
        "courses": ("oep", "math", "chinese", "literature"),
        "desc": "先展示易错反例引发认知冲突，再引出严格定义与边界。",
    },
    "visual_model_first": {
        "label": "先直观模型后推导",
        "courses": ("physics", "chemistry", "biology", "oep", "music"),
        "desc": "先建立图像/受力/结构直观模型，再过渡到符号推导。",
    },
    "free_output_first": {
        "label": "先自由表达后集中纠错",
        "courses": ("english", "gk_english", "chinese", "literature"),
        "desc": "先让学生完整表达观点或写作，再集中归类纠错与润色。",
    },
    "worked_example": {
        "label": "先例题拆解后迁移",
        "courses": (),
        "desc": "示范完整思考路径并标注关键决策点，再给变式独立完成。",
    },
    "scaffolded": {
        "label": "脚手架分步引导",
        "courses": (),
        "desc": "将复杂问题拆成小步骤，逐步撤除提示直至独立求解。",
    },
    "attempt_first": {
        "label": "先独立尝试后讲解",
        "courses": (),
        "desc": "在学生首次尝试前不给完整解法，围绕实际缺失点精准讲解。",
    },
    "socratic_questioning": {
        "label": "苏格拉底式追问",
        "courses": (),
        "desc": "通过连续简短追问引导学生自行发现前提漏洞与逻辑联系。",
    },
    "first_principles": {
        "label": "从第一性原理推导",
        "courses": ("oep", "physics", "chemistry", "biology", "music"),
        "desc": "回到最基本的定义、守恒律或公理出发，重建结论来源。",
    },
    "contrast_analysis": {
        "label": "相似概念对照辨析",
        "courses": (),
        "desc": "将容易混淆的概念、公式或表达并列对照，突出本质差异。",
    },
    "context_modeling": {
        "label": "从实际情境抽象建模",
        "courses": ("oep", "physics", "chemistry", "biology", "chinese", "literature", "english", "gk_english"),
        "desc": "从真实生活或学科情境出发，抽象变量、关系与核心结构。",
    },
    "teach_back": {
        "label": "学生复述与反向教学",
        "courses": (),
        "desc": "请学生像给同学讲解一样复述核心思路，暴露隐性盲区。",
    },
    "error_diagnosis": {
        "label": "从错误过程逆向诊断",
        "courses": (),
        "desc": "顺着学生的实际错误步骤回溯分叉点，从根因而非答案入手修正。",
    },
}

_DEFAULT_PACING_PROFILES: dict[str, dict[str, int]] = {
    "choice": {"target_sec": 120},
    "fill_blank": {"target_sec": 180},
    "open_ended": {"target_sec": 480},
    "composite": {"target_sec": 720},
    "extended": {"target_sec": 900},
}


def _row_duration_ms(row: dict[str, Any]) -> int:
    for key in ("answer_ms", "elapsed_ms"):
        val = row.get(key)
        if isinstance(val, (int, float)) and not isinstance(val, bool) and val > 0:
            return int(val)
    return 0


def _filter_valid(ev_rows: list[dict[str, Any]], course_id: str = "all") -> list[dict[str, Any]]:
    cid = str(course_id or "all").strip()
    out = []
    for r in ev_rows or ():
        if not isinstance(r, dict) or bool(r.get("voided")):
            continue
        if cid != "all" and str(r.get("course_id") or "") != cid:
            continue
        out.append(r)
    out.sort(key=lambda r: (int(r.get("submitted_at") or 0), str(r.get("submitted_day") or ""), str(r.get("id") or "")))
    return out


def compute_learning_velocity(
    ev_rows: list[dict[str, Any]],
    *,
    sessions_map: dict[str, dict[str, Any]] | None = None,
    course_id: str = "all",
) -> dict[str, Any]:
    """统计各子能力从首次接触到首次独立掌握（无提示通过）的实测成本与迁移表现。"""
    rows = _filter_valid(ev_rows, course_id=course_id)
    by_ab: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        aid = str(r.get("ability_id") or "").strip()
        if not aid:
            continue
        by_ab.setdefault(aid, []).append(r)

    items: list[dict[str, Any]] = []
    mastered_durations_ms: list[int] = []
    mastered_attempts: list[int] = []
    mastered_hints: list[int] = []
    transfer_pass_total = 0
    transfer_total = 0

    for aid, arows in sorted(by_ab.items()):
        first_seen_at = int(arows[0].get("submitted_at") or 0)
        attempts_to_master = 0
        hints_to_master = 0
        duration_to_master_ms = 0
        has_duration = False
        mastered_at = 0
        mastered = False
        diff_vals: list[float] = []
        seen_contexts: set[str] = set()
        transfer_seen = 0
        transfer_passed = 0

        for r in arows:
            diff_vals.append(float(r.get("difficulty") or 50))
            ctx = str(r.get("context_tag") or "").strip()
            indep = _is_independent_ev(r)
            passed = bool(r.get("passed"))
            hints = max(0, int(r.get("hint_count") or 0))
            dur = _row_duration_ms(r)

            if not mastered:
                attempts_to_master += 1
                hints_to_master += hints
                if dur > 0:
                    duration_to_master_ms += dur
                    has_duration = True
                if indep and passed and hints == 0:
                    mastered = True
                    mastered_at = int(r.get("submitted_at") or 0)
            elif ctx and ctx not in seen_contexts and indep:
                # 已掌握后的跨情境独立迁移表现
                transfer_seen += 1
                if passed:
                    transfer_passed += 1
            if ctx:
                seen_contexts.add(ctx)

        transfer_total += transfer_seen
        transfer_pass_total += transfer_passed
        if mastered:
            mastered_attempts.append(attempts_to_master)
            mastered_hints.append(hints_to_master)
            if has_duration:
                mastered_durations_ms.append(duration_to_master_ms)

        items.append({
            "ability_id": aid,
            "course_id": str(arows[0].get("course_id") or ""),
            "mastered": mastered,
            "attempts": len(arows),
            "attempts_to_master": attempts_to_master if mastered else None,
            "hints_to_master": hints_to_master if mastered else None,
            "active_ms_to_master": duration_to_master_ms if (mastered and has_duration) else None,
            "elapsed_days_to_master": (
                round(max(0, mastered_at - first_seen_at) / 86_400_000.0, 2)
                if (mastered and first_seen_at > 0 and mastered_at >= first_seen_at)
                else None
            ),
            "avg_difficulty": round(sum(diff_vals) / len(diff_vals), 1) if diff_vals else None,
            "transfer_rate": round(transfer_passed / transfer_seen, 4) if transfer_seen > 0 else None,
            "transfer_samples": transfer_seen,
        })

    # 若无单题耗时，附加会话总活跃时长作为参考（不伪造单点速度）
    session_active_ms = 0
    if isinstance(sessions_map, dict):
        cid = str(course_id or "all").strip()
        for ses in sessions_map.values():
            if not isinstance(ses, dict):
                continue
            if cid != "all" and str(ses.get("course_id") or "") != cid:
                continue
            for sp in ses.get("active_spans") or []:
                if isinstance(sp, (list, tuple)) and len(sp) >= 2:
                    session_active_ms += max(0, int(sp[1]) - int(sp[0]))
                elif isinstance(sp, dict):
                    session_active_ms += max(0, int(sp.get("end_ms") or sp.get("end") or 0) - int(sp.get("start_ms") or sp.get("start") or 0))

    mastered_cnt = sum(1 for x in items if x["mastered"])
    return {
        "abilities_tracked": len(items),
        "abilities_mastered": mastered_cnt,
        "avg_attempts_to_master": round(sum(mastered_attempts) / len(mastered_attempts), 2) if mastered_attempts else None,
        "avg_hints_to_master": round(sum(mastered_hints) / len(mastered_hints), 2) if mastered_hints else None,
        "avg_active_ms_to_master": round(sum(mastered_durations_ms) / len(mastered_durations_ms)) if mastered_durations_ms else None,
        "transfer_rate": round(transfer_pass_total / transfer_total, 4) if transfer_total > 0 else None,
        "transfer_samples": transfer_total,
        "session_active_ms": session_active_ms,
        "benchmark_note": VELOCITY_BENCHMARK_NOTE,
        "items": items,
    }


def compute_strategy_effectiveness(
    ev_rows: list[dict[str, Any]],
    *,
    course_id: str = "all",
    min_samples: int = 5,
) -> dict[str, Any]:
    """按 (course_id, teaching_strategy) 汇总独立检验通过率、平均提示与迁移表现。"""
    rows = _filter_valid(ev_rows, course_id=course_id)
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for r in rows:
        strat = str(r.get("teaching_strategy") or "").strip()
        if not strat:
            continue
        cid = str(r.get("course_id") or "unknown")
        groups.setdefault((cid, strat), []).append(r)

    stats: list[dict[str, Any]] = []
    for (cid, strat), srows in sorted(groups.items()):
        indep = [r for r in srows if _is_independent_ev(r)]
        n_indep = len(indep)
        pass_cnt = sum(r.get("strategy_score", bool(r.get("passed"))) for r in indep)
        pass_rate = round(pass_cnt / n_indep, 4) if n_indep > 0 else None
        avg_hints = round(sum(max(0, int(r.get("hint_count") or 0)) for r in srows) / len(srows), 2)
        ctx_cnt = len({str(r.get("context_tag") or "").strip() for r in indep if str(r.get("context_tag") or "").strip()})
        meta = TEACHING_STRATEGIES.get(strat) or {}
        sufficient = n_indep >= max(1, int(min_samples))
        stats.append({
            "course_id": cid,
            "strategy": strat,
            "label": str(meta.get("label") or strat),
            "samples": len(srows),
            "independent_samples": n_indep,
            "independent_pass_rate": pass_rate,
            "avg_hints": avg_hints,
            "distinct_contexts": ctx_cnt,
            "sufficient": sufficient,
            "confidence": "sufficient" if sufficient else "insufficient",
        })

    stats.sort(key=lambda x: (
        x["course_id"],
        0 if x["sufficient"] else 1,
        -(x["independent_pass_rate"] if x["independent_pass_rate"] is not None else -1.0),
        x["avg_hints"],
    ))
    return {
        "min_samples": int(min_samples),
        "strategies": stats,
        "recommended": recommend_teaching_strategy(ev_rows, course_id=course_id, min_samples=min_samples),
    }


def recommend_teaching_strategy(
    ev_rows: list[dict[str, Any]],
    *,
    course_id: str = "all",
    min_samples: int = 5,
    min_margin_pp: float = 10.0,
) -> dict[str, Any] | None:
    """仅当某策略达到最小独立样本量且领先次优/基线 ≥ 10pp 时才给出替换建议。"""
    rows = _filter_valid(ev_rows, course_id=course_id)
    groups: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        strat = str(r.get("teaching_strategy") or "").strip()
        if strat and _is_independent_ev(r):
            groups.setdefault(strat, []).append(r)

    if len({r.get("course_id") for group in groups.values() for r in group}) != 1:
        return None
    qualified = []
    for strat, srows in groups.items():
        if len(srows) >= max(1, int(min_samples)):
            rate = sum(r.get("strategy_score", bool(r.get("passed"))) for r in srows) / len(srows)
            qualified.append((strat, rate, len(srows)))
    if not qualified:
        return None
    qualified.sort(key=lambda x: (-x[1], -x[2], x[0]))
    best_s, best_r, best_n = qualified[0]
    margin_pp = round((best_r - qualified[1][1]) * 100.0, 1) if len(qualified) >= 2 else None
    strong = margin_pp is not None and margin_pp >= float(min_margin_pp)
    meta = TEACHING_STRATEGIES.get(best_s) or {}
    return {
        "strategy": best_s,
        "label": str(meta.get("label") or best_s),
        "independent_pass_rate": round(best_r, 4),
        "independent_samples": best_n,
        "margin_pp": margin_pp,
        "actionable": strong,
    }


def calibrate_question_difficulty(
    ev_rows: list[dict[str, Any]],
    *,
    course_id: str = "all",
    min_samples: int = 3,
) -> dict[str, Any]:
    """根据实测独立通过率与提示依赖，校准题目预设难度（0–100）。"""
    rows = _filter_valid(ev_rows, course_id=course_id)
    by_q: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        qid = str(r.get("question_id") or r.get("id") or "").strip()
        if qid:
            by_q.setdefault(qid, []).append(r)

    items: list[dict[str, Any]] = []
    abs_errors: list[float] = []
    for qid, qrows in sorted(by_q.items()):
        preset = sum(float(r.get("difficulty") or 50) for r in qrows) / len(qrows)
        n = len(qrows)
        if n < max(1, int(min_samples)):
            items.append({
                "question_id": qid,
                "samples": n,
                "preset_difficulty": round(preset, 1),
                "empirical_difficulty": None,
                "delta": None,
                "status": "样本不足",
            })
            continue
        pass_rate = sum(1 for r in qrows if bool(r.get("passed"))) / n
        hint_rate = sum(1 for r in qrows if int(r.get("hint_count") or 0) > 0) / n
        # 通过率越低、提示越多，实测难度越高（范围 5–95）
        empirical = max(5.0, min(95.0, round((1.0 - pass_rate) * 80.0 + hint_rate * 15.0 + 5.0, 1)))
        delta = round(empirical - preset, 1)
        abs_errors.append(abs(delta))
        if delta >= 12.0:
            status = "偏难"
        elif delta <= -12.0:
            status = "偏易"
        else:
            status = "匹配"
        items.append({
            "question_id": qid,
            "samples": n,
            "preset_difficulty": round(preset, 1),
            "empirical_difficulty": empirical,
            "delta": delta,
            "status": status,
        })

    return {
        "min_samples": int(min_samples),
        "calibrated_count": len(abs_errors),
        "mean_abs_error": round(sum(abs_errors) / len(abs_errors), 1) if abs_errors else None,
        "items": items,
    }


def build_isomorphic_variant_prompt(
    exercise: dict[str, Any],
    *,
    target_cause: str = "",
    difficulty_offset: int = 0,
) -> str:
    """基于原题结构与目标错因生成零额外开销的同构变式出题提示词。"""
    stem = str(exercise.get("stem") or "").strip()[:1200]
    qtype = str(exercise.get("question_type") or "open_ended").strip()
    base_diff = int(exercise.get("difficulty") or 50)
    target_diff = max(10, min(95, base_diff + int(difficulty_offset or 0)))
    cause = normalize_error_cause(target_cause) if target_cause else ""
    lines = [
        "请基于以下原题的底层逻辑与解题结构，生成 1 道全新情境与数值的同构变式题（禁止仅替换表面数字）。",
        f"原题型：{qtype} | 目标难度：{target_diff}（原难度 {base_diff}）",
    ]
    if cause and cause != "未标注错因":
        lines.append(f"针对错因：{cause}（定向强化：{error_cause_action(cause)}）")
    lines.append(f"原题干参考：\n{stem}")
    lines.append("要求：保留核心方法迁移点，改动条件表述或场景载体，同步给出完整标准答案与分步解析。")
    return "\n".join(lines)


def analyze_exam_pacing(
    items: list[dict[str, Any]],
    total_minutes: float,
    *,
    subject: str = "",
) -> dict[str, Any]:
    """分析限时训练/模拟考试的时间分配、超支与仓促失误情况。"""
    total_budget_sec = max(60.0, float(total_minutes or 0.0) * 60.0)
    valid = [x for x in (items or ()) if isinstance(x, dict)]
    if not valid:
        return {
            "subject": str(subject or ""),
            "total_budget_sec": int(total_budget_sec),
            "total_actual_sec": 0,
            "utilization_pct": 0.0,
            "over_budget_items": [],
            "rushed_items": [],
            "over_budget_pass_rate": None,
            "within_budget_pass_rate": None,
            "advice": "暂无作答耗时记录。",
        }

    # 计算权重（若显式给出 budget_sec 直接用，否则按题型默认权重归一化到 total_budget_sec）
    raw_weights = []
    for it in valid:
        if it.get("budget_sec") and float(it["budget_sec"]) > 0:
            raw_weights.append(float(it["budget_sec"]))
        else:
            qtype = str(it.get("question_type") or "open_ended").strip().lower()
            raw_weights.append(float((_DEFAULT_PACING_PROFILES.get(qtype) or _DEFAULT_PACING_PROFILES["open_ended"])["target_sec"]))
    weight_sum = sum(raw_weights) or 1.0
    scale = total_budget_sec / weight_sum

    over_items = []
    rushed_items = []
    over_passed, over_n = 0, 0
    within_passed, within_n = 0, 0
    total_actual_sec = 0.0

    for idx, it in enumerate(valid):
        budget_s = raw_weights[idx] * scale
        actual_s = float(it.get("actual_sec") or (float(it.get("actual_ms") or 0) / 1000.0))
        total_actual_sec += max(0.0, actual_s)
        passed = it.get("passed")
        qid = str(it.get("id") or it.get("question_id") or f"q{idx + 1}")
        if actual_s > budget_s * 1.25:
            over_items.append({"id": qid, "budget_sec": round(budget_s), "actual_sec": round(actual_s), "passed": passed})
            if isinstance(passed, bool):
                over_n += 1
                if passed:
                    over_passed += 1
        else:
            if isinstance(passed, bool):
                within_n += 1
                if passed:
                    within_passed += 1
            if actual_s > 0 and actual_s < budget_s * 0.4 and passed is False:
                rushed_items.append({"id": qid, "budget_sec": round(budget_s), "actual_sec": round(actual_s)})

    util = round(total_actual_sec * 100.0 / total_budget_sec, 1)
    if over_items and rushed_items:
        advice = "部分题目超时挤占后续时间，导致后段出现仓促失误；建议设定单题止损线。"
    elif over_items:
        advice = "存在明显超预算题目，建议在卡壳超过 1.25 倍预算时先跳过保分。"
    elif rushed_items:
        advice = "存在耗时过短但答错的仓促失误题，建议在提交前留出核验条件的时间。"
    elif util > 100.0:
        advice = "总耗时超出考试预算，需压缩基础题耗时并提升熟练度。"
    else:
        advice = "整体时间分配较为均衡。"

    return {
        "subject": str(subject or ""),
        "total_budget_sec": int(round(total_budget_sec)),
        "total_actual_sec": int(round(total_actual_sec)),
        "utilization_pct": util,
        "over_budget_items": over_items,
        "rushed_items": rushed_items,
        "over_budget_pass_rate": round(over_passed / over_n, 4) if over_n > 0 else None,
        "within_budget_pass_rate": round(within_passed / within_n, 4) if within_n > 0 else None,
        "advice": advice,
    }


def build_analytics_summary(
    ev_rows: list[dict[str, Any]],
    *,
    sessions_map: dict[str, dict[str, Any]] | None = None,
    course_id: str = "all",
    adaptive_enabled: bool = True,
) -> dict[str, Any]:
    """汇总供学习报告附加的轻量实证指标摘要（0 模型调用）。"""
    vel = compute_learning_velocity(ev_rows, sessions_map=sessions_map, course_id=course_id)
    from .teaching_outcome import strategy_samples
    from .teaching_policy import build_teaching_effect_report
    strat = compute_strategy_effectiveness(strategy_samples(ev_rows, sessions_map or {}), course_id=course_id)
    calib = calibrate_question_difficulty(ev_rows, course_id=course_id)
    effect = build_teaching_effect_report(
        ev_rows, sessions_map or {}, course_id=course_id, adaptive_enabled=adaptive_enabled,
    )
    return {
        "velocity": {k: v for k, v in vel.items() if k != "items"},
        "strategy": strat,
        "teaching_effect": effect,
        "difficulty_calibration": {
            "min_samples": calib["min_samples"],
            "calibrated_count": calib["calibrated_count"],
            "mean_abs_error": calib["mean_abs_error"],
        },
    }
