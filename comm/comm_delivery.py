# -*- coding: utf-8 -*-
"""完整气泡的流式分条、待发队列和插话撤销；不逐字展示。"""

import re

from .comm_interaction import tension_clean
from .comm_persona import uses_prefix
from .comm_reply import strip_irony, to_halfwidth
from .comm_util import is_claudia

MESSAGE_BREAK = "<oit_message>"
_MESSAGE_BREAK_RE = re.compile(r"(?:<\s*oit[_-]message\s*>|&lt;\s*oit[_-]message\s*&gt;)", re.IGNORECASE)


class ReplyParts:
    """仅将代码围栏外独占一行的分隔符当作消息边界，兼容拆包。"""

    def __init__(self):
        self.tail = ""
        self.lines = []
        self.fence = ""

    def feed(self, delta, final=False):
        self.tail += delta
        lines = self.tail.split("\n")
        self.tail = "" if final else lines.pop()
        out = []
        for line in lines:
            stripped = line.strip()
            fence = re.match(r"^(`{3,}|~{3,})", stripped)
            if fence:
                marker = fence[1]
                if not self.fence:
                    self.fence = marker
                elif marker[0] == self.fence[0] and len(marker) >= len(self.fence) and not stripped[len(marker):].strip():
                    self.fence = ""
            clean_line = line.rstrip("\r")
            if self.fence:
                self.lines.append(clean_line)
                continue
            start = 0
            for match in _MESSAGE_BREAK_RE.finditer(clean_line):
                self.lines.append(clean_line[start:match.start()])
                text, _ = strip_irony("\n".join(self.lines).strip())
                if text:
                    out.append(text)
                self.lines = []
                start = match.end()
            self.lines.append(clean_line[start:])
        if final:
            text, _ = strip_irony("\n".join(self.lines).strip())
            if text:
                out.append(text)
            self.lines = []
        return out


def reply_parts(text):
    return ReplyParts().feed(text, final=True)


class ReplyBatch:
    def __init__(self, epoch, source, after):
        self.epoch, self.source, self.after = epoch, source, after
        self.parser = ReplyParts()
        self.messages = []
        self.cancelled = False
        self.finished = False


ANSWER_IMAGE_TOKEN = "<oit_answer_image>"


