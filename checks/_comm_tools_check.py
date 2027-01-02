# -*- coding: utf-8 -*-
"""原生工具报文往返、正文隔离、状态机提交和双端协议一致性。"""

import json
from pathlib import Path
import sys
import time
from datetime import datetime, timedelta
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import tempstore
import ai_assist
from ai_assist import ai_http
from ai_assist import ai_tools as tools
import comm
from comm.comm_tools import ToolsMixin
import config
from comm.comm_interaction import tension_clean, tension_model_events


def response(protocol, name, args):
    if protocol == "anthropic":
        return {"content": [{"type": "thinking", "thinking": "hidden", "signature": "sig"},
                            {"type": "tool_use", "id": "call_1", "name": name, "input": args}]}
    if protocol == "gemini":
        return {"candidates": [{"content": {"role": "model", "parts": [
            {"functionCall": {"name": name, "args": args, "id": "call_1"}, "thoughtSignature": "signed"}]}}]}
    return {"choices": [{"message": {"role": "assistant", "content": None, "reasoning_content": "hidden",
        "tool_calls": [{"id": "call_1", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}}]}


def multi_response(protocol):
    first = response(protocol, "oit_query", {"modules": ["timer"]})
    second = response(protocol, "oit_reply", {"text": "已读取"})
    if protocol == "anthropic":
        first["content"].extend(second["content"][1:])
    elif protocol == "gemini":
        first["candidates"][0]["content"]["parts"].extend(second["candidates"][0]["content"]["parts"])
    else:
        first["choices"][0]["message"]["tool_calls"].extend(second["choices"][0]["message"]["tool_calls"])
    return first


def call(name, args, protocol="openai"):
    return tools.parse_response(response(protocol, name, args), protocol, lambda: "")


def transport_checks():
    for protocol in ("openai", "anthropic", "gemini"):
        normalized = tools.unpack(tools.parse_response(multi_response(protocol), protocol, lambda: ""))
        assert normalized["name"] == "oit_query"
        wire = normalized["wire"]
        if protocol == "anthropic":
            assert sum(b.get("type") == "tool_use" for b in wire["content"]) == 1
        elif protocol == "gemini":
            assert sum("functionCall" in p and not p.get("thought") for p in wire["parts"]) == 1
        else:
            assert len(wire["tool_calls"]) == 1

    for protocol in ("openai", "anthropic", "gemini"):
        normalized = tools.unpack(call("oit_reading_offer", {"request_statement": "我们现在一起读吧。"}, protocol))["arguments"]
        assert normalized == {"free_statement": "", "request_statement": "我们现在一起读吧。"}
        normalized = tools.unpack(call("oit_reading_offer", {"free_statement": "我现在有空。"}, protocol))["arguments"]
        assert normalized == {"free_statement": "我现在有空。", "request_statement": ""}
    for protocol in ("openai", "anthropic", "gemini"):
        p = {"provider": "custom", "protocol": protocol, "base_url": "http://localhost:1", "model": "test", "api_key": "local"}
        packets = []
        scripted = [response(protocol, "oit_query", {"modules": ["timer", "condition"]}),
                    response(protocol, "oit_reply", {"text": "已读取", "wait_minutes": 2})]

        def send(profile, body, timeout, opener):
            packets.append(body)
            return scripted.pop(0)

        with patch.object(ai_http, "_send", side_effect=send):
            request = ai_assist.chat_messages(p, "system", [{"role": "user", "content": "请查询"}], tools=True)
            assert comm.info_tags(request) == ["timer", "condition"]
            result = json.dumps({"ok": True, "data": "真实结果"}, ensure_ascii=False)
            reply = ai_assist.chat_messages(p, "system", [{"role": "user", "content": "请查询"},
                {"role": "assistant", "content": request}, {"role": "user", "content": result}], tools=True)
        assert comm.clean_reply(reply) == ("已读取", 2)
        assert tools.text_of(reply) == "已读取"
        assert "wait_minutes" not in comm.clean_reply(reply)[0]
        assert packets[0]["tools"] and len(packets) == 2
        if protocol == "openai":
            history = packets[1]["messages"]
            assert history[-1] == {"role": "tool", "tool_call_id": "call_1", "content": result}
            assert history[-2]["reasoning_content"] == "hidden"
            assert packets[0]["parallel_tool_calls"] is False
        elif protocol == "anthropic":
            history = packets[1]["messages"]
            assert history[-1]["content"][0]["tool_use_id"] == "call_1"
            assert history[-2]["content"][0]["signature"] == "sig"
        else:
            history = packets[1]["contents"]
            assert history[-1]["parts"][0]["functionResponse"]["name"] == "oit_query"
            assert history[-1]["parts"][0]["functionResponse"]["id"] == "call_1"
            assert history[-2]["parts"][0]["thoughtSignature"] == "signed"
            assert "parallel_tool_calls" not in packets[0]
        native = call("oit_reply", {"text": "[timer] [cut off][9] [burst:end]", "tension": [{"index": 1, "condition": "other", "gain": 4}]}, protocol)
        assert not comm.info_tags(native) and comm.cut_minutes(native) is None
        assert comm.clean_reply(native)[0] == "[timer] [cut off][9] [burst:end]"
        assert tension_model_events(native, 1, True, conditions={"other"}) == [("other", 4)]
        assert "tension" not in tools.args_of(tension_clean(native))

    for name, args in [("unknown", {}), ("oit_reply", {"network_minutes": True}),
                       ("oit_query", {"modules": ["private_data"]}), ("oit_joint_select", {"terms": [1.5]}),
                       ("oit_reply", {"run_shell": "anything"})]:
        try:
            call(name, args)
        except ai_assist.AIError:
            pass
        else:
            raise AssertionError((name, args))

    literal = "[refuse to reply][timer][Yes][accept][apply for network][3]"
    p = {"protocol": "openai", "provider": "custom", "base_url": "http://localhost:1", "model": "test", "api_key": "k"}
    data = {"choices": [{"message": {"content": literal}}]}
    with patch.object(ai_http, "_send", return_value=data):
        reply = ai_assist.chat_messages(p, "system", [{"role": "user", "content": "x"}], tools=True)
    assert tools.text_of(reply) == literal and not comm.is_refusal(reply) and not comm.info_tags(reply)
    assert comm.joint_answer(reply) == "" and comm.net_minutes(reply) is None

    leaked = """<oit_reply
text="Reply text"
tension='[{"index":0,"condition":"rumination","gain":40}]'
valence='[{"index":0,"condition":"docile_reliance","shift":25}]'
wait_minutes="10"/>"""
    for protocol in ("openai", "anthropic", "gemini"):
        if protocol == "openai":
            data = {"choices": [{"message": {"content": leaked}}]}
        elif protocol == "anthropic":
            data = {"content": [{"type": "text", "text": leaked}]}
        else:
            data = {"candidates": [{"content": {"parts": [{"text": "<oit_final>" + leaked + "</oit_final>"}]}}]}
        p["protocol"] = protocol
        with patch.object(ai_http, "_send", return_value=data):
            sanitized = ai_assist.chat_messages(p, "system", [{"role": "user", "content": "x"}], tools=True)
        assert comm.clean_reply(sanitized) == ("Reply text", None)
        assert "tension" not in tools.args_of(sanitized) and "valence" not in tools.args_of(sanitized)
        native = call("oit_reply", {"text": leaked, "wait_minutes": 2}, protocol)
        assert comm.clean_reply(native) == ("Reply text", 2)
        assert comm.net_minutes(sanitized) is None and not comm.info_tags(sanitized)

    for leaked_text, expected in [
        ("<oit_reply wait_minutes='10' text='a > b\n[normal text]' />", "a > b\n[normal text]"),
        ('<oit_reply text="Keep = signs" valence=\'[{"text":"hidden"}]\'></oit_reply>', "Keep = signs"),
        ('Before <oit_reply text="Reply"/> after', "Before Reply after"),
    ]:
        sanitized = tools.parse_response({"choices": [{"message": {"content": leaked_text}}]}, "openai", lambda: leaked_text)
        assert comm.clean_reply(sanitized) == (expected, None)

    p["protocol"] = "openai"
    packets = []
    scripted = [response("openai", "oit_search", {"query": "天气"}), response("openai", "oit_reply", {"text": "查到了"})]
    def search_send(profile, body, timeout, opener):
        packets.append(body)
        return scripted.pop(0)
    with patch.object(ai_http, "_send", side_effect=search_send), patch.object(ai_http, "_web_chat", return_value="来源链接和摘要") as search:
        ai_assist.chat_messages(p, "system", [{"role": "user", "content": "x"}], tools=True, web=True)
        assert search.call_count == 1 and "来源链接和摘要" in packets[1]["messages"][-1]["content"]
    assert all(x["function"]["name"] != "oit_search" for x in tools.declarations("openai", False))
    with patch.object(ai_http, "_send", return_value=response("openai", "oit_search", {"query": "x"})), patch.object(ai_http, "_web_chat") as search:
        try:
            ai_assist.chat_messages(p, "system", [{"role": "user", "content": "x"}], tools=True)
        except ai_assist.AIError:
            pass
        else:
            raise AssertionError("未开通网络仍搜索")
        assert not search.called


def silence_checks():
    """沉默不生成气泡、不重试、不结算情绪；重启与同步后仍记为已处理。"""
    root = Path(tempstore.mkdtemp("comm-silence"))
    packets = []
    def fake(*args, **kwargs):
        packets.append(args)
        return call("oit_reply", {"silent": True})
    c = comm.Comm(str(root / "data"), str(root / "personas"), chat_fn=fake)
    c.ai.set_profile("deepseek", api_key="local")
    c.ai.provider = "deepseek"
    c.set_cfg(persona="Assistant.txt")
    c.state_fn = lambda: "idle"
    c._away_kind = lambda: ""
    c._dream_kick = lambda: False
    assert c.send("好的") == ""
    until = time.monotonic() + 5
    while c.busy and time.monotonic() < until:
        time.sleep(0.01)
        c.tick()
    assert not c.busy and not c.error and len(packets) == 1
    message = c.messages[-1]
    assert message["role"] == "me" and message["no_reply"] and not c.unanswered()
    assert not c.cfg["retry"] and not c.cfg["interaction"]["pending"]
    assert len(c.visible()) == 1 and c.unread == 0
    key = f"m:{c.pid}:{message['uid']}"
    doc = c.sync_doc()
    assert doc[key]["no_reply"] is True
    peer = comm.Comm(str(root / "peer"), str(root / "peer-personas"))
    old_message = dict(doc[key]); old_message.pop("no_reply")
    peer.apply_doc({key: old_message})
    peer.apply_doc({key: doc[key]})
    peer.apply_doc({key: old_message})
    assert peer._state_of(c.pid)["messages"][-1]["no_reply"], "已有消息合并沉默标记，旧设备不能撤回"
    c.flush()
    restored = comm.Comm(str(root / "data"), str(root / "personas"), chat_fn=fake)
    assert not restored.unanswered() and not restored.cfg["retry"], "重启不重新请求客套话"
    clock = c.now()
    c.now = lambda: clock + timedelta(minutes=11)
    c.tick()
    assert len(packets) == 1, "沉默不进入十分钟拒绝重试"
    newer = c._add("me", "我有一个问题")
    assert c.unanswered() and not newer.get("no_reply"), "新消息仍需处理"
    c._finish("user", None, call("oit_reply", {"silent": True}), "", c._epoch - 1)
    assert not newer.get("no_reply"), "过期沉默不能处理新消息"
    c._finish("user", None, call("oit_reply", {"silent": True}), "network error", c._epoch)
    assert not newer.get("no_reply"), "失败沉默不能处理新消息"
    c._finish("user", None, call("oit_reply", {"silent": True}), "", c._epoch)
    assert c.unanswered() and not newer.get("no_reply"), "旧请求的沉默不能吞掉请求后新增的用户消息"
    c.flush(); restored.flush(); peer.flush()


def state_checks():
    root = Path(tempstore.mkdtemp("comm-tools"))
    scripted, packets = [], []
    def fake(profile, system, messages, **kwargs):
        assert kwargs.get("tools") is True and "oit_reply" in system
        packets.append([dict(m) for m in messages])
        return scripted.pop(0)
    c = comm.Comm(str(root / "data"), str(root / "personas"), chat_fn=fake)
    c.ai.set_profile("deepseek", api_key="local")
    c.ai.provider = "deepseek"
    c.set_cfg(persona="Assistant.txt", split_send=False)
    c.state_fn = lambda: "idle"
    c._away_kind = lambda: ""
    c.info_fn = lambda name: "参考模板 [waiting for reply]:[4]" if name == "timer" else ""
    def wait():
        until = time.monotonic() + 5
        while c.busy and time.monotonic() < until:
            time.sleep(0.01)
            c.tick()
        assert not c.busy and not c.error, c.error
    scripted.extend([call("oit_query", {"modules": ["timer"]}), call("oit_reply", {"text": "查询完成", "wait_minutes": 2})])
    assert c.send("看看计时器") == ""
    wait()
    assert c.visible()[-1]["text"] == "查询完成" and c.messages[-1]["wait"] == 2 and not c.messages[-1].get("api"), (c.visible()[-1], c.messages[-1])
    assert "wait_minutes" not in c.visible()[-1]["text"] and not str(c.messages[-1].get("api", "")).startswith(tools.PREFIX)
    assert "reference_template" in packets[-1][-1]["content"]
    assert "wait_minutes" in packets[-1][-1]["content"] and "[waiting for reply]" not in packets[-1][-1]["content"]
    assert all(not str(m.get("api", "")).startswith(tools.PREFIX) for m in c.messages)
    assert c.cfg.get("cut", {}) == {} or not c.cut_block()

    for protocol in ("openai", "anthropic", "gemini"):
        p = {"provider": "custom", "protocol": protocol, "base_url": "http://localhost:1", "model": "test", "api_key": "local"}
        image = ai_assist.image_content(p, b"\x89PNG\r\n\x1a\n", "image/png", "请看图")
        body = ai_http._build_body(p, "system", [{"role": "user", "content": image}], 100, 0.0, True)
        tools.apply_body(body, protocol, [{"role": "user", "content": image}])
        content = body["contents"][-1]["parts"] if protocol == "gemini" else body["messages"][-1]["content"]
        assert any("inlineData" in part for part in content) if protocol == "gemini" else any(
            part.get("type") in ("image", "image_url") for part in content)

    c._op_slots = lambda now: [(now + timedelta(hours=1), 36000, "")]
    scripted.extend([call("oit_joint_offer", {}), call("oit_joint_select", {"terms": [1, 2]}), call("oit_reply", {"text": "一起行动吧"})])
    c.send("邀请我一起行动")
    wait()
    assert c._joint()["state"] == "invite" and c.visible()[-1]["text"] == "一起行动吧"
    assert "queued_until_message_visible" in packets[-1][-1]["content"]
    assert "oit_joint_select" in packets[-2][-1]["content"]
    old_epoch = c._epoch
    c.clear()
    c._finish("user", None, call("oit_reply", {"text": "过期", "network_minutes": 3, "cut_minutes": 2}), "", old_epoch)
    assert not c.messages and not c.net_active() and not c.cut_block()

    query = call("oit_query", {"modules": ["timer"]})
    final = call("oit_reply", {"text": "完成"})
    responses = [query] * (config.COMM_TOOL_ROUNDS - 1) + [final]
    _, reply = c._tool_rounds(lambda _: responses.pop(0), [], query, "user", c._epoch)
    assert reply == final and not responses
    try:
        c._tool_rounds(lambda _: query, [], query, "user", c._epoch)
    except ai_assist.AIError:
        pass
    else:
        raise AssertionError("未限制工具轮次")
    c.info_fn = lambda _: (_ for _ in ()).throw(RuntimeError("unavailable"))
    records = []
    def unavailable(messages):
        records.append(json.loads(messages[-1]["content"]))
        return final
    c._tool_rounds(unavailable, [], query, "user", c._epoch)
    assert records[0]["data"]["timer"] == {"available": False, "error": "unavailable"}

    def ask(_):
        raise AssertionError("不应进入下一轮")
    c.hard_block = lambda: True
    try:
        c._tool_rounds(ask, [], call("oit_query", {"modules": ["timer"]}), "user", c._epoch)
    except ai_assist.AIError:
        pass
    else:
        raise AssertionError("硬限制下仍执行工具")
    c.flush()


    c2 = comm.Comm(str(root / "data-delay"), str(root / "personas-delay"), chat_fn=fake)
    c2.ai.set_profile("deepseek", api_key="local")
    c2.ai.provider = "deepseek"
    c2.set_cfg(persona="Assistant.txt", split_send=False)
    c2._away_kind = lambda: ""
    scripted.append("自然语言评判")
    assert c2.send("请评判演奏", reply_delay_seconds=65) == ""
    review_user = [m for m in c2.messages if m["role"] == "me"][-1]
    until = time.monotonic() + 5
    while c2.busy and time.monotonic() < until:
        time.sleep(0.01)
        c2.tick()
    review_reply = [m for m in c2.messages if m["role"] == "ai"][-1]
    assert review_user["reply_after"] >= review_user["ts"] + 65000
    assert review_reply.get("hold") and review_reply["due"] >= review_user["reply_after"]
    synced = c2.sync_doc()[f"m:{c2.pid}:{review_user['uid']}"]
    assert synced["reply_after"] == review_user["reply_after"]
    c2_peer = comm.Comm(str(root / "data-delay-peer"), str(root / "personas-delay-peer"), chat_fn=fake)
    c2_peer.apply_doc({f"m:{c2.pid}:{review_user['uid']}": synced})
    received = next(m for m in c2_peer._state_of(c2.pid)["messages"] if m["uid"] == review_user["uid"])
    assert received["reply_after"] == review_user["reply_after"]
    review_reply["late"] = True
    review_reply["due"] = review_user["reply_after"] + 60000
    c2._away_kind = lambda: ""
    c2._ms = lambda: review_user["reply_after"] - 1000
    c2._release_held()
    assert review_reply["hold"], "late acceleration must not release a performance review early"
    c2._ms = lambda: review_user["reply_after"] + 1000
    c2._release_held()
    assert not review_reply.get("hold")
    c2.flush()

    image_calls = []
    def image_fake(profile, system, messages, **kwargs):
        image_calls.append((profile["config_id"], messages[-1]["content"]))
        return "我看到了图片内容"
    c3 = comm.Comm(str(root / "data-vision"), str(root / "personas-vision"), chat_fn=image_fake)
    c3.ai.set_profile("deepseek", api_key="local")
    c3.ai.provider = "deepseek"
    c3.set_cfg(persona="Assistant.txt", split_send=False)
    c3.now = lambda: datetime(2026, 12, 5, 7, 0)
    c3.state_fn = lambda: "idle"
    c3._away_kind = lambda: ""
    image_data = b"\x89PNG\r\n\x1a\n" + b"0" * 64
    assert c3.send("请看图", image=image_data) == ""
    until = time.monotonic() + 5
    while c3.busy and time.monotonic() < until:
        time.sleep(0.01)
        c3.tick()
    assert [x[0] for x in image_calls] == ["deepseek"]
    assert len(image_calls) == 1 and not c3.error
    c3.flush()


def music_tool_checks():
    import music_library
    root = Path(tempstore.mkdtemp("music-tool-check"))
    library = music_library.manager(root)
    catalog = library.catalog()
    assert len(catalog) == len(library.manifest) - 4
    intimate_id = next(item["id"] for item in library.manifest if item.get("relationship_required"))

    class Context(ToolsMixin):
        _epoch = 7
        dir = str(root)
        _related = False
        _valence = 0
        hard_block = lambda self: False
        log = lambda self, message: None
        state_fn = lambda self: "idle"
        persona_name = lambda self: "Claudia.txt"
        related = lambda self: self._related
        offense_blocked = lambda self: False
        _interaction_prepare = lambda self: {"valence": self._valence}

    access = Context()
    access._related, access._valence = True, 70
    visible = library.catalog("Claudia.txt", access.related(), access._interaction_prepare()["valence"])
    assert intimate_id in {item["id"] for item in visible}
    access._valence = 69.99
    assert intimate_id not in {item["id"] for item in library.catalog("Claudia.txt", access.related(), access._interaction_prepare()["valence"])}

    # 目录通过后状态若跌破门槛，后续选曲仍被拒绝。
    access._valence = 70
    select_after_gate = [tools.pack(name="oit_music_catalog"), tools.pack(name="oit_music_select", arguments={"id": intimate_id}),
                         tools.pack(text="不能选", name="oit_reply", arguments={"text": "不能选"})]
    calls = 0
    def drop_valence(history):
        nonlocal calls
        calls += 1
        if calls == 1:
            access._valence = 69.99
        return select_after_gate.pop(0)
    operation, _ = access._tool_rounds(drop_valence, [], select_after_gate.pop(0), "user", 7)
    assert operation is None

    replies = [tools.pack(name="oit_music_select", arguments={"id": catalog[6]["id"]}),
               tools.pack(text="我选了梦幻曲", name="oit_reply", arguments={"text": "我选了梦幻曲"})]
    operation, reply = Context()._tool_rounds(lambda _: replies.pop(0), [], tools.pack(name="oit_music_catalog"), "user", 7)
    assert operation == {"type": "music_select", "id": catalog[6]["id"]}
    assert tools.text_of(reply) == "我选了梦幻曲" and library.selection() is None

    generated = {"id": catalog[6]["id"], "title": catalog[6]["title"], "reused": False}
    seen = []
    replies = [tools.pack(name="oit_music_select", arguments={"id": catalog[6]["id"]}),
               tools.pack(name="oit_music_generate_midi", arguments={"id": catalog[6]["id"]}),
               tools.pack(text="MIDI 已生成", name="oit_reply", arguments={"text": "MIDI 已生成"})]
    with patch("music_library.MusicLibrary.generate_midi", return_value=generated):
        operation, reply = Context()._tool_rounds(lambda history: seen.append(history) or replies.pop(0), [],
                                                  tools.pack(name="oit_music_catalog"), "user", 7)
    assert operation == {"type": "music_select", "id": catalog[6]["id"]} and tools.text_of(reply) == "MIDI 已生成"
    assert '"format": "MIDI"' in seen[0][-1]["content"]

    replies = [tools.pack(name="oit_music_select", arguments={"id": catalog[6]["id"]}),
               tools.pack(name="oit_music_perform", arguments={"id": catalog[6]["id"]}),
               tools.pack(text="我来演奏", name="oit_reply", arguments={"text": "我来演奏"})]
    access._valence = 30
    ready = {"id": catalog[6]["id"], "title": catalog[6]["title"], "path": str(root / "song.mp3")}
    with patch("music_library.MusicLibrary.prepare_performance", return_value=ready):
        operation, reply = access._tool_rounds(lambda _: replies.pop(0), [],
                                                  tools.pack(name="oit_music_catalog"), "user", 7)
    assert operation == {"type": "music_perform", "id": catalog[6]["id"], "path": ready["path"]}
    assert tools.text_of(reply) == "我来演奏"

    # 没有选曲、主动消息或专注时均不能生成演奏音频。
    for kind, context in (("user", Context()), ("proactive", Context()), ("user", Context())):
        context._valence = 30
        if kind == "user" and library.selection("Claudia.txt"):
            context.state_fn = lambda: "focus"
        seen.clear()
        replies = [tools.pack(name="oit_reply", arguments={"text": "暂时不能演奏"})]
        with patch("music_library.MusicLibrary.prepare_performance") as prepare:
            context._tool_rounds(lambda history: seen.append(history) or replies.pop(0), [],
                                 tools.pack(name="oit_music_perform", arguments={"id": catalog[6]["id"]}), kind, 7)
        assert not prepare.called and '"ok": false' in seen[0][-1]["content"]
        library.select(catalog[6]["id"], "Claudia.txt")

    access._valence = 29.99
    replies = [tools.pack(name="oit_music_perform", arguments={"id": catalog[6]["id"]}),
               tools.pack(text="现在不想弹", name="oit_reply", arguments={"text": "现在不想弹"})]
    seen.clear()
    with patch("music_library.MusicLibrary.prepare_performance") as prepare:
        access._tool_rounds(lambda history: seen.append(history) or replies.pop(0), [],
                            tools.pack(name="oit_music_catalog"), "user", 7)
    assert not prepare.called and "演奏意愿门槛" in seen[0][-1]["content"]
    access._valence = 70
    access.offense_blocked = lambda: True
    seen.clear()
    replies = [tools.pack(text="尚未原谅", name="oit_reply", arguments={"text": "尚未原谅"})]
    with patch("music_library.MusicLibrary.prepare_performance") as prepare:
        access._tool_rounds(lambda history: seen.append(history) or replies.pop(0), [],
                           tools.pack(name="oit_music_perform", arguments={"id": catalog[6]["id"]}), "user", 7)
    assert not prepare.called and "尚未原谅" in seen[0][-1]["content"]


def request_attachment_checks():
    """请求附件随下一条消息提交；用户发起共读须经人设明确同意。"""
    root = Path(tempstore.mkdtemp("comm-request-attachments"))
    packets, replies = [], []
    def fake(_profile, _system, messages, **_kwargs):
        packets.append([dict(m) for m in messages])
        return replies.pop(0)
    c = comm.Comm(str(root / "data"), str(root / "personas"), chat_fn=fake)
    c.ai.set_profile("deepseek", api_key="local")
    c.ai.provider = "deepseek"
    c.set_cfg(persona="Assistant.txt", split_send=False)
    c.state_fn = lambda: "idle"
    c._away_kind = lambda: ""
    opened = []
    c.now = lambda: datetime(2026, 12, 5, 7, 0)
    c.on_coread_open = lambda: opened.append("opened")
    replies.append(call("oit_reply", {"text": "好。", "answer": "no"}))
    assert c.toggle_request_draft("coread") == ""
    assert c.toggle_request_draft("share") == ""
    assert c.request_draft_labels()
    assert c.send("") == ""
    until = time.monotonic() + 5
    while c.busy and time.monotonic() < until:
        time.sleep(0.01); c.tick()
    assert not c.busy and not c.error, c.error
    assert opened == [], "拒绝共读后不得打开阅读室"
    assert not c.share_on(), "share data 仍须明确同意"
    assert not any(c.request_draft.values()) and not c.request_draft_labels()
    sent = next(m["content"] for m in packets[0] if m["role"] == "user")
    assert "共同阅读" in sent and "share data" in sent and "只有明确同意后" in sent
    assert c.visible()[0]["text"] == "🙈 share data\n📚 共读"

    c.set_music_review_draft("请评判演奏。", 0)
    assert c.request_draft_labels() == ["🎼 演奏复盘"]
    assert c.send("这是我的演奏") == ""
    until = time.monotonic() + 5
    while c.busy and time.monotonic() < until:
        time.sleep(0.01); c.tick()
    message = c.visible()[-1]["text"]
    assert message == "🎼 演奏复盘\n这是我的演奏"
    assert "请评判演奏。" in next(m["api"] for m in reversed(c.messages) if m["role"] == "me")

    c.set_music_review_draft("请解析原曲技巧与情感。", 0, label="🎼 原曲解析")
    assert c.request_draft_labels() == ["🎼 原曲解析"]
    assert c.send("看看这首曲子") == ""
    until = time.monotonic() + 5
    while c.busy and time.monotonic() < until:
        time.sleep(0.01); c.tick()
    message = c.visible()[-1]["text"]
    assert message == "🎼 原曲解析\n看看这首曲子"
    assert "请解析原曲技巧与情感。" in next(m["api"] for m in reversed(c.messages) if m["role"] == "me")

    replies.append(call("oit_reply", {"text": "可以。", "answer": "yes"}))
    assert c.toggle_request_draft("coread") == ""
    assert c.send("") == ""
    until = time.monotonic() + 5
    while c.busy and time.monotonic() < until:
        time.sleep(0.01); c.tick()
    assert not c.busy and not c.error, c.error
    assert opened == ["opened"], "只有明确同意后才打开共读室"

    proactive = comm.Comm(str(root / "proactive-data"), str(root / "proactive-personas"), chat_fn=fake)
    proactive.set_cfg(persona="Assistant.txt", split_send=False)
    quote = "我现在有空，想一起读。"
    proactive._add("me", quote)
    offer_call = call("oit_reading_offer", {"free_statement": quote})
    reply = call("oit_reply", {"text": "要不要一起读？"})
    op, _ = proactive._tool_rounds(lambda _history: reply, [], offer_call, "proactive", proactive._epoch)
    assert op and op["type"] == "coread_offer"
    offer_message = proactive._add("ai", "要不要一起读？")
    assert proactive._coread_offer_apply(op, offer_message)
    assert proactive.coread_offer().get("state") == "invite"
    proactive.flush(); proactive.voice.close()

    c.on_share_open = lambda: opened.append("share")
    replies.append(call("oit_reply", {"text": "可以。", "answer": "yes"}))
    assert c.toggle_request_draft("share") == ""
    assert c.send("") == ""
    until = time.monotonic() + 5
    while c.busy and time.monotonic() < until:
        time.sleep(0.01); c.tick()
    assert not c.busy and c.share_on() and opened[-1] == "share"
    c.flush()


def memory_tool_checks():
    class Context(ToolsMixin):
        _epoch = 9
        cfg = {"mem_live": ""}
        hard_block = lambda self: False
        save_chat = lambda self: None
        _push = lambda self: None
        _ms = lambda self: 1234

    context = Context()
    calls = [tools.pack(name="oit_memory_edit", arguments={"action": "add", "target": "", "text": "用户正在准备考试"}),
             tools.pack(name="oit_reply", arguments={"text": "我会记住这件事"})]
    op, _ = context._tool_rounds(lambda _: calls.pop(0), [], calls.pop(0), "proactive", 9)
    assert op == {"type": "memory_event", "action": "add", "target": "", "text": "用户正在准备考试"}
    context._memory_event_apply(op)
    assert context.cfg["mem_live"] == "- [#E1] 用户正在准备考试" and context.cfg["mem_ts"] == 1234 and context.cfg["mem_live_ts"] == 1234
    for action, target, text, expected in (("correct", "用户正在准备考试", "用户下周参加考试", "- [#E1] 用户下周参加考试"),
                                          ("remove", "#E1", "", "")):
        calls = [tools.pack(name="oit_memory_edit", arguments={"action": action, "target": target, "text": text}),
                 tools.pack(name="oit_reply", arguments={"text": "已更新"})]
        op, _ = context._tool_rounds(lambda _: calls.pop(0), [], calls.pop(0), "user", 9)
        assert op["type"] == "memory_event"
        context._memory_event_apply(op)
        assert context.cfg["mem_live"] == expected

    saved = []
    class ReadingContext(Context):
        reading_mode = True
        coread_memory_fn = lambda self, **kwargs: saved.append(kwargs) or {"memory": {"chapter_key": kwargs["chapter"]}}
    reading = ReadingContext()
    calls = [tools.pack(name="oit_reading_memory", arguments={"action": "lookup", "book_title": "局外人"}),
             tools.pack(name="oit_reply", arguments={"text": "我查到了这本书的共读记录。"})]
    op, _ = reading._tool_rounds(lambda _: calls.pop(0), [], calls.pop(0), "user", 9)
    assert op is None and saved[0]["action"] == "lookup" and saved[0]["book_title"] == "局外人"
    calls = [tools.pack(name="oit_reading_memory", arguments={"action": "save", "book_id": 3,
             "chapter": "chapter-1", "chapter_title": "第一章", "summary": "用户认为叙述者不可靠",
             "annotations": "待回看开头伏笔", "mode": "replace"}),
             tools.pack(name="oit_reply", arguments={"text": "我记下这一章的讨论了。"})]
    op, _ = reading._tool_rounds(lambda _: calls.pop(0), [], calls.pop(0), "user", 9)
    assert op is None and saved[-1]["action"] == "save" and saved[-1]["book_id"] == 3


def offense_checks():
    from copy import deepcopy
    from comm.comm_offenses import offenses_norm, offenses_active, offenses_rate, offenses_apply
    from comm.comm_interaction import interaction_norm, interaction_prompt, interaction_valence_add, interaction_roll, interaction_settle
    now = 1805491140000
    record = {"id": "user:1", "at": now, "reason": "无视拒绝，继续纠缠", "ts": now, "forgiven": False}
    for count in range(7):
        d = interaction_norm({"offenses": [dict(record, id=f"user:{n}") for n in range(count)]})
        assert offenses_rate(d) == max(0, round(1 - count * 0.2, 10))
        interaction_valence_add(d, [("joy", 40)], 1, now)
        assert d["valence"] == max(0, 40 - count * 8)
        d.update(valence=0, valence_cooldowns={}, valence_chain_until=0)
        interaction_valence_add(d, [("hurt", -40)], 1, now)
        assert d["valence"] == -40, "冒犯倍率不减少负向变化"
    for amount, expected in ((40, 20), (-40, -8)):
        d = interaction_norm({"pending": {"sleeping-message": False},
                              "pending_sleep": {"sleeping-message": True, "stale-message": True}})
        assert d["pending_sleep"] == {"sleeping-message": True}
        interaction_valence_add(d, [("sleep-rate", amount)], 1, now, sleep=True)
        assert d["valence"] == expected
    # 安卓旧版 pending_sleep 为 JSON 数组：桌面必须同样能识别睡眠消息（只保留仍在 pending 的 uid）
    d = interaction_norm({"pending": {"sleeping-message": False, "live": False},
                          "pending_sleep": ["sleeping-message", "stale-message", "live"]})
    assert d["pending_sleep"] == {"sleeping-message": True, "live": True}, d["pending_sleep"]
    assert "睡眠期间" in interaction_prompt({}, 0, False, {"joy": (None, "开心")}, sleep=True)
    d = interaction_norm({"offenses": [record], "valence_cooldowns": {"joy": now + 1},
                          "valence_chain_until": now + 1, "burst_until": 1})
    interaction_valence_add(d, [("joy", 40)], 0.5, now)
    assert d["valence"] == 4, "冷却、连锁、爆发和冒犯倍率依次取整"
    end = interaction_settle(d, now, {"burst_end_shift": 20})
    assert end["valence"] == 20 and end["tension"] == 20 and end["shame_turns"] == 2 and end["burst_until"] == 0
    assert interaction_norm(d)["offenses"] == d["offenses"]
    rolled = interaction_roll(d, now + 86400000, 10)
    assert rolled["offenses"] == d["offenses"], "跨天与自然回归不清冒犯"
    baseline = interaction_norm({"valence": 5, "valence_initial": 15, "valence_decay_at": now,
                                 "offenses": [record, dict(record, id="user:2")]})
    assert "INITIAL_VALENCE=-5.0," in interaction_prompt(baseline, 0, False)
    assert interaction_roll(baseline, now)["valence"] == 5
    settled = interaction_roll(baseline, now + 86400000)
    assert settled["valence"] == -5 and settled["valence_initial"] == 15
    settled["offenses"][0] = dict(settled["offenses"][0], forgiven=True)
    assert "INITIAL_VALENCE=5.0," in interaction_prompt(settled, 0, False)
    assert interaction_roll(settled, now + 2 * 86400000)["valence"] == 5
    assert "INITIAL_VALENCE=-100.0," in interaction_prompt(dict(settled, valence_initial=-95), 0, False)
    event = {"index": 1, "action": "add", "target": "", "reason": record["reason"]}
    for protocol in ("openai", "anthropic", "gemini"):
        reply = call("oit_reply", {"text": "请尊重我的边界", "offenses": [event]}, protocol)
        empty = interaction_norm({})
        offenses_apply(empty, reply, 1, "user:1", now, now)
        offenses_apply(empty, reply, 1, "user:1", now, now)
        assert len(offenses_active(empty)) == 1
        assert not tools.args_of(tension_clean(reply)).get("offenses")
        assert offenses_active(empty)[0]["at"] == now
    root = Path(tempstore.mkdtemp("comm-offenses"))
    c = comm.Comm(str(root / "data"), str(root / "personas"))
    c.set_cfg(persona="Assistant.txt", split_send=False)
    c._away_kind = lambda: ""
    def settle(args, epoch=None):
        m = c._add("me", "测试消息")
        c._interaction_sent(m["text"], m)
        c._interaction_judge_note("user")
        c._finish("user", None, call("oit_reply", {"text": "请尊重边界", **args}),
                  "", c._epoch if epoch is None else epoch)
        return m
    settle({"offenses": [dict(event, index=99999)]})
    assert not offenses_active(c.cfg["interaction"])
    m = settle({"offenses": [event]})
    assert len(offenses_active(c.cfg["interaction"])) == 1 and not c.offense_blocked()
    old_doc = deepcopy(c.sync_doc())
    assert m["uid"] in c.memory_block() and record["reason"] in c.memory_block()
    c.cfg["mem_auto"] = "新摘要"
    assert offenses_active(c.cfg["interaction"])
    c.clear()
    assert len(offenses_active(c.cfg["interaction"])) == 1, "普通清空聊天不能代替原谅"
    c.apply_doc(old_doc)
    assert len(offenses_active(c.cfg["interaction"])) == 1
    forgive = {"index": 1, "action": "forgive", "target": m["uid"], "reason": "确认对方已理解边界，愿意原谅"}
    settle({"offenses": [forgive]}, c._epoch - 1)
    assert offenses_active(c.cfg["interaction"]), "过期回复不能原谅"
    # 过期待判断项仍在；明确选择新消息的本轮序号。
    forgive["index"] = 2
    settle({"offenses": [forgive]})
    assert not offenses_active(c.cfg["interaction"])
    c.apply_doc(old_doc)
    assert not offenses_active(c.cfg["interaction"]), "旧同步记录不能复活已获原谅的冒犯"
    c.clear()
    c.apply_doc(old_doc)
    assert not offenses_active(c.cfg["interaction"]), "跨清空世代仍保留原谅墓碑"
    c.set_cfg(persona="Claudia.txt")
    c._interaction_set(interaction_norm({"offenses": [record]}))
    assert c.offense_blocked()
    c._love_confirm("user")
    assert not c.related()
    c._finish("user", None, call("oit_reply", {"accept_relationship": True}), "", c._epoch)
    assert not c.related() and "冒犯" not in c.messages[-1]["text"]
    c._love_set(inv=c._ms())
    assert c.love_respond(True) == "" and not c.related() and not c.love_invite()
    assert not c._love_check(c.now(), [], set())
    c._finish("love", None, call("oit_reply", {"text": "我喜欢你"}), "", c._epoch)
    assert not any(x["text"] == "我喜欢你" for x in c.messages)

    sleep = comm.Comm(str(root / "sleep-data"), str(root / "sleep-personas"),
                      now=lambda: datetime(2026, 11, 20, 2), chat_fn=lambda *_: "")
    sleep.set_cfg(persona="Claudia.txt", split_send=False)
    sleep.other_status = lambda now=None, ctx=None: {"kind": "sleep"}
    asleep_message = sleep._add("me", "测试睡眠期间的效价倍率")
    sleep._interaction_sent(asleep_message["text"], asleep_message)
    assert sleep.cfg["interaction"]["pending_sleep"] == {asleep_message["uid"]: True}
    note = sleep._interaction_judge_note("user")
    assert "发送时处于睡眠" in note and "0.5" in note and "0.2" in note
    sleep._interaction_judged("[valence:1:sermon_willingness:40]")
    assert sleep.cfg["interaction"]["valence"] == 20
    assert not sleep.cfg["interaction"]["pending_sleep"]
    sleep.flush(); sleep.voice.close()

    c.save_chat()
    c.flush()  # 等异步存档完成再模拟重启。
    restored = comm.Comm(str(root / "data"), str(root / "personas"))
    assert restored.offense_blocked(), "重启保留冒犯及门禁"
    current = deepcopy(restored.cfg["interaction"])
    restored.apply_doc({f"interaction:{restored.pid}": {"offenses": [dict(record, id="other-device:2")], "ts": 0,
                                                         "clear": restored.cfg["clear_ts"]}})
    assert len(offenses_active(restored.cfg["interaction"])) == 2, "旧情绪版本也须合并独立冒犯"
    assert restored.cfg["interaction"]["valence"] == current["valence"]
    c.flush(); c.voice.close(); restored.flush(); restored.voice.close()
    assert offenses_norm([None, {}, dict(record, at=float("inf"))]) == []


def music_commit_checks():
    import music_library
    root = Path(tempstore.mkdtemp("music-commit-check"))
    c = comm.Comm(str(root / "data"), str(root / "personas"))
    c.set_cfg(persona="Claudia.txt", split_send=False)
    c.state_fn = lambda: "idle"
    c.set_viewing(True)
    c._interaction_prepare = lambda *_: {"valence": 30}
    c._away_kind = lambda: ""
    c.music_player.playing = True
    from comm.comm_interaction import interaction_norm
    c._interaction_prepare = lambda *_: interaction_norm({"valence": 30})
    c.set_viewing(False)
    assert c._state_of(c.pid)["interaction"]["valence"] < 30, "演奏中离开沟通页降低 Claudia 效价"
    c.set_viewing(True)
    c.music_player.playing = False
    c._interaction_prepare = lambda *_: interaction_norm({"valence": 30})
    c.music_player.playing = True
    assert c._music_discourtesy(), "演奏中发言事件被识别"
    assert c._state_of(c.pid)["interaction"]["valence"] < 30, "演奏中发言降低 Claudia 效价"
    c.music_player.playing = False
    library = music_library.manager(c.dir)
    score_id = library.catalog("Claudia.txt")[0]["id"]
    op = {"type": "music_perform", "id": score_id, "path": str(root / "song.mp3")}
    reply = tools.pack(name="oit_reply", arguments={"text": "我来弹这首"})
    with patch.object(c.music_player, "play", return_value=True) as play:
        # 延迟消息不提前播放；展示后只播放一次，动作不混入存档或同步。
        c._active_reply_after = c._ms() + 60000
        c._finish("user", None, reply, "", c._epoch, op)
        message = c.messages[-1]
        assert message.get("hold") and c._music_actions and not play.called
        assert not any("music" in key or "path" in key for key in message)
        message["due"] = message["reply_after"] = 0
        c._release_held()
        assert play.call_count == 1 and not c._music_actions
        assert library.selection("Claudia.txt")["id"] == score_id
        c._music_tick()
        assert play.call_count == 1
        c._active_reply_after = c._ms() + 60000
        c._finish("user", None, reply, "", c._epoch, op)
        c._interaction_prepare = lambda *_: {"valence": 29.99}
        message = c.messages[-1]
        message["due"] = message["reply_after"] = 0
        c._release_held()
        assert play.call_count == 1 and not c._music_actions, "Claudia效价在回复延迟期间跌破30时不播放"
        c._interaction_prepare = lambda *_: {"valence": 30}
        # 拒绝与过期回复均不能播放。
        c._finish("user", None, tools.pack(name="oit_reply", arguments={"refuse": True}), "", c._epoch, op)
        c._finish("user", None, reply, "", c._epoch - 1, op)
        assert play.call_count == 1
        c._active_reply_after = c._ms() + 60000
        c._finish("user", None, reply, "", c._epoch, op)
        assert c._music_actions
        with patch.object(c.music_player, "stop") as stop:
            c._finish("user", None, tools.pack(name="oit_reply", arguments={"text": "停止了"}), "", c._epoch, {"type": "music_stop"})
            assert stop.called and not c._music_actions
        c._active_reply_after = c._ms() + 60000
        c._finish("user", None, reply, "", c._epoch, op)
        c.clear()
        assert not c._music_actions and play.call_count == 1
        from comm.comm_interaction import interaction_norm
        c.cfg["interaction"] = interaction_norm({"offenses": [{"id": "music-offense", "at": c._ms(),
            "ts": c._ms(), "reason": "无视边界", "forgiven": False}]})
        c._music_actions[123] = (c._epoch, op)
        c._music_deliver({"id": 123})
        assert play.call_count == 1, "准备完成后新增冒犯仍不能播放"
        c._music_actions[124] = (c._epoch, op)
        with patch.object(c.music_player, "stop") as stop:
            c._music_tick()
            assert stop.called and not c._music_actions, "未原谅时停止演奏并取消待播"
    c.flush()


def adult_state_checks():
    root = Path(tempstore.mkdtemp("adult-state-check"))
    c = comm.Comm(str(root / "data"), str(root / "personas"),
                  now=lambda: datetime(2026, 11, 20, 12), chat_fn=lambda *_: "")
    c.set_cfg(persona="Claudia.txt", split_send=False)
    assert not c.user_adult()
    assert "USER_ADULT=UNKNOWN" in c.interaction_note()
    assert "user_adult" not in c.sync_doc()

    # 模型回复（无论正文还是工具参数）均不能再自行修改成年状态
    c._finish("user", None, tools.pack("user_adult=true"), "", c._epoch)
    c._finish("user", None, call("oit_reply", {"text": "我知道了。"}), "", c._epoch)
    c._finish("proactive", None, call("oit_reply", {"text": "主动"}), "", c._epoch)
    assert not c.user_adult() and "USER_ADULT=UNKNOWN" in c.interaction_note()

    # 沟通页面手动开启成年状态，后续每次对话前发送 USER_ADULT=YES
    assert c.set_user_adult(True)
    assert c.user_adult()
    assert "USER_ADULT=YES" in c.interaction_note()
    ua_doc = c.sync_doc().get("user_adult")
    assert isinstance(ua_doc, dict) and ua_doc.get("v") is True and ua_doc.get("t", 0) > 0

    # 清空聊天不重置已设置的成年状态，重启持久化
    c.clear()
    assert c.user_adult() and "USER_ADULT=YES" in c.interaction_note()
    c.flush()
    reloaded = comm.Comm(str(root / "data"), str(root / "personas"))
    assert reloaded.user_adult() and "USER_ADULT=YES" in reloaded.interaction_note()

    # 跨设备双向同步：未设置端不覆盖已设置端；已设置端同步到未设置端，且手动改回未确认也能同步
    peer = comm.Comm(str(root / "peer-data"), str(root / "peer-personas"))
    assert not peer.user_adult()
    reloaded.apply_doc(peer.sync_doc())
    assert reloaded.user_adult(), "未设置端不能把已设置状态覆写回未知"
    peer.apply_doc(reloaded.sync_doc())
    assert peer.user_adult() and "USER_ADULT=YES" in peer.interaction_note()
    assert reloaded.set_user_adult(False)
    assert not reloaded.user_adult() and "USER_ADULT=UNKNOWN" in reloaded.interaction_note()
    peer.apply_doc(reloaded.sync_doc())
    assert not peer.user_adult() and "USER_ADULT=UNKNOWN" in peer.interaction_note()
    c.voice.close(); reloaded.flush(); reloaded.voice.close(); peer.flush(); peer.voice.close()


def api_edge_case_checks():
    """回归：流式思维签名、多模态深拷贝、400 不误拉黑、推理模型参数、CLI 隔离、图片重载、心理合并与后台工具。"""
    import base64
    import io

    def profile(protocol):
        base = {"anthropic": "https://api.anthropic.com", "gemini": "https://generativelanguage.googleapis.com"}.get(protocol, "https://api.openai.com/v1")
        fam = {"anthropic": "claude", "gemini": "gemini"}.get(protocol, "chatgpt")
        return {"protocol": protocol, "provider": fam, "family": fam, "base_url": base, "model": "test-model", "api_key": "k"}

    # 1. OpenAI 推理模型使用 max_completion_tokens 且不发 temperature
    for model in ("o3-mini", "gpt-5", "openai/o4-mini"):
        p = {"protocol": "openai", "provider": "chatgpt", "family": "chatgpt",
             "base_url": "https://api.openai.com/v1", "model": model, "api_key": "k"}
        b = ai_http._build_body(p, "sys", [{"role": "user", "content": "hi"}], 2048, 0.8, True)
        assert b.get("max_completion_tokens") == 2048 and "max_tokens" not in b and "temperature" not in b, (model, b)

    # 2. Anthropic apply_body 多模态深拷贝，不污染原始 history
    p_anth = profile("anthropic")
    img_block = [{"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "AA=="}},
                 {"type": "text", "text": "看图"}]
    history = [{"role": "user", "content": img_block}]
    b_cached = ai_http._build_body(p_anth, "sys", history, 2048, 0.8, True, False, False)
    tools.apply_body(b_cached, "anthropic", history, False)
    assert "cache_control" not in img_block[-1], "apply_body 不应原地修改 history 中的多模态 dict"
    b_nocache = ai_http._build_body(p_anth, "sys", history, 2048, 0.8, False, False, False)
    tools.apply_body(b_nocache, "anthropic", history, False)
    assert "cache_control" not in b_nocache["messages"][-1]["content"][-1]

    # 3. 无关 400 不得污染 STREAM_REJECT / CACHE_REJECT
    p_bad = {"protocol": "openai", "provider": "custom", "family": "other",
             "base_url": "https://example.invalid/v1", "model": "bad-400-test", "api_key": "k"}
    ep = ai_http.policy.scope(p_bad, ai_http.endpoint(p_bad))
    ai_http.STREAM_REJECT.discard(ep)
    ai_http.CACHE_REJECT.discard(ep)
    with patch.object(ai_http, "_send_stream", side_effect=ai_assist.AIError("http", "服务商返回 400: context length exceeded")), \
            patch.object(ai_http, "_send", side_effect=ai_assist.AIError("http", "服务商返回 400: context length exceeded")):
        try:
            ai_assist.chat_messages(p_bad, "sys", [{"role": "user", "content": "hi"}],
                                    max_tokens=2048, cache=True, think=True, tools=True, on_delta=lambda _t: None)
            raise AssertionError("应抛出 400 错误")
        except ai_assist.AIError as exc:
            assert exc.kind == "http"
    assert ep not in ai_http.STREAM_REJECT and ep not in ai_http.CACHE_REJECT

    # 4. 流式响应保留 Anthropic thinking/signature、DeepSeek reasoning_content、Gemini thoughtSignature
    class _FakeResp(io.BytesIO):
        def __init__(self, payload: bytes):
            super().__init__(payload)
            self.headers = {"Content-Type": "text/event-stream"}
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False

    anth_sse = "\n".join([
        'event: message_start',
        'data: {"type":"message_start","message":{"usage":{"input_tokens":10}}}',
        '',
        'event: content_block_start',
        'data: {"type":"content_block_start","index":0,"content_block":{"type":"thinking","thinking":""}}',
        '',
        'event: content_block_delta',
        'data: {"type":"content_block_delta","index":0,"delta":{"type":"thinking_delta","thinking":"先想"}}',
        '',
        'event: content_block_delta',
        'data: {"type":"content_block_delta","index":0,"delta":{"type":"signature_delta","signature":"sig_123"}}',
        '',
        'event: content_block_start',
        'data: {"type":"content_block_start","index":1,"content_block":{"type":"tool_use","id":"call_a","name":"oit_query","input":{}}}',
        '',
        'event: content_block_delta',
        'data: {"type":"content_block_delta","index":1,"delta":{"type":"input_json_delta","partial_json":"{\\"modules\\":[\\"timer\\"]}"}}',
        '',
        'event: message_delta',
        'data: {"type":"message_delta","delta":{"stop_reason":"tool_use"},"usage":{"output_tokens":5}}',
        '',
        'event: message_stop',
        'data: {"type":"message_stop"}',
        '',
    ]).encode("utf-8")
    anth_data = ai_http._send_stream(p_anth, {"model": "m", "tools": [1]}, 10, lambda req, timeout=None: _FakeResp(anth_sse), lambda _t: None)
    assert anth_data["content"][0]["thinking"] == "先想" and anth_data["content"][0]["signature"] == "sig_123", anth_data

    ds_sse = "\n".join([
        'data: {"choices":[{"delta":{"reasoning_content":"深度"},"finish_reason":null}]}',
        'data: {"choices":[{"delta":{"reasoning_content":"思考","tool_calls":[{"index":0,"id":"c1","function":{"name":"oit_query","arguments":"{\\"modules\\":[\\"timer\\"]}"}}]},"finish_reason":null}]}',
        'data: {"choices":[{"delta":{},"finish_reason":"tool_calls"}]}',
        'data: [DONE]',
    ]).encode("utf-8")
    ds_data = ai_http._send_stream(profile("openai"), {"model": "m", "tools": [1]}, 10, lambda req, timeout=None: _FakeResp(ds_sse), lambda _t: None)
    assert ds_data["choices"][0]["message"]["reasoning_content"] == "深度思考", ds_data

    gem_sse = "\n".join([
        'data: {"candidates":[{"index":0,"content":{"role":"model","parts":[{"thought":true,"text":"想"}]}}]}',
        'data: {"candidates":[{"index":0,"content":{"role":"model","parts":[{"thought":true,"text":"完了","thoughtSignature":"tsig_9"}]}}]}',
        'data: {"candidates":[{"index":0,"content":{"role":"model","parts":[{"functionCall":{"name":"oit_reply","args":{"text":"好"}}}]},"finishReason":"STOP"}]}',
        'data: [DONE]',
    ]).encode("utf-8")
    gem_data = ai_http._send_stream(profile("gemini"), {"tools": [1]}, 10, lambda req, timeout=None: _FakeResp(gem_sse), lambda _t: None)
    assert gem_data["candidates"][0]["content"]["parts"][0]["thoughtSignature"] == "tsig_9", gem_data

    # 5. CLI isolated=True 不绑定主会话；心理子代理合并用户消息；图片重试回读；后台主动工具闭环
    root = Path(tempstore.mkdtemp("misc", prefix="comm-api-edge-"))
    (root / "personas").mkdir()
    (root / "personas" / "A.txt").write_text("你是A。\n", encoding="utf-8")
    (root / "personas" / "B.txt").write_text("你是B。", encoding="utf-8")
    (root / "personas" / "B_templates.json").write_text(
        '{"schedule":["12:00-13:00:空闲"],"settings":{"空闲发起谈话概率":"100%"}}', encoding="utf-8")
    captured = []
    png = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/n6sAAAAASUVORK5CYII=")

    def fake_chat(prof, system, messages, **kwargs):
        captured.append((prof, system, messages, kwargs))
        if len(captured) == 1:
            raise ai_assist.AIError("network", "临时断网")
        return tools.pack("收到了", "oit_reply", {"text": "收到了"})

    c = comm.Comm(str(root / "data"), str(root / "personas"),
                  now=lambda: datetime(2026, 6, 1, 10, 0), chat_fn=fake_chat)
    c.ai.set_profile("claude", api_key="k")
    c.ai.provider = "claude"
    c.set_persona("A.txt")
    c.ai.assign_config("A.txt", "claude")
    c.ai.assign_config("B.txt", "claude")
    # CLI profile isolation check
    with patch.object(ai_assist, "is_cli_profile", return_value=True):
        assert "_session_store" in c.profile("A.txt")
        assert "_session_store" not in c.profile("A.txt", isolated=True)
    # Image reload on retry + mental_health merges into last user message (no consecutive user turns)
    with patch.object(c, "subagent_call", return_value="情绪有些低落"):
        assert c.send("我好累好难受不想活了", image=png) == ""
        deadline = time.monotonic() + 3.0
        while c.busy and time.monotonic() < deadline:
            c.tick(); time.sleep(0.02)
        c.tick()
        assert c.error and c._request_image is None
        c._request("retry")
        deadline = time.monotonic() + 3.0
        while c.busy and time.monotonic() < deadline:
            c.tick(); time.sleep(0.02)
        c.tick()
    assert len(captured) >= 2
    for _prof, _sys, msgs, _kw in captured[:2]:
        roles = [m["role"] for m in msgs]
        assert all(roles[i] != roles[i + 1] for i in range(len(roles) - 1)), f"不应出现连续相同角色: {roles}"
        last_content = msgs[-1]["content"]
        assert isinstance(last_content, list) and any(p.get("type") == "image" for p in last_content), "重试后图片应从磁盘回读"
        assert any("心理子代理内部分析" in str(p.get("text", "")) for p in last_content), "心理分析应合并到末尾用户消息"

    # Background proactive tool call should get a tool result and complete with oit_reply
    bg_calls = []
    def bg_fake(prof, system, messages, **kwargs):
        bg_calls.append(messages)
        if len(bg_calls) == 1:
            return tools.pack("", "oit_query", {"modules": ["timer"]},
                              wire={"role": "assistant", "content": [{"type": "tool_use", "id": "bg1", "name": "oit_query", "input": {"modules": ["timer"]}}]})
        return tools.pack("午安呀", "oit_reply", {"text": "午安呀"})

    c.chat_fn = bg_fake
    pid_b = comm.pid_of("B.txt")
    entries, probs, rt = c._info_of("B.txt")
    ctx = {"pid": pid_b, "name": "B.txt", "st": c._state_of(pid_b), "entries": entries, "rt": rt,
           "segs": [(e["kind"], e["start"]) for e in entries if e["kind"]], "probs": probs}
    c._bg_request(ctx, "proactive", "[系统] 主动打招呼")
    deadline = time.monotonic() + 3.0
    while c._bg_busy and time.monotonic() < deadline:
        c.tick(); time.sleep(0.02)
    c.tick()
    assert len(bg_calls) == 2, f"后台主动消息调工具后应继续完成 oit_reply: {len(bg_calls)}"
    assert any(m.get("text") == "午安呀" for m in c._state_of(ctx["pid"])["messages"])

    # _check_wait must not fire or burn chased=True during hard_block or away state
    c.set_persona("A.txt")
    c.clear()
    wait_msg = c._add("ai", "一会儿记得告诉我")
    wait_msg["wait"] = 1
    wait_msg["shown"] = c._ms() - 120_000
    c.hard_block = lambda: True
    assert c._check_wait() is False and not wait_msg.get("chased")
    c.hard_block = lambda: False
    c._away_kind = lambda: "sleep"
    assert c._check_wait() is False and not wait_msg.get("chased")
    c.flush(); c.voice.close()

    # 6. 流式 upstream 错误保留真实原因并脱敏 Key；未吐正文前自动非流式重试一次且不拉黑 STREAM_REJECT
    err_sse = 'event: error\ndata: {"type":"error","error":{"type":"overloaded_error","message":"Overloaded key-secret-999"}}\n\n'.encode("utf-8")
    p_err = dict(profile("anthropic"), api_key="key-secret-999")
    try:
        ai_http._send_stream(p_err, {"model": "m", "tools": [1]}, 10, lambda req, timeout=None: _FakeResp(err_sse), lambda _t: None)
        raise AssertionError("应抛出 upstream 错误")
    except ai_assist.AIError as exc:
        assert exc.kind == "upstream"
        assert "overloaded_error" in exc.message and "Overloaded" in exc.message and "key-secret-999" not in exc.message, exc.message

    ep_retry = ai_http.policy.scope(p_anth, ai_http.endpoint(p_anth))
    ai_http.STREAM_REJECT.discard(ep_retry)
    send_ok = {"content": [{"type": "tool_use", "id": "call_ok", "name": "oit_reply", "input": {"text": "重试成功"}}]}
    with patch.object(ai_http, "_send_stream", side_effect=ai_assist.AIError("upstream", "服务商在流式响应中返回错误: overloaded_error")), \
            patch.object(ai_http, "_send", return_value=send_ok) as mock_send:
        res_retry = ai_assist.chat_messages(p_anth, "sys", [{"role": "user", "content": "hi"}],
                                            max_tokens=2048, cache=False, think=False, tools=True, on_delta=lambda _t: None)
        assert tools.text_of(res_retry) == "重试成功" and mock_send.call_count == 1
    assert ep_retry not in ai_http.STREAM_REJECT, "upstream 瞬时错误重试不应拉黑 STREAM_REJECT"

    def stream_after_delta(_prof, _body, _to, _op, delta_cb, **_kw):
        delta_cb("前半句")
        raise ai_assist.AIError("upstream", "服务商在流式响应中返回错误: overloaded_error")

    with patch.object(ai_http, "_send_stream", side_effect=stream_after_delta), \
            patch.object(ai_http, "_send", side_effect=AssertionError("已吐出正文后不应重试")):
        try:
            ai_assist.chat_messages(p_anth, "sys", [{"role": "user", "content": "hi"}],
                                    max_tokens=2048, cache=False, think=False, tools=True, on_delta=lambda _t: None)
            raise AssertionError("已吐出正文后遇 upstream 应直接报错")
        except ai_assist.AIError as exc:
            assert exc.kind == "upstream"

    # 7. _open_url 遇 TLS UNEXPECTED_EOF_WHILE_READING 时静默重试，最多 2 次后成功
    import ssl
    import urllib.error
    eof_calls = {"n": 0}

    def flaky_opener(_req, timeout=None):
        eof_calls["n"] += 1
        if eof_calls["n"] < 3:
            raise urllib.error.URLError(ssl.SSLEOFError(8, "[SSL: UNEXPECTED_EOF_WHILE_READING] EOF occurred in violation of protocol"))
        return _FakeResp(b'{"ok":true}')

    with patch.object(ai_http.time, "sleep"):
        with ai_http._open_url("http://example.test", 10, flaky_opener) as resp:
            assert resp.read() == b'{"ok":true}'
    assert eof_calls["n"] == 3, eof_calls


def lenient_format_and_retry_checks():
    """oit_reply 容错清洗、自修重试、Gemini 缺标签兜底与下一轮格式提醒。"""
    sanitized = call("oit_reply", {
        "text": "好呀",
        "unknown_field": "drop_me",
        "answer": "",
        "wait_minutes": "5",
        "network_minutes": 31,
        "sleep_delay_minutes": 12.0,
        "offenses": [{"index": 1, "action": "ADD", "reason": "迟到"}],
        "tension": [{"index": 0, "condition": "bad", "gain": 5}, {"index": 1, "condition": "rumination", "gain": 99}],
    })
    args = tools.args_of(sanitized)
    assert comm.clean_reply(sanitized) == ("好呀", 5.0)
    assert "unknown_field" not in args and "answer" not in args
    assert args["network_minutes"] == 30.0 and args["sleep_delay_minutes"] == 12
    assert args["offenses"] == [{"index": 1, "action": "add", "target": "", "reason": "迟到"}]
    assert args["tension"] == [{"index": 1, "condition": "rumination", "gain": 40}]
    warns = tools.warnings_of(sanitized)
    assert warns and any("unknown_field" in w for w in warns)

    assert tools.args_of(call("oit_reply", {"text": "保正文", "answer": "maybe", "wait_minutes": 0})) == {"text": "保正文"}
    assert tools.args_of(call("oit_reply", {"refuse": True, "text": "附带正文"})) == {"refuse": True}
    assert tools.args_of(call("oit_reply", {"silent": True, "refuse": True})) == {"refuse": True}
    assert tools.args_of(call("oit_reply", {"silent": True, "text": "附带正文"})) == {"silent": True}

    p = {"protocol": "openai", "provider": "custom", "base_url": "http://localhost:1", "model": "test", "api_key": "k"}
    packets = []
    scripted = [
        response("openai", "oit_query", {"modules": ["private_data"]}),
        response("openai", "oit_reply", {"text": "已修正"}),
    ]
    with patch.object(ai_http, "_send", side_effect=lambda *a, **kw: (packets.append(a[1]), scripted.pop(0))[1]):
        repaired = ai_assist.chat_messages(p, "system", [{"role": "user", "content": "hi"}], tools=True)
    assert tools.text_of(repaired) == "已修正" and len(packets) == 2
    assert "工具参数格式错误" in packets[1]["messages"][-1]["content"]
    assert tools.warnings_of(repaired)

    bad_json = {"choices": [{"message": {"role": "assistant", "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "oit_reply", "arguments": "{bad"}}]}}]}
    scripted_json = [bad_json, response("openai", "oit_reply", {"text": "JSON修好了"})]
    with patch.object(ai_http, "_send", side_effect=lambda *a, **kw: scripted_json.pop(0)):
        repaired_json = ai_assist.chat_messages(p, "system", [{"role": "user", "content": "hi"}], tools=True)
    assert tools.text_of(repaired_json) == "JSON修好了" and tools.warnings_of(repaired_json)

    gp = {"protocol": "gemini", "provider": "custom", "base_url": "http://localhost:1", "model": "test", "api_key": "k"}
    g_data = {"candidates": [{"content": {"parts": [{"text": "<thought>思考</thought>直接回复正文"}]}}]}
    with patch.object(ai_http, "_send", return_value=g_data):
        g_reply = ai_assist.chat_messages(gp, "system", [{"role": "user", "content": "hi"}], tools=True)
    assert tools.text_of(g_reply) == "直接回复正文"
    assert any("oit_final" in w for w in tools.warnings_of(g_reply))

    root = Path(tempstore.mkdtemp("comm-fmt-remind"))
    seen_msgs = []
    turn_replies = [
        call("oit_reply", {"text": "第一轮", "unknown_x": 1}),
        call("oit_reply", {"text": "第二轮"}),
        call("oit_reply", {"text": "第三轮"}),
    ]
    def fake_comm(profile, system, messages, **kwargs):
        seen_msgs.append(messages[-1]["content"])
        return turn_replies.pop(0)
    c = comm.Comm(str(root / "data"), str(root / "personas"), chat_fn=fake_comm)
    c.ai.set_profile("deepseek", api_key="local")
    c.ai.provider = "deepseek"
    c.set_cfg(persona="Assistant.txt", split_send=False)
    c.state_fn = lambda: "idle"
    c._away_kind = lambda: ""
    c._dream_kick = lambda: False
    for msg in ("一", "二", "三"):
        assert c.send(msg) == ""
        until = time.monotonic() + 5
        while c.busy and time.monotonic() < until:
            time.sleep(0.01)
            c.tick()
        assert not c.busy and not c.error, c.error
    assert "【上次回复格式提醒】" not in seen_msgs[0]
    assert "【上次回复格式提醒】" in seen_msgs[1] and "unknown_x" in seen_msgs[1]
    assert "【上次回复格式提醒】" not in seen_msgs[2]
    c.flush()


def request_policy_checks():
    from ai_assist import request_policy as policy
    from ai_assist.quality import practice_profile, apply_effort
    from ai_assist.ai_common import AIError
    from unittest.mock import patch
    from ai_assist import ai_http
    base = dict(model="gpt-5.2", protocol="openai", provider="chatgpt",
                base_url="https://example.invalid", api_key="secret-test-key")
    p = practice_profile(base, 80, 85, prompt="证明")
    assert policy.budget(p, 4096) == 65536
    assert policy.budget(policy.task(base, "日常沟通", "low"), 1500) == 4096
    assert policy.budget(policy.task(base, "情景小屋", "medium"), 1500) == 16384
    assert policy.scope(p, "u") != policy.scope(dict(p, model="gpt-5.3"), "u")
    policy.recent(True)
    seen = []
    body = apply_effort(p, {"max_tokens": 65536, "messages": [{"content": "private-test-text"}]})

    def reject_param(request):
        seen.append(request.get("reasoning_effort"))
        if seen[-1]:
            raise AIError("http", "服务商返回 400: unsupported reasoning_effort")
        return {"usage": {"completion_tokens_details": {"reasoning_tokens": 456}}}

    policy.dispatch(p, body, reject_param)
    assert seen == ["xhigh", "high", None] and body["reasoning_effort"] == "xhigh"
    seen.clear()
    policy.dispatch(p, body, reject_param)
    assert seen == [None]
    seen.clear()
    policy.dispatch(dict(p, model="gpt-5.3"), body, reject_param)
    assert seen == ["xhigh", "high", None]
    report = policy.recent()
    assert "456" in report and "降级" in report and "secret-test-key" not in report and "private-test-text" not in report
    for strict, message in ((True, "400: unsupported reasoning_effort"), (False, "429: quota"),
                            (False, "400: context length exceeded"), (False, "400: invalid billing credit for reasoning")):
        with patch.object(ai_http, "_send", side_effect=AIError("http", "服务商返回 " + message)) as post:
            try:
                ai_http.chat_messages(dict(p, strict_course="on" if strict else "off"), "s",
                                      [{"role": "user", "content": "x"}], think=True, cache=True)
            except AIError:
                assert post.call_count == 1
            else:
                raise AssertionError("禁止降级时应返回原错误")
    assert policy.recent(True) == "暂无请求"


if __name__ == "__main__":
    tempstore.session("comm-tools-check")
    request_policy_checks()
    transport_checks()
    lenient_format_and_retry_checks()
    api_edge_case_checks()
    silence_checks()
    state_checks()
    request_attachment_checks()
    memory_tool_checks()
    offense_checks()
    adult_state_checks()
    music_tool_checks()
    music_commit_checks()
    root = Path(__file__).resolve().parent.parent
    for name in ("comm_tools.json", "comm_protocol.txt", "comm_legacy_controls.json"):
        assert (root / "defaults" / name).read_text(encoding="utf-8") == (root / "Android version/app/src/main/resources" / name).read_text(encoding="utf-8")
    protocol = (root / "defaults/comm_protocol.txt").read_text(encoding="utf-8")
    specs = json.loads((root / "defaults/comm_tools.json").read_text(encoding="utf-8"))
    query_spec = next(s for s in specs if s["name"] == "oit_query")
    assert "course" in query_spec["parameters"]["properties"]["modules"]["items"]["enum"]
    assert '"daily_discipline"' in (root / "comm/comm_interaction.py").read_text(encoding="utf-8")
    assert '获准查看课程时可查询course模块' in protocol
    assert {s["name"] for s in specs} >= {"oit_music_catalog", "oit_music_select", "oit_music_perform", "oit_memory_edit", "oit_reading_memory"}
    tool = next(s for s in specs if s["name"] == "oit_reply")
    assert "聊天只显示text" in protocol and "wait_minutes" in tool["description"] and "不会显示给用户" in tool["description"]
    assert "network_now" in tool["parameters"]["properties"] and "最多3分钟" not in protocol
    from comm.comm_prompt import conditional_protocol_note
    assert conditional_protocol_note(user_text="早安") == ""
    assert "最多3分钟" in conditional_protocol_note(net_phase="on")
    assert not any(s["function"]["name"] == "oit_room_action" for s in tools.declarations("openai", room_action=False))
    no_read = {s["function"]["name"] for s in tools.declarations("openai", reading_tools=False)}
    assert not (no_read & {"oit_reading_acquire", "oit_reading_books", "oit_reading_page", "oit_reading_comment", "oit_reading_end"})
    assert {"oit_reading_offer", "oit_reading_memory"} <= no_read
    no_img = {s["function"]["name"] for s in tools.declarations("openai", answer_image=False)}
    assert "oit_answer_image" not in no_img
    all_names = {s["function"]["name"] for s in tools.declarations("openai")}
    assert not any(n.startswith("oit_kb_") for n in all_names)
    anth_body = {"system": [{"type": "text", "text": "SYS", "cache_control": {"type": "ephemeral"}}]}
    tools.apply_body(anth_body, "anthropic", [{"role": "user", "content": "hi"}])
    assert anth_body["tools"][-1].get("cache_control") == {"type": "ephemeral"}
    assert "cache_control" not in tools.SPECS[-1]
    for prompt in ("用户在OIT沟通栏选择", "收到系统的联合行动邀请", "Claudia的合约奖励由OIT排入", "邀请分享数据用share_data=true"):
        assert prompt not in protocol, prompt
    legacy = "先输入[messages]查询；回复 [Yes]；结尾写 [waiting for reply]:[5]\n[condition]\nmessages:2\n[/condition]\n"
    migrated = comm.native_persona_text(legacy)
    assert "输入[messages]" not in migrated and 'answer="yes"' in migrated and "wait_minutes" in migrated
    assert "[condition]\nmessages:2\n[/condition]" in migrated

    # 6. 推理模型输出预算、Gemini 中转不发 thinking、截断/拦截区分及自动提额重试、400 回落不误拉黑
    assert ai_http.effective_max_tokens({"model": "gemini-4-neon-xhigh"}, 8192, False) >= 32768
    assert ai_http.effective_max_tokens({"model": "o3-mini"}, 8192, False) >= 32768
    assert ai_http.effective_max_tokens({"model": "deepseek-reasoner"}, 8192, False) >= 32768
    assert ai_http.effective_max_tokens({"model": "custom-model"}, 8192, True) >= 16384
    assert ai_http.effective_max_tokens({"model": "deepseek-chat"}, 8192, False) == 8192
    gem_relay_body = ai_http._build_body(
        {"protocol": "openai", "provider": "custom", "family": "other", "model": "gemini-4-neon-xhigh", "base_url": "https://relay.example/v1"},
        "sys", [{"role": "user", "content": "hi"}], 32768, 0.8, True, False, True,
    )
    assert "thinking" not in gem_relay_body, gem_relay_body

    # finishReason="TOOL_CALLS" 放行；截断 vs 拦截精确区分
    ai_http._check_finish_reason("gemini", "TOOL_CALLS")
    for proto, reason, expect_trunc, expect_sub in (
        ("openai", "length", True, "截断"),
        ("openai", "content_filter", False, "拦截"),
        ("anthropic", "max_tokens", True, "截断"),
        ("anthropic", "refusal", False, "拦截"),
        ("gemini", "MAX_TOKENS", True, "截断"),
        ("gemini", "SAFETY", False, "拦截"),
    ):
        try:
            ai_http._check_finish_reason(proto, reason)
            raise AssertionError((proto, reason))
        except ai_assist.AIError as exc:
            assert exc.kind == "format" and exc.truncated is expect_trunc and expect_sub in exc.message and reason in exc.message, (exc.truncated, exc.message)

    # tool_chat 与 _chat_once 遇到截断自动翻倍 max_tokens 重试成功；内容拦截直接抛出
    p_trunc = {"protocol": "openai", "provider": "custom", "family": "other",
               "base_url": "https://trunc.example/v1", "model": "gemini-4-neon-xhigh", "api_key": "k"}
    ai_http.MAX_TOKENS_REJECT.discard(ai_http.endpoint(p_trunc))
    seen_tokens = []

    def fake_send_trunc(prof, body, timeout, opener, *_a):
        seen_tokens.append(body.get("max_tokens"))
        if len(seen_tokens) == 1:
            return {"choices": [{"message": {"role": "assistant", "content": ""}, "finish_reason": "length"}]}
        if "tools" in body:
            return {"choices": [{"message": {"role": "assistant", "content": "", "tool_calls": [
                {"id": "c1", "type": "function", "function": {"name": "oit_reply", "arguments": '{"text":"恢复成功"}'}}
            ]}, "finish_reason": "tool_calls"}]}
        return {"choices": [{"message": {"role": "assistant", "content": "普通恢复"}, "finish_reason": "stop"}]}

    with patch.object(ai_http, "_send", side_effect=fake_send_trunc):
        res_tool = tools.tool_chat(p_trunc, "sys", [{"role": "user", "content": "hi"}], 30, None, 8192, 0.8, False, None, True, False)
        assert tools.text_of(res_tool) == "恢复成功"
        assert seen_tokens == [32768, 65536], seen_tokens
        seen_tokens.clear()
        res_plain = ai_http._chat_once(p_trunc, "sys", [{"role": "user", "content": "hi"}], 30, None, 8192, 0.8, False, None, False, True)
        assert res_plain == "普通恢复"
        assert seen_tokens == [32768, 65536], seen_tokens

    with patch.object(ai_http, "_send", return_value={"choices": [{"message": {"role": "assistant", "content": ""}, "finish_reason": "content_filter"}]}):
        try:
            tools.tool_chat(p_trunc, "sys", [{"role": "user", "content": "hi"}], 30, None, 8192, 0.8, False, None, False, False)
            raise AssertionError("content_filter 不应重试")
        except ai_assist.AIError as exc:
            assert exc.kind == "format" and not exc.truncated and "content_filter" in exc.message

    # 提升后的 max_tokens 遇 400 能回落到原值并记住 MAX_TOKENS_REJECT
    p_cap = {"protocol": "openai", "provider": "custom", "family": "other",
             "base_url": "https://cap400.example/v1", "model": "gemini-4-neon-xhigh", "api_key": "k"}
    ep_cap = ai_http.policy.scope(p_cap, ai_http.endpoint(p_cap))
    ai_http.MAX_TOKENS_REJECT.discard(ep_cap)
    cap_tokens = []

    def fake_send_cap(prof, body, timeout, opener, *_a):
        cap_tokens.append(body.get("max_tokens"))
        if body.get("max_tokens", 0) > 8192:
            raise ai_assist.AIError("http", "服务商返回 400: max_tokens too large")
        return {"choices": [{"message": {"role": "assistant", "content": "", "tool_calls": [
            {"id": "c1", "type": "function", "function": {"name": "oit_reply", "arguments": '{"text":"回落成功"}'}}
        ]}, "finish_reason": "tool_calls"}]}

    with patch.object(ai_http, "_send", side_effect=fake_send_cap):
        res_cap = tools.tool_chat(p_cap, "sys", [{"role": "user", "content": "hi"}], 30, None, 8192, 0.8, False, None, False, False)
        assert tools.text_of(res_cap) == "回落成功"
        assert cap_tokens == [32768, 8192] and ep_cap in ai_http.MAX_TOKENS_REJECT
    ai_http.MAX_TOKENS_REJECT.discard(ep_cap)

    print("comm tools check OK")
