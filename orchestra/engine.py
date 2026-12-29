"""按会话隔离 CLI，历史记录归工作台管理。"""
import json
import re
import sys
import subprocess
from pathlib import Path

from ai_assist.ai_cli import command_path, _parse_codex_events, _run_cli
from . import agent_mode
from .bridge import query
from .native import declarations, native_call

ROOT = Path(__file__).resolve().parents[1]
PROVIDERS = ("codex", "claude", "demo")


def command(provider, agent, sid, model="", profile=None, bridge=True, channel=None, *, native_dir=None):
    if native_dir is not None:
        agent_mode.validate(provider)
    profile = profile or {}
    exe = command_path({"command": profile.get("command") or provider})
    if not exe:
        raise ValueError("未找到客户端，请先安装并登录。")
    if Path(exe).suffix.lower()=='.ps1':
        raise ValueError('请使用原生客户端，或选择 Codex 的 .cmd 入口')
    if sid and not re.fullmatch(r"[\w-]{1,128}", sid):
        raise ValueError("会话编号无效，请重建上下文。")
    # 用固定脚本入口启动 MCP，即使对话的工作目录不同也能导入 OIT。
    interpreter = Path(sys.executable)
    if interpreter.name.lower()=="pythonw.exe":
        interpreter = interpreter.with_name("python.exe")
    server = {"command": str(interpreter), "args": ["-m", "orchestra.bridge"], "cwd": str(ROOT)}
    if channel:
        server["args"].append(str(channel))
    if provider == "codex":
        args = [exe]
        if Path(exe).suffix.lower() in (".bat", ".cmd"):
            base = Path(exe).parent
            entry = base / "node_modules/@openai/codex/bin/codex.js"
            node = base / "node.exe"
            if not node.is_file():
                node = Path(command_path({'command':'node.exe'}) or '')
            if not entry.is_file() or not node.is_file():
                raise ValueError("请使用原生 Codex，或检查 npm 安装与 Node 路径。")
            args = [str(node), str(entry)]
        args += ["exec", "--ignore-user-config", "--skip-git-repo-check"]
        if native_dir is not None:
            if Path(exe).stem.lower() != "codex" or (model and model.startswith("-")) or sid.startswith("-"):
                raise ValueError("原生 Agent 的 Codex 客户端或参数无效")
            args += agent_mode.codex_options(native_dir)
        else:
            args += ["--sandbox", "read-only"]
            if not agent:
                args += ["--disable", "shell_tool", "--disable", "unified_exec"]
        for key, value in (server.items() if bridge or channel else []):
            args += ["-c", f"mcp_servers.oit.{key}={json.dumps(value, ensure_ascii=False)}"]
        if profile.get("effort") in ("low", "medium", "high", "xhigh"):
            args += ["-c", "model_reasoning_effort=" + json.dumps(profile["effort"])]
        if model:
            args += ["--model", model]
        if sid:
            args += ["resume", sid]
        return args + ["--json", "-"]
    if provider != "claude" or Path(exe).suffix.lower() in (".cmd", ".bat"):
        raise ValueError("请使用原生 Claude Code 客户端。")
    # Claude 的 stdio 配置不依赖 cwd 字段。
    server["args"] = ["-c", "import sys,runpy;sys.path.insert(0," + repr(str(ROOT)) +
                      ");runpy.run_module('orchestra.bridge',run_name='__main__')"]
    if channel:
        server["args"].append(str(channel))
    del server["cwd"]
    args = [exe, "-p", "--output-format", "json", "--restricted", "--permission-mode", "dontAsk",
            "--strict-mcp-config", "--mcp-config", json.dumps({"mcpServers": {"oit": server} if bridge or channel else {}}),
            "--tools", "Read,Glob,Grep" if agent else "", "--allowedTools", "mcp__oit"]
    if profile.get("effort") in ("low", "medium", "high", "max"):
        args += ["--effort", profile["effort"]]
    if model:
        args += ["--model", model]
    if sid:
        args += ["--resume", sid]
    return args


def preflight(provider, profile, images=False):
    if provider not in ('codex','claude','agy'):
        return ''
    exe = command_path({'command':profile.get('command') or provider})
    if not exe:
        raise ValueError(f'未找到客户端 {provider}，请在共享配置填写可执行文件路径')
    if provider=='agy' and Path(exe).suffix.lower() in ('.bat','.cmd','.ps1'):
        raise ValueError('请使用原生 Antigravity 可执行文件，以免多行输入被截断')
    if images and provider!='codex':
        raise ValueError('该客户端暂不支持图片，请使用 Codex 或视觉 API')
    if provider!='agy':
        command(provider,False,'',profile=profile,bridge=False)
    return exe


