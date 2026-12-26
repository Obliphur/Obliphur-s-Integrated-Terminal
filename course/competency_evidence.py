# -*- coding: utf-8 -*-
"""能力评估证据、训练会话、重判失活标记、Ⅰ–Ⅴ等级计算与旧记录只读归档。"""

from __future__ import annotations

import copy
from datetime import datetime, timedelta
import time
from typing import Any
import uuid

from .competency_framework import (
    LEVEL_KEYS,
    format_level_roman,
    level_rank,
    rank_to_level,
)


VALID_SESSION_MODES = ("smart", "practice", "independent")
VALID_SCOPES = ("chapter", "chapters", "subject", "ability", "diagnosis")
VALID_QUESTION_TYPES = ("normal", "composite", "extended", "auto")
VALID_EFFECTIVE_MODES = ("test", "practice", "variant", "review")


def default_competency_state() -> dict[str, Any]:
    """返回顶层 competency 字典的默认空结构。"""
    return {
        "frameworks": {},
        "sessions": {},
        "evidence": {},
        "reports": {},
        "legacy_archive": {},
    }


def normalize_competency_state(raw: Any) -> dict[str, Any]:
    """归一化 competency 顶层字典，确保五个子容器均存在且类型正确。"""
    out = default_competency_state()
    if not isinstance(raw, dict):
        return out
    for k in ("frameworks", "sessions", "evidence", "reports", "legacy_archive"):
        v = raw.get(k)
        if isinstance(v, dict):
            out[k] = copy.deepcopy(v)
    return out


def _now_ms() -> int:
    return int(time.time() * 1000)


def local_day_from_ms(ts_ms: int | float) -> str:
    """将毫秒时间戳转换为本地时区的 YYYY-MM-DD 字符串。"""
    try:
        dt = datetime.fromtimestamp(float(ts_ms) / 1000.0).astimezone()
    except (TypeError, ValueError, OSError, OverflowError):
        dt = datetime.now().astimezone()
    return dt.strftime("%Y-%m-%d")


def day_bounds_ms(day_str: str) -> tuple[int, int]:
    """返回本地时区指定日期（YYYY-MM-DD）的起止毫秒时间戳（闭区间）。"""
    dt = datetime.strptime(str(day_str).strip(), "%Y-%m-%d")
    start_dt = datetime(dt.year, dt.month, dt.day, 0, 0, 0, 0).astimezone()
    next_day = dt + timedelta(days=1)
    end_dt = datetime(next_day.year, next_day.month, next_day.day, 0, 0, 0, 0).astimezone()
    start_ms = int(round(start_dt.timestamp() * 1000))
    end_ms = int(round(end_dt.timestamp() * 1000)) - 1
    return start_ms, max(start_ms, end_ms)


def split_active_spans_by_day(active_spans: list | tuple | None) -> dict[str, int]:
    """将可能跨午夜的 [start_ms, end_ms] 活跃时长片段按本地日期切分汇总为毫秒字典。"""
    totals: dict[str, int] = {}
    if not active_spans:
        return totals
    for span in active_spans:
        if not isinstance(span, (list, tuple)) or len(span) < 2:
            continue
        try:
            s_ms = int(span[0])
            e_ms = int(span[1])
        except (TypeError, ValueError):
            continue
        if e_ms <= s_ms or s_ms <= 0:
            continue
        cur = s_ms
        # 防御异常超长片段（避免误传秒/损坏时间戳死循环）
        max_guard = 0
        while cur < e_ms and max_guard < 3660:
            max_guard += 1
            cur_dt = datetime.fromtimestamp(cur / 1000.0).astimezone()
            day_key = cur_dt.strftime("%Y-%m-%d")
            next_date = (cur_dt.date() + timedelta(days=1))
            next_midnight = datetime(next_date.year, next_date.month, next_date.day, 0, 0, 0, 0, tzinfo=cur_dt.tzinfo)
            boundary_ms = int(round(next_midnight.timestamp() * 1000))
            if boundary_ms <= cur:
                boundary_ms = cur + 86_400_000
            seg_end = min(e_ms, boundary_ms)
            dur = seg_end - cur
            if dur > 0:
                totals[day_key] = totals.get(day_key, 0) + dur
            cur = seg_end
    return totals


