"""Orchestra 交互与持续运行检查。仅使用临时画布、离线演示和进程管道。"""
import argparse
import os
from pathlib import Path
import json
import shutil
import subprocess
import sys
import threading


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import tempstore
from orchestra.__main__ import Desk
from orchestra.hub import Hub
from orchestra import board, office_scene


def check_clear_all(hub):
    """历史路由、共享会话与仅含上下文的记录均须清除，且不影响其它画布。"""
    other = hub.request(dict(op="new_canvas", graph=board.initial(), name="保留画布"))["id"]
    first = dict(id="a"*24, history=[dict(user="旧消息", source="one", target="two")], sid="old", store={"room":"old"})
    summary = dict(id="b"*24, history=[], summary="旧摘要", context="shared")
    hub.main.save(first)
    hub.main.save(summary)
    hub.desk(other).save(first)
    hub.main.save_memories("one", work="保留工作记忆")
    req = dict(op="clear_canvas_history")
    info = hub.request(req)
    assert (info["sessions"], info["count"]) == (2, 1)
    hub.main.save(dict(summary, summary="新摘要"))
    try:
        hub.request(dict(req, stamp=info["stamp"]))
        raise AssertionError("不应清空确认后发生变化的会话")
    except ValueError as exc:
        assert "重新确认" in str(exc)
    assert hub.main.load(first["id"]) == first
    assert hub.main.load(summary["id"])["summary"] == "新摘要"
    stamp = hub.request(req)["stamp"]
    hub.main.busy.add(first["id"])
    try:
        hub.request(dict(req, stamp=stamp))
        raise AssertionError("会话使用中不应允许清空")
    except ValueError as exc:
        assert "未结束" in str(exc)
    finally:
        hub.main.busy.clear()
    hub.request(dict(req, stamp=stamp))
    assert hub.request(req)["sessions"] == 0
    assert hub.desk(other).load(first["id"]) == first
    assert hub.main.memories("one")["work"] == "保留工作记忆"
    print("P12: 批量清空、版本与忙碌保护、画布隔离 OK")


def check(root, args):
    env = dict(os.environ, TMP=str(root), TEMP=str(root), TMPDIR=str(root))
    modules = Path.home() / ".cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules"
    if modules.is_dir():
        env["NODE_PATH"] = os.pathsep.join(filter(None, [env.get("NODE_PATH"), str(modules)]))
    hub = Hub(Desk(root / "Orchestra"))
    try:
        check_clear_all(hub)
        graph = board.initial()
        graph["rooms"][1].update(profile="demo", policy="always")
        hub.request(dict(op="save_board", board=graph))
        with hub.desk("default").tasks.open() as db:
            db.execute("INSERT INTO inbox VALUES(?,?,?,?,?,?,0)", ("test", "", "one", "通知", "测试来信", 1))
        with subprocess.Popen(["node", str(Path(__file__).with_suffix(".js")),
                               str(args.cycles), str(args.seconds)], cwd=ROOT, env=env,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf8") as proc:
            timeout = threading.Timer(120 + args.seconds + args.cycles // 5, proc.kill)
            timeout.start()
            try:
                for line in proc.stdout:
                    seq, req = json.loads(line)
                    if req.get("op") == "__asset__":
                        name = req["name"]
                        body = (office_scene.urban_css_bundle() if name == "urban_css"
                                else office_scene.urban_js_bundle() if name == "urban_js"
                                else office_scene.css_bundle() if name == "office_css"
                                else office_scene.js_bundle())
                        result = dict(id=seq, data=dict(body=body))
                    else:
                        try:
                            result = dict(id=seq, data=hub.request(req))
                        except Exception as exc:
                            result = dict(id=seq, error=str(exc))
                    proc.stdin.write(json.dumps(result) + "\n")
                    proc.stdin.flush()
                if proc.wait():
                    raise RuntimeError("浏览器交互检查失败")
            finally:
                timeout.cancel()
                if proc.poll() is None:
                    proc.kill()
        states = hub.request(dict(op="jobs"))
        assert len(states) == 1 and states[0]["finished"] and not states[0].get("error"), states
        assert not hub.main.paused
    finally:
        hub.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cycles", type=int, default=300, help="加速前端轮询次数")
    parser.add_argument("--seconds", type=int, default=0, help="额外按正常轮询周期持续运行的秒数")
    args = parser.parse_args()
    if args.cycles < 1 or args.seconds < 0:
        parser.error("轮询次数必须为正，持续时间不能为负")
    root = Path(tempstore.mkdtemp("misc", prefix="orchestra-p12-"))
    try:
        check(root, args)
    finally:
        shutil.rmtree(root)
    print("Orchestra P12 OK")
