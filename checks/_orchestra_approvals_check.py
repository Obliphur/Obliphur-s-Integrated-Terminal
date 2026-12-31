"""临时画布：主管先选方案、本机权限单独确认、复用边界和失败纠偏。"""
import sys
import threading
import time
from collections import Counter
from _orchestra_p35_check import setup_org, Path, tempstore, shutil, patch, reply, wait
from orchestra import workspace


def begin(hub, graph, message='整理资料'):
    return hub.request(dict(op='queue', source='main', target='one', message=message,
                            revision=graph['revision']))['id']


def allow(hub, tree, *, scope=False):
    return hub.request(dict(op='approve', id=tree['id'], rev=tree['rev'], approval=tree['approval']['id'],
                            accept=True, task_scope=scope))


def check_documents(hub, graph, project):
    graph['rooms'][1].update(level=2, tool_plan='files')
    graph = hub.request(dict(op='save_board', board=graph))
    def create(path):
        return dict(tool='write_file', args=dict(path=path, content='整理资料\n'))
    names = ['1.txt', '2.txt', '3.md', '4.txt', '5.txt', '密码.txt']
    store = hub.main.tasks
    with patch('orchestra.runtime.turn', side_effect=[reply(tools=[create(name) for name in names]), reply(result='已整理')]):
        tid = begin(hub, graph)
        first = wait(hub, tid, '等待授权')
        assert first['approval']['scope_label'] and not first.get('host_grants')
        assert store.restore()[tid]['status'] == '等待授权'
        allow(hub, first, scope=True)
        second = wait(hub, tid, '等待授权')
        assert second['approval']['title'].endswith('3.md'), second['approval']
        assert (project/'2.txt').is_file() and not (project/'3.md').exists()
        assert store.details(tid)['state']['scoped_approvals'] == 1
        hub.request(dict(op='revoke_approvals', id=tid, rev=second['rev']))
        after = store.load(tid)
        assert not after.get('host_grants')
        allow(hub, after)
        third = wait(hub, tid, '等待授权')
        assert third['approval']['title'].endswith('4.txt')
        allow(hub, third, scope=True)
        sensitive = wait(hub, tid, '等待授权')
        assert sensitive['approval']['title'].endswith('密码.txt') and not sensitive['approval'].get('scope')
        try:
            allow(hub, sensitive, scope=True)
            raise AssertionError('敏感文件不能复用授权')
        except ValueError:
            pass
        allow(hub, sensitive)
        tree = wait(hub, tid, '已完成')
        assert not tree.get('host_grants') and len(store.file_revisions(tid)) == 6
        assert all('用户批准' in r['summary'] for r in store.timeline(task_id=tid) if r['kind'] == 'user_approved')
    print('仅同目录同后缀新文档复用、单次授权、撤销、敏感文件隔离和结束失效 OK')
    return graph


