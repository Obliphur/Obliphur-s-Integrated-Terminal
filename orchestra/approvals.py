"""宿主审批的受限复用与失败纠偏。主管只能调整方案，不能签发本机权限。"""
import hashlib
import re
from pathlib import Path

from . import areas, capabilities, downloads, tool_recovery, workspace


def scope(tree, owner, room, call, title, detail):
    """同类授权只匹配已验证的目标与操作，不授权任意脚本或原始命令。"""
    if not call or not owner.get('pending_stamp') or tree.get('scheduled') or tree.get('finished'):
        return {}
    name, args = call['tool'], call['args']
    if name not in ('write_file', 'run_test', 'run_program'):
        return {}
    try:
        if name != 'run_program':
            folder = args.get('folder', '')
            base = workspace.root(room, folder)
        if name == 'run_program':
            request = downloads.parse(room, args)
            if not request or request.preview() != (title, detail):
                return {}
            target, label = request.scope()
        elif name == 'write_file':
            path = workspace.resolve(room, args['path'], folder)
            if (not detail.startswith('MISSING → ') or title != '写入文件 ' + str(path) or path.exists()
                    or not path.is_relative_to(base) or path.suffix.lower() not in ('.md', '.txt')
                    or workspace.PRIVATE_PATH.search(str(path)) or not args.get('content', '').strip() or len(detail) > 65536):
                return {}
            parent = path.parent.stat()
            target = [str(path.parent), parent.st_dev, parent.st_ino, path.suffix.lower()]
            label = f'仅该员工在 {path.parent} 新建 {path.suffix.lower()} 文档，不覆盖已有文件'
        else:
            test = args['name']
            if base != workspace.ROOT or test not in workspace.TESTS or title != '运行 OIT 自检':
                return {}
            script = base / 'checks' / test
            if script.resolve() != script or not script.is_file() or script.stat().st_size > 2_000_000:
                return {}
            target = [str(script), hashlib.sha256(script.read_bytes()).hexdigest()]
            label = f'仅该员工复测 {test}；入口变更后重新确认，依赖仍按当前项目加载'
        binding = [tree['id'], tree.get('version'), tree.get('scope'), owner['id'], owner.get('profile'),
                   owner.get('override_profile'), owner['pending_stamp'], target]
        return dict(scope=tool_recovery.fingerprint(room, name, binding), scope_label=label)
    except (ValueError, OSError, KeyError, RuntimeError):
        return {}


def review(job, node, call):
    """高风险自编命令先交直属主管选方案，肯定答复也只能继续到正常宿主审批。"""
    from . import decisions
    if call['tool'] != 'run_program' or capabilities.risk('run_program', call['args']) != 'critical':
        return False
    key = job._tool_fp('host_review', [call, node.get('pending_stamp')])
    if node.get('host_reviewed') == key or not decisions.manager(job, node):
        return False
    args = call['args']
    if job.t.get('host_grants'):
        room = areas.effective(job.graph, job.rooms[node['target']])
        request = downloads.parse(room, args)
        if request and scope(job.t, node, room, call, *request.preview()).get('scope') in job.t['host_grants']:
            # 省去同类下载的重复主管咨询，执行入口仍逐项重算并检查用户授权。
            return False
    program = Path(args.get('program') or '').name[:80]
    # 只传用途和风险提示，不把命令、环境变量、脚本或文件正文带到主管的新会话。
    question = (f'拟运行 {program}。{capabilities.program_reason(args)}请判断任务是否需要该操作。'
                '若可用现有项目自检、只读检查等方案，请用 revise 指明；确有必要才交用户核对原始命令。')
    if not decisions.begin(job, node, question, 'request_access'):
        return False
    node['consult']['host_review'] = key
    job.save(timeline=[job.event(node['target'], 'manager_request', question, node['id'])])
    return True


def observe_failure(tree, node, call, output, outcome):
    """仅使用真实程序回执，识别同一失败；不保存额外的程序正文。"""
    name = call['tool']
    if name not in ('run_program', 'run_test', 'project_test', 'browser_test') or outcome.get('returncode') is None:
        return
    if outcome.get('reused'):
        return
    fp = _program_key(call)
    pending = node.setdefault('failed_programs', {})
    if node.get('failed_program'):
        old = node.pop('failed_program')
        pending.setdefault(old['fp'], old)
    if outcome['returncode'] == 0:
        if pending.pop(fp, None):
            diag = tree.setdefault('diagnostics', {})
            diag['program_retests_passed'] = diag.get('program_retests_passed', 0) + 1
        return
    text = str(output)
    errors = re.findall(r'(?m)^\s*(?:\w*(?:Error|Exception)|FAILED|FAIL|ERROR)\b[^\n]{0,240}', text)
    failure = (errors[-1].strip() if errors else text[-240:])
    signature = hashlib.sha256(failure.encode()).hexdigest()[:20]
    old = pending.pop(fp, {})
    repeated = old.get('signature') == signature and old.get('epoch') == tree.get('write_epoch', 0)
    pending[fp] = dict(signature=signature, epoch=tree.get('write_epoch', 0), checked=False)
    if len(pending) > 32:
        del pending[next(iter(pending))]
    diag = tree.setdefault('diagnostics', {})
    diag['program_failures'] = diag.get('program_failures', 0) + 1
    hint = '同类错误再次发生，请先读取失败位置或完整回执，修正后再复测。' if repeated else '请先核对失败原因，修正后只复测失败项，不要原样重跑。'
    if 'provider' in text and ('PROVIDERS' in text or '配置' in text):
        hint += '优先核对测试配置中的 provider 和允许值。'
    args = call['args']
    argv = args.get('arguments') or []
    if (name == 'run_program' and Path(args.get('program', '')).name.lower() in ('node', 'node.exe')
            and len(argv) >= 2 and argv[0] in ('-e', '--eval') and 'undefined' in text
            and any(int(i) > len(argv) - 2 for i in re.findall(r'process\.argv\[([0-9]{1,6})\]', argv[1]))):
        hint += '检查 Node -e 参数下标：脚本后的首个实参是 process.argv[1]，不同于运行脚本文件。'
    node['steps'].append(hint)


def _program_key(call):
    import json
    args = call['args']
    if call['tool'] == 'project_test' and args.get('action') == 'rerun':
        args = dict(args, action='run')
    return hashlib.sha256(json.dumps([call['tool'], args], sort_keys=True).encode()).hexdigest()


def needs_correction(tree, node, call):
    if call['tool'] not in ('run_program', 'run_test', 'project_test', 'browser_test'):
        return False
    if call['tool'] == 'project_test' and call['args'].get('action', 'discover') == 'discover':
        return False
    fp = _program_key(call)
    last = node.get('failed_programs', {}).get(fp)
    if not last and node.get('failed_program', {}).get('fp') == fp:
        last = node['failed_program']
    return bool(last and last['epoch'] == tree.get('write_epoch', 0) and not last['checked'])
