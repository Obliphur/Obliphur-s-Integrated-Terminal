"""P28–30 真实任务库、空闲唤醒、继承和跨重启检查。"""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import json
import shutil
import subprocess
import sys
import threading
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import tempstore
from orchestra import board, tasks, idle_context, memories
from orchestra.__main__ import Desk
from orchestra.hub import Hub


def until(check, timeout=5):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if check():
            return
        time.sleep(.015)
    raise AssertionError('等待状态超时')


def setup(folder):
    desk = Desk(folder)
    graph = board.initial()
    for room in graph['rooms'][1:]:
        room['profile'] = 'demo'
    graph['rooms'][2]['auto_compact'] = False
    graph['profile_limits'] = {'demo': {'context_window_tokens': 4000}}
    graph['auto_defaults'] = dict(auto_work_memory=True, auto_memory_minutes=3)
    return desk, board.update(folder, graph)


def resume(folder):
    desk, graph = setup(folder)
    def sample():
        return tasks.create(dict(source='main', target='one', message='接着办'), graph, desk.catalog.stamp())
    first, joined, unknown, pending = (sample() for _ in range(4))
    desk.tasks.save(first)
    joined.update(status='执行中', calls=3, seconds=120, in_tokens=321, total_tokens=321)
    tasks.current(joined)['steps'].append('下属已完成')
    desk.tasks.save(joined, timeline=[('one', 'system', 'parallel_joined', '子任务已完成', '')])
    unknown.update(status='执行中', effect='操作结果未知')
    desk.tasks.save(unknown)
    pending.update(status='执行中')
    tasks.current(pending)['turn_inflight'] = True
    desk.tasks.save(pending, timeline=[('one', 'system', 'subtask_done', '正在调用', '')])
    graph['rooms'][1].update(paused=True, compact_percent=50)
    graph = board.update(folder, graph)
    hub = Hub(Desk(folder))
    try:
        hub.tick()
        for tree in (unknown, pending):
            assert hub.main.states[tree['id']]['status'] == '已中断'
        for tree in (first, joined):
            assert hub.main.states[tree['id']]['status'] == '冷却重试中'
        graph['rooms'][1]['paused'] = False
        hub.request(dict(op='save_board', board=graph))
        hub.tick()
        until(lambda: not hub.jobs)
        for tree in (first, joined):
            saved = hub.main.tasks.load(tree['id'])
            assert saved['status'] == '已完成', saved
            assert saved['calls'] == tree['calls'] + 1
        assert saved['seconds'] <= 120 and saved['total_tokens'] >= 321
        assert '下属已完成' in tasks.current(saved)['steps']
    finally:
        hub.close()