class DeliveryMixin:
    def _reply_begin(self):
        batch = ReplyBatch(self._epoch, self._req_ts, self._active_reply_after)
        self._reply_batch = batch
        return batch

    def _answer_image_delay_ms(self, pending: dict) -> int:
        if not pending or not uses_prefix(self.persona_name()):
            return 0
        src = str(pending.get("styled_answer") or pending.get("answer") or "")
        if not src:
            return 0
        d = self._typing_delay(src, self.persona_name()) * 0.2
        return max(0, round(d * 1000))

    def _reply_queue(self, text, batch, ready=False):
        from knowledge.kb_trace import strip_citations
        text, ids = strip_citations(text)
        if not text:
            return None
        is_img_slot = (str(text or "").strip() == ANSWER_IMAGE_TOKEN)
        pending = getattr(self, "_answer_image_pending", None) if is_img_slot else None
        if is_img_slot and not pending:
            return None
        m = self._add("ai", "[图片]" if is_img_slot else text)
        if ids:
            from knowledge import get_knowledge
            self._kb_citations_pending = get_knowledge(self.dir).resolve_citations(ids)
        if getattr(self, "_kb_citations_pending", None):
            m["kb_citations"] = self._kb_citations_pending
        # 未发出的正文仅本机持有；发送时才进入跨设备历史。
        m["pending_reply"] = batch.source
        m["reply_ready"] = ready
        m["hold"] = True
        m["reply_after"] = batch.after
        if is_img_slot:
            m["_answer_image_slot"] = True
            if not m.get("late"):
                prev_due = max([self._ms()] + [int(x.get("due") or 0) for x in self.messages if x is not m and x.get("hold")])
                m["due"] = max(prev_due + self._answer_image_delay_ms(pending), batch.after)
            else:
                m["due"] = max(int(m.get("due") or 0), batch.after)
        else:
            m["due"] = max(int(m.get("due") or 0), batch.after)
        batch.messages.append(m)
        return m

    def _reply_drain(self):
        with self._lock:
            events, self._reply_events = self._reply_events, []
        dirty = False
        for batch, text in events:
            if batch is not self._reply_batch or batch.cancelled or batch.finished or batch.epoch != self._epoch or self.hard_block():
                continue
            for part in batch.parser.feed(text):
                part = tension_clean(part).strip()
                if is_claudia(self.persona_name()):
                    part = to_halfwidth(part)
                if part:
                    self._reply_queue(part, batch)
                    dirty = True
        if dirty:
            self.save_chat()

    def _reply_discard(self, batch):
        if batch:
            doomed = {id(m) for m in batch.messages if "pending_reply" in m}
            self.messages[:] = [m for m in self.messages if id(m) not in doomed]
            self._reply_cancel_actions(doomed, batch.messages)

    def _reply_cancel_actions(self, doomed, candidates):
        for m in candidates:
            if id(m) in doomed:
                self._music_actions.pop(m["id"], None)
        joint = self._joint()
        if joint.get("state") == "queued" and any(id(m) in doomed and m["uid"] == joint.get("message") for m in candidates):
            self._joint_set({"state": ""})
        offer = self.cfg.get("coread_offer") or {}
        if offer.get("state") == "queued" and any(
                id(m) in doomed and m.get("uid") == offer.get("message") for m in candidates):
            self.cfg["coread_offer"] = {}
            self.save_cfg()

    def _reply_interrupt(self):
        """用户插话只撤销未发出的气泡，已显示的保留；旧回调随后失效。"""
        latest = max((int(m.get("ts") or 0) for m in self.messages if m["role"] == "me"), default=0)
        doomed = {
            id(m) for m in self.messages
            if ("pending_reply" in m and latest > m["pending_reply"])
            or (m.get("hold") and "reply_source" in m and latest > int(m["reply_source"]))
        }
        self._reply_cancel_actions(doomed, self.messages)
        self.messages[:] = [m for m in self.messages if id(m) not in doomed]
        batch = self._reply_batch
        interrupted = bool(doomed) or bool(self.busy and batch and batch.epoch == self._epoch and latest > batch.source)
        if self.busy and batch and batch.epoch == self._epoch and latest > batch.source:
            batch.cancelled = True
            self._again = True
        if interrupted:
            self._reply_rewrite = True
        return interrupted

    def _reply_complete(self, text, batch=None):
        """校验完整响应后补入尾段，已入队或已发出的前段不重复添加。"""
        from knowledge.kb_trace import strip_citations
        batch = batch or ReplyBatch(self._epoch, self._req_ts, self._active_reply_after)
        pairs = []
        for raw_part in reply_parts(text):
            clean_part, ids = strip_citations(raw_part)
            if clean_part:
                pairs.append((raw_part, clean_part, ids))
        norm_parts = [clean_part for _raw, clean_part, _ids in pairs]
        existing = [ANSWER_IMAGE_TOKEN if m.get("_answer_image_slot") else m["text"] for m in batch.messages]
        if norm_parts[:len(existing)] != existing:
            # 服务商改写了已预发的正文时，不把冲突内容追加为第二份回复。
            sent = [m for m in batch.messages if "pending_reply" not in m]
            self._reply_discard(batch)
            batch.messages = sent
            if sent:
                return sent[-1]
        for raw_part, _clean, _ids in pairs[len(batch.messages):]:
            self._reply_queue(raw_part, batch, ready=True)
        blocked = bool(self.blocked())
        for m in batch.messages:
            if "pending_reply" in m:
                if blocked:
                    m["reply_source"] = m.pop("pending_reply", None)
                    m.pop("reply_ready", None)
                else:
                    m["reply_ready"] = True
        return batch.messages[-1] if batch.messages else None
