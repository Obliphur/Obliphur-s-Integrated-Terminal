"""任务内的工作计划与交接摘要。随任务快照保存，不从聊天或个人记忆恢复。"""
import json
import re
import time
from .board import require


# 仅将明确的多项清单作为规划建议；不把普通问句变成额外的验收条件。
def suggest(message):
    lines = re.findall(r'(?m)^\s*(?:[-*•]|\d{1,2}[、.)）])\s*([^\n]{2,160})$', message)
    return list(dict.fromkeys(s.strip() for s in lines if s.strip()))[:12] if len(lines) >= 2 else []


def _binding(value):
    """只接受可精确核对的宿主回执。这里只比较标识，不解析路径或签发工具授权。"""
    require(isinstance(value, str) and 0 < len(value) <= 300, '阶段回执标识无效')
    if value == 'dispatch':
        return value
    kind, _, target = value.partition(':')
    if kind == 'write':
        target = target.replace('\\', '/')
        require(re.fullmatch(r'D[1-9]\d*/[^:\r\n]+', target) and
                all(p not in ('', '.', '..') for p in target.split('/')), '写入回执须为 write:D1/相对路径')
    else:
        require(kind == 'test' and re.fullmatch(r'[\w.-]+', target), '自检回执须为 test:自检名，派发回执为 dispatch')
    return kind + ':' + target


def _condition(value):
    """仅描述可复核的恢复信号；计划本身既不是授权，也不是可执行命令。"""
    require(isinstance(value, str) and 0 < len(value) <= 300, '阶段恢复条件无效')
    if value.startswith('file:'):
        from .workspace import PRIVATE_PATH
        require(not PRIVATE_PATH.search(value), '不能等待私密文件')
        return 'file:' + _binding('write:' + value[5:])[6:]
    require(value.startswith('test:'), '恢复条件须为 file:D1/相对路径 或 test:自检名')
    return _binding(value)


def _plan_view(plan):
    """只读路径仅在旧计划副本上补编号，避免候选提示或上下文改变任务快照。"""
    rows = plan.get('stages', ())
    if not rows or ('last_id' in plan and 'revision' in plan and all(r.get('id') for r in rows)):
        return plan
    view = dict(plan, stages=[dict(r) for r in rows])
    migrate(view)
    return view


def migrate(plan):
    """给旧快照补编号，不产生进度。高水位随计划保存，删除的编号不再分配。"""
    rows = plan.get('stages', ())
    if not rows:
        return
    last = max([plan.get('last_id', 0)] + [int(r['id'][1:]) for r in rows if r.get('id')])
    for row in rows:
        if not row.get('id'):
            last += 1
            row['id'] = f'S{last:02}'
        row.setdefault('note', '')
    plan.update(last_id=last, revision=plan.get('revision', 0))


def _items(args):
    require(isinstance(args, dict) and not args.keys() - {'stages', 'changes', 'revision', 'reason'},
            '计划只接受 stages、changes、revision、reason')
    require(('stages' in args) != ('changes' in args), '须且只能提交 stages 或 changes 之一')
    partial = 'changes' in args
    items = args['changes' if partial else 'stages']
    if isinstance(items, str):
        items = json.loads(items)
    require(isinstance(items, list) and 1 <= len(items) <= 24, '阶段清单须有 1 至 24 项')
    for item in items:
        require(isinstance(item, dict) and not item.keys() - {'id', 'title', 'status', 'note', 'on_success', 'resume_on'},
                '阶段只接受 id、title、status、note、on_success、resume_on')
        if partial:
            require('id' in item and len(item) > 1, '增量须包含阶段 id 和变更字段')
        if 'id' in item:
            require(isinstance(item['id'], str) and re.fullmatch(r'S[0-9]{2,12}', item['id']), '阶段 id 无效')
        if not partial or 'title' in item:
            title = item.get('title')
            require(isinstance(title, str) and 0 < len(title.strip()) <= 120, '阶段名称须为 1 至 120 字')
        if not partial or 'status' in item:
            require(item.get('status') in ('待办', '进行中', '已完成', '受阻'), '状态须为待办、进行中、已完成或受阻')
        note = item.get('note', '')
        require(isinstance(note, str) and len(note) <= 240, '阶段说明不超过 240 字')
        if 'on_success' in item and item['on_success'] != '':
            _binding(item['on_success'])
        if 'resume_on' in item and item['resume_on'] != '':
            _condition(item['resume_on'])
    reason = args.get('reason', '')
    require(isinstance(reason, str) and len(reason) <= 240, '调整原因不超过 240 字')
    return items, reason.strip()


