"""每张画布一个本地任务库。任务树与待办原子提交；Run 与模型调用独立记账。"""
import hashlib
import json
from . import areas
from . import communications, forms, relations
import secrets
import sqlite3
import time
from contextlib import contextmanager
from .board import AUTO_DEFAULTS, require
from . import metering


RETURNED = frozenset(('已完成', '已接收', '已接管', '受阻', '部分完成'))
SETTLED = RETURNED | {'已取消', '已改派'}


def turn_breakdown(db, ident, nodes):
    """一次读取调用账本，按实际调用者、节点和当时的计划阶段归集。"""
    owners = {n['id']: n['target'] for n in nodes}
    groups, audits = {}, []
    for node, room, profile, ms, inp, out, estimated, data in db.execute(
            '''SELECT t.node,t.room_id,t.profile_id,t.duration_ms,t.in_tokens,t.out_tokens,t.estimated,t.audit
               FROM turns t JOIN runs r ON r.id=t.run WHERE r.task=? ORDER BY t.rowid''', (ident,)):
        audit = json.loads(data) if data else {}
        if audit:
            audits.append(dict(audit, room=room, profile=profile, ms=ms))
        room = room or owners.get(node, '')
        stage = audit.get('plan_stage') or ''
        key = node, room, stage
        if key not in groups:
            groups[key] = dict(node=node, room=room, stage=stage, calls=0, tokens=0, estimated=0,
                               hits=0, covered=0, measured=0, failed=0)
        row = groups[key]
        row['calls'] += 1
        row['tokens'] += inp + out
        row['estimated'] += int(bool(estimated))
        row['failed'] += int(bool(audit.get('failed')))
        row['measured'] += audit.get('measured', 0 if estimated else inp)
        if audit.get('covered') and audit.get('hits') is not None:
            row['hits'] += audit['hits']
            row['covered'] += audit['covered']
    return audits, list(groups.values())


def detail_nodes(tree, fields):
    """按交付版本关联续办和人工验收，不用员工身份推断前后关系。"""
    from . import subtask_results
    pool = {n['id']: n for n in tree['nodes']}
    result = []
    for n in tree['nodes']:
        row = {k: n[k] for k in fields if k in n}
        result.append(row)
        parent = pool.get(n.get('parent'))
        if not parent:
            continue
        old = pool.get(n.get('previous_task_id'))
        if (not old or old.get('parent') != parent['id'] or old.get('target') != n['target']
                or n.get('history_detached') or n.get('previous_revision') != subtask_results.revision(old)):
            row.pop('previous_task_id', None)
        row['returned'] = n['state'] in RETURNED
        if row['returned'] and n.get('output'):
            read = subtask_results.read_state(parent, n)
            row.update(output_revision=read['revision'], supervisor_read=read['already_read'])
            review = n.get('user_review') or {}
            if review.get('revision') == read['revision']:
                row['review_status'] = review['status']
    return result


def review_delivery(tree, req):
    """人工验收只记录结论，不能替代调度、审批或工具证据。"""
    from . import subtask_results
    n = next((c for c in tree['nodes'] if c['id'] == req.get('node') and c.get('parent')), None)
    require(n and n.get('output') and n['state'] in RETURNED and tree['rev'] == req.get('rev')
            and subtask_results.revision(n) == req.get('revision'), '交付已更新，请刷新后核对')
    status = req.get('status')
    require(status in ('已验收', '需返工', '接受限制', '待验收'), '无效的验收结论')
    require(status != '已验收' or n['state'] == '已完成', '未完整交付，只能记录接受限制或需返工')
    n['user_review'] = dict(status=status, revision=req['revision'])
    return [(n['target'], 'main', 'delivery_review', '用户验收 · ' + status, n['id'])]


class DuplicateTrigger(Exception):
    def __init__(self, task_id):
        super().__init__('定时触发已派发')
        self.task_id = task_id


# 崩溃恢复同时受全局次数和连续无进展次数限制；安全只读进展只重置后者。
MAX_RESTARTS = 8
MAX_NO_PROGRESS_RESTARTS = 2
MAX_MESSAGE = 48000


def uid():
    return secrets.token_hex(12)


def ensure_p16_schema(db):
    """P16 文件历史表的独立 DDL，供新旧 workflow.sqlite3 安全升级。"""
    db.executescript('''
    CREATE TABLE IF NOT EXISTS file_revisions(
        id TEXT PRIMARY KEY, task_id TEXT NOT NULL, node_id TEXT NOT NULL, room_id TEXT NOT NULL,
        area_folder TEXT NOT NULL, rel_path TEXT NOT NULL, before_sha TEXT NOT NULL, after_sha TEXT NOT NULL,
        before_content TEXT NOT NULL, after_content TEXT NOT NULL, diff_text TEXT NOT NULL, stamp REAL NOT NULL
    );
    CREATE INDEX IF NOT EXISTS file_revision_task ON file_revisions(task_id, stamp DESC);
    CREATE INDEX IF NOT EXISTS file_revision_path ON file_revisions(area_folder, rel_path, stamp DESC);
    CREATE TABLE IF NOT EXISTS task_handoffs(
        id TEXT PRIMARY KEY, task_id TEXT NOT NULL, source_room TEXT NOT NULL, target_room TEXT NOT NULL,
        rel_path TEXT NOT NULL, artifact_id TEXT NOT NULL DEFAULT '', bundle TEXT NOT NULL, stamp REAL NOT NULL
    );
    CREATE INDEX IF NOT EXISTS task_handoff_task ON task_handoffs(task_id, stamp DESC);
    ''')


def _file_content(data):
    # SQLite 原样保存 PNG 为 BLOB；原文本记录仍为 TEXT，不用字符串前缀猜测类型。
    from .files_flow import PNG
    return data if data and data.startswith(PNG) else (data or b'').decode('utf-8')


def node(source, target, message, kind='normal', parent='', action='send', *, alias='', depends_on=None):
    item = dict(id=uid(), parent=parent, source=source, target=target, message=message,
                kind=kind, action=action, state='待处理', steps=[], output='', calls=0,
                communication=communications.lifecycle())
    if alias:
        item['alias'] = str(alias)[:40]
    if depends_on:
        item['depends_on'] = list(depends_on)
    return item


def scope(graph, *, legacy=False):
    # 纯布局、颜色、折叠变化无需放弃任务；实际挂载范围和执行策略必须保持不变。
    rooms=[]
    for room in graph['rooms']:
        record={k:v for k,v in room.items() if k not in ('x','y','color','group')}
        if not legacy:
            for key in (*AUTO_DEFAULTS, 'paused'):
                record.pop(key, None)
        for k,default in [('tool_plan','auto'),('tool_protocol','auto'),('tool_allow',[]),('mcp_tools',[])]:
            if record.get(k)==default:
                record.pop(k)
        access = areas.effective(graph, room)
        record['mounts'] = access['mounts']
        if room.get('delegate'):
            # 移动画布或编辑白名单改变实际增员范围时，挂起的旧请求必须重验。
            limit = areas.model_limit(graph, room)
            if limit is not None:
                record['model_whitelist'] = sorted(limit)
        # 旧工作区缺省 L1，不改变其任务指纹；显式授权与继承变化都须重新核对。
        if not room.get('level') and access['level'] and (access['level'] > 1 or not access['mounts']):
            record['inherited_level'] = access['level']
        rooms.append(record)
    data=[rooms,graph['profiles'],graph['edges'],graph.get('relations',[]),graph.get('rounds',8),graph.get('seconds',600)]
    return hashlib.sha256(json.dumps(data,sort_keys=True).encode()).hexdigest()


def close_transient(tree):
    """正常交付、运行中取消、等待时取消共用终态清理；不抹除待核实操作的凭证。"""
    tree.pop('host_grants', None)
    for node in tree['nodes']:
        node.pop('budget_reply', None)
        node.pop('reply_stamp', None)
        node.pop('user_form', None)
        node.pop('declined_forms', None)
    for room in tree.pop('temporary_org', {}).get('rooms', ()):
        tree.setdefault('archived_rooms', []).append(dict(
            id=room['id'], name=room['name'], parent_id=room.get('parent_id'),
            profile=room['profile'], temporary=True, lifecycle='expired'))
    if tree.get('status') == '已取消':
        tree.update(approval=None, question='')
        for node in tree['nodes']:
            node.pop('pending_wait', None)
            node.pop('awaiting_review', None)
            node.pop('consult', None)
            if node['state'] not in ('已完成', '已接收', '已改派', '已接管'):
                node['state'] = '已取消'
                node.pop('live_op', None)
                if node['id'] != tree.get('effect_node'):
                    if node.get('tool_queue'):
                        from . import tool_dispatch
                        tool_dispatch.abandon(node, '任务已取消，批次剩余项不再执行。')
                    node.pop('pending', None)
                    node.pop('pending_stamp', None)


