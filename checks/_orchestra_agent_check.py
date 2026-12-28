"""原生 Agent 离线检查；仅模拟客户端事件，不启动模型。"""
import json
import shutil
import subprocess
import sys
import threading
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import tempstore
from orchestra import agent_mode, board, bridge, engine, stream
from orchestra.__main__ import Desk
from orchestra.hub import Hub


def reject(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError("应拒绝无效的原生模式请求")


def check_directory(folder):
    (folder / "private.txt").write_text("不要复制", "utf8")
    p = agent_mode.directory(folder, "task", "one")
    assert p.is_absolute() and p.is_relative_to(folder.resolve()) and not list(p.iterdir())
    (p / "result.txt").touch()
    assert agent_mode.directory(folder, "task", "one") == p and (p / "result.txt").exists()
    for task, room in (("other", "one"), ("task", "ONE"), ("task", "CON")):
        assert not list(agent_mode.directory(folder, task, room).iterdir())
    for bad in ("", "..", "a/b", "C:\\temp"):
        reject(agent_mode.directory, folder, bad, "one")
        reject(agent_mode.directory, folder, "task", bad)
    for path in (None, "", "relative", str(folder), str(folder.parent)):
        reject(agent_mode.working_directory, folder, path)
    # 在授权确认前替换任务目录；Windows 普通用户不一定有创建符号链接的权限。
    dst = p.rename(folder / "moved")
    try:
        p.symlink_to(dst, target_is_directory=True)
    except OSError:
        return
    reject(agent_mode.directory, folder, "task", "one")
    reject(agent_mode.working_directory, folder, str(p))


def check_modes(folder):
    agent_mode.validate("codex")
    for provider in ("claude", "demo", "api", "agy", "unknown"):
        reject(agent_mode.validate, provider)
        chat = dict(provider=provider, history=[], agent=False)
        reject(engine.turn, chat, "查看课程", folder / "empty", dict(native_dir=str(folder)))
    with patch.object(engine, "command_path", return_value="codex.exe"):
        basic = engine.command("codex", False, "")
        assert "read-only" in basic and "shell_tool" in basic and "workspace-write" not in basic
        old = engine.command("codex", True, "")
        assert "read-only" in old and "--cd" not in old and "workspace-write" not in old


def check_approval(folder):
    desk = Desk(folder / "desk")
    graph = board.initial()
    graph["profiles"].append(dict(id="local", name="离线", provider="codex", model="offline", instruction=""))
    graph["rooms"][1].update(profile="local", mode="native", bridge=False)
    board.update(desk.folder, graph)
    hub = Hub(desk)

    def client(args, provider, cwd, prompt, timeout, ctx):
        assert provider == "codex" and cwd == expected and str(cwd) == ctx["native_dir"]
        assert args[args.index("--cd") + 1] == str(cwd)
        assert args[args.index("--sandbox") + 1] == "workspace-write"
        assert "--ignore-user-config" in args and "sandbox_workspace_write.network_access=false" in args
        assert not ({"--disable", "--add-dir", "--trust", "danger-full-access"} & set(args))
        assert not any("bypass" in arg for arg in args)
        assert "只进行对话" not in prompt and agent_mode.INSTRUCTIONS in prompt
        assert "request_approval" in ctx["tools"] and "write_file" not in ctx["tools"]
        config = next(a for a in args if a.startswith("mcp_servers.oit.args="))
        channel = Path(json.loads(config.split("=", 1)[1])[-1])
        assert json.loads((channel / "context.json").read_text("utf8"))["tools"] == ctx["tools"]
        if "resume" not in args:
            assert not list(cwd.iterdir())
            (cwd / "result.txt").touch()
            bridge.handle("tools/call", {"name": "get_task_status", "arguments": {}}, channel)
        else:
            assert (cwd / "result.txt").is_file() and args[args.index("resume") + 1] == "offline-session"
        text = json.dumps({"result": "完成"})
        events = [{"type": "thread.started", "thread_id": "offline-session"},
                  {"type": "item.completed", "item": {"type": "agent_message", "text": text}}]
        return subprocess.CompletedProcess(args, 0, "\n".join(map(json.dumps, events)), "")

    try:
        # 同步运行队列，确认拒绝和未审批时均不会启动客户端。
        with patch.object(hub.pool, "submit", side_effect=lambda f, *args: f(*args)), \
                patch.object(engine, "command_path", return_value="codex.exe"), \
                patch.object(engine, "_run_cli", side_effect=AssertionError), \
                patch.object(stream, "run", side_effect=client) as mock:
            for accept in (False, True):
                ident = hub.request(dict(op="queue", source="main", target="one", message="任务",
                                         revision=graph["revision"]))["id"]
                state = desk.states[ident]
                assert state["approval"] and not mock.called, state
                expected = agent_mode.directory(desk.folder, ident, "one")
                assert str(expected) in state["approval"]["detail"]
                hub.request(dict(op="approve", id=ident, approval=state["approval"]["id"], accept=accept))
                state = desk.states[ident]
                if accept:
                    assert state["approval"] and mock.call_count == 1, state
                    hub.request(dict(op="approve", id=ident, approval=state["approval"]["id"], accept=True))
                    state = desk.states[ident]
                assert state["status"] == ("已完成" if accept else "已取消"), state
                assert mock.call_count == (2 if accept else 0)
    finally:
        hub.close()


def check_stream(folder):
    events = [{"type": "item.started", "item": {"type": "command_execution", "command": "private"}},
              {"type": "item.completed", "item": {"type": "file_change", "changes": ["private"]}},
              {"type": "item.started", "item": {"type": "mcp_tool_call", "tool": "progress"}},
              {"type": "agent_message_delta", "delta": "ok"}]
    signals = []
    ctx = dict(native_dir=str(folder), cancel=threading.Event(), delta=signals.append, log=signals.append)
    args = [sys.executable, "-c", "import sys; print(sys.stdin.read())"]
    proc = stream.run(args, "codex", folder, "\n".join(map(json.dumps, events)), 10, ctx)
    assert not proc.returncode and "private" not in proc.stdout
    assert signals == ["原生 · 执行命令", "原生 · 文件变更", "工具 · progress", "ok"]
    ctx["cancel"].set()
    reject(stream.run, args, "codex", folder, "", 10, ctx)


if __name__ == "__main__":
    root = Path(tempstore.mkdtemp("misc", prefix="orchestra-agent-"))
    try:
        check_directory(root)
        check_modes(root)
        check_approval(root)
        check_stream(root)
        print("Orchestra Agent OK")
    finally:
        shutil.rmtree(root)
