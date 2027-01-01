"""工具可见性、调用风险与授权变更检测。这里不签发权限，也不执行工具。"""
import re

from . import devkit, project_tools, tool_recovery, toolsets


# 常规任务保留沟通、审批、交付入口；明确的单文件操作可以按需发现其余授权工具。
_FILES = devkit.READ | {'list_files'}
_EDIT = devkit.EDIT | {'write_file'}
_PROGRAM = devkit.PROGRAM | {'run_program', 'run_test'}
_GROUPS = (
    (r'网页|浏览器|首帧|交互验收|html|browser_test', {'browser_test'}),
    (r'生图|绘图|画一|绘制|参考图|插画|贴图|素材|生成.{0,8}图|generate_image', {'generate_image'}),
    (r'课程|学习进度|oit|course', {'courses', 'progress'}),
    (r'定时|提醒|闹钟|计划任务|周期任务|查看计划|每[天周月日]|schedule|timer',
     {'schedule_task', 'list_schedules', 'cancel_schedule'}),
    (r'记忆|记住|记下|偏好|习惯|remember', {'remember'}),
    (r'建房|招聘|新员工|招募|增员|减员|下级|子代理|(?:新建|增加|创建|删除|移除|归档).{0,12}员工|create_room|archive_room', {'create_room', 'archive_room'}),
    (r'查找|读取|查看文件|文件|目录|代码|源码|搜索|工作区|定位|file|search|read', _FILES),
    (r'修改|写入|写文件|写一个|改写|编辑|修复|修正|开发|实现|重构|补丁|删除|重命名|移动|复制|恢复|新建|创建文件|edit|patch|write', _EDIT),
    (r'运行|程序|命令|编译|构建|测试|自检|复测|回归|脚本|终端|test|build|run_program', _PROGRAM),
    (r'版本控制|分支|暂存|提交代码|推送|git', {'git'}),
)
_OPTIONAL = set().union(*(names for _, names in _GROUPS))
_DISCOVERY = 'discover_tools'
_MAX_HITS = 8
_MAX_PINS = 12


def _related(text):
    return {name for pattern, names in _GROUPS if re.search(pattern, text) for name in names}


def _pins(node, tools):
    # 旧快照、同名重配和已经撤销的工具都不能提供签名。
    names = node.get('discovered_tools', [])
    if not isinstance(names, list):
        return []
    return [k for k in names[:_MAX_PINS] if isinstance(k, str) and k in tools and k != _DISCOVERY]


# 只对指向一个已有文件的短编辑请求启用。不能靠扩展名白名单判断文件类型。
_FILE_TARGET = re.compile(r'(?:[\w-]+[/\\])*(?:[\w-]+\.)+[a-z][a-z0-9_-]{0,15}(?![a-z0-9_.])')


def _single_edit(text, node):
    if (len(text) > 640 or node.get('parent') or node.get('files') or node.get('attachments')
            or node.get('handoff_id') or node.get('self_correct') or node.get('last_tool_error')):
        return False
    from . import verifier
    # 和验收共用否定范围，不因“不要委派、不运行命令”加载执行和协作工具。
    intent, _ = verifier._action_text(text)
    if not re.search(r'修改|改写|编辑|追加|替换|增加一行|补一行|改成|改为|\b(?:edit|append|replace)\b', intent):
        return False
    targets = {name.replace('\\', '/') for name in _FILE_TARGET.findall(text)}
    if len(targets) != 1:
        return False
    return not re.search(r'多[个份]|批量|全局|跨文件|重构|重写|重命名|新建|创建|复制|移动|删除文件|搜索|目录|查找|'
                         r'委派|派发|委托|分工|协作|评审|验收|测试|运行|命令|脚本|执行|编译|构建|提交|推送|'
                         r'\b(?:git|test|run|build|create|dispatch|mcp)\b', intent)


