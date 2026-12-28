"""Orchestra P15 离线检查：共享办公室、8 种工作态与实时监控、建房及装修。"""
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import tempstore
from comm.room_space import blocks_floor
from orchestra.__main__ import Desk
from orchestra.hub import Hub
from orchestra import board, desktop, office_scene, office_state, org_adjust, planner, tasks


def check_generic_office_layout(root):
    # 1. 新建画布、规划画布和动态增派员工都不再附带个人办公室
    g = board.initial()
    assert all("office" not in r for r in g["rooms"])
    board.validate(g)

    plan = planner.generate(
        {"goal": "构建测试工具", "planner": "demo", "allowed_profiles": [], "max_rooms": 3},
        {"rows": []}, [], None, root / "p"
    )
    assert all("office" not in r for r in plan["graph"]["rooms"] if r["id"] != "main")

    next_g, rid = org_adjust.add_room_to_graph(g, {"name": "补充测试", "parent_room": "main"})
    added = next(r for r in next_g["rooms"] if r["id"] == rid)
    assert "office" not in added

    # 老画布读入不改写原文件，下次保存时移除过期预设。
    legacy = root / "legacy"
    path = legacy / "canvas" / "board.json"
    path.parent.mkdir(parents=True)
    for node in g["rooms"]:
        node["office"] = "oit_home"
    path.write_text(json.dumps(g), "utf-8")
    assert all("office" not in node for node in board.load(legacy)["rooms"])
    assert '"oit_home"' in path.read_text("utf-8")
    board.update(legacy, g)
    assert all("office" not in node for node in json.loads(path.read_text("utf-8"))["rooms"])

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
    print("P15: shared-space nodes & read-only OIT room reuse OK")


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


