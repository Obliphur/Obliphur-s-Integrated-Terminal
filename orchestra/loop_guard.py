"""已完成工具的节点内空转探测。只存摘要，不读取工作区，不替代 scheduler.stalled。"""
import json
import posixpath
import re

from . import progress_eval
from .progress_eval import digest as _digest


_MAX_PERIOD = 16
_WINDOW = 2 * _MAX_PERIOD
_HISTORY = 12
# 不忽略路径、搜索词、分页位置或命令目标。仅合并展示/计时参数的小变化。
_NOISE = {'description', 'reason', 'timeout', 'timeout_ms', 'max_results', 'limit'}
_ADVICE = {
    'read': '复用已有文件内容，列出已定位的入口和未确认的符号，只查看缺失的定义或调用点。',
    'search': '整理已命中的路径，选一个相关定义核对调用关系；无命中时改查上游符号，不要只改搜索范围。',
    'diff': '复用已有文件或 Git 差异，按验收条件核对变更点，选择一项尚未验证的行为做针对性检查。',
    'command': '核对已有退出码和首个错误，先定位失败条件；输入或环境没有变化时不要重跑同一命令。',
    'status': '不要反复查询状态；已完成请直接读取未读成果或推进下一阶段，仍在执行请等待完成事件。',
    'plan': '阶段计划没有实质变化，不要只改写措辞或理由；请直接推进当前阶段并产出证据。',
    'other': '列出已取得的证据，选一项未满足的验收条件，只执行能验证它的下一步。',
}


def reset(node):
    """清掉窗口和升级计数；保留有界纠偏记录，不动旧调度器的 recent_turns。"""
    node.pop('loop_guard', None)
    progress_eval.clear(node)


def _normalize_status_output(name, args, output):
    """剥离 inspect_subtasks 中的动态耗时字段，仅保留实质状态用于等价比较。"""
    if name == 'inspect_subtasks':
        try:
            data = json.loads(output) if isinstance(output, str) else output
            if isinstance(data, dict) and isinstance(data.get('subtasks'), list):
                rows = []
                for r in data['subtasks']:
                    if not isinstance(r, dict):
                        continue
                    rows.append([
                        r.get('id', ''),
                        r.get('state', ''),
                        r.get('calls', 0),
                        r.get('revision', 0),
                        r.get('error', ''),
                        len(r.get('recent_ops') or ()),
                    ])
                rows.sort()
                return json.dumps(rows, ensure_ascii=False, separators=(',', ':'))
        except (ValueError, TypeError):
            pass
    if name == 'get_task_status' and isinstance(output, (list, str)):
        text = json.dumps(output, ensure_ascii=False) if isinstance(output, list) else output
        return re.sub(r'\b\d+(?:\.\d+)?\s*(?:ms|s|seconds?)\b', '<耗时>', text)
    return output


def _context(node, tree=None):
    # 只看新指示、答复、下级回报；通信已读标志、步骤折叠、模型自述不算进展。
    # 工作区可能在首次 inspect_subtasks 落账时初始化，不应重置 P47 轮询计数。
    signals = progress_eval.signals(node)
    if isinstance(tree, dict) and node.get('id'):
        pid = node['id']
        kids = []
        for c in tree.get('nodes') or ():
            if c.get('parent') == pid:
                kids.append([c.get('id', ''), c.get('state', ''), int(c.get('output_revision') or (1 if c.get('output') else 0)),
                             len(c.get('progress_reports') or ()), len(c.get('instructions') or ())])
        if kids:
            signals.append(kids)
    return _digest(signals)


def _path(value):
    return posixpath.normpath(str(value or '').replace('\\', '/')).casefold()


