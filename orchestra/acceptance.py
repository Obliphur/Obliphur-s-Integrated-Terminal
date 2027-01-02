"""P36 本地验收：只核对可观察的结果，不从任务长度或工具数量推断质量。"""
import hashlib
import json
import re
from collections import Counter
from pathlib import PurePosixPath

from . import areas, files_flow, workspace


_INDEPENDENT = re.compile(r'独立(?:复核|审核|审查|评审|验收|复审)|交叉复核|independent review', re.I)
_HIGH = re.compile(
    r'(?:上线|部署|发布|迁移|清空|删除|覆盖|改写|修改|变更|回滚|操作).{0,12}(?:生产环境|生产库|线上数据库|生产数据|线上数据)|'
    r'(?:生产环境|生产库|线上数据库|生产数据|线上数据).{0,12}(?:上线|部署|发布|迁移|清空|删除|覆盖|改写|修改|变更|回滚)|'
    r'(?:批量|永久|递归|不可逆)(?:清空|删除|覆盖|销毁)|(?:删除|清空|销毁)(?:全部|所有|整个)(?:文件|目录|数据)|'
    r'(?:删除|清空|销毁|覆盖)(?:数据库|数据表|用户数据)|(?:修改|变更|重置)(?:支付|登录|用户)?(?:权限控制|鉴权逻辑|认证逻辑)|'
    r'(?:修改|提升|放宽|关闭|绕过|禁用)(?:管理员权限|访问控制|安全校验|身份验证|鉴权|认证)|'
    r'(?:发送|公开|上传|导出|外发).{0,8}(?:用户隐私|个人信息|密钥|密码|敏感数据)|'
    r'(?:执行|直接|实际|确认|发起)(?:批量|对外)?(?:转账|付款|支付)|(?:直接|正式|立即)(?:上线|发布到线上)|'
    r'\b(?:deploy to production|drop database|truncate table)\b', re.I)
TRANSLATE = re.compile(r'翻译|译成|译为|译文|中译英|英译中|翻成|translate\b', re.I)
_DEV = re.compile(r'开发|代码|修复|修正.{0,6}(?:错误|缺陷)|排查|程序|脚本|自检|单元测试|函数|编程|重构|修bug|\b(?:bug(?:fix)?|debug|fix)\b', re.I)
_RESEARCH = re.compile(r'调研|研究|检索|查证|搜集|搜索|查资料|research\b', re.I)
_DOCUMENT = re.compile(r'数据|文档|表格|统计|报告|汇总表|整理资料|分析清单|\b(?:csv|json|excel)\b', re.I)
_FILE = re.compile(r'文件|目录|工作区|写入|保存为|read_file|write_file')
_OBSERVE = re.compile(r'如何|怎么|是什么|是否|方案|建议|示例|原理|步骤|模拟|教学|调研|风险分析|说明一下|方法|流程|how to', re.I)
_METHOD = {'翻译': '核对译文与指定语种', '开发/修复': '核对交付、更改及自检回执', '数据/文档': '核对内容与指定格式',
           '调研': '核对结论与来源要求', '文件': '核对文件操作与目标', '协作': '核对分工与实际交付', '通用': '核对交付与明确要求'}


def classify(text, reqs, tree, ledger):
    """text 是去除否定、引用等非执行片段的指令，不扫描工具输出或交付物触发外审。"""
    ops = set(reqs.get('required_ops') or ())
    if TRANSLATE.search(text):
        kind = '翻译'
    elif _RESEARCH.search(text):
        kind = '调研'
    elif _DEV.search(text) or 'run_test' in ops or 'browser_test' in ops:
        kind = '开发/修复'
    elif _DOCUMENT.search(text):
        kind = '数据/文档'
    elif (reqs.get('min_workers') or reqs.get('required_targets') or tree.get('required_rooms')
          or tree.get('batch_targets') or re.search('协作|分工|委派|并行|委托', text)):
        kind = '协作'
    elif _FILE.search(text) or ops:
        kind = '文件'
    else:
        kind = '通用'

    actions = [line for line in text.splitlines() if not _OBSERVE.search(line)]
    high = kind != '翻译' and any(_HIGH.search(line) for line in actions)
    independent = high or bool(_INDEPENDENT.search(text)) or tree.get('independent_review') is True
    if high:
        risk = '高'
    elif independent or reqs.get('needs_model_check') or re.search('数据库迁移|生产环境|权限变更|安全审计|高风险', text):
        risk = '较高'
    elif kind in ('开发/修复', '文件', '协作', '调研') or 'write_file' in ledger.get('succeeded_tools', ()):
        risk = '中'
    else:
        risk = '低'
    return dict(type=kind, risk=risk, review='本地' + _METHOD[kind], evidence_failed=False), independent


_CACHED = '（幂等防重命中，已跳过重复执行）'
_WEB_NAME = r'(?:真实)?(?:浏览器|Edge|Chrome)'
_WEB_OPEN = re.compile(rf'(?:用|使用|在|通过)\s*{_WEB_NAME}\s*(?:中)?(?:直接)?打开\s*' +
                       r'''[「“`"']?([\w./\\-]+\.html?)''', re.I)
WEB_TEST = re.compile(
    r'\bbrowser_test\b|(?:请|务必|要求|需要|必须|并|再|^)[ \t]*'
    rf'(?:用|使用|在|通过)?[ \t]*{_WEB_NAME}[ \t]*(?:中)?(?:进行|执行|完成)?(?:交互|实际)?'
    r'(?:实测|验收|测试|验证)(?!方案|流程|方法|原理|步骤|报告|工具|功能|时|后|过|发现|失败|通过)|'
    r'(?:请|需要|要求|必须|执行|进行|运行|并|^)(?:网页自检|浏览器自检)(?!方案|流程|方法|工具|功能|时|后|过|失败|通过)|'
    r'(?:请|务必|需要|必须|并|再)' + _WEB_OPEN.pattern, re.I | re.M)
_TEST_SCRIPT = re.compile(r'(?:^|[/\\])(?:\w+_check|test_\w+|\w+_test)\.py$', re.I)
_RUNNERS = 'npm|pnpm|yarn|cargo|go|dotnet'
TEST_COMMAND = re.compile(
    r'''(?:运行|执行|跑(?:一下|通)?|\brun\b)[ \t]*[「“`"']?'''
    rf'(?:py(?:thon[\d.]*)?(?:\.exe)?[ \t]+-m[ \t]+)?(pytest|py\.test|unittest|(?:{_RUNNERS})[ \t]+test)'
    r'(?![a-z0-9_-]|\.[a-z0-9_])', re.I)