def check_urban_office_geometry_and_isolation(root):
    # 1. 验证默认都市高层办公室（10m × 8m）家具区齐备、无碰撞重叠且寻路连通
    items = office_state.DEFAULT_MAIN_OFFICE_ITEMS
    kinds = {it["kind"] for it in items}
    assert {"curtain_window", "workstation", "desk_wing", "office_chair", "server_rack",
            "file_cabinet", "shelf_rack", "glass_door", "office_sofa", "glass_table",
            "floor_lamp", "e_whiteboard", "coffee_bar"}.issubset(kinds), kinds
    colliders = [it for it in items if it.get("collision", True)]
    for i, a in enumerate(colliders):
        x0, x1, y0, y1 = office_state.item_bounds(a)
        for b in colliders[i + 1:]:
            ox0, ox1, oy0, oy1 = office_state.item_bounds(b)
            assert min(min(x1, ox1) - max(x0, ox0), min(y1, oy1) - max(y0, oy0)) <= 1e-6, f"重叠: {a['id']} vs {b['id']}"
    assert not kinds.intersection({"printer", "proj_screen", "meeting_table", "lounge_chair", "meeting_chair"})
    board_actions = next(it for it in items if it["id"] == "main_whiteboard")["interactions"]
    assert {a["action"] for a in board_actions} == {"open_tasks", "open_metrics"}
    old = dict(version=1, preset="urban_main", items=office_state._ORIGINAL_OFFICE_ITEMS)
    assert office_state._sanitize_state(dict(layout=old))["layout"]["items"] == items
    old["items"] = [dict(it, x=0.95) if it["id"] == "main_floor_lamp" else it for it in old["items"]]
    assert len(office_state._sanitize_state(dict(layout=old))["layout"]["items"]) == len(old["items"])

    # v2 保存时会给非默认动作补上 False，仍应识别为未改动的默认布局。
    saved = [{**it, "interactions": [{"default": False, **a} for a in it["interactions"]]}
             for it in office_state._V2_ITEMS]
    old = dict(version=2, preset="urban_main", items=saved)
    assert office_state._sanitize_state(dict(layout=old))["layout"]["items"] == items
    saved[1]["x"] += 0.01
    # 保留自定义位置，只过滤已撤下的临时会议动作。
    expected = [dict(it, interactions=[a for a in it['interactions'] if a['action'] != 'open_meetings']) for it in saved]
    assert office_state._sanitize_state(dict(layout=old))["layout"]["items"] == expected
    for it in items:
        if it["kind"] in ("office_phone", "inbox_tray"):
            l, r, t, b = office_state.item_bounds(it)
            assert any(x0 <= l <= r <= x1 and y0 <= t <= b <= y1
                       for x0, x1, y0, y1 in (office_state.item_bounds(o) for o in items
                                               if o["kind"] in ("desk_wing", "workstation")))

    hub = Hub(Desk(root / "urban_iso" / "Orchestra"))
    try:
        g0 = board.load(hub.desk("default").folder)
        rev0 = g0["revision"]
        area0 = g0.get("areas", [])

        for target_id in (item["id"] for item in items if item.get("interactions")):
            p = hub.request(dict(op="office_plan", start=list(office_state.SPAWN_POINT), item_id=target_id))
            assert p["path"] and p["approach"], f"无法寻路至 {target_id}"
        hub.request(dict(op="office_move", xy=[0.30, 0.56], facing=[1, 0], posture="stand"))
        hub.request(dict(op="office_prefs", perspective="plan", light="night"))
        hub.request(dict(op="office_move_item", id="main_floor_lamp", x=0.95, y=0.22))
        hub.request(dict(op="office_reset"))

        g1 = board.load(hub.desk("default").folder)
        assert g1["revision"] == rev0 and g1.get("areas", []) == area0, "办公室空间变更不得改动画布版本或授权"

        # 2. 画布切换持久化 + 删除后回退到 default
        sub_id = hub.request(dict(op="new_canvas", graph=board.initial(), name="临时分部"))["id"]
        sel = hub.request(dict(op="office_select_canvas", target_canvas=sub_id))
        assert sel["canvas"] == sub_id
        hub.request(dict(op="delete_canvas", canvas=sub_id))
        fb_deleted = hub.request(dict(op="office_get", canvas=sub_id))
        fb_saved = hub.request(dict(op="office_get"))
        assert fb_deleted["canvas"] == "default" and fb_deleted["fallback"] is True
        assert fb_saved["canvas"] == "default"
    finally:
        hub.close()

    # 3. 验证桌面双窗 HTML 文档大小与 CSP
    html_main = desktop.office_document("tok", {})
    html_wf = desktop.document("tok", {})
    assert "img-src 'self' data: blob:;" in html_main and "img-src 'self' data: blob:;" in html_wf
    assert max(len(html_main.encode("utf-16-le")), len(html_wf.encode("utf-16-le"))) < 1_800_000
    print("P15: urban office geometry, routing, isolation & fallback OK")


