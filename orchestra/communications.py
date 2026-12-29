"""P17 组织通信：批次生命周期、插话队列、广播和循环熔断。"""
import time
import secrets
import threading
from . import relations, protocol
from .board import require

MAX_PAIR_TURNS = 6
ACTIVE_STATES = ("待处理", "排队中", "执行中", "等待子任务", "等待并行子任务", "冷却重试中")


def stamp():
    return time.time()


def lifecycle():
    return {"status": "delivered", "delivered_at": stamp(), "read_at": None, "executed_at": None}


def register(tree, node, parent=None, *, max_pair_turns=MAX_PAIR_TURNS):
    """登记路由调用栈，同一对员工双向共用次数；返回空串表示允许。"""
    source, target = node.get("source", ""), node.get("target", "")
    chain = list((parent or {}).get("call_chain") or [])
    if not chain:
        chain = [source]
    if not chain or chain[-1] != source:
        chain.append(source)
    if target in chain:
        return f"通信循环熔断：{' → '.join(chain + [target])}"
    node["call_chain"] = chain + [target]
    pairs = tree.setdefault("pair_turns", {})
    key = '->'.join(sorted((source, target)))
    pairs[key] = int(pairs.get(key, 0) or 0) + 1
    node["pair_turn"] = pairs[key]
    if pairs[key] > max_pair_turns:
        return f"通信循环熔断：{source} ↔ {target} 往返超过 {max_pair_turns} 次"
    return ""


def mark_read(node):
    state = node.setdefault("communication", lifecycle())
    if not state.get("read_at"):
        state["read_at"] = stamp()
    state["status"] = "read"


def mark_executed(node):
    state = node.setdefault("communication", lifecycle())
    state["executed_at"] = state.get('executed_at') or stamp()
    state["status"] = "executed"


def _duplicate(tree, node, source, text):
    # 只与该节点最后一条指示比较，保留改口后恢复原要求（甲→乙→甲）的顺序。
    rows = tree.get('task_injections', {}).get(node['id']) or node.get('instructions')
    if rows and rows[-1]['source'] == source and rows[-1]['message'] == text:
        return rows[-1]


def enqueue(tree, node_id, message, *, source="main", kind="interject"):
    node = next((n for n in tree.get('nodes', ()) if n['id'] == node_id), {'id': node_id})
    return _enqueue(tree, node, message, source, kind)[0]


def _enqueue(tree, node, message, source, kind):
    text = str(message or "").strip().replace('\r\n', '\n')
    if not text or len(text) > 24000:
        raise ValueError("插话内容须在 1 至 24000 字之间")
    previous = _duplicate(tree, node, source, text)
    if previous:
        return previous, False
    item = {"id": secrets.token_hex(12), "node_id": node['id'],
            "source": source, "kind": kind, "message": text, "created_at": stamp(),
            "communication": lifecycle(), "read_at": None}
    tree.setdefault("task_injections", {}).setdefault(node['id'], []).append(item)
    # 旧的空转提示会在 before_turn 前生效。替换而非删除，避免与正在取提示的执行线程争抢。
    if node.get('loop_hint'):
        node['loop_hint'] = dict(action='guide', hint='收到新指示，请先核对更新的要求。')
    return item, True


def consume(tree, node_id):
    rows = tree.setdefault("task_injections", {}).pop(node_id, [])
    now = stamp()
    for row in rows:
        row["read_at"] = now
        mark_read(row)
    return rows


def pending(tree, node_id=None):
    queue = tree.get("task_injections") or {}
    if node_id is not None:
        return list(queue.get(node_id) or [])
    return [item for rows in queue.values() for item in rows]


LABEL = {'delivered': '已送达', 'read': '已读取', 'executed': '已执行'}
TOOLS = ('report_progress', 'follow_up', 'broadcast_down')


def receipts(tree):
    return {n['target']: dict(n['communication']) for n in tree['nodes']
            if n.get('communication') and (not n.get('parent') or n.get('recipient'))}


def events(tree):
    """与快照同事务记账；重复保存不会重新记时。"""
    rows = []
    for node in tree['nodes']:
        if node.get('coordinator'):
            continue
        if not node.get('call_chain') and (not node.get('parent') or node.get('recipient')):
            register(tree, node)
        for item in [node, *node.get('instructions', []), *pending(tree, node['id']), *node.get('progress_reports', [])]:
            state = item.get('communication')
            if not state:
                continue
            for stage, label in LABEL.items():
                if state.get(stage + '_at') and stage not in item.setdefault('logged', []):
                    item['logged'].append(stage)
                    rows.append((node['target'], item.get('source', ''), stage,
                                 label + ' · ' + item['message'][:96], item['id']))
    return rows


