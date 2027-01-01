"""P39 独立重放节点内工具流，不调用模型、命令或工作区。"""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from orchestra import loop_guard, progress_eval, scheduler, source_tools, work_state


READ = ('read_file', {'path': 'orchestra/desktop.py'}, '桌面入口源码')
DIFF = ('run_program', {'program': 'git', 'arguments': ['diff']}, '退出码 0\n差异内容')
TEST = ('run_test', {'name': '_orchestra_check.py'}, '退出码 1\n尚未通过')


def replay(sequence, *, elapsed=0):
    node, signals = {}, []
    for step, tool in enumerate(sequence, 1):
        node['calls'] = step
        result = loop_guard.observe(node, *tool, elapsed=elapsed)
        if result['action'] != 'continue':
            signals.append((step, result['action'], result['period'], result['hint']))
            if result['action'] == 'stop':
                break
        # 每一步模拟一次持久化和恢复。
        node = json.loads(json.dumps(node))
    assert [s[1] for s in signals] == ['guide', 'guide', 'stop'], signals
    assert signals[0][3] != signals[1][3] and '请示' in signals[1][3] and '停止' in signals[2][3]
    assert [r['action'] for r in node['loop_history']] == ['guide', 'guide', 'stop']
    return [s[0] for s in signals], [s[2] for s in signals], signals[0][3]


def desktop(jitter):
    for i in range(6):
        move = i if jitter else 0
        yield 'read_file', dict(path='.\\orchestra\\desktop.py', start_line=1+move, end_line=100+move), f'入口 {move}'
        yield 'list_files', dict(path='orchestra'), 'desktop.py'
        yield 'run_program', dict(program='git', arguments=['grep', 'main'], timeout=10+move), '退出码 0\n入口'
        yield 'read_file', dict(path='main.py'), '启动代码'
        yield 'search_files', dict(query='Desk', limit=10+move), '入口位置'
        yield 'read_file', dict(path=f'other{move}.py'), f'路径与内容也有一项变化 {move}'
        flags = ['--no-color'] if move % 2 else []
        yield 'run_program', dict(program='git.exe', arguments=['diff', *flags]), DIFF[2]


def positive():
    for jitter in (False, True):
        steps, periods, first = replay(desktop(jitter))
        assert steps == [14, 21, 28] and periods == [7]*3 and 'Git' in first, (steps, periods)
        print('桌面入口 + Git diff，微变' if jitter else '桌面入口 + Git diff，原样', steps, periods)
    for period in range(2, 17):
        block = [('read_file', dict(path=f'{i}.py'), '内容') for i in range(period)]
        steps, periods, _ = replay(block * 7)
        assert periods == [period]*3, (period, steps, periods)
    for tool, word in [(READ, '符号'), (DIFF, '差异'), (TEST, '退出码'),
                       (('search_files', dict(query='目标'), '无命中'), '上游')]:
        steps, periods, first = replay([tool] * 12)
        assert steps == [4, 7, 10] and periods == [1]*3 and word in first
    for tool, word in [(('git', dict(action='diff'), '未暂存差异'), 'Git'),
                       (('project_test', dict(action='run'), '退出码 1'), '错误')]:
        steps, _, first = replay([tool] * 12)
        assert steps == [4, 7, 10] and word in first
    for stream in ([('search_code', dict(query='Desk' if i % 2 else 'desk', context=i % 3), '命中') for i in range(12)],
                   [('read_file', dict(path='a', ranges=[[1+i, 120+i]]), str(i)) for i in range(12)],
                   [('run_program', dict(program='pytest', arguments=['unit']), f'退出码 1\n耗时 {i}.32s') for i in range(12)]):
        assert replay(stream)[0] == [4, 7, 10]
    # 每七步只有两个锚点重现，其余五步都不同，不要求整段重复才纠偏。
    irregular = [tool for i in range(8) for tool in
                 [READ, DIFF, *(('read_file', dict(path=f'{i}-{j}.py'), '其他') for j in range(5))]]
    steps, periods, _ = replay(irregular)
    assert steps == [22, 29, 36] and periods == [7]*3, (steps, periods)
    print('仅每七步的两个锚点重复', steps)
    empty = [('search_files', dict(query=f'不同查询{i}'), '无命中') for i in range(60)]
    slow, normal = replay(empty, elapsed=10)[0], replay(empty)[0]
    assert normal == [24, 27, 30] and slow == [12, 15, 18]
    print('长期无新证据，默认 / 每步耗时 10 秒', normal, slow)


