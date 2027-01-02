"""离线检查故障分级、同节点恢复、主管接替、空转与外部操作防重。"""
import json
from pathlib import Path
import shutil
import sys
import time
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import tempstore
from ai_assist.ai_common import AIError
from orchestra import board, runtime, tasks
from orchestra.__main__ import Desk
from orchestra.hub import Hub


def reply(**data):
    return json.dumps(data), 'sid', '模拟'


def check(root):
    hub = Hub(Desk(root))
    db = hub.main.tasks
    def api(op, **kw):
        return hub.request(dict(op=op, **kw))

    graph = board.initial()
    graph['profiles'].extend([dict(id='primary', name='主', provider='codex', model='A', instruction=''),
                              dict(id='spare', name='备', provider='claude', model='B', instruction='')])
    graph['rooms'][1].update(name='主管', profile='primary', backup='spare', delegate=True,
                             retries=1, cooldown_minutes=1, cooldown_cycles=1)
    graph['rooms'][2].update(name='甲', profile='primary', retries=1, cooldown_reset=False)
    graph['rooms'].append(dict(graph['rooms'][2], id='three', name='乙'))
    graph.update(edges=[['main', 'one'], ['one', 'two'], ['one', 'three']],
                 relations=[dict(source='one', target='two', actions=['supervise', 'delegate'])])
    def queue():
        return api('queue', source='main', target='one', message='测试', revision=graph['revision'])['id']

    try:
        graph = api('save_board', board=graph)
        with patch.object(hub.pool, 'submit', lambda fn, *args: fn(*args)):
            for exc, expected in [(AIError('auth', 'secret'), 'auth'), (ValueError('HTTP 422 secret'), 'bad_request'),
                                  (AIError('blocked', 'secret'), 'blocked'), (AIError('config', 'secret'), 'config'),
                                  (RuntimeError('secret https://example.com'), 'unknown')]:
                kind, text = runtime._classify_error(exc, 'codex')
                assert kind == expected and 'secret' not in text
                with patch('orchestra.runtime.turn', side_effect=exc) as model:
                    tree = db.load(queue())
                    assert tree['status'] == '失败' and model.call_count == 1 and 'secret' not in tree['error'], tree
                    assert not tree['nodes'][0].get('turn_inflight')

            models = []
            def failover(chat, msg, folder, ctx):
                models.append(chat['model'])
                live = next(iter(hub.jobs.values()))
                snapshot = db.load(live.id)
                assert snapshot['nodes'][0]['turn_inflight'] and not tasks.restartable(snapshot)
                if len(models) == 1:
                    return reply(tool='create_artifact', args=dict(name='初稿', content='保留'))
                if len(models) >= 3:
                    assert msg.count('上次请求超时') == 1 and '一个小模块' in msg, msg
                if chat['model'] == 'A':
                    raise TimeoutError()
                assert '初稿' in msg and not chat.get('sid')
                return reply(result='完成')
            with patch('orchestra.runtime.turn', failover):
                ident = queue()
                tree = db.load(ident)
                assert tree['status'] == '冷却重试中' and models == ['A'] * 3, tree
                tree['resume_at'] = time.time() - 1
                db.save(tree)
                hub.tick()
                tree = db.load(ident)
                assert tree['status'] == '已完成' and models == ['A'] * 5 + ['B'], tree
                assert len(api('task_detail', id=ident)['artifacts']) == 1
                assert not tree['nodes'][0].get('turn_inflight')
                events = [e['kind'] for e in api('timeline', task=ident)]
                assert events.count('model_fallback') == events.count('cooldown_scheduled') == 1

            calls = []
            def parallel(chat, msg, folder, ctx):
                who = chat['room_name']
                calls.append(who)
                if who == '甲':
                    raise AIError('network', 'secret')
                if who == '乙':
                    return reply(result='保留乙成果')
                if len(calls) == 1:
                    return reply(tool='dispatch_parallel', args=dict(wait=True, items=[dict(target=r, message='测试') for r in '甲乙']))
                assert '接管' in msg and '保留乙成果' in msg
                return reply(result='完成')
            with patch('orchestra.runtime.turn', parallel):
                tree = db.load(queue())
                assert tree['status'] == '已完成' and tree['nodes'][1]['state'] == '已接管', tree
                assert calls.count('乙') == 1 and calls.count('甲') == 2 and calls.count('主管') == 2

            # 有后继依赖时，主管不能用“接管”占位替代前置步骤的真实交付。
            plan = [dict(id='a', target='甲', message='测试'),
                    dict(id='b', target='乙', message='测试', depends_on=['a'])]
            seq = [reply(tool='dispatch_plan', args=dict(wait=True, steps=plan)), TimeoutError(), TimeoutError(),
                   reply(reply='takeover')]
            with patch('orchestra.runtime.turn', side_effect=seq) as model:
                tree = db.load(queue())
                assert tree['status'] == '失败' and model.call_count == 4, tree
                assert tree['nodes'][1]['state'] == '受阻' and not tree['nodes'][2]['calls']

            for name in ('list_connections', 'get_task_status'):
                seq = [reply(tool=name, args={}, comment=x * 100) for x in 'abcdefghijkl']
                with patch('orchestra.runtime.turn', side_effect=seq) as model:
                    tree = db.load(queue())
                    assert ('重复' in tree['error'] or '空转' in tree['error']) and model.call_count == (5 if name=='get_task_status' else 11), tree
                    assert not tree['diagnostics'].get('auto_recoveries')

            # 模拟已授权调用外部工具后发生解析错误，不能误当作模型参数错误自纠重放。
            action = reply(tool='remember', args=dict(message='记住'))
            with patch('orchestra.runtime.turn', side_effect=[action, action, reply(result='完成')]) as model, \
                    patch.object(hub.main, 'notes', side_effect=KeyError('步骤')) as effect:
                ident = queue()
                tree = db.load(ident)
                api('approve', id=ident, approval=tree['approval']['id'], accept=True)
                tree = db.load(ident)
                assert tree['status'] == '失败' and tree['effect'] and model.call_count == effect.call_count == 1, tree
                try:
                    api('retry', id=ident)
                except ValueError:
                    pass
                else:
                    raise AssertionError('未核实的外部操作不能重试')
                api('retry', id=ident, verified=True, applied=True)
                tree = db.load(ident)
                assert tree['status'] == '已完成' and effect.call_count == 1, tree
    finally:
        hub.close()


if __name__ == '__main__':
    root = Path(tempstore.mkdtemp('misc', prefix='orchestra-p28-'))
    try:
        check(root)
        print('Orchestra P28 OK')
    finally:
        shutil.rmtree(root, ignore_errors=True)
