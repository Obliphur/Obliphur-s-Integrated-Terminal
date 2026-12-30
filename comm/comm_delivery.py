# -*- coding: utf-8 -*-
"""完整气泡的流式分条、待发队列和插话撤销；不逐字展示。"""

import re

from .comm_interaction import tension_clean
from .comm_persona import uses_prefix
from .comm_reply import clean_reply, strip_irony, to_halfwidth
from .comm_util import is_claudia

MESSAGE_BREAK = "<oit_message>"
_MESSAGE_BREAK_RE = re.compile(r"^[ \t]*(?:<\s*oit[_-]message\s*>|&lt;\s*oit[_-]message\s*&gt;)[ \t]*$", re.IGNORECASE)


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
            if _MESSAGE_BREAK_RE.match(clean_line):
                text, _ = strip_irony("\n".join(self.lines).strip())
                if text:
                    out.append(text)
                self.lines = []
                continue
            self.lines.append(clean_line)
        if final:
            text, _ = strip_irony("\n".join(self.lines).strip())
            if text:
                out.append(text)
            self.lines = []
        return out


def reply_parts(text):
    return ReplyParts().feed(text, final=True)


def reply_sent_hit(sent_parts, skip, part):
    """重试回复重放了已经显示的旧分段时返回跳过后的位置；未命中返回 -1。"""
    text = str(part or "").strip()
    if not text:
        return -1
    for idx in range(max(0, int(skip)), len(sent_parts or [])):
        if str(sent_parts[idx] or "").strip() == text:
            return idx + 1
    return -1


def reply_delivered_parts(batch):
    """失败时已经真正显示（不再带 pending_reply）的文本分段，供下一轮重试去重。"""
    out = []
    for m in (batch.messages if batch else []):
        if "pending_reply" in m or m.get("_answer_image_slot"):
            continue
        text = str(m.get("text") or "").strip()
        if text:
            out.append(text)
    return out


class ReplyBatch:
    def __init__(self, epoch, source, after):
        self.epoch, self.source, self.after = epoch, source, after
        self.parser = ReplyParts()
        self.messages = []
        self.cancelled = False
        self.finished = False
        # 上一轮失败前已经显示的内容：重试时模型若从头重放，要跳过这些分段
        self.sent_parts = []
        self.sent_skip = 0
        self.sent_done = False
        self.replayed = False  # 完整响应只有已显示的正文，仍需结算本轮工具动作
        self.turn = 0  # ask() 调用轮次；跨轮次时清空上一轮流式残句与 parser 状态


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
        text = str(text or "").strip()
        if not text:
            return None
        is_img_slot = (text == ANSWER_IMAGE_TOKEN)
        pending = getattr(self, "_answer_image_pending", None) if is_img_slot else None
        if is_img_slot and not pending:
            return None
        m = self._add("ai", "[图片]" if is_img_slot else text)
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
        retracted_any = False
        for ev in events:
            if len(ev) == 3:
                batch, turn, text = ev
            else:
                batch, text = ev
                turn = batch.turn if batch else 0
            if batch is not self._reply_batch or batch.cancelled or batch.finished or batch.epoch != self._epoch or self.hard_block():
                continue
            if turn < batch.turn:
                continue
            if turn > batch.turn:
                if batch.turn > 0:
                    # 同一请求进入新一轮 ask()：收回上一轮流式预览/待发残句，重置 parser
                    retracted = self._reply_retract_shown(batch)
                    pending_n = sum(1 for m in batch.messages if "pending_reply" in m)
                    self._reply_discard(batch)
                    batch.messages = []
                    batch.parser = ReplyParts()
                    batch.sent_skip = 0
                    batch.sent_done = False
                    batch.replayed = False
                    if retracted:
                        retracted_any = True
                    if retracted or pending_n:
                        dirty = True
                batch.turn = turn
            if not text:
                continue
            for part in batch.parser.feed(text):
                part = tension_clean(part).strip()
                part, _ = clean_reply(part)
                part = part.strip()
                if is_claudia(self.persona_name()):
                    part = to_halfwidth(part)
                if part:
                    if batch.sent_parts and not batch.sent_done and batch.sent_skip < len(batch.sent_parts):
                        hit = reply_sent_hit(batch.sent_parts, batch.sent_skip, part)
                        if hit >= 0:
                            batch.sent_skip = hit
                            continue
                        batch.sent_done = True
                    self._reply_queue(part, batch)
                    dirty = True
        if dirty:
            self.save_chat()
        if retracted_any:
            self._changed()

    def _reply_discard(self, batch):
        if batch:
            doomed = {id(m) for m in batch.messages if "pending_reply" in m}
            self.messages[:] = [m for m in self.messages if id(m) not in doomed]
            self._reply_cancel_actions(doomed, batch.messages)

    def _reply_retract_shown(self, batch) -> int:
        """最终没有正文 (拒绝 / 沉默 / 空回复): 把这一批已经流式显示出去的残句也收回来。"""
        if not batch:
            return 0
        doomed = {id(m) for m in batch.messages if "pending_reply" not in m}
        if not doomed:
            return 0
        self._reply_cancel_actions(doomed, batch.messages)
        removed = [m for m in self.messages if id(m) in doomed]
        self.messages[:] = [m for m in self.messages if id(m) not in doomed]
        batch.messages[:] = [m for m in batch.messages if id(m) not in doomed]
        counted = sum(1 for m in removed if m.pop("_unread_counted", not self._is_viewing()))
        if counted > 0:
            self.unread = max(0, self.unread - counted)
        return len(removed)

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
        batch = batch or ReplyBatch(self._epoch, self._req_ts, self._active_reply_after)
        norm_parts = reply_parts(text)
        if batch.sent_parts:
            # 与流式路径用同一规则剥掉上一轮已显示的旧分段（重放整段时不能二次显示）
            kept = []
            skip = 0
            done = False
            for part in norm_parts:
                if not done and skip < len(batch.sent_parts):
                    hit = reply_sent_hit(batch.sent_parts, skip, part)
                    if hit >= 0:
                        skip = hit
                        continue
                    done = True
                kept.append(part)
            batch.replayed = bool(norm_parts) and not kept and not batch.messages
            if batch.replayed:
                # 只复用这轮请求已经展示的气泡，既不新建，也不再次计未读或响铃。
                uid = (self.cfg.get("retry") or {}).get("sent_uid")
                for m in reversed(self.messages):
                    if m.get("role") != "ai" or m.get("hold") or "pending_reply" in m:
                        continue
                    if uid:
                        if m.get("uid") == uid:
                            return m
                    elif int(m.get("ts") or 0) >= batch.source and m.get("text") == batch.sent_parts[-1]:
                        return m  # 兼容旧版未记录气泡 ID 的重试状态
                return None
            norm_parts = kept
        existing = [ANSWER_IMAGE_TOKEN if m.get("_answer_image_slot") else m["text"] for m in batch.messages]
        if norm_parts[:len(existing)] != existing:
            # 服务商改写了已预发的正文时，不把冲突内容追加为第二份回复。
            sent = [m for m in batch.messages if "pending_reply" not in m]
            self._reply_discard(batch)
            batch.messages = sent
            if sent:
                return sent[-1]
        for part in norm_parts[len(batch.messages):]:
            self._reply_queue(part, batch, ready=True)
        blocked = bool(self.blocked())
        for m in batch.messages:
            if "pending_reply" in m:
                if blocked:
                    m["reply_source"] = m.pop("pending_reply", None)
                    m.pop("reply_ready", None)
                else:
                    m["reply_ready"] = True
        return batch.messages[-1] if batch.messages else None
