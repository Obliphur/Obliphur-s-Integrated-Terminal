"""房间的受限文件工具。写入与测试须经用户逐次确认。"""
import os
import subprocess
import sys
from pathlib import Path
from .board import require
from .engine import ROOT
from .areas import aliases

TESTS = ("_orchestra_check.py", "_ai_dialog_check.py", "_ai_assist_check.py", "_comm_tools_check.py")
OPS = {"list_connections": "", "get_task_status": "", "inspect_subtasks": "target?,include_steps?",
       "request_approval": "message", "submit_result": "message", "remember": "message,scope?",
       "create_artifact": "name,content,kind?,parent?", "list_artifacts": "", "read_artifact": "id"}
OPS.update(ask_user="message",notify_user="message",escalate="message",submit_final_result="message,artifact_id?")
SHARE = {"request_review":"target,message,artifact_id?", "send_message": "target,message", "request_task": "target,message", "share_artifact": "target,message", "dispatch_parallel": "items", "dispatch_plan": "steps"}
CREATE_ROOM_OP = {"create_room": "name,memory,profile?,backup?,context?,policy?,retries?,cooldown_reset?,cooldown_minutes?,cooldown_cycles?,auto_compact?,actions?,color?"}
REVIEW_OPS = {"review_artifact": "id,verdict,notes?"}


def tools(room, downstream, action=""):
    level = room.get("level", int(room["agent"]))
    result = dict(OPS)
    if action == "review":
        result.update(REVIEW_OPS)
    if room.get("delegate"):
        result.update(CREATE_ROOM_OP)
    if downstream:
        result.update(SHARE)
    if room.get("bridge", True):
        result.update(courses="", progress="")
    if level >= 1:
        result.update(list_files="folder,path", read_file="folder,path")
    if level >= 2:
        result.update(write_file="folder,path,content")
    if level >= 3 and any(Path(p)==ROOT for p in room.get("mounts",[])):
        result.update(run_test="folder,name: " + ", ".join(TESTS))
    if level >= 4:
        result.update(request_access="message")
    return result


def root(room, alias=""):
    folders = room.get("mounts",[])
    require(folders,"房间不在已绑定目录的工作区内")
    if not alias and len(folders)==1:
        alias = "D1"
    require(alias in aliases(room),"请指定有效目录编号，例如 D1")
    path = Path(folders[int(alias[1:])-1])
    require(path.is_absolute() and not str(path).startswith("\\\\") and path.is_dir(), "请选择本机工作目录")
    return path.resolve()


def resolve(room, name, alias=""):
    base = root(room,alias)
    sub = Path(name or ".")
    require(not sub.anchor and ":" not in str(sub) and ".." not in sub.parts, "仅可访问相对路径")
    for part in sub.parts:
        require(not part.startswith(".") and part.rstrip(" .") == part and
                part.lower() not in ("config_local.py", "ai_config.json", "credentials.json")
                and not part.lower().endswith((".pem", ".key", ".pfx")), "不能访问私密文件")
    path = (base / sub).resolve()
    require(path.is_relative_to(base) and path == base / sub, "路径超出授权范围或经过链接")
    return path


def execute(room, name, args, approve):
    require(name in tools(room,False),"该房间未获此操作权限")
    alias = args.get("folder","")
    if name=="list_files" and not alias and not args.get("path") and len(room.get("mounts",[]))>1:
        return aliases(room)
    path = resolve(room, args.get("path", ""), alias)
    if name == "list_files":
        return "\n".join(p.name for p in sorted(path.iterdir())[:200] if not p.name.startswith("."))
    if name == "read_file":
        require(path.is_file() and path.stat().st_size <= 160000, "文件不存在或超过 160 KB")
        return path.read_text("utf-8-sig")
    if name == "write_file":
        text = args["content"]
        require(path.suffix.lower() in (".txt", ".py", ".md", ".json", ".js", ".css", ".html", ".kt")
                and len(text) <= 60000 and path.parent.is_dir(), "仅支持工作区中的文本文件")
        before = path.read_bytes() if path.exists() else None
        require(before is None or len(before) <= 160000, "目标文件过大")
        import difflib
        diff = "".join(difflib.unified_diff((before or b"").decode("utf-8").splitlines(True),
                       text.splitlines(True), fromfile=str(path), tofile=str(path)))
        if not diff:
            return "没有变化"
        require(approve("写入文件 " + str(path), diff), "用户拒绝写入")
        require(resolve(room, args["path"], alias) == path and
                (path.read_bytes() if path.exists() else None) == before, "文件已改变，请重新确认")
        import tempstore
        import shutil
        fd, tmp = tempstore.mkstemp("misc", prefix="orchestra-edit-")
        try:
            with os.fdopen(fd, "wb") as out:
                out.write(text.encode())
            if path.exists() and path.stat().st_nlink > 1:
                raise ValueError("不写入硬链接")
            shutil.copyfile(tmp, path)
        finally:
            Path(tmp).unlink(missing_ok=True)
        return "已写入 " + str(path)
    if name == "run_test":
        test = args["name"]
        require(test in TESTS and root(room,alias) == ROOT, "只允许在 OIT 目录运行指定自检")
        require(approve("运行 OIT 自检", f"python checks/{test}\n将以当前用户权限运行本地项目代码。"), "用户拒绝执行")
        result = subprocess.run([sys.executable, str(ROOT / "checks" / test)], cwd=ROOT,
                                capture_output=True, timeout=120, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return f"退出码 {result.returncode}\n" + (result.stdout+result.stderr)[-6000:].decode("utf8", "replace")
    raise ValueError("不支持的操作")
