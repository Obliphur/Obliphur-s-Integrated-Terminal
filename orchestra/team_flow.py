"""任务树内的协作信号。调用方持有任务锁；不发信、不调模型、不改变执行授权。"""
import hashlib
import json


_WRITE_TOOLS = ('write_file', 'edit_file', 'apply_patch')
_TEST_TOOLS = ('run_test', 'project_test', 'run_program')


def _contract(node):
    """只复用明确要求，不再从交付、上级总任务或依赖资料推断本人的操作。"""
    from . import verifier
    if (not node.get('parent') or node.get('action') != 'delegate' or node.get('kind') == 'notice'
            or node.get('instructions')):
        return None
    message = node['message'].partition('【前置依赖步骤成果】')[0]
    # 有条件、示例或限制的派工不根据片段发起补做，交由主管结合原文验收。
    if (verifier._OPTIONAL_ACTION.search(message) or verifier._NON_ACTION.search(message)
            or any(word in message for word in ('方案', '建议', '如果', '仅审查'))):
        return None
    ops = verifier.extract_requirements(message)['required_ops']
    positive, _ = verifier._action_text(verifier._instructions(message))
    return positive, 'write_file' in ops, 'run_test' in ops


def contract_hint(node):
    contract = _contract(node)
    if not contract:
        return ''
    _, write, test = contract
    items = (['指定范围内实际改动、沿用原入口'] if write else []) + (['指定测试与当前版本结果'] if test else [])
    if not items:
        return ''
    return '【交付核对】' + '；'.join(items) + '。只按原指令和权限办理，不能用建议代替；已满足、受阻或效果未知时据实说明，不重复执行。\n'


def delivery_gap(node, ledger, *, tree=None, graph=None):
    """按明确委派和本人台账核对；不解读答复中的肯定、否定或引用。"""
    from . import acceptance
    contract = _contract(node)
    if not contract:
        return None
    positive, write, test = contract
    calls = [c for c in ledger['tool_calls'] if c['node'] == node['id']]
    own = [c for c in calls if c['ok']]
    if write:
        writes = [c for c in own if acceptance._is_real_write(c)]
        matches = acceptance._receipt_matcher({}, {})
        if not writes or any(not any(matches(c, None, path) for c in writes)
                             for path in acceptance.WRITE_PATH.findall(positive)):
            return 'write_file', _WRITE_TOOLS
    if test or (write and any(acceptance.is_test(c) for c in calls)):
        failed, stale, passed = acceptance.check_runs(calls, tree, graph=graph)
        if failed:
            # 仅建议本人先定位真实失败，不把程序或其参数放入重放队列。
            return 'failed_test', ('read_file', 'read_result')
        targets = acceptance._requested_tests(positive)
        if test and acceptance.RUN_TEST_TOOL.search(positive) and not any(c['tool'] == 'run_test' for c in own):
            return 'run_test', ('run_test',)
        if test and (stale or not passed or any(not any(acceptance._test_covers(t, c) for c in own) for t in targets)):
            return 'run_test', _TEST_TOOLS
    return None


