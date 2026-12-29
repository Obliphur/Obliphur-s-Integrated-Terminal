"""Orchestra AI 自动布线与有向连线可视化离线检查。"""
import copy
import json
import shutil
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import tempstore
from orchestra.__main__ import Desk
from orchestra.hub import Hub
from orchestra import areas, board, planner


def rejected(fn, *args, **kw):
    try:
        fn(*args, **kw)
    except ValueError:
        return
    raise AssertionError("应拒绝无效规划或越权请求")


def sample_catalog():
    return dict(
        version="v1",
        active="oit:p1",
        rows=[
            dict(id="oit:p1", name="主模型", provider="api", model="m-main", ready=True,
                 api_key="SECRET-KEY-NEVER-LEAK", base_url="https://secret.example.invalid/v1", command=""),
            dict(id="oit:p2", name="审查模型", provider="api", model="m-rev", ready=True,
                 api_key="SECRET-KEY-2", base_url="https://secret2.example.invalid/v1", command=""),
            dict(id="oit:p3", name="未授权模型", provider="api", model="m-unauth", ready=True,
                 api_key="SECRET-KEY-3", base_url="https://secret3.example.invalid/v1", command=""),
            dict(id="oit:cli1", name="Codex", provider="codex", model="", ready=True,
                 api_key="", base_url="", command="C:/secret/codex.exe"),
        ],
    )


def sample_candidates():
    return [
        dict(id="oit:p1", name="主模型", provider="api", model="m-main", ready=True),
        dict(id="oit:p2", name="审查模型", provider="api", model="m-rev", ready=True),
    ]


def valid_4_rooms(dir_path):
    return dict(
        canvas_name="音乐软件研发团队",
        summary="项目经理统筹，开发与设计协同，独立审查把关",
        rounds=14,
        seconds=720,
        rooms=[
            dict(id="pm", name="项目经理", profile="oit:p1", memory="统筹", policy="silent", context="task", color="jade", needs_workspace=False),
            dict(id="dev", name="开发", profile="oit:p1", memory="编码", policy="silent", context="separate", color="blue", needs_workspace=True),
            dict(id="design", name="设计", profile="oit:p2", memory="界面", policy="auto", context="separate", color="violet", needs_workspace=False),
            dict(id="rev", name="独立审查", profile="oit:p2", memory="审查", policy="silent", context="separate", color="gold", needs_workspace=True),
        ],
        links=[
            dict(source="main", target="pm", actions=["send", "delegate", "notice"]),
            dict(source="pm", target="main", actions=["send", "notice"]),
            dict(source="pm", target="dev", actions=["send", "delegate", "supervise"]),
            dict(source="dev", target="pm", actions=["send", "notice"]),
            dict(source="pm", target="design", actions=["send", "delegate"]),
            dict(source="design", target="pm", actions=["send", "notice"]),
            dict(source="pm", target="rev", actions=["send", "review"]),
            dict(source="rev", target="pm", actions=["send", "notice"]),
        ],
        initial_task=dict(target="pm", message="开发本地音乐学习软件", criterion="核心功能可运行并通过审查"),
    )


def check_prompt_redaction():
    req = planner._normalize_req(dict(goal="测试脱敏", max_rooms=4, allowed_profiles=["oit:p1", "oit:p2"]))
    cands = planner._candidates(req, sample_catalog(), [])
    system, user = planner.prompt_payload(req, cands)
    assert "继承" in system and all(f'"{key}":' not in system for key in board.SYSTEM_KEYS)
    combined = system + user
    for secret in ("SECRET-KEY-NEVER-LEAK", "SECRET-KEY-2", "SECRET-KEY-3",
                   "secret.example.invalid", "secret2.example.invalid", "C:/secret/codex.exe",
                   "api_key", "base_url", "command"):
        assert secret not in combined, f"提示词泄露敏感字段或值：{secret}"