def paid_checkpoint(tree):
    """只恢复本节点已落账、尚未解析的普通回复，旧版预算挂起不视为重启许可。"""
    node = current(tree)
    return bool(node.get('reply_stamp') and node.get('budget_reply') and not node.get('tool_queue')
                and not node.get('pending') and not node.get('waiting_batch')
                and not any(n.get('batch') and not n.get('finished_at') for n in tree['nodes']))


def can_pause(tree):
    """仅限主执行链的已落账边界，不扩大恢复许可到未确认的副作用和活动并行分支。"""
    from . import tool_dispatch
    node = current(tree)
    if (tree['status'] != '执行中' or node.get('waiting_batch') or node.get('parent')
            or any(n.get('batch') and not n.get('finished_at') for n in tree['nodes'])):
        return False
    if node.get('tool_queue'):
        if not tool_dispatch.read_checkpoint(tree):
            return False
    elif not (tree.get('safe_checkpoint') or paid_checkpoint(tree) or not tree['calls']
              or node.get('settled_call') == node['calls']):
        return False
    return restartable(dict(tree, safe_checkpoint=True))


def restartable(tree):
    # 仅认明确、已落盘的安全边界；不从「没有错误」推断外部操作未执行。
    if tree.get('user_paused'):
        return False
    paid = paid_checkpoint(tree)
    if (tree.get('effect') or tree.get('approval') or tree.get('question') or tree['finished']
            or tree['seconds'] <= 0 or (not paid and tree['limit'] and tree['calls'] >= tree['limit'])
            or tree.get('restarts', 0) >= MAX_RESTARTS
            or tree.get('no_progress_restarts', tree.get('restarts', 0)) >= MAX_NO_PROGRESS_RESTARTS):
        return False
    if any(n.get('turn_inflight') or n.get('pending_wait') or n.get('pending')
           or (n.get('batch') and not n.get('finished_at'))
           or (n.get('budget_reply') and not (paid and tree['current'] == n['id']))
           or n.get('consult') or n.get('provider') == 'portal' for n in tree['nodes']):
        return False
    return ((tree['status'] == '排队中' and not tree['runs'] and not tree['calls'])
            or (tree['status'] in ('执行中', '排队中') and paid)
            or (tree['status'] == '执行中' and tree.get('safe_checkpoint') is True))


def _safe_read_progress(tree):
    """返回已持久化安全读批次的成功项指纹；未知或有副作用批次一律不计进展。"""
    from . import tool_dispatch
    if any(n.get('batch') for n in tree.get('nodes', ())):
        return ''
    queue_node = next((n for n in tree.get('nodes', ()) if n.get('id') == tree.get('current')), None)
    queue = queue_node.get('tool_queue') if queue_node else None
    if not queue or queue.get('continuation') or not tool_dispatch.read_checkpoint(tree):
        return ''
    completed = []
    for index, item in enumerate(queue.get('items', ())):
        if item.get('state') != 'success':
            continue
        call = item.get('call') or {}
        completed.append((index, call.get('tool', ''), call.get('args') or {}))
    if not completed:
        return ''
    payload = [queue_node.get('id', ''), completed]
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True,
                                     separators=(',', ':')).encode()).hexdigest()


def create_batch(req, graph, version):
    """主管仅做汇总，复用单发预算与并行续办机制，不额外调用首位收件人。"""
    targets = req['batch_targets']
    require(isinstance(targets, list) and all(isinstance(t, str) for t in targets)
            and 2 <= len(targets) <= len(graph['rooms']) and len(set(targets)) == len(targets), '请选择不同的批次员工')
    required = req.get('required_rooms', [])
    if isinstance(required, bool):
        required = targets if required else []
    require(isinstance(required, list) and all(t in targets for t in required), '必选员工必须是批次收件人')
    tree = create(dict(req, target='main'), graph, version)
    root = current(tree)
    root.pop('communication')
    batch_id = uid()
    root.update(coordinator=True, state='等待并行子任务', waiting={'tool': 'batch_send', 'args': {'targets': targets}})
    tree.update(batch_targets=targets, required_rooms=list(dict.fromkeys(required)))
    tree['requirements']['required_rooms'] = tree['required_rooms']
    for target in targets:
        child = node('main', target, root['message'], root['kind'], root['id'], root['action'])
        child.update(batch=root['id'], batch_id=batch_id, recipient=True, lightweight=req.get('lightweight') is True)
        tree['nodes'].append(child)
    root['waiting_batch'] = [child['id'] for child in tree['nodes'][1:]]
    return tree


def _requirements(graph, first, criterion):
    from . import verifier
    tgt = first['target']
    linked = {other for edge in graph.get('edges', []) if tgt in edge for other in edge if other not in ('main', tgt)}
    names = [r['name'] for r in graph['rooms'] if r['id'] in linked]
    return verifier.extract_requirements(first['message'], criterion, names)


def validate_reference_targets(graph, source, targets):
    """主节点按次授权直属委派共享图片；开工和实际转交时均用当前画布复核。"""
    rooms = {r['id']: r for r in graph['rooms']}
    require(isinstance(targets, list) and 0 < len(targets) <= len(rooms)
            and all(isinstance(t, str) for t in targets) and len(set(targets)) == len(targets),
            '请选择不同的参考图接收人')
    require(isinstance(source, str) and source != 'main' and relations.allowed(graph, 'main', source, 'send'),
            '参考图须由直连主管转交')
    require(all(relations.allowed(graph, source, rid, 'delegate') for rid in targets), '未授权向该员工委派参考图')
    local = {p['id']: p for p in graph.get('profiles', ())}
    for rid in [source, *targets]:
        sender = 'main' if rid == source else source
        room = rooms[rid]
        ref = room.get('profile', '')
        require(not room.get('paused') and not room.get('portal') and room.get('mode', 'controlled') == 'controlled'
                and room.get('overrides', {}).get(sender, room.get('policy')) != 'receive', '该员工不能接收委派参考图')
        require(ref.startswith('oit:') or local.get(ref, {}).get('provider') == 'codex', '参考图需要视觉 API 或 Codex')


def node_files(tree, node, graph):
    """聊天与生图共用同一份当前节点授权，不把上级的附件随任务树扩散。"""
    root = tree['nodes'][0]
    if not node.get('parent') or node.get('recipient'):
        return tree['files']
    source, target = node['source'], node['target']
    if node['parent'] == root['id'] and source == root['target'] and node['action'] == 'delegate':
        if root.get('attachment_target') == target:
            require(relations.allowed(graph, source, target, 'delegate'), '附件转交授权已撤销')
            return tree['files']
        if target in root.get('reference_targets', ()):
            from .chat_images import MIMES
            validate_reference_targets(graph, source, [target])
            return [f for f in tree['files'] if f['type'] in MIMES]
    return []


def _check_reference_files(files):
    import base64
    from course.image_pipeline import get_image_dimensions, mime_for_format, sniff_image_format
    from .chat_images import MIMES
    require(isinstance(files, list) and 0 < len(files) <= 12, '请添加参考图')
    total = 0
    for file in files:
        require(isinstance(file, dict) and isinstance(file.get('name'), str) and isinstance(file.get('data'), str), '附件无效')
        if file.get('type') not in MIMES:
            continue
        require(len(file['data']) <= 14_666_668, '参考图过大')
        data = base64.b64decode(file['data'], validate=True)
        total += len(data)
        require(total <= 11_000_000 and mime_for_format(sniff_image_format(data)) == file['type']
                and all(get_image_dimensions(data)), '参考图无效或过大，请选择 PNG、JPEG 或 WebP')
    require(total, '请添加参考图')


