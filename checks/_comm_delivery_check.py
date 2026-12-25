# -*- coding: utf-8 -*-
"""分隔符分条、完整气泡延时、插话重写与本机待发队列回归。"""
import os
import sys
import threading
import time
from datetime import datetime, timedelta
from queue import Queue

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tempstore
import ai_assist
import comm
from ai_assist.ai_tools import pack
from comm.comm_delivery import ReplyParts, reply_parts
from comm.comm_reply import clean_reply, strip_irony, to_halfwidth
from pages.comm_page import _message_time


def main():
    # 跨年后才送达的人设气泡，重载时也显示送达时间，不改写原始时间。
    sent = datetime(2026, 12, 31, 23, 52)
    morning = datetime(2027, 1, 1, 5, 7)
    msg = dict(role="ai", at=sent.isoformat(), ts=int(sent.timestamp() * 1000))
    assert _message_time(msg) == "23:52"
    assert _message_time(dict(msg, shown=msg["ts"] + 300_000)) == "23:52"
    msg["shown"] = int(morning.timestamp() * 1000)
    restored = comm.Comm._norm_state({"messages": [msg]})["messages"][0]
    assert _message_time(restored) == "05:07" and restored["at"] == sent.isoformat()
    assert _message_time(dict(msg, at="")) == "05:07"
    assert _message_time(dict(msg, role="me")) == "23:52"

    visual = '```oit\n{"type":"bar","title":"“周报”","labels":["甲","乙"],"values":[1,2]}\n```'
    message = "好。\n" + visual + "\n结束"
    assert clean_reply(message + "[waiting for reply]:[3]") == (message, 3)
    assert clean_reply(pack(message, "oit_reply", {}))[0] == message
    assert to_halfwidth(message) == "好.\n" + visual + "\n结束"
    assert reply_parts(message) == [message]
    assert strip_irony("IRONY 这是反话 irony") == ("这是反话", True)
    assert strip_irony("正文中间 irony 不处理") == ("正文中间 irony 不处理", False)
    assert clean_reply("irony 这是反话 irony") == ("这是反话", None)
    assert reply_parts("irony 第一句 <oit_message> 第二句 irony") == ["第一句 <oit_message> 第二句"]
    assert reply_parts("irony 第一句\n<oit_message>\n第二句 irony") == ["第一句", "第二句"]
    assert reply_parts("irony <oit_message> irony") == ["<oit_message>"]
    assert reply_parts("irony\n<oit_message>\nirony") == []
    root = tempstore.mkdtemp("comm-delivery")
    data, personas = os.path.join(root, "d"), os.path.join(root, "p")
    os.makedirs(data); os.makedirs(personas)
    with open(os.path.join(personas, "小夏.txt"), "w", encoding="utf-8") as f:
        f.write("你是小夏")
    clock = [datetime(2026, 11, 18, 23, 59, 59)]
    tasks, calls, all_tasks = Queue(), [], []
    old_chat, old_delay, old_cjk = ai_assist.chat_messages, comm.CHAR_DELAY, comm.CHAR_DELAY_CJK

    def task(text, chunks=(), fail=False, reply=None):
        item = dict(text=text, chunks=chunks, fail=fail, reply=reply, ready=threading.Event(), done=threading.Event())
        all_tasks.append(item); tasks.put(item)
        return item

    def chat(profile, system, messages, **kwargs):
        item = tasks.get(timeout=3)
        calls.append([dict(m) for m in messages])
        callback = kwargs["on_delta"]
        for piece in item["chunks"]:
            callback(piece)
        item["ready"].set()
        assert item["done"].wait(5)
        prefix = "".join(item["chunks"])
        assert item["text"].startswith(prefix)
        callback(item["text"][len(prefix):])
        if item["fail"]:
            if item["fail"] == "upstream":
                raise ai_assist.AIError("upstream", "服务商在流式响应中返回错误")
            raise ai_assist.AIError("network", "流式响应中断，回复尚未完成")
        return item["reply"] if item["reply"] is not None else pack(text=item["text"])

    def pump(until):
        end = time.monotonic() + 5
        while not until() and time.monotonic() < end:
            c.tick(); time.sleep(0.005)
        assert until(), "后台请求未按预期结束"

    def start(item, message="在吗", delay=0):
        assert c.send(message, reply_delay_seconds=delay) == ""
        assert item["ready"].wait(3)
        c.tick()

    def end(item):
        item["done"].set()
        pump(lambda: not c.busy)

    c = None
    try:
        # 普通换行、空段、跨传输片段、CRLF 和代码块。
        assert reply_parts("甲\n\n乙") == ["甲\n\n乙"]
        assert reply_parts("<oit_message>\n甲\r\n<oit_message>\r\n\n<oit_message>\n乙\n<oit_message>") == ["甲", "乙"]
        assert reply_parts("甲<oit_message>乙 <OIT-MESSAGE> 丙") == ["甲<oit_message>乙 <OIT-MESSAGE> 丙"]
        assert reply_parts("甲\n<oit_message>\n乙\n<OIT-MESSAGE>\n丙") == ["甲", "乙", "丙"]
        assert reply_parts("甲&lt; oit_message &gt;乙<oit_message   >丙") == ["甲&lt; oit_message &gt;乙<oit_message   >丙"]
        assert reply_parts("甲\n&lt; oit_message &gt;\n乙\n<oit_message   >\n丙") == ["甲", "乙", "丙"]
        assert reply_parts("```txt\n<oit_message>\n```\n<oit_message>\n乙") == ["```txt\n<oit_message>\n```", "乙"]
        assert reply_parts("```txt\n正文 <oit_message> 仍在代码块\n```\n甲<oit_message>乙") == ["```txt\n正文 <oit_message> 仍在代码块\n```\n甲<oit_message>乙"]
        assert reply_parts("```txt\n正文 <oit_message> 仍在代码块\n```\n甲\n<oit_message>\n乙") == ["```txt\n正文 <oit_message> 仍在代码块\n```\n甲", "乙"]
        parser = ReplyParts()
        assert parser.feed("甲\n<oit_mes") == []
        assert parser.feed("sage>\n乙") == ["甲"]
        assert parser.feed("", final=True) == ["乙"]

        ai_assist.chat_messages = chat
        comm.CHAR_DELAY, comm.CHAR_DELAY_CJK = 0.1, 0.2
        c = comm.Comm(data, personas, now=lambda: clock[0])
        c.ai.set_profile("deepseek", api_key="k"); c.ai.provider = "deepseek"
        c.set_cfg(persona="小夏.txt")
        c.snapshot = lambda: {"state": "idle"}
        # 分隔符前的整段可在流结束之前发送；后面完整收齐也不重复调用。
        first = task("irony 甲\n<oit_message>\n乙\n<oit_message>\n丙 irony", ("irony 甲\n<oit_m", "essage>\n"))
        start(first, "irony 在吗 irony")
        assert [m["text"] for m in c.visible()] == ["在吗"]
        assert "非字面标记" in c.messages[0]["api"]
        pending = c.messages[-1]
        assert pending["text"] == "甲" and pending["due"] - c._ms() == 200
        assert f"m:{c.pid}:{pending['uid']}" not in c.sync_doc()
        assert all(m["role"] != "assistant" for m in comm.api_messages(c.messages))
        clock[0] += timedelta(milliseconds=200); c.tick()
        assert c.busy and c.visible()[-1]["text"] == "甲"
        assert f"m:{c.pid}:{pending['uid']}" in c.sync_doc()
        end(first)
        queued = [m for m in c.messages if "pending_reply" in m]
        assert [m["text"] for m in queued] == ["乙", "丙"]
        assert queued[1]["due"] - queued[0]["due"] == 200
        # 跨午夜后也按绝对时刻逐条发送。
        clock[0] += timedelta(milliseconds=200); c.tick()
        assert c.visible()[-1]["text"] == "乙"
        clock[0] += timedelta(milliseconds=200); c.tick()
        assert [m["text"] for m in c.visible()] == ["在吗", "甲", "乙", "丙"]
        assert all("irony" not in m["text"].lower() for m in c.messages if m["role"] == "ai")
        assert len(calls) == 1

        # 等待期间插话：已发保留，旧待发从历史和同步中同时消失。
        second = task("已发\n<oit_message>\n旧后续很长")
        second["done"].set(); start(second); pump(lambda: not c.busy)
        clock[0] += timedelta(milliseconds=400); c.tick()
        assert c.visible()[-1]["text"] == "已发"
        revised = task("按新消息修改")
        start(revised, "改一下")
        assert not any(m["text"] == "旧后续很长" for m in c.messages)
        history = "\n".join(m["content"] for m in calls[-1])
        assert "已发" in history and "旧后续很长" not in history and "改一下" in history and "改写" in history
        end(revised)
        clock[0] += timedelta(seconds=5); c.tick()
        assert c.visible()[-1]["text"] == "按新消息修改"

        # 生成期间插话，旧回调失效；即使旧响应失败，也根据新消息重新请求。
        old = task("前段\n<oit_message>\n废弃尾段", ("前段\n<oit_message>\n",), fail=True)
        start(old)
        clock[0] += timedelta(milliseconds=400); c.tick()
        assert c.visible()[-1]["text"] == "前段"
        replacement = task("改写结果")
        assert c.send("新的要求") == ""
        old["done"].set()
        pump(lambda: replacement["ready"].is_set())
        assert "废弃尾段" not in str(c.messages) and "废弃尾段" not in str(calls[-1])
        end(replacement)
        clock[0] += timedelta(seconds=5); c.tick()
        assert c.visible()[-1]["text"] == "改写结果"

        # 另一台设备插话，原设备失去焦点时不能自行再请求；恢复焦点才改写。
        remote_old = task("远端插话前的待发内容")
        remote_old["done"].set(); start(remote_old); pump(lambda: not c.busy)
        count = len(calls)
        ts = c._last_ts + 1
        c.leader = lambda: False
        c.apply_doc({f"m:{c.pid}:remote-{ts}": dict(role="me", text="远端新要求", ts=ts, at=clock[0].isoformat())})
        c.tick()
        assert not any(m["text"] == "远端插话前的待发内容" for m in c.messages)
        assert len(calls) == count and not c.busy
        remote_new = task("远端改写结果")
        c.leader = lambda: True
        c.tick()
        assert remote_new["ready"].wait(3)
        assert "远端新要求" in str(calls[-1]) and "远端插话前的待发内容" not in str(calls[-1])
        end(remote_new)
        clock[0] += timedelta(seconds=5); c.tick()

        # 不完整尾段绝不出现；已经发出的完整气泡不因断流撤回。
        broken = task("保留\n<oit_message>\n不完整尾段", ("保留\n<oit_message>\n不完",), fail=True)
        start(broken)
        clock[0] += timedelta(milliseconds=400); c.tick()
        assert c.visible()[-1]["text"] == "保留"
        end(broken)
        assert c.visible()[-1]["text"] == "保留" and c.error
        assert not any("不完整尾段" in m["text"] for m in c.messages)

        # 上游流式错误每分钟重试；有效静默回复清除红字和重试，拒绝仍保留。
        upstream = task("", fail="upstream")
        start(upstream, "上游异常")
        end(upstream)
        stream_error = "服务商在流式响应中返回错误"
        assert c.error == stream_error
        assert c.cfg["retry"].get("upstream")
        silent = task("", reply=pack(name="oit_reply", arguments={"silent": True}))
        clock[0] += timedelta(seconds=59); c.tick()
        assert not c.busy
        clock[0] += timedelta(seconds=1); c.tick()
        assert silent["ready"].wait(3)
        end(silent)
        assert not c.error and not c.cfg["retry"].get("upstream")
        upstream_again = task("", fail="upstream")
        start(upstream_again, "再次上游异常")
        end(upstream_again)
        assert c.error == stream_error and c.cfg["retry"].get("upstream")
        refused = task("", reply=pack(name="oit_reply", arguments={"refuse": True}))
        clock[0] += timedelta(seconds=60); c.tick()
        assert refused["ready"].wait(3)
        end(refused)
        assert c.error == stream_error and c.cfg["retry"].get("upstream")
        recovered = task("上游恢复了")
        clock[0] += timedelta(seconds=60); c.tick()
        assert recovered["ready"].wait(3)
        end(recovered)
        assert not c.error and not c.cfg["retry"].get("upstream")
        clock[0] += timedelta(seconds=5); c.tick()
        assert c.visible()[-1]["text"] == "上游恢复了"

        # 网络异常（如代理 SSL EOF）同样每分钟自动重试，恢复后正常送达。
        net_fail = task("", fail=True)
        start(net_fail, "网络异常")
        end(net_fail)
        assert c.error and c.cfg["retry"].get("upstream")
        net_ok = task("网络恢复了")
        clock[0] += timedelta(seconds=60); c.tick()
        assert net_ok["ready"].wait(3)
        end(net_ok)
        assert not c.error and not c.cfg["retry"].get("upstream")
        clock[0] += timedelta(seconds=5); c.tick()
        assert c.visible()[-1]["text"] == "网络恢复了"

        # 流式中断后的自动重试：模型重放已经显示的旧段时必须去重，只补新尾段；连续失败继续累计前缀。
        first_fail = task("第一批\n<oit_message>\n第二批\n<oit_message>\n第三批", ("第一批\n<oit_message>\n",), fail=True)
        start(first_fail, "重试去重")
        clock[0] += timedelta(milliseconds=600); c.tick()
        assert c.visible()[-1]["text"] == "第一批"
        end(first_fail)
        assert c.cfg["retry"].get("sent_parts") == ["第一批"], c.cfg.get("retry")
        second_fail = task("第一批\n<oit_message>\n第二批\n<oit_message>\n第三批", ("第一批\n<oit_message>\n第二批\n<oit_message>\n",), fail=True)
        clock[0] += timedelta(seconds=60); c.tick()
        assert second_fail["ready"].wait(3)
        c.tick()
        clock[0] += timedelta(milliseconds=700); c.tick()
        assert c.visible()[-1]["text"] == "第二批", [m["text"] for m in c.visible()]
        end(second_fail)
        assert c.cfg["retry"].get("sent_parts") == ["第一批", "第二批"], c.cfg.get("retry")
        final_reply = task("第一批\n<oit_message>\n第二批\n<oit_message>\n第三批")
        clock[0] += timedelta(seconds=60); c.tick()
        assert final_reply["ready"].wait(3)
        note = "\n".join(str(m.get("content") or "") for m in calls[-1])
        assert "不要原样重复" in note and "第一批" in note and "第二批" in note
        end(final_reply)
        clock[0] += timedelta(seconds=5); c.tick()
        texts = [m["text"] for m in c.visible()]
        assert texts.count("第一批") == 1 and texts.count("第二批") == 1, texts
        assert texts[-1] == "第三批"
        assert not c.cfg.get("retry")

        # 全文重放是成功：沿用上轮气泡，不重发、不加未读、不再请求，附带动作仅执行一次。
        repeated = "旧甲\n<oit_message>\n旧乙"
        chunks = repeated + "\n<oit_message>\n"
        interrupted = task(chunks, (chunks,), fail="upstream")
        start(interrupted, "全文重放")
        for _ in range(2):
            clock[0] += timedelta(milliseconds=500); c.tick()
        end(interrupted)
        shown = c.visible()[-1]
        assert shown["text"] == "旧乙" and c.cfg["retry"]["sent_uid"] == shown["uid"]
        before_unread, before_calls = c.unread, len(calls)
        replay = task(repeated, ("旧甲\n<oit_message>\n",),
                      reply=pack(repeated, "oit_reply", {"sleep_delay_minutes": 15}))
        from unittest.mock import patch
        with patch.object(c, "apply_sleep_delay", return_value="") as action:
            clock[0] += timedelta(seconds=60); c.tick()
            assert replay["ready"].wait(3)
            batch = c._reply_batch
            end(replay)
            assert batch.replayed and not c.cfg.get("retry") and not c.error
            c._finish("retry", None, replay["reply"], "", epoch=c._epoch, batch=batch)
            action.assert_called_once_with(15)
        clock[0] += timedelta(seconds=61); c.tick()
        assert not c.busy and len(calls) == before_calls + 1 and c.unread == before_unread
        assert c.visible()[-1]["uid"] == shown["uid"]
        assert [m["text"] for m in c.visible() if m["text"] in ("旧甲", "旧乙")] == ["旧甲", "旧乙"]

        # 完整响应的待发正文可持久化，未验证片段重启后不复活。
        saved = task("持久化正文", ("持久化正文\n<oit_message>\n",))
        saved["text"] = "持久化正文\n<oit_message>\n"
        start(saved)
        raw = c._state_payload(c._active_state())
        assert not any(m["text"] == "持久化正文" for m in c._norm_state(raw)["messages"])
        end(saved)
        raw = c._state_payload(c._active_state())
        assert any(m["text"] == "持久化正文" for m in c._norm_state(raw)["messages"])
        c.flush()
        restarted = comm.Comm(data, personas, now=lambda: clock[0])
        clock[0] += timedelta(seconds=10); restarted.tick()
        assert restarted.visible()[-1]["text"] == "持久化正文"
        restarted.flush(); restarted.voice.close()

        # Assistant 同样按分隔符分条，只免去字数等待；普通半段不展示。
        c.clear(); clock[0] = clock[0].replace(hour=12)
        c.set_persona("Assistant.txt")
        instant = task("第一条\n<oit_message>\n第二条", ("第一条\n<oit_message>\n第",))
        start(instant)
        assert c.visible()[-1]["text"] == "第一条" and c.busy
        assert c.visible()[-1]["at"].startswith("2026-")
        end(instant)
        assert [m["text"] for m in c.visible() if m["role"] == "ai"] == ["第一条", "第二条"]
        # 清空后返回的分片和最终正文都不能恢复旧聊天。
        stale = task("过期\n<oit_message>\n尾段", ("过期\n<oit_message>\n",))
        start(stale); c.clear(); end(stale)
        assert not c.visible()
        # 旧结果不能吞掉清空之后紧接着发送的新消息。
        stale = task("清空前旧内容")
        start(stale)
        c.clear()
        fresh = task("新会话回复")
        assert c.send("新会话问题") == ""
        stale["done"].set()
        pump(lambda: fresh["ready"].is_set())
        end(fresh)
        assert [m["text"] for m in c.visible()] == ["新会话问题", "新会话回复"]

        # 用户处于无法接收消息的状态（睡眠 / 专注）时完成或多气泡队列被打断阻断，恢复后保留原定发送时间而非解锁时刻。
        c.set_persona("小夏.txt")
        c.clear()
        clock[0] = datetime(2026, 11, 24, 6, 30, 0)
        blocked_state = ["sleep"]
        c.blocked = lambda: "睡眠中不能使用沟通" if blocked_state[0] else ""
        c.snapshot = lambda: {"state": blocked_state[0] or "idle"}
        sleep_reply = task("早上好\n<oit_message>\n记得吃早饭")
        c._request("proactive", ("[系统] 6:30 主动触发", ""))
        assert sleep_reply["ready"].wait(3)
        end(sleep_reply)
        assert c.visible() == []
        clock[0] = datetime(2026, 11, 24, 7, 5, 0)
        blocked_state[0] = ""
        c.tick()
        vis_sleep = [m for m in c.visible() if m["role"] == "ai"]
        assert [m["text"] for m in vis_sleep] == ["早上好", "记得吃早饭"]
        assert all(m["at"].startswith("2026-11-24T06:30:") for m in vis_sleep), f"睡醒后应保留 06:30 时间: {vis_sleep}"
        assert all(m.get("shown") == int(clock[0].timestamp() * 1000) for m in vis_sleep)

        # 未阻塞时生成多条气泡，尚在打字延时队列中即进入专注；解除专注后仍保留 06:30 时间。
        c.clear()
        clock[0] = datetime(2026, 11, 24, 6, 30, 0)
        focus_reply = task("第一段消息\n<oit_message>\n第二段消息")
        start(focus_reply, "在吗")
        end(focus_reply)
        assert any("pending_reply" in m for m in c.messages)
        blocked_state[0] = "focus"
        c.blocked = lambda: "专注中不能使用沟通" if blocked_state[0] else ""
        clock[0] = datetime(2026, 11, 24, 6, 32, 0)
        c.tick()
        assert [m["text"] for m in c.visible()] == ["在吗"]
        clock[0] = datetime(2026, 11, 24, 7, 5, 0)
        blocked_state[0] = ""
        c.tick()
        vis_focus = [m for m in c.visible() if m["role"] == "ai"]
        assert [m["text"] for m in vis_focus] == ["第一段消息", "第二段消息"]
        assert all(m["at"].startswith("2026-11-24T06:30:") for m in vis_focus), f"退出专注后应保留 06:30 时间: {vis_focus}"

        # 独立解答图片气泡：前文 -> <oit_answer_image> -> 后文，延迟各自计算（图片按 0.2 倍），且不遗留 _answer_image_slot
        import base64
        from unittest.mock import patch
        c.clear()
        clock[0] = datetime(2026, 11, 24, 8, 0, 0)
        png = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/n6sAAAAASUVORK5CYII=")
        c._answer_image_pending = {
            "answer": "原始解答" * 20,
            "styled_answer": "风格化解答内容" * 20,
            "image": None, "domain": "physics", "session": "s1", "epoch": c._epoch,
        }
        with patch.object(c, "subagent_call", return_value="## 解答\n\n结果是 2"), \
                patch("answer_images.render", return_value=png):
            c._finish("user", None, "先看步骤\n<oit_message>\n<oit_answer_image>\n<oit_message>\n不懂再问我", "", epoch=c._epoch, batch=None)
            deadline = time.monotonic() + 5.0
            while time.monotonic() < deadline:
                c.tick()
                if any(m.get("answer_image") and m.get("img") for m in c.messages):
                    break
                time.sleep(0.05)
        ai_msgs = [m for m in c.messages if m["role"] == "ai"]
        assert [m["text"] for m in ai_msgs] == ["先看步骤", "[图片]", "不懂再问我"], ai_msgs
        assert all("_answer_image_slot" not in m for m in ai_msgs), ai_msgs
        assert ai_msgs[1].get("answer_image") and ai_msgs[1].get("img"), ai_msgs[1]
        assert int(ai_msgs[0]["due"]) < int(ai_msgs[1]["due"]) < int(ai_msgs[2]["due"]), ai_msgs

        # 回归：流式主动消息在 _finish 时把 sys 插到流式 ai 气泡之前，避免下一轮 api_messages 重发旧 sys
        c.clear()
        batch_pro = c._reply_begin()
        c._reply_events.append((batch_pro, "早安呀\n<oit_message>\n"))
        c._reply_drain()
        c._finish("proactive", ("[系统] 主动打招呼", comm.oit_text("[系统] 主动打招呼")),
                  "早安呀\n<oit_message>\n醒了吗", "", epoch=c._epoch, batch=batch_pro)
        roles = [m["role"] for m in c.messages]
        assert roles == ["sys", "ai", "ai"], f"sys 必须在流式 ai 气泡之前: {roles}"
        clock[0] += timedelta(minutes=5)
        c.tick()
        c._add("me", "刚醒", "刚醒")
        api_msgs = comm.api_messages(c.messages, include_latest_api=True)
        assert not any("主动打招呼" in str(m.get("content") or "") for m in api_msgs), f"旧 sys 不应重发: {api_msgs}"

        # 回归：apply_doc 对已同步过的 uid 也能补更新 img / answer_image 与解除 hold
        c.clear()
        slot_msg = c._add("ai", "[图片]")
        slot_msg["hold"] = True
        slot_msg["due"] = c._ms() + 60000
        doc1 = c.sync_doc()
        peer_dir = tempstore.mkdtemp("misc", prefix="comm-delivery-peer-")
        c_peer = comm.Comm(peer_dir, personas, now=lambda: clock[0], chat_fn=c.chat_fn)
        c_peer.set_cfg(persona=c.persona_name(), split_send=False)
        c_peer.blocked = lambda: False
        c_peer.apply_doc(doc1)
        peer_msg = next(m for m in c_peer.messages if m["uid"] == slot_msg["uid"])
        assert peer_msg.get("hold") and not peer_msg.get("img")
        slot_msg["img"] = "ans.png"
        slot_msg["answer_image"] = True
        slot_msg.pop("hold", None)
        slot_msg.pop("due", None)
        slot_msg["shown"] = c._ms()
        c_peer.apply_doc(c.sync_doc())
        assert peer_msg.get("img") == "ans.png" and peer_msg.get("answer_image") is True and not peer_msg.get("hold"), peer_msg

        # 回归：blocked() 期间同步来的历史/已显示 AI 消息不会被 hold，也不会在解锁时覆盖 shown 和 at
        c_peer.clear()
        clock[0] += timedelta(hours=2)
        old_ts = c._ms() - 3600_000
        old_at = (clock[0] - timedelta(hours=1)).isoformat(timespec="seconds")
        shown_ts = c._ms() - 60_000
        recent_shown_at = (clock[0] - timedelta(minutes=1)).isoformat(timespec="seconds")
        c_peer.blocked = lambda: "睡眠中不能使用沟通"
        c_peer.apply_doc({
            f"m:{c.pid}:hist-ai": {"role": "ai", "text": "历史消息", "at": old_at, "ts": old_ts},
            f"m:{c.pid}:shown-ai": {"role": "ai", "text": "已显示消息", "at": recent_shown_at, "ts": shown_ts, "shown": shown_ts},
        })
        hist_m = next(m for m in c_peer.messages if m["uid"] == "hist-ai")
        shown_m = next(m for m in c_peer.messages if m["uid"] == "shown-ai")
        assert not hist_m.get("hold") and not shown_m.get("hold"), (hist_m, shown_m)
        c_peer.blocked = lambda: ""
        clock[0] += timedelta(minutes=10)
        c_peer.tick()
        assert hist_m["at"] == old_at and not hist_m.get("shown"), hist_m
        assert shown_m["at"] == recent_shown_at and shown_m["shown"] == shown_ts, shown_m

        # 回归：远端释放 hold 消息后，apply_doc 同步解除 hold 并更新 at
        c.clear()
        c_peer.clear()
        clock[0] += timedelta(seconds=10)
        held_m = c._add("ai", "延迟消息")
        held_m["hold"] = True
        held_m["due"] = c._ms() + 60_000
        c_peer.apply_doc(c.sync_doc())
        peer_held = next(m for m in c_peer.messages if m["uid"] == held_m["uid"])
        assert peer_held.get("hold")
        held_m.pop("hold", None)
        held_m.pop("due", None)
        held_m["at"] = "2026-11-24T05:30:00"
        held_m["shown"] = c._ms()
        c_peer.apply_doc(c.sync_doc())
        assert not peer_held.get("hold") and peer_held["at"] == "2026-11-24T05:30:00", peer_held
        # 回归：多轮 ask() 共用同一个 batch 时，进入新一轮必须收回上一轮流式残句并重置 parser，不吞掉新一轮真回复
        c.clear()
        batch_mr = c._reply_begin()
        c._reply_events.append((batch_mr, 1, "旧残句\n<oit_message>\n"))
        c._reply_drain()
        stale_m = batch_mr.messages[0]
        stale_m.pop("pending_reply", None)
        stale_m.pop("hold", None)
        stale_m.pop("reply_ready", None)
        c.viewing = False
        c.unread = 1
        c._reply_events.append((batch_mr, 1, "半截尾巴"))
        c._reply_events.append((batch_mr, 2, ""))
        c._reply_events.append((batch_mr, 2, "新一轮真回复\n<oit_message>\n"))
        c._reply_drain()
        assert all(m["text"] != "旧残句" for m in c.messages), c.messages
        assert c.unread == 0, f"收回已展示残句应回退 unread: {c.unread}"
        assert [m["text"] for m in batch_mr.messages] == ["新一轮真回复"], batch_mr.messages
        c._finish("user", None, "新一轮真回复\n<oit_message>\n第二段", "", epoch=c._epoch, batch=batch_mr)
        mr_ai = [m["text"] for m in c.messages if m["role"] == "ai"]
        assert mr_ai == ["新一轮真回复", "第二段"], mr_ai

        # 回归：缓存主动消息在 blocked() 时不得提前计未读/响铃，解除 hold 后只计一次
        pro_dir = tempstore.mkdtemp("misc", prefix="comm-delivery-pro-")
        pro_now = [datetime(2027, 5, 2, 9, 0, 0)]
        c_pro = comm.Comm(pro_dir, personas, now=lambda: pro_now[0])
        c_pro.set_cfg(persona="小夏.txt", split_send=False)
        c_pro.viewing = False
        c_pro.unread = 0
        c_pro.blocked = lambda: "睡眠中不能沟通"
        ping_state = {"n": 0}

        def _count_ping():
            ping_state["n"] += 1
            return True

        c_pro._ping = _count_ping
        c_pro.cfg["dream_notes"] = {
            "day": "2027-05-02",
            "proactive_pool": [{"slot": "any", "text": "缓存主动消息"}],
        }
        c_pro._pro_fire("pro-booked", pro_now[0], pro_now[0], 1.0, "[系统] 主动联系")
        pro_msg = next(m for m in c_pro.messages if m.get("role") == "ai" and m.get("text") == "缓存主动消息")
        assert pro_msg.get("hold") is True
        assert c_pro.unread == 0, c_pro.unread
        assert ping_state["n"] == 0
        c_pro.blocked = lambda: ""
        pro_now[0] += timedelta(minutes=1)
        c_pro._release_held()
        assert c_pro.unread == 1, c_pro.unread
        assert ping_state["n"] == 1
        assert pro_msg.get("pinged") is True
        c_pro.flush(); c_pro.voice.close()
        c_peer.flush(); c_peer.voice.close()

        # 回归：_reply_retract_shown 必须同步清理 batch.messages，避免已收回残句污染 retry sent_parts
        rt_dir = tempstore.mkdtemp("misc", prefix="comm-delivery-retract-")
        rt_now = [datetime(2027, 5, 3, 9, 0, 0)]
        c_rt = comm.Comm(rt_dir, personas, now=lambda: rt_now[0])
        c_rt.set_cfg(persona="小夏.txt", split_send=False)
        c_rt.viewing = True
        c_rt.unread = 0
        c_rt.send("请帮我看看")
        batch_rt = c_rt._reply_begin()
        batch_rt.turn = 1
        msg_rt = c_rt._reply_queue("待撤回残句", batch_rt)
        msg_rt["due"] = c_rt._ms()
        c_rt._release_held()
        assert "pending_reply" not in msg_rt
        # 放出时 viewing=True，之后切离页面再撤回，不得误扣其他消息的 unread
        c_rt.viewing = False
        c_rt.unread = 2
        c_rt._finish("user", None, "[refuse to reply]", "", epoch=c_rt._epoch, batch=batch_rt)
        assert not any(m["text"] == "待撤回残句" for m in c_rt.messages)
        assert batch_rt.messages == [], batch_rt.messages
        assert c_rt.unread == 2, f"放出时 viewing=True 不得误扣 unread: {c_rt.unread}"
        assert not (c_rt.cfg.get("retry") or {}).get("sent_parts"), c_rt.cfg.get("retry")

        # 回归：apply_doc 中 retry: 排在 m:(ai) 之前时不得被 ai 消息清空
        r_ts = c_rt._last_ts + 10
        c_rt.apply_doc({
            f"retry:{c_rt.pid}": {"at": r_ts, "n": 2, "upstream": True, "sent_parts": ["已发一半"]},
            f"m:{c_rt.pid}:half-{r_ts}": {"role": "ai", "text": "已发一半", "ts": r_ts, "at": rt_now[0].isoformat()},
        })
        assert c_rt.cfg.get("retry", {}).get("upstream") is True, c_rt.cfg.get("retry")
        assert c_rt.cfg.get("retry", {}).get("sent_parts") == ["已发一半"], c_rt.cfg.get("retry")
        c_rt.flush(); c_rt.voice.close()

        # 回归：save_json_file 遇到不可序列化对象不得抛异常（避免击穿 _write_loop）
        import config
        assert config.save_json_file(os.path.join(rt_dir, "bad.json"), {"x": {1, 2}}) is False
    finally:
        for item in all_tasks:
            item["done"].set()
        if c:
            c.flush(); c.voice.close()
        ai_assist.chat_messages = old_chat
        comm.CHAR_DELAY, comm.CHAR_DELAY_CJK = old_delay, old_cjk
    print("comm delivery check OK")


if __name__ == "__main__":
    tempstore.session("comm-delivery-check")
    main()
