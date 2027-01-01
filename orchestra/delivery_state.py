"""复用宿主台账预检交付和生成阶段摘要；不发信、不签发验收结论。"""
import re

from . import acceptance, progress_eval, verifier, work_progress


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


def stage_report(tree, node, status='进展受阻'):
    """只投影回执、阶段编号和恢复条件，不引用工具正文、子任务输出或私有路径。"""
    ledger = verifier.build_ledger(tree)
    calls = verifier._delivery_order(tree, ledger['tool_calls'])
    failed, stale, passed = acceptance.check_runs(calls, tree)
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


_RECEIPT = re.compile(r'\bR[0-9a-f]{12,32}\b', re.I)
_DETAILED = re.compile(r'详细|完整(?:报告|记录|清单|日志|过程)|逐项|原文|全文|技术报告|输出代码|表格|JSON|Markdown', re.I)


def chat_delivery(tree, node, text, *, report=None):
    """对长工程回执做聊天投影；任务原文、验收、恢复和详情仍用完整交付。"""
    if (len(text) < 900 or not (tree.get('work_plan') or tree.get('write_epoch'))
            or node.get('parent') or '```' in text or tree.get('criterion') or tree.get('task_injections')
            or _DETAILED.search(node.get('message', '')) or _DETAILED.search(str(node.get('instructions') or ''))):
        return text
    # 不从任意长文抽掉代码或交付正文；只折叠带内部回执编号的工程报告。
    if len(_RECEIPT.findall(text)) < 2:
        return text
    candidate = text.split('【未完成/受限原因】', 1)[0].removeprefix('【部分完成】').strip()
    candidate = re.sub(r'[（(][、，, ]*[）)]', '', _RECEIPT.sub('', candidate))
    lines = [s.strip() for s in candidate.splitlines() if s.strip()]
    if not lines:
        return text
    summary = [lines[0][:180] + ('…' if len(lines[0]) > 180 else '')]
    if len(lines[0]) < 40 and len(lines) > 1:
        summary.append(lines[1][:160] + ('…' if len(lines[1]) > 160 else ''))
    if report:
        summary.insert(0, '【部分完成】')
        missing = list(dict.fromkeys(report.get('missing_items', ())))
        missing_text = '；'.join(missing[:3])
        if missing_text:
            summary.append('未完成：' + missing_text[:300] + ('…' if len(missing) > 3 or len(missing_text) > 300 else ''))
    decision = next((line for line in lines if re.search(r'待(?:用户|你)|需要(?:你|用户)|请(?:你|确认|选择|决定)|恢复条件', line)), '')
    if decision and decision not in summary:
        summary.append(decision[:160] + ('…' if len(decision) > 160 else ''))
    summary.append('完整交付与核验记录见任务详情。')
    return '\n'.join(summary)


def hint(tree, node, graph, rooms, store):
    """在正常主管调用之前按交付变化去重；不因查询次数、备注润色或相同输出重复提示。"""
    if node.get('parent'):
        from . import team_flow
        return team_flow.contract_hint(node) if not node.get('steps') else ''
    if (node.get('waiting_batch') or node.get('coordinator') or tree.get('effect')
            or tree.get('approval') or node.get('pending') or node.get('tool_queue')):
        return ''
    stages = _rows(tree)
    blocked = [r for r in stages if r['status']=='受阻']
    active = work_progress.active_stage(tree.get('work_plan') or {})
    children = [(n['id'], n.get('state'), n.get('output_revision')) for n in tree['nodes']
                if n.get('parent') and n.get('action') != 'notice']
    if any(s not in ('已完成', '失败', '受阻', '已中断', '已接管', '已改派', '已取消') for _, s, _ in children):
        return ''
    progress = progress_eval.summary(node)
    if active and not blocked and progress['no_gain'] < 4:
        return ''
    if not (stages or children or tree.get('write_epoch') or tree.get('test_sequence') or tree.get('repair_gaps')
            or node.get('resume_from') or progress['kind'] in ('work','evidence') or progress['no_gain'] >= 4):
        return ''
    key = progress_eval.digest([tree.get('write_epoch'), tree.get('test_sequence'), tree.get('repair_key'),
                                (tree.get('requirements') or {}).get('version'), work_progress._signature(stages),
                                children, progress_eval.signals(node), node.get('resume_from'),
                                progress['no_gain'] >= 4, progress['kind'] in ('work','evidence')])
    if node.get('delivery_check') == key:
        return ''
    node['delivery_check'] = key
    if blocked:
        labels = '、'.join(r['id'] + ' 待' + _blocked(r.get('note','')) for r in blocked[:3])
        advice = (f"从 {active['id']} 核对依赖，先完成可独立推进的工作。" if active else
                  '仅剩受阻阶段，请如实汇总阶段成果、待验证项和恢复条件，不要声称全部完成。')
        advice = labels + '，条件未变不重试。' + advice
    else:
        ledger = verifier.build_ledger(tree, store, rooms)
        gaps = verifier.evidence_gaps(tree, node, ledger, graph)
        if gaps:
            if progress['no_gain'] < 4 and not node.get('resume_from'):
                return ''
            advice = '只补现有缺口，不重做其他工作：' + '；'.join(gaps[:3])[:240]
        else:
            if not (ledger['completed_children'] or ledger['artifacts'] or any(
                    acceptance._is_real_write(c) or (c['ok'] and acceptance.is_test(c)) for c in ledger['tool_calls'])
                    or set(ledger['succeeded_tools']).intersection((tree.get('requirements') or {}).get('required_ops', ()))):
                return ''
            advice = '现有回执未发现明确缺口，请直接汇总实际结果和验证范围，补齐最终说明并提交，仍须终验。'
    stamp = progress_eval.digest([advice, (tree.get('requirements') or {}).get('version'), tree.get('write_epoch'), children])
    if node.get('delivery_hint') == stamp:
        return ''
    node['delivery_hint'] = stamp
    if not _DETAILED.search(node.get('message', '')):
        advice += ' 默认简述成果、尚未验证部分和用户需决定的事项，技术回执留在任务详情；指定格式或完整正文优先。'
    return '【交付核对】' + advice + '\n'
