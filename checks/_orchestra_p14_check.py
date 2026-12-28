"""Orchestra P14 离线检查：send_message 续接、动态工具裁剪、Schema 增强、DAG 依赖编排、参数自愈、幂等防重与主管巡检。"""
import json
import shutil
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
from orchestra import native, workspace
from orchestra.runtime import Job


def tool(_name, **args):
    return dict(tool=_name, args=args)


def wait_task(hub, ident, target_status="已完成"):
    end = time.monotonic() + 8
    while time.monotonic() + 0 < end:
        j = next(r for r in hub.request(dict(op="jobs")) if r["id"] == ident)
        if j["done"] and not j.get("approval"):
            assert j["status"] == target_status, j
            return j
        time.sleep(0.02)
    raise AssertionError("等待任务超时")


def setup_org(root):
    hub = Hub(Desk(root / "Orchestra"))
    g = hub.request(dict(op="board"))["board"]
    g["profiles"].append(dict(id="mock", provider="codex", name="模拟", model="", instruction=""))
    g["rounds"] = 30
    g["rooms"][1].update(name="主管", profile="mock", delegate=True, policy="silent")
    g["rooms"][2].update(name="开发", profile="mock", policy="silent")
    g["rooms"].extend([
        dict(g["rooms"][2], id="design", name="设计", x=240, y=120),
        dict(g["rooms"][2], id="sum", name="汇总", x=120, y=280),
        dict(g["rooms"][2], id="rev", name="审查", x=360, y=280),
    ])
    g["edges"] = [["main", "one"], ["one", "two"], ["one", "design"], ["one", "sum"], ["one", "rev"]]
    g["relations"] = [
        dict(source="one", target="two", actions=["send", "delegate", "notice"]),
        dict(source="one", target="design", actions=["send", "delegate", "notice"]),
        dict(source="one", target="sum", actions=["send", "delegate"]),
        dict(source="one", target="rev", actions=["send", "review", "notice"]),
    ]
    g = hub.request(dict(op="save_board", board=g))
    return hub, g


def check_dynamic_tools_and_schemas(root):
    hub, g = setup_org(root / "tools")
    try:
        # 仅连接 1 个房间时，不暴露 dispatch_parallel
        g_single = json.loads(json.dumps(g))
        g_single["edges"] = [["main", "one"], ["one", "two"]]
        g_single["relations"] = [dict(source="one", target="two", actions=["send"])]
        job = Job(hub.main, dict(source="main", target="one", message="单连接", revision=g_single["revision"]), g_single)
        _, _, t1 = job._refresh_links("one", job.t["nodes"][0], g_single["rooms"][1])
        assert "dispatch_parallel" not in t1 and "inspect_subtasks" in t1 and "send_message" in t1, t1

        # 叶子无下游节点不暴露 inspect_subtasks 与 review_artifact
        job2 = Job(hub.main, dict(source="one", target="two", message="叶子", revision=g["revision"]), g)
        _, _, t2 = job2._refresh_links("two", job2.t["nodes"][0], g["rooms"][2])
        assert "inspect_subtasks" not in t2 and "review_artifact" not in t2, t2

        # 校验三协议 Schema 与 enum 约束
        full_tools = workspace.tools(dict(agent=False, delegate=True, bridge=False), {"审查": ["review"]}, action="review")
        by_name = {s["name"]: s["inputSchema"] for s in native.schemas(full_tools)}
        assert by_name["review_artifact"]["properties"]["verdict"]["enum"] == ["approve", "reject"]
        assert by_name["remember"]["properties"]["scope"]["enum"] == ["work", "persona"]
        assert "steps" in by_name["dispatch_plan"]["properties"]
        for proto in ("openai", "anthropic", "gemini"):
            assert native.declarations(full_tools, proto)
        print("P14: dynamic tool pruning & enriched schemas OK")
    finally:
        hub.close()


def check_sequential_send_and_inspect(root):
    """验证多次 send_message + share_artifact 不会提前结束，且主管能调用 inspect_subtasks。"""
    hub, g = setup_org(root / "seq")
    pm_steps = []
    try:
        def scripted(chat, msg, folder, ctx):
            name = chat["room_name"]
            if name == "主管":
                pm_steps.append(msg)
                k = len(pm_steps)
                if k == 1:
                    return json.dumps(tool("send_message", target="开发", message="给一个数字A")), "s", "mock"
                if k == 2:
                    assert "11" in msg
                    return json.dumps(tool("share_artifact", target="审查", message="仅通报进展")), "s", "mock"
                if k == 3:
                    assert "已送达" in msg
                    return json.dumps(tool("send_message", target="设计", message="给一个数字B")), "s", "mock"
                if k == 4:
                    assert "22" in msg
                    return json.dumps(tool("inspect_subtasks", include_steps=True)), "s", "mock"
                assert "开发" in msg and "设计" in msg and "审查" in msg, msg
                return json.dumps(dict(result="汇总结果：11 与 22")), "s", "mock"
            if name == "开发":
                return json.dumps(dict(result="11")), "s", "mock"
            if name == "设计":
                return json.dumps(dict(result="22")), "s", "mock"
            raise AssertionError(name)

        with patch("orchestra.runtime.turn", side_effect=scripted):
            tid = hub.request(dict(op="queue", source="main", target="one",
                                   message="顺序询问开发与设计并巡检", revision=g["revision"]))["id"]
            j = wait_task(hub, tid)
            assert j["result"] == "汇总结果：11 与 22"
            assert len(pm_steps) == 5
        print("P14: send_message/notice non-terminating & inspect_subtasks OK")
    finally:
        hub.close()


