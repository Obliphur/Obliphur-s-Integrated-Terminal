"""P44 离线回归：通信工具视图、计划/汇报防重、直属交付和原任务插话。"""
import json
from pathlib import Path
import shutil
import threading
from unittest.mock import patch

from _orchestra_p14_check import setup_org, tool, wait_task
import tempstore
from orchestra import communications, protocol, tasks, team_flow, tool_registry, verifier, work_progress, workspace


def signals():
    tools = {**workspace.OPS, **workspace.SHARE}
    shown = team_flow.visible(tools)
    assert tools.keys() - shown.keys() == {'submit_result', 'dispatch_parallel', 'get_task_status'}
    assert not shown.keys() - tools.keys() and team_flow.visible(shown) == shown
    for name in tools:
        only = {name: tools[name]}
        assert team_flow.visible(only) == only

    node = {}
    plan = dict(stages=[dict(title='核对', status='进行中')])
    assert not team_flow.redundant(node, 'update_plan', plan) and not node
    team_flow.remember(node, 'update_plan', plan)
    same = dict(stages=json.dumps([dict(title=' 核对 ', status='进行中', note='')]), reason='换个说法')
    assert team_flow.redundant(node, 'update_plan', same)
    assert not team_flow.redundant(node, 'update_plan', dict(plan, reason='x'*241))
    changed = dict(stages=[dict(title='核对', status='已完成', note='已核对')])
    assert not team_flow.redundant(node, 'update_plan', changed)
    team_flow.remember(node, 'update_plan', changed)
    assert not team_flow.redundant(node, 'update_plan', plan)
    node['steps'] = [json.dumps(['report_progress', {'message':'甲'}, '执行失败：未送达'])]
    assert not team_flow.redundant(node, 'report_progress', dict(message='甲'))
    for value in ('甲', '乙', '甲'):
        assert not team_flow.redundant(node, 'report_progress', dict(message=value))
        team_flow.remember(node, 'report_progress', dict(message=value))
        assert team_flow.redundant(node, 'report_progress', dict(message=' '+value))
    assert not team_flow.redundant(node, 'notify_user', dict(message='甲'))

    parent = tasks.node('main', 'one', '核查')
    child = tasks.node('one', 'two', '查证', parent=parent['id'], action='delegate')
    tree = dict(nodes=[parent,child])
    child.update(state='已完成', output='下属结果', steps=['私有资料'])
    parent.update(return_result='先前交付', pending={'tool':'原始请求'})
    queued = communications.enqueue(tree, parent['id'], '请复核')
    for values in (dict(state='已接收'), dict(blocked=True), dict(source='other'),
                   dict(provider='portal'), dict(kind='notice'), dict(recipient=True)):
        with patch.dict(child, values):
            assert not team_flow.notify(tree, child)
    assert team_flow.notify(tree, child) and not team_flow.notify(tree, child)
    assert parent['return_result'] == '先前交付' and parent['pending']['tool'] == '原始请求'
    assert communications.pending(tree) == [queued]
    info = team_flow.context(tree, parent)
    assert 'two' in info and '下属结果' not in info and '私有资料' not in info
    parent['steps'].append(json.dumps(['request_task', {}, child['output']], ensure_ascii=False))
    assert not team_flow.context(tree, parent)
    for value in ('改用乙版', '改用乙版', '请复核'):
        communications.enqueue(tree, parent['id'], value)
    assert [r['message'] for r in communications.pending(tree)] == ['请复核', '改用乙版', '请复核']