def check_compile_and_layout(root):
    ws = str(root)
    cands = sample_candidates()
    req = dict(goal="开发音乐学习软件", max_rooms=6, strategy="balanced",
               automation="controlled", independent_review=True, directories=[ws],
               allowed_profiles=["oit:p1", "oit:p2"])
    # 支持 ```json 围栏与 {"reply": "..."} 外壳
    wrapped = json.dumps({"reply": "```json\n" + json.dumps(valid_4_rooms(ws), ensure_ascii=False) + "\n```"}, ensure_ascii=False)
    plan = planner.compile_plan(wrapped, req, cands)
    g = plan["graph"]
    board.validate(g)
    assert len(g["rooms"]) == 5 and len(g["areas"]) == 1
    assert {item["room_id"] for item in plan["access_summary"]} == {"dev", "rev"}
    # 检查工作区精确隔离：仅 dev、rev 有路径，main、pm、design 无路径
    for r in g["rooms"]:
        p = areas.paths(g, r)
        if r["id"] in ("dev", "rev"):
            assert p == [ws] and r["level"] == 1 and not r["deny_files"], r
        else:
            assert p == [] and r["level"] == 0 and r["deny_files"], r
    # 检查任意两房间无重叠
    rooms = g["rooms"]
    for i in range(len(rooms)):
        for j in range(i + 1, len(rooms)):
            a, b = rooms[i], rooms[j]
            assert abs(a["x"] - b["x"]) >= 224 or abs(a["y"] - b["y"]) >= 92, (a, b)

    # AI 企图开启 native 或 L3 权限 -> 强制降权并产生 warning
    escalated = valid_4_rooms(ws)
    escalated["rooms"][1].update(mode="native", level=3)
    plan_safe = planner.compile_plan(escalated, req, cands)
    dev_room = next(r for r in plan_safe["graph"]["rooms"] if r["id"] == "dev")
    assert dev_room["mode"] == "controlled" and dev_room["level"] == 1
    assert len(plan_safe["warnings"]) >= 2

    # 仅对话模式 -> 全部禁用文件工具且不生成工作区
    chat_req = dict(req, automation="chat")
    chat_plan = planner.compile_plan(valid_4_rooms(ws), chat_req, cands)
    assert not chat_plan["graph"]["areas"] and all(r["mode"] == "chat" and r["deny_files"] for r in chat_plan["graph"]["rooms"][1:])

    # 1. 监督管理环拦截
    bad_sup = valid_4_rooms(ws)
    bad_sup["links"].append(dict(source="dev", target="pm", actions=["supervise"]))
    rejected(planner.compile_plan, bad_sup, req, cands)

    # 2. 委派/审核循环拦截
    bad_dep = valid_4_rooms(ws)
    bad_dep["links"].append(dict(source="rev", target="pm", actions=["delegate"]))
    rejected(planner.compile_plan, bad_dep, req, cands)

    # 3. 孤岛不可达房间拦截
    bad_iso = valid_4_rooms(ws)
    bad_iso["rooms"].append(dict(id="island", name="孤岛", profile="oit:p1"))
    rejected(planner.compile_plan, bad_iso, req, cands)

    # 4. 幻觉配置 ID 拦截
    bad_halluc = valid_4_rooms(ws)
    bad_halluc["rooms"][1]["profile"] = "oit:nonexistent"
    rejected(planner.compile_plan, bad_halluc, req, cands)

    # 5. 未授权配置池外 ID 拦截
    bad_unauth = valid_4_rooms(ws)
    bad_unauth["rooms"][1]["profile"] = "oit:p3"
    rejected(planner.compile_plan, bad_unauth, req, cands)

    # 6. 超房间数上限拦截
    rejected(planner.compile_plan, valid_4_rooms(ws), dict(req, max_rooms=2), cands)

    # 7. 缺失独立审查拦截
    bad_rev = valid_4_rooms(ws)
    bad_rev["links"] = [lk for lk in bad_rev["links"] if "review" not in lk["actions"]]
    rejected(planner.compile_plan, bad_rev, req, cands)

    # 8. 审查房间反向 delegate 给被审方拦截
    bad_rev2 = valid_4_rooms(ws)
    bad_rev2["links"].append(dict(source="rev", target="dev", actions=["delegate"]))
    bad_rev2["links"].append(dict(source="dev", target="rev", actions=["send"]))
    rejected(planner.compile_plan, bad_rev2, req, cands)