def candidates(tools):
    """只提供现有权限内可按需展开的工具名，不带路径、签名或扩展说明。"""
    return {name for name in tools if name in _OPTIONAL or name.startswith('mcp_')}


def focus(room, tools, message, *, stage='', provider='', node=None, suggested=()):
    """从当前完整授权表生成独立视图；绝不把此视图当下一轮授权表。"""
    node = node or {}
    plan = room.get('tool_plan', 'auto')
    if plan == 'chat' or not tools:
        return {}
    if plan == 'auto' and not (stage or node.get('parent') or node.get('steps')):
        if not devkit.focus(tools, message, node.get('criterion'), node.get('files') or node.get('attachments')):
            return {}

    text = f'{stage} {message}'.casefold()
    keep = set(_pins(node, tools))
    hidden = set()
    compact = (plan == 'auto' and {'read_file', 'edit_file'} <= tools.keys()
               and _single_edit(f"{text} {node.get('criterion') or ''}".casefold(), node))
    # 仅对显式绑定写入回执的主管阶段收窄，不根据标题猜测可跳过验收或审批。
    bound_write = (plan == 'auto' and node.get('stage_write') and not node.get('parent')
                   and 'read_file' in tools and ('write_file' in tools or 'edit_file' in tools)
                   and not node.get('self_correct') and not node.get('last_tool_error'))
    if compact or bound_write:
        hidden.update(tools)
        keep.update(('read_file', 'edit_file'))
        if bound_write:
            keep.update(('list_files', 'write_file', 'read_result'))
        if stage or bound_write:
            keep.add('update_plan')
    elif plan == 'auto':
        # 语义提示只补充初始自动方案；阶段约束、显式点名、发现记录和只读纠错始终优先。
        related = _related(text)
        if suggested and not stage and not node.get('instructions'):
            related.update(candidates(tools).intersection(suggested))
        # 不明需求保留通用读写；明确查询时按阶段逐步展开编辑和程序工具。
        hidden.update(_OPTIONAL)
        keep.update(related)
        if not related:
            keep.update(_FILES | _EDIT | _PROGRAM)
        if related & (_EDIT | _PROGRAM):
            keep.update(_FILES)
        if related & _EDIT:
            keep.update(_PROGRAM)
        if provider == 'demo':
            keep.update(('courses', 'progress'))

    # agy 在 Windows 通过命令行接收完整文本，先少带一些最长可达 800 字的扩展说明。
    extensions = [k for k in tools if k.startswith('mcp_')]
    limit = 3 if provider == 'agy' else _MAX_HITS
    if plan == 'auto' or len(extensions) > limit:
        hidden.update(extensions)
        if re.search(r'mcp|扩展|第三方|外部工具', text):
            keep.update(extensions[:limit])
    explicit = set(re.findall(r'[a-z0-9_-]+', stage.casefold() if bound_write else text))
    keep.update(k for k in tools if k.casefold() in explicit)
    visible = {k: v for k, v in tools.items() if k != _DISCOVERY and (k not in hidden or k in keep)}
    if plan == 'auto' and node.get('retry_reads_only'):
        # 读写冲突后的下一轮只展示读取侧，原授权表与之后的写入校验不变。
        for name in _EDIT:
            visible.pop(name, None)
    if hidden.intersection(tools).difference(visible):
        visible[_DISCOVERY] = 'query?'
    return visible


