"""真实临时任务，模型在返回前由测试闸门阻塞。"""
import threading
import time
from _orchestra_simple_check import Path, tempstore, shutil, setup_org, patch, reply, tasks
from _orchestra_p19_check import wait
from orchestra import communications


def check(root):
    for text in ('先停停', '暂停一下。', '请先暂停', '停一下！'):
        assert communications.pause_command(text) is True
    for text in ('先别停', '如果我说暂停会怎么样', '暂停？', '“暂停”', '暂停以后如何继续', '继续检查'):
        assert communications.pause_command(text) is None
    hub, graph = setup_org(root)
    entered, release = threading.Event(), threading.Event()
    calls = []

    def model(chat, message, *args):
        calls.append(message)
        entered.set()
        assert release.wait(10)
        return reply(result='工作记录已整理')

    def send(text):
        return hub.request(dict(op='queue', source='main', target='one', revision=graph['revision'], message=text))

    try:
        with patch('orchestra.runtime.turn', side_effect=model):
            for i in range(2):
                entered.clear()
                release.clear()
                ident = send('整理工作记录' + str(i))['id']
                assert entered.wait(8)
                job = hub.jobs[ident]
                command = dict(op='interject', id=ident, target='one', message='先停停')
                assert hub.request(command)['user_paused']
                assert hub.request(command)['user_paused']
                assert not communications.pending(job.t) and not tasks.restartable(job.t)
                release.set()
                deadline = time.monotonic() + 6
                while not job.t.get('diagnostics', {}).get('calls') and time.monotonic() < deadline:
                    time.sleep(.02)
                assert job.t['diagnostics']['calls'] == 1
                row = next(j for j in hub.request(dict(op='jobs')) if j['id'] == ident)
                assert row['status'] == '已暂停' and row['user_paused'] and not row['done'], row
                assert job.t['verify_attempts'] == 0 and len(calls) == i + 1
                if i:
                    hub.request(dict(op='cancel', id=ident))
                    wait(hub, ident, '已取消')
                else:
                    assert send('继续')['id'] == ident
                    wait(hub, ident)
                    assert len(calls) == 1
        # 终审已经开始，返回补办决定前用户请求暂停。
        entered.clear()
        release.clear()
        returned = threading.Event()

        def review(*args, **kwargs):
            entered.set()
            assert release.wait(10)
            returned.set()
            return dict(ok=False, can_auto_repair=True, repair_prompt='补充资料',
                        gaps=['缺少资料'], repair_key='check')

        with patch('orchestra.runtime.turn', return_value=reply(result='初稿')) as turn, \
                patch('orchestra.verifier.verify_completion', side_effect=review):
            ident = send('整理方案')['id']
            assert entered.wait(8)
            job = hub.jobs[ident]
            hub.request(dict(op='task_pause', id=ident, value=True))
            release.set()
            assert returned.wait(5)
            time.sleep(.2)
            assert job.t['verify_attempts'] == 0 and turn.call_count == 1 and not job.finished
            hub.request(dict(op='cancel', id=ident))
            wait(hub, ident, '已取消')
        # 两个分支同时在途，暂停只结算已有调用，恢复后不重发。
        graph['edges'].append(['main', 'two'])
        graph = hub.request(dict(op='save_board', board=graph))
        arrived = threading.Barrier(3, timeout=12)
        release.clear()
        calls.clear()

        def parallel(chat, message, *args):
            calls.append(chat['target'])
            arrived.wait()
            assert release.wait(12)
            return reply(result='核对结束')

        with patch('orchestra.runtime.turn', side_effect=parallel):
            ident = hub.request(dict(op='queue', source='main', target='one', revision=graph['revision'],
                                     message='核对方案', batch_targets=['one','two']))['id']
            arrived.wait()
            hub.request(dict(op='task_pause', id=ident, value=True))
            release.set()
            job = hub.jobs[ident]
            deadline = time.monotonic() + 6
            while job.t.get('diagnostics', {}).get('calls', 0) < 2 and time.monotonic() < deadline:
                time.sleep(.02)
            assert job.t['diagnostics']['calls'] == 2 and not job.finished
            assert job.state['user_paused'] and not job.t['verify_attempts']
            hub.request(dict(op='task_pause', id=ident, value=False))
            wait(hub, ident)
            assert sorted(calls) == ['one', 'two']
    finally:
        release.set()
        hub.close()


if __name__ == '__main__':
    root = Path(tempstore.mkdtemp('misc', prefix='orchestra-p56-'))
    try:
        check(root)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print('Orchestra P56 OK')
