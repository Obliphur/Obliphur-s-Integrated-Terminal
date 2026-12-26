# -*- coding: utf-8 -*-
"""切断 / 限时网络 / 记忆卡 / 请求的发出 (线程). MECHANICS 24.7 / 24.8 / 24.11.

从 comm.py 拆出来 (MECHANICS 24); 状态仍然全在 Comm 实例的 self 上, 这里只有方法.
comm.py 的 `class Comm` 继承这个 mixin, 外面看到的还是同一个类.
"""

import json
from . import comm_book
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
from i18n import tr
import routine
from comm import comm_readme
from comm.comm_const import *
from comm.comm_schedule import PROACTIVE_P, seg_kind, seg_detail, schedule_entries, schedule_loops, loop_entries, schedule_segments, pro_pct, persona_probs
from comm.comm_reply import CUT_DEFAULT_MIN, CUT_MAX_MIN, HALFWIDTH_SYMBOLS, NET_DEFAULT_MIN, NET_MAX_MIN, WAIT_MAX_MIN, _BRACKET_RE, _CUT_N_RE, _CUT_RE, _EMPTY_WRAP_RE, _NET_RE, _WAIT_RE, clean_reply, cut_minutes, net_minutes, to_halfwidth
from comm.comm_builtin import BUILTIN_PERSONAS, DEFAULT_PERSONA, DEFAULT_BACKGROUND, DEFAULT_ROUTINE, ASSISTANT_PERSONA, ASSISTANT_DETAIL_LINE, BACKGROUND_LEGACIES, ASSISTANT_SLEEP_LINE, ASSISTANT_TITLE
from comm.comm_prompt import REFUSE, SHIFT_TAG, MSGS_TAG, THINK_LONG, THINK_WORDS, THINK_TIME_RE, think_text_reason, think_effort_level, mental_text_reason, JOINT_RULE, rest_function_text, prefix_prompt, native_persona_text, conditional_protocol_note, IRONY_NOTE
from comm.comm_persona import SHIFT_LO, SHIFT_HI, SHIFT_KEEP, MAX_PERSONA, MEM_MAX, PERSONA_EXT, readme_text, pid_of, love_norm, love_line, shift_norm, shift_pairs, hm_text, shift_line, mem_fields, seed_builtin, ensure_personas, list_personas, persona_title, uses_prefix, system_head, PERSONA_HEAD, persona_system, persona_labels, read_persona, COMPANION_SEP, companion_base, is_companion_name, companion_files, companions_of, routine_name_of, read_routine, read_persona_full, import_persona
from comm.comm_util import (COND_TAG, WEEKDAY, MAX_MSG_CHARS, HISTORY_SENT, HISTORY_STEP, HISTORY_CHARS,
                       is_claudia, is_refusal, stamp, urlsplit_host, info_tags, joint_answer, _joint_time, clip_message,
                       cache_layout, oit_text, first_turn, api_messages, sanitize_mem)