def quiet(node, tool, **kw):
    result = loop_guard.observe(node, *tool, **kw)
    assert result == dict(action='continue', hint='', period=0), result


def negative():
    for mode in ('页', '文件', '结果', '写测', '版本', '阶段', '插话', '答复', '提交'):
        node = {}
        for i in range(80):
            if mode == '页':
                quiet(node, ('read_file', dict(path='a', start_line=20*i+1, end_line=20*i+20), '相同内容'))
            elif mode == '文件':
                quiet(node, ('read_file', dict(path=f'{i}.py'), '相同内容'))
            elif mode == '结果':
                quiet(node, (*READ[:2], f'新内容 {i}'))
                quiet(node, (*DIFF[:2], f'退出码 0\n差异 {i}'))
            elif mode == '写测':
                quiet(node, READ)
                quiet(node, ('write_file', dict(path='a', content=str(i)), '已写入 a'))
                quiet(node, TEST)
            else:
                if mode == '版本':
                    node['file_versions'] = {'key': str(i)}
                elif mode == '阶段':
                    node['best_done'] = i
                elif mode == '插话':
                    node.setdefault('instructions', []).append(dict(id=i, message='新提示'))
                elif mode == '答复':
                    node['reply'] = f'答复{i}'
                else:
                    quiet(node, ('create_artifact', {}, '确认落账'), changed=True)
                for _ in range(3):
                    quiet(node, READ)
    class Selection(str):
        pass
    node = {}
    for i in range(80):
        section = Selection('本段内容不变')
        section.version = f'版本{i}'
        quiet(node, ('read_file', dict(path='a', head=30), section))
        quiet(node, ('search_code', dict(query='Desk', offset=i), f'命中{i}'))
    node = {}
    for i in range(80):
        quiet(node, ('search_code', dict(query='Desk', offset=i), f'命中{i}'))
    # 两次提示不是永久罚分，实质进展后须重新给两次机会。
    for changed in (True, False):
        node = {}
        for _ in range(7):
            loop_guard.observe(node, *READ)
        assert node['loop_guard']['strikes'] == 2
        if changed:
            quiet(node, ('edit_file', {}, '变更'), changed=True)
        else:
            loop_guard.reset(node)
        for _ in range(3):
            quiet(node, READ)
        assert loop_guard.observe(node, *READ)['action'] == 'guide'
        assert [h['level'] for h in node['loop_history']] == [1, 2, 1]
    # 连续 8 次 read_result（即便不同 id/limit）不得洗白 strikes。
    node = {}
    for _ in range(4):
        loop_guard.observe(node, *READ)
    assert node['loop_guard']['strikes'] == 1
    for i in range(8):
        loop_guard.observe(node, 'read_result', {'id': f'R{i:04d}', 'limit': 1000 + i}, f'内容{i}')
    assert node['loop_guard']['strikes'] >= 1, node['loop_guard']
    node = {'steps': ['同一状态']}
    for expected in (False, False, True):
        quiet(node, ('get_task_status', {}, []))
        assert scheduler.stalled(node, ['poll']) == expected
    loop_guard.reset(node)
    assert 'loop_guard' not in node and len(node['recent_turns']) == 3


def recall_coverage():
    node = {}
    def read(i, start, end):
        return loop_guard.observe(node, 'read_result', {'id': f'R{i}'},
                                  f'历史资料 R{i}，字符 {start}:{end}/100000', elapsed=10)
    for i in range(4):
        read(i, 0, 1000)
        read(i, 1000, 2000)
    actions = []
    for j in range(25):
        node['calls'] = 1 + j // 5
        result = read(j % 4, 30 * j, 1980 - 25 * j)
        if result['action'] != 'continue':
            actions.append(result['action'])
            if result['action'] == 'stop':
                break
    assert actions == ['guide', 'guide', 'stop'], actions
    assert node['loop_history'][0]['reason'] == 'recall'
    loop_guard.reset(node)
    for i in range(80):
        assert read(0, i * 500, i * 500 + 1000)['action'] == 'continue'
    assert all(row['fresh'] for row in node['loop_guard']['window'])


