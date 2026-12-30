"""临时画布：主管先选方案、本机权限单独确认、复用边界和失败纠偏。"""
import sys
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
        graph = check_review(hub, graph, project)
        graph = check_failures(hub, graph)
        check_self_test(hub, graph, project)
    finally:
        hub.close()
        shutil.rmtree(root, ignore_errors=True)
    print('Orchestra 分层授权与复用 OK')