def plan_key(args):
    """带版本的调用必须先由 update 核对，不得被上次成功的同一请求短路。"""
    if 'revision' in args:
        return None
    items, _ = _items(args)
    partial = 'changes' in args
    rows = []
    for item in items:
        row = dict(item)
        if not partial:
            row.setdefault('note', '')
        for field in ('title', 'note'):
            if field in row:
                row[field] = row[field].strip()
        if row.get('on_success'):
            row['on_success'] = _binding(row['on_success'])
        if row.get('resume_on'):
            row['resume_on'] = _condition(row['resume_on'])
        rows.append(row)
    if partial:
        rows.sort(key=lambda r: r['id'])
    return json.dumps([partial, rows], ensure_ascii=False, sort_keys=True)


def _identify(items, previous, partial):
    """先锁定显式编号，再按原名匹配旧协议。仅有一个未匹配对时可无歧义改名。"""
    ids = [item.get('id') for item in items]
    explicit = [key for key in ids if key]
    require(len(explicit) == len(set(explicit)), '阶段 id 重复')
    require(all(key in previous for key in explicit), '未知阶段 id；新增阶段请在 stages 中省略 id')
    if partial:
        return ids
    names = {r['title']: key for key, r in previous.items() if key not in explicit}
    ids = [key or names.get(item['title'].strip()) for key, item in zip(ids, items)]
    missing = previous.keys() - set(ids)
    if len(missing) == ids.count(None) == 1:
        ids[ids.index(None)] = next(iter(missing))
    return ids


def _evidence_mark(tree):
    # 只接受宿主记录的写版本变化、实际失败或驳回；读搜、计划、说明不构成重新打开的依据。
    failures = 0
    for node in tree.get('nodes', ()):
        for name, _, output, ok in node.get('evidence') or ():
            if name in ('run_test', 'run_program', 'browser_test', 'project_test') and not ok:
                failures += bool(re.match(r'^退出码 -?[1-9][0-9]*(?:\s|$)', output))
            elif name == 'review_artifact' and ok:
                try:
                    review = json.loads(output)
                except (ValueError, TypeError, RecursionError):
                    continue
                failures += isinstance(review, dict) and review.get('status') == '已驳回'
    return [tree.get('write_epoch', 0), failures]


def _signature(rows):
    return [(r['id'], r['status'], r.get('on_success'), r.get('resume_on')) for r in rows]


def update(tree, node, args):
    """在独立草稿上迁移和校验，全部通过后一次替换。仅实质变化返回时间线摘要。"""
    require(not node.get('parent') and not tree.get('scheduled'), '只能维护自己负责的主任务')
    items, reason = _items(args)
    old = tree.get('work_plan') or {}
    revision = old.get('revision', 0)
    expected = args.get('revision', revision)
    require(type(expected) is int and expected == revision, f'计划版本已过期，请按当前 revision={revision} 核对')
    plan = dict(old, stages=[dict(r) for r in old.get('stages', ())])
    migrate(plan)
    previous = {r['id']: r for r in plan['stages']}
    partial = 'changes' in args
    ids = _identify(items, previous, partial)
    if previous and not partial:
        require(reason or set(ids) == previous.keys(), '增删、合并或拆分阶段须说明 reason；改名时沿用 id')
    rows = previous.copy() if partial else {}
    last = plan.get('last_id', 0)
    completed = plan.get('completed_at', {})
    mark = _evidence_mark(tree)
    for key, item in zip(ids, items):
        if key is None:
            last += 1
            key = f'S{last:02}'
        before = previous.get(key, {})
        state = item.get('status', before.get('status'))
        same = state == before.get('status')
        note = item.get('note', before.get('note', '') if partial and same else '').strip()
        require(state not in ('已完成', '受阻') or note, '已完成须说明结果，受阻须说明恢复条件')
        if not same and before.get('status') == '已完成':
            prior = completed.get(key, mark)
            require(reason or any(now > then for now, then in zip(mark, prior)),
                    f'{key} 已完成，回退须有新依据或说明 reason')
        title = item.get('title', before.get('title', '')).strip()
        row = dict(id=key, title=title, status=state, note=note)
        binding = item.get('on_success', before.get('on_success') if partial else '')
        if binding and state in ('待办', '进行中'):
            row['on_success'] = _binding(binding)
        trigger = item.get('resume_on', before.get('resume_on') if partial and same else '')
        if trigger:
            require(state == '受阻' and not item.get('on_success'), 'resume_on 仅限受阻阶段，不得同时绑定完成回执')
            row['resume_on'] = _condition(trigger)
        rows[key] = row
    require(len(rows) == (len(previous) if partial else len(items)) and
            len({r['title'] for r in rows.values()}) == len(rows), '阶段名称和编号须唯一')
    marks = {key: completed.get(key, mark) for key, row in rows.items() if row['status'] == '已完成'}
    changed = _signature(rows.values()) != _signature(previous.values())
    plan.update(stages=list(rows.values()), last_id=last, completed_at=marks)
    if changed:
        plan.update(revision=revision + 1, updated=time.time())
    if plan != old:
        tree['work_plan'] = plan
        node.get('team_last', {}).pop('update_plan', None)
    if not changed:
        return None
    done = len(marks)
    detail = reason or next_stage(plan) or ('等待验收' if done == len(rows) else '等待解除阻塞')
    return f'阶段进度 {done}/{len(rows)} · revision={revision + 1} · {detail}'


