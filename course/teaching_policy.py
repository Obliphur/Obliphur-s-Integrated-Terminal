# -*- coding: utf-8 -*-
"""自适应教学策略库、策略选择、探索、五维综合评估与防震荡切换（纯本地计算，0 模型调用）。"""

from __future__ import annotations

import hashlib
import math
from typing import Any

from .competency_evidence import _is_independent_ev
from .learning_analytics import normalize_strategy_id
from .teaching_outcome import strategy_samples

# 展示编号仅作说明；存档、同步与统计统一使用英文标识符。
STRATEGY_VERSION = 2
MIN_SAMPLES_L1 = 5
MIN_SAMPLES_L3 = 12
MIN_SCORE_MARGIN = 10.0
COOLDOWN_OBS = 5
ROLLBACK_MIN_OBS = 3

EXPLORATION_RATES: dict[str, tuple[float, float]] = {
    "L0": (0.60, 0.40),
    "L1": (0.60, 0.40),
    "L2": (0.75, 0.25),
    "L3": (0.90, 0.10),
    "L4": (0.90, 0.10),
    "manual": (1.00, 0.00),
}

METRIC_WEIGHTS: dict[str, float] = {
    "independent_mastery": 0.35,
    "transfer": 0.25,
    "efficiency": 0.20,
    "hint_improvement": 0.10,
    "retention": 0.10,
}

# 六种正交核心教学策略（已合并原 S06–S12 中的重合项，减少统计稀疏与概念重复）。
STRATEGY_SPECS: dict[str, dict[str, Any]] = {
    "counterexample_first": {
        "code": "S01",
        "version": STRATEGY_VERSION,
        "label": "反例与对照辨析",
        "courses": (),
        "stages": ("lesson", "tutoring", "practice", "diagnosis"),
        "knowledge_types": ("concept", "discrimination", "recurring_error"),
        "desc": "用易错反例或易混概念并列对照，划清定义边界与判别条件。",
        "instruction": "先抛出 1 个容易混淆的反例，或与最易混概念并列对照，点出相同点、本质差异与适用边界。",
        "hint_order": "反例或并列对比 → 差异判据 → 精确定义与边界",
        "avoid_when": "纯机械计算或孤立且尚无对比对象的基础符号",
        "done_when": "学生能准确区分正反例或易混情境并说出关键判据",
        "verify_way": "混排边界变形或易混情境让学生独立辨认",
    },
    "visual_model_first": {
        "code": "S02",
        "version": STRATEGY_VERSION,
        "label": "直观与情境建模",
        "courses": (),
        "stages": ("lesson", "tutoring", "practice"),
        "knowledge_types": ("visual", "concept", "theorem", "synthesis"),
        "desc": "先从图像、结构或真实情境抽出核心模型，再过渡到符号推导。",
        "instruction": "先用图像/结构示意图或贴近实际的简要情境建立直观模型，抓出关键变量与变化关系，再过渡到符号或分析框架。",
        "hint_order": "直观图像/情境 → 关键量与定性关系 → 抽象模型或推导",
        "avoid_when": "仅需修正单一符号化简细节",
        "done_when": "学生能说出定性趋势并列出核心关系或简化模型",
        "verify_way": "换参数或陌生背景的同构情境独立预判与建模",
    },
    "free_output_first": {
        "code": "S03",
        "version": STRATEGY_VERSION,
        "label": "先尝试后诊断纠错",
        "courses": (),
        "stages": ("lesson", "tutoring", "practice", "diagnosis"),
        "knowledge_types": ("expression", "synthesis", "calculation", "recurring_error", "consolidation"),
        "desc": "先让学生独立尝试、自由表达或简要复述，再顺着首个错误分叉点集中纠错。",
        "instruction": "若学生尚未作答，先让其独立尝试、完整表达或用 2–4 句简要复述思路；再顺着其实际步骤定位首个分叉点或共性问题，只针对真实缺口集中纠错补讲。",
        "hint_order": "独立首答/表达/复述 → 定位首个分叉或缺口 → 针对性纠错修正",
        "avoid_when": "零基础初次接触且完全无法起笔",
        "done_when": "学生完成产出、定位错误分叉并修正核心步骤",
        "verify_way": "换话题或诱发同一错因的变式小题独立完成",
    },
    "worked_example": {
        "code": "S04",
        "version": STRATEGY_VERSION,
        "label": "例题拆解与迁移",
        "courses": (),
        "stages": ("lesson", "tutoring", "practice"),
        "knowledge_types": ("calculation", "synthesis", "concept"),
        "desc": "示范完整思考路径并标注关键决策点，再给变式独立完成。",
        "instruction": "先示范一道典型例题的完整思考路径并明确标注每步决策理由，再引导学生迁移到结构相近的新题。",
        "hint_order": "关键决策点 → 完整示范 → 变式独立尝试",
        "avoid_when": "学生已熟练掌握基础套路且需要高阶开放探究",
        "done_when": "学生能独立复现关键决策步并完成变式题",
        "verify_way": "结构相近但表面情境不同的独立变式题",
    },
    "scaffolded": {
        "code": "S05",
        "version": STRATEGY_VERSION,
        "label": "分步引导与追问",
        "courses": (),
        "stages": ("lesson", "tutoring", "practice", "diagnosis"),
        "knowledge_types": ("calculation", "synthesis", "concept", "discrimination", "recurring_error"),
        "desc": "将复杂问题拆成小台阶并配合聚焦追问，逐步撤除提示直至独立求解。",
        "instruction": "把任务拆成 2–3 个小台阶，每次只给 1 个聚焦的小提示或追问，引导学生自己检视前提并推出下一步，逐步撤除提示直到独立收尾。",
        "hint_order": "拆解子目标 → 单点追问/最小提示 → 撤除提示独立完成",
        "avoid_when": "学生已掌握套路仅需快速核对或需要速记硬性事实",
        "done_when": "学生能自己说出关键推导理由并在无提示下完成同类步骤",
        "verify_way": "去掉分步提示后完成一道同类独立小题",
    },
    "first_principles": {
        "code": "S06",
        "version": STRATEGY_VERSION,
        "label": "第一性原理推导",
        "courses": ("oep", "physics", "chemistry", "biology", "music"),
        "stages": ("lesson", "tutoring"),
        "knowledge_types": ("theorem", "concept"),
        "desc": "回到最基本的定义、守恒律或公理出发，重建结论来源与适用前提。",
        "instruction": "不要要求学生死记公式结论，先回到最基本的定义、公理或守恒关系，带学生从源头推出结论及其成立前提。",
        "hint_order": "基本公理/定义 → 必要条件 → 推导主结论",
        "avoid_when": "只需速记规范术语或纯写作语感训练",
        "done_when": "学生能简述结论依赖的核心前提与推导主线",
        "verify_way": "改变某个前提条件让学生判断结论如何变化",
    },
}

