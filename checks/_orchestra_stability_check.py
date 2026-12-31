"""Orchestra 稳定性加固离线检查：无黑窗、工具自纠、排队等待、批量只读、自动压缩、间歇重置与 AI 建房。"""
import json
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import tempstore
from ai_assist import ai_cli
from orchestra.__main__ import Desk, _hide_owned_console
from orchestra.hub import Hub
from orchestra import areas, board, native, planner, protocol, runtime


def tool(_name, **args):
    return dict(tool=_name, args=args)


def setup_hub(root):
    hub = Hub(Desk(root / "Orchestra"))
    g = hub.request(dict(op="board"))["board"]
    g.update(
        rounds=24,
        edges=[["main", "pm"], ["pm", "dev"], ["main", "b"]],
        relations=[
            dict(source="pm", target="dev", actions=["send", "delegate"]),
        ],
    )
    main_r = g["rooms"][0]
    g["rooms"] = [
        main_r,
        dict(id="pm", name="主管", x=0, y=100, profile="mock", agent=False, memory="", color="jade",
             delegate=True, retries=0, auto_compact=True, cooldown_reset=True, cooldown_minutes=1, cooldown_cycles=1),
        dict(id="dev", name="开发", x=-180, y=260, profile="mock", agent=False, memory="", color="blue",
             retries=2, auto_compact=True, cooldown_reset=True, cooldown_minutes=1, cooldown_cycles=1),
        dict(id="b", name="主管二", x=240, y=100, profile="mock", agent=False, memory="", color="violet",
             delegate=True, retries=0, auto_compact=True, cooldown_reset=False),
    ]
    g["edges"].append(["b", "dev"])
    g["relations"].append(dict(source="b", target="dev", actions=["send", "delegate"]))
    g["profiles"].append(dict(id="mock", provider="codex", name="模拟", model="", instruction=""))
    g = hub.request(dict(op="save_board", board=g))
    return hub, g


def wait_task(hub, ident, status, timeout=8):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        j = next(r for r in hub.request(dict(op="jobs")) if r["id"] == ident)
        if j["done"]:
            assert j["status"] == status, j
            return j
        time.sleep(0.02)
    raise AssertionError("等待任务超时：" + status)


def check_no_console_and_protocol():
    assert callable(_hide_owned_console)
    assert "CreateNoWindow=$true" in ai_cli._PS_CLI_BRIDGE
    # 多工具调用不再丢弃 calls[1:]
    oa = {"choices": [{"message": {"tool_calls": [
        {"function": {"name": "list_artifacts", "arguments": "{}"}},
        {"function": {"name": "list_connections", "arguments": "{}"}},
    ]}}]}
    assert len(native.native_call(oa, "openai")["tools"]) == 2
    an = {"content": [
        {"type": "tool_use", "name": "list_artifacts", "input": {}},
        {"type": "tool_use", "name": "list_connections", "input": {}},
    ]}
    assert len(native.native_call(an, "anthropic")["tools"]) == 2
    gm = {"candidates": [{"content": {"parts": [
        {"functionCall": {"name": "list_artifacts", "args": {}}},
        {"functionCall": {"name": "list_connections", "args": {}}},
    ]}}]}
    assert len(native.native_call(gm, "gemini")["tools"]) == 2
    # 损坏工具 JSON 被显式识别为 malformed_tool 而非吞成 result
    bad = protocol.parse('{"tool":"read_artifact","args":{"id":"abc"', "silent", "查一下")
    assert "malformed_tool" in bad
    # 零宽前导字符不得绕过工具调用或损坏工具 JSON 解析，未转义换行/引号 result 外壳应自动拆开
    zw_tool = protocol.parse('\u200b{"tools":[{"tool":"read_file","args":{"path":"a.py"}}]}', "silent", "审计")
    assert zw_tool == {"tools": [{"tool": "read_file", "args": {"path": "a.py"}}]}, zw_tool
    zw_bad = protocol.parse('\u200b{"tools":[', "silent", "审计")
    assert "malformed_tool" in zw_bad, zw_bad
    wrapped = protocol.parse('{"result":"第一行\n第二行含 \\"引号\\" 结束"}', "silent", "汇报")
    assert wrapped == {"result": '第一行\n第二行含 "引号" 结束'}, wrapped
    # 错误分类脱敏
    k1, m1 = runtime._classify_error(RuntimeError("HTTP 429 rate limit https://secret.example/k=SK123"), "api")
    assert k1 == "rate_limit" and "SK123" not in m1 and "secret.example" not in m1
    k2, m2 = runtime._classify_error(RuntimeError("HTTP 401 unauthorized key=SK999"), "api")
    assert k2 == "auth" and "SK999" not in m2
    k3, _ = runtime._classify_error(RuntimeError("maximum context length exceeded"), "api")
    assert k3 == "context_limit"
    # 零费用步骤折叠
    big_steps = [json.dumps(["read_file", {"path": f"f{i}.py"}, "x" * 10000]) for i in range(10)]
    compacted, changed = runtime._compact_steps(big_steps, threshold=20000, keep=3)
    assert changed and len(compacted) == 11 and "已折叠" in compacted[1]
    batch = json.dumps(['batch_readonly', {}, json.dumps([tool('read_file', path='a.py')])])
    history = [batch]*80 + ['已写入 b.py'] + big_steps
    original = list(history)
    brief = runtime._api_steps(history)
    assert len(brief)<=48000 and brief.endswith(big_steps[-1]) and history==original
    assert '已写入 b.py' in brief and brief.count('a.py')==1 and 'a.py ×80' in brief and '优先验证' in brief
    assert runtime._api_steps(['短记录'])=='短记录'
    assert not runtime._compact_steps(compacted, threshold=20000, keep=3)[1]
    print("Stability: no-console, multi-tool, malformed JSON, redaction, compaction OK")


