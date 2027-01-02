"""P20 组织诊断、提案安全门与组织版本快照。"""
import copy
import hashlib
import json
import time
from collections import Counter, defaultdict
from . import areas, board, metrics, org_adjust, relations, tasks
from .board import require


def change_phase(n, phase, now):
    old = n.get('phase', '')
    if old and phase != old:
        elapsed = max(0, now - n.pop('phase_since'))
        n['phase_seconds'] = n.get('phase_seconds', 0) + elapsed
        if old != 'work':
            waits = n.setdefault('wait_seconds', {})
            waits[old] = waits.get(old, 0) + elapsed
        del n['phase']
    if phase and phase != old:
        n.update(phase=phase, phase_since=now)


def task_clock(tree, now, *, restart=False):
    """按任务结算一份状态时长。恢复时只沿用上次落盘前确认的运行时长。"""
    clock = tree.setdefault('task_clock', {})
    if not clock and 'created' in tree and not tree.get('rev'):
        clock.update(state='排队中', stamp=tree['created'])
    previous = clock.get('state')
    if previous:
        elapsed = max(0, now - clock['stamp'])
        if restart and previous == '执行中':
            previous = '离线间隔'
        clock[previous] = clock.get(previous, 0) + elapsed
    clock.update(state='' if tree.get('finished') else ('已暂停' if tree.get('_clock_paused') else tree['status']),
                 stamp=now)


def record_phases(tree, now):
    """随任务检查点累计节点耗时；暂停、确认和冷却期间不计入下属等待。"""
    nodes = tree['nodes']
    queued = tree['status'] == '排队中' and not tree.get('finished')
    running = tree['status'] == '执行中' and not tree.get('_clock_paused') and not tree.get('finished')
    children = defaultdict(list)
    for child in nodes:
        if child.get('parent') and child['state'] not in ('已完成', '已接收', '已取消', '已改派', '已接管', '受阻'):
            children[child['parent']].append(child)
    for n in nodes:
        phase = ''
        if queued and n['id'] == tree['current']:
            phase = 'queue'
        elif running:
            if n.get('_session_wait'):
                phase = 'queue'
            elif n['state'] in ('等待子任务', '等待并行子任务') and children[n['id']]:
                phase = 'review' if any(c['action'] == 'review' for c in children[n['id']]) else 'sub'
            elif n['state'] in ('等待子任务', '等待并行子任务'):
                # 最后一个子节点已结算，交接、整理由主管负责。
                phase = 'work'
            elif n['state'] in ('待处理', '排队中', '执行中'):
                phase = 'work' if n['state'] == '执行中' or n['id'] == tree['current'] else 'queue'
        change_phase(n, phase, now)
        if not running and 'queued_at' in n:
            waits = n.setdefault('wait_seconds', {})
            waits['queue'] = waits.get('queue', 0) + max(0, now - n.pop('queued_at'))


def _grams(room):
    s = ''.join(room.get('memory', '').lower().split())
    return {s[i:i+2] for i in range(len(s)-1)} if len(s) >= 4 else set()


