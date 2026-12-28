"""任务内的工作计划与交接摘要。随任务快照保存，不从聊天或个人记忆恢复。"""
import json
import re
import time
from .board import require


# 仅将明确的多项清单作为规划建议；不把普通问句变成额外的验收条件。
def suggest(message):
    lines = re.findall(r'(?m)^\s*(?:[-*•]|\d{1,2}[、.)）])\s*([^\n]{2,160})$', message)
    return list(dict.fromkeys(s.strip() for s in lines if s.strip()))[:12] if len(lines) >= 2 else []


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
        rows.append(dict(title=title.strip(), status=state, note=note.strip()))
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
    return summary


def remember_decision(node, question, answer):
    history = node.setdefault('work_decisions', [])
    history.append((question[:240] + ' → ' + answer[:600]).strip())
    del history[:-8]


def transfer(source, dest):
    # 不复制原员工的工具输入、文件内容、私有会话、审批、文件基线或工作区权限。
    dest['predecessor'] = source['id']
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
    if name not in ('write_file','create_artifact','review_artifact','run_test','run_program',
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


def shared_paths(store, tree, node, room):
    """只提示当前接手者有权重新读取的本任务文件，按新员工目录编号映射。"""
    if not node.get('predecessor') or 'read_file' not in node.get('tool_names', ()) or not room.get('mounts'):
        return []
    from pathlib import Path
    from . import workspace
    paths = []
    revisions = store.file_revisions(tree['id'], limit=32)
    for i in range(len(room['mounts'])):
        alias = 'D' + str(i+1)
        try:
            root = workspace.root(room, alias)
        except (ValueError, OSError):
            continue
        for item in revisions:
            rel = item['rel_path']
            if Path(item['area_folder']) != root or Path(rel).is_absolute():
                continue
            try:
                path = workspace.resolve(room, rel, alias)
                label = alias + ':' + rel
                if path.is_relative_to(root) and path.is_file() and label not in paths:
                    paths.append(label)
            except (ValueError, OSError):
                continue
    return paths[:12]


def resume_info(tree, node, paths=()):
    plan = tree.get('work_plan') if not node.get('parent') else None
    previous = node.get('predecessor')
    info = {}
    if plan:
        info['阶段（员工记录，非验收结论）'] = plan['stages']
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
            info['本任务共享文件'] = paths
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
