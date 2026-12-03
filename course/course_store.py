# -*- coding: utf-8 -*-
"""通用长期课程引擎存储层：跨人设、跨聊天记录独立持久化课程进度、错题短板、课次与检验日报。"""

from __future__ import annotations

import copy
import json
import os
import threading
import uuid
from datetime import datetime

STAGE0_UNIT_ORDER = ("0.1", "0.2", "0.3", "0.4")
ALL_UNIT_ORDER = tuple(f"{s}.{u}" for s in range(5) for u in range(1, 5))
GRADE_RANK = {"fail": 0, "pass": 1, "excellent": 2}
MAX_WEAK_ITEMS = 60
MAX_SESSIONS = 400
MAX_REPORTS = 180

_STORE_LOCK = threading.Lock()
_STORES: dict[str, "CourseStore"] = {}


def _today_str(day: str | None = None) -> str:
    if day:
        return str(day)
    return datetime.now().strftime("%Y-%m-%d")


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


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


def _default_state() -> dict:
    return {
        "version": 1,
        "active_course": "music",
        "courses": {
            "music": _default_music_course(),
        },
    }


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
        if not os.path.isfile(self.path):
            return _default_state()
        try:
            with open(self.path, "r", encoding="utf-8") as fh:
                raw = json.load(fh)
        except Exception:
            return _default_state()
        if not isinstance(raw, dict):
            return _default_state()
        return self._normalize(raw)

    @staticmethod
    def _normalize(raw: dict) -> dict:
        state = _default_state()
        state["active_course"] = str(raw.get("active_course") or "music")
        courses = raw.get("courses")
        if isinstance(courses, dict):
            for cid, cdata in courses.items():
                if not isinstance(cdata, dict):
                    continue
                if cid == "music":
                    mc = _default_music_course()
                    mc["stage"] = int(cdata.get("stage") or 0)
                    tracks = cdata.get("tracks")
                    if isinstance(tracks, dict):
                        for tname in ("theory", "performance"):
                            t = tracks.get(tname)
                            if isinstance(t, dict):
                                dt = _default_track_state()
                                unlocked = [str(u) for u in (t.get("unlocked_units") or ["0.1"]) if u]
                                if "0.1" not in unlocked:
                                    unlocked.insert(0, "0.1")
                                dt["unlocked_units"] = list(dict.fromkeys(unlocked))
                                if isinstance(t.get("unit_best_scores"), dict):
                                    dt["unit_best_scores"] = copy.deepcopy(t["unit_best_scores"])
                                dt["last_practiced_at"] = str(t.get("last_practiced_at") or "")
                                dt["exam_passed"] = bool(t.get("exam_passed", False))
                                passed_list = [int(x) for x in (t.get("exams_passed") or []) if str(x).isdigit()]
                                if dt["exam_passed"] and 0 not in passed_list:
                                    passed_list.append(0)
                                dt["exams_passed"] = sorted(set(passed_list))
                                if isinstance(t.get("skill_mastery"), dict):
                                    dt["skill_mastery"] = copy.deepcopy(t["skill_mastery"])
                                mc["tracks"][tname] = dt
                    if isinstance(cdata.get("weak_items"), list):
                        mc["weak_items"] = copy.deepcopy(cdata["weak_items"][-MAX_WEAK_ITEMS:])
                    if isinstance(cdata.get("sessions"), list):
                        mc["sessions"] = copy.deepcopy(cdata["sessions"][-MAX_SESSIONS:])
                    if isinstance(cdata.get("reports"), list):
                        mc["reports"] = copy.deepcopy(cdata["reports"][-MAX_REPORTS:])
                    state["courses"]["music"] = mc
                else:
                    state["courses"][cid] = copy.deepcopy(cdata)
        return state

    def _save(self):
        os.makedirs(self.course_dir, exist_ok=True)
        tmp = f"{self.path}.{os.getpid()}.{threading.get_ident()}.tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(self._state, fh, ensure_ascii=False, indent=2)
        os.replace(tmp, self.path)

    def _music(self) -> dict:
        return self._state["courses"]["music"]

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
    ) -> dict:
        if track not in ("theory", "performance"):
            raise ValueError(f"Unknown track: {track}")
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
            "course": "music",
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

        with self._lock:
            mc = self._music()
            tstate = mc["tracks"][track]
            tstate["last_practiced_at"] = now_iso

            if mode == "fun":
                pass  # 娱乐名曲模式只记录练习日志和 last_practiced_at，不覆盖正式成绩或解锁进度
            elif mode == "exam":
                if grade in ("pass", "excellent"):
                    tstate["exam_passed"] = True
                    try:
                        exam_stage = int(str(unit).split(".")[0])
                    except Exception:
                        exam_stage = int(mc.get("stage") or 0)
                    passed = list(tstate.get("exams_passed") or [])
                    if exam_stage not in passed:
                        passed.append(exam_stage)
                    tstate["exams_passed"] = sorted(set(passed))
                    if exam_stage < 4:
                        next_stage = exam_stage + 1
                        mc["stage"] = max(int(mc.get("stage") or 0), next_stage)
                        first_next = f"{next_stage}.1"
                        for tn in ("theory", "performance"):
                            if first_next not in mc["tracks"][tn]["unlocked_units"]:
                                mc["tracks"][tn]["unlocked_units"].append(first_next)
            else:
                prev = tstate["unit_best_scores"].get(unit)
                if not prev or score_val >= float(prev.get("score", -1)):
                    tstate["unit_best_scores"][unit] = {
                        "score": score_val,
                        "grade": grade,
                        "ts": now_iso,
                    }
                if grade in ("pass", "excellent"):
                    nxt = _next_unit(unit)
                    if nxt and nxt not in tstate["unlocked_units"]:
                        tstate["unlocked_units"].append(nxt)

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

            mc["sessions"].append(session)
            if len(mc["sessions"]) > MAX_SESSIONS:
                mc["sessions"] = mc["sessions"][-MAX_SESSIONS:]
            self._save()
        return copy.deepcopy(session)

    def record_weak_item(self, track: str, unit: str, kind: str, prompt: str, target) -> dict:
        with self._lock:
            mc = self._music()
            now_iso = _now_iso()
            key_prompt = str(prompt or "").strip()
            for item in mc["weak_items"]:
                if item.get("track") == track and item.get("kind") == kind and item.get("prompt") == key_prompt:
                    item["wrong_count"] = int(item.get("wrong_count", 1)) + 1
                    item["last_ts"] = now_iso
                    item["unit"] = str(unit)
                    item["target"] = copy.deepcopy(target)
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
                "last_ts": now_iso,
            }
            mc["weak_items"].append(entry)
            if len(mc["weak_items"]) > MAX_WEAK_ITEMS:
                mc["weak_items"].sort(key=lambda x: (int(x.get("wrong_count", 1)), str(x.get("last_ts", ""))))
                mc["weak_items"] = mc["weak_items"][-MAX_WEAK_ITEMS:]
            self._save()
            return copy.deepcopy(entry)

    def clear_weak_item(self, item_id: str) -> bool:
        with self._lock:
            mc = self._music()
            before = len(mc["weak_items"])
            mc["weak_items"] = [x for x in mc["weak_items"] if x.get("id") != item_id]
            changed = len(mc["weak_items"]) != before
            if changed:
                self._save()
            return changed

    def due_weak_items(self, track: str, limit: int = 6) -> list[dict]:
        with self._lock:
            items = [x for x in self._music()["weak_items"] if x.get("track") == track]
            items.sort(key=lambda x: (-int(x.get("wrong_count", 1)), str(x.get("last_ts", ""))))
            return copy.deepcopy(items[:max(0, int(limit))])

    def today_sessions(self, day: str | None = None) -> list[dict]:
        target = _today_str(day)
        with self._lock:
            return copy.deepcopy([s for s in self._music()["sessions"] if s.get("date") == target])

    def can_take_stage_exam(self, stage: int = 0) -> bool:
        st = max(0, min(4, int(stage)))
        req_unit = f"{st}.4"
        with self._lock:
            tracks = self._music()["tracks"]
            for tname in ("theory", "performance"):
                best = tracks[tname]["unit_best_scores"].get(req_unit)
                if not best or best.get("grade") not in ("pass", "excellent"):
                    return False
            return True

    def can_take_stage0_exam(self) -> bool:
        return self.can_take_stage_exam(0)

    def build_daily_report(self, day: str | None = None) -> dict | None:
        date_str = _today_str(day)
        with self._lock:
            sessions = [s for s in self._music()["sessions"] if s.get("date") == date_str]
            if not sessions:
                return None
            formal = [s for s in sessions if s.get("mode") != "fun"]
            eval_set = formal if formal else sessions
            avg_score = round(sum(float(s.get("score", 0)) for s in eval_set) / len(eval_set), 1)
            gates: list[str] = []
            highlights: list[str] = []
            weaknesses: list[str] = []
            for s in eval_set:
                if s.get("mode") != "fun":
                    gates.extend(s.get("hard_gate_failed") or [])
                highlights.extend(s.get("highlights") or [])
                weaknesses.extend(s.get("weaknesses") or [])
            gates = list(dict.fromkeys(gates))
            highlights = list(dict.fromkeys(highlights))[:4]
            weaknesses = list(dict.fromkeys(weaknesses))
            if not formal:
                overall_grade = "pass"
            elif gates or avg_score < 75:
                overall_grade = "fail"
            elif avg_score >= 90 and all(s.get("grade") == "excellent" for s in formal):
                overall_grade = "excellent"
            else:
                overall_grade = "pass"
            top_weakness = weaknesses[0] if weaknesses else "暂无明显短板"
            track_labels = {"theory": "乐理与练耳", "performance": "演奏与视奏"}
            parts = []
            for s in sessions:
                tl = track_labels.get(s.get("track"), s.get("track"))
                g_label = {"fail": "未达标", "pass": "合格", "excellent": "优秀"}.get(s.get("grade"), s.get("grade"))
                parts.append(f"{tl}({s.get('unit')}): {s.get('score')}分[{g_label}]")
            summary = "；".join(parts)
            return {
                "id": f"rep_{uuid.uuid4().hex[:10]}",
                "date": date_str,
                "ts": _now_iso(),
                "course": "music",
                "session_ids": [s["id"] for s in sessions],
                "sessions": copy.deepcopy(sessions),
                "overall_score": avg_score,
                "overall_grade": overall_grade,
                "hard_gate_failed": gates,
                "highlights": highlights,
                "top_weakness": top_weakness,
                "summary_text": summary,
                "persona": "",
                "inspection_reply": "",
                "inspection_at": "",
            }

    def submit_daily_report(self, day: str | None = None, persona: str = "") -> dict | None:
        report = self.build_daily_report(day=day)
        if report is None:
            return None
        report["persona"] = str(persona or "")
        with self._lock:
            mc = self._music()
            mc["reports"].append(report)
            if len(mc["reports"]) > MAX_REPORTS:
                mc["reports"] = mc["reports"][-MAX_REPORTS:]
            self._save()
        return copy.deepcopy(report)

    def attach_inspection_reply(self, report_id: str, reply_text: str, persona: str = "") -> bool:
        text = str(reply_text or "").strip()
        if not text:
            return False
        with self._lock:
            for rep in reversed(self._music()["reports"]):
                if rep.get("id") == report_id:
                    rep["inspection_reply"] = text
                    rep["inspection_at"] = _now_iso()
                    if persona:
                        rep["persona"] = str(persona)
                    self._save()
                    return True
        return False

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
                "stage": mc["stage"],
                "tracks": copy.deepcopy(mc["tracks"]),
                "can_exam": self.can_take_stage_exam(mc["stage"]),
                "can_exam_by_stage": {str(s): self.can_take_stage_exam(s) for s in range(5)},
                "today_sessions": copy.deepcopy(today_ses),
                "today_report_submitted": any(r.get("date") == date_str for r in mc["reports"]),
                "weak_items": copy.deepcopy(mc["weak_items"]),
                "recent_sessions": copy.deepcopy(list(reversed(mc["sessions"][-20:]))),
                "reports": copy.deepcopy(list(reversed(mc["reports"][-20:]))),
                "latest_report": copy.deepcopy(latest_report),
                "latest_inspected": copy.deepcopy(latest_inspected),
            }


def get_course_store(data_dir: str) -> CourseStore:
    key = os.path.abspath(str(data_dir))
    with _STORE_LOCK:
        store = _STORES.get(key)
        if store is None:
            store = CourseStore(key)
            _STORES[key] = store
        return store
