"""Orchestra P15 离线检查：通用默认办公室、8 种工作态与平面图/剖面图前端联动验证。"""
import json
import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import tempstore
from comm.room_space import blocks_floor
from orchestra.__main__ import Desk
from orchestra.hub import Hub
from orchestra import board, office_scene, org_adjust, planner, tasks


def check_generic_office_layout(root):
    # 1. 新建画布 / 规划画布 / 动态增派房间均默认使用通用办公室
    g = board.initial()
    assert all(r.get("office") == "office" for r in g["rooms"])
    board.validate(g)

    plan = planner.generate(
        {"goal": "构建测试工具", "planner": "demo", "allowed_profiles": [], "max_rooms": 3},
        {"rows": []}, [], None, root / "p"
    )
    assert all(r.get("office") == "office" for r in plan["graph"]["rooms"] if r["id"] != "main")

    next_g, rid = org_adjust.add_room_to_graph(g, {"name": "补充测试", "parent_room": "main"})
    added = next(r for r in next_g["rooms"] if r["id"] == rid)
    assert added.get("office") == "office"

    # 2. 通用办公室布局无卧室物件且地面家具零重叠
    items = office_scene.GENERIC_OFFICE_LAYOUT["items"]
    kinds = {it["kind"] for it in items}
    assert {"desk", "chair", "cabinet", "bookshelf", "board", "window", "door", "sofa", "table"}.issubset(kinds), kinds
    assert "bed" not in kinds and "piano" not in kinds
    floor_items = [it for it in items if blocks_floor(it)]
    for i, a in enumerate(floor_items):
        assert 0.0 <= a["x"] <= 1.0 and 0.0 <= a["y"] <= 1.0
        for b in floor_items[i + 1:]:
            if a.get("wall") and a.get("wall") == b.get("wall"):
                continue
            ov_x = (a["w"] + b["w"]) * 0.5 - abs(a["x"] - b["x"])
            ov_y = (a["h"] + b["h"]) * 0.5 - abs(a["y"] - b["y"])
            assert min(ov_x, ov_y) <= 1e-6, f"通用办公室家具重叠：{a['label']} vs {b['label']}"

    # 3. 验证只读读取 OIT 小屋（不存在回退通用办公室，存在时不回写 OIT 存档）
    oit_dir = root / "oit"
    (oit_dir / "Orchestra").mkdir(parents=True, exist_ok=True)
    fb = office_scene.office_layout("oit_home", oit_dir / "Orchestra")
    assert fb["items"] == office_scene.GENERIC_OFFICE_LAYOUT["items"]
    custom_layout = {"version": 1, "ratio": 1.32, "style": "study", "floor_tone": "slate",
                     "items": [{"id": "w1", "token": "[窗]", "label": "窗", "kind": "window",
                                "x": 0.5, "y": 0.0, "w": 0.3, "h": 0.06, "rot": 0, "wall": "north"}]}
    rooms_file = oit_dir / "rooms.json"
    rooms_file.write_text(json.dumps({"rooms": {"my_home": {"layout": custom_layout}}}), "utf-8")
    before_bytes = rooms_file.read_bytes()
    loaded = office_scene.office_layout("oit_home", oit_dir / "Orchestra")
    assert loaded["floor_tone"] == "slate" and rooms_file.read_bytes() == before_bytes
    print("P15: generic office default & read-only OIT room reuse OK")