def idle(folder):
    desk, graph = setup(folder)
    rooms = board.effective_rooms(graph)
    assert rooms['one']['compact_percent'] == 25 and not rooms['two']['auto_compact']
    assert 'compact_percent' not in graph['rooms'][1]
    assert idle_context.compact_threshold(1000000, {}) == 250000
    assert idle_context.compact_threshold(128000, {}) == 32000
    assert idle_context.effective_compact_percent(dict(compact_percent=None)) == 25
    # 全局、画布、员工覆盖逐级撤回时才使用新的默认值；不改已有显式 15%。
    global_values = dict(compact_percent=15)
    env = SimpleNamespace(hub=SimpleNamespace(system_defaults=global_values))
    local = board.initial()

    def active():
        return board.effective_rooms(local, env)['one']['compact_percent']

    assert active() == 15
    local['auto_defaults'] = dict(compact_percent=20)
    assert active() == 20
    local['rooms'][1]['compact_percent'] = 30
    assert active() == 30
    del local['rooms'][1]['compact_percent']
    assert active() == 20
    local['auto_defaults'].clear()
    assert active() == 15
    global_values.clear()
    assert active() == 25
    # 压缩、溢出、平静和跨天均不改用户配置；旧快照中的偏移立即失效。
    old = dict(base=15, offset=30, recent=[1, 1, 1], last_decay_at=1000.)
    assert idle_context.compact_threshold(1000000, {}, state=old, now=1001) == 250000
    for base in (1, 15, 20, 25, 30, 78, 95, 100):
        room = dict(compact_percent=base)
        st = old
        for i in range(120):
            now = 1001 + i * 3600
            st, info = idle_context.update_compact_state(st, room, compacted=i < 100, overflow=i == 100, now=now)
            assert not st['offset'] and info['before_percent'] == info['after_percent'] == base
            assert info['changed'] == ('reset_states' if not i else '')
            assert idle_context.effective_compact_percent(room, st, now=now) == base
            assert idle_context.compact_threshold(12345, room, state=st) == 12345 * base // 100
    # 会话恰达门槛时轮换，关闭压缩则不轮换。
    session = dict(provider='codex', sid='old', last_context_tokens=249999, compact_state=old)
    assert not idle_context.renew_session(session, {}, 1000000)
    assert not idle_context.renew_session(session, dict(auto_compact=False), 1000000, rebuild_tokens=1)
    assert idle_context.renew_session(session, {}, 1000000, rebuild_tokens=1)
    for bad in (dict(compact_percent=True), dict(compact_percent=0), dict(compact_percent=101), dict(level=5)):
        try:
            board.validate(dict(graph, auto_defaults=bad))
        except ValueError:
            continue
        raise AssertionError(bad)
    route = dict(source='main', target='one', revision=graph['revision'])
    def chat(**fields):
        return dict(board.route(graph, route), history=[dict(user='甲'*1100, answer='答', **fields)],
                    store={'room': {'id':'old'}}, sid='old')
    small = chat()
    small['history'][0]['user'] = '甲'*550
    assert not idle_context.compress(small, rooms['one'], graph)
    assert not idle_context.compress(chat(pending=True), rooms['one'], graph)
    assert not idle_context.compress(chat(), dict(rooms['one'], compact_percent=50), graph)
    constrained = chat()
    constrained['history'][0].update(user='甲'*550 + '不允许交付未审核文档' + '乙'*550,
                                     answer='已确认采用第二方案，下一步提交 design.md')
    assert idle_context.compress(constrained, rooms['one'], graph)
    assert all(v in constrained['summary'] for v in ('不允许交付未审核文档', '第二方案', 'design.md'))
    constrained['history'].append(dict(user='丙'*1200, answer='完成'))
    assert idle_context.compress(constrained, rooms['one'], graph)
    assert '不允许交付未审核文档' in constrained['summary']
    oversized = dict(chat(), memory='前'*990)
    assert not idle_context.compress(oversized, rooms['one'], graph) and 'cut' not in oversized
    # 末次请求独立计量，缓存命中不叠加；CLI 的独立读取按压缩使用的口径计入。
    observed = dict(provider='api')
    ctx = dict(context_window_tokens=10000, _compact_limit=1500,
               usage_events=[dict(input_tokens=8800), dict(input_tokens=900, output_tokens=100, cached_tokens=500)])
    assert idle_context.observe(observed, ctx, '答') == dict(used=1000, window=10000, limit=1500, estimated=False)
    ctx['usage_events'][-1]['cache_read_tokens'] = 400
    assert idle_context.observe(dict(provider='agy'), ctx, '答')['used'] == 1400
    assert idle_context.observe(observed, dict(meter_prompt='甲'*100, context_window_tokens=4000), '答') == dict(
        used=101, window=4000, limit=0, estimated=True)
    assert idle_context.observe(observed, {}, '无回执') is None
    for ctx in [dict(meter_prompt='甲'*1100),dict(usage_events=[{'input_tokens':8}, {'input_tokens':1001}])]:
        measured = dict(small)
        idle_context.observe(measured, ctx, '答')
        assert idle_context.compress(measured, rooms['one'], graph)
        assert not idle_context.compress(measured, rooms['one'], graph)
    # 早期未读通知钉住原文，但不阻塞后续已读正文压缩；重复扫描不重复投递或写入摘要。
    for force in (False, True):
        mixed = chat()
        notice = dict(user='仅待接收通知', pending=True)
        mixed['history'].insert(0, notice)
        assert idle_context.compress(mixed, rooms['one'], graph, force=force)
        assert idle_context.visible_history(mixed) == [notice] and notice['user'] not in mixed['summary']
        assert not idle_context.compress(mixed, rooms['one'], graph, force=force)
        notice.pop('pending')
        assert not idle_context.visible_history(mixed)
    original = chat()
    key = original['id']
    desk.save(original)
    hub = Hub(Desk(folder))
    desk = hub.main
    try:
        desk.busy.add(key)
        hub.tick()
        assert not desk.load(key).get('cut')
        desk.busy.remove(key)
        hub.tick()
        new = desk.load(key)
        assert new['cut'] == 1 and new['summary'] and new['history'] == original['history']
        assert 'store' not in new and 'sid' not in new
        hub.tick()
        assert desk.load(key) == new
        desk.save(chat(pending=True))
        with desk.lock:
            assert hub._clear_sessions(desk, 'default', {'op':'auto_clear'}, room_id='one') is None
        desk.save(dict(original, history=[]))
        # 不靠下一次发消息或打开窗口触发。在两秒轮询间隔内检查事件唤醒。
        worker = threading.Thread(target=hub.loop, daemon=True)
        worker.start()
        tid = hub.request(dict(route, op='queue', message='空闲即压缩' + '甲'*1200))['id']
        until(lambda: tid not in hub.jobs)
        until(lambda: desk.load(key).get('cut') == 1, 1.5)
        job = memories.get_job(desk.tasks, 'one')
        assert job and job['run_at'] - job['finished_at'] == 180
        assert desk.tasks.load(tid)['finished'] and len(desk.load(key)['history']) == 1
    finally:
        hub.close()
        if 'worker' in locals():
            worker.join(3)