DEFAULT_BY_COURSE_TYPE: dict[tuple[str, str], str] = {
    ("oep", "concept"): "counterexample_first",
    ("oep", "discrimination"): "counterexample_first",
    ("oep", "visual"): "visual_model_first",
    ("oep", "theorem"): "first_principles",
    ("oep", "calculation"): "worked_example",
    ("oep", "synthesis"): "scaffolded",
    ("oep", "recurring_error"): "free_output_first",
    ("oep", "consolidation"): "free_output_first",
    ("physics", "visual"): "visual_model_first",
    ("physics", "theorem"): "first_principles",
    ("physics", "synthesis"): "visual_model_first",
    ("chemistry", "concept"): "counterexample_first",
    ("chemistry", "visual"): "visual_model_first",
    ("biology", "concept"): "counterexample_first",
    ("biology", "synthesis"): "visual_model_first",
    ("chinese", "expression"): "free_output_first",
    ("literature", "expression"): "free_output_first",
    ("english", "expression"): "free_output_first",
    ("gk_english", "expression"): "free_output_first",
    ("music", "visual"): "visual_model_first",
    ("music", "concept"): "counterexample_first",
}

DEFAULT_BY_TYPE: dict[str, str] = {
    "concept": "counterexample_first",
    "discrimination": "counterexample_first",
    "visual": "visual_model_first",
    "theorem": "first_principles",
    "calculation": "worked_example",
    "synthesis": "scaffolded",
    "recurring_error": "free_output_first",
    "consolidation": "free_output_first",
    "expression": "free_output_first",
}

_COURSE_DEFAULT: dict[str, str] = {
    "oep": "worked_example",
    "physics": "visual_model_first",
    "chemistry": "visual_model_first",
    "biology": "counterexample_first",
    "chinese": "free_output_first",
    "literature": "free_output_first",
    "english": "free_output_first",
    "gk_english": "free_output_first",
    "gaokao_english": "free_output_first",
    "music": "visual_model_first",
}


def _norm_course(course_id: str) -> str:
    cid = str(course_id or "").strip().lower()
    return "gaokao_english" if cid == "gk_english" else cid


def _course_matches(spec_courses: tuple[str, ...], course_id: str) -> bool:
    if not spec_courses:
        return True
    cid = _norm_course(course_id)
    if cid in spec_courses:
        return True
    return cid == "gaokao_english" and "gk_english" in spec_courses