def new_session(
    course_id: str,
    *,
    device_id: str = "",
    mode: str = "smart",
    scope: str = "chapter",
    scope_ids: list[str] | None = None,
    question_type: str = "auto",
    difficulty_range: list[int] | tuple[int, int] = (20, 80),
    novelty_range: list[int] | tuple[int, int] = (20, 80),
    budget_questions: int = 0,
    budget_minutes: int = 0,
    started_at: int = 0,
    session_id: str = "",
) -> dict[str, Any]:
    """创建一条新的能力训练会话记录。"""
    now = int(started_at) if started_at else _now_ms()
    sid = str(session_id or f"cses_{uuid.uuid4().hex[:12]}")
    m = str(mode or "smart")
    if m not in VALID_SESSION_MODES:
        m = "smart"
    sc = str(scope or "chapter")
    if sc not in VALID_SCOPES:
        sc = "chapter"
    qt = str(question_type or "auto")
    if qt not in VALID_QUESTION_TYPES:
        qt = "auto"

    def _clamp_range(rng) -> list[int]:
        if isinstance(rng, (list, tuple)) and len(rng) >= 2:
            lo = max(0, min(100, int(rng[0])))
            hi = max(0, min(100, int(rng[1])))
            return [min(lo, hi), max(lo, hi)]
        return [20, 80]

    return {
        "id": sid,
        "course_id": str(course_id or "").strip(),
        "device_id": str(device_id or "").strip(),
        "mode": m,
        "scope": sc,
        "scope_ids": [str(x) for x in (scope_ids or []) if x],
        "question_type": qt,
        "difficulty_range": _clamp_range(difficulty_range),
        "novelty_range": _clamp_range(novelty_range),
        "budget_questions": max(0, int(budget_questions or 0)),
        "budget_minutes": max(0, int(budget_minutes or 0)),
        "started_at": now,
        "ended_at": 0,
        "active_spans": [],
        "current_question": None,
        "question_ids": [],
        "updated_at": now,
    }


def _merge_spans(spans: list[list[int]]) -> list[list[int]]:
    clean = []
    for sp in spans:
        if isinstance(sp, (list, tuple)) and len(sp) >= 2:
            try:
                a, b = int(sp[0]), int(sp[1])
            except (TypeError, ValueError):
                continue
            if b > a and a > 0:
                clean.append([a, b])
    if not clean:
        return []
    clean.sort(key=lambda x: (x[0], x[1]))
    merged = [clean[0]]
    for a, b in clean[1:]:
        if a <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    return merged


def record_active_span(session: dict[str, Any], start_ms: int, end_ms: int) -> dict[str, Any]:
    """向会话追加一段活跃学习时长并合并重叠区间。"""
    s = int(start_ms)
    e = int(end_ms)
    if e <= s or s <= 0:
        return session
    spans = list(session.get("active_spans") or [])
    spans.append([s, e])
    session["active_spans"] = _merge_spans(spans)
    session["updated_at"] = max(int(session.get("updated_at") or 0), e, _now_ms())
    return session


def update_session_current_question(
    session: dict[str, Any], question_dict: dict[str, Any] | None, *, make_current: bool = True,
) -> dict[str, Any]:
    """更新会话当前题目，并维护去重后的 question_ids 列表；排队生成的题可只登记 ID。"""
    now = _now_ms()
    if question_dict is None:
        session["current_question"] = None
        session["updated_at"] = max(int(session.get("updated_at") or 0), now)
        return session
    qcopy = copy.deepcopy(question_dict)
    qid = str(qcopy.get("question_id") or qcopy.get("id") or "").strip()
    if qid:
        qcopy.setdefault("question_id", qid)
        qids = list(session.get("question_ids") or [])
        if qid not in qids:
            qids.append(qid)
            session["question_ids"] = qids
    # 当前题被确认后新生成的题只在队列里；若会话还没有当前题则补设为当前题
    if make_current or not isinstance(session.get("current_question"), dict):
        session["current_question"] = qcopy
    session["updated_at"] = max(int(session.get("updated_at") or 0), now)
    return session


def convert_question_to_practice(session: dict[str, Any], question_id: str) -> bool:
    """仅将指定的一道题目切换为辅助练习，绝不篡改整个会话的 mode。"""
    qid = str(question_id or "").strip()
    if not qid or not isinstance(session, dict):
        return False
    cur = session.get("current_question")
    if isinstance(cur, dict) and str(cur.get("question_id") or cur.get("id") or "") == qid:
        cur["converted_to_practice"] = True
        cur["effective_mode"] = "practice"
        cur["assisted"] = True
        session["updated_at"] = max(int(session.get("updated_at") or 0), _now_ms())
        return True
    # 若该题仍在会话题列表中，记录该单题已转练
    qids = [str(x) for x in (session.get("question_ids") or [])]
    if qid in qids:
        converted = list(session.get("converted_question_ids") or [])
        if qid not in converted:
            converted.append(qid)
            session["converted_question_ids"] = converted
        session["updated_at"] = max(int(session.get("updated_at") or 0), _now_ms())
        return True
    return False


def question_converted_to_practice(session: dict[str, Any] | None, question_id: str) -> bool:
    """该题是否已在训练会话里被标记为「本题转练」（当前题标记或转换名单）。"""
    qid = str(question_id or "").strip()
    if not qid or not isinstance(session, dict):
        return False
    converted = session.get("converted_question_ids") or []
    if isinstance(converted, list) and qid in {str(x).strip() for x in converted if str(x or "").strip()}:
        return True
    cur = session.get("current_question")
    if isinstance(cur, dict):
        cur_id = str(cur.get("question_id") or cur.get("id") or "").strip()
        if cur_id == qid and (bool(cur.get("converted_to_practice"))
                              or cur.get("effective_mode") == "practice" or bool(cur.get("assisted"))):
            return True
    return False