def create(req, graph, version):
    from . import org_adjust
    first = node(req['source'], req['target'], req['message'].strip(), req.get('kind','normal'),
                 action='notice' if req.get('kind')=='notice' else 'send')
    rooms = {r['id']: r for r in graph.get('rooms', [])}
    first['lightweight'] = req.get('lightweight') is True
    tgt = req['target']
    relay = req.get('attachment_target')
    targets = req.get('reference_targets', [])
    if targets != []:
        require(req['source'] == 'main' and first['action'] == 'send' and 'batch_targets' not in req
                and not (relay or req.get('scheduled') or req.get('portal_hops')), '参考图只可随普通单发任务授权委派')
        validate_reference_targets(graph, tgt, targets)
        _check_reference_files(req.get('files'))
        first['reference_targets'] = list(targets)
    if relay:
        require(req['source'] == 'main' and req.get('files') and first['action'] == 'send'
                and relations.allowed(graph, tgt, relay, 'delegate'), '未授权的附件转交')
        for rid, sender in ((tgt,'main'), (relay,tgt)):
            r = rooms[rid]
            require(r.get('profile') and not r.get('paused') and not r.get('portal')
                    and r.get('mode','controlled') == 'controlled'
                    and r.get('overrides', {}).get(sender, r.get('policy')) != 'receive', '该员工不能转交任务附件')
        # 明确的用户转交指令走标准委派栈，不让模型猜测附件目标。
        first['attachment_target'] = relay
        first['pending'] = dict(tool='request_task',args=dict(target=rooms[relay]['name'],message=first['message']))
    criterion = req.get('criterion', '')[:2000]
    reqs = _requirements(graph, first, criterion)
    tree = dict(id=first['id'], rev=0, version=version, graph=graph['revision'], scope=scope(graph),
                org_version=graph.get('org_version', 0), org_snapshot=org_adjust.snapshot(graph),
                nodes=[first], current=first['id'], events=[], calls=0, runs=0,
                limit=0, seconds=graph.get('seconds',600),
                files=req.get('files',[]), had_attachments=bool(req.get('files')),
                reset=bool(req.get('reset')), task=req.get('task','')[:100],
                scheduled=bool(req.get('scheduled')), status='排队中', created=time.time(), question='',
                **metering.settings(req, graph), **metering.EMPTY,
                criterion=criterion, requirements=reqs, verify_attempts=0, completion_report=None,
                error='', finished=False, budget_warning='', task_injections={}, pair_turns={},
                portal_hops=int(req.get('portal_hops', 0) or 0))
    if req.get('trigger_id'):
        tree['trigger_id'] = str(req['trigger_id'])[:160]
    if req.get('timer_id'):
        tree['timer_id'] = str(req['timer_id'])[:120]
    return tree


def current(tree):
    return next(n for n in tree['nodes'] if n['id']==tree['current'])


def _room_state_priority(kind):
    return {
        'idle': 0, 'thinking': 1, 'tool': 2, 'dispatching': 3,
        'waiting_sub': 4, 'review': 5, 'waiting_user': 6, 'error': 7,
    }.get(kind, 0)


def node_clock(node, running=True):
    """只投影已结算时长及当前区间，避免轮询时快照不断变化。"""
    waits = dict(node.get('wait_seconds') or {})
    active = node.get('phase') if running and not node.get('finished_at') else ''
    return dict(started_at=node.get('started_at'), finished_at=node.get('finished_at'),
                calls=node.get('calls', 0), work_seconds=max(0, node.get('phase_seconds', 0) - sum(waits.values())),
                wait_seconds=waits, phase=active or '', phase_since=node.get('phase_since', 0) if active else 0)


def clock_seconds(signal, now):
    total = signal.get('work_seconds', 0) + sum((signal.get('wait_seconds') or {}).values())
    since = signal.get('phase_since')
    return max(0, int(total + (max(0, now - since) if since and signal.get('phase') else 0)))


def run_seconds(intervals):
    """运行区间按起点排序后合并，重叠区间只算一次。"""
    end = total = 0
    for left, right in sorted(intervals, key=lambda pair: pair[0]):
        if right is not None:
            total += max(0, right - max(left, end))
            end = max(end, right)
    return total


def reported_rooms(tree):
    """仅保留未结任务中已交付的下属节点，不占用忙碌状态，也不传递交付正文。"""
    reports = {}
    if tree.get('finished'):
        return reports
    for node in tree.get('nodes', ()):
        if not node.get('parent'):
            continue
        rid = node['target']
        if node.get('state') in RETURNED and node.get('finished_at'):
            reports[rid] = dict(node_id=node['id'], state=node['state'], finished_at=node['finished_at'], calls=node.get('calls', 0))
        else:
            reports.pop(rid, None)
    return reports


def compute_room_states(tree, rooms_by_id=None):
    """计算画布员工的 P15 实时工作状态机与定向流转连线（空闲时不产生噪点）。"""
    status = tree.get('status', '')
    if tree.get('finished') and status in ('已完成', '已接收', '已取消', '部分完成'):
        return {}, []
    nodes = tree.get('nodes') or []
    by_id = {n['id']: n for n in nodes}
    children_of = {}
    for n in nodes:
        if n.get('parent'):
            children_of.setdefault(n['parent'], []).append(n)
    rnames = {k: (v.get('name', k) if isinstance(v, dict) else str(v)) for k, v in (rooms_by_id or {}).items()}
    states = {}
    edges = []
    title = tree.get('display_title') or (nodes[0]['message'][:80] if nodes else '') or tree.get('task', '')

    def put(rid, kind, **extra):
        cur = states.get(rid)
        if cur and _room_state_priority(cur['kind']) > _room_state_priority(kind):
            return
        row = dict(kind=kind, task_id=tree.get('id', ''), task_title=title, **extra)
        node = by_id.get(row.get('node_id'), {})
        if node:
            row['node_state'] = node.get('state', '')
            row.update(node_clock(node, status in ('执行中', '排队中') and not tree.get('finished') and not tree.get('_clock_paused')))
        if node.get('context_usage'):
            row['context_usage'] = node['context_usage']
        stall = node.get('stall_state') or {}
        if stall.get('level') and stall.get('reason'):
            row['stall'] = dict(level=stall['level'], reason=str(stall['reason'])[:240],
                                count=int(stall.get('repeats') or 0) + 1)
        states[rid] = row

    replaced = {n.get('previous_task_id') for n in nodes if not n.get('history_detached')}
    for n in nodes:
        st = n.get('state', '')
        if st in ('失败', '已中断', '超时') and n['id'] in replaced:
            continue
        rid = n.get('target', '')
        if not rid or rid == 'main':
            continue
        op = str(n.get('live_op') or '').strip()
        recent = list(n.get('recent_ops') or [])[-6:]
        if status in ('执行中', '排队中', '已暂停') and (
                (st in ('待处理', '排队中') and n.get('parent')) or (st == '执行中' and n.get('_session_wait'))):
            put(rid, 'queued', node_id=n['id'], op='排队中', recent_ops=recent)
        elif st in ('失败', '已中断', '超时', '冷却重试中'):
            put(rid, 'error', node_id=n['id'], op=op or st, error=n.get('error') or tree.get('error', ''), recent_ops=recent)
        elif st in ('待确认', '等待授权'):
            put(rid, 'waiting_user', node_id=n['id'], op=op or st, recent_ops=recent,
                waiting_for=[tree.get('question') or (tree.get('approval') or {}).get('title') or st])
        elif st in ('等待并行子任务', '等待子任务'):
            kids = [by_id[cid] for cid in (n.get('waiting_batch') or []) if cid in by_id] or children_of.get(n['id'], [])
            # 串行委派只等待本轮子节点，不能把过往轮次累计进进度。
            if st == '等待子任务' and not n.get('waiting_batch'):
                kids = kids[-1:]
            done_cnt = sum(1 for c in kids if c.get('state') in SETTLED)
            total_cnt = len(kids)
            wlist = [dict(id=c['id'], room_id=c['target'], name=rnames.get(c['target'], c['target']),
                          state=c.get('state', ''), op=c.get('live_op', '')) for c in kids]
            progress = f"{done_cnt}/{total_cnt}" if total_cnt else ''
            put(rid, 'waiting_sub', node_id=n['id'], op=op or (f"等待下属 {progress}" if progress else '等待下属'),
                progress=progress, done_count=done_cnt, total_count=total_cnt,
                waiting_targets=wlist, recent_ops=recent,
                waiting_since=n.get('waiting_since') or 0)
            for c in kids:
                if c.get('state') in ('执行中', '等待子任务', '等待并行子任务') and not c.get('_session_wait'):
                    edges.append(dict(source=rid, target=c['target'], kind='review' if c.get('action') == 'review' else 'dispatch'))
        elif st == '执行中':
            if n.get('action') == 'review':
                put(rid, 'review', node_id=n['id'], op=op or '审核中', recent_ops=recent)
            elif op.startswith(('派发', '下发', '委托')):
                put(rid, 'dispatching', node_id=n['id'], op=op, recent_ops=recent)
            elif op and op != '思考中':
                put(rid, 'tool', node_id=n['id'], op=op, recent_ops=recent)
            else:
                put(rid, 'thinking', node_id=n['id'], op=op or '思考中', recent_ops=recent)
            if n.get('source'):
                edges.append(dict(source=n['source'], target=rid, kind='review' if n.get('action') == 'review' else 'dispatch'))
    if not states and status in ('排队中', '执行中') and nodes:
        cur_n = current(tree)
        put(cur_n['target'], 'thinking', node_id=cur_n['id'], op=cur_n.get('live_op') or status, recent_ops=list(cur_n.get('recent_ops') or [])[-6:])
    # 父节点等待和子节点执行会投影同一条线，保留唯一的有向信号。
    return states, list({(e['source'], e['target'], e['kind']): e for e in edges}.values())