def check_parallel(hub, graph, project):
    graph['rooms'][1].update(level=0, tool_plan='auto')
    for r in graph['rooms'][2:4]:
        r.update(level=2, tool_plan='files')
    graph = hub.request(dict(op='save_board', board=graph))
    store = hub.main.tasks
    def request(tid, *, target='two', name='开发'):
        end = time.monotonic() + 5
        while time.monotonic() < end:
            rows = hub.request(dict(op='jobs', view='updates'))['jobs']
            j = next(j for j in rows if j['id'] == tid)
            if j.get('approval'):
                assert not j['done'] and j['active'] == target and j['approval']['applicant'] == name, j
                return j
            time.sleep(.01)
        raise AssertionError(store.load(tid)['events'][-8:])
    for mode in ('allow', 'deny', 'changed', 'suspend'):
        barrier, release, written = threading.Barrier(2, timeout=6), threading.Event(), threading.Event()
        count = Counter()
        path = project / ('branch-' + mode + '.txt')
        def turn(chat, *args):
            name = chat['room_name']
            count[name] += 1
            if name == '主管' and count[name] == 1:
                return reply(tool='dispatch_plan', args=dict(steps=[dict(id='a', target='开发', message='整理甲'),
                                                                  dict(id='b', target='设计', message='整理乙')]))
            if name == '设计':
                barrier.wait()
                assert release.wait(12)
            if name == '开发':
                if count[name] == 1:
                    barrier.wait()
                    return reply(tool='write_file', args=dict(path=path.name, content='甲'))
                written.set()
            return reply(result='资料已整理')
        with patch('orchestra.runtime.turn', side_effect=turn), patch.object(hub, 'on_notification') as alert:
            tid = begin(hub, graph)
            try:
                first = request(tid)
                assert not path.exists()
                assert alert.call_count == 1 and '授权' in alert.call_args.args[1]
                assert '任务中心' in alert.call_args.args[0] and '开发' not in alert.call_args.args[0]
                if mode == 'suspend':
                    release.set()
                    suspended = wait(hub, tid, '等待授权')
                    assert suspended['approval']['id'] == first['approval']['id'] and alert.call_count == 1
                    continue
                if mode == 'changed':
                    path.write_text('后来创建', encoding='utf8')
                if mode == 'deny':
                    hub.request(dict(op='approve', id=tid, rev=first['rev'], approval=first['approval']['id'], accept=False))
                else:
                    allow(hub, first)
                try:
                    hub.request(dict(op='approve', id=tid, approval=first['approval']['id'], accept=True))
                    raise AssertionError('旧审批不可重放')
                except ValueError:
                    pass
                if mode == 'changed':
                    changed = request(tid)
                    assert alert.call_count == 2
                    assert first['approval']['id'] != changed['approval']['id'] and not changed['approval'].get('scope')
                    assert path.read_text(encoding='utf8') == '后来创建'
                    allow(hub, changed)
                if mode != 'deny':
                    assert written.wait(4), store.load(tid)['events'][-8:]
                    assert path.read_text(encoding='utf8') == '甲'
                    assert len(store.file_revisions(tid)) == 1
            finally:
                release.set()
            tree = wait(hub, tid, '已取消' if mode == 'deny' else '已完成')
            assert tree['runs'] == 1 and not tree.get('approval') and not tree.get('effect')
            if mode == 'deny':
                assert not path.exists() and not store.file_revisions(tid)
            else:
                assert count == Counter(主管=2, 开发=2, 设计=1), count
    print('并行审批不等兄弟，同次运行按原分支恢复、拒绝、重复提交与新建变更重审 OK')

    # 整批均挂起后退出；重启时首个分支还未交付，第二项也应当能独立确认、落盘。
    count = Counter()
    writing, release, other_done = threading.Event(), threading.Event(), threading.Event()
    def both(chat, *args):
        name = chat['room_name']
        count[name] += 1
        if count[name] == 1:
            if name == '主管':
                return reply(tool='dispatch_parallel', args=dict(items=[dict(target='开发', message='整理甲'),
                                                                     dict(target='设计', message='整理乙')]))
            return reply(tool='write_file', args=dict(path=name + '.txt', content=name))
        if name == '开发':
            writing.set()
            assert release.wait(12)
        if name == '设计':
            other_done.set()
        return reply(result='各自整理完毕')
    with patch('orchestra.runtime.turn', side_effect=both), patch.object(hub, 'on_notification') as alert:
        tid = begin(hub, graph)
        suspended = wait(hub, tid, '等待授权')
        assert len([n for n in suspended['nodes'] if n.get('pending_wait')]) == 2
        assert store.restore()[tid]['approval']['id'] == suspended['approval']['id']
        try:
            allow(hub, suspended, scope=True)
            assert writing.wait(5), store.load(tid)['events'][-8:]
            second = request(tid, target='design', name='设计')
            assert alert.call_count == 1, '同批两项独立授权只提醒一次'
            assert not (project/'设计.txt').exists()
            hub.request(dict(op='revoke_approvals', id=tid, rev=second['rev']))
            with_revoked = request(tid, target='design', name='设计')
            assert not store.load(tid).get('host_grants')
            allow(hub, with_revoked)
            assert other_done.wait(5), store.load(tid)['events'][-8:]
        finally:
            release.set()
        tree = wait(hub, tid, '已完成')
        assert len(store.file_revisions(tid)) == 2 and tree['runs'] == 2
        assert count == Counter(主管=2, 开发=2, 设计=2), count
    print('双项挂起后恢复，首位员工仍工作时可撤销复用并独立批准第二项，交付不重算 OK')
    calls = Counter()
    def bad_path(chat, message, *args):
        name = chat['room_name']
        calls[name] += 1
        if name == '主管':
            if calls[name] == 1:
                return reply(tool='request_task', args=dict(target='开发', message='整理资料'))
            assert '父目录' in message and '下属受阻' in message
            return reply(result='部分完成，资料尚未写入')
        return reply(tool='write_file', args=dict(path=f'缺失目录/{calls[name]}.txt', content='资料'))
    with patch('orchestra.runtime.turn', side_effect=bad_path), patch.object(hub,'on_notification') as alert:
        tid = begin(hub, graph)
        tree = wait(hub, tid, '部分完成')
        assert calls == Counter(主管=2, 开发=4), calls
        assert tree['nodes'][1]['state']=='受阻' and not tree.get('effect') and not store.file_revisions(tid)
        assert all('开发' not in a.args[0] for a in alert.call_args_list)
    print('下属写入参数纠错有界，无副作用时交主管，不越级提醒 OK')
    return graph