def check_run_overrides(root):
    raw = valid_4_rooms(str(root))
    exact = dict(timeout=180, retries=0, cooldown_reset=False, cooldown_minutes=8,
                 cooldown_cycles=0, auto_compact=False, compact_percent=40)
    raw["rooms"][1].update(exact, auto_clear=True, auto_work_memory=True)
    raw["rooms"][2].update(timeout=None, retries=False, cooldown_reset="false", cooldown_minutes=0,
                           cooldown_cycles=11, auto_compact=1, compact_percent=101)
    raw["rooms"][3].update(timeout=70, retries=4, cooldown_reset=True)
    plan = planner.generate(dict(goal="策略继承", planner="oit:p1"), sample_catalog(), [], None, root,
                            llm_call=lambda *_: json.dumps(raw))
    g = plan["graph"]
    rooms = {r["id"]: r for r in g["rooms"]}
    for rid in ("pm", "design"):
        assert not board.SYSTEM_KEYS.intersection(rooms[rid])
    assert not (board.AUTO_DEFAULTS.keys() - board.SYSTEM_KEYS).intersection(rooms["dev"])
    assert {k: rooms["dev"][k] for k in exact} == exact
    assert rooms["rev"]["retries"] == 4 and rooms["rev"]["cooldown_reset"] is True
    assert rooms["rev"]["timeout"] == 70 and "cooldown_cycles" not in rooms["rev"]


def check_local_profiles(hub, root):
    source = hub.request(dict(op="board"))["board"]
    demo = source["profiles"][0]
    demo["instruction"] = "PRIVATE-DEMO"
    alt = dict(id="alt", name="候选助理", provider="codex", model="local-model", instruction="PRIVATE-ALT")
    hidden = dict(id="hidden", name="未勾选", provider="claude", model="", instruction="PRIVATE-HIDDEN")
    source["profiles"].extend([alt, hidden])
    hub.request(dict(op="save_board", board=source))

    # 单员工离线方案先绑定 demo，再模拟预览切换到已勾选但未使用的配置。
    req = dict(op="plan_workflow", planner="demo", goal="本地规划", max_rooms=1, independent_review=False,
               allowed_profiles=["demo", "alt"], local_profiles=[dict(alt, instruction="伪造指令")])
    graph = hub.request(req)["graph"]
    assert graph["rooms"][1]["profile"] == "demo" and graph["profiles"] == [demo, alt]
    graph["rooms"][1]["profile"] = "alt"
    created = hub.request(dict(op="apply_plan", target="new_canvas", name="预览改绑", graph=graph))
    loaded = hub.request(dict(op="board", canvas=created["id"]))["board"]
    assert loaded["rooms"][1]["profile"] == "alt" and loaded["profiles"] == [demo, alt]
    assert hub.request(dict(op="board"))["board"]["profiles"] == [demo, alt, hidden]

    # 模型只见脱敏候选；返回的配置定义不能覆盖原画布或夹带未授权配置。
    raw = valid_4_rooms(str(root))
    raw["rooms"][0]["backup"] = "demo"
    raw["rooms"][1]["profile"] = "alt"
    raw["profiles"] = [dict(alt, instruction="模型伪造"), hidden]
    online = dict(goal="混合绑定", planner="oit:p1", allowed_profiles=["oit:p1", "oit:p2", "demo", "alt"])

    def mock_llm(system, user, profile):
        candidates = json.loads(user)["candidates"]
        assert {c["id"] for c in candidates} == set(online["allowed_profiles"])
        assert all(set(c) == set(planner.SAFE_FIELDS) for c in candidates)
        assert not any(s in system + user for s in ("instruction", "PRIVATE-", "SECRET-KEY", "hidden"))
        return json.dumps(raw)

    args = (online, sample_catalog(), source["profiles"], None, root)
    graph = planner.generate(*args, llm_call=mock_llm)["graph"]
    assert graph["profiles"] == [demo, alt] and graph["profiles"][1] is not alt
    assert graph["rooms"][1]["profile"] == "oit:p1" and graph["rooms"][1]["backup"] == "demo"
    assert graph["rooms"][2]["profile"] == "alt"
    raw["rooms"][0]["backup"] = "hidden"
    rejected(planner.generate, *args, llm_call=mock_llm)