def _simple_chat(tree, node):
    # 按完工事实分组，不推断用户意图。无历史证据、带审批或产生交付的任务宁可多列出。
    if (not tree.get('finished') or tree.get('status') != '已完成' or len(tree['nodes']) != 1
            or node.get('source') != 'main' or node.get('kind') != 'normal' or node.get('action') != 'send'
            or tree.get('calls') != 1 + (tree.get('diagnostics') or {}).get('auxiliary_calls', 0)
            or tree.get('runs') != 1 or not node.get('output')
            or node.get('native_dir') or node.get('provider') == 'agy' or len(node['output']) > 2000):
        return False
    if any(tree.get(k) for k in ('error', 'question', 'effect', 'approval', 'schedule_warnings', 'scheduled',
                                'files', 'had_attachments', 'criterion', 'work_plan', 'branch_of', 'batch_targets',
                                'task', 'budget_warning', 'required_rooms', 'task_injections', 'verify_attempts')):
        return False
    if any(node.get(k) for k in ('steps', 'tool_queue', 'tool_totals', 'tool_receipts', 'blocked', 'error',
                                'notified_user', 'pending', 'backup', 'cooldown_used', 'coordinator')):
        return False
    report = tree.get('completion_report') or {}
    if report and (not report.get('ok') or report.get('missing_items') or report.get('risk', '低') != '低'):
        return False
    from . import devkit
    return not devkit.focus({'chat': ''}, node.get('message'), '', False) or node.get('plain_dialog') is True


def can_cancel_active(state):
    """批量取消不替用户处理暂停、问询、审批和预算决定。"""
    if state['finished'] or state.get('question') or state.get('approval') or state.get('confirmation'):
        return False
    return state['status'] == '冷却重试中' or (not state['done'] and state['status'] in ('执行中', '排队中'))


def brief(state):
    fields = 'id rev target source active user_paused status task title created done finished error question approval uncertain needs_renew batch_targets schedule_warnings simple_chat recovery'
    row={k: state.get(k) for k in fields.split()}
    if row['approval']:
        row['approval']={'id':row['approval']['id'],'title':row['approval']['title']}
    row['question']=bool(row['question'])
    if not row['uncertain']:
        row.pop('recovery', None)
    return row


def recovery_info(tree, graph=None):
    if not tree.get('effect'):
        return None
    owner_id = tree.get('effect_node') or tree.get('current')
    owner = next((n for n in tree.get('nodes', ()) if n['id'] == owner_id), None)
    detail = tree.get('effect_detail') or {}
    targets = []
    for item in detail.get('targets') or ():
        targets.append({
            'folder': str(item.get('folder') or ''),
            'path': str(item.get('path') or ''),
            'expected_sha': str(item.get('expected_sha') or '')[:16],
        })
    pending = owner.get('pending') if owner else None
    if not targets and isinstance(pending, dict):
        args = pending.get('args') if isinstance(pending.get('args'), dict) else {}
        if args.get('path'):
            targets.append({
                'folder': str(args.get('folder') or ''),
                'path': str(args.get('path') or ''),
                'expected_sha': '',
            })
        elif isinstance(args.get('files'), list):
            for entry in args['files'][:8]:
                if isinstance(entry, dict) and entry.get('path'):
                    targets.append({
                        'folder': str(entry.get('folder') or args.get('folder') or ''),
                        'path': str(entry.get('path') or ''),
                        'expected_sha': '',
                    })
    verification = 'unknown'
    label = ('请核对生图服务的计费记录和目标文件；未落盘不代表未计费'
             if pending and pending.get('tool') == 'generate_image' else '未能自动核验，请人工核对目标文件')
    if detail.get('timed_out'):
        label = '程序超时，未确认是否生效，请先核实。'
        if detail.get('review'):
            label += '\n模型只读核对意见（非成功回执）：' + detail['review']
    if graph and owner and pending:
        try:
            from . import tool_recovery
            room = next((r for r in graph.get('rooms', ()) if r['id'] == owner.get('target')), None)
            if room:
                scope_room = areas.effective(graph, room)
                status = tool_recovery.verify(scope_room, pending)
                if status == 'confirmed':
                    verification, label = 'confirmed', '当前文件已符合预期结果'
                elif status == 'not_applied':
                    verification, label = 'not_applied', '当前文件尚未反映本次修改'
                elif status == 'changed':
                    verification, label = 'changed', '目标文件与预期基线不一致，请人工核对'
        except Exception:
            pass
    return {
        'operation': str(detail.get('operation') or tree.get('effect') or '')[:120],
        'targets': targets,
        'verification': verification,
        'verification_label': label,
    }


def poll_row(state):
    if state['finished']:
        return brief(state)
    fields = ('message confirmation question form approval calls active_rooms active_edges room_states reported_rooms '
              'preview receipts backup result resume_at stop_report batch_wait')
    return dict(brief(state), **{k:state.get(k) for k in fields.split()})


def poll_updates(rows, known, known_messages=None):
    """执行中预览、暂停与分支进展可独立于持久化版本变化，单独比对展示快照。"""
    updates = []
    for state in rows:
        seen = known.get(state['id'])
        if state['done'] and seen == state['rev']:
            continue
        row = poll_row(state)
        # 只有已确认持有同一正文的窗口才复用本地副本；刷新、换任务或改稿均重新给全文。
        message = row.get('message') or ''
        if len(message) > 4000 and isinstance(known_messages, dict):
            row['message_stamp'] = hashlib.blake2s(message.encode('utf8'), digest_size=16).hexdigest()
            row.pop('message')
        if not state['done']:
            payload = json.dumps(row, ensure_ascii=False, separators=(',', ':')).encode('utf8')
            row['live_stamp'] = hashlib.blake2s(payload, digest_size=12).hexdigest()
            if seen == row['live_stamp'] and ('message_stamp' not in row or
                    known_messages.get(state['id']) == row['message_stamp']):
                continue
        if 'message_stamp' in row and known_messages.get(state['id']) != row['message_stamp']:
            row['message'] = message
        updates.append(row)
    return updates


def _stop_report(tree, first):
    """无模型交付时给原会话一个系统回执，复用任务状态，不写进模型历史或再发一封信。"""
    if first.get('source') != 'main' or tree['status'] not in ('失败', '已中断', '超时'):
        return ''
    workers = [c for c in tree['nodes'] if c.get('parent') == first['id']]
    delivered = sum(c['state']=='已完成' and not c.get('blocked') and bool(c.get('output')) for c in workers)
    summary = f'已保留 {delivered}/{len(workers)} 项直属交付。' if workers else ''
    if tree.get('effect'):
        hint = '有操作尚未核实，请先在任务详情核对。'
    elif tree['seconds'] <= 0 or (tree['limit'] and tree['calls'] >= tree['limit']):
        hint = '执行额度已用尽，请在任务详情核对后延长。'
    elif tree['status'] == '已中断' and '核对' in tree.get('error', '') and '配置' in tree['error']:
        hint = '配置有变化，请在任务详情中核对并调整。'
    else:
        hint = '可在原任务中继续。'
    return f"系统回执：任务{tree['status']}。{summary}{hint}"


def public(tree, rooms_by_id=None, graph=None):
    n = current(tree)
    first = next((node for node in reversed(tree['nodes']) if not node.get('parent')), tree['nodes'][0])
    if rooms_by_id is None and isinstance(graph, dict):
        rooms_by_id = {r['id']: r for r in graph.get('rooms', ()) if isinstance(r, dict) and 'id' in r}
    active_rooms = []
    for node_item in tree['nodes']:
        if node_item.get('state') == '执行中' and not node_item.get('_session_wait') and node_item.get('target') not in active_rooms:
            active_rooms.append(node_item['target'])
    if not active_rooms:
        active_rooms = [n['target']]
    room_states, active_edges = compute_room_states(tree, rooms_by_id)
    # effect 是外部操作开始前的防重标记。运行期间既不提示恢复，也不提前核验正在写入的文件。
    done = tree['status'] not in ('排队中', '执行中', '已暂停')
    rec = recovery_info(tree, graph) if done and tree.get('effect') else None
    return dict(id=tree['id'], rev=tree['rev'], target=first['target'], source=first['source'], active=n['target'],
                active_rooms=active_rooms, simple_chat=_simple_chat(tree, first), resume_at=tree.get('resume_at', 0),
                offline_wait=tree['status']=='冷却重试中' and bool(n.get('offline_wait')),
                context_rooms=[] if tree['finished'] else sorted({node['target'] for node in tree['nodes']}),
                status=tree['status'], task=tree['task'], title=tree.get('display_title') or first['message'][:100], message=first['message'], created=tree['created'], events=tree['events'][-50:],
                schedule_warnings=tree.get('schedule_warnings', []),
                stop_report=_stop_report(tree, first), ended=tree.get('run_ended', 0),
                error=tree['error'], confirmation=bool(tree['question']), question=tree['question'], form=forms.public(tree),
                approval=tree.get('approval'), scoped_approvals=len(tree.get('host_grants', ())),
                calls=tree['calls'], runs=tree['runs'], limit=tree['limit'],
                # done 仅表示当次运行已退出；finished 表示任务已终结。
                done=done, finished=tree['finished'],
                partial=tree['status'] == '部分完成',
                completion_report=tree.get('completion_report'),
                missing_items=(tree.get('completion_report') or {}).get('missing_items', []),
                **metering.public(tree),
                room_states=room_states, active_edges=active_edges, reported_rooms=reported_rooms(tree),
                batch_wait=([dict(id=c['id'], room_id=c['target'], state=c['state'], op=c.get('live_op', ''))
                             for c in tree['nodes'] if c.get('parent') == first['id']]
                            if first.get('coordinator') and first.get('state') == '等待并行子任务' else []),
                preview='', required_rooms=list(tree.get('required_rooms') or []),
                batch_targets=tree.get('batch_targets', []), receipts=communications.receipts(tree),
                needs_renew=tree['seconds']<=0 or bool(tree['limit'] and tree['calls']>=tree['limit'] and not paid_checkpoint(tree)),
                uncertain=rec is not None, recovery=rec, backup=bool(n.get('backup')), result=first['output'],
                stall_report=n.get('stall_report'),
                auto_recoveries=int((tree.get('diagnostics') or {}).get('auto_recoveries', 0)),
                org_version=tree.get('org_version', 0),
                branch_of=tree.get('branch_of',''), branch_label=tree.get('branch_label',''))