def decorate(store, rows):
    """会话写在完工门禁前，展示时按节点编号查询已提交的回执。"""
    by_id = {row['node_id']: row for row in rows if row.get('node_id')}
    if not by_id:
        return rows
    with store.open() as db:
        ids = list(by_id)
        for start in range(0, len(ids), 400):
            chunk = ids[start:start+400]
            sql = 'SELECT ref,kind,stamp FROM timeline WHERE ref IN (' + ','.join('?' * len(chunk)) + ') ORDER BY rowid'
            for ref, stage, at in db.execute(sql, chunk):
                if stage in LABEL:
                    state = by_id[ref].setdefault('communication', {})
                    state['status'] = stage
                    state[stage + '_at'] = state.get(stage + '_at') or at
    return rows


def _can_inject(job, node):
    room = job.rooms[node['target']]
    return (node.get('kind') != 'notice' and not node.get('local_management')
            and node.get('provider') != 'portal' and not room.get('portal')
            and room.get('overrides', {}).get(node['source'], room.get('policy')) != 'receive')


def interject(job, req):
    require(req.get('source', 'main') == 'main', '插话只能由主管发起')
    with job.tree_lock:
        require(not job.finished and not job.t['finished'] and not job.cancel.is_set()
                and job.t['status'] == '执行中', '任务当前不能插话')
        matches = [n for n in job.t['nodes'] if n['target'] == req.get('target') and not n.get('coordinator')
                   and n['state'] in ('执行中', '等待子任务', '等待并行子任务')
                   and (not req.get('node') or req['node'] == n['id']) and n.get('provider') != 'portal'
                   and n['kind'] != 'notice']
        require(len(matches) == 1, '请选择一个正在执行或等待子任务的节点')
        node = matches[0]
        require(_can_inject(job, node), '该节点不能处理插话，请直接发送新消息')
        item, created = _enqueue(job.t, node, req.get('message'), 'main', 'interject')
        if created:
            job.save(timeline=[job.event(node['target'], 'interject_queued', '插话排队：' + item['message'][:100], node['id'], 'main')])
        return dict(id=item['id'], node=node['id'], status=item['communication']['status'])


def acknowledge_notices(job, history, stage):
    """仅在旧通知进入本轮上下文后回写原任务时间线，避免直接覆盖并发任务快照。"""
    rows = [t for t in history if t.get('pending') and t.get('node_id') and t.get('task_id')
            and t.get('communication') and not t['communication'].get(stage + '_at')]
    if not rows:
        return
    with job.db.open() as db:
        for row in rows:
            if stage == 'read':
                mark_read(row)
            elif row['communication'].get('read_at'):
                mark_executed(row)
                row.pop('pending', None)
            else:
                continue
            db.execute('''INSERT INTO timeline SELECT ?,?,?,?,?,?,?,? WHERE NOT EXISTS
                       (SELECT 1 FROM timeline WHERE task=? AND ref=? AND kind=?)''',
                       (secrets.token_hex(12), row['task_id'], row['target'], row['source'], stage,
                        LABEL[stage] + ' · ' + row['user'][:96], row['node_id'], stamp(),
                        row['task_id'], row['node_id'], stage))
    hub = getattr(job.desk, 'hub', None)
    if hub is not None and hasattr(hub, '_wake_canvas'):
        cid = getattr(job.desk, 'canvas_id', None)
        for row in rows:
            hub._wake_canvas(cid, row.get('target'))


def before_turn(job, node, message, local):
    if local['provider'] != 'demo':
        acknowledge_notices(job, local.get('history', []), 'read')
    for report in node.get('progress_reports', []):
        if not report['communication'].get('read_at'):
            mark_read(report)
    rows = consume(job.t, node['id'])
    instructions = node.setdefault('instructions', [])
    instructions.extend(rows)
    if rows:
        # 旧的直接返回不能绕过新要求；保留原结果供修订。
        node.pop('recent_turns', None)
        result = node.pop('return_result', None)
        if result and result not in message:
            message += '\n上次结果（仅作资料）：' + result[:6000]
        if not node.get('parent'):
            from . import verifier
            verifier.sync_requirements(job.t, node, job.graph)
    if rows or not node.get('communication', {}).get('read_at'):
        mark_read(node)
        job.save()
    if instructions:
        # 会话可能重建，仍需保留全部有效指示；旧快照中的连续重复项仅合并展示。
        lines = []
        previous = None
        for row in instructions:
            key = row['source'], row['message']
            if key != previous:
                lines.append(job._room_name(row['source']) + '：' + row['message'])
            previous = key
        label = '最新指示，按时间顺序处理' if rows else '本任务已读指示，保留约束，勿重复执行'
        message += '\n【' + label + '】\n' + '\n'.join(lines)
    return message