def _step(name, args, output):
    params = {k: v for k, v in args.items() if k not in _NOISE and v not in (None, '')}
    kind = 'other'
    first = last = 0
    if name in ('inspect_subtasks', 'get_task_status'):
        kind = 'status'
        filt = str(args.get('target') or '').strip().casefold()
        params = {'scope': 'subtask_status', 'target': filt}
        output = _normalize_status_output(name, args, output)
        return dict(kind=kind, target=_digest(['status', params]), result=_digest(output), first=0, last=0)
    if name == 'read_subtask_result':
        kind = 'read'
        params = {'task_id': str(args.get('task_id') or '').strip()}
        m = re.search(r'字符\s*(\d+):(\d+)/(\d+)', str(output or ''))
        if m:
            start, end = int(m[1]), int(m[2])
        else:
            off = args.get('offset', 0)
            lim = args.get('limit', 6000)
            start = off if type(off) is int and off >= 0 else 0
            end = start + (lim if type(lim) is int and lim > 0 else 6000)
        first, last = start + 1, max(start + 1, end)
        row = dict(kind=kind, target=_digest([name, params]), result=_digest(output), first=first, last=last, reused=(name == 'read_result'))
        rev = getattr(output, 'revision', None)
        if rev:
            row['version'] = _digest(str(rev))
        return row
    if name == 'update_plan':
        kind = 'plan'
        stages = args.get('stages')
        if isinstance(stages, str):
            try:
                stages = json.loads(stages)
            except (ValueError, TypeError):
                stages = []
        if isinstance(stages, list):
            params = [[str(s.get('title') or '').strip(), str(s.get('status') or '')]
                      for s in stages if isinstance(s, dict)]
        return dict(kind=kind, target=_digest([name, params]), result=_digest(params), first=0, last=0)
    if name in ('read_file', 'list_files', 'read_artifact', 'read_handoff', 'read_result'):
        kind = 'read'
        if name in ('read_file', 'list_files'):
            params = {'folder': _path(args.get('folder')), 'path': _path(args.get('path'))}
        if name == 'read_result':
            params = {'id': str(args.get('id') or '')}
            # 优先从输出头解析实际覆盖字符区间，回退到请求参数 offset/limit。
            m = re.search(r'字符\s*(\d+):(\d+)/(\d+)', str(output or ''))
            if m:
                start, end = int(m[1]), int(m[2])
            else:
                off = args.get('offset', 0)
                lim = args.get('limit', 6000)
                start = off if type(off) is int and off >= 0 else 0
                end = start + (lim if type(lim) is int and lim > 0 else 6000)
            first, last = start + 1, max(start + 1, end)
        if name == 'read_file':
            params['encoding'] = args.get('encoding') or 'utf-8'
            ranges = args.get('ranges') or []
            if len(ranges) == 1 and isinstance(ranges[0], (tuple, list)) and len(ranges[0]) == 2:
                first, last = ranges[0]
            elif ranges:
                params['ranges'] = ranges
            elif 'start_line' in args or 'end_line' in args or 'head' in args:
                first, last = args.get('start_line', 1), args.get('end_line', args.get('head', 0))
            elif getattr(output, 'ranges', None) and len(output.ranges) == 1 and len(output.ranges[0]) == 2:
                first, last = output.ranges[0]
            if 'tail' in args:
                params['tail'] = args['tail']
            if type(first) is not int or type(last) is not int:
                first = last = 0
    elif name in ('run_program', 'run_test', 'run_command', 'browser_test', 'project_test', 'git', 'file_diff'):
        kind = 'diff' if name == 'file_diff' or (name == 'git' and args.get('action') in ('diff', 'staged')) else 'command'
        if name == 'run_program':
            program = _path(args.get('program')).removesuffix('.exe')
            argv = args.get('arguments') or []
            if isinstance(argv, list):
                argv = [str(a).strip() for a in argv]
                exe = posixpath.basename(program)
                if exe == 'git':
                    argv = [a for a in argv if a not in ('--no-pager', '--no-color', '--color=never')]
                    if 'diff' in argv:
                        kind = 'diff'
                    elif 'grep' in argv:
                        kind = 'search'
                elif exe in ('rg', 'grep', 'findstr'):
                    kind = 'search'
                params = [program, argv, _path(args.get('folder')), _path(args.get('cwd'))]
        if kind == 'command' and isinstance(output, str):
            output = re.sub(r'\b\d+(?:\.\d+)?\s*(ms|s|seconds?)\b', '<耗时>', output)
    elif 'search' in name or 'grep' in name or name == 'read_whiteboard':
        kind = 'search'
        params = {k: v.strip() if isinstance(v, str) else v for k, v in params.items()}
        if name in ('search_files', 'search_code'):
            params['path'] = _path(args.get('path'))
            params['offset'] = args.get('offset', 0)
            params.pop('context', None)
            if not args.get('regex') and not args.get('case_sensitive'):
                params['query'] = str(params.get('query') or '').casefold()
    row = dict(kind=kind, target=_digest([name, params]), result=_digest(output), first=first, last=last, reused=(name == 'read_result'))
    # source_tools 的节选不更新 file_versions，但回执仍带有全文件版本。
    if name == 'read_file' and getattr(output, 'version', None):
        row['version'] = _digest(output.version)
    return row