def check_shared_offices(root):
    from orchestra import office_spaces as spaces
    folder = root / 'shared' / 'Orchestra'
    target = office_state._state_path(folder)
    target.parent.mkdir(parents=True)
    old = office_state.default_state()
    old['layout']['items'][-1]['x'] = .60
    target.write_text(json.dumps({k:old[k] for k in ('layout','actor','prefs')}), 'utf8')
    staff = [dict(id=str(n),busy=True) for n in range(9)]
    state = office_state.load(folder)
    assert state['layout']['items'][-1]['x'] == .60
    layout = state['spaces']['public']['layout']
    assert state['spaces']['public']['parent'] == 'director'
    assert office_state.extent(layout)==(1.6,1.2) and state['layout']['main_light'] and layout['main_light']
    idle = [dict(id=str(n),busy=False) for n in range(3)]
    spaces.place(state,idle,now=0)
    before = {p['id']:p['leisure'] for p in idle}
    assert len(set(before.values()))==3 and all(before.values())
    assert all(p['leisure'] != before[p['id']] for p in spaces.place(state,idle,now=48))
    compact=spaces.new_layout('empty',6,5)
    assert office_state.walkable(compact,*spaces.doorway(compact)) and not office_state.walkable(compact,.70,.35)
    # 旧公共区只在模板没有装修过时扩建，不能把用户的旧家具挪回默认点。
    legacy=office_state.default_layout()
    legacy['items']=[i for i in legacy['items'] if i['kind'] in ('curtain_window','glass_door')]
    legacy['preset']='shared'
    for n in range(9):
        legacy['items'].extend(spaces.desk(f'pc{n+1}',f'电脑工位 {n+1:02}',round(.18+.32*(n%3),3),round(.055+.265*(n//3),3)))
    raw=dict(spaces={'public':dict(layout=legacy)})
    assert office_state.extent(office_state._sanitize_state(raw)['spaces']['public']['layout'])==(1.6,1.2)
    legacy['items'][2]['label']='固定桌'
    assert office_state._sanitize_state(raw)['spaces']['public']['layout']['items'][2]['label']=='固定桌'
    for item in layout['items']:
        assert any(office_state.route(layout, spaces.doorway(layout), p) for p in office_state.approaches(layout,item)), item['id']
    def change(action, room='public', **kw):
        return spaces.change(folder, dict(action=action,room=room,**kw),staff)
    def reject(*args, **kw):
        before = target.read_bytes()
        try:
            change(*args, **kw)
        except ValueError:
            assert target.read_bytes() == before
            return
        raise AssertionError('没有拒绝无效的空间修改')
    state = change('assign',employee='8',facility='pc1')
    spaces.place(state,staff)
    assert staff[8]['seat_id'] == 'pc1_seat' and len({p['seat_id'] for p in staff}) == 9
    assert all(p['posture']=='sit' and p['room']=='public' for p in staff)
    reject('assign', employee='1',facility='pc1')
    reject('assign', employee='2',facility='main_door')
    reject('assign', employee='main',facility='pc3')
    reject('remove', id='pc1')
    reject('properties',id='pc1',work=False)
    reject('move',id='pc1',x=.59,y=.445)
    state = change('build',name='研讨室',preset='empty')
    new = next(k for k in state['spaces'] if k not in ('director','public'))
    reject('enter', new)
    change('enter')
    state = change('enter',new)
    assert state['current']==new
    state = change('add',new,kind='workstation',x=.45,y=.37,rot=90)
    table, chair = state['layout']['items'][-2:]
    assert chair['x'] < table['x'] and chair['y']==table['y']
    change('move', new, id=table['id'],x=.45,y=.42,rot=180)
    state = change('add',new,kind='printer',x=.82,y=.3)
    printer = state['layout']['items'][-1]['id']
    reject('assign',new,employee='0',facility=printer)
    change('properties',new,id=printer,work=True)
    change('assign',new,employee='0',facility=printer)
    change('assign',new,employee='1',facility=table['id'])
    change('style',new,name='设备间',floor='#535353',tint='#655454')
    state = office_state.load(folder)
    spaces.place(state,staff)
    assert state['layout']['floor']=='#535353' and staff[0]['facility']==printer
    assert staff[1]['room']==new and staff[1]['seat_id']==chair['id'] and staff[1]['xy']==[.45,.335]
    staff[1]['busy']=False
    state = change('invite',employee='1')
    assert spaces.place(state,staff)[1]['room']=='public'
    state = change('dismiss',employee='1')
    assert spaces.place(state,staff)[1]['room']==new
    print('P15: shared offices, navigation, live seats, assignments & renovation OK')


def check_wardrobe(root):
    from comm.comm_room import ROOM_FILE
    from comm.comm_wardrobe import preset_outfits
    from pages.room_outfit_art import match_art, outfit_key
    folder = root / "wardrobe"
    hub = Hub(Desk(folder / "Orchestra"))
    try:
        suit = preset_outfits("user")[0]["outfit"]
        next(row for row in suit.values() if row).pop()
        entry = dict(id="test", name="自定义搭配", outfit=suit)
        wardrobe = dict(enabled=True, outfits=dict(user=[entry]))
        path = folder / ROOM_FILE
        data = dict(rooms=dict(my_home=dict(name="我的房间", wardrobe=wardrobe)),
                    seeded_presets=["user:" + p["id"] for p in preset_outfits("user")])
        before = json.dumps(data).encode()
        path.write_bytes(before)
        fetched = hub.request(dict(op="office_wardrobe"))
        assert len(fetched["rows"]) == 2
        row = fetched["rows"][1]
        assert row["name"] == entry["name"]
        for pose in ("stand", "sit"):
            match = match_art("user", suit, outfit_key("user", suit), [entry], {}, pose)
            assert match and match["hits"] < match["total"] and match["borrowed"]
            assert row["looks"][pose]["match"] == match
        hub.request(dict(op="office_outfit", id=row["id"]))
        assert hub.request(dict(op="office_wardrobe"))["selected"] == row["id"]
        assert path.read_bytes() == before
        wardrobe["outfits"]["user"].clear()
        path.write_bytes(json.dumps(data).encode())
        assert not hub.request(dict(op="office_wardrobe"))["selected"]
    finally:
        hub.close()


def check_ui(root):
    env = dict(os.environ, TMP=str(root), TEMP=str(root), TMPDIR=str(root))
    modules = Path.home() / ".cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules"
    if modules.is_dir():
        env["NODE_PATH"] = os.pathsep.join(filter(None, [env.get("NODE_PATH"), str(modules)]))
    hub = Hub(Desk(root / "ui" / "Orchestra"))
    hub.main.available = []  # 零模型配置也必须顺利打开并渲染主办公室
    try:
        g = board.initial()
        g["rooms"][1].update(name="主管", profile="demo", delegate=True)
        g["rooms"][2].update(name="员工", profile="demo")
        g["edges"] = [["main", "one"], ["one", "two"]]
        hub.request(dict(op="save_board", board=g))
        with hub.desk("default").tasks.open() as db:
            for rid, kind, msg in [("one", "通知", "主管来信"), ("two", "通知", "间接来信"), ("one", "成果", "旧任务结果")]:
                db.execute("INSERT INTO inbox VALUES(?,?,?,?,?,?,0)", (tasks.uid(), "", rid, kind, msg, time.time()))
        assert hub.request(dict(op="office_get"))["unread"] == 1
        rev_before = board.load(hub.desk("default").folder)["revision"]
        with subprocess.Popen(["node", str(Path(__file__).with_suffix(".js"))], cwd=ROOT, env=env,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf8") as proc:
            timeout = threading.Timer(120, proc.kill)
            timeout.start()
            try:
                for line in proc.stdout:
                    seq, req = json.loads(line)
                    if req.get("op") == "__asset__":
                        name = req["name"]
                        body = (office_scene.urban_css_bundle() if name == "urban_css"
                                else office_scene.urban_js_bundle() if name == "urban_js"
                                else desktop.office_document("wv_tok", {}) if name == "desktop_office_html"
                                else desktop.document("wv_tok", {}) if name == "desktop_wf_html"
                                else office_scene.css_bundle() if name == "css"
                                else office_scene.js_bundle())
                        result = dict(id=seq, data=dict(body=body))
                    elif req.get("op") == "__desktop_close_wf__":
                        hub.workflow_open = False
                        result = dict(id=seq, data={})
                    else:
                        try:
                            result = dict(id=seq, data=hub.request(req))
                        except Exception as exc:
                            result = dict(id=seq, error=str(exc))
                    proc.stdin.write(json.dumps(result) + "\n")
                    proc.stdin.flush()
                if proc.wait():
                    raise RuntimeError("P15 都市办公室与双窗口检查失败")
            finally:
                timeout.cancel()
                if proc.poll() is None:
                    proc.kill()
        rev_after = board.load(hub.desk("default").folder)["revision"]
        assert rev_before == rev_after, f"办公室交互不应改变画布版本号: {rev_before} != {rev_after}"
    finally:
        hub.close()


if __name__ == "__main__":
    root = Path(tempstore.mkdtemp("misc", prefix="orchestra-p15-"))
    try:
        check_generic_office_layout(root)
        check_room_states_machine()
        check_urban_office_geometry_and_isolation(root)
        check_shared_offices(root)
        check_wardrobe(root)
        check_ui(root)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print("Orchestra P15 OK")