def superseded(job, node, row):
    if not pending(job.t, node['id']):
        return False
    node['steps'].append('结单前收到新指示，以下草稿尚未交付，请修订：' + (row['answer'] or row['result'])[:6000])
    node.pop('return_result', None)
    job.save(timeline=[job.event(node['target'], 'supplement', '插话阻止结单，进入补充回合', node['id'])])
    return True


def complete(node):
    if node.get('communication', {}).get('read_at'):
        mark_executed(node)
    for item in node.get('instructions', []) + node.get('progress_reports', []):
        if item['communication']['read_at']:
            mark_executed(item)


def batch_waiting(tree, nodes):
    """并行分支内部可能再串行委派；等待和续办必须定位到真正挂起的叶子。"""
    ids = {n['id'] for n in nodes}
    for node in tree['nodes']:
        if node['parent'] in ids:
            ids.add(node['id'])
        if node['id'] in ids and (node.get('pending_wait') or node['state'] in ('待确认','等待授权','冷却重试中')):
            return node
    return None


def batch_result(job):
    nodes = [n for n in job.t['nodes'] if n.get('recipient')]
    return dict(confirmation=False, pending=all(n['state'] == '已接收' for n in nodes), silent=False,
                answer='', result='\n'.join(job._room_name(n['target']) + ' · ' + n['state'] + '：' +
                                            (n['output'] or n.get('error', '')) for n in nodes))


def blocked_result(node, failure):
    if not node.get('parent') or node['source'] == 'main':
        raise failure
    return dict(answer='', result='下属受阻，请上级决定：' + str(failure)[:500], pending=False,
                confirmation=False, silent=False, blocked=True)


def notify(job, node, message, kind):
    """只能沿父链借助已授权的主管通知边升级。"""
    sender = node
    while True:
        if relations.allowed(job.graph, sender['target'], 'main', 'notice'):
            mail = ('通知', kind + ' · ' + job._room_name(node['target']) + '：' + message, sender['target'])
            break
        if not sender['parent']:
            mail = None
            break
        sender = job._node(sender['parent'])
    job.save(mail=mail, timeline=[job.event(node['target'], 'escalate', kind + '：' + message, node['id'])])


class CircuitOpen(Exception):
    pass


def admit(job, parent, children):
    """在建边的锁内一次校验整批，避免续办重复计数或半批入队。"""
    trial = {'pair_turns': dict(job.t.get('pair_turns', {}))}
    for child in children:
        reason = register(trial, child, parent)
        if not reason and any(c['source'] == child['source'] and c['target'] == child['target'] and
                              c['message'] == child['message'] for c in job.t['nodes']):
            reason = '已阻止重复消息循环'
        if reason:
            parent.pop('pending', None)
            job.log(reason, node=parent)
            if parent.get('parent') and parent['source'] != 'main':
                upper = job._node(parent['parent'])
                job.save(timeline=[job.event(upper['target'], 'circuit_open', reason, parent['id'])])
            else:
                notify(job, parent, reason, '通信熔断，请裁决')
            raise CircuitOpen(reason)
    job.t['pair_turns'] = trial['pair_turns']


def downstream(job, n):
    if job.t['scheduled']:
        return {}
    return {r['name']: r['id'] for r in job.rooms.values() if r['id'] not in ('main', n['target'])
            and r['id'] not in n.get('call_chain', []) and r.get('profile') and not r.get('paused')
            and relations.allowed(job.graph, n['target'], r['id'], 'delegate')}


def expose(job, n, tools):
    if n.get('parent') and n['source'] != 'main':
        tools['report_progress'] = 'message'
    if downstream(job, n):
        tools['follow_up'] = 'target,message'
        tools['broadcast_down'] = 'message'