def check_runtime_mechanisms(root):
    hub, g = setup_hub(root)
    try:
        # 1. 损坏工具 JSON + 缺参数/查无成果 轻度自纠，硬越权清 pending 防死循环
        seq = [
            '{"tool":"read_artifact","args":{"id":"broken',
            json.dumps(tool("read_artifact", id="not-exist")),
            json.dumps(dict(result="自纠成功")),
        ]
        with patch("orchestra.runtime.turn", side_effect=lambda *a, **kw: (seq.pop(0), "s", "mock")):
            tid = hub.request(dict(op="queue", source="main", target="pm", message="自纠测试", revision=g["revision"]))["id"]
            j = wait_task(hub, tid, "已完成")
            assert j["result"] == "自纠成功" and j["calls"] == 3
        with patch("orchestra.runtime.turn", return_value=(json.dumps(tool("nonexistent_tool")), "s", "mock")):
            bid = hub.request(dict(op="queue", source="main", target="pm", message="越权工具", revision=g["revision"]))["id"]
            jb = wait_task(hub, bid, "失败")
            assert "pending" not in hub.main.tasks.load(bid)["nodes"][0]
        print("Stability: self-correction & no pending retry loop OK")

        # 2. 纯只读工具单轮批量执行（2 个只读工具仅耗 2 次调用而非 3 次）
        batch_seq = [
            json.dumps({"tools": [tool("list_artifacts"), tool("list_connections")]}),
            json.dumps(dict(result="批读完成")),
        ]
        with patch("orchestra.runtime.turn", side_effect=lambda *a, **kw: (batch_seq.pop(0), "s", "mock")):
            btid = hub.request(dict(op="queue", source="main", target="pm", message="批读", revision=g["revision"]))["id"]
            bj = wait_task(hub, btid, "已完成")
            assert bj["result"] == "批读完成" and bj["calls"] == 2
        print("Stability: readonly batch execution OK")

        # 3. 下游会话可取消排队等待（两个任务同时委派给 dev 不再直接失败）
        dev_entered = threading.Event()
        dev_release = threading.Event()
        first_flag = {"used": False}
        lock = threading.Lock()

        def queue_mock(chat, msg, folder, ctx):
            name = chat["room_name"]
            if name in ("主管", "主管二"):
                if "开发完成" in msg:
                    return json.dumps(dict(result="汇总：" + name)), "s", "mock"
                return json.dumps(tool("request_task", target="开发", message="干活-" + name)), "s", "mock"
            with lock:
                is_first = not first_flag["used"]
                if is_first:
                    first_flag["used"] = True
            if is_first:
                dev_entered.set()
                dev_release.wait(2)
            return json.dumps(dict(result="开发完成")), "s", "mock"

        with patch("orchestra.runtime.turn", side_effect=queue_mock):
            t1 = hub.request(dict(op="queue", source="main", target="pm", message="任务一", revision=g["revision"]))["id"]
            assert dev_entered.wait(3)
            t2 = hub.request(dict(op="queue", source="main", target="b", message="任务二", revision=g["revision"]))["id"]
            time.sleep(0.25)
            dev_release.set()
            wait_task(hub, t1, "已完成")
            wait_task(hub, t2, "已完成")
        print("Stability: downstream session queue wait OK")

        # 4. 上下文超长自动压缩重建续跑
        ctx_seq = [RuntimeError("maximum context length exceeded"), json.dumps(dict(result="压缩后成功"))]
        def ctx_mock(chat, msg, folder, ctx):
            item = ctx_seq.pop(0)
            if isinstance(item, Exception):
                raise item
            return item, "s2", "mock"

        with patch("orchestra.runtime.turn", side_effect=ctx_mock):
            ctid = hub.request(dict(op="queue", source="main", target="pm", message="超长测试", revision=g["revision"]))["id"]
            cj = wait_task(hub, ctid, "已完成")
            assert cj["result"] == "压缩后成功"
            assert any(e["kind"] == "auto_compacted" for e in hub.request(dict(op="timeline", task=ctid)))
        print("Stability: context limit auto-compaction rebuild OK")

        # 5. 间歇重置（Cooldown Retry）持久化 + 重启保留 + 到期自动唤醒
        fail_cnt = {"n": 0}
        def cooldown_mock(chat, msg, folder, ctx):
            if chat["room_name"] == "主管":
                if "冷却恢复成功" in msg:
                    return json.dumps(dict(result="全链路恢复")), "s", "mock"
                return json.dumps(tool("request_task", target="开发", message="不稳定任务")), "s", "mock"
            fail_cnt["n"] += 1
            if fail_cnt["n"] <= 3:
                raise RuntimeError("HTTP 503 service unavailable")
            return json.dumps(dict(result="冷却恢复成功")), "s", "mock"

        with patch("orchestra.runtime.turn", side_effect=cooldown_mock):
            cdid = hub.request(dict(op="queue", source="main", target="pm", message="冷却测试", revision=g["revision"]))["id"]
            jcd = wait_task(hub, cdid, "冷却重试中")
            assert jcd["resume_at"] > time.time() and fail_cnt["n"] == 3
        # 重启 Hub 验证状态未丢
        hub.close()
        hub = Hub(Desk(root / "Orchestra"))
        assert next(r for r in hub.request(dict(op="jobs")) if r["id"] == cdid)["status"] == "冷却重试中"
        # 将 resume_at 调至已到期并触发 tick 自动续跑（且验证 seconds 自动补回画布时长）
        raw_cd = hub.main.tasks.load(cdid)
        raw_cd["resume_at"] = time.time() - 1
        raw_cd["seconds"] = 1
        hub.main.tasks.save(raw_cd)
        with patch("orchestra.runtime.turn", side_effect=cooldown_mock):
            hub.tick()
            jcd_done = wait_task(hub, cdid, "已完成")
            assert jcd_done["result"] == "全链路恢复"
            assert any(e["kind"] == "cooldown_resumed" for e in hub.request(dict(op="timeline", task=cdid)))
        assert hub.main.tasks.load(cdid)["seconds"] > 500
        # 全局暂停不扣任务时长（deadline 顺延）
        pause_tree = dict(hub.main.tasks.load(cdid))
        pause_tree.update(id="pause-test", rev=0, finished=False, status="排队中")
        from orchestra.runtime import Job
        job_p = Job(hub.main, {}, hub.request(dict(op="board"))["board"], tree=pause_tree)
        job_p.started = time.monotonic()
        job_p.deadline = job_p.started + 1.0
        hub.main.paused = True
        def _unpause():
            time.sleep(0.35)
            hub.main.paused = False
        threading.Thread(target=_unpause, daemon=True).start()
        before_dl = job_p.deadline
        job_p.check()
        assert job_p.deadline >= before_dl + 0.3
        # 模拟等待会话 0.1 秒后暂停 70 秒，恢复时已经空闲。不能占槽、超时或把暂停计入排队。
        key = 'pause-queue-test'
        node = job_p.t['nodes'][0]
        job_p.t['diagnostics'] = {}
        node['wait_seconds'] = {}
        job_p.deadline = 110
        desk = hub.main
        desk.busy.add(key)
        def pause(*args, **kwargs):
            clock.return_value = 100.1
            desk.paused = True
            desk.busy.remove(key)
        def resume(_):
            assert key not in desk.busy
            clock.return_value = 170.1
            desk.paused = False
        with (patch.object(runtime, 'time') as timer, patch.object(job_p, 'log', side_effect=pause),
              patch.object(job_p.cancel, 'wait', side_effect=resume)):
            clock = timer.monotonic
            clock.return_value = 100
            job_p._acquire_session(desk, key, '测试', node)
            assert key in desk.busy and job_p.deadline == 180
            desk.busy.remove(key)
            assert job_p.t['diagnostics']['queue_ms'] == 100 and round(node['wait_seconds']['queue'], 3) == .1
            # 无论墙钟如何调整，取消时也结算暂停前的等待。
            with patch.object(job_p.cancel, 'wait', side_effect=lambda _:job_p.cancel.set()):
                clock.return_value = 100
                desk.busy.add(key)
                try:
                    job_p._acquire_session(desk, key, '测试', node)
                    raise AssertionError('应取消等待')
                except ValueError as exc:
                    assert '取消' in str(exc) and job_p.t['diagnostics']['queue_ms'] == 200
                finally:
                    desk.paused = False
        print("Stability: cooldown retry persist, restart, auto-resume, refill & pause-safe deadline OK")

        # 6. AI 自主建房：无需审批，继承主管策略、零文件权限落盘，热重绑定后立即委派。
        g = hub.request(dict(op="board"))["board"]
        before_access = areas.access(g)
        ai_seq = [
            tool("create_room", name="调研助手", memory="负责检索资料", profile="mock",
                 context="task", policy="silent", retries=4, cooldown_reset=True,
                 timeout=321, cooldown_minutes=3, auto_compact=True, compact_percent=55, actions=["send", "delegate"]),
            tool("request_task", target="调研助手", message="查资料"),
            dict(result="调研完毕"),
            dict(result="主管交付完成"),
        ]
        actors = []
        def ai_room_mock(chat, msg, folder, ctx):
            actors.append(chat["room_name"])
            item = ai_seq.pop(0)
            return json.dumps(item, ensure_ascii=False), "s", "mock"

        with patch("orchestra.runtime.turn", side_effect=ai_room_mock):
            arid = hub.request(dict(op="queue", source="main", target="pm", message="自主建房", revision=g["revision"]))["id"]
            ja_done = wait_task(hub, arid, "已完成")
            assert ja_done["result"] == "主管交付完成" and not ja_done["approval"]
            assert actors == ["主管", "主管", "调研助手", "主管"], actors
        g_after = hub.request(dict(op="board"))["board"]
        assert areas.access(g_after) == before_access
        nr = next(r for r in g_after["rooms"] if r["name"] == "调研助手")
        assert nr["visible"] and nr["parent_id"] == "pm" and nr["delegate"] and nr["cooldown_cycles"] == 1
        assert nr["timeout"] == 321 and nr["compact_percent"] == 55 and nr["auto_compact"] and nr["cooldown_reset"]
        assert nr["retries"] == 4 and nr["context"] == "task" and nr["cooldown_minutes"] == 3 and nr["deny_files"]
        assert any(e["kind"] == "ai_room_created" for e in hub.request(dict(op="timeline", task=arid)))
        # 验证 metrics 返回 avg_ms 且 active_rooms 字段存在
        rep = hub.request(dict(op="metrics"))
        assert "avg_ms" in rep["profiles"][0] and "avg_ms" in rep["rooms"][0]
        assert "active_rooms" in ja_done
        print("Stability: autonomous create_room, inheritance, hot-rebind, delegate, metrics avg_ms OK")

        # 7. P4 planner 校验新房间配置字段 + 去调用次数上限与分钟级总时长
        p = planner.compile_plan(planner.demo_plan(
            planner._normalize_req(dict(goal="测试", max_rooms=2, strategy="quality")), []
        ), dict(goal="测试", max_rooms=2, strategy="quality"), [])
        r1 = p["graph"]["rooms"][1]
        assert not board.SYSTEM_KEYS.intersection(r1)
        effective = board.effective_rooms(p["graph"], hub.main)[r1["id"]]
        assert effective["retries"] == 0 and effective["cooldown_reset"] and effective["auto_compact"]
        g_wide = hub.request(dict(op="board"))["board"]
        g_wide["seconds"] = 7200
        g_wide = hub.request(dict(op="save_board", board=g_wide))
        # 默认新建任务 limit == 0，超过 8 次调用不会被拦截
        cnt = {"n": 0}
        def many_calls(*a, **kw):
            cnt["n"] += 1
            if cnt["n"] <= 9:
                # 交替检查不同对象，避免把不限轮次测试变成 P19 空转熔断测试。
                return json.dumps(tool("list_connections" if cnt["n"] % 2 else "list_artifacts")), "s", "mock"
            return json.dumps(dict(result="十轮完成")), "s", "mock"
        with patch("orchestra.runtime.turn", side_effect=many_calls):
            mid = hub.request(dict(op="queue", source="main", target="pm", message="十轮测试", revision=g_wide["revision"]))["id"]
            mj = wait_task(hub, mid, "已完成")
            assert mj["limit"] == 0 and mj["calls"] == 10 and mj["result"] == "十轮完成"
        print("Stability: unlimited calls, minute duration, planner defaults OK")
    finally:
        hub.close()


