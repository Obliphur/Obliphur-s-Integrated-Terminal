"""Orchestra P6 离线检查：临时会议、工作流分支与跨分支成果对比、配置表现评价。"""
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import tempstore
from orchestra.__main__ import Desk
from orchestra.hub import Hub
from orchestra import artifacts, tasks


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
        rounds=16,
        edges=[["main", "pm"], ["main", "alt"], ["pm", "dev"], ["pm", "rev"]],
        relations=[
            dict(source="pm", target="dev", actions=["send", "delegate", "supervise"]),
            dict(source="pm", target="rev", actions=["send", "review"]),
        ],
    )
    main_r = g["rooms"][0]
    g["rooms"] = [
        main_r,
        dict(id="pm", name="主管", x=0, y=100, profile="demo", backup="alt_p", agent=False, memory="", color="jade", delegate=True),
        dict(id="dev", name="开发", x=-180, y=260, profile="demo", agent=False, memory="", color="blue"),
        dict(id="rev", name="审查", x=180, y=260, profile="demo", agent=False, memory="", color="gold"),
        dict(id="alt", name="对照", x=320, y=100, profile="alt_p", agent=False, memory="", color="violet"),
    ]
    g["profiles"].append(dict(id="alt_p", provider="codex", name="备用配置", model="", instruction=""))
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


def wait_meeting(hub, mid, status):
    end = time.monotonic() + 8
    while time.monotonic() < end:
        m = hub.request(dict(op="meeting_detail", id=mid))
        if m["status"] != "执行中":
            assert m["status"] == status, m
            return m
        time.sleep(0.02)
    raise AssertionError("等待会议超时：" + status)


def check_meetings(root):
    hub, g = setup_hub(root)
    try:
        # 1. demo 3 房间 2 轮离线会议
        mid = hub.request(dict(op="start_meeting", topic="讨论架构分层", participants=["pm", "dev", "rev"],
                               host="pm", rounds=2))["id"]
        m = wait_meeting(hub, mid, "已完成")
        assert len(m["transcript"]) == 6 and "离线会议决议" in m["resolution"]
        assert any(e["kind"] == "meeting_resolved" for e in hub.request(dict(op="timeline", target="pm")))
        assert any(row["id"] == mid for row in hub.request(dict(op="meetings")))

        # 2. 边界与越权拦截
        rejected(hub.request, dict(op="start_meeting", topic="人数过少", participants=["pm"]))
        rejected(hub.request, dict(op="start_meeting", topic="轮数越界", participants=["pm", "dev"], rounds=4))
        rejected(hub.request, dict(op="start_meeting", topic="含main", participants=["main", "pm"]))
        rejected(hub.request, dict(op="start_meeting", topic="无任务传成果", participants=["pm", "dev"], artifact_id="abc"))

        # 3. 关联任务 + Artifact 的会议（锁外执行 + 决议沉淀为 Artifact）
        t1 = hub.request(dict(op="queue", source="main", target="pm", message="源任务", revision=g["revision"]))["id"]
        wait_task(hub, t1, "已完成")
        art = artifacts.create(hub.main.tasks, task_id=t1, node_id=t1, room_id="dev",
                               name="设计稿", content="方案A\n细节1\n", kind="design")
        # 模拟非 demo 房间会议调用
        seen_prompts = []
        entered = threading.Event() if False else __import__("threading").Event()
        proceed = __import__("threading").Event()

        def mock_speak(participant, prompt, folder, cancel_event, llm_turn=None):
            if not entered.is_set():
                entered.set()
                assert proceed.wait(3), "主线程未能在会议调用期间并发访问 hub"
            seen_prompts.append(prompt)
            if "主持人" in prompt and "最终会议决议" in prompt:
                return "决议：采纳方案A并补充压测。"
            return f"{participant['name']}意见：方案A清晰可行。"

        with patch("orchestra.meetings._speak", side_effect=mock_speak):
            mid2 = hub.request(dict(op="start_meeting", topic="评审设计稿", participants=["pm", "dev"],
                                    host="pm", rounds=1, task_id=t1, artifact_id=art["id"],
                                    save_artifact=True))["id"]
            assert entered.wait(3), "会议未启动发言"
            # 主线程在 mock_speak 阻塞期间必须能拿到 hub.lock 读取会议状态
            live = hub.request(dict(op="meeting_detail", id=mid2))
            assert live["status"] == "执行中"
            proceed.set()
            m2 = wait_meeting(hub, mid2, "已完成")
            assert len(m2["transcript"]) == 2 and m2["resolution_artifact"]
            assert any("方案A" in p for p in seen_prompts)
            res_art = artifacts.get(hub.main.tasks, m2["resolution_artifact"], task_id=t1)
            assert res_art["kind"] == "report" and "采纳方案A" in res_art["content"]
        print("P6: meetings (demo, linked artifact, lock-free, guards) OK")
    finally:
        hub.close()


