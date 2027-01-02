"""员工文件工具。仅显式授权的 L5 可跨目录并免逐次审批。"""
import base64
import hashlib
import mimetypes
import os
import re
import stat
import subprocess
import sys
from pathlib import Path
from .board import require
from .engine import ROOT
from .areas import FULL_ACCESS, aliases


PRIVATE_PATH = re.compile(r'secret|password|credential|token|private[_-]?key|api[_-]?key|id_rsa|密码|口令|凭据|密钥|令牌|[\x00-\x1f\u202a-\u202e\u2066-\u2069]', re.I)


class InvalidWrite(ValueError):
    """写入前已拒绝的内容或父目录参数；没有发生外部操作。"""


TESTS = ("_orchestra_check.py", "_ai_dialog_check.py", "_ai_assist_check.py", "_comm_tools_check.py")
OPS = {"list_connections": "", "get_task_status": "", "inspect_subtasks": "target?,include_steps?",
       "read_subtask_result": "task_id,offset?,limit?", "wait_subtasks": "mode?,targets?",
       "request_approval": "message", "submit_result": "message,partial?,claims?,dispatched?", "remember": "message,scope?",
       "write_whiteboard": "message", "read_whiteboard": "query?",
       "schedule_task": "target?,minutes,message,once?", "list_schedules": "target?", "cancel_schedule": "id,target?",
       "create_artifact": "name,content,kind?,parent?", "list_artifacts": "", "read_artifact": "id"}
OPS.update(ask_user="message,fields?",notify_user="message",escalate="message",submit_final_result="message,artifact_id?,partial?,claims?,dispatched?")
SHARE = {"request_review":"target,message,artifact_id?", "send_message": "target,message", "request_task": "target,message,write_paths?,wait?", "share_artifact": "target,message,artifact_id?", "dispatch_parallel": "items,wait?", "dispatch_plan": "steps,wait?"}
CREATE_ROOM_OP = {
    'create_room': 'name,memory?,profile?,backup?,context?,policy?,timeout?,retries?,cooldown_reset?,cooldown_minutes?,cooldown_cycles?,auto_compact?,compact_percent?,actions?,color?,visible?,delegate?',
    'archive_room': 'target',
}
REVIEW_OPS = {"review_artifact": "id,verdict,notes?"}


def tools(room, downstream, action=""):
    level = room.get('level', int(bool(room.get('agent'))))
    if not room.get('mounts') and level != FULL_ACCESS:
        level = 0
    result = dict(OPS)
    if action == "review":
        result.update(REVIEW_OPS)
    if room.get("delegate"):
        result.update(CREATE_ROOM_OP)
    if downstream:
        result.update(SHARE)
        if level >= 1:
            result.update(handoff_file='target,folder,path,message?')
    if room.get("bridge", True):
        result.update(courses="", progress="")
    if level >= 1:
        result.update(list_files="folder,path", read_file="folder,path,start_line?,end_line?")
    if level >= 2:
        result.update(write_file="folder,path,content")
    if level >= 3 and any(Path(p)==ROOT for p in room.get("mounts",[])):
        result.update(run_test="folder,name,timeout?: " + ", ".join(TESTS))
    if level == FULL_ACCESS:
        result.update(list_files='folder?,path?', read_file='folder?,path,start_line?,end_line?', write_file='folder?,path,content',
                      run_program='program,arguments?,folder?,cwd?,timeout?')
    elif level == 4:
        result.update(request_access="message")
    from . import devkit
    result.update(devkit.tools(level))
    if not room.get('mounts') or room.get('deny_files') or room.get('portal') or room.get('mode','controlled') != 'controlled':
        result.pop('browser_test', None)
    if len(room.get('mounts', ())) == 1:
        # 只有唯一挂载时，运行层本就允许省略 D1。协议与实际校验保持一致。
        for name in ('list_files', 'write_file', 'run_test', 'handoff_file'):
            if result.get(name, '').startswith('folder,'):
                result[name] = 'folder?,' + result[name][7:]
    return result