def check_dialog_links_and_archive(root):
    from orchestra.runtime import Job
    desk = Desk(root)
    hub = Hub(desk)
    try:
        g = board.initial()
        g["profiles"].append(dict(id="mock", provider="codex", name="模拟", model="", instruction=""))
        g["rooms"][1].update(name="主管", profile="mock", delegate=False)
        g["rooms"][2].update(name="员工甲", profile="mock")
        g["rooms"].append(dict(id="three", name="员工乙", x=300, y=180, profile="mock", agent=False, memory="", color="blue"))
        g["edges"] = [["main", "one"], ["one", "two"], ["one", "three"]]
        g = hub.request(dict(op="save_board", board=g))

        # 1. 非主房间不得通过 op="queue" 代发任务
        try:
            hub.request(dict(op="queue", source="one", target="two", message="代发", revision=g["revision"]))
            raise AssertionError("应拒绝非主房间代发任务")
        except ValueError:
            pass

        # 2. 未勾选 delegate 时，_refresh_links 仍应暴露已授权 send/notice 的连接与 send_message/dispatch_parallel
        job = Job(desk, dict(source="main", target="one", message="检查连接", revision=g["revision"]), g)
        connected, grants, tools = job._refresh_links("one", job.t["nodes"][0], g["rooms"][1])
        assert set(connected.keys()) == {"员工甲", "员工乙"}, connected
        assert "send" in grants["员工甲"] and "notice" in grants["员工甲"], grants
        assert "send_message" in tools and "dispatch_parallel" in tools and "request_task" not in tools, tools
        info = job._connection_info("one", grants, tools)
        assert {p["name"] for p in info["connections"]} == set(grants) and not info["available_profiles"]
        hint = protocol.prompt(dict(policy="silent", tools=tools, info=info, notes=""))
        assert "notify_user" in hint and "ask_user" in hint

        # 3. 省略 action 的 dispatch_parallel 自动走已授权的 send，显式传未授权 action="delegate" 仍拦截
        def fake_links(chat, msg, folder, ctx):
            if chat["room_name"] == "主管":
                if "收到甲" in msg or "收到乙" in msg:
                    return json.dumps(dict(result="汇总完成")), "s", "mock"
                if "越权并行" in msg:
                    return json.dumps(tool("dispatch_parallel", items=[
                        dict(target="员工甲", message="越权1", action="delegate"),
                        dict(target="员工乙", message="越权2", action="delegate"),
                    ])), "s", "mock"
                return json.dumps(tool("dispatch_parallel", items=[
                    dict(target="员工甲", message="发数字A"),
                    dict(target="员工乙", message="发数字B"),
                ])), "s", "mock"
            return json.dumps(dict(result="收到甲" if chat["room_name"] == "员工甲" else "收到乙")), "s", "mock"

        with patch("orchestra.runtime.turn", side_effect=fake_links):
            tid = hub.request(dict(op="queue", source="main", target="one", message="并发通知", revision=g["revision"]))["id"]
            wait_task(hub, tid, "已完成")
            # 验证双向只读视图：主管视角含 main->主管 与 主管->员工甲，带 source/target
            dlg_pm = hub.request(dict(op="room_dialog", room="one", peers=["main", "two"]))["rows"]
            assert any(r["source"] == "main" and r["target"] == "one" for r in dlg_pm), dlg_pm
            assert any(r["source"] == "one" and r["target"] == "two" for r in dlg_pm), dlg_pm
            dlg_emp = hub.request(dict(op="room_dialog", room="two", peers=["one"]))["rows"]
            assert any(r["source"] == "one" and r["target"] == "two" for r in dlg_emp), dlg_emp
            # 显式传未授权 delegate 仍被拦截
            bad_tid = hub.request(dict(op="queue", source="main", target="one", message="越权并行", revision=g["revision"]))["id"]
            bad_j = wait_task(hub, bad_tid, "失败")
            assert "未授权" in bad_j["error"], bad_j

        # 4. 历史列表与运行记录容错：忽略非 24 位 hex json 与损坏 json
        (desk.folder / "misc.json").write_text("{bad", "utf-8")
        (desk.folder / ("a" * 24 + ".json")).write_text("not-json", "utf-8")
        lst = hub.request(dict(op="list"))
        assert lst["rows"] and all(len(r["id"]) == 24 for r in lst["rows"]), lst
        act = hub.request(dict(op="activity", target="one"))
        assert isinstance(act, list) and act, act

        # 5. 空会话通道调用 op="context" 不抛 FileNotFoundError（新建无历史的直连通道）
        empty_g = json.loads(json.dumps(g))
        empty_g["rooms"].append(dict(id="four", name="空闲室", x=450, y=180, profile="mock", agent=False, memory="", color="slate"))
        empty_g["edges"].append(["main", "four"])
        g = hub.request(dict(op="save_board", board=empty_g))
        empty_res = hub.request(dict(op="context", source="main", target="four", revision=g["revision"], summary=""))
        assert empty_res == {}
        seed_res = hub.request(dict(op="context", source="main", target="four", revision=g["revision"], summary="预置摘要"))
        assert seed_res == {}

        # 6. 并行子任务仅在员工与 main 直连且有通知权限时才可投递
        job.graph = g
        def can_notify():
            return "notify_user" in job._refresh_links("two", job.t["nodes"][0], g["rooms"][2])[2]
        assert not can_notify()
        g["edges"].append(["main", "two"])
        g.setdefault("relations", []).append(dict(source="two", target="main", actions=["send"]))
        assert not can_notify()
        g["relations"][-1]["actions"].append("notice")
        assert can_notify()
        g = hub.request(dict(op="save_board", board=g))
        def fake_notify(chat, msg, folder, ctx):
            if chat["room_name"] == "主管":
                if "甲完毕" in msg or "乙完毕" in msg:
                    return json.dumps(dict(result="全员完成")), "s", "mock"
                return json.dumps(tool("dispatch_parallel", items=[
                    dict(target="员工甲", message="报数通知A"),
                    dict(target="员工乙", message="报数通知B"),
                ])), "s", "mock"
            if chat["room_name"] == "员工甲" and "已通知用户" not in msg:
                return json.dumps(tool("notify_user", message="来自员工甲的直达消息")), "s", "mock"
            return json.dumps(dict(result="甲完毕" if chat["room_name"] == "员工甲" else "乙完毕")), "s", "mock"

        with patch("orchestra.runtime.turn", side_effect=fake_notify):
            ntid = hub.request(dict(op="queue", source="main", target="one", message="测试通知归属", revision=g["revision"]))["id"]
            wait_task(hub, ntid, "已完成")
        mails = [m for m in hub.request(dict(op="inbox")) if m["message"] == "来自员工甲的直达消息"]
        assert len(mails) == 1 and mails[0]["room"] == "two", mails

        # 7. 删除已拼接画布时若对端画布有运行中任务须被拦截
        cid_b = hub.request(dict(op="new_canvas", name="副画布校验", graph=board.initial()))["id"]
        hub.request(dict(op="link_canvas", canvas="default", peer=cid_b))
        import threading
        gate = threading.Event()
        def hold_turn(*a, **kw):
            gate.wait(5)
            return json.dumps(dict(result="结束")), "s", "mock"
        gd = hub.request(dict(op="board", canvas="default"))["board"]
        try:
            with patch("orchestra.runtime.turn", side_effect=hold_turn):
                htid = hub.request(dict(op="queue", canvas="default", source="main", target="one", message="占用", revision=gd["revision"]))["id"]
                time.sleep(0.15)
                try:
                    hub.request(dict(op="delete_canvas", canvas=cid_b))
                    raise AssertionError("对端画布运行中应禁止删除已拼接画布")
                except ValueError as exc:
                    assert "运行中" in str(exc), exc
                gate.set()
                wait_task(hub, htid, "已完成")
        finally:
            gate.set()
        hub.request(dict(op="delete_canvas", canvas=cid_b))

        # 8. 前端契约静态校验
        css = (ROOT / "orchestra" / "board.css").read_text("utf-8")
        bjs = (ROOT / "orchestra" / "board.js").read_text("utf-8")
        sjs = (ROOT / "orchestra" / "studio.js").read_text("utf-8")
        assert "#threads button" not in css, "board.css 仍包含覆盖删除按钮的 #threads button"
        assert ".peer{" in css and ".roTag{" in css and "#threads .archiveDel{" in css
        # 搜索框常驻，重绘仅清空条目容器，并按当前搜索值重新过滤。
        assert "$('archiveSearch').oninput=filterArchive" in bjs and "$('archiveSearch').value.trim()" in bjs
        render = bjs.split("function renderArchiveList()", 1)[1].split("function selectArchive(", 1)[0]
        assert "list=$('archiveItems')" in render and "list.replaceChildren()" in render and "filterArchive()" in render
        assert "opts.viewer" in bjs or "const viewer=opts.viewer" in bjs
        assert "const readonly=id!=='main'" in sjs and "room_dialog" in sjs
        assert "polledOnce" in sjs and "pendingMsgs" in sjs
        assert "?.provider!=='demo'" in sjs and "!r.portal" in sjs and "w.readonly" in sjs
        print("Stability: links, readonly room_dialog, archive resilience, inbox & bubbles OK")
    finally:
        hub.close()


def check_js_syntax():
    import re
    for name in ("board.js", "areas.js", "studio.js"):
        src = (ROOT / "orchestra" / name).read_text("utf-8")
        hits = re.findall(r"(?<![.\w])(?:confirm|prompt|alert)\s*\(", src)
        assert not hits, f"{name} 仍含浏览器原生弹窗：{hits}"
    js = shutil.which("node") or shutil.which("bun")
    if not js:
        print("未安装 Node 或 Bun，跳过前端检查")
        return
    for name in ("board.js", "areas.js", "studio.js"):
        subprocess.run([js, "--check", str(ROOT / "orchestra" / name)], check=True, cwd=ROOT, timeout=20)
    print("Stability: zero native confirm/prompt/alert & JS syntax OK")


if __name__ == "__main__":
    root = Path(tempstore.mkdtemp("misc", prefix="orchestra-stability-"))
    try:
        check_no_console_and_protocol()
        check_runtime_mechanisms(root / "run")
        check_dialog_links_and_archive(root / "ui_fix")
        check_js_syntax()
        print("Orchestra stability OK")
    finally:
        shutil.rmtree(root, ignore_errors=True)
