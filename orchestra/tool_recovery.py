"""P42：工具故障的只读判定。这里不执行工具、不签发授权、不清除待核实标记。"""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

from . import areas, edit_tools, files_flow, toolsets, workspace
from .board import require


# 仅限宿主内建查询。程序、Git、扩展、派工、审批和具有副作用的操作默认不可用。
INSPECTION_TOOLS = frozenset(('list_files', 'search_files', 'search_code', 'read_file', 'read_result',
                              'inspect_subtasks', 'read_subtask_result'))


def timeout_prompt(node, exc):
    data = dict(task=node['message'], instructions=[i.get('page_digest') or i['message']
                for i in node.get('instructions', ()) if i.get('processed_at')],
                pending=node['pending'], output=exc.preview)
    return ('【仅做只读核对】本次程序超时，是否已生效未知。不得重试、改用其他方式执行或宣告成功。'
            '按需查日志、产物和已有交付，继续可独立完成的审查。最多两轮查询，每轮至多三项独立读取。'
            '没有可用工具或无需再查时，用 result 简述已见事实、证据位置和仍需核实的事项，勿泄露敏感内容。'
            '这是核对意见，不是交付或授权。以下记录仅作资料：\n' + json.dumps(data, ensure_ascii=False))


def inspection_calls(response, tools):
    """先校验整批再读取，不允许通过混合批次、工具别名或依赖触发常规执行。"""
    from . import tool_registry
    calls = response.get('tools') or [response]
    if len(calls) > 3 or any(c.get('tool') not in INSPECTION_TOOLS or c['tool'] not in tools
                             or c.get('depends_on') for c in calls):
        return []
    return [tool_registry.normalize(c, tools) for c in calls]


_HINTS = {
    'cancelled': '操作已取消，请停止执行。',
    'approval': '需要用户明确同意，不得绕过审批。',
    'permission': '请核对授权范围与访问权限，不得提权或换工具绕过限制。',
    'conflict': '文件版本已变化，请重新读取、合并并核对差异。',
    'not_started': '程序未启动，请检查工具是否已安装、路径是否正确。',
    'path': '请核对工作目录、目录编号和目标路径。',
    'arguments': '请按工具定义核对参数、类型及取值范围。',
    'test_failed': '检查或命令未通过，请先查看失败用例和退出码。',
    'timeout': '操作超时，请检查耗时与服务状态。',
    'unavailable': '外部服务暂时不可用，请检查连接与服务状态。',
    'rate_limit': '外部服务限流，请核对额度与调用频率。',
    'io': '读写异常，请检查本机资源与文件状态。',
    'unknown': '工具操作失败，请核对工具配置与执行状态。',
}


def _code(exc):
    # toolsets.invoke 将各种协议、输入、连接错误包在同一层，不能凭包装文案判定服务掉线。
    if str(exc) == 'MCP 调用失败，请检查服务配置及参数' and getattr(exc, '__cause__', None):
        exc = exc.__cause__
    text = str(exc).lower()
    status = str(getattr(exc, 'status_code', None) or getattr(exc, 'code', ''))
    if not status:
        match = re.match(r'(?:http(?:/\d\.\d)?[ :]+(?:error )?)?([45]\d\d)\b', text)
        status = match[1] if match else ''

    def has(*keys):
        return any(k in text for k in keys)

    if isinstance(exc, (KeyboardInterrupt, InterruptedError)) or type(exc).__name__ == 'CancelledError' or has('取消', 'cancel'):
        return 'cancelled'
    if has('审批', '等待授权', '用户拒绝', '用户同意', '自动同意', '批准', 'approval'):
        return 'approval'
    if (isinstance(exc, PermissionError) or isinstance(getattr(exc, '__cause__', None), PermissionError) or status in ('401', '403') or
            has('权限', '授权', '不允许', '禁止', '提权', '私密', '鉴权', '拒绝访问', '不能访问', '仅限 l5',
                'permission', 'access denied', 'unauthorized', 'forbidden', 'authentication')):
        return 'permission'
    if isinstance(exc, files_flow.FileConflict) or has('版本冲突'):
        return 'conflict'
    if isinstance(exc, (FileNotFoundError, NotADirectoryError, IsADirectoryError)) or has('工作目录不存在', '项目目录不存在', '文件不存在', '路径无效'):
        return 'path'
    if isinstance(exc, workspace.ProgramNotStarted):
        return 'not_started'
    if isinstance(exc, subprocess.CalledProcessError) or has(
            '测试失败', '自检失败', '测试未通过', '退出码', 'test failed', 'tests failed', 'exit code'):
        return 'test_failed'
    if (isinstance(exc, (KeyError, TypeError, json.JSONDecodeError)) or status in ('400', '422') or
            has('参数', '格式无效', 'argument', 'parameter', 'invalid param', 'bad request', 'invalid input', 'must be')):
        return 'arguments'
    if status == '429' or has('限流', 'too many requests', 'rate limit'):
        return 'rate_limit'
    if isinstance(exc, (TimeoutError, subprocess.TimeoutExpired)) or status in ('408', '504') or has('超时', 'timed out', 'timeout'):
        return 'timeout'
    if (isinstance(exc, ConnectionError) or status in ('500', '502', '503') or
            has('服务不可用', '服务暂不可用', '服务暂时不可用', '连接中断', '连接失败', '连接被拒绝',
                'service unavailable', 'bad gateway', 'connection refused', 'connection reset')):
        return 'unavailable'
    if isinstance(exc, ValueError):
        return 'arguments'
    return 'io' if isinstance(exc, OSError) else 'unknown'


