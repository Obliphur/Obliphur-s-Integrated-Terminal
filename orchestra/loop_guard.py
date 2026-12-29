"""已完成工具的节点内空转探测。只存摘要，不读取工作区，不替代 scheduler.stalled。"""
import hashlib
import json
import posixpath
import re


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
    'other': '列出已取得的证据，选一项未满足的验收条件，只执行能验证它的下一步。',
}


def reset(node):
    """清掉窗口和升级计数；保留有界纠偏记录，不动旧调度器的 recent_turns。"""
    node.pop('loop_guard', None)


def _digest(value):
    if not isinstance(value, str):
        value = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'))
    return hashlib.sha256(value.encode('utf-8', 'surrogatepass')).hexdigest()[:20]


def _context(node):
    # 只看新指示、答复、下级回报；通信已读标志、步骤折叠、模型自述不算进展。
    signals = [node.get('message'), node.get('reply'), node.get('work_decisions')]
    for key in ('instructions', 'progress_reports'):
        rows = node.get(key) or []
        last = rows[-1] if rows else None
        if isinstance(last, dict):
            last = [last.get('id'), last.get('message')]
        signals.append([len(rows), last])
    return _digest(signals)


def _path(value):
    return posixpath.normpath(str(value or '').replace('\\', '/')).casefold()


def _step(name, args, output):
    params = {k: v for k, v in args.items() if k not in _NOISE and v not in (None, '')}
    kind = 'other'
    first = last = 0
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
    elif name in ('run_program', 'run_test', 'run_command', 'project_test', 'git', 'file_diff'):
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
    row = dict(kind=kind, target=_digest([name, params]), result=_digest(output), first=first, last=last)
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
        focus = next(k for k in ('diff', 'read', 'search', 'command', 'other') if k in kinds)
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
        return 'idle', 0, 'other'
    return None


def _hint(reason, period, focus, level):
    problem = {'cycle': f'检测到约每 {period} 步重复操作', 'repeat': '反复访问同一目标且结果未推进',
               'idle': '长时间未取得新的有效证据'}[reason]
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
    if current['kind'] == 'read':
        return not any(_same(current, r) for r in rows)
    if current['kind'] in ('search', 'command', 'diff'):
        return not any(r['result'] == current['result'] for r in rows)
    return False


def observe(node, name, args, output, *, changed=False, elapsed=0.0):
    """每个工具落账后调用。changed 表示确认的实际进展，elapsed 是本次耗时（秒）。"""
    quiet = dict(action='continue', hint='', period=0)
    state = node.get('loop_guard') or {}
    context = _context(node)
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
                                          write=write, window=rows, count=0, seconds=0.0, strikes=0, next_at=0)
    state.update(versions=version_stamp, files=len(versions))
    if changed:
        return quiet
    current['fresh'] = _fresh(current, rows)
    rows.append(current)
    del rows[:-_WINDOW]
    state['count'] += 1
    state['seconds'] = min(120.0, state['seconds'] + max(0.0, elapsed))
    # 纠偏后连续取得一批新证据，后续独立的循环从头提示。
    if state['strikes'] and len(rows) >= 8 and all(r['fresh'] for r in rows[-8:]):
        state.update(strikes=0, next_at=0, seconds=0.0)
    # 同一次模型返回的工具批次不能耗尽两次纠偏机会。
    call = node.get('calls', 0)
    if state['count'] < state['next_at'] or (call and state.get('last_call') == call):
        return quiet
    hit = _detect(state)
    if not hit:
        return quiet
    reason, period, focus = hit
    level = min(3, state['strikes'] + 1)
    state.update(strikes=level, next_at=state['count'] + max(period, 3), last_call=call)
    action = 'stop' if level == 3 else 'guide'
    history = node.setdefault('loop_history', [])
    history.append(dict(action=action, reason=reason, period=period, focus=focus, level=level, step=state['count']))
    del history[:-_HISTORY]
    return dict(action=action, hint=_hint(reason, period, focus, level), period=period)
