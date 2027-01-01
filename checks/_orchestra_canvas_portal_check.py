"""Orchestra 画布设置（主题/背景色/重命名/删除）与跨画布拼接（外交官房间）离线检查。"""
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
from orchestra import areas, board


def tool(_name, **args):
    return dict(tool=_name, args=args)


def rejected(fn, *args, **kw):
    try:
        fn(*args, **kw)
    except ValueError:
        return
    raise AssertionError("应拒绝无效操作")


def wait_task(hub, canvas, ident, status):
    end = time.monotonic() + 8
    while time.monotonic() < end:
        j = next(r for r in hub.request(dict(op="jobs", canvas=canvas)) if r["id"] == ident)
        if j["done"]:
            assert j["status"] == status, j
            return j
        time.sleep(0.02)
    raise AssertionError("等待任务超时：" + status)


def check_canvas_and_portals(root):
    hub = Hub(Desk(root / "Orchestra"))
    try:
        # 1. 新建画布 B 并配置双方主题色、背景色与名称
        g0 = board.initial()
        g0["rooms"][1].update(name="主管", profile="mock", delegate=True)
        g0["profiles"].append(dict(id="mock", provider="codex", name="模拟", model="", instruction=""))
        g0 = hub.request(dict(op="save_board", canvas="default", board=g0))
        res_a = hub.request(dict(op="update_canvas", canvas="default", name="研发主画布", theme="jade", bg="#f1f7f4"))
        assert res_a["name"] == "研发主画布" and res_a["board"]["theme"] == "jade" and res_a["board"]["bg"] == "#f1f7f4"
        rejected(hub.request, dict(op="update_canvas", canvas="default", name="研发主画布", theme="bad_theme", bg=""))
        rejected(hub.request, dict(op="update_canvas", canvas="default", name="研发主画布", theme="jade", bg="red"))
        rejected(hub.request, dict(op="delete_canvas", canvas="default"))

        g_b = board.initial()
        g_b["rooms"][1].update(name="翻译室", profile="mock")
        g_b["profiles"].append(dict(id="mock", provider="codex", name="模拟", model="", instruction=""))
        cid_b = hub.request(dict(op="new_canvas", name="语言画布", graph=g_b))["id"]
        hub.request(dict(op="update_canvas", canvas=cid_b, name="语言画布", theme="violet", bg=""))
        rejected(hub.request, dict(op="update_canvas", canvas=cid_b, name="研发主画布", theme="violet", bg=""))

        # 2. 拼接画布 A <-> B：两端出现对方主题色的外交官房间且零文件提权
        acc_a = areas.access(hub.request(dict(op="board", canvas="default"))["board"])
        linked = hub.request(dict(op="link_canvas", canvas="default", peer=cid_b))
        ba = linked["board"]
        bb = hub.request(dict(op="board", canvas=cid_b))["board"]
        # 普通保存、旧快照与复制不得制造单边连接。
        snap = json.loads(json.dumps(ba))
        assert board.detach_portals(snap)
        rejected(hub.request, dict(op="save_board", board=snap))
        rejected(hub.request, dict(op="copy_room", target=next(r["id"] for r in ba["rooms"] if r.get("portal")),
                                   revision=ba["revision"], name="副本"))
        copy = hub.request(dict(op="new_canvas", graph=json.loads(json.dumps(ba)), name="副本"))["id"]
        assert not any(r.get("portal") for r in hub.request(dict(op="board", canvas=copy))["board"]["rooms"])
        hub.request(dict(op="delete_canvas", canvas=copy))
        poll = hub.request(dict(op="jobs", revision=ba["revision"]))
        assert poll["board"] is None and not poll["paused"]
        assert hub.request(dict(op="jobs", revision=-1))["board"] == ba
        # 第二端保存失败时，第一端也必须恢复。
        remove = hub._remove_portal
        def fail_peer(desk, peer):
            if peer == "default":
                raise ValueError("模拟对端保存失败")
            return remove(desk, peer)
        with patch.object(hub, "_remove_portal", side_effect=fail_peer):
            rejected(hub.request, dict(op="unlink_canvas", peer=cid_b))
        ba = hub.request(dict(op="board"))["board"]
        pa = next(r for r in ba["rooms"] if r.get("portal") == cid_b)
        pb = next(r for r in bb["rooms"] if r.get("portal") == "default")
        assert pa["color"] == "violet" and "语言画布" in pa["name"] and pa["deny_files"] and pa["level"] == 0
        assert pb["color"] == "jade" and "研发主画布" in pb["name"] and pb["deny_files"] and pb["level"] == 0
        assert areas.access(ba) == acc_a

        # 修改 B 的名称与主题色，A 中外交官自动同步
        hub.request(dict(op="update_canvas", canvas=cid_b, name="译制工坊", theme="gold", bg=""))
        ba2 = hub.request(dict(op="board", canvas="default"))["board"]
        pa2 = next(r for r in ba2["rooms"] if r.get("portal") == cid_b)
        assert pa2["color"] == "gold" and "译制工坊" in pa2["name"]
        print("Portal: canvas theme, bg, link, auto-sync OK")

        # 3. 场景 1：对端外交官仅连接 main -> 消息直达对端主房间收件箱
        draft = '请收件：第一份草稿'.ljust(23999, '文') + '🎻'
        tid1 = hub.request(dict(op="queue", canvas="default", source="main", target=pa2["id"],
                                message=draft, revision=ba2["revision"]))["id"]
        j1 = wait_task(hub, "default", tid1, "已完成")
        assert "译制工坊" in j1["result"] and "收件箱" in j1["result"]
        b_inbox = hub.request(dict(op="inbox", canvas=cid_b))
        assert any(m["kind"] == "跨画布来信" and m["message"].endswith(draft) for m in b_inbox)

        # 4. 场景 2：两端主管 <-> 外交官 <-> 对端处理房间，真实任务委派并回传结果
        ba2["edges"].append(["one", pa2["id"]])
        ba2 = hub.request(dict(op="save_board", canvas="default", board=ba2))
        bb2 = hub.request(dict(op="board", canvas=cid_b))["board"]
        pb2 = next(r for r in bb2["rooms"] if r.get("portal") == "default")
        bb2["edges"].append([pb2["id"], "one"])
        bb2 = hub.request(dict(op="save_board", canvas=cid_b, board=bb2))

        def cross_mock(chat, msg, folder, ctx):
            if chat["room_name"] == "主管":
                if "HELLO TRANSLATED" in msg:
                    return json.dumps(dict(result="主画布已汇总：" + msg[-30:])), "s", "mock"
                return json.dumps(tool("request_task", target=pa2["name"], message="翻译 hello")), "s", "mock"
            if chat["room_name"] == "翻译室":
                assert "翻译 hello" in msg
                return json.dumps(dict(result="HELLO TRANSLATED")), "s", "mock"
            raise AssertionError(chat["room_name"])

        with patch("orchestra.runtime.turn", side_effect=cross_mock):
            tid2 = hub.request(dict(op="queue", canvas="default", source="main", target="one",
                                    message="发起跨画布翻译", revision=ba2["revision"]))["id"]
            j2 = wait_task(hub, "default", tid2, "已完成")
            assert "主画布已汇总" in j2["result"]
        print("Portal: inbox delivery & cross-canvas task relay OK")

        # 5. 跳数超限拦截（防跨画布无限循环）
        rejected(hub.relay_portal, from_canvas="default", target_canvas=cid_b, sender_label="主管",
                 message="循环测试", hops=3, cancel_event=__import__("threading").Event(),
                 deadline=time.monotonic() + 5)

        # 6. 取消拼接 + 删除画布自动清理对端外交官与目录
        hub.request(dict(op="unlink_canvas", canvas="default", peer=cid_b))
        ba3 = hub.request(dict(op="board", canvas="default"))["board"]
        assert not any(r.get("portal") == cid_b for r in ba3["rooms"])
        hub.request(dict(op="link_canvas", canvas="default", peer=cid_b))
        hub.request(dict(op="delete_canvas", canvas=cid_b))
        assert cid_b not in hub.request(dict(op="canvases"))
        ba4 = hub.request(dict(op="board", canvas="default"))["board"]
        assert not any(r.get("portal") == cid_b for r in ba4["rooms"])
        assert not (hub.folder / cid_b).exists()
        print("Portal: loop guard, unlink, delete cleanup OK")
    finally:
        hub.close()