def branch(source_tree, graph, version, *, node_id='', message='', target='', backup=False, label=''):
    """从已有任务（或指定节点）派生独立平行分支；绝不继承未核实的 effect/approval/pending。"""
    nodes = source_tree['nodes']
    base = next((n for n in nodes if n['id']==node_id), None) if node_id else nodes[0]
    require(base is not None, '指定的分叉节点不存在')
    root_target = nodes[0]['target']
    dest = str(target or '').strip() or (base['target'] if base['source']=='main' else root_target)
    rooms = {r['id']: r for r in graph['rooms']}
    room = rooms.get(dest)
    require(room and dest!='main' and room.get('profile') and not room.get('paused'), '分支目标员工不可用')
    require(any({'main', dest}==set(e) for e in graph['edges']), '分支目标员工须与 main 直连')
    if backup:
        require(room.get('backup') and room['backup']!=room['profile'], '分支目标员工无可用备用配置')
    new_msg = str(message or '').strip() or base['message']
    require(0<len(new_msg)<=24000, '分支指令须在 1 至 24000 字之间')
    first = node('main', dest, new_msg, kind='normal', parent='', action='send')
    if backup:
        first['backup'] = True
    # 沿祖先收集只读参考成果
    by_id = {n['id']: n for n in nodes}
    chain = []
    cur = base
    while cur:
        if cur.get('output'):
            chain.append(f"原节点 {rooms.get(cur['target'],{}).get('name',cur['target'])}（{cur['state']}）：{cur['output'][:4000]}")
        cur = by_id.get(cur.get('parent')) if cur.get('parent') else None
    if chain:
        chain.reverse()
        first['steps'].append('分支自原任务，以下为原任务参考成果（仅作背景，勿重复原外部写入）：\n'+'\n---\n'.join(chain))
    from . import org_adjust
    root_id = source_tree.get('branch_root') or source_tree['id']
    criterion = source_tree.get('criterion', '')[:2000]
    return dict(id=first['id'], rev=0, version=version, graph=graph['revision'], scope=scope(graph),
                org_version=graph.get('org_version', 0), org_snapshot=org_adjust.snapshot(graph),
                nodes=[first], current=first['id'], events=['自任务 '+source_tree['id'][:8]+' 创建分支'],
                calls=0, runs=0, limit=0, seconds=graph.get('seconds',600),
                files=[], reset=True, task=source_tree.get('task','')[:100], scheduled=False,
                status='排队中', created=time.time(), question='',
                criterion=criterion, requirements=_requirements(graph, first, criterion),
                verify_attempts=0, completion_report=None, error='', finished=False,
                **metering.settings(source_tree, graph), **metering.EMPTY, budget_warning='',
                branch_of=source_tree['id'], branch_root=root_id, branch_node=base['id'],
                branch_label=str(label or '')[:60])


