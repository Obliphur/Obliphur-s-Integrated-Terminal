"""P39 独立重放节点内工具流，不调用模型、命令或工作区。"""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from orchestra import loop_guard, scheduler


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


if __name__ == '__main__':
    positive()
    negative()
    recall_coverage()
    bounded()
    post_edit_verify_nudge()
    print('Orchestra P39 节点内工具循环与纠偏 OK')