def bounded():
    node = {}
    for call in range(1, 25):
        node['calls'] = call
        for step in range(12):
            result = loop_guard.observe(node, 'read_file', {'path': '私有路径'}, '私有内容' * 1000)
            if step == 3 and call % 3 == 1:
                assert result['action'] == 'guide'
        if call % 3 == 0:
            assert node['loop_history'][-1]['action'] == 'stop'
            loop_guard.reset(node)
    assert [r['action'] for r in node['loop_history']] == ['guide', 'guide', 'stop'] * 4
    for i in range(500):
        quiet(node, ('read_file', {'path': f'私有路径{i}.py'}, f'私有内容{i}'))
    data = json.dumps(node, ensure_ascii=False)
    assert '私有' not in data and len(data) < 8000, len(data)
    print('窗口及纠偏历史上限', len(node['loop_guard']['window']), len(node['loop_history']), '实测序列化长度', len(data))


def post_edit_verify_nudge():
    node = {'evidence': [['write_file', {'path': 'a.py'}, '已写入', True]], 'calls': 0}
    last = None
    for i in range(1, 7):
        node['calls'] = i
        last = loop_guard.observe(node, 'run_program', {'program': 'python', 'arguments': ['-c', f'print({i})']}, f'退出码 0\nok {i}')
        if i < 6:
            assert last['action'] == 'continue', (i, last)
    assert last['action'] == 'guide' and '反复执行等价验证' in last['hint'], last
    assert node['loop_guard']['strikes'] == 0
    # 后续产生新改动（changed=True）时计数器清零，不会误报
    reset_res = loop_guard.observe(node, 'edit_file', {'path': 'a.py'}, '已编辑', changed=True)
    assert reset_res['action'] == 'continue' and node['loop_guard']['verify_pass'] == 0


def line_coverage():
    node = dict(work_scope='工作区甲', calls=0)

    def read(spans, expected, *, path='a/b', total=200, version='甲', **kwargs):
        node['calls'] += 1
        out = source_tools.ReadResult(f'正文{node["calls"]}', version, spans, total)
        loop_guard.observe(node, 'read_file', dict(path=path, **kwargs), out)
        assert progress_eval.summary(node)['kind'] == expected, progress_eval.summary(node)

    read([[1, 10], [15, 20]], 'information')
    read([[8, 17]], 'information')
    read([[1, 5], [6, 20]], 'review', path='a\\b', encoding='UTF_8', folder='D1')
    read([[2, 19]], 'review', fresh=True)
    assert progress_eval.summary(node)['no_gain'] == 2
    read([[2, 20]], 'information', path='A/b')
    read([[2, 20]], 'information', encoding='gbk')
    read([[2, 20]], 'information', total=201)
    read([[2, 20]], 'information', folder='D2')
    read([[2, 20]], 'information', version='乙')
    read([[2, 20]], 'review')
    node['work_scope'] = '工作区乙'
    read([[2, 20]], 'information')
    progress_eval.clear(node)
    out = work_state.Reused('历史摘要')
    out.ref, out.ranges, out.version, out.total_lines = 'R001', [], '甲', 200
    out.new_lines, out.repeated_lines = 0, 19
    loop_guard.observe(node, 'read_file', {'path': 'a/b'}, out, reused=True)
    assert progress_eval.summary(node) == dict(kind='review', no_gain=1, no_result=1, level=0)
    node['calls'] += 1
    out.new_lines, out.ranges = 1, [[21, 21]]
    loop_guard.observe(node, 'read_file', {'path': 'a/b'}, out)
    assert progress_eval.summary(node)['no_gain'] == 0
    # 并发取回同一缺口时，两个读取器都会报告 new_lines=1，后到的回执不再次计入。
    assert progress_eval.observe(node, 'read_file', {'path': 'a/b'}, out) == 'review'
    read([[21, 21]], 'review')
    for i in range(80):
        read([[j, j] for j in range(1, 101, 2)], 'information', path=f'私有路径{i}')
    saved = json.dumps(node['progress_eval'], ensure_ascii=False)
    assert '正文' not in saved and '私有' not in saved and len(saved) < 12000