def check_delivery(job, node, text, ledger, tools, exposed, *, can_retry=True):
    """只退回原节点一次。标记不足不等于发放授权；后续执行仍须通过完整宿主校验。"""
    from . import acceptance, capabilities, communications, metering, scheduler, verifier
    # 中间主管不得在本人目录重复下属已执行的操作；终验仍负责核对完整台账。
    gap = delivery_gap(node, ledger, tree=job.t, graph=getattr(job, 'graph', None))
    node.pop('delivery_gap', None)
    if gap and gap[0] != 'failed_test':
        delegated = {child['id'] for child in job.t.get('nodes', ()) if child.get('parent') == node.get('id')
                     and child.get('action') == 'delegate' and child.get('state') == '已完成'}
        if delegated and any(c['node'] in delegated and c['ok'] and c['tool'] in gap[1]
                             and (gap[0] != 'run_test' or acceptance.is_test(c)) for c in ledger['tool_calls']):
            return ''
    if not gap:
        return ''
    name, choices = gap
    node['delivery_gap'] = name
    tree = job.t
    last = node.get('last_tool_error') or {}
    diagnosing = name == 'failed_test'
    if (not can_retry or verifier.reports_partial(text, node) or node.get('delivery_repair') or node.get('failed_program')
            or (node.get('failed_programs') and not diagnosing)
            or tree.get('effect') or tree.get('scheduled') or tree.get('approval')
            or scheduler.lightweight(node) or node.get('tool_queue')
            or last.get('uncertain') or last.get('code') in ('approval','permission','conflict')
            or metering.exceeded(tree) or (tree.get('limit') and tree['limit'] - tree['calls'] < 3)
            or communications.pending(tree, node['id']) or node.get('instructions')
            or any(r.get('tool') in choices and r['result'].get('status') == 'failed'
                   for r in node.get('tool_receipts', ()))):
        return ''
    # 不能借旧 tool_names 或兄弟节点的工具记录补权限。只从本轮真实授权表发现被隐藏的签名。
    available = [k for k in choices if k in tools and (k in exposed or 'discover_tools' in exposed)]
    if not available:
        return ''
    key = next((k for k in available if k in exposed), available[0])
    visible = key in exposed
    if not visible:
        capabilities.discover(node, tools, {'query':key})
    node['delivery_repair'] = dict(operation=name, tool=key, visible=visible)
    state = '已展示' if visible else '已通过发现入口调出'
    if diagnosing:
        return ('交付核对：本人自检有明确失败回执。可用 ' + key + ' 核实原因，自主选择修复方式或说明受阻；只修原委派范围内的问题，'
                '有实质修正后才按原审批规则复测失败项，禁止原样重跑或扩大权限；无法修正则如实交回主管。')
    return (f'交付核对：本节点缺少 {name} 成功回执，当前工具 {key} {state}。'
            '仅在原指示、目录和授权范围内补齐未完成项；不得绕过审批、扩大范围或重做已有操作。'
            '如不适用、有真实阻塞或不确定操作是否生效，明确说明依据后交回主管。')


def handback(parent, child, room=None):
    """有完整上行原文时引用原步骤；长交付只在可回查时改发索引。"""
    from . import subtask_results
    text = child.get('output') or child.get('error', '')
    if text and child.get('output'):
        for item in reversed(parent.get('progress_reports', ())):
            if item.get('node_id') == child['id'] and item.get('message') == text:
                step = item.get('step')
                if (type(step) is int and 0 <= step < len(parent['steps']) and parent['steps'][step].startswith('阶段进度 · ')
                        and parent['steps'][step].endswith('：' + text)):
                    subtask_results.bind_step(child, step, parent['steps'][step])
                    return f"交付 task_id={child['id']}，版本 {subtask_results.revision(child)}，正文同此前阶段进度。"
                break
    if (len(text) <= subtask_results.SHORT_INLINE_LIMIT or not child.get('output')
            or not (room or {}).get('auto_compact', True)
            or 'read_subtask_result' not in parent.get('tool_names', ()) or parent.get('provider') == 'demo'):
        return text
    return f"交付索引 task_id={child['id']}，版本 {subtask_results.revision(child)}，共 {len(text)} 字；结论见协作成果区，按需回查原文。"


def write_scope(item):
    """保存派发时的写入意图，不把后续注入的依赖回执当作指令。"""
    from .acceptance import WRITE_PATH
    paths = item.get('write_paths')
    if not isinstance(paths, list):
        paths = []
    return [p.strip() for p in paths[:32] + WRITE_PATH.findall(str(item['message']))[:32]
            if isinstance(p, str) and 0 < len(p.strip()) <= 1024]


def independent(nodes, rooms):
    """只比较声明的文件名，不访问文件系统。实际写入仍经过授权和版本校验。"""
    import ntpath
    owners = {}
    for node in nodes:
        rid = node['target']
        roots = rooms.get(rid, {}).get('mounts') or ['']
        keys = {ntpath.normcase(ntpath.normpath(ntpath.join(str(root), path)))
                for root in roots for path in node.get('write_paths', ())}
        if any(key in owners and owners[key] != rid for key in keys):
            continue
        owners.update(dict.fromkeys(keys, rid))
        yield node


def visible(tools):
    """仅裁剪本轮模型看到的签名。单独授权的旧工具及按连接分权的操作原样保留。"""
    result = dict(tools)
    for old, preferred in (('submit_result', 'submit_final_result'),
                           ('dispatch_parallel', 'dispatch_plan'),
                           ('get_task_status', 'inspect_subtasks')):
        if preferred in result:
            result.pop(old, None)
    return result