class Store:
    def __init__(self, folder):
        path = folder/'canvas'
        path.mkdir(exist_ok=True)
        self.db = path/'workflow.sqlite3'
        with self.open() as db:
            db.executescript('''
            CREATE TABLE IF NOT EXISTS task_archive(id TEXT PRIMARY KEY, stamp REAL);
            CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY, rev INTEGER, finished INTEGER, updated REAL, snapshot TEXT);
            CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY, task TEXT, started REAL, ended REAL, status TEXT);
            CREATE TABLE IF NOT EXISTS turns(run TEXT, node TEXT, provider TEXT, stamp REAL);
            CREATE TABLE IF NOT EXISTS inbox(id TEXT PRIMARY KEY, task TEXT, room TEXT, kind TEXT, message TEXT, stamp REAL, seen INTEGER);
            CREATE TABLE IF NOT EXISTS artifacts(id TEXT PRIMARY KEY, task TEXT NOT NULL, node TEXT NOT NULL, room TEXT NOT NULL, name TEXT NOT NULL, kind TEXT NOT NULL, version INTEGER NOT NULL, parent TEXT NOT NULL, status TEXT NOT NULL, content TEXT NOT NULL, review_notes TEXT NOT NULL, reviewer TEXT NOT NULL, stamp REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS timeline(id TEXT PRIMARY KEY, task TEXT NOT NULL, room TEXT NOT NULL, actor TEXT NOT NULL, kind TEXT NOT NULL, summary TEXT NOT NULL, ref TEXT NOT NULL, stamp REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS meetings(id TEXT PRIMARY KEY, topic TEXT NOT NULL, task TEXT NOT NULL, artifact TEXT NOT NULL, host TEXT NOT NULL, participants TEXT NOT NULL, rounds INTEGER NOT NULL, status TEXT NOT NULL, transcript TEXT NOT NULL, resolution TEXT NOT NULL, resolution_artifact TEXT NOT NULL, error TEXT NOT NULL, created REAL NOT NULL, updated REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS memory_jobs(room TEXT PRIMARY KEY, task TEXT NOT NULL, summary TEXT NOT NULL, run_at REAL NOT NULL, status TEXT NOT NULL, error TEXT NOT NULL, updated REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS clear_jobs(room TEXT PRIMARY KEY, task TEXT NOT NULL, run_at REAL NOT NULL, pending TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS org_versions(version INTEGER PRIMARY KEY, stamp REAL NOT NULL, reason TEXT NOT NULL, snapshot TEXT NOT NULL, after_snapshot TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS schedule_dispatches(trigger_id TEXT PRIMARY KEY, task_id TEXT NOT NULL, timer_id TEXT NOT NULL, stamp REAL NOT NULL);
            CREATE INDEX IF NOT EXISTS task_time ON tasks(finished,updated);
            CREATE INDEX IF NOT EXISTS inbox_unread ON inbox(seen,kind,room);
            CREATE INDEX IF NOT EXISTS inbox_room_stamp ON inbox(kind,room,seen,stamp DESC);
            CREATE INDEX IF NOT EXISTS turns_node ON turns(node);
            CREATE INDEX IF NOT EXISTS artifact_task ON artifacts(task,stamp);
            CREATE INDEX IF NOT EXISTS timeline_task ON timeline(task,stamp);
            CREATE INDEX IF NOT EXISTS timeline_room ON timeline(room,stamp);
            CREATE INDEX IF NOT EXISTS timeline_receipts ON timeline(ref,kind);
            CREATE INDEX IF NOT EXISTS meeting_time ON meetings(updated DESC);
            CREATE INDEX IF NOT EXISTS memory_job_due ON memory_jobs(status, run_at);
            CREATE TABLE IF NOT EXISTS memory_entries(
                id TEXT PRIMARY KEY, scope TEXT NOT NULL, owner TEXT NOT NULL, task_id TEXT NOT NULL DEFAULT '',
                tags TEXT NOT NULL DEFAULT '[]', summary TEXT NOT NULL, updated_at REAL NOT NULL,
                hit_count INTEGER NOT NULL DEFAULT 0, ttl REAL, status TEXT NOT NULL DEFAULT 'active',
                replaced_by TEXT NOT NULL DEFAULT ''
            );
            CREATE INDEX IF NOT EXISTS memory_entries_scope ON memory_entries(scope, owner, status, updated_at DESC);
            CREATE INDEX IF NOT EXISTS memory_entries_task ON memory_entries(task_id, status);
            CREATE TABLE IF NOT EXISTS memory_views(room TEXT, scope TEXT, digest TEXT, PRIMARY KEY(room,scope));
            ''')
            cols = {r[1] for r in db.execute('PRAGMA table_info(turns)').fetchall()}
            for col in ('duration_ms', 'in_chars', 'out_chars', 'in_tokens', 'out_tokens', 'cached_tokens', 'estimated'):
                if col not in cols:
                    db.execute(f'ALTER TABLE turns ADD COLUMN {col} INTEGER NOT NULL DEFAULT 0')
            for col in ('profile_id', 'room_id', 'audit'):
                if col not in cols:
                    db.execute(f"ALTER TABLE turns ADD COLUMN {col} TEXT NOT NULL DEFAULT ''")
            ensure_p16_schema(db)
            art_cols = {r[1] for r in db.execute('PRAGMA table_info(artifacts)').fetchall()}
            if 'review_verdict' not in art_cols:
                db.execute("ALTER TABLE artifacts ADD COLUMN review_verdict TEXT NOT NULL DEFAULT ''")
                db.execute("UPDATE artifacts SET review_verdict='approve' WHERE status='已通过'")
                db.execute("UPDATE artifacts SET review_verdict='reject' WHERE status='已驳回'")
                db.execute("UPDATE artifacts SET review_verdict='approve' WHERE status='已交付' AND reviewer<>''")
            if 'delivered' not in art_cols:
                db.execute("ALTER TABLE artifacts ADD COLUMN delivered INTEGER NOT NULL DEFAULT 0")
                db.execute("UPDATE artifacts SET delivered=1 WHERE status='已交付'")
            from .experience import SCHEMA
            from . import work_state
            db.executescript(SCHEMA + work_state.SCHEMA)

    @contextmanager
    def open(self):
        from .telemetry import db_scope
        scope = db_scope.get()
        tracked = scope and scope[0] is self
        if tracked:
            started = time.perf_counter()
        db = sqlite3.connect(self.db,timeout=10)
        try:
            with db:
                yield db
        finally:
            wrote = db.total_changes
            db.close()
            if tracked:
                scope[1].add('db_write' if wrote else 'db_read', started)

    def record_background(self, kind, room, profile, provider, stats):
        # 会议、整理使用员工配置，但不反向消耗已交付任务的授权预算。
        with self.open() as db:
            self._insert_turn(db, '', kind, provider, time.time(), profile, room, stats)

    @staticmethod
    def _insert_turn(db, run, node_id, provider, stamp, profile, room, stats, audit=None):
        values = tuple(stats or ())
        values += (0,) * (7 - len(values))
        db.execute('''INSERT INTO turns(run,node,provider,stamp,profile_id,room_id,
                       duration_ms,in_chars,out_chars,in_tokens,out_tokens,cached_tokens,estimated,audit)
                       VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                   (run, node_id, provider, stamp, profile, room, *values, json.dumps(audit, ensure_ascii=False) if audit else ''))

    def save(self, tree, *, start=False, end=False, turn='', turn_node=None, turn_stats=None, turn_audit=None, turn_profile='', turn_room='', mail=None, clear=False, timeline=None, learning_graph=None):
        now = time.time()
        from .org_advisor import record_phases, task_clock
        if tree.get('finished'):
            close_transient(tree)
        if start or end:
            tree.pop('_clock_paused', None)
        if start and (tree.get('task_clock') or {}).get('state') == '执行中':
            from .org_advisor import change_phase
            for node in tree['nodes']:
                change_phase(node, '', tree['task_clock']['stamp'])
        task_clock(tree, now, restart=start)
        record_phases(tree, now)
        timeline = communications.events(tree) + list(timeline or [])
        # 每次快照都使上个标记失效，避免复用调用前或工具提交前的旧检查点。
        tree.pop('safe_checkpoint', None)
        if (tree['status'] == '执行中' and not tree.get('effect') and
                (tree.get('clean_pause') or any(event[2] in ('subtask_done', 'parallel_joined', 'work_checkpoint') for event in timeline))
                and not any(n.get('batch') and not n.get('finished_at') for n in tree['nodes'])):
            tree['safe_checkpoint'] = True
        checkpoint = tree.pop('_last_checkpoint', None)
        if end:
            tree['run_ended'] = now
        elif clear or start:
            tree.pop('run_ended', None)
        rev = tree['rev']+1
        ident = tree['id']
        data = json.dumps(dict(tree,rev=rev), ensure_ascii=False, separators=(',',':'))
        with self.open() as db:
            if rev==1:
                if tree.get('trigger_id'):
                    db.execute('BEGIN IMMEDIATE')
                    existing = db.execute('SELECT task_id FROM schedule_dispatches WHERE trigger_id=?',
                                          (tree['trigger_id'],)).fetchone()
                    if existing:
                        raise DuplicateTrigger(existing[0])
                    db.execute('INSERT INTO schedule_dispatches VALUES(?,?,?,?)',
                               (tree['trigger_id'], ident, str(tree.get('timer_id') or ''), now))
                db.execute('INSERT INTO tasks VALUES(?,?,?,?,?)',(ident,rev,tree['finished'],now,data))
            else:
                updated = db.execute('UPDATE tasks SET rev=?,finished=?,updated=?,snapshot=? WHERE id=? AND rev=?',
                                     (rev,tree['finished'],now,data,ident,rev-1))
                require(updated.rowcount==1,'任务已更新，请刷新')
            if start:
                db.execute('INSERT INTO runs VALUES(?,?,?,NULL,?)',(tree['run'],ident,now,'执行中'))
            if turn:
                self._insert_turn(db, tree['run'], turn_node or tree['current'], turn, now,
                                  turn_profile, turn_room, turn_stats, turn_audit)
            if tree['finished']:
                from .knowledge import finish_task
                finish_task(db, ident)
                if end and learning_graph and not db.execute("SELECT 1 FROM timeline WHERE task=? AND kind IN ('completed','partial_completed') LIMIT 1", (ident,)).fetchone():
                    from .experience import finish
                    finish(db, tree, learning_graph, now)
            if end:
                db.execute('UPDATE runs SET ended=?, status=? WHERE task=? AND ended IS NULL',(checkpoint or now,tree['status'],ident))
            if clear:
                db.execute("UPDATE inbox SET seen=1 WHERE task=? AND kind IN ('待确认','等待授权','失败','已中断')",(ident,))
            if mail:
                kind, message, mail_room = mail
                require(kind == '通知', '任务状态不能写入收件箱')
                db.execute('INSERT INTO inbox VALUES(?,?,?,?,?,?,0)',(uid(),ident,mail_room,kind,message[:24000],now))
            if timeline:
                for item in timeline:
                    room_id, actor, kind, summary, ref = item
                    db.execute('INSERT INTO timeline VALUES(?,?,?,?,?,?,?,?)',
                               (uid(),ident,str(room_id),str(actor),str(kind),str(summary)[:500],str(ref)[:100],now))
        tree['rev'] = rev

    @staticmethod
    def _snapshot(raw):
        tree = json.loads(raw)
        metering.strip_legacy_prices(tree)
        return tree

    def load(self, ident):
        with self.open() as db:
            row = db.execute('SELECT snapshot FROM tasks WHERE id=?',(ident,)).fetchone()
        require(row,'未找到任务')
        tree = self._snapshot(row[0])
        if tree.get('finished') and tree.get('status') == '已取消':
            close_transient(tree)
        notices = [dict(node_id=n['id'], communication=n['communication']) for n in tree['nodes']
                   if n.get('state') == '已接收' and n.get('communication')]
        if notices:
            communications.decorate(self, notices)
            for n in tree['nodes']:
                if n.get('state') == '已接收' and n.get('communication'):
                    n['logged'] = [stage for stage in communications.LABEL if n['communication'].get(stage + '_at')]
        return tree

    def archive_finished(self, before):
        with self.open() as db:
            db.execute('INSERT OR IGNORE INTO task_archive SELECT id,? FROM tasks WHERE finished=1 AND updated<=?',
                       (time.time(), before))
            db.execute('DELETE FROM tool_outputs WHERE task IN (SELECT id FROM task_archive)')
            return {k for k, in db.execute('SELECT id FROM task_archive')}

    def archived(self, query='', offset=0):
        with self.open() as db:
            rows = db.execute('''SELECT t.snapshot FROM task_archive a JOIN tasks t ON t.id=a.id
                WHERE instr(lower(json_extract(t.snapshot,'$.nodes[0].message')), lower(?1))>0
                   OR instr(lower(json_extract(t.snapshot,'$.display_title')), lower(?1))>0
                ORDER BY a.stamp DESC,t.updated DESC LIMIT 51 OFFSET ?2''', (query[:100], max(0,int(offset)))).fetchall()
        return dict(rows=[brief(public(self._snapshot(s))) for s, in rows[:50]], more=len(rows)>50)

    def recent(self):
        with self.open() as db:
            rows = db.execute('''SELECT snapshot FROM tasks WHERE finished=0 OR id IN
                (SELECT id FROM tasks WHERE finished=1 AND id NOT IN (SELECT id FROM task_archive) ORDER BY updated DESC LIMIT 80) ORDER BY updated''').fetchall()
        return [self._snapshot(row[0]) for row in rows]

    def due_cooldowns(self, now=None):
        stamp = time.time() if now is None else now
        out = []
        with self.open() as db:
            rows = db.execute('SELECT snapshot FROM tasks WHERE finished=0').fetchall()
        for (snap,) in rows:
            t = self._snapshot(snap)
            ra = t.get('resume_at') or 0
            if t.get('status') == '冷却重试中' and ra and ra <= stamp:
                out.append(t)
        return out

    def restore(self):
        states = {}
        for tree in self.recent():
            if tree.get('finished') and tree.get('status') == '已取消':
                close_transient(tree)
            if tree['status'] in ('排队中','执行中'):
                from . import tool_dispatch, org_advisor
                clock = tree.get('task_clock') or {}
                if clock.get('state') in ('执行中', '排队中', '已暂停'):
                    # 崩溃时间不可知，最后一次持久化之后的空档不能算作工作。
                    for node in tree['nodes']:
                        org_advisor.change_phase(node, '', clock['stamp'])
                        node.pop('_session_wait', None)
                    clock['state'] = '离线间隔'
                    tree['_last_checkpoint'] = clock['stamp']
                safe_read_progress = _safe_read_progress(tree)
                previous_progress = tree.get('safe_read_progress_seen', '')
                if safe_read_progress and safe_read_progress != previous_progress:
                    # 兼容没有新字段的旧快照：当前已落盘的安全读也算一次新进展。
                    tree['safe_read_progress_seen'] = safe_read_progress
                    tree['no_progress_restarts'] = 0
                else:
                    tree['no_progress_restarts'] = int(
                        tree.get('no_progress_restarts', tree.get('restarts', 0)) or 0) + 1
                tool_dispatch.recover(tree)
                if tool_dispatch.read_checkpoint(tree):
                    tree['safe_checkpoint']=True
            # 旧版将找不到可执行文件误报为有副作用；只处理可确认未启动的本节点。
            if tree['status'] == '失败' and tree.get('effect_node') == tree['current']:
                node = current(tree)
                pending = node.get('pending') or {}
                error = node.get('error') or tree.get('error', '')
                if (pending.get('tool') == 'run_program' and tree.get('effect', '').startswith('运行 · ')
                        and error.startswith('程序启动失败：[WinError 2]')):
                    program = pending['args']['program']
                    tree['error'] = f'未找到程序 {program}，未执行。可重试并改用其他工具。'
                    node['steps'].append('工具调用提示：' + tree['error'] + '搜索代码可用 git grep 或 Python。')
                    node.pop('pending', None)
                    node.pop('error', None)
                    for field in ('effect', 'effect_node', 'effect_fp'):
                        tree.pop(field, None)
                    self.save(tree, timeline=[(node['target'], 'system', 'not_started', tree['error'], node['id'])])
            if (tree['status'] == '等待授权' and (tree.get('approval') or {}).get('scope')
                    and not tree['approval'].get('scope_label') and not tree.get('effect')):
                tree.update(status='已中断', approval=None, error='已配置的客户端无需审批，请继续任务。')
                current(tree).pop('pending_wait', None)
                current(tree)['state'] = '已中断'
                self.save(tree)
            if (tree['status'] in ('执行中', '排队中') and paid_checkpoint(tree) and not tree.get('effect')
                    and tree.get('budget_policy') == 'pause' and metering.exceeded(tree)):
                tree['status'] = current(tree)['state'] = '预算挂起'
                self.save(tree, end=True)
            elif restartable(tree):
                tree.update(status='冷却重试中', resume_at=time.time(), restart_pending=True,
                            restarts=tree.get('restarts', 0) + 1)
                self.save(tree, end=True, timeline=[(current(tree)['target'], 'system', 'restart_pending',
                          '保留已完成的工作，将从安全检查点继续', tree['id'])])
            elif tree['status'] in ('排队中','执行中'):
                tree.update(status='已中断',error='运行中断，请核对已执行的操作后继续。')
                if tree.get('effect') and tree.get('effect_node'):
                    tree['current'] = tree['effect_node']
                current(tree)['state']='已中断'
                for n in tree['nodes']:
                    if n.get('batch') and n.get('state')=='执行中':
                        n['state']='已中断'
                self.save(tree,end=True,
                          timeline=[(current(tree)['target'],'system','interrupted',tree['error'],tree['id'])])
            states[tree['id']] = public(tree)
        # 恢复重启前残留的执行中会议，避免僵尸态
        now = time.time()
        with self.open() as db:
            stale = db.execute("SELECT id, task, host FROM meetings WHERE status='执行中'").fetchall()
            for mid, task_id, host_id in stale:
                db.execute("UPDATE meetings SET status='已中断', error='运行中断，会议未完成。', updated=? WHERE id=?",
                           (now, mid))
                db.execute("INSERT INTO timeline VALUES(?,?,?,?,?,?,?,?)",
                           (uid(), task_id or '', host_id or '', 'system', 'meeting_interrupted',
                            '运行中断，会议未完成。', mid, now))
            # 将异常中断遗留的记忆整理任务重置为等待中，避免重启后卡死
            db.execute("UPDATE memory_jobs SET status='等待中', updated=? WHERE status='更新中'", (now,))
        return states

    def timeline(self, task_id=None, room_id=None, limit=200):
        limit = max(1, min(int(limit or 200), 500))
        with self.open() as db:
            db.row_factory = sqlite3.Row
            if task_id:
                rows = db.execute('SELECT * FROM timeline WHERE task=? ORDER BY stamp ASC, rowid ASC LIMIT ?',
                                  (task_id, limit)).fetchall()
            elif room_id:
                rows = db.execute('SELECT * FROM timeline WHERE room=? ORDER BY stamp DESC, rowid DESC LIMIT ?',
                                  (room_id, limit)).fetchall()
            else:
                rows = db.execute('SELECT * FROM timeline ORDER BY stamp DESC, rowid DESC LIMIT ?',
                                  (limit,)).fetchall()
        return [dict(r) for r in rows]

    def branches(self, ident):
        target = self.load(ident)
        root_id = target.get('branch_root') or target['id']
        with self.open() as db:
            rows = db.execute('SELECT snapshot FROM tasks ORDER BY updated DESC').fetchall()
        out = []
        for (snap,) in rows:
            t = json.loads(snap)
            if t['id'] == ident:
                continue
            t_root = t.get('branch_root') or t['id']
            if t_root == root_id or t.get('branch_of') == ident or ident == t.get('branch_of'):
                out.append(dict(id=t['id'], title=t.get('display_title') or t['nodes'][0]['message'][:80], status=t['status'],
                                branch_of=t.get('branch_of',''), branch_label=t.get('branch_label',''),
                                finished=bool(t['finished'])))
        return out

    def related(self, task_a, task_b):
        if task_a == task_b:
            return True
        with self.open() as db:
            ra = db.execute('SELECT snapshot FROM tasks WHERE id=?', (task_a,)).fetchone()
            rb = db.execute('SELECT snapshot FROM tasks WHERE id=?', (task_b,)).fetchone()
        if not ra or not rb:
            return False
        ta, tb = json.loads(ra[0]), json.loads(rb[0])
        root_a = ta.get('branch_root') or ta['id']
        root_b = tb.get('branch_root') or tb['id']
        return root_a == root_b or ta.get('branch_of') == task_b or tb.get('branch_of') == task_a

    def record_file_revision(self, *, task_id, node_id, room_id, area_folder, rel_path, before, after, diff_text):
        ident = uid()
        with self.open() as db:
            db.execute('''INSERT INTO file_revisions
                (id,task_id,node_id,room_id,area_folder,rel_path,before_sha,after_sha,before_content,after_content,diff_text,stamp)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?)''',
                (ident, str(task_id), str(node_id), str(room_id), str(area_folder), str(rel_path),
                 hashlib.sha256(before).hexdigest() if before is not None else 'MISSING',
                 hashlib.sha256(after).hexdigest() if after is not None else 'MISSING',
                 _file_content(before), _file_content(after), str(diff_text), time.time()))
        return ident

    def file_revisions(self, task_id, *, area_folder='', rel_path='', limit=100):
        with self.open() as db:
            db.row_factory = sqlite3.Row
            where, args = (['task_id=?'], [str(task_id)]) if task_id else (['1'], [])
            if area_folder:
                where.append('area_folder=?'); args.append(str(area_folder))
            if rel_path:
                where.append('rel_path=?'); args.append(str(rel_path))
            args.append(max(1, min(int(limit or 100), 500)))
            rows = db.execute('SELECT id,room_id,task_id,area_folder,rel_path,before_sha,after_sha,stamp FROM file_revisions WHERE '+ ' AND '.join(where) +
                              ' ORDER BY stamp DESC LIMIT ?', args).fetchall()
        return [dict(r) for r in rows]

    def file_window(self, task_id, ident=None):
        """从本次首条修改起核对同路径的其他任务，包括跨挂载别名及改回相同 SHA 的情况。"""
        from pathlib import Path
        with self.open() as db:
            db.row_factory = sqlite3.Row
            where, args = ('task_id=?', (task_id,)) if ident is None else ('id=? AND task_id=?', (ident, task_id))
            rows = db.execute(f'''SELECT rowid,id,area_folder,rel_path FROM file_revisions WHERE {where}
                                  ORDER BY rowid LIMIT 201''', args).fetchall()
            require(rows and len(rows) <= 200, '无文件修改或历史超过 200 条，请逐条核对')
            def path(row):
                return Path(row['area_folder']) / row['rel_path']
            first = {}
            for row in rows:
                first.setdefault(path(row), row['rowid'])
            for row in db.execute('''SELECT rowid,task_id,area_folder,rel_path FROM file_revisions
                                     WHERE rowid>?''', (rows[0]['rowid'],)):
                start = first.get(path(row))
                if start is not None and row['rowid'] > start:
                    require(row['task_id'] == task_id, '有其他任务修改过同一文件，不能回退')
                    require(ident is None, '该文件已有后续修改，请核对最新历史')
            return [row['id'] for row in rows]

    def file_lineage(self, area_folder, rel_path):
        # 与展示用时间戳无关，按同库的实际写入顺序检查，限制单次追溯成本。
        with self.open() as db:
            db.row_factory = sqlite3.Row
            return db.execute('''SELECT before_sha,after_sha,before_content,after_content
                FROM file_revisions WHERE area_folder=? AND rel_path=? ORDER BY rowid DESC LIMIT 16''',
                (area_folder, rel_path)).fetchall()

    def file_revision(self, ident, task_id=None):
        with self.open() as db:
            db.row_factory = sqlite3.Row
            row = db.execute('SELECT * FROM file_revisions WHERE id=?', (str(ident),)).fetchone()
        require(row is not None and (task_id is None or row['task_id'] == str(task_id)), '未找到文件历史')
        return dict(row)

    def dispatched_task(self, trigger_id):
        if not trigger_id:
            return None
        with self.open() as db:
            row = db.execute('SELECT task_id FROM schedule_dispatches WHERE trigger_id=?', (str(trigger_id),)).fetchone()
            return row[0] if row else None

    def details(self, ident, graph=None):
        from . import artifacts, delivery_state, tool_dispatch
        tree = self.load(ident)
        stage_report = ''
        if (tree['status'] in ('失败','已中断','预算挂起','等待授权','待确认','冷却重试中') and
                (tree.get('work_plan') or any(n.get('evidence') or n.get('parent') for n in tree['nodes']))):
            stage_report = delivery_state.stage_report(tree, current(tree), tree['status'], graph=graph)
        with self.open() as db:
            # 墙钟时间包含排队和等待决策，不累加并行员工的调用耗时。
            ended = db.execute('SELECT MAX(ended) FROM runs WHERE task=?', (ident,)).fetchone()[0] if tree['finished'] else None
            rows=db.execute('''SELECT r.started,r.status,count(t.run) FROM runs r LEFT JOIN turns t ON t.run=r.id
                            WHERE r.task=? GROUP BY r.id ORDER BY r.started''',(ident,)).fetchall()
            intervals = db.execute('SELECT id,started,ended FROM runs WHERE task=?', (ident,)).fetchall()
            audits, breakdown = turn_breakdown(db, ident, tree['nodes'])
        fields=('id','parent','target','source','message','state','output','previous_task_id','write_paths','output_revision','calls','action','directory','profile','tool_names','transport','supervisor','batch','batch_id','waiting_batch','depends_on','alias','live_op','recent_ops','error','communication','call_chain','pair_turn','progress_reports','coordinator','recipient','instructions','blocked','images_sent_count','context_usage')
        queue = tool_dispatch.counts(tree)
        diag = dict(tree.get('diagnostics', {}))
        now = time.time()
        # 旧任务缺少分段数据时仅展示可验证的总历时。
        stop = (tree.get('run_ended') or ended) if tree['finished'] else now
        diag['clock_sample'] = now
        diag['wall_seconds'] = max(0, stop - tree['created']) if stop else None
        if tree.get('task_clock'):
            from .org_advisor import task_clock
            snapshot = dict(tree, task_clock=dict(tree['task_clock']))
            task_clock(snapshot, stop or now)
            diag['clock_state'] = snapshot['task_clock']['state']
            if diag['clock_state']:
                snapshot['task_clock'].setdefault(diag['clock_state'], 0)
            diag['time_by_state'] = {k: v for k, v in snapshot['task_clock'].items() if k not in ('stamp', 'state')}
        diag['run_seconds'] = run_seconds((start, now if stop is None and rid == tree.get('run')
                                           and not tree.get('finished') and tree.get('status') == '执行中' else stop)
                                          for rid, start, stop in intervals)
        diag['turn_usage'] = breakdown
        diag['node_times'] = [dict(id=n['id'], room=n['target'], spans=n.get('phase_spans', []),
                              trimmed=bool(n.get('spans_trimmed')), **node_clock(n, not tree.get('finished') and
                              tree['status'] == '执行中' and not tree.get('_clock_paused'))) for n in tree['nodes']]
        if audits:
            diag['audit'] = audits
        batch = tool_dispatch.batch_status(tree, current(tree))
        if len(batch) > 1:
            diag['last_batch'] = batch
        # 回执按节点限长，只有覆盖所有已结算项时才给出分工具总数；计时数据不冒充结算量。
        settled = {}
        for node in tree['nodes']:
            for receipt in node.get('tool_receipts', ()):
                name = receipt.get('tool')
                if name:
                    settled[name] = settled.get(name, 0) + 1
        if settled and sum(settled.values()) == queue['success'] + queue['failed']:
            diag['settled_tools'] = settled
        return dict(nodes=detail_nodes(tree, fields),
                    ended=ended, runs=rows,events=tree['events'],criterion=tree['criterion'],work_plan=tree.get('work_plan'),
                    requirements=tree.get('requirements'),completion_report=tree.get('completion_report'),
                    state=public(tree, graph=graph), tree=metering.public(tree), diagnostics=diag,
                    tool_queue=queue, stage_report=stage_report,
                    cached_results=sum(len(n.get('work_index',())) for n in tree['nodes']),
                    artifacts=artifacts.list_for_task(self, ident),
                    timeline=self.timeline(task_id=ident),
                    file_revisions=self.file_revisions(ident),
                    branches=self.branches(ident))

    @staticmethod
    def _mail_filter(graph):
        # 按当前连线重新核验旧信，避免历史任务状态和已撤销的授权继续产生角标。
        parts, args = [], []
        for kind, action in (('通知', 'notice'), ('跨画布来信', 'send')):
            ids = [r['id'] for r in graph['rooms']
                   if (kind != '跨画布来信' or r.get('portal'))
                   and relations.allowed(graph, r['id'], 'main', action)]
            if ids:
                parts.append("(kind=? AND room IN (" + ",".join("?" for _ in ids) + "))")
                args.extend([kind, *ids])
        return '(' + (' OR '.join(parts) or '0') + ')', args

    def unread(self, graph):
        where, args = self._mail_filter(graph)
        with self.open() as db:
            return db.execute('SELECT count(*) FROM inbox WHERE seen=0 AND ' + where, args).fetchone()[0]

    def inbox(self, graph, mark=None, *, clear=False, before=None):
        where, args = self._mail_filter(graph)
        names = {r['id']: r['name'] for r in graph['rooms']}
        with self.open() as db:
            if clear:
                require(type(before) in (float, int) and 0 < before <= time.time(), '请重新打开收件箱后确认清空')
                return db.execute('DELETE FROM inbox WHERE stamp<=? AND ' + where, [before, *args]).rowcount
            if mark == 'all':
                db.execute('UPDATE inbox SET seen=1 WHERE ' + where, args)
            elif mark:
                db.execute('UPDATE inbox SET seen=1 WHERE id=? AND ' + where, [mark, *args])
            db.row_factory = sqlite3.Row
            return [dict(r, sender=names[r['room']]) for r in db.execute(
                'SELECT * FROM inbox WHERE ' + where + ' ORDER BY seen,stamp DESC LIMIT 200', args)]