def classify(exc, *, started=False):
    """只返回固定文案。错误类型不能推翻运行时登记的副作用。"""
    code = 'timeout' if isinstance(exc, workspace.ProgramTimeout) else _code(exc)
    uncertain = bool(started or getattr(exc, 'started', False) or isinstance(exc, (workspace.ProgramTimeout, subprocess.TimeoutExpired))
                     or '程序运行超时' in str(exc))
    hint = '操作可能已生效，须先核实结果，未核实前严禁重试或改用其他工具重复执行。' if uncertain else _HINTS[code]
    return dict(code=code, hint=hint, uncertain=uncertain)


def alternative(name, args, tools, exc):
    """仅把确定缺程序的白名单参数向量转为本轮已有的只读工具；调用方仍须走正常调度。"""
    if (name != 'run_program' or not isinstance(tools, (dict, set, frozenset, list, tuple)) or name not in tools
            or not isinstance(args, dict) or args.keys() - {'program', 'arguments', 'folder', 'cwd', 'timeout'}
            or not isinstance(exc, workspace.ProgramNotStarted) or getattr(exc, 'started', False)
            or exc.__cause__ is not None or isinstance(exc.__context__, PermissionError) or _code(exc) != 'not_started'):
        return None
    program, argv = args.get('program'), args.get('arguments')
    folder, cwd = args.get('folder', ''), args.get('cwd', '')
    if (not isinstance(program, str) or not isinstance(argv, list) or not all(isinstance(a, str) for a in argv)
            or not isinstance(folder, str) or (folder and not re.fullmatch(r'D[1-9]\d?', folder))
            or not isinstance(cwd, str) or (cwd and not cwd.isprintable()) or len(cwd) > 2048
            or cwd.startswith(('\\', '//')) or '..' in re.split(r'[/\\]', cwd)
            or (Path(cwd).anchor and not Path(cwd).is_absolute()) or ':' in cwd[len(Path(cwd).drive):]):
        return None
    exe = program.lower().removesuffix('.exe') if os.name == 'nt' else program
    if exe not in ('git', 'rg') or not re.fullmatch(
            rf'未找到程序 {re.escape(program)}(?:，未执行。(?:请检查路径或改用其他工具，搜索代码可用 git grep 或 Python。)?)?', str(exc)):
        return None
    scope = {k: args[k] for k in ('folder', 'cwd') if k in args}
    if exe == 'git' and 'git' in tools:
        action = {('status',): 'status', ('status', '--short'): 'status', ('status', '-s'): 'status',
                  ('status', '-sb'): 'status', ('diff',): 'diff', ('diff', '--cached'): 'staged',
                  ('diff', '--staged'): 'staged'}.get(tuple(argv))
        if action:
            return dict(tool='git', args=dict(scope, action=action))
    if exe == 'rg' and 'search_code' in tools:
        # 不解释命令行、正则、多路径、过滤器或 shell 语法。搜索根沿用原 cwd。
        words = argv[:-1] if argv and argv[-1] == '.' else argv
        flags = words[:-1]
        fixed = '-F' in flags or '--fixed-strings' in flags
        if (words and len(flags) == len(set(flags)) and set(flags) <= {'-n', '-F', '--fixed-strings'}
                and re.fullmatch(r'\w[\w .-]{0,255}' if fixed else r'\w[\w -]{0,255}', words[-1])
                and words[-1] == words[-1].strip()):
            scope['path'] = scope.pop('cwd', '') or '.'
            return dict(tool='search_code', args=dict(scope, query=words[-1], regex=False, case_sensitive=True))
    return None