def discover(node, tools, args):
    """有界、节点内的工具检索。只记录名字，下次展示仍使用当时的授权和签名。"""
    query = args.get('query', '') if isinstance(args, dict) else None
    if not isinstance(query, str) or len(query) > 120 or args.keys() - {'query'}:
        raise ValueError('query 请使用不超过 120 字的工具名或用途关键词')
    query = query.strip().casefold()
    catalog = toolsets.catalog()
    # 指定工具名时只匹配该名，避免把未授权的 write_file 模糊匹配到 read_file。
    exact = query in catalog or query in tools or query.startswith('mcp_') and query != 'mcp_'
    related = _related(query)
    if query in ('文件', 'file', 'files'):
        related.update(_EDIT)
    previous = _pins(node, tools)
    matches = []
    for name, fields in tools.items():
        if name == _DISCOVERY:
            continue
        key = name.casefold()
        description = catalog.get(name, '')
        if not query:
            rank = int(name in previous)
        elif query == key:
            rank = 0
        elif exact:
            continue
        elif query in key:
            rank = 1
        elif name in related:
            rank = 2
        elif query in description.casefold() or (name.startswith('mcp_') and query in fields.casefold()):
            rank = 3
        else:
            continue
        matches.append((rank, name))
    if not matches:
        return '本节点没有匹配的已授权工具。可换用工具名或更短的用途关键词。'
    matches.sort()
    hits = [k for _, k in matches[:_MAX_HITS]]
    node['discovered_tools'] = list(dict.fromkeys(hits + previous))[:_MAX_PINS]
    rows = ['以下工具下一轮可用，仍须按原权限审批。']
    for name in hits:
        signature = tools[name].partition(':')[0]
        label = catalog.get(name, '外部扩展，须单独确认' if name.startswith('mcp_') else '')
        rows.append(f'{name}({signature[:180]}) {label[:120]}')
    if len(matches) > len(hits):
        rows.append(f'共 {len(matches)} 项，请按名称细查：' + '、'.join(k for _, k in matches[len(hits):])[:1000])
    return '\n'.join(rows)


_READ = devkit.READ | {_DISCOVERY, 'list_files', 'list_artifacts', 'read_artifact', 'read_handoff',
                       'list_connections', 'get_task_status', 'inspect_subtasks', 'read_subtask_result', 'read_whiteboard',
                       'courses', 'progress', 'list_schedules'}


def effect(name, args):
    """批次调度的影响等级；不会授予工具、放宽审批或代替执行器复验。"""
    if not isinstance(args, dict) or not isinstance(name, str):
        return 'R5'
    if (name in _FILES or (name == 'file_manage' and args.get('action') == 'stat')
            or project_tools.read_query(name, args)):
        return 'R1'
    if name in _READ:
        return 'R0'
    if name in ('update_plan', 'create_artifact'):
        return 'R2'
    if name in _EDIT or (name == 'git' and args.get('action') in ('stage', 'commit')):
        return 'R3' if risk(name, args) == 'write' else 'R5'
    if name in ('run_test', 'run_program', 'project_test', 'browser_test'):
        return 'R4'
    return 'R5'


# 程序参数是独立字符串，不把路径、提交说明或搜索词一概解释为 shell。
_DANGEROUS = re.compile(
    r'\b(?:rm|rmdir|unlink|shred|del|erase|rd|remove-item|clear-content|(?<!\.)format(?!\s*[=(])|diskpart|mkfs|dd|'
    r'curl|wget|scp|sftp|ftp|rsync|ssh|rclone|send-mailmessage|invoke-webrequest|invoke-restmethod|iwr|irm|'
    r'publish|upload|git\s+(?:push|clean|rm)|git\s+reset\s+--hard)\b'
    r'|\.(?:remove|unlink|rmdir|rmtree|rmSync|unlinkSync|delete|post|put|sendmail|urlopen)\s*\('
    r'|\b(?:https?|ftp)://|(?:^|\s)[-/]enc(?:odedcommand)?\b', re.I)
_INTERPRETERS = {'cmd', 'pwsh', 'powershell', 'bash', 'sh', 'zsh', 'wsl', 'env', 'node', 'py', 'ruby', 'perl', 'xargs'}
_PACKAGES = re.compile(r'\b(?:pip[\d.]*|npm|yarn|pnpm|cargo|twine|docker|dotnet|winget|choco)\s+'
                       r'(?:install|add|publish|upload|push|uninstall)\b')


