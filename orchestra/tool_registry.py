"""统一授权清单的工具定义、入参和回执；不决定授权、不执行工具。"""
import copy
import json
import re

from . import devkit, relations

DESCRIPTIONS = {
    "discover_tools":"在本轮已授权清单中按关键词发现可用工具及其参数；省略 query 查看清单，不会授予新权限",
    "update_plan":"按需记录或调整工作进度。完整 stages 和增量 changes 二选一，不替代验收或授权",
    "follow_up":"给直属员工追加要求；在办直接追加，已交付或受阻则沿原工作链返工。多项工作用 task_id 指定；新任务用 request_task", "report_progress":"向直属上级报告阶段进度并继续工作",
    "broadcast_down":"向有委派权限的直属下属广播统一规范或背景",
    "ask_user":"合并请示缺失信息，主管先答；可用 fields 提交信息表，link/login 仅限官网 HTTPS 入口，严禁索取凭据", "notify_user":"不等待答复，直接通知主管",
    "escalate":"沿监督链上报阻塞与解决建议", "submit_final_result":"向主管交付最终成果，可选附带 artifact_id",
    "request_review":"委托具有审核关系的员工独立检查成果，可选附带 artifact_id",
    "create_artifact":"创建独立版本化成果对象，返回编号和版本号",
    "list_artifacts":"列出当前任务下的全部成果元数据",
    "read_artifact":"按编号读取当前任务的完整成果内容",
    "review_artifact":"对指定成果提交 approve 或 reject 审核结论（仅审查节点可用）",
    "dispatch_parallel":"一次并行派发 2 至 6 个相互独立的子任务，主管可继续独立工作",
    "dispatch_plan":"按依赖编排多个串行/并行子任务（DAG），支持 depends_on 指定前置步骤 id",
    "create_room":"创建直属员工，模型限 available_profiles，默认继承运行属性，不授予文件或 MCP 权限。visible=false 仅在本任务有效，true 为固定员工",
    "archive_room":"归档自己的直属下级；运行中任务、下级或未交接成果会阻止归档",
    "write_whiteboard":"记录本任务跨员工共享的阶段结论或约束变化", "read_whiteboard":"查询本任务共享白板",
    "list_connections":"查询连接员工、模型与用途备注、忙闲、接收状态及允许动作", "get_task_status":"查询任务进展事件流",
    "inspect_subtasks":"检查下属与子任务的最新状态、耗时、工具操作和交付版本；完整正文按 task_id 回查",
    "wait_subtasks":"等待已派发的直属子任务，不调用模型轮询。默认等待全部，可按 targets 指定；mode=any 等待任意新交付或受阻回执",
    "read_subtask_result":"按子任务编号分页读取直属或后代下属的完整交付正文",
    "send_message":"向已连接员工发送单向消息或指示；对方回复会返回给你继续决策（不会直接结束整个任务）",
    "request_task":"向已连接的员工正式委托子任务，交付回到你的工作上下文",
    "handoff_file":"向允许普通通信的员工交接工作区文件只读快照",
    "read_handoff":"读取本任务发给该员工的只读交接包",
    "share_artifact":"携带 artifact_id 交接该员工成果，否则仅发送通知", "request_approval":"提交业务方案，优先由直属主管审议",
    "submit_result":"静默提交工作成果", "remember":"申请记录长期记忆（scope 可选 work 工作记忆 或 persona 个性记忆，默认 work）",
    "list_files":"列出目录", "read_file":"读取授权范围内的文本", "write_file":"写入授权范围内的文本",
    "generate_image":"调用配置的生图模型新建工作区 PNG，逐次审批并可能计费。需参考图时 references 必须填本次收到的图片编号数组（从 1 开始，不计文本），纯文字填 []，禁止悄悄降级",
    "run_program":"L5：优先使用专用工具，否则直接运行目标程序，不默认用 PowerShell 包装。arguments 为独立字符串参数数组，cwd 为工作目录，不解析 shell 语法",
    "run_test":"运行指定自检", "request_access":"申请更多权限",
    "courses":"查询 OIT 课程", "progress":"查询学习进度",
    "schedule_task":"按用户明确要求创建单次或周期定时任务，需批准；后台无文件、委托、MCP 权限",
    "list_schedules":"查看当前员工的后台定时任务",
    "cancel_schedule":"取消当前员工的后台定时任务，需要用户批准",
}