def finish_session(session: dict[str, Any], ended_at_ms: int = 0) -> dict[str, Any]:
    """结束训练会话，记录 ended_at 与 updated_at。"""
    ts = int(ended_at_ms) if ended_at_ms else _now_ms()
    session["ended_at"] = max(int(session.get("started_at") or 0), ts)
    session["updated_at"] = max(int(session.get("updated_at") or 0), session["ended_at"])
    return session


def normalize_evidence(item: dict[str, Any]) -> dict[str, Any]:
    """清洗并补全单条能力评估证据字段，保留 original_* 首次判定与有效修订号。"""
    if not isinstance(item, dict):
        raise ValueError("证据项必须是字典")
    eid = str(item.get("id") or f"ev_{uuid.uuid4().hex[:12]}").strip()
    try:
        sub_ms = int(item.get("submitted_at") or _now_ms())
    except (TypeError, ValueError):
        sub_ms = _now_ms()
    if 0 < sub_ms < 10_000_000_000:
        # 兼容误传秒级时间戳
        sub_ms *= 1000
    sub_day = str(item.get("submitted_day") or "").strip()
    if not sub_day:
        sub_day = local_day_from_ms(sub_ms)

    mode = str(item.get("mode") or "smart").strip()
    if mode not in VALID_SESSION_MODES:
        mode = "smart"
    eff_mode = str(item.get("effective_mode") or "test").strip()
    if eff_mode not in VALID_EFFECTIVE_MODES:
        eff_mode = "practice" if bool(item.get("assisted")) else "test"

    try:
        part_count = max(1, int(item.get("part_count") or 1))
    except (TypeError, ValueError):
        part_count = 1
    try:
        part_index = max(1, min(part_count, int(item.get("part_index") or 1)))
    except (TypeError, ValueError):
        part_index = 1

    try:
        diff = max(0, min(100, int(item.get("difficulty") if item.get("difficulty") is not None else 50)))
    except (TypeError, ValueError):
        diff = 50
    try:
        nov = max(0, min(100, int(item.get("novelty") if item.get("novelty") is not None else 40)))
    except (TypeError, ValueError):
        nov = 40
    try:
        hint_cnt = max(0, int(item.get("hint_count") or 0))
    except (TypeError, ValueError):
        hint_cnt = 0
    try:
        rev = max(1, int(item.get("rev") or 1))
    except (TypeError, ValueError):
        rev = 1
    try:
        fw_ver = max(1, int(item.get("framework_version") or 1))
    except (TypeError, ValueError):
        fw_ver = 1

    orig_passed = item.get("original_passed")
    if orig_passed is not None:
        orig_passed = bool(orig_passed)

    tl_raw = str(item.get("target_level") or "").strip().upper()
    tl = tl_raw if tl_raw in LEVEL_KEYS else ("III" if tl_raw == "" else rank_to_level(level_rank(tl_raw)))

    out = {
        "id": eid,
        "session_id": str(item.get("session_id") or "").strip(),
        "question_id": str(item.get("question_id") or eid).strip(),
        "part_index": part_index,
        "part_count": part_count,
        "course_id": str(item.get("course_id") or "").strip(),
        "chapter_id": str(item.get("chapter_id") or "").strip(),
        "lesson_id": str(item.get("lesson_id") or "").strip(),
        "ability_id": str(item.get("ability_id") or "").strip(),
        "dimension_id": str(item.get("dimension_id") or "").strip(),
        "knowledge_points": [str(k) for k in (item.get("knowledge_points") or []) if str(k).strip()],
        "difficulty": diff,
        "novelty": nov,
        "mode": mode,
        "effective_mode": eff_mode,
        "assisted": bool(item.get("assisted", False)),
        "hint_count": hint_cnt,
        "converted_to_practice": bool(item.get("converted_to_practice", False)),
        "passed": bool(item.get("passed", False)),
        "cause": str(item.get("cause") or "").strip(),
        "evidence_text": str(item.get("evidence_text") or "").strip(),
        "context_tag": str(item.get("context_tag") or "").strip(),
        "submitted_at": sub_ms,
        "submitted_day": sub_day,
        "rev": rev,
        "original_passed": orig_passed,
        "original_cause": str(item.get("original_cause") or "").strip(),
        "original_evidence_text": str(item.get("original_evidence_text") or "").strip(),
        "voided": bool(item.get("voided", False)),
        "device_id": str(item.get("device_id") or "").strip(),
        "framework_version": fw_ver,
        "target_level": tl or "III",
        "due_day": str(item.get("due_day") or "").strip(),
    }
    ev_src = str(item.get("evidence_source") or "").strip().lower()
    if ev_src in ("typed_answer", "handwritten_image", "mixed"):
        out["evidence_source"] = ev_src
    sub_tags = item.get("sub_tags")
    if isinstance(sub_tags, list):
        cleaned_tags = [str(t).strip() for t in sub_tags if str(t).strip()]
        if cleaned_tags:
            out["sub_tags"] = cleaned_tags
    if "has_draft_image" in item:
        out["has_draft_image"] = bool(item.get("has_draft_image"))
    if "is_retry" in item:
        out["is_retry"] = bool(item.get("is_retry"))
    sub_mode = str(item.get("submission_mode") or "").strip().lower()
    if sub_mode in ("text_only", "image_only", "image_with_text"):
        out["submission_mode"] = sub_mode
    if item.get("image_count") is not None:
        try:
            out["image_count"] = max(0, int(item.get("image_count") or 0))
        except (TypeError, ValueError):
            pass
    verdict = str(item.get("verdict") or "").strip().upper()
    if verdict in ("PASS", "NEEDS_WORK", "UNREADABLE", "CONFLICT", "QUESTION_INVALID"):
        out["verdict"] = verdict
    if item.get("answer_ms") is not None:
        try:
            ans_ms = int(item.get("answer_ms") or 0)
            if ans_ms > 0:
                out["answer_ms"] = ans_ms
        except (TypeError, ValueError):
            pass
    strat = str(item.get("teaching_strategy") or "").strip()[:48]
    if strat:
        out["teaching_strategy"] = strat
    return out