def infer_knowledge_type(
    course_id: str,
    text: str = "",
    *,
    stage: str = "lesson",
    prior_state: str = "",
    repeated_error: bool = False,
) -> str:
    """零开销推断知识类型，仅用于策略适用筛选与层级回退。"""
    if repeated_error or prior_state == "weak":
        return "recurring_error"
    if prior_state in ("stable", "transfer"):
        return "consolidation"
    cid = _norm_course(course_id)
    low = str(text or "").lower()
    if any(k in low for k in ("辨析", "区别", "易混", "对比", "异同", "区分")):
        return "discrimination"
    if any(k in low for k in ("几何", "图像", "受力", "空间", "图形", "结构", "听觉", "音程", "和声", "节奏")):
        return "visual"
    if any(k in low for k in ("定理", "公式", "推导", "守恒", "规律", "原理", "证明")):
        return "theorem"
    if any(k in low for k in ("计算", "化简", "求解", "方程", "不等式", "求导", "积分", "配平")):
        return "calculation"
    if any(k in low for k in ("写作", "表达", "作文", "鉴赏", "翻译", "口语", "读后感", "评论")):
        return "expression"
    if any(k in low for k in ("综合", "压轴", "建模", "应用", "实际", "实验")):
        return "synthesis"
    if stage == "diagnosis":
        return "recurring_error"
    if cid in ("english", "gaokao_english", "literature", "chinese"):
        return "expression"
    return "concept"


def default_strategy(course_id: str, knowledge_type: str = "concept") -> str:
    cid = _norm_course(course_id)
    kt = str(knowledge_type or "concept").strip()
    if cid == "gaokao_english" and ("gk_english", kt) in DEFAULT_BY_COURSE_TYPE:
        return DEFAULT_BY_COURSE_TYPE[("gk_english", kt)]
    if (cid, kt) in DEFAULT_BY_COURSE_TYPE:
        return DEFAULT_BY_COURSE_TYPE[(cid, kt)]
    if kt in DEFAULT_BY_TYPE:
        return DEFAULT_BY_TYPE[kt]
    return _COURSE_DEFAULT.get(cid, "scaffolded")


def candidate_strategies(
    course_id: str,
    knowledge_type: str = "concept",
    stage: str = "lesson",
) -> list[str]:
    """返回适用于当前学科、知识类型与教学阶段的候选策略（默认优先，顺序稳定）。"""
    cid = _norm_course(course_id)
    kt = str(knowledge_type or "concept").strip()
    st = str(stage or "lesson").strip()
    primary = default_strategy(cid, kt)
    out: list[str] = []
    if primary in STRATEGY_SPECS:
        spec = STRATEGY_SPECS[primary]
        if _course_matches(spec["courses"], cid) and st in spec["stages"]:
            out.append(primary)
    for sid, spec in STRATEGY_SPECS.items():
        if sid in out:
            continue
        if not _course_matches(spec["courses"], cid) or st not in spec["stages"]:
            continue
        if kt in spec["knowledge_types"]:
            out.append(sid)
    if not out:
        for sid, spec in STRATEGY_SPECS.items():
            if _course_matches(spec["courses"], cid) and st in spec["stages"]:
                out.append(sid)
    return out or ["scaffolded"]


def format_strategy_instruction(strategy_id: str) -> str:
    """只注入当前选中的单条策略指令，严禁教师向学生暴露内部策略名、编号或评分。"""
    spec = STRATEGY_SPECS.get(str(strategy_id or "").strip())
    if not spec:
        return ""
    return (
        f"【本轮教学方式】{spec['instruction']}"
        "（自然融入讲解即可，不要提及策略编号、评分、切换或后台判断。）"
    )


def _mastery_band(prior_mastery: str) -> str:
    pm = str(prior_state_norm := str(prior_mastery or "").strip().lower())
    if pm in ("stable", "transfer", "consolidation", "high"):
        return "high"
    if pm in ("initial", "pending", "learning", "mid"):
        return "mid"
    if pm in ("unseen", "weak", "conflict", "low"):
        return "low"
    return "mid" if prior_state_norm else "unknown"


def _diff_band(val: Any) -> str:
    try:
        n = float(val if val is not None else 50)
    except (TypeError, ValueError):
        n = 50.0
    if n < 40:
        return "easy"
    if n >= 70:
        return "hard"
    return "mid"


def _nov_band(val: Any) -> str:
    try:
        n = float(val if val is not None else 40)
    except (TypeError, ValueError):
        n = 40.0
    if n < 35:
        return "low"
    if n >= 65:
        return "high"
    return "mid"


def _median(vals: list[float]) -> float | None:
    if not vals:
        return None
    s = sorted(vals)
    mid = len(s) // 2
    return (s[mid - 1] + s[mid]) / 2.0 if len(s) % 2 == 0 else s[mid]


def _wilson_lower(p: float, n: int, z: float = 1.645) -> float:
    if n <= 0:
        return 0.0
    p = max(0.0, min(1.0, p))
    denom = 1.0 + z * z / n
    center = p + z * z / (2.0 * n)
    margin = z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * n)) / n)
    return max(0.0, (center - margin) / denom)


