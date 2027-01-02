"""P46 离线检查：协作成果独立管理、全文读取、完成状态常驻与重复次数保留。"""
import json
from pathlib import Path
import shutil
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import tempstore
from orchestra import capabilities, subtask_results, tasks, team_flow, tool_registry, workspace, work_state
from _orchestra_p14_check import setup_org, tool, wait_task


def check_unit():
    parent = tasks.node('main', 'boss', '整合办公室方案')
    c1 = tasks.node('boss', 'emp1', '横向剖面方案', parent=parent['id'], action='delegate', alias='e1')
    c2 = tasks.node('boss', 'emp2', '管理逻辑方案', parent=parent['id'], action='delegate', alias='e2')
    sibling = tasks.node('main', 'other', '无关任务')
    c1['state'] = '已完成'
    c1['batch'] = parent['id']
    c2['state'] = '已完成'
    c2['batch'] = parent['id']
    sibling.update(state='已完成', output='绝密兄弟内容')

    long_plan = '横向剖面布局方案\n' + ('人物互动与服装细节。\n' * 160) + '结论：优先完成纵向分层与角色动作。'
    assert len(long_plan) > 1600
    short_plan = '管理逻辑与风险：\n' + ('数据语义清晰，实施成本可控。\n' * 12)
    assert len(short_plan) < 500
    rev1 = subtask_results.record_output(c1, long_plan)
    assert rev1 == 1
    assert subtask_results.record_output(c1, long_plan) == 1
    subtask_results.record_output(c2, short_plan)
    tree = dict(id=parent['id'], nodes=[parent, c1, c2, sibling], scheduled=False)
    rooms = {'boss': {'name': '主管'}, 'emp1': {'name': '员工-1'}, 'emp2': {'name': '员工-2'}}

    # 元数据与独立常驻区块：短成果完整内联，长成果保留摘要 + 未读提示
    m1 = subtask_results.meta(tree, parent, c1, rooms)
    m2 = subtask_results.meta(tree, parent, c2, rooms)
    assert m1['truncated'] and m1['preview_length'] == 600 and not m1['already_read']
    assert not m2['truncated'] and m2['preview_length'] == len(short_plan)
    assert '横向剖面' in m1['summary'] and '结论' in m1['summary']

    section, stats = subtask_results.format_section(tree, parent, rooms, char_budget=4000)
    assert stats['all_done'] and stats['inline_count'] == 1 and stats['summary_count'] == 1
    assert '均已完成' in section and short_plan in section and c1['id'] in section
    assert subtask_results.read_state(parent, c2)['already_read']
    assert not subtask_results.read_state(parent, c1)['already_read']

    # 12,000+ 字分页完整读取
    huge = '设计规范\n' + ''.join(f'章节 {i:04d} 内容细节\n' for i in range(1100)) + '最终结论：全部通过'
    assert len(huge) > 12000
    rev2 = subtask_results.record_output(c1, huge)
    assert rev2 == 2
    subtask_results.mark_read(parent, c1, 0, 50)
    # 模拟 JSON 持久化与恢复
    reloaded = json.loads(json.dumps(tree))
    rp, rc1 = reloaded['nodes'][0], reloaded['nodes'][1]
    assert subtask_results.read_state(rp, rc1)['ranges'] == [[0, 50]]
    # 分页读完
    collected = []
    offset = 0
    while offset < len(huge):
        chunk = subtask_results.read(reloaded, rp, dict(task_id=rc1['id'], offset=offset, limit=5000), rooms)
        body = str(chunk).split('\n', 1)[1]
        collected.append(body)
        offset = chunk.end
    assert ''.join(collected) == huge
    assert subtask_results.read_state(rp, rc1)['already_read']

    # 版本递增后自动重置已读
    subtask_results.record_output(rc1, huge + '\n修订版补充')
    rs_new = subtask_results.read_state(rp, rc1)
    assert rs_new['revision'] == 3 and not rs_new['already_read'] and rs_new['unread_chars'] == len(huge) + 6

    # 越权读取拦截（兄弟节点/未知编号）
    for bad in (sibling['id'], 'nonexistent', ''):
        try:
            subtask_results.read(reloaded, rp, dict(task_id=bad), rooms)
            raise AssertionError(f'应拦截越权读取: {bad}')
        except ValueError:
            pass

    # 工具注册与只读权限
    assert 'read_subtask_result' in workspace.OPS
    assert 'read_subtask_result' in capabilities._READ
    hints = tool_registry.hints({'read_subtask_result': workspace.OPS['read_subtask_result']})
    assert 'read_subtask_result' in hints

    # 重复工具步骤去重保留次数（忽略 inspect_subtasks 的纯耗时变化）
    poll1 = json.dumps(['inspect_subtasks', {}, json.dumps({'subtasks': [{'id': c1['id'], 'state': '已完成', 'calls': 2, 'revision': 1, 'elapsed_seconds': 10.1}]})], ensure_ascii=False)
    poll2 = json.dumps(['inspect_subtasks', {}, json.dumps({'subtasks': [{'id': c1['id'], 'state': '已完成', 'calls': 2, 'revision': 1, 'elapsed_seconds': 25.9}]})], ensure_ascii=False)
    poll3 = json.dumps(['inspect_subtasks', {}, json.dumps({'subtasks': [{'id': c1['id'], 'state': '已完成', 'calls': 2, 'revision': 1, 'elapsed_seconds': 40.3}]})], ensure_ascii=False)
    parent['steps'] = [poll1, poll2, poll3]
    text, st = work_state.context_with_stats(tree, parent, {'id': 'boss', 'mounts': [], 'level': 0}, 32000)
    assert '近期重复执行 3 次' in text
    assert st['repeated_ops'] == 2 and st['dedup_chars'] > 0