def mark_stale_reports_for_evidence(
    comp_state: dict[str, Any],
    evidence_id: str,
    new_ev: dict[str, Any] | None = None,
) -> list[str]:
    """当引用过的证据发生修订或作废时，仅将相关报告标记为 stale_by_regrade=True，不改动原点评文本。"""
    eid = str(evidence_id or "").strip()
    if not eid:
        return []
    reports = comp_state.get("reports")
    if not isinstance(reports, dict):
        return []
    new_rev = int((new_ev or {}).get("rev") or 1)
    newly_stale: list[str] = []
    for rid, rep in reports.items():
        if not isinstance(rep, dict):
            continue
        cited = rep.get("cited_evidence_ids") or []
        if eid not in cited:
            continue
        revs_map = rep.get("cited_evidence_revs") if isinstance(rep.get("cited_evidence_revs"), dict) else {}
        cited_rev = int(revs_map.get(eid) or 1)
        if new_ev is None or new_rev > cited_rev or bool(new_ev.get("voided")):
            if not rep.get("stale_by_regrade"):
                rep["stale_by_regrade"] = True
                newly_stale.append(str(rid))
    return newly_stale


def upsert_evidence(comp_state: dict[str, Any], item: dict[str, Any]) -> tuple[bool, list[str]]:
    """按 id 去重写入证据；仅当为新记录或 rev 更大时更新，并检查是否使已引用报告过期。"""
    norm = normalize_evidence(item)
    ev_map = comp_state.setdefault("evidence", {})
    eid = norm["id"]
    existing = ev_map.get(eid)
    if isinstance(existing, dict):
        old_rev = int(existing.get("rev") or 1)
        if norm["rev"] <= old_rev:
            return False, []
        # 保留首次判定记录
        if existing.get("original_passed") is not None:
            norm["original_passed"] = existing.get("original_passed")
            norm["original_cause"] = existing.get("original_cause", "")
            norm["original_evidence_text"] = existing.get("original_evidence_text", "")
        elif norm.get("original_passed") is None:
            norm["original_passed"] = bool(existing.get("passed", False))
            norm["original_cause"] = str(existing.get("cause") or "")
            norm["original_evidence_text"] = str(existing.get("evidence_text") or "")
        ev_map[eid] = norm
        stale_ids = mark_stale_reports_for_evidence(comp_state, eid, norm)
        return True, stale_ids

    ev_map[eid] = norm
    stale_ids: list[str] = []
    # 同步场景下报告可能先到、高修订证据后到
    if norm["rev"] > 1 or norm["voided"]:
        stale_ids = mark_stale_reports_for_evidence(comp_state, eid, norm)
    return True, stale_ids


def regrade_evidence(
    comp_state: dict[str, Any],
    evidence_id: str,
    *,
    passed: bool | None = None,
    cause: str | None = None,
    evidence_text: str | None = None,
    voided: bool | None = None,
) -> tuple[dict[str, Any] | None, list[str]]:
    """原地重判证据：保留首次判定与原提交时间，rev 递增，并标记引用报告 stale_by_regrade。"""
    ev_map = comp_state.setdefault("evidence", {})
    existing = ev_map.get(str(evidence_id))
    if not isinstance(existing, dict):
        return None, []
    updated = copy.deepcopy(existing)
    if updated.get("original_passed") is None:
        updated["original_passed"] = bool(updated.get("passed", False))
        updated["original_cause"] = str(updated.get("cause") or "")
        updated["original_evidence_text"] = str(updated.get("evidence_text") or "")
    if passed is not None:
        updated["passed"] = bool(passed)
    if cause is not None:
        updated["cause"] = str(cause).strip()
    if evidence_text is not None:
        updated["evidence_text"] = str(evidence_text).strip()
    if voided is not None:
        updated["voided"] = bool(voided)
    updated["rev"] = int(updated.get("rev") or 1) + 1
    # 明确保持原 submitted_at / submitted_day，确保重判不改变题目所属日期
    ev_map[str(evidence_id)] = updated
    stale_ids = mark_stale_reports_for_evidence(comp_state, str(evidence_id), updated)
    return copy.deepcopy(updated), stale_ids