PLAN_SIGNATURE = 'stages?,changes?,revision?,reason?'


def _stage_list(*required):
    return dict(type='array', minItems=1, maxItems=24, items=dict(
        type='object', required=list(required), additionalProperties=False, properties=dict(
            id=dict(type='string', pattern='^S[0-9]{2,12}$', description='已有阶段沿用编号，新增省略'),
            title=dict(type='string', minLength=1, maxLength=120),
            status=dict(type='string', enum=['待办', '进行中', '已完成', '受阻']),
            note=dict(type='string', maxLength=240, description='结果或阻塞原因、已试方案与恢复步骤'),
            resume_on=dict(type='string', maxLength=300, description='仅受阻阶段：file:D1/待到达文件 或 test:自检名；空串解除'),
            on_success=dict(type='string', maxLength=300, description='write:D1/相对路径、test:自检名或 dispatch，空串解除绑定'))))


_PARAM_SPECS = {
    ("generate_image", "prompt"): dict(type="string", minLength=1, maxLength=4000),
    ("generate_image", "references"): dict(type="array", maxItems=12, items=dict(type="integer", minimum=1, maximum=12)),
    ("generate_image", "aspect_ratio"): dict(type="string", enum=["1:1", "3:2", "4:3", "3:4", "16:9", "9:16"]),
    ("discover_tools", "query"): dict(type="string", maxLength=120, description="按工具名或用途搜索的关键词"),
    ("create_room", "actions"): dict(type="array", items=dict(type="string", enum=list(relations.ACTIONS))),
    ("create_room", "visible"): dict(type="boolean", description="默认 true 为固定员工，false 为本任务临时子代理"),
    ("create_room", "delegate"): dict(type="boolean"),
    ("archive_room", "target"): dict(type="string", minLength=1, maxLength=48),
    ("create_room", "context"): dict(type="string", enum=["separate", "shared", "task", "none"]),
    ("create_room", "timeout"): dict(type="integer", minimum=10, maximum=1800),
    ("create_room", "retries"): dict(type="integer", minimum=0, maximum=10),
    ("create_room", "cooldown_reset"): dict(type="boolean"),
    ("create_room", "cooldown_minutes"): dict(type="integer", minimum=1, maximum=120),
    ("create_room", "cooldown_cycles"): dict(type="integer", minimum=0, maximum=10),
    ("create_room", "auto_compact"): dict(type="boolean"),
    ("create_room", "compact_percent"): dict(type="integer", minimum=1, maximum=100),
    ("read_result", "offset"): dict(type="integer", minimum=0),
    ("read_result", "limit"): dict(type="integer", minimum=1, maximum=24000),
    ("git", "paths"): dict(type="array", minItems=1, maxItems=64, items=dict(type="string")),
    ("project_test", "action"): dict(type="string", enum=["discover", "run", "rerun", "build", "syntax"]),
    ("read_file", "start_line"): dict(type="integer", minimum=1, description="起始行，从 1 开始"),
    ("read_file", "end_line"): dict(type="integer", minimum=1, description="结束行，含本行"),
    ('update_plan', 'stages'): _stage_list('title', 'status'),
    ('update_plan', 'changes'): _stage_list('id'),
    ('update_plan', 'revision'): dict(type='integer', minimum=0, description='预期当前计划版本，过期拒绝'),
    ('update_plan', 'reason'): dict(type='string', maxLength=240, description='增删、合拆或无新依据回退时必填'),
    ("run_program", "arguments"): dict(type="array", items=dict(type="string"), description="每个参数单独一项"),
    ("review_artifact", "verdict"): dict(type="string", enum=["approve", "reject"], description="审核结论"),
    ("remember", "scope"): dict(type="string", enum=["work", "persona"], description="记忆类型"),
    ("schedule_task", "minutes"): dict(type="integer", minimum=1, maximum=525600, description="延时分钟数，周期任务至少 5 分钟"),
    ("schedule_task", "once"): dict(type="boolean", description="仅执行一次为 true，默认循环"),
    ("schedule_task", "target"): dict(type="string", description="目标员工名称，可省略为当前员工"),
    ("schedule_task", "message"): dict(type="string", description="每次执行时发送给员工的任务"),
    ("list_schedules", "target"): dict(type="string", description="目标员工名称，可省略为当前员工"),
    ("cancel_schedule", "id"): dict(type="string", description="定时任务编号"),
    ("cancel_schedule", "target"): dict(type="string", description="目标员工名称，可省略为当前员工"),
    ("create_artifact", "kind"): dict(type="string", enum=["text", "code", "design", "report", "file_manifest", "other"], description="成果类型"),
    ("wait_subtasks", "mode"): dict(type="string", enum=["all", "any"]),
    ("wait_subtasks", "targets"): dict(type="array", minItems=1, maxItems=32, items=dict(type="string", minLength=1, maxLength=128), description="员工名、员工编号或子任务编号"),
    ("request_task", "write_paths"): dict(type="array", maxItems=32, items=dict(type="string"), description="拟修改的工作区相对路径，不授予权限"),
    ("follow_up", "task_id"): dict(type="string", minLength=1, description="原直属子任务编号，自动接续该链最新版本"),
    ("inspect_subtasks", "target"): dict(type="string", description="可选，按员工名称或编号过滤"),
    ("inspect_subtasks", "include_steps"): dict(type="boolean", description="是否附带下属近期工具足迹"),
    ("read_subtask_result", "task_id"): dict(type="string", description="子任务编号、alias 或 result_id"),
    ("read_subtask_result", "offset"): dict(type="integer", minimum=0, description="字符偏移，从 0 开始"),
    ("read_subtask_result", "limit"): dict(type="integer", minimum=1, maximum=24000, description="单页读取字符数，默认 6000"),
    ("dispatch_parallel", "items"): dict(
        type="array", minItems=2, maxItems=6,
        description="2 至 6 个独立子任务；示例：[{\"target\":\"员工名\",\"message\":\"完整指令\"}]",
        items=dict(
            type="object", required=["target", "message"], additionalProperties=False,
            properties=dict(
                write_paths=dict(type="array", maxItems=32, items=dict(type="string"), description="拟修改的相对文件路径，仅用于调度，不授予权限"),
                id=dict(type="string"), lightweight=dict(type="boolean"), artifact_id=dict(type="string"),
                target=dict(type="string", description="已连接的员工名称"),
                message=dict(type="string", description="交给该员工的指令"),
                action=dict(type="string", enum=["send", "delegate", "notice", "review"], description="连线动作"),
            ),
        ),
    ),
    ("dispatch_plan", "steps"): dict(
        type="array", minItems=1, maxItems=8,
        description="支持串行、并行与汇聚依赖的步骤列表；前置步骤完成后会自动把输出注入后续步骤",
        items=dict(
            type="object", required=["target", "message"], additionalProperties=False,
            properties=dict(
                write_paths=dict(type="array", maxItems=32, items=dict(type="string"), description="拟修改的相对文件路径，仅用于调度，不授予权限"),
                id=dict(type="string", description="步骤短代号，默认按顺序 s1、s2 等"),
                lightweight=dict(type="boolean"),
                target=dict(type="string", description="已连接的员工名称"),
                message=dict(type="string", description="交给该员工的任务指令"),
                action=dict(type="string", enum=["send", "delegate", "notice", "review"], description="可选，默认按连接授权推断"),
                depends_on=dict(type="array", items=dict(type="string"), description="可选，须等待的前置步骤 id 列表"),
            ),
        ),
    ),
}


