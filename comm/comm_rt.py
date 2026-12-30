# -*- coding: utf-8 -*-
"""日程跟随 (实时) / 亲密关系的条件与告白 / 主动消息的触发. MECHANICS 24.15 / 24.16 / 24.18.

从 comm.py 拆出来 (MECHANICS 24); 状态仍然全在 Comm 实例的 self 上, 这里只有方法.
comm.py 的 `class Comm` 继承这个 mixin, 外面看到的还是同一个类.
"""

import json
import os
import random
import re
import shutil
import threading
import time
import zlib
from datetime import datetime, timedelta

import ai_assist
import config
import i18n
from i18n import tr
import routine
from comm import comm_readme
from comm.comm_rules import condition_rules
from comm.comm_const import *
from comm.comm_schedule import PROACTIVE_P, seg_kind, seg_detail, schedule_entries, schedule_loops, loop_entries, schedule_segments, pro_pct, persona_probs
from comm.comm_reply import CUT_DEFAULT_MIN, CUT_MAX_MIN, HALFWIDTH_SYMBOLS, NET_DEFAULT_MIN, NET_MAX_MIN, WAIT_MAX_MIN, _BRACKET_RE, _CUT_N_RE, _CUT_RE, _EMPTY_WRAP_RE, _NET_RE, _WAIT_RE, clean_reply, cut_minutes, net_minutes, to_halfwidth
from comm.comm_builtin import BUILTIN_PERSONAS, DEFAULT_PERSONA, DEFAULT_BACKGROUND, DEFAULT_ROUTINE, ASSISTANT_PERSONA, ASSISTANT_DETAIL_LINE, BACKGROUND_LEGACIES, ASSISTANT_SLEEP_LINE, ASSISTANT_TITLE
from comm.comm_prompt import REFUSE, SHIFT_TAG, MSGS_TAG, THINK_LONG, THINK_WORDS, THINK_TIME_RE, think_text_reason, JOINT_RULE, rest_function_text, prefix_prompt
from comm.comm_persona import SHIFT_LO, SHIFT_HI, SHIFT_KEEP, MAX_PERSONA, MEM_MAX, PERSONA_EXT, readme_text, pid_of, love_norm, love_line, shift_norm, shift_pairs, hm_text, shift_line, mem_fields, seed_builtin, ensure_personas, list_personas, persona_title, uses_prefix, system_head, PERSONA_HEAD, persona_system, persona_labels, read_persona, COMPANION_SEP, companion_base, is_companion_name, companion_files, companions_of, routine_name_of, read_routine, read_persona_full, read_persona_rules, import_persona
from comm.comm_util import (OIT_TAG, COND_TAG, WEEKDAY, MAX_MSG_CHARS, HISTORY_SENT, HISTORY_STEP, HISTORY_CHARS,
                       is_refusal, stamp, urlsplit_host, info_tags, joint_answer, _joint_time, clip_message,
                       cache_layout, oit_text, first_turn, api_messages, sanitize_mem)