def check_dag_and_multi_tools(root):
    """验证串行/并行/依赖 DAG 编排 (dispatch_plan) 及同轮多工具组合。"""
    hub, g = setup_org(root / "dag")
    barrier = threading.Barrier(2, timeout=5)
    order = []
    try:
        def scripted(chat, msg, folder, ctx):
            name = chat["room_name"]
            if name == "主管":
                if "前置依赖" not in msg and "s4" not in msg and "并行" not in msg and "已创建成果" not in msg and "最终汇总" not in msg:
                    # 1. 先在一轮内组合只读 + 创建成果 + dispatch_plan 触发
                    if "已执行步骤" not in msg:
                        return json.dumps({"tools": [
                            tool("list_connections"),
                            tool("create_artifact", name="计划书", content="v1", kind="report"),
                        ]}), "s", "mock"
                    # 2. 下发带依赖图的混合编排：开发 || 设计 -> 汇总 -> 审查
                    return json.dumps(tool("dispatch_plan", steps=[
                        dict(id="s1", target="开发", message="做模块A"),
                        dict(id="s2", target="设计", message="做样式B"),
                        dict(id="s3", target="汇总", message="整合模块", depends_on=["s1", "s2"]),
                        dict(id="s4", target="审查", message="审核整合结果", action="review", depends_on=["s3"]),
                    ])), "s", "mock"
                return json.dumps(dict(result="DAG全链路完成")), "s", "mock"
            if name in ("开发", "设计"):
                barrier.wait()
                order.append(name)
                return json.dumps(dict(result=f"{name}产出")), "s", "mock"
            if name == "汇总":
                assert "开发产出" in msg and "设计产出" in msg, msg
                order.append("汇总")
                return json.dumps(dict(result="汇总版OK")), "s", "mock"
            if name == "审查":
                assert "汇总版OK" in msg, msg
                order.append("审查")
                return json.dumps(dict(result="审查通过")), "s", "mock"
            raise AssertionError(name)

        with patch("orchestra.runtime.turn", side_effect=scripted):
            tid = hub.request(dict(op="queue", source="main", target="one",
                                   message="执行带依赖编排的多阶段任务", revision=g["revision"]))["id"]
            j = wait_task(hub, tid)
            assert j["result"] == "DAG全链路完成"
            assert set(order[:2]) == {"开发", "设计"} and order[2:] == ["汇总", "审查"], order
            arts = hub.request(dict(op="task_detail", id=tid))["artifacts"]
            assert len(arts) == 1 and arts[0]["name"] == "计划书"
        print("P14: multi-tool batch + serial/parallel/dependency DAG OK")
    finally:
        hub.close()


def check_self_correct_and_idempotency(root):
    """验证目标错名自愈与重复成功操作幂等拦截。"""
    hub, g = setup_org(root / "idem")
    ws_dir = root / "ws"
    ws_dir.mkdir(parents=True, exist_ok=True)
    g["areas"] = [dict(id="a1", name="区", color="jade", x=-300, y=0, w=800, h=400, folders=[str(ws_dir)])]
    g["rooms"][1].update(level=2, deny_files=False, agent=True)
    g = hub.request(dict(op="save_board", board=g))
    pm_turns = 0
    try:
        def scripted(chat, msg, folder, ctx):
            nonlocal pm_turns
            if chat["room_name"] == "主管":
                pm_turns += 1
                if pm_turns == 1:
                    return json.dumps(tool("send_message", target="不存在的部门", message="干活")), "s", "mock"
                if pm_turns == 2:
                    assert "找不到目标房间" in msg and "开发" in msg, msg
                    # 空格/空白容错解析到「开发」
                    return json.dumps(tool("send_message", target=" 开发 ", message="生成数字")), "s", "mock"
                if pm_turns == 3:
                    return json.dumps(tool("write_file", folder="D1", path="log.txt", content="v1")), "s", "mock"
                if pm_turns == 4:
                    # 故意重复调用完全一致的 write_file，应命中幂等缓存不再弹窗审批
                    return json.dumps(tool("write_file", folder="D1", path="log.txt", content="v1")), "s", "mock"
                assert "幂等防重命中" in msg, msg
                return json.dumps(dict(result="完成")), "s", "mock"
            if chat["room_name"] == "开发":
                return json.dumps(dict(result="99")), "s", "mock"
            raise AssertionError(chat["room_name"])

        approvals = 0
        with patch("orchestra.runtime.turn", side_effect=scripted):
            tid = hub.request(dict(op="queue", source="main", target="one",
                                   message="测试自愈和防重", revision=g["revision"]))["id"]
            end = time.monotonic() + 8
            while time.monotonic() < end:
                j = next(r for r in hub.request(dict(op="jobs")) if r["id"] == tid)
                if j.get("approval"):
                    approvals += 1
                    hub.request(dict(op="approve", id=tid, approval=j["approval"]["id"], accept=True))
                if j["done"] and not j.get("approval"):
                    break
                time.sleep(0.02)
            assert j["status"] == "已完成" and approvals == 1, (j, approvals)
            assert (ws_dir / "log.txt").read_text("utf-8") == "v1"
        print("P14: target auto-correction & write idempotency deduplication OK")
    finally:
        hub.close()


if __name__ == "__main__":
    root = Path(tempstore.mkdtemp("misc", prefix="orchestra-p14-"))
    try:
        check_dynamic_tools_and_schemas(root)
        check_sequential_send_and_inspect(root)
        check_dag_and_multi_tools(root)
        check_self_correct_and_idempotency(root)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print("Orchestra P14 OK")
