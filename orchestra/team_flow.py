"""任务树内的协作信号。调用方持有任务锁；不发信、不调模型、不改变执行授权。"""
import hashlib
import json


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
        # 复用宿主校验与规范化；阶段次序和说明有意义，单改调整理由不算新进展。
        from . import work_progress
        trial = {}
        try:
            work_progress.update(trial, {}, args)
        except (ValueError, TypeError, RecursionError):
            return None
        value = json.dumps(trial['work_plan']['stages'], ensure_ascii=False, sort_keys=True)
    else:
        return None
    return hashlib.sha256(value.encode('utf-8', 'surrogatepass')).hexdigest()


def remember(node, name, args):
    """仅在成功落账时调用；每类只留上次摘要，旧计划回退或改报新情况都可通过。"""
    key = _key(name, args)
    if key:
        node.setdefault('team_last', {})[name] = key


def redundant(node, name, args):
    """判断不写状态，失败、未校验或尚待执行的调用不能作为成功凭据。"""
    key = _key(name, args)
    if not key:
        return False
    latest = node.get('team_last', {}).get(name)
    if latest:
        return latest == key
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
    if child['id'] in done:
        return False
    done.append(child['id'])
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
