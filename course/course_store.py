# -*- coding: utf-8 -*-
"""通用长期课程引擎存储层：跨人设、跨聊天记录独立持久化课程进度、错题短板、课次与检验日报。"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
import json
import os
import re
import threading
import time
from typing import Any, Callable
import uuid
from datetime import datetime, timedelta, timezone

def _stage0_now_iso() -> str:
    """统一使用 UTC Z 秒级时间戳，避免桌面与 Android 跨时区比较偏差。"""
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _parse_stage0_time(raw: Any) -> datetime | None:
    """解析 UTC Z、带偏移 ISO 或旧版无时区本地时间字符串，返回 UTC datetime。"""
    text = str(raw or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.astimezone(timezone.utc)
        else:
            parsed = parsed.astimezone(timezone.utc)
        return parsed
    except (TypeError, ValueError, OverflowError):
        return None

from .english_grader import ENG_RUBRIC_DIMS, build_english_ephemeral_context
from .grading import classify_grade
from .literature_grader import LIT_RUBRIC_DIMS, build_literature_ephemeral_context
from .storage import atomic_write_json, read_json
from .trial_access import filter_track_state, stage_is_open, trial_only, unit_is_open
from .course_sync import (
    expression_ids,
    forget,
    learning_doc,
    merge_competency_evidence_map,
    merge_competency_framework,
    merge_competency_reports_map,
    merge_competency_sessions_map,
    merge_expressions,
    merge_learning,
    merge_lesson,
    norm_expr_phrase,
    recheck_reports_stale,
    stamp,
)
from .competency_evidence import (
    default_competency_state,
    normalize_competency_state,
    reclassify_evidence_as_practice as _reclassify_comp_evidence_as_practice,
    regrade_evidence as _regrade_comp_evidence,
    upsert_evidence as _upsert_comp_evidence,
)


STAGE0_UNIT_ORDER = ("0.1", "0.2", "0.3", "0.4")
ALL_UNIT_ORDER = tuple(f"{s}.{u}" for s in range(5) for u in range(1, 5))
GRADE_RANK = {"fail": 0, "pass": 1, "excellent": 2}
MAX_WEAK_ITEMS = 60
MAX_EXPRESSIONS = 80
MAX_DONE_ENGLISH_ITEMS = 400
MAX_SESSIONS = 400
MAX_REPORTS = 180
COURSE_LABELS = {
    "music": "音乐素养",
    "literature": "文学素养",
    "english": "英语素养",
}

_STORE_LOCK = threading.Lock()
_STORES: dict[str, "CourseStore"] = {}


def _today_str(day: str | None = None) -> str:
    if day:
        return str(day)
    return datetime.now().strftime("%Y-%m-%d")


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _stage0_first_independent(row: dict) -> bool:
    if "first_independent" in row:
        return bool(row["first_independent"])
    # 旧界面先提交才允许打开参考；同一秒内的复盘也不扣首次独立率。
    if not row.get("reference_opened"):
        return True
    submitted = _parse_stage0_time(row.get("submitted_at") or row.get("updated_at"))
    opened = _parse_stage0_time(row.get("reference_opened_at"))
    return submitted is not None and opened is not None and submitted <= opened


def _stage0_version_key(row: dict) -> tuple:
    # 与 Kotlin String.compareTo 一致，非 BMP 字符也按 UTF-16 码元排序。
    updated = str(row.get("updated_at") or "")
    answer = str(row.get("answer") or "").encode("utf-16-be", "surrogatepass")
    return _parse_stage0_time(updated) or datetime.min.replace(tzinfo=timezone.utc), updated, answer


def _stage0_history(current: dict, *sources: dict) -> list[dict]:
    """旧版会将整行递归写入历史；逐层取出所有修订，仅保留最近 12 个不同版本。"""
    pending = list(sources)
    revisions = {}
    while pending:
        row = pending.pop()
        if not isinstance(row, dict):
            continue
        if isinstance(row.get("history"), list):
            pending.extend(row["history"])
        updated, answer = str(row.get("updated_at") or ""), str(row.get("answer") or "")
        if not answer or (updated, answer) == (current.get("updated_at", ""), current.get("answer")):
            continue
        item = revisions.setdefault((updated, answer), {
            "answer": answer, "updated_at": updated, "reference_opened": False,
        })
        item["reference_opened"] |= bool(row.get("reference_opened"))
    return sorted(revisions.values(), key=_stage0_version_key)[-12:]


def _merge_stage0_trial(*rows: dict) -> dict:
    # 同秒同答案但题面版本不同也须稳定选取；复盘状态和历史不参与决胜。
    def order(row: dict) -> tuple:
        fields = ("content_version", "task_id", "unit_id", "task_kind", "material_family", "prompt")
        text = tuple(str(row.get(k) or "").encode("utf-16-be", "surrogatepass") for k in fields)
        lists = tuple(tuple(str(x).encode("utf-16-be", "surrogatepass") for x in row.get(k) or [])
                      for k in ("criteria", "skill_ids"))
        return _stage0_version_key(row), text, lists

    def earliest(key: str) -> str:
        return min((str(r[key]) for r in rows if r.get(key)), default="",
                   key=lambda s: (_parse_stage0_time(s) or datetime.max.replace(tzinfo=timezone.utc), s))

    winner = rows[0] if len(rows) == 1 else max(rows, key=order)
    merged = copy.deepcopy({k: v for k, v in winner.items() if k != "history"})
    merged["history"] = _stage0_history(winner, *rows)
    submitted = earliest("submitted_at")
    if submitted:
        merged["submitted_at"] = submitted
    # 首次事实跟随最早提交；同一时刻有明确的非独立记录时保守计分。
    merged["first_independent"] = all(_stage0_first_independent(r) for r in rows
                                      if not submitted or r.get("submitted_at") == submitted)
    merged["reference_opened"] = any(r.get("reference_opened") for r in rows)
    merged["reference_opened_at"] = earliest("reference_opened_at")
    if merged["reference_opened"]:
        merged["feedback_state"] = "reference_opened"
    return merged


def _passed_exam_stages(track: dict) -> set[int]:
    # 仅旧档缺少阶段列表时，总通过标志才特指第 0 阶段。
    if "exams_passed" not in track and track.get("exam_passed"):
        return {0}
    return {int(x) for x in (track.get("exams_passed") or []) if str(x).isdigit()}


def _default_track_state() -> dict:
    return {
        "unlocked_units": ["0.1"],
        "unit_best_scores": {},
        "last_practiced_at": "",
        "exam_passed": False,
        "exams_passed": [],
        "skill_mastery": {},
    }


def _default_music_course() -> dict:
    return {
        "stage": 0,
        "tracks": {
            "theory": _default_track_state(),
            "performance": _default_track_state(),
        },
        "weak_items": [],
        "sessions": [],
        "reports": [],
    }


def _default_literature_course() -> dict:
    return {
        "stage": 0,
        "preferred_genre": "free",
        "bookshelf": [],
        "active_book_id": "",
        "tracks": {
            "reading": _default_track_state(),
        },
        "weak_items": [],
        "sessions": [],
        "reports": [],
        "recommendations": [],
        "recommendations_source": "",
    }


def _default_english_course() -> dict:
    return {
        "stage": 0,
        "placement": {
            "done": False,
            "stage": 0,
            "score": 0.0,
            "date": "",
            "stage_scores": {},
        },
        "tracks": {
            "drill": _default_track_state(),
            "writing": _default_track_state(),
        },
        "expression_bank": [],
        "done_items": {"drill": [], "writing": []},
        "weak_items": [],
        "sessions": [],
        "reports": [],
    }


def _default_track_course(tracks: tuple[str, ...]) -> dict:
    return {
        "stage": 0,
        "tracks": {t: _default_track_state() for t in (tracks or ("default",))},
        "weak_items": [],
        "sessions": [],
        "reports": [],
    }


@dataclass(frozen=True)
class CourseSessionSpec:
    """学科课次记录与日报汇总策略契约，新增学科只需注册 Spec 无需改动 record_session 分支。"""

    course_id: str
    valid_tracks: tuple[str, ...] = ()
    default_track: str = ""
    strict_track: bool = True
    meta_sanitizer: Callable[[dict, float], dict] | None = None
    after_record: Callable[[dict, dict, str], None] | None = None
    rubric_dims: tuple[str, ...] = ()
    track_labels: dict[str, str] = field(default_factory=dict)
    summary_formatter: Callable[[dict], str] | None = None
    ephemeral_context_builder: Callable[[dict], str] | None = None


def _sanitize_literature_meta(meta: dict, score_val: float) -> dict:
    return {
        "book_id": str(meta.get("book_id") or ""),
        "book_title": str(meta.get("book_title") or "")[:80],
        "book_author": str(meta.get("book_author") or "")[:60],
        "genre": str(meta.get("genre") or "free"),
        "chapter": str(meta.get("chapter") or "")[:80],
        "excerpt": str(meta.get("excerpt") or "")[:6000],
        "quotes": [str(q)[:400] for q in (meta.get("quotes") or [])[:5] if str(q).strip()],
        "review": str(meta.get("review") or "")[:2000],
        "evaluator": str(meta.get("evaluator") or "local"),
        "feedback": str(meta.get("feedback") or "")[:1000],
        "revision_count": max(0, int(meta.get("revision_count") or 0)),
        "initial_score": float(meta["initial_score"]) if meta.get("initial_score") is not None else score_val,
        "score_delta": round(float(meta.get("score_delta") or 0.0), 1),
    }


def _after_literature_record(cobj: dict, session: dict, now_iso: str) -> None:
    meta = session.get("meta")
    if not isinstance(meta, dict) or not meta.get("book_id"):
        return
    for b in cobj.get("bookshelf") or []:
        if b.get("id") == meta.get("book_id"):
            b["sessions_count"] = int(b.get("sessions_count") or 0) + 1
            if meta.get("chapter"):
                b["current_chapter"] = str(meta.get("chapter") or "")[:80]
            b["updated_at"] = now_iso
            break


def _format_literature_summary(session: dict) -> str:
    meta = session.get("meta") or {}
    bname = f"《{meta['book_title']}》" if meta.get("book_title") else "自选书目"
    g_label = {"fail": "未达标", "pass": "合格", "excellent": "优秀"}.get(
        session.get("grade"), session.get("grade")
    )
    return f"{bname}({session.get('unit')}): {session.get('score')}分[{g_label}]"


def _sanitize_english_meta(meta: dict, score_val: float) -> dict:
    notes_raw = meta.get("chinglish_notes") or []
    clean_notes = [
        {
            "before": str(n.get("before") or "")[:200],
            "after": str(n.get("after") or "")[:200],
            "reason": str(n.get("reason") or "")[:180],
        }
        for n in notes_raw[:5]
        if isinstance(n, dict)
    ]
    return {
        "task_id": str(meta.get("task_id") or "")[:40],
        "task_title": str(meta.get("task_title") or "")[:100],
        "source_excerpt": str(meta.get("source_excerpt") or "")[:1500],
        "prompt_en": str(meta.get("prompt_en") or "")[:500],
        "draft": str(meta.get("draft") or "")[:4000],
        "chinglish_notes": clean_notes,
        "evaluator": str(meta.get("evaluator") or "local"),
        "feedback": str(meta.get("feedback") or "")[:1000],
        "revision_count": max(0, int(meta.get("revision_count") or 0)),
        "initial_score": float(meta["initial_score"]) if meta.get("initial_score") is not None else score_val,
        "score_delta": round(float(meta.get("score_delta") or 0.0), 1),
    }


def _sanitize_generic_meta(meta: dict, score_val: float) -> dict:
    out: dict[str, Any] = {}
    for k, v in list(meta.items())[:30]:
        key = str(k or "").strip()[:60]
        if not key:
            continue
        out[key] = copy.deepcopy(v)
    return out


_COURSE_SESSION_SPECS: dict[str, CourseSessionSpec] = {}


def register_course_session_spec(spec: CourseSessionSpec, *, overwrite: bool = False) -> CourseSessionSpec:
    """注册学科的课次与日报策略；已存在且 overwrite=False 时抛出异常。"""
    cid = str(spec.course_id or "").strip()
    if not cid:
        raise ValueError("course_id 不能为空")
    if cid in _COURSE_SESSION_SPECS and not overwrite:
        raise ValueError(f"课程课次策略已存在：{cid}")
    _COURSE_SESSION_SPECS[cid] = spec
    return spec


def get_course_session_spec(course_id: str) -> CourseSessionSpec | None:
    return _COURSE_SESSION_SPECS.get(str(course_id or "").strip())


register_course_session_spec(
    CourseSessionSpec(
        course_id="music",
        valid_tracks=("theory", "performance"),
        default_track="theory",
        strict_track=True,
        track_labels={"theory": "乐理与练耳", "performance": "演奏与视奏"},
    ),
    overwrite=True,
)
register_course_session_spec(
    CourseSessionSpec(
        course_id="literature",
        valid_tracks=("reading",),
        default_track="reading",
        strict_track=False,
        meta_sanitizer=_sanitize_literature_meta,
        after_record=_after_literature_record,
        rubric_dims=LIT_RUBRIC_DIMS,
        track_labels={"reading": "文学细读"},
        summary_formatter=_format_literature_summary,
        ephemeral_context_builder=build_literature_ephemeral_context,
    ),
    overwrite=True,
)
register_course_session_spec(
    CourseSessionSpec(
        course_id="english",
        valid_tracks=("drill", "writing"),
        default_track="drill",
        strict_track=True,
        meta_sanitizer=_sanitize_english_meta,
        rubric_dims=ENG_RUBRIC_DIMS,
        track_labels={"drill": "语感与听写", "writing": "真实语境写作"},
        ephemeral_context_builder=build_english_ephemeral_context,
    ),
    overwrite=True,
)


def _resolve_track(cid: str, track: str, spec: CourseSessionSpec | None) -> str:
    """统一校验并归一化课程轨道名称。"""
    raw_track = str(track or "").strip()
    if spec is not None:
        if spec.strict_track:
            if spec.valid_tracks and raw_track not in spec.valid_tracks:
                if cid == "english":
                    raise ValueError(f"Unknown English track: {track}")
                raise ValueError(f"Unknown track: {track}")
            return raw_track or spec.default_track
        if spec.valid_tracks and raw_track not in spec.valid_tracks:
            return spec.default_track or spec.valid_tracks[0]
        return raw_track or spec.default_track or (spec.valid_tracks[0] if spec.valid_tracks else "default")

    try:
        from .course_registry import get_course_registry

        desc = get_course_registry().get(cid)
        if desc and desc.supports_tracks:
            if raw_track in desc.supports_tracks:
                return raw_track
            raise ValueError(f"Unknown track: {track}")
    except ValueError:
        raise
    except Exception:
        pass
    return raw_track or "default"


def _default_state() -> dict:
    return {
        "version": 1,
        "active_course": "music",
        "adaptive_teaching": True,
        "adaptive_teaching_updated_at": 0,
        "stage0_trials": {},
        "unit_practice_logs": {},
        "courses": {
            "music": _default_music_course(),
            "literature": _default_literature_course(),
            "english": _default_english_course(),
        },
        "competency": default_competency_state(),
    }


def _norm_course(course: str | None) -> str:
    cid = str(course or "music").strip()
    if cid in ("music", "literature", "english", "oep"):
        return cid
    try:
        from .course_registry import get_course_registry
        if get_course_registry().has(cid):
            return cid
    except Exception:
        pass
    return "music"


def _norm_book_title(title: str) -> str:
    return re.sub(r"[\s《》<>\"'·•\-_:：,，.。!！?？]", "", str(title or "")).lower()


def _next_unit(unit_id: str) -> str | None:
    if "." not in str(unit_id):
        return None
    stage_str, sub_str = str(unit_id).split(".", 1)
    if not (stage_str.isdigit() and sub_str.isdigit()):
        return None
    sub = int(sub_str)
    if 1 <= sub < 4:
        nxt = f"{stage_str}.{sub + 1}"
        return nxt if nxt in ALL_UNIT_ORDER else None
    return None


class CourseStore:
    """持久化课程进度、练习记录、短板库与检验报告（原子写入 JSON）。"""

    def __init__(self, data_dir: str):
        self.data_dir = str(data_dir)
        self.course_dir = os.path.join(self.data_dir, "course")
        self.path = os.path.join(self.course_dir, "course_state.json")
        self._lock = threading.RLock()
        self._state = self._load()

    def _load(self) -> dict:
        raw = read_json(self.path)
        if not isinstance(raw, dict):
            return _default_state()
        return self._normalize(raw)

    @staticmethod
    def _normalize_track(t: dict | None) -> dict:
        dt = _default_track_state()
        if not isinstance(t, dict):
            return dt
        unlocked = [str(u) for u in (t.get("unlocked_units") or ["0.1"]) if u]
        if "0.1" not in unlocked:
            unlocked.insert(0, "0.1")
        dt["unlocked_units"] = list(dict.fromkeys(unlocked))
        if isinstance(t.get("unit_best_scores"), dict):
            dt["unit_best_scores"] = copy.deepcopy(t["unit_best_scores"])
        dt["last_practiced_at"] = str(t.get("last_practiced_at") or "")
        dt["exam_passed"] = bool(t.get("exam_passed", False))
        dt["exams_passed"] = sorted(_passed_exam_stages(t))
        if isinstance(t.get("skill_mastery"), dict):
            dt["skill_mastery"] = copy.deepcopy(t["skill_mastery"])
        return dt

    @staticmethod
    def _normalize(raw: dict) -> dict:
        state = _default_state()
        raw_en = raw.get("enabled_courses")
        if isinstance(raw_en, list) and raw_en:
            cleaned = [str(x).strip() for x in raw_en if str(x or "").strip()]
            if cleaned:
                state["enabled_courses"] = list(dict.fromkeys(cleaned))
        if isinstance(raw.get("learning_removed"), list):
            state["learning_removed"] = sorted({k for k in raw["learning_removed"] if isinstance(k, str) and 0 < len(k) <= 80})
        if "adaptive_teaching" in raw:
            state["adaptive_teaching"] = bool(raw.get("adaptive_teaching"))
        try:
            state["adaptive_teaching_updated_at"] = max(0, int(raw.get("adaptive_teaching_updated_at") or 0))
        except (TypeError, ValueError):
            state["adaptive_teaching_updated_at"] = 0
        if isinstance(raw.get("triggers"), list):
            state["triggers"] = copy.deepcopy(raw["triggers"][:120])
        state["competency"] = normalize_competency_state(raw.get("competency"))
        if isinstance(raw.get("stage0_trials"), dict):
            state["stage0_trials"] = {
                cid: {tid: _merge_stage0_trial(row) for tid, row in tasks.items() if isinstance(row, dict)}
                for cid, tasks in raw["stage0_trials"].items() if isinstance(tasks, dict)
            }
        if isinstance(raw.get("unit_practice_logs"), dict):
            state["unit_practice_logs"] = copy.deepcopy(raw["unit_practice_logs"])
        ac = _norm_course(raw.get("active_course"))
        en_list = state.get("enabled_courses")
        if isinstance(en_list, list) and en_list and ac not in en_list:
            ac = en_list[0]
        state["active_course"] = ac
        courses = raw.get("courses")
        if isinstance(courses, dict):
            for cid, cdata in courses.items():
                if not isinstance(cdata, dict):
                    continue
                if cid == "music":
                    mc = _default_music_course()
                    mc["stage"] = max(0, min(4, int(cdata.get("stage") or 0)))
                    tracks = cdata.get("tracks")
                    if isinstance(tracks, dict):
                        for tname in ("theory", "performance"):
                            mc["tracks"][tname] = CourseStore._normalize_track(tracks.get(tname))
                    if isinstance(cdata.get("weak_items"), list):
                        mc["weak_items"] = copy.deepcopy(cdata["weak_items"][-MAX_WEAK_ITEMS:])
                    if isinstance(cdata.get("sessions"), list):
                        mc["sessions"] = copy.deepcopy(cdata["sessions"][-MAX_SESSIONS:])
                    if isinstance(cdata.get("reports"), list):
                        mc["reports"] = copy.deepcopy(cdata["reports"][-MAX_REPORTS:])
                    state["courses"]["music"] = mc
                elif cid == "literature":
                    lc = _default_literature_course()
                    lc["stage"] = max(0, min(4, int(cdata.get("stage") or 0)))
                    lc["preferred_genre"] = str(cdata.get("preferred_genre") or "free")
                    if isinstance(cdata.get("bookshelf"), list):
                        lc["bookshelf"] = copy.deepcopy(cdata["bookshelf"][:80])
                    lc["active_book_id"] = str(cdata.get("active_book_id") or "")
                    tracks = cdata.get("tracks")
                    if isinstance(tracks, dict):
                        lc["tracks"]["reading"] = CourseStore._normalize_track(tracks.get("reading"))
                    if isinstance(cdata.get("weak_items"), list):
                        lc["weak_items"] = copy.deepcopy(cdata["weak_items"][-MAX_WEAK_ITEMS:])
                    if isinstance(cdata.get("sessions"), list):
                        lc["sessions"] = copy.deepcopy(cdata["sessions"][-MAX_SESSIONS:])
                    if isinstance(cdata.get("reports"), list):
                        lc["reports"] = copy.deepcopy(cdata["reports"][-MAX_REPORTS:])
                    if isinstance(cdata.get("recommendations"), list):
                        lc["recommendations"] = copy.deepcopy(cdata["recommendations"][:8])
                    lc["recommendations_source"] = str(cdata.get("recommendations_source") or "")
                    state["courses"]["literature"] = lc
                elif cid == "english":
                    ec = _default_english_course()
                    ec["stage"] = max(0, min(4, int(cdata.get("stage") or 0)))
                    pl = cdata.get("placement")
                    if isinstance(pl, dict):
                        ec["placement"] = {
                            "done": bool(pl.get("done", False)),
                            "stage": max(0, min(4, int(pl.get("stage") or 0))),
                            "score": float(pl.get("score") or 0.0),
                            "date": str(pl.get("date") or ""),
                            "stage_scores": copy.deepcopy(pl.get("stage_scores") or {}),
                        }
                    tracks = cdata.get("tracks")
                    if isinstance(tracks, dict):
                        for tname in ("drill", "writing"):
                            ec["tracks"][tname] = CourseStore._normalize_track(tracks.get(tname))
                    if isinstance(cdata.get("expression_bank"), list):
                        removed = set(state.get("learning_removed", []))
                        ec["expression_bank"] = merge_expressions(cdata["expression_bank"], removed, MAX_EXPRESSIONS)
                        if removed:
                            state["learning_removed"] = sorted(removed)
                    di = cdata.get("done_items")
                    if isinstance(di, dict):
                        for tname in ("drill", "writing"):
                            raw_list = di.get(tname)
                            if isinstance(raw_list, list):
                                cleaned: list[str] = []
                                seen_d: set[str] = set()
                                for x in raw_list:
                                    sx = str(x or "").strip()
                                    if sx and sx not in seen_d:
                                        seen_d.add(sx)
                                        cleaned.append(sx)
                                ec["done_items"][tname] = cleaned[-MAX_DONE_ENGLISH_ITEMS:]
                    if isinstance(cdata.get("weak_items"), list):
                        ec["weak_items"] = copy.deepcopy(cdata["weak_items"][-MAX_WEAK_ITEMS:])
                    if isinstance(cdata.get("sessions"), list):
                        ec["sessions"] = copy.deepcopy(cdata["sessions"][-MAX_SESSIONS:])
                    if isinstance(cdata.get("reports"), list):
                        ec["reports"] = copy.deepcopy(cdata["reports"][-MAX_REPORTS:])
                    state["courses"]["english"] = ec
                else:
                    state["courses"][cid] = copy.deepcopy(cdata)
                    progress = state["courses"][cid].get("lesson_progress")
                    if isinstance(progress, dict):
                        from .lesson_mastery import compact_evidence
                        for module in progress.values():
                            lessons = module.get("lessons") if isinstance(module, dict) else None
                            if isinstance(lessons, dict):
                                for row in lessons.values():
                                    if isinstance(row, dict):
                                        compact_evidence(row.get("mastery"))
        return state

    def _save(self):
        atomic_write_json(self.path, self._state)

    def ensure_subject_state(
        self,
        course_id: str,
        default_factory,
        *,
        normalizer=None,
        legacy_filename: str = "",
    ) -> dict:
        """获取或初始化扩展学科状态；若存在旧版独立 JSON 文件则自动迁移至 course_state.json。"""
        cid = str(course_id or "").strip()
        if not cid:
            raise ValueError("course_id 不能为空")
        with self._lock:
            courses = self._state.setdefault("courses", {})
            existing = courses.get(cid)
            if isinstance(existing, dict):
                norm = normalizer(existing) if normalizer is not None else existing
                if isinstance(norm, dict) and norm is not existing:
                    if cid in self._SYNC_GAOKAO_IDS and (resume := self._normalize_resume(existing.get("resume"))):
                        norm["resume"] = resume
                    existing.clear()
                    existing.update(norm)
                return existing

            migrated_raw = None
            if legacy_filename:
                legacy_path = os.path.join(self.course_dir, legacy_filename)
                migrated_raw = read_json(legacy_path)

            raw_init = migrated_raw if isinstance(migrated_raw, dict) else default_factory()
            norm = normalizer(raw_init) if normalizer is not None else copy.deepcopy(raw_init)
            if not isinstance(norm, dict):
                norm = default_factory()
            courses[cid] = norm
            if isinstance(migrated_raw, dict):
                self._save()
            return courses[cid]

    def save_subject_state(self, course_id: str, state: dict) -> None:
        """持久化扩展学科状态到统一的 course_state.json。"""
        cid = str(course_id or "").strip()
        if not cid:
            return
        with self._lock:
            courses = self._state.setdefault("courses", {})
            if courses.get(cid) is not state:
                courses[cid] = state
            self._save()

    def _music(self) -> dict:
        return self._state["courses"]["music"]

    def _lit(self) -> dict:
        return self._state["courses"]["literature"]

    def _eng(self) -> dict:
        return self._state["courses"]["english"]

    def _course(self, course: str = "music") -> dict:
        cid = _norm_course(course)
        courses = self._state.setdefault("courses", {})
        if cid in courses and isinstance(courses[cid], dict):
            return courses[cid]
        spec = get_course_session_spec(cid)
        tracks: tuple[str, ...] = spec.valid_tracks if spec and spec.valid_tracks else ()
        if not tracks:
            try:
                from .course_registry import get_course_registry

                desc = get_course_registry().get(cid)
                if desc and desc.supports_tracks:
                    tracks = tuple(desc.supports_tracks)
            except Exception:
                pass
        if tracks or spec is not None:
            courses[cid] = _default_track_course(tracks)
            return courses[cid]
        return self._music()

    def set_active_course(self, course_id: str) -> str:
        cid = _norm_course(course_id)
        with self._lock:
            self._state["active_course"] = cid
            self._save()
        return cid

    # ---- 英语摸底定级与表达库 ----

    def apply_english_placement(
        self,
        recommended_stage: int,
        score: float,
        stage_scores: dict | None = None,
        day: str | None = None,
    ) -> dict:
        if trial_only():
            raise ValueError("英语试用期仅开放 Stage 0 试学，不接受摸底定级。")
        st = max(0, min(4, int(recommended_stage)))
        date_str = _today_str(day)
        with self._lock:
            ec = self._eng()
            ec["stage"] = st
            ec["placement"] = {
                "done": True,
                "stage": st,
                "score": round(float(score), 1),
                "date": date_str,
                "stage_scores": copy.deepcopy(stage_scores or {}),
            }
            for tname in ("drill", "writing"):
                tstate = ec["tracks"][tname]
                unlocked = list(tstate.get("unlocked_units") or ["0.1"])
                for s in range(st):
                    for u in range(1, 5):
                        uid = f"{s}.{u}"
                        if uid not in unlocked:
                            unlocked.append(uid)
                target_start = f"{st}.1"
                if target_start not in unlocked:
                    unlocked.append(target_start)
                tstate["unlocked_units"] = unlocked
                passed = list(tstate.get("exams_passed") or [])
                for s in range(st):
                    if s not in passed:
                        passed.append(s)
                tstate["exams_passed"] = sorted(set(passed))
                if st > 0:
                    tstate["exam_passed"] = True
            self._save()
            return copy.deepcopy(ec["placement"])

    def add_expression(
        self,
        phrase: str,
        note: str = "",
        before: str = "",
        after: str = "",
        unit: str = "",
    ) -> dict:
        clean_phrase = str(phrase or "").strip()[:160]
        if not clean_phrase:
            raise ValueError("表达内容不能为空")
        norm = norm_expr_phrase(clean_phrase)
        fields = {"note": (note, 240), "before": (before, 200), "after": (after, 200), "unit": (unit, 20)}
        now_iso = _now_iso()
        with self._lock:
            ec = self._eng()
            for item in ec["expression_bank"]:
                if norm_expr_phrase(item.get("phrase", "")) == norm:
                    stamp(item)
                    for key, (value, size) in fields.items():
                        if value:
                            item[key] = str(value).strip()[:size]
                            item[key + "_rev"] = item["sync_rev"]
                    item["updated_at"] = now_iso
                    self._save()
                    return copy.deepcopy(item)
            entry = {
                "id": f"ex_{uuid.uuid4().hex[:8]}",
                "phrase": clean_phrase,
                **{key: str(value or "").strip()[:size] for key, (value, size) in fields.items()},
                "srs_level": 0,
                "review_count": 0,
                "next_review_day": _today_str(),
                "added_at": now_iso,
                "updated_at": now_iso,
            }
            stamp(entry)
            entry["review_rev"] = entry["sync_rev"]
            for key in fields:
                if entry[key]:
                    entry[key + "_rev"] = entry["sync_rev"]
            ec["expression_bank"].insert(0, entry)
            ec["expression_bank"] = ec["expression_bank"][:MAX_EXPRESSIONS]
            self._save()
            return copy.deepcopy(entry)

    def due_expressions(self, *, day: str | None = None, limit: int = 3) -> list[dict]:
        """按间隔复习（SRS）挑选今天到期需要回流复现的地道表达。"""
        today = _today_str(day)
        with self._lock:
            ec = self._eng()
            due = []
            for item in ec.get("expression_bank") or []:
                nxt = str(item.get("next_review_day") or "")
                if not nxt or nxt <= today:
                    due.append(copy.deepcopy(item))
            due.sort(key=lambda x: (int(x.get("srs_level") or 0), str(x.get("next_review_day") or "")))
            return due[:max(1, int(limit))]

    def mark_expression_reviewed(self, expr_ids: list[str], *, hit: bool = True, day: str | None = None) -> int:
        """更新表达库条目的 SRS 复习间隔（1 → 3 → 7 → 14 → 30 天）。"""
        from datetime import timedelta
        intervals = (1, 3, 7, 14, 30)
        today_dt = datetime.strptime(_today_str(day), "%Y-%m-%d")
        id_set = {str(i) for i in (expr_ids or []) if i}
        if not id_set:
            return 0
        updated = 0
        with self._lock:
            ec = self._eng()
            for item in ec.get("expression_bank") or []:
                if expression_ids(item) & id_set:
                    rc = int(item.get("review_count") or 0)
                    lvl = int(item.get("srs_level") or 0)
                    if hit:
                        # 首次命中先走 intervals[0]=1 天，后续依次推进 3 → 7 → 14 → 30 天
                        sched_idx = 0 if rc == 0 else min(len(intervals) - 1, lvl)
                        item["srs_level"] = min(len(intervals) - 1, sched_idx + 1)
                        days = intervals[sched_idx]
                    else:
                        item["srs_level"] = 0
                        days = intervals[0]
                    item["review_count"] = rc + 1
                    item["next_review_day"] = (today_dt + timedelta(days=days)).strftime("%Y-%m-%d")
                    stamp(item)
                    item["review_rev"] = item["sync_rev"]
                    item["updated_at"] = _now_iso()
                    updated += 1
            if updated:
                self._save()
        return updated

    # ---- 跨学科思维触发点（Trigger）档案 ----

    def list_triggers(self, course: str | None = None, limit: int = 40) -> list[dict]:
        with self._lock:
            items = list(self._state.get("triggers") or [])
            if course:
                items = [t for t in items if t.get("course") == course]
            return copy.deepcopy(items[:limit])

    def add_trigger(self, *, course: str, cue: str, strategy: str, unit: str = "", source: str = "learner") -> dict:
        c_cue = str(cue or "").strip()[:240]
        c_strat = str(strategy or "").strip()[:360]
        if not c_cue or not c_strat:
            raise ValueError("触发线索与应对策略均不能为空")
        entry = {
            "id": f"trg_{uuid.uuid4().hex[:8]}",
            "course": _norm_course(course),
            "unit": str(unit or "").strip()[:24],
            "cue": c_cue,
            "strategy": c_strat,
            "source": str(source or "learner")[:24],
            "created_at": _now_iso(),
        }
        with self._lock:
            lst = self._state.setdefault("triggers", [])
            stamp(entry)
            lst.insert(0, entry)
            self._state["triggers"] = lst[:120]
            self._save()
            return copy.deepcopy(entry)

    def adaptive_teaching_enabled(self) -> bool:
        with self._lock:
            return bool(self._state.get("adaptive_teaching", True))

    def set_adaptive_teaching(self, enabled: bool) -> bool:
        with self._lock:
            val = bool(enabled)
            self._state["adaptive_teaching"] = val
            self._state["adaptive_teaching_updated_at"] = int(time.time() * 1000)
            self._save()
            return val

    def enabled_courses(self) -> list[str]:
        with self._lock:
            raw = self._state.get("enabled_courses")
            if isinstance(raw, list) and raw:
                return [str(x) for x in raw if x]
            return ["music", "literature", "english"]

    def set_course_enabled(self, course_id: str, enabled: bool) -> list[str]:
        cid = str(course_id or "").strip()
        if not cid:
            return self.enabled_courses()
        with self._lock:
            cur = self.enabled_courses()
            if enabled:
                if cid not in cur:
                    cur.append(cid)
            else:
                if len(cur) <= 1 and cid in cur:
                    raise ValueError("至少需要保留一门已启用的课程。")
                cur = [x for x in cur if x != cid]
            self._state["enabled_courses"] = cur
            if self._state.get("active_course") not in cur and cur:
                self._state["active_course"] = cur[0]
            self._save()
            return list(cur)

    def remove_trigger(self, trigger_id: str) -> bool:
        tid = str(trigger_id or "")
        with self._lock:
            lst = list(self._state.get("triggers") or [])
            nxt = [t for t in lst if t.get("id") != tid]
            if len(nxt) == len(lst):
                return False
            forget(self._state, tid)
            self._state["triggers"] = nxt
            self._save()
            return True

    def get_english_done_ids(self, track: str) -> list[str]:
        """返回英语已做题目 ID 列表（writing 同时合并历史 sessions 中的 meta.task_id 以兼容旧记录）。"""
        tname = "writing" if track == "writing" else "drill"
        with self._lock:
            ec = self._eng()
            di = ec.setdefault("done_items", {"drill": [], "writing": []})
            base = list(di.get(tname) or [])
            seen: set[str] = set()
            out: list[str] = []
            for x in base:
                sx = str(x or "").strip()
                if sx and sx not in seen:
                    seen.add(sx)
                    out.append(sx)
            if tname == "writing":
                for s in ec.get("sessions") or []:
                    if s.get("track") != "writing":
                        continue
                    tid = str(((s.get("meta") or {}) if isinstance(s.get("meta"), dict) else {}).get("task_id") or "").strip()
                    if tid and tid not in seen:
                        seen.add(tid)
                        out.append(tid)
            return out

    def mark_english_items_done(
        self,
        track: str,
        item_ids: list[str] | tuple[str, ...] | set[str],
    ) -> list[str]:
        """记录英语已做题目 ID，去重并保留最近 MAX_DONE_ENGLISH_ITEMS 条。"""
        tname = "writing" if track == "writing" else "drill"
        with self._lock:
            ec = self._eng()
            di = ec.setdefault("done_items", {"drill": [], "writing": []})
            cur = [str(x).strip() for x in (di.get(tname) or []) if str(x or "").strip()]
            seen = set(cur)
            changed = False
            for raw in item_ids or ():
                sx = str(raw or "").strip()
                if sx and sx not in seen:
                    seen.add(sx)
                    cur.append(sx)
                    changed = True
            if len(cur) > MAX_DONE_ENGLISH_ITEMS:
                cur = cur[-MAX_DONE_ENGLISH_ITEMS:]
                changed = True
            di[tname] = cur
            if changed:
                self._save()
            return list(cur)

    def remove_expression(self, expr_id: str) -> bool:
        eid = str(expr_id or "")
        with self._lock:
            ec = self._eng()
            for item in ec["expression_bank"]:
                ids = expression_ids(item)
                if eid in ids:
                    ec["expression_bank"].remove(item)
                    self._state["learning_removed"] = sorted(set(self._state.get("learning_removed", [])) | ids)
                    self._save()
                    return True
            return False

    # ---- 文学书架与书目推荐持久化 ----

    def add_book(
        self,
        title: str,
        author: str = "",
        genre: str = "free",
        current_chapter: str = "",
        notes: str = "",
        coread_book_id: int | None = None,
        select: bool = True,
    ) -> dict:
        clean_title = re.sub(r"^[《<]+|[》>]+$", "", str(title or "").strip())[:80]
        if not clean_title:
            raise ValueError("书名不能为空")
        norm = _norm_book_title(clean_title)
        now_iso = _now_iso()
        with self._lock:
            lc = self._lit()
            for b in lc["bookshelf"]:
                if _norm_book_title(b.get("title", "")) == norm:
                    if author:
                        b["author"] = str(author).strip()[:60]
                    if genre:
                        b["genre"] = str(genre).strip()
                    if current_chapter:
                        b["current_chapter"] = str(current_chapter).strip()[:80]
                    if notes:
                        b["notes"] = str(notes).strip()[:300]
                    if coread_book_id is not None:
                        b["coread_book_id"] = int(coread_book_id)
                    b["updated_at"] = now_iso
                    if select or not lc.get("active_book_id"):
                        lc["active_book_id"] = b["id"]
                    self._save()
                    return copy.deepcopy(b)
            entry = {
                "id": f"bk_{uuid.uuid4().hex[:8]}",
                "title": clean_title,
                "author": str(author or "").strip()[:60],
                "genre": str(genre or "free").strip(),
                "current_chapter": str(current_chapter or "").strip()[:80],
                "notes": str(notes or "").strip()[:300],
                "coread_book_id": int(coread_book_id) if coread_book_id is not None else None,
                "sessions_count": 0,
                "added_at": now_iso,
                "updated_at": now_iso,
            }
            lc["bookshelf"].insert(0, entry)
            lc["bookshelf"] = lc["bookshelf"][:80]
            if select or not lc.get("active_book_id"):
                lc["active_book_id"] = entry["id"]
            self._save()
            return copy.deepcopy(entry)

    def select_book(self, book_id: str) -> bool:
        bid = str(book_id or "")
        with self._lock:
            lc = self._lit()
            if any(b.get("id") == bid for b in lc["bookshelf"]):
                lc["active_book_id"] = bid
                self._save()
                return True
        return False

    def update_book(self, book_id: str, **fields) -> dict | None:
        bid = str(book_id or "")
        with self._lock:
            lc = self._lit()
            for b in lc["bookshelf"]:
                if b.get("id") == bid:
                    for k in ("title", "author", "genre", "current_chapter", "notes"):
                        if k in fields and fields[k] is not None:
                            b[k] = str(fields[k]).strip()[:300]
                    b["updated_at"] = _now_iso()
                    self._save()
                    return copy.deepcopy(b)
        return None

    def remove_book(self, book_id: str) -> bool:
        bid = str(book_id or "")
        with self._lock:
            lc = self._lit()
            before = len(lc["bookshelf"])
            lc["bookshelf"] = [b for b in lc["bookshelf"] if b.get("id") != bid]
            if len(lc["bookshelf"]) == before:
                return False
            if lc.get("active_book_id") == bid:
                lc["active_book_id"] = lc["bookshelf"][0]["id"] if lc["bookshelf"] else ""
            self._save()
            return True

    def set_preferred_genre(self, genre: str) -> str:
        g = str(genre or "free").strip() or "free"
        with self._lock:
            self._lit()["preferred_genre"] = g
            self._save()
        return g

    def save_recommendations(self, items: list[dict], source: str = "local") -> list[dict]:
        with self._lock:
            lc = self._lit()
            lc["recommendations"] = copy.deepcopy(list(items or [])[:8])
            lc["recommendations_source"] = str(source or "local")
            self._save()
            return copy.deepcopy(lc["recommendations"])

    def stage0_trial_snapshot(self, course: str) -> dict:
        """返回某科 Stage 0 试学提交记录；每个任务保留当前稿与修订历史。"""
        cid = _norm_course(course)
        with self._lock:
            rows = (self._state.get("stage0_trials") or {}).get(cid) or {}
            return copy.deepcopy(rows if isinstance(rows, dict) else {})

    def stage0_trial_task_state(self, course: str, task_id: str) -> dict:
        cid = _norm_course(course)
        with self._lock:
            row = ((self._state.get("stage0_trials") or {}).get(cid) or {}).get(str(task_id or ""))
            return copy.deepcopy(row) if isinstance(row, dict) else {}

    def stage0_trial_exam_ready(self, course: str) -> bool:
        """Stage 0 综合检验须先完成四个单元的全部独立任务。"""
        cid = _norm_course(course)
        if cid not in ("music", "literature", "english"):
            return False
        from .stage0_content import STAGE0_CONTENT

        required = {
            str(task.get("id") or "")
            for lesson in (STAGE0_CONTENT.get(cid, {}).get("units") or {}).values()
            for task in (lesson.get("independent_tasks") or [])
            if task.get("id")
        }
        with self._lock:
            rows = (self._state.get("stage0_trials") or {}).get(cid) or {}
            return bool(required) and all(
                isinstance(rows.get(task_id), dict)
                and (rows[task_id].get("submitted_at") or rows[task_id].get("updated_at"))
                and str(rows[task_id].get("task_kind") or "independent") == "independent"
                for task_id in required
            )

    def stage0_trial_completion_summary(self, course: str) -> dict:
        """汇总某科 Stage 0 试学完成进度：独立任务、隔日复测与完整闭环状态。"""
        cid = _norm_course(course)
        if cid not in ("music", "literature", "english"):
            return {"independent_done": 0, "independent_total": 0, "retest_units_done": 0, "units_total": 0, "exam_ready": False, "exam_done": False, "full_complete": False}
        from .stage0_content import STAGE0_CONTENT

        units = (STAGE0_CONTENT.get(cid, {}).get("units") or {})
        required_indep = {
            str(task.get("id") or "")
            for lesson in units.values()
            for task in (lesson.get("independent_tasks") or [])
            if task.get("id")
        }
        retest_by_unit = {
            uid: {str(t.get("id") or "") for t in (lesson.get("delayed_retests") or []) if t.get("id")}
            for uid, lesson in units.items()
        }
        exam_tasks = {
            str(t.get("id") or "")
            for t in ((STAGE0_CONTENT.get(cid, {}).get("exam") or {}).get("independent_tasks") or [])
            if t.get("id")
        }
        with self._lock:
            rows = (self._state.get("stage0_trials") or {}).get(cid) or {}
            indep_done = sum(
                1 for tid in required_indep
                if isinstance(rows.get(tid), dict)
                and (rows[tid].get("submitted_at") or rows[tid].get("updated_at"))
                and str(rows[tid].get("task_kind") or "independent") == "independent"
            )
            retest_units_done = sum(
                1 for tids in retest_by_unit.values()
                if any(
                    isinstance(rows.get(tid), dict)
                    and (rows[tid].get("submitted_at") or rows[tid].get("updated_at"))
                    and str(rows[tid].get("task_kind") or "") == "retest"
                    for tid in tids
                )
            )
            exam_done = bool(exam_tasks) and all(
                isinstance(rows.get(tid), dict) and (rows[tid].get("submitted_at") or rows[tid].get("updated_at"))
                for tid in exam_tasks
            )
        exam_ready = bool(required_indep) and indep_done == len(required_indep)
        return {
            "independent_done": indep_done,
            "independent_total": len(required_indep),
            "retest_units_done": retest_units_done,
            "units_total": len(units),
            "exam_ready": exam_ready,
            "exam_done": exam_done,
            "full_complete": exam_ready and exam_done and retest_units_done == len(units),
        }

    def append_unit_practice_log(
        self,
        course: str,
        unit_id: str,
        *,
        practice_mode: str = "similar",
        task_type: str = "",
        source: str = "local",
        score: float | None = None,
        assisted: bool = False,
        novel: bool = True,
        skill_ids: list[str] | None = None,
        weak_tags: list[str] | None = None,
        material_ref: str = "",
        duration_sec: int = 0,
        done_ids: list[str] | None = None,
        request_id: str = "",
    ) -> dict:
        """按提交 ID 追加单元练习日志；同一轮重试复用原记录，不影响正式成绩。"""
        cid = _norm_course(course)
        uid = str(unit_id or "0.1").strip()[:24]
        rid = str(request_id or "").strip()[:80]
        now = _stage0_now_iso()
        entry = {
            "id": f"pl_{rid or uuid.uuid4().hex[:10]}",
            "course": cid,
            "unit_id": uid,
            "practice_mode": str(practice_mode or "similar").strip()[:32],
            "task_type": str(task_type or "").strip()[:40],
            "source": str(source or "local").strip()[:24],
            "score": round(float(score), 1) if score is not None else None,
            "assisted": bool(assisted),
            "novel": bool(novel),
            "skill_ids": [str(x)[:120] for x in (skill_ids or []) if x][:12],
            "weak_tags": [str(x).strip()[:160] for x in (weak_tags or []) if str(x or "").strip()][:12],
            "material_ref": str(material_ref or "")[:160],
            "duration_sec": max(0, int(duration_sec or 0)),
            "done_ids": [str(x).strip()[:100] for x in (done_ids or []) if str(x or "").strip()][:20],
            "created_at": now,
        }
        with self._lock:
            root = self._state.setdefault("unit_practice_logs", {})
            c_logs = root.setdefault(cid, {})
            u_logs = c_logs.setdefault(uid, [])
            if rid:
                for old in reversed(u_logs):
                    if isinstance(old, dict) and old.get("id") == entry["id"]:
                        return copy.deepcopy(old)
            u_logs.append(entry)
            if len(u_logs) > 60:
                c_logs[uid] = u_logs[-60:]
            self._save()
            return copy.deepcopy(entry)

    def unit_practice_logs(self, course: str, unit_id: str | None = None, limit: int = 30) -> list[dict]:
        """读取指定课程（可选限定单元）的循环/回访练习日志，按时间倒序。"""
        cid = _norm_course(course)
        with self._lock:
            c_logs = (self._state.get("unit_practice_logs") or {}).get(cid) or {}
            if not isinstance(c_logs, dict):
                return []
            if unit_id:
                rows = list(c_logs.get(str(unit_id).strip()) or [])
            else:
                rows = [r for items in c_logs.values() if isinstance(items, list) for r in items]
            rows = [copy.deepcopy(r) for r in rows if isinstance(r, dict)]
        rows.sort(key=lambda r: str(r.get("created_at") or ""), reverse=True)
        return rows[:max(1, int(limit or 30))]

    def stage0_weak_tags(self, course: str, unit_id: str | None = None, limit: int = 8) -> list[str]:
        """从试学练习日志及已记录短板提取薄弱标签，使试学补弱闭环无需污染正式成绩。"""
        cid = _norm_course(course)
        tags: list[str] = []
        for row in self.unit_practice_logs(cid, unit_id=unit_id, limit=24):
            for wt in row.get("weak_tags") or []:
                s = str(wt or "").strip()
                if s and s not in tags:
                    tags.append(s)
                if len(tags) >= limit:
                    return tags
        return tags

    def unit_done_practice_ids(self, course: str, unit_id: str, limit: int = 80) -> list[str]:
        """按单元读取已练过的动态题 ID，避免不同单元共享同一池导致误判耗尽。"""
        cid = _norm_course(course)
        ids: list[str] = []
        seen: set[str] = set()
        for row in self.unit_practice_logs(cid, unit_id=unit_id, limit=60):
            for did in row.get("done_ids") or []:
                s = str(did or "").strip()
                if s and s not in seen:
                    seen.add(s)
                    ids.append(s)
                    if len(ids) >= limit:
                        return ids
        return ids

    def stage0_trial_metrics(self, course: str) -> dict:
        """计算 Stage 0 试学期间建议观察的四项指标（容量比、首次独立完成率、复测表现、陌生迁移）。"""
        cid = _norm_course(course)
        if cid not in ("music", "literature", "english"):
            return {
                "actual_vs_estimated_ratio": None,
                "study_minutes_total": 0,
                "practice_minutes_total": 0,
                "first_independent_rate": None,
                "retest_avg_score": None,
                "retest_units_done": 0,
                "novel_transfer_avg_score": None,
                "novel_practice_count": 0,
                "total_practice_sessions": 0,
            }
        from .practice_spec import practice_duration_profile
        from .stage0_content import STAGE0_CONTENT

        units = (STAGE0_CONTENT.get(cid, {}).get("units") or {})
        study_total = 0
        prac_total = 0
        required_indep: set[str] = set()
        retest_ids: set[str] = set()
        for uid, lesson in units.items():
            dur = practice_duration_profile(
                cid, uid,
                int(lesson.get("estimated_minutes") or 35),
                int(lesson.get("recommended_sessions") or 2),
            )
            study_total += dur["study_minutes"]
            prac_total += dur["practice_minutes"]
            for t in lesson.get("independent_tasks") or []:
                if isinstance(t, dict) and t.get("id"):
                    required_indep.add(str(t["id"]))
            for t in lesson.get("delayed_retests") or []:
                if isinstance(t, dict) and t.get("id"):
                    retest_ids.add(str(t["id"]))

        with self._lock:
            trials = (self._state.get("stage0_trials") or {}).get(cid) or {}
            c_logs = (self._state.get("unit_practice_logs") or {}).get(cid) or {}
            all_logs = [
                r for items in c_logs.values() if isinstance(items, list)
                for r in items if isinstance(r, dict)
            ] if isinstance(c_logs, dict) else []

        indep_submitted = [
            trials[tid] for tid in required_indep
            if isinstance(trials.get(tid), dict) and (trials[tid].get("submitted_at") or trials[tid].get("updated_at"))
        ]
        first_indep_ok = [
            r for r in indep_submitted
            if _stage0_first_independent(r)
        ]
        first_indep_rate = round(len(first_indep_ok) / len(indep_submitted), 3) if indep_submitted else None

        retest_scores = [
            float(r["score"]) for r in all_logs
            if r.get("practice_mode") == "delayed_novel" and r.get("score") is not None
        ]
        novel_logs = [r for r in all_logs if r.get("novel") and r.get("practice_mode") in ("variant", "delayed_novel", "stretch", "mixed")]
        novel_scores = [float(r["score"]) for r in novel_logs if r.get("score") is not None]

        dur_sec_total = sum(max(0, int(r.get("duration_sec") or 0)) for r in all_logs)
        est_sec = max(1, study_total * 60)
        ratio = round(dur_sec_total / est_sec, 2) if dur_sec_total > 0 else None

        retest_done_count = sum(
            1 for tid in retest_ids
            if isinstance(trials.get(tid), dict) and (trials[tid].get("submitted_at") or trials[tid].get("updated_at"))
        )
        return {
            "actual_vs_estimated_ratio": ratio,
            "study_minutes_total": study_total,
            "practice_minutes_total": prac_total,
            "first_independent_rate": first_indep_rate,
            "retest_avg_score": round(sum(retest_scores) / len(retest_scores), 1) if retest_scores else None,
            "retest_tasks_done": retest_done_count,
            "novel_transfer_avg_score": round(sum(novel_scores) / len(novel_scores), 1) if novel_scores else None,
            "novel_practice_count": len(novel_logs),
            "total_practice_sessions": len(all_logs),
        }

    def record_reusable_practice_evidence(
        self,
        course: str,
        unit_id: str,
        *,
        practice_mode: str = "similar",
        skill_ids: list[str] | None = None,
        score: float = 0.0,
        assisted: bool = False,
        novel: bool = True,
        context_tag: str = "",
        evidence_id: str = "",
    ) -> dict | None:
        """将可复用回访练习结果写入 competency_evidence（不改动原结业记录）。"""
        cid = _norm_course(course)
        if cid not in ("music", "literature", "english"):
            return None
        from .trial_access import trial_only
        # 试学期只允许写 Stage 0 试学记录，不能借可复用练习证据进入正式报告。
        if trial_only():
            return None
        from .competency_evidence import upsert_evidence
        from .practice_spec import get_practice_mode_meta, get_unit_practice_spec

        spec = get_unit_practice_spec(cid, unit_id)
        pm_meta = get_practice_mode_meta(practice_mode)
        if not pm_meta.get("record_evidence", True):
            return None
        comp_map = spec.get("competency_map") or {}
        target_skills = list(skill_ids or spec.get("skill_ids") or [])
        ability_id = ""
        dim_id = ""
        for sid in target_skills:
            entry = comp_map.get(sid)
            if isinstance(entry, dict) and entry.get("ability"):
                ability_id = str(entry["ability"])
                dim_id = str(entry.get("dimension") or "")
                break
        if not ability_id:
            return None
        eff_mode = "practice" if assisted else str(pm_meta.get("effective_mode") or "practice")
        ev_item = {
            "course_id": cid,
            "chapter_id": str(unit_id or "0.1"),
            "dimension_id": dim_id,
            "ability_id": ability_id,
            "mode": "practice" if assisted else "smart",
            "effective_mode": eff_mode,
            "assisted": bool(assisted),
            "passed": float(score) >= 60.0,
            "difficulty": 55 if practice_mode == "stretch" else 35,
            "novelty": 85 if novel else 20,
            "context_tag": context_tag or f"{unit_id}:{practice_mode}",
            "evidence_text": f"可复用练习({practice_mode}) 得分 {round(float(score), 1)}",
        }
        if str(evidence_id or "").strip():
            ev_item["id"] = str(evidence_id).strip()
        with self._lock:
            comp = self._state.get("competency")
            fws = comp.get("frameworks") if isinstance(comp, dict) else None
            if not isinstance(comp, dict) or not isinstance(fws, dict) or cid not in fws:
                return None
            try:
                changed, stale_ids = upsert_evidence(comp, ev_item)
                if changed:
                    self._save()
                return {"recorded": changed, "stale_reports": stale_ids, "ability_id": ability_id, "effective_mode": eff_mode}
            except Exception:
                return None

    def mark_stage0_reference(self, course: str, task_id: str) -> dict | None:
        cid = _norm_course(course)
        tid = str(task_id or "").strip()[:100]
        with self._lock:
            row = ((self._state.get("stage0_trials") or {}).get(cid) or {}).get(tid)
            if not isinstance(row, dict) or not row.get("submitted_at"):
                return None
            row["reference_opened"] = True
            row["feedback_state"] = "reference_opened"
            if not row.get("reference_opened_at"):
                row["reference_opened_at"] = _stage0_now_iso()
            self._save()
            return copy.deepcopy(row)

    def record_stage0_trial(
        self, course: str, task_id: str, answer: str, *, unit_id: str = "", task_kind: str = "independent",
        material_family: str = "", prompt: str = "", criteria: list[str] | None = None,
        skill_ids: list[str] | None = None, reference_opened: bool = False,
        required_independent_count: int = 0,
    ) -> dict:
        """保存 Stage 0 试学稿；复测须在独立任务提交至少 24 小时后，且保留修订历史。"""
        cid = _norm_course(course)
        tid = str(task_id or "").strip()[:100]
        uid = str(unit_id or "").strip()[:20]
        kind = str(task_kind or "independent").strip().lower()
        response = str(answer or "").strip()[:8000]
        if cid not in ("music", "literature", "english") or not tid or not response:
            raise ValueError("试学答案和任务编号不能为空")
        now = _stage0_now_iso()
        with self._lock:
            rows = self._state.setdefault("stage0_trials", {}).setdefault(cid, {})
            previous = rows.get(tid) if isinstance(rows.get(tid), dict) else None
            if kind == "retest":
                independent = [
                    row for row in rows.values() if isinstance(row, dict)
                    and str(row.get("unit_id") or "") == uid and str(row.get("task_kind") or "independent") == "independent"
                ]
                independent_ids = {str(row.get("task_id") or "") for row in independent}
                if not independent or (required_independent_count > 0 and len(independent_ids) < required_independent_count):
                    raise ValueError("retest_requires_independent")
                # 按首次提交时间 submitted_at 计算 24h 冷却，修订错别字不再重置倒计时
                parsed_times = [
                    _parse_stage0_time(row.get("submitted_at") or row.get("updated_at"))
                    for row in independent
                ]
                if not parsed_times or any(dt is None for dt in parsed_times):
                    raise ValueError("retest_not_due")
                latest_dt = max(dt for dt in parsed_times if dt is not None)
                current = _parse_stage0_time(now)
                if current is None or current < latest_dt + timedelta(hours=24):
                    raise ValueError("retest_not_due")
            from .stage0_content import CONTENT_VERSION as _STAGE0_CONTENT_VERSION
            row = {
                "task_id": tid, "unit_id": uid, "task_kind": kind, "material_family": str(material_family or "")[:120],
                "prompt": str(prompt or "")[:1000], "criteria": [str(x)[:200] for x in (criteria or [])[:12]],
                "skill_ids": [str(x)[:120] for x in (skill_ids or [])[:12]], "answer": response, "updated_at": now,
                "submitted_at": previous.get("submitted_at", now) if previous else now,
                "content_version": _STAGE0_CONTENT_VERSION, "reference_opened": bool(reference_opened or (previous or {}).get("reference_opened")),
                "first_independent": _stage0_first_independent(previous) if previous else not reference_opened,
                "reference_opened_at": (previous or {}).get("reference_opened_at") or (now if reference_opened else ""),
                "feedback_state": "reference_opened" if (reference_opened or (previous or {}).get("reference_opened")) else "submitted",
                "history": [],
            }
            if previous:
                sources = [previous] if previous.get("answer") != response else previous.get("history", [])
                row["history"] = _stage0_history(row, *sources)
            rows[tid] = row
            self._save()
            return copy.deepcopy(row)

    def find_session_by_request_id(self, course: str, request_id: str) -> dict | None:
        """按提交请求 ID 查已落库的正式练习场次（用于整请求重放去重）。"""
        cid = _norm_course(course)
        rid = str(request_id or "").strip()
        if not rid:
            return None
        with self._lock:
            cobj = self._course(cid)
            for old in reversed(cobj.get("sessions") or []):
                if isinstance(old, dict) and str(old.get("request_id") or "") == rid:
                    return copy.deepcopy(old)
        return None

    def record_session(
        self,
        track: str,
        unit: str,
        score: float,
        grade: str,
        mode: str = "lesson",
        hard_gate_failed: list[str] | None = None,
        breakdown: dict | None = None,
        highlights: list[str] | None = None,
        weaknesses: list[str] | None = None,
        duration_sec: int = 0,
        skills: list[str] | None = None,
        day: str | None = None,
        course: str = "music",
        meta: dict | None = None,
        request_id: str = "",
    ) -> dict:
        cid = _norm_course(course)
        rid = str(request_id or "").strip()
        if trial_only() and cid in ("music", "literature", "english") and str(mode or "lesson") != "fun":
            raise ValueError("试用期作答请保存在 Stage 0 试学记录，不计正式成绩。")
        if not unit_is_open(cid, unit):
            raise ValueError("试用期仅开放 Stage 0")
        spec = get_course_session_spec(cid)
        track = _resolve_track(cid, track, spec)
        if grade not in GRADE_RANK:
            grade = "fail"
        score_val = round(max(0.0, min(100.0, float(score))), 1)
        now_iso = _now_iso()
        date_str = _today_str(day)
        gates = [str(g) for g in (hard_gate_failed or []) if g]
        hl = [str(h) for h in (highlights or []) if h]
        wk = [str(w) for w in (weaknesses or []) if w]

        session = {
            "id": f"ses_{uuid.uuid4().hex[:10]}",
            "date": date_str,
            "ts": now_iso,
            "course": cid,
            "track": track,
            "unit": str(unit),
            "mode": str(mode or "lesson"),
            "score": score_val,
            "grade": grade,
            "hard_gate_failed": gates,
            "breakdown": copy.deepcopy(breakdown or {}),
            "highlights": hl,
            "weaknesses": wk,
            "duration_sec": max(0, int(duration_sec or 0)),
        }
        if rid:
            session["request_id"] = rid
        if isinstance(meta, dict):
            sanitizer = spec.meta_sanitizer if spec and spec.meta_sanitizer else _sanitize_generic_meta
            session["meta"] = sanitizer(meta, score_val)

        with self._lock:
            cobj = self._course(cid)
            if rid:
                for _old in reversed(cobj.get("sessions") or []):
                    if isinstance(_old, dict) and str(_old.get("request_id") or "") == rid:
                        return copy.deepcopy(_old)
            tracks_map = cobj.setdefault("tracks", {})
            tstate = tracks_map.setdefault(track, _default_track_state())
            tstate["last_practiced_at"] = now_iso

            if mode == "fun":
                pass  # 娱乐名曲模式只记录练习日志和 last_practiced_at，不覆盖正式成绩或解锁进度
            elif mode == "exam":
                if grade in ("pass", "excellent"):
                    tstate["exam_passed"] = True
                    try:
                        exam_stage = int(str(unit).split(".")[0])
                    except Exception:
                        exam_stage = int(cobj.get("stage") or 0)
                    passed = list(tstate.get("exams_passed") or [])
                    if exam_stage not in passed:
                        passed.append(exam_stage)
                    tstate["exams_passed"] = sorted(set(passed))
                    # 英语双轨独立考核（drill + writing）须两轨均过关才晋级；音乐合并大考挂在 performance 轨上
                    if trial_only() and cid in ("music", "literature", "english"):
                        can_promote = False
                    elif cid == "music":
                        can_promote = (track == "performance") or all(
                            exam_stage in (tracks_map[tn].get("exams_passed") or [])
                            for tn in tracks_map
                        )
                    else:
                        can_promote = all(
                            exam_stage in (tracks_map[tn].get("exams_passed") or [])
                            for tn in tracks_map
                        )
                    if can_promote and exam_stage < 4:
                        next_stage = exam_stage + 1
                        cobj["stage"] = max(int(cobj.get("stage") or 0), next_stage)
                        first_next = f"{next_stage}.1"
                        for tn in tracks_map:
                            if first_next not in tracks_map[tn]["unlocked_units"]:
                                tracks_map[tn]["unlocked_units"].append(first_next)
            else:
                prev = tstate["unit_best_scores"].get(unit)
                prev_rank = GRADE_RANK.get(str((prev or {}).get("grade") or ""), 0)
                new_rank = GRADE_RANK.get(str(grade or ""), 0)
                if not prev or (new_rank, score_val) >= (prev_rank, float(prev.get("score", -1))):
                    tstate["unit_best_scores"][unit] = {
                        "score": score_val,
                        "grade": grade,
                        "ts": now_iso,
                    }
                if grade in ("pass", "excellent"):
                    nxt = _next_unit(unit)
                    if nxt and nxt not in tstate["unlocked_units"]:
                        tstate["unlocked_units"].append(nxt)

            if spec and spec.after_record:
                spec.after_record(cobj, session, now_iso)

            for sk in (skills or []):
                sk_id = str(sk)
                cur = tstate["skill_mastery"].get(sk_id) or {"score": 0.0, "attempts": 0, "last_ts": ""}
                attempts = int(cur.get("attempts", 0)) + 1
                prev_s = float(cur.get("score", 0.0))
                blended = score_val if attempts == 1 else round(prev_s * 0.4 + score_val * 0.6, 1)
                tstate["skill_mastery"][sk_id] = {
                    "score": blended,
                    "attempts": attempts,
                    "last_ts": now_iso,
                }

            sessions_list = cobj.setdefault("sessions", [])
            sessions_list.append(session)
            if len(sessions_list) > MAX_SESSIONS:
                cobj["sessions"] = sessions_list[-MAX_SESSIONS:]
            self._save()
        return copy.deepcopy(session)

    def record_weak_item(self, track: str, unit: str, kind: str, prompt: str, target, course: str = "music") -> dict:
        cid = _norm_course(course)
        with self._lock:
            cobj = self._course(cid)
            now_iso = _now_iso()
            key_prompt = str(prompt or "").strip()
            for item in cobj["weak_items"]:
                if item.get("track") == track and item.get("kind") == kind and item.get("prompt") == key_prompt:
                    item["wrong_count"] = int(item.get("wrong_count", 1)) + 1
                    stamp(item)
                    item["last_ts"] = now_iso
                    item["unit"] = str(unit)
                    item["target"] = copy.deepcopy(target)
                    item["srs_level"] = 0
                    item["correct_streak"] = 0
                    item["next_review_day"] = _today_str()
                    self._save()
                    return copy.deepcopy(item)
            entry = {
                "id": f"wk_{uuid.uuid4().hex[:8]}",
                "track": track,
                "unit": str(unit),
                "kind": str(kind),
                "prompt": key_prompt,
                "target": copy.deepcopy(target),
                "wrong_count": 1,
                "srs_level": 0,
                "correct_streak": 0,
                "next_review_day": _today_str(),
                "last_ts": now_iso,
            }
            stamp(entry)
            cobj["weak_items"].append(entry)
            if len(cobj["weak_items"]) > MAX_WEAK_ITEMS:
                cobj["weak_items"].sort(key=lambda x: (int(x.get("wrong_count", 1)), str(x.get("last_ts", ""))))
                cobj["weak_items"] = cobj["weak_items"][-MAX_WEAK_ITEMS:]
            self._save()
            return copy.deepcopy(entry)

    def mark_weak_item_reviewed(self, item_id: str, *, hit: bool = True, course: str = "music", day: str | None = None) -> bool:
        """更新错题短板的 SRS 复习进度；连续答对 3 次自动毕业移出短板列表。"""
        cid = _norm_course(course)
        intervals = (1, 3, 7, 14)
        today_dt = datetime.strptime(_today_str(day), "%Y-%m-%d")
        with self._lock:
            cobj = self._course(cid)
            items = cobj["weak_items"]
            for idx, item in enumerate(items):
                if item.get("id") != item_id:
                    continue
                if hit:
                    streak = int(item.get("correct_streak") or 0) + 1
                    if streak >= 3:
                        items.pop(idx)
                        forget(self._state, item_id)
                    else:
                        lvl = min(len(intervals) - 1, int(item.get("srs_level") or 0) + 1)
                        item["correct_streak"] = streak
                        item["srs_level"] = lvl
                        item["next_review_day"] = (today_dt + timedelta(days=intervals[lvl - 1])).strftime("%Y-%m-%d")
                else:
                    item["correct_streak"] = 0
                    item["srs_level"] = 0
                    item["wrong_count"] = int(item.get("wrong_count") or 1) + 1
                    item["next_review_day"] = _today_str(day)
                stamp(item)
                item["last_ts"] = _now_iso()
                self._save()
                return True
        return False

    def clear_weak_item(self, item_id: str, course: str = "music") -> bool:
        cid = _norm_course(course)
        with self._lock:
            cobj = self._course(cid)
            before = len(cobj["weak_items"])
            cobj["weak_items"] = [x for x in cobj["weak_items"] if x.get("id") != item_id]
            changed = len(cobj["weak_items"]) != before
            if changed:
                forget(self._state, item_id)
                self._save()
            return changed

    def due_weak_items(self, track: str, limit: int = 6, course: str = "music", day: str | None = None) -> list[dict]:
        cid = _norm_course(course)
        today = _today_str(day)
        with self._lock:
            items = [
                x for x in self._course(cid)["weak_items"]
                if x.get("track") == track and (not x.get("next_review_day") or str(x.get("next_review_day")) <= today)
            ]
            items.sort(key=lambda x: (-int(x.get("wrong_count", 1)), str(x.get("last_ts", ""))))
            return copy.deepcopy(items[:max(0, int(limit))])

    def today_sessions(self, day: str | None = None, course: str = "music") -> list[dict]:
        target = _today_str(day)
        cid = _norm_course(course)
        with self._lock:
            return copy.deepcopy([s for s in self._course(cid)["sessions"] if s.get("date") == target])

    def can_take_stage_exam(self, stage: int = 0, course: str = "music") -> bool:
        st = max(0, min(4, int(stage)))
        cid = _norm_course(course)
        if trial_only() and cid in ("music", "literature", "english"):
            return False
        if not stage_is_open(cid, st):
            return False
        req_unit = f"{st}.4"
        with self._lock:
            tracks = self._course(cid)["tracks"]
            for tname in tracks:
                best = tracks[tname]["unit_best_scores"].get(req_unit)
                if not best or best.get("grade") not in ("pass", "excellent"):
                    return False
            return True

    def can_take_stage0_exam(self) -> bool:
        return self.can_take_stage_exam(0)

    def build_daily_report(self, day: str | None = None, course: str = "music") -> dict | None:
        date_str = _today_str(day)
        cid = _norm_course(course)
        spec = get_course_session_spec(cid)
        with self._lock:
            cobj = self._course(cid)
            all_sessions = cobj.get("sessions", [])
            sessions = [s for s in all_sessions if s.get("date") == date_str]
            # 跨零点兜底：未显式指定日期且今日尚无练习时，自动检查昨日是否有未提交的练习记录
            if not sessions and day is None:
                yday = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
                has_yday_rep = any(r.get("date") == yday for r in (cobj.get("reports") or []))
                if not has_yday_rep:
                    y_sessions = [s for s in all_sessions if s.get("date") == yday]
                    if y_sessions:
                        date_str = yday
                        sessions = y_sessions
            if not sessions:
                return None
            formal = [s for s in sessions if s.get("mode") != "fun"]
            eval_set = formal if formal else sessions
            avg_score = round(sum(float(s.get("score", 0)) for s in eval_set) / len(eval_set), 1)
            # 按 (track, unit) 追踪每次通过的位置：只有排在这次失败之后的通过才豁免它，
            # 同一天先通过、后失败时，最后的失败仍必须触发硬门槛。
            last_pass_index: dict[tuple[str, str], int] = {}
            for idx, s in enumerate(eval_set):
                if s.get("mode") != "fun" and s.get("grade") in ("pass", "excellent"):
                    last_pass_index[(str(s.get("track") or ""), str(s.get("unit") or ""))] = idx
            gates: list[str] = []
            highlights: list[str] = []
            weaknesses: list[str] = []
            for idx, s in enumerate(eval_set):
                if s.get("mode") != "fun":
                    key = (str(s.get("track") or ""), str(s.get("unit") or ""))
                    if s.get("grade") == "fail" and last_pass_index.get(key, -1) > idx:
                        pass
                    else:
                        gates.extend(s.get("hard_gate_failed") or [])
                highlights.extend(s.get("highlights") or [])
                weaknesses.extend(s.get("weaknesses") or [])
            gates = list(dict.fromkeys(gates))
            highlights = list(dict.fromkeys(highlights))[:4]
            weaknesses = list(dict.fromkeys(weaknesses))
            if not formal:
                overall_grade = "pass"
            else:
                # 若同一单元多次提交，以各单元最新一次成绩判断 excellent_extra
                latest_by_unit: dict[tuple[str, str], dict] = {}
                for s in formal:
                    latest_by_unit[(str(s.get("track") or ""), str(s.get("unit") or ""))] = s
                overall_grade = classify_grade(
                    avg_score,
                    gates,
                    course=cid,
                    excellent_extra=all(s.get("grade") == "excellent" for s in latest_by_unit.values()),
                )
            top_weakness = weaknesses[0] if weaknesses else "暂无明显短板"

            parts: list[str] = []
            track_labels = spec.track_labels if spec else {}
            for s in sessions:
                if spec and spec.summary_formatter:
                    parts.append(spec.summary_formatter(s))
                else:
                    tl = track_labels.get(s.get("track"), s.get("track"))
                    g_label = {"fail": "未达标", "pass": "合格", "excellent": "优秀"}.get(
                        s.get("grade"), s.get("grade")
                    )
                    parts.append(f"{tl}({s.get('unit')}): {s.get('score')}分[{g_label}]")

            rep: dict[str, Any] = {
                "id": f"rep_{uuid.uuid4().hex[:10]}",
                "date": date_str,
                "ts": _now_iso(),
                "course": cid,
                "session_ids": [s["id"] for s in sessions],
                "sessions": copy.deepcopy(sessions),
                "overall_score": avg_score,
                "overall_grade": overall_grade,
                "hard_gate_failed": gates,
                "highlights": highlights,
                "top_weakness": top_weakness,
                "summary_text": "；".join(parts),
                "persona": "",
                "inspection_reply": "",
                "inspection_at": "",
            }
            if spec and spec.rubric_dims:
                bd_avg: dict[str, float] = {}
                for d in spec.rubric_dims:
                    vals = [
                        float((s.get("breakdown") or {}).get(d, 0))
                        for s in eval_set
                        if isinstance(s.get("breakdown"), dict) and d in s["breakdown"]
                    ]
                    if vals:
                        bd_avg[d] = round(sum(vals) / len(vals), 1)
                rep["breakdown"] = bd_avg
            if spec and spec.ephemeral_context_builder:
                rep["ephemeral_context"] = spec.ephemeral_context_builder(rep)
            return rep

    def submit_daily_report(self, day: str | None = None, persona: str = "", course: str = "music") -> dict | None:
        cid = _norm_course(course)
        report = self.build_daily_report(day=day, course=cid)
        if report is None:
            return None
        report["persona"] = str(persona or "")
        with self._lock:
            cobj = self._course(cid)
            date_str = str(report.get("date") or "")
            # 每门课每天只归档一次。重复调用返回已有报告，避免重复触发点评。
            for existing in reversed(cobj["reports"]):
                if str(existing.get("date") or "") != date_str:
                    continue
                duplicate = copy.deepcopy(existing)
                duplicate["_duplicate_submission"] = True
                return duplicate
            stored = copy.deepcopy(report)
            stored.pop("ephemeral_context", None)  # 原文不重复冗余存进报告列表，仅临时贴入上下文
            # 报告归档中剔除大段摘录/草稿正文，避免 course_state.json 随报告累积无限膨胀
            for s in stored.get("sessions") or []:
                meta = s.get("meta")
                if isinstance(meta, dict):
                    for bulky in ("excerpt", "draft", "review", "source_excerpt"):
                        meta.pop(bulky, None)
            cobj["reports"].append(stored)
            if len(cobj["reports"]) > MAX_REPORTS:
                cobj["reports"] = cobj["reports"][-MAX_REPORTS:]
            self._save()
        return copy.deepcopy(report)

    def attach_inspection_reply(
        self,
        report_id: str,
        reply_text: str,
        persona: str = "",
        course: str | None = None,
    ) -> bool:
        text = str(reply_text or "").strip()
        if not text:
            return False
        targets = (_norm_course(course),) if course is not None else ("music", "literature", "english")
        with self._lock:
            for cid in targets:
                for rep in reversed(self._course(cid)["reports"]):
                    if rep.get("id") == report_id:
                        rep["inspection_reply"] = text
                        rep["inspection_at"] = _now_iso()
                        if persona:
                            rep["persona"] = str(persona)
                        self._save()
                        return True
        return False

    def literature_snapshot(self, day: str | None = None) -> dict:
        date_str = _today_str(day)
        with self._lock:
            lc = self._lit()
            today_ses = [s for s in lc["sessions"] if s.get("date") == date_str]
            latest_report = lc["reports"][-1] if lc["reports"] else None
            latest_inspected = None
            for rep in reversed(lc["reports"]):
                if rep.get("inspection_reply"):
                    latest_inspected = rep
                    break
            rubric_avg: dict[str, float] = {}
            recent = lc["sessions"][-8:]
            for d in LIT_RUBRIC_DIMS:
                vals = [float((s.get("breakdown") or {}).get(d, 0)) for s in recent if isinstance(s.get("breakdown"), dict) and d in s["breakdown"]]
                rubric_avg[d] = round(sum(vals) / len(vals), 1) if vals else 0.0
            return {
                "stage": min(int(lc["stage"]), 0) if trial_only() else lc["stage"],
                "stage0_trial_only": trial_only(),
                "preferred_genre": lc.get("preferred_genre") or "free",
                "bookshelf": copy.deepcopy(lc.get("bookshelf") or []),
                "active_book_id": lc.get("active_book_id") or "",
                "tracks": {name: filter_track_state("literature", value) for name, value in lc["tracks"].items()},
                "can_exam": self.can_take_stage_exam(lc["stage"], course="literature"),
                "can_exam_by_stage": {str(s): self.can_take_stage_exam(s, course="literature") for s in range(5)},
                "today_sessions": copy.deepcopy(today_ses),
                "today_report_submitted": any(r.get("date") == date_str for r in lc["reports"]),
                "weak_items": copy.deepcopy(lc["weak_items"]),
                "recent_sessions": copy.deepcopy(list(reversed(lc["sessions"][-20:]))),
                "reports": copy.deepcopy(list(reversed(lc["reports"][-20:]))),
                "latest_report": copy.deepcopy(latest_report),
                "latest_inspected": copy.deepcopy(latest_inspected),
                "recommendations": copy.deepcopy(lc.get("recommendations") or []),
                "recommendations_source": lc.get("recommendations_source") or "",
                "rubric_avg": rubric_avg,
            }

    def english_snapshot(self, day: str | None = None) -> dict:
        date_str = _today_str(day)
        with self._lock:
            ec = self._eng()
            today_ses = [s for s in ec["sessions"] if s.get("date") == date_str]
            latest_report = ec["reports"][-1] if ec["reports"] else None
            latest_inspected = None
            for rep in reversed(ec["reports"]):
                if rep.get("inspection_reply"):
                    latest_inspected = rep
                    break
            rubric_avg: dict[str, float] = {}
            recent_w = [s for s in ec["sessions"] if s.get("track") == "writing"][-8:]
            for d in ENG_RUBRIC_DIMS:
                vals = [float((s.get("breakdown") or {}).get(d, 0)) for s in recent_w if isinstance(s.get("breakdown"), dict) and d in s["breakdown"]]
                rubric_avg[d] = round(sum(vals) / len(vals), 1) if vals else 0.0
            return {
                "stage": min(int(ec["stage"]), 0) if trial_only() else ec["stage"],
                "stage0_trial_only": trial_only(),
                "placement": ({**copy.deepcopy(ec.get("placement") or {}), "stage": 0} if trial_only() else copy.deepcopy(ec.get("placement") or {})),
                "tracks": {name: filter_track_state("english", value) for name, value in ec["tracks"].items()},
                "can_exam": self.can_take_stage_exam(ec["stage"], course="english"),
                "can_exam_by_stage": {str(s): self.can_take_stage_exam(s, course="english") for s in range(5)},
                "today_sessions": copy.deepcopy(today_ses),
                "today_report_submitted": any(r.get("date") == date_str for r in ec["reports"]),
                "weak_items": copy.deepcopy(ec["weak_items"]),
                "expression_bank": copy.deepcopy(ec.get("expression_bank") or []),
                "done_items": {
                    "drill": self.get_english_done_ids("drill"),
                    "writing": self.get_english_done_ids("writing"),
                },
                "recent_sessions": copy.deepcopy(list(reversed(ec["sessions"][-20:]))),
                "reports": copy.deepcopy(list(reversed(ec["reports"][-20:]))),
                "latest_report": copy.deepcopy(latest_report),
                "latest_inspected": copy.deepcopy(latest_inspected),
                "rubric_avg": rubric_avg,
            }

    def outline_snapshot(self, day: str | None = None) -> dict:
        """只读返回当前课程的阶段/单元纲要与日报状态，供沟通工具查询。"""
        date_str = _today_str(day)
        with self._lock:
            course_id = self._state["active_course"]
            if course_id not in ("music", "literature", "english"):
                from .course_registry import get_course_registry
                desc = get_course_registry().get(course_id)
                gobj = (self._state.get("courses") or {}).get(course_id) or {}
                chapters = []
                daily_done = False
                if course_id in self._SYNC_GAOKAO_IDS:
                    mod_loaders = {
                        "oep": ("course.oep_math", "GAOKAO_MATH_MODULES", "M01"),
                        "physics": ("course.gaokao_physics", "GAOKAO_PHYSICS_MODULES", "P03"),
                        "chinese": ("course.gaokao_chinese", "GAOKAO_CHINESE_MODULES", "C03"),
                        "chemistry": ("course.gaokao_chemistry", "GAOKAO_CHEMISTRY_MODULES", "H06"),
                        "biology": ("course.gaokao_biology", "GAOKAO_BIOLOGY_MODULES", "B04"),
                        "gaokao_english": ("course.gaokao_english", "GAOKAO_ENGLISH_MODULES", "E03"),
                    }
                    mod_pkg, mod_attr, def_mid = mod_loaders[course_id]
                    sel = ""
                    if course_id == "oep":
                        sm = gobj.get("selected_modules")
                        if isinstance(sm, dict):
                            sel = str(sm.get("oep") or "")
                    sel = sel or str(gobj.get("selected_module") or gobj.get("active_module_id") or def_mid)
                    try:
                        import importlib
                        mods = getattr(importlib.import_module(mod_pkg), mod_attr)
                        m = next((x for x in mods if x.get("id") == sel), mods[0])
                        chapters.append({
                            "track": "study",
                            "unit": str(m.get("id") or sel),
                            "title": str(m.get("name") or sel),
                            "outline": str(m.get("scope") or ""),
                        })
                    except Exception:
                        pass
                    hist = gobj.get("history") or []
                    daily_done = any(str(h.get("ts") or h.get("created_at") or "").startswith(date_str) for h in hist if isinstance(h, dict))
                return {
                    "course": course_id,
                    "course_name": desc.name if desc else course_id,
                    "stage": 0,
                    "stage_title": desc.name if desc else course_id,
                    "chapters": chapters,
                    "today": date_str,
                    "daily_done": daily_done,
                }
            course = self._course(course_id)
            stage = max(0, min(4, int(course.get("stage") or 0)))
            if trial_only():
                stage = 0
            if course_id == "music":
                from .music_stages import MUSIC_STAGES, get_unit_meta
                stages, get_meta = MUSIC_STAGES, get_unit_meta
            elif course_id == "literature":
                from .literature_stages import LIT_STAGES, get_lit_unit_meta
                stages, get_meta = LIT_STAGES, get_lit_unit_meta
            else:
                from .english_stages import ENG_STAGES, get_eng_unit_meta
                stages, get_meta = ENG_STAGES, get_eng_unit_meta

            stage_meta = stages[stage]
            chapters = []
            for track_name, track_state in (course.get("tracks") or {}).items():
                track_state = filter_track_state(course_id, track_state)
                unlocked = list(track_state.get("unlocked_units") or [f"{stage}.1"])
                def _u_key(u: str) -> tuple[int, int]:
                    ps = str(u).split(".", 1)
                    try:
                        return (int(ps[0]), int(ps[1]) if len(ps) > 1 and ps[1].isdigit() else 99)
                    except ValueError:
                        return (0, 0)
                unlocked.sort(key=_u_key)
                unit_id = str(unlocked[-1])
                unit = get_meta(unit_id)
                outline = str(unit.get("summary") or unit.get("focus") or unit.get("goal") or unit.get("subtitle") or "").strip()
                chapters.append({
                    "track": track_name,
                    "unit": unit_id,
                    "title": str(unit.get("title") or ""),
                    "outline": outline,
                })

            result = {
                "course": course_id,
                "course_name": COURSE_LABELS.get(course_id, course_id),
                "stage": stage,
                "stage_title": str(stage_meta.get("title") or ""),
                "stage_outline": str(stage_meta.get("summary") or stage_meta.get("goal") or stage_meta.get("subtitle") or ""),
                "chapters": chapters,
                "today": date_str,
                "today_report_submitted": any(r.get("date") == date_str for r in course.get("reports") or []),
                "today_sessions": sum(1 for s in course.get("sessions") or [] if s.get("date") == date_str),
            }
            if course_id == "literature":
                active_book_id = str(course.get("active_book_id") or "")
                active_book = next((b for b in course.get("bookshelf") or [] if str(b.get("id") or "") == active_book_id), None)
                if active_book:
                    result["active_book"] = {
                        "title": str(active_book.get("title") or ""),
                        "current_chapter": str(active_book.get("current_chapter") or ""),
                    }
            return result

    def snapshot(self, day: str | None = None) -> dict:
        date_str = _today_str(day)
        with self._lock:
            mc = self._music()
            today_ses = [s for s in mc["sessions"] if s.get("date") == date_str]
            latest_report = mc["reports"][-1] if mc["reports"] else None
            latest_inspected = None
            for rep in reversed(mc["reports"]):
                if rep.get("inspection_reply"):
                    latest_inspected = rep
                    break
            return {
                "active_course": self._state["active_course"],
                "stage": min(int(mc["stage"]), 0) if trial_only() else mc["stage"],
                "stage0_trial_only": trial_only(),
                "tracks": {name: filter_track_state("music", value) for name, value in mc["tracks"].items()},
                "can_exam": self.can_take_stage_exam(mc["stage"]),
                "can_exam_by_stage": {str(s): self.can_take_stage_exam(s) for s in range(5)},
                "today_sessions": copy.deepcopy(today_ses),
                "today_report_submitted": any(r.get("date") == date_str for r in mc["reports"]),
                "weak_items": copy.deepcopy(mc["weak_items"]),
                "recent_sessions": copy.deepcopy(list(reversed(mc["sessions"][-20:]))),
                "reports": copy.deepcopy(list(reversed(mc["reports"][-20:]))),
                "latest_report": copy.deepcopy(latest_report),
                "latest_inspected": copy.deepcopy(latest_inspected),
                "literature": self.literature_snapshot(day=date_str),
                "english": self.english_snapshot(day=date_str),
            }

    def all_courses_completed(self) -> dict:
        """判定全部长期课程（音乐/文学/英语）的所有轨道是否均已通过 Stage 4 阶段考核。"""
        with self._lock:
            detail: dict[str, dict] = {}
            for cid, label in COURSE_LABELS.items():
                cobj = self._state["courses"].get(cid) or {}
                tracks = cobj.get("tracks") or {}
                total_tracks = len(tracks)
                passed_tracks = sum(
                    1 for t in tracks.values()
                    if 4 in [int(x) for x in (t.get("exams_passed") or []) if str(x).isdigit()]
                )
                if cid == "music":
                    perf_passed = 4 in [
                        int(x) for x in ((tracks.get("performance") or {}).get("exams_passed") or [])
                        if str(x).isdigit()
                    ]
                    ok = total_tracks > 0 and (perf_passed or passed_tracks == total_tracks)
                    if perf_passed and passed_tracks < total_tracks:
                        passed_tracks = total_tracks
                else:
                    ok = total_tracks > 0 and passed_tracks == total_tracks
                detail[cid] = {
                    "label": label,
                    "passed": ok,
                    "passed_tracks": passed_tracks,
                    "total_tracks": total_tracks,
                }
            total_count = len(COURSE_LABELS)
            passed_count = sum(1 for v in detail.values() if v["passed"])
            return {
                "passed": total_count > 0 and passed_count == total_count,
                "passed_count": passed_count,
                "total_count": total_count,
                "courses": detail,
            }

    # ---- 双端设备同步文档（devsync "course" 文档，单调合并 + 原地更新内存态） ----

    _SYNC_GAOKAO_IDS = ("oep", "physics", "chinese", "chemistry", "biology", "gaokao_english")

    @staticmethod
    def _normalize_resume(raw: Any) -> dict:
        ts = raw.get("ts") if isinstance(raw, dict) else None
        if type(ts) is not int or not 0 < ts < 2**53:
            return {}
        kind = raw.get("kind")
        if kind not in ("practice", "check"):
            return {"ts": ts} if set(raw) == {"ts"} else {}
        out = {"ts": ts, "kind": kind}
        for key, cap in (("module_id", 64), ("lesson_id", 256), ("id", 256), ("stem", 18000), ("draft", 12000)):
            value = raw.get(key, "")
            out[key] = value[:cap] if isinstance(value, str) else ""
        if not (out["module_id"] and out["id"] and out["stem"].strip()) or (kind == "check" and not out["lesson_id"]):
            return {}
        number = raw.get("number")
        out["number"] = max(1, min(number, 10000)) if type(number) is int else 1
        raw_imgs = raw.get("draft_images")
        if isinstance(raw_imgs, list) and raw_imgs:
            clean_imgs = CourseStore._normalize_draft_images(raw_imgs)
            if clean_imgs:
                out["draft_images"] = clean_imgs
        raw_qimgs = raw.get("question_image_refs")
        if isinstance(raw_qimgs, list) and raw_qimgs:
            from .question_images import sanitize_question_image_refs

            clean_qimgs = sanitize_question_image_refs(raw_qimgs)
            if clean_qimgs:
                out["question_image_refs"] = clean_qimgs
        return out

    @staticmethod
    def _normalize_draft_images(raw_imgs: Any) -> list[dict]:
        """清洗断点中的草稿图片引用：最多 24 项，严格剔除 base64 / data URL 与冗余字段。"""
        if not isinstance(raw_imgs, list):
            return []
        sha_re = re.compile(r"^[0-9a-f]{64}$")
        allowed_enhance = ("", "orig", "deshadow", "bw_high_contrast")
        out: list[dict] = []
        seen: set[str] = set()
        for it in raw_imgs:
            if len(out) >= 24:
                break
            if isinstance(it, str):
                cand = it.strip().lower()
                if not cand or cand.startswith("data:") or "base64" in cand or len(cand) > 128:
                    continue
                sha = cand if sha_re.match(cand) else ""
                if not sha or sha in seen:
                    continue
                seen.add(sha)
                out.append({
                    "sha256": sha,
                    "id": sha,
                    "thumb_url": f"/api/course_media/{sha}?variant=thumb",
                    "orig_url": f"/api/course_media/{sha}?variant=orig",
                })
                continue
            if not isinstance(it, dict):
                continue
            raw_sha = str(it.get("sha256") or it.get("id") or "").strip().lower()
            if not raw_sha or raw_sha.startswith("data:") or "base64" in raw_sha or not sha_re.match(raw_sha):
                continue
            if raw_sha in seen:
                continue
            seen.add(raw_sha)
            row: dict[str, Any] = {"sha256": raw_sha, "id": raw_sha}
            for uk in ("thumb_url", "orig_url"):
                uv = it.get(uk)
                if isinstance(uv, str):
                    s = uv.strip()
                    if s and not s.lower().startswith("data:") and "base64" not in s.lower() and len(s) <= 256:
                        row[uk] = s
                if uk not in row:
                    variant = "thumb" if uk == "thumb_url" else "orig"
                    row[uk] = f"/api/course_media/{raw_sha}?variant={variant}"
            for nk in ("width", "height"):
                nv = it.get(nk)
                if isinstance(nv, int) and not isinstance(nv, bool) and 0 < nv <= 65535:
                    row[nk] = nv
            name = it.get("name")
            if isinstance(name, str) and name.strip() and not name.strip().lower().startswith("data:"):
                row["name"] = name.strip()[:80]
            mime = it.get("mime")
            if isinstance(mime, str) and mime.strip() and mime.strip().lower().startswith("image/") and "base64" not in mime.lower():
                row["mime"] = mime.strip().lower()[:64]
            enhance = it.get("enhance")
            if isinstance(enhance, str):
                enh = enhance.strip()
                if enh in allowed_enhance:
                    row["enhance"] = enh
            rot = it.get("rotation")
            if isinstance(rot, int) and not isinstance(rot, bool):
                # 与安卓 CourseResume.kt 对齐为 0..3（90° 步进）；兼容传入 90/180/270 等角度值
                if abs(rot) >= 90 and rot % 90 == 0:
                    row["rotation"] = (rot // 90) % 4
                else:
                    row["rotation"] = rot % 4
            out.append(row)
        return out

    def course_media_manifest(self) -> dict[str, dict[str, bool]]:
        """导出课程媒体轻量同步清单：{sha256: {"thumb": bool, "orig": bool}}。"""
        from .attempt_media import AttemptMediaStore
        refs: set[str] = set()
        sha_re = re.compile(r"^[0-9a-f]{64}$")
        with self._lock:
            courses = self._state.get("courses") or {}
            for gid in self._SYNC_GAOKAO_IDS:
                gobj = courses.get(gid)
                if not isinstance(gobj, dict):
                    continue
                resume = gobj.get("resume")
                if isinstance(resume, dict):
                    for rk in ("draft_images", "question_image_refs"):
                        for it in resume.get(rk) or []:
                            h = str((it.get("sha256") or it.get("id")) if isinstance(it, dict) else it or "").strip().lower()
                            if sha_re.match(h):
                                refs.add(h)
                for wb in (gobj.get("wrong_book") or [])[-120:]:
                    if not isinstance(wb, dict):
                        continue
                    for field_key in (
                        "user_image_refs",
                        "first_image_refs",
                        "question_image_refs",
                        "image_refs",
                        "draft_images",
                        "media_refs",
                    ):
                        for it in wb.get(field_key) or []:
                            h = str((it.get("sha256") or it.get("id")) if isinstance(it, dict) else it or "").strip().lower()
                            if sha_re.match(h):
                                refs.add(h)
                    for ref_key in ("corrected_img_ref", "origin_img_ref"):
                        rv = wb.get(ref_key)
                        h = str((rv.get("sha256") or rv.get("id")) if isinstance(rv, dict) else rv or "").strip().lower()
                        if sha_re.match(h):
                            refs.add(h)
        try:
            store = AttemptMediaStore(self.data_dir)
            idx = store._load_index()
            for h in (idx.get("items") or {}).keys():
                hs = str(h or "").strip().lower()
                if sha_re.match(hs):
                    refs.add(hs)
            out: dict[str, dict[str, bool]] = {}
            for h in sorted(refs):
                out[h] = {
                    "thumb": store.has_blob(h, kind="thumb"),
                    "orig": store.has_blob(h, kind="orig"),
                }
            return out
        except Exception:
            return {}

    def resumes(self) -> dict:
        """按学科读取未完成题目；界面不接收墓碑。"""
        with self._lock:
            out = {}
            for gid in self._SYNC_GAOKAO_IDS:
                row = self._normalize_resume(self._state["courses"].get(gid, {}).get("resume"))
                if row.get("kind"):
                    out[gid] = row
            return out

    def save_resume(self, gid: str, raw: dict, *, clear_id: str = "") -> bool:
        """草稿不计入学习进度；较早的同步或请求不能覆盖较新的断点。"""
        row = self._normalize_resume(raw)
        if gid not in self._SYNC_GAOKAO_IDS or not row:
            return False
        with self._lock:
            gobj = self._state["courses"].setdefault(gid, {})
            cur = self._normalize_resume(gobj.get("resume"))
            if clear_id and cur.get("id") != clear_id:
                return False
            if row["ts"] <= cur.get("ts", 0):
                return False
            gobj["resume"] = row
            self._save()
            return True

    def _comp_ref(self) -> dict[str, Any]:
        comp = self._state.get("competency")
        if not isinstance(comp, dict):
            comp = default_competency_state()
            self._state["competency"] = comp
        else:
            for k in ("frameworks", "sessions", "evidence", "reports", "legacy_archive"):
                if not isinstance(comp.get(k), dict):
                    comp[k] = {}
        return comp

    def get_competency_state(self) -> dict[str, Any]:
        """返回顶层 competency 状态的深拷贝。"""
        with self._lock:
            return copy.deepcopy(self._comp_ref())

    def save_competency_state(self, comp: dict[str, Any]) -> None:
        """整体持久化 competency 状态。"""
        with self._lock:
            self._state["competency"] = normalize_competency_state(comp)
            self._save()

    def save_competency_framework(self, cid: str, fw: dict[str, Any]) -> dict[str, Any]:
        """保存指定学科的能力框架。"""
        clean_cid = str(cid or "").strip()
        if not clean_cid:
            raise ValueError("course_id 不能为空")
        with self._lock:
            comp = self._comp_ref()
            copy_fw = copy.deepcopy(fw)
            copy_fw.setdefault("course_id", clean_cid)
            comp["frameworks"][clean_cid] = copy_fw
            self._save()
            return copy.deepcopy(copy_fw)

    def save_training_session(self, session: dict[str, Any]) -> dict[str, Any]:
        """保存或更新单条能力训练会话。"""
        sid = str((session or {}).get("id") or "").strip()
        if not sid:
            raise ValueError("session id 不能为空")
        with self._lock:
            comp = self._comp_ref()
            copy_ses = copy.deepcopy(session)
            previous = comp["sessions"].get(sid) or {}
            # 界面保存旧会话快照时，保留同步或后台刚登记的教学过程及其关联题号并集。
            episodes = previous.get("teaching_episodes")
            if isinstance(episodes, dict) and episodes:
                incoming = copy_ses.get("teaching_episodes")
                merged_ep = copy.deepcopy(incoming) if isinstance(incoming, dict) else {}
                for eid, ep in episodes.items():
                    if not isinstance(ep, dict):
                        continue
                    prev_in = merged_ep.get(eid)
                    if not isinstance(prev_in, dict):
                        merged_ep[eid] = copy.deepcopy(ep)
                    else:
                        merged_q = sorted({
                            *(str(q).strip() for q in (prev_in.get("question_ids") or []) if str(q).strip()),
                            *(str(q).strip() for q in (ep.get("question_ids") or []) if str(q).strip()),
                        })
                        merged_ep[eid] = {**copy.deepcopy(ep), "question_ids": merged_q}
                copy_ses["teaching_episodes"] = merged_ep
            comp["sessions"][sid] = copy_ses
            self._save()
            return copy.deepcopy(copy_ses)

    def upsert_competency_evidence(self, item: dict[str, Any]) -> tuple[bool, list[str]]:
        """去重写入能力评估证据；返回 (changed, newly_stale_report_ids)。"""
        with self._lock:
            comp = self._comp_ref()
            changed, stale_ids = _upsert_comp_evidence(comp, item)
            if changed or stale_ids:
                self._save()
            return changed, stale_ids

    def regrade_competency_evidence(
        self,
        evidence_id: str,
        *,
        passed: bool | None = None,
        cause: str | None = None,
        evidence_text: str | None = None,
        voided: bool | None = None,
    ) -> tuple[dict[str, Any] | None, list[str]]:
        """重判指定能力评估证据并标记引用报告过期。"""
        with self._lock:
            comp = self._comp_ref()
            updated, stale_ids = _regrade_comp_evidence(
                comp,
                evidence_id,
                passed=passed,
                cause=cause,
                evidence_text=evidence_text,
                voided=voided,
            )
            if updated is not None:
                self._save()
            return updated, stale_ids

    def reclassify_question_evidence_as_practice(self, course_id: str, question_id: str, *, session_id: str) -> int:
        """只改本场本题的有效证据，其他场次复用同一道题时保留原成绩。"""
        cid = str(course_id or "").strip()
        qid = str(question_id or "").strip()
        sid = str(session_id or "").strip()
        if not cid or not qid or not sid:
            return 0
        with self._lock:
            comp = self._comp_ref()
            ev_map = comp.get("evidence") if isinstance(comp.get("evidence"), dict) else {}
            changed = 0
            for eid, ev in list(ev_map.items()):
                if not isinstance(ev, dict) or ev.get("voided"):
                    continue
                if str(ev.get("course_id") or "") != cid:
                    continue
                if str(ev.get("session_id") or "") != sid or str(ev.get("question_id") or eid) != qid:
                    continue
                if (str(ev.get("effective_mode") or "") == "practice"
                        and bool(ev.get("assisted")) and bool(ev.get("converted_to_practice"))):
                    continue
                updated, _stale = _reclassify_comp_evidence_as_practice(comp, str(eid))
                if updated is not None:
                    changed += 1
            if changed:
                self._save()
            return changed

    def save_learning_report(self, report: dict[str, Any]) -> dict[str, Any]:
        """保存单份学习报告。"""
        rid = str((report or {}).get("id") or "").strip()
        if not rid:
            raise ValueError("report id 不能为空")
        with self._lock:
            comp = self._comp_ref()
            copy_rep = copy.deepcopy(report)
            comp["reports"][rid] = copy_rep
            self._save()
            return copy.deepcopy(copy_rep)

    def sync_doc(self) -> dict[str, Any]:
        """导出紧凑的跨设备同步文档（单调进度、选修模块配置、近期正式课次与日报）。"""
        with self._lock:
            out: dict[str, Any] = {
                "meta": {
                    "active_course": str(self._state.get("active_course") or "music"),
                    "enabled_courses": list(self._state.get("enabled_courses") or ["music", "literature", "english"]),
                    "adaptive_teaching": bool(self._state.get("adaptive_teaching", True)),
                    "adaptive_teaching_updated_at": int(self._state.get("adaptive_teaching_updated_at") or 0),
                }
            }
            learning = learning_doc(self._state)
            if learning:
                out["prog:learning"] = learning
            if self._state.get("stage0_trials"):
                out["stage0_trials"] = copy.deepcopy(self._state["stage0_trials"])
            if self._state.get("unit_practice_logs"):
                out["unit_practice_logs"] = copy.deepcopy(self._state["unit_practice_logs"])
            courses = self._state.get("courses") or {}
            for cid in ("music", "literature", "english"):
                cobj = courses.get(cid)
                if not isinstance(cobj, dict):
                    continue
                tracks_out: dict[str, Any] = {}
                for tname, tstate in (cobj.get("tracks") or {}).items():
                    if not isinstance(tstate, dict):
                        continue
                    tracks_out[tname] = {
                        # 同步文档保留完整历史；试用期只在 snapshot / 访问层隐藏高阶段。
                        "unlocked_units": list(tstate.get("unlocked_units") or ["0.1"]),
                        "exams_passed": sorted(set(int(x) for x in (tstate.get("exams_passed") or []) if str(x).isdigit())),
                        "exam_passed": bool(tstate.get("exam_passed", False)),
                        "unit_best_scores": copy.deepcopy(tstate.get("unit_best_scores") or {}),
                        "last_practiced_at": str(tstate.get("last_practiced_at") or ""),
                    }
                prog: dict[str, Any] = {
                    # 不因展示锁定而覆盖持久化阶段；结束试用后应恢复原进度。
                    "stage": max(0, min(4, int(cobj.get("stage") or 0))),
                    "tracks": tracks_out,
                }
                if cid == "literature":
                    prog["preferred_genre"] = str(cobj.get("preferred_genre") or "free")
                elif cid == "english":
                    pl = cobj.get("placement") if isinstance(cobj.get("placement"), dict) else {}
                    prog["placement_done"] = bool(pl.get("done", cobj.get("placement_done", False)))
                    prog["placement_stage"] = max(0, min(4, int(pl.get("stage", cobj.get("placement_stage", 0)) or 0)))
                    di = cobj.get("done_items") if isinstance(cobj.get("done_items"), dict) else {}
                    prog["done_drill_ids"] = list(di.get("drill") or [])[-MAX_DONE_ENGLISH_ITEMS:]
                    prog["done_writing_ids"] = list(di.get("writing") or [])[-MAX_DONE_ENGLISH_ITEMS:]
                out[f"prog:{cid}"] = prog

                for s in (cobj.get("sessions") or [])[-30:]:
                    sid = str(s.get("id") or "")
                    if not sid:
                        continue
                    compact_s = copy.deepcopy(s)
                    meta = compact_s.get("meta")
                    if isinstance(meta, dict):
                        for bulky in ("excerpt", "draft", "review", "source_excerpt"):
                            meta.pop(bulky, None)
                    out[f"ses:{cid}:{sid}"] = compact_s

                for r in (cobj.get("reports") or [])[-15:]:
                    rid = str(r.get("id") or "")
                    if not rid:
                        continue
                    compact_r = {
                        "id": rid,
                        "date": str(r.get("date") or ""),
                        "ts": str(r.get("ts") or ""),
                        "course": cid,
                        "session_ids": list(r.get("session_ids") or []),
                        "overall_score": float(r.get("overall_score") or 0.0),
                        "overall_grade": str(r.get("overall_grade") or "fail"),
                        "hard_gate_failed": list(r.get("hard_gate_failed") or []),
                        "highlights": list(r.get("highlights") or []),
                        "top_weakness": str(r.get("top_weakness") or ""),
                        "summary_text": str(r.get("summary_text") or ""),
                        "persona": str(r.get("persona") or ""),
                        "inspection_reply": str(r.get("inspection_reply") or ""),
                        "inspection_at": str(r.get("inspection_at") or ""),
                    }
                    out[f"rep:{cid}:{rid}"] = compact_r

            for gid in self._SYNC_GAOKAO_IDS:
                gobj = courses.get(gid)
                if not isinstance(gobj, dict):
                    continue
                sel_mod = ""
                if gid == "oep":
                    sm = gobj.get("selected_modules")
                    if isinstance(sm, dict):
                        sel_mod = str(sm.get("oep") or "")
                sel_mod = sel_mod or str(gobj.get("selected_module") or gobj.get("active_module_id") or "")
                # 导出精简课时目录（便于安卓端无缝衔接电脑端 AI 生成的章节课时）
                catalog: dict[str, list[dict[str, Any]]] = copy.deepcopy(gobj.get("lesson_catalog") or {})
                if isinstance(gobj.get("index_items"), dict):
                    for cmid, clist in gobj["index_items"].items():
                        if not isinstance(clist, list):
                            continue
                        non_mem = [
                            {
                                "id": str(it.get("id") or ""),
                                "kind": str(it.get("kind") or "knowledge"),
                                "title": str(it.get("title") or it.get("name") or "")[:120],
                                "goal": str(it.get("goal") or "")[:160],
                                "summary": str(it.get("summary") or "")[:240],
                                "pitfall": str(it.get("pitfall") or "")[:200],
                                "prerequisites": list(it.get("prerequisites") or []),
                            }
                            for it in clist
                            if isinstance(it, dict) and str(it.get("kind") or "") != "memory"
                            and (it.get("title") or it.get("name"))
                        ]
                        if non_mem:
                            catalog[str(cmid)] = non_mem
                elif isinstance(gobj.get("indexes"), dict):
                    for cmid, cidx in gobj["indexes"].items():
                        entries = cidx.get("entries") if isinstance(cidx, dict) else None
                        if not isinstance(entries, list):
                            continue
                        compact = [
                            {
                                "id": str(it.get("id") or ""),
                                "kind": str(it.get("kind") or "knowledge"),
                                "title": str(it.get("name") or it.get("title") or "")[:160],
                                "goal": str(it.get("goal") or "")[:160],
                                "summary": str(it.get("summary") or it.get("name") or "")[:240],
                                "pitfall": str(it.get("pitfall") or "")[:200],
                                "prerequisites": list(it.get("prerequisites") or []),
                            }
                            for it in entries
                            if isinstance(it, dict) and (it.get("name") or it.get("title"))
                        ]
                        if compact:
                            catalog[str(cmid)] = compact
                out[f"gaokao:{gid}"] = {
                    "selected_module": sel_mod,
                    "basic_mode": bool(gobj.get("basic_mode", False)),
                    "difficulty_target": int(gobj.get("difficulty_target") or 25),
                    "novelty_target": int(gobj.get("novelty_target") or 20),
                    "memorized_ids": sorted(set(str(x) for x in (gobj.get("memorized_ids") or []) if str(x).strip())),
                    "module_targets": copy.deepcopy(gobj.get("module_targets") or {}),
                    "settings_mt": copy.deepcopy(gobj.get("settings_mt") or {}),
                    "wrong_book": copy.deepcopy((gobj.get("wrong_book") or [])[-120:]),
                    "wrong_resets": dict(gobj.get("wrong_resets") or {}),
                    "lesson_progress": copy.deepcopy(gobj.get("lesson_progress") or {}),
                    "lesson_catalog": catalog,
                }
                resume = self._normalize_resume(gobj.get("resume"))
                if resume:
                    out[f"gaokao:{gid}"]["resume"] = resume
                if gid == "chinese" and gobj.get("classical"):
                    out["gaokao:chinese"]["classical"] = copy.deepcopy(gobj["classical"])

            # 导出能力体系与学习报告跨设备同步分区
            comp = self._comp_ref()
            for fw_cid, fw_obj in (comp.get("frameworks") or {}).items():
                if isinstance(fw_obj, dict) and fw_cid:
                    out[f"comp:fw:{fw_cid}"] = copy.deepcopy(fw_obj)

            ev_by_cid: dict[str, dict[str, Any]] = {}
            for eid, ev_obj in (comp.get("evidence") or {}).items():
                if not isinstance(ev_obj, dict):
                    continue
                ecid = str(ev_obj.get("course_id") or "").strip() or "unknown"
                ev_by_cid.setdefault(ecid, {})[str(eid)] = copy.deepcopy(ev_obj)
            for ecid, bucket in ev_by_cid.items():
                out[f"comp:ev:{ecid}"] = bucket

            ses_by_cid: dict[str, dict[str, Any]] = {}
            for sid, ses_obj in (comp.get("sessions") or {}).items():
                if not isinstance(ses_obj, dict):
                    continue
                scid = str(ses_obj.get("course_id") or "").strip() or "unknown"
                ses_by_cid.setdefault(scid, {})[str(sid)] = copy.deepcopy(ses_obj)
            for scid, bucket in ses_by_cid.items():
                out[f"comp:ses:{scid}"] = bucket

            rep_by_cid: dict[str, dict[str, Any]] = {}
            for rid, rep_obj in (comp.get("reports") or {}).items():
                if not isinstance(rep_obj, dict):
                    continue
                rcid = str(rep_obj.get("course_id") or "").strip() or "all"
                rep_by_cid.setdefault(rcid, {})[str(rid)] = copy.deepcopy(rep_obj)
            for rcid, bucket in rep_by_cid.items():
                out[f"comp:rep:{rcid}"] = bucket
            return out

    def apply_sync_doc(self, changes: dict[str, Any]) -> bool:
        """将远端设备同步来的 course 文档单调合并到本机状态（原地更新，不破坏子存储引用）。"""
        if not isinstance(changes, dict) or not changes:
            return False
        changed = False
        with self._lock:
            courses = self._state.setdefault("courses", {})
            for key, val in changes.items():
                if not isinstance(val, dict):
                    continue
                if key == "meta":
                    en = val.get("enabled_courses")
                    if isinstance(en, list) and en:
                        cleaned = [str(x).strip() for x in en if str(x).strip()]
                        if cleaned and cleaned != self._state.get("enabled_courses"):
                            self._state["enabled_courses"] = cleaned
                            changed = True
                    ac = str(val.get("active_course") or "").strip()
                    if ac and ac != self._state.get("active_course"):
                        self._state["active_course"] = ac
                        changed = True
                    if "adaptive_teaching" in val:
                        try:
                            r_ts = max(0, int(val.get("adaptive_teaching_updated_at") or 0))
                        except (TypeError, ValueError):
                            r_ts = 0
                        l_ts = int(self._state.get("adaptive_teaching_updated_at") or 0)
                        if r_ts > l_ts:
                            self._state["adaptive_teaching"] = bool(val.get("adaptive_teaching"))
                            self._state["adaptive_teaching_updated_at"] = r_ts
                            changed = True
                elif key == "prog:learning":
                    changed |= merge_learning(self._state, val)
                elif key == "stage0_trials":
                    if isinstance(val, dict):
                        local = self._state.setdefault("stage0_trials", {})
                        for cid, tasks in val.items():
                            if cid not in ("music", "literature", "english") or not isinstance(tasks, dict):
                                continue
                            course_rows = local.setdefault(cid, {})
                            for task_id, row in tasks.items():
                                if not isinstance(row, dict):
                                    continue
                                old = course_rows.get(task_id)
                                merged = _merge_stage0_trial(old, row) if isinstance(old, dict) else _merge_stage0_trial(row)
                                if merged != old:
                                    course_rows[str(task_id)] = merged
                                    changed = True
                elif key == "unit_practice_logs":
                    if isinstance(val, dict):
                        local_root = self._state.setdefault("unit_practice_logs", {})
                        for cid, unit_map in val.items():
                            if cid not in ("music", "literature", "english") or not isinstance(unit_map, dict):
                                continue
                            local_c = local_root.setdefault(cid, {})
                            for uid, rows in unit_map.items():
                                if not isinstance(rows, list):
                                    continue
                                cur = list(local_c.get(str(uid)) or [])
                                seen = {str(r.get("id") or "") for r in cur if isinstance(r, dict) and r.get("id")}
                                added = False
                                for r in rows:
                                    if not isinstance(r, dict):
                                        continue
                                    rid = str(r.get("id") or "")
                                    if rid and rid not in seen:
                                        seen.add(rid)
                                        cur.append(copy.deepcopy(r))
                                        added = True
                                if added:
                                    cur.sort(key=lambda item: str(item.get("created_at") or ""))
                                    local_c[str(uid)] = cur[-60:]
                                    changed = True
                elif key.startswith("prog:"):
                    cid = key.split(":", 1)[1]
                    if cid not in ("music", "literature", "english"):
                        continue
                    cobj = self._course(cid)
                    r_stage = max(0, min(4, int(val.get("stage") or 0)))
                    if r_stage > int(cobj.get("stage") or 0):
                        cobj["stage"] = r_stage
                        changed = True
                    if cid == "literature" and val.get("preferred_genre"):
                        pg = str(val.get("preferred_genre") or "free")
                        if pg != cobj.get("preferred_genre"):
                            cobj["preferred_genre"] = pg
                            changed = True
                    elif cid == "english":
                        pl = cobj.setdefault("placement", {"done": False, "stage": 0, "score": 0.0, "ts": ""})
                        r_pl_done = bool(val.get("placement_done") or (isinstance(val.get("placement"), dict) and val["placement"].get("done")))
                        r_pl_stage = max(0, min(4, int(val.get("placement_stage") or (val.get("placement") or {}).get("stage") or 0)))
                        if r_pl_done and (not pl.get("done") or r_pl_stage > int(pl.get("stage") or 0)):
                            pl["done"] = True
                            pl["stage"] = max(int(pl.get("stage") or 0), r_pl_stage)
                            changed = True
                        di = cobj.setdefault("done_items", {"drill": [], "writing": []})
                        for tname, sync_key in (("drill", "done_drill_ids"), ("writing", "done_writing_ids")):
                            rem_ids = val.get(sync_key)
                            if not isinstance(rem_ids, list):
                                continue
                            cur_ids = [str(x).strip() for x in (di.get(tname) or []) if str(x or "").strip()]
                            seen_ids = set(cur_ids)
                            added = False
                            for rid in rem_ids:
                                srid = str(rid or "").strip()
                                if srid and srid not in seen_ids:
                                    seen_ids.add(srid)
                                    cur_ids.append(srid)
                                    added = True
                            if added:
                                di[tname] = cur_ids[-MAX_DONE_ENGLISH_ITEMS:]
                                changed = True
                    r_tracks = val.get("tracks") or {}
                    l_tracks = cobj.setdefault("tracks", {})
                    for tname, rt in r_tracks.items():
                        if not isinstance(rt, dict):
                            continue
                        lt = l_tracks.setdefault(tname, _default_track_state())
                        cur_u = list(lt.get("unlocked_units") or ["0.1"])
                        for u in rt.get("unlocked_units") or []:
                            su = str(u)
                            if su and su not in cur_u:
                                cur_u.append(su)
                                changed = True
                        lt["unlocked_units"] = cur_u
                        cur_ep = _passed_exam_stages(lt)
                        rem_ep = _passed_exam_stages(rt)
                        if rem_ep - cur_ep:
                            lt["exams_passed"] = sorted(cur_ep | rem_ep)
                            changed = True
                        if rt.get("exam_passed") and not lt.get("exam_passed"):
                            lt["exam_passed"] = True
                            changed = True
                        l_best = lt.setdefault("unit_best_scores", {})
                        for u, rb in (rt.get("unit_best_scores") or {}).items():
                            if not isinstance(rb, dict):
                                continue
                            lb = l_best.get(u)
                            r_rank = GRADE_RANK.get(str(rb.get("grade") or "fail"), 0)
                            l_rank = GRADE_RANK.get(str((lb or {}).get("grade") or "fail"), -1) if isinstance(lb, dict) else -1
                            r_sc = float(rb.get("score") or 0.0)
                            l_sc = float((lb or {}).get("score") or -1.0) if isinstance(lb, dict) else -1.0
                            if (r_rank, r_sc) > (l_rank, l_sc):
                                l_best[str(u)] = copy.deepcopy(rb)
                                changed = True
                        r_lp = str(rt.get("last_practiced_at") or "")
                        if r_lp > str(lt.get("last_practiced_at") or ""):
                            lt["last_practiced_at"] = r_lp
                            changed = True
                elif key.startswith("ses:"):
                    parts = key.split(":", 2)
                    if len(parts) != 3:
                        continue
                    _, cid, sid = parts
                    if cid not in ("music", "literature", "english"):
                        continue
                    cobj = self._course(cid)
                    sessions = cobj.setdefault("sessions", [])
                    if not any(str(s.get("id") or "") == sid for s in sessions):
                        row = copy.deepcopy(val)
                        row.setdefault("id", sid)
                        sessions.append(row)
                        sessions.sort(key=lambda x: str(x.get("ts") or x.get("date") or ""))
                        if len(sessions) > MAX_SESSIONS:
                            cobj["sessions"] = sessions[-MAX_SESSIONS:]
                        changed = True
                elif key.startswith("rep:"):
                    parts = key.split(":", 2)
                    if len(parts) != 3:
                        continue
                    _, cid, rid = parts
                    if cid not in ("music", "literature", "english"):
                        continue
                    cobj = self._course(cid)
                    reports = cobj.setdefault("reports", [])
                    existing = next((r for r in reports if str(r.get("id") or "") == rid), None)
                    if existing is None:
                        row = copy.deepcopy(val)
                        row.setdefault("id", rid)
                        row.setdefault("sessions", [])
                        reports.append(row)
                        reports.sort(key=lambda x: str(x.get("ts") or x.get("date") or ""))
                        if len(reports) > MAX_REPORTS:
                            cobj["reports"] = reports[-MAX_REPORTS:]
                        changed = True
                    elif val.get("inspection_reply") and not existing.get("inspection_reply"):
                        existing["inspection_reply"] = str(val.get("inspection_reply") or "")
                        existing["persona"] = str(val.get("persona") or existing.get("persona") or "")
                        existing["inspection_at"] = str(val.get("inspection_at") or _now_iso())
                        changed = True
                elif key.startswith("gaokao:"):
                    gid = key.split(":", 1)[1]
                    if gid not in self._SYNC_GAOKAO_IDS:
                        continue
                    gobj = courses.get(gid)
                    if not isinstance(gobj, dict):
                        gobj = {}
                        courses[gid] = gobj
                    resume = self._normalize_resume(val.get("resume"))
                    if resume.get("ts", 0) > self._normalize_resume(gobj.get("resume")).get("ts", 0):
                        gobj["resume"] = resume
                        changed = True
                    if gid == "chinese" and val.get("classical"):
                        from .classical_reading import merge, normalize
                        local = normalize(gobj.get("classical"))
                        remote = normalize(val["classical"])
                        merged = merge(local, remote)
                        if merged and merged != local:
                            gobj["classical"] = merged
                            changed = True
                    from .course_sync import merge_wrong_book, merge_wrong_resets
                    loc_mts = gobj.setdefault("settings_mt", {})
                    if not isinstance(loc_mts, dict):
                        loc_mts = {}
                        gobj["settings_mt"] = loc_mts
                    rem_mts = val.get("settings_mt") if isinstance(val.get("settings_mt"), dict) else {}

                    def _accept_setting(mt_key: str, has_local: bool) -> bool:
                        r_ts = int(rem_mts.get(mt_key) or 0)
                        l_ts = int(loc_mts.get(mt_key) or 0)
                        if r_ts > l_ts:
                            loc_mts[mt_key] = r_ts
                            return True
                        if r_ts == 0 and l_ts == 0 and not has_local:
                            return True
                        return False

                    sel = str(val.get("selected_module") or "").strip()
                    if sel:
                        if gid == "oep":
                            smods = gobj.setdefault("selected_modules", {})
                            if smods.get("oep") != sel and _accept_setting("selected_module", bool(smods.get("oep"))):
                                smods["oep"] = sel
                                changed = True
                        elif gid in ("physics", "chinese"):
                            if gobj.get("selected_module") != sel and _accept_setting("selected_module", bool(gobj.get("selected_module"))):
                                gobj["selected_module"] = sel
                                changed = True
                        else:
                            if gobj.get("active_module_id") != sel and _accept_setting("selected_module", bool(gobj.get("active_module_id"))):
                                gobj["active_module_id"] = sel
                                changed = True
                    if "basic_mode" in val:
                        bm = bool(val["basic_mode"])
                        if gobj.get("basic_mode") != bm and _accept_setting("basic_mode", "basic_mode" in gobj):
                            gobj["basic_mode"] = bm
                            changed = True
                    if "difficulty_target" in val:
                        dt = max(0, min(100, int(val["difficulty_target"])))
                        if gobj.get("difficulty_target") != dt and _accept_setting("difficulty_target", "difficulty_target" in gobj):
                            gobj["difficulty_target"] = dt
                            changed = True
                    if "novelty_target" in val:
                        nt = max(0, min(100, int(val["novelty_target"])))
                        if gobj.get("novelty_target") != nt and _accept_setting("novelty_target", "novelty_target" in gobj):
                            gobj["novelty_target"] = nt
                            changed = True
                    if isinstance(val.get("memorized_ids"), list):
                        cur_m = set(str(x) for x in (gobj.get("memorized_ids") or []) if str(x).strip())
                        rem_m = set(str(x) for x in val["memorized_ids"] if str(x).strip())
                        if rem_m - cur_m:
                            gobj["memorized_ids"] = sorted(cur_m | rem_m)
                            changed = True
                    if isinstance(val.get("module_targets"), dict):
                        mt = gobj.setdefault("module_targets", {})
                        for mk, mv in val["module_targets"].items():
                            if isinstance(mv, dict):
                                sk = str(mk)
                                norm_mv = copy.deepcopy(mv)
                                for axis in ("difficulty", "novelty", "difficulty_target", "novelty_target"):
                                    if isinstance(norm_mv.get(axis), (int, float)):
                                        norm_mv[axis] = max(0, min(100, int(norm_mv[axis])))
                                if mt.get(sk) != norm_mv and _accept_setting(f"mt:{sk}", sk in mt):
                                    mt[sk] = norm_mv
                                    changed = True
                    if isinstance(val.get("wrong_book"), list) or isinstance(val.get("wrong_resets"), dict):
                        resets = merge_wrong_resets(gobj.get("wrong_resets"), val.get("wrong_resets"))
                        if resets != gobj.get("wrong_resets", {}):
                            gobj["wrong_resets"] = resets
                            changed = True
                        incoming = val.get("wrong_book")
                        merged_wb, wb_changed = merge_wrong_book(
                            gobj.get("wrong_book"), incoming if isinstance(incoming, list) else [], resets=resets,
                        )
                        if wb_changed:
                            gobj["wrong_book"] = merged_wb
                            changed = True
                    if isinstance(val.get("lesson_catalog"), dict):
                        # 新设备只在缺少本地大纲时使用同步目录，不替换完整索引。
                        fallback = gobj.setdefault("lesson_catalog", {})
                        for mid, items in val["lesson_catalog"].items():
                            if isinstance(items, list) and items and mid not in fallback:
                                fallback[mid] = copy.deepcopy(items)
                                changed = True
                    if isinstance(val.get("lesson_progress"), dict):
                        from .lesson_mastery import compact_evidence, normalize_mastery, revision
                        from .lesson_studio import normalize_studio
                        dst_lp = gobj.setdefault("lesson_progress", {})
                        for lmid, rmp in val["lesson_progress"].items():
                            if not isinstance(rmp, dict):
                                continue
                            lmp = dst_lp.setdefault(str(lmid), {"current_lesson_id": "", "lessons": {}})
                            if not isinstance(lmp.get("lessons"), dict):
                                lmp["lessons"] = {}
                            r_cur = str(rmp.get("current_lesson_id") or "").strip()
                            if r_cur and not lmp.get("current_lesson_id"):
                                lmp["current_lesson_id"] = r_cur
                                changed = True
                            r_lessons = rmp.get("lessons") if isinstance(rmp.get("lessons"), dict) else {}
                            for lid, rrow in r_lessons.items():
                                if not isinstance(rrow, dict):
                                    continue
                                slid = str(lid)
                                lrow = lmp["lessons"].get(slid)
                                if not isinstance(lrow, dict):
                                    cloned_row = copy.deepcopy(rrow)
                                    try:
                                        if isinstance(cloned_row.get("studio"), dict):
                                            cloned_row["studio"] = normalize_studio(cloned_row["studio"])
                                        if isinstance(cloned_row.get("mastery"), dict):
                                            cloned_row["mastery"] = normalize_mastery(cloned_row["mastery"])
                                    except (ValueError, TypeError):
                                        continue
                                    lmp["lessons"][slid] = cloned_row
                                    compact_evidence(lmp["lessons"][slid].get("mastery"))
                                    if r_cur:
                                        lmp["current_lesson_id"] = r_cur
                                    changed = True
                                    continue
                                remote = rrow.get("studio")
                                if revision(remote) > revision(lrow.get("studio")):
                                    try:
                                        lrow["studio"] = normalize_studio(remote)
                                        changed = True
                                    except (ValueError, TypeError):
                                        pass
                                remote = rrow.get("mastery")
                                if revision(remote) > revision(lrow.get("mastery")):
                                    try:
                                        lrow["mastery"] = normalize_mastery(remote)
                                        changed = True
                                    except (ValueError, TypeError):
                                        pass
                                updated, move = merge_lesson(lrow, rrow)
                                changed |= updated
                                if move and r_cur:
                                    lmp["current_lesson_id"] = r_cur
                elif key.startswith("comp:"):
                    parts = key.split(":", 2)
                    if len(parts) != 3:
                        continue
                    _, kind, target_cid = parts
                    if not target_cid:
                        continue
                    comp = self._comp_ref()
                    if kind == "fw":
                        merged_fw, fw_changed = merge_competency_framework(comp["frameworks"].get(target_cid), val)
                        if fw_changed:
                            comp["frameworks"][target_cid] = merged_fw
                            changed = True
                    elif kind == "ev":
                        changed |= merge_competency_evidence_map(comp["evidence"], val, comp["reports"])
                    elif kind == "ses":
                        changed |= merge_competency_sessions_map(comp["sessions"], val)
                    elif kind == "rep":
                        changed |= merge_competency_reports_map(comp["reports"], val, comp["evidence"])
            # 无论 comp:ev 与 comp:rep 抵达顺序如何，统一复核一次报告过期标记
            if isinstance(self._state.get("competency"), dict):
                comp_ref = self._comp_ref()
                changed |= recheck_reports_stale(comp_ref["reports"], comp_ref["evidence"])
            if changed:
                self._save()
        return changed


def get_course_store(data_dir: str) -> CourseStore:
    key = os.path.normcase(os.path.abspath(str(data_dir)))
    with _STORE_LOCK:
        store = _STORES.get(key)
        if store is None:
            store = CourseStore(os.path.abspath(str(data_dir)))
            _STORES[key] = store
        return store
