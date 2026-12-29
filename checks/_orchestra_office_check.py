"""排练楼办公室初版回归检查：后端拓扑/AI 装修/实时状态 + 前端 Playwright 交互验收。"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from orchestra import board, office_design, rehearsal
from orchestra.__main__ import Desk
from orchestra.hub import Hub


def expect_error(fn, substr):
    try:
        fn()
    except ValueError as exc:
        assert substr in str(exc), f"期望错误包含「{substr}」，实际为：{exc}"
        return
    raise AssertionError(f"期望抛出包含「{substr}」的 ValueError")


def check_backend(tmp: Path):
    hub = Hub(Desk(tmp / "Orchestra"))
    try:
        # 1. 默认建筑仅 1 层 1 间「主管办公室」，无自动建房、无自动排人
        data = hub.request({"op": "office_building"})
        b = data["building"]
        assert len(b["floors"]) == 1 and len(b["floors"][0]["rooms"]) == 1
        director = b["floors"][0]["rooms"][0]
        assert director["id"] == "director" and director["name"] == "主管办公室" and director["locked"] is True
        assert b["assignments"] == {}
        unassigned = set(data["live"]["unassigned_ids"])
        assert {"main", "one", "two"}.issubset(unassigned), f"初始成员应均未入驻：{unassigned}"

        # 2. 手动加楼层、加房间、调整顺序、拆除保护
        rev = b["edit_revision"]
        data = hub.request({"op": "office_edit", "action": "add_floor", "position": "top", "edit_revision": rev})
        b = data["building"]
        assert len(b["floors"]) == 2 and b["floors"][0]["label"] == "2F" and b["floors"][1]["label"] == "1F"
        top_fid = b["floors"][0]["id"]

        data = hub.request({
            "op": "office_edit", "action": "add_room", "floor_id": top_fid,
            "name": "开发部门", "template": "office", "slots": 10, "edit_revision": b["edit_revision"],
        })
        b = data["building"]
        dev_room = b["floors"][0]["rooms"][0]
        assert dev_room["name"] == "开发部门" and dev_room["slots"] == 10

        # 乐观锁校验
        expect_error(
            lambda: hub.request({"op": "office_edit", "action": "add_floor", "edit_revision": rev}),
            "布局已更新",
        )
        # 主管室不可拆
        expect_error(
            lambda: hub.request({"op": "office_edit", "action": "demolish_room", "room_id": "director", "edit_revision": b["edit_revision"]}),
            "不可拆除",
        )

        # 3. 工位绑定与保护、双轨重叠拦截
        work_item = next(it for it in dev_room["items"] if it["work"])
        data = hub.request({
            "op": "office_edit", "action": "assign_employee",
            "employee_id": "one", "room_id": dev_room["id"], "facility": work_item["id"],
            "edit_revision": b["edit_revision"],
        })
        b = data["building"]
        assert "one" not in data["live"]["unassigned_ids"]
        assert b["assignments"]["one"] == {"room": dev_room["id"], "facility": work_item["id"]}

        # 已绑定工位不可删除、不可取消 work 属性
        expect_error(
            lambda: hub.request({"op": "office_edit", "action": "remove_item", "room_id": dev_room["id"], "item_id": work_item["id"], "edit_revision": b["edit_revision"]}),
            "已绑定",
        )
        # 同轨重叠拦截
        expect_error(
            lambda: hub.request({"op": "office_edit", "action": "add_item", "room_id": dev_room["id"], "kind": "plant", "slot": work_item["slot"], "edit_revision": b["edit_revision"]}),
            "重叠",
        )
        # 未传 force_unassign 不可拆除有常驻员工的房间
        expect_error(
            lambda: hub.request({"op": "office_edit", "action": "demolish_room", "room_id": dev_room["id"], "edit_revision": b["edit_revision"]}),
            "常驻员工",
        )

        # 4. 分件外观白名单校验与持久化
        data = hub.request({
            "op": "office_edit", "action": "set_appearance",
            "employee_id": "one",
            "appearance": {"hair_style": "ponytail", "hair_color": "#3a4f7a", "accessory": "star_clip", "invalid_key": "x"},
            "edit_revision": b["edit_revision"],
        })
        b = data["building"]
        assert b["appearances"]["one"] == {"hair_style": "ponytail", "hair_color": "#3a4f7a", "accessory": "star_clip"}

        # 5. 实时状态细分 + 未入驻员工异常穿透
        desk = hub.desk("default")
        desk.states["t_approval"] = {
            "id": "t_approval", "target": "two", "active": "two",
            "status": "等待授权", "title": "写入配置", "finished": False,
            "approval": {"id": "ap_1", "title": "写入", "detail": "x"},
            "room_states": {"two": {"kind": "waiting_user", "op": "等待授权"}},
        }
        desk.states["t_err"] = {
            "id": "t_err", "target": "one", "active": "one",
            "status": "失败", "title": "构建报错", "finished": False,
            "room_states": {"one": {"kind": "error", "op": "失败"}},
        }
        live = hub.request({"op": "office_live"})
        emp_map = {e["id"]: e for e in live["employees"]}
        assert emp_map["two"]["attention_kind"] == "approval" and emp_map["two"]["room_id"] == ""
        assert emp_map["one"]["attention_kind"] == "error"
        assert any(a["employee_id"] == "two" and a["kind"] == "approval" for a in live["attention_items"]), "未入驻员工的异常必须穿透到全局待处理"

        # 6. AI 装修离线演示：预览不落盘 → 应用落盘且保护已绑定工位
        before_room = copy_room = next(r for r in b["floors"][0]["rooms"] if r["id"] == dev_room["id"])
        pv = hub.request({
            "op": "office_design", "room_id": dev_room["id"],
            "edit_revision": b["edit_revision"], "profile": "demo",
            "description": "暖木咖啡风，添置一盆绿植和沙发",
        })
        assert pv["token"] and pv["summary"]
        assert any(it["id"] == work_item["id"] for it in pv["room"]["items"])
        # 未 apply 前磁盘数据不变
        loaded_before = rehearsal.load(desk.folder)
        _, disk_room = rehearsal.find_room(loaded_before, dev_room["id"])
        assert disk_room["items"] == before_room["items"]

        applied = hub.request({
            "op": "office_apply_design", "room_id": dev_room["id"],
            "edit_revision": b["edit_revision"], "token": pv["token"],
        })
        assert applied["building"]["edit_revision"] == b["edit_revision"] + 1
        _, after_room = rehearsal.find_room(applied["building"], dev_room["id"])
        assert after_room["style"]["lighting"] == "warm"
        # 一次性 token 不可重复使用
        expect_error(
            lambda: hub.request({"op": "office_apply_design", "room_id": dev_room["id"], "edit_revision": b["edit_revision"], "token": pv["token"]}),
            "无效或已过期",
        )

        # 7. force_unassign 拆除房间，员工退回未入驻
        res = hub.request({
            "op": "office_edit", "action": "demolish_room",
            "room_id": dev_room["id"], "force_unassign": True,
            "edit_revision": applied["building"]["edit_revision"],
        })
        assert "one" in res["live"]["unassigned_ids"]
        print("OFFICE BACKEND OK")
    finally:
        hub.close()


def check_frontend(tmp: Path):
    node = shutil.which("node")
    if not node:
        print("OFFICE FRONTEND SKIP (no node)")
        return
    env = dict(os.environ, TMP=str(tmp), TEMP=str(tmp), TMPDIR=str(tmp))
    modules = Path.home() / ".cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules"
    if modules.is_dir():
        env["NODE_PATH"] = os.pathsep.join(filter(None, [env.get("NODE_PATH"), str(modules)]))
    pw = subprocess.run([node, "-e", "require('playwright')"], cwd=ROOT, env=env, capture_output=True)
    if pw.returncode != 0:
        raise AssertionError("未找到 playwright 模块")

    hub = Hub(Desk(tmp / "OrchestraUI"))
    try:
        with subprocess.Popen(
            ["node", str(Path(__file__).with_suffix(".js"))],
            cwd=ROOT, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            text=True, encoding="utf-8",
        ) as proc:
            timer = threading.Timer(90, proc.kill)
            timer.start()
            try:
                for line in proc.stdout:
                    seq, req = json.loads(line)
                    try:
                        out = {"id": seq, "data": hub.request(req)}
                    except Exception as exc:
                        out = {"id": seq, "error": str(exc)}
                    proc.stdin.write(json.dumps(out) + "\n")
                    proc.stdin.flush()
                if proc.wait():
                    raise RuntimeError("排练楼前端验收失败")
            finally:
                timer.cancel()
                if proc.poll() is None:
                    proc.kill()
        print("OFFICE FRONTEND OK")
    finally:
        hub.close()


def main():
    with tempfile.TemporaryDirectory(prefix="rh_check_") as td:
        tmp = Path(td)
        check_backend(tmp)
        check_frontend(tmp)
    print("ORCHESTRA OFFICE OK")


if __name__ == "__main__":
    main()