def diagnose(store, graph, catalog_view, limit=20):
    """采用同一窗口的调用账本、任务和审核结果；不把新建岗位判为长期闲置。"""
    limit = min(100, max(1, int(limit)))
    rooms = {r['id']: r for r in graph['rooms'] if r['id'] != 'main' and not r.get('portal')}
    stats = {k: Counter() for k in rooms}
    with store.open() as db:
        trees = [json.loads(row[0]) for row in db.execute(
            'SELECT snapshot FROM tasks ORDER BY updated DESC LIMIT ?', (limit,))]
        ledger = metrics.room_turn_ledger(db, trees)
        real_turn_rooms = {
            r[0] for r in db.execute("SELECT DISTINCT room_id FROM turns WHERE room_id<>''").fetchall()
        }
        reviews = db.execute('''SELECT room, reviewer, status FROM artifacts WHERE task IN
            (SELECT id FROM tasks ORDER BY updated DESC LIMIT ?)''', (limit,)).fetchall()
    for rid, reviewer_id, status in reviews:
        if rid in stats and status in ('已通过', '已交付', '已驳回'):
            stats[rid]['reviewed'] += 1
            stats[rid]['rejected'] += int(status == '已驳回')
        if reviewer_id in stats and status in ('已通过', '已交付', '已驳回'):
            stats[reviewer_id]['review_actions'] += 1
    premature, reviewers = set(), set()
    for t in trees:
        seen = set()
        for rid in t.get('org_snapshot', {}).get('rooms', {}):
            if rid in stats:
                stats[rid]['present'] += 1
        for n in t['nodes']:
            rid = n['target']
            if rid in stats:
                s = stats[rid]
                s['tasks'] += int(rid not in seen)
                seen.add(rid)
                s['nodes'] += 1
                s['failed'] += int(n['state'] in ('失败', '已中断', '超时'))
                s['repaired'] += int(not n.get('parent') and bool(t.get('verify_attempts')))
                s['roots'] += int(not n.get('parent'))
                s['duration'] += n.get('phase_seconds', 0)
                s.update(n.get('wait_seconds', {}))
            rows = ledger.get(n['id'])
            if rows:
                for row in rows:
                    actual_rid = row['room_id'] or rid
                    if actual_rid not in stats:
                        continue
                    target_s = stats[actual_rid]
                    for field in ('calls', 'duration_ms', 'in_tokens', 'out_tokens', 'cost_est', 'estimated_turns'):
                        target_s[field] += row[field]
            elif rid in stats:
                stats[rid]['calls'] += int(n.get('calls', 0))
            if rid not in stats:
                continue
            if n.get('action') == 'review':
                reviewers.add((n.get('source'), rid))
            if n.get('action') == 'send' and n.get('source') in rooms and (
                    t.get('verify_attempts') or t['status'] in ('部分完成', '失败') or n['state'] == '已接收'):
                premature.add((n['source'], rid))
    total_calls = sum(s['calls'] for s in stats.values())
    mean_cost = sum(s['cost_est'] for s in stats.values()) / max(1, total_calls)
    fit, idle, overlap, waits = [], [], [], []
    for rid, s in stats.items():
        meta = dict(room_id=rid, room=rooms[rid]['name'])
        count = s['calls']
        unit = s['cost_est'] / max(1, count)
        reject = metrics._rate(s['rejected'], s['reviewed'])
        repair = metrics._rate(s['repaired'], s['roots'])
        weak = ((s['reviewed'] >= 2 and reject >= 50) or (s['roots'] >= 2 and repair >= 40)
                or (s['nodes'] >= 2 and s['failed'] >= .4 * s['nodes']))
        costly = count >= 2 and unit > 1.5 * mean_cost
        fit.append(dict(**meta, calls=count, profile=rooms[rid]['profile'], rejection_rate=reject,
                        repair_rate=repair, avg_ms=round(s['duration_ms']/count) if count else None,
                        avg_cost=round(unit, 8), signal='匹配偏弱' if weak else '均费偏高' if costly else ''))
        if s['present'] >= 5 and not s['nodes'] and not s['reviewed'] and not s['review_actions'] and not s['calls'] and rid not in real_turn_rooms:
            idle.append(dict(**meta, reason='长期零调用', archive=True))
        elif s['present'] >= 5 and count <= max(1, total_calls * .05):
            idle.append(dict(**meta, reason='利用率偏低', archive=False))
        kinds = {k: round(s[k], 3) for k in ('queue', 'review', 'sub')}
        seconds = sum(kinds.values())
        if seconds:
            waits.append(dict(**meta, kinds=kinds, wait_seconds=round(seconds, 3),
                              avg_seconds=round(seconds/max(1, s['tasks']), 2),
                              wait_share=metrics._rate(seconds, max(seconds, s['duration']))))
    grams = {k: _grams(r) for k, r in rooms.items()}
    for a, b in graph['edges']:
        if grams.get(a) and grams.get(b):
            similarity = len(grams[a] & grams[b]) / len(grams[a] | grams[b])
            if similarity >= .75:
                overlap.append(dict(left=a, right=b, similarity=round(similarity*100)))
    waits.sort(key=lambda r: -r['wait_seconds'])
    return dict(window=limit, bottlenecks=waits, model_fit=fit, idle=idle, overlap=overlap,
                reviewers=sorted(reviewers), premature=sorted(premature), totals=dict(tasks=len(trees), rooms=len(rooms), calls=total_calls),
                sample=[(t['id'], t['rev']) for t in trees], org_snapshot=org_adjust.snapshot(graph),
                catalog_version=catalog_view.get('version', ''))