def root(room, alias=""):
    folders = room.get("mounts",[])
    require(folders,"员工不在已绑定目录的工作区内")
    if not alias and len(folders)==1:
        alias = "D1"
    require(alias in aliases(room),"请指定有效目录编号，例如 D1")
    path = Path(folders[int(alias[1:])-1])
    require(path.is_absolute() and not str(path).startswith("\\\\") and path.is_dir(), "请选择本机工作目录")
    return path.resolve()


def resolve(room, name, alias=""):
    sub = Path(name or ".")
    if room.get('level') == FULL_ACCESS:
        require('\0' not in str(sub), '路径无效')
        if not sub.is_absolute():
            require(not sub.anchor, '请使用完整绝对路径或相对路径')
            sub = root(room, alias) / sub
        return sub.resolve()
    base = root(room,alias)
    require(not sub.anchor and ":" not in str(sub) and ".." not in sub.parts and '\0' not in str(sub), "仅可访问相对路径")
    probe = base
    for part in sub.parts:
        require(not part.startswith(".") and part.rstrip(" .") == part and
                part.lower() not in ("config_local.py", "ai_config.json", "credentials.json")
                and not part.lower().endswith((".pem", ".key", ".pfx")), "不能访问私密文件")
        probe /= part
        reserved = os.path.isreserved(probe) if hasattr(os.path, 'isreserved') else probe.is_reserved()
        require(not reserved, '不能访问系统设备')
        try:
            attrs = getattr(probe.lstat(), 'st_file_attributes', 0)
        except FileNotFoundError:
            continue
        require(not (attrs & (stat.FILE_ATTRIBUTE_HIDDEN | stat.FILE_ATTRIBUTE_REPARSE_POINT)), '不能访问隐藏文件或链接')
    path = (base / sub).resolve()
    require(path.is_relative_to(base) and path == base / sub, "路径超出授权范围或经过链接")
    if path.is_file():
        require(path.stat().st_nlink == 1, '不能访问硬链接')
    return path


def location(room, folder, path):
    """跨区文件以绝对路径入账，撤销 L5 后不再允许解析该记录。"""
    if room.get('level') == FULL_ACCESS:
        for mount in room.get('mounts', []):
            base = Path(mount).resolve()
            if path.is_relative_to(base):
                return base, path.relative_to(base).as_posix()
        return None, str(path)
    base = root(room, folder)
    return base, path.relative_to(base).as_posix()


def list_tree(room, folder="", path="", *, limit=400, offset=0):
    """列出授权工作区中的文件树；所有路径仍经 resolve() 校验。"""
    current = resolve(room, path, folder)
    absolute = room.get('level') == FULL_ACCESS and Path(path or '.').is_absolute()
    base = current if absolute else root(room, folder)
    require(current.is_dir(), "目录不存在")
    rows = []
    items = sorted(current.iterdir(), key=lambda p:p.name.casefold())
    offset = max(0, int(offset))
    for item in items[offset:offset+limit]:
        rel = str(item) if absolute else os.path.relpath(item, base).replace(os.sep, '/')
        try:
            resolve(room, rel, folder)
        except (OSError, ValueError, RuntimeError):
            continue
        if item.is_dir():
            rows.append(dict(name=item.name, path=rel, kind="directory"))
        elif item.is_file():
            rows.append(dict(name=item.name, path=rel, kind="file", size=item.stat().st_size,
                             type=mimetypes.guess_type(item.name)[0] or "application/octet-stream"))
    return dict(folder=folder or 'D1', path=path or '', root=base.name,
                entries=sorted(rows, key=lambda r:r['kind']), more=offset+limit if offset+limit<len(items) else None)


