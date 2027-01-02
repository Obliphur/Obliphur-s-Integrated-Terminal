"""Orchestra P5 离线检查：Artifact 版本审核与差异、真并行 Fan-out/Join、重启不重算、监督改派与时间线。"""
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
from orchestra.__main__ import Desk
from orchestra.hub import Hub
from orchestra import artifacts, board, native, workspace


def tool(_name, **args):
    return dict(tool=_name, args=args)


def rejected(fn, *args, **kw):
    try:
        fn(*args, **kw)
    except ValueError:
        return
    raise AssertionError("应拒绝无效或越权操作")


def setup_hub(root):
    hub = Hub(Desk(root / "Orchestra"))
    g = hub.request(dict(op="board"))["board"]
    g.update(
        rounds=24,
        edges=[["main", "pm"], ["pm", "dev"], ["pm", "design"], ["pm", "rev"], ["pm", "spare"]],
        relations=[
            dict(source="pm", target="dev", actions=["send", "delegate", "supervise"]),
            dict(source="pm", target="design", actions=["send", "delegate"]),
            dict(source="pm", target="rev", actions=["send", "review"]),
            dict(source="pm", target="spare", actions=["send", "delegate"]),
        ],
    )
    main_r = g["rooms"][0]
    g["rooms"] = [
        main_r,
        dict(id="pm", name="主管", x=0, y=100, profile="mock", agent=False, memory="", color="jade", delegate=True, persona="Charlotte"),
        dict(id="dev", name="开发", x=-240, y=260, profile="mock", agent=False, memory="", color="blue"),
        dict(id="design", name="设计", x=0, y=260, profile="mock", agent=False, memory="", color="violet", persona="Gemina"),
        dict(id="rev", name="审查", x=240, y=260, profile="mock", agent=False, memory="", color="gold"),
        dict(id="spare", name="替补", x=-240, y=420, profile="mock", agent=False, memory="", color="rose"),
    ]
    g["profiles"].append(dict(id="mock", provider="codex", name="模拟", model="", instruction=""))
    g = hub.request(dict(op="save_board", board=g))
    return hub, g


def wait_task(hub, ident, status):
    end = time.monotonic() + 8
    while time.monotonic() < end:
        j = next(r for r in hub.request(dict(op="jobs")) if r["id"] == ident)
        if j["done"]:
            assert j["status"] == status, j
            return j
        time.sleep(0.02)
    raise AssertionError("等待任务超时：" + status)


def check_persona_and_schemas():
    g = board.initial()
    g["rooms"][1]["persona"] = "Gemina"
    board.validate(g)
    g["rooms"][1]["persona"] = "bad/name!"
    rejected(board.validate, g)

    # 校验三协议对新增 P5 工具与可选参数的声明生成
    tools = workspace.tools(dict(agent=False, delegate=True, bridge=False), {"审查": ["review"]}, action="review")
    for k in ("create_artifact", "list_artifacts", "read_artifact", "review_artifact", "dispatch_parallel"):
        assert k in tools, k
    for proto in ("openai", "anthropic", "gemini"):
        decls = native.declarations(tools, proto)
        assert decls
    schemas = {s["name"]: s["inputSchema"] for s in native.schemas(tools)}
    assert "kind" in schemas["create_artifact"]["properties"] and "kind" not in schemas["create_artifact"]["required"]
    assert "artifact_id" not in schemas["submit_final_result"]["required"]
    assert "notes" not in schemas["review_artifact"]["required"]
    # 非审查节点不得拥有 review_artifact
    non_rev = workspace.tools(dict(agent=False, delegate=False, bridge=False), {}, action="delegate")
    assert "review_artifact" not in non_rev