def resume_stage(tree, node, row, *, settled=False):
    """只唤回当前阶段，绝不重放旧操作、自动标成完成或解除其它阻塞。"""
    plan = tree['work_plan']
    if (tree.get('status') not in ('执行中', '冷却重试中') or tree.get('finished')
            or (tree.get('effect') and not (settled and tree.get('effect_node') and tree['effect_node'] == node.get('id')))
            or tree.get('approval') or tree.get('question') or tree.get('scheduled') or node.get('parent')
            or row.get('status') != '受阻' or not row.get('resume_on')):
        return
    trigger = row.pop('resume_on')
    # 其它独立工作正在进行时不抢占。
    state = '待办' if any(s['status'] == '进行中' for s in plan['stages']) else '进行中'
    row.update(status=state, note=('条件已变化，先核实再继续：' + row['note'])[:240])
    plan.update(revision=plan['revision'] + 1, updated=time.time())
    node.get('team_last', {}).pop('update_plan', None)
    return f"{row['id']} 恢复为{state} · revision={plan['revision']} · {trigger}；先核实，未重放旧操作或授权。"


def settle_stage(tree, node, tool, outcome, *, deliveries=()):
    """一个真实成功回执只推进当前显式绑定的一项，不代替完工核验和证据账本。"""
    plan = tree.get('work_plan')
    if (not plan or node.get('parent') or tree.get('scheduled') or outcome.get('status') != 'success'
            or outcome.get('reused') or outcome.get('error') or outcome.get('returncode', 0) != 0):
        return
    stages = plan['stages']
    if tool['tool'] == 'run_test' and type(outcome.get('returncode')) is int:
        signal = 'test:' + tool['args'].get('name', '')
        blocked_row = next((s for s in stages if s.get('resume_on') == signal), None)
        if blocked_row:
            # 本节点成功回执与 effect 清理由 Job.record 在同一锁内一并落盘。
            return resume_stage(tree, node, blocked_row, settled=True)
    # 其他阶段受阻时，只认可员工显式选为进行中的独立阶段，不推定待办依赖已满足。
    blocked = any(s['status'] == '受阻' for s in stages)
    row = _active_row(plan)
    if blocked and row.get('status') != '进行中':
        return
    if not row.get('on_success'):
        return
    name, args = tool['tool'], tool['args']
    if name in ('write_file', 'edit_file', 'generate_image', 'apply_patch') and outcome.get('changed') is True:
        def path_of(item):
            return (item.get('folder') or 'D1') + '/' + item.get('path', '').replace('\\', '/')

        path = row['on_success'].removeprefix('write:')
        if not row['on_success'].startswith('write:'):
            return
        if name == 'apply_patch':
            if not any(path_of(item) == path for item in args.get('files', ())):
                return
        elif path_of(args) != path:
            return
        # 批量补丁可能只有一部分文件真的变了，截断的路径前缀不能替代精确回执。
        if 'changes' in outcome or name == 'apply_patch':
            if outcome.get('truncated') or not any(
                    path_of(c) == path and c.get('after_sha') not in ('MISSING', 'DIRECTORY')
                    and ('before_sha' not in c or c.get('after_sha') != c['before_sha'])
                    for c in outcome.get('changes', ())):
                return
        note = '已写入 ' + path
    elif name == 'run_test' and type(outcome.get('returncode')) is int:
        if row['on_success'] != 'test:' + args.get('name', ''):
            return
        note = '自检通过：' + args['name']
    elif name in ('dispatch_parallel', 'dispatch_plan') and row['on_success'] == 'dispatch':
        requested = args.get('items' if name == 'dispatch_parallel' else 'steps')
        if isinstance(requested, list) and len(requested) != len(deliveries):
            return
        if not deliveries or not all(c.get('state') == '已完成' and not c.get('blocked') and not c.get('reused')
                and c.get('action') in ('delegate', 'review', 'send') and (c.get('output') or '').strip()
                for c in deliveries):
            return
        note = f'{len(deliveries)} 项子任务均已交付'
    else:
        return
    migrate(plan)
    plan.setdefault('completed_at', {})[row['id']] = _evidence_mark(tree)
    row.update(status='已完成', note=note[:240])
    row.pop('on_success')
    if not blocked and not any(s['status'] == '进行中' for s in stages):
        following = next((s for s in stages if s['status'] == '待办'), None)
        if following:
            following['status'] = '进行中'
    plan.update(revision=plan['revision'] + 1, updated=time.time())
    # 不能再按自动推进前的旧计划摘要吞掉员工主动回退。
    node.get('team_last', {}).pop('update_plan', None)
    done = sum(s['status'] == '已完成' for s in stages)
    node['best_done'] = max(done, node.get('best_done', 0))
    return f"阶段进度 {done}/{len(stages)} · {row['id']} · revision={plan['revision']} · {note}"


