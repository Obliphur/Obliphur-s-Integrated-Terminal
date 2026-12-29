"""P36 本地验收：只核对可观察的结果，不从任务长度或工具数量推断质量。"""
import hashlib
import json
import re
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
    elif _DEV.search(text) or 'run_test' in ops:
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
_TEST_SCRIPT = re.compile(r'(?:^|[/\\])(?:\w+_check|test_\w+|\w+_test)\.py$', re.I)
_RUNNERS = 'npm|pnpm|yarn|cargo|go|dotnet'
TEST_COMMAND = re.compile(
    r'''(?:运行|执行|跑(?:一下|通)?|\brun\b)[ \t]*[「“`"']?'''
    rf'(?:py(?:thon[\d.]*)?(?:\.exe)?[ \t]+-m[ \t]+)?(pytest|py\.test|unittest|(?:{_RUNNERS})[ \t]+test)'
    r'(?![a-z0-9_-]|\.[a-z0-9_])', re.I)
_TEST_KEY = re.compile(rf'(?:run_test|pytest|unittest|script|{_RUNNERS}):[0-9a-f]{{64}}')


def _runner(program, argv):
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


def test_receipt(tool, args):
    """折叠和验收共用同项标识；仅保留测试类别、完整参数摘要及安全的自检名。"""
    if tool not in ('run_test', 'run_program') or not isinstance(args, dict):
        return {}
    key = args.get('_test_receipt')
    name = args.get('name')
    brief = {'name': name} if tool == 'run_test' and isinstance(name, str) and re.fullmatch(r'[\w.-]{1,80}', name) else {}
    if (isinstance(key, str) and _TEST_KEY.fullmatch(key) and (tool == 'run_test') == key.startswith('run_test:')
            and args.keys() <= ({'_test_receipt', 'name'} if tool == 'run_test' else {'_test_receipt'})):
        return dict(brief, _test_receipt=key)
    if tool == 'run_test':
        kind = 'run_test'
        identity = [args.get('name'), args.get('folder') or 'D1']
    else:
        program, argv = args.get('program'), args.get('arguments', [])
        kind = _runner(program, argv)
        if not kind:
            return {}
        # 有挂载时由运行时补齐 D1；无挂载的默认目录不能与 D1 混同。
        identity = [program, argv, args.get('folder') or '', args.get('cwd') or '']
    digest = hashlib.sha256(json.dumps(identity, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    return dict(brief, _test_receipt=kind + ':' + digest)


def is_test(call):
    return bool(test_receipt(call['tool'], call.get('args') or {}))


def check_runs(calls):
    """步骤仅在节点内有序；不同用例、另一分支或防重缓存不能洗掉失败。"""
    results = {}
    writes = {}
    for i, call in enumerate(calls):
        node = call.get('node')
        output = call.get('output', '')
        args = call.get('args') or {}
        if call['tool'] == 'write_file' and call.get('ok') and output != '没有变化' and not output.startswith(_CACHED):
            path = str(args.get('path', ''))
            if not path or re.search(r'\.(?:py|js|ts|kt|java|go|rs|cpp|c|cs|sh|html|css|json)$', path, re.I):
                writes[node] = i
        receipt = test_receipt(call['tool'], args)
        if not receipt:
            continue
        key = (node, call['tool'], receipt['_test_receipt'], receipt.get('name', ''))
        if output.startswith(_CACHED):
            results.setdefault(key, (i, 'cached'))
        elif call.get('ok'):
            results[key] = (i, 'pass')
        elif re.match(r'^退出码 -?[1-9]\d*(?:\r?\n|$)', output):
            results[key] = (i, 'fail')
        else:
            results.setdefault(key, (i, 'unknown'))
    failed = [key for key, (_, value) in results.items() if value == 'fail']
    stale = any(value == 'cached' or (value == 'pass' and i < writes.get(key[0], -1))
                for key, (i, value) in results.items())
    return failed, stale, any(value == 'pass' for _, value in results.values())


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


def _check_versions(tree, graph, writes):
    """仅在原有授权和真实写回执同时存在时比对，路径、哈希及文件内容不进入报告。"""
    nodes = {n.get('id'): n for n in tree.get('nodes', ())}
    rooms = {r['id']: r for r in graph.get('rooms', ())}
    expected = {}
    for call in writes:
        node = nodes.get(call.get('node'), {})
        room = rooms.get(node.get('target'))
        args = call['args']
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
            path = workspace.resolve(scope, args['path'], args.get('folder', ''))
            key=workspace.version_key(path)
            if not any(tag+key in node.get('file_versions',{}) for tag in ('','reread:','partial:')):
                return '文件写入凭证与当前授权目录不符'
            expected.setdefault(path, {})[node['id']] = sha
        except (KeyError, OSError, ValueError, RuntimeError):
            return '文件写入凭证暂时无法核验'
    try:
        for path, versions in expected.items():
            if files_flow.version(files_flow.snapshot(path)) not in versions.values():
                return '文件已变化或不存在，原写入凭证失效；请先重读核对，勿覆盖他人修改'
    except (OSError, ValueError):
        return '文件写入凭证暂时无法核验'
    return ''


WRITE_PATH = re.compile(r'''(?:写入|保存(?:为|到)?|新建|创建|生成|修改|修复|修正|\bfix\b)(?:文件)?[ \t]*[「“`"']?([\w./\\-]+\.[a-zA-Z0-9_]+)''', re.I)
_LINK = re.compile(r'https?://[^\s)）]+', re.I)
_ACK = re.compile(r'(?:已(?:经)?|全部)?(?:完成|处理完毕|搞定|翻译完毕|修复完毕|交付|完成翻译|完成调研|完成任务|翻译完成|修复|翻译|整理好)[。！!]*')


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
    if re.search(r'(?:仅|只|严格)(?:以|用)?(?:输出|返回|给出)(?:合法|有效|纯)?\s*JSON\b', text, re.I):
        try:
            json.loads(output)
        except (ValueError, RecursionError):
            yield '请只交付可解析的 JSON'
    for field in re.findall(r'(?:须|要求|需要)(?:包含|保留)(?:字段|标题)?[“「`"]([^”」`"\n]{1,64})[”」`"]', text):
        if field not in output:
            yield '请补齐指定内容：' + field


def inspect(tree, graph, text, output, ledger, report, required_ops):
    """返回缺口及已核对项。证据不足、无法访问、模型意见不等于有失败记录。"""
    gaps, kept = [], []
    calls = ledger.get('tool_calls', [])
    artifacts = current_artifacts(ledger.get('artifacts', []))
    succeeded = set(ledger.get('succeeded_tools', ()))
    failed, stale, passed = check_runs(calls)
    if failed:
        tests = '、'.join(name for _, _, _, name in failed if name)
        gaps.append('自检失败，尚无同项成功复测；请仅修复失败项并复测' + ('：' + tests if tests else ''))
        report['evidence_failed'] = True
        report['failed_nodes'] = list(dict.fromkeys(node for node, *_ in failed if node))
    if stale:
        gaps.append('原自检凭证失效或仅有缓存，请对当前版本重新自检')
    if passed and not failed and not stale:
        kept.append('自检已通过')
    if 'run_test' in required_ops and 'run_test' in succeeded:
        # 指定了命令时，其他自检的成功回执不能替代。
        passed_kinds = {receipt['_test_receipt'].split(':', 1)[0] for c in calls if c.get('ok')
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
    if '已驳回' in reviews.values() or any(a.get('status') == '已驳回' for a in artifacts):
        gaps.append('当前成果已驳回，请按审核意见仅修订被驳回的成果并复审')
        report['evidence_failed'] = True
        for a in artifacts:
            if a.get('status')=='已驳回' and a.get('node'):
                report.setdefault('failed_nodes', []).append(a['node'])
    if any(a.get('size') == 0 for a in artifacts):
        gaps.append('成果内容为空，请补齐正文')
    if any(a.get('status') in ('已通过', '已交付') for a in artifacts):
        kept.append('已有审核通过或已交付的成果')
    if 'review_artifact' in required_ops and artifacts and not any(
            a.get('status') in ('已通过', '已交付', '已驳回') for a in artifacts):
        gaps.append('当前版本尚无成果审核结论')

    writes = {}
    for call in calls:
        if call['tool'] == 'write_file' and call.get('ok'):
            args = call.get('args') or {}
            writes[(call.get('node'), args.get('folder', ''), args.get('path', ''))] = call
    # 只对实际交付目标复核在盘版本，核对/试验过程中的中间写入不是承诺交付的文件。
    relies_on_write = 'write_file' in required_ops or re.search(r'已(?:经)?(?:实际|成功)?写入|文件已(?:保存|写入|更新)', output)
    issue = _check_versions(tree, graph, writes.values()) if relies_on_write else ''
    if issue:
        gaps.append(issue)
    elif writes:
        kept.append('已有文件写入回执')
    for target in WRITE_PATH.findall(text):
        name = target.replace('\\', '/')
        if writes and not any(p and PurePosixPath(str(p).replace('\\', '/')).match(name) for _, _, p in writes):
            gaps.append('缺少指定文件的写入回执：' + target[:120])
    if relies_on_write and not re.search('清空|空文件|留空|置空', text) and any(
            'content' in (c.get('args') or {}) and not str(c['args']['content']).strip() and '合并' not in c.get('output', '')
            for c in writes.values()):
        gaps.append('写入文件内容为空，请核对指定交付')

    if re.search(r'(?:读取|查看|打开)(?:工作区(?:内的?)?)?(?:文件|[\w./\\-]+\.[a-zA-Z0-9_]+)|read_file', text):
        if 'read_file' not in succeeded and 'read_handoff' not in succeeded:
            gaps.append('未见要求的文件读取回执')
    if not output:
        gaps.append('交付为空，请补全实际结果')
    elif not (artifacts or 'write_file' in succeeded):
        if report['type'] in ('翻译', '开发/修复', '调研', '数据/文档') and _ACK.fullmatch(output) and not re.search('仅回复|只回复|只需回复', text):
            gaps.append('仅有完成声明，请补交实际结果')
        else:
            gaps.extend(_content_gaps(report['type'], text, output))
    return gaps, kept
