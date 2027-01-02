import json
import re
import threading
from datetime import datetime

import ai_assist

from .comm_const import CHAT_TIMEOUT, PROACTIVE_LATE
from .comm_persona import read_persona, relationship_part_norm, relationship_result_norm
from .comm_util import oit_text

DAY = 86_400_000
TAG = "[系统·关系]"
USER_PASS = TAG + " 本轮允许接受用户的关系请求。"
TALK = TAG + " 先征询谈话"
REQUEST = re.compile(r"/relationship\b|(?:确定|确立|建立|确认|发展|正式开始)(?:我们的?|一段)?(?:亲密|恋爱|伴侣)?关系|(?:做|当|成为)(?:我的?|你的?)?(?:恋人|伴侣|女朋友|男朋友|对象)|(?:我们|咱们)(?:可以|能不能|要不要|正式)?在一起|\b(?:be my (?:partner|girlfriend|boyfriend)|make (?:our relationship|it) official|can we be together|will you date me)\b", re.I)
SUBJECTIVE = re.compile(r"(?m)^\s*(\d+)\.\s*(\[关键素养\])?\s*([^:：\n]+)[:：]")


def relationship_text(current, previous):
    if not current:
        return ""
    lines = ["【亲密关系条件列表】"]
    for category, title in (("subjective", "主观条件"), ("objective", "客观条件")):
        part = current[category]
        lines.append(title)
        for row in part["conditions"]:
            status = {"pass": "通过", "fail": "不通过", "unknown": "证据不足"}[row["status"]]
            details = "；".join(row[key] for key in ("current", "requirement", "evidence") if row.get(key))
            lines.append(f"- {row['condition']}：{status}" + (f"（{details}）" if details else ""))
        if part["summary"]:
            lines.append(part["summary"])
        lines.append(title + "：" + ("通过" if part["pass"] else "不通过"))
    if previous:
        ranks = {"fail": 0, "unknown": 0, "pass": 1}
        changes = []
        for category in ("subjective", "objective"):
            before = {row["id"]: row for row in previous[category]["conditions"]}
            for row in current[category]["conditions"]:
                old = before.get(row["id"])
                if old and old["condition"] == row["condition"]:
                    difference = ranks[row["status"]] - ranks[old["status"]]
                    if difference:
                        changes.append((difference, row["condition"]))
        total = sum(change for change, _ in changes)
        lines.append("与上次相比：" + ("有进步" if total > 0 else "有退步" if total < 0 else "没有净变化"))
        lines.extend(f"- {'进步' if change > 0 else '退步'}：{name}" for change, name in changes)
    lines.append(current["result"])
    return "\n".join(lines)