def reclassify_evidence_as_practice(comp_state: dict[str, Any], evidence_id: str) -> tuple[dict[str, Any] | None, list[str]]:
    """把已写入的单题证据改计为辅助练习（保持首判结果，只改口径并递增 rev）。"""
    ev_map = comp_state.setdefault("evidence", {})
    existing = ev_map.get(str(evidence_id))
    if not isinstance(existing, dict):
        return None, []
    if (
        str(existing.get("effective_mode") or "") == "practice"
        and bool(existing.get("assisted"))
        and bool(existing.get("converted_to_practice"))
    ):
        return copy.deepcopy(existing), []
    updated = copy.deepcopy(existing)
    updated["mode"] = "practice"
    updated["effective_mode"] = "practice"
    updated["assisted"] = True
    updated["converted_to_practice"] = True
    updated["rev"] = int(updated.get("rev") or 1) + 1
    ev_map[str(evidence_id)] = updated
    stale_ids = mark_stale_reports_for_evidence(comp_state, str(evidence_id), updated)
    return copy.deepcopy(updated), stale_ids


def _is_independent_ev(ev: dict[str, Any]) -> bool:
    return (
        not bool(ev.get("assisted"))
        and str(ev.get("effective_mode") or "test") != "practice"
        and not bool(ev.get("converted_to_practice"))
    )


def _aggregate_observations(evidence_list: list[dict[str, Any]], as_of_ms: int | None) -> dict[str, list[dict[str, Any]]]:
    """将有效证据按 (question_id, ability_id) 合并为 1 条观测，防止综合/拓展多小问虚增复验次数。"""
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for raw in evidence_list:
        if not isinstance(raw, dict):
            continue
        if bool(raw.get("voided")):
            continue
        aid = str(raw.get("ability_id") or "").strip()
        if not aid:
            continue
        sub_ms = int(raw.get("submitted_at") or 0)
        if as_of_ms is not None and sub_ms > int(as_of_ms):
            continue
        qid = str(raw.get("question_id") or raw.get("id") or "").strip()
        grouped.setdefault((qid, aid), []).append(raw)

    by_ability: dict[str, list[dict[str, Any]]] = {}
    eff_prio = {"review": 4, "variant": 3, "test": 2, "practice": 1}

    for (qid, aid), rows in grouped.items():
        rows_sorted = sorted(rows, key=lambda r: (int(r.get("submitted_at") or 0), int(r.get("part_index") or 1)))
        indep_rows = [r for r in rows_sorted if _is_independent_ev(r)]
        is_indep = len(indep_rows) == len(rows_sorted)
        rep = indep_rows[-1] if indep_rows else rows_sorted[-1]
        part_total = len(rows_sorted)
        part_passed = sum(1 for r in rows_sorted if bool(r.get("passed")))
        # 独立观测：本道题在该能力下的全部独立小问均通过才记为整题独立通过
        obs_passed = all(bool(r.get("passed")) for r in indep_rows) if is_indep else all(bool(r.get("passed")) for r in rows_sorted)
        # 选定最具代表性的 effective_mode
        best_eff = max(rows_sorted, key=lambda r: eff_prio.get(str(r.get("effective_mode") or "test"), 0)).get("effective_mode") or "test"
        if not is_indep:
            best_eff = "practice"
        # 目标等级：取本观测中出现的最高合法等级，默认 III
        lvl_ranks = [level_rank(r.get("target_level")) for r in rows_sorted if level_rank(r.get("target_level")) > 0]
        obs_level = rank_to_level(max(lvl_ranks)) if lvl_ranks else "III"
        sub_at = max(int(r.get("submitted_at") or 0) for r in rows_sorted)
        sub_day = str(rep.get("submitted_day") or local_day_from_ms(sub_at))
        ctx = str(rep.get("context_tag") or "").strip() or qid
        causes = [str(r.get("cause") or "").strip() for r in rows_sorted if not bool(r.get("passed")) and str(r.get("cause") or "").strip()]
        due_days = [str(r.get("due_day") or "").strip() for r in rows_sorted if str(r.get("due_day") or "").strip()]
        obs = {
            "question_id": qid,
            "ability_id": aid,
            "independent": is_indep,
            "effective_mode": best_eff,
            "passed": obs_passed,
            "part_passed": part_passed,
            "part_total": part_total,
            "hint_count": max(int(r.get("hint_count") or 0) for r in rows_sorted),
            "context_tag": ctx,
            "target_level": obs_level,
            "submitted_at": sub_at,
            "submitted_day": sub_day,
            "due_day": max(due_days) if due_days else "",
            "cause": causes[-1] if causes else "",
            "evidence_id": str(rep.get("id") or ""),
            "evidence_ids": [str(r.get("id") or "") for r in rows_sorted if r.get("id")],
        }
        by_ability.setdefault(aid, []).append(obs)

    for aid in by_ability:
        by_ability[aid].sort(key=lambda o: (int(o["submitted_at"]), o["question_id"]))
    return by_ability