def check_replay(root):
    """回放办公室讨论任务：1,601 + 404 字交付后连读 >41,401 字源码，主管仍保留完整完成状态与全文读取能力。"""
    hub, graph = setup_org(root)
    emp1_text = ('横向剖面布局方案：\n' + ('空间层次与人物互动服化道细节说明。' * 105) + '完毕。')[:1601]
    emp2_text = ('管理逻辑与数据语义说明，实施成本与风险分析：' * 25)[:404]
    assert len(emp1_text) == 1601 and len(emp2_text) == 404

    boss_turns = []
    def model(chat, msg, folder, ctx):
        who = chat['target']
        if who == 'two':
            return json.dumps(dict(result=emp1_text), ensure_ascii=False), 'mock', 'mock'
        if who == 'design':
            return json.dumps(dict(result=emp2_text), ensure_ascii=False), 'mock', 'mock'
        boss_turns.append(msg)
        step = len(boss_turns)
        if step == 1:
            return json.dumps(tool('dispatch_parallel', wait=True, items=[
                dict(target='开发', message='出横向剖面方案'),
                dict(target='设计', message='出管理逻辑方案'),
            ]), ensure_ascii=False), 'mock', 'mock'
        if step == 2:
            # 模拟读入大量源码（>41,401 字），随后检查协作成果仍常驻
            assert '均已完成' in msg and emp2_text in msg
            return json.dumps(tool('inspect_subtasks', include_steps=True), ensure_ascii=False), 'mock', 'mock'
        if step == 3:
            # 使用 read_subtask_result 读取员工-1 完整方案
            tree = hub.main.tasks.load(next(iter(hub.jobs)))
            c1 = next(c for c in tree['nodes'] if c.get('target') == 'two')
            return json.dumps(tool('read_subtask_result', task_id=c1['id'], offset=0, limit=3000), ensure_ascii=False), 'mock', 'mock'
        # 确认读到了完整 1601 字且未丢失员工-2（工具回执 JSON 中换行会转义为 \\n）
        assert (emp1_text in msg or json.dumps(emp1_text, ensure_ascii=False)[1:-1] in msg)
        assert emp2_text in msg and '均已完成' in msg
        return json.dumps(dict(result='已完整整合两位员工方案'), ensure_ascii=False), 'mock', 'mock'

    try:
        req = dict(op='queue', source='main', target='one', revision=graph['revision'], message='整理办公室改造方案', reset=True)
        with patch('orchestra.runtime.turn', side_effect=model):
            tid = hub.request(req)['id']
            wait_task(hub, tid)
        tree = hub.main.tasks.load(tid)
        assert tree['status'] == '已完成'
        assert '已完整整合' in tree['nodes'][0]['output']
        # 额外验证：注入 45,000 字源码步骤后，协作成果区块依然完整保留
        boss = tree['nodes'][0]
        boss['steps'].extend([json.dumps(['read_file', {'path': f'm{i}.py'}, 'x' * 5000]) for i in range(9)])
        sec, st = subtask_results.format_section(tree, boss, hub.main.rooms if hasattr(hub.main, 'rooms') else None)
        c1 = next(c for c in tree['nodes'] if c.get('target') == 'two')
        assert st['all_done'] and emp2_text in sec and c1['id'] in sec and '已全文读取' in sec
    finally:
        hub.close()


if __name__ == '__main__':
    check_unit()
    root = Path(tempstore.mkdtemp('misc', prefix='orchestra-p46-'))
    try:
        check_replay(root)
        print('Orchestra P46 OK')
    finally:
        shutil.rmtree(root, ignore_errors=True)
