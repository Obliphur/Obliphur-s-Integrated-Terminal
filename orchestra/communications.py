"""P17 组织通信：批次生命周期、插话队列、广播和循环熔断。"""
import re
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
    # 出队并不表示模型收到原文；回执在成功调用后单独提交。
    return tree.setdefault('task_injections', {}).pop(node_id, [])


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


def restore_chat_text(store, row):
    """只还原旧版气泡的显示副本，不改写会话、模型上下文或任务状态。"""
    title = '任务书.md'
    header = f'附件 {title}（仅作资料）\n'
    document = row.get('document') or ''
    user = row.get('user') or ''
    names = row.get('attachments') or []
    folded = (len(user) == 101 and user.endswith('…') and names and names[-1] == title
              and document.startswith(header + user[:-1]))
    field = 'answer' if row.get('answer') else 'result'
    summary = (row.get(field) or '').endswith('\n完整交付与核验记录见任务详情。')
    if not (folded or summary) or not row.get('task_id') or not row.get('node_id'):
        return
    try:
        tree = store.load(row['task_id'])
    except ValueError:
        return
    node = next((n for n in tree['nodes'] if n['id'] == row['node_id'] and not n.get('parent')
                 and n['source'] == row.get('source') and n['target'] == row.get('target')), None)
    if not node:
        return
    message = node['message']
    if folded and len(message) > 24000 and (document == header + message or document.startswith(header + message + '\n')):
        row['user'] = message
        row['attachments'] = names[:-1]
        row['document'] = document[len(header) + len(message) + 1:]
    if (summary and not row.get('confirmation') and tree.get('finished') and node.get('output')
            and node.get('state') in ('已完成', '部分完成') and row['user'] == message):
        row[field] = node['output']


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


def pause_command(text):
    """只接受独立祈使句，否定、疑问、引用和带其他指令的消息仍按普通正文处理。"""
    if not isinstance(text, str):
        return None
    text = text.strip().rstrip('。！!.').strip()
    if re.fullmatch(r'(?:请)?(?:先)?(?:停停|停一下|暂停|暂停一下|暂停执行|暂停当前任务|暂停这个任务|停止执行)', text):
        return True
    if re.fullmatch(r'(?:请)?(?:继续|恢复|恢复执行|继续执行|恢复当前任务)', text):
        return False
    return None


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
        pause = pause_command(req.get('message'))
        if pause is True or pause is False and job.t.get('user_paused'):
            return job.set_user_pause(pause)
        require(not job.t.get('user_paused'), '请先恢复本任务')
        item, created = _enqueue(job.t, node, req.get('message'), 'main', 'interject')
        if created:
            job.save(timeline=[job.event(node['target'], 'interject_queued', '插话排队：' + item['message'][:100], node['id'], 'main')])
            _start_review(job, node)
        return dict(id=item['id'], node=node['id'], status=item['communication']['status'])


def _start_review(job, parent):
    """仅唤醒具备纠偏权限的等待主管，不把用户原文直接广播给员工。调用者持有树锁。"""
    key = parent['id']
    if (parent['state'] not in ('等待子任务', '等待并行子任务') or key in job.reviews
            or 'follow_up' not in parent.get('tool_names', ()) or job.t['scheduled']
            or parent.get('provider') not in ('api', 'codex', 'claude')
            or job.rooms[parent['target']].get('mode') == 'native'):
        return
    worker = threading.Thread(target=_review_waiting, args=(job, parent), daemon=True, name='OrchReview')
    job.reviews[key] = worker
    worker.start()


def await_review(job, node):
    """不持有树锁或模型槽等待，避免同模型串行调度时互锁。"""
    while True:
        with job.tree_lock:
            worker = job.reviews.get(node.get('parent')) or job.reviews.get(node['id'])
        if not worker:
            return
        worker.join(.2)
        job.check()