def preview(room, folder, path, *, max_bytes=400000, thumbnail=False):
    """读取授权文件的只读预览数据；图片只返回 Base64，不执行文件内容。"""
    target = resolve(room, path, folder)
    mime = {'.png':'image/png','.jpg':'image/jpeg','.jpeg':'image/jpeg','.webp':'image/webp'}.get(
        target.suffix.lower(), mimetypes.guess_type(target.name)[0] or 'application/octet-stream')
    limit = 11000000 if mime.startswith('image/') else max_bytes
    require(target.is_file() and target.stat().st_size <= limit, "文件不存在或超过预览大小")
    with target.open('rb') as f:
        data = f.read(limit+1)
    require(len(data)<=limit, '文件超过预览大小')
    sha = hashlib.sha256(data).hexdigest()[:16]
    result = dict(folder=folder, path=location(room, folder, target)[1], name=target.name,
                  size=len(data), mime=mime, sha=sha)
    if mime.startswith("image/"):
        require(mime in ("image/png", "image/jpeg", "image/webp"), "仅支持 PNG/JPG/WebP 图片预览")
        if thumbnail:
            from .chat_images import thumbnail as shrink
            data, result['mime'] = shrink(data, mime)
        result.update(kind="image", data=base64.b64encode(data).decode("ascii"))
    else:
        require(b'\0' not in data,'仅支持 UTF-8 文本和 PNG/JPG/WebP 图片')
        result.update(kind="text", text=data.decode("utf-8-sig"), data="")
    return result


from .project_tools import ProgramNotStarted, ProgramTimeout


def _run_program(command, cwd, begin=None, **opts):
    from . import project_tools
    return project_tools.run(command, cwd, begin, **opts)


def require_writable(room, path, *, image=False):
    require(room.get('level', 0) >= 2 and path.parent.is_dir(), '需要写入权限和有效的父目录')
    if image:
        require(path.suffix.lower() == '.png', '生图仅支持 PNG 文件')
        return
    require(room['level'] == FULL_ACCESS or path.suffix.lower() in ('.txt', '.py', '.md', '.json', '.js', '.css', '.html', '.kt'),
            '仅支持工作区中的文本文件')


def version_key(path):
    """按已授权解析的实际路径区分文件，节点快照不另存本机目录。"""
    return hashlib.sha256(os.path.normcase(path).encode()).hexdigest()


class EmptyListing(str):
    """已成功枚举但没有可见条目，不能当作可分页的文件名正文。"""


class WriteResult(str):
    """工具输出仍是文本；回执使用本次实际提交的字节，不再打开文件。"""

    def __new__(cls, text, after_sha):
        value = super().__new__(cls, text)
        value.after_sha = after_sha
        return value


def execution_timeout(args, ceiling):
    """只校验模型填入的秒数及外层硬上限，不按命令内容推测运行时长。"""
    if 'timeout' not in args:
        return ceiling if ceiling is not None else 120
    value = args['timeout']
    require(type(value) is int and 1 <= value <= 86400, 'timeout 须为 1 至 86400 秒的整数')
    return value if ceiling is None else min(ceiling, value)