def _key(name, args):
    if not isinstance(args, dict):
        return None
    if name in ('report_progress', 'notify_user'):
        text = args.get('message')
        if not isinstance(text, str) or not 0 < len(text.strip()) <= 24000:
            return None
        value = text.strip().replace('\r\n', '\n')
    elif name == 'update_plan':
        # 仅匹配上次已落账的同一请求。增量不能在空计划上试跑；版本冲突交给宿主原子判定。
        from . import work_progress
        try:
            value = work_progress.plan_key(args)
        except (ValueError, TypeError, RecursionError):
            return None
        if not value:
            return None
    else:
        return None
    return hashlib.sha256(value.encode('utf-8', 'surrogatepass')).hexdigest()


def remember(node, name, args):
    """仅在成功落账时调用；每类只留上次摘要，旧计划回退或改报新情况都可通过。"""
    key = _key(name, args)
    if key:
        node.setdefault('team_last', {})[name] = key
    elif name == 'update_plan':
        node.get('team_last', {}).pop(name, None)


def redundant(node, name, args):
    """判断不写状态，失败、未校验或尚待执行的调用不能作为成功凭据。"""
    key = _key(name, args)
    if not key:
        return False
    latest = node.get('team_last', {}).get(name)
    if latest:
        return latest == key
    if name == 'update_plan':
        return False
    # 旧任务只在展示步骤中保留进度回执。计划摘要缺少完整阶段，不能猜测。
    from . import verifier
    for raw in reversed(node.get('steps', ())):
        if not isinstance(raw, str) or not raw.startswith('["' + name + '"'):
            continue
        item = verifier._parse_step_entry(raw)
        if item and item[3] and item[2] and not item[2].startswith('未送达'):
            return _key(name, item[1]) == key
    return False


def _direct(parent, child):
    return (parent.get('id') == child.get('parent') and not parent.get('coordinator')
            and parent.get('target') == child.get('source') not in (None, '', 'main')
            and child.get('target') not in (None, '', 'main', parent['target'])
            and child.get('state') == '已完成' and not child.get('blocked')
            and child.get('kind') != 'notice' and child.get('action') in ('delegate', 'send', 'review')
            and not child.get('recipient') and child.get('provider') != 'portal')


def notify(tree, child):
    """串行、并行均由原派发回执交付。仅给任务内直属派发者登记一次完成信号。"""
    if tree.get('scheduled') or not child.get('parent') or not child.get('id'):
        return False
    parent = next((n for n in tree['nodes'] if n['id'] == child['parent']), None)
    if not parent or not _direct(parent, child) or child not in tree['nodes']:
        return False
    done = parent.setdefault('team_done', [])
    from .subtask_results import revision
    versions = parent.setdefault('team_revisions', {})
    if child['id'] in done:
        if versions.get(child['id'], 1) >= revision(child):
            return False
    else:
        done.append(child['id'])
    versions[child['id']] = revision(child)
    return True


def context(tree, node, rooms=None, *, include_results=False, token_budget=None, steps_text=''):
    """不覆盖 return_result、排队指示或交付内容；include_results=True 时输出独立协作成果区块。"""
    if include_results:
        from . import subtask_results
        text, _ = subtask_results.format_section(tree, node, rooms, token_budget=token_budget, mark_inline=True, steps_text=steps_text)
        return ('\n' + text) if text else ''
    done = set(node.get('team_done', ()))
    if not done or tree.get('scheduled'):
        return ''
    # 并行由汇总回执带上状态（含空结果）。串行的空结果旧回执只写「已送达」。
    # 步骤已折叠时也只补状态，不从下属重新复制文件、参数、会话或交付正文。
    serial = [c for c in tree['nodes'] if c['id'] in done and _direct(node, c) and not c.get('batch')]
    if not serial:
        return ''
    from . import verifier
    delivered = {node.get('return_result')}
    for raw in node.get('steps', ()):
        if raw.startswith(('["request_task"', '["send_message"', '["request_review"',
                           '["handoff_file"', '["share_artifact"')):
            item = verifier._parse_step_entry(raw)
            if item:
                delivered.add(item[2])
        else:
            delivered.add(raw)
    missing = [c['target'] for c in serial if not c.get('output') or c['output'] not in delivered]
    if not missing:
        return ''
    return '\n下属已完成，当前缺少完整交付正文（不代表验收通过）：' + json.dumps(missing, ensure_ascii=False)