_MCP = '外部 MCP 工具，arguments 为 JSON 对象字符串，无参数传 "{}"'


def description(name):
    """目录项不携带权限；开发工具的说明以其扩展模块为准。"""
    if name.startswith('mcp_'):
        return _MCP
    return devkit.definitions()[1].get(name, DESCRIPTIONS.get(name, '扩展工具'))


# 员工声明的是本次交付引用的成功操作，不是工具权限或执行证据。
DELIVERY_FIELDS = {
    'partial': dict(type='boolean', description='仅交回部分成果或受阻时为 true'),
    'claims': dict(type='array', maxItems=8, items=dict(type='string', enum=[
        'write_file', 'create_artifact', 'run_program', 'run_test', 'project_test', 'browser_test',
        'browser_interaction', 'reference_image']),
        description='本次声称实际成功的操作，不含引用、失败或计划'),
    'dispatched': dict(type='integer', minimum=0, maximum=1000, description='主管声称实际派工的不同员工数'),
}


def delivery_fields(data):
    return {k: _coerce(data[k], spec, k) for k, spec in DELIVERY_FIELDS.items() if k in data}


def _parameter(name, key, detail):
    if name in ('submit_result', 'submit_final_result') and key in DELIVERY_FIELDS:
        return DELIVERY_FIELDS[key]
    if key == 'timeout' and name in devkit.TIMED:
        return dict(type='integer', minimum=1, maximum=86400, description='本次执行时限（秒），按工作量和冷启动开销填写，不延长用户总时限')
    if (name, key) == ('ask_user', 'fields'):
        from .forms import FIELD_SCHEMA
        return FIELD_SCHEMA
    if (name, key) == ('follow_up', 'write_paths'):
        return _PARAM_SPECS['request_task', key]
    if key == 'wait' and name in ('request_task', 'dispatch_plan', 'dispatch_parallel', 'follow_up'):
        return dict(type='boolean', description='明确需要立即等齐可传 true；异步主管默认后台派发')
    spec = dict(devkit.param(name, key) or {})
    spec.update(_PARAM_SPECS.get((name, key), {}))
    spec.setdefault('type', 'string')
    if name == 'run_test' and key == 'name' and detail:
        spec['enum'] = [s.strip() for s in detail.split(',') if s.strip()]
    if name == 'create_room' and key in ('policy', 'color'):
        from . import board
        spec['enum'] = list(board.POLICIES if key == 'policy' else board.THEMES)
    if name.startswith('mcp_') and key == 'arguments':
        spec['description'] = _MCP
    return spec


