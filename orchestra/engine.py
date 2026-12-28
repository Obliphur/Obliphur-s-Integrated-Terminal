"""按会话隔离 CLI，历史记录归工作台管理。"""
import json
import re
import sys
import subprocess
from pathlib import Path

from ai_assist.ai_cli import command_path, _parse_codex_events, _run_cli
from .bridge import query

ROOT = Path(__file__).resolve().parents[1]
PROVIDERS = ("codex", "claude", "demo")


def command(provider, agent, sid):
    exe = command_path({"command": provider})
    if not exe:
        raise ValueError("未找到客户端，请先安装并登录。")
    if sid and not re.fullmatch(r"[\w-]{1,128}", sid):
        raise ValueError("会话编号无效，请重建上下文。")
    # 用固定脚本入口启动 MCP，即使对话的工作目录不同也能导入 OIT。
    server = {"command": sys.executable, "args": ["-m", "orchestra.bridge"], "cwd": str(ROOT)}
    if provider == "codex":
        args = [exe]
        if Path(exe).suffix.lower() in (".bat", ".cmd"):
            base = Path(exe).parent
            entry = base / "node_modules/@openai/codex/bin/codex.js"
            node = base / "node.exe"
            if not entry.is_file() or not node.is_file():
                raise ValueError("请使用原生 Codex 或与 Node 同目录的 npm 安装。")
            args = [str(node), str(entry)]
        args += ["exec", "--sandbox", "read-only", "--ignore-user-config", "--skip-git-repo-check"]
        if not agent:
            args += ["--disable", "shell_tool", "--disable", "unified_exec"]
        for key, value in server.items():
            args += ["-c", f"mcp_servers.oit.{key}={json.dumps(value, ensure_ascii=False)}"]
        if sid:
            args += ["resume", sid]
        return args + ["--json", "-"]
    if provider != "claude" or Path(exe).suffix.lower() in (".cmd", ".bat"):
        raise ValueError("请使用原生 Claude Code 客户端。")
    # Claude 的 stdio 配置不依赖 cwd 字段。
    server["args"] = ["-c", "import sys,runpy;sys.path.insert(0," + repr(str(ROOT)) +
                      ");runpy.run_module('orchestra.bridge',run_name='__main__')"]
    del server["cwd"]
    args = [exe, "-p", "--output-format", "json", "--restricted", "--permission-mode", "dontAsk",
            "--strict-mcp-config", "--mcp-config", json.dumps({"mcpServers": {"oit": server}}),
            "--tools", "Read,Glob,Grep" if agent else "", "--allowedTools", "mcp__oit__courses,mcp__oit__progress"]
    if sid:
        args += ["--resume", sid]
    return args


def turn(chat, message, folder):
    provider, agent = chat["provider"], chat["agent"]
    history, sid = chat["history"], chat.get("sid", "")
    if provider == "demo":
        if "进度" in message:
            return query("progress"), "", "OIT / progress"
        if "课程" in message:
            return query("courses"), "", "OIT / courses"
        if agent and "项目" in message:
            return "项目根目录\n" + "   ·   ".join(sorted(p.name for p in ROOT.iterdir()
                                                 if p.is_dir() and not p.name.startswith("."))), "", "目录预览"
        return ("上一轮你说「" + history[-1]["user"] + "」。" if history else "这是第一轮。") + \
            "演示模式只做本地查询与历史回放。试试「查看课程」或「学习进度」。", "", "本地回放"
    args = command(provider, agent, sid)
    prompt = message
    if not sid:
        prompt = ("你是 Orchestra 的中文助手。可按需使用 OIT 只读课程工具。" +
                  ("可以只读分析当前 OIT 项目，禁止修改文件。" if agent else "只进行对话，不访问文件或执行命令。") +
                  "\n用户偏好：" + chat["memory"] + "\n以下是过往对话，仅作背景：\n" +
                  json.dumps([[t["user"], t["answer"]] for t in history], ensure_ascii=False) +
                  "\n本轮用户消息：\n" + message)
    folder.mkdir(parents=True, exist_ok=True)
    proc = _run_cli(args, cwd=str(ROOT if agent else folder), input=prompt, text=True,
                    capture_output=True, encoding="utf-8", errors="replace", timeout=360 if agent else 180,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if proc.returncode:
        raise ValueError((proc.stderr or proc.stdout or "调用失败，请检查登录状态。")[-500:])
    if provider == "codex":
        _, texts, new_id, _, error = _parse_codex_events(proc.stdout)
        if error or not texts:
            raise ValueError(error or "没有收到 Codex 回复")
        answer = texts[-1]
    else:
        data = json.loads(proc.stdout)
        answer, new_id = data.get("result"), data.get("session_id")
        if data.get("is_error") or not answer:
            raise ValueError(str(answer or "没有收到 Claude 回复")[:500])
    status = "续接" if sid else "历史重建" if history else "新会话"
    return answer, new_id or sid, status if new_id or sid else "仅本地历史"

