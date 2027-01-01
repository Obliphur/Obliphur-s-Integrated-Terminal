"""阶段的有限等待：只监听授权挂载内原本缺失的具体文件，不读取正文或轮询模型。"""
import time

from . import metering, tasks, tool_recovery, toolsets, work_progress, workspace
from .board import require


def _target(room, signal):
    require(room.get('level', 0) >= 1 and not room.get('deny_files') and not room.get('portal')
            and room.get('mode', 'controlled') == 'controlled' and not room.get('paused')
            and 'read_file' in toolsets.select(room, {'read_file': ''}), '文件等待权限已变化')
    folder, _, name = work_progress._condition(signal)[5:].partition('/')
    path = workspace.resolve(dict(room, level=1), name, folder)
    require(not workspace.PRIVATE_PATH.search(str(path)), '不能等待私密文件')
    parent = path.parent.stat()
    try:
        info = path.lstat()
    except FileNotFoundError:
        info = None
    require(info is None or (path.is_file() and info.st_nlink == 1 and not path.is_symlink()), '等待目标不是普通文件')
    identity = tool_recovery.fingerprint(room, 'read_file', [signal, str(path.parent), parent.st_dev, parent.st_ino])
    return identity, info is not None


def _safe(tree, node):
    return (not node.get('parent') and node['source'] == 'main' and not tree.get('scheduled')
            and not tree.get('portal_hops') and node['id'] == tree['current'] and 'read_file' in node.get('tool_names', ())
            and not any(node.get(key) for key in ('tool_queue', 'waiting_batch', 'awaiting_review', 'budget_reply'))
            and not metering.exceeded(tree) and tasks.restartable(dict(tree, status='执行中', safe_checkpoint=True)))


def arm(tree, node, room):
    """仅单独提交的计划、无独立工作且剩余均可等待时挂起；每阶段一次，受既有间歇策略限制。"""
    plan = tree['work_plan']
    remaining = [s for s in plan['stages'] if s['status'] != '已完成']
    if (len(remaining) != 1 or not remaining[0].get('resume_on', '').startswith('file:')
            or tree['status'] != '执行中' or not room.get('cooldown_reset', True) or not _safe(tree, node)):
        return
    row = remaining[0]
    tried = tree.get('file_wait_stages', ())
    if row['id'] in tried or len(tried) >= room.get('cooldown_cycles', 2):
        return
    try:
        identity, exists = _target(room, row['resume_on'])
    except (OSError, ValueError, RuntimeError):
        node['steps'].append('未建立文件等待：只能等待挂载内已有目录下、可授权读取的普通目标。请核对或改用其它方案。')
        return
    if exists:
        node['steps'].append('目标已存在，未建立等待。先核实版本及完整性，不得直接运行。')
        return
    now = time.time()
    tree.setdefault('file_wait_stages', []).append(row['id'])
    tree.update(file_wait=dict(stage=row['id'], identity=identity, revision=plan['revision'],
                               until=now + 60 * room.get('cooldown_minutes', 5)),
                resume_at=now + 15, status='冷却重试中', error='等待工作区文件到达，未重新调用模型')
    node['state'] = '冷却重试中'
    return row['id'] + ' 等待指定工作区文件，条件未变不执行'


def poll(tree, node, room):
    """只恢复原任务的下一次决策，不发权限、不直接执行文件、不返还已消耗的预算。"""
    watch = tree['file_wait']
    plan = tree['work_plan']
    require(tree['status'] == node['state'] == '冷却重试中' and _safe(tree, node)
            and watch['revision'] == plan['revision'] and room.get('cooldown_reset', True)
            and len(tree['file_wait_stages']) <= room.get('cooldown_cycles', 2), '原等待条件已改变')
    require(time.time() <= watch['until'], '等待期满，未重试。条件变化后可继续原任务')
    row = next((r for r in plan['stages'] if r['id'] == watch['stage']), None)
    require(row and row['status'] == '受阻' and row.get('resume_on', '').startswith('file:'), '阶段已改变')
    identity, exists = _target(room, row['resume_on'])
    require(identity == watch['identity'], '原工作区或执行环境已变化')
    if not exists:
        tree['resume_at'] = min(time.time() + 15, watch['until'])
        return
    text = work_progress.resume_stage(tree, node, row)
    require(text, '原任务暂不可恢复')
    node['steps'].append(text + ' 文件到达不代表完整或可信，先核对来源、版本和完整性。')
    tree.pop('file_wait')
    return text
