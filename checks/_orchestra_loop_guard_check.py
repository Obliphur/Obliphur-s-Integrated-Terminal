"""P39 独立重放节点内工具流，不调用模型、命令或工作区。"""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from orchestra import loop_guard, progress_eval, scheduler, source_tools, work_state


READ = ('read_file', {'path': 'orchestra/desktop.py'}, '桌面入口源码')
DIFF = ('run_program', {'program': 'git', 'arguments': ['diff']}, '退出码 0\n差异内容')
TEST = ('run_test', {'name': '_orchestra_check.py'}, '退出码 1\n尚未通过')


def exact_replay():
    node = dict(id='a', steps=['相同回执'], calls=1)
    tree = dict(nodes=[node])
    call = dict(tool='search_code', args=dict(query='私有查询' * 200))
    def send(*batch):
        return loop_guard.evaluate_turn(node, tree, calls=batch)['action']
    for i in range(100):
        assert send(call,dict(tool='read_file',args=dict(start_line=i))) == 'continue'
        assert send(call) == 'continue'
    for i in range(8):
        assert send(call) == 'continue'
    node['steps'].append('新的回执')
    assert send(call) == 'continue'
    for i in range(8):
        assert send(call) == 'continue'
    node['instructions'] = [dict(message='请继续核实')]
    assert send(call) == 'continue'
    for i in range(8):
        assert send(call) == 'continue'
    assert send(call) == 'pause'
    assert '私有查询' not in str(node) and len(node['loop_history']) == 1
    assert send() == 'continue' and send(call) == 'continue'


def line_coverage():
    node = dict(work_scope='工作区甲', calls=0)

    def read(spans, expected, *, path='a/b', total=200, version='甲', **kwargs):
        node['calls'] += 1
        out = source_tools.ReadResult(f'正文{node["calls"]}', version, spans, total)
        progress_eval.observe(node, 'read_file', dict(path=path, **kwargs), out)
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
    progress_eval.observe(node, 'read_file', {'path': 'a/b'}, out, reused=True)
    assert progress_eval.summary(node) == dict(kind='review', no_gain=1, no_result=1, level=0)
    node['calls'] += 1
    out.new_lines, out.ranges = 1, [[21, 21]]
    progress_eval.observe(node, 'read_file', {'path': 'a/b'}, out)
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
            progress_eval.observe(node, *receipt)
            node = json.loads(json.dumps(node))
        progress_eval.plan(node, False)
        assert progress_eval.summary(node) == dict(kind='evidence', no_gain=0, no_result=0, level=0)
        node['calls'] += 1
        for _ in range(6):
            progress_eval.observe(node, *READ)
            progress_eval.plan(node, False)
        assert progress_eval.summary(node) == dict(kind='review', no_gain=1, no_result=1, level=0)
        progress_eval.plan(node, True)
        assert progress_eval.summary(node) == dict(kind='work', no_gain=0, no_result=0, level=0)
        node['calls'] += 1
        progress_eval.plan(node, False)
        assert progress_eval.summary(node)['kind'] == 'none'
        progress_eval.observe(node, *TEST)
        assert progress_eval.summary(node)['no_gain'] == 1
        node['calls'] += 1
        progress_eval.observe(node, *TEST[:2], '退出码 0\n通过')
        assert progress_eval.summary(node)['kind'] == 'evidence'
        node['calls'] += 1
        progress_eval.observe(node, 'edit_file', {}, '幂等缓存', changed=True, reused=True)
        assert progress_eval.summary(node)['no_gain'] == 1
        progress_eval.observe(node, 'edit_file', {}, '已修改', changed=True)
        assert progress_eval.summary(node)['kind'] == 'work'
        node['calls'] += 1
        progress_eval.observe(node, *TEST)
        assert progress_eval.summary(node)['kind'] == 'evidence'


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
    last_gain = None
    windows = iter(reading_trace())
    usage = historical_usage()
    for i, batch in enumerate(history_batches(), 1):
        node['calls'] = i
        stats = next(usage)
        metering.add(tree, *stats)
        metering.attribute(tree, node, dict(_compact_limit=250000, _work_budget=64000), stats)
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
    assert (reads, hits, checkpoints, evidence) == (453,348,1,18)
    assert next(windows, None) is None and next(usage, None) is None
    assert progress_eval.summary(node)['no_gain'] == 270 - last_gain
    assert (tree['in_tokens'], tree['cached_tokens'], tree['out_tokens']) == (20929414,1114116,143463)
    assert abs(tree['cost_est'] - 20.524216) < 1e-9 and not tree['estimated_turns']
    diag = tree['diagnostics']['work_usage']
    assert diag['above_target'] == 270 and not diag.get('above_threshold')
    assert 'cost_pressure' not in node and 'stall_report' not in node
    groups = diag['after_progress']
    assert sum(r['calls'] for r in groups.values()) == 270 and groups['other']['calls'] == 8
    assert abs(sum(r['cost_est'] for r in groups.values()) - tree['cost_est']) < 1e-9
    print('P68 历史分段用量：20929414 输入、1114116 缓存、143463 输出，基线估价归因无重复 OK')
    print(f'P68 重建 270 轮：453 读、348 无新增、243 计划仅初建、121 Git、18 次模拟验证；'
          f'末段第 {last_gain} 轮最后新增，仅归因不干预 OK')


if __name__ == '__main__':
    exact_replay()
    line_coverage()
    combined_rounds()
    mixed_history()
    print('Orchestra P39 精确重放与诊断隔离 OK')
