# -*- coding: utf-8 -*-
"""高考可选学科统一基类：收拢共享状态、SRS 错题本、必背卡同步、学习画像与队列操作。"""

from __future__ import annotations

import copy
from datetime import datetime, timedelta
from typing import Any

from i18n import tr

from .gaokao_rubric import (
    exercise_answer,
    module_targets,
    planned_coverage,
    question_text,
    record_practice_result,
    restore_practice_state,
    update_module_targets,
)
from .storage import CourseSubjectStore

SRS_WRONG_INTERVALS = (1, 3, 7, 14, 30)
MAX_WRONG_BOOK = 120


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _today_str() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def _add_days(days: int) -> str:
    return (datetime.now() + timedelta(days=max(0, int(days)))).strftime("%Y-%m-%d")


class GaokaoSubjectStore(CourseSubjectStore):
    """高考六科共享基类：统一错题本 SRS、模块目标、基础模式与伴侣/教师学习画像。"""

    modules_tuple: tuple[dict[str, Any], ...] = ()
    default_module_id: str = ""
    subject_label: str = ""

    def _module_map(self) -> dict[str, dict[str, Any]]:
        return {m["id"]: m for m in self.modules_tuple}

    def get_module(self, module_id: str) -> dict[str, Any]:
        mid = str(module_id or self.default_module_id).strip().upper()
        mmap = self._module_map()
        if mid in mmap:
            return dict(mmap[mid])
        return dict(self.modules_tuple[0]) if self.modules_tuple else {"id": mid, "name": mid}

    def _current_module_id(self) -> str:
        return str(
            self._state.get("active_module_id")
            or self._state.get("selected_module")
            or self.default_module_id
        )

    def set_basic_mode(self, enabled: bool) -> dict[str, Any]:
        with self._lock:
            self._state["basic_mode"] = bool(enabled)
            self._save()
        return self.snapshot()

    def set_targets(
        self,
        *,
        difficulty: int | None = None,
        novelty: int | None = None,
        module_id: str | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            mid = self.get_module(module_id or self._current_module_id())["id"]
            d, n = update_module_targets(self._state, mid, difficulty=difficulty, novelty=novelty)
            self._state["difficulty_target"] = d
            self._state["novelty_target"] = n
            self._save()
        return self.snapshot()

    # ---- 全科 SRS 错题本 ----

    def _record_wrong_book(
        self,
        module_id: str,
        ex: dict[str, Any],
        is_correct: bool,
        *,
        user_answer: str = "",
        feedback: str = "",
    ) -> None:
        """答错自动入错题本并安排次日复刷；复刷答对推进 SRS 间隔等级。"""
        book = self._state.setdefault("wrong_book", [])
        ex_id = str(ex.get("id") or "")
        if not ex_id:
            return
        now_s = _now_iso()
        existing = next((item for item in book if item.get("id") == ex_id), None)
        if not is_correct:
            if existing is not None:
                existing["wrong_count"] = int(existing.get("wrong_count") or 1) + 1
                existing["srs_level"] = 0
                existing["next_review_day"] = _add_days(SRS_WRONG_INTERVALS[0])
                existing["mastered"] = False
                existing["last_wrong_at"] = now_s
                if user_answer:
                    existing["user_answer"] = str(user_answer)[:2000]
                if feedback:
                    existing["feedback"] = str(feedback)[:2000]
            else:
                book.append({
                    "id": ex_id,
                    "module_id": module_id,
                    "question_type": str(ex.get("question_type") or "open_ended"),
                    "stem": str(ex.get("stem") or "")[:3000],
                    "diagram_svg": str(ex.get("diagram_svg") or "")[:12000],
                    "expected_answer": exercise_answer(ex)[:2000],
                    "solution": str(ex.get("solution") or "")[:3000],
                    "user_answer": str(user_answer)[:2000],
                    "feedback": str(feedback)[:2000],
                    "wrong_count": 1,
                    "srs_level": 0,
                    "next_review_day": _add_days(SRS_WRONG_INTERVALS[0]),
                    "mastered": False,
                    "last_wrong_at": now_s,
                })
                if len(book) > MAX_WRONG_BOOK:
                    del book[:-MAX_WRONG_BOOK]
        elif existing is not None:
            lvl = min(len(SRS_WRONG_INTERVALS) - 1, int(existing.get("srs_level") or 0) + 1)
            existing["srs_level"] = lvl
            existing["next_review_day"] = _add_days(SRS_WRONG_INTERVALS[lvl])
            existing["mastered"] = lvl >= len(SRS_WRONG_INTERVALS) - 1
            existing["last_reviewed_at"] = now_s

    def due_wrong_items(self, module_id: str | None = None, limit: int = 10) -> list[dict[str, Any]]:
        today = _today_str()
        with self._lock:
            out = []
            for item in self._state.get("wrong_book") or []:
                if not isinstance(item, dict) or item.get("mastered"):
                    continue
                if module_id and item.get("module_id") != module_id:
                    continue
                if str(item.get("next_review_day") or "") <= today:
                    out.append(copy.deepcopy(item))
            out.sort(key=lambda x: (-int(x.get("wrong_count") or 1), str(x.get("next_review_day") or "")))
            return out[: max(1, int(limit))]

    def resolve_wrong_item(self, ex_id: str) -> bool:
        target = str(ex_id or "").strip()
        if not target:
            return False
        with self._lock:
            book = self._state.setdefault("wrong_book", [])
            for item in book:
                if item.get("id") == target:
                    item["mastered"] = True
                    item["srs_level"] = len(SRS_WRONG_INTERVALS) - 1
                    item["last_reviewed_at"] = _now_iso()
                    self._save()
                    return True
        return False

    def learner_summary_text(self) -> str:
        """为授课教师与伴侣提供该高考学科的实时学习画像摘要。"""
        with self._lock:
            mid = self._current_module_id()
            mod = self.get_module(mid)
            d, n = module_targets(self._state, mid)
            hist = list(self._state.get("history") or [])
            total = len(hist)
            correct = sum(1 for h in hist if h.get("is_correct"))
            mod_hist = [h for h in hist if h.get("module_id") == mid]
            mod_ok = sum(1 for h in mod_hist if h.get("is_correct"))
            mem_cnt = len(self._state.get("memorized_ids") or [])
            due_wrong = [
                w for w in (self._state.get("wrong_book") or [])
                if isinstance(w, dict) and not w.get("mastered") and str(w.get("next_review_day") or "") <= _today_str()
            ]
            lines = [
                f"当前模块：{mid}《{mod.get('name', mid)}》（难度目标 {d} / 创新度 {n}{'，基础扫盲模式' if self._state.get('basic_mode') else ''}）",
                f"累计做题：{total} 题（正确 {correct}，正确率 {round(correct * 100 / total)}%）" if total else "累计做题：0 题（刚开始练习）",
            ]
            if mod_hist:
                lines.append(f"本模块已练：{len(mod_hist)} 题（正确 {mod_ok}）")
            if mem_cnt:
                lines.append(f"已标记掌握必背/结论条目：{mem_cnt} 条")
            if due_wrong:
                stems = "；".join(question_text(w)[:40] for w in due_wrong[:2])
                lines.append(f"到期错题待复刷：{len(due_wrong)} 道（如：{stems}）")
            return "\n".join(lines)


class GaokaoListSubjectStore(GaokaoSubjectStore):
    """列表式练习的高考学科基类（化学 / 生物 / 高考英语）。"""

    memory_id_prefix: str = "gmem"
    memory_title_prefix: str = "必背条目"
    memory_pitfall: str = ""
    not_found_label: str = "题目"

    def _default_state(self) -> dict[str, Any]:
        return {
            "active_module_id": self.default_module_id,
            "difficulty_target": 25,
            "novelty_target": 20,
            "module_targets": {},
            "basic_mode": False,
            "basic_coverage": {},
            "index_items": {},
            "memorized_ids": [],
            "exercises": {},
            "history": [],
            "wrong_book": [],
            "disputes": [],
        }

    def _normalize_state(self, raw: dict[str, Any]) -> dict[str, Any]:
        base = self._default_state()
        if isinstance(raw, dict):
            base.update(copy.deepcopy(raw))
            if not isinstance(base.get("history"), list):
                base["history"] = []
            else:
                base["history"] = base["history"][-200:]
            if not isinstance(base.get("wrong_book"), list):
                base["wrong_book"] = []
            else:
                base["wrong_book"] = base["wrong_book"][-MAX_WRONG_BOOK:]
            if not isinstance(base.get("disputes"), list):
                base["disputes"] = []
            else:
                base["disputes"] = base["disputes"][-100:]
            restore_practice_state(base, raw)
        self._ensure_builtin_memory_cards(base)
        return base

    def _ensure_builtin_memory_cards(self, state: dict[str, Any]) -> None:
        idx_map = state.setdefault("index_items", {})
        for mod in self.modules_tuple:
            mid = mod["id"]
            items = idx_map.setdefault(mid, [])
            by_id = {it.get("id"): it for it in items if isinstance(it, dict) and it.get("id")}
            by_title = {it.get("title"): it for it in items if isinstance(it, dict) and it.get("title")}
            for i, tip in enumerate(mod.get("must_memorize") or [], 1):
                cid = f"{self.memory_id_prefix}_{mid}_{i}"
                title = f"{self.memory_title_prefix} {i}"
                existing = by_id.get(cid) or by_title.get(title)
                if existing is not None:
                    if existing.get("builtin"):
                        existing["summary"] = tip
                        if self.memory_pitfall:
                            existing["pitfall"] = self.memory_pitfall
                else:
                    items.append({
                        "id": cid,
                        "kind": "memory",
                        "title": title,
                        "summary": tip,
                        "pitfall": self.memory_pitfall,
                        "builtin": True,
                    })

    def set_active_module(self, module_id: str) -> dict[str, Any]:
        with self._lock:
            mod = self.get_module(module_id)
            self._state["active_module_id"] = mod["id"]
            self._save()
            return mod

    def set_module(self, module_id: str) -> dict[str, Any]:
        """兼容统一 set_module 调用约定。"""
        self.set_active_module(module_id)
        return self.snapshot()

    def toggle_memorized(self, item_id: str) -> dict[str, Any]:
        with self._lock:
            iid = str(item_id or "").strip()
            mem = list(self._state.get("memorized_ids") or [])
            if iid in mem:
                mem.remove(iid)
                memorized = False
            elif iid:
                mem.append(iid)
                memorized = True
            else:
                memorized = False
            self._state["memorized_ids"] = mem
            self._save()
            return {"item_id": iid, "memorized": memorized}

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            active_id = self._state.get("active_module_id") or self.default_module_id
            mem_set = set(self._state.get("memorized_ids") or [])
            hist = list(self._state.get("history") or [])
            modules = []
            for m in self.modules_tuple:
                mid = m["id"]
                items = list((self._state.get("index_items") or {}).get(mid) or [])
                exs = list((self._state.get("exercises") or {}).get(mid) or [])
                mem_total = sum(1 for it in items if it.get("kind") == "memory")
                mem_done = sum(1 for it in items if it.get("kind") == "memory" and it.get("id") in mem_set)
                modules.append({
                    **m,
                    "index_count": len(items),
                    "exercise_count": len(exs),
                    "done_count": sum(1 for e in exs if e.get("teacher_confirmed") or e.get("status") == "passed"),
                    "memory_total": mem_total,
                    "memory_done": mem_done,
                })
            cur_d, cur_n = module_targets(self._state, active_id)
            cur_exs = list((self._state.get("exercises") or {}).get(active_id) or [])
            total = len(hist)
            correct = sum(1 for h in hist if h.get("is_correct"))
            today = _today_str()
            wbook = [w for w in (self._state.get("wrong_book") or []) if isinstance(w, dict) and not w.get("mastered")]
            due_cnt = sum(1 for w in wbook if str(w.get("next_review_day") or "") <= today)
            return {
                "active_module_id": active_id,
                "selected_module": active_id,
                "active_module": self.get_module(active_id),
                "difficulty_target": cur_d,
                "novelty_target": cur_n,
                "module_targets": copy.deepcopy(self._state.get("module_targets") or {}),
                "basic_mode": bool(self._state.get("basic_mode", False)),
                "basic_coverage": dict(self._state.get("basic_coverage") or {}),
                "modules": modules,
                "index_items": copy.deepcopy((self._state.get("index_items") or {}).get(active_id) or []),
                "memorized_ids": list(mem_set),
                "exercises": copy.deepcopy(cur_exs),
                "current_exercise": copy.deepcopy(cur_exs[0]) if cur_exs else None,
                "exercise_queue": copy.deepcopy((self._state.get("exercise_queue") or {}).get(active_id) or []),
                "disputes": copy.deepcopy((self._state.get("disputes") or [])[-20:]),
                "stats": {
                    "total": total,
                    "correct": correct,
                    "accuracy": round(correct * 100 / total, 1) if total else 0.0,
                    "wrong_book_count": len(wbook),
                    "wrong_book_due": due_cnt,
                },
                "wrong_book": copy.deepcopy(wbook[-20:]),
            }

    def next_exercise(self, module_id: str) -> dict[str, Any] | None:
        mid = self.get_module(module_id)["id"]
        with self._lock:
            q = (self._state.get("exercise_queue") or {}).get(mid) or []
            if not q:
                return None
            nxt = q.pop(0)
            exs = self._state.setdefault("exercises", {}).setdefault(mid, [])
            exs.insert(0, nxt)
            self._state["exercises"][mid] = exs[:30]
            self._save()
            return copy.deepcopy(nxt)

    def confirm_exercise(self, module_id: str, exercise_id: str = "") -> dict[str, Any] | None:
        mid = self.get_module(module_id)["id"]
        with self._lock:
            exs = (self._state.get("exercises") or {}).get(mid) or []
            if not exs or not isinstance(exs[0], dict):
                return None
            ex = next((e for e in exs if e.get("id") == exercise_id), None) if exercise_id else exs[0]
            if not ex:
                return None
            record_practice_result(self._state, mid, ex, True)
            self._record_wrong_book(mid, ex, True)
            ex["teacher_confirmed"] = True
            self._save()
            return copy.deepcopy(ex)

    def dispute_exercise(self, module_id: str) -> dict[str, Any]:
        mid = self.get_module(module_id)["id"]
        with self._lock:
            exs = (self._state.get("exercises") or {}).get(mid) or []
            if not exs:
                raise ValueError(f"当前模块暂无可标记异议的{self.not_found_label}。")
            exs[0]["disputed"] = True
            self._state.setdefault("disputes", []).append({
                "module_id": mid,
                "exercise_id": exs[0].get("id", ""),
                "ts": _now_iso(),
            })
            self._state["disputes"] = self._state["disputes"][-100:]
            for h in self._state.get("history") or []:
                if h.get("id") == exs[0].get("id"):
                    h["disputed"] = True
            self._save()
            return copy.deepcopy(exs[0])


class GaokaoSingleSubjectStore(GaokaoSubjectStore):
    """单题槽位式高考学科基类（高考数学 / 高考物理 / 高考语文）。"""

    def _normalize_wrong_book(self, st: dict[str, Any], raw: dict[str, Any]) -> None:
        wb = raw.get("wrong_book") if isinstance(raw, dict) else None
        st["wrong_book"] = copy.deepcopy(wb[-MAX_WRONG_BOOK:]) if isinstance(wb, list) else []

    def _wrong_book_stats(self) -> tuple[int, int, list[dict[str, Any]]]:
        today = _today_str()
        wbook = [w for w in (self._state.get("wrong_book") or []) if isinstance(w, dict) and not w.get("mastered")]
        due_cnt = sum(1 for w in wbook if str(w.get("next_review_day") or "") <= today)
        return len(wbook), due_cnt, copy.deepcopy(wbook[-20:])

    def next_exercise(self, module_id: str) -> dict[str, Any] | None:
        mid = self.get_module(module_id)["id"]
        with self._lock:
            q = (self._state.get("exercise_queue") or {}).get(mid) or []
            if not q:
                return None
            nxt = q.pop(0)
            self._state["exercises"][mid] = nxt
            self._save()
            return copy.deepcopy(nxt)

    def confirm_exercise(self, module_id: str, exercise_id: str = "") -> dict[str, Any] | None:
        mid = self.get_module(module_id)["id"]
        with self._lock:
            ex = self._state["exercises"].get(mid)
            if not ex or (exercise_id and ex.get("id") != exercise_id):
                return None
            record_practice_result(self._state, mid, ex, True)
            self._record_wrong_book(mid, ex, True)
            ex["teacher_confirmed"] = True
            self._save()
            return copy.deepcopy(ex)

    def dispute_exercise(self, module_id: str) -> dict[str, Any]:
        mid = self.get_module(module_id)["id"]
        with self._lock:
            ex = self._state["exercises"].get(mid)
            if not ex:
                raise ValueError("没有可标记异议的题目。")
            ex["disputed"] = True
            for h in self._state.get("history") or []:
                if h.get("id") == ex.get("id"):
                    h["disputed"] = True
            self._save()
            return copy.deepcopy(ex)