_TEST_KEY = re.compile(rf'(?:run_test|pytest|unittest|script|{_RUNNERS}):[0-9a-f]{{64}}')


def _test_argv(program, argv):
    """只跳过有明确语义的解释器选项，绝不在 -c 字符串或普通程序参数中搜索测试名。"""
    exe = str(program).replace('\\', '/').rsplit('/', 1)[-1].lower().removesuffix('.exe')
    if not isinstance(argv, list) or not all(isinstance(v, str) for v in argv):
        return []
    if not re.fullmatch(r'py(?:thon[\d.]*)?', exe):
        return argv
    i = 0
    if exe == 'py' and argv and re.fullmatch(r'-[23](?:\.\d+)?(?:-32|-64)?', argv[0]):
        i += 1
    while i < len(argv):
        opt = argv[i]
        if opt == '--':
            return argv[i+1:] if i+1 < len(argv) and not argv[i+1].startswith('-') else []
        if not opt.startswith('-') or opt == '-m':
            return argv[i:]
        if opt in ('-X', '-W', '--check-hash-based-pycs'):
            i += 2
        elif re.fullmatch(r'-(?:[BbEdIOPqRsSuvx]+|[XW].+)', opt):
            i += 1
        else:
            return []
    return []


def _runner(program, argv):
    argv = _test_argv(program, argv)
    if any(arg in ('--help', '-h', '--version', '--collect-only', '--co') for arg in argv):
        return ''
    program = str(program).replace('\\', '/').rsplit('/', 1)[-1].lower().removesuffix('.exe')
    if not isinstance(argv, list):
        return ''
    if program in ('pytest', 'py.test'):
        return 'pytest'
    if re.fullmatch(r'py(?:thon[\d.]*)?', program):
        if argv[:2] in (['-m', 'pytest'], ['-m', 'unittest']):
            return argv[1]
        if argv and _TEST_SCRIPT.search(str(argv[0])):
            return 'script'
    if re.fullmatch(_RUNNERS, program) and argv[:1] == ['test']:
        return program
    return ''


def _extract_test_targets(kind, argv):
    """提取运行器参数中的目标文件、目录、模块或用例名，以及是否带过滤选项。"""
    targets = []
    filtered = False
    skip_next = False
    if kind in ('pytest', 'unittest'):
        i = 0
        if len(argv) >= 2 and argv[0] == '-m' and argv[1] in ('pytest', 'unittest'):
            i = 2
        while i < len(argv):
            tok = str(argv[i])
            i += 1
            if skip_next:
                skip_next = False
                continue
            if tok in ('-k', '-m', '--ignore', '--ignore-glob', '--deselect'):
                filtered = True
                skip_next = True
                continue
            if tok.startswith(('-k', '-m', '--ignore=', '--deselect=')):
                filtered = True
                continue
            if tok in ('-o', '-c', '--rootdir', '--confcutdir', '--maxfail', '-p', '--tb', '-W', '-s', '--pattern', '-t', '--top-level-directory', '--start-directory'):
                if tok in ('-o', '-c', '--rootdir', '--confcutdir', '--maxfail', '-p', '--tb', '-W', '--pattern', '-t', '--top-level-directory', '--start-directory'):
                    skip_next = True
                continue
            if tok.startswith('-'):
                continue
            if kind == 'unittest' and tok == 'discover':
                continue
            targets.append(tok.replace('\\', '/').strip())
    elif kind == 'script':
        if argv:
            targets.append(str(argv[0]).replace('\\', '/').strip())
    else:
        for tok in argv[1:]:
            s = str(tok)
            if s in ('--testNamePattern', '-t', '--filter', '--grep', '-g'):
                filtered = True
                skip_next = True
                continue
            if skip_next:
                skip_next = False
                continue
            if s.startswith('-'):
                if s == '--':
                    continue
                if any(s.startswith(p) for p in ('--filter=', '--grep=', '--testNamePattern=')):
                    filtered = True
                continue
            targets.append(s.replace('\\', '/').strip())
    return targets, filtered


def test_coverage(tool, args):
    """提取测试运行器、覆盖目标及过滤标志（仅用于验收覆盖校验，不写入折叠摘要）。"""
    if tool not in ('run_test', 'run_program') or not isinstance(args, dict):
        return {}
    if '_test_targets' in args and '_test_runner' in args:
        return {k: args[k] for k in ('_test_runner', '_test_targets', '_test_folder', '_test_cwd', '_test_filtered') if k in args}
    if tool == 'run_test':
        name = args.get('name')
        folder = args.get('folder') or 'D1'
        targets = [str(name)] if isinstance(name, str) and name else []
        return dict(_test_runner='run_test', _test_targets=targets, _test_folder=str(folder), _test_cwd='', _test_filtered=False)
    program, argv = args.get('program'), args.get('arguments', [])
    kind = _runner(program, argv)
    if not kind:
        return {}
    folder = args.get('folder') or ''
    cwd = args.get('cwd') or ''
    targets, filtered = _extract_test_targets(kind, _test_argv(program, argv))
    return dict(_test_runner=kind, _test_targets=targets, _test_folder=str(folder), _test_cwd=str(cwd).replace('\\', '/'), _test_filtered=bool(filtered))