def schema(name, fields):
    """签名由当前轮授权层提供。冒号之后是说明，绝不把说明当字段解析。"""
    signature, _, detail = fields.partition(':')
    props, required = {}, []
    for token in signature.split(','):
        token = token.strip()
        if not token:
            continue
        key = token.removesuffix('?')
        props[key] = _parameter(name, key, detail.strip())
        # 旧工作区签名把 folder 标为必填，实际允许单目录省略；多目录仍由宿主校验。
        if key == 'folder' and name in ('list_files', 'read_file', 'write_file', 'run_test', 'handoff_file'):
            continue
        if not token.endswith('?'):
            required.append(key)
    spec = dict(type='object', properties=copy.deepcopy(props), required=required, additionalProperties=False)
    if name == 'update_plan' and 'changes' in props:
        spec['oneOf'] = [dict(required=['stages']), dict(required=['changes'])]
    return dict(name=name, description=description(name) + '，参数：' + fields, inputSchema=spec)


def schemas(tools):
    for name, fields in tools.items():
        yield schema(name, fields)


def _type_hint(spec):
    if 'enum' in spec:
        return '|'.join(spec['enum'])
    kind = spec['type']
    if kind == 'object':
        return '{' + _fields_hint(spec) + '}'
    if kind == 'array':
        return '[' + _type_hint(spec['items']) + ']'
    return kind


def _fields_hint(spec):
    parts = []
    for key, prop in spec['properties'].items():
        field = key if key in spec['required'] else key + '?'
        if prop['type'] != 'string' or 'enum' in prop:
            field += ':' + _type_hint(prop)
        parts.append(field)
    return ','.join(parts)


def hints(tools):
    """JSON/CLI 用简写声明避免重复放入完整 JSON Schema。"""
    result = {}
    for item in schemas(tools):
        name = item['name']
        signature = _fields_hint(item['inputSchema'])
        detail = tools[name].partition(':')[2].strip()
        if detail and name != 'run_test':
            signature += ': ' + detail
        result[name] = signature + ' — ' + description(name)
    return result


def _decode(value, path):
    try:
        return json.loads(value)
    except (ValueError, RecursionError):
        raise ValueError(f'{path} 不是合法 JSON') from None