def _se_score(p: float, n: int) -> float:
    if n <= 0:
        return 1.0
    p = max(0.05, min(0.95, p))
    return math.sqrt(p * (1.0 - p) / n)


def _enrich_samples(
    ev_rows: list[dict[str, Any]],
    sessions_map: dict[str, dict[str, Any]] | None,
    course_id: str,
) -> list[dict[str, Any]]:
    """从统一归因结果构造可比样本（每道题 1 条），不虚构历史字段。"""
    cid_filter = _norm_course(course_id) if course_id and course_id != "all" else "all"
    ses_map = sessions_map if isinstance(sessions_map, dict) else {}
    raw_samples = strategy_samples(ev_rows, ses_map)

    # 跟踪 (course, chapter, ability) 首次出现的情境和日期，识别跨情境迁移与自然保持表现。
    sorted_rows = sorted(
        (r for r in raw_samples if isinstance(r, dict) and not r.get("voided") and _is_independent_ev(r)),
        key=lambda r: (int(r.get("submitted_at") or 0), str(r.get("id") or "")),
    )
    first_ctx: dict[tuple[str, str, str], str] = {}
    first_day: dict[tuple[str, str, str], str] = {}
    out: list[dict[str, Any]] = []
    for r in sorted_rows:
        rcid = _norm_course(str(r.get("course_id") or ""))
        if cid_filter != "all" and rcid != cid_filter:
            continue
        strat = normalize_strategy_id(r.get("teaching_strategy"))
        if not strat:
            continue
        ses = ses_map.get(str(r.get("session_id") or "")) or {}
        ep_id = str(r.get("episode_id") or "")
        ep = ((ses.get("teaching_episodes") or {}).get(ep_id) or {}) if ep_id else {}
        ch = str(r.get("chapter_id") or "")
        ab = str(r.get("ability_id") or "")
        key = (rcid, ch, ab)
        ctx = str(r.get("context_tag") or "").strip()
        qid = str(r.get("question_id") or "")
        if ctx and (qid in ctx or ctx == ch):
            ctx = ""
        is_transfer = False
        if ctx:
            prev_c = first_ctx.get(key)
            if prev_c is None:
                first_ctx[key] = ctx
            elif prev_c != ctx:
                is_transfer = True
        day = str(r.get("submitted_day") or "")
        is_retention = False
        if day:
            prev_d = first_day.get(key)
            if prev_d is None:
                first_day[key] = day
            elif day > prev_d:
                is_retention = True
        score = float(r.get("strategy_score", 1.0 if r.get("passed") else 0.0))
        dur = 0.0
        for dk in ("duration_ms",):
            v = ep.get(dk)
            if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0:
                dur = float(v)
        if dur <= 0:
            for dk in ("answer_ms", "elapsed_ms"):
                v = r.get(dk)
                if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0:
                    dur = float(v)
                    break
        ep_hints = ep.get("hint_count") if ep else None
        ktype = str(ep.get("knowledge_type") or "").strip() or infer_knowledge_type(rcid, ch, prior_state=str(ep.get("prior_mastery") or ""))
        stage = str(ep.get("stage") or "lesson").strip()
        prior_band = _mastery_band(str(ep.get("prior_mastery") or ""))
        out.append({
            "course_id": rcid,
            "chapter_id": ch,
            "ability_id": ab,
            "question_id": qid,
            "strategy_id": strat,
            "strategy_version": int(ep.get("strategy_version") or 1),
            "episode_id": ep_id,
            "submitted_at": int(r.get("submitted_at") or 0),
            "score": max(0.0, min(1.0, score)),
            "passed": score >= 0.999 if "strategy_score" in r else bool(r.get("passed")),
            "is_transfer": is_transfer,
            "is_retention": is_retention,
            "duration_ms": dur if dur > 0 else None,
            "episode_hints": int(ep_hints) if isinstance(ep_hints, (int, float)) and not isinstance(ep_hints, bool) else None,
            "knowledge_type": ktype,
            "stage": stage,
            "mastery_band": prior_band,
            "diff_band": _diff_band(r.get("difficulty")),
            "nov_band": _nov_band(r.get("novelty")),
            "task_type": str(r.get("question_type") or "normal"),
        })
    return out