def _same(a, b):
    if a['target'] != b['target'] or a.get('version') != b.get('version'):
        return False
    if (a['first'], a['last']) == (b['first'], b['last']):
        return a['result'] == b['result']
    # 同文件窗口轻微平移会改变首尾文本；逐页向前读、整读刷新基线不能算重复。
    if not a['first'] or not b['first'] or bool(a['last']) != bool(b['last']):
        return False
    span = min(s['last'] - s['first'] + 1 for s in (a, b))
    margin = min(20, span // 5) if a['last'] else 3
    return abs(a['first'] - b['first']) <= margin and abs(a['last'] - b['last']) <= margin


def _period(rows):
    # 从短周期开始，防止把 ABAB 报成四步。一次重读、三轮轮询先留给原有保护。
    for size in range(1, min(_MAX_PERIOD, len(rows) // 2) + 1):
        need = 4 if size == 1 else 3 * size if size <= 3 else 2 * size
        if len(rows) < need or not _same(rows[-1], rows[-1-size]):
            continue
        missed = sum(not _same(rows[i], rows[i-size]) for i in range(size-need, -1))
        if missed <= size // 5:
            return size
    return 0


def _detect(state):
    rows = state['window']
    current = rows[-1]
    period = _period(rows)
    if period:
        kinds = {r['kind'] for r in rows[-period:]}
        focus = next((k for k in ('diff', 'read', 'search', 'command', 'status', 'plan', 'other') if k in kinds), 'other')
        return 'cycle', period, focus
    # 夹杂不定长的杂项操作时，仍能发现重复碰同一目标的读、搜、命令。
    if current['kind'] != 'other':
        gaps = [i for i, row in enumerate(reversed(rows[:-1]), 1) if _same(row, current)]
        if len(gaps) >= 3 and gaps[2] <= 24:
            # 即使中间全是别的操作，稳定重现的单个锚点也可以给出周期。
            spacing = gaps[0] if gaps[1:3] == [2*gaps[0], 3*gaps[0]] else 0
            return 'repeat', spacing, current['kind']
    # 时长只是辅助，单个慢工具不触发。持续读新页面、获取不同的有效证据不按步数熔断。
    span = 12 if state['seconds'] >= 120 else 24
    if len(rows) >= span and sum(r['fresh'] for r in rows[-span:]) < span // 3:
        if current['fresh']:
            return None
        if sum(r.get('reused', False) for r in rows[-span:]) >= span * 2 // 3:
            return 'recall', 0, 'read'
        return 'idle', 0, 'other'
    return None


def _hint(reason, period, focus, level):
    problem = {'cycle': f'检测到约每 {period} 步重复操作', 'repeat': '反复访问同一目标且结果未推进',
               'idle': '长时间未取得新的有效证据',
               'recall': '近期回查的历史资料大多已读过，请先汇总现有证据，只补查未覆盖的区间'}[reason]
    if level == 1:
        return problem + '。' + _ADVICE[focus]
    if level == 2:
        return problem + '。停止这组操作，按已确认事实与缺口汇总；证据足够就交付，否则指出具体阻塞并请示，不要重放工具。'
    return problem + '，两次纠偏后仍未推进，已停止空转。请核实已有结果，补充缺失条件或调整方案后再继续。'


def _new_result(current, rows):
    # 没有全文件版本（如节选）时，只比较同一范围的回执，不把翻页视作版本改变。
    for row in reversed(rows):
        if row['target'] != current['target']:
            continue
        if current.get('version') and row.get('version'):
            return current['version'] != row['version']
        if row['first'] == current['first'] and row['last'] == current['last']:
            return row['result'] != current['result']
    return False


def _fresh(current, rows):
    if current.get('reused'):
        # 同一历史编号指向不可变回执；按窗口内区间并集判定，正常翻页和小范围补读仍算进展。
        cursor = current['first']
        for first, last in sorted((r['first'], r['last']) for r in rows
                                  if r.get('reused') and r['target'] == current['target']):
            if first > cursor:
                break
            cursor = max(cursor, last + 1)
            if cursor > current['last']:
                return False
        return True
    if current['kind'] == 'read':
        return not any(_same(current, r) for r in rows)
    if current['kind'] in ('search', 'command', 'diff'):
        return not any(r['result'] == current['result'] for r in rows)
    if current['kind'] == 'status':
        return not any(_same(current, r) for r in rows)
    return False


def _stall_status_summary(node, tree, rooms):
    """结合子任务状态生成精准纠偏指引与是否可事件等待。"""
    from . import subtask_results
    children = subtask_results.descendants(tree, node.get('id'), direct_only=True) if isinstance(tree, dict) else []
    done = [c for c in children if subtask_results._is_done(c)]
    active = [c for c in children if subtask_results._is_active(c)]
    unread = []
    for c in done:
        rs = subtask_results.read_state(node, c)
        if not rs['already_read'] and len(str(c.get('output') or '')) > 0:
            off = subtask_results.first_unread_offset(node, c)
            name = subtask_results._employee_name(c.get('target', ''), rooms)
            unread.append(f'{name}(task_id="{c["id"]}", offset={off}, 未读 {rs["unread_chars"]} 字)')
    return children, done, active, unread


def _record_history(node, entry):
    history = node.setdefault('loop_history', [])
    history.append(entry)
    del history[:-_HISTORY]


def evaluate_turn(node, tree, rooms=None, *, raw='', calls=None, step_changed=False):
    """统一 L0–L4 轮次级空转控制器（覆盖新旧工具、等价轮询、重复回复与分级恢复）。
    不删除 loop_history；L4 时保留完整 stall_report 供断点诊断与恢复防循环。"""
    from difflib import SequenceMatcher
    quiet = dict(action='continue', level=0, hint='', tool='', count=0, reason='', suppress=())
    calls = calls or []
    call_names = [c.get('tool', '') for c in calls if isinstance(c, dict)]
    status_tools = {'inspect_subtasks', 'get_task_status'}
    is_status_poll = bool(call_names) and all(t in status_tools for t in call_names)
    is_read_only_dev = bool(call_names) and all(
        t in ('read_file', 'search_files', 'search_code', 'file_diff', 'list_files', 'read_result', 'read_subtask_result', 'git')
        for t in call_names
    ) and not node.get('self_correct')

    ctx_sig = _context(node, tree)
    last_step = node['steps'][-1] if node.get('steps') else ''
    step_sig = _digest(last_step)
    if calls:
        turn_sig = _digest(['status_poll' if is_status_poll else 'calls',
                            sorted('status' if c.get('tool') in status_tools else c.get('tool', '') for c in calls),
                            [] if is_status_poll else [sorted((k, str(v)[:120]) for k, v in (c.get('args') or {}).items() if k not in _NOISE)
                                                       for c in calls]])
        reply_norm = ''
    else:
        reply_norm = ''.join(str(raw).split())[:1600]
        turn_sig = _digest(['reply', reply_norm])

    state = node.get('stall_state') or {}
    if step_changed:
        progress_eval.clear(node)
    # 状态轮询仍走 P47 的事件等待与下属成果保护。其余查询先看宿主回执，
    # 不能按当前工具名猜测上轮无进展，也不能中断本轮编辑、派工或最终交付。
    progress = progress_eval.before_turn(node, tree, calls)
    if progress:
        label = ' / '.join(dict.fromkeys(call_names))
        node['stall_state'] = dict(context=ctx_sig, sig=turn_sig, reply='', step_sig=step_sig,
                                   repeats=progress['count'], level=progress['level'], tool=label,
                                   reason=progress['reason'], active_waits=0)
        _record_history(node, dict(action=progress['action'], reason=progress['reason'], tool=label,
                                   count=progress['count'], level=progress['level'], step=node.get('calls', 0)))
        return dict(progress, tool=label, suppress=())
    if step_changed or state.get('context') != ctx_sig:
        node['stall_state'] = dict(context=ctx_sig, sig=turn_sig, reply=reply_norm, step_sig=step_sig,
                                   repeats=0, level=0, tool='', reason='', active_waits=0)
        node.pop('suppressed_tools', None)
        return quiet

    if is_read_only_dev or (calls and not is_status_poll and 'call' in node['progress_eval']
                            and all(progress_eval.tracked(c) for c in calls)):
        node['stall_state'] = dict(context=ctx_sig, sig=turn_sig, reply=reply_norm, step_sig=step_sig,
                                   repeats=0, level=0, tool='', reason='', active_waits=0)
        return quiet

    same_reply = False
    if not calls and state.get('reply') and reply_norm:
        same_reply = (reply_norm == state['reply'] or SequenceMatcher(None, reply_norm, state['reply']).ratio() >= 0.94)
    same_turn = (is_status_poll and state.get('sig') == turn_sig) or (
        state.get('sig') == turn_sig and state.get('step_sig') == step_sig
    ) or (same_reply and state.get('step_sig') == step_sig)
    error_loop = (not calls and last_step.startswith('工具调用提示') and state.get('step_sig') == step_sig)
    if not same_turn and not error_loop:
        node['stall_state'] = dict(context=ctx_sig, sig=turn_sig, reply=reply_norm, step_sig=step_sig,
                                   repeats=0, level=0, tool='', reason='', active_waits=0)
        return quiet

    repeats = int(state.get('repeats') or 0) + 1
    prev_level = int(state.get('level') or 0)
    tool_label = ' / '.join(dict.fromkeys(call_names)) if call_names else ('工具调用错误' if error_loop else '重复回复')

    if is_status_poll:
        children, done, active, unread = _stall_status_summary(node, tree, rooms)
        if active:
            waits = int(state.get('active_waits') or 0) + 1
            state.update(repeats=repeats, level=1, tool=tool_label, reason='下属仍在执行，已转入事件等待',
                         step_sig=step_sig, active_waits=waits)
            node['stall_state'] = state
            return dict(action='wait_subtasks', level=1, hint='下属仍在执行中，等待完成事件唤醒。',
                        tool=tool_label, count=repeats, reason='下属仍在执行', suppress=())
        if repeats == 1:
            level = 1
            hint = f'你已重复查询下属状态（{tool_label} ×{repeats + 1}），结果未变化。'
            action = 'continue'
            suppress = ()
            reason = '重复查询已完成子任务，结果无变化'
        elif prev_level < 2:
            level = 2
            detail = ('尚未完整读取：' + '；'.join(unread[:4])) if unread else '全部已交付成果已就绪'
            hint = (f'已连续 {repeats + 1} 次查询下属状态，结果没有新变化。'
                    f'已派发的 {len(done)}/{len(children)} 名下属均已完成。{detail}。'
                    '请勿再次查询状态，直接基于成果推进或调用 read_subtask_result 读取未读正文。')
            action = 'guide'
            suppress = ()
            reason = '重复查询已完成子任务，已注入纠偏指引'
        elif prev_level < 3:
            level = 3
            detail = ('请调用 read_subtask_result 读取：' + '；'.join(unread[:4])) if unread else '请直接整合已就绪成果并推进或交付'
            hint = (f'纠偏后仍重复查询下属状态（{tool_label} ×{repeats + 1}）。已暂时收起状态查询工具并重建当前阶段上下文。'
                    f'{detail}。')
            action = 'rebuild'
            suppress = tuple(sorted(status_tools))
            reason = '纠偏后仍重复查询已完成子任务，已隐藏无效工具并重建上下文'
        else:
            level = 4
            reason = f'主管重复查询已完成的子任务（{tool_label} ×{repeats + 1}，结果无变化），自动调整未能恢复。已保留全部成果。'
            hint = reason
            action = 'pause'
            suppress = tuple(sorted(status_tools))
    else:
        if repeats == 1:
            level = 1
            hint = f'检测到连续重复操作（{tool_label} ×2），结果未变化。'
            action = 'continue'
            suppress = ()
            reason = '连续重复操作，结果无变化'
        elif prev_level < 2:
            level = 2
            hint = f'检测到连续 {repeats + 1} 次无进展重复（{tool_label}）。请换一种有效方法，或直接基于已有成果汇总交付。'
            action = 'guide'
            suppress = ()
            reason = '连续重复操作，已注入纠偏指引'
        elif prev_level < 3:
            level = 3
            hint = f'纠偏后仍出现重复（{tool_label} ×{repeats + 1}）。已重建当前阶段上下文，请避免重复上一步并推进当前阶段。'
            action = 'rebuild'
            suppress = ()
            reason = '纠偏后仍无进展，已重建上下文'
        else:
            level = 4
            reason = f'连续重复执行 {tool_label}（×{repeats + 1}，无实质进展），自动调整未能恢复。已保留全部成果。'
            hint = reason
            action = 'pause'
            suppress = ()

    state.update(repeats=repeats, level=level, tool=tool_label, reason=reason, step_sig=step_sig)
    node['stall_state'] = state
    if level >= 2:
        _record_history(node, dict(action=action, reason=reason, tool=tool_label, count=repeats + 1, level=level, step=node.get('calls', 0)))
    if action == 'rebuild' and suppress:
        node['suppressed_tools'] = list(dict.fromkeys(list(node.get('suppressed_tools') or ()) + list(suppress)))
    if action == 'pause':
        preserved = []
        if isinstance(tree, dict):
            from . import subtask_results
            for c in subtask_results.descendants(tree, node.get('id'), direct_only=True):
                preserved.append(dict(id=c.get('id', ''), target=c.get('target', ''), state=c.get('state', ''),
                                      length=len(str(c.get('output') or '')), revision=subtask_results.revision(c)))
        node['stall_report'] = dict(tool=tool_label, count=repeats + 1, reason=reason, level=4,
                                    preserved_subtasks=preserved)
    return dict(action=action, level=level, hint=hint, tool=tool_label, count=repeats + 1, reason=reason, suppress=suppress)


def _passed_verify(name, output):
    if name not in ('run_program', 'project_test', 'run_test', 'browser_test'):
        return False
    meta = getattr(output, 'metadata', None)
    if isinstance(meta, dict) and meta.get('exit_code') == 0:
        return True
    return str(output or '').lstrip().startswith('退出码 0')


def _has_edits(node):
    return any(isinstance(ev, (list, tuple)) and len(ev) >= 4 and ev[0] == 'write_file' and bool(ev[3])
               for ev in (node.get('evidence') or ()))


def observe(node, name, args, output, *, changed=False, elapsed=0.0, tree=None, reused=False):
    """每个工具落账后调用。changed 表示确认的实际进展，elapsed 是本次耗时（秒）。"""
    quiet = dict(action='continue', hint='', period=0)
    progress_eval.observe(node, name, args, output, tree=tree, changed=changed, reused=reused)
    state = node.get('loop_guard') or {}
    context = _digest([_context(node, tree), node.get('work_scope')])
    versions = node.get('file_versions') or {}
    version_stamp = _digest(versions)
    # 初次整读会向版本表新增一项，只在已有版本更新或清除时废弃整段序列。
    revised = len(versions) <= state.get('files', 0) and state.get('versions') != version_stamp
    done = node.get('best_done', 0)
    current = _step(name, args, output)
    rows = state.get('window', [])
    # 没有版本表的调用方也可利用实际写入回执；幂等缓存和写入失败不算。
    write = state.get('write')
    if name == 'write_file' and str(output).startswith('已写入'):
        write = current['target']
    if (changed or state.get('context') != context or revised
            or done > state.get('done', 0) or write != state.get('write')
            or (current['kind'] in ('read', 'diff') and _new_result(current, rows))):
        rows = []
        state = node['loop_guard'] = dict(context=context, done=max(done, state.get('done', 0)),
                                          write=write, window=rows, count=0, seconds=0.0, strikes=0, next_at=0,
                                          verify_pass=0, verify_nudged=0)
    state.update(versions=version_stamp, files=len(versions))
    if changed:
        return quiet
    if _has_edits(node) and _passed_verify(name, output):
        state['verify_pass'] = int(state.get('verify_pass') or 0) + 1
    current['fresh'] = _fresh(current, rows)
    rows.append(current)
    del rows[:-_WINDOW]
    state['count'] += 1
    state['seconds'] = min(120.0, state['seconds'] + max(0.0, elapsed))
    # 纠偏后连续取得一批新证据，后续独立的循环从头提示。
    if state['strikes'] and len(rows) >= 8 and all(r['fresh'] and not r.get('reused') for r in rows[-8:]):
        state.update(strikes=0, next_at=0, seconds=0.0)
    # 同一次模型返回的工具批次不能耗尽两次纠偏机会。
    call = node.get('calls', 0)
    if state['count'] < state['next_at'] or (call and state.get('last_call') == call):
        return quiet
    hit = _detect(state)
    if not hit:
        vpass = int(state.get('verify_pass') or 0)
        vnudged = int(state.get('verify_nudged') or 0)
        if vpass >= 6 and vpass - vnudged >= 6:
            state.update(verify_nudged=vpass, last_call=call)
            hint = '文件修改后已连续多次通过命令/检查验证且代码未再变化；如覆盖已充分，请直接汇总并交付结果，避免反复执行等价验证。'
            history = node.setdefault('loop_history', [])
            history.append(dict(action='guide', reason='写后连续验证收敛提醒', period=0, focus='verify', level=1, step=state['count'], tool=name))
            del history[:-_HISTORY]
            return dict(action='guide', hint=hint, period=0, tool=name, count=state['count'])
        return quiet
    reason, period, focus = hit
    level = min(3, state['strikes'] + 1)
    state.update(strikes=level, next_at=state['count'] + max(period, 3), last_call=call)
    # 单独重放仍兼容旧 stop 协议。运行时由 evaluate_turn 在整轮结束后决定是否收敛，
    # 即使一个并行批次内有几十条重复读取，也不能提前把任务打失败。
    if level == 3 and (tree is not None or 'stall_state' in node):
        return quiet
    action = 'stop' if level == 3 else 'guide'
    history = node.setdefault('loop_history', [])
    history.append(dict(action=action, reason=reason, period=period, focus=focus, level=level, step=state['count'], tool=name))
    del history[:-_HISTORY]
    return dict(action=action, hint=_hint(reason, period, focus, level), period=period, tool=name, count=state['count'])