def _agy_prompt(command, prompt, steps, background):
    """按 Windows 实际转义长度缩减历史和工具输出，完整保留任务、协议和原始台账。"""
    def fits(text):
        return len(subprocess.list2cmdline([command, '-p', text]).encode('utf-16-le')) <= 62000

    if fits(prompt):
        return prompt
    if background:
        prompt = prompt.replace(background, '（历史已省略）', 1)
        if fits(prompt):
            return prompt
    if steps and steps in prompt:
        head, _, suffix = prompt.rpartition(steps)
        prefix = head + '（工具输出已节选，可用 read_file 的 start_line、end_line 按行补读，从 1 开始）\n'
        # 批量只读结果有多层 JSON 转义，分别保留每项的路径与首尾。
        rows = steps.split('\n')
        parts = [rows[-1]]
        try:
            tool, _, data = json.loads(rows[-1])
            if tool == 'batch_readonly':
                items = json.loads(data)
                if isinstance(items, list) and items and all(isinstance(i, dict) for i in items):
                    parts = [str(i.get('tool')) + ' ' + json.dumps(i.get('args'), ensure_ascii=False)
                             + '\n' + str(i.get('output', i.get('error', ''))) for i in items]
        except (ValueError, TypeError, IndexError):
            pass

        def excerpt(size):
            def clip(text):
                return text if len(text) <= size else text[:size*2//3] + '\n…\n' + text[-(size//3):]
            return prefix + '\n'.join(clip(p) for p in parts) + suffix

        low, high = 96, max(map(len, parts))
        if fits(excerpt(low)):
            while low < high:
                mid = (low + high + 1) // 2
                if fits(excerpt(mid)):
                    low = mid
                else:
                    high = mid - 1
            recent = excerpt(low)
            for row in reversed(rows[:-1]):
                candidate = prefix + row + '\n' + recent[len(prefix):]
                if not fits(candidate):
                    break
                recent = candidate
            return recent
    raise ValueError('Antigravity 命令行过长，请缩短任务或附件，或切换 API')


def turn(chat, message, folder, ctx=None):
    from . import protocol
    if ctx is None:
        ctx = {}
    provider, agent = chat["provider"], chat["agent"]
    history, sid = chat["history"], chat.get("sid", "")
    if provider=='agy':
        sid=ctx.get('store',{}).get('room',{}).get('id','')
    native_dir = None
    if "native_dir" in ctx:
        agent_mode.validate(provider)
        native_dir = agent_mode.working_directory(folder.parent, ctx["native_dir"])
    if provider=='agy' and not ctx.get('authorized_cli'):
        raise ValueError('Antigravity 需要前台授权，请为后台任务选择受控客户端或 API')
    if provider == "demo":
        if "进度" in message and "progress" in ctx.get("tools", {"progress":""}):
            return query("progress"), "", "OIT / progress"
        if "课程" in message and "courses" in ctx.get("tools", {"courses":""}):
            return query("courses"), "", "OIT / courses"
        if agent and "项目" in message:
            return "项目根目录\n" + "   ·   ".join(sorted(p.name for p in ROOT.iterdir()
                                                 if p.is_dir() and not p.name.startswith("."))), "", "目录预览"
        return ("上一轮你说「" + history[-1]["user"] + "」。" if history else "这是第一轮。") + \
            "演示模式只做本地查询与历史回放。试试「查看课程」或「学习进度」。", "", "本地回放"
    cfg = ctx.get("profile", {})
    timeout = ctx.get("timeout", 360 if agent or native_dir else 180)
    if ctx and "policy" in ctx:
        message = protocol.prompt(ctx) + "\n本轮消息：\n" + message
    if native_dir:
        message = agent_mode.INSTRUCTIONS + "\n" + message
    if sid:
        pending = [[t.get("sender",""), t["user"], t.get("document","")] for t in history if t.get("pending")]
        if pending:
            message = "此前仅供参考的通知：" + json.dumps(pending, ensure_ascii=False) + "\n" + message
    prompt = message
    background = ''
    if not sid:
        role = "你是 Orchestra 的中文助手。"
        if not native_dir:
            if ctx.get('bridge',True):
                role += "可按需使用 OIT 只读课程工具。"
            if 'run_program' in ctx.get('tools', {}):
                role += "只使用本轮列出的工具。已获 L5，允许通过宿主工具读写本机文件及运行与任务相关的程序。"
            elif ctx.get('tools'):
                role += "只使用本轮列出的工具。文件操作仅限宿主明确授权的目录，禁止自行执行命令。"
            else:
                role += "可以只读分析当前 OIT 项目，禁止修改文件。" if agent else "只进行对话，不访问文件或执行命令。"
        background = "\n以下是过往对话，仅作背景：\n" + json.dumps([[t.get("sender", ""), t["user"], t.get("document",""), t.get("answer") or t.get("result", "")]
                                 for t in history], ensure_ascii=False)
        prompt = (role + "\n用户偏好：" + chat["memory"] +
                  background + "\n本轮用户消息：\n" + message)
    ctx['meter_prompt'] = prompt
    images = ctx.get("images", [])
    if provider in ("api", "agy"):
        import ai_assist as ai
        if provider == "agy" and (agent or images):
            raise ValueError("Antigravity 当前仅接入文字对话")
        ai.check_profile(cfg)
        cfg = dict(cfg)
        if provider == "agy":
            cfg['command'] = ctx['authorized_cli']
            if sys.platform == 'win32':
                prompt = _agy_prompt(cfg['command'], prompt, ctx.get('step_text'), background)
                ctx['meter_prompt'] = prompt
            cfg.update(_session_store=ctx.setdefault("store", {}), _session_key="room")
        elif ctx.get("tools") and ctx.get('tool_protocol')!='json' and not ctx.get('json_fallback'):
            cfg["_native_adapter"] = (declarations(ctx["tools"],cfg["protocol"]), native_call)
        content = prompt
        if images:
            content = []
            for data, mime in images:
                content.extend(ai.image_content(cfg, data, mime, "")[:-1])
            content.append({"text": prompt} if cfg["protocol"] == "gemini" else {"type": "text", "text": prompt})
        # API 使用本地历史，订阅客户端由 OIT 维护自己的续接标识。
        cfg['_usage_sink'] = ctx['usage_events'] = []
        try:
            answer = ai.chat_messages(cfg, "使用中文，按本轮通信协议输出。",
                                      [{"role": "user", "content": content}], timeout=timeout,
                                      on_delta=ctx.get("delta"))
        except ai.AIError as exc:
            msg=str(exc).lower()
            if (ctx.get('tool_protocol')=='native' or "_native_adapter" not in cfg or exc.kind!="http"
                    or not any(code in msg for code in ('400','422'))
                    or not any(word in msg for word in ('tool','function','工具','函数'))):
                raise
            cfg.pop("_native_adapter")
            ctx['json_fallback']=True
            answer = ai.chat_messages(cfg, "仅返回本轮约定的 JSON。",
                                      [{"role":"user", "content":content}], timeout=timeout,
                                      on_delta=ctx.get("delta"))
        if ctx['usage_events']:
            ctx['usage'] = ctx['usage_events'][-1]
        if provider=='agy':
            return answer,ctx['store'].get('room',{}).get('id',''),'Antigravity'
        return answer, "", "API"
    if native_dir:
        cwd = native_dir
    else:
        folder.mkdir(parents=True, exist_ok=True)
        cwd = ctx.get("cwd", ROOT) if agent else folder
    import contextlib
    with contextlib.ExitStack() as cleanup:
        import tempstore
        import shutil
        channel = None
        if ctx.get("tools"):
            channel = Path(tempstore.mkdtemp("misc",prefix="orchestra-mcp-"))
            cleanup.callback(shutil.rmtree, channel, ignore_errors=True)
            (channel/"context.json").write_text(json.dumps(dict(tools=ctx["tools"], info=ctx["info"])), "utf8")
        args = command(provider, agent, sid, chat.get("model", ""), cfg, ctx.get("bridge", True), channel,
                       native_dir=native_dir)
        if images:
            if provider != "codex":
                raise ValueError("该客户端暂不支持图片，请使用 Codex 或视觉 API")
            temp = Path(tempstore.mkdtemp("misc", prefix="orchestra-img-"))
            cleanup.callback(shutil.rmtree, temp, ignore_errors=True)
            for i, (data, mime) in enumerate(images):
                path = temp / (str(i) + "." + mime.split("/")[-1])
                path.write_bytes(data)
                args[-1:-1] = ["-i", str(path)]
        if ctx.get("cancel") is not None:
            from .stream import run
            proc = run(args, provider, cwd, prompt, timeout, ctx)
        else:
            proc = _run_cli(args, cwd=str(cwd), input=prompt, text=True,
                            capture_output=True, encoding="utf-8", errors="replace", timeout=timeout,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        requested = (channel/"action.json").read_text("utf8") if channel and (channel/"action.json").exists() else ""
    if provider == "codex":
        _, texts, new_id, ctx['usage'], error = _parse_codex_events(proc.stdout)
    else:
        try:
            data = json.loads(proc.stdout.strip() or "{}")
        except ValueError:
            if not proc.returncode:
                raise
            data = {}
        if isinstance(data, dict):
            ctx['usage'] = data.get('usage') or data.get('usageMetadata') or {}
    if proc.returncode:
        raise ValueError((proc.stderr or proc.stdout or "调用失败，请检查登录状态。")[-500:])
    if provider == "codex":
        if error or not texts:
            raise ValueError(error or "没有收到 Codex 回复")
        answer = texts[-1]
    else:
        answer, new_id = data.get("result"), data.get("session_id")
        if data.get("is_error") or not answer:
            raise ValueError(str(answer or "没有收到 Claude 回复")[:500])
    status = "续接" if sid else "历史重建" if history else "新会话"
    return requested or answer, new_id or sid, status if new_id or sid else "仅本地历史"