def _score_bucket(samples: list[dict[str, Any]], *, min_samples_l1: int = MIN_SAMPLES_L1) -> dict[str, Any]:
    """计算单个可比桶内各策略的五维综合得分与统计区间。"""
    by_strat: dict[str, list[dict[str, Any]]] = {}
    for s in samples:
        by_strat.setdefault(s["strategy_id"], []).append(s)

    medians = {
        sid: _median([x["duration_ms"] for x in rows if x["duration_ms"] is not None])
        for sid, rows in by_strat.items()
    }
    valid_meds = [m for m in medians.values() if m is not None and m > 0]
    best_med = min(valid_meds) if valid_meds else None

    rows_out: list[dict[str, Any]] = []
    for sid, srows in sorted(by_strat.items()):
        srows_sorted = sorted(srows, key=lambda x: (x["submitted_at"], x["question_id"]))
        n = len(srows_sorted)
        mastery = sum(x["score"] for x in srows_sorted) / n if n else None
        t_rows = [x["score"] for x in srows_sorted if x["is_transfer"]]
        transfer = sum(t_rows) / len(t_rows) if t_rows else None
        med = medians.get(sid)
        efficiency = (min(1.0, best_med / med) if (best_med and med and med > 0) else None)
        h_vals = [max(0, x["episode_hints"]) for x in srows_sorted if x["episode_hints"] is not None]
        hint_imp = (max(0.0, 1.0 - (sum(h_vals) / len(h_vals)) / 3.0) if h_vals else None)
        r_rows = [x["score"] for x in srows_sorted if x["is_retention"]]
        retention = sum(r_rows) / len(r_rows) if r_rows else None

        dims = {
            "independent_mastery": mastery,
            "transfer": transfer,
            "efficiency": efficiency,
            "hint_improvement": hint_imp,
            "retention": retention,
        }
        avail_weight = sum(w for k, w in METRIC_WEIGHTS.items() if dims[k] is not None)
        composite = None
        if n >= min_samples_l1 and avail_weight > 0:
            weighted_sum = sum(dims[k] * w for k, w in METRIC_WEIGHTS.items() if dims[k] is not None)
            composite = round((weighted_sum / avail_weight) * 100.0, 1)

        # 统计最近连续失败次数，用于探索降权（单次失败不触发切换）。
        fail_streak = 0
        for x in reversed(srows_sorted):
            if x["score"] < 0.5:
                fail_streak += 1
            else:
                break

        spec = STRATEGY_SPECS.get(sid) or {}
        pass_rate = round(mastery, 4) if mastery is not None else None
        conf = "high" if (n >= MIN_SAMPLES_L3 and avail_weight >= 0.7) else ("medium" if n >= min_samples_l1 else "low")
        rows_out.append({
            "strategy_id": sid,
            "code": str(spec.get("code") or ""),
            "label": str(spec.get("label") or sid),
            "samples": n,
            "independent_pass_rate": pass_rate,
            "composite_score": composite,
            "available_weight": round(avail_weight, 2),
            "confidence": conf,
            "recent_fail_streak": fail_streak,
            "metrics": {k: (round(v, 4) if v is not None else None) for k, v in dims.items()},
            "wilson_lower": round(_wilson_lower(mastery or 0.0, n), 4) if n else 0.0,
            "se": round(_se_score(mastery or 0.0, n), 4) if n else 1.0,
            "timeline": srows_sorted,
        })

    rows_out.sort(key=lambda x: (
        0 if x["samples"] >= min_samples_l1 else 1,
        -(x["composite_score"] if x["composite_score"] is not None else -1.0),
        -(x["independent_pass_rate"] if x["independent_pass_rate"] is not None else -1.0),
        -x["samples"],
        x["strategy_id"],
    ))
    return {"strategies": rows_out, "total_samples": len(samples)}


def _select_comparable_bucket(
    samples: list[dict[str, Any]],
    *,
    course_id: str,
    knowledge_type: str = "",
    stage: str = "",
    mastery_band: str = "",
    diff_band: str = "",
    nov_band: str = "",
    task_type: str = "",
) -> tuple[str, list[dict[str, Any]]]:
    """按 4 级上下文层级退回，仅在可比样本足够时才使用细分桶。"""
    cid = _norm_course(course_id)
    base = [s for s in samples if cid == "all" or s["course_id"] == cid]
    if not base:
        return "default", []

    def _has_pair(rows: list[dict[str, Any]], k: int = MIN_SAMPLES_L1) -> bool:
        cnt: dict[str, int] = {}
        for r in rows:
            cnt[r["strategy_id"]] = cnt.get(r["strategy_id"], 0) + 1
        return sum(1 for v in cnt.values() if v >= k) >= 2

    if mastery_band and diff_band and nov_band and task_type and knowledge_type and stage:
        strict = [
            s for s in base
            if s["knowledge_type"] == knowledge_type and s["stage"] == stage
            and s["mastery_band"] == mastery_band and s["diff_band"] == diff_band
            and s["nov_band"] == nov_band and s["task_type"] == task_type
        ]
        if _has_pair(strict):
            return "comparable_exact", strict

    if knowledge_type and stage:
        lv1 = [s for s in base if s["knowledge_type"] == knowledge_type and s["stage"] == stage]
        if _has_pair(lv1):
            return "course_type_stage", lv1

    if knowledge_type:
        lv2 = [s for s in base if s["knowledge_type"] == knowledge_type]
        if _has_pair(lv2):
            return "course_type", lv2

    return "course", base