def _digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def proposal(diagnosis, graph, catalog_view):
    rooms = {r['id']: r for r in graph['rooms'] if r['id'] != 'main' and not r.get('portal')}
    profiles = {p['id']: p for p in graph['profiles'] + catalog_view.get('rows', []) if p.get('ready', True)}
    actions = []
    rates = graph.get('profile_limits', {})
    # 只有配置了输入、输出单价才能认为成本可比；未定价的备用也必须单独审批。
    def cheaper(candidate, current):
        a, b = rates.get(candidate, {}), rates.get(current, {})
        fields = ('input_price', 'output_price')
        return (all(k in a and k in b and a[k] <= b[k] for k in fields)
                and any(a[k] < b[k] for k in fields))

    def offer(kind, rid, title, reason, **params):
        item = dict(kind=kind, room_id=rid, title=title, reason=reason, **params)
        item['id'] = _digest(item)[:24]
        item['dangerous'] = kind in ('archive_room', 'switch_profile', 'split_room', 'authorize')
        actions.append(item)

    for r in diagnosis['idle']:
        if r['archive']:
            rid = r['room_id']
            offer('archive_room', rid, '归档 ' + r['room'], '长期零调用，删除画布员工及连线，保留历史')
    for r in diagnosis['model_fit']:
        rid, name = r['room_id'], r['room']
        room = rooms[rid]
        if not r['signal'] or room.get('paused'):
            continue
        backup = room.get('backup')
        alternatives = [p for p in profiles if p != room['profile'] and profiles[p]['provider'] != 'demo']
        if backup in profiles and backup != room['profile']:
            alternatives.insert(0, backup)
        candidate = next(iter(alternatives), '')
        if r['signal'] == '均费偏高':
            candidate = next((p for p in alternatives if cheaper(p, room['profile'])),
                             backup if backup in alternatives else '')
        if candidate and room.get('mode', 'controlled') == 'controlled':
            offer('switch_profile', rid, name + ' → ' + profiles[candidate]['name'],
                  r['signal'] + '，试用' + ('备用' if candidate == backup else '其他') + '配置，费用可能提高', profile=candidate)
        if r['signal'] == '匹配偏弱':
            rule = '交付前逐项核对要求，明确证据与缺项，向上级回复审核结论。'
            memory = (room.get('memory', '') + '\n' + rule).strip()
            if rule not in room.get('memory', '') and len(memory) <= 1000:
                offer('tune', rid, name + ' · 追加职责并始终回复', rule, memory=memory)
    for src, dst in diagnosis['premature']:
        review = any(k in rooms[dst]['name'] + rooms[dst].get('memory', '') for k in ('审', '核', '验收'))
        action = 'delegate' if rooms[src].get('delegate') and (not review or relations.allowed(graph, src, dst, 'review')) else 'review'
        if relations.allowed(graph, src, dst, 'send') and not relations.allowed(graph, src, dst, action):
            offer('authorize', src, rooms[src]['name'] + ' → ' + rooms[dst]['name'],
                  '消息可能早停，新增' + ('审核' if action == 'review' else '委派') + '授权', target=dst, action=action)
    split = set()
    for r in diagnosis['bottlenecks']:
        rid = r['room_id']
        for a, b in graph['edges']:
            if rid not in (a, b):
                continue
            other = b if rid == a else a
            if (r['kinds']['review'] and (rid, other) in diagnosis['reviewers'] and other in rooms
                    and relations.allowed(graph, rid, other, 'review')):
                src, dst, action = rid, other, 'review'
            elif r['kinds']['queue'] >= max(1, r['kinds']['review']) and relations.allowed(graph, other, rid, 'send'):
                src, dst = other, rid
                action = 'review' if other != 'main' and relations.allowed(graph, other, rid, 'review') else 'send'
            else:
                continue
            base = rooms[dst]
            name = base['name'][:35] + '·分流'
            if (dst in split or base['profile'] not in profiles or src != 'main' and src not in rooms
                    or base.get('paused') or len(graph['rooms']) >= 150 or len(graph['edges']) >= 600
                    or any(x['name'].casefold() == name.casefold() for x in graph['rooms'])):
                continue
            split.add(dst)
            offer('split_room', dst, '增设 ' + name, '接入 ' + ('main' if src == 'main' else rooms[src]['name']) +
                  (' 的审校连线' if action == 'review' else ' 的消息连线') + '，沿用模型，禁用文件权限',
                  parent=src, name=name, action=action)
    signature = _digest([graph, diagnosis, actions])
    return dict(actions=actions, signature=signature, revision=graph['revision'], org_version=graph.get('org_version', 0))


