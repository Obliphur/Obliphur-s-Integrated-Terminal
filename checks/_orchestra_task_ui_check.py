"""真实工作流页面、隔离的任务快照与请求；不启动工作台、模型或工具。"""
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import tempstore
from orchestra import board, tasks, tool_dispatch
from orchestra.__main__ import Desk
from orchestra.hub import Hub


def collaboration(hub, graph):
    from orchestra import context_assembler, subtask_results
    tree = tasks.create(dict(source='main', target='one', message='协作回执'), graph, 'mock')
    root = tasks.current(tree)
    tree.update(status='执行中')
    children = [tasks.node('one', 'two', '修复', parent=root['id'], action='delegate') for _ in range(3)]
    tree['nodes'].extend(children)
    root.update(state='等待并行子任务', waiting_batch=[c['id'] for c in children])
    old, new, live = children
    old.update(state='受阻', output='部分完成', batch_id='a')
    new.update(state='已完成', previous_task_id=old['id'], previous_revision=1, batch_id='b',
               write_paths=['src/test.py'])
    subtask_results.record_output(new, '交付甲')
    live.update(state='执行中', batch_id='b')
    assert tasks.compute_room_states(tree)[0]['one']['progress'] == '2/3'
    context = context_assembler.assignment(new, dict(mounts=['E:/work/demo'], level=2))
    assert 'src/test.py' in context and 'D1' in context and '不授予权限' in context and 'E:/' not in context
    hub.main.tasks.save(tree)
    def details():
        return hub.request(dict(op='task_detail', id=tree['id']))['nodes']
    assert details()[2]['previous_task_id'] == old['id']
    req = dict(op='review_delivery', id=tree['id'], node=new['id'], rev=tree['rev'], revision=2, status='已验收')
    for bad in (dict(revision=1), dict(node=old['id'], revision=1), dict(node=root['id']), dict(rev=-1)):
        try:
            hub.request(dict(req, **bad))
        except ValueError:
            continue
        raise AssertionError(bad)
    hub.request(req)
    assert details()[2]['review_status'] == '已验收'
    saved = hub.main.tasks.load(tree['id'])
    subtask_results.record_output(saved['nodes'][2], '交付乙')
    hub.main.tasks.save(saved)
    assert 'review_status' not in details()[2]
    print('跨批次受阻回执、派工范围、版本验收与过期失效 OK')


def snapshots(root):
    hub = Hub(Desk(root/'Orchestra'))
    try:
        desk = hub.main
        graph = board.initial()
        tree = tasks.create(dict(source='main',target='one',message='测试任务'), graph, 'mock')
        node = tasks.current(tree)
        tree.update(status='执行中', effect='启动客户端', effect_node=node['id'])
        node.update(state='执行中')
        for name in ['update_plan']*4 + ['dispatch_plan'] + ['list_files']*21:
            tool_dispatch.settle(node, dict(tool=name,args={}), '成功')
        tree['diagnostics'] = dict(tool_calls=21)
        desk.tasks.save(tree)
        row = desk.states[tree['id']] = tasks.public(tree)
        detail = hub.request(dict(op='task_detail',id=tree['id']))
        assert not row['uncertain'] and not detail['state']['uncertain'] and detail['state']['recovery'] is None
        assert detail['diagnostics']['settled_tools'] == dict(update_plan=4,dispatch_plan=1,list_files=21)
        assert detail['tool_queue']['success'] == 26 and detail['diagnostics']['tool_calls'] == 21
        for status in ('失败','已中断','已取消'):
            stopped = tasks.public(dict(tree,status=status))
            assert stopped['uncertain'] and stopped['recovery']['operation'] == '启动客户端'
        poll = dict(op='jobs',view='updates',catalog_version=desk.catalog.stamp())
        first = hub.request(poll)
        assert first['unread'] == hub.request(dict(op='unread')) and not first['catalog_changed']
        poll.update(known={tree['id']:first['jobs'][0]['live_stamp']},catalog_version='旧版')
        repeat = hub.request(poll)
        assert repeat['catalog_changed'] and not repeat['jobs'] and repeat['ids'] == [tree['id']]
        # 只变预览或暂停、版本未增加时也必须推送；终态不复用运行戳。
        row['preview'] = '新回复'
        assert hub.request(poll)['jobs'][0]['preview'] == '新回复'
        row['preview'] = ''
        row.update(active='two',approval=dict(id='branch',title='写入文件'))
        live = hub.request(dict(op='task_detail',id=tree['id']))['state']
        assert live['active'] == 'two' and live['approval']['id'] == 'branch' and not live['done']
        row['rev'] += 1
        assert not hub.request(dict(op='task_detail',id=tree['id']))['state']['approval']
        row.update(active='one',approval=None,rev=tree['rev'])
        desk.paused = True
        assert hub.request(poll)['jobs'][0]['status'] == '已暂停'
        desk.paused = False
        desk.states[tree['id']] = tasks.public(dict(tree,status='已中断'))
        assert hub.request(poll)['jobs'][0]['uncertain']
        collaboration(hub, graph)
        print('运行中不提示恢复、中断保留核实、结算和计时分开、运行增量轮询 OK')
    finally:
        hub.close()


if __name__ == '__main__':
    root = tempstore.mkdtemp('misc', prefix='orchestra-task-ui-')
    try:
        snapshots(Path(root))
        env = dict(os.environ, TEMP=root, TMP=root, TMPDIR=root)
        modules = Path.home() / '.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules'
        if modules.is_dir():
            env['NODE_PATH'] = os.pathsep.join(filter(None, [env.get('NODE_PATH'), str(modules)]))
        for script in (Path(__file__).with_suffix('.js'), Path(__file__).with_name('_orchestra_form_ui_check.js')):
            subprocess.run(['node', str(script)], cwd=ROOT, env=env, timeout=70, check=True)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print('任务界面：入口去重、原任务补充、异常恢复与按需诊断 OK')
