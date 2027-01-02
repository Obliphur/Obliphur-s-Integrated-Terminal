"""临时画布验证并发、写入冲突和提前收件，不连接模型。"""
import threading
from _orchestra_simple_check import Path, tempstore, shutil, setup_org, patch, reply
from _orchestra_p19_check import wait
from orchestra import team_flow, tasks


def check(root):
    items = [dict(target='开发', message='分析接口', write_paths=['src/a.py']),
             dict(target='设计', message='分析交互', write_paths=['SRC\\x\\..\\A.py']),
             dict(target='汇总', message='分析文档', write_paths=['doc.md'])]
    assert team_flow.write_scope(dict(message='修改 src/a.py')) == ['src/a.py']
    assert not team_flow.write_scope(dict(message='阅读 src/a.py'))
    assert len(list(team_flow.independent(items, {}))) == 2
    assert len(list(team_flow.independent(items, {'设计':dict(mounts=['D:\\other'])}))) == 3
    hub, g = setup_org(root)
    barrier = threading.Barrier(2, timeout=5)
    collected = threading.Event()
    seen = []
    original = team_flow.handback

    def collect(parent, child, room):
        if child['target'] == 'two':
            collected.set()
        return original(parent, child, room)

    def model(chat, message, folder, ctx):
        who = chat['room_name']
        seen.append(who)
        if len(seen) == 1:
            assert 'dispatch_plan' in ctx['tools']
            return reply(tool='dispatch_plan', args=dict(steps=items))
        if who == '主管' and seen.count(who) == 2:
            return reply(tool='wait_subtasks', args={})
        if who in ('开发', '汇总'):
            barrier.wait()
        if who == '开发':
            assert 'src/a.py' in message and '不授予权限' in message
            row = next(j for j in hub.request(dict(op='jobs')) if not j['done'])
            data = tasks.poll_row(row)
            assert {e['target'] for e in data['active_edges']} == {'two', 'sum'}
            assert len(data['active_edges']) == 2
            staff = {e['id']:e for e in hub.request(dict(op='office_live'))['employees']}
            assert staff['two']['busy'] and staff['sum']['busy'] and not staff['design']['busy']
            assert staff['design']['work_label'] == '排队中'
            assert data['room_states']['design']['kind'] == 'queued'
        if who == '设计':
            row = next(j for j in hub.request(dict(op='jobs')) if not j['done'])
            assert tasks.poll_row(row)['reported_rooms']['two']['calls'] == 1
            staff = {e['id']:e for e in hub.request(dict(op='office_live'))['employees']}
            assert not staff['two']['busy'] and staff['two']['reported_task']['id'] == row['id']
            assert staff['design']['busy']
        if who in ('汇总', '设计'):
            assert collected.wait(4)
        return reply(result=who+'已完成分析，方案可行。')

    try:
        with patch('orchestra.runtime.turn', side_effect=model), patch.object(team_flow,'handback', side_effect=collect):
            tid = hub.request(dict(op='queue', source='main', target='one', revision=g['revision'], message='分析方案'))['id']
            wait(hub, tid)
        tree = hub.main.tasks.load(tid)
        assert not tasks.reported_rooms(tree)
        assert tree['diagnostics']['write_deferrals'] == 1
        assert tree['diagnostics']['timings']['schedule'] > 0
        detail = hub.main.tasks.details(tid)['diagnostics']
        assert abs(sum(detail['time_by_state'].values()) - detail['wall_seconds']) < .001
        assert seen.count('主管') == 3 and seen[-1] == '主管'
        seen.remove('主管')
        seen.remove('主管')
        assert sorted(seen[:2]) == sorted(['开发','汇总']) and seen[2:] == ['设计','主管'], seen
    finally:
        hub.close()


