"""只在节点内按模型轮合并宿主回执；不保存正文、命令、路径或模型自述。"""
import hashlib
import json
import posixpath
import re


_KINDS = ('none', 'review', 'information', 'evidence', 'work')
_HISTORY = 48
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