def check_hub_and_demo(root):
    hub = Hub(Desk(root / "Orchestra"))
    try:
        system = dict(timeout=222, retries=6, cooldown_reset=False, compact_percent=77)
        hub.request(dict(op="system_defaults", previous={}, values=system))
        check_local_profiles(hub, root)
        # demo 离线生成 + max_rooms=1 / max_rooms=4
        p1 = hub.request(dict(op="plan_workflow", planner="demo", goal="写一篇技术综述", max_rooms=1,
                              strategy="economy", automation="chat", independent_review=False, allowed_profiles=[]))
        assert len(p1["graph"]["rooms"]) == 2 and p1["graph"]["rounds"] == 8
        p4 = hub.request(dict(op="plan_workflow", planner="demo", goal="开发简易计算器", max_rooms=4,
                              strategy="quality", automation="controlled", independent_review=True,
                              directories=[str(root)], allowed_profiles=[]))
        assert len(p4["graph"]["rooms"]) == 5 and p4["graph"]["rounds"] == 16
        assert p4["access_summary"]
        for plan in (p1, p4):
            assert not plan["graph"]["profiles"]
            assert all(not board.SYSTEM_KEYS.intersection(r) for r in plan["graph"]["rooms"])
            assert not plan["graph"].get("auto_defaults")

        # apply_plan 拒绝原生或高于 L1 的篡改请求
        bad_g = copy.deepcopy(p4["graph"])
        bad_g["rooms"][1]["mode"] = "native"
        rejected(hub.request, dict(op="apply_plan", target="new_canvas", name="越权测试", graph=bad_g))
        bad_g2 = copy.deepcopy(p4["graph"])
        bad_g2["rooms"][1]["level"] = 2
        rejected(hub.request, dict(op="apply_plan", target="new_canvas", name="越权测试2", graph=bad_g2))

        # apply_plan 合法创建新画布并落盘
        res = hub.request(dict(op="apply_plan", target="new_canvas", name="AI 计算器团队", graph=p4["graph"]))
        new_id = res["id"]
        assert new_id in hub.request(dict(op="canvases"))
        loaded = hub.request(dict(op="board", canvas=new_id))["board"]
        assert len(loaded["rooms"]) == 5 and loaded["areas"]

        # 新画布与增派员工只持久化覆盖，清除后逐层回退。
        desk = hub.desk(new_id)
        assert board.effective_rooms(loaded, desk)["pm"]["retries"] == 6
        loaded["auto_defaults"] = dict(timeout=111, retries=5, cooldown_reset=True)
        hub.request(dict(op="save_board", canvas=new_id, board=loaded))
        adj = hub.request(dict(op="adjust_org", canvas=new_id, name="临时助手", timeout=None, retries="0",
                               cooldown_reset="off", cooldown_cycles="", auto_compact=False, compact_percent=60))
        g, rid = adj["board"], adj["room_id"]
        extra = next(r for r in g["rooms"] if r["id"] == rid)
        assert {k: extra[k] for k in board.SYSTEM_KEYS & extra.keys()} == dict(
            retries=0, cooldown_reset=False, auto_compact=False, compact_percent=60)
        assert extra["level"] == 0 and extra["deny_files"]
        assert board.effective_rooms(g, desk)[rid]["timeout"] == 111
        for key in board.SYSTEM_KEYS:
            extra.pop(key, None)
        g = hub.request(dict(op="save_board", canvas=new_id, board=g))
        inherited = board.effective_rooms(g, desk)[rid]
        assert inherited["retries"] == 5 and inherited["cooldown_reset"] and inherited["compact_percent"] == 77
        g.pop("auto_defaults")
        g = hub.request(dict(op="save_board", canvas=new_id, board=g))
        for r in board.effective_rooms(g, desk).values():
            assert {k: r[k] for k in system} == system
        assert all(not board.SYSTEM_KEYS.intersection(r) for r in g["rooms"])

        # apply_plan replace_current
        cur = hub.request(dict(op="board", canvas=new_id))["board"]
        rep = hub.request(dict(op="apply_plan", target="replace_current", canvas=new_id,
                               revision=cur["revision"], graph=p1["graph"]))
        assert len(rep["board"]["rooms"]) == 2

        # 验证 plan_workflow 在锁外调用模型（调用期间 hub.lock 可被立即获取）
        def mock_generate(req, catalog_view, local_profiles, planner_profile, folder):
            acquired = hub.lock.acquire(blocking=False)
            if acquired:
                hub.lock.release()
            assert acquired, "plan_workflow 调用模型期间不应持有 hub.lock"
            return p1

        with patch("orchestra.hub.planner.generate", side_effect=mock_generate):
            out = hub.request(dict(op="plan_workflow", planner="demo", goal="锁检查"))
            assert out is p1
    finally:
        hub.close()