def _compute_transitions(
    timeline_samples: list[dict[str, Any]],
    fallback_strategy: str,
) -> dict[str, Any]:
    """从时间序样本确定性重演切换、防震荡冷却与失效回退，保证双端一致。"""
    by_strat: dict[str, list[float]] = {}
    current = fallback_strategy
    prev_strategy = ""
    obs_since_switch = 0
    declining_windows = 0
    last_adjustment: dict[str, Any] | None = None
    last_switch_reason = ""
    stable_batches = 0

    for s in sorted(timeline_samples, key=lambda x: (x["submitted_at"], x["question_id"])):
        sid = s["strategy_id"]
        by_strat.setdefault(sid, []).append(s["score"])
        if sid == current:
            obs_since_switch += 1

        # 检查是否可进入早期失效回退。
        if prev_strategy and sid == current and obs_since_switch >= ROLLBACK_MIN_OBS:
            cur_recent = by_strat[current][-obs_since_switch:]
            prev_scores = by_strat.get(prev_strategy) or []
            if prev_scores:
                cur_avg = sum(cur_recent) / len(cur_recent)
                prev_avg = sum(prev_scores) / len(prev_scores)
                if cur_avg < 0.34 and (prev_avg - cur_avg) >= 0.25:
                    old_cur = current
                    current = prev_strategy
                    prev_strategy = old_cur
                    obs_since_switch = 0
                    declining_windows = 0
                    stable_batches = 0
                    last_switch_reason = "新策略近期表现明显下滑，已回退至原策略"
                    last_adjustment = {
                        "from": old_cur,
                        "to": current,
                        "reason": last_switch_reason,
                        "at": s["submitted_at"],
                        "rollback": True,
                    }
                    continue

        # 冷却期内禁止频繁震荡切换。
        if prev_strategy and obs_since_switch < COOLDOWN_OBS:
            continue

        # 评估当前候选领先者（仅当 ≥ 2 种策略各 ≥ 12 样本且领先 ≥ 10 分并超过不确定度边界）。
        qualified = []
        for k, vals in by_strat.items():
            if len(vals) >= MIN_SAMPLES_L3:
                p = sum(vals) / len(vals)
                qualified.append((k, p, len(vals), _se_score(p, len(vals))))
        if len(qualified) >= 2:
            qualified.sort(key=lambda x: (-x[1], -x[2], x[0]))
            best_s, best_p, best_n, best_se = qualified[0]
            sec_s, sec_p, _, sec_se = qualified[1]
            margin = (best_p - sec_p) * 100.0
            se_gap = math.sqrt(best_se * best_se + sec_se * sec_se) * 100.0
            if margin >= MIN_SCORE_MARGIN and margin >= se_gap:
                if best_s != current:
                    old_cur = current
                    prev_strategy = old_cur
                    current = best_s
                    obs_since_switch = 0
                    declining_windows = 0
                    stable_batches = 1
                    last_switch_reason = f"独立检验综合领先 {round(margin, 1)} 分"
                    last_adjustment = {
                        "from": old_cur,
                        "to": best_s,
                        "reason": last_switch_reason,
                        "at": s["submitted_at"],
                        "rollback": False,
                    }
                else:
                    # 持续领先且近期未明显下滑则累计稳定窗口。
                    cur_vals = by_strat[current]
                    if len(cur_vals) >= 18:
                        mid = len(cur_vals) // 2
                        early = sum(cur_vals[:mid]) / mid
                        late = sum(cur_vals[mid:]) / (len(cur_vals) - mid)
                        if late < early - 0.10:
                            declining_windows += 1
                            if declining_windows >= 2 and prev_strategy:
                                old_cur = current
                                current = prev_strategy
                                prev_strategy = old_cur
                                obs_since_switch = 0
                                declining_windows = 0
                                stable_batches = 0
                                last_switch_reason = "连续两个窗口表现下滑，已重新评估并切换"
                                last_adjustment = {
                                    "from": old_cur,
                                    "to": current,
                                    "reason": last_switch_reason,
                                    "at": s["submitted_at"],
                                    "rollback": True,
                                }
                        else:
                            declining_windows = 0
                            stable_batches = min(4, stable_batches + 1)

    return {
        "active_strategy": current,
        "previous_strategy": prev_strategy,
        "obs_since_switch": obs_since_switch,
        "declining_windows": declining_windows,
        "stable_batches": stable_batches,
        "last_adjustment": last_adjustment,
    }


