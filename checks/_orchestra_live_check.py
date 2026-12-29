"""真实临时 Hub、工作流页面与阻塞的离线模型：运行中插话、排队和批量取消。"""
import threading
import time
from _orchestra_simple_check import Path, patch, setup_org, shutil, tempstore, reply, wait, browser
from orchestra import communications


def check(root):
    hub, graph = setup_org(root)
    entered = threading.Event()
    messages = []

    def api(op, **data):
        return hub.request(dict(op=op, **data))

    def queue(message):
        return api('queue', source='main', target='one', revision=graph['revision'], message=message)['id']

    def model(local, message, folder, ctx):
        messages.append(message)
        if len(messages) == 1:
            entered.set()
            # 只有插话真正写入原任务才返回，要求运行时在下一轮带上补充指示。
            deadline = time.monotonic()+75
            while not ctx['cancel'].wait(.03) and time.monotonic() < deadline:
                job = hub.jobs[running]
                with job.tree_lock:
                    if communications.pending(job.t):
                        return reply(result='初稿')
            raise AssertionError('未收到插话')
        assert len(messages) == 2 and '改用蓝色' in message, messages
        assert ctx['cancel'].wait(75), '未收到取消信号'
        return reply(result='不应交付')

    with patch('orchestra.runtime.turn', side_effect=model):
        try:
            running = queue('核对初稿')
            assert entered.wait(8)
            row = api('jobs')[0]
            assert row['status'] == '执行中' and not row['done'] and row['events'][-1] == '主管 · 处理中', row
            assert row['room_states']['one']['op'] == '处理中'
            api('pause', value=True)
            try:
                api('interject', id=running, target='one', message='暂停时不能插话')
            except ValueError as exc:
                assert '不能插话' in str(exc)
            else:
                raise AssertionError('暂停期间允许插话')
            assert api('jobs', view='updates')['jobs'][0]['status'] == '已暂停'
            assert api('task_detail', id=running)['state']['status'] == '已暂停'
            assert api('cancel_active', confirmed=True, versions={running: row['rev']})['count'] == 0
            api('pause', value=False)
            queued = queue('同一员工排队')
            assert [j['status'] for j in api('jobs', view='summary')['jobs']] == ['执行中', '排队中']
            browser(hub, root, Path(__file__).with_suffix('.js'))
            for ident in (running, queued):
                tree = wait(hub, ident, '已取消')
                assert tree['finished'] and tree['calls'] == (2 if ident == running else 0), tree
            assert len(messages) == 2 and '改用蓝色' in messages[1]
            events = api('timeline', task=running)
            assert sum(e['kind'] == 'interject_queued' for e in events) == 1
        finally:
            hub.close()


if __name__ == '__main__':
    root = Path(tempstore.mkdtemp('misc', prefix='orchestra-live-'))
    try:
        check(root)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print('真实任务生命周期：运行中插话、排队、暂停、版本保护与批量取消 OK')