def check_branches_and_metrics(root):
    hub, g = setup_hub(root)
    try:
        # 创建源任务 t1 与第三方无关任务 t3，均产出一个 Artifact
        t1 = hub.request(dict(op="queue", source="main", target="pm", message="主方案", revision=g["revision"]))["id"]
        wait_task(hub, t1, "已完成")
        t1_art = artifacts.create(hub.main.tasks, task_id=t1, node_id=t1, room_id="pm",
                                  name="方案", content="line1\n方案一\n", kind="design")
        artifacts.review(hub.main.tasks, artifact_id=t1_art["id"], task_id=t1,
                         reviewer_room="rev", verdict="approve", notes="不错")

        # 给源任务写入残余 effect 和 approval，验证分支绝不继承
        raw_t1 = hub.main.tasks.load(t1)
        raw_t1["effect"] = "未核实的外部操作"
        raw_t1["approval"] = dict(id="old-ap", title="旧授权", detail="不应继承")
        hub.main.tasks.save(raw_t1)

        t3 = hub.request(dict(op="queue", source="main", target="pm", message="无关任务", revision=g["revision"]))["id"]
        wait_task(hub, t3, "已完成")
        t3_art = artifacts.create(hub.main.tasks, task_id=t3, node_id=t3, room_id="pm",
                                  name="无关", content="other\n", kind="text")

        # 从 t1 派生分支 t2（换用对照房间 alt 的备用配置场景）
        br = hub.request(dict(op="branch_task", id=t1, label="备用方案", target="pm",
                              message="按方案二重新探索", backup=True))
        t2 = br["id"]
        assert br["branch_of"] == t1
        with patch("orchestra.runtime.turn", return_value=(json.dumps(dict(result="分支完成")), "s", "mock")):
            j2 = wait_task(hub, t2, "已完成")
        assert j2["branch_of"] == t1 and j2["branch_label"] == "备用方案"
        loaded_t2 = hub.main.tasks.load(t2)
        assert "effect" not in loaded_t2 and "approval" not in loaded_t2
        assert "主方案" not in loaded_t2["nodes"][0]["message"]
        # 源任务无损且 task_detail 返回 branches
        d1 = hub.request(dict(op="task_detail", id=t1))
        assert any(b["id"] == t2 for b in d1["branches"])
        assert len(d1["artifacts"]) == 1

        # 跨分支 artifact_diff 成功，跨无关任务严格拒绝
        t2_art = artifacts.create(hub.main.tasks, task_id=t2, node_id=t2, room_id="alt",
                                  name="方案", content="line1\n方案二\n", kind="design")
        artifacts.review(hub.main.tasks, artifact_id=t2_art["id"], task_id=t2,
                         reviewer_room="rev", verdict="reject", notes="需补充细节")
        diff_res = hub.request(dict(op="artifact_diff", task=t1, right_task=t2,
                                    left=t1_art["id"], right=t2_art["id"]))
        assert "-方案一" in diff_res["diff"] and "+方案二" in diff_res["diff"]
        rejected(hub.request, dict(op="artifact_diff", task=t1, right_task=t3,
                                   left=t1_art["id"], right=t3_art["id"]))
        print("P6: workflow branching & cross-branch artifact diff OK")

        # 再跑一场会议确保 metrics 中有会议计数
        mid = hub.request(dict(op="start_meeting", topic="复盘", participants=["pm", "dev"], rounds=1))["id"]
        wait_meeting(hub, mid, "已完成")

        # 表现评价统计验证（且 0 耗时记录不泄漏 _dur_sum / _dur_cnt 内部键）
        rep = hub.request(dict(op="metrics"))
        ov = rep["overview"]
        assert ov["tasks_total"] == 3 and ov["tasks_completed"] == 3 and ov["tasks_failed"] == 0
        assert ov["artifacts_total"] == 3 and ov["artifacts_approved"] == 1 and ov["artifacts_rejected"] == 1
        assert ov["meetings_total"] == 1
        assert any(p["id"] == "demo" and p["completed"] >= 2 for p in rep["profiles"])
        assert any(p["id"] == "alt_p" and p["completed"] >= 1 for p in rep["profiles"])
        assert any(r["id"] == "pm" and r["meetings"] == 1 for r in rep["rooms"])
        for row in list(rep["profiles"]) + list(rep["rooms"]):
            assert "_dur_sum" not in row and "_dur_cnt" not in row, row
        # 验证 meetings._speak 解包外层协议 JSON {"reply": "..."}
        import threading
        from orchestra import meetings
        with patch("orchestra.engine.turn", return_value=('{"reply":"简洁的圆桌观点"}', "", "API")):
            spoken = meetings._speak(dict(provider="api", model="mock", memory="", cfg={}, name="参会室"),
                                     "请发言", root / "branch", threading.Event())
        assert spoken == "简洁的圆桌观点", spoken
        print("P6: metrics aggregation OK")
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
    root = Path(tempstore.mkdtemp("misc", prefix="orchestra-p6-"))
    try:
        check_meetings(root / "meet")
        check_branches_and_metrics(root / "branch")
        check_js_syntax()
        print("Orchestra P6 OK")
    finally:
        shutil.rmtree(root, ignore_errors=True)