def check_js_symbols():
    js = shutil.which("node") or shutil.which("bun")
    if not js:
        print("未安装 Node 或 Bun，跳过前端检查")
        return
    for name in ("board.js", "areas.js", "studio.js"):
        subprocess.run([js, "--check", str(ROOT / "orchestra" / name)], check=True, cwd=ROOT, timeout=20)
    assert "applyCanvasTheme" in (ROOT / "orchestra" / "board.js").read_text("utf-8")
    bjs = (ROOT / "orchestra" / "board.js").read_text("utf-8")
    bcss = (ROOT / "orchestra" / "board.css").read_text("utf-8")
    assert "pgrad-" in bjs and "portalWire" in bjs
    for theme in ("blue", "gold", "rose", "violet", "slate"):
        assert f"body[data-theme={theme}]" in bcss
    assert "var(--theme-deep)" in bcss and "var(--theme-wire)" in bcss and "var(--theme-accent)" in bcss
    assert "newCanvasBtn" in (ROOT / "orchestra" / "studio.js").read_text("utf-8")


if __name__ == "__main__":
    root = Path(tempstore.mkdtemp("misc", prefix="orchestra-portal-"))
    try:
        check_canvas_and_portals(root)
        check_js_symbols()
        print("Orchestra canvas portal OK")
    finally:
        shutil.rmtree(root, ignore_errors=True)
