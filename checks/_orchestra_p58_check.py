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
        if who in ('开发', '汇总'):
            barrier.wait()
        if who == '开发':
            row = next(j for j in hub.request(dict(op='jobs')) if not j['done'])
            data = tasks.poll_row(row)
            assert {e['target'] for e in data['active_edges']} == {'two', 'sum'}
            assert len(data['active_edges']) == 2
            staff = {e['id']:e for e in hub.request(dict(op='office_live'))['employees']}
            assert staff['two']['busy'] and staff['sum']['busy'] and not staff['design']['busy']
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
        assert sorted(seen[1:3]) == sorted(['开发','汇总']) and seen[3:] == ['设计','主管'], seen
    finally:
        hub.close()


if __name__ == '__main__':
    root = Path(tempstore.mkdtemp('misc', prefix='orchestra-p58-'))
    try:
        check(root)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print('Orchestra P58 OK')
