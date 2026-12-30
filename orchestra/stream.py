"""只展示客户端公开的答复文本，工具参数和思考过程不进入预览。"""
import json
import os
import re
import subprocess
import threading
import time
from .engine import _run_cli


def preview(raw):
    raw = raw.lstrip()
    if not raw.startswith("{"):
        return "" if raw.startswith(chr(96)) else raw[-4000:]
    m = re.match(r'^\{\s*"(?:reply|confirm)"\s*:\s*"', raw)
    if not m:
        return ""
    text = raw[m.end():]
    try:
        return json.JSONDecoder().raw_decode('"' + text)[0][-4000:]
    except ValueError:
        return text.rstrip("\\").replace("\\n", "\n")[-4000:]


def run(args, provider, cwd, prompt, timeout, ctx):
    """并行排空两个管道，避免大附件或长输出堵住子进程。"""
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    original = args
    native = "native_dir" in ctx
    if ctx["cancel"].is_set():
        raise ValueError("已取消")
    if provider=="claude":
        args = list(args)
        args[args.index("--output-format")+1] = "stream-json"
        args.extend(["--verbose","--include-partial-messages"])
    try:
        proc = subprocess.Popen(args, cwd=str(cwd), creationflags=flags, stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                encoding="utf8", errors="replace")
    except OSError as exc:
        if getattr(exc, "winerror", None) != 649:
            raise
        if native:
            raise ValueError("原生 Agent 无法直接启动 Codex，不能切换到不支持取消的执行方式。") from exc
        return _run_cli(original, cwd=str(cwd), _cli_timing=ctx.get('_cli_timing'), capture_output=True, text=True, encoding="utf8",
                        errors="replace", timeout=timeout, input=prompt, creationflags=flags)
    if '_cli_timing' in ctx:
        ctx['_cli_timing']['spawned'] = time.monotonic()
    out, err = [], []
    def write():
        try:
            with proc.stdin:
                proc.stdin.write(prompt)
        except OSError:
            pass

    def read():
        with proc.stdout:
            for line in proc.stdout:
                try:
                    event = json.loads(line)
                    if provider == "codex":
                        item = event.get("item") or {}
                        kind = item.get("type")
                        if native and kind in ("command_execution", "file_change"):
                            # 不收集命令、标准输出或差异内容，只报告操作类型。
                            if ctx.get("log"):
                                if kind == "command_execution" and event.get("type") == "item.started":
                                    ctx["log"]("原生 · 执行命令")
                                elif kind == "file_change" and event.get("type") == "item.completed":
                                    ctx["log"]("原生 · 文件变更")
                            continue
                        out.append(line)
                        if event.get("type") in ("response.output_text.delta", "agent_message_delta") and ctx.get("delta"):
                            ctx["delta"](event.get("delta", ""))
                        if event.get("type") == "item.started" and kind == "mcp_tool_call" and ctx.get("log"):
                            ctx["log"]("工具 · " + str(item.get("tool", "")))
                    elif event.get("type")=="result":
                        out[:] = [line]
                    elif event.get("type")=="stream_event":
                        delta = event.get("event",{}).get("delta",{})
                        if delta.get("type")=="text_delta" and ctx.get("delta"):
                            ctx["delta"](delta.get("text", ""))
                except (ValueError, AttributeError, KeyError):
                    continue

    with proc, proc.stderr:
        workers = [threading.Thread(target=f,daemon=True) for f in (write, read, lambda:err.extend(proc.stderr))]
        for t in workers:
            t.start()
        end = time.monotonic() + timeout
        while proc.poll() is None:
            if ctx["cancel"].wait(.15) or time.monotonic() >= end:
                if native and os.name == "nt":
                    # npm 入口是 Node 父进程，单独结束它会留下仍在操作文件的客户端。
                    try:
                        kill = os.path.join(os.environ["SystemRoot"], "System32", "taskkill.exe")
                        subprocess.run([kill, "/PID", str(proc.pid), "/T", "/F"],
                                       capture_output=True, timeout=5, creationflags=flags)
                    except (KeyError, OSError, subprocess.TimeoutExpired):
                        pass
                proc.kill()
                raise ValueError("已取消" if ctx["cancel"].is_set() else "客户端调用超时")
        for t in workers:
            t.join(2)
    return subprocess.CompletedProcess(args,proc.returncode,"".join(out),"".join(err))