def outage(folder):
    desk, graph = setup(folder)
    graph['profiles'].append(dict(id='offline', provider='codex', name='模拟', model='', instruction=''))
    graph['rooms'][1].update(profile='offline', retries=0, auto_clear=True, auto_work_memory=False)
    graph['profile_limits']['offline'] = dict(context_window_tokens=4000)
    graph = board.update(folder, graph)
    route = dict(source='main', target='one', revision=graph['revision'])
    chat = dict(board.route(graph, route), history=[dict(user='重要资料'*500, answer='收到')], sid='old', store={'a':1})
    desk.save(chat)
    hub = Hub(desk)
    try:
        with patch('orchestra.runtime.turn', side_effect=RuntimeError('HTTP 503 Service Unavailable')):
            tid = hub.request(dict(route, op='queue', message='继续处理'))['id']
            until(lambda: not hub.jobs)
        state = desk.states[tid]
        assert not state['finished'] and state['status'] in ('失败','冷却重试中'), state
        room = board.effective_rooms(graph)['one']
        memories.schedule(desk.tasks, 'one', 'other', '另一个任务完成', room=room, now=time.time()-86400)
        hub.tick()
        assert desk.load(chat['id']) == chat
        # 主管及活跃分支都是 two，受阻分支 one 必须跨重启受到保护。
        tree = tasks.create(dict(source='main',target='two',message='并行'), graph, desk.catalog.stamp())
        tree.update(status='已中断')
        tree['nodes'].append(dict(tasks.node('two','one','分支',parent=tree['id']),state='受阻'))
        desk.tasks.save(tree)
        hub.request(dict(op='cancel', id=tid))
    finally:
        hub.close()
    hub = Hub(Desk(folder))
    try:
        hub.tick(background=True)
        assert hub.main.load(chat['id']) == chat
        assert hub.idle_until['default'] > time.time()+30
        with patch.object(board, 'load', wraps=board.load) as reads:
            for _ in range(50):
                hub.tick(background=True)
            assert reads.call_count == 0
        hub.request(dict(op='cancel',id=tree['id']))
        hub.tick(background=True)
        assert not (folder / (chat['id']+'.json')).exists()
    finally:
        hub.close()


def crash_recovery(folder):
    # 仅强制终止本检查自己启动的离线子进程：模拟调用中断，不能再次自动付费。
    script = '''
import sys, time
from pathlib import Path
from orchestra.__main__ import Desk
from orchestra.hub import Hub
from orchestra import runtime, board
folder = Path(sys.argv[1])
hub = Hub(Desk(folder))
g = board.initial()
g['rooms'][1]['profile'] = 'demo'
g = hub.request(dict(op='save_board', board=g))
def turn(*args):
    (folder / 'inflight').touch()
    time.sleep(60)
runtime.turn = turn
hub.request(dict(op='queue', source='main', target='one', message='进程中断测试', revision=g['revision']))
time.sleep(60)
'''
    with subprocess.Popen([sys.executable, '-X', 'utf8', '-c', script, str(folder)],
                          cwd=Path(__file__).resolve().parents[1]) as worker:
        try:
            until(lambda: (folder / 'inflight').exists(), 15)
        finally:
            worker.kill()
            worker.wait(timeout=5)
    hub = Hub(Desk(folder))
    try:
        hub.tick()
        tree, = hub.main.tasks.recent()
        assert tree['status'] == '已中断' and tree['calls'] == 1 and not hub.jobs
    finally:
        hub.close()