def check_artifacts_flow(root):
    hub, g = setup_hub(root)
    state = {"v1": "", "v2": ""}
    dev_plan = [
        tool("create_artifact", name="计算器", content="v1\nold line\n", kind="code"),
        dict(result="初版完成"),
    ]
    tid = None
    try:
        def dynamic_scripted(chat, msg, folder, ctx):
            name = chat["room_name"]
            if name == "主管":
                if "复审通过" in msg:
                    return json.dumps(tool("submit_final_result", message="完成交付", artifact_id=state["v2"])), "s", "mock"
                if "修订完成" in msg and not state["v2"]:
                    arts = artifacts.list_for_task(hub.main.tasks, tid)
                    state["v2"] = arts[1]["id"]
                    assert arts[1]["version"] == 2 and arts[1]["parent"] == state["v1"]
                    return json.dumps(tool("request_review", target="审查", message="复审 v2", artifact_id=state["v2"])), "s", "mock"
                if "驳回完毕" in msg and not state["v2"]:
                    dev_plan.extend([
                        tool("create_artifact", name="计算器", content="v1\nnew line\n", kind="code", parent=state["v1"]),
                        dict(result="修订完成"),
                    ])
                    return json.dumps(tool("request_task", wait=True, target="开发", message="修 v2")), "s", "mock"
                if "初版完成" in msg and not state["v1"]:
                    arts = artifacts.list_for_task(hub.main.tasks, tid)
                    state["v1"] = arts[0]["id"]
                    assert arts[0]["version"] == 1 and arts[0]["status"] == "草稿"
                    return json.dumps(tool("request_review", target="审查", message="审核 v1", artifact_id=state["v1"])), "s", "mock"
                return json.dumps(tool("request_task", wait=True, target="开发", message="做 v1")), "s", "mock"
            if name == "开发":
                return json.dumps(dev_plan.pop(0), ensure_ascii=False), "s", "mock"
            if name == "审查":
                if "审核 v1" in msg:
                    if "缺少除零" in msg:
                        return json.dumps(dict(result="驳回完毕")), "s", "mock"
                    return json.dumps(tool("review_artifact", id=state["v1"], verdict="reject", notes="缺少除零")), "s", "mock"
                if "复审 v2" in msg:
                    if "验收通过" in msg:
                        return json.dumps(dict(result="复审通过")), "s", "mock"
                    return json.dumps(tool("review_artifact", id=state["v2"], verdict="approve", notes="验收通过")), "s", "mock"
            raise AssertionError(f"{name}: {msg[:100]}")

        with patch("orchestra.runtime.turn", side_effect=dynamic_scripted):
            tid = hub.request(dict(op="queue", source="main", target="pm", message="开发计算器", revision=g["revision"]))["id"]
            wait_task(hub, tid, "已完成")

        detail = hub.request(dict(op="task_detail", id=tid))
        assert len(detail["artifacts"]) == 2
        a1, a2 = detail["artifacts"]
        assert a1["status"] == "已驳回" and a1["review_notes"] == "缺少除零" and a1["reviewer"] == "rev"
        assert a2["status"] == "已交付" and a2["version"] == 2 and a2["parent"] == a1["id"]
        diff_res = hub.request(dict(op="artifact_diff", task=tid, left=a1["id"], right=a2["id"]))
        assert "-old line" in diff_res["diff"] and "+new line" in diff_res["diff"]
        # 验证时间线按任务与按房间查询
        tl_task = hub.request(dict(op="timeline", task=tid))
        kinds = {e["kind"] for e in tl_task}
        assert {"artifact_created", "review_requested", "artifact_reviewed", "artifact_delivered", "completed"}.issubset(kinds), kinds
        tl_room = hub.request(dict(op="timeline", target="rev"))
        assert any(e["kind"] == "artifact_reviewed" for e in tl_room)
        # 跨任务隔离校验
        rejected(hub.request, dict(op="artifact_diff", task="other-task", left=a1["id"], right=a2["id"]))
        rejected(artifacts.get, hub.main.tasks, a1["id"], task_id="other-task")

        # 非审查节点调用 review_artifact 应被拒绝
        def bad_review(chat, msg, folder, ctx):
            if chat["room_name"] == "主管":
                return json.dumps(tool("review_artifact", id=a1["id"], verdict="approve")), "s", "mock"
            raise AssertionError(chat["room_name"])

        with patch("orchestra.runtime.turn", side_effect=bad_review):
            bad_id = hub.request(dict(op="queue", source="main", target="pm", message="越权审核", revision=g["revision"]))["id"]
            j = wait_task(hub, bad_id, "失败")
            assert "未授权工具" in j["error"], j
        print("P5: artifacts lifecycle, diff, cross-task isolation, timeline OK")
    finally:
        hub.close()


