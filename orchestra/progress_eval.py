"""只在节点内按模型轮合并宿主回执；不保存正文、命令、路径或模型自述。"""
import hashlib
import json
import posixpath
import re


_KINDS = ('none', 'review', 'information', 'evidence', 'work')
_HISTORY = 48
_PROBES = 64
_FILES = 24
_RANGES = 32
_CAP = 1000000
_STATUS = {'get_task_status', 'inspect_subtasks'}
_READS = {'read_file', 'read_result', 'read_subtask_result', 'read_artifact', 'read_handoff',
          'list_files', 'list_artifacts', 'read_whiteboard', 'search_files', 'search_code', 'file_diff'}
_TESTS = {'run_test', 'browser_test', 'project_test'}
_GIT_READ = {'status', 'diff', 'staged', 'branch', 'log', 'upstream', 'grep', 'show', 'ls-files'}


def digest(value):
    if not isinstance(value, str):
        value = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'))
    return hashlib.sha256(value.encode('utf-8', 'surrogatepass')).hexdigest()[:20]


def clear(node):
    """明确失效时连同去重窗口一起清除。"""
    node.pop('progress_eval', None)


def resume(node, tree):
    """续办给予新的轮次额度，但保留同一授权和版本下已核对过的结果指纹。"""
    if node.get('progress_eval'):
        state = _state(node, tree)
        for key in ('call', 'base', 'poll', 'notified'):
            state.pop(key, None)
        state.update(kind='none', no_gain=0, no_result=0)


def signals(node, *, reports=True):
    signals = [node.get('message'), node.get('reply'), node.get('work_decisions')]
    for key in (('instructions', 'progress_reports') if reports else ('instructions',)):
        rows = node.get(key) or []
        last = rows[-1] if rows else None
        if isinstance(last, dict):
            last = [last.get('id'), last.get('message')]
        signals.append([len(rows), last])
    return signals


def _state(node, tree=None):
    scope = digest(node.get('work_scope'))
    state = node.get('progress_eval') or {}
    if state.get('scope') != scope:
        state = node['progress_eval'] = dict(scope=scope)
    # 下属文字回报由轮询与通信模块处理，不是交付或验证。真实指示、答复另算。
    stamp = digest(signals(node, reports=False))
    reset = state.get('signals') != stamp
    state['signals'] = stamp
    if isinstance(tree, dict):
        epoch = tree.get('write_epoch') or 0
        if state.get('epoch', epoch) != epoch:
            # 自己的写回执常先于宿主递增版本号，不能抹掉同一批已确认的工作。
            reset |= state.get('kind') != 'work'
            state.pop('probes', None)
            state.pop('seen', None)
        state['epoch'] = epoch
    if reset:
        state.update(kind='none', no_gain=0, no_result=0)
        state.pop('call', None)
        state.pop('notified', None)
    return state


def _merge(node, state, kind, *, covered=False):
    # 保存本轮开始时的计数。同轮回执只取最高级别，空回执在前或在后均不影响结算。
    call = node.get('calls', 0)
    state.pop('poll', None)
    if state.get('call') != call:
        state.update(call=call, kind='none', base=[state['no_gain'], state['no_result']])
        state.pop('reading', None)
        state.pop('notified', None)
        if covered:
            state['reading'] = True
    # 精读只豁免本轮，不冲销之前的查询；同批夹带搜索、复核或计划仍计一轮。
    if not covered:
        state.pop('reading', None)
    if _KINDS.index(kind) > _KINDS.index(state['kind']):
        state['kind'] = kind
    gain, result = state['base']
    rank = _KINDS.index(state['kind'])
    state.update(no_gain=0 if rank >= 2 else min(_CAP, gain + 1),
                 no_result=0 if rank >= 3 else min(_CAP, result + int(not state.get('reading'))))
    return kind


