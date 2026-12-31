"""P44 离线回归：通信工具视图、计划/汇报防重、直属交付和原任务插话。"""
import json
from pathlib import Path
import shutil
from unittest.mock import patch

from _orchestra_p14_check import setup_org, tool, wait_task
import tempstore
from orchestra import communications, tasks, team_flow, workspace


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
        script = iter([plan, plan, tool('request_task', target='开发', message='核对底色'),
                       report, tool('follow_up', target='开发', message='用蓝版'), report,
                       tool('submit_result', message='蓝版已核对'), dict(result='蓝版确认')])
        turns = []
        def step(who, msg, ctx):
            turns.append((who, msg, set(ctx['tools'])))
            return next(script)
        tree, events = run(step)
        parent, child = tree['nodes']
        assert len(turns) == 8 and tree['work_plan']['revision'] == 1
        assert 'submit_result' not in turns[0][2] and 'submit_final_result' in turns[0][2]
        assert '用蓝版' in turns[5][1] and turns[-1][1].count('蓝版已核对') == 1
        assert parent['team_done'] == [child['id']] and len(parent['progress_reports']) == 1
        assert len(child['instructions']) == 1 and not tree['task_injections']
        for kind in ('work_checkpoint', 'progress_report', 'follow_up', 'subtask_done'):
            assert sum(e['kind'] == kind for e in events) == 1, kind

        def parallel(who, msg, ctx):
            if who != 'one':
                return dict(result=who+'的回执')
            if 'two的回执' not in msg:
                return tool('dispatch_parallel', items=[dict(target=t, message='核对') for t in ('开发', '设计')])
            assert all(msg.count(t+'的回执') == 1 for t in ('two', 'design'))
            return dict(result='已汇总')
        tree, _ = run(parallel)
        assert tree['calls'] == 4 and set(tree['nodes'][0]['team_done']) == {c['id'] for c in tree['nodes'][1:]}

        # 主管在纠偏请求执行期间收到了新指示，过时的工具答复不能再发给下属。
        turns.clear()
        def correction(who, msg, ctx):
            turns.append(who)
            if len(turns) == 1:
                return tool('request_task', target='开发', message='核对文字')
            if len(turns) == 2:
                return report
            if len(turns) == 3:
                hub.request(dict(op='interject', id=next(iter(hub.jobs)), target=who, message='不要改配色'))
                return tool('follow_up', target='开发', message='改配色')
            if '【等待期间的变更审议】' in msg:
                assert who == 'one' and '不要改配色' in msg
                return dict(silent=True)
            if who == 'two':
                assert '改配色' not in msg
                return dict(result='仅核对文字')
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
                return tool('request_task', target='开发', message='请审计模块并汇报')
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
        integration(root)
        print('Orchestra P44 team flow OK')
    finally:
        shutil.rmtree(root, ignore_errors=True)