def check_parallel_and_recovery(root):
    hub, g = setup_hub(root)
    try:
        # 1. 真并行 Fan-out / Join（Barrier(2) 严格证明同时进入执行）
        barrier = threading.Barrier(2, timeout=5)
        pm_calls = []

        def parallel_mock(chat, msg, folder, ctx):
            name = chat["room_name"]
            if name == "主管":
                pm_calls.append(msg)
                if len(pm_calls) == 1:
                    return json.dumps(tool("dispatch_parallel", wait=True, items=[
                        dict(target="开发", message="写代码"),
                        dict(target="设计", message="画界面"),
                    ])), "s", "mock"
                assert "代码完成" in msg and "界面完成" in msg, msg
                return json.dumps(dict(result="已汇总双线成果")), "s", "mock"
            barrier.wait()
            return json.dumps(dict(result="代码完成" if name == "开发" else "界面完成")), "s", "mock"

        with patch("orchestra.runtime.turn", side_effect=parallel_mock):
            tid = hub.request(dict(op="queue", source="main", target="pm", message="并行启动", revision=g["revision"]))["id"]
            j = wait_task(hub, tid, "已完成")
            assert j["result"] == "已汇总双线成果"
        tl = hub.request(dict(op="timeline", task=tid))
        assert any(e["kind"] == "parallel_dispatch" for e in tl)
        assert any(e["kind"] == "parallel_joined" for e in tl)
        print("P5: true parallel fan-out/join (Barrier=2) OK")

        # 多条原生发送调用也必须全部执行，不能只交付第一条。
        from orchestra.native import native_call, schemas
        spec = next(schemas({"dispatch_parallel": "items"}))
        assert spec["inputSchema"]["properties"]["items"]["type"] == "array"
        results = {"开发": "47", "设计": "82"}
        delivered = []
        def multiple_sends(chat, msg, folder, ctx):
            name = chat["room_name"]
            if name != "主管":
                delivered.append(name)
                return json.dumps(dict(result=results[name])), "s", "mock"
            if not delivered:
                calls = [dict(function=dict(name="send_message", arguments=json.dumps(
                    dict(target=target, message="返回一个数字")))) for target in results]
                raw = native_call({"choices": [{"message": {"tool_calls": calls}}]}, "openai")
                return json.dumps(raw), "s", "mock"
            assert all(value in msg for value in results.values()), msg
            return json.dumps(dict(result="开发 47，设计 82")), "s", "mock"

        with patch("orchestra.runtime.turn", side_effect=multiple_sends):
            tid = hub.request(dict(op="queue", source="main", target="pm", message="两个员工分别报数", revision=g["revision"]))["id"]
            assert wait_task(hub, tid, "已完成")["result"] == "开发 47，设计 82"
            assert sorted(delivered) == sorted(results)
            detail = hub.request(dict(op="task_detail", id=tid))
            assert [n["action"] for n in detail["nodes"] if n["parent"]] == ["send", "send"]
        print("P5: multiple native sends joined without permission changes OK")

        # 2. 并行中途挂起 + 重启 Hub + 答复继续（已完成兄弟绝不重算）
        counts = {"开发": 0, "设计": 0}
        pm2 = []

        def suspend_mock(chat, msg, folder, ctx):
            name = chat["room_name"]
            if name == "主管":
                if '【主管审议】' in msg:
                    return json.dumps(dict(reply='user:需要用户选择配色')), '', 'mock'
                pm2.append(msg)
                if len(pm2) == 1:
                    return json.dumps(tool("dispatch_parallel", wait=True, items=[
                        dict(target="开发", message="需确认开发"),
                        dict(target="设计", message="独立设计"),
                    ])), "s", "mock"
                assert "设计完毕" in msg and "按深色开发完毕" in msg, msg
                return json.dumps(dict(result="恢复汇总完成")), "s", "mock"
            counts[name] += 1
            if name == "设计":
                return json.dumps(dict(result="设计完毕")), "s", "mock"
            if name == "开发":
                if "深色" not in msg:
                    return json.dumps(tool("ask_user", message="要浅色还是深色？")), "s", "mock"
                return json.dumps(dict(result="按深色开发完毕")), "s", "mock"
            raise AssertionError(name)

        with patch("orchestra.runtime.turn", side_effect=suspend_mock):
            tid2 = hub.request(dict(op="queue", source="main", target="pm", message="并行挂起测试", revision=g["revision"]))["id"]
            j2 = wait_task(hub, tid2, "待确认")
            assert j2["active"] == "dev" and counts["设计"] == 1
        # 重启 Hub
        hub.close()
        hub = Hub(Desk(root / "Orchestra"))
        with patch("orchestra.runtime.turn", side_effect=suspend_mock):
            hub.request(dict(op="respond", id=tid2, rev=j2["rev"], message="深色"))
            j2_done = wait_task(hub, tid2, "已完成")
            assert j2_done["result"] == "恢复汇总完成"
            assert counts["设计"] == 1, f"已完成兄弟被重算：{counts}"
        print("P5: parallel suspend, restart, resume without recompute OK")

        # 3. 并行失败 + 监督 reassign 替换批次节点
        pm3 = []

        def reassign_mock(chat, msg, folder, ctx):
            name = chat["room_name"]
            if name == "主管":
                pm3.append(msg)
                if "下级模型调用失败" in msg:
                    return json.dumps(dict(reply="reassign:替补")), "s", "mock"
                if len(pm3) == 1:
                    return json.dumps(tool("dispatch_parallel", wait=True, items=[
                        dict(target="开发", message="可能挂的活"),
                        dict(target="设计", message="稳定设计"),
                    ])), "s", "mock"
                assert "替补搞定" in msg and "设计搞定" in msg, msg
                return json.dumps(dict(result="改派汇总完成")), "s", "mock"
            if name == "开发":
                raise RuntimeError("连接中断")
            if name == "替补":
                return json.dumps(dict(result="替补搞定")), "s", "mock"
            if name == "设计":
                return json.dumps(dict(result="设计搞定")), "s", "mock"
            raise AssertionError(name)

        with patch("orchestra.runtime.turn", side_effect=reassign_mock):
            tid3 = hub.request(dict(op="queue", source="main", target="pm", message="并行改派测试", revision=g["revision"]))["id"]
            j3 = wait_task(hub, tid3, "已完成")
            assert j3["result"] == "改派汇总完成"
        print("P5: parallel failure supervised reassignment OK")

        pm3.clear()
        def dag_reassign(chat, msg, folder, ctx):
            if chat['room_name']=='主管' and not pm3:
                pm3.append(msg)
                return json.dumps(tool('dispatch_plan', wait=True, steps=[
                    dict(id='s1', target='开发', message='需要改派'),
                    dict(id='s2', target='设计', message='依赖改派', depends_on=['s1']),
                ])), 's', 'mock'
            if chat['room_name']=='设计':
                assert '替补搞定' in msg and 's1' in msg, msg
            return reassign_mock(chat,msg,folder,ctx)
        with patch('orchestra.runtime.turn', side_effect=dag_reassign):
            ident = hub.request(dict(op='queue',source='main',target='pm',message='改派后继续',revision=g['revision']))['id']
            assert wait_task(hub,ident,'已完成')['result']=='改派汇总完成'
        print('P5: DAG dependency survives reassignment OK')

        # 4. dispatch_parallel 越权动作与数量越界拦截
        def bad_batch_mock(chat, msg, folder, ctx):
            if "一项" in msg:
                return json.dumps(tool("dispatch_parallel", wait=True, items=[dict(target="开发", message="只有一个")])), "s", "mock"
            return json.dumps(tool("dispatch_parallel", wait=True, items=[
                dict(target="审查", message="越权委托", action="delegate"),
                dict(target="设计", message="合法"),
            ])), "s", "mock"

        with patch("orchestra.runtime.turn", side_effect=bad_batch_mock):
            j_one = wait_task(hub, hub.request(dict(op="queue", source="main", target="pm", message="一项", revision=g["revision"]))["id"], "失败")
            assert "2 至 6" in j_one["error"]
            j_deny = wait_task(hub, hub.request(dict(op="queue", source="main", target="pm", message="越权", revision=g["revision"]))["id"], "失败")
            assert "未授权" in j_deny["error"]
        print("P5: dispatch_parallel bounds & authorization guard OK")
    finally:
        hub.close()


def check_js_syntax():
    js = shutil.which("node") or shutil.which("bun")
    if not js:
        print("未安装 Node 或 Bun，跳过前端语法检查")
        return
    for name in ("board.js", "areas.js", "studio.js"):
        subprocess.run([js, "--check", str(ROOT / "orchestra" / name)], check=True, cwd=ROOT, timeout=20)


if __name__ == "__main__":
    root = Path(tempstore.mkdtemp("misc", prefix="orchestra-p5-"))
    try:
        check_persona_and_schemas()
        check_artifacts_flow(root / "artifacts")
        check_parallel_and_recovery(root / "parallel")
        check_js_syntax()
        print("Orchestra P5 OK")
    finally:
        shutil.rmtree(root, ignore_errors=True)
