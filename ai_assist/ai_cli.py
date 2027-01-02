"""订阅客户端本地 CLI 适配器.

CLI 会话保存会话标识与历史校验摘要；OIT 的可见聊天仍由 comm 自己存档。
仅在历史分支一致时续接，失效后使用调用方的干净历史重建。
"""

import base64
import errno
import hashlib
import json
import os
import re
import shutil
import subprocess
import time
import threading

import tempstore
from . import call_trace
from .ai_common import AIError, CLI_PROVIDERS, PROVIDERS
from . import session_guard

_MIME_EXT = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/webp": ".webp",
    "image/gif": ".gif",
}


def _save_cli_image(b64_data: str, mime: str, image_dir_holder: list, image_paths: list) -> str:
    try:
        raw = base64.b64decode(b64_data)
    except (ValueError, TypeError):
        return ""
    if not raw:
        return ""
    if not image_dir_holder:
        image_dir_holder.append(tempstore.mkdtemp("misc", prefix="cli-img-"))
    ext = _MIME_EXT.get(str(mime or "").lower(), ".png")
    path = os.path.join(image_dir_holder[0], f"img_{len(image_paths) + 1}{ext}")
    with open(path, "wb") as stream:
        stream.write(raw)
    image_paths.append(path)
    return path


def _flatten_content(content, image_dir_holder: list, image_paths: list) -> str:
    """将多模态 content 转为 CLI 可读文本，并把 base64 图片落盘为临时文件避免命令行超长。"""
    if isinstance(content, str):
        return content.strip()
    if not isinstance(content, list):
        return str(content or "").strip()
    texts, local_imgs = [], []
    for part in content:
        if isinstance(part, str):
            if part.strip():
                texts.append(part.strip())
            continue
        if not isinstance(part, dict):
            continue
        if part.get("type") == "text" and part.get("text"):
            texts.append(str(part["text"]).strip())
        elif "text" in part and part.get("text"):
            texts.append(str(part["text"]).strip())
        elif part.get("type") == "image" and isinstance(part.get("source"), dict):
            src = part["source"]
            if src.get("data"):
                saved = _save_cli_image(src["data"], src.get("media_type", ""), image_dir_holder, image_paths)
                if saved:
                    local_imgs.append(saved)
        elif isinstance(part.get("inlineData"), dict) and part["inlineData"].get("data"):
            inline = part["inlineData"]
            saved = _save_cli_image(inline["data"], inline.get("mimeType", ""), image_dir_holder, image_paths)
            if saved:
                local_imgs.append(saved)
        elif part.get("type") == "image_url" and isinstance(part.get("image_url"), dict):
            url = str(part["image_url"].get("url") or "")
            if url.startswith("data:") and ";base64," in url:
                header, b64_data = url.split(";base64,", 1)
                mime = header[5:]
                saved = _save_cli_image(b64_data, mime, image_dir_holder, image_paths)
                if saved:
                    local_imgs.append(saved)
    if local_imgs:
        texts.append(
            "[附带本地图片文件，请先调用只读文件读取工具查看图片内容后再完成任务"
            "（除读取这些图片外不调用其他工具）: " + ", ".join(local_imgs) + "]"
        )
    return "\n\n".join(t for t in texts if t).strip()


_HELP = {}
_HELP_PROBES = {}
_HELP_LOCK = threading.Lock()
_CMD_CACHE: dict[str, tuple[float, str]] = {}
_CMD_CACHE_LOCK = threading.Lock()
_CMD_CACHE_TTL = 5.0
_PS_CLI_BRIDGE = (
    "$ProgressPreference='SilentlyContinue';"
    "$psi=New-Object System.Diagnostics.ProcessStartInfo;"
    "$psi.FileName=$env:OIT_CLI_EXE;"
    "$psi.Arguments=$env:OIT_CLI_ARGS;"
    "$psi.UseShellExecute=$false;"
    "$psi.CreateNoWindow=$true;"
    "if($env:OIT_CLI_CWD){$psi.WorkingDirectory=$env:OIT_CLI_CWD};"
    "if($env:OIT_CLI_CAPTURE -eq '1'){"
    "$psi.RedirectStandardOutput=$true;$psi.RedirectStandardError=$true;"
    "$psi.StandardOutputEncoding=[Text.Encoding]::UTF8;$psi.StandardErrorEncoding=[Text.Encoding]::UTF8;"
    "[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)};"
    "$pr=[System.Diagnostics.Process]::Start($psi);"
    "if($psi.RedirectStandardOutput){"
    "$outTask=$pr.StandardOutput.ReadToEndAsync();$errTask=$pr.StandardError.ReadToEndAsync();"
    "[Console]::Out.Write($outTask.Result);[Console]::Error.Write($errTask.Result)};"
    "$pr.WaitForExit();"
    "exit $pr.ExitCode"
)


def clear_command_cache() -> None:
    """清空 Windows 回退定位缓存，用于新安装或卸载 CLI 后立即重新检测。"""
    with _CMD_CACHE_LOCK:
        _CMD_CACHE.clear()
    with _HELP_LOCK:
        _HELP.clear()


