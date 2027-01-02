"""真实临时 Hub、工作流页面与阻塞的离线模型：运行中插话、排队和批量取消。"""
from collections import Counter
import threading
import time
from _orchestra_simple_check import Path, patch, setup_org, shutil, tempstore, reply, wait, browser
from orchestra import communications


def check(root):
    hub, graph = setup_org(root)
    entered = threading.Event()
    messages = []
    data = root / 'project'
    data.mkdir()
    graph['areas'] = [dict(id='a', name='开发区', color='jade', x=-500, y=-500, w=1000, h=1000, folders=[str(data)])]
    for room in graph['rooms'][2:4]:
        room.update(level=2, tool_plan='files')
    graph = hub.request(dict(op='save_board', board=graph))
    parallel = Counter()
    started = threading.Barrier(2, timeout=10)
    path = data / 'core.js'

    def api(op, **data):
        return hub.request(dict(op=op, **data))

    def queue(message):
        return api('queue', source='main', target='one', revision=graph['revision'], message=message)['id']

    def model(local, message, folder, ctx):
        if len(messages) == 2:
            who = local['room_name']
            parallel[who] += 1
            if parallel[who] == 1:
                if who == '主管':
                    return reply(tools=[dict(tool='update_plan', args=dict(stages=[
                        dict(title='委派', status='进行中', on_success='dispatch')])),
                        dict(tool='dispatch_plan', args=dict(wait=True, steps=[dict(id='a', target='开发', message='写入 core.js'),
                            dict(id='b', target='设计', message='确认页面')]))])
                started.wait()
                if who == '开发':
                    return reply(tool='write_file', args=dict(folder='D1', path='core.js', content='// 已交付'))
                # 第二位员工必须等真实页面批准第一位员工并落盘后才能返回，排除串行等待。
                deadline = time.monotonic()+35
                while not path.exists() and time.monotonic() < deadline and not ctx['cancel'].wait(.03):
                    pass
                assert path.exists(), '审批被兄弟任务阻塞'
            return reply(result=who+'已交付'+('结果。'*1500+'全文交付结束🎻' if who == '主管' else ''))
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
            running = queue('核对初稿' + '正文。'*3170+'尾' + '聊天末尾🎻')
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
            queued = queue('同一员工排队'+'🎻'*47993+'终')
            assert [j['status'] for j in api('jobs', view='summary')['jobs']] == ['执行中', '排队中']
            browser(hub, root, Path(__file__).with_suffix('.js'))
            for ident in (running, queued):
                tree = wait(hub, ident, '已取消')
                assert tree['finished'] and tree['calls'] == (2 if ident == running else 0), tree
            assert len(messages) == 2 and '改用蓝色' in messages[1]
            events = api('timeline', task=running)
            assert sum(e['kind'] == 'interject_queued' for e in events) == 1
            tid = next(j['id'] for j in api('jobs') if j['id'] not in (running, queued))
            tree = wait(hub, tid, '已完成')
            assert tree['work_plan']['revision'] == 2 and tree['work_plan']['stages'][0]['status']=='已完成'
            assert parallel == {'主管':2, '开发':2, '设计':1} and path.read_text('utf8')=='// 已交付', parallel
            assert len(hub.main.tasks.file_revisions(tid)) == 1
            print('并行员工等待同伴落盘，真实页面即时审批、单次写入和自动阶段推进 OK')
        finally:
            hub.close()


if __name__ == '__main__':
    root = Path(tempstore.mkdtemp('misc', prefix='orchestra-live-'))
    try:
        check(root)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print('真实任务生命周期：运行中插话、排队、暂停、版本保护与批量取消 OK')