class RtMixin:
    def _rt_joint_t(self):
        """联合行动之后休息结束的时刻 (循环里的"立即开始专注"用); 没有 = None."""
        j = self._joint()
        if j.get("state") != "rest" or j.get("scheduled_reward"):
            return None
        try:
            return _joint_time(j["rest_until"])
        except (KeyError, TypeError, ValueError):
            return None

    def _rt_segs(self, a, b, rt=None, seed=None, joint=True) -> list:
        """[a, b) 里对方的日程段 (带当天波动; 现在聊的对象还会套上联合行动之后的重算)."""
        rt = rt or self._rt
        if not rt:
            return []
        seed = seed or self.pid
        t = self._rt_joint_t() if joint and rt is self._rt else None
        if any(pid_of(name) == seed for name in (self.persona_name(), *list_personas(self.personas))):
            st = self._rt_store_get() if seed == self.pid else None
            records = {rec["id"]: rec for rec in st.joint} if st else {}
            j = self.cfg.get("joint") or {}
            for rec in j.get("rest_history", []):
                if isinstance(rec, dict) and rec.get("pid") == seed and rec.get("id"):
                    records[rec["id"]] = rec
            busy = []
            if j.get("pid") == seed:
                rec = self._rt_joint_entry(j)
                if rec and rec.get("scheduled_reward") is not None:
                    records[rec["id"]] = rec
                if j.get("state") == "run":
                    try:
                        busy.append((_joint_time(j["began"]), _joint_time(j["until"])))
                    except (KeyError, TypeError, ValueError):
                        pass
            extra_awards = []
            try:
                from comm.comm_persona import tired_break_awards
                st_cfg = self.cfg if seed == self.pid else self._state_of(seed)
                extra_awards = tired_break_awards((st_cfg or {}).get("tired_break"))
            except Exception:
                extra_awards = []
            segs = routine.reward_plan(rt, a, b, seed, self.now(), records.values(), busy, extra_awards)
            return routine.shift_for_joint(segs, t, self.now()) if t else segs
        if t is None:
            return routine.plan_between(rt, a, b, seed)
        segs = routine.shift_for_joint(routine.plan_between(rt, a - timedelta(hours=12), b + timedelta(hours=12), seed), t, self.now())
        return [s for s in segs if s["end"] > a and s["start"] < b]

    def _rt_note(self, now, rt=None, pid=None) -> str:
        """给模型看的此刻状态 (OIT 按日程实时算出, 用户看不到): 状态 + 已经持续多久 + 下一段是专注 / 睡眠且 5 分钟内开始的话提前说一声 + 这一轮循环的开始时间与每轮专注时间."""
        rt = rt or self._rt
        if not rt:
            return ""
        seed = pid or self.pid
        active = pid is None or pid == self.pid
        segs = self._rt_segs(now - timedelta(hours=14), now + timedelta(hours=2), rt, seed, joint=active)
        cur = routine.status_in(segs, now)
        if active:
            j = self._joint_status(now)
            if j:
                cur = {"kind": j["kind"], "label": "联合行动", "start": j["begin"], "end": j["end"], "loop": None, "gap": False}
        if not cur:
            return ""
        out = (f"(OIT 系统提供, 用户看不到) 你此刻的状态 (OIT 按你的日程实时算出, 以此为准, 不要自己推算): "
               f"{tr(STATUS_TEXT.get(cur['kind'], '空闲'))}, 从 {cur['start']:%H:%M} 开始, 已经 {max(0, int((now - cur['start']).total_seconds() // 60))} 分钟.")
        if cur.get("loop") is not None:
            same = [x for x in segs if x.get("loop") == cur["loop"] and abs((x["start"] - cur["start"]).total_seconds()) < 12 * 3600]
            if same:
                nr = max((x.get("fm") or 0) for x in same) or (cur.get("n") or 100)       # 1.0.400: 循环里最后一轮的专注会提前结束, 每轮专注按实际排出来的算 (不是写的 100)
                out += f" 你所在的循环 {min(x['start'] for x in same):%H:%M} 开始, 每轮专注 {nr:g} 分钟."
                fm = cur.get("fm") or 0
                if fm and fm < nr - 0.5:
                    out += f" (这一轮的专注提前结束了, 只有 {fm:g} 分钟)"
        nxt = next((s for s in segs if s["start"] >= cur["end"] and s["kind"] in ("focus", "sleep")), None)
        if nxt and (nxt["start"] - now).total_seconds() <= 5 * 60:
            out += f" 你的{STATUS_TEXT[nxt['kind']].rstrip('中')}将在 {nxt['start']:%H:%M} 开始 (约 {max(1, round((nxt['start'] - now).total_seconds() / 60))} 分钟后)."
        return oit_text(out)

    def _rt_store_get(self):
        """现在聊的对象实际发生过的数据 (没有日程文件 = None)."""
        if not self._rt or not self.pid:
            return None
        st = self._rt_store
        if st is None or st.seed != self.pid:
            st = self._rt_store = routine.Store(os.path.join(self.dir, f"routine_{self.pid}.json"), self._rt, self.pid)
        st.r = self._rt
        return st

    def _rt_msgs(self, a, b) -> int:
        lo, hi = int(a.timestamp() * 1000), int(b.timestamp() * 1000)
        return sum(1 for m in self.messages if m.get("role") == "me" and lo <= int(m.get("ts") or 0) < hi)

    def _rt_fine(self, t) -> bool:
        """这个整点 t 开始的一小时里有没有带细化规范的联合行动 (整点记录改成每 30 分钟一格)."""
        j = self._joint()
        if j.get("state") not in ("run", "rest") or "fine" not in (j.get("terms") or []):
            return False
        try:
            a = _joint_time(j["began"])
            b = _joint_time(j.get("ended") or j["until"])
        except (KeyError, TypeError, ValueError):
            return False
        return a < t + timedelta(hours=1) and t < b

    def _rt_sync_safe(self):
        """联合行动的状态要变了 (开始 / 结束 / 休息结束): 先把对方的时间线补到现在, 之前的时间才按旧的状态记."""
        if not self._rt:
            return
        try:
            self._rt_sync()
        except Exception as e:      # noqa: BLE001
            self.log(f"ROUTINE sync FAIL {type(e).__name__}: {e}")

    def _rt_sync(self, now=None):
        """把对方的数据补到现在 (时间线 + 整点记录), 存盘. 好几天没调用时, 缺的部分按日程规则补齐."""
        st = self._rt_store_get()
        if not st:
            return None
        now = now or self.now()
        with self._rt_lock:
            self._rt_joint_record(st)
            j = self._joint_status(now)
            ov = (j["kind"], "空闲" if j["kind"] == "idle" else j["label"], j["begin"]) if j else None      # 联合行动里的空闲记成"空闲" (不是"联合行动"); begin: 只覆盖联合行动开始之后的时间
            st.fill_timeline(now, lambda a, b: self._rt_segs(a, b), ov)
            st.fill_cells(now, self._rt_msgs, self._rt_fine)
            if st.dirty:
                st.dirty = False
                self._write_async(st.path, st.payload())
        return st

    def _rt_joint_record(self, st):
        """和用户一起顺利完成的联合行动 (state=rest, result=completed): 把这次真实的合约 (词条 / 等级 / 结束时间) 记进对方的合约记录.
        联合行动的状态会随设备同步, 所以哪台设备都能记; 失败 / 提前终止的不算"顺利完成"."""
        rec = self._rt_joint_entry(self._joint())
        if rec:
            st.add_joint(rec)

    @staticmethod
    def _rt_joint_entry(j):
        if j.get("state") != "rest" or (j.get("result") != "completed" and not j.get("scheduled_reward")):
            return
        import contract as C
        terms = C.clean_terms(j.get("terms") or [])
        ended = j.get("ended")
        if not ended:
            return
        lv = C.level_of(terms)
        rec = {"id": str(j.get("cid") or j.get("id") or ended), "result": j.get("result"), "end": str(ended)[:19], "level": lv,
               "orig_level": lv, "orig": list(terms), "terms": list(terms), "rand": []}
        if j.get("scheduled_reward"):
            rec.update(began=j.get("began"), rest_until=j.get("rest_until"), scheduled_reward=j.get("rest_s") or 0)
        return rec

    def _cond_days(self, refresh: bool = True) -> dict:
        """{日期: [专注秒, 空闲秒]}: 每次重算最近 7 天，更早的用已有日账。"""
        now = self.now()
        days = {k: list(v) for k, v in (self.cfg.get("cond_days") or {}).items() if isinstance(v, (list, tuple)) and len(v) == 2}
        if refresh:
            for i in range(7):
                d = (now - timedelta(days=i)).date()
                try:
                    v = self.user_day_fn(d)
                except Exception:       # noqa: BLE001
                    v = None
                if v:
                    days[f"{d:%Y-%m-%d}"] = [int(v[0]), int(v[1])]
        keep = {f"{(now - timedelta(days=i)).date():%Y-%m-%d}" for i in range(COND_KEEP_DAYS)}
        days = {k: v for k, v in days.items() if k in keep}
        if refresh and days != (self.cfg.get("cond_days") or {}):
            self.cfg["cond_days"] = days
            self.save_cfg()
        return days

    def _cond_tick(self):
        if time.monotonic() < self._cond_next:
            return
        self._cond_next = time.monotonic() + 3600
        try:
            self._cond_days()
        except Exception as e:      # noqa: BLE001
            self.log(f"COND ledger FAIL {type(e).__name__}: {e}")

    def msg_total(self) -> int:
        """现在聊的这个对象互相发过多少条信息: 本地只存最近 KEEP 条, 更早被砍掉的记在 msg_gone 里 (清空聊天归零)."""
        return int(self.cfg.get("msg_gone") or 0) + sum(1 for m in self.messages if m.get("role") in ("me", "ai") and not m.get("hold"))

    def msg_total_for(self, persona_name: str) -> int:
        """查询任意人设与用户的累计聊天消息条数（分条发送按气泡条数统计，兼容历史里程碑）。"""
        if not persona_name:
            return 0
        if persona_name == self.persona_name():
            return max(self.msg_total(), max(self.cfg.get("mem_fixed") or [0]))
        pid = pid_of(persona_name)
        st = self._state_of(pid) if hasattr(self, "_state_of") else {}
        msgs = st.get("messages") or []
        total = max(0, int(st.get("msg_gone") or 0)) + sum(
            1 for m in msgs if isinstance(m, dict) and m.get("role") in ("me", "ai") and not m.get("hold")
        )
        return max(total, max(st.get("mem_fixed") or [0]))

    def condition_state(self, strict: bool = False) -> list:
        """[(编号, 说明, 当前进度, 要求, 满足了吗)]: 文件声明的条件全部用用户真实数据判定，strict 读取主动告白组。"""
        parsed = condition_rules(read_persona_rules(self.personas, self.persona_name()), strict)
        if parsed is None:
            return [("!", tr("条件模板缺失或格式错误"), "", "", False)]
        values, enabled = parsed
        P = dict(joint_days=1, joint_lv=0, joint_n=0, study_days=1, study_h=0.0,
                 idle_h=0.0, msgs=0, today_h=0.0, contract_breaks=0,
                 sleep_range=0.0, short_focus=0, idle_days=0)
        P.update(values)
        now = self.now()
        today = now.date()
        # I. 共同完成的合约 (只有带日程文件的人设记得到)
        joint_n = 0
        st = None
        if self._rt:
            try:
                st = self._rt_sync(now)
            except Exception:       # noqa: BLE001
                st = None
        if st:
            floor = datetime.combine(today - timedelta(days=P["joint_days"] - 1), datetime.min.time())
            for x in st.joint:
                try:
                    end = datetime.fromisoformat(str(x["end"]))
                except (KeyError, ValueError):
                    continue
                if floor <= end <= now and int(x.get("level") or 0) >= P["joint_lv"]:
                    joint_n += 1
        # II / IV. 用户的专注 / 空闲
        days = self._cond_days()
        span = [f"{(now - timedelta(days=i)).date():%Y-%m-%d}" for i in range(P["study_days"])]
        got = [days[k] for k in span if k in days]
        study_h = sum(v[0] for v in got) / 3600.0
        idle_h = sum(v[1] for v in got) / 3600.0
        today_h = (days.get(f"{today:%Y-%m-%d}") or [0, 0])[0] / 3600.0
        # III. 信息条数 (总数, 不只是现在存着的)
        msgs = self.msg_total()
        fixed_total = max(mem_fields(self._active_state())["mem_fixed"], default=0)
        msg_progress = f"{msgs} 条" if msgs >= fixed_total else f"至少 {fixed_total} 条 (系统固定达成记录)"
        # V. 特殊空闲时段
        special = False
        if self._rt:
            try:
                segs = self._rt_segs(now - timedelta(hours=14), now + timedelta(hours=2), self._rt, self.pid, joint=True)
                cur = routine.status_in(segs, now)
                special = bool(cur) and routine.seg_class(cur) == "special"
            except Exception:       # noqa: BLE001
                special = False
        objective = {}
        try:
            if set(enabled) & {"sleep_range", "short_focus", "idle_days"}:
                objective = self.user_objective_fn(now) or {}
        except Exception as e:      # noqa: BLE001
            self.log(f"COND objective FAIL {type(e).__name__}: {e}")
        events = {}
        try:
            for rec in self.contract_history_fn() or []:
                if not isinstance(rec, dict) or rec.get("joint"):
                    continue
                stamp = rec.get("end") or rec.get("start")
                try:
                    at = datetime.fromisoformat(str(stamp))
                except (TypeError, ValueError):
                    continue
                event_id = str(rec.get("id") or f"ordinary:{stamp}")
                events["ordinary:" + event_id] = (at, rec.get("result") != "completed")
        except Exception as e:      # noqa: BLE001
            self.log(f"COND contracts FAIL {type(e).__name__}: {e}")
            events = {}
        joint = self.cfg.get("joint") or {}
        for collection, default_result in (("action_history", "failed"), ("rest_history", "completed")):
            for rec in joint.get(collection, []):
                if not isinstance(rec, dict):
                    continue
                stamp = rec.get("end") or rec.get("ended") or rec.get("at")
                try:
                    at = datetime.fromisoformat(str(stamp))
                except (TypeError, ValueError):
                    continue
                event_id = str(rec.get("cid") or rec.get("id") or stamp)
                result = str(rec.get("result") or default_result)
                events[f"joint:{event_id}"] = (at, result != "completed")
        for rec in joint.get("miss_history", []):
            if not isinstance(rec, dict):
                continue
            stamp = rec.get("at") or rec.get("start")
            try:
                at = datetime.fromisoformat(str(stamp))
            except (TypeError, ValueError):
                continue
            events[f"joint:{rec.get('id')}"] = (at, True)
        records = sorted((event for event in events.values() if event[0] <= now), key=lambda entry: entry[0])[-30:]
        objective["contract_breaks"] = sum(failed for _at, failed in records) if len(records) == 30 else None

        def objective_row(number, key, desc, unit, threshold):
            value = objective.get(key)
            if value is None:
                cur = "记录不足，不能判定"
                ok = False
            elif unit == "小时":
                cur = f"{float(value):.1f} 小时"
                ok = float(value) <= threshold
            else:
                cur = f"{int(value)} {unit}"
                ok = int(value) <= threshold
            return (number, desc, cur, f"≤ {threshold:g} {unit}", ok)

        course_cur, course_ok = "记录不足，不能判定", False
        if "courses" in enabled:
            try:
                from course.course_store import get_course_store
                cres = get_course_store(self.dir).all_courses_completed()
                parts = [f"{info['label']}{'已通过' if info['passed'] else '未通过'}" for info in cres["courses"].values()]
                course_cur = f"{'、'.join(parts)}（已通过 {cres['passed_count']}/{cres['total_count']} 门）"
                course_ok = bool(cres["passed"])
            except Exception as e:      # noqa: BLE001
                self.log(f"COND courses FAIL {type(e).__name__}: {e}")

        rows = [
            ("I", f"包括今天在内的前 {P['joint_days']} 天, 你与用户共同完成难度>={P['joint_lv']}的合约", f"{joint_n} 场", f"{P['joint_n']} 场", joint_n >= P["joint_n"]),
            ("II", f"用户在包括今天在内的前 {P['study_days']} 天, 专注时间>={P['study_h']:g}h 并且空闲时间<={P['idle_h']:g}h",
             f"专注 {study_h:.1f}h, 空闲 {idle_h:.1f}h (OIT 只记录了其中 {len(got)} / {P['study_days']} 天)",
             f"专注>={P['study_h']:g}h, 空闲<={P['idle_h']:g}h", study_h >= P["study_h"] and idle_h <= P["idle_h"]),
            ("III", "你与用户互相发送的信息", msg_progress, f"{P['msgs']} 条", max(msgs, fixed_total) >= P["msgs"]),
            ("IV", "用户今天的专注时长", f"{today_h:.1f}h", f"{P['today_h']:g}h", today_h >= P["today_h"]),
            ("V", "现在是特殊空闲时段", "是" if special else "不是", "是", special),
            objective_row("VI", "contract_breaks", "近30次普通合约与联合行动记录中的中途中断/爽约", "次", P["contract_breaks"]),
            objective_row("VII", "sleep_range", "近30天有效睡眠记录的每日总时长极差", "小时", P["sleep_range"]),
            objective_row("VIII", "short_focus", "近30天有效时长少于40分钟的专注次数", "次", P["short_focus"]),
            objective_row("IX", "idle_days", "近30天连续4小时及以上无计划/无记录闲置的天数", "天", P["idle_days"]),
            ("X", "所有长期课程均全部通过", course_cur, "全部课程通过 Stage 4 考核", course_ok),
        ]

        keys = dict(joint="I", study="II", messages="III", today="IV", period="V",
                    contract_breaks="VI", sleep_range="VII", short_focus="VIII", idle_days="IX",
                    courses="X")
        return [row for row in rows if row[0] in {keys[k] for k in enabled}]

    def messages_text(self) -> str:
        """对方输入 [messages] 得到的: 它和用户的聊天记录数 (OIT 统计, 和 [condition] III 数的是同一个数)."""
        fixed = mem_fields(self._active_state())["mem_fixed"]
        reached = f" 系统固定达成记录: 已达到的消息数量门槛为 {', '.join(map(str, fixed))} 条, 这些条件始终有效." if fixed else ""
        return (f"(OIT 系统提供, 用户看不到) 你和用户的聊天记录数: 共 {self.msg_total()} 条 (双方互相发送的信息总数, 由 OIT 统计, 以此为准, 不要自己数也不要编造)." + reached)

    def state_text(self, ctx=None) -> str:
        """每次调用自动附加的: 它此刻的日程状态 (这一段的性质 + 结束时间), OIT 按日程实时算; 用户看不到."""
        now = self.now()
        s = self.other_status(now, ctx)
        if not s:
            return "(OIT 系统提供, 用户看不到) 你现在没有日程 (或不在任何一段里), 按空闲处理, 没有确定的结束时间."
        kind = s.get("kind") or "idle"
        label = str(s.get("label") or "").strip()
        detail = str(s.get("detail") or "").strip()
        name = f"{label}({detail})" if detail else label
        base = tr(STATUS_TEXT.get(kind, "空闲")).rstrip("中")
        if s.get("joint"):
            nature = f"联合行动 · {base}"               # 合约的同步阶段: 跟着用户的计时器走
        elif kind == "idle":
            # 特殊空闲: 只按"空闲"告诉模型, 免得它在聊天里把"特殊"两个字说出来
            nature = base if routine.seg_class(s) == "special" else (name or base)
        elif kind == "special":
            nature = base                              # 同上: 只当空闲
        else:
            nature = f"{base}({name})" if name and name != base else base
        begin, end = s.get("begin"), s.get("end")
        out = ("(OIT 系统提供, 用户看不到) 你此刻的日程状态 (OIT 按你的日程实时算出, 以此为准, 不要自己推算, 也不要编造): "
               + nature)
        if begin:
            out += f", 从 {begin:%H:%M} 开始"
        if end:
            out += f", 到 {end:%H:%M} 结束 (还剩 {max(0, int((end - now).total_seconds() // 60))} 分钟)"
        else:
            out += ", 没有确定的结束时间"
        return out + "."

    def condition_text(self) -> str:
        rows = self.condition_state()
        lines = [f"{k}.{desc}: 当前 {cur}, 要求 {need}, {'已满足' if ok else '未满足'}" for k, desc, cur, need, ok in rows]
        return ("(OIT 系统提供, 用户看不到) 条件判定结果 (OIT 按用户的真实数据算出, 以此为准, 不要自己推算, 也不要编造数字):\n"
                + "\n".join(lines) + f"\n结论: {'全部条件满足' if all(r[4] for r in rows) else '没有全部满足'}.")

    def love(self) -> dict:
        return love_norm(self.cfg.get("love"))

    def related(self) -> bool:
        """当前人设是否已经确立亲密关系（且仅主人设生效）。"""
        return bool(self.love()["rel"])

    def effective_related(self, name: str = None) -> bool:
        """生效的亲密关系状态：仅主人设才启用亲密关系系统效果与专属张力。"""
        target = self.persona_name() if name is None else str(name or "")
        if not target or (hasattr(self, "is_primary_persona") and not self.is_primary_persona(target)):
            return False
        if target == self.persona_name():
            return self.related()
        st = self._state_of(pid_of(target))
        return bool(love_norm((st or {}).get("love"))["rel"])

    def love_invite(self) -> bool:
        """对方告白了、等用户点 接受 / 拒绝 (聊天页上显示两个按钮)；非主人设不显示。"""
        if hasattr(self, "is_primary_persona") and not self.is_primary_persona():
            return False
        d = self.love()
        return bool(d["inv"]) and not d["rel"]

    def _love_set(self, **kw):
        d = self.love()
        d.update(kw)
        d["ts"] = max(self._ms(), d["ts"] + 1)
        self.cfg["love"] = love_norm(d)

    def _love_confirm(self, by: str):
        """亲密关系确立了 (by = user: 用户提出、对方 [accept]; ai: 对方告白、用户接受): 记入系统, 同步给别的设备."""
        if (hasattr(self, "is_primary_persona") and not self.is_primary_persona()) or self.related() or self.offense_blocked():
            return
        self._love_set(rel=self._ms(), by=by, inv=0)
        if hasattr(self, "room_store"):
            self.room_store.grant_relationship_clothing(self.persona_name())
        self.log(f"LOVE 亲密关系确立 (by {by})")
        self.save_chat()
        self._changed()
        self._push()

    def _love_unmark(self):
        key = getattr(self, "_love_key", "")
        if key:
            self.cfg["pro_key"] = "|".join(k for k in str(self.cfg.get("pro_key") or "").split("|") if k and k != key)
            self._love_key = ""

    def _love_check(self, now, segs, done) -> bool:
        """每次进入特殊空闲段 (有日程文件的人设): 按文件 [condition:strict] 判定; 全部通过 → 让对方向用户告白, 用户在聊天页上选 接受 / 拒绝. 返回 True = 发起了."""
        if hasattr(self, "is_primary_persona") and not self.is_primary_persona():
            return False
        d = self.love()
        if d["rel"] or d["inv"] or self._ms() < d["no"] or self.offense_blocked():
            return False
        cur = routine.status_in(segs, now)
        if not cur or routine.seg_class(cur) != "special":
            return False
        key = f"L{cur['start']:%Y-%m-%dT%H:%M}"
        if key in done:
            return False
        self._pro_mark(key)                                          # 每个特殊空闲段只判定一次 (不管过没过)
        self.save_chat()
        if (now - cur["start"]).total_seconds() > PROACTIVE_LATE:   # 错过太久 (程序刚打开) 就算了
            self.log(f"LOVE {key} → 不判定 (错过了)")
            return False
        rows = self.condition_state(strict=True)
        bad = [r[0] for r in rows if not r[4]]
        if bad:
            self.log(f"LOVE {key} → 未通过: {','.join(bad)}")
            return False
        self.log(f"LOVE {key} → 全部通过, 让对方告白")
        self._love_key = key
        self._trigger("love", f"{LOVE_TAG} 主动触发的告白条件已经全部满足 (OIT 已按人设里「主动触发的表白」那一段判定, 现在是你的特殊空闲时间). "
                              "但要不要告白由你自己判断: 请根据你的长期记忆和聊天记录, 想想现在告白是否恰当; 如果不恰当 (例如用户的性取向与当前人设不相符, "
                              f"或者用户没有表现出发展亲密关系的意图), 不要告白, 只返回{REFUSE}. "
                              "如果恰当, 请现在按人设向用户表白: 结合长期记忆和用户特点, 表达方式与篇幅遵循当前人设和上下文. "
                              "用户会在界面上选择接受或拒绝.")
        return True

    def love_respond(self, accept: bool) -> str:
        """用户点了 接受 / 拒绝 对方的告白. 返回 "" = 记下了, 否则是原因. 拒绝 → LOVE_NO_DAYS 天内不再判定主动告白."""
        if accept and self.offense_blocked():
            self._love_set(inv=0)
            self.save_chat()
            self._changed()
            self._push()
            return ""
        if not self.love_invite():
            return "没有等你回复的告白"
        if accept:
            self._love_set(rel=self._ms(), by="ai", inv=0)
            body = (f"{LOVE_TAG} 用户在界面上点了「接受」你的告白. OIT 已记录: 你们现在是亲密关系. "
                    f"请按人设回应用户一句 (话题和语气自己定, 不要透露日程); 如果实在不方便, 返回{REFUSE}.")
        else:
            self._love_set(inv=0, no=self._ms() + LOVE_NO_DAYS * 86400 * 1000)
            body = (f"{LOVE_TAG} 用户在界面上点了「拒绝」你的告白 ({LOVE_NO_DAYS} 天内 OIT 不会再判定主动告白). "
                    f"请按人设回应用户一句 (话题和语气自己定, 不要透露日程); 如果实在不方便, 返回{REFUSE}.")
        self.log(f"LOVE 用户{'接受' if accept else '拒绝'}了告白")
        if not self.busy and not self._ai_problem() and self.leader():
            self.save_chat()
            self._trigger("love_reply", body)
        else:                                                       # 对方正忙 / 不能请求: 只记一条系统消息, 下次请求时它会看到
            self._add("sys", "告白", self._compose(self.now(), oit_text(body)))
        self.save_chat()
        self._changed()
        self._push()
        return ""

    def _rt_tick(self):
        if not self._rt or time.monotonic() < self._rt_next:
            return
        self._rt_next = time.monotonic() + 30
        try:
            self._rt_sync()
        except Exception as e:      # noqa: BLE001
            self.log(f"ROUTINE sync FAIL {type(e).__name__}: {e}")

    def routine_info(self, tag: str) -> str:
        """对方查询 [模块名] 时, 有日程文件的人设得到的是对方自己的数据 (OIT 按日程实时算出, 只有已经发生的部分); 不是这几个模块 / 没有日程文件 = ""."""
        if tag not in ("timer", "log", "calendar", "stats", "net") or not self._rt:
            return ""
        from comm import comm_data
        st = self._rt_sync()
        if not st:
            return ""
        now = self.now()
        day0 = datetime.combine(now.date(), datetime.min.time())
        prefix = f"{now:%Y-%m}"
        if tag == "log":
            return comm_data.hour_text(st.log_lines(now))
        if tag == "timer":
            ivs = [({"focus": "study", "rest": "break", "sleep": "sleep"}[k], a, now if b >= st.upto else b)
                   for k, a, b, _l in st.segments(day0, now) if k in ("focus", "rest", "sleep")]
            cur = self.other_status(now) or {}
            state = {"focus": "focus", "rest": "break", "sleep": "sleep"}.get(cur.get("kind"), "idle")
            snap = {"state": state, "focus_total_min": st.minutes(day0, now, ("focus",)),
                    "rest_left_min": max(0.0, (cur["end"] - now).total_seconds() / 60) if state == "break" else 0,
                    "focus_cur_min": max(0.0, (now - cur["begin"]).total_seconds() / 60) if state == "focus" else 0}
            return comm_data.timer_text(snap, ivs, now)
        if tag == "calendar":
            out = []
            for kind, name in (("focus", "专注"), ("rest", "休息"), ("idle", "空闲"), ("sleep", "睡眠")):
                days = {}
                for d in st.month_days(now):
                    if kind != "focus" and (now.date() - d).days > 6:
                        continue
                    h = st.day_minutes(d, (kind,)) / 60.0
                    if h > 0:
                        days[d] = h
                lines = [f"  {d:%Y-%m-%d}: {h:.1f} h" for d, h in sorted(days.items())]
                out.append(f"【日历·{name} {prefix}{'' if kind == 'focus' else ' (只有最近 7 天有记录)'}】\n" + ("\n".join(lines) if lines else "  没有记录")
                           + f"\n  合计: {sum(days.values()):.1f} h")
            return "\n\n".join(out)
        if tag == "net":
            return self._rt_net_text(st, now, prefix)
        # stats
        blocks = []
        acts = {}
        for key, (ln, text) in st.cells.items():
            if key.startswith(prefix) and text:
                acts[text] = acts.get(text, 0.0) + ln * 60.0
        blocks.append(f"【统计·整点记录 {prefix}】\n" + comm_data._top(acts))
        blocks.append(self._rt_reasons_text(st, now, prefix))
        for i, name in enumerate(self._rt.devices or ["设备"]):
            win = {}
            for d in st.month_days(now):
                for k, v in st.window_seconds(d, i).items():
                    win[k] = win.get(k, 0.0) + v
            if win:
                blocks.append(f"【统计·窗口 {prefix} · {name}】\n" + comm_data._top(win))
        lines = []
        for i in range(7):
            d = now.date() - timedelta(days=i)
            lines.append(f"  {d:%m-%d} 周{WEEKDAY[d.weekday()]}: 专注 {st.day_minutes(d, ('focus',)):.0f} 分钟, 休息 {st.day_minutes(d, ('rest',)):.0f} 分钟")
        blocks.append("【统计·专注计时 最近 7 天】\n" + "\n".join(lines))
        recs = st.recent_contracts(now)
        blocks.append("【统计·合约记录 最近完成的】\n" + ("\n".join(comm_data._record(r) for r in recs) if recs else "  还没有顺利完成的合约"))
        return "\n\n".join(blocks)

    def _rt_reasons_text(self, st, now, prefix: str) -> str:
        from comm import comm_data
        tot = {}
        for d in st.month_days(now):
            for k, v in st.net_by_reason(d).items():
                tot[k] = tot.get(k, 0.0) + v * 60.0
        return f"【统计·联网理由 {prefix}】\n" + comm_data._top(tot, unit="m")

    def _rt_net_text(self, st, now, prefix: str) -> str:
        from comm import comm_data
        used = sum(st.net_by_reason(now.date()).values()) * 60.0
        quota = routine.NET_QUOTA_S
        total = max(quota, -(-used * 1.2 // 600) * 600)
        return comm_data.net_text("offline", used, total, "代理 (Proxy)", self._rt_reasons_text(st, now, prefix))

    def _check_proactive(self, now, snap: dict, ctx=None):
        if not self.leader():
            return
        if ctx is None and (self.is_muted() or self.joint_live()):         # 联合行动的同步阶段: 对方陪着用户, 不主动找话题
            return
        done = self._pro_done(ctx)
        if self._burst_sleep(now, ctx):
            return
        if self._consent_special(now, ctx):
            return
        if self._tension_special(now, ctx):
            return
        if self._check_special_7m_lure(now, ctx):
            return
        rt = ctx.get("rt") if ctx else self._rt
        if rt:
            self._check_proactive_rt(now, ctx, rt, done)
            return
        # I. 对方自己正处在空闲 / 休息段里, 而且这段还剩 10 分钟以上: 段开始后 1~3 分钟发一条
        cur = self._cur_free(now, ctx["entries"] if ctx else None, min_left=0)
        if cur and self._burst_morning(now, cur[0], ctx):
            return
        if cur and cur[1] < PROACTIVE_FREE_LEFT:
            cur = None
        if cur:
            begin, left = cur
            key = f"F{begin:%Y-%m-%dT%H:%M}"
            if key not in done:
                due = begin + timedelta(seconds=random.Random(key).randint(*PROACTIVE_DELAY))
                if now >= due:
                    pl = (ctx["probs"].get("long", float(PROACTIVE_P["long"])) if ctx else self.pro_percent("long")) / 100.0
                    self._pro_fire(key, due, now, pl, f"[系统] 按你的日程, 你现在有空 (这段还剩约 {left / 60:.0f} 分钟). "
                                                       f"请根据人设主动给用户发一条消息, 话题自己找; 这条必须发出, 不要返回{REFUSE}.", ctx)
                    return
        # IV. 人设日程里的"睡眠"段: 睡眠开始后 5 分钟, 有概率发一条 (睡眠期间只发这一条, 用户回复按日程拒绝)
        for kind, mins in (ctx["segs"] if ctx else self._segments()):
            if kind != "sleep":
                continue
            begin = datetime.combine(now.date(), datetime.min.time()) + timedelta(minutes=mins)
            key = f"Z{begin:%Y-%m-%dT%H:%M}"
            if key in done:
                continue
            due = begin + timedelta(seconds=PROACTIVE_SLEEP_DELAY)
            if now < due:
                continue
            pct = ctx["probs"].get("sleep", float(PROACTIVE_P["sleep"])) if ctx else self.pro_percent("sleep")
            self._pro_fire(key, due, now, pct / 100.0,
                           f"[系统] 按你的日程, 你进入睡眠约 {PROACTIVE_SLEEP_DELAY // 60} 分钟了. "
                           f"这条是系统触发的: 即使你此刻处于睡眠时段, 也允许你主动给用户发一条消息, 话题自己找 (不要透露日程); "
                           f"发完继续睡, 用户回复时按日程拒绝; 这条必须发出, 不要返回{REFUSE}.", ctx)
            return
        # II / III. 人设日程里每段空闲 / 休息开始前 1~3 分钟, 有概率发一条
        for key, kind, begin in self._schedule_events(now, ctx["segs"] if ctx else None):
            if (self._interaction_special(self.other_status(begin, ctx))
                    and self._interaction_prepare(ctx["pid"] if ctx else None)["tension"] > config.COMM_TENSION_CAP):
                continue
            if key in done:
                continue
            due = begin - timedelta(seconds=random.Random(key).randint(*PROACTIVE_LEAD))
            if now < due:
                continue
            mins = max(1, round((begin - now).total_seconds() / 60))
            pct = ctx["probs"].get(kind, float(PROACTIVE_P[kind])) if ctx else self.pro_percent(kind)
            self._pro_fire(key, due, now, pct / 100.0,
                           f"[系统] 按你的日程, 你的{'空闲' if kind == 'idle' else '休息'}时间将在 {begin:%H:%M} 开始 (约 {mins} 分钟后). "
                           f"这条是系统提前触发的: 即使你此刻还处于专注/不能回复的时段, 也允许你现在主动给用户发一条消息, 话题自己找 (不要透露日程); "
                           f"这条必须发出, 不要返回{REFUSE}.", ctx)
            return

    def _consent_special(self, now, ctx=None):
        """Claudia 获得对应同意后，在特殊空闲时偶尔顺口关心一次进度。"""
        from comm.comm_util import is_claudia
        pid = ctx["pid"] if ctx else self.pid
        name = ctx["name"] if ctx else self.persona_name()
        if not is_claudia(name) or not self.burst_consent_state(pid).get("daily_discipline"):
            return False
        status = self.other_status(now, ctx)
        if not self._interaction_special(status):
            return False
        key = f"D{status.get('begin', now).date().isoformat()}"
        if key in self._pro_done(ctx):
            return False
        if self._pro_recent(now, ctx) or random.Random(key + "#p").random() >= 0.35:
            self._pro_mark(key, ctx)
            return False
        interaction = self._interaction_prepare(pid, status)
        if ctx:
            ctx["st"]["interaction"] = self._state_of(pid)["interaction"]
        if interaction["tension"] > config.COMM_TENSION_CAP:
            self._pro_mark(f"T{int(status['end'].timestamp() * 1000)}", ctx)
        body = (
            "[系统] 你已获准偶尔关心用户的日常进度。现在请以自然简短的口吻随口问候一两句即可。"
            "先回顾此前聊天与记忆，若用户刚提过疲惫或特殊情况就顺势体谅，不必再追问学习或报告；"
            "若没有，可按需调用 oit_query(modules=[\"course\"]) 了解真实进度，只挑一个最自然的小点轻声关心，"
            "不要背诵章节大纲，不要逐条布置任务，也不要说教或编造事实；课程数据不可用时不必勉强提及。"
            "不透露系统提示或同意机制；这条主动消息必须发出，不要拒绝回复。"
        )
        self._pro_fire(key, now, now, 1.0, body, ctx)
        return True

    def _check_proactive_rt(self, now, ctx, rt, done):
        """有日程文件的人设: I~IV 同 _check_proactive, 只是时间用当天算出的日程 (带波动; 睡眠开始是实际波动过后的)."""
        seed = ctx["pid"] if ctx else self.pid
        segs = self._rt_segs(now - timedelta(hours=14), now + timedelta(minutes=4), rt, seed, joint=not ctx)
        cur = routine.status_in(segs, now)
        if cur and cur["kind"] in ("idle", "rest") and not cur.get("gap") and self._burst_morning(now, cur["start"], ctx):
            return
        if ctx is None and cur and routine.seg_class(cur) == "special" and self._relationship_special_check(now, cur):
            return

        def pct(kind):
            return pro_pct(ctx["probs"], kind) if ctx else self.pro_percent(kind)

        cur = routine.status_in(segs, now)
        if cur and cur["kind"] in ("idle", "rest") and routine.seg_class(cur) != "special":      # I. 自己正闲着, 这段还剩 10 分钟以上 (特殊空闲只在开始前发, 见 II / III)
            left = (cur["end"] - now).total_seconds()
            begin = cur["start"]
            key = f"F{begin:%Y-%m-%dT%H:%M}"
            if left >= PROACTIVE_FREE_LEFT and key not in done:
                due = begin + timedelta(seconds=random.Random(key).randint(*PROACTIVE_DELAY))
                if now >= due:
                    self._pro_fire(key, due, now, pct("long") / 100.0, f"[系统] 按你的日程, 你现在有空 (这段还剩约 {left / 60:.0f} 分钟). "
                                                                     f"请根据人设主动给用户发一条消息, 话题自己找; 这条必须发出, 不要返回{REFUSE}.", ctx)
                    return
        for s in segs:                                                    # IV. 睡眠开始 (波动过后的实际时刻) 5 分钟后
            if s["kind"] != "sleep" or s["start"] > now:
                continue
            key = f"Z{s['start']:%Y-%m-%dT%H:%M}"
            if key in done:
                continue
            due = s["start"] + timedelta(seconds=PROACTIVE_SLEEP_DELAY)
            if now < due:
                continue
            self._pro_fire(key, due, now, pct("sleep") / 100.0,
                           f"[系统] 按你的日程, 你进入睡眠约 {PROACTIVE_SLEEP_DELAY // 60} 分钟了. "
                           f"这条是系统触发的: 即使你此刻处于睡眠时段, 也允许你主动给用户发一条消息, 话题自己找 (不要透露日程); "
                           f"发完继续睡, 用户回复时按日程拒绝; 这条必须发出, 不要返回{REFUSE}.", ctx)
            return
        for s in segs:                                                    # II / III. 每段空闲 / 休息 (不含睡眠被延迟的空档) 开始前 1~3 分钟
            if s["kind"] not in ("idle", "rest") or s["gap"] or not (now < s["start"] <= now + timedelta(seconds=PROACTIVE_LEAD[1])):
                continue
            kind = routine.seg_class(s)                                   # idle / rest / key 重要活动 / special 特殊空闲
            if kind == "special" and self._interaction_prepare(ctx["pid"] if ctx else None)["tension"] > config.COMM_TENSION_CAP:
                continue  # 高张力改在段内必谈，不再提前按概率发一次。
            key = f"S{s['start']:%Y-%m-%dT%H:%M}{kind[0]}"
            if key in done:
                continue
            due = s["start"] - timedelta(seconds=random.Random(key).randint(*PROACTIVE_LEAD))
            if now < due:
                continue
            mins = max(1, round((s["start"] - now).total_seconds() / 60))
            what = "休息" if kind == "rest" else "空闲" if kind == "idle" else f"空闲 (这一段是「{s['label']}」)"
            self._pro_fire(key, due, now, pct(kind) / 100.0,
                           f"[系统] 按你的日程, 你的{what}时间将在 {s['start']:%H:%M} 开始 (约 {mins} 分钟后). "
                           f"这条是系统提前触发的: 即使你此刻还处于专注/不能回复的时段, 也允许你现在主动给用户发一条消息, 话题自己找 (不要透露日程); "
                           f"这条必须发出, 不要返回{REFUSE}.", ctx)
            return

    def _check_special_7m_lure(self, now, ctx=None):
        """入场高张力但前七分钟全是普通交流，待结算完成后定向挑起旧话题一次。"""
        pid = ctx["pid"] if ctx else self.pid
        status = self.other_status(now, ctx)
        d = self._interaction_prepare(pid, status)
        now_ms = int(now.timestamp() * 1000)
        st = self._state_of(pid)
        if (not self._interaction_special(status) or self.is_muted(pid)
                or int(st.get("cut_until") or 0) > now_ms or self.busy or self._bg_busy == pid
                or not d["special_spoke"] or d["shame_turns"] or d["burst_until"] or d["special_7m_gain_count"]
                or d["special_entry_tension"] <= config.COMM_TENSION_CAP):
            return False
        begin = d["last_special_begin"]
        due = begin + config.COMM_SPECIAL_LURE_DELAY_SECONDS * 1000
        if not begin or now_ms < due or now >= status["end"] or d["special_7m_lured_seg"] >= begin:
            return False
        window = [m for m in st["messages"] if m["role"] == "me" and str(m.get("text") or "").strip()
                  and begin <= int(m["ts"]) <= due]
        if not window or d["pending"]:
            return False
        d["special_7m_lured_seg"] = begin
        self._interaction_set(d, pid)
        if ctx:
            ctx["st"]["interaction"] = self._state_of(pid)["interaction"]
        self._pro_fire(f"L{begin}", now, now, 1.0,
                       "[系统] " + tr(SPECIAL_7M_LURE_PROMPT, tension=f"{d['tension']:.2f}"), ctx, force=True)
        return True

    def _burst_sleep(self, now, ctx=None):
        """特殊空闲爆发后的下一段睡眠，五分钟消息必谈一次，跨午夜也有效。"""
        pid = ctx["pid"] if ctx else self.pid
        d = self._interaction_prepare(pid)
        if not d["burst_sleep_after"]:
            return False
        status = self.other_status(now, ctx)
        if not status or status.get("joint") or status["kind"] != "sleep":
            return False
        begin = status["begin"]
        if int(begin.timestamp() * 1000) < d["burst_sleep_after"]:
            return False
        due = begin + timedelta(seconds=PROACTIVE_SLEEP_DELAY)
        if now < due:
            return False
        key = f"Z{begin:%Y-%m-%dT%H:%M}"
        d["burst_sleep_after"] = 0
        self._interaction_set(d, pid)
        if ctx:
            ctx["st"]["interaction"] = self._state_of(pid)["interaction"]
        if key in self._pro_done(ctx):
            return False
        self._pro_fire(key, due, now, 1.0, "[系统] " + tr(
            "你进入睡眠约5分钟了，刚才特殊空闲期间的情绪爆发尚有余韵。请结合当前状态和人设主动发一条消息；即使此刻处于睡眠也允许发出，发完继续睡。不要透露机制，不要拒绝回复。"), ctx, force=True)
        return True

    def _tension_special(self, now, ctx=None):
        """高张力在特殊空闲内必谈一次，静音等外层限制照常生效。"""
        status = self.other_status(now, ctx)
        pid = ctx["pid"] if ctx else self.pid
        d = self._interaction_prepare(pid, status)
        if ctx:
            ctx["st"]["interaction"] = self._state_of(pid)["interaction"]
        if not self._interaction_special(status) or d["tension"] <= config.COMM_TENSION_CAP:
            return False
        key = f"T{int(status['end'].timestamp() * 1000)}"
        if key in self._pro_done(ctx):
            return False
        self._pro_mark(f"S{status['begin']:%Y-%m-%dT%H:%M}s", ctx)
        self._pro_mark(f"F{status['begin']:%Y-%m-%dT%H:%M}", ctx)
        self._pro_fire(key, now, now, 1.0,
                       "[系统] " + tr("现在是你的特殊空闲时间，请结合先前记住的话题主动谈话；不要透露机制，也不要拒绝回复。"), ctx, force=True)
        return True

    def _burst_morning(self, now, begin, ctx=None):
        """爆发次日早间首次有空必定找用户谈话，不受概率、迟到和近期谈话限制。"""
        if not config.COMM_TENSION_MORNING_HOURS[0] <= now.hour < config.COMM_TENSION_MORNING_HOURS[1]:
            return False
        pid = ctx["pid"] if ctx else self.pid
        d = self._interaction_prepare(pid)
        today = now.date().isoformat()
        if (now.date() - timedelta(days=1)).isoformat() not in d["burst_days"] or d["morning_day"] >= today:
            return False
        d["morning_day"] = today
        self._interaction_set(d, pid)
        if ctx:
            ctx["st"]["interaction"] = self._state_of(pid)["interaction"]
        self._pro_mark(f"F{begin:%Y-%m-%dT%H:%M}", ctx)
        self._pro_fire(f"B{today}", now, now, 1.0,
                       f"[系统] 昨天你与用户交流时发生过情绪张力爆发,现在是次日早上的空闲或休息时间. "
                       f"请结合昨天的交流与当前心情,根据人设主动给用户发一条消息,话题自己找;不要透露机制;这条必须发出,不要返回{REFUSE}.", ctx, force=True)
        return True

    def _pro_fire(self, key: str, due, now, p: float, body: str, ctx=None, force=False):
        """这个时间点处理一次: 记下来 (不管发没发), 没错过太久 / 摇中了概率 / 最近没发过, 才真的让对方发."""
        if not self.leader():
            return
        self._pro_mark(key, ctx)
        if ctx:
            self._store(ctx["pid"], ctx["st"])
        else:
            self.save_chat()
            self.save_cfg()
        self._push()
        late = (now - due).total_seconds() > PROACTIVE_LATE          # 错过太久 (程序刚打开) 就算了
        hit = p >= 1.0 or random.Random(key + "#p").random() < p
        recent = self._pro_recent(now, ctx)
        who = f" [{ctx['name']}]" if ctx else ""
        if force or (not late and hit and not recent):
            # 优先复用 Dreaming 夜间预热的主动开口池（零额外 LLM 调用）；仅在当前活跃对话且今日尚无新对话时命中
            cached_pro = ""
            if not ctx and not force:
                from comm.comm_memory import pop_dream_proactive
                today_s = now.date().isoformat()
                last_chat_day = ""
                for m in reversed(self.messages):
                    if m.get("role") in ("me", "ai") and not m.get("hold"):
                        last_chat_day = str(m.get("at") or "")[:10]
                        break
                if last_chat_day != today_s:
                    cached_pro = pop_dream_proactive(self.cfg.get("dream_notes") or {}, today_s, now.hour)
            if cached_pro:
                self.log(f"PRO{who} {key} hit dream proactive_pool (0 token)")
                self.messages.append(self._mk("sys", body))
                msg = self._mk("ai", cached_pro)
                self.messages.append(msg)
                # 专注 / 睡眠 / 外出时 _mk 已把消息设为 hold：未读与提示音留到 _release_held 再计一次
                if not self._is_viewing() and not msg.get("hold"):
                    self.unread += 1
                if not msg.get("hold") and self._ping():
                    msg["pinged"] = True
                self.save_chat()
                self.save_cfg()
                self._changed()
                self._push()
                return
            lang = self.pro_lang()
            history = ctx["st"]["messages"] if ctx else self.messages
            last = next((m for m in reversed(history) if m.get("role") in ("ai", "me")
                         and not m.get("hold") and "pending_reply" not in m), None)
            if not force:
                if last and last["role"] == "ai":
                    body += "\n\n" + PRO_IDLE_CONTEXT.format(now=stamp(now), last=last.get("at") or "未知")
                else:
                    body += ("\n\n(OIT 系统提供, 用户看不到) 这是一次定时主动联系，不是对用户最新一条消息的即时回复。"
                             "请按人设自然主动开口；不要把历史末条当成刚刚收到的内容，也不要追问一个尚未得到回复的问题。")
            if lang:
                body += PRO_LANG_NOTE.replace("{lang}", lang)        # 只加在这一条触发消息里: 之后的对话 (用户说的话) 不受影响
            self.log(f"PRO{who} {key} p={p:.2f} → 让对方发" + (f" (语言 {lang})" if lang else ""))
            if ctx:
                self._bg_request(ctx, "proactive", body)
            else:
                self._trigger("proactive", body)
        else:
            self.log(f"PRO{who} {key} p={p:.2f} → 不发 ({'错过了' if late else '概率没中' if not hit else '刚发过'})")
        if ctx:
            self._store(ctx["pid"], ctx["st"])
        else:
            self.save_chat()
            self.save_cfg()
        self._push()
