"""复用宿主台账预检交付和生成阶段摘要；不发信、不签发验收结论。"""
import re

from . import acceptance, verifier, work_progress


def _blocked(note):
    # 仅给恢复条件分类，模型文字不改变授权、重试或任务状态。
    for pattern, label in ((r'授权|权限|审批', '授权'), (r'手工|人工|实机|现场', '人工验证'),
                           (r'用户|选择|决定|确认', '用户决定'), (r'网络|断网|连接', '网络恢复'),
                           (r'服务商|供应商|限流', '服务恢复'), (r'错误|失败|缺陷', '内部修复')):
        if re.search(pattern, note):
            return label
    return '外部条件或前置依赖'


def reason(tree, node, status):
    if tree.get('effect'):
        return '操作结果待核实，核实前不要重试'
    if status == '预算挂起':
        return '预算不足'
    if tree.get('approval') or status == '等待授权':
        return '等待授权'
    if status == '冷却重试中':
        return '等待服务恢复'
    if node.get('stall_report') and status in ('待确认', '进展受阻'):
        return '没有新增证据，待确认下一步'
    if status == '待确认':
        return '等待用户决定'
    if status == '失败':
        code = (node.get('last_tool_error') or {}).get('code')
        return {'permission':'授权不足', 'approval':'等待授权', 'test_failed':'验证失败',
                'rate_limit':'服务限流', 'unavailable':'网络或服务不可用', 'conflict':'文件版本变化',
                'timeout':'执行超时'}.get(code, '执行失败')
    return status


def _rows(tree):
    return work_progress._plan_view(tree.get('work_plan') or {}).get('stages', ())


def stage_report(tree, node, status='进展受阻', *, graph=None):
    """只投影回执、阶段编号和恢复条件，不引用工具正文、子任务输出或私有路径。"""
    ledger = verifier.build_ledger(tree)
    calls = verifier._delivery_order(tree, ledger['tool_calls'])
    failed, stale, passed = acceptance.check_runs(calls, tree, graph=graph)
    stages = _rows(tree)
    todo = [r['id'] for r in stages if r['status'] in ('进行中', '待办')]
    blocked = [r['id'] + ' 待' + _blocked(r.get('note', '')) for r in stages if r['status']=='受阻']
    parts = [reason(tree, node, status)]
    count = sum(acceptance._is_real_write(c) for c in calls)
    if count:
        parts.append(f'已有 {count} 条写入回执')
    if ledger['completed_children']:
        parts.append(f"收到 {len(ledger['completed_children'])} 项员工交付")
    if failed or stale or passed:
        parts.append('自检失败，待复测' if failed else '自检凭证已过期' if stale else '已有通过的自检回执')
    elif 'run_test' in (tree.get('requirements') or {}).get('required_ops', ()):
        parts.append('尚无有效自检回执')
    if blocked:
        parts.append('、'.join(blocked[:4]))
    if todo:
        first = work_progress.active_stage(tree['work_plan'])['id']
        parts.append(f'剩余 {len(todo)} 个未结阶段，续办先核对 {first}')
    elif not blocked and not tree.get('effect'):
        parts.append('续办先核对交付缺口')
    return '；'.join(parts) + '。'


_DETAILED = re.compile(r'详细|完整(?:报告|记录|清单|日志|过程)|逐项|原文|全文|技术报告|输出代码|表格|JSON|Markdown', re.I)
