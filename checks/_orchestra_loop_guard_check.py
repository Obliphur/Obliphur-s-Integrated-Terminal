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


def mixed_history():
    """按脱敏统计构造等价序列。末八轮保留工具顺序，不使用任务、文件或真实命令。"""
    from orchestra import work_progress
    node = dict(calls=0, work_scope='A')
    tree = dict(nodes=[node])
    # 尾段：38 轮带计划，22 次 Git，32 次读均在已有覆盖内，末轮之后不再发起请求。
    # 末段有一轮无有效回执，放在段首，不计入无增量轮数。
    tail = [''] + ['p'] * 11 + ['pg'] * 7 + ['prgr'] * 8 + ['prrrr'] * 3 + ['prrr']
    tail += ['pg','psgs','pg','pg','pmg','pgr','p','pg']
    assert len(tail) == 39 and ''.join(tail).count('g') == 22
    head = [('p' if i < 205 else '') + ('g' if i < 95 or i >= 227 else '') + 'r' * (2 if i < 190 else 1)
            for i in range(231)]
    seq = ''.join(head + tail)
    assert [seq.count(c) for c in 'prg'] == [243,453,121] and ''.join(tail).count('r') == 32
    reads = hits = checkpoints = 0
    convergence = None
    for i, batch in enumerate(head + tail, 1):
        node['calls'] = i
        for c in batch:
            if c == 'p':
                delta = work_progress.update(tree, node, dict(stages=[dict(title='核对',status='进行中',note=str(i))]))
                checkpoints += bool(delta)
                progress_eval.plan(node, bool(delta))
            elif c == 'r':
                first = reads % 105 + 1
                out = source_tools.ReadResult('节选', 'v1', [[first,first+5]], 110)
                result = progress_eval.observe(node, 'read_file', dict(path='a',start_line=first), out,tree=tree)
                hits += result == 'review'
                reads += 1
            elif c == 'g':
                progress_eval.observe(node, 'git', dict(action='status'), '退出码 0\n状态未变', tree=tree)
            elif c == 's':
                progress_eval.observe(node, 'search_code', dict(query='入口'), '同一命中', tree=tree)
            elif c == 'm':
                progress_eval.observe(node, 'file_manage', {}, '没有变化', tree=tree)
        if i == len(head):
            # 合成一个有效验证检查点，单独考察尾段；之后继续离线投喂以统计未拦截的总覆盖。
            progress_eval.observe(node, *TEST, tree=tree)
            progress_eval.observe(node, 'search_code', dict(query='入口'), '同一命中', tree=tree)
        if i > len(head) and batch:
            hint = progress_eval.guidance(node, tree)
            if hint and hint['action'] == 'converge' and convergence is None:
                convergence = i - len(head) - 1
    assert (reads,hits,checkpoints,convergence) == (453,348,1,8), (reads,hits,checkpoints,convergence)
    print('P61 等价回放 270 轮：453 读、348 无新增、243 计划仅初建、121 Git、尾段第 8 个无增量轮收敛 OK')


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