def _program_risk(args):
    program, argv = args.get('program'), args.get('arguments', [])
    if not isinstance(program, str) or not isinstance(argv, list) or not all(isinstance(s, str) for s in argv):
        return 'critical'
    exe = re.split(r'[/\\]', program.strip())[-1].casefold().removesuffix('.exe').removesuffix('.com')
    command = ' '.join(argv).casefold()
    if not exe or _DANGEROUS.fullmatch(exe):
        return 'critical'
    if exe == 'git':
        # 匹配子命令而不是任意参数（例如 git grep push）。
        words = iter(argv)
        for word in words:
            if word in ('-C', '-c', '--git-dir', '--work-tree'):
                next(words, None)
            elif not word.startswith('-'):
                if word.casefold() in ('push', 'clean', 'rm', 'send-email', 'commit', 'add') or (
                        word == 'reset' and '--hard' in argv):
                    return 'critical'
                break
    if exe in _INTERPRETERS or exe.startswith('python'):
        if _DANGEROUS.search(command) or _PACKAGES.search(command):
            return 'critical'
    if ((exe == 'find' and '-delete' in argv) or exe in ('npx', 'pipx') or
            _PACKAGES.match(exe + ' ' + command)):
        return 'critical'
    # L5 已单独授权程序执行。一般程序不降为只读，也不强制每次重批。
    return 'write'


def program_reason(args):
    """只描述触发审批的信号，不把字符串命中误报成已经发生的操作。"""
    command = ' '.join([args.get('program', ''), *args.get('arguments', [])]).lower()
    reasons = []
    if _PACKAGES.search(command):
        reasons.append('安装、卸载或发布')
    if re.search(r'\b(?:https?|ftp)://|\b(?:curl|wget|scp|ssh|upload|push)\b|\.(?:post|put|urlopen)\s*\(', command):
        reasons.append('网络地址或数据传输')
    if re.search(r'\b(?:rm|rmdir|rmtree|unlink|del|delete|remove|remove-item|erase|shred|diskpart|mkfs)\b', command):
        reasons.append('删除或清理文件')
    return '命令涉及' + '、'.join(reasons or ['需单独核实的本机操作']) + '，请核对实际目标。'


def risk(name, args):
    """只加严审批，不绕过原有工具的授权、版本校验、预览与逐项审批。"""
    if not isinstance(name, str) or not isinstance(args, dict) or name.startswith('mcp_'):
        return 'critical'
    if name in _READ:
        return 'read'
    action = args.get('action')
    if name == 'file_manage':
        if action == 'stat':
            return 'read'
        return 'write' if action in ('copy', 'mkdir', 'move', 'rename', 'restore') else 'critical'
    if name == 'git':
        if project_tools.read_query(name, args):
            return 'read'
        return 'write' if action in ('stage', 'commit') else 'critical'
    if name in ('run_test', 'generate_image', 'browser_test'):
        # 与界面高风险标签保持一致，避免自动同意放行本地自检脚本。
        return 'critical'
    if name == 'project_test':
        if project_tools.read_query(name, args):
            return 'read'
        return 'write' if action in ('run', 'rerun', 'syntax', 'build') else 'critical'
    if name == 'run_program':
        return _program_risk(args)
    return 'write' if name in toolsets.catalog() else 'critical'


def stamp(room, tools):
    """绑定有效员工、授权环境和完整签名，不绑定裁剪结果、消息或界面状态。"""
    fields = ('profile', 'backup', 'portal', 'agent', 'workspace', 'bridge', 'delegate',
              'accept', 'tool_protocol', 'mcp_bindings', 'extensions', 'grants')
    scope = {k: room.get(k) for k in fields}
    # 复用有序 D1/D2、真实根目录身份、等级、模式、方案、扩展名单与进程环境的核验。
    return tool_recovery.fingerprint(room, 'capabilities', dict(scope=scope, tools=tools))