def execute(room, name, args, approve, revision_store=None, revision_meta=None, *,
            file_versions=None, begin_write=None, write_grant=None, cancel=None, progress=None, timeout=None,
            downloads_only=False):
    require(name in tools(room,False),"该员工未获此操作权限")
    alias = args.get("folder","")
    full = room.get('level') == FULL_ACCESS
    from . import source_tools,edit_tools,project_tools
    if name in ('run_program', 'run_test'):
        timeout = execution_timeout(args, timeout)
    if name in source_tools.SIGNATURES:
        result=source_tools.execute(room,name,args,file_versions)
        if name=='read_file' and file_versions is not None and not result.complete:
            path=resolve(room,args['path'],alias)
            file_versions['partial:'+version_key(path)]=result.version
        return result
    if name in edit_tools.SIGNATURES:
        return edit_tools.execute(room,name,args,approve,revision_store,revision_meta,
                                  file_versions=file_versions,begin_write=begin_write,write_grant=write_grant)
    if name == 'browser_test':
        from . import browser_check
        return browser_check.execute(room, args, approve, cancel=cancel, progress=progress, timeout=120 if timeout is None else timeout)
    if name in project_tools.SIGNATURES:
        return project_tools.execute(room,name,args,approve,begin=begin_write,cancel=cancel,progress=progress,timeout=timeout)
    if full and name == 'run_program':
        program, args_list = args.get('program'), args.get('arguments', [])
        require(isinstance(program, str) and program.strip() and isinstance(args_list, list)
                and all(isinstance(a, str) and '\0' not in a for a in [program, *args_list]),
                '请提供程序名及字符串参数数组')
        workdir = args.get('cwd') or ''
        if room.get('mounts') and not alias:
            alias = 'D1'
        cwd = resolve(room, workdir, alias) if workdir or alias else Path.home()
        from . import capabilities, downloads
        request = downloads.parse(room, args)
        if downloads_only and not request:
            raise ProgramNotStarted('下载条件已变化，请核对文件或目录。未启动外部程序。')
        if request:
            return downloads.execute(request, room, args, approve, cancel, timeout)
        begin = begin_write
        if capabilities.risk(name, args) == 'critical':
            import json
            def begin():
                detail = str(cwd) + '\n' + json.dumps([program, *args_list], ensure_ascii=False)
                require(approve and approve('确认高风险程序操作', detail), '用户拒绝执行')
        return _run_program([program, *args_list], cwd, begin, cancel=cancel,progress=progress,timeout=timeout)
    if name=="list_files" and not alias and not args.get("path") and len(room.get("mounts",[]))>1:
        return aliases(room)
    path = resolve(room, args.get("path", ""), alias)
    if name == "list_files":
        page = list_tree(room, alias, args.get('path',''), limit=200)
        if not page['entries']:
            return EmptyListing('列出目录成功：本页可见 0 项' if page['more'] is not None else '列出目录成功：可见 0 项')
        return "\n".join(p['name'] for p in page['entries'])
    if name == "write_file":
        text = args["content"]
        if not isinstance(text, str):
            raise InvalidWrite('写入内容须为文本，未写入文件')
        if len(text) > 60000:
            raise InvalidWrite(f'写入内容为 {len(text)} 字，单次上限 60000 字，请缩小范围或改用局部编辑，未写入文件')
        if not path.parent.is_dir():
            raise InvalidWrite('写入目标的父目录不存在或不是目录，请核对工作区与相对路径，未写入文件')
        require_writable(room, path)
        from . import files_flow
        require((full or approve) and revision_store and revision_meta, '文件写入需要审批与任务历史')
        key = version_key(path)
        before = files_flow.snapshot(path)
        after = text.encode()
        expected = (file_versions or {}).get(key)
        if (file_versions or {}).get('reread:' + key):
            raise files_flow.FileConflict(path)
        merged = False
        # 未读只可新建。仅当已发起的新建审批期间文件出现，保留原流程：按新差异重新征得用户确认。
        if before is None and expected is None:
            if not full and file_versions is not None:
                file_versions[key] = 'MISSING'
        elif expected != files_flow.version(before):
            if not (expected == 'MISSING' and not full and before != after and write_grant
                    and write_grant['title'] == '写入文件 ' + str(path)):
                from . import file_merge
                folder, rel = location(room, alias, path)
                after = file_merge.from_history(revision_store, folder, rel, expected, before, after)
                if after is None:
                    raise files_flow.FileConflict(path)
                merged = True
        if full and begin_write and before != after:
            begin_write()
        result = files_flow.change(revision_store, revision_meta, room, alias, path,
                                   before, after, None if full else approve, merged=merged)
        sha = files_flow.version(after)
        if file_versions is not None:
            file_versions[key] = sha
            if merged:
                # 当前节点只见过合并前的文本，下一次全量写入前必须重读。
                file_versions['reread:' + key] = True
                result += '（已三方合并，继续修改前请用 read_file 重新读取）'
        return WriteResult(result, sha)
    if name == "run_test":
        import tempfile
        test = args["name"]
        require(test in TESTS and root(room,alias) == ROOT, "只允许在 OIT 目录运行指定自检")
        require(approve and approve("运行 OIT 自检", f"python checks/{test}\n将以当前用户权限运行本地项目代码。"), "用户拒绝执行")
        with tempfile.TemporaryDirectory(prefix='oit_pycache_') as cache_dir:
            env = dict(os.environ, PYTHONPYCACHEPREFIX=cache_dir)
            return _run_program([sys.executable, str(ROOT / 'checks' / test)], ROOT, cancel=cancel, progress=progress, timeout=timeout, env=env)
    raise ValueError("不支持的操作")