def _coerce(value, spec, path):
    """仅按声明转换类型。包括内容、补丁、命令参数在内的字符串保持原样。"""
    kind = spec['type']
    if kind in ('object', 'array') and isinstance(value, str):
        value = _decode(value, path)
    if kind == 'object':
        if not isinstance(value, dict):
            raise ValueError(f'{path} 须为对象')
        props = spec['properties']
        for key in spec['required']:
            if key not in value:
                raise ValueError(f'{path} 缺少必填参数：{key}')
        for key in value:
            if key not in props:
                raise ValueError(f'{path} 不接受参数：{str(key)[:60]}')
        return {key: _coerce(v, props[key], f'{path}.{key}') for key, v in value.items()}
    if kind == 'array':
        if not isinstance(value, list):
            raise ValueError(f'{path} 须为数组')
        if not spec.get('minItems', 0) <= len(value) <= spec.get('maxItems', len(value)):
            raise ValueError(f"{path} 须包含 {spec.get('minItems', 0)} 至 {spec.get('maxItems', '不限')} 项")
        return [_coerce(v, spec['items'], f'{path}[{i}]') for i, v in enumerate(value)]
    if kind == 'integer':
        if isinstance(value, str) and re.fullmatch(r'-?[0-9]+', value.strip()):
            value = int(value)
        if type(value) is not int or not spec.get('minimum', value) <= value <= spec.get('maximum', value):
            raise ValueError(f'{path} 须为有效范围内的整数')
    elif kind == 'boolean':
        if isinstance(value, str) and value.strip().lower() in ('true', 'false'):
            value = value.strip().lower() == 'true'
        if type(value) is not bool:
            raise ValueError(f'{path} 须为布尔值 true 或 false')
    elif kind == 'string':
        if not isinstance(value, str) or not spec.get('minLength', 0) <= len(value) <= spec.get('maxLength', len(value)):
            raise ValueError(f'{path} 须为有效字符串')
        if 'enum' in spec and value not in spec['enum']:
            raise ValueError(f"{path} 须为 {'、'.join(spec['enum'])}")
    return value


def _mcp_arguments(value):
    # 兼容原生对象与旧字符串包装；审批和调用始终使用同一份规范 JSON 对象字符串。
    if isinstance(value, str):
        value = _decode(value, 'MCP arguments')
    if not isinstance(value, dict):
        raise ValueError('MCP arguments 须为 JSON 对象')
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(',', ':'))
    except (TypeError, ValueError, RecursionError):
        raise ValueError('MCP arguments 须为有效的 JSON 对象') from None


def _legacy(name, args):
    """少量旧接口还允许等价表示；不推断缺失的路径、权限、目标或操作。"""
    args = args.copy()
    if name == 'remember' and isinstance(args.get('scope'), str):
        # 旧协议的未知字符串归入工作记忆，写入仍由宿主逐次审批。
        scope = args['scope'].strip().lower()
        args['scope'] = scope if scope in _PARAM_SPECS['remember', 'scope']['enum'] else 'work'
    if name.startswith('mcp_'):
        args['arguments'] = _mcp_arguments(args.get('arguments', {}))
    if name == 'create_room':
        actions = args.get('actions')
        if isinstance(actions, str) and not actions.lstrip().startswith('['):
            args['actions'] = [a.strip() for a in actions.split(',') if a.strip()]
        for key in ('auto_compact', 'cooldown_reset'):
            if isinstance(args.get(key), str):
                value = args[key].strip().lower()
                if value in ('1', '0', 'on', 'off', 'yes', 'no'):
                    args[key] = value in ('1', 'on', 'yes')
    if name in ('search_files', 'search_code'):
        for key in ('extensions', 'exclude_dirs'):
            items = args.get(key)
            if isinstance(items, list) and all(isinstance(s, str) and ',' not in s for s in items):
                args[key] = ','.join(items)
    if name == 'read_file' and 'ranges' in args:
        ranges = args['ranges']
        if isinstance(ranges, str):
            ranges = _decode(ranges, 'read_file.ranges')
        if isinstance(ranges, list):
            args['ranges'] = [[r.get('start_line', r.get('start')), r.get('end_line', r.get('end'))]
                              if isinstance(r, dict) else r for r in ranges]
    return args


def normalize(call, tools):
    """逐个标准化单次或批次调用；工具可用性及依赖关系由运行时判定。"""
    if not isinstance(call, dict):
        raise ValueError('工具调用须为对象')
    if 'tools' in call:
        items = call['tools']
        if {'tool', 'id', 'depends_on'}.intersection(call) or not isinstance(items, list) or not items or any(
                not isinstance(c, dict) or 'tools' in c for c in items):
            raise ValueError('工具批次须为非空单层调用数组')
        return {'tools': [normalize(c, tools) for c in items]}
    name, args = call.get('tool'), call.get('args')
    if not isinstance(name, str) or not name.strip() or not isinstance(args, dict):
        raise ValueError('工具调用须包含工具名 tool 和参数对象 args')
    result = dict(tool=name, args=args)
    if 'id' in call:
        if not isinstance(call['id'], str) or not call['id'].strip():
            raise ValueError('调用 id 须为非空字符串')
        result['id'] = call['id']
    if 'depends_on' in call:
        deps = call['depends_on']
        if not isinstance(deps, list) or not all(isinstance(d, str) and d.strip() for d in deps):
            raise ValueError('depends_on 须为非空字符串组成的数组')
        result['depends_on'] = list(deps)
    if name in tools:
        spec = schema(name, tools[name])['inputSchema']
        if name == 'ask_user':
            from . import forms
            result['args'] = forms.arguments(args)
        else:
            if name == 'update_plan' and ('stages' in args) == ('changes' in args):
                raise ValueError('update_plan 须且只能提交 stages 或 changes 之一')
            result['args'] = _coerce(_legacy(name, args), spec, name)
    return result