def evaluate_policy_state(
    ev_rows: list[dict[str, Any]],
    sessions_map: dict[str, dict[str, Any]] | None,
    course_id: str,
    *,
    knowledge_type: str = "",
    stage: str = "",
    mastery_band: str = "",
    diff_band: str = "",
    nov_band: str = "",
    task_type: str = "",
) -> dict[str, Any]:
    """评估 L0–L4 决策等级、可比策略排名、防震荡状态与探索比例（纯本地 0 调用）。"""
    cid = _norm_course(course_id)
    kt = knowledge_type or "concept"
    fallback = default_strategy(cid, kt)
    enriched = _enrich_samples(ev_rows, sessions_map, cid)
    bucket_level, bucket_rows = _select_comparable_bucket(
        enriched,
        course_id=cid,
        knowledge_type=knowledge_type,
        stage=stage,
        mastery_band=mastery_band,
        diff_band=diff_band,
        nov_band=nov_band,
        task_type=task_type,
    )
    scored = _score_bucket(bucket_rows)
    strats = scored["strategies"]
    q_l1 = [s for s in strats if s["samples"] >= MIN_SAMPLES_L1]
    q_l3 = [s for s in strats if s["samples"] >= MIN_SAMPLES_L3 and s["composite_score"] is not None]

    # 判断等级 L0–L4；仅一种策略达标时严格停在 L1，不允许自动切换。
    level = "L0"
    preferred = fallback
    actionable = False
    transitions = _compute_transitions(bucket_rows, fallback)

    if len(q_l1) == 1:
        level = "L1"
        preferred = fallback
    elif len(q_l1) >= 2:
        level = "L2"
        preferred = q_l1[0]["strategy_id"]
        if len(q_l3) >= 2:
            top, runner = q_l3[0], q_l3[1]
            margin = round(float(top["composite_score"]) - float(runner["composite_score"]), 1)
            se_gap = math.sqrt(top["se"] ** 2 + runner["se"] ** 2) * 100.0
            if margin >= MIN_SCORE_MARGIN and margin >= se_gap and transitions["active_strategy"] == top["strategy_id"]:
                actionable = True
                preferred = top["strategy_id"]
                level = "L4" if transitions["stable_batches"] >= 2 else "L3"
            elif transitions["last_adjustment"] and transitions["last_adjustment"].get("rollback"):
                preferred = transitions["active_strategy"]

    pref_rate, exp_rate = EXPLORATION_RATES.get(level, (0.60, 0.40))
    return {
        "course_id": cid,
        "bucket_level": bucket_level,
        "level": level,
        "actionable": actionable,
        "preferred_strategy": preferred,
        "default_strategy": fallback,
        "preferred_prob": pref_rate,
        "explore_prob": exp_rate,
        "total_samples": scored["total_samples"],
        "qualified_l1": len(q_l1),
        "qualified_l3": len(q_l3),
        "strategies": [
            {k: v for k, v in s.items() if k != "timeline"}
            for s in strats
        ],
        "last_adjustment": transitions["last_adjustment"],
        "obs_since_switch": transitions["obs_since_switch"],
    }


def select_strategy(
    ev_rows: list[dict[str, Any]],
    sessions_map: dict[str, dict[str, Any]] | None,
    course_id: str,
    *,
    stage: str = "lesson",
    effective_mode: str = "practice",
    text: str = "",
    prior_state: str = "",
    repeated_error: bool = False,
    manual_strategy: str = "",
    episode_slot: str = "",
    adaptive_enabled: bool = True,
) -> dict[str, Any] | None:
    """选择本轮教学策略；独立检验、正式考试或关闭自适应教学时返回 None（严格隔离）。"""
    if not adaptive_enabled:
        return None
    if effective_mode in ("test", "review", "independent", "exam") or stage in ("exam", "independent_test"):
        return None
    cid = _norm_course(course_id)
    ktype = infer_knowledge_type(cid, text, stage=stage, prior_state=prior_state, repeated_error=repeated_error)
    candidates = candidate_strategies(cid, ktype, stage)

    manual = normalize_strategy_id(manual_strategy)
    if manual and manual in STRATEGY_SPECS:
        return {
            "strategy_id": manual,
            "strategy_version": STRATEGY_VERSION,
            "selection_reason": "manual",
            "knowledge_type": ktype,
            "stage": stage,
            "policy_level": "manual",
            "instruction": format_strategy_instruction(manual),
        }

    policy = evaluate_policy_state(ev_rows, sessions_map, cid, knowledge_type=ktype, stage=stage)
    pref = policy["preferred_strategy"]
    if pref not in candidates:
        pref = candidates[0]
    alts = [s for s in candidates if s != pref]

    # 连续多次表现不佳的策略暂时降低探索优先级。
    streak_map = {s["strategy_id"]: int(s.get("recent_fail_streak") or 0) for s in policy["strategies"]}
    healthy_alts = [s for s in alts if streak_map.get(s, 0) < 3]
    pool = healthy_alts if healthy_alts else alts

    reason = "auto_recommended" if policy["level"] in ("L3", "L4") else "default"
    chosen = pref
    if pool and policy["explore_prob"] > 0:
        seed_raw = f"{cid}|{stage}|{ktype}|{episode_slot}|{policy['total_samples']}"
        digest = hashlib.sha256(seed_raw.encode("utf-8")).digest()
        roll = int.from_bytes(digest[:4], "big") / float(2 ** 32)
        if roll < policy["explore_prob"]:
            pick_idx = int.from_bytes(digest[4:8], "big") % len(pool)
            chosen = pool[pick_idx]
            reason = "explore"

    return {
        "strategy_id": chosen,
        "strategy_version": STRATEGY_VERSION,
        "selection_reason": reason,
        "knowledge_type": ktype,
        "stage": stage,
        "policy_level": policy["level"],
        "instruction": format_strategy_instruction(chosen),
    }