def summary(node):
    """最近一轮的合并结果；读取不会使同轮或空轮多计一次。"""
    state = node.get('progress_eval') or {}
    count = state.get('no_gain', 0)
    return dict(kind=state.get('kind', 'none'), no_gain=count, no_result=state.get('no_result', 0),
                level=min(4, count // 2))


def plan(node, change=True):
    """调用方只传宿主核实的阶段推进；不以标题、说明或理由变化判定。"""
    return _merge(node, _state(node), 'work' if change else 'none')


def _path(value):
    return posixpath.normpath(str(value or '').replace('\\', '/')).casefold()


def _new(state, key):
    seen = state.setdefault('seen', [])
    stamp = digest(key)[:16]
    fresh = stamp not in seen
    if not fresh:
        seen.remove(stamp)
    seen.append(stamp)
    del seen[:-_HISTORY]
    return fresh


def _cover(state, key, ranges, total):
    """闭区间并集。只记实际展示的行，淘汰时宁可漏判重复也不跨空洞合并。"""
    stamp = digest(key)
    files = state.setdefault('coverage', {})
    old = files.pop(stamp, [])
    spans = list(old)
    for pair in ranges or ():
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            continue
        a, b = pair
        if type(a) is int and type(b) is int and 1 <= a <= b <= 2**63 - 1:
            if type(total) is int and total >= 0:
                b = min(b, total)
            if a <= b:
                spans.append([a, b])
    merged = []
    for a, b in sorted(spans):
        if merged and a <= merged[-1][1] + 1:
            merged[-1][1] = max(b, merged[-1][1])
        else:
            merged.append([a, b])
    files[stamp] = merged[-_RANGES:]
    if len(files) > _FILES:
        del files[next(iter(files))]
    return merged != old


def _read(state, args, output):
    from .work_state import _read_key
    version = getattr(output, 'version', None)
    ranges = getattr(output, 'ranges', None)
    total = getattr(output, 'total_lines', None)
    new = getattr(output, 'new_lines', None)
    repeated = getattr(output, 'repeated_lines', None)
    if not ranges and (new == 0 or (new is None and type(repeated) is int and repeated > 0)):
        # P62 的全覆盖提示带动态引用，不让提示文本挤掉真正的回执摘要。
        return 'review'
    key = ['file', _read_key(dict(args, path=str(args.get('path') or '')), version), total]
    if ranges is None and getattr(output, 'complete', False) and type(total) is int:
        ranges = [[1, total]]
    precise = bool(version and ranges)
    if precise:
        fresh = _cover(state, key, ranges, total)
    else:
        # 未知版本或没有精确范围时，不凭请求范围虚构覆盖；新回执先保守放行一次。
        fresh = _new(state, [key, ranges, digest(str(output))])
    if type(new) is int and new >= 0:
        # 两个并行请求可能命中同一缺口；只把首次合入的行计作增量。
        fresh = fresh and new > 0
    elif type(repeated) is int and repeated > 0 and ranges:
        if all(isinstance(r, (list, tuple)) and len(r) == 2 and all(type(x) is int for x in r) for r in ranges):
            fresh = fresh and sum(b - a + 1 for a, b in ranges) > repeated
    if fresh and precise:
        return 'coverage'
    return 'information' if fresh else 'review'


def _git(tool, args):
    if tool == 'git':
        from . import project_tools
        action = args.get('action')
        return action if action in ('stage','commit','push') or project_tools.read_query(tool, args) else ''
    if tool != 'run_program' or posixpath.basename(_path(args.get('program'))).removesuffix('.exe') != 'git':
        return ''
    argv = args.get('arguments') or []
    if not isinstance(argv, list):
        return ''
    action = next((str(a).strip() for a in argv if not str(a).startswith('-')), '')
    if action == 'diff' and ('--staged' in argv or '--cached' in argv):
        return 'staged'
    return action


def _classify(state, tool, args, output, changed, reused):
    text = str(output or '')
    if changed and not reused and tool != 'update_plan' and text != '没有变化' and not text.startswith('（幂等防重命中'):
        # 也包括只读工具经宿主核实成功、推动其显式绑定阶段的情况。
        state.pop('seen', None)
        return 'work'
    if tool == 'read_file':
        return _read(state, args, output)
    if tool in ('read_result', 'read_subtask_result'):
        ident = args.get('id') or args.get('task_id')
        page = re.search(r'字符\s*(\d+):(\d+)/(\d+)', text[:500])
        if page:
            start, end, total = map(int, page.groups())
            key = [tool, ident, getattr(output, 'revision', None)]
            fresh = end > start and _cover(state, key, [[start + 1, end]], total)
            return 'coverage' if fresh else 'review'
        return 'information' if _new(state, [tool, ident, digest(text)]) else 'review'
    if reused or text.startswith('（幂等防重命中'):
        return 'review'
    if tool == 'update_plan' or text == '没有变化':
        return 'none'
    if getattr(output, 'changes', None):
        state.pop('seen', None)
        return 'work'
    if not text or text.startswith(('工具调用错误：', '调用失败：', '操作失败：', '用户拒绝', '未授权')):
        return 'none'
    action = _git(tool, args)
    if tool in ('write_file', 'edit_file', 'apply_patch', 'file_manage', 'generate_image'):
        return 'none'
    location = [_path(args.get('folder') or 'D1'), _path(args.get('cwd'))]
    kind = 'information'
    if action or tool in _TESTS or tool in ('run_program', 'run_command'):
        # 计时、标准流字节数、展示选项不改变回执；测试目标与退出码仍然区分。
        meta = getattr(output, 'metadata', {}) or {}
        code = meta.get('exit_code', meta.get('returncode'))
        head = re.match(r'^退出码\s+(-?\d+)\s*', text)
        if head:
            code = int(head[1]) if code is None else code
            text = text[head.end():]
        text = re.sub(r'(?m)^\[(?:stdout|stderr) · \d+ 字节\]\s*', '', text)
        text = re.sub(r'\b\d+(?:\.\d+)?\s*(?:ms|s|seconds?)\b', '<耗时>', text).strip()
        target = ['git', action] if action else tool
        if action in ('stage', 'commit', 'push') and code == 0:
            kind = 'work'
        elif not action:
            if _test(tool, args):
                kind = 'evidence'
                target = [tool, {k: v for k, v in args.items() if k not in ('timeout', 'timeout_ms', 'reason', 'description')}]
        key = [location, target, code, digest(text)]
        if _search_command(tool, args) and code in (None, 0):
            key = [location, 'search', digest(text)]
    elif tool in _READS:
        key = [location, 'search' if tool.startswith('search_') else tool, digest(text.strip())]
    elif tool in ('create_artifact', 'review_artifact', 'request_task', 'dispatch_parallel', 'dispatch_plan'):
        kind = 'work'
        key = [tool, digest(text)]
    else:
        return 'none'
    return kind if _new(state, key) else 'review'


def _probe(tool, args):
    """仅存精读、实测的目标摘要，避免查询挤出验证历史。请求本身不代表进展。"""
    if tool in ('read_file', 'read_result', 'read_subtask_result') or _test(tool, args):
        return digest([tool, {k: v for k, v in args.items() if k not in (
            'fresh', 'timeout', 'timeout_ms', 'reason', 'description')}])[:16]
    return None


def observe(node, tool, args, output, *, tree=None, changed=False, reused=False):
    """宿主在节点锁内逐条调用；同一 calls 的并行回执、计划和重放只计一轮。"""
    state = _state(node, tree)
    if tool in _STATUS:
        # 纯轮询交给 P47；同轮另有工具则仍合并实际回执。
        if state.get('call') != node.get('calls', 0):
            state['poll'] = True
        return 'none'
    args = args or {}
    kind = _classify(state, tool, args, output, changed, reused)
    if kind == 'work':
        state.pop('probes', None)
    probe = _probe(tool, args)
    if probe and kind != 'information':
        probes = state.setdefault('probes', [])
        if probe in probes:
            probes.remove(probe)
        probes.append(probe)
        del probes[:-_PROBES]
    # 新关键词、新清单、模型自述都不抵消长期欠缺；只认可实际展开的新行或新页。
    if kind == 'coverage':
        return _merge(node, state, 'information', covered=True)
    return _merge(node, state, kind)


def _test(tool, args):
    if tool in _TESTS:
        return tool != 'project_test' or args.get('action', 'discover') != 'discover'
    if tool == 'run_program':
        from . import acceptance
        return acceptance.is_test(dict(tool=tool, args=args))
    return False


def _search_command(tool, args):
    return tool == 'run_program' and posixpath.basename(_path(args.get('program'))).removesuffix('.exe') in ('rg', 'grep', 'findstr')


def tracked(call):
    """只对可判定的查询、计划和验证纠偏；未知命令可能有写入效果。"""
    tool, args = call.get('tool'), call.get('args') or {}
    if tool in _READS | _STATUS | _TESTS | {'update_plan'}:
        return True
    return _git(tool, args) in _GIT_READ or _search_command(tool, args) or _test(tool, args)


def _waiting(node, tree):
    from . import subtask_results
    return (any(node.get(k) for k in ('waiting', 'waiting_batch', 'coordinator', 'pending', 'pending_wait', 'tool_queue'))
            or any(tree.get(k) for k in ('effect', 'approval', 'question', 'file_wait'))
            or tree.get('status') in ('等待授权', '待确认', '冷却重试中', '预算挂起')
            or any(subtask_results._is_active(c) or c.get('pending_wait')
                   or c.get('state') in ('等待授权', '待确认', '预算挂起')
                   for c in subtask_results.descendants(tree, node.get('id'))))


def _blocked_goal(node, tree):
    """只在主管有执行目标且阶段确实受阻时收敛；不能以有计划或工具权限代替目标。"""
    if node.get('parent'):
        return False
    stages = (tree.get('work_plan') or {}).get('stages', ())
    if not any(r.get('status') == '受阻' for r in stages):
        return False
    ops = (tree.get('requirements') or {}).get('required_ops') or ()
    if set(ops) & (_TESTS | {'write_file', 'edit_file', 'apply_patch', 'create_artifact', 'generate_image'}):
        return True
    if any(r.get('on_success', '').startswith(('write:', 'test:')) for r in stages):
        return True
    # 没有显式工具约束的工程仍可能已实际写入；纯研究、只读任务不因计划文字触发。
    return bool(tree.get('write_epoch'))


_CHECKPOINTS = {
    6: ('guide', 1, '请核对当前断点、受阻条件和已有回执，明确还缺哪一项证据。'),
    12: ('guide', 2, '请换一条可验证的路线，优先执行独立项或补一个最小验证，不要只换关键词。'),
    18: ('rebuild', 3, '请从断点重新核对依赖，只做能改变结论的验证、修改或派工；条件未变不重试。'),
    24: ('guide', 3, '请收敛范围，列出已验证成果、剩余缺口和恢复条件；没有独立可执行项就交付。'),
    32: ('converge', 4, '停止反复查询。请据实交付已有成果、未验证项和恢复条件，不能声称全部完成。'),
}


def before_turn(node, tree, calls):
    """只拦仍在重复查询的整轮。新目标交给原工具核权、执行、防重，直到回执才结算。"""
    state = _state(node, tree)
    if not calls or all(c.get('tool') in _STATUS for c in calls) or not all(tracked(c) for c in calls):
        return None
    # 不让一次新分页替整批搜索续命，但保留纯精读和任何真正的新验证机会。
    only_reads = True
    new_read = False
    for call in calls:
        tool, args = call.get('tool'), call.get('args') or {}
        probe = _probe(tool, args)
        if not probe:
            only_reads = False
        elif probe not in state.get('probes', ()):
            if _test(tool, args):
                return None
            new_read = True
    if new_read and (only_reads or state.get('no_result', 0) < 32 or not _blocked_goal(node, tree or {})):
        return None
    return guidance(node, tree)


def guidance(node, tree=None):
    """组装上下文前取上一轮提示。L1–L3 每个有回执的轮次只发一次；L4 保留收敛判断。"""
    state = _state(node, tree)
    tree = tree or {}
    if 'call' not in state or state.get('poll') or _waiting(node, tree):
        return None
    info = summary(node)
    count, level = info['no_gain'], info['level']
    if level == 4:
        state['notified'] = True
        reason = f'连续 {count} 轮工具回执无新增，停止重复操作并收敛交付'
        return dict(action='converge', reason=reason, hint=reason + '。请汇总已有成果、验证证据与未解决事项，不能把未核实内容说成已完成。',
                    level=4, count=count)
    result = info['no_result']
    if state.get('reading') and result < 32:
        return None
    checkpoint = _CHECKPOINTS.get(min(result, 32))
    short_hint = level and count % 2 == 0
    if checkpoint and (result >= 32 or not (state.get('notified') or short_hint)) and _blocked_goal(node, tree):
        action, severity, advice = checkpoint
        # 仍有可执行阶段时只提示转向独立项，不要求用户确认，也不抢先交付。
        if action == 'converge' and any(s['status'] in ('进行中', '待办') for s in tree['work_plan']['stages']):
            if state.get('notified') or state.get('reading') or (result - 32) % 12:
                return None
            action, severity, advice = 'guide', 3, '暂停受阻路线，先核对并推进不依赖它的进行中或待办事项。'
        state['notified'] = True
        reason = f'受阻工程连续 {result} 轮没有新增目标证据'
        verdict = dict(action=action, level=severity, count=result, reason=reason, hint=reason + '。' + advice)
        if action == 'converge':
            verdict['goal_stalled'] = True
        return verdict
    if state.get('notified'):
        return None
    if short_hint:
        state['notified'] = True
        reason = f'连续 {count} 轮工具回执无新增'
        advice = ('请复用现有信息，只补查尚未覆盖的内容。', '请换用能验证具体缺口的方法，或基于现有结果交付。',
                  '请停止重复查询和改写计划，按已验证成果、缺口及阻塞汇总。')[level - 1]
        return dict(action='rebuild' if level == 3 else 'guide', level=level, reason=reason,
                    hint=reason + '。' + advice, count=count)
    if not count and info['no_result'] and info['no_result'] % 12 == 0:
        state['notified'] = True
        reason = f"连续 {info['no_result']} 轮尚无实质成果或验证证据"
        return dict(action='guide', level=1, reason=reason, count=info['no_result'],
                    hint=reason + '。请整理已知事实和待核对问题；若仍需调研，只补查关键缺口。')
    return None
