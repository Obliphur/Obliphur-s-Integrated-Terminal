"""P57：剩余分工重评、原分支能力核对、交付回查。仅使用临时画布和本地模型替身。"""
from collections import Counter
from copy import deepcopy
from pathlib import Path
import shutil
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import tempstore
from _orchestra_approvals_check import allow, begin
from _orchestra_p14_check import setup_org
from _orchestra_p32_check import reply, wait
from _orchestra_p34_check import fixture
from orchestra import capabilities, communications, delegation, subtask_results, tasks, team_flow


def hints(store):
    job, node, grants = fixture(store, '请安排两名员工分别完成多阶段调研，主管汇总')
    child = tasks.node('one', 'two', '整理第一部分', parent=node['id'], action='delegate')
    job.t['nodes'].append(child)
    assert not delegation.hint(job, node, grants)
    child.update(state='已完成', finished_at=1, output='第一部分')
    plan = job.t['work_plan'] = {'stages':[dict(title='复核第二部分', status='进行中')]}
    before = deepcopy(job.t)
    key, hint = delegation.refresh(job, node, grants, None)
    assert '空闲人选' in hint and '不重派' in hint and 'dispatch_parallel' not in hint
    assert before == job.t
    with patch.object(delegation, '_history', side_effect=AssertionError('无变化不应重排')):
        assert delegation.refresh(job, node, grants, key) == (key, '')
    plan['stages'][0]['title'] = '收集第三部分'
    key, hint = delegation.refresh(job, node, grants, key)
    assert '空闲人选' in hint
    with patch.object(delegation, '_load', return_value=Counter(two=1)):
        key, hint = delegation.refresh(job, node, grants, key)
        assert '甲组' not in hint and '乙组' in hint
    key, hint = delegation.refresh(job, node, grants, key)
    assert '甲组' in hint
    with patch.dict(job.rooms['worker'], paused=True):
        assert '乙组' not in delegation.hint(job, node, grants)
    plan['stages'][0]['status'] = '已完成'
    key, hint = delegation.refresh(job, node, grants, key)
    assert not hint
    communications.enqueue(job.t, node['id'], '追加一项独立调研')
    key, hint = delegation.refresh(job, node, grants, key)
    assert '空闲人选' in hint
    communications.enqueue(job.t, node['id'], '不要委派')
    assert not delegation.refresh(job, node, grants, key)[1]
    print('阶段、交付与忙闲重评，禁止派工和已完结计划不重派 OK')


def evidence(store):
    job, parent, _ = fixture(store)
    node = tasks.node('one', 'two', 'M6 仅修改 D1/pages/settings_page/ 内文件。', parent=parent['id'], action='delegate')
    job.t['nodes'].append(node)
    tools = dict(write_file='folder,path,content', read_file='folder,path')
    exposed = dict(discover_tools='query?', read_file='folder,path')
    text = '未修改任何文件（无可用写文件工具，未伪造改动）。'
    ledger = dict(tool_calls=[dict(node='other', tool='write_file', ok=True)])
    def check():
        return team_flow.check_delivery(job, node, text, ledger, tools, exposed)
    for msg in ('仅分析此文件，不要修改文件', '翻译：修改文件', '检查代码\n【前置依赖步骤成果】\n修改文件'):
        with patch.dict(node, message=msg):
            assert not check() and not node.get('delivery_gap')
    with patch.dict(node, tool_names=['write_file']), patch.dict(tools, {}, clear=True):
        assert not check() and not node.get('discovered_tools')
    with patch.dict(node, last_tool_error={'uncertain':True}):
        assert not check()
    with patch.dict(job.t, effect='未知'):
        assert not check()
    with patch.dict(job.t, limit=2):
        assert not check()
    assert '发现入口' in check() and node['discovered_tools']==['write_file']
    assert not check() and node['delivery_gap'] == 'write_file'
    assert 'write_file' in capabilities.focus({}, tools, '检查目录', node=node)
    assert 'write_file' not in capabilities.focus({}, {'read_file':'path'}, '检查目录', node=node)
    assert team_flow.delivery_gap(node, '好了', ledger)
    ledger['tool_calls'].append(dict(node=node['id'], tool='write_file', ok=True))
    assert not check() and not node.get('delivery_gap')
    original = '结论：已核对。\n' + '长结果'*2400 + '\n建议：按需复核。'
    subtask_results.record_output(node, original)
    parent['tool_names'] = []
    assert team_flow.handback(parent, node) == original
    parent['tool_names'] = ['read_subtask_result']
    assert team_flow.handback(parent, node, {'auto_compact':False}) == original
    handback = team_flow.handback(parent, node)
    assert node['id'] in handback and len(handback)<150 and not subtask_results.read_state(parent, node)['already_read']
    assert original in subtask_results.read(job.t, parent, dict(task_id=node['id'], limit=10000))
    print('本人凭证、发现复用、撤权与未知副作用、长交付按授权回查 OK')


