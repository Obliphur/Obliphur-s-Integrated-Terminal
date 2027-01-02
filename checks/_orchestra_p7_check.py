"""Orchestra P7 动态组织调整 + 阶段性全面体检离线检查。"""
import json
import py_compile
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
from orchestra import areas, desktop, meetings, org_adjust, tasks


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
        rounds=20,
        areas=[dict(id="ws1", name="工作区", color="jade", x=-340, y=180, w=280, h=170, folders=[str(root)])],
        edges=[["main", "pm"], ["pm", "dev"], ["pm", "design"], ["pm", "spare"]],
        relations=[
            dict(source="pm", target="dev", actions=["send", "delegate", "supervise"]),
            dict(source="pm", target="design", actions=["send", "delegate"]),
            dict(source="pm", target="spare", actions=["send", "delegate"]),
        ],
    )
    main_r = g["rooms"][0]
    g["rooms"] = [
        main_r,
        dict(id="pm", name="主管", x=0, y=80, profile="mock", agent=False, memory="", color="jade", delegate=True),
        dict(id="dev", name="开发", x=-200, y=260, profile="mock", agent=False, memory="", color="blue", mode="controlled", level=1, deny_files=False),
        dict(id="design", name="设计", x=220, y=260, profile="mock", agent=False, memory="", color="violet"),
        dict(id="spare", name="替补", x=480, y=260, profile="mock", agent=False, memory="", color="rose"),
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


def check_rebind_and_reassign(root):
    hub, g = setup_hub(root)
    try:
        # 1. 任务挂起期间改配置 -> 直接 respond 必须被拒；org_diff 检出 escalated；rebind 后作废旧授权并可续办
        with patch("orchestra.runtime.turn", return_value=(json.dumps(dict(confirm="继续？")), "s", "mock")):
            tid = hub.request(dict(op="queue", source="main", target="pm", message="测试重绑", revision=g["revision"]))["id"]
            j = wait_task(hub, tid, "待确认")
        # 模拟残余旧 approval
        raw = hub.main.tasks.load(tid)
        raw["approval"] = dict(id="old-tok", title="旧授权", detail="不应保留")
        # 授权范围改变后，即使原节点继续工作，也不能按旧阅读覆盖省略取证。
        sample = json.loads(json.dumps(raw))
        owner = tasks.current(sample)
        owner.update(work_scope='old', work_index=[{'id':'old'}], progress_eval={'no_gain':8}, cost_pressure={'level':4})
        owner['steps'].append(json.dumps(['read_file', {'path':'a'}, '过期正文'], ensure_ascii=False))
        previous = json.loads(json.dumps(g))
        target = next(r for r in previous['rooms'] if r['id'] == owner['target'])
        target.update(level=1, x=-200, y=260, deny_files=False)
        sample.update(org_snapshot=org_adjust.snapshot(previous), scope=tasks.scope(previous))
        org_adjust.rebind(sample, g, raw['version'])
        assert not {'work_scope','work_index','progress_eval','cost_pressure'} & owner.keys()
        assert '过期正文' not in str(owner['steps']) and owner['rebuild']
        hub.main.tasks.save(raw)
        rev_now = raw["rev"]
        # 提高设计房间权限并移入工作区 -> escalated
        g = hub.request(dict(op="board"))["board"]
        next(r for r in g["rooms"] if r["id"] == "dev")["level"] = 2
        g = hub.request(dict(op="save_board", board=g))
        rejected(hub.request, dict(op="respond", id=tid, rev=rev_now, message="越过检查"))
        d = hub.request(dict(op="org_diff", id=tid))
        assert d["changed"] and d["escalated"] and d["modified_rooms"], d
        rejected(hub.request, dict(op="rebind_task", id=tid, rev=rev_now, confirm=False))
        with patch("orchestra.runtime.turn", return_value=(json.dumps(dict(result="重绑完成")), "s", "mock")):
            hub.request(dict(op="rebind_task", id=tid, rev=rev_now, confirm=True, resume=True, message="确认继续"))
            wait_task(hub, tid, "已完成")
        reloaded = hub.main.tasks.load(tid)
        assert "approval" not in reloaded
        assert any(e["kind"] == "org_adjusted" for e in hub.request(dict(op="timeline", task=tid)))
        print("P7: org_diff, escalation warning, safe rebind, revoke approval OK")

        # 2. 并行批次挂起节点人工转派（已完成兄弟不重算 + 替换 waiting_batch）
        counts = {"开发": 0, "设计": 0, "替补": 0}

        def batch_mock(chat, msg, folder, ctx):
            name = chat["room_name"]
            if name == "主管":
                if '【主管审议】' in msg:
                    return json.dumps(dict(reply='user:需要人工确认')), '', 'mock'
                if "替补接手完成" in msg and "设计完成" in msg:
                    return json.dumps(dict(result="转派汇总成功")), "s", "mock"
                return json.dumps(tool("dispatch_parallel", wait=True, items=[
                    dict(target="开发", message="做开发"),
                    dict(target="设计", message="做设计"),
                ])), "s", "mock"
            counts[name] += 1
            if name == "设计":
                return json.dumps(dict(result="设计完成")), "s", "mock"
            if name == "开发":
                return json.dumps(tool("ask_user", message="需要确认")), "s", "mock"
            if name == "替补":
                return json.dumps(dict(result="替补接手完成")), "s", "mock"
            raise AssertionError(name)

        with patch("orchestra.runtime.turn", side_effect=batch_mock):
            tid2 = hub.request(dict(op="queue", source="main", target="pm", message="并行人工转派", revision=g["revision"]))["id"]
            j2 = wait_task(hub, tid2, "待确认")
            assert j2["active"] == "dev" and counts["设计"] == 1
        # 有未核实 effect 时禁止转派
        raw2 = hub.main.tasks.load(tid2)
        raw2["effect"] = "外部写入未核实"
        hub.main.tasks.save(raw2)
        rejected(hub.request, dict(op="rebind_task", id=tid2, rev=raw2["rev"], confirm=True, reassign_to="spare"))
        raw2 = hub.main.tasks.load(tid2)
        raw2.pop("effect", None)
        hub.main.tasks.save(raw2)
        with patch("orchestra.runtime.turn", side_effect=batch_mock):
            hub.request(dict(op="rebind_task", id=tid2, rev=raw2["rev"], confirm=True, reassign_to="spare", resume=True))
            j2_done = wait_task(hub, tid2, "已完成")
            assert j2_done["result"] == "转派汇总成功"
            assert counts["设计"] == 1 and counts["替补"] == 1
        print("P7: manual reassignment in parallel batch & effect guard OK")

        # 3. 动态增派房间 adjust_org（零目录提权、自动避开工作区）
        before_access = areas.access(hub.request(dict(op="board"))["board"])
        with patch("orchestra.runtime.turn", return_value=(json.dumps(dict(confirm="暂停？")), "s", "mock")):
            tid3 = hub.request(dict(op="queue", source="main", target="pm", message="需增派", revision=hub.request(dict(op="board"))["board"]["revision"]))["id"]
            j3 = wait_task(hub, tid3, "待确认")
        adj = hub.request(dict(op="adjust_org", name="临时复核", profile="mock", parent_room="pm",
                               actions=["send", "review"], memory="复核", task_id=tid3, rev=j3["rev"], rebind=True))
        new_rid = adj["room_id"]
        after_board = adj["board"]
        assert areas.access(after_board) == before_access
        new_room = next(r for r in after_board["rooms"] if r["id"] == new_rid)
        assert new_room["deny_files"] and new_room["level"] == 0 and new_room["mode"] == "controlled"
        assert areas.paths(after_board, new_room) == []
        print("P7: adjust_org zero-privilege room addition OK")
    finally:
        hub.close()


def check_audit_and_regressions(root):
    # 1. 会议崩溃重启僵尸态恢复
    folder = root / "audit"
    hub = Hub(Desk(folder))
    g = hub.request(dict(op="board"))["board"]
    g["rooms"][1]["profile"] = "demo"
    g["rooms"][2]["profile"] = "demo"
    hub.request(dict(op="save_board", board=g))
    rec = meetings.create_record(hub.main.tasks, topic="模拟中断会议", task_id="", artifact_id="",
                                 host_id="one", participants=[dict(id="one", name="员工 01"), dict(id="two", name="员工 02")], rounds=1)
    hub.close()
    hub = Hub(Desk(folder))
    try:
        restored = hub.request(dict(op="meeting_detail", id=rec["id"]))
        assert restored["status"] == "已中断", restored
        assert any(e["kind"] == "meeting_interrupted" for e in hub.request(dict(op="timeline", target="one")))
        print("Audit: stale meeting recovery OK")
    finally:
        hub.close()

    # 1.5 验证 add_room_to_graph 纯 review 不静默开启上级 delegate，且支持 color="slate"
    from orchestra import board, org_adjust
    base_g = board.initial()
    base_g["rooms"][1]["delegate"] = False
    added_g, new_rid = org_adjust.add_room_to_graph(
        base_g, dict(name="独立复核", parent_room="one", actions=["send", "review"], color="slate"))
    assert next(r for r in added_g["rooms"] if r["id"] == "one")["delegate"] is False
    assert next(r for r in added_g["rooms"] if r["id"] == new_rid)["color"] == "slate"

    # 2. desktop.document() 单页 HTML 完整性
    html = desktop.document("tok123", {"k": "v"})
    assert 'nonce="tok123"' in html and html.count("<script ") == html.count("</script>")
    assert "artStatusClass" in html

    # 3. 全量 orchestra/*.py 编译检查
    for pyf in sorted((ROOT / "orchestra").glob("*.py")):
        py_compile.compile(str(pyf), doraise=True)
    print("Audit: Python compile & desktop HTML OK")

    # 4. Node/Bun 前端语法与关键符号引用检查
    js = shutil.which("node") or shutil.which("bun")
    if not js:
        print("未安装 Node 或 Bun，跳过前端检查")
        return
    for name in ("board.js", "areas.js", "studio.js"):
        subprocess.run([js, "--check", str(ROOT / "orchestra" / name)], check=True, cwd=ROOT, timeout=20)
    # 轻量环境加载三份脚本，确认顶层无 ReferenceError 且核心符号均已定义
    stub = r"""
const noop=()=>{};
const elStub=()=>({style:{},classList:{add:noop,remove:noop,toggle:noop},dataset:{},value:'',textContent:'',
 cloneNode:()=>elStub(),append:noop,prepend:noop,before:noop,replaceChildren:noop,addEventListener:noop,remove:noop,
 querySelector:()=>elStub(),querySelectorAll:()=>[],setAttribute:noop,closest:()=>null,focus:noop,showModal:noop,close:noop});
const document={getElementById:()=>elStub(),createElement:()=>elStub(),createElementNS:()=>elStub(),
 createTextNode:()=>({}),addEventListener:noop,querySelector:()=>null,querySelectorAll:()=>[],body:elStub()};
const window={addEventListener:noop,chrome:{webview:{addEventListener:noop,postMessage:noop}}};
const location={hash:''},localStorage={},innerWidth=1280,innerHeight=800;
const fetch=async()=>({ok:true,json:async()=>({board:{revision:0,rooms:[],edges:[],areas:[],profiles:[]},available:[],catalog:{rows:[],presets:{}},paused:false})});
const setInterval=noop,clearTimeout=noop,setTimeout=()=>1,confirm=()=>false,prompt=()=>null;
"""
    combined = stub + "\n" + "\n".join((ROOT / "orchestra" / n).read_text("utf-8") for n in ("board.js", "areas.js", "studio.js"))
    combined += r"""
const assert=require('node:assert/strict');
for (const sym of [artStatusClass, edgeMeta, planRelationSummary, openPlanner, openNewCanvas, uiConfirm, uiPrompt, openMetrics, openOrgAdjust, openBranchDialog]) {
 assert.ok(sym !== undefined);
}
assert.equal(artStatusClass['已交付'], 'delivered');
console.log('Audit: JS runtime symbols OK');
"""
    subprocess.run([js, "-"], input=combined.encode(), check=True, cwd=ROOT, timeout=20)


if __name__ == "__main__":
    root = Path(tempstore.mkdtemp("misc", prefix="orchestra-p7-"))
    try:
        check_rebind_and_reassign(root / "p7")
        check_audit_and_regressions(root / "audit")
        print("Orchestra P7 OK")
    finally:
        shutil.rmtree(root, ignore_errors=True)