def check_js_syntax_and_edges():
    js = shutil.which("node") or shutil.which("bun")
    if not js:
        print("未安装 Node 或 Bun，跳过前端检查")
        return
    for name in ("board.js", "areas.js", "studio.js"):
        subprocess.run([js, "--check", str(ROOT / "orchestra" / name)], check=True, cwd=ROOT, timeout=20)
    script = """
const document={getElementById:()=>({addEventListener(){}}),addEventListener(){},querySelectorAll:()=>[]};
const location={hash:''},localStorage={};
""" + "\n".join((ROOT / "orchestra" / name).read_text("utf-8") for name in ("board.js", "areas.js"))
    script += r"""
const assert=require('node:assert/strict');
board={
 revision:0,areas:[],profiles:[],
 rooms:[
  {id:'main',name:'main',x:0,y:0,profile:'',agent:false,color:'jade',memory:''},
  {id:'pm',name:'项目经理',x:0,y:150,profile:'',agent:false,color:'jade',memory:'',delegate:true},
  {id:'dev',name:'开发',x:-150,y:300,profile:'',agent:false,color:'blue',memory:''},
  {id:'rev',name:'审查',x:150,y:300,profile:'',agent:false,color:'gold',memory:''},
  {id:'log',name:'日志',x:0,y:450,profile:'',agent:false,color:'violet',memory:''}
 ],
 edges:[['main','pm'],['pm','dev'],['pm','rev'],['pm','log'],['dev','rev']],
 relations:[
  {source:'pm',target:'dev',actions:['delegate','supervise']},
  {source:'dev',target:'pm',actions:['send']},
  {source:'pm',target:'rev',actions:['review']},
  {source:'rev',target:'pm',actions:[]},
  {source:'pm',target:'log',actions:['notice']},
  {source:'log',target:'pm',actions:[]},
  {source:'dev',target:'rev',actions:[]},
  {source:'rev',target:'dev',actions:[]}
 ]
};
const def=edgeMeta('main','pm');
assert.equal(def.configured,false);assert.equal(def.label,'');
const sup=edgeMeta('pm','dev');
assert.equal(sup.kind,'supervise');assert.equal(sup.label,'上下级');assert.equal(sup.forward,true);assert.equal(sup.backward,true);
assert.ok(sup.title.includes('监督管理')&&sup.title.includes('普通通信'));
const rev=edgeMeta('pm','rev');
assert.equal(rev.kind,'review');assert.equal(rev.label,'审核');assert.equal(rev.forward,true);assert.equal(rev.backward,false);
const notice=edgeMeta('pm','log');
assert.equal(notice.kind,'notice');assert.equal(notice.label,'通知');assert.equal(notice.forward,true);assert.equal(notice.backward,false);
const blk=edgeMeta('dev','rev');
assert.equal(blk.kind,'blocked');assert.equal(blk.label,'禁通');assert.equal(blk.forward,false);assert.equal(blk.backward,false);
console.log('edgeMeta OK');
"""
    subprocess.run([js, "-"], input=script.encode(), check=True, cwd=ROOT, timeout=20)


if __name__ == "__main__":
    root = Path(tempstore.mkdtemp("misc", prefix="orchestra-planner-"))
    try:
        check_prompt_redaction()
        check_compile_and_layout(root)
        check_run_overrides(root)
        check_hub_and_demo(root)
        check_js_syntax_and_edges()
        print("Orchestra planner OK")
    finally:
        shutil.rmtree(root)