class RelationshipMixin:
    def relationship_text(self, pid=None):
        state = relationship_result_norm(self._state_of(pid or self.pid).get("relationship"))
        return relationship_text(state["current"], state["previous"])

    def _relationship_accept_allowed(self, request_ts=None):
        if hasattr(self, "is_primary_persona") and not self.is_primary_persona():
            return False
        state = relationship_result_norm(self.cfg.get("relationship"))
        request = self._relationship_pending_user()
        return bool(request and (request_ts is None or int(request["ts"]) == int(request_ts))
                    and int(request["ts"]) == state["user_ts"] and self._ms() < state["user_cool"]
                    and state["current"].get("trigger") == "user"
                    and state["current"].get("result") == "全部通过" and not self.offense_blocked())

    def _relationship_set(self, **changes):
        state = relationship_result_norm(self.cfg.get("relationship"))
        state.update(changes)
        state["ts"] = max(self._ms(), state["ts"] + 1, int(self.cfg.get("clear_ts") or 0) + 1)
        self.cfg["relationship"] = relationship_result_norm(state)
        self.save_chat()
        self._push()

    def _relationship_pending_user(self):
        for message in reversed(self.messages):
            if message.get("role") == "ai" and not message.get("hold") and "pending_reply" not in message:
                break
            if message.get("role") == "me" and not message.get("no_reply") and REQUEST.search(message.get("text", "")):
                return message
        return None

    def _relationship_user(self, kind, reading_context=""):
        if (hasattr(self, "is_primary_persona") and not self.is_primary_persona()) or self.related() or kind not in ("user", "retry"):
            return False
        state = relationship_result_norm(self.cfg.get("relationship"))
        latest = next((message for message in reversed(self.messages) if message.get("role") == "me"), {})
        if state["pending"] and latest.get("ts", 0) > state["pending_ts"]:
            anchor = next((message for message in self.messages if message.get("uid") == state["pending_key"]), None)
            if anchor and not anchor.get("hold") and "pending_reply" not in anchor and latest["ts"] > int(anchor.get("shown") or anchor["ts"]):
                self._relationship_set(pending=False, pending_key="")
                if not self.offense_blocked() and not self.love_invite() and state["current"].get("result") == "全部通过":
                    self._relationship_set(special_cool=self._ms() + 5 * DAY)
                    self._trigger("love", TAG + " 用户已回应你想谈谈的邀请。只有对方愿意继续且现在仍合适才正式告白，否则自然回应或拒绝。\n" + self.relationship_text())
                    return True
        request = self._relationship_pending_user()
        if not request:
            return False
        if self._ms() < state["user_cool"]:
            allowed = state["user_ts"] == request["ts"] and state["current"].get("trigger") == "user" and state["current"].get("result") == "全部通过"
            self._relationship_user_reply(request["ts"], allowed, reading_context, cached=True)
            return True
        return self._relationship_start("user", request["ts"], reading_context)

    def _relationship_user_reply(self, request_ts, allowed, reading_context, cached=False):
        allowed = allowed and not self.offense_blocked()
        if allowed:
            prompt = USER_PASS + " 按人设与上下文回应，只有明确同意时提交 accept_relationship。"
        elif cached:
            prompt = TAG + " 用户再次要求确定关系，尚在两天冷却期。说明现在不能重新判定，不要接受。"
        else:
            prompt = TAG + " 这次不能接受确定关系。按列表指出一两项关键不足或证据缺口；若有上次结果，按真实变化给予恰当反馈。若列表全部通过但有未原谅冒犯，含蓄回应这个阻碍。"
        text = self.relationship_text()
        if not text and cached:
            text = TAG + " 本地没有可用的已通过条件列表，请拒绝并说明暂时无法重新判定。"
        body = prompt + ("\n" + text if text else "")
        self._request("user", (body, self._compose(self.now(), oit_text(body)), request_ts if allowed else 0), reading_context)

    def _relationship_start(self, trigger, request_ts=0, reading_context=""):
        if self.busy or not self.leader():
            return False
        owner, epoch = self.pid, self._epoch
        now = self.now()
        rules = read_persona(self.personas, self.persona_name())
        raw_history = [
            {"at": message.get("at"), "role": message["role"], "text": message["text"][:350]}
            for message in self.messages
            if message.get("role") in ("me", "ai") and not message.get("hold") and "pending_reply" not in message
        ][-80:]
        def relevant_rules(text):
            sections = re.split(r"(?m)(?=^【)", text)
            return "\n".join(section for section in sections if re.match(r"【[^】]*(?:关系|情感|契合)[^】]*】", section)) or text

        selected_rules = relevant_rules(rules)[:4200]
        raw_archive = []
        try:
            from comm.comm_memory import _load_archive_rows
            raw_archive = _load_archive_rows(self.dir, self.pid)[-80:]
        except (OSError, ValueError):
            pass
        # 先保最新 history，再去重装填 archive，确保序列化 JSON 严格小于 ai_subagent 48K 硬截断上限
        base_payload = {
            "persona_rules": selected_rules,
            "memory": [self.cfg.get("mem_auto", ""), self.cfg.get("mem_live", "")],
            "archive": [],
            "history": [],
            "now": now.isoformat(),
        }
        budget = 46000 - len(json.dumps(base_payload, ensure_ascii=False))
        seen_keys = set()
        history = []
        for item in reversed(raw_history):
            cost = len(json.dumps(item, ensure_ascii=False)) + 2
            if budget - cost < 0 and history:
                break
            budget -= cost
            history.append(item)
            seen_keys.add((item.get("at"), item.get("role"), item.get("text")))
        history.reverse()
        archive = []
        for row in reversed(raw_archive):
            item = {"at": row.get("at"), "role": row.get("role"), "text": str(row.get("text") or "")[:240]}
            k = (item.get("at"), item.get("role"), item.get("text"))
            if k in seen_keys:
                continue
            cost = len(json.dumps(item, ensure_ascii=False)) + 2
            if budget - cost < 0:
                break
            budget -= cost
            archive.append(item)
            seen_keys.add(k)
        archive.reverse()
        base_payload["history"] = history
        base_payload["archive"] = archive
        task = json.dumps(base_payload, ensure_ascii=False)
        profile = self.profile(isolated=True)
        call = self.remote_chat if profile.get("kind") == "device" and callable(self.remote_chat) else self.chat_fn
        self.busy = True
        import time
        self.busy_since = time.monotonic()
        self._changed()

        def work():
            subject = None
            try:
                raw = ai_assist.subagent_invoke(dict(profile, _module="memory"), "relationship", task, cache=True, max_tokens=2200,
                                               temperature=0, timeout=CHAT_TIMEOUT, chat=call)
                text = str(raw or "").strip()
                m_fence = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", text, re.I)
                if m_fence:
                    text = m_fence.group(1).strip()
                else:
                    start, end = text.find("{"), text.rfind("}")
                    if 0 <= start < end:
                        text = text[start:end + 1]
                data = json.loads(text)
                if isinstance(data, dict) and type(data.get("pass")) is bool and isinstance(data.get("conditions"), list):
                    subject = relationship_part_norm(data)
                    declarations = list(SUBJECTIVE.finditer(selected_rules))
                    if re.search(r"[一二三四五六七八九十]+项契合度", selected_rules) and declarations:
                        declared = {item.group(1): item for item in declarations}
                        assessed = {row["id"]: row for row in subject["conditions"]}
                        valid_ids = set(declared) == set(assessed)
                        if valid_ids:
                            for cid, item in declared.items():
                                assessed[cid]["condition"] = item.group(3).strip()
                                assessed[cid]["key"] = bool(item.group(2))
                        need = (len(declared) * 4 + 4) // 5     # 至少 80% 项确认 (十项 8、七项 6)
                        subject["pass"] &= valid_ids and len(assessed) == len(declared) and sum(row["status"] == "pass" for row in assessed.values()) >= need
                    subject["pass"] &= bool(subject["conditions"]) and any(row["status"] == "pass" for row in subject["conditions"]) and not any(row.get("key") and row["status"] != "pass" for row in subject["conditions"])
            except Exception as error:
                self.log(f"RELATION assessment FAIL {type(error).__name__}")
            with self._lock:
                self._relationship_results.append((owner, epoch, trigger, request_ts, reading_context, subject))

        threading.Thread(target=work, daemon=True).start()
        return True

    def _relationship_finish(self, owner, epoch, trigger, request_ts, reading_context, subject):
        self.busy = False
        self.busy_since = 0.0
        if owner != self.pid or epoch != self._epoch or self.hard_block() or not self.leader() or self.related():
            self._changed()
            if self._again and self.unanswered() and self.leader() and not self.hard_block():
                self._again = False
                self._ask_user()
            return
        state = relationship_result_norm(self.cfg.get("relationship"))
        now = self._ms()
        if subject is None:
            if trigger == "user":
                body = TAG + " 条件判定暂时不可用。请说明这次无法判定，不要接受或编造结果。"
                self._request("user", (body, self._compose(self.now(), oit_text(body)), 0), reading_context)
            self._changed()
            return
        rows = self.condition_state()
        objective = {"conditions": [{"id": key, "condition": label, "current": current, "requirement": need,
                                      "status": "pass" if passed else "unknown" if not current or "记录不足" in current else "fail"}
                                     for key, label, current, need, passed in rows],
                     "pass": bool(rows) and all(row[4] for row in rows)}
        passed = subject["pass"] and objective["pass"]
        current = {"ts": now, "trigger": trigger, "subjective": subject, "objective": objective,
                   "result": "全部通过" if passed else "不通过"}
        changes = {"current": current, "previous": state["current"]}
        if trigger == "user":
            changes.update(user_ts=request_ts, user_cool=now + 2 * DAY, pending=False, pending_key="")
        elif not passed:
            changes.update(special_cool=now + 5 * DAY, pending=False, pending_key="")
        self._relationship_set(**changes)
        if trigger == "user":
            self._relationship_user_reply(request_ts, passed, reading_context)
        elif not passed:
            self._trigger("relationship_hint", TAG + " 结合与上次的变化含蓄提示进步、退步或没变化。首次只含蓄提示现状。不要告白或透露判定机制。\n" + self.relationship_text())
        elif self._interaction_special(self.other_status()) and not self.offense_blocked() and not self.love_invite():
            self._trigger("relationship_talk", TALK + "。合适时只说你想和用户谈谈，等用户回应后再告白。本轮不要告白。若时机不合适，请拒绝回复。\n" + self.relationship_text())
        self._changed()

    def _relationship_special_check(self, now, cur):
        if hasattr(self, "is_primary_persona") and not self.is_primary_persona():
            return False
        state = relationship_result_norm(self.cfg.get("relationship"))
        if self.related() or self.love_invite() or state["pending"] or self._ms() < state["special_cool"] or self.offense_blocked():
            return False
        if not cur or (now - cur["start"]).total_seconds() > PROACTIVE_LATE:
            return False
        begin = int(cur["start"].timestamp() * 1000)
        if begin <= state["special_ts"]:
            return False
        if not self._relationship_start("special"):
            return False
        self._relationship_set(special_ts=begin, pending=False, pending_key="")
        return True
