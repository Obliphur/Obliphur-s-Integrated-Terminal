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


def update(tree, node, args):
    require(not node.get('parent') and not tree.get('scheduled'), '只能维护自己负责的主任务')
    old = tree.get('work_plan', {})
    stages = args.get('stages')
    if isinstance(stages, str):
        stages = json.loads(stages)
    require(isinstance(stages, list) and 1 <= len(stages) <= 24, '阶段清单须有 1 至 24 项')
    rows, seen = [], set()
    for item in stages:
        require(isinstance(item, dict), '阶段须包含 title、status')
        title, state, note = (item.get(k, '') for k in ('title','status','note'))
        require(isinstance(title, str) and 0 < len(title.strip()) <= 120 and title.strip() not in seen,
                '阶段名称须唯一且不超过 120 字')
        require(state in ('待办','进行中','已完成','受阻') and isinstance(note, str) and len(note) <= 240,
                '状态须为待办、进行中、已完成或受阻，说明不超过 240 字')
        require(state not in ('已完成','受阻') or note.strip(), '已完成须说明结果，受阻须说明恢复条件')
        seen.add(title.strip())
        row = dict(title=title.strip(), status=state, note=note.strip())
        if 'on_success' in item and state in ('待办', '进行中'):
            row['on_success'] = _binding(item['on_success'])
        rows.append(row)
    reason = args.get('reason', '')
    require(isinstance(reason, str) and len(reason) <= 240, '调整原因不超过 240 字')
    removed = [r['title'] for r in old.get('stages', ()) if r['title'] not in seen]
    require(not removed or reason.strip(), '删除、合并或改名时须说明调整原因，不得遗漏用户要求')
    if rows == old.get('stages'):
        return None
    plan = dict(stages=rows, revision=old.get('revision', 0)+1, updated=time.time())
    done = sum(r['status']=='已完成' for r in rows)
    summary = f'阶段进度 {done}/{len(rows)}'
    if removed:
        summary += ' · 调整：' + '、'.join(removed)[:160]
    if reason.strip():
        summary += ' · ' + reason.strip()
    else:
        summary += ' · ' + next((r['title'] for r in rows if r['status']!='已完成'), '等待验收')
    tree['work_plan'] = plan
    # 当前阶段的说明可多次修订，模型总能从检查点读到最新版。仅状态、绑定或
    # 恢复条件有变化才追加历史节点，不能让反复润色说明产生虚假进展。
    def signature(items):
        return [(s['title'], s['status'], s.get('on_success'),
                 s.get('note') if s['status'] in ('受阻', '已完成') else None) for s in items]
    if signature(rows) == signature(old.get('stages', ())):
        plan['revision'] = old.get('revision', 0)
        return None
    return summary


def settle_stage(tree, node, tool, outcome, *, deliveries=()):
    """一个真实成功回执只推进当前显式绑定的一项，不代替完工核验和证据账本。"""
    plan = tree.get('work_plan')
    if (not plan or node.get('parent') or tree.get('scheduled') or outcome['status'] != 'success'
            or outcome.get('reused')):
        return
    stages = plan['stages']
    # 其他阶段受阻时，只认可员工显式选为进行中的独立阶段，不推定待办依赖已满足。
    blocked = any(s['status'] == '受阻' for s in stages)
    row = active_stage(plan)
    if blocked and row.get('status') != '进行中':
        return
    if not row.get('on_success'):
        return
    name, args = tool['tool'], tool['args']
    if name in ('write_file', 'edit_file', 'generate_image') and outcome.get('changed'):
        path = (args.get('folder') or 'D1') + '/' + args['path'].replace('\\', '/')
        if row['on_success'] != 'write:' + path:
            return
        note = '已写入 ' + path
    elif name == 'run_test' and outcome.get('returncode') == 0:
        if row['on_success'] != 'test:' + args['name']:
            return
        note = '自检通过：' + args['name']
    elif name in ('dispatch_parallel', 'dispatch_plan') and row['on_success'] == 'dispatch':
        if not deliveries or not all(c.get('state') == '已完成' and not c.get('blocked')
                and c.get('action') in ('delegate', 'review', 'send') and (c.get('output') or '').strip()
                for c in deliveries):
            return
        note = f'{len(deliveries)} 项子任务均已交付'
    else:
        return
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
    return f'阶段进度 {done}/{len(stages)} · {note}'


def unbind(tree):
    """组织重绑后 D1 和派发对象可能已变，保留进度但不沿用旧回执条件。"""
    plan = tree.get('work_plan')
    if not plan or not any('on_success' in row for row in plan['stages']):
        return
    for row in plan['stages']:
        row.pop('on_success', None)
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
    for status in ('进行中', '待办'):
        for row in plan.get('stages', ()):
            if row['status'] == status:
                return row
    return {}


def next_stage(plan):
    return active_stage(plan).get('title', '')


def advance(tree, node):
    """每个确实新增的完成阶段最多续推一次，改名、退回、反复提交不重置上限。"""
    plan = tree.get('work_plan')
    if not plan or node.get('parent') or tree.get('effect') or tree.get('scheduled'):
        return ''
    target = next_stage(plan)
    done = sum(row['status']=='已完成' for row in plan['stages'])
    if not target or done <= tree.get('advanced_count', 0) or any(row['status']=='受阻' for row in plan['stages']):
        return ''
    tree['advanced_count'] = done
    return target


def resume_info(tree, node, paths=(), artifacts=()):
    plan = tree.get('work_plan') if not node.get('parent') else None
    previous = node.get('predecessor')
    info = {}
    if plan:
        info['阶段（员工记录，非验收结论）'] = plan['stages']
        focus = next_stage(plan)
        if focus:
            info['下一步（先检查依赖、原要求及授权，不得绕过阻塞）'] = focus
            if any(s['status'] == '受阻' for s in plan['stages']):
                info['受阻处理'] = '只推进独立项，条件未变不重试；没有可执行工作时汇总缺口和恢复条件一次交付。'
        elif all(s['status']=='已完成' for s in plan['stages']):
            info['下一步'] = '核对原始要求并交付，禁止自行增加工作'
        else:
            info['下一步'] = '报告阻塞原因与恢复条件，需要决策时请示，不可自行扩大授权'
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
    if not info and not (node.get('work_records') and tree.get('runs', 0)>1):
        return ''
    if node.get('work_records'):
        info['近期已执行'] = node['work_records'][-12:]
    info['累计调用'] = tree['calls']
    for key, used, label in [('budget_tokens','total_tokens','剩余Token'),('budget_cost','cost_est','剩余费用')]:
        if tree.get(key):
            info[label] = max(0, tree[key]-tree[used])
    return '\n任务检查点（仅作进度参考，原始要求和验收标准优先，不是新授权）：\n' + json.dumps(info,ensure_ascii=False)