def _compute_snapshot(
    evidence_list: list[dict[str, Any]],
    fw: dict[str, Any],
    as_of_ms: int | None,
    today_day: str,
) -> dict[str, Any]:
    obs_map = _aggregate_observations(evidence_list, as_of_ms)
    eff_today = str(today_day or "").strip() or (local_day_from_ms(as_of_ms) if as_of_ms is not None else local_day_from_ms(_now_ms()))

    abilities_out: dict[str, dict[str, Any]] = {}
    dimensions_out: list[dict[str, Any]] = []
    valid_axes = 0

    for dim in fw.get("dimensions") or []:
        if not isinstance(dim, dict):
            continue
        did = str(dim.get("id") or "")
        dname = str(dim.get("name") or "")
        dweight = float(dim.get("weight") or 1.0)
        dim_tested_scores: list[float] = []
        dim_confirmed_scores: list[float] = []
        dim_sub_ids: list[str] = []
        dim_measured = 0
        dim_confirmed_cnt = 0
        dim_fail_cnt = 0
        dim_pending_review_cnt = 0

        for ab in dim.get("sub_abilities") or []:
            if not isinstance(ab, dict):
                continue
            aid = str(ab.get("id") or "")
            aname = str(ab.get("name") or "")
            dim_sub_ids.append(aid)
            obs_list = obs_map.get(aid, [])
            sample_size = len(obs_list)

            indep_obs = [o for o in obs_list if o["independent"]]
            assisted_obs = [o for o in obs_list if not o["independent"]]
            indep_passes = [o for o in indep_obs if o["passed"]]
            indep_fails = [o for o in indep_obs if not o["passed"]]
            part_passed = sum(o["part_passed"] for o in obs_list)
            part_total = sum(o["part_total"] for o in obs_list)

            confirmed_level = ""
            preliminary_level = ""
            cross_day_review_passed = False
            distinct_contexts = sorted({o["context_tag"] for o in indep_passes if o["context_tag"]})

            if indep_passes:
                max_indep_rank = max(level_rank(o["target_level"]) for o in indep_passes)
                preliminary_level = rank_to_level(max_indep_rank)
                first_pass_day = min(o["submitted_day"] for o in indep_passes)
                cross_day_review_passed = any(
                    o["effective_mode"] == "review" and o["submitted_day"] > first_pass_day
                    for o in indep_passes
                )
                # 从 V 向下尝试确认等级；II–IV 需要至少 2 个不同情境独立通过，V 另需跨日延迟复验
                for r in (5, 4, 3, 2):
                    qualifying = [o for o in indep_passes if level_rank(o["target_level"]) >= r]
                    ctxs = {o["context_tag"] for o in qualifying if o["context_tag"]}
                    if len(ctxs) >= 2:
                        if r == 5:
                            earliest_r = min(o["submitted_day"] for o in qualifying)
                            has_xday = any(
                                o["effective_mode"] == "review" and o["submitted_day"] > earliest_r
                                for o in qualifying
                            )
                            if has_xday:
                                confirmed_level = "V"
                                break
                        else:
                            confirmed_level = rank_to_level(r)
                            break
            elif assisted_obs:
                # 引导/辅助完成不能确立 >= II 独立等级，最高仅记录 I
                if any(o["passed"] for o in assisted_obs):
                    preliminary_level = "I"

            # 最近连续独立失败次数
            recent_consec_fails = 0
            for o in reversed(indep_obs):
                if not o["passed"]:
                    recent_consec_fails += 1
                else:
                    break

            last_obs = obs_list[-1] if obs_list else None
            due_overdue = bool(
                last_obs
                and last_obs.get("due_day")
                and eff_today
                and str(last_obs["due_day"]) <= eff_today
            )

            status_note = ""
            if sample_size == 0:
                status = "待测"
            elif confirmed_level:
                if recent_consec_fails >= 2 or (indep_obs and not indep_obs[-1]["passed"]) or due_overdue:
                    status = "待复验"
                    status_note = "近期存在未通过或到期复验，暂保留原确认等级待复验"
                else:
                    status = "已确认"
            else:
                if indep_fails and not indep_passes:
                    status = "有失误记录"
                elif indep_fails and indep_obs and not indep_obs[-1]["passed"]:
                    status = "有失误记录"
                elif assisted_obs and not indep_obs:
                    status = "待复验"
                    status_note = "在引导下完成基础任务，独立表现仍需补测"
                else:
                    status = "待复验"
                    if preliminary_level == "V" and not cross_day_review_passed:
                        status_note = "已达最高级初步表现，仍需跨日延迟复验"
                    elif len(distinct_contexts) == 1:
                        status_note = "单题独立通过记为初步证据，需另一情境独立题确认"

            conf_rank = level_rank(confirmed_level)
            prelim_rank = level_rank(preliminary_level)
            if confirmed_level:
                display_level = format_level_roman(confirmed_level)
            elif preliminary_level:
                display_level = f"{format_level_roman(preliminary_level)}（初步）"
            else:
                display_level = "待测"

            recent_cause = ""
            for o in reversed(obs_list):
                if o.get("cause"):
                    recent_cause = o["cause"]
                    break

            ab_entry = {
                "id": aid,
                "name": aname,
                "dimension_id": did,
                "dimension_name": dname,
                "confirmed_level": confirmed_level,
                "preliminary_level": preliminary_level,
                "level": confirmed_level,
                "display_level": display_level,
                "level_rank": conf_rank,
                "preliminary_rank": prelim_rank,
                "status": status,
                "status_note": status_note,
                "independent_pass_count": len(indep_passes),
                "independent_fail_count": len(indep_fails),
                "assisted_count": len(assisted_obs),
                "distinct_contexts": distinct_contexts,
                "sample_size": sample_size,
                "part_passed": part_passed,
                "part_total": part_total,
                "last_tested_at": int(last_obs["submitted_at"]) if last_obs else 0,
                "last_tested_day": str(last_obs["submitted_day"]) if last_obs else "",
                "due_day": str(last_obs["due_day"]) if last_obs else "",
                "recent_cause": recent_cause,
                "cross_day_review_passed": cross_day_review_passed,
                "representative_evidence_ids": [o["evidence_id"] for o in obs_list if o.get("evidence_id")],
            }
            abilities_out[aid] = ab_entry

            if sample_size > 0:
                dim_measured += 1
                if conf_rank > 0:
                    dim_confirmed_scores.append(float(conf_rank))
                    dim_tested_scores.append(float(conf_rank))
                    dim_confirmed_cnt += 1
                elif prelim_rank > 0:
                    dim_tested_scores.append(float(prelim_rank))
                else:
                    # 仅有独立失误且无通过证据：维度仍记为已测，按最低档 1.0 反映需补救
                    dim_tested_scores.append(1.0)
                if status == "有失误记录":
                    dim_fail_cnt += 1
                elif status == "待复验":
                    dim_pending_review_cnt += 1

        total_subs = len(dim_sub_ids)
        coverage = (dim_measured / total_subs) if total_subs > 0 else 0.0
        # 未测维度严禁填 0，必须留 None
        dim_score = round(sum(dim_tested_scores) / len(dim_tested_scores), 2) if dim_tested_scores else None
        dim_conf_score = round(sum(dim_confirmed_scores) / len(dim_confirmed_scores), 2) if dim_confirmed_scores else None
        if dim_score is not None:
            valid_axes += 1
        if dim_measured == 0:
            dim_status = "待测"
        elif dim_fail_cnt > 0:
            dim_status = "有失误记录"
        elif dim_pending_review_cnt > 0 or dim_confirmed_cnt < dim_measured:
            dim_status = "待复验"
        else:
            dim_status = "已确认"

        dimensions_out.append({
            "id": did,
            "name": dname,
            "weight": dweight,
            "score": dim_score,
            "confirmed_score": dim_conf_score,
            "level": rank_to_level(dim_conf_score) if dim_conf_score is not None else "",
            "display_level": format_level_roman(rank_to_level(dim_score)) if dim_score is not None else "待测",
            "status": dim_status,
            "coverage_ratio": round(coverage, 3),
            "measured_count": dim_measured,
            "pending_count": total_subs - dim_measured,
            "total_count": total_subs,
            "sub_ability_ids": dim_sub_ids,
        })

    return {
        "as_of_ms": as_of_ms,
        "abilities": abilities_out,
        "dimensions": dimensions_out,
        "valid_axes_count": valid_axes,
        "use_list_fallback": valid_axes < 3,
    }