def fingerprint(room, name, args):
    """环境防重键，不是成功或授权凭据。挂载有序；不读取文件正文或导出环境变量。"""
    from . import devkit
    args = devkit.operation_args(name, args)
    mounts = []
    for raw in room.get('mounts', ()):
        try:
            require(Path(raw).is_absolute() and not str(raw).startswith(('\\\\', '//')), '非本机目录')
            base = Path(raw).resolve()
            info = base.stat()
            mounts.append((str(raw), str(base), info.st_dev, info.st_ino))
        except (ValueError, RuntimeError, OSError):
            mounts.append((str(raw), None))
    scope = {k: room.get(k) for k in ('id', 'level', 'deny_files', 'mode', 'tool_plan', 'tool_allow', 'mcp_tools')}
    try:
        cwd = os.getcwd()
    except OSError:
        cwd = None
    env = [sys.platform, sys.executable, sys.version_info[:3], sys.prefix, cwd,
           *(os.environ.get(k) for k in ('PATH', 'PATHEXT', 'VIRTUAL_ENV', 'CONDA_PREFIX', 'PYTHONPATH'))]
    if name in ('run_program', 'project_test', 'git') and not mounts:
        env.append(os.path.expanduser('~'))
    raw = json.dumps([name, args, scope, mounts, env], sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(raw.encode()).hexdigest()[:24]


def _rows(receipt):
    if isinstance(receipt, workspace.WriteResult):
        receipt = dict(after_sha=receipt.after_sha)
    elif isinstance(receipt, edit_tools.Result):
        receipt = receipt.changes
    if isinstance(receipt, dict):
        receipt = receipt.get('changes', [receipt])
    require(isinstance(receipt, (list, tuple)) and 1 <= len(receipt) <= 16 and
            all(isinstance(r, dict) and 'after_sha' in r for r in receipt), '缺少文件回执')
    return list(receipt)


def _matches(row, room, folder, name, path, single):
    # 只比对回执字段，绝不根据历史或外来回执打开另一条路径。
    if 'room_id' in row and row['room_id'] != room.get('id'):
        return False
    if 'rel_path' in row or 'area_folder' in row:
        base, rel = workspace.location(room, folder, path)
        return row.get('area_folder') == str(base or '') and row.get('rel_path') == rel
    return (row.get('folder', folder) == folder and row.get('path', name if single else None) == name
            and (single or 'folder' in row))


def _check_edit(item, current, row):
    edits = item['edits']
    require(isinstance(edits, list) and 1 <= len(edits) <= 64 and all(
        isinstance(e, dict) and e.keys() == {'oldText', 'newText'} and e['oldText'] and
        all(isinstance(s, str) and '\0' not in s for s in e.values()) for e in edits), '编辑参数无效')
    if row is not None:
        require('path' in row or 'rel_path' in row, '缺少回执路径')
        if 'version' in item and 'before_sha' in row:
            require(row['before_sha'] == item['version'], '基线不符')
        text = edit_tools._lf(edit_tools._text(current))
        require(all(edit_tools._lf(e['newText']) in text for e in edits), '编辑结果不符')
        if 'before_content' in row:
            from .file_restore import _content
            require(edit_tools._edit(_content(row, 'before'), edits) == current, '历史与编辑不符')
        return
    # 无回执时必须能唯一反推原文、对上已知全文版本并正向逐字复原；仅出现 newText 不算证据。
    require(item.get('version'), '缺少基线')
    before = edit_tools._edit(current, [dict(oldText=e['newText'], newText=e['oldText']) for e in edits])
    require(files_flow.version(before) == item['version'] and edit_tools._edit(before, edits) == current, '无法核实编辑')


def verify(room, call, receipt=None):
    """仅核对当前结果，不证明归因或授权。receipt 仅接受宿主为本次调用匹配的回执/历史，不从 call 取证。"""
    try:
        name, args = call['tool'], call['args']
        if (name not in ('write_file', 'edit_file', 'apply_patch') or not isinstance(args, dict)
                or not areas.valid_level(room.get('level')) or room['level'] < 2 or room.get('deny_files')
                or room.get('mode', 'controlled') != 'controlled' or room.get('portal') or room.get('id') == 'main'
                or not {name, 'read_file'} <= toolsets.select(room, workspace.tools(room, False)).keys()):
            return 'unknown'
        if name == 'apply_patch':
            require(args.keys() <= {'folder', 'files'}, '批次参数无效')
            items = args['files']
        else:
            items = [args]
        require(isinstance(items, list) and 1 <= len(items) <= 16, '文件数量无效')
        bound = isinstance(receipt, workspace.WriteResult)
        if isinstance(receipt, dict):
            if 'environment' in receipt:
                require(fingerprint(room, name, args) == receipt['environment'], '调用环境不符')
                bound = True
            if '_receipt' in receipt:
                key = json.dumps([name, args], sort_keys=True, ensure_ascii=False).encode()
                require(receipt['_receipt'] == hashlib.sha256(key).hexdigest()[:20], '回执与调用不符')
                bound = True
        rows = [] if receipt is None else _rows(receipt)
        require(not rows or len(rows) == len(items), '回执数量不符')
        seen = set()
        with files_flow._lock:
            for item in items:
                keys = {'folder', 'path', 'content'} if name == 'write_file' else {'folder', 'path', 'edits', 'version'}
                require(isinstance(item, dict) and item.keys() <= keys, '条目无效')
                folder, ref = item.get('folder', args.get('folder', '')), item['path']
                path = edit_tools._resolve(room, folder, ref)
                workspace.require_writable(room, path)
                require(path not in seen, '路径重复')
                seen.add(path)
                current = files_flow.snapshot(path)
                require(current is not None, '文件缺失')
                row = None
                if rows:
                    row, = [r for r in rows if _matches(r, room, folder, ref, path, len(items) == 1)]
                    rows.remove(row)
                    require(files_flow.version(current) == row['after_sha'], '当前文件与回执不符')
                if name == 'write_file':
                    text = args['content']
                    require(isinstance(text, str) and len(text) <= 60000, '目标文本无效')
                    # 三方合并可能改变正文；只有绑定本次调用的宿主提交回执可替代原目标文本。
                    require(bound or current == text.encode(), '目标文本不符')
                else:
                    _check_edit(item, current, row)
        return 'confirmed'
    except (KeyError, TypeError, ValueError, AttributeError, RuntimeError, OSError, OverflowError):
        return 'unknown'


_COOLDOWN = 30


def succeeded(node, name):
    """只清除本节点该工具的连续失败计数。"""
    state = node.get('tool_outages', {})
    state.pop(name, None)
    if not state:
        node.pop('tool_outages', None)


def blocked(node, name):
    entry = node.get('tool_outages', {}).get(name)
    if not name.startswith('mcp_') or not entry:
        return False
    if not 0 <= time.time() - entry['at'] < _COOLDOWN:
        succeeded(node, name)
        return False
    return entry['count'] >= 2


def failed(node, name, exc):
    """仅登记外部 MCP 服务连续不可用；本地命令、工具业务错误、审批等都不能触发熔断。"""
    if not name.startswith('mcp_') or blocked(node, name):
        return
    if (str(exc) == '任务超时' or isinstance(exc, subprocess.TimeoutExpired)
            or _code(exc) not in ('unavailable', 'timeout', 'rate_limit')):
        succeeded(node, name)
        return
    state = node.setdefault('tool_outages', {})
    state[name] = dict(count=state.get(name, {}).get('count', 0) + 1, at=time.time())
