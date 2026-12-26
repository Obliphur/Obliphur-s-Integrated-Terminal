"""按会话保存已执行的教学，报告时关联指定的独立检验，不回填历史数据。"""

from __future__ import annotations

from .competency_evidence import _is_independent_ev, question_converted_to_practice


def record_episode(session: dict, *, episode_id: str, strategy_id: str, chapter_id: str,
                   ability_ids: list[str], question_ids: list[str], completed_at: int,
                   selection_reason: str = "default", strategy_version: int = 1,
                   prior_mastery: str = "", persona_id: str = "", duration_ms: int = 0,
                   hint_count: int = 0, knowledge_type: str = "", stage: str = "",
                   allow_empty_questions: bool = False) -> bool:
    """由教学执行器确认完成后登记，调用者保存会话。重试沿用同一过程 ID。"""
    from .learning_analytics import TEACHING_STRATEGIES, normalize_strategy_id

    abilities = sorted({a.strip() for a in ability_ids if a.strip()})
    questions = sorted({q.strip() for q in question_ids if q.strip()})
    norm_strat = normalize_strategy_id(strategy_id)
    if (not session.get("id") or not session.get("course_id") or not episode_id.strip()
            or not chapter_id.strip() or not abilities or (not questions and not allow_empty_questions)
            or completed_at <= 0 or strategy_version < 1 or norm_strat not in TEACHING_STRATEGIES):
        return False
    episodes = session.setdefault("teaching_episodes", {})
    if episode_id in episodes:
        return False
    ep = {
        "episode_id": episode_id, "course_id": session["course_id"], "chapter_id": chapter_id,
        "strategy_id": norm_strat, "strategy_version": strategy_version,
        "ability_ids": abilities, "question_ids": questions, "completed_at": completed_at,
        "selection_reason": selection_reason, "prior_mastery": prior_mastery,
        "persona_id": persona_id, "duration_ms": max(0, duration_ms), "hint_count": max(0, hint_count),
    }
    if knowledge_type.strip():
        ep["knowledge_type"] = knowledge_type.strip()[:48]
    if stage.strip():
        ep["stage"] = stage.strip()[:32]
    episodes[episode_id] = ep
    session["updated_at"] = max(int(session.get("updated_at") or 0), completed_at)
    return True


def link_episode_question(session: dict, *, chapter_id: str, ability_ids: list[str],
                          question_id: str, now_ms: int, max_window_ms: int = 7 * 86_400_000) -> str:
    """将后续独立检验题关联至唯一无歧义的近期已完成教学过程；存在多个候选时不强行归因。"""
    qid = str(question_id or "").strip()
    ch = str(chapter_id or "").strip()
    ab_set = {str(a).strip() for a in (ability_ids or ()) if str(a).strip()}
    episodes = session.get("teaching_episodes")
    if not qid or not ch or not ab_set or not isinstance(episodes, dict):
        return ""
    if any(isinstance(ep, dict) and qid in (ep.get("question_ids") or ()) for ep in episodes.values()):
        return ""
    cid = str(session.get("course_id") or "")
    candidates = []
    for ep in episodes.values():
        if not isinstance(ep, dict):
            continue
        end = int(ep.get("completed_at") or 0)
        if not (0 < end <= now_ms and now_ms - end <= max_window_ms):
            continue
        if ep.get("course_id") != cid or ep.get("chapter_id") != ch:
            continue
        ep_abs = {str(a).strip() for a in (ep.get("ability_ids") or ()) if str(a).strip()}
        if ep_abs & ab_set:
            candidates.append(ep)
    if len(candidates) != 1:
        return ""
    target = candidates[0]
    qlist = sorted({*(str(x).strip() for x in (target.get("question_ids") or ()) if str(x).strip()), qid})
    target["question_ids"] = qlist
    session["updated_at"] = max(int(session.get("updated_at") or 0), now_ms)
    return str(target.get("episode_id") or "")


def strategy_samples(rows: list[dict], sessions: dict) -> list[dict]:
    """按题聚合已归因的小问。动态读取最新改判，保留旧版显式标注的统计口径。"""
    from .learning_analytics import TEACHING_STRATEGIES, normalize_strategy_id

    samples, groups = [], {}
    for row in rows:
        sid, qid = row.get("session_id"), row.get("question_id")
        session = sessions.get(sid) or {}
        episodes = session.get("teaching_episodes")
        candidates = [ep for ep in episodes.values() if isinstance(ep, dict)
                      and isinstance(ep.get("question_ids"), list) and qid in ep["question_ids"]
                      ] if isinstance(episodes, dict) else []
        if not candidates:
            if row.get("teaching_strategy"):
                samples.append(row)
            continue
        if (len(candidates) != 1 or not sid or not qid or row.get("voided")
                or not _is_independent_ev(row) or row.get("effective_mode") not in ("test", "review")
                or row.get("hint_count") or question_converted_to_practice(session, qid)):
            continue
        ep = candidates[0]
        end = ep.get("completed_at")
        ep_strat = normalize_strategy_id(ep.get("strategy_id"))
        if (not isinstance(end, int) or not 0 < end <= (row.get("submitted_at") or 0)
                or not ep.get("episode_id") or ep_strat not in TEACHING_STRATEGIES
                or not row.get("course_id") or session.get("course_id") != row["course_id"]
                or ep.get("course_id") != row["course_id"] or not row.get("chapter_id")
                or ep.get("chapter_id") != row["chapter_id"] or not isinstance(ep.get("ability_ids"), list)
                or row.get("ability_id") not in ep["ability_ids"]):
            continue
        parts = groups.setdefault((sid, qid), {})
        parts[row.get("part_index", 0)] = dict(row, episode_id=ep["episode_id"],
                                              teaching_strategy=ep_strat)
    for parts in groups.values():
        sample = next(iter(parts.values()))
        sample["strategy_score"] = sum(bool(p.get("passed")) for p in parts.values()) / len(parts)
        sample["outcome_ids"] = sorted(p["id"] for p in parts.values())
        samples.append(sample)
    return samples