def build_teaching_effect_report(
    ev_rows: list[dict[str, Any]],
    sessions_map: dict[str, dict[str, Any]] | None,
    course_id: str = "all",
    *,
    adaptive_enabled: bool = True,
) -> dict[str, Any]:
    """构建默认折叠的「教学效果」汇总数据与开发者诊断（纯本地 0 调用）。"""
    cid = _norm_course(course_id) if course_id and course_id != "all" else "all"
    policy = evaluate_policy_state(ev_rows, sessions_map, cid)
    ses_map = sessions_map if isinstance(sessions_map, dict) else {}
    episode_count = sum(
        len(s.get("teaching_episodes") or {})
        for s in ses_map.values()
        if isinstance(s, dict) and isinstance(s.get("teaching_episodes"), dict)
        and (cid == "all" or _norm_course(str(s.get("course_id") or "")) == cid)
    )

    seen_ids = {s["strategy_id"] for s in policy["strategies"]}
    unverified = [
        {"strategy_id": sid, "label": spec["label"]}
        for sid, spec in STRATEGY_SPECS.items()
        if (cid == "all" or _course_matches(spec["courses"], cid)) and sid not in seen_ids
    ]

    # 按知识类型汇总高置信偏好，样本不足时留空。
    enriched = _enrich_samples(ev_rows, ses_map, cid)
    ktypes = sorted({s["knowledge_type"] for s in enriched if s.get("knowledge_type")})
    by_type = []
    for kt in ktypes:
        kp = evaluate_policy_state(ev_rows, ses_map, cid, knowledge_type=kt)
        if kp["level"] in ("L2", "L3", "L4"):
            by_type.append({
                "knowledge_type": kt,
                "level": kp["level"],
                "preferred_strategy": kp["preferred_strategy"],
                "preferred_label": (STRATEGY_SPECS.get(kp["preferred_strategy"]) or {}).get("label", kp["preferred_strategy"]),
            })

    # 仅在有足够证据（L3/L4）时生成一句话自然语言发现，避免制造噪点。
    headline = ""
    if policy["level"] in ("L3", "L4") and policy["preferred_strategy"] in STRATEGY_SPECS:
        lbl = STRATEGY_SPECS[policy["preferred_strategy"]]["label"]
        headline = f"最近，你在通过「{lbl}」学习后，独立解题的表现更好。"

    rows = [
        {
            "strategy_id": s["strategy_id"],
            "label": s["label"],
            "samples": s["samples"],
            "independent_pass_rate": s["independent_pass_rate"],
            "composite_score": s["composite_score"],
            "score_display": str(s["composite_score"]) if s["composite_score"] is not None else "样本不足",
            "confidence": s["confidence"],
        }
        for s in policy["strategies"]
    ]

    pref_id = policy["preferred_strategy"]
    return {
        "adaptive_enabled": bool(adaptive_enabled),
        "headline": headline,
        "level": policy["level"],
        "current_strategy": pref_id,
        "current_label": (STRATEGY_SPECS.get(pref_id) or {}).get("label", pref_id),
        "actionable": policy["actionable"],
        "rows": rows,
        "last_adjustment": policy["last_adjustment"],
        "unverified_candidates": unverified[:8],
        "by_knowledge_type": by_type,
        "diagnostics": {
            "bucket_level": policy["bucket_level"],
            "policy_level": policy["level"],
            "total_episodes": episode_count,
            "comparable_samples": policy["total_samples"],
            "qualified_l1": policy["qualified_l1"],
            "qualified_l3": policy["qualified_l3"],
            "preferred_prob": policy["preferred_prob"],
            "explore_prob": policy["explore_prob"],
            "obs_since_switch": policy["obs_since_switch"],
            "min_samples_l1": MIN_SAMPLES_L1,
            "min_samples_l3": MIN_SAMPLES_L3,
        },
    }