def check_review(hub, graph, project):
    graph['rooms'][1].update(level=0, tool_plan='auto')
    graph['rooms'][2].update(level=5, tool_plan='auto')
    graph['relations'][0]['actions'].append('supervise')
    graph = hub.request(dict(op='save_board', board=graph))
    delegate = reply(tool='request_task', args=dict(target='开发', message='核对项目测试'))
    # 仅把字符串作为审批命中信号，不访问网络。
    script = reply(tool='run_program', args=dict(program=sys.executable, arguments=['-c', "print('http://127.0.0.1/test')"]))
    done = [reply(result='已核对'), reply(result='已收到结论')]
    with patch('orchestra.runtime.turn', side_effect=[delegate, script, reply(reply='revise:改用已有只读资料'), *done]) as turn:
        tid = begin(hub, graph)
        tree = wait(hub, tid, '已完成')
        assert tree['runs'] == 1 and '【主管审议】' in turn.call_args_list[2].args[1]
        assert '改用已有只读资料' in turn.call_args_list[3].args[1]
        assert not tree['diagnostics'].get('tools', {}).get('run_program')
    with patch('orchestra.runtime.turn', side_effect=[delegate, script, reply(reply='approve:执行'), *done]):
        tid = begin(hub, graph)
        tree = wait(hub, tid, '等待授权')
        assert tree['approval']['applicant'] == '开发' and '网络' in tree['approval']['reason']
        assert not tree['approval'].get('scope') and not tree.get('effect')
        allow(hub, tree)
        tree = wait(hub, tid, '已完成')
        assert tree['diagnostics']['tools']['run_program']['calls'] == 1
        assert tree['calls'] == 5 and tree['runs'] == 2
    print('主管调整方案不弹窗、主管同意不扩权、同一个请求只审议一次 OK')
    return graph


def check_failures(hub, graph):
    graph['rooms'][1].update(level=5, tool_plan='dev')
    graph = hub.request(dict(op='save_board', board=graph))
    failure = reply(tool='run_program', args=dict(program=sys.executable, arguments=['-c', 'raise ValueError(42)']))
    with patch('orchestra.runtime.turn', side_effect=[failure, failure, reply(result='未能通过，已停止')]) as turn:
        tree = wait(hub, begin(hub, graph), '已完成')
        assert tree['diagnostics']['tools']['run_program']['calls'] == 1
        assert tree['diagnostics']['program_failures'] == 1 and '未重复运行' in turn.call_args_list[-1].args[1]
    print('真实失败回执后不重复执行原命令 OK')
    return graph


def check_self_test(hub, graph, project):
    graph['rooms'][1].update(level=3)
    graph = hub.request(dict(op='save_board', board=graph))
    (project/'checks').mkdir()
    test = workspace.TESTS[0]
    script = project/'checks'/test
    script.write_text('print(1)', 'utf8')
    run = reply(tool='run_test', args=dict(name=test))
    with patch.object(workspace, 'ROOT', project), patch('orchestra.runtime.turn', side_effect=[run, reply(result='完毕')]):
        tree = wait(hub, begin(hub, graph), '等待授权')
        assert test in tree['approval']['scope_label']
        script.write_text('print(2)', 'utf8')
        allow(hub, tree, scope=True)
        changed = wait(hub, tree['id'], '等待授权')
        assert not changed.get('host_grants') and tree['approval']['scope'] != changed['approval']['scope']
        allow(hub, changed, scope=True)
        tree = wait(hub, tree['id'], '已完成')
        assert tree['diagnostics']['tools']['run_test']['calls'] == 1
    graph['rooms'][1].update(level=5)
    graph = hub.request(dict(op='save_board', board=graph))
    with patch.object(workspace, 'ROOT', project), patch.object(hub, 'auto_approve', True), \
            patch('orchestra.runtime.turn', side_effect=[run, reply(result='完毕')]):
        tree = wait(hub, begin(hub, graph), '等待授权')
        assert not tree.get('effect') and tree['approval']['scope_label']
        allow(hub, tree)
        done = wait(hub, tree['id'], '已完成')
        assert done['diagnostics']['tools']['run_test']['calls'] == 1
    print('固定自检内容变化使旧授权失效、L5 自动同意不放行、临时字节码环境实际运行 OK')


if __name__ == '__main__':
    root = Path(tempstore.mkdtemp('misc', prefix='orchestra-approvals-')).resolve()
    hub, graph = setup_org(root)
    try:
        project = root/'project'
        project.mkdir()
        graph['areas'] = [dict(id='docs', name='资料', color='jade', x=-280, y=0, w=720, h=200, folders=[str(project)])]
        graph = check_documents(hub, graph, project)
        graph = check_parallel(hub, graph, project)
        graph = check_review(hub, graph, project)
        graph = check_failures(hub, graph)
        check_self_test(hub, graph, project)
    finally:
        hub.close()
        shutil.rmtree(root, ignore_errors=True)
    print('Orchestra 分层授权与复用 OK')