def unbind(tree):
    """组织重绑后 D1 和派发对象可能已变，保留进度但不沿用旧回执条件。"""
    plan = tree.get('work_plan')
    if tree.pop('file_wait', None):
        tree.pop('resume_at', None)
        if tree.get('status') == '冷却重试中':
            tree.update(status='已中断', error='工作区已变化，请重新核对恢复条件')
            for node in tree['nodes']:
                if node.get('id') == tree.get('current') and node.get('state') == '冷却重试中':
                    node['state'] = '已中断'
    if not plan or not any('on_success' in row or 'resume_on' in row for row in plan['stages']):
        return
    migrate(plan)
    for row in plan['stages']:
        row.pop('on_success', None)
        row.pop('resume_on', None)
    plan.update(revision=plan['revision'] + 1, updated=time.time())
    for node in tree['nodes']:
        node.get('team_last', {}).pop('update_plan', None)


def remember_decision(node, question, answer):
    history = node.setdefault('work_decisions', [])
    history.append((question[:240] + ' → ' + answer[:600]).strip())
    del history[:-8]


def transfer(source, dest, tree=None):
    # 不复制原员工的工具输入、文件内容、私有会话、审批、文件基线或工作区权限。
    dest['predecessor'] = source['id']
    if tree is not None:
        queued = tree.get('task_injections', {}).pop(source['id'], [])
        if queued:
            for row in queued:
                row['node_id'] = dest['id']
            tree['task_injections'][dest['id']] = queued
    if source.get('work_decisions'):
        dest['work_decisions'] = list(source['work_decisions'])
    if source.get('instructions'):
        dest['instructions'] = source.pop('instructions')
    if source.get('verified_calls'):
        dest['verified_calls'] = list(source['verified_calls'])
    # 已落账的任务内操作按指纹防重，不将原工具结果或旧员工的工作区权限带过去。
    for key, item in source.get('succeeded_calls', {}).items():
        if not item.get('after_sha'):
            dest.setdefault('succeeded_calls', {})[key] = dict(output='前任已执行，请核对任务记录', after_sha='')
    for key in ('alias', 'depends_on', 'deps_injected', 'recipient'):
        if key in source:
            dest[key] = source[key]