def _windows_search_path() -> str:
    """合并当前进程 PATH、注册表最新用户/系统 PATH 以及常见 CLI 安装目录。"""
    if os.name != "nt":
        return ""
    raw_entries: list[str] = []
    cur_path = os.environ.get("PATH", "")
    if cur_path:
        raw_entries.extend(cur_path.split(os.pathsep))
    try:
        import winreg
        for root, subkey in (
            (winreg.HKEY_CURRENT_USER, r"Environment"),
            (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
        ):
            try:
                with winreg.OpenKey(root, subkey) as key:
                    val, _ = winreg.QueryValueEx(key, "Path")
            except OSError:
                continue
            if val:
                raw_entries.extend(os.path.expandvars(str(val)).split(os.pathsep))
    except ImportError:
        pass
    local_app = os.environ.get("LOCALAPPDATA", "")
    app_data = os.environ.get("APPDATA", "")
    user_profile = os.environ.get("USERPROFILE", "")
    if local_app:
        raw_entries.append(os.path.join(local_app, "agy", "bin"))
    if app_data:
        raw_entries.append(os.path.join(app_data, "Antigravity", "bin"))
        raw_entries.append(os.path.join(app_data, "npm"))
    if user_profile:
        raw_entries.append(os.path.join(user_profile, ".local", "bin"))
    seen: set[str] = set()
    merged: list[str] = []
    for item in raw_entries:
        entry = item.strip().strip('"')
        if not entry:
            continue
        norm = os.path.normcase(os.path.normpath(entry))
        if norm in seen:
            continue
        seen.add(norm)
        merged.append(entry)
    return os.pathsep.join(merged)


def _pick_windows_candidate(lines: list[str]) -> str:
    """按 PATHEXT 优先级从 where.exe 输出中选择 Windows 可执行文件。"""
    cleaned: list[str] = []
    for line in lines:
        item = line.strip().strip('"')
        if item:
            cleaned.append(item)
    if not cleaned:
        return ""
    pathext_raw = os.environ.get("PATHEXT") or ".COM;.EXE;.BAT;.CMD"
    exts = [e.strip().lower() for e in pathext_raw.split(";") if e.strip()]
    for ext in exts:
        for item in cleaned:
            if item.lower().endswith(ext):
                return item
    return cleaned[0]


def _where_windows(command: str, search_path: str) -> str:
    """通过非打包的系统工具 where.exe 定位 CLI，绕过 Store Python 文件虚拟化。"""
    if os.name != "nt":
        return ""
    if os.path.isabs(command):
        dirname, basename = os.path.split(command)
        if not dirname or not basename:
            return ""
        args = ["where.exe", f"{dirname}:{basename}"]
        env = None
    else:
        args = ["where.exe", command]
        env = {**os.environ, "PATH": search_path} if search_path else None
    # 商店版 Python 可能只能靠 where.exe 定位。一次超时不能等同于卸载，
    # 只重试本地路径查询，不重放模型请求；明确未找到时仍直接返回。
    for attempt in range(2):
        try:
            proc = subprocess.run(
                args, capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=3, stdin=subprocess.DEVNULL, env=env,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            break
        except subprocess.TimeoutExpired:
            if attempt:
                raise
        except OSError:
            return ""
    if proc.returncode != 0:
        return ""
    return _pick_windows_candidate((proc.stdout or "").splitlines())


def _run_cli(args: list[str], **run_kwargs):
    """执行本地 CLI；在 Store Python 触发 WinError 649 时经 PowerShell ProcessStartInfo 桥接。"""
    if os.name == "nt":
        run_kwargs = dict(run_kwargs)
        run_kwargs.setdefault("creationflags", getattr(subprocess, "CREATE_NO_WINDOW", 0))
    timing = run_kwargs.pop('_cli_timing', None)
    try:
        if timing is not None:
            # 仅对需要分段诊断的捕获式调用拆开启动与等待，异常时仍终止并回收进程。
            options = dict(run_kwargs)
            timeout = options.pop('timeout')
            data = options.pop('input', None)
            if data is not None:
                options['stdin'] = subprocess.PIPE
            options.pop('capture_output')
            with subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **options) as proc:
                timing['spawned'] = time.monotonic()
                try:
                    stdout, stderr = proc.communicate(data, timeout=timeout)
                except BaseException:
                    proc.kill()
                    proc.communicate()
                    raise
                return subprocess.CompletedProcess(args, proc.returncode, stdout, stderr)
        return subprocess.run(args, **run_kwargs)
    except OSError as exc:
        if os.name != "nt" or getattr(exc, "winerror", None) != 649:
            raise
        env = dict(run_kwargs.get("env") or os.environ)
        env["OIT_CLI_CAPTURE"] = "1" if os.path.splitext(os.path.basename(args[0]))[0].lower()=="agy" else "0"
        env["OIT_CLI_EXE"] = args[0]
        env["OIT_CLI_ARGS"] = subprocess.list2cmdline(args[1:])
        cwd = run_kwargs.get("cwd")
        if cwd:
            env["OIT_CLI_CWD"] = str(cwd)
        else:
            env.pop("OIT_CLI_CWD", None)
        ps_kwargs = dict(run_kwargs)
        ps_kwargs["env"] = env
        ps_kwargs.pop("cwd", None)
        if os.name == "nt":
            ps_kwargs.setdefault("creationflags", getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", _PS_CLI_BRIDGE],
            **ps_kwargs,
        )


def _profile_cli_key(profile: dict) -> str:
    """返回配置显式声明的 CLI 预设键（antigravity / codex / claude_code），未声明时返回空串。"""
    for field in ("provider", "preset"):
        val = str((profile or {}).get(field) or "").strip().lower()
        if val in CLI_PROVIDERS:
            return val
    return ""


def _effective_command(profile: dict) -> str:
    """返回与预设一致的 CLI 命令名或自定义路径，自动修正切换预设后残留的旧客户端命令。"""
    profile = profile or {}
    command = str(profile.get("command") or "").strip()
    cli_key = _profile_cli_key(profile)
    if cli_key:
        expected = str(PROVIDERS[cli_key].get("command") or "").strip()
        if not command:
            return expected
        stem = os.path.splitext(os.path.basename(command))[0].lower()
        other_cmds = {
            str(PROVIDERS[k].get("command") or "").strip().lower()
            for k in CLI_PROVIDERS
            if k != cli_key
        }
        if stem in other_cmds:
            return expected
    return command or "claude"


def resolve_codex_argv(exe: str) -> list[str]:
    """将 Codex .cmd/.bat 包装脚本展开为 [node.exe, codex.js]，避免经 cmd.exe 启动引发超时或截断。"""
    ext = os.path.splitext(exe)[1].lower()
    if ext == ".ps1":
        raise AIError("config", "请使用原生 Codex 客户端或 .cmd 入口。")
    if ext in (".bat", ".cmd"):
        base = os.path.dirname(exe)
        entry = os.path.join(base, "node_modules", "@openai", "codex", "bin", "codex.js")
        node = os.path.join(base, "node.exe")
        if not os.path.isfile(node):
            node = command_path({"command": "node.exe"})
        if os.path.isfile(entry) and node and os.path.isfile(node):
            return [node, entry]
    return [exe]


def command_path(profile: dict) -> str:
    """返回可执行文件路径；配置里的 command 只允许是命令名或绝对路径。"""
    command = _effective_command(profile)
    if not command or any(ch in command for ch in "\r\n\"'"):
        return ""
    is_abs = os.path.isabs(command)
    if is_abs:
        if os.path.isfile(command):
            return command
    else:
        found = shutil.which(command)
        if found:
            return found
    if os.name != "nt":
        return ""
    search_path = ""
    if not is_abs:
        search_path = _windows_search_path()
        if search_path:
            found = shutil.which(command, path=search_path)
            if found:
                return found
    cache_key = command.lower()
    now = time.monotonic()
    with _CMD_CACHE_LOCK:
        cached = _CMD_CACHE.get(cache_key)
        if cached is not None and (now - cached[0]) < _CMD_CACHE_TTL:
            return cached[1]
    try:
        found = _where_windows(command, search_path)
    except subprocess.TimeoutExpired:
        return ""  # 暂时不可用，不缓存成未安装。
    with _CMD_CACHE_LOCK:
        _CMD_CACHE[cache_key] = (time.monotonic(), found)
    return found


def installed(profile: dict = None) -> bool:
    return bool(command_path(profile or {"command": "claude"}))


def capabilities(profile: dict = None) -> dict:
    """读取本机 CLI 的公开帮助，只判断参数是否存在，不探测账户额度或隐藏模型。"""
    profile = profile or {"command": "claude"}
    path = command_path(profile)
    if not path:
        return {}
    with _HELP_LOCK:
        lock = _HELP_PROBES.setdefault(path, threading.Lock())
    with lock:
        cached = _HELP.get(path)
        if isinstance(profile.get('_cli_timing'), dict):
            profile['_cli_timing']['probe_cached'] = cached is not None
        if cached is not None:
            return dict(cached)
        for _ in range(2):
            try:
                argv = resolve_codex_argv(path) if _is_codex(profile) else [path]
                p = _run_cli([*argv, "--help"], capture_output=True, text=True,
                             encoding="utf-8", errors="replace", timeout=6,
                             stdin=subprocess.DEVNULL,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                text = (p.stdout or "") + "\n" + (p.stderr or "")
                if not p.returncode and '--' in text:
                    break
            except (AIError, OSError, subprocess.TimeoutExpired):
                continue
        else:
            return {'probe_failed': True}
        flags = {"effort": "--effort" in text or "model_reasoning_effort" in text or _is_codex(profile),
                 "model": "--model" in text,
                 "stream_input": "--input-format" in text and "stream-json" in text,
                 "add_dir": "--add-dir" in text,
                 "disable_slash": "--disable-slash-commands" in text}
        _HELP[path] = flags
        return dict(flags)


def _label(profile: dict) -> str:
    cli_key = _profile_cli_key(profile)
    if cli_key == "antigravity":
        return "Antigravity"
    if cli_key == "codex":
        return "Codex"
    if cli_key == "claude_code":
        return "Claude Code"
    stem = os.path.splitext(os.path.basename(str((profile or {}).get("command") or "")))[0].lower()
    if stem == "agy":
        return "Antigravity"
    if stem == "codex":
        return "Codex"
    return "Claude Code"


def _is_codex(profile: dict) -> bool:
    return _label(profile) == "Codex"


# 各 CLI 在没有专用列表子命令或本地缓存缺失时的常用公开别名兜底
CLI_DEFAULT_MODELS: dict[str, list[str]] = {
    "Antigravity": ["订阅模型"],
    "Claude Code": ["订阅模型", "sonnet", "opus", "haiku"],
    "Codex": ["订阅模型"],
}


def _read_codex_cached_entries() -> tuple[list[str], dict[str, int]]:
    """从 Codex CLI 本地缓存 ~/.codex/models_cache.json 读取真实可用模型与上下文窗口。"""
    from .ai_http import _extract_context_window
    codex_home = os.environ.get("CODEX_HOME") or os.path.join(os.path.expanduser("~"), ".codex")
    path = os.path.join(codex_home, "models_cache.json")
    if not os.path.isfile(path):
        return [], {}
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except Exception:
        return [], {}
    rows = data.get("models") if isinstance(data, dict) else (data if isinstance(data, list) else [])
    out: list[str] = []
    windows: dict[str, int] = {}
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        slug = str(row.get("slug") or row.get("id") or row.get("model") or "").strip()
        if not slug:
            continue
        win = _extract_context_window(row)
        if win is not None:
            windows[slug] = win
        if str(row.get("visibility") or "list").lower() == "hide":
            continue
        if slug not in out:
            out.append(slug)
    return out, windows


def _read_codex_cached_models() -> list[str]:
    """从 Codex CLI 本地缓存 ~/.codex/models_cache.json 读取真实可用模型（仅取 visibility=list 或未隐藏项）。"""
    return _read_codex_cached_entries()[0]


def _read_claude_cached_entries() -> tuple[list[str], dict[str, int]]:
    """从 Claude Code 本地缓存 ~/.claude/cache/model-catalog/*.json 读取最新一份可用模型与上下文窗口。"""
    from .ai_http import _extract_context_window
    claude_dir = os.path.join(os.path.expanduser("~"), ".claude", "cache", "model-catalog")
    if not os.path.isdir(claude_dir):
        return [], {}
    try:
        candidates = [
            os.path.join(claude_dir, name)
            for name in os.listdir(claude_dir)
            if name.endswith(".json")
        ]
        candidates.sort(key=os.path.getmtime, reverse=True)
    except OSError:
        return [], {}
    for path in candidates[:3]:
        try:
            with open(path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
        except Exception:
            continue
        rows = (((data.get("catalog") or {}).get("config") or {}).get("models")) if isinstance(data, dict) else None
        if not isinstance(rows, list):
            continue
        out: list[str] = []
        windows: dict[str, int] = {}
        for row in rows:
            if not isinstance(row, dict):
                continue
            mid = str(row.get("id") or "").strip()
            if mid:
                if mid not in out:
                    out.append(mid)
                win = _extract_context_window(row)
                if win is not None:
                    windows[mid] = win
        if out:
            return out, windows
    return [], {}


def _read_claude_cached_models() -> list[str]:
    """从 Claude Code 本地缓存 ~/.claude/cache/model-catalog/*.json 读取最新一份可用模型列表。"""
    return _read_claude_cached_entries()[0]


def read_model_windows(profile: dict) -> dict[str, int]:
    """读取本机 CLI 模型缓存中的上下文窗口映射；未获取到时返回空字典。"""
    label = _label(profile)
    if label == "Codex":
        return _read_codex_cached_entries()[1]
    if label == "Claude Code":
        return _read_claude_cached_entries()[1]
    return {}


def list_models(profile: dict, timeout: float = 15.0) -> list[str]:
    """拉取本机 CLI 可用模型列表：Antigravity 调用 `agy models`，Codex/Claude Code 优先读本机 CLI 真实缓存。"""
    path = command_path(profile)
    if not path:
        raise AIError("config", f"没有找到{_label(profile)}，请先安装并登录.")
    label = _label(profile)
    models: list[str] = ["订阅模型"]
    if label == "Antigravity":
        try:
            proc = _run_cli(
                [path, "models"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=max(5.0, float(timeout)),
                stdin=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except FileNotFoundError:
            raise AIError("config", f"没有找到{label}，请先安装并登录.")
        except subprocess.TimeoutExpired:
            raise AIError("network", f"{label} 拉取模型列表超时.")
        if proc.returncode:
            raise _error(profile, proc.stderr or proc.stdout)
        for line in (proc.stdout or "").splitlines():
            s = line.strip()
            if not s:
                continue
            mid = s.split("\t", 1)[0].split()[0].strip()
            if mid and mid not in models:
                models.append(mid)
    elif label == "Codex":
        for mid in _read_codex_cached_models():
            if mid not in models:
                models.append(mid)
    elif label == "Claude Code":
        cached = _read_claude_cached_models()
        for mid in (cached or CLI_DEFAULT_MODELS.get(label, [])):
            if mid not in models:
                models.append(mid)
    else:
        for mid in CLI_DEFAULT_MODELS.get(label, []):
            if mid not in models:
                models.append(mid)
    cur = str(profile.get("model") or "").strip()
    if cur and cur not in models:
        models.insert(1, cur)
    return models


_AUTH_ERROR_RE = re.compile(
    r"\b(?:not\s+logged\s+in|log\s*in|login|sign\s*in|authenticate(?:d|ion)?|unauthenticated|unauthorized|auth\s+(?:error|failed|required)|expired\s+session|invalid\s+(?:token|credentials?)|subscription\s+(?:required|expired|inactive|not\s+active))\b",
    re.I,
)

_BAD_STDOUT_RE = re.compile(
    r"(?:^\s*traceback\s*\(most\s+recent\s+call\s+last\)|^\s*<!doctype\s+html\b|^\s*<html\b)",
    re.I,
)

_CODEX_NON_FINAL_EVENTS = frozenset({"item.started", "item.updated", "item.delta"})


def _extract_item_text(item: dict) -> str:
    """从 Codex 消息 item 提取纯文本内容（兼容字符串与分块列表）。"""
    raw_text = item.get("text")
    if isinstance(raw_text, str) and raw_text.strip():
        return raw_text.strip()
    content = item.get("content")
    if isinstance(content, str) and content.strip():
        return content.strip()
    if isinstance(content, list):
        parts = []
        for blk in content:
            if isinstance(blk, str) and blk.strip():
                parts.append(blk.strip())
            elif isinstance(blk, dict):
                t = blk.get("text") or blk.get("output_text")
                if isinstance(t, str) and t.strip():
                    parts.append(t.strip())
        return "\n".join(parts).strip()
    return ""


def _parse_codex_events(raw: str) -> tuple[bool, list[str], str, dict, str]:
    """解析 Codex --json JSONL 事件流。

    返回 (saw_event, final_texts, thread_id, turn_usage, error_msg)。
    - 忽略 item.started/item.updated/item.delta 等中间状态事件；
    - 同一 item.id 仅保留最终内容；多条独立 agent_message 仅取最后一条终态答复，避免重复或混入过程消息；
    - 无论是否产出答复，均完整汇总 turn.completed 中的 token usage。
    """
    saw_event = False
    thread_id = ""
    turn_usage: dict = {}
    cache_complete = True
    error_msg = ""
    messages: list[tuple[str, str]] = []
    idx_by_id: dict[str, int] = {}

    for line in (raw or "").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            event = json.loads(line)
        except (TypeError, ValueError):
            continue
        if not isinstance(event, dict):
            continue
        saw_event = True
        ev_type = str(event.get("type") or "").strip().lower()
        thread_id = thread_id or str(event.get("thread_id") or event.get("threadId") or "")
        if ev_type == "turn.completed" and isinstance(event.get("usage"), dict):
            cached = event["usage"].get("cached_input_tokens")
            size = event["usage"].get("input_tokens")
            if type(cached) is not int or type(size) is not int or not 0 <= cached <= size:
                cache_complete = False
            for field in ("input_tokens", "cached_input_tokens", "output_tokens", "reasoning_output_tokens"):
                value = event["usage"].get(field)
                if type(value) is int and value >= 0:
                    turn_usage[field] = turn_usage.get(field, 0) + value
            continue
        if ev_type in ("error", "turn.failed"):
            err_obj = event.get("error")
            if isinstance(err_obj, dict):
                error_msg = str(err_obj.get("message") or err_obj.get("error") or err_obj)[:300]
            elif err_obj:
                error_msg = str(err_obj)[:300]
            elif event.get("message"):
                error_msg = str(event.get("message"))[:300]
            continue
        if ev_type in _CODEX_NON_FINAL_EVENTS or ev_type.endswith((".delta", ".started", ".updated")):
            continue
        if ev_type and ev_type != "item.completed":
            continue
        item = event.get("item") if isinstance(event.get("item"), dict) else {}
        if item.get("type") not in ("agent_message", "message"):
            continue
        role = str(item.get("role") or "").strip().lower()
        if role and role != "assistant":
            continue
        text = _extract_item_text(item)
        if not text:
            continue
        item_id = str(item.get("id") or "").strip()
        if item_id and item_id in idx_by_id:
            messages[idx_by_id[item_id]] = (item_id, text)
        else:
            if item_id:
                idx_by_id[item_id] = len(messages)
            messages.append((item_id, text))

    if turn_usage:
        cached = turn_usage.pop("cached_input_tokens", None)
        if cache_complete and cached is not None:
            turn_usage["input_tokens_details"] = {"cached_tokens": cached}
        turn_usage["output_tokens_details"] = {"reasoning_tokens": turn_usage.pop("reasoning_output_tokens", 0)}
    final_texts = [messages[-1][1]] if messages else []
    return saw_event, final_texts, thread_id, turn_usage, error_msg


def _agy_output(stdout, stderr):
    """兼容单条结果、事件序列和带前置日志的输出，只提取终态答复。"""
    raw = stdout.strip().lstrip("\ufeff").strip()
    if not raw:
        if _AUTH_ERROR_RE.search(stderr):
            raise AIError("auth", "Antigravity 尚未登录，请在终端完成登录。")
        if re.search(r"unknown (flag|option)|unrecognized argument", stderr, re.I):
            raise AIError("config", "Antigravity 不支持当前参数，请核对 agy CLI 版本。")
        raise AIError("format", "Antigravity 进程已退出但标准输出为空，请检查是否选择了支持 -p 的 agy CLI 并测试连接。")
    try:
        value = json.loads(raw, strict=False)
    except ValueError:
        events = []
        for line in raw.splitlines():
            if line.lstrip().startswith("{"):
                try:
                    events.append(json.loads(line))
                except ValueError:
                    continue
        if not events:
            if raw.startswith(("{","[")) or _BAD_STDOUT_RE.search(raw):
                raise AIError("format", "Antigravity 输出不完整或 JSON 格式异常。")
            return {"response":raw}
        value=events
    if isinstance(value,str):
        return {"response":value}
    if isinstance(value,list) and len(value)==1 and isinstance(value[0],str):
        return {"response":value[0]}
    for event in reversed(value if isinstance(value,list) else [value]):
        if not isinstance(event,dict):
            continue
        if event.get("event")=="result" and isinstance(event.get("result"),dict):
            return event["result"]
        if event.get("event") and not event.get("error"):
            continue
        if any(k in event for k in ("error","is_error","status","response","result","text","message","content")):
            return event
        if any(k in event for k in ("reply","confirm","silent","tool","tools")):
            return {"response":json.dumps(event,ensure_ascii=False)}
    raise AIError("format","Antigravity 未返回最终答复（"+type(value).__name__+"），请检查 CLI 版本和输出格式。")


def _error(profile: dict, text: str) -> AIError:
    msg = (text or "").strip().replace("\x00", "")
    if _AUTH_ERROR_RE.search(msg):
        command = str(profile.get("command") or "claude")
        name = _label(profile)
        return AIError("auth", f"{name} 尚未登录，请先在终端运行 {command} 完成登录.")
    command = str(profile.get("command") or "claude")
    name = _label(profile)
    return AIError("network", f"{name} 调用失败" + (": " + msg[-300:] if msg else "."))


@call_trace.traced
def chat_messages(profile: dict, system: str, messages: list, timeout: float = 240.0,
                  max_tokens: int = 4096, session_store=None, session_key: str = "",
                  **_kwargs) -> str:
    """以 JSON 模式调用订阅客户端，并在 session_store 中续接会话。"""
    from .request_policy import record
    call = profile['_call_trace']
    started = call.started
    profile['_on_usage'] = _kwargs.get('on_usage')
    path = command_path(profile)
    if not path:
        record(profile, started, "未发出", "CLI", "0图", "未找到客户端")
        raise AIError("config", f"没有找到{_label(profile)}，请先安装并登录.")
    if not messages:
        raise AIError("format", "没有要发送的消息")
    has_store = isinstance(session_store, dict)
    store = session_store if has_store else {}
    key = str(session_key or profile.get("config_id") or "default")
    model_name = str(profile.get("model") or "").strip()
    sig = hashlib.sha256(f"{model_name}\n{system or ''}".encode("utf-8")).hexdigest()[:16]
    # 从提交到收到有效回执之间不暴露旧标识。超时、解析失败也不得续接可能已改变的远端会话。
    state = store.pop(key, None)
    state = state if isinstance(state, dict) else {}
    prev_sid = str(state.get('id') or '')
    fingerprint = session_guard.profile_id(profile, path)
    hashes = profile.get('_session_history')
    now = int(time.time())
    sid = ''
    if not has_store:
        context_reason = 'isolated' if profile.get('_session_isolated') else 'stateless'
    elif profile.get('_session_reset'):
        context_reason = 'branch_changed'
    elif not prev_sid:
        context_reason = 'compressed' if profile.get('_session_compressed') else 'new_session'
    elif state.get('model') and state['model'] != model_name:
        context_reason = 'model_changed'
    elif state.get('sig') != sig:
        context_reason = 'system_changed'
    elif state.get('profile') not in (None, fingerprint):
        context_reason = 'profile_changed'
    elif hashes is not None and session_guard.expired(state, now):
        context_reason = 'expired'
    elif hashes is not None and not session_guard.valid(state, hashes):
        context_reason = 'history_changed'
    else:
        sid = prev_sid
        context_reason = 'resume_attempted'

    def remember(current, text):
        if sid:
            reason = 'reused' if current['id'] == sid else 'resume_replaced'
        else:
            reason = context_reason
        if has_store and current['id']:
            current.update(sig=sig, model=model_name, profile=fingerprint, updated=int(time.time()))
            if hashes is not None:
                project = profile.get('_session_visible')
                try:
                    session_guard.capture(current, profile.get('_session_next_history', hashes),
                                          project(text) if project else text,
                                          profile.get('_session_history_limit', 512))
                except Exception:
                    # 投影失败只丢弃续接资格，不能因存储会话而重复请求。
                    return reason
                session_guard.prune(store, now)
            store[key] = current
        return reason
    # 首次建立会话时用 OIT 的干净历史重建；之后历史留在 Claude Code 会话里。
    is_antigravity = (_label(profile) == "Antigravity")
    is_codex = _is_codex(profile)
    image_dir_holder, image_paths = [], []
    cli_cwd = tempstore.mkdtemp("misc", prefix="cli-cwd-") if is_codex else None
    try:
        if sid:
            prompt = _flatten_content(messages[-1].get("content"), image_dir_holder, image_paths)
        else:
            lines = []
            for message in messages:
                role = "用户" if message.get("role") == "user" else "AI"
                content = _flatten_content(message.get("content"), image_dir_holder, image_paths)
                if content:
                    lines.append(f"{role}: {content}")
            prompt = "\n\n".join(lines)
            if (is_antigravity or is_codex) and system:
                no_fs = "\n（本次为纯文本对话，禁止读取、搜索或修改任何本地文件或目录，也不要执行本地命令。）" if is_codex else ""
                prompt = "【OIT 前置协议】" + no_fs + "\n" + str(system).strip() + "\n\n【OIT 对话】\n" + prompt
        if not prompt:
            raise AIError("format", "没有要发送的消息")
        stdin_text = None
        external_timing = profile.get('_cli_timing') is not None
        timing = profile['_cli_timing'] = profile['_cli_timing'] if external_timing else {}
        probe = time.monotonic()
        caps = profile.get('_agy_caps') if is_antigravity else None
        if caps is None:
            caps = capabilities(profile)
        if timing is not None:
            timing['probe'] = timing.get('probe', 0) + (time.monotonic() - probe)
        if caps.get('probe_failed') and is_antigravity:
            raise AIError('network', 'Antigravity 参数检测暂时失败，请重试。')
        from .quality import effort
        requested_effort = effort(profile)
        if requested_effort == "minimal":
            requested_effort = "low"
        if is_codex and requested_effort == "max":
            requested_effort = "xhigh"
        if requested_effort not in ("low", "medium", "high", "xhigh", "max"):
            requested_effort = "medium" if _kwargs.get("think") else "low"
        model = str(profile.get("model") or "").strip()
        if is_codex:
            args = resolve_codex_argv(path) + ["exec", "--ignore-user-config", "--skip-git-repo-check"]
            if not sid:
                args += ["--sandbox", "read-only"]
            args += ["--disable", "shell_tool", "--disable", "unified_exec"]
            if not has_store:
                args += ["--ephemeral"]
            if caps.get("effort") and effort(profile) != "default":
                args += ["-c", f'model_reasoning_effort="{requested_effort}"']
            if caps.get("model") and model and model not in ("订阅模型", "subscription", "auto"):
                args += ["--model", model]
            if sid:
                args += ["resume", sid]
            for img_path in image_paths:
                args += ["-i", img_path]
            # Windows 下 .cmd 包装脚本会在首个换行处截断命令行参数，改用 stdin ("-") 传入完整 prompt。
            args += ["--json", "-"]
            stdin_text = prompt
        else:
            if (is_antigravity and caps.get('stream_input') and
                    len(subprocess.list2cmdline([path, '-p', prompt]).encode('utf-16-le')) > 56000):
                args = [path, '--input-format', 'stream-json', '--output-format', 'stream-json', '-p', '']
                stdin_text = json.dumps(dict(event='user', message=dict(role='user', content=prompt)), ensure_ascii=False) + '\n'
            else:
                args = [path, "-p", prompt, "--output-format", "json"]
            if caps.get("effort") and effort(profile) != "default":
                args[1:1] = ["--effort", requested_effort]
            if caps.get("model") and model and model not in ("订阅模型", "subscription", "auto"):
                args[1:1] = ["--model", model]
            if caps.get("add_dir"):
                for directory in image_dir_holder:
                    args[1:1] = ["--add-dir", directory]
            if is_antigravity and caps.get("disable_slash"):
                args[1:1] = ["--disable-slash-commands"]
            if sid:
                args[1:1] = (["--conversation", sid] if is_antigravity else ["--resume", sid])
            if system and not sid and not is_antigravity:
                args[1:1] = ["--system-prompt", system]
        run_kwargs = {
            "capture_output": True,
            "text": True,
            "encoding": "utf-8",
            "errors": "replace",
            # Orchestra 已预检并扣除耗时；临近任务截止时不能再把剩余时间抬到 10 秒。
            "timeout": float(timeout) if is_antigravity and external_timing else max(10.0, float(timeout)),
            "creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0),
        }
        if stdin_text is not None:
            run_kwargs["input"] = stdin_text
        else:
            run_kwargs["stdin"] = subprocess.DEVNULL
        if cli_cwd:
            run_kwargs["cwd"] = cli_cwd
        try:
            actual = requested_effort if caps.get("effort") and effort(profile) != "default" else "默认"
            if profile.get("_course") and profile.get("strict_course") == "on" and actual == "默认" and effort(profile) != "default":
                record(profile, started, "未发出", "CLI", f"{len(image_paths)}图", "严格模式拒绝降级")
                raise AIError("config", "当前 CLI 不支持指定推理强度。")
            call.attempt()
            if timing is not None:
                timing.update(requested=effort(profile) or 'auto', actual=actual, launch=time.monotonic())
                run_kwargs['_cli_timing'] = timing
            proc = _run_cli(args, **run_kwargs)
            if timing is not None:
                timing['returned'] = time.monotonic()
            cli_outcome = "失败" if proc.returncode else "成功" if actual != "默认" or effort(profile) == "default" else "降级至默认"
            record(profile, started, actual, "CLI", f"{len(image_paths)}图", cli_outcome, write_log=False)
        except FileNotFoundError:
            record(profile, started, "未发出", "CLI", f"{len(image_paths)}图", "未找到客户端")
            raise AIError("config", f"没有找到{_label(profile)}，请先安装并登录.")
        except subprocess.TimeoutExpired:
            record(profile, started, actual, "CLI", f"{len(image_paths)}图", "超时")
            raise AIError("network", f"{_label(profile)} 响应超时.")
        except OSError as e:
            record(profile, started, "未发出", "CLI", f"{len(image_paths)}图", "启动失败")
            if getattr(e, "winerror", None) == 206 or e.errno == errno.E2BIG:
                raise AIError("config", f"{_label(profile)} 启动失败：提示词或命令行过长。") from e
            raise AIError("config", f"{_label(profile)} 启动失败：{e}") from e
    finally:
        for directory in image_dir_holder:
            shutil.rmtree(directory, ignore_errors=True)
        if cli_cwd:
            shutil.rmtree(cli_cwd, ignore_errors=True)
    cli_logged = [False]

    def _log_cli(outcome: str, usage=None, reason_override: str = ""):
        if cli_logged[0]:
            return
        cli_logged[0] = True
        from .request_policy import measure
        measure(profile, usage)
        try:
            from . import usage_log
            usage_log.record_entry(
                task=profile.get("_task") or ("课程" if profile.get("_course") else "模型调用"),
                model=str(profile.get("model") or "cli").split("?")[0][:80],
                protocol="cli", effort=str(actual), outcome=outcome,
                elapsed_ms=int((time.monotonic() - started) * 1000),
                usage=usage if isinstance(usage, dict) else None,
                images=len(image_paths), is_course=bool(profile.get("_course")),
                context_reason=reason_override or ('resume_failed' if sid and outcome == '失败' else context_reason),
                is_retry=bool(profile.get("_is_retry")), **call_trace.metadata(profile),
            )
        except Exception:
            pass

    if proc.returncode:
        fail_reason = "resume_failed" if sid else context_reason
        # 非零退出也可能含已完成轮次，不能丢失已发生的用量。
        failed_usage = _parse_codex_events(proc.stdout or '')[3] if is_codex else None
        _log_cli("失败", failed_usage or None, reason_override=fail_reason)
        raise _error(profile, proc.stderr or proc.stdout)
    raw = (proc.stdout or "").strip()
    data = None
    try:
        data = _agy_output(raw, proc.stderr or "") if is_antigravity else json.loads(raw)
    except AIError:
        _log_cli("失败")
        raise
    except (TypeError, ValueError):
        if is_codex:
            saw_event, texts, thread_id, turn_usage, err_msg = _parse_codex_events(raw)
            if saw_event:
                if texts:
                    reason = remember({'id': thread_id or sid}, texts[-1])
                    _log_cli(cli_outcome, turn_usage or None, reason_override=reason)
                    return texts[-1]
                _log_cli("失败", turn_usage or None, reason_override=("resume_failed" if sid else context_reason))
                if err_msg:
                    raise AIError("network", f"{_label(profile)} 调用失败: {err_msg}")
                raise AIError("format", f"{_label(profile)} 没有返回内容.")
        else:
            for line in reversed(raw.splitlines()):
                line = line.strip()
                if line.startswith("{") and line.endswith("}"):
                    try:
                        parsed = json.loads(line)
                        if isinstance(parsed, dict):
                            data = parsed
                            break
                    except (TypeError, ValueError):
                        continue
        if data is None and raw:
            if _BAD_STDOUT_RE.search(raw):
                _log_cli("失败")
                raise AIError("format", f"{_label(profile)} 返回了异常输出: {raw[:200]}")
            _log_cli(cli_outcome)
            return raw
    if not isinstance(data, dict):
        _log_cli("失败")
        raise AIError("format", f"{_label(profile)} 返回了无法识别的内容.")
    new_id = str(data.get("session_id") or data.get("sessionId") or data.get("conversation_id") or data.get("conversationId")
                 or data.get("thread_id") or data.get("threadId") or sid or "")
    current = {"id": new_id, "sig": sig, "model": model_name, "updated": int(time.time())}
    usage = data.get("usage")
    failed = data.get("is_error") or data.get("error") or str(data.get("status") or "").upper() not in ("", "SUCCESS")
    result = str(data.get("result") or data.get("response") or data.get("text")
                 or data.get("message") or data.get("content") or "").strip()
    if is_antigravity:
        from .usage_log import agy_usage
        # 在日志、请求统计和 Orchestra 分流前只差分一次；错误回执也可能带有已发生的用量。
        usage = agy_usage(state if sid else None, current, usage)
        if (failed or not result) and sid and sid == new_id and 'agy_totals' in current:
            store[key] = current
    if failed:
        _log_cli("失败", usage)
        raise _error(profile, str(data.get("error") or data.get("result") or data.get("response") or ""))
    if not result:
        _log_cli("失败", usage)
        raise AIError("format", f"{_label(profile)} 没有返回内容.")
    _log_cli(cli_outcome, usage, reason_override=remember(current, result))
    return result