class FlowMixin:
    def cut_left(self) -> float:
        """对方还要切断多少秒 (0 = 没有切断)."""
        return max(0.0, (int(self.cfg.get("cut_until") or 0) - self._ms()) / 1000.0)

    def cut_block(self) -> str:
        """对方切断了谈话的原因 ("" = 没有): 用户不能发消息, 对方也不会主动发 / 重试 / 追问. 开发者模式下不拦."""
        left = self.cut_left()
        if left <= 0 or self.cut_exempt():
            return ""
        until = datetime.fromtimestamp(int(self.cfg.get("cut_until") or 0) / 1000)
        return tr("{name} 切断了与你的谈话, 还有 {n} 分钟 (到 {t})", name=self.share_ai_name(), n=max(1, round(left / 60)), t=f"{until:%H:%M}")

    def _cut_apply(self, minutes: float):
        """主线程: 对方回了 [cut off][N]: 记下切断到什么时候 (再次切断取更晚的), 并记一条给对方看的系统消息. 清空聊天不会解除切断."""
        until = self._ms() + int(float(minutes) * 60000)
        self.cfg["cut_until"] = max(int(self.cfg.get("cut_until") or 0), until)
        self._follow_at = 0
        self._follow_msg = ""
        self._again = False
        end = datetime.fromtimestamp(int(self.cfg["cut_until"]) / 1000)
        body = f"{CUT_TAG} 你在 {self.now():%H:%M} 切断了与用户的谈话 {minutes:g} 分钟, 到 {end:%H:%M} 才会恢复; 这段时间用户发不了消息, 你也不会被调用."
        self._add("sys", body, self._compose(self.now(), oit_text(body)))
        self.save_chat()
        self._changed()
        self._push()

    def _net(self) -> dict:
        d = self.cfg.get("net")
        return d if isinstance(d, dict) else {}

    def _net_set(self, d: dict):
        self.cfg["net"] = d
        self.save_cfg()
        self._changed()
        self._push()

    def net_phase(self) -> str:
        """限时网络现在的阶段: "wait" (申请了, 在等 NET_DELAY) / "on" (网络开着) / "cool" (关了, 冷却期) / "" (没有)."""
        n = self._net()
        st, now = n.get("st"), self._ms()
        if st == "wait":
            return "wait" if now < int(n.get("due") or 0) + 30 * 60000 else ""      # 程序关着错过了很久: 作废
        if st == "on" and now < int(n.get("until") or 0):
            return "on"
        if st in ("on", "cool"):
            return "cool" if now < int(n.get("cool") or 0) else ""
        return ""

    def net_active(self) -> bool:
        """网络开着吗 (开着时发给模型的请求带上联网搜索)."""
        return self.net_phase() == "on"

    def _net_apply(self, minutes: float, immediate: bool = False) -> bool:
        """对方申请限时网络. 申请中 / 冷却期里的申请无效; 已经在开着的时候: 不用再等, 也不延长,
        但会马上再搜一次 (见 _check_net 的 "again")."""
        ph = self.net_phase()
        if ph == "on":
            n = dict(self._net())
            n["again"] = self._ms()
            self._net_set(n)
            self.log(f"NET 申请 {minutes:g} 分钟: 网络已经开着, 直接再搜一次 (不延长)")
            return False
        if ph:
            self.log(f"NET 申请 {minutes:g} 分钟: 无效 ({ph})")
            return False
        ms = self._ms()
        delay = 0 if immediate else NET_DELAY
        self._net_set({"ts": ms, "pid": self.pid, "n": float(minutes), "due": ms + delay * 1000, "st": "wait", "tries": 0})
        self.log(f"NET 申请 {minutes:g} 分钟: {'立即' if immediate else f'{NET_DELAY} 秒后'}搜索")
        return True

    def _net_failed(self):
        """搜索那次请求失败了: 隔 NET_RETRY 秒再试, 最多 NET_TRIES 次; 还不行就放弃 (进入冷却)."""
        n = dict(self._net())
        if n.get("st") != "on":
            return
        ms = self._ms()
        tries = int(n.get("tries") or 0) + 1
        if tries <= NET_TRIES:
            n.update(st="wait", due=ms + NET_RETRY * 1000, tries=tries, ts=max(ms, int(n.get("ts") or 0) + 1))
            self.log(f"NET 搜索请求失败: {NET_RETRY} 秒后再试 ({tries}/{NET_TRIES})")
        else:
            n.update(st="cool", cool=ms + NET_COOLDOWN * 1000, ts=max(ms, int(n.get("ts") or 0) + 1))
            self.log("NET 搜索请求失败: 放弃, 进入冷却期")
        self._net_set(n)

    def _check_net(self) -> bool:
        """申请网络之后等够了: 开通网络, 再调用一次接口让对方搜索并回复.
        开着的时候又申请了 (again): 不重新开通, 但马上让它再搜一次."""
        n = self._net()
        if n.get("again"):
            n = dict(n)
            n.pop("again", None)
            n["ts"] = max(self._ms(), int(n.get("ts") or 0) + 1)
            self._net_set(n)
            if self.net_phase() != "on":
                return False                                          # 等的时候网络已经关了: 作废
            end = datetime.fromtimestamp(int(n.get("until") or 0) / 1000)
            self.log(f"NET 再次申请: 网络还开着 (到 {end:%H:%M}), 直接搜索, 不延长")
            self._trigger("net_again", f"{NET_TAG} 网络已经开着 (到 {end:%H:%M}), 不用再申请, 也不用等. 请现在搜索你要查的内容并回复用户 "
                                       f"(话题接着上面). 这条必须发出, 不要返回{REFUSE}. 网络只开到 {end:%H:%M}, 不会延长.")
            return True
        if n.get("st") != "wait":
            return False
        ms = self._ms()
        if n.get("pid") != self.pid or int(n.get("ts") or 0) <= int(self.cfg.get("clear_ts") or 0):
            self._net_set({"ts": max(ms, int(n.get("ts") or 0) + 1)})                # 换了聊天对象 / 清空了聊天: 作废
            return False
        if ms < int(n.get("due") or 0):
            return False
        if self.net_phase() != "wait" or self.hard_block():
            return False
        minutes = float(n.get("n") or NET_DEFAULT_MIN)
        until = ms + int(minutes * 60000)
        self._net_set(dict(n, st="on", until=until, cool=until + NET_COOLDOWN * 1000, ts=max(ms, int(n.get("ts") or 0) + 1)))
        end = datetime.fromtimestamp(until / 1000)
        self.log(f"NET 开通 {minutes:g} 分钟, 到 {end:%H:%M}")
        self._trigger("net", f"{NET_TAG} 网络已开通 {minutes:g} 分钟 (到 {end:%H:%M}). 你现在可以联网搜索: 请搜索你刚才想查的内容, 然后回复用户 "
                             f"(话题接着用户上面说的). 这条必须发出, 不要返回{REFUSE}. 网络开通期间用户再说话你仍然可以搜索.")
        return True

    def _trigger(self, kind: str, body: str):
        """系统要求对方主动发 / 重试: 这条系统消息先不进记录, 对方真的回复了才和回复一起记下 (被拒绝 / 出错就当没发过)."""
        api = self._compose(self.now(), oit_text(body))
        self._request(kind, (body, api))

    def memory_block_of(self, st: dict, include_live=True, pid: str = "") -> str:
        """长期记忆: 模型整理的摘要 (可能不精确), 附在 system 里，并始终展示完整记忆。"""
        from comm.comm_memory import archive_summary_line, format_dream_brief_block
        st = st or {}
        today = self.now().date().isoformat()
        dream_notes = st.get("dream_notes") if isinstance(st.get("dream_notes"), dict) else {}
        dream_block = format_dream_brief_block(dream_notes, today) if include_live else ""
        raw_auto = str(st.get("mem_auto") or "").strip()[:MEM_MAX]
        auto = raw_auto
        live = str(st.get("mem_live") or "").strip()[:MEM_MAX] if include_live else ""
        target_pid = pid or self.pid
        owner_name = next((name for name in list_personas(self.personas) if pid_of(name) == target_pid), self.persona_name())
        is_primary = self.is_primary_persona(owner_name) if hasattr(self, "is_primary_persona") else True
        rel = love_line(st) if is_primary else ""             # 亲密关系仅对主人设生效
        from comm.comm_persona import sleep_delay_line, tired_break_line
        sleep_delay = sleep_delay_line(st)
        tired_brk = tired_break_line(st, today)
        shf = shift_line(st)                                 # 起点平移 (1.0.402) 同理
        from .comm_offenses import offenses_line
        offenses = offenses_line(st.get("interaction"))
        fixed = "\n".join(tr("- 【系统记录】双方互相发送的信息总数已达到 {count} 条, 此消息数量条件已满足.", count=n)
                          for n in mem_fields(st)["mem_fixed"])
        arch = archive_summary_line(self.dir, target_pid) if (include_live and target_pid) else ""
        if not auto and not dream_block and not live and not rel and not shf and not sleep_delay and not tired_brk and not fixed and not offenses and not arch:
            return ""
        return "\n\n以下是关于用户的长期记忆(自动整理摘要可能不精确；实时事件由你通过记忆工具维护，条目带 [#E*] 编号可直接按编号修改或移除；标着【系统记录】的是 OIT 记下的事实, 以它为准):\n" + "\n".join(x for x in (rel, shf, sleep_delay, tired_brk, fixed, offenses, dream_block, auto, live, arch) if x)

    def memory_block(self) -> str:
        return self.memory_block_of(self._active_state(), pid=self.pid)

    def _mem_delta(self) -> list:
        """上次整理之后的新消息 (对方拒绝 / 系统消息不算)."""
        upto = int(self.cfg.get("mem_upto") or 0)
        return [m for m in self.messages
                if m.get("role") in ("me", "ai") and not m.get("hold") and "pending_reply" not in m and int(m.get("ts") or 0) > upto]

    def _mem_due(self) -> bool:
        if self._mem_busy or self._dream_busy or self.busy or self._bg_busy:
            return False
        if self.hard_block() or self.blocked() or self._ai_problem() or not self.leader():
            return False
        if self._ms() < int(self._mem_next or 0):
            return False
        return len(self._mem_delta()) >= MEM_EVERY

    def _mem_kick(self) -> bool:
        """到点了就在后台整理一次记忆卡 (不挡聊天); 只把上次整理之后的新消息 + 现有记忆卡交给模型."""
        if not self._mem_due():
            return False
        batch = self._mem_delta()[:MEM_EVERY]
        denied = comm_book.blocked(self.cfg)
        evidence = [m for m in batch if m.get('uid') not in denied and not m.get('hold') and 'pending_reply' not in m]
        if not evidence:
            self.cfg['mem_upto'] = int(batch[-1].get('ts') or 0)
            self.save_chat()
            return False
        memory = self.memory_block_of(self._active_state(), include_live=False).strip() or "(空)"
        lines = []
        for m in evidence:
            who = "用户" if m.get("role") == "me" else "AI"
            when = stamp(datetime.fromtimestamp(int(m.get("ts") or 0) / 1000))
            lines.append(f"[{when} uid={m.get('uid', '')}] {who}: {clip_message(str(m.get('text') or ''), 1500)}")
        persona = clip_message(native_persona_text(read_persona(self.personas, self.persona_name())), 8000)
        body = (f"当前时间: {stamp(self.now())}\n\n对方的人设 (只用来判断哪些内容该长期保留 / 不能清除, 不要抄进记忆卡):\n{persona}\n\n现有记忆卡:\n" + memory + "\n\n最近一段对话 (每条前面是发送时间):\n" + "\n".join(lines))
        body += comm_book.context(self.cfg)
        snapshot = (self.cfg.get('clear_ts', 0), self.cfg.get('mem_ts', 0))
        upto = int(batch[-1].get("ts") or 0)
        pid = self.pid
        mem_cid = getattr(self.ai, "task_assign", {}).get("memory", "")
        profile = self.ai.task_profile("memory", fallback=self.profile()["config_id"]) if mem_cid else self.profile(isolated=True)
        self._mem_busy = True
        started = time.monotonic()
        self.log(f"MEM start n={len(batch)}")

        def work():
            reply, err = "", ""
            try:
                reply = self.chat_fn(dict(profile, _task="长期记忆", _task_effort="medium"), MEM_PROMPT + comm_book.PROMPT, [{"role": "user", "content": body}],
                                     max_tokens=MEM_TOKENS, temperature=0.2, timeout=CHAT_TIMEOUT, cache=False, think=True,
                                     on_usage=lambda t, c: self.log(f"USAGE mem input={t} cached={c}"))
            except ai_assist.AIError as e:
                err = e.message
            except Exception as e:      # noqa: BLE001
                err = type(e).__name__
            self.log(f"MEM {'FAIL ' + err if err else 'ok'} {time.monotonic() - started:.1f}s chars={len(reply)}")
            with self._lock:
                self._mem_results.append((reply, err, upto, pid, evidence, snapshot))

        threading.Thread(target=work, daemon=True).start()
        return True

    def _mem_finish(self, reply: str, err: str, upto: int, pid: str, evidence=(), snapshot=None):
        self._mem_busy = False
        if pid != self.pid:                                        # 整理期间换了聊天对象: 这份不知道是谁的, 丢掉
            return
        if not self.leader():                                      # 外出设备回来前, 家中设备的旧请求不再写回记忆卡
            return
        if err or not reply:
            self._mem_next = self._ms() + 30 * 60 * 1000           # 失败: 半小时后再试, 不轰炸
            return
        if int(self.cfg.get("clear_ts") or 0) > int(upto):         # 整理的时候清空过: 这份作废
            self._mem_next = self._ms() + MEM_GAP * 1000
            return
        if snapshot and snapshot != (self.cfg.get('clear_ts', 0), self.cfg.get('mem_ts', 0)):
            self._mem_next = self._ms() + 60_000
            return
        data = comm_book.unpack(reply)
        try:
            text = comm_book.safe_summary(self.cfg, data.get('mem_auto'), evidence)
            changed = comm_book.ingest(self.cfg, data, evidence, self._ms())
        except Exception as e:      # noqa: BLE001 — 模型跑出奇怪数据不能卡死 tick 或变成每个 tick 重发
            self.log(f"MEM ingest FAIL {type(e).__name__}: {e}")
            self._mem_next = self._ms() + 30 * 60 * 1000
            return
        if not text and not changed and not isinstance(data.get('memories'), list):
            self._mem_next = self._ms() + 30 * 60 * 1000
            return
        if text:
            self.cfg["mem_auto"] = text
        self.cfg["mem_upto"] = max(int(self.cfg.get("mem_upto") or 0), int(upto))
        now_ms = self._ms()
        self.cfg["mem_auto_ts"] = max(now_ms, int(self.cfg.get("mem_auto_ts") or 0) + 1)
        self.cfg["mem_ts"] = max(now_ms, int(self.cfg.get("mem_ts") or 0) + 1, self.cfg["mem_auto_ts"])
        comm_book.capture(self.cfg, now_ms, evidence)
        comm_book.project(self.cfg, self.now().date().isoformat())
        self._mem_next = now_ms + MEM_GAP * 1000
        self.save_chat()
        self._changed()
        self._push()

    def _dream_due(self) -> bool:
        """每日最多一次的睡眠期 / 静默期离线反思（Dreaming）：纠错、核验 ? 条目、跨层晋升与清理过期回访。"""
        if self._dream_busy or self._mem_busy or self.busy or self._bg_busy:
            return False
        if self.hard_block() or self.blocked() or self._ai_problem() or not self.leader():
            return False
        now = self.now()
        today = now.date().isoformat()
        if str(self.cfg.get("dream_day") or "") == today:
            return False
        now_ms = self._ms()
        if now_ms < int(getattr(self, "_dream_next", 0) or 0):
            return False
        # 仅在角色处于睡眠段，或距上次对话已静默 >= 30 分钟时触发，避免打扰活跃对话
        st_kind = (self.other_status() or {}).get("kind") if hasattr(self, "other_status") else ""
        last_chat_ts = max((int(m.get("ts") or 0) for m in self.messages if m.get("role") in ("me", "ai")), default=0)
        quiet_enough = st_kind == "sleep" or (last_chat_ts > 0 and now_ms - last_chat_ts >= 30 * 60 * 1000)
        if not quiet_enough:
            return False
        from comm.comm_memory import ROOM_MAP_MARKER
        auto = str(self.cfg.get("mem_auto") or "").strip()
        live_lines = [
            ln.strip() for ln in str(self.cfg.get("mem_live") or "").splitlines()
            if ln.strip() and not ln.strip().startswith(ROOM_MAP_MARKER)
        ]
        has_work = ("?" in auto) or bool(live_lines) or len(self._mem_delta()) >= 6
        return has_work

    def _dream_kick(self) -> bool:
        """后台发起每日睡眠期 Dreaming 整理。"""
        if not self._dream_due():
            return False
        today = self.now().date().isoformat()
        from comm.comm_memory import DREAM_PROMPT, ROOM_MAP_MARKER
        recent = [m for m in self.messages if m.get("role") in ("me", "ai") and not m.get("hold") and "pending_reply" not in m][-60:]
        denied = comm_book.blocked(self.cfg)
        recent = [m for m in recent if m.get('uid') not in denied]
        if not recent and not str(self.cfg.get("mem_auto") or "").strip() and not str(self.cfg.get("mem_live") or "").strip():
            return False
        lines = []
        for m in recent:
            who = "用户" if m.get("role") == "me" else "AI"
            when = stamp(datetime.fromtimestamp(int(m.get("ts") or 0) / 1000))
            lines.append(f"[{when} uid={m.get('uid', '')}] {who}: {clip_message(str(m.get('text') or ''), 800)}")
        persona = clip_message(native_persona_text(read_persona(self.personas, self.persona_name())), 6000)
        auto = str(self.cfg.get("mem_auto") or "").strip() or "(空)"
        live_lines = [
            ln for ln in str(self.cfg.get("mem_live") or "").splitlines()
            if ln.strip() and not ln.strip().startswith(ROOM_MAP_MARKER)
        ]
        live = "\n".join(live_lines).strip() or "(空)"
        daily_hint = self._dream_daily_context(today)
        body = (
            f"当前时间: {stamp(self.now())}\n\n"
            f"对方的人设 (只看记忆保留规则，不要抄进摘要):\n{persona}\n\n"
            f"现有长期记忆摘要 (mem_auto):\n{auto}\n\n"
            f"当前实时事件 (mem_live):\n{live}\n\n"
            + (f"今日学习/专注简况:\n{daily_hint}\n\n" if daily_hint else "")
            + f"近期对话记录:\n" + ("\n".join(lines) or "(无)")
        )
        # 只推进到本次实际送入 Dreaming 的窗口起点；窗口前的新增消息必须留给普通整理。
        upto = min((int(m.get("ts") or 0) for m in recent if int(m.get("ts") or 0) > 0), default=0)
        body += comm_book.context(self.cfg)
        revision = self.cfg.get('mem_ts', 0)
        clear_snap = int(self.cfg.get("clear_ts") or 0)
        pid = self.pid
        mem_cid = getattr(self.ai, "task_assign", {}).get("memory", "")
        profile = self.ai.task_profile("memory", fallback=self.profile()["config_id"]) if mem_cid else self.profile(isolated=True)
        self._dream_busy = True
        started = time.monotonic()
        self.log(f"DREAM start day={today} msgs={len(recent)}")

        def work():
            reply, err = "", ""
            try:
                reply = self.chat_fn(dict(profile, _task="记忆整理", _task_effort="medium"), DREAM_PROMPT + comm_book.PROMPT, [{"role": "user", "content": body}],
                                     max_tokens=MEM_TOKENS, temperature=0.2, timeout=CHAT_TIMEOUT, cache=False, think=True,
                                     on_usage=lambda t, c: self.log(f"USAGE dream input={t} cached={c}"))
            except ai_assist.AIError as e:
                err = e.message
            except Exception as e:      # noqa: BLE001
                err = type(e).__name__
            self.log(f"DREAM {'FAIL ' + err if err else 'ok'} {time.monotonic() - started:.1f}s chars={len(reply)}")
            with self._lock:
                self._dream_results.append((reply, err, upto, clear_snap, today, pid, recent, revision))

        threading.Thread(target=work, daemon=True).start()
        return True

    def _dream_finish(self, reply: str, err: str, upto: int, clear_snap: int, today: str, pid: str, evidence=(), revision=None):
        from comm.comm_memory import parse_dream_result, apply_dream_live_removals
        self._dream_busy = False
        if pid != self.pid or not self.leader():
            return
        if int(self.cfg.get("clear_ts") or 0) > int(clear_snap):
            self._dream_next = self._ms() + 3 * 3600 * 1000
            return
        parsed = parse_dream_result(reply) if (not err and reply) else None
        if not parsed:
            self._dream_next = self._ms() + 30 * 60 * 1000
            return
        now_ms = self._ms()
        if revision is not None and revision != self.cfg.get('mem_ts', 0):
            self._dream_next = now_ms + 60_000
            return
        valid = {m.get('uid') for m in evidence}
        for card in parsed.get('topic_cards', []):
            card['source_uids'] = [u for u in card.get('source_uids', []) if u in valid]
        changed = False
        try:
            changed = comm_book.ingest(self.cfg, comm_book.unpack(reply), evidence, now_ms)
            if parsed["mem_auto"]:
                clean_auto = comm_book.safe_summary(self.cfg, parsed["mem_auto"], evidence)
                if clean_auto and clean_auto != str(self.cfg.get("mem_auto") or ""):
                    self.cfg["mem_auto"] = clean_auto
                    self.cfg["mem_auto_ts"] = max(now_ms, int(self.cfg.get("mem_auto_ts") or 0) + 1)
                    changed = True
        except Exception as e:      # noqa: BLE001 — 同上: 不能卡死 tick 或每个 tick 重发
            self.log(f"DREAM ingest FAIL {type(e).__name__}: {e}")
            self._dream_next = now_ms + 30 * 60 * 1000
            return
        if parsed["remove_live_ids"]:
            new_live, removed = apply_dream_live_removals(str(self.cfg.get("mem_live") or ""), parsed["remove_live_ids"])
            if removed:
                self.cfg["mem_live"] = new_live
                self.cfg["mem_live_ts"] = max(now_ms, int(self.cfg.get("mem_live_ts") or 0) + 1)
                self.log(f"DREAM cleaned live ids={removed}")
                changed = True
        extras_present = any(
            str(parsed.get(k) or "").strip() for k in
            ("tomorrow_hook", "observation", "today_brief", "yesterday_recap", "study_warmup", "focus_guard", "life_plan")
        ) or bool(parsed.get("proactive_pool") or parsed.get("topic_cards")) or str(parsed.get("tomorrow_tone") or "normal") != "normal"
        # 合法但完全空的响应不能把当天标成已整理，否则偶发空响应会吞掉一次整理机会。
        if not changed and not extras_present:
            self._dream_next = self._ms() + 30 * 60 * 1000
            return
        # 夜间批处理扩展：次日预热卡片 / 主动开口池 / 生活线预排 / 家教捎话 / 书桌留物
        comm_book.capture(self.cfg, now_ms, evidence)
        comm_book.project(self.cfg, today)
        self._apply_dream_extras(parsed, today)
        # 零 Token 夜间本地整理：顺手归档超出 KEEP 的旧消息并清理过期临时文件
        self._dream_local_housekeeping()
        self.cfg["dream_day"] = today
        old_upto = int(self.cfg.get("mem_upto") or 0)
        has_older_unprocessed = any(
            m.get("role") in ("me", "ai") and not m.get("hold") and "pending_reply" not in m
            and old_upto < int(m.get("ts") or 0) < upto
            for m in self.messages
        )
        if upto > old_upto and not has_older_unprocessed:
            self.cfg["mem_upto"] = upto
        if changed:
            self.cfg["mem_ts"] = max(now_ms, int(self.cfg.get("mem_ts") or 0) + 1,
                                     int(self.cfg.get("mem_auto_ts") or 0), int(self.cfg.get("mem_live_ts") or 0))
        self._dream_next = now_ms + 3 * 3600 * 1000
        self.save_chat()
        self._changed()
        if changed:
            self._push()

    def _dream_daily_context(self, today: str) -> str:
        """汇总今日专注/作息与课程简况，作为 Dreaming 夜间预热的轻量输入。"""
        parts = []
        try:
            cond = self.cfg.get("cond_days") or {}
            row = cond.get(today)
            if isinstance(row, (list, tuple)) and len(row) == 2:
                parts.append(f"- 今日专注 {row[0] / 3600.0:.1f}h，空闲 {row[1] / 3600.0:.1f}h")
        except Exception as e:      # noqa: BLE001
            self.log(f"DREAM daily cond_days FAIL {type(e).__name__}: {e}")
        try:
            st_txt = self.state_text() if hasattr(self, "state_text") else ""
            if st_txt:
                first_line = str(st_txt).strip().splitlines()[0][:120]
                if first_line:
                    parts.append(f"- 当前状态：{first_line}")
        except Exception as e:      # noqa: BLE001
            self.log(f"DREAM daily state FAIL {type(e).__name__}: {e}")
        return "\n".join(parts)

    def _dream_local_housekeeping(self):
        """睡眠期零 Token 本地维护：归档超长对话历史、清理 OIT 过期临时文件。"""
        try:
            if len(self.messages) > KEEP:
                from comm.comm_memory import archive_append
                cut = -(-(len(self.messages) - KEEP) // HISTORY_STEP) * HISTORY_STEP
                archived = archive_append(self.dir, self.pid, self.messages[:cut])
                if archived >= 0:
                    self.cfg["msg_gone"] = int(self.cfg.get("msg_gone") or 0) + sum(
                        1 for m in self.messages[:cut] if m.get("role") in ("me", "ai") and not m.get("hold"))
                    self.messages = self.messages[cut:]
        except Exception as e:      # noqa: BLE001
            self.log(f"DREAM housekeeping archive FAIL {type(e).__name__}: {e}")
        try:
            import tempstore
            if hasattr(tempstore, "cleanup_stale"):
                tempstore.cleanup_stale()
        except Exception as e:      # noqa: BLE001
            self.log(f"DREAM housekeeping tempstore FAIL {type(e).__name__}: {e}")

    def _apply_dream_extras(self, parsed: dict, today: str):
        """将 Dreaming 夜间批处理产出的次日热记忆、主动开口池、生活线、家教捎话与书桌留物落盘。"""
        sender = str(self.persona_name() or "").replace(".txt", "").strip() or "Claudia"
        # 1. 次日预热全量卡片（写入聊天 cfg，供次日 Prompt 省 token、主动开口复用与生活线衔接）
        hook = str(parsed.get("tomorrow_hook") or "").strip()
        obs = str(parsed.get("observation") or "").strip()
        tone = str(parsed.get("tomorrow_tone") or "normal").strip()
        brief = str(parsed.get("today_brief") or "").strip()
        recap = str(parsed.get("yesterday_recap") or "").strip()
        study_warmup = str(parsed.get("study_warmup") or "").strip()
        focus_guard = str(parsed.get("focus_guard") or "").strip()
        proactive_pool = parsed.get("proactive_pool") or []
        life_plan = parsed.get("life_plan") or []
        if any((hook, obs, brief, recap, study_warmup, focus_guard, proactive_pool, life_plan)) or tone != "normal":
            self.cfg["dream_notes"] = {
                "day": today,
                "today_brief": brief,
                "yesterday_recap": recap,
                "proactive_pool": proactive_pool,
                "life_plan": life_plan,
                "study_warmup": study_warmup,
                "focus_guard": focus_guard,
                "tomorrow_hook": hook,
                "observation": obs,
                "tomorrow_tone": tone,
            }
        # 1b. 将 Dreaming 提炼的每日主题索引卡落盘，供冷归档语义混合检索回流
        topic_cards = parsed.get("topic_cards") or []
        if topic_cards:
            try:
                from comm.comm_memory import append_archive_index
                added_cards = append_archive_index(self.dir, self.pid, topic_cards, default_day=today)
                if added_cards:
                    self.log(f"DREAM indexed {added_cards} topic card(s)")
            except Exception as e:      # noqa: BLE001
                self.log(f"DREAM topic cards FAIL {type(e).__name__}: {e}")
        # 2. 发给课程模块家族家教的简短嘱托（仅在课程模块选中接收来信的预设时生效）
        notes = parsed.get("teacher_notes") or []
        if notes:
            try:
                from course.course_ai import get_course_ai_store
                ai_store = get_course_ai_store(self.dir)
                added = ai_store.add_teacher_notes(notes, sender=sender)
                if added:
                    self.log(f"DREAM delivered {added} teacher note(s) from {sender}")
            except Exception as e:      # noqa: BLE001
                self.log(f"DREAM teacher notes FAIL {type(e).__name__}: {e}")
        # 3. 书桌留物（在用户房间的书桌上放一件小便签/信件/物件，可收入三层储物柜）
        desk_item = parsed.get("desk_item")
        if isinstance(desk_item, dict) and desk_item.get("title") and desk_item.get("content"):
            try:
                rstore = getattr(self, "room_store", None)
                if rstore is None:
                    from comm.comm_room import RoomStore
                    rstore = RoomStore(self.dir)
                rstore.place_desk_item(
                    "my_home",
                    title=str(desk_item["title"]),
                    content=str(desk_item["content"]),
                    sender=sender,
                    kind=str(desk_item.get("kind") or "note"),
                )
                if callable(getattr(self, "on_room_changed", None)):
                    try:
                        self.on_room_changed()
                    except Exception as e:      # noqa: BLE001
                        self.log(f"DREAM on_room_changed FAIL {type(e).__name__}: {e}")
                self.log(f"DREAM placed desk item '{desk_item['title']}' from {sender}")
            except Exception as e:      # noqa: BLE001
                self.log(f"DREAM desk item FAIL {type(e).__name__}: {e}")

    def conditional_protocol_note(self, kind: str = "user", status=None, pid: str = "",
                                  reading_context: str = "", has_image: bool = False,
                                  extra_text: str = "") -> str:
        """按本轮实时状态与输入，临时拼装仅在对应场景生效的规则提示。"""
        from comm.comm_persona import read_persona_rules, list_personas, pid_of, sleep_delay_norm
        from comm.comm_rules import tension_rules
        from comm.comm_interaction import offenses_active
        target_pid = pid or self.pid
        owner_name = next((n for n in list_personas(self.personas) if pid_of(n) == target_pid), self.persona_name())
        st = self._state_of(target_pid)
        persona_text = read_persona_rules(self.personas, owner_name)
        d = self._interaction_prepare(target_pid, status)
        msgs = st.get("messages") if isinstance(st, dict) else self.messages
        pending_parts = [str(extra_text or "")]
        has_irony = False
        music_attached = False
        for m in reversed(msgs or []):
            if m.get("role") == "ai" and not m.get("hold") and "pending_reply" not in m:
                break
            if m.get("role") == "me":
                pending_parts.append(str(m.get("text") or ""))
                api_txt = str(m.get("api") or "")
                if IRONY_NOTE in api_txt:
                    has_irony = True
                if "演奏复盘" in api_txt or "原曲解析" in api_txt:
                    music_attached = True
                if m.get("img"):
                    has_image = True
        user_text = "\n".join(p for p in pending_parts if p).strip()
        near_sleep = False
        has_schedule = False
        if status and status.get("kind"):
            has_schedule = True
            if status.get("kind") == "sleep":
                near_sleep = True
            elif status.get("end"):
                try:
                    near_sleep = (status["end"] - self.now()).total_seconds() <= 3600
                except Exception:
                    pass
        else:
            try:
                _entries, _probs, _rt = self._info_of(owner_name)
                has_schedule = bool(_rt or _entries)
            except Exception as e:      # noqa: BLE001
                self.log(f"SCHEDULE probe FAIL {type(e).__name__}: {e}")
        mem_live = str(st.get("mem_live") or "") if isinstance(st, dict) else ""
        has_sermon_mem = any(k in mem_live for k in ("说教", "抵触", "违约", "熬夜未改", "拖延未改", "敷衍"))
        has_sermon = ("sermon_resistance" in persona_text) or bool(tension_rules(persona_text))
        is_primary = self.is_primary_persona(owner_name) if hasattr(self, "is_primary_persona") else True
        rel_pending = bool(self._relationship_pending_user()) if is_primary and hasattr(self, "_relationship_pending_user") and target_pid == self.pid else False
        eff_related = bool(self.effective_related(owner_name)) if hasattr(self, "effective_related") else (
            bool(self.related()) if (target_pid == self.pid and hasattr(self, "related")) else bool((st or {}).get("love"))
        )
        return conditional_protocol_note(
            user_text=user_text,
            kind=kind,
            is_claudia_persona=is_claudia(owner_name),
            has_schedule=has_schedule,
            near_sleep=near_sleep,
            sleep_delay_active=bool(sleep_delay_norm((st or {}).get("sleep_delay"))),
            has_sermon_rules=has_sermon,
            has_sermon_memory=has_sermon_mem,
            has_image=has_image,
            answer_images_on=bool(self.answer_images_on()) if hasattr(self, "answer_images_on") else False,
            active_offenses=len(offenses_active(d)),
            valence=float(d.get("valence") or 0.0),
            tension=float(d.get("tension") or 0.0),
            burst_active=bool(d.get("burst_until")),
            music_playing=bool(getattr(getattr(self, "music_player", None), "is_playing", False)),
            music_attached=music_attached,
            net_phase=self.net_phase() if hasattr(self, "net_phase") else "",
            related=eff_related,
            allow_relationship=is_primary,
            relationship_pending=rel_pending,
            reading_mode=bool(getattr(self, "reading_mode", False)) if target_pid == self.pid else False,
            reading_context=reading_context,
            coread_asking=bool(getattr(self, "coread_ask", None)) if target_pid == self.pid else False,
            has_irony=has_irony,
        )

    def _request(self, kind: str, extra=None, reading_context: str = ""):
        from comm.comm_persona import dir_scope
        with dir_scope():
            return self._request_inner(kind, extra, reading_context)

    def _request_inner(self, kind: str, extra=None, reading_context: str = ""):
        if self.busy:
            self._again = True
            return
        if not extra and self._relationship_user(kind, reading_context):
            return
        self._follow_at = 0                                # 有新请求了: 排着的第二次调用取消 (用户又说了 / 主动发 / 重试)
        self._follow_msg = ""
        self._req_ts = max([int(m.get("ts") or 0) for m in self.messages if m.get("role") == "me"] or [0])
        self._active_reply_after = max((int(m.get("reply_after") or 0) for m in self.messages
                                        if m.get("role") == "me" and int(m.get("ts") or 0) <= self._req_ts), default=0)
        batch = self._reply_begin()
        if kind == "retry":
            _sent = (self.cfg.get("retry") or {}).get("sent_parts")
            if isinstance(_sent, list):
                batch.sent_parts = [str(x) for x in _sent if str(x or "").strip()]
        profile = self.profile()
        system = self.persona_system_for(self.persona_name(), self.split_on())
        dynamic = self.memory_block() + self.joint_system_note()
        query = next((m.get('text', '') for m in reversed(self.messages) if m.get('role') == 'me'), '') if kind == 'user' else ''
        dynamic += self.memory_recall(query)
        who = str(self.cfg.get("user_profile") or "").strip()[:MAX_PROFILE]
        if who and first_turn(self.messages):              # 身份背景: 只在这段对话的第一轮发一次
            dynamic += "\n\n以下是用户的身份背景(用户自己填写):\n" + who
        msgs = api_messages(self.messages, include_latest_api=True)
        reading_context = str(reading_context or "").strip()[:18000]
        if reading_context:
            if reading_context.startswith("[课程原文参考]"):
                context = oit_text("当前长期课程交卷临时原文参考（仅用于本轮点评核对原文细节，不写入长期聊天记录，不要伪称读过全书）：\n" + reading_context)
            else:
                context = oit_text("当前 OIT 共读阅读上下文 (来自本机书库的当前可见页; 仅用于本轮回答, 不要伪称读过全书):\n" + reading_context)
            if msgs and msgs[-1]["role"] == "user":
                msgs[-1]["content"] += "\n\n" + context
            else:
                msgs.append({"role": "user", "content": context})
        system, msgs = cache_layout(profile, system, dynamic, msgs)     # Gemini: 动态块贴到最后一条用户消息 (system 要逐字节不变)
        if extra:
            if msgs and msgs[-1]["role"] == "user":
                msgs[-1]["content"] += "\n\n" + extra[1]
            else:
                msgs.append({"role": "user", "content": extra[1]})
        if self._reply_rewrite:
            correction = oit_text("用户在你分条回复期间发来了新消息。尚未发出的旧内容已取消；历史中的 assistant 消息都是已经发出的。请根据用户最新消息改写尚未发送的后续内容，不要重复已发出的消息。")
            if msgs and msgs[-1]["role"] == "user":
                msgs[-1]["content"] += "\n\n" + correction
            else:
                msgs.append({"role": "user", "content": correction})
            self._reply_rewrite = False
        status = self.other_status()
        d = self._interaction_prepare()
        self._interaction_turn = (self._interaction_special(status),
                                  int(status["end"].timestamp() * 1000) if status.get("end") else 0, bool(d["shame_turns"]))
        same_room = self.same_room_with_user() if hasattr(self, "same_room_with_user") else False
        note = oit_text(self.state_text() + "\n" + self.interaction_note(status, same_room=same_room) + "\n" + self._interaction_judge_note(kind))
        r_note = self.realism_note(commit=False) if hasattr(self, "realism_note") else ""
        self._pending_life_progress_day = self.now().date().isoformat() if "[OIT_DAILY_PROGRESS]" in r_note else ""
        if r_note:
            note += "\n" + r_note
        from comm.comm_memory import dream_life_plan_line
        now_dt = self.now()
        lp_note = dream_life_plan_line(self.cfg.get("dream_notes") or {}, now_dt.date().isoformat(), now_dt.hour)
        if lp_note:
            note += "\n" + lp_note
        rm_note = self.room_status_note() if (same_room and hasattr(self, "room_status_note")) else ""
        if rm_note:
            note += "\n" + rm_note
        if self._rt:
            note += "\n" + self._rt_note(self.now())
        image = self._request_image
        self._request_image = None
        self._request_image_path = ""
        if not image and kind in ("user", "retry") and hasattr(self, "chat_image_path"):
            for m in reversed(self.messages):
                if m.get("role") == "ai" and not m.get("hold") and "pending_reply" not in m:
                    break
                if m.get("role") == "me" and not m.get("no_reply") and int(m.get("ts") or 0) <= self._req_ts and m.get("img"):
                    img_file = self.chat_image_path(m["img"])
                    if img_file and os.path.isfile(img_file):
                        try:
                            if os.path.getsize(img_file) <= ai_assist.OCR_MAX_BYTES:
                                with open(img_file, "rb") as f:
                                    image = f.read()
                        except OSError:
                            pass
                    if image:
                        break
        cond_note = self.conditional_protocol_note(
            kind=kind, status=status, reading_context=reading_context,
            has_image=bool(image), extra_text=str(extra[0] if extra else ""),
        )
        if cond_note:
            note += "\n" + cond_note
        if getattr(self, "_format_warnings", None):
            fmt_warns, self._format_warnings = self._format_warnings, []
            note += ("\n【上次回复格式提醒】你上一轮回复存在格式偏差（" + "；".join(fmt_warns)[:400]
                     + "），系统已自动容错或重试修正。本轮请严格遵守工具参数定义（字段名、类型、范围及 refuse/silent 独占规则），避免再犯。")
        if kind == "retry" and batch.sent_parts:
            note += ("\n" + oit_text(
                "你上一轮已经发出并显示在聊天里的内容仍然保留（如下）。重试时请不要原样重复这些已显示的内容，"
                "只补写尚未发出的后续部分；如需更正，直接给出新的后续内容：\n"
                + "\n---\n".join(batch.sent_parts)[-4000:]
            ))
        if msgs and msgs[-1]["role"] == "user":
            msgs[-1]["content"] += "\n\n" + note
        else:
            msgs.append({"role": "user", "content": note})
        self._active_image = image
        self._answer_image_pending = None
        if image and msgs and msgs[-1]["role"] == "user":
            mime = ai_assist.image_mime(image)
            if mime:
                msgs[-1]["content"] = ai_assist.image_content(profile, image, mime, str(msgs[-1]["content"]))
        epoch = self._epoch
        self.busy = True
        self.busy_since = time.monotonic()
        started = time.monotonic()
        def _content_chars(c):
            if isinstance(c, list):
                return sum(len(str(p.get("text") or "")) for p in c if isinstance(p, dict) and "text" in p)
            return len(str(c or ""))
        self.log(f"REQ {kind} start model={profile.get('model')} host={urlsplit_host(profile.get('base_url'))} "
                 f"msgs={len(msgs)} chars={sum(_content_chars(m['content']) for m in msgs) + len(system)}")
        self._changed()

        def used(tokens, cached):
            self.log(f"USAGE {kind} input={tokens} cached={cached}")

        mental_reason = ""
        mental_task = ""
        if kind in ("user", "retry"):
            pending_user = []
            pending_uids = set()
            pending_msgs = []
            for message in reversed(self.messages):
                if message.get("role") == "ai":
                    break
                if message.get("role") == "me" and int(message.get("ts") or 0) <= self._req_ts:
                    pending_user.append(str(message.get("text") or ""))
                    pending_msgs.append(id(message))
                    if message.get("uid"):
                        pending_uids.add(message["uid"])
            mental_text = "\n\n".join(reversed(pending_user)).strip()
            mental_reason = mental_text_reason(mental_text)
            if mental_reason:
                pending_obj_ids = set(pending_msgs)
                hist_pool = [
                    m for m in self.messages
                    if m.get("role") in ("me", "ai") and not m.get("hold") and "pending_reply" not in m
                    and id(m) not in pending_obj_ids
                    and not (m.get("uid") and m["uid"] in pending_uids)
                ][-15:]
                context = []
                for message in hist_pool:
                    role = "用户" if message.get("role") == "me" else "AI"
                    content = str(message.get("text") or "").strip()
                    if content:
                        context.append(f"{role}: {content[:2000]}")
                tail_header = "\n\n当前待回复的用户原话:\n"
                cur_text = mental_text[:7200]
                prefix_header = "最近15条聊天消息:\n"
                room_left = max(0, 8000 - len(prefix_header) - len(tail_header) - len(cur_text))
                picked = []
                used = 0
                for item in reversed(context):
                    extra_len = len(item) + (2 if picked else 0)
                    if used + extra_len > room_left:
                        if not picked and room_left > 20:
                            picked.append(item[-room_left:])
                        break
                    picked.append(item)
                    used += extra_len
                picked.reverse()
                mental_task = prefix_header + "\n\n".join(picked) + tail_header + cur_text

        why = self.think_reason(kind)
        think_kw = {"think": True} if why else {}           # 只在开的时候带这个参数 (别的 chat_fn 不用认识它)
        if why:
            self.log(f"THINK {kind} on: {why}")

        if self.net_active():                               # 限时网络开着: 请求带上联网搜索 (只在开的时候带这个参数)
            think_kw["web"] = True
            self.log(f"NET {kind} 带联网搜索 (还剩 {max(0, int(self._net().get('until') or 0) - self._ms()) // 1000} 秒)")

        ask_turn = [0]

        def ask(m):
            ask_turn[0] += 1
            turn = ask_turn[0]
            with self._lock:
                self._reply_events.append((batch, turn, ""))

            def round_delta(text):
                with self._lock:
                    self._reply_events.append((batch, turn, text))

            kwargs = dict(max_tokens=CHAT_TOKENS, temperature=CHAT_TEMPERATURE, timeout=CHAT_TIMEOUT,
                          cache=True, on_usage=used, tools=True, **think_kw)
            if self.chat_fn is ai_assist.chat_messages:
                kwargs["on_delta"] = round_delta
                kwargs["room_action"] = same_room
                kwargs["reading_tools"] = bool(getattr(self, "reading_mode", False))
                kwargs["answer_image"] = bool(self.answer_images_on()) if hasattr(self, "answer_images_on") else False
            fn = self.remote_chat if profile.get("kind") == "device" and callable(self.remote_chat) else self.chat_fn
            room = same_room or self.scenario_on()
            level = "high" if mental_task else think_effort_level(why) if why else "medium" if room else "low"
            selected = dict(profile, _task="情景小屋" if room else "日常沟通",
                            _task_effort=level if self.think_auto() else "")
            return fn(selected, system, m, **kwargs)

        def work():
            try:
                convo = list(msgs)
                if mental_task:
                    try:
                        analysis = self.subagent_call(
                            "mental_health", f"{self.persona_name()}:{self.pid}", mental_task,
                            max_tokens=700, temperature=0.1, timeout=180)
                        if analysis:
                            mental_note = oit_text(
                                "心理子代理内部分析（用户不可见；仅供你组织本轮回复，不能提及子代理或分析过程）:\n" + analysis)
                            if convo and convo[-1].get("role") == "user":
                                last_content = convo[-1].get("content")
                                if isinstance(last_content, list):
                                    parts = [dict(part) if isinstance(part, dict) else part for part in last_content]
                                    merged = False
                                    for idx in range(len(parts) - 1, -1, -1):
                                        if isinstance(parts[idx], dict) and "text" in parts[idx]:
                                            parts[idx]["text"] = str(parts[idx].get("text") or "") + "\n\n" + mental_note
                                            merged = True
                                            break
                                    if not merged:
                                        parts.append({"text": mental_note} if profile.get("protocol") == "gemini"
                                                     else {"type": "text", "text": mental_note})
                                    convo[-1] = dict(convo[-1], content=parts)
                                else:
                                    convo[-1] = dict(convo[-1], content=str(last_content or "") + "\n\n" + mental_note)
                            else:
                                convo.append({"role": "user", "content": mental_note})
                            self.log(f"MENTAL subagent ok reason={mental_reason} chars={len(analysis)}")
                    except Exception as e:  # noqa: BLE001
                        self.log(f"MENTAL subagent FAIL {type(e).__name__}")
                    if batch.cancelled or self._epoch != epoch:
                        self._active_image = None
                        with self._lock:
                            self._results.append((kind, extra, "", "", epoch, None, batch, ""))
                        return
                reply = ask(convo)
                op = None
                from ai_assist.ai_tools import unpack
                if unpack(reply) is not None:
                    op, reply = self._tool_rounds(ask, convo, reply, kind, epoch)
                if unpack(reply) is None and _OP_RE.search(reply):          # 注入式自检保留旧协议
                    if kind in OP_KINDS:
                        op, reply = self._operation_rounds(ask, convo, reply, bool(extra))
                    else:                                                 # 追问 / 回应接受拒绝时写了: 告诉对方不行, 让它重新回复 (不然去掉 [] 后常常什么也不剩, 这条被丢掉, 对方还以为发出去了)
                        reply = self._operation_refused(ask, convo, reply, kind, bool(extra))
                # 对方回 [refuse to reply][contract] = 要词条库: 把资料给它, 再调用一次让它回复用户 (资料不写进记录)
                for _ in range(MAX_INFO_ROUNDS):
                    tags = info_tags(reply)
                    blocks, own, cond = [], [], []
                    for t in tags:
                        if t == COND_TAG:
                            try:
                                cond.append(self.condition_text())
                            except Exception as e:      # noqa: BLE001
                                self.log(f"COND FAIL {type(e).__name__}: {e}")
                            continue
                        if t == MSGS_TAG:
                            cond.append(self.messages_text())
                            continue
                        try:
                            ob = self.routine_info(t)                       # 有日程文件的人设: 对方自己的 OIT 数据 (OIT 按日程实时算出)
                            b = ob or str(self.info_fn(t) or "")
                        except Exception:       # noqa: BLE001
                            ob, b = "", ""
                        if b:
                            (own if ob else blocks).append(f"【{t}】\n{b}")
                    if not blocks and not own and not cond:
                        break
                    text = "\n\n".join(cond)
                    if own:
                        text += ("\n\n" if text else "") + ("(OIT 系统提供, 用户看不到) 以下是你自己的 OIT 数据 (OIT 按你的日程实时算出, 只有已经发生的部分, 之后的还没有):\n\n"
                                 + "\n\n".join(own) + "\n\n请据此回答, 这是你自己的数据, 不是用户的; 不要编造里面没有的内容.")
                    if blocks:
                        text += (("\n\n" if text else "(OIT 系统提供的参考模板, 用户看不到)\n\n") + ("另外这些只是参考模板:\n\n" if own else "")
                                 + "\n\n".join(blocks)
                                 + "\n\n以上模板只是**参考模板** (格式; <尖括号> 里是占位符), 不是用户的真实数据. 请参照这个格式和写法, 根据人设自己填写具体内容,"
                                   " 不要把它说成是用户的数据.")
                    text += " 回复用户上面的消息. 如果此刻仍然不方便回复, 返回" + REFUSE + "."
                    convo = convo + [{"role": "assistant", "content": reply}, {"role": "user", "content": oit_text(text)}]
                    reply = ask(convo)
                if kind in ("proactive", "net", "net_again") and is_refusal(reply) and not info_tags(reply):       # 主动发起的对话 / 搜索那次请求不能 [refuse to reply]: 再要求一次 (告白可以: 对方判断不合适就是不告白)
                    self.log(f"PRO {kind} 回了 [refuse to reply]: 不允许, 再要求一次")
                    convo = convo + [{"role": "assistant", "content": reply},
                                     {"role": "user", "content": oit_text(NET_NO_REFUSE if kind in ("net", "net_again") else PRO_NO_REFUSE)}]
                    reply = ask(convo)
                    if unpack(reply) is not None and unpack(reply)["name"] not in ("", "oit_reply"):
                        retry_op, reply = self._tool_rounds(ask, convo, reply, kind, epoch)
                        op = op or retry_op
                res = (kind, extra, reply, "", epoch, op, batch, "")
                self.log(f"REQ {kind} ok {time.monotonic() - started:.1f}s reply_chars={len(reply)}")
            except ai_assist.AIError as e:
                res = (kind, extra, "", e.message, epoch, None, batch, e.kind)
                self.log(f"REQ {kind} FAIL {time.monotonic() - started:.1f}s {e.kind}: {e.message}"
                         + (f" (系统代理 {ai_assist.proxy_hint()})" if e.kind == "network" else ""))
            except Exception as e:      # noqa: BLE001
                res = (kind, extra, "", f"{type(e).__name__}", epoch, None, batch, "")
                self.log(f"REQ {kind} FAIL {time.monotonic() - started:.1f}s {type(e).__name__}: {e}")
            self._active_image = None
            with self._lock:
                self._results.append(res)
        threading.Thread(target=work, daemon=True).start()