def combined_rounds():
    # 宿主在树锁内依次登记并行回执，完成顺序和中途 JSON 恢复都不影响一轮的计数。
    for reverse in (False, True):
        node = {'calls': 1}
        steps = [READ, TEST, ('update_plan', {'reason': '润色'}, '说明变化')]
        for receipt in (steps[::-1] if reverse else steps):
            loop_guard.observe(node, *receipt)
            node = json.loads(json.dumps(node))
        progress_eval.plan(node, False)
        assert progress_eval.summary(node) == dict(kind='evidence', no_gain=0, no_result=0, level=0)
        node['calls'] += 1
        for _ in range(6):
            loop_guard.observe(node, *READ)
            progress_eval.plan(node, False)
        assert progress_eval.summary(node) == dict(kind='review', no_gain=1, no_result=1, level=0)
        progress_eval.plan(node, True)
        assert progress_eval.summary(node) == dict(kind='work', no_gain=0, no_result=0, level=0)
        node['calls'] += 1
        progress_eval.plan(node, False)
        assert progress_eval.summary(node)['kind'] == 'none'
        loop_guard.observe(node, *TEST)
        assert progress_eval.summary(node)['no_gain'] == 1
        node['calls'] += 1
        loop_guard.observe(node, *TEST[:2], '退出码 0\n通过')
        assert progress_eval.summary(node)['kind'] == 'evidence'
        node['calls'] += 1
        loop_guard.observe(node, 'edit_file', {}, '幂等缓存', changed=True, reused=True)
        assert progress_eval.summary(node)['no_gain'] == 1
        loop_guard.observe(node, 'edit_file', {}, '已修改', changed=True)
        assert progress_eval.summary(node)['kind'] == 'work'
        node['calls'] += 1
        loop_guard.observe(node, *TEST)
        assert progress_eval.summary(node)['kind'] == 'evidence'


def converge():
    # 跨工具 A→B→A、等价 Git、无实质更新的计划穿插；同轮多次访问不能提前 stop。
    node, tree = dict(calls=1), dict(nodes=[], write_epoch=0)
    calls = [dict(tool='read_file', args=READ[1]), dict(tool='update_plan', args={})]
    assert loop_guard.evaluate_turn(node, tree, calls=calls)['action'] == 'continue'
    for receipt in (READ, DIFF):
        loop_guard.observe(node, *receipt, tree=tree)
    for i in range(1, 9):
        node['calls'] += 1
        for _ in range(6):
            for receipt in (('git', {'action': 'diff'}, '退出码 0\n[stdout · 12 字节]\n差异内容'), READ):
                assert loop_guard.observe(node, *receipt, tree=tree)['action'] != 'stop'
        progress_eval.plan(node, False)
        node = json.loads(json.dumps(node))
        info = progress_eval.summary(node)
        assert info['no_gain'] == i and info['level'] == i // 2, info
        node['calls'] += 1
        early = progress_eval.guidance(node, tree) if i == 2 else None
        res = early or loop_guard.evaluate_turn(node, tree, calls=calls)
        if i % 2:
            assert res['action'] == 'continue', res
        else:
            assert res['action'] == {2: 'guide', 4: 'guide', 6: 'rebuild', 8: 'converge'}[i], res
            assert res['count'] == i and res['level'] == i // 2 and res['hint'] and res['reason']
            if i < 8:
                node['calls'] += 1
                assert progress_eval.guidance(node, tree) is None
                assert loop_guard.evaluate_turn(node, tree, calls=calls)['action'] == 'continue'
    for new in ([], [dict(tool='edit_file', args={})], calls + [dict(tool='create_artifact', args={})]):
        assert loop_guard.evaluate_turn(node, tree, calls=new, raw='交付结果')['action'] == 'continue'
    for change in ('指示', '工作区', '写入'):
        restored = json.loads(json.dumps(node))
        current = dict(tree)
        if change == '指示':
            restored['instructions'] = [dict(id='1', message='变更目标')]
        elif change == '工作区':
            restored['work_scope'] = '新工作区'
        else:
            current['write_epoch'] += 1
        assert loop_guard.evaluate_turn(restored, current, calls=calls)['action'] == 'continue'
        assert progress_eval.summary(restored)['no_gain'] == 0
    loop_guard.observe(node, 'edit_file', {}, '已变更', changed=True, tree=tree)
    assert progress_eval.summary(node)['level'] == 0
    loop_guard.reset(node)
    assert 'progress_eval' not in node
    for i in range(1, 37):
        node['calls'] = i
        loop_guard.observe(node, 'search_code', {'query': str(i)}, f'命中{i}')
        hint = progress_eval.guidance(node, tree)
        if i % 12 == 0:
            assert hint and hint['action'] == 'guide' and '调研' in hint['hint']
        assert loop_guard.evaluate_turn(node, tree, calls=calls)['action'] == 'continue'
    assert progress_eval.summary(node)['no_result'] == 36
    print('Orchestra P61 行覆盖、轮合并、一次性提示与无新增收敛 OK')


