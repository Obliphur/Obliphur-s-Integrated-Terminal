"""Orchestra 离线回归，不调用付费模型。"""
import json
import shutil
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import tempstore
from orchestra.__main__ import Desk, Handler
from io import BytesIO
from types import SimpleNamespace


def check(folder):
    desk = Desk(folder)
    desk.available = ["codex", "claude", "demo"]
    req = dict(op="send", provider="demo", agent=False, memory="", message="查看课程")
    first = desk.request(req)
    assert "音乐" in first["history"][0]["answer"]
    assert Desk(folder).request(dict(op="get", id=first["id"])) == first
    req.update(id=first["id"], provider="codex", message="第一句")
    events = '\n'.join(json.dumps(e) for e in [
        {"type": "thread.started", "thread_id": "test-123"},
        {"type": "item.completed", "item": {"type": "agent_message", "text": "收到"}}])
    with patch("orchestra.engine.command_path", side_effect=lambda p: p["command"]+".exe"), \
            patch("orchestra.engine._run_cli", return_value=subprocess.CompletedProcess([], 0, events)) as run:
        assert desk.request(req)["sid"] == "test-123"
        assert "查看课程" in run.call_args.kwargs["input"]
        assert "shell_tool" in run.call_args.args[0]
        req.update(message="第二句")
        desk.request(req)
        assert "resume" in run.call_args.args[0] and run.call_args.kwargs["input"] == "第二句"
        req.update(agent=True)
        desk.request(req)
        assert "resume" not in run.call_args.args[0] and "shell_tool" not in run.call_args.args[0]
        assert "第一句" in run.call_args.kwargs["input"]
        req.update(provider="claude")
        run.return_value = subprocess.CompletedProcess([], 0, '{"result":"ok","session_id":"s1"}')
        desk.request(req)
        assert "--resume" not in run.call_args.args[0]
        desk.request(req)
        assert "--resume" in run.call_args.args[0]
        req.update(memory="中文")
        desk.request(req)
        assert "--resume" not in run.call_args.args[0]
        before = desk.load(req["id"])
        run.return_value = subprocess.CompletedProcess([], 1, "", "失败")
        try:
            desk.request(req)
            raise AssertionError("应返回失败")
        except ValueError:
            assert desk.load(req["id"]) == before and not desk.busy
    desk.request(dict(op="delete", id=req["id"]))
    assert not desk.request(dict(op="list"))["rows"]


def check_http(folder):
    server = SimpleNamespace(host="127.0.0.1:7777", token="test", desk=Desk(folder))
    for method, token, status in (("GET", "", 200), ("POST", "", 403), ("POST", "test", 200)):
        path = "/" if method == "GET" else "/api"
        body = b'{"op":"list"}'
        headers = (f"{method} {path} HTTP/1.0\r\nHost: {server.host}\r\nOrigin: http://{server.host}\r\n"
                   f"X-Orchestra: {token}\r\nContent-Length: {len(body)}\r\n\r\n")
        response = BytesIO()
        connection = SimpleNamespace(makefile=lambda *a: BytesIO(headers.encode() + body),
                                     sendall=response.write)
        with patch.object(Handler, "log_message"):
            Handler(connection, ("127.0.0.1", 1), server)
        assert response.getvalue().startswith(f"HTTP/1.0 {status} ".encode())


def check_mcp():
    calls = [("initialize", {}), ("tools/list", {}), ("tools/call", {"name": "courses"})]
    lines = [json.dumps(dict(jsonrpc="2.0", id=i, method=m, params=p)) for i, (m, p) in enumerate(calls)]
    result = subprocess.run([sys.executable, "-m", "orchestra.bridge"], input="\n".join(lines),
                            text=True, capture_output=True, check=True, cwd=Path(__file__).resolve().parents[1])
    init, listing, reply = [json.loads(line)["result"] for line in result.stdout.splitlines()]
    assert "tools" in init["capabilities"] and len(listing["tools"]) == 2
    assert "音乐" in reply["content"][0]["text"]


if __name__ == "__main__":
    directory = Path(tempstore.mkdtemp("misc", prefix="orchestra-check-"))
    try:
        check(directory)
        check_http(directory)
        check_mcp()
        print("Orchestra OK")
    finally:
        shutil.rmtree(directory)