def _change(graph, item):
    rid, kind = item['room_id'], item['kind']
    updated = copy.deepcopy(graph)
    room = next(r for r in updated['rooms'] if r['id'] == rid)
    require(rid != 'main' and not room.get('portal'), '不可变更主管或外交官')
    if kind == 'split_room':
        actions = ['send', 'review'] if item['action'] == 'review' else ['send']
        updated, _ = org_adjust.add_room_to_graph(graph, dict(name=item['name'], parent_room=item['parent'],
            profile=room['profile'], memory=room.get('memory', ''), policy='always', actions=actions))
    elif kind == 'archive_room':
        updated['rooms'].remove(room)
        updated['edges'] = [e for e in updated['edges'] if rid not in e]
        updated['relations'] = [r for r in updated.get('relations', []) if rid not in (r['source'], r['target'])]
        for other in updated['rooms']:
            other.get('overrides', {}).pop(rid, None)
    elif kind == 'switch_profile':
        if room.get('backup') == item['profile']:
            room['backup'] = room['profile']
        room['profile'] = item['profile']
    elif kind == 'tune':
        room.update(policy='always', memory=item['memory'])
    elif kind == 'authorize':
        dst = item['target']
        rows = updated.setdefault('relations', [])
        # 首次配置白名单时保留两个方向原本有效的授权，避免反向权限被隐式清零。
        for a, b in ((dst, rid), (rid, dst)):
            rel = next((r for r in rows if (r['source'], r['target']) == (a, b)), None)
            if rel is None:
                rel = dict(source=a, target=b, actions=[k for k in relations.ACTIONS if relations.allowed(graph, a, b, k)])
                rows.append(rel)
            if a == rid:
                rel['actions'].append(item['action'])
        require(relations.allowed(updated, rid, dst, item['action']), '授权不生效')
    else:
        raise ValueError('不支持的组织提案')
    board.validate(updated)
    require(updated != graph, '提案已无变化')
    return updated


def _eligible(t, graph):
    root = t['nodes'][0]
    return ((t['finished'] or t['status'] in ('失败', '已中断')) and t['status'] != '已取消'
            and t.get('org_version', 0) < graph.get('org_version', 0)
            and root['source'] == 'main' and root['kind'] == 'normal' and not t.get('required_rooms')
            and not root.get('attachment_target') and not t.get('had_attachments')
            and any(r['id'] == root['target'] and r['profile'] and not r.get('paused') and not r.get('portal')
                    for r in graph['rooms']) and relations.allowed(graph, 'main', root['target'], 'send'))


def _report(desk, graph, limit):
    view = desk.catalog.view()
    result = diagnose(desk.tasks, graph, view, limit)
    item = proposal(result, graph, view)
    stamp = desk.catalog.stamp()
    require(view.get('version') == stamp, '配置正在更新，请重新体检')
    item['signature'] = _digest([desk.canvas_id, stamp, item['signature']])
    result['proposal'] = item
    return result


def report(desk, limit=20):
    graph = board.load(desk.folder)
    result = _report(desk, graph, limit)
    result['history'] = []
    result['pairs'] = []
    for t in reversed(desk.tasks.recent()):
        info = dict(id=t['id'], title=t['nodes'][0]['message'][:58], status=t['status'],
                    org_version=t.get('org_version', 0), rev=t['rev'])
        if _eligible(t, graph):
            result['history'].append(info)
        if t.get('org_baseline_rev'):
            result['pairs'].append(dict(info, before=t['branch_of']))
    return result