# 脱敏事件表中保留的第 263～270 轮顺序及相对秒数；不含工具参数、正文或工作区。
# p 计划，g Git 查询，s 搜索，m 文件属性替身，r 读取。时间只用于历史投影，不等待。
FINAL_EVENTS = ((0, 'pg'), (16, 'psgs'), (31, 'pg'), (46, 'pg'),
                (60, 'pmg'), (74, 'pgr'), (90, 'p'), (105, 'pg'))


def history_batches():
    """保留空轮、程序调用位置和末八轮；其余按分段统计重建，不把并行读取当成多轮。"""
    empty = {102,103,152,153,161,217,234}
    programs = {7,12,21,29,41,88,100,117,120,135,136,148,165,179,180,192,222,230}
    # 217 轮后有一次中断。按各段的单独计划、计划+Git、混合批次数交织投影。
    def phase(first, last, plans, pairs, mixed):
        singles = iter(['p','pg'] * min(plans,pairs) + ['p'] * max(0,plans-pairs) + ['pg'] * max(0,pairs-plans))
        mixed = iter(mixed)
        for i in range(first, last+1):
            if i in empty:
                yield ''
            elif i in programs:
                yield 'pt'
            elif i == 231:
                yield 'w'  # 最后一次有效写入
            else:
                yield (next(singles, None) if i % 2 else None) or next(mixed)
        assert next(mixed, None) is None and next(singles, None) is None

    # 前 231 轮 365 读、137 搜索，混合批次中的 Git 有四次不带计划。
    prefix = ['pgrs'] * 51 + ['prs'] * 47 + ['grs'] * 2 + ['rs'] * 13
    prefix += ['prs'] * 3 + ['grs'] * 2 + ['rs'] * 2
    mixed = [ops + 'rr' + ('r' if j < 5 else '') + ('s' if j < 17 else '') for j,ops in enumerate(prefix)]
    head = list(phase(1, 217, 39, 43, mixed[:113])) + list(phase(218, 231, 3, 1, mixed[113:]))
    # 末 39 轮中的 87 读和 15 搜索分散到 11 批；剩余 1 读和 2 搜索来自末八轮事件。
    tail = []
    for j in range(11):
        reads = 'r' * (8 if j < 10 else 7)
        searches = 'ss' if j < 4 else 's'
        tail.append('p' + reads + searches + ('g' if j < 7 else '') + ('m' if j < 3 else ''))
        tail.append('pg' if j < 8 else 'p')
    tail.insert(2, '')
    tail += ['p'] * 8 + [batch for _, batch in FINAL_EVENTS]
    batches = head + tail
    assert len(batches) == 270 and max(map(len, batches)) <= 16
    assert {i for i,b in enumerate(batches,1) if not b} == empty
    assert [batches.count(x) for x in ('p','pg')] == [54,56]
    for segment, counts in ((head[:217], (196,96,94)), (batches[217:], (47,25,23)), (tail, (38,22,22))):
        assert (sum('p' in b for b in segment), sum('g' in b for b in segment),
                sum('p' in b and 'g' in b for b in segment)) == counts
    assert [''.join(batches).count(c) for c in 'rst'] == [453,154,18]
    assert [''.join(tail).count(c) for c in 'rsm'] == [88,17,4]
    return batches


def historical_usage():
    """按历史分段总量均摊，单价固定为基线估价，不能用于推断每轮实际账单。"""
    from orchestra import metering
    rates = dict(input_price=1., cached_price=.25, output_price=3.)
    for rounds, inputs, cached, outputs in ((231,18012825,947872,124265), (31,2338484,118372,15278),
                                            (8,578105,47872,3920)):
        for j in range(rounds):
            usage = {k: total // rounds + int(j < total % rounds) for k, total in
                     [('input_tokens',inputs), ('cached_tokens',cached), ('output_tokens',outputs)]}
            yield metering.measure(dict(usage=usage), '', '', rates)