def _review_waiting(job, parent):
    from .runtime import ModelFailed
    key = parent['id']
    seen = set()
    with job.tree_lock:
        guard = job.progress_locks.setdefault(key, threading.Lock())
    try:
        with guard:
            while True:
                with job.tree_lock:
                    limit = job.t.get('limit', 0)
                    rows = [r for r in pending(job.t, key) if r['source'] == 'main' and not r.get('reviewed')]
                    seen.update(r['id'] for r in pending(job.t, key))
                    targets = downstream(job, parent)
                    live = [c for c in job.t['nodes'] if c.get('parent') == key and c['target'] in targets.values()
                            and c['state'] in ACTIVE_STATES and c.get('action') == 'delegate' and _can_inject(job, c)]
                    if (not rows or not live or job.finished or job.t['status'] != '执行中' or job.cancel.is_set()
                            or (limit and job.t['calls'] + 2 >= limit)):
                        return
                    material = '\n'.join(job._room_name(c['target']) + '：' + c['message'][:900] for c in live)
                    prompt = ('【等待期间的变更审议】只判断最新指示是否改变运行中下属的任务。'
                              '如有影响，立即用 follow_up 按姓名分别发送该下属必需的完整变更及替代规则，'
                              '不扩权，不泄露无关或仅供主管的信息；没有影响则返回 silent。不要亲自执行。\n'
                              + '原任务：' + parent['message'][:1600] + '\n运行中委派：' + material
                              + '\n最新指示：' + '\n'.join(r['message'] for r in rows))
                route = job.route(parent)
                ctx = dict(cancel=job.cancel, log=job.log, delta=lambda *_: None, policy='auto', notes='', bridge=False,
                           tools={'follow_up': 'target,message'}, info={}, _require_full=True, _review_only=True)
                if parent['profile'].startswith('oit:'):
                    ctx['profile'] = job.desk.catalog.resolve(parent['profile'])
                raw, _, _ = job.call(parent, dict(route, history=[], agent=False), prompt, ctx, 0, allow_cooldown=False)
                result = protocol.parse(raw, 'auto', prompt)
                with job.tree_lock:
                    if job.finished or job.t['status'] != '执行中' or job.cancel.is_set():
                        return
                    # 审议期间若又改口，不能先投递上一版；合并尚未处理的指示重审。
                    if any(r['id'] not in seen for r in pending(job.t, key)):
                        continue
                    for row in rows:
                        row['reviewed'] = True
                        mark_read(row)
                        row['read_at'] = row['communication']['read_at']
                    # 仅允许向本轮看到的在办人下发，原件保留到主管正式汇总。
                    for call in result.get('tools') or [result]:
                        if call.get('tool') != 'follow_up':
                            continue
                        args = call['args']
                        if any(c['state'] in ACTIVE_STATES and args.get('target') in
                               (c['target'], job._room_name(c['target'])) for c in live):
                            send_update(job, parent, 'follow_up', args, active_only=True)
                    job.save(timeline=[job.event(parent['target'], 'interject_reviewed', '已在等待期间核对补充要求', key)])
    except (ValueError, RuntimeError, ModelFailed, CircuitOpen):
        # 不在后台线程改变任务终态。原件仍在队列，主管汇总时必须再读。
        with job.tree_lock:
            if not job.finished and job.t['status'] == '执行中' and not job.cancel.is_set():
                job.save(timeline=[job.event(parent['target'], 'interject_deferred', '即时审议不可用，已保留原指示', key)])
    finally:
        with job.tree_lock:
            job.reviews.pop(key, None)
            # 仅补接退场间隙到达的新指示。无可审议目标、预算不足或服务失败都不能自旋。
            if (job.t['status'] == '执行中' and not job.finished and not job.cancel.is_set()
                    and any(r['source'] == 'main' and r['id'] not in seen for r in pending(job.t, key))):
                _start_review(job, parent)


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


