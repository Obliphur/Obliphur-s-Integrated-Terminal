"""仅中止连续重放的同一批请求，不推断任务是否有进展。"""
from . import progress_eval, subtask_results
from .progress_eval import digest as _digest


def _context(node, tree=None):
    # 只看新指示、答复、下级回报；通信已读标志、步骤折叠、模型自述不算进展。
    # 工作区可能在首次 inspect_subtasks 落账时初始化，不应重置 P47 轮询计数。
    signals = progress_eval.signals(node)
    if isinstance(tree, dict) and node.get('id'):
        pid = node['id']
        kids = []
        for c in tree.get('nodes') or ():
            if c.get('parent') == pid:
                kids.append([c.get('id', ''), c.get('state', ''), int(c.get('output_revision') or (1 if c.get('output') else 0)),
                             len(c.get('progress_reports') or ()), len(c.get('instructions') or ())])
        if kids:
            signals.append(kids)
    return _digest(signals)


def active_children(node, tree):
    return any(subtask_results._is_active(c) for c in
               subtask_results.descendants(tree, node.get('id'), direct_only=True))


def evaluate_turn(node, tree, *, calls):
    """只比较完整调用和上批回执的指纹。参数、结果、插话或交付变化立即放行。"""
    if not calls:
        node.pop('stall_state', None)
        return {'action': 'continue'}
    polling = all(c['tool'] in ('inspect_subtasks', 'get_task_status') for c in calls)
    if polling:
        # 查询中的计时字段不是状态变化。子任务实际运行时等待，不丢弃其交付。
        signature = _digest(['status', _context(node, tree)])
    else:
        batch = [(c['tool'], c.get('args', {})) for c in calls]
        receipts = (node.get('steps') or [])[-len(batch):]
        signature = _digest([batch, receipts, _context(node, tree), node.get('work_scope'), tree.get('write_epoch')])
    last = node.get('stall_state') or {}
    count = last.get('count', 0) + 1 if signature == last.get('sig') else 1
    node['stall_state'] = dict(sig=signature, count=count)
    if polling and count > 1 and active_children(node, tree):
        return {'action': 'wait_subtasks'}
    if count < (5 if polling else 10):
        return {'action': 'continue'}
    label = ' / '.join(dict.fromkeys(c['tool'] for c in calls))[:160]
    reason = f'连续重复执行 {label}（{count} 次），未见回执变化，已保留成果。'
    children = subtask_results.descendants(tree, node.get('id'), direct_only=True)
    preserved = [dict(id=c['id'], target=c.get('target', ''), state=c.get('state', ''),
                      length=len(str(c.get('output') or '')), revision=subtask_results.revision(c)) for c in children]
    report = dict(tool=label, count=count, reason=reason, level=4)
    node['stall_report'] = dict(report, preserved_subtasks=preserved)
    node['loop_history'] = (node.get('loop_history') or [])[-11:] + [dict(report, action='pause', step=node.get('calls', 0))]
    return dict(report, action='pause')