def stage_updates():
    """P64：旧快照、全量/增量同一份计划，错误批次不得部分生效。"""
    node = dict(id='owner', target='one', message='运行自检', steps=[], evidence=[])
    old = [dict(title='准备', status='进行中'), dict(title='复核', status='待办')]
    tree = dict(nodes=[node], calls=0, work_plan=dict(stages=old, revision=6, updated=1))

    def apply(**args):
        return work_progress.update(tree, node, args)

    def reject(**args):
        snapshot = json.dumps(tree, sort_keys=True)
        try:
            apply(**args)
        except ValueError:
            assert json.dumps(tree, sort_keys=True) == snapshot
            return
        raise AssertionError(args)

    def ids():
        return [r['id'] for r in tree['work_plan']['stages']]

    rename = dict(id='S01', title='准备文件')
    reject(changes=[rename], revision=5)
    reject(changes=[rename, dict(id='S02', status='受阻')])
    assert 'id' not in old[0]
    snapshot = json.dumps(tree, sort_keys=True)
    assert work_progress.active_stage(tree['work_plan'])['id'] == 'S01'
    assert work_progress.next_stage(tree['work_plan']) == '准备'
    assert 'S02' in work_progress.resume_info(tree, node)
    brief = work_progress.plan_gaps(tree)
    assert all(s in brief for s in ('S01', 'revision=6', '剩余 2', 'run_test'))
    assert json.dumps(tree, sort_keys=True) == snapshot
    assert not apply(changes=[rename], revision=6) and ids() == ['S01', 'S02']
    assert not apply(stages=[dict(title='准备资料', status='进行中'), old[1]])
    assert ids() == ['S01', 'S02'] and tree['work_plan']['updated'] == 1
    first, second = tree['work_plan']['stages']
    extra = dict(title='写入', status='待办')
    reject(stages=[extra, second, first])
    reject(stages=[second])
    reject(changes=[rename, rename])
    reject(changes=[rename, dict(id='S42', title='未知')])
    reject(changes=[rename, dict(id='S02', title='准备文件')])
    reject(stages=[second], changes=[rename], reason='无效')
    reject(changes=[rename, dict(id='S02', on_success='write:D1/../a')])
    assert apply(stages=[extra, second, first], reason='分离写入') and ids() == ['S03', 'S02', 'S01']
    assert apply(stages=[first, second], reason='合并写入')
    assert apply(stages=[first, extra, second], reason='再次拆出') and ids() == ['S01', 'S04', 'S02']
    assert apply(stages=list(reversed(tree['work_plan']['stages']))) and ids() == ['S02', 'S04', 'S01']
    assert apply(changes=[dict(id='S01', status='已完成', note='准备完毕'),
                          dict(id='S02', status='受阻', note='等答复')])
    frozen = tree['work_plan']['revision'], tree['work_plan']['updated']
    for i in range(100):
        patches = [dict(id=key, note=f'说明 {i}') for key in ids()]
        assert not apply(changes=patches, reason=str(i))
        assert not apply(stages=tree['work_plan']['stages'])
        assert frozen == (tree['work_plan']['revision'], tree['work_plan']['updated'])
        assert not work_progress.advance(tree, node)
    assert all(r['note'] == '说明 99' for r in tree['work_plan']['stages'])
    args = dict(changes=patches)
    team_flow.remember(node, 'update_plan', args)
    assert team_flow.redundant(node, 'update_plan', dict(changes=json.dumps(patches[::-1])))
    assert not team_flow.redundant(node, 'update_plan', dict(args, revision=0))
    rollback = [dict(id='S01', status='进行中', note='仅修改措辞')]
    reject(changes=rollback)
    node['evidence'].append(['read_file', {}, '', True])
    reject(changes=rollback)
    assert apply(changes=rollback, reason='要求已变更')
    assert apply(changes=[dict(id='S01', status='已完成', note='已按新要求核实')])
    reject(changes=rollback)
    node['evidence'].append(['run_test', dict(name='x'), '退出码 1', False])
    assert apply(changes=rollback) and '自检失败' in work_progress.plan_gaps(tree)
    print('P64 稳定编号、原子迁移、100 轮无效调整、增量防重和回退 OK')


