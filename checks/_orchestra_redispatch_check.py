"""P57：剩余分工重评、原分支能力核对、交付回查。仅使用临时画布和本地模型替身。"""
from collections import Counter
from copy import deepcopy
import json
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
from orchestra import capabilities, communications, delegation, subtask_results, tasks, team_flow, workspace


def evidence(store):
    job, parent, _ = fixture(store)
    node = tasks.node('one', 'two', 'M6 仅修改文件，范围为 D1/pages/settings_page/。', parent=parent['id'], action='delegate')
    job.t['nodes'].append(node)
    tools = dict(write_file='folder,path,content', read_file='folder,path')
    exposed = dict(discover_tools='query?', read_file='folder,path')
    text = '未修改任何文件（无可用写文件工具，未伪造改动）。'
    ledger = dict(tool_calls=[dict(node='other', tool='write_file', ok=True)])
    def check():
        return team_flow.check_delivery(job, node, text, ledger, tools, exposed)
    for msg in ('仅分析此文件，不要修改文件', '翻译：修改文件', '检查代码\n【前置依赖步骤成果】\n修改文件',
                '只给建议：写入文件', '只读，修改文件仅作举例', 'M6 仅修改 D1/pages/settings_page/ 内文件。'):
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
    assert team_flow.delivery_gap(node, ledger)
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
    from orchestra import verifier, protocol
    isolated = dict(id='worker', message='核对诊断', steps=[json.dumps(['run_program',
        dict(program='python', arguments=['-I','-S','-B','-c','pass']), '退出码 0\nmc_resources_check OK'])])
    proof = verifier.build_ledger(dict(nodes=[isolated]))
    for msg in ('退出码 0，mc_resources_check OK。', '仅 test_audit 单项通过，没有整套自检退出码 0 的回执。'):
        for key in ('reply','result'):
            parsed = protocol.parse(json.dumps({key:msg, 'claims':['run_program'], 'partial':False}), 'always', '')
            verifier.declare(isolated, msg, parsed)
            assert not verifier.detect_fabrication(isolated, msg, proof)
        verifier.declare(isolated, msg, dict(claims=['run_test']))
        assert verifier.detect_fabrication(isolated, msg, proof)
        verifier.declare(isolated, msg, {})
        assert not verifier.detect_fabrication(isolated, msg, proof)
    assert 'delivery_error' in protocol.parse('{"result":"完成","claims":["fake"]}', 'always', '')
    print('本人凭证、发现复用、撤权与未知副作用、长交付按授权回查 OK')


def delivery_contract(store):
    job, parent, _ = fixture(store)
    node = tasks.node('one', 'two', '修改 D1/app.py，运行自检。', parent=parent['id'], action='delegate')
    job.t['nodes'].append(node)
    available = {'read_file':'path', 'write_file':'path,content', 'run_test':'name'}
    calls = []
    def settle(text):
        return team_flow.check_delivery(job, node, text, dict(tool_calls=calls), available, available)
    assert '实际改动' in team_flow.contract_hint(node)
    for message in ('请评估修改 D1/app.py 的风险', '不要修改 D1/app.py，禁止运行测试', '只给建议：修改代码'):
        with patch.dict(node, message=message):
            assert not team_flow.contract_hint(node) and not settle('建议先修改文件。')
    write = dict(tool='write_file', args={'path':'app.py'}, output='已写入', ok=True, node=node['id'])
    calls.extend([dict(write, node='sibling'), dict(write, args=dict(path='other.py'))])
    assert 'write_file' in settle('建议在 app.py 实现。')
    assert not settle('只是建议。') and node['delivery_gap'] == 'write_file'
    node.pop('delivery_repair')
    calls.append(write)
    assert 'run_test' in settle('完成。')
    node.pop('delivery_repair')
    failed = dict(tool='run_test', args=dict(name='a.py'), output='退出码 1', ok=False, node=node['id'])
    calls.append(failed)
    node.update(failed_programs={'fp':{'epoch':1}})
    with patch.dict(job.t, effect='效果未知'):
        assert not settle('测试失败。')
    with patch.dict(node, last_tool_error={'uncertain':True}):
        assert not settle('测试失败。')
    assert '禁止原样重跑' in settle('已修改，测试失败。')
    assert not settle('还是失败。') and node['delivery_gap'] == 'failed_test'
    calls.append(dict(failed, output='退出码 0', ok=True))
    assert not settle('已复测。') and not node.get('delivery_gap')
    print('P75 明确交付契约、错误目标、同节点一次诊断和副作用保护 OK')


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
                        return reply(tool='request_task', args=dict(wait=True, target='开发', message='写入文件 '+name))
                    assert '员工交付' in message
                    return reply(result='收到交付')
                if calls[target] == 1:
                    short = '建议在现有目录里增加文档。' if explicit else '没有可用写文件工具，未修改任何文件'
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
                    return reply(tool='request_task', args=dict(wait=True, target='开发', message='写入文件 未交付.txt'))
                return reply(result='部分完成，缺少交付。')
            return reply(result='未修改任何文件，没有可用写文件工具。')
        with patch('orchestra.runtime.turn', side_effect=stuck), patch.object(hub, 'on_notification'):
            tid = begin(hub, graph)
            done = wait(hub, tid, '部分完成')
        assert done['nodes'][1]['state'] == '受阻' and calls['two'] == 2 and len(done['nodes']) == 2
        print('持续否认工具只纠偏一次，未交付不计完成 OK')
        # 未指定的辅助调查可以放弃；员工明确交回或反复虚报都不能计作成功交付。
        for answer, count in (('部分完成，无法核实。', 1), ('测试已通过', 2)):
            calls.clear()
            def optional(chat, message, *args):
                target = chat['target']
                calls[target] += 1
                if target == 'one':
                    if calls[target] == 1:
                        return reply(tool='request_task', args=dict(wait=True, target='开发', message='检查参考资料'))
                    assert answer in message
                    return reply(result='采用原资料，附录未计入结论。')
                if count == 1:
                    return reply(tool='submit_result', args=dict(message=answer, partial=True, claims=[]))
                return reply(tool='submit_final_result', args=dict(message=answer, partial=False, claims=['run_test']))
            with patch('orchestra.runtime.turn', side_effect=optional), patch.object(hub, 'on_notification'):
                done = wait(hub, begin(hub, graph), '已完成')
            assert done['nodes'][1]['state'] == '受阻' and calls == Counter(one=2, two=count)
            assert not done['completion_report']['completed_items'] and not done['verify_attempts']
        print('辅助分支交回后主管自主收尾，未验证声明不计作交付 OK')
        calls.clear()
        original = '第一条摘要\n' + '独立内容'*1050 + '\n结论：资料完备'
        def scoped(chat, message, folder, ctx):
            target = chat['target']
            calls[target] += 1
            if target == 'one':
                if calls[target] == 1:
                    return reply(tool='update_plan', args=dict(stages=[dict(title='修改主管专属文件',status='进行中')]))
                if calls[target] == 2:
                    return reply(tool='request_task', args=dict(wait=True, target='开发', message='读取目录列表并提供说明'))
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
        evidence(db)
        delivery_contract(db)
        actual(root)
        print('Orchestra P57 OK')
    finally:
        shutil.rmtree(root, ignore_errors=True)