def asynchronous(root):
    from collections import Counter
    from orchestra import tool_queue
    hub, g = setup_org(root)
    data = root / 'data'
    data.mkdir()
    (data / 'memo.txt').write_text('独立材料X13', encoding='utf8')
    g['rooms'][1]['level'] = 2
    g['max_concurrency'] = 4
    g['areas'] = [dict(id='a', name='开发区', color='jade', x=-260, y=0, w=200, h=200, folders=[str(data)])]
    g = hub.request(dict(op='save_board', board=g))
    room = dict(level=2, mounts=[str(data)])
    owners = [dict(id='worker', target='two', state='执行中', write_paths=['D1/SRC/../MEMO.txt'])]
    files = [dict(path='other.txt'), dict(path='memo.txt')]
    call = dict(tool='apply_patch', args=dict(files=files))
    assert tool_queue.pending_writers(room, call, owners, {'two':room}) == ['worker']
    assert not tool_queue.pending_writers(room, dict(tool='edit_file',args=files[0]), owners, {'two':room})
    release = {name:threading.Event() for name in ('开发','设计','汇总')}
    started = {key:threading.Event() for key in release}
    count = Counter()
    errors = []

    def model(chat, message, folder, ctx):
        who = chat['room_name']
        count[who] += 1
        try:
            if who != '主管':
                assert 'wait_subtasks' not in ctx['tools']
                started[who].set()
                assert release[who].wait(5), who
                return reply(result=who+'交付X14')
            turn = count[who]
            assert 'wait_subtasks' in ctx['tools'], list(ctx['tools'])
            if turn == 1:
                return reply(tools=[dict(tool='dispatch_plan',args=dict(steps=[dict(target=t,message='分析')
                                   for t in ('开发','设计')])), dict(tool='read_file',args=dict(path='memo.txt')),
                                   dict(tool='list_files',args=dict(path='.'))])
            if turn == 2:
                assert '独立材料X13' in message and '尚非交付' in message, message[-500:]
                assert started['开发'].wait(2) and started['设计'].wait(2)
                release['开发'].set()
                return reply(tool='wait_subtasks',args=dict(mode='any'))
            if turn == 3:
                assert '开发交付X14' in message and '设计交付X14' not in message
                return reply(tool='request_task',args=dict(target='汇总',message='独立核对'))
            if turn == 4:
                assert started['汇总'].wait(2)
                release['汇总'].set()
                return reply(tool='wait_subtasks',args=dict(targets=['汇总']))
            if turn == 5:
                assert '汇总交付X14' in message and '设计交付X14' not in message
                release['设计'].set()
                return reply(tool='wait_subtasks',args={})
            assert turn == 6 and all(message.count(name+'交付X14') == 1 for name in release)
            return reply(result='已核对全部材料')
        except Exception as exc:
            errors.append((who, count[who], repr(exc)))
            raise

    def run(fn):
        with patch('orchestra.runtime.turn', side_effect=fn):
            tid = hub.request(dict(op='queue', source='main', target='one', revision=g['revision'], message='协作分析材料'))['id']
            try:
                wait(hub, tid)
            except AssertionError:
                tree = hub.main.tasks.load(tid)
                raise AssertionError((errors, count, tree['error'], tree['events'][-8:])) from None
            return hub.main.tasks.load(tid)

    try:
        tree = run(model)
        assert count == Counter(主管=6,开发=1,设计=1,汇总=1) and tree['calls'] == 9
        parent = tree['nodes'][0]
        assert not parent.get('waiting_batch') and not parent.get('async_dispatch')
        assert len(parent['async_seen']) == 3 and len(tree['nodes']) == 4
        assert sum('下属回执 · ' in x for x in parent['steps']) == 3
        assert parent['tool_totals'] == {'success': 7}
        assert [c['tool'] for c in parent['last_batch']['items']] == ['dispatch_plan', 'read_file', 'list_files']
        print('派工同轮读搜、任意/指定/全部等待、追加员工、写入范围与零轮询 OK')
        # 同一账号、同一配置，主管和三个直属员工必须能同时进入四个模型槽位。
        together = threading.Barrier(4, timeout=4)
        turns = Counter()
        def four(chat, message, folder, ctx):
            who = chat['room_name']
            turns[who] += 1
            if who == '主管' and turns[who] == 1:
                return reply(tool='dispatch_plan', args=dict(steps=[dict(target=t,message='独立审查') for t in release]))
            if turns[who] == (2 if who == '主管' else 1):
                together.wait()
            return reply(result=who+'核对完毕')
        assert run(four)['finished'] and set(turns) == {'主管', *release} and not together.broken
        print('同一配置四路并发，主管与三名员工同步进入模型槽位 OK')
        for explicit in (False, True):
            count.clear()
            release['开发'].clear()
            def early(chat, message, folder, ctx):
                who = chat['room_name']
                count[who] += 1
                if who == '开发':
                    assert release[who].wait(4)
                    return reply(result='关键结论Y7')
                if count[who] == 1:
                    return reply(tool='request_task', args=dict(target='开发', message='独立核对'))
                if count[who] == 2:
                    release['开发'].set()
                    return reply(tool='submit_final_result',args=dict(message='过早提交')) if explicit else reply(result='过早提交')
                assert '关键结论Y7' in message and '原候选未交付' in message
                return reply(result='最终结论Y7')
            tree = run(early)
            assert tree['nodes'][0]['output'] == '最终结论Y7' and count == Counter(主管=3,开发=1)
        print('在途交付与两种提前结单均先核对真实成果 OK')
    finally:
        for e in release.values():
            e.set()
        hub.close()


if __name__ == '__main__':
    root = Path(tempstore.mkdtemp('misc', prefix='orchestra-p58-'))
    try:
        check(root)
        asynchronous(root / "async")
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print('Orchestra P58 OK')