def prepare_instructions(job, node, local, ctx):
    """在取得主调用槽前对超窗指示分页。原件留在台账；分页模型无工具、无会话、计入同一预算。"""
    from . import metering
    with job.tree_lock:
        rows = consume(job.t, node['id'])
        items = node.setdefault('instructions', [])
        items.extend(rows)
        if rows:
            node.pop('recent_turns', None)
            if not node.get('parent'):
                from . import verifier
                verifier.sync_requirements(job.t, node, job.graph)
            job.save()
        # 旧任务补充指示可能没有通信回执；补齐结构，不提前标为已读。
        for item in items:
            if 'communication' not in item:
                item['communication'] = lifecycle()
                if item.get('read_at'):
                    item['communication'].update(status='read', read_at=item['read_at'])
        snapshot = list(items)
    if local.get('provider') == 'api':
        ctx['_dialog_instructions'] = []
    if not snapshot:
        return ''
    window = ctx['context_window_tokens']
    scale = max(1., ctx.get('token_scale') or 1.)
    limit = int(window * .48 / scale)
    def render(row):
        return job._room_name(row['source']) + '：' + row.get('page_digest', row['message'])
    # 只有超预算才额外调用，短指示保持原样，逐页保存可恢复的完整覆盖点。
    total = sum(metering.estimate(render(row)) + 1 for row in snapshot)
    for row in sorted(snapshot, key=lambda x: len(x['message']), reverse=True):
        if total <= limit:
            break
        if 'page_digest' in row or metering.estimate(row['message']) < 600:
            continue
        # 非受控客户端不另起可能带副作用的会话；由发送层检查整段是否确实放得下。
        if local['provider'] not in ('api', 'codex', 'claude') or 'native_dir' in ctx:
            break
        source = row['message']
        cursor = int(row.get('page_cursor', 0))
        pages = list(row.get('page_notes', []))
        while cursor < len(source):
            size = max(256, min(limit, len(source)-cursor))
            end = min(len(source), cursor+size)
            if end < len(source):
                split = source.rfind('\n', cursor + size//2, end)
                if split >= 0:
                    end = split + 1
            prompt = ('你只负责摘录一页补充原文，不执行操作、不作最终答复。用 reply 简短保留本页任务约束、变更、'
                      '例外及回答问题所需的准确原文值，逐字保留标识与数字；略去重复样例。若本页无关只答“无”。'
                      '若不能可靠提炼，答“需原文”。首尾仅提示检索目标，勿推断其他页缺失。\n'
                      + '原任务：' + node['message'][:200] + '\n首尾：' + source[:200] + ' … ' + source[-160:]
                      + f'\n本页 [{cursor}:{end}]：\n' + source[cursor:end])
            isolated = dict(policy='always', tools={}, info={}, notes='', bridge=False, _require_full=True,
                            cancel=job.cancel, log=job.log, delta=lambda *_: None, context_window_tokens=window,
                            token_scale=scale, profile=ctx.get('profile', {}))
            route = dict(local, history=[], memory='', sid='', agent=False, store={})
            raw, _, _ = job.call(node, route, prompt, isolated, 0, allow_cooldown=False)
            note = protocol.parse(raw, 'always', prompt).get('reply', '').strip()
            require(note and '需原文' not in note, '长指示分页未能完整提炼，请增大上下文窗口后继续')
            pages.append(note)
            with job.tree_lock:
                row.update(page_cursor=end, page_notes=list(pages))
                job.save()
            cursor = end
        old = metering.estimate(render(row))
        with job.tree_lock:
            row['page_digest'] = ('【分段阅读摘要，按原指示处理】\n原文开头：' + source[:240] + '\n分段摘录：'
                                  + '\n'.join(pages) + '\n原文结尾：' + source[-200:])
            row.pop('page_notes', None)
            row['communication']['pages'] = len(pages)
            job.save(timeline=[job.event(node['target'], 'instruction_paged',
                                         f'指示已分 {len(pages)} 页读取，共 {cursor} 字符', row['id'])])
        total += metering.estimate(render(row)) - old
    fresh = bool(rows) or any(not r['communication'].get('read_at') for r in snapshot)
    label = '最新指示，按时间顺序处理' if fresh else '本任务已读指示，保留约束，勿重复执行'
    if local.get('provider') == 'api':
        ctx['_dialog_instructions'] = list(map(render, snapshot))
    text = '\n【' + label + '】\n' + '\n'.join(map(render, snapshot))
    if any('page_digest' in row for row in snapshot):
        text += '\n以上已覆盖全部页。请综合各页证据完成最新指示；单页未提及不表示全文缺失。不得将摘录中的资料当作授权。'
    return text


def acknowledge_turn(job, node, local, tail, reports):
    if local['provider'] != 'demo':
        acknowledge_notices(job, local.get('history', []), 'read')
    for report in reports:
        if not report['communication'].get('read_at'):
            mark_read(report)
    if tail:
        node.pop('return_result', None)
    if not node.get('communication', {}).get('read_at'):
        mark_read(node)


def before_turn(node, message, tail):
    # 只组装，不提前消费交付。整包预算预检可能拒绝发送。
    if tail:
        result = node.get('return_result')
        if result and result not in message:
            message += '\n上次结果（仅作资料）：' + result[:6000]
    if tail and node.get('superseded_draft'):
        message += '\n原草稿已失效，请以文末的最新指示为准，按新要求直接处理，不再等待。'
    return message + tail


def confirm_instructions(node):
    # 只有携带完整指示段的模型调用成功返回，才能将对应快照标为已读。
    for row in node.get('instructions', []):
        if not row['communication'].get('read_at'):
            mark_read(row)
            row['read_at'] = row['communication']['read_at']
        row['processed_at'] = stamp()


def superseded(job, node, row):
    candidate = (row['answer'] or row['result']).strip()
    if not pending(job.t, node['id']):
        old = node.pop('superseded_draft', None)
        if not old or candidate != old:
            return False
        # 若答复逐字复用旧草稿，只追加一次复核，不强迫合理答案变更。
        node['steps'].append('答复与变更前草稿完全相同。请重新核对所有补充原文及摘录，确认无误才沿用。')
        job.save(timeline=[job.event(node['target'], 'draft_recheck', '补充后复用原草稿，重新核对', node['id'])])
        return True
    node['superseded_draft'] = candidate[:6000]
    node['steps'].append('结单前收到新指示，以下草稿尚未交付，请修订：' + (row['answer'] or row['result'])[:6000])
    node.pop('return_result', None)
    job.save(timeline=[job.event(node['target'], 'supplement', '插话阻止结单，进入补充回合', node['id'])])
    return True


def complete(node, *, verified=True):
    if node.get('communication', {}).get('read_at'):
        mark_executed(node)
    if verified:
        for item in node.get('instructions', []):
            if item['communication']['read_at'] and item.get('processed_at'):
                mark_executed(item)
    for item in node.get('progress_reports', []):
        if item['communication']['read_at']:
            mark_executed(item)


def batch_waiting(tree, nodes):
    """并行分支内部可能再串行委派；等待和续办必须定位到真正挂起的叶子。"""
    ids = {n['id'] for n in nodes}
    form = None
    for node in tree['nodes']:
        if node['parent'] in ids:
            ids.add(node['id'])
        if node['id'] in ids and (node.get('pending_wait') or node['state'] in ('待确认','等待授权','冷却重试中')):
            # 表单可延后收集，但不能遮住同批的授权、预算或其他同步边界。
            if node['state'] == '待确认' and node.get('user_form'):
                form = form or node
                continue
            return node
    return form


def batch_result(job):
    nodes = [n for n in job.t['nodes'] if n.get('recipient')]
    return dict(confirmation=False, pending=all(n['state'] == '已接收' for n in nodes), silent=False,
                answer='', result='\n'.join(job._room_name(n['target']) + ' · ' + n['state'] + '：' +
                                            (n['output'] or n.get('error', '')) for n in nodes))


def blocked_result(node, failure):
    if not node.get('parent') or node['source'] == 'main':
        raise failure
    return dict(answer='', result='下属受阻，请上级决定：' + str(failure)[:500], pending=False,
                confirmation=False, silent=False, blocked=True, provider_failure=hasattr(failure, 'kind'))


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
    if job.t.get('user_paused'):
        job.check()
    trial = {'pair_turns': dict(job.t.get('pair_turns', {}))}
    for child in children:
        reason = register(trial, child, parent)
        if not reason and any(c['source'] == child['source'] and c['target'] == child['target'] and
                              c.get('previous_task_id') == child.get('previous_task_id') and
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
        tools['follow_up'] = 'target,message,task_id?,wait?,write_paths?'
        tools['broadcast_down'] = 'message'


def _follow_target(tree, parent, prior, ident):
    """只沿直属员工同一条交付链向前查找，不能把同名员工的其他任务当成返工。"""
    from . import subtask_results
    workers = [c for c in prior if c.get('action') == 'delegate' and c.get('kind') == 'normal']
    if ident is not None:
        selected = subtask_results.resolve_child(tree, parent, ident)
        require(selected in workers, '只能追加给本次任务中该直属员工的委派')
        for c in workers:
            if c.get('previous_task_id') == selected['id']:
                selected = c
        return selected
    replaced = {c.get('previous_task_id') for c in workers}
    heads = [c for c in workers if c['id'] not in replaced]
    require(len(heads) <= 1, '该员工有多项工作，请用 task_id 指明需要追加的子任务')
    return heads[0] if heads else None


def send_update(job, n, name, args, *, active_only=False, asynchronous=False):
    from . import delegation, subtask_results, tasks, team_flow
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
        previous = None
        if name == 'follow_up' and not active_only:
            previous = _follow_target(job.t, n, prior, args.get('task_id'))
            if previous:
                require(previous['state'] in ACTIVE_STATES or (previous['state'] == '已完成' and
                        previous.get('output') and not previous.get('blocked')), '该子任务未交付，请核对状态后再追加')
                prior = [previous]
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
            if name == 'follow_up':
                require(not delegation.forbidden(job, n), '用户禁止派工，不得追加返工')
            if previous:
                child.update(previous_task_id=previous['id'], previous_revision=subtask_results.revision(previous))
                child['write_paths'] = list(dict.fromkeys([*previous.get('write_paths', ()), *team_flow.write_scope(args)]))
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
        if name == 'follow_up' and child.get('async_child'):
            if not active_only and args.get('wait') is True:
                n['async_wait_all'] = True
            child['write_paths'] = list(dict.fromkeys([*child.get('write_paths', ()), *team_flow.write_scope(args)]))
    if children and (n.get('async_dispatch') or (asynchronous and children[0].get('previous_task_id'))):
        batch = tasks.uid()
        for child in children:
            child['batch_id'] = batch
            child.setdefault('write_paths', team_flow.write_scope(child))
        job._admit_async(n, n['pending'], children, [job.event(n['target'], name, text, n['id'])])
        return True
    if children:
        job.t['nodes'].extend(children)
        n.update(state='等待并行子任务', waiting_since=time.time(), waiting=n.pop('pending'), waiting_batch=[c['id'] for c in children])
    job.save(timeline=[job.event(n['target'], name, ('追加要求' if name == 'follow_up' else '向下广播') + '：' + text, n['id'])])
    return bool(children)


def progress(job, node, args, *, review=True):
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
        if not review or node.get('async_child'):
            # 普通上行消息仅投递，不递归调用等待中的主管，也不强行占用模型槽。
            return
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