def _empty_ability_profile(
    course_id: str,
    as_of_ms: int | None,
    *,
    chapter_id: str = "",
    as_of_day: str = "",
    framework_status: str = "pending",
) -> dict[str, Any]:
    empty_snap = {
        "as_of_ms": as_of_ms,
        "abilities": {},
        "dimensions": [],
        "valid_axes_count": 0,
        "use_list_fallback": True,
    }
    return {
        "course_id": str(course_id or ""),
        "framework_version": 0,
        "framework_status": framework_status,
        "end_snapshot": empty_snap,
        "start_snapshot": None,
        "delta": {"dimensions": {}},
        "abilities": {},
        "dimensions": [],
        "valid_axes_count": 0,
        "use_list_fallback": True,
        "chapter_id": str(chapter_id or ""),
        "as_of_day": str(as_of_day or ""),
    }


def compute_ability_profile(
    evidence_list: list[dict[str, Any]],
    fw: dict[str, Any] | None,
    *,
    as_of_ms: int | None = None,
    period_start_ms: int | None = None,
    period_end_ms: int | None = None,
    today_day: str = "",
) -> dict[str, Any]:
    """计算指定时间窗口的能力快照：end_snapshot 始终保留此前历史证据，start_snapshot 用于区间对比。"""
    end_ms = period_end_ms if period_end_ms is not None else as_of_ms
    if not isinstance(fw, dict) or not fw.get("dimensions"):
        return _empty_ability_profile("", end_ms, as_of_day=today_day, framework_status="pending")
    end_snap = _compute_snapshot(evidence_list, fw, end_ms, today_day)
    start_snap = (
        _compute_snapshot(evidence_list, fw, int(period_start_ms) - 1, today_day)
        if period_start_ms is not None
        else None
    )

    dim_deltas: dict[str, float | None] = {}
    if start_snap is not None:
        s_map = {d["id"]: d for d in start_snap["dimensions"]}
        for d in end_snap["dimensions"]:
            sd = s_map.get(d["id"])
            if d["score"] is not None and sd and sd["score"] is not None:
                dim_deltas[d["id"]] = round(d["score"] - sd["score"], 2)
            else:
                dim_deltas[d["id"]] = None

    return {
        "course_id": str(fw.get("course_id") or ""),
        "framework_version": int(fw.get("version") or 1),
        "framework_status": "ready",
        "end_snapshot": end_snap,
        "start_snapshot": start_snap,
        "delta": {"dimensions": dim_deltas},
        "abilities": end_snap["abilities"],
        "dimensions": end_snap["dimensions"],
        "valid_axes_count": end_snap["valid_axes_count"],
        "use_list_fallback": end_snap["use_list_fallback"],
    }