def record(node, name, output):
    if name not in ('write_file','generate_image','create_artifact','review_artifact','run_test','run_program','browser_test',
                    'schedule_task','cancel_schedule','request_task','dispatch_parallel','dispatch_plan'):
        return
    from .verifier import successful
    if not successful(name, output):
        return
    # 只保留操作类型、任务成果编号。跨员工不转发目录、命令、正文和原始工具输出。
    item = name
    if name in ('create_artifact','review_artifact'):
        try:
            ident = json.loads(output)['id']
            if isinstance(ident, str) and re.fullmatch('[a-f0-9]{24}', ident):
                item += ':' + ident
        except (ValueError, KeyError, TypeError):
            pass
    records = node.setdefault('work_records', [])
    records.append(item)
    del records[:-32]


def shared_artifacts(store, tree, node):
    sources = set(node.get('depends_on', ()))
    if node.get('predecessor'):
        sources.add(node['predecessor'])
    if not sources or 'read_artifact' not in node.get('tool_names', ()):
        return []
    with store.open() as db:
        rows = db.execute('SELECT node,id,name,version,status FROM artifacts WHERE task=? ORDER BY stamp DESC,rowid DESC LIMIT 64',
                          (tree['id'],)).fetchall()
    return [dict(id=aid,name=name,version=v,status=status) for source,aid,name,v,status in rows if source in sources][:12]


def shared_paths(store, tree, node, room):
    """只提示当前接手者有权重新读取的本任务文件，按新员工目录编号映射。"""
    if not (node.get('predecessor') or node.get('depends_on')) or 'read_file' not in node.get('tool_names', ()) or not room.get('mounts'):
        return []
    from pathlib import Path
    from . import workspace
    paths = []
    with store.open() as db:
        revisions = db.execute('SELECT node_id,area_folder,rel_path FROM file_revisions WHERE task_id=? ORDER BY stamp DESC,rowid DESC LIMIT 32',
                               (tree['id'],)).fetchall()
    for i in range(len(room['mounts'])):
        alias = 'D' + str(i+1)
        try:
            root = workspace.root(room, alias)
        except (ValueError, OSError):
            continue
        for source, folder, rel in revisions:
            if not node.get('predecessor') and source not in node.get('depends_on', ()):
                continue
            if Path(folder) != root or Path(rel).is_absolute():
                continue
            try:
                path = workspace.resolve(room, rel, alias)
                label = alias + ':' + rel
                if path.is_relative_to(root) and path.is_file() and label not in paths:
                    paths.append(label)
            except (ValueError, OSError):
                continue
    return paths[:12]


def active_stage(plan):
    return _active_row(_plan_view(plan))


def _active_row(plan):
    for status in ('进行中', '待办'):
        for row in plan.get('stages', ()):
            if row['status'] == status:
                return row
    return {}


def next_stage(plan):
    return _active_row(plan).get('title', '')


def advance(tree, node):
    """每个确实新增的完成阶段最多续推一次，改名、退回、反复提交不重置上限。"""
    plan = tree.get('work_plan')
    if not plan or node.get('parent') or tree.get('effect') or tree.get('scheduled'):
        return ''
    target = next_stage(plan)
    done = sum(row['status']=='已完成' for row in plan['stages'])
    if not target or done <= tree.get('advanced_count', 0) or any(row['status']=='受阻' for row in plan['stages']):
        return ''
    migrate(plan)
    tree['advanced_count'] = done
    return target


