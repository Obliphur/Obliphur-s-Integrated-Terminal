"""P47 离线检查：统一空转检测、动态耗时去噪、新旧工具等价轮询、机械循环中止与换模型续办。"""
import json
from pathlib import Path
import shutil
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import tempstore
from orchestra import loop_guard, progress_eval, subtask_results, tasks
from _orchestra_p14_check import setup_org, tool, wait_task


def check_unit():
    rooms = {'one': {'name': '主管'}, 'two': {'name': '员工-1'}}
    boss2 = tasks.node('main', 'one', '整合方案2')
    c2 = tasks.node('one', 'two', '设计B', parent=boss2['id'], action='delegate')
    c2['state'] = '已完成'
    subtask_results.record_output(c2, '乙' * 2000)
    tree2 = dict(id=boss2['id'], nodes=[boss2, c2], scheduled=False)

    actions = []
    tools_seq = [
        [tool('inspect_subtasks', include_steps=True)],
        [tool('get_task_status')],
        [tool('inspect_subtasks')],
        [tool('get_task_status')],
        [tool('inspect_subtasks')],
    ]
    for i, calls in enumerate(tools_seq, 1):
        boss2['calls'] = i
        res = loop_guard.evaluate_turn(boss2, tree2, calls=calls)
        actions.append(res['action'])
        boss2['steps'].append(f'运行耗时 {i}')
    assert actions == ['continue'] * 4 + ['pause']
    assert not boss2.get('suppressed_tools') and boss2['stall_report']['level'] == 4
    assert c2['id'] == boss2['stall_report']['preserved_subtasks'][0]['id']
    assert len(boss2['loop_history']) == 1

    # 下属仍在执行中 → 返回 wait_subtasks（事件等待，零轮询 Token）
    boss3 = tasks.node('main', 'one', '等待中')
    c3 = tasks.node('one', 'two', '运行中', parent=boss3['id'], action='delegate')
    c3['state'] = '执行中'
    tree3 = dict(id=boss3['id'], nodes=[boss3, c3], scheduled=False)
    assert loop_guard.evaluate_turn(boss3, tree3, calls=[tool('inspect_subtasks')])['action'] == 'continue'
    w = loop_guard.evaluate_turn(boss3, tree3, calls=[tool('inspect_subtasks')])
    assert w['action'] == 'wait_subtasks', w


def check_integration(root):
    hub, graph = setup_org(root)
    emp_out = '完整设计正文：' + ('细节说明' * 450)
    assert len(emp_out) > 1800

    # 场景 A：主管连续重复 inspect_subtasks，自主改为 read_subtask_result 并成功交付
    turns_a = []
    def model_recover(chat, msg, folder, ctx):
        if chat['target'] == 'two':
            return json.dumps(dict(result=emp_out), ensure_ascii=False), 'mock', 'mock'
        turns_a.append((msg, set(ctx['tools'])))
        step = len(turns_a)
        if step == 1:
            return json.dumps(tool('request_task', target='开发', message='写方案'), ensure_ascii=False), 'mock', 'mock'
        if step in (2, 3, 4):
            return json.dumps(tool('inspect_subtasks', include_steps=True), ensure_ascii=False), 'mock', 'mock'
        # 模型自主回查，不注入指令
        assert '宿主进度检查' not in msg and 'read_subtask_result' in ctx['tools']
        if step == 5:
            tree = hub.main.tasks.load(next(iter(hub.jobs)))
            c = next(x for x in tree['nodes'] if x.get('target') == 'two')
            return json.dumps(tool('read_subtask_result', task_id=c['id'], offset=0, limit=5000), ensure_ascii=False), 'mock', 'mock'
        return json.dumps(dict(result='已读取并交付完整方案'), ensure_ascii=False), 'mock', 'mock'

    # 场景 B：持续空转直至 L4 保存断点暂停 → 保留诊断与成果 → 换模型/继续任务后带 recovery_guidance 成功完成
    turns_b = []
    def model_pause_then_retry(chat, msg, folder, ctx):
        if chat['target'] == 'two':
            return json.dumps(dict(result=emp_out), ensure_ascii=False), 'mock', 'mock'
        turns_b.append((msg, set(ctx['tools'])))
        if len(turns_b) == 1:
            return json.dumps(tool('request_task', target='开发', message='写方案B'), ensure_ascii=False), 'mock', 'mock'
        if '断点恢复提示' in msg:
            if sum('断点恢复提示' in text for text, _ in turns_b) == 1:
                raise RuntimeError('context_length_exceeded: maximum context window reached')
            return json.dumps(dict(result='恢复后顺利整合完成'), ensure_ascii=False), 'mock', 'mock'
        # 持续轮询，直至机械循环保护触发
        if 'inspect_subtasks' in ctx['tools']:
            return json.dumps(tool('inspect_subtasks'), ensure_ascii=False), 'mock', 'mock'
        return json.dumps(tool('get_task_status'), ensure_ascii=False), 'mock', 'mock'

    try:
        req = dict(op='queue', source='main', target='one', revision=graph['revision'], message='方案整合A', reset=True)
        with patch('orchestra.runtime.turn', side_effect=model_recover):
            tid = hub.request(req)['id']
            wait_task(hub, tid)
        tree_a = hub.main.tasks.load(tid)
        assert tree_a['status'] == '已完成'
        assert not tree_a['diagnostics'].get('auto_recoveries')

        req_b = dict(op='queue', source='main', target='one', revision=graph['revision'], message='方案整合B', reset=True)
        with patch('orchestra.runtime.turn', side_effect=model_pause_then_retry):
            tid_b = hub.request(req_b)['id']
            wait_task(hub, tid_b, '失败')
        tree_b = hub.main.tasks.load(tid_b)
        boss_b = tree_b['nodes'][0]
        assert boss_b.get('stall_report', {}).get('level') == 4
        assert boss_b.get('loop_history')
        assert len(boss_b['stall_report']['preserved_subtasks']) == 1
        # 用 req['profile'] 模拟「更换模型」继续任务（这里选用同一有效 profile 验证链路）
        cur_prof = next(r['profile'] for r in graph['rooms'] if r['id'] == 'one')
        with patch('orchestra.runtime.turn', side_effect=model_pause_then_retry):
            hub.request(dict(op='retry', id=tid_b, rev=tree_b['rev'], profile=cur_prof))
            wait_task(hub, tid_b)
        tree_b2 = hub.main.tasks.load(tid_b)
        assert tree_b2['status'] == '已完成'
        assert sum('断点恢复提示' in text for text, _ in turns_b) == 2
        assert 'recovery_guidance' not in tree_b2['nodes'][0]
        assert '恢复后顺利整合完成' in tree_b2['nodes'][0]['output']
    finally:
        hub.close()


if __name__ == '__main__':
    check_unit()
    root = Path(tempstore.mkdtemp('misc', prefix='orchestra-p47-'))
    try:
        check_integration(root)
        print('Orchestra P47 OK')
    finally:
        shutil.rmtree(root, ignore_errors=True)