def send_update(job, n, name, args, *, active_only=False):
    from . import tasks
    require(name in ('follow_up', 'broadcast_down'), '未知的追加要求类型')
    text = str(args.get('message') or '').strip().replace('\r\n', '\n')
    require(0 < len(text) <= 24000, '追加要求须在 1 至 24000 字之间')
    sub = downstream(job, n)
    if name == 'follow_up':
        value = args.get('target')
        sub = {key: rid for key, rid in sub.items() if value in (key, rid)}
        require(len(sub) == 1, '只能向授权直属下属追加要求')
    require(sub, '没有授权直属下属')
    children, live = [], []
    for dest in sub.values():
        prior = [c for c in job.t['nodes'] if c.get('parent') == n['id'] and c['target'] == dest]
        matches = [c for c in prior if c['state'] in ACTIVE_STATES and c.get('kind') != 'notice']
        if matches:
            for c in matches:
                if not _can_inject(job, c):
                    require(active_only, '该节点不能处理追加要求')
                elif not _duplicate(job.t, c, n['target'], text):
                    live.append(c)
        elif not active_only:
            if (prior and prior[-1]['state'] in ('已完成', '已接收') and
                    (_duplicate(job.t, prior[-1], n['target'], text) or
                     (prior[-1].get('update_kind') == name and prior[-1]['message'] == text))):
                continue
            notice = name == 'broadcast_down' and relations.allowed(job.graph, n['target'], dest, 'notice')
            child = tasks.node(n['target'], dest, text, 'notice' if notice else 'normal', n['id'],
                               'notice' if notice else 'delegate')
            child.update(batch=n['id'], update_kind=name)
            children.append(child)
    if not live and not children:
        return False
    # 先整批校验，广播重复项不耗往返额度，某个目标已熔断也不会只送半批。
    counts = dict(job.t.get('pair_turns', {}))
    for child in live:
        key = '->'.join(sorted((n['target'], child['target'])))
        counts[key] = counts.get(key, 0) + 1
        if counts[key] > MAX_PAIR_TURNS:
            reason = f"通信循环熔断：{key} 往返超过 {MAX_PAIR_TURNS} 次"
            notify(job, n, reason, '通信熔断，请裁决')
            raise CircuitOpen(reason)
    admit(job, n, children)
    for child in live:
        key = '->'.join(sorted((n['target'], child['target'])))
        job.t['pair_turns'][key] = counts[key]
        _enqueue(job.t, child, text, n['target'], name)
    if children:
        job.t['nodes'].extend(children)
        n.update(state='等待并行子任务', waiting_since=time.time(), waiting=n.pop('pending'), waiting_batch=[c['id'] for c in children])
    job.save(timeline=[job.event(n['target'], name, ('追加要求' if name == 'follow_up' else '向下广播') + '：' + text, n['id'])])
    return bool(children)


def progress(job, node, args):
    """直属上级在子任务让出模型调度槽后做一次有限纠偏，不共享其会话或写工具。"""
    text = str(args.get('message') or '').strip().replace('\r\n', '\n')
    require(0 < len(text) <= 24000, '请填写阶段进度')
    with job.tree_lock:
        parent = job._node(node['parent'])
        require(parent['target'] == node['source'] != 'main' and not parent.get('coordinator'), '没有直属上级')
        # 主管已收到、但下属工具回执尚未提交时可能中断。续办复用该次投递，不重发或唤醒主管。
        reports = parent.setdefault('progress_reports', [])
        last = next((r for r in reversed(reports) if r.get('node_id') == node['id']), None)
        if last and last['message'] == text:
            return
        report = dict(id=secrets.token_hex(12), node_id=node['id'], message=text,
                      source=node['target'], communication=lifecycle())
        reports.append(report)
        line = '阶段进度 · ' + job._room_name(node['target']) + '：' + text
        parent['steps'].append(line)
        job.log(line, node=parent, op=line)
        job.save(timeline=[job.event(parent['target'], 'progress_report', line, node['id'])])
        tools = {k: v for k, v in {'follow_up': 'target,message', 'broadcast_down': 'message'}.items()
                 if k in parent.get('tool_names', ())}
        if (not tools or node['target'] not in downstream(job, parent).values()
                or parent.get('provider') in ('agy', 'demo', 'portal')
                or job.rooms[parent['target']].get('mode') == 'native'):
            return
        guard = job.progress_locks.setdefault(parent['id'], threading.Lock())
    with guard:
        route = job.route(parent)
        ctx = dict(cancel=job.cancel, log=job.log, delta=lambda *_: None, policy='auto', notes='', bridge=False,
                   tools=tools,
                   info={'room': job._room_name(parent['target']), 'sender': job._room_name(node['target'])})
        if parent['profile'].startswith('oit:'):
            ctx['profile'] = job.desk.catalog.resolve(parent['profile'])
        prompt = '等待下属期间，仅向运行中的直属下属纠偏，或返回 silent。\n任务：' + parent['message'] + '\n' + line
        with job.tree_lock:
            # 等待同一主管的并行纠偏时，预算和指示可能已变。为下属交付和主管汇总留出调用。
            limit = job.t.get('limit', 0)
            if ((limit and job.t['calls'] + 2 >= limit)
                    or pending(job.t, parent['id']) or pending(job.t, node['id'])):
                return
            mark_read(report)
            job.save()
        raw, _, _ = job.call(parent, dict(route, history=[], agent=False), prompt, ctx, 0, allow_cooldown=False)
        result = protocol.parse(raw, 'auto', prompt)
        with job.tree_lock:
            if (result.get('tool') in ctx['tools'] and not pending(job.t, parent['id'])
                    and not pending(job.t, node['id'])):
                send_update(job, parent, result['tool'], result['args'], active_only=True)
            mark_executed(report)
            job.save()