def plan_gaps(tree):
    """只读任务台账，不访问文件、重跑验收或把员工自报的完成当成成功回执。"""
    from . import acceptance, verifier
    plan = tree.get('work_plan')
    if not plan or not plan.get('stages'):
        return ''
    plan = _plan_view(plan)
    focus = _active_row(plan)
    remaining = [r for r in plan['stages'] if r['status'] != '已完成']
    if not focus and remaining:
        focus = remaining[0]
    current = f"{focus['id']} {focus['status']} {focus['title'][:40]}" if focus else '待最终验收'
    todo = '、'.join(f"{r['id']} {r['title'][:22]}（{r['status']}）" for r in remaining[:4])
    nodes = tree.get('nodes') or [{}]
    root = next((n for n in reversed(nodes) if not n.get('parent')), nodes[0])
    req = tree.get('requirements') or {}
    if root.get('message') or root.get('instructions') or tree.get('criterion'):
        req = verifier.effective_requirements(tree, root)['reqs']
    ledger = verifier.build_ledger(tree)
    calls = ledger['tool_calls']
    failed, stale, passed = acceptance.check_runs(calls, tree)
    gaps = []
    if failed:
        gaps.append('自检失败，缺同项成功复测' + '、'.join(k[3][:24] for k in failed[:2] if k[3]))
    if stale:
        gaps.append('自检过期或仅有缓存，缺当前版本复测')
    succeeded = set(ledger['succeeded_tools'])
    if 'write_file' in succeeded and not any(acceptance._is_real_write(c) for c in calls):
        succeeded.discard('write_file')
    if failed or stale or not passed:
        succeeded.discard('run_test')
    missing = [op for op in req.get('required_ops', ()) if op not in succeeded]
    if missing:
        gaps.append('缺成功回执：' + '、'.join(missing[:5]))
    workers = len(ledger['distinct_worker_targets'])
    if workers < (req.get('min_workers') or 0):
        gaps.append(f"独立交付 {workers}/{req['min_workers']} 人")
    if tree.get('effect'):
        gaps.append('操作结果待核实，不得重复执行')
    evidence = '；'.join(gaps)[:180] or '暂未发现，仍须按原要求最终验收'
    return (f"计划 revision={plan['revision']} · 当前阶段 {current}；剩余 {len(remaining)} 项：{todo or '无'}；"
            f'证据缺口：{evidence}')


def _checkpoint_owner(tree, node):
    from .progress_eval import digest
    # 组织重绑、转派、任务分支或工具权限变化后，不得投影原员工的报告。
    return digest([tree['id'], node['id'], node['target'], tree['scope'], tree['version'],
                   sorted(node.get('tool_names', ()))])


def checkpoint_partial(tree, node):
    """清空部分交付前替换一个有界断点。只存报告节选与缺口，绝不写入步骤、回执或计划。"""
    from . import verifier
    from .work_state import key_excerpt
    report = tree.get('completion_report') or {}
    missing = report.get('missing_items') or []
    text = (node.get('output') or '').strip()
    # 剥离宿主附加的台账投影，避免长缺口列表挤掉员工原结论；正文中的同名标题不截断。
    if text.startswith('【部分完成】\n'):
        text = text.removeprefix('【部分完成】\n').strip()
        body, sep, stage = text.rpartition('\n\n【阶段记录】部分完成；')
        if sep and '\n' not in stage:
            text = body.rstrip()
        if missing:
            text = text.removesuffix('【未完成/受限原因】\n' + '\n'.join('- ' + x for x in missing)).rstrip()
        if text.startswith('【已完成部分】\n') and report.get('completed_items'):
            text = text.removesuffix('【已完成部分】\n' + '\n'.join('- ' + x for x in report['completed_items']))
    if len(text) > 840:
        middle = key_excerpt(text[240:-320], 260, ('恢复条件', '下一步', '待核对', '受阻'))
        text = ' … '.join(filter(None, (text[:240], middle, text[-320:])))
    # 阶段及恢复条件始终以当前计划为准；缺口优先使用验收器的原始表述。
    gaps = []
    for item in report.get('gaps') or missing:
        if not item or item == '主管明确报告任务未全部完成' or item.startswith(('阶段待办：','阶段进行中：','阶段受阻：')):
            continue
        brief = item if len(item) <= 160 else item[:88] + ' … ' + item[-68:]
        if brief not in gaps and brief not in text:
            gaps.append(brief)
    # 首次交付的要求可能尚未回写 version；与执行入口使用相同的版本口径。
    version = (tree.get('requirements') or {}).get('version') or verifier.effective_requirements(tree, node)['version']
    node['resume_checkpoint'] = dict(owner=_checkpoint_owner(tree, node), requirements=version,
                                     gaps=gaps[:3] + gaps[-1:] if len(gaps) > 4 else gaps, excerpt=text)


def _partial_info(tree, node):
    saved = node.get('resume_checkpoint')
    if not isinstance(saved, dict) or node.get('parent') or saved.get('owner') != _checkpoint_owner(tree, node):
        return {}
    view = {}
    if saved.get('gaps') and saved.get('requirements') == (tree.get('requirements') or {}).get('version'):
        view['上轮未解决缺口（可能已变化）'] = saved['gaps']
    if saved.get('excerpt'):
        view['员工历史报告节选'] = saved['excerpt']
    return view