def stage_receipts():
    node = dict(id='owner', target='one', message='运行自检', steps=[], evidence=[])
    tree = dict(nodes=[node])
    legacy = {'update_plan': 'stages,reason?'}
    tools = {'update_plan': tool_registry.PLAN_SIGNATURE}
    spec = tool_registry.schema('update_plan', tools['update_plan'])['inputSchema']
    assert spec['properties']['changes']['items']['required'] == ['id']
    stages = [dict(title='写报告', status='进行中', on_success='write:D1/a'),
              dict(title='验证', status='待办'), dict(title='复核', status='待办')]
    raw = protocol.parse(json.dumps(tool('update_plan', stages=json.dumps(stages))), 'silent', '')
    initial = tool_registry.normalize(raw, legacy)
    assert initial == tool_registry.normalize(raw, tools)
    assert work_progress.update(tree, node, initial['args'])
    changes = [dict(id='S02', on_success='test:x')]
    call = tool_registry.normalize(tool('update_plan', changes=json.dumps(changes), revision='1'), tools)
    assert work_progress.update(tree, node, call['args'])
    team_flow.remember(node, 'update_plan', call['args'])
    assert not team_flow.redundant(node, 'update_plan', call['args'])
    for args in ({}, dict(stages=stages, changes=changes), dict(changes=[dict(status='待办')])):
        try:
            tool_registry.normalize(tool('update_plan', **args), tools)
        except ValueError:
            continue
        raise AssertionError(args)
    settle = work_progress.settle_stage
    legacy_tree = dict(work_plan=dict(stages=[dict(title='旧自检', status='进行中', on_success='test:x')]))
    assert not settle(legacy_tree, {}, tool('run_test', name='y'), dict(status='success', returncode=0))
    assert 'id' not in legacy_tree['work_plan']['stages'][0]
    assert settle(legacy_tree, {}, tool('run_test', name='x'), dict(status='success', returncode=0))
    assert legacy_tree['work_plan']['stages'][0] == dict(id='S01', title='旧自检', status='已完成', note='自检通过：x')
    write, test = tool('write_file', path='a'), tool('run_test', name='x')
    success = dict(status='success', changed=True)
    assert not settle(tree, node, test, dict(success, returncode=0))
    for bad in (dict(status='failed'), dict(reused=True), dict(changed=False), dict(error='写入失败')):
        assert not settle(tree, node, write, dict(success, **bad))
    edit = tool('edit_file', path='a')
    patch_files = tool('apply_patch', files=[dict(path='a'), dict(path='b')])
    for changed in (dict(path='b'), dict(path='a', after_sha='MISSING'),
                    dict(path='a', before_sha='v', after_sha='v')):
        assert not settle(tree, node, edit, dict(success, changes=[changed]))
        assert not settle(tree, node, patch_files, dict(success, changes=[changed]))
    assert settle(tree, node, patch_files, dict(success, changes=[dict(path='a', after_sha='v')]))
    assert work_progress.advance(tree, node) == '验证' and not work_progress.advance(tree, node)
    for bad in (dict(returncode=1), dict(reused=True, returncode=0), dict(returncode=False), {}):
        assert not settle(tree, node, test, dict(success, **bad))
    assert settle(tree, node, test, dict(status='success', returncode=0))
    assert not settle(tree, node, test, dict(status='success', returncode=0))
    assert work_progress.advance(tree, node) == '复核'
    assert work_progress.update(tree, node, dict(changes=[dict(id='S03', status='已完成', note='已核对')]))
    assert not work_progress.advance(tree, node)
    assert 'run_test' in work_progress.plan_gaps(tree)
    report = verifier.verify_completion(tree, node, '已核对', verifier.build_ledger(tree), dict(rooms=[]))
    assert not report['ok'] and 'run_test' in str(report['gaps'])
    node['evidence'].append(['run_test', dict(name='x', _write_epoch=0), '退出码 0', True])
    assert 'run_test' not in work_progress.plan_gaps(tree)
    tree['write_epoch'] = 1
    brief = work_progress.plan_gaps(tree)
    assert '过期' in brief and 'run_test' in brief
    print('P64 旧协议、绑定回执、自动续推和最终验收独立 OK')


