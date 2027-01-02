"""直属返工只关联历史版本。执行、授权、写入基线和验收始终属于本次节点。"""
from . import dialog_history, idle_context, progress_eval, subtask_results, work_state


_LABEL = '【同一任务返工】此前交付、工具记录及测试仅作资料，不代表本次执行、授权或当前文件版本。最新要求：\n'


def _scope(tree, node, room, chat):
    # 换模型仅允许同一接收方；没有可验证的接收方时保守限定在原会话。
    binding = tree.get('bindings', {}).get('profiles', {}).get(node['profile']) or {}
    receiver = binding.get('receiver') if binding.get('api') else None
    return progress_eval.digest([receiver or chat['id'], chat['context'], work_state._scope(room),
                                 *(room.get(k) for k in ('agent', 'tool_plan', 'tool_allow', 'mcp_tools', 'bridge'))])


def can_continue(tree, old):
    """只接续已交回的工作，不替原节点确认成功，也不接管仍待决的操作。"""
    if (old.get('state') not in ('已完成', '受阻', '部分完成') or not old.get('output')
            or old.get('pending') or old.get('pending_wait') or old.get('tool_queue')
            or old.get('turn_inflight') or old.get('dependency_blocked') or old.get('consult')
            or (old.get('last_tool_error') or {}).get('uncertain')
            or tree.get('effect_node') == old['id'] or tree.get('status') == '已取消'):
        return False
    if old.get('provider_failure'):
        return bool(old.get('steps') or old.get('dialog'))
    return True


def _visible(desk, chat, tree, old):
    key = old.get('delivery_chat')
    if not key:
        return False
    source = chat
    if key != chat['id']:
        try:
            with desk.lock:
                source = desk.load(key)
        except (ValueError, OSError):
            return False
    # 原任务快照保留审计记录，但不允许绕过清空、手动切分或会话压缩。
    return any(r.get('task_id') == tree['id'] and r.get('node_id') == old['id']
               and not r.get('confirmation') and (r.get('answer') or r.get('result')) == old['output']
               for r in reversed(idle_context.visible_history(source)))


def bind(job, node, room, chat):
    """在取得员工会话后重验每条历史边；跨恢复只持久化引用和压缩边界。"""
    if not node.get('parent') or node.get('action') != 'delegate':
        return []
    if (chat['context'] == 'none' or room.get('mode', 'controlled') != 'controlled'
            or chat['provider'] not in ('api', 'codex', 'claude')):
        node.pop('delivery_scope', None)
        if node.get('previous_task_id'):
            node['history_detached'] = True
        return []
    tree = job.t
    scope = _scope(tree, node, room, chat)
    node.update(delivery_chat=chat['id'], delivery_scope=scope)
    if not node.get('previous_task_id') or node.get('history_detached'):
        return []
    pool = {c['id']: c for c in tree['nodes'] if c.get('parent') == node['parent']
            and c['source'] == node['source'] and c['target'] == node['target'] and c['action'] == 'delegate'}
    chain, current = [], node
    while current.get('previous_task_id') and not current.get('history_detached'):
        old = pool.pop(current['previous_task_id'], None)
        if (not old or old.get('delivery_scope') != scope or not can_continue(tree, old)
                or subtask_results.revision(old) != current['previous_revision']
                or not _visible(job.desk, chat, tree, old)):
            if not chain:
                node['history_detached'] = True
            break
        chain.append(old)
        current = old
    return chain[::-1]


def resumed(chat, node, chain):
    """仅在客户端仍持有本版或直接前版会话时省略已经送达的历史。"""
    return bool(chain and chat.get('sid') and chat['provider'] in ('codex', 'claude') and
                chat.get('sid_owner') in (node['id'], chain[-1]['id']))


def visible_history(chat, task_id, chain):
    # 已还原的交付不再作为普通对话插到原任务之前，保留待接收通知和其他对话。
    ids = {c['id'] for c in chain}
    return [r for r in idle_context.visible_history(chat) if r.get('pending') or r.get('confirmation')
            or r.get('task_id') != task_id or r.get('node_id') not in ids]


def _instructions(old):
    return [r.get('page_digest') or r['message'] for r in old.get('instructions', ())]


def _summary(chain):
    rows = [dict(user='\n'.join([c['message'], *_instructions(c)]), answer=c['output'],
                 document='\n'.join(c['steps'])) for c in chain]
    return idle_context._summary(rows, '', 1200)


def project(node, chain, task, route):
    """投影到本次请求，不复制旧步骤或改写任何一版的对话下标。"""
    if not chain:
        return task, []
    cut = len(chain) if node.get('history_compacted') else 0
    for i, old in enumerate(chain):
        if old.get('history_compacted'):
            cut = max(cut, i)
    prefix = '【前次工作摘要，仅供参考】\n' + _summary(chain[:cut]) + '\n' + _LABEL if cut else ''
    messages = []
    for old in chain[cut:]:
        original = prefix + old['message']
        prefix = ('【前版受阻，未通过验收】' if old.get('blocked') or old['state'] != '已完成' else '') + _LABEL
        if route and old.get('dialog'):
            messages.append(dialog_history.prepare(old, original, {}, route))
        else:
            text = '\n'.join([original, *old['steps'], *_instructions(old)])
            if route:
                messages.append(dict(task=text, answer=old['output']))
            else:
                prefix = text + '\n上次交付：' + old['output'] + '\n' + prefix
    return prefix + task, messages