def browser_case(args):
    # 复测按入口、窗口和具体操作区分；修复脚本或补充漏列依赖不改变用例身份。
    case = [args.get('folder') or 'D1', args['path'], args.get('viewport', 'desktop'), args.get('steps', [])]
    return hashlib.sha256(json.dumps(case, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def test_receipt(tool, args):
    """折叠和验收共用同项标识；仅保留测试类别、完整参数摘要及安全的自检名。"""
    if tool == 'browser_test' and isinstance(args, dict) and args.get('_browser') and args.get('_case'):
        return dict(_test_receipt='browser_test:' + args['_case'], name=args.get('path', ''))
    if tool not in ('run_test', 'run_program') or not isinstance(args, dict):
        return {}
    key = args.get('_test_receipt')
    name = args.get('name')
    brief = {'name': name} if tool == 'run_test' and isinstance(name, str) and re.fullmatch(r'[\w.-]{1,80}', name) else {}
    if (isinstance(key, str) and _TEST_KEY.fullmatch(key) and (tool == 'run_test') == key.startswith('run_test:')
            and args.keys() - {'_retest'} <= ({'_test_receipt', 'name', '_write_epoch', '_test_runner', '_test_targets', '_test_folder', '_test_cwd', '_test_filtered'} if tool == 'run_test'
                                else {'_test_receipt', '_write_epoch', '_test_runner', '_test_targets', '_test_folder', '_test_cwd', '_test_filtered'})):
        return dict(brief, _test_receipt=key)
    if tool == 'run_test':
        kind = 'run_test'
        folder = args.get('folder') or 'D1'
        identity = [args.get('name'), folder]
    else:
        program, argv = args.get('program'), args.get('arguments', [])
        kind = _runner(program, argv)
        if not kind:
            return {}
        folder = args.get('folder') or ''
        cwd = args.get('cwd') or ''
        # 有挂载时由运行时补齐 D1；无挂载的默认目录不能与 D1 混同。
        identity = [program, argv, folder, cwd]
    digest = hashlib.sha256(json.dumps(identity, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    return dict(brief, _test_receipt=kind + ':' + digest)


def is_test(call):
    return bool(test_receipt(call['tool'], call.get('args') or {}))


def _is_real_write(call):
    if call.get('tool') not in ('write_file', 'edit_file', 'apply_patch') or not call.get('ok'):
        return False
    output = str(call.get('output') or '')
    return output != '没有变化' and not output.startswith(_CACHED)


def mark_retest(tree, node, tool, outcome):
    """仅给真实启动的测试回执附宿主序号，区分先后复测与同时运行。"""
    scope = node.pop('test_scope', None)
    start = node.pop('test_start', None)
    if not scope or start is None or outcome.get('reused') or outcome.get('returncode') is None:
        return
    # project_test 另存一条等价测试回执，末条只是项目命令。
    rows = node.get('evidence', ())
    offset = 2 if tool['tool'] == 'project_test' else 1
    if len(rows) < offset:
        return
    name, fields, _, _ = rows[-offset]
    if (not test_receipt(name, fields) or '_write_epoch' not in fields or '_retest' in fields
            or (offset == 2 and tool['args'].get('action') not in ('run', 'rerun'))):
        return
    if name == 'browser_test':
        # 不同员工即使使用相同的 D1/入口名，也只能在同一隔离资源集合上接替复测。
        proof = fields['_browser']
        identity = [scope, proof['root'], sorted(f['path'] for f in proof['files'])]
        scope = hashlib.sha256(json.dumps(identity).encode()).hexdigest()
    tree['test_sequence'] = tree.get('test_sequence', 0) + 1
    fields['_retest'] = [scope, start, tree['test_sequence']]


def _verified_page(call, graph):
    """仅隔离浏览器有完整输入清单。复核真实挂载和全部获批字节，不把命令目标当作依赖。"""
    from . import browser_check, toolsets
    args = call['args']
    proof = args['_browser']
    try:
        room = next((r for r in graph.get('rooms', ()) if r['id'] == call['room_id']), None)
        if (not room or proof['frame'] is not True or type(proof.get('interactions')) is not int
                or not isinstance(proof.get('checks'), list) or not all(isinstance(item, dict) for item in proof['checks'])):
            return None
        scope = areas.effective(graph, room)
        if 'browser_test' not in toolsets.select(scope, workspace.tools(scope, False)):
            return None
        base, files = browser_check._inputs(scope, dict(folder=args['folder'], path=args['path'],
                                                      files=[f['path'] for f in proof['files']]))
        if (workspace.version_key(base) == proof['root'] and
                all(files_flow.version(files[f['path']]) == f['sha'] for f in proof['files'])):
            return base / args['path']
    except (KeyError, OSError, ValueError, RuntimeError, TypeError):
        pass
    return None


def check_runs(calls, tree=None, *, graph=None, pages=None, pending=None):
    """统一核对本轮仍有效的凭证。没有完整输入依据时，写后保守失效。"""
    results = {}
    writes, unsequenced = {}, set()
    max_write_epoch = int((tree or {}).get('write_epoch') or 0)
    for i, call in enumerate(calls):
        node = call.get('node')
        output = str(call.get('output') or '')
        args = call.get('args') or {}
        if _is_real_write(call) or (call['tool'] == 'delete_file' and call.get('ok') and not output.startswith(_CACHED)):
            writes[node] = i
            if type(args.get('_write_epoch')) is not int:
                unsequenced.add(node)
            else:
                max_write_epoch = max(max_write_epoch, args['_write_epoch'])
        receipt = test_receipt(call['tool'], args)
        if not receipt:
            continue
        key = (node, call['tool'], receipt['_test_receipt'], receipt.get('name', ''))
        epoch = args.get('_write_epoch') if type(args.get('_write_epoch')) is int else None
        if output.startswith(_CACHED):
            results.setdefault(key, (i, 'cached', epoch))
        elif call.get('ok'):
            results[key] = (i, 'pass', epoch)
        elif re.match(r'^退出码 -?[1-9]\d*(?:\r?\n|$)', output):
            results[key] = (i, 'fail', epoch)
        else:
            results.setdefault(key, (i, 'unknown', epoch))
    # 台账按员工分组，不按实际完成时间。只允许同环境、同项、当前写版本且明确在旧回执后启动的复测替代旧证据。
    def marker(i):
        mark = (calls[i].get('args') or {}).get('_retest')
        if (isinstance(mark, list) and len(mark) == 3 and isinstance(mark[0], str)
                and type(mark[1]) is type(mark[2]) is int and 0 <= mark[1] < mark[2] <= (tree or {}).get('test_sequence', 0)):
            return mark

    verified, current, valid_pages = {}, set(), {}
    for key, (i, value, epoch) in results.items():
        if value != 'pass':
            continue
        if key[1] == 'browser_test' and graph is not None:
            path = _verified_page(calls[i], graph)
            if path is None:
                continue
            valid_pages[i] = (calls[i], path, calls[i]['args']['_browser'])
        else:
            if i < writes.get(key[0], -1) or unsequenced - {key[0]}:
                continue
            if epoch is None:
                # 旧快照仅能证明同节点先后；跨员工没有时序、或写版本不明时不能沿用。
                if max_write_epoch or writes.keys() - {key[0]}:
                    continue
            elif epoch != max_write_epoch:
                continue
        current.add(i)
        mark = marker(i)
        if mark and (key[1] != 'browser_test' or i in valid_pages):
            group = (mark[0], *key[1:])
            verified[group] = max(mark[1], verified.get(group, -1))
    for key, (i, _, _) in list(results.items()):
        mark = marker(i)
        if mark and mark[2] <= verified.get((mark[0], *key[1:]), -1):
            del results[key]
    failed = [key for key, (_, value, _) in results.items() if value == 'fail']
    stale = passed = False
    for key, (i, value, epoch) in results.items():
        expired = value == 'cached' or (value == 'pass' and i not in current)
        stale |= expired
        passed |= i in current
        if pages is not None and i in valid_pages:
            pages.append(valid_pages[i])
        if pending is not None and (expired or value == 'fail'):
            # 只给可复测的名称或类型+短标识，不复制命令行、私有路径和外部参数。
            kind, _, digest = key[2].partition(':')
            label = key[3] if key[1] == 'run_test' and key[3] else f'{kind} · {digest[:8]}'
            pending.setdefault('expired' if expired else 'failed', []).append(label)
    return failed, stale, passed


def current_artifacts(rows):
    """成果库按创建顺序返回；同名新版本或显式子版本替代旧稿。"""
    replaced = {r['parent'] for r in rows if r.get('parent')}
    latest = {}
    for i, row in enumerate(rows):
        if row.get('id') not in replaced:
            key = row.get('name') or row.get('id') or i
            if key not in latest or int(row.get('version') or 0) >= int(latest[key].get('version') or 0):
                latest[key] = row
    return list(latest.values())


def _resolve_active_writes(tree, graph, calls):
    """先解析实际规范路径，再按执行顺序应用写入与删除/重命名，得出最终承诺在盘的文件。"""
    nodes = {n.get('id'): n for n in tree.get('nodes', ())}
    rooms = {r['id']: r for r in graph.get('rooms', ())}
    active = {}
    fallback_keys = {}
    history_paths = []
    for call in calls:
        tool = call.get('tool')
        if tool not in ('write_file', 'delete_file') or not call.get('ok'):
            continue
        args = call.get('args') or {}
        rel = str(args.get('path') or '')
        if not rel:
            continue
        folder = str(args.get('folder') or '')
        node = nodes.get(call.get('node'), {})
        room = rooms.get(node.get('target'))
        resolved_path = None
        norm_key = None
        if room:
            try:
                scope = areas.effective(graph, room)
                if scope['level'] >= 1:
                    resolved_path = workspace.resolve(scope, rel, folder)
                    norm_key = workspace.version_key(resolved_path)
            except (KeyError, OSError, ValueError, RuntimeError):
                pass
        if norm_key is None:
            norm_key = f"raw:{folder.upper() or 'D1'}:{PurePosixPath(rel.replace(chr(92), '/')).as_posix().casefold()}"
        if tool == 'delete_file':
            active.pop(norm_key, None)
            fallback_keys.pop(norm_key, None)
            continue
        history_paths.append(rel)
        active[norm_key] = (resolved_path, call, node)
        fallback_keys[norm_key] = rel
    return active, fallback_keys, history_paths


def _check_versions(tree, graph, active_writes):
    """仅在原有授权和真实写回执同时存在时比对最终承诺在盘的路径与最新写入版本。"""
    nodes = {n.get('id'): n for n in tree.get('nodes', ())}
    rooms = {r['id']: r for r in graph.get('rooms', ())}
    expected = {}
    for norm_key, (resolved_path, call, node) in active_writes.items():
        node = node or nodes.get(call.get('node'), {})
        room = rooms.get(node.get('target'))
        args = call.get('args') or {}
        if not room or not args.get('path') or (not node.get('file_versions') and 'evidence' not in node):
            continue
        fp = args.get('_receipt') or hashlib.sha256(json.dumps(['write_file', args], sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:20]
        sha = (args.get('after_sha') if 'evidence' in node else None) or node.get('succeeded_calls', {}).get(fp, {}).get('after_sha')
        if not sha:
            continue  # 老快照、折叠参数、人工确认均不能猜测摘要
        try:
            scope = areas.effective(graph, room)
            if scope['level'] < 1:
                return '当前无权核验文件写入凭证'
            path = resolved_path or workspace.resolve(scope, args['path'], args.get('folder', ''))
            key = workspace.version_key(path)
            if not any(tag + key in node.get('file_versions', {}) for tag in ('', 'reread:', 'partial:')):
                return '文件写入凭证与当前授权目录不符'
            # 同路径按执行顺序覆盖为最新一版
            expected[path] = (sha, bool(args.get('_image')))
        except (KeyError, OSError, ValueError, RuntimeError):
            return '文件写入凭证暂时无法核验'
    try:
        for path, (sha, image) in expected.items():
            if files_flow.version(files_flow.snapshot(path, image=image)) != sha:
                return '文件已变化或不存在，原写入凭证失效；请先重读核对，勿覆盖他人修改'
    except (OSError, ValueError):
        return '文件写入凭证暂时无法核验'
    return ''


WRITE_PATH = re.compile(r'''(?:写入|保存(?:为|到)?|新建|创建|生成|修改|修复|修正|\bfix\b)(?:文件)?[ \t]*[「“`"']?([\w./\\-]+\.[a-zA-Z0-9_]+)''', re.I)
_READ_NAME = r"""[「“`"']?(?P<name>[\w./\\-]+\.[a-zA-Z0-9_]+)[」”`"']?"""
READ_PATH = re.compile(r'(?:读取|查看|打开|阅读|核对|检查)[ \t]*(?:(?P<folder>D\d+)[ \t]*目录(?:中|内)?的?|工作区(?:内的?)?)?'
                       r'(?:文件)?[ \t]*' + _READ_NAME, re.I)
_NEXT_READ = re.compile(r'[ \t]*(?:、|以及|和|与|及)[ \t]*' + _READ_NAME)
_ALIAS = re.compile(r'^(D\d+)/(.*)$', re.I)


def _reported_read(text, item):
    # 有效要求会把标点切成换行，故同时检查文件紧邻的现象和本分句的主语。
    prefix = re.split(r'[，,。；;！!?？\n]', text[max(0, item.start()-72):item.start()])[-1]
    if re.search(r'请|需要|务必|要求|(?:你|先|再|并)(?:直接)?$', prefix):
        return False
    if re.search(r'(?:我(?:这里|这边)?|已(?:经)?|实测|复现步骤|问题现象|反馈|用户)(?:[：: \t]|直接|尝试|用|在|时|浏览器|Edge|Chrome|Firefox)*$', prefix, re.I):
        return True
    return bool(re.match(r'(?:后|时|就|会|即|一直|直接|仍|[\s，,：:]){0,12}(?:首帧|页面|窗口|程序|浏览器)?(?:卡(?:死|住|顿)|崩溃|闪退|报错|白屏|黑屏|无响应|未响应|出错|失败|发现)',
                         text[item.end():item.end()+48]))


def read_targets(text):
    """只延伸紧邻读操作的文件枚举，不把复现描述和下一分句的输出文件列入必读项。"""
    for item in READ_PATH.finditer(text):
        if item[0].startswith('打开') and _WEB_OPEN.search(text[max(0,item.start()-20):item.end()]):
            continue
        if _reported_read(text, item):
            continue
        folder = item['folder']
        while item:
            name = item['name'].replace('\\', '/')
            yield f'{folder}/{name}' if folder and not _ALIAS.match(name) else name
            item = _NEXT_READ.match(text, item.end())


_LINE_RANGE = re.compile(r'(?:第\s*(\d+)\s*[-~～至到]\s*(\d+)\s*行|\blines?\s+(\d+)\s*[-–to]+\s*(\d+)\b)', re.I)
_PY_TEST_PREFIX = (r'py(?:thon[\d.]*)?(?:\.exe)?[ \t]+(?:-[23](?:\.\d+)?(?:-32|-64)?[ \t]+)?'
                   r'(?:(?:-[BbEdIOPqRsSuvx]+|-[XW][ \t]*[^\s]+)[ \t]+)*')
_TEST_FILE_REQ = re.compile(r'''(?:运行|执行|跑(?:一下|通)?|通过|必须通过|测试|\brun\b)[ \t]*[「“`"']?''' + '(?:' + _PY_TEST_PREFIX + ')?' + r'''((?:[\w./\\-]+[/\\])?(?:test_[\w-]+|[\w-]+_test|[\w-]+_check)\.py(?:::[A-Za-z0-9_\[\]-]+)?|[\w]+(?:\.[\w]+)*\.test_[\w-]+)''', re.I)
_JSON_FILE_REQ = re.compile(r'(?:合法|有效|标准|纯)\s*JSON|JSON\s*格式', re.I)
_LINK = re.compile(r'https?://[^\s)）]+', re.I)
_ACK = re.compile(r'(?:已(?:经)?|全部)?(?:完成|处理完毕|搞定|翻译完毕|修复完毕|交付|完成翻译|完成调研|完成任务|翻译完成|修复|翻译|整理好)[。！!]*')


def _norm_test_target(target):
    s = str(target or '').replace('\\', '/').strip()
    if s.startswith('./'):
        s = s[2:]
    return s.rstrip('/')


def _requested_tests(text):
    reqs = []
    seen = set()
    for match in _TEST_FILE_REQ.finditer(text):
        raw = match[0]
        tgt = _norm_test_target(match[1])
        key = tgt.casefold()
        if key not in seen:
            seen.add(key)
            reqs.append(dict(raw=raw, runner='', target=tgt))
    for match in TEST_COMMAND.finditer(text):
        cmd_runner = match[1].split()[0].lower().replace('py.test', 'pytest')
        tail = (text[match.end():match.end() + 160].splitlines() or [''])[0]
        m_tgt = re.match(r'[ \t]+([\w./\\:-]+(?:\.py(?:::[A-Za-z0-9_\[\]-]+)?|(?:\.test_[\w-]+)?))', tail)
        tgt = _norm_test_target(m_tgt[1]) if (m_tgt and not m_tgt[1].startswith('-') and ('.' in m_tgt[1] or '/' in m_tgt[1] or '::' in m_tgt[1])) else ''
        key = (cmd_runner, tgt.casefold())
        if key not in seen:
            seen.add(key)
            reqs.append(dict(raw=(match[0] + (' ' + tgt if tgt else '')).strip(), runner=cmd_runner, target=tgt))
    return reqs


def _target_covers(actual, wanted):
    """核对测试目标覆盖关系：目录覆盖子文件，文件覆盖用例，用例不覆盖整文件。"""
    a = _norm_test_target(actual)
    w = _norm_test_target(wanted)
    if not a or not w:
        return False
    a_file, a_sep, a_case = a.partition('::')
    w_file, w_sep, w_case = w.partition('::')
    a_low = a_file.casefold()
    w_low = w_file.casefold()
    # unittest 模块点分名归一化为路径形式
    if '.' in a_low and not a_low.endswith('.py') and '/' not in a_low:
        a_low = a_low.replace('.', '/') + '.py'
    if '.' in w_low and not w_low.endswith('.py') and '/' not in w_low:
        w_low = w_low.replace('.', '/') + '.py'
    if a_sep and (not w_sep or a_case != w_case):
        return False
    if a_low == w_low:
        return True
    # 如果 wanted 仅写了文件名（如 test_bad.py），要求文件名精确相等或作为路径末尾段
    if '/' not in w_low and a_low.endswith('/' + w_low):
        return True
    # 如果 actual 是目录（不含扩展名或结尾无 .py），允许覆盖该目录下的目标
    if not a_low.endswith('.py') and (w_low.startswith(a_low + '/') or a_low in ('.', 'tests', 'checks')):
        return True
    return False


def _test_covers(req, call):
    args = call.get('args') or {}
    rec = test_receipt(call['tool'], args)
    if not rec:
        return False
    cov = test_coverage(call['tool'], args)
    runner = cov.get('_test_runner') or rec['_test_receipt'].split(':', 1)[0]
    req_runner = req.get('runner') or ''
    if req_runner and req_runner != runner:
        return False
    req_target = req.get('target') or ''
    if not req_target:
        return True
    targets = cov.get('_test_targets')
    if targets is None:
        return False
    filtered = bool(cov.get('_test_filtered'))
    if not targets:
        return not filtered
    return any(_target_covers(t, req_target) for t in targets)


def _match_path(candidate, wanted, *, exact=False):
    c = PurePosixPath(str(candidate or '').replace('\\', '/').casefold())
    w = PurePosixPath(str(wanted or '').replace('\\', '/').casefold())
    if not c.name or not w.name or '..' in w.parts or '..' in c.parts:
        return False
    # 指定子目录时必须从挂载根开始匹配；只有纯文件名允许命中任意子目录。
    return c == w or (not exact and len(w.parts) == 1 and c.name == w.name)


def _receipt_matcher(tree, graph):
    """D 编号只在各员工自己的挂载表内有效；可解析时优先按要求方的实际目录比对。"""
    first = next(iter(tree.get('nodes', ())), {})
    owner = next((r for r in graph.get('rooms', ()) if r['id'] == first.get('target')), None)
    scope = areas.effective(graph, owner) if owner else {}
    targets = {}

    def matches(call, resolved, wanted):
        args = call.get('args') or {}
        rel = args.get('path') or ''
        alias = _ALIAS.match(wanted.replace('\\', '/').removeprefix('./'))
        if not alias:
            return _match_path(rel, wanted)
        folder, path = alias[1].upper(), alias[2]
        if not path or path.startswith('/') or ':' in path or '..' in PurePosixPath(path).parts:
            return False
        if scope.get('mounts'):
            if wanted not in targets:
                try:
                    actual = workspace.resolve(scope, path, folder)
                    targets[wanted] = actual if actual.is_relative_to(workspace.root(scope, folder)) else None
                except (KeyError, OSError, ValueError, RuntimeError):
                    targets[wanted] = None
            return resolved is not None and resolved == targets[wanted]
        # 离线台账或主管未挂载目录时，只认调用方明确的编号（单目录可省略 D1）。
        return folder == str(args.get('folder') or 'D1').upper() and _match_path(rel, path, exact=True)
    return matches


def _ranges_cover(spans, req_start, req_end):
    if not spans:
        return False
    merged = []
    for s, e in sorted((int(a), int(b)) for a, b in spans if isinstance(a, int) and isinstance(b, int)):
        if not merged or s > merged[-1][1] + 1:
            merged.append([s, e])
        elif e > merged[-1][1]:
            merged[-1][1] = e
    return any(s <= req_start and e >= req_end for s, e in merged)


def _partial_sources(text, output):
    """只拦截明确的整份交付范围声明，不把局部引证或未逐项列名当作漏读。"""
    targets = set(read_targets(text))
    if len(targets) < 2 or re.search(r'(?:只|仅)(?:需|要)?(?:对|根据|依据|分析|汇报|基于|参考)', text):
        return False
    lead = output[:360].strip()
    match = re.search(r'(?:^(?:注[：:]\s*)?|(?:以下|本次(?:分析|报告|结论)?|本报告|本回答)\s*)'
                      r'(?:只能|仅能|只|仅)(?:依据|基于|根据|据|参考|分析了?)\s*([^。；：:\n]{1,160})', lead)
    if not match:
        return False
    sources = match[1].casefold().replace('\\', '/')
    if re.search(r'不(?:能|足|可)|无法|还不够|并非|不能说明', sources):
        return False
    # 输出可以省略共同的 D1 前缀；不同目录有同名文件时，不能据此推断覆盖了两个目标。
    names = Counter(PurePosixPath(p).name.casefold() for p in targets)
    cited = [p for p in targets if p.casefold() in sources or (
        (base := PurePosixPath(p).name.casefold()) in sources and names[base] == 1)]
    return 0 < len(cited) < len(targets)


def _check_reads(tree, graph, text, calls, succeeded=(), *, matches=None, active_writes=None):
    targets = list(dict.fromkeys(read_targets(text)))
    if not targets:
        if re.search(r'\bread_file\b', text) or any(
                not _reported_read(text, item) and not READ_PATH.match(text, item.start())
                for item in re.finditer(r'(?:读取|查看|打开)(?:工作区(?:内的?)?)?文件', text)):
            has_batch_read = 'read_file' in succeeded or 'read_handoff' in succeeded
            if not has_batch_read and not any(c.get('ok') and c.get('tool') in ('read_file', 'read_handoff', 'read_result') for c in calls):
                return ['未见要求的文件读取回执']
        return []
    nodes = {n.get('id'): n for n in tree.get('nodes', ())}
    rooms = {r['id']: r for r in graph.get('rooms', ())}
    matches = matches or _receipt_matcher(tree, graph)
    if active_writes is None:
        active_writes, _, _ = _resolve_active_writes(tree, graph, calls)
    read_records = []
    for call in calls:
        if not call.get('ok') or call.get('tool') not in ('read_file', 'read_handoff', 'read_result'):
            continue
        args = call.get('args') or {}
        rel = str(args.get('path') or '')
        if not rel:
            continue
        folder = str(args.get('folder') or '')
        node = nodes.get(call.get('node'), {})
        room = rooms.get(node.get('target'))
        resolved = None
        if room:
            try:
                scope = areas.effective(graph, room)
                if scope['level'] >= 1:
                    resolved = workspace.resolve(scope, rel, folder)
            except (KeyError, OSError, ValueError, RuntimeError):
                pass
        read_records.append((resolved, args, call))
    gaps = []
    # 如果指令同时给出单个行区间，核对对应目标是否被有效覆盖
    range_match = _LINE_RANGE.search(text)
    req_span = None
    if range_match:
        a = int(range_match[1] or range_match[3])
        b = int(range_match[2] or range_match[4])
        req_span = (min(a, b), max(a, b))
    for target in targets:
        matched = [rec for rec in read_records if matches(rec[2], rec[0], target)]
        if not matched:
            gaps.append('缺少指定文件的读取回执：' + target[:120])
            continue
        # 若文件在读后未被本任务改写且磁盘可核验，确保读取版本仍与当前在盘版本一致
        valid_version_records = []
        for rec in matched:
            resolved, args, _ = rec
            ver = args.get('version')
            if resolved and ver and workspace.version_key(resolved) not in active_writes:
                try:
                    if files_flow.version(files_flow.snapshot(resolved)) != ver:
                        continue
                except (OSError, ValueError):
                    pass
            valid_version_records.append(rec)
        if not valid_version_records:
            gaps.append('读取的文件版本已过期，请重新读取：' + target[:120])
            continue
        if req_span and len(targets) == 1:
            is_complete = any(args.get('complete') is True for _, args, _ in valid_version_records)
            if not is_complete:
                spans = []
                has_ranges = False
                for _, args, _ in valid_version_records:
                    actual_r = args.get('actual_ranges')
                    if isinstance(actual_r, list):
                        has_ranges = True
                        spans.extend(actual_r)
                    elif isinstance(args.get('start_line'), int) and isinstance(args.get('end_line'), int):
                        spans.append([args['start_line'], args['end_line']])
                if (spans or has_ranges) and not _ranges_cover(spans, req_span[0], req_span[1]):
                    gaps.append(f'读取区间未覆盖要求范围（第 {req_span[0]}-{req_span[1]} 行）：{target[:120]}')
    return gaps


def _check_deliverable_content(text, active_writes, artifacts, report, matches):
    """对明确指定的最终交付文件核验真实内容（如合法 JSON 和必需字段）。"""
    needs_json = bool(
        re.search(r'(?:仅|只|严格)(?:以|用)?(?:输出|返回|给出)(?:合法|有效|纯)?\s*JSON\b', text, re.I)
        or _JSON_FILE_REQ.search(text)
    )
    fields = list(dict.fromkeys(re.findall(r'(?:须|要求|需要)(?:包含|保留)(?:字段|标题)?[“「`"]([^”」`"\n]{1,64})[”」`"]', text)))
    if not needs_json and not fields:
        return []
    gaps = []
    targets = list(WRITE_PATH.findall(text))
    candidate_paths = []
    for norm_key, (resolved_path, call, node) in active_writes.items():
        if (call.get('args') or {}).get('_image'):
            continue  # 图片由写入版本核验，不按文本文件强制解析 JSON。
        rel = str((call.get('args') or {}).get('path') or '')
        if not targets or any(matches(call, resolved_path, t) for t in targets):
            candidate_paths.append((resolved_path, rel))
    checked_any = False
    for resolved_path, rel in candidate_paths:
        if resolved_path is None:
            report['evidence_unverified'] = True
            gaps.append('无法核验交付文件内容：' + rel[:120])
            continue
        try:
            data = resolved_path.read_bytes()
            if len(data) > 2 * 1024 * 1024:
                report['evidence_unverified'] = True
                gaps.append('交付文件超出内容核验上限：' + rel[:120])
                continue
            body = data.decode('utf-8-sig')
        except (OSError, UnicodeDecodeError):
            report['evidence_unverified'] = True
            gaps.append('无法读取交付文件以核验格式：' + rel[:120])
            continue
        checked_any = True
        parsed_json = None
        if needs_json:
            try:
                parsed_json = json.loads(body)
            except (ValueError, RecursionError):
                report['evidence_failed'] = True
                gaps.append(f'交付文件 {rel[:120]} 不是合法 JSON')
        for field in fields:
            if parsed_json is not None and isinstance(parsed_json, dict):
                if field not in parsed_json:
                    report['evidence_failed'] = True
                    gaps.append(f'交付文件 {rel[:120]} 缺少指定字段：{field}')
            elif field not in body:
                report['evidence_failed'] = True
                gaps.append(f'交付文件 {rel[:120]} 缺少指定内容：{field}')
    # 无文件写入但存在最新成果正文时同样校验
    if not checked_any and not candidate_paths and artifacts:
        for art in artifacts:
            body = art.get('content')
            if body is None:
                continue
            checked_any = True
            parsed_json = None
            if needs_json:
                try:
                    parsed_json = json.loads(body)
                except (ValueError, RecursionError):
                    report['evidence_failed'] = True
                    gaps.append(f'成果 {art.get("name", "")[:80]} 不是合法 JSON')
            for field in fields:
                if parsed_json is not None and isinstance(parsed_json, dict):
                    if field not in parsed_json:
                        report['evidence_failed'] = True
                        gaps.append(f'成果 {art.get("name", "")[:80]} 缺少指定字段：{field}')
                elif field not in body:
                    report['evidence_failed'] = True
                    gaps.append(f'成果 {art.get("name", "")[:80]} 缺少指定内容：{field}')
    return gaps


def _content_gaps(kind, text, output):
    if kind == '翻译':
        if re.search(r'英译中|(?:译成|译为|翻成|翻译成|翻译为)中文', text) and re.search('[a-zA-Z]{3}', output) and not re.search('[\u3400-\u9fff]', output):
            yield '未见指定的中文译文'
        if re.search(r'中译英|(?:译成|译为|翻成|翻译成|翻译为)英[语文]', text) and re.search('[\u3400-\u9fff]', output) and not re.search('[a-zA-Z]', output):
            yield '未见指定的英文译文'
    if kind == '调研':
        if re.search(r'(?:附|给出|提供|列出|注明|包含|标注|要求|需要|引用|带)(?:上|原文|来源|参考|出处|网页|可访问的|具体|真实|有效|的|[一二两三四五六\d]+个){0,4}(?:链接|网址|URL)', text.replace(' ', ''), re.I):
            if not _LINK.search(output):
                yield '请补充明确要求的来源链接'
        elif re.search(r'(?:注明|附上|列出|标注|给出|提供|标明|包含|带)(?:参考|数据|信息)?(?:来源|出处|文献)', text):
            if not _LINK.search(output) and not re.search(r'来源|出处|参考|《.+》|\[\d+\]|doi:', output, re.I):
                yield '请标明要求的资料来源或出处'
    if re.search(r'(?:仅|只|严格)(?:以|用)?(?:输出|返回|给出)(?:合法|有效|纯)?\s*JSON\b', text, re.I) or _JSON_FILE_REQ.search(text):
        try:
            json.loads(output)
        except (ValueError, RecursionError):
            yield '请只交付可解析的 JSON'
    for field in re.findall(r'(?:须|要求|需要)(?:包含|保留)(?:字段|标题)?[“「`"]([^”」`"\n]{1,64})[”」`"]', text):
        if field not in output:
            yield '请补齐指定内容：' + field


def _web_checks(tree, graph, valid, text, required, output, report):
    """只用已复核且未被替代的用例；首帧、交互与静态检查不可相互冒充。"""
    if not valid:
        return []
    matches = _receipt_matcher(tree, graph)
    gaps = []

    def observed(proof):
        return any(item.get('changed') and item.get('after') for item in proof['checks'])

    interactive = any(observed(proof) for _, _, proof in valid)
    requested_interaction = required and re.search(r'交互|点击|点按|操作后', text)
    if required:
        targets = [m[1] for m in _WEB_OPEN.finditer(text)]
        targets.extend(re.findall(r'''(?:实测|验收|测试|验证|网页自检)\s*[「“`"']?([\w./\\-]+\.html?)''', text, re.I))
        for target in dict.fromkeys(targets):
            if not any(matches(c, path, target) and (not interactive or not requested_interaction or observed(p))
                       for c, path, p in valid):
                gaps.append('未见指定网页的成功回执：' + target[:120])
    if not interactive and (requested_interaction
                            or re.search(r'(?:已(?:经)?(?:实测|验证)(?:了)?(?:点击|交互)|交互(?:测试|实测|验收)(?:已)?通过)', output)):
        gaps.append('未见操作前后有变化的网页断言，不能仅凭首帧宣称交互通过')
    report['browser'] = dict(cases=len(valid), interactions=sum(p['interactions'] for _, _, p in valid),
                             assertions=sum(len(p['checks']) for _, _, p in valid), interactive=interactive)
    return gaps


def inspect(tree, graph, text, output, ledger, report, required_ops, *, preview=False):
    """返回缺口及已核对项。证据不足、无法访问、模型意见不等于有失败记录。"""
    gaps, kept = [], []
    calls = ledger.get('tool_calls', [])
    artifacts = current_artifacts(ledger.get('artifacts', []))
    succeeded = set(ledger.get('succeeded_tools', ()))
    web_required = 'browser_test' in required_ops
    pages, pending = [], {}
    failed, stale, passed = check_runs(calls, tree, graph=graph, pages=pages, pending=pending)
    web_gaps = _web_checks(tree, graph, pages, text, web_required, output, report)
    if pending:
        report['retest'] = pending
    gaps.extend(web_gaps)
    # 只根据工具台账标注证据强度。没有运行授权也能完成静态交付，不能据此推断程序已实测。
    if failed:
        level, detail = 'failed', '自检失败'
    elif stale:
        level, detail = 'stale', '自检凭证失效'
    elif web_required and (not report.get('browser') or web_gaps):
        level, detail = 'unverified', '网页自检证据不足'
    elif report.get('browser'):
        web = report['browser']
        level = 'browser_interaction' if web['interactive'] else 'browser_frame'
        detail = ('已验证网页交互变化' if web['interactive'] else '仅验证网页首帧') + f" · {web['interactions']} 次操作 · {web['assertions']} 项断言"
    elif passed:
        level, detail = 'tested', '自检已通过'
    elif 'run_test' in required_ops or any(is_test(c) for c in calls):
        level, detail = 'unverified', '无有效自检回执'
    elif succeeded.intersection(('write_file', 'edit_file', 'apply_patch')):
        level, detail = 'static', '仅静态核对，无有效自检回执'
    else:
        level, detail = 'content', ''
    report['evidence_level'] = level
    if detail:
        report['review'] += '；' + detail
    if failed:
        tests = '、'.join(dict.fromkeys(pending['failed']))[:240]
        gaps.append('自检失败，尚无同项成功复测；请仅修复失败项并复测' + ('：' + tests if tests else ''))
        report['evidence_failed'] = True
        report['failed_nodes'] = list(dict.fromkeys(node for node, *_ in failed if node))
    if pending.get('expired'):
        expired = '、'.join(dict.fromkeys(pending['expired']))[:240]
        gaps.append('原自检凭证失效或仅有缓存，请仅对当前版本复测过期项：' + expired)
    if passed and not failed and not stale and not web_gaps and (not web_required or report.get('browser')):
        kept.append('自检已通过')
    if 'run_test' in required_ops and 'run_test' in succeeded:
        # 指定了命令、目录、文件或用例时，其他测试的成功回执不能替代。
        passed_calls = [c for c in calls if c.get('ok') and is_test(c) and not str(c.get('output') or '').startswith(_CACHED)]
        req_tests = _requested_tests(text)
        for req_t in req_tests:
            if not any(_test_covers(req_t, c) for c in passed_calls):
                gaps.append('缺少指定测试目标的成功回执：' + req_t['raw'][:100])
        if not req_tests:
            passed_kinds = {receipt['_test_receipt'].split(':', 1)[0] for c in passed_calls
                            if (receipt := test_receipt(c['tool'], c.get('args') or {}))}
            for command in TEST_COMMAND.finditer(text):
                kind = command[1].split()[0].lower().replace('py.test', 'pytest')
                if kind not in passed_kinds:
                    gaps.append('缺少指定测试命令的成功回执：' + command[0][:100])
    # 成果库优先；离线快照无成果行时只认实际审核回执，不把送审请求当作审核结果。
    reviews = {}
    if not artifacts:
        for call in calls:
            if call['tool'] == 'review_artifact' and call.get('ok'):
                try:
                    row = json.loads(call['output'])
                except (ValueError, TypeError, RecursionError):
                    continue
                if isinstance(row, dict) and row.get('id') and row.get('status') in ('已通过', '已驳回'):
                    reviews[str(row['id'])] = row['status']
    if '已驳回' in reviews.values() or any(a.get('review_verdict') == 'reject' or a.get('status') == '已驳回' for a in artifacts):
        gaps.append('当前成果已驳回，请按审核意见仅修订被驳回的成果并复审')
        report['evidence_failed'] = True
        for a in artifacts:
            if (a.get('review_verdict') == 'reject' or a.get('status') == '已驳回') and a.get('node'):
                report.setdefault('failed_nodes', []).append(a['node'])
    if any(a.get('size') == 0 for a in artifacts):
        gaps.append('成果内容为空，请补齐正文')
    def _is_art_approved(a):
        return a.get('review_verdict') == 'approve' or a.get('status') == '已通过' or (a.get('status') == '已交付' and bool(a.get('reviewer')))
    if any(_is_art_approved(a) for a in artifacts):
        kept.append('已有审核通过或已交付的成果')
    if 'review_artifact' in required_ops and artifacts and not any(
            _is_art_approved(a) or a.get('review_verdict') == 'reject' or a.get('status') == '已驳回' for a in artifacts):
        gaps.append('当前版本尚无成果审核结论')

    matches = _receipt_matcher(tree, graph)
    active_writes, _, history_paths = _resolve_active_writes(tree, graph, calls)
    # 只对最终承诺交付的路径复核在盘版本；已合法移动/重命名/删除的临时路径不再要求存在。
    relies_on_write = 'write_file' in required_ops or re.search(r'已(?:经)?(?:实际|成功)?写入|文件已(?:保存|写入|更新)', output)
    has_image = any(c.get('args', {}).get('_image') for _, c, _ in active_writes.values())
    issue = _check_versions(tree, graph, active_writes) if preview or relies_on_write or has_image else ''
    if issue:
        gaps.append(issue)
    elif active_writes or history_paths:
        kept.append('已有文件写入回执')
    for target in WRITE_PATH.findall(text):
        name = target.replace('\\', '/')
        if (active_writes or history_paths) and not any(matches(c, p, name) for p, c, _ in active_writes.values()):
            gaps.append('缺少指定文件的写入回执：' + target[:120])
    if relies_on_write and not re.search('清空|空文件|留空|置空', text) and any(
            'content' in (c.get('args') or {}) and not str(c['args']['content']).strip() and '合并' not in str(c.get('output', ''))
            for c in [*(x[1] for x in active_writes.values()), *(c for c in calls if c.get('tool') == 'write_file' and c.get('ok') and not (c.get('args') or {}).get('path'))]):
        gaps.append('写入文件内容为空，请核对指定交付')

    read_gaps = _check_reads(tree, graph, text, calls, succeeded, matches=matches, active_writes=active_writes)
    gaps.extend(read_gaps)
    if not read_gaps and _partial_sources(text, output):
        gaps.append('交付明示仅依据部分资料。请综合本轮提供的全部指定资料；若有缺页，仅取回缺失部分后补齐结论。')

    file_content_gaps = _check_deliverable_content(text, active_writes, artifacts, report, matches)
    if file_content_gaps:
        gaps.extend(file_content_gaps)

    if preview:
        return gaps, kept
    if not output:
        gaps.append('交付为空，请补全实际结果')
    elif not (artifacts or 'write_file' in succeeded):
        if report['type'] in ('翻译', '开发/修复', '调研', '数据/文档') and _ACK.fullmatch(output) and not re.search('仅回复|只回复|只需回复', text):
            gaps.append('仅有完成声明，请补交实际结果')
        else:
            gaps.extend(_content_gaps(report['type'], text, output))
    return gaps, kept