_PROGRAMS = {'browser_test', 'run_program', 'run_test', 'git', 'project_test'}
_REUSED = '（幂等防重命中，已跳过重复执行）'


def _program_result(result, output):
    metadata = getattr(output, 'metadata', {})
    code = metadata.get('returncode', metadata.get('exit_code'))
    if type(code) is not int:
        # 旧缓存只剩退出码首行；不从命令正文或普通文件里猜测状态。
        text = output[:100].removeprefix(_REUSED) if isinstance(output, str) else ''
        match = re.match(r'^退出码 (-?\d{1,12})(?:\r?\n|$)', text)
        code = int(match[1]) if match else None
    if code is not None:
        result['returncode'] = code
        if code:
            result['status'] = 'failed'
    for key in ('truncated_bytes', 'full_truncated_bytes', 'stdout_bytes', 'stderr_bytes'):
        if type(metadata.get(key)) is int:
            result[key] = metadata[key]
    if result.get('truncated_bytes') or result.get('full_truncated_bytes'):
        result['truncated'] = True


def _batch_result(result, output):
    # 兼容旧 batch_readonly 的序列化输出，只记统计，不嵌套记录各项正文。
    if isinstance(output, str):
        try:
            output = json.loads(output)
        except (ValueError, RecursionError):
            output = None
    if not isinstance(output, list) or not output:
        result['status'] = 'failed'
        return
    failed = 0
    for item in output:
        if (not isinstance(item, dict) or not isinstance(item.get('tool'), str)
                or item['tool'] == 'batch_readonly' or 'output' not in item):
            failed += 1
            continue
        row = outcome(item['tool'], item.get('output'), error=item.get('error', ''))
        failed += int(row['status'] == 'failed')
        result['truncated'] |= row['truncated']
    result.update(count=len(output), failed=failed)
    if failed:
        result['status'] = 'failed'


def outcome(name, output=None, *, error='', reused=False):
    """紧凑的宿主回执。正文仍归步骤/结果库，不能把文件内容当成状态或变更凭证。"""
    text = output if isinstance(output, str) else ''
    result = dict(status='failed' if error else 'success', reused=bool(reused),
                  truncated=bool(getattr(output, 'truncated', False)))
    if error:
        message = str(error)
        result.update(error=message[:240], truncated=len(message) > 240 or result['truncated'])
    if isinstance(output, str):
        result['chars'] = len(output)
        result['truncated'] |= len(output) > 80000  # 超过宿主单步记录上限。
    if name == 'batch_readonly':
        _batch_result(result, output)
    elif name in _PROGRAMS:
        _program_result(result, output)
    elif name in ('search_code', 'search_files'):
        header = text[:300].partition('\n')[0]
        if header.startswith('【本页 '):
            result['truncated'] |= '已截断' in header
            more = re.search(r'下页 offset=(\d{1,10})', header)
            if more:
                result['next_offset'] = int(more[1])
    elif name == 'read_file':
        if hasattr(output, 'total_lines'):
            result.update(total_lines=output.total_lines, complete=output.complete)
        if getattr(output, 'ref', ''):
            result.update(ref=output.ref, reused=True)
    elif name in ('write_file', 'generate_image') and hasattr(output, 'after_sha'):
        if name == 'generate_image':
            result['references'] = output.references
        result.update(after_sha=output.after_sha, changed=output != '没有变化')
    elif name in ('edit_file', 'apply_patch', 'file_manage') and hasattr(output, 'changes'):
        changes = output.changes
        result.update(changed=bool(changes), change_count=len(changes))
        result['changes'] = [{k: row[k][:160] for k in ('folder', 'path', 'before_sha', 'after_sha')
                              if isinstance(row.get(k), str)} for row in changes[:4]]
        result['truncated'] |= len(changes) > 4 or any(len(row.get('path', '')) > 160 for row in changes[:4])
    return result
