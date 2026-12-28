"""P28–30 真实任务库、空闲唤醒、继承和跨重启检查。"""
from pathlib import Path
import shutil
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
    small['history'][0]['user'] = '甲'*950
    assert not idle_context.compress(small, rooms['one'], graph)
    assert not idle_context.compress(chat(pending=True), rooms['one'], graph)
    assert not idle_context.compress(chat(), dict(rooms['one'], compact_percent=50), graph)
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


if __name__ == '__main__':
    root = Path(tempstore.mkdtemp('misc', prefix='orchestra-idle-'))
    try:
        resume(root/'resume')
        idle(root/'idle')
        print('Orchestra P28–30 安全恢复、策略继承、空闲压缩和待接收保护 OK')
    finally:
        shutil.rmtree(root)