def _snapshot(graph):
    snap = org_adjust.snapshot(graph)
    snap.update(org_version=graph.get('org_version', 0), revision=graph['revision'])
    for r in graph['rooms']:
        snap['rooms'][r['id']].update(memory=r.get('memory', ''), policy=r.get('policy', 'silent'))
    return snap


def apply(desk, req, timer_targets=()):
    """客户端只选择一条提案，服务端重算并对实际差异二次核验。"""
    require(not set(req).intersection(('board', 'proposal', 'actions', 'dangerous', 'approval_required')),
            '请使用服务端生成的提案编号')
    graph = board.load(desk.folder)
    require(req.get('revision') == graph['revision'], '画布已变化，请重新体检')
    plan = _report(desk, graph, req.get('limit', 20))['proposal']
    require(req.get('signature') == plan['signature'], '配置或体检数据已变化，请重新体检')
    action = next((a for a in plan['actions'] if a['id'] == req.get('proposal_id')), None)
    require(action, '提案已失效')
    updated = _change(graph, action)
    old = {r['id']: r for r in graph['rooms']}
    new = {r['id']: r for r in updated['rooms']}
    removed = old.keys() - new.keys()
    require(not removed.intersection(timer_targets), '请先取消该岗位的定时任务')
    if removed:
        require(not any(n['target'] in removed for t in desk.tasks.recent() if not t['finished']
                        for n in t['nodes']), '该岗位仍有关联的未结束任务')
    access = areas.access(graph)
    expanded = any(rid not in access or level > access[rid][0] or not set(paths).issubset(access[rid][1])
                   for rid, (level, paths) in areas.access(updated).items())
    models = any(r.get(k) and r.get(k) != old.get(rid, {}).get(k) for rid, r in new.items()
                 for k in ('profile', 'backup'))
    if expanded or removed or models or action['dangerous']:
        require(req.get('confirm') is True, '请勾选确认组织授权、配置或删除变更')
    require(not expanded, '组织优化不能新增工作区权限')
    before = _snapshot(graph)
    version = before['org_version'] + 1
    after = _snapshot(dict(updated, org_version=version, revision=graph['revision'] + 1))
    with desk.tasks.open() as db:
        require(not db.execute("SELECT 1 FROM meetings WHERE status='执行中' LIMIT 1").fetchone(), '请等待会议结束')
        db.execute('INSERT INTO org_versions VALUES(?,?,?,?,?)', (version, time.time(), action['title'],
                   json.dumps(before, ensure_ascii=False), json.dumps(after, ensure_ascii=False)))
        # 画布自身再次校验 revision；保存失败时同步回滚版本记录。
        saved = board.update(desk.folder, updated, advance_org=True)
    return dict(board=saved, org_version=version, before=before, after=after)


def versions(store, limit=20):
    with store.open() as db:
        rows = db.execute('SELECT * FROM org_versions ORDER BY version DESC LIMIT ?',
                          (min(50, max(1, int(limit))),)).fetchall()
    return [dict(org_version=v, stamp=s, reason=r, snapshot=json.loads(x), after=json.loads(y))
            for v, s, r, x, y in rows]


def rerun(source, graph, version, req):
    require(req.get('revision') == graph['revision'] and req.get('rev') == source['rev'], '画布或任务已更新')
    require(_eligible(source, graph), '请选择优化前已结束且入口可用的历史任务')
    require(req.get('confirm') is True, '请确认重跑历史任务')
    tree = tasks.branch(source, graph, version, label='组织验收 v' + str(graph['org_version']))
    # 不把旧答案作为验收输入，不继承执行现场、授权、对话或旧成果。
    tree['nodes'][0]['steps'].clear()
    tree['nodes'][0]['lightweight'] = source['nodes'][0].get('lightweight', False)
    tree.update(org_baseline_rev=source['rev'], verify_attempts=0, completion_report=None,
                requirements=copy.deepcopy(source.get('requirements', {})))
    return tree