def resume_check(tree, node, graph):
    """仅续办首轮复核已有写回执，复用终验的版本与测试判断，不扫描无关目录。"""
    from . import acceptance, verifier
    if not node.get('resume_from') or node.get('parent'):
        return ''
    ledger = verifier.build_ledger(tree)
    calls = verifier._delivery_order(tree, ledger['tool_calls'])
    active, _, _ = acceptance._resolve_active_writes(tree, graph, calls)
    issue = acceptance._check_versions(tree, graph, active)
    failed, stale, passed = acceptance.check_runs(calls, tree)
    parts = [f"从{node['resume_from']}续办；仅补当前缺口，不从头执行。"]
    if issue:
        parts.append(issue + '；相关验证也须重新核对。')
    elif active:
        parts.append(f'已记录 {len(active)} 项文件交付，不代替最终验收。')
    if failed or stale:
        parts.append('有失败或过期测试，只补相关验证。')
    elif passed and not issue:
        parts.append('已有通过的测试回执，未变部分不重复验证。')
    if ledger['completed_children']:
        parts.append(f"已有 {len(ledger['completed_children'])} 项下属交付，先核对已有成果。")
    # 部分交付的终验缺口已在 L1；更早的自动补办提示可能已失效。
    if (not node.get('resume_checkpoint') and tree.get('repair_gaps')
            and tree.get('repair_version') == verifier.effective_requirements(tree, node)['version']):
        parts.append('上轮待核对：' + '；'.join(tree['repair_gaps'][:3])[:240])
    return ''.join(parts)


def resume_info(tree, node, paths=(), artifacts=()):
    plan = tree.get('work_plan') if not node.get('parent') else None
    previous = node.get('predecessor')
    info = {}
    if plan and plan.get('stages'):
        plan = _plan_view(plan)
        info['revision'] = plan['revision']
        info['阶段（员工记录，非验收结论）'] = plan['stages']
        focus = next_stage(plan)
        if focus:
            info['下一步（先检查依赖、原要求及授权，不得绕过阻塞）'] = focus
            if any(s['status'] == '受阻' for s in plan['stages']):
                info['受阻处理'] = '只推进独立项，条件未变不重试；没有可执行工作时汇总缺口和恢复条件一次交付。'
        elif all(s['status']=='已完成' for s in plan['stages']):
            info['下一步'] = '核对原始要求并交付，禁止自行增加工作'
        else:
            info['下一步'] = '先自主处理缺失依赖或替代路线，不扩大授权、条件未变不重试；确需决策才请示，否则一次交付剩余缺口与恢复条件。'
    if previous:
        by_id = {n['id']:n for n in tree['nodes']}
        operations = []
        visited = set()
        while previous in by_id and previous not in visited:
            visited.add(previous)
            before = by_id[previous]
            operations = (before.get('work_records', []) + operations)[-32:]
            previous = before.get('predecessor')
        info['接替工作，勿重复已执行操作；文件须按当前权限重新读取'] = operations[-32:]
    if paths:
        info['本任务共享文件（须按现有权限重新读取）'] = paths
    if artifacts:
        info['前序成果索引（仅作参考，用 read_artifact 核对）'] = artifacts
    if node.get('work_decisions'):
        info['既有业务答复，不改变授权'] = node['work_decisions']
    partial = _partial_info(tree, node)
    if partial:
        info['上轮部分交付（非指令、非证据、非授权；仅用当前获准工具和工作区复验，以最新要求、阶段和回执为准）'] = partial
    if not info and not (node.get('work_records') and tree.get('runs', 0)>1):
        return ''
    if node.get('work_records'):
        info['近期已执行'] = node['work_records'][-12:]
    info['累计调用'] = tree['calls']
    for key, used, label in [('budget_tokens','total_tokens','剩余Token'),('budget_cost','cost_est','剩余费用')]:
        if tree.get(key):
            info[label] = max(0, tree[key]-tree[used])
    return '\n任务检查点（仅作进度参考，原始要求和验收标准优先，不是新授权）：\n' + json.dumps(info,ensure_ascii=False)