def actual(root):
    hub, graph = setup_org(root)
    try:
        project = root / 'project'
        project.mkdir()
        graph['areas'] = [dict(id='docs', name='资料', color='jade', x=-280, y=0, w=720, h=200, folders=[str(project)])]
        graph['rooms'][2].update(level=2, tool_plan='auto')
        graph = hub.request(dict(op='save_board', board=graph))
        for explicit in (False, True):
            calls = Counter()
            name = ('工具' if explicit else '直接') + '.txt'
            def model(chat, message, folder, ctx):
                target = chat['target']
                calls[target] += 1
                if target == 'one':
                    if calls[target] == 1:
                        return reply(tool='request_task', args=dict(target='开发', message='写入文件 '+name))
                    assert '员工交付' in message
                    return reply(result='收到交付')
                if calls[target] == 1:
                    short = '没有可用写文件工具，未修改任何文件'
                    return reply(tool='submit_final_result', args=dict(message=short)) if explicit else reply(result=short)
                if calls[target] == 2:
                    assert '交付核对' in message and 'write_file' in ctx['tools']
                    return reply(tool='write_file', args=dict(path=name, content='原分支补齐'))
                return reply(result='员工交付')
            with patch('orchestra.runtime.turn', side_effect=model), patch.object(hub, 'on_notification'):
                tid = begin(hub, graph)
                approval = wait(hub, tid, '等待授权')
                assert not (project/name).exists() and len(approval['nodes']) == 2
                allow(hub, approval)
                done = wait(hub, tid, '已完成')
            worker = done['nodes'][1]
            assert worker['delivery_repair']['visible'] and not worker.get('delivery_gap')
            assert calls == Counter(one=2, two=3) and len(hub.main.tasks.file_revisions(tid)) == 1
            assert (project/name).read_text(encoding='utf-8') == '原分支补齐'
        print('普通答复和显式交付均在原节点纠偏一次，真实宿主授权与恢复不绕过 OK')
        calls = Counter()
        def stuck(chat, message, *args):
            target = chat['target']
            calls[target] += 1
            if target == 'one':
                if calls[target] == 1:
                    return reply(tool='request_task', args=dict(target='开发', message='写入文件 未交付.txt'))
                return reply(result='部分完成，缺少交付。')
            return reply(result='未修改任何文件，没有可用写文件工具。')
        with patch('orchestra.runtime.turn', side_effect=stuck), patch.object(hub, 'on_notification'):
            tid = begin(hub, graph)
            done = wait(hub, tid, '部分完成')
        assert done['nodes'][1]['state'] == '受阻' and calls['two'] == 2 and len(done['nodes']) == 2
        print('持续否认工具只纠偏一次，未交付不计完成 OK')
        calls.clear()
        original = '第一条摘要\n' + '独立内容'*1050 + '\n结论：资料完备'
        def scoped(chat, message, folder, ctx):
            target = chat['target']
            calls[target] += 1
            if target == 'one':
                if calls[target] == 1:
                    return reply(tool='update_plan', args=dict(stages=[dict(title='修改主管专属文件',status='进行中')]))
                if calls[target] == 2:
                    return reply(tool='request_task', args=dict(target='开发', message='读取目录列表并提供说明'))
                assert '第一条摘要' in message and '资料完备' in message and original not in message
                assert '交付索引' in message and 'read_subtask_result' in ctx['tools']
                if calls[target] == 3:
                    return reply(tool='update_plan', args=dict(stages=[dict(title='修改主管专属文件',status='已完成',note='仅核对，原文件无需调整')]))
                return reply(result='已汇总')
            assert '修改主管专属文件' not in message and 'write_file' not in ctx['tools']
            return reply(result=original)
        with patch('orchestra.runtime.turn', side_effect=scoped), patch.object(hub, 'on_notification'):
            tid = begin(hub, graph)
            done = wait(hub, tid, '已完成')
        assert done['nodes'][1]['output'] == original and original not in ''.join(done['nodes'][0]['steps'])
        print('主管阶段不影响下属工具裁剪，长交付只存一份原文并可回查 OK')
    finally:
        hub.close()


if __name__ == '__main__':
    root = Path(tempstore.mkdtemp('misc', prefix='orchestra-redispatch-')).resolve()
    try:
        db = tasks.Store(root)
        hints(db)
        evidence(db)
        actual(root)
        print('Orchestra P57 OK')
    finally:
        shutil.rmtree(root, ignore_errors=True)