def safety(folder):
    desk, graph = setup(folder)
    hub = Hub(desk)
    try:
        args = dict(op='notes', target='one', set=True)
        hub.request(dict(args, work='另一窗口的工作'))
        saved = hub.request(dict(args, persona='简明', expected={'persona': ''}))
        assert saved['work'] == '另一窗口的工作'
        try:
            hub.request(dict(args, work='过期编辑', expected={'work': ''}))
            raise AssertionError('不能覆盖另一窗口改动')
        except ValueError as exc:
            assert '记忆已更新' in str(exc)
        try:
            hub.request(dict(op='notes', target='one', clear=True, scope='work', expected={'work': ''}))
            raise AssertionError('不能清空已更新的记忆')
        except ValueError as exc:
            assert '记忆已更新' in str(exc) and desk.memories('one')['work'] == saved['work']
        # 即使第一个画布损坏，后面的画布仍然能处理到期工作，并能在修复后恢复。
        cid = hub.request(dict(op='new_canvas', name='保留', graph=board.initial()))['id']
        path = desk.folder / 'canvas' / 'board.json'
        original = path.read_bytes()
        path.write_bytes(b'{')
        hub.tick()
        assert cid in hub.idle_ready and ('default', '读取配置') in hub.idle_faults
        path.write_bytes(original)
        hub.tick()
        assert not hub.idle_faults
        hub.tick(background=True)
        with patch.object(board, 'load', wraps=board.load) as reads:
            for _ in range(100):
                hub.tick(background=True)
            assert reads.call_count == 0
            chat = dict(board.route(graph, dict(source='main', target='one', revision=graph['revision'])),
                        history=[dict(user='甲'*500, answer='已完成')])
            desk.save(chat)
            hub.tick(background=True)
            assert reads.call_count == 1 and reads.call_args.args[0] == desk.folder
        req = dict(op='context', source='main', target='one', revision=graph['revision'])
        assert not hub.request(dict(req, read=True))['summary']
        result = hub.request(dict(req, compact=True))
        assert result['changed'] and result['summary'] == hub.request(dict(req, read=True))['summary']
        assert desk.load(chat['id'])['history'] == chat['history']
        graph['profiles'].append(dict(id='offline', provider='codex', name='模拟', model='', instruction=''))
        graph['rooms'][1].update(profile='offline', auto_clear=True, auto_work_memory=False)
        graph = hub.request(dict(op='save_board', board=graph))
        route = dict(source='main', target='one', revision=graph['revision'])
        key = board.route(graph, route)['id']
        seen = []
        def capture(chat, msg, folder, ctx):
            ctx['usage'] = dict(input_tokens=520, output_tokens=48)
            seen.append([r['user'] for r in chat['history']])
            return json.dumps(dict(reply='完成')), '', 'mock'
        with patch('orchestra.runtime.turn', capture):
            hub.request(dict(route, op='queue', kind='notice', message='重要通知'))
            until(lambda: not hub.jobs)
            hub.request(dict(route, op='context', summary='保留摘要'))
            for _ in range(2):
                hub.request(dict(route, op='queue', message='处理'))
                until(lambda: not hub.jobs)
            assert seen == [['重要通知'], ['处理']], seen
            assert not desk.load(key)['history'][0].get('pending')
            view = dict(route, op='history', with_context=True)
            usage = hub.request(view)[-1]['context_usage']
            assert usage['used'] == 568 and not usage['estimated'] and usage['limit'] == usage['window'] * 25 // 100
            assert 'context_usage' not in hub.request(dict(route, op='history'))[-1]
            assert key in desk.context_samples
            hub.request(dict(route, op='context', summary=''))
            assert hub.request(view)[-1]['context_usage'] is None and key not in desk.context_samples
        with desk.tasks.open() as db:
            db.execute('UPDATE clear_jobs SET run_at=0')
        hub.tick()
        assert not (desk.folder / (key + '.json')).exists()
    finally:
        hub.close()


if __name__ == '__main__':
    root = Path(tempstore.mkdtemp('misc', prefix='orchestra-idle-'))
    try:
        outage(root/'outage')
        crash_recovery(root/'crash')
        safety(root/'safety')
        resume(root/'resume')
        idle(root/'idle')
        print('Orchestra P28–30 安全恢复、策略继承、空闲压缩和待接收保护 OK')
    finally:
        shutil.rmtree(root)