def check_room_states_machine():
    g = board.initial()
    g["rooms"][1].update(name="主管", profile="demo", delegate=True)
    g["rooms"][2].update(name="员工", profile="demo")
    g["edges"] = [["main", "one"], ["one", "two"]]
    rooms = {r["id"]: r for r in g["rooms"]}

    t = tasks.create({"source": "main", "target": "one", "message": "测试"}, g, "v1")
    root_n = t["nodes"][0]
    # 1. thinking
    root_n["state"] = "执行中"
    rs, ae = tasks.compute_room_states(t, rooms)
    assert rs["one"]["kind"] == "thinking" and ae == [{"source": "main", "target": "one", "kind": "dispatch"}]
    # 2. tool
    root_n["live_op"] = "读取 · runtime.py"
    rs, _ = tasks.compute_room_states(t, rooms)
    assert rs["one"]["kind"] == "tool" and rs["one"]["op"] == "读取 · runtime.py"
    # 3. dispatching
    root_n["live_op"] = "派发 → 员工"
    rs, _ = tasks.compute_room_states(t, rooms)
    assert rs["one"]["kind"] == "dispatching"
    # 4. waiting_sub 2/5
    kids = []
    for idx in range(5):
        c = tasks.node("one", "two", f"m{idx}", parent=root_n["id"], action="delegate")
        c["state"] = "已完成" if idx < 2 else "执行中"
        kids.append(c)
    t["nodes"].extend(kids)
    root_n["state"] = "等待并行子任务"
    root_n["waiting_batch"] = [c["id"] for c in kids]
    root_n["live_op"] = ""
    rs, ae = tasks.compute_room_states(t, rooms)
    assert rs["one"]["kind"] == "waiting_sub" and rs["one"]["progress"] == "2/5", rs["one"]
    assert any(e["source"] == "one" and e["target"] == "two" and e["kind"] == "dispatch" for e in ae)
    # 5. review
    kids[2]["action"] = "review"
    kids[2]["state"] = "执行中"
    kids[2]["target"] = "two"
    rs, _ = tasks.compute_room_states(t, rooms)
    assert rs["two"]["kind"] == "review"
    # 6. waiting_user
    kids[2]["state"] = "待确认"
    t["question"] = "请确认样式"
    rs, _ = tasks.compute_room_states(t, rooms)
    assert rs["two"]["kind"] == "waiting_user"
    # 7. error
    kids[2]["state"] = "失败"
    kids[2]["error"] = "连接超时"
    rs, _ = tasks.compute_room_states(t, rooms)
    assert rs["two"]["kind"] == "error"
    # 8. idle after finished
    t["status"] = "已完成"
    t["finished"] = True
    rs, ae = tasks.compute_room_states(t, rooms)
    assert rs == {} and ae == []
    print("P15: 8-state machine & directional flow edges OK")


def check_ui(root):
    env = dict(os.environ, TMP=str(root), TEMP=str(root), TMPDIR=str(root))
    modules = Path.home() / ".cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules"
    if modules.is_dir():
        env["NODE_PATH"] = os.pathsep.join(filter(None, [env.get("NODE_PATH"), str(modules)]))
    hub = Hub(Desk(root / "ui" / "Orchestra"))
    try:
        g = board.initial()
        g["rooms"][1].update(name="主管", profile="demo", delegate=True)
        g["rooms"][2].update(name="员工", profile="demo")
        g["edges"] = [["main", "one"], ["one", "two"]]
        hub.request(dict(op="save_board", board=g))
        with subprocess.Popen(["node", str(Path(__file__).with_suffix(".js"))], cwd=ROOT, env=env,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf8") as proc:
            timeout = threading.Timer(90, proc.kill)
            timeout.start()
            try:
                for line in proc.stdout:
                    seq, req = json.loads(line)
                    if req.get("op") == "__asset__":
                        name = req["name"]
                        body = office_scene.css_bundle() if name == "css" else office_scene.js_bundle()
                        result = dict(id=seq, data=dict(body=body))
                    else:
                        try:
                            result = dict(id=seq, data=hub.request(req))
                        except Exception as exc:
                            result = dict(id=seq, error=str(exc))
                    proc.stdin.write(json.dumps(result) + "\n")
                    proc.stdin.flush()
                if proc.wait():
                    raise RuntimeError("P15 前端双视图检查失败")
            finally:
                timeout.cancel()
                if proc.poll() is None:
                    proc.kill()
    finally:
        hub.close()


if __name__ == "__main__":
    root = Path(tempstore.mkdtemp("misc", prefix="orchestra-p15-"))
    try:
        check_generic_office_layout(root)
        check_room_states_machine()
        check_ui(root)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print("Orchestra P15 OK")