def mixed_history():
    """全量旁路回放；发现收敛后仍投喂剩余样本以核对统计，不代表允许主管继续消耗。"""
    from _orchestra_reading_check import reading_trace
    from orchestra import metering, work_progress
    node = dict(id='lead', calls=0, work_scope='A')
    tree = dict(nodes=[node])
    reads = hits = checkpoints = evidence = 0
    last_gain = convergence = None
    windows = iter(reading_trace())
    usage = historical_usage()
    for i, batch in enumerate(history_batches(), 1):
        node['calls'] = i
        stats = next(usage)
        metering.add(tree, *stats)
        metering.attribute(tree, node, dict(_compact_limit=250000, _work_budget=64000), stats)
        metering.pressure(tree, node, stats, 250000)
        if i == 217:
            tree = json.loads(json.dumps(tree))
            node = tree['nodes'][0]
            progress_eval.resume(node, tree)
        for c in batch:
            if c == 'p':
                delta = work_progress.update(tree, node, dict(stages=[dict(title='核对',status='进行中',note=str(i))]))
                checkpoints += bool(delta)
                progress_eval.plan(node, bool(delta))
            elif c == 'r':
                key, spans = next(windows)
                args = dict(path=f'file{key if key<23 else key-17}', ranges=spans)
                out = source_tools.ReadResult('节选', f'v{key}', spans, 820 if key<6 else 320)
                result = progress_eval.observe(node, 'read_file', args, out, tree=tree)
                hits += result == 'review'
                reads += 1
            elif c == 'g':
                progress_eval.observe(node, 'git', dict(action='status'), '退出码 0\n状态未变', tree=tree)
            elif c == 's':
                progress_eval.observe(node, 'search_code', dict(query='入口'), '同一命中', tree=tree)
            elif c == 'm':
                progress_eval.observe(node, 'file_manage', {}, '没有变化', tree=tree)
            elif c == 't':
                # 程序内容未留存，模拟不同验证目标，确保真实证据不会被误认作同一次复核。
                kind = progress_eval.observe(node, 'run_test', dict(name=f'check{i}.py'), '退出码 0', tree=tree)
                evidence += kind == 'evidence'
            elif c == 'w':
                assert progress_eval.observe(node, 'apply_patch', {}, '已修改', changed=True, tree=tree) == 'work'
        if not batch:
            continue
        info = progress_eval.summary(node)
        if not info['no_gain']:
            last_gain = i
        if i > 231:
            hint = progress_eval.guidance(node, tree)
            if hint and hint['action'] == 'converge' and convergence is None:
                convergence = i
                assert i - last_gain == 8 and hint['count'] == 8
    assert (reads, hits, checkpoints, evidence) == (453,348,1,18)
    assert convergence and convergence <= 262 and last_gain == convergence - 8
    assert next(windows, None) is None and next(usage, None) is None
    assert progress_eval.summary(node)['no_gain'] == 270 - last_gain
    assert (tree['in_tokens'], tree['cached_tokens'], tree['out_tokens']) == (20929414,1114116,143463)
    assert abs(tree['cost_est'] - 20.524216) < 1e-9 and not tree['estimated_turns']
    diag = tree['diagnostics']['work_usage']
    assert diag['above_target'] == 270 and not diag.get('above_threshold')
    assert node['cost_pressure']['level'] == 4
    groups = diag['after_progress']
    assert sum(r['calls'] for r in groups.values()) == 270 and groups['other']['calls'] == 8
    assert abs(sum(r['cost_est'] for r in groups.values()) - tree['cost_est']) < 1e-9
    print('P68 历史分段用量：20929414 输入、1114116 缓存、143463 输出，基线估价归因无重复 OK')
    print(f'P68 重建 270 轮：453 读、348 无新增、243 计划仅初建、121 Git、18 次模拟验证；'
          f'末段第 {last_gain} 轮最后新增，第 {convergence} 轮收敛 OK')


if __name__ == '__main__':
    positive()
    negative()
    recall_coverage()
    bounded()
    post_edit_verify_nudge()
    line_coverage()
    combined_rounds()
    converge()
    mixed_history()
    print('Orchestra P39 节点内工具循环与纠偏 OK')