def integration(root):
    hub, graph = setup_org(root)
    req = dict(op='queue', source='main', target='one', revision=graph['revision'], message='核对配色', reset=True)

    def run(turn):
        def model(chat, msg, folder, ctx):
            return json.dumps(turn(chat['target'], msg, ctx), ensure_ascii=False), 'mock', 'mock'
        with patch('orchestra.runtime.turn', side_effect=model):
            tid = hub.request(req)['id']
            wait_task(hub, tid)
        return hub.main.tasks.load(tid), hub.main.tasks.timeline(task_id=tid)

    try:
        plan = tool('update_plan', stages=[dict(title='核对', status='已完成', note='无遗漏')])
        report = tool('report_progress', message='正在核对')
        script = iter([plan, plan, tool('request_task', wait=True, target='开发', message='核对底色'),
                       report, report,
                       tool('submit_result', message='蓝版已核对'), dict(result='蓝版确认')])
        turns = []
        def step(who, msg, ctx):
            turns.append((who, msg, set(ctx['tools'])))
            return next(script)
        tree, events = run(step)
        parent, child = tree['nodes']
        assert [t[0] for t in turns] == ['one']*3 + ['two']*3 + ['one'] and tree['work_plan']['revision'] == 1
        assert 'submit_result' not in turns[0][2] and 'submit_final_result' in turns[0][2]
        assert turns[-1][1].count('正在核对') == turns[-1][1].count('蓝版已核对') == 1
        assert parent['team_done'] == [child['id']] and len(parent['progress_reports']) == 1
        assert not child.get('instructions') and not tree['task_injections']
        assert parent['progress_reports'][0]['communication']['status'] == 'executed'
        for kind in ('work_checkpoint', 'progress_report', 'subtask_done'):
            assert sum(e['kind'] == kind for e in events) == 1, kind

        def parallel(who, msg, ctx):
            if who != 'one':
                return dict(result=who+'的回执')
            if 'two的回执' not in msg:
                return tool('dispatch_parallel', wait=True, items=[dict(target=t, message='核对') for t in ('开发', '设计')])
            assert all(msg.count(t+'的回执') == 1 for t in ('two', 'design'))
            return dict(result='已汇总')
        tree, _ = run(parallel)
        assert tree['calls'] == 4 and set(tree['nodes'][0]['team_done']) == {c['id'] for c in tree['nodes'][1:]}

        # 主管在纠偏请求执行期间收到了新指示，过时的工具答复不能再发给下属。
        turns.clear()
        reviewed = threading.Event()
        def correction(who, msg, ctx):
            turns.append(who)
            if len(turns) == 1:
                return tool('request_task', wait=True, target='开发', message='核对文字')
            if len(turns) == 2:
                return report
            if who == 'two':
                assert len(turns) == 3 and '改配色' not in msg
                hub.request(dict(op='interject', id=next(iter(hub.jobs)), target='one', message='改配色'))
                assert reviewed.wait(4)
                return dict(result='仅核对文字')
            if '【等待期间的变更审议】' in msg:
                if '不要改配色' not in msg:
                    hub.request(dict(op='interject', id=next(iter(hub.jobs)), target=who, message='不要改配色'))
                    return tool('follow_up', target='开发', message='改配色')
                assert who == 'one' and '不要改配色' in msg
                reviewed.set()
                return dict(silent=True)
            assert '不要改配色' in msg and '仅核对文字' in msg
            return dict(result='确认')
        tree, events = run(correction)
        assert len(turns) == 6 and not any(e['kind'] == 'follow_up' for e in events)
        assert sum(e['kind'] == 'interject_reviewed' for e in events) == 1

        receipts = []
        def interrupt(who, msg, ctx):
            tid = next(iter(hub.jobs))
            def inject():
                return hub.request(dict(op='interject', id=tid, target=who, node=tid, message='改为绿色'))
            if not receipts:
                receipts.extend([inject(), inject()])
                return tool('notify_user', message='过时通知')
            assert msg.count('改为绿色') == 1
            receipts.append(inject())
            return dict(result='已调整')
        tree, events = run(interrupt)
        assert tree['calls'] == 2 and len({r['id'] for r in receipts}) == 1
        # 在模型返回前重复提交原指示，不能预先声称已读；成功回复后读、执行各入账一次。
        assert [r['status'] for r in receipts] == ['delivered'] * 3
        assert [e['kind'] for e in events if e['ref'] == receipts[0]['id'] and e['kind'] in communications.LABEL].count('read') == 1
        assert tree['nodes'][0]['instructions'][0]['communication']['status'] == 'executed'
        assert len(tree['nodes'][0]['instructions']) == 1 and not tree['task_injections']
        assert sum(e['kind'] == 'interject_queued' for e in events) == 1
        assert not hub.request(dict(op='inbox'))

        # 委派子任务不能以 silent 静默结单，应触发自纠并在交付正文后完成。
        silent_tries = []
        def no_silent_delegate(who, msg, ctx):
            if who == 'one':
                if '已交付正文' in msg:
                    return dict(result='汇总完成')
                return tool('request_task', wait=True, target='开发', message='请审计模块并汇报')
            silent_tries.append(msg)
            if len(silent_tries) == 1:
                return dict(silent=True)
            assert '不能静默结束' in msg, msg
            return dict(result='已交付正文')
        tree, _ = run(no_silent_delegate)
        child = next(n for n in tree['nodes'] if n.get('parent'))
        assert len(silent_tries) == 2 and child['state'] == '已完成' and child['output'] == '已交付正文', child
    finally:
        hub.close()


if __name__ == '__main__':
    root = Path(tempstore.mkdtemp('misc', prefix='orchestra-team-flow-'))
    try:
        signals()
        stage_updates()
        stage_receipts()
        integration(root)
        print('Orchestra P44 team flow OK')
    finally:
        shutil.rmtree(root, ignore_errors=True)