def build_profile_report(
    comp_state: dict[str, Any],
    course_id: str,
    *,
    start_day: str = "",
    end_day: str = "",
    chapter_id: str = "",
    as_of_day: str = "",
    session_id: str = "",
) -> dict[str, Any]:
    """生成单科能力画像或全科汇总卡片（仅使用已保存框架，绝不回退试点框架）。"""
    cid = str(course_id or "all").strip()
    sid = str(session_id or "").strip()
    frameworks = comp_state.get("frameworks") if isinstance(comp_state.get("frameworks"), dict) else {}
    ev_map = comp_state.get("evidence") if isinstance(comp_state.get("evidence"), dict) else {}
    all_ev = [v for v in ev_map.values() if isinstance(v, dict)
              and (not sid or str(v.get("session_id") or "") == sid)]

    p_start_ms = day_bounds_ms(start_day)[0] if start_day else None
    p_end_ms = day_bounds_ms(end_day)[1] if end_day else None
    as_of_ms = day_bounds_ms(as_of_day)[1] if as_of_day else p_end_ms
    eff_today = as_of_day or end_day or local_day_from_ms(_now_ms())

    if cid == "all":
        cids = sorted(k for k, v in frameworks.items() if isinstance(v, dict) and v.get("dimensions"))
        cards = []
        for sub_cid in cids:
            fw = frameworks.get(sub_cid)
            sub_ev = [e for e in all_ev if str(e.get("course_id") or "") == sub_cid]
            prof = compute_ability_profile(
                sub_ev,
                fw,
                as_of_ms=as_of_ms,
                period_start_ms=p_start_ms,
                period_end_ms=p_end_ms,
                today_day=eff_today,
            )
            measured_ab = sum(1 for a in prof["abilities"].values() if a["sample_size"] > 0)
            total_ab = len(prof["abilities"])
            confirmed_ab = sum(1 for a in prof["abilities"].values() if a["confirmed_level"])
            cards.append({
                "course_id": sub_cid,
                "framework_version": prof["framework_version"],
                "measured_abilities": measured_ab,
                "confirmed_abilities": confirmed_ab,
                "total_abilities": total_ab,
                "coverage_ratio": round(measured_ab / total_ab, 3) if total_ab else 0.0,
                "valid_axes_count": prof["valid_axes_count"],
                "use_list_fallback": prof["use_list_fallback"],
                "dimensions": prof["dimensions"],
            })
        return {"course_id": "all", "subjects": cards, "as_of_day": eff_today}

    fw = frameworks.get(cid)
    if not isinstance(fw, dict) or not fw.get("dimensions"):
        return _empty_ability_profile(cid, as_of_ms, chapter_id=chapter_id, as_of_day=eff_today, framework_status="pending")
    filtered_ev = [
        e for e in all_ev
        if str(e.get("course_id") or "") == cid
        and (not chapter_id or str(e.get("chapter_id") or "") == str(chapter_id))
    ]
    prof = compute_ability_profile(
        filtered_ev,
        fw,
        as_of_ms=as_of_ms,
        period_start_ms=p_start_ms,
        period_end_ms=p_end_ms,
        today_day=eff_today,
    )
    prof["chapter_id"] = str(chapter_id or "")
    prof["as_of_day"] = eff_today
    return prof


def migrate_legacy_lesson_records(
    comp_state: dict[str, Any],
    course_id: str,
    lesson_progress: dict[str, Any] | None,
) -> dict[str, Any]:
    """将无法精确映射的旧版课时记录只读归档到 legacy_archive；绝不凭完成率捏造能力等级或评估证据。"""
    cid = str(course_id or "").strip()
    if not cid:
        raise ValueError("course_id 不能为空")
    archive = comp_state.setdefault("legacy_archive", {})
    record = {
        "course_id": cid,
        "migrated_at": _now_ms(),
        "read_only": True,
        "note": "旧版课时进度只读归档，不折算为能力等级或评估证据",
        "data": copy.deepcopy(lesson_progress or {}),
    }
    archive[cid] = record
    return copy.deepcopy(record)
