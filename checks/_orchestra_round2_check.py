"""P41～44 真实任务快照、审批、失败依赖、崩溃边界和原任务续办。"""
import sys
import threading
from _orchestra_p35_check import setup_org, Path, tempstore, shutil, patch, reply, wait
from orchestra import areas, artifacts, board, runtime, tasks, tool_dispatch, tool_queue, workspace


def tool(name, **args):
    return dict(tool=name, args=args)


def trial(root, hub, graph):
    project = root/'project'
    project.mkdir()
    for name in ('a','b'):
        (project/(name+'.txt')).write_text('old '+name,'utf8')
    graph['rooms'][1].update(level=2, tool_plan='files', policy='always')
    graph['areas']=[dict(id='a',name='开发',color='jade',x=-260,y=0,w=200,h=200,folders=[str(project)])]
    graph=hub.request(dict(op='save_board',board=graph))
    store = hub.main.tasks
    def begin():
        return hub.request(dict(op='queue',source='main',target='one',message='核对项目内容',revision=graph['revision']))['id']
    def approve(tree):
        hub.request(dict(op='approve',id=tree['id'],rev=tree['rev'],approval=tree['approval']['id'],accept=True))
    graph['rooms'][1]['tool_plan']='auto'
    graph=hub.request(dict(op='save_board',board=graph))
    read = tool('read_file',path='a.txt')
    stat = tool('file_manage',action='stat',path='b.txt')
    steps = [tool('update_plan',stages=[dict(title='核对文件',status='进行中')]),
             tool('discover_tools',query='edit_file'),tool('list_files',path=''),read,stat,stat]
    finish = tool('update_plan',stages=[dict(title='核对文件',status='已完成',note='已核对文件属性')])
    with patch('orchestra.runtime.turn',side_effect=[reply(tools=steps),reply(**finish),reply(result='已核对')]):
        tree=wait(hub,begin(),'已完成')
    node=tasks.current(tree)
    assert [r['tool'] for r in node['tool_receipts']]==[s['tool'] for s in [*steps,finish]],node['steps']
    assert all(r['result']['status']=='success' for r in node['tool_receipts'])
    assert 'discover_tools' not in node['tool_names'] and 'edit_file' in node['discovered_tools']
    assert not tree.get('write_epoch') and not node.get('acted') and not store.file_revisions(tree['id'])
    print('发现与读取同批成功；连续查属性不增写入版本、不触发写入回执 OK')

    views=[]
    responses=iter([reply(tools=[read,stat,tool('file_manage',action='delete',path='a.txt')]),
                    reply(**read),reply(result='只读核对')])
    def inspect(chat,msg,folder,ctx):
        views.append(set(ctx['tools']))
        return next(responses)
    with patch('orchestra.runtime.turn',side_effect=inspect):
        tree=wait(hub,begin(),'已完成')
    node=tasks.current(tree)
    assert tree['diagnostics']['rejected_batches']==1 and len(node['tool_receipts'])==1
    assert node['steps'][0].count('本批未执行')==1 and '第 3 项 file_manage' in node['steps'][0]
    assert 'edit_file' in views[0] and 'edit_file' not in views[1] and 'edit_file' in views[2],views
    assert (project/'a.txt').read_text('utf8')=='old a'
    graph['rooms'][1]['tool_plan']='files'
    graph=hub.request(dict(op='save_board',board=graph))
    with patch('orchestra.runtime.turn',side_effect=[reply(tools=steps),reply(result='已停止')]):
        tree=wait(hub,begin(),'已完成')
    assert not tasks.current(tree).get('tool_receipts') and tree['diagnostics']['rejected_batches']==1
    print('真实写操作整批拦截并仅下一轮收窄，未开放的工具发现不放行 OK')
    barrier=threading.Barrier(2)
    original=workspace.execute
    calls=[]
    def observing(room,name,args,*a,**kw):
        if name=='read_file':
            calls.append(args['path'])
            barrier.wait(4)
        return original(room,name,args,*a,**kw)
    items=[dict(tool('read_file',path='missing.txt'),id='missing'),
           dict(tool('read_file',path='b.txt'),depends_on=['missing']),
           tool('read_file',path='a.txt',start_line='1')]
    with patch('orchestra.runtime.turn',side_effect=[reply(tools=items),reply(result='仅确认部分内容')]),patch.object(workspace,'execute',side_effect=observing):
        tid=begin()
        tree=wait(hub,tid,'已完成')
    assert sorted(calls)==['a.txt','missing.txt'],calls
    stats=store.details(tid)['tool_queue']
    assert stats==dict(success=1,failed=1,skipped=1,pending=0,running=0),stats
    assert not tree['nodes'][0].get('tool_queue')
    assert [x[1]['path'] for x in tree['nodes'][0]['evidence'] if x[0]=='read_file']==['a.txt']
    print('P41 真实并行读取，失败项与依赖隔离，成功证据独立保存 OK')

    writes=[tool('write_file',path=f'{i}.txt',content=f'created {i}') for i in (1,2)]
    with patch('orchestra.runtime.turn',side_effect=[reply(tools=writes),reply(result='处理完毕')]):
        tid=begin()
        first=wait(hub,tid,'等待授权')
        approve(first)
        second=wait(hub,tid,'等待授权')
        assert (project/'1.txt').exists() and not (project/'2.txt').exists()
        assert first['approval']['id']!=second['approval']['id']
        assert [r['state'] for r in tasks.current(second)['tool_queue']['items']]==['success','running']
        approve(second)
        tree=wait(hub,tid,'已完成')
    assert tree['calls']==2 and len(store.file_revisions(tid))==2 and store.details(tid)['tool_queue']['success']==2
    print('P41～43 分项授权，跨三次运行不重放已写入文件 OK')

    with patch('orchestra.runtime.turn',side_effect=[reply(tools=[tool('write_file',path='stale.txt',content='旧范围'),
            tool('write_file',path='later.txt',content='不应执行')]),reply(result='重新评估范围')]):
        tree=wait(hub,begin(),'等待授权')
        graph['rooms'][1].update(level=1,tool_plan='lookup')
        graph=hub.request(dict(op='save_board',board=graph))
        try:
            approve(tree)
            raise AssertionError('授权变化后仍消费了旧批准')
        except ValueError: pass
        hub.request(dict(op='rebind_task',id=tree['id'],rev=tree['rev'],confirm=True,resume=True))
        tree=wait(hub,tree['id'],'已完成')
        assert not any((project/x).exists() for x in ('stale.txt','later.txt'))
        assert store.details(tree['id'])['tool_queue']['skipped']==2
    print('P43 授权变化使旧审批和排队写入同时失效 OK')

    graph['rooms'][1].update(level=5,tool_plan='dev')
    graph=hub.request(dict(op='save_board',board=graph))
    room=areas.effective(graph,board.effective_rooms(graph)['one'])
    # 模拟进程在某个并发读组中退出。重启只重排未确认完成的读，并且不额外请求模型生成队列。
    job=runtime.Job(hub.main,dict(source='main',target='one',message='核对两处内容'),graph)
    tree=job.t
    node=tasks.current(tree)
    _,grants,allowed=job._refresh_links('one',node,room)
    queue=tool_queue.build([tool('read_file',path=x+'.txt') for x in ('a','b')],room,runtime.READONLY_TOOLS)
    node['tool_queue']=dict(queue,stamp=tool_dispatch.stamp(room,allowed,node,grants))
    queue=node['tool_queue']
    tool_queue.start(queue,0)
    tool_queue.finish(queue,0,dict(status='success'))
    tool_queue.start(queue,1)
    node['steps'].append('第一项已完成')
    tree.update(status='执行中',run=tasks.uid(),runs=1)
    store.save(tree,start=True)
    store.restore()
    recovered=store.load(tree['id'])
    assert recovered.get('restart_pending') and [i['state'] for i in tasks.current(recovered)['tool_queue']['items']]==['success','pending']
    with patch('orchestra.runtime.turn',return_value=reply(result='已核对')),patch.object(workspace,'execute',wraps=original) as fn:
        with hub.lock:
            hub.start(hub.main,{},recovered)
        tree=wait(hub,tree['id'],'已完成')
        assert fn.call_count==1 and fn.call_args.args[2]['path']=='b.txt'
    artifact=dict(task_id=tree['id'],node_id=node['id'],room_id='one',name='测试成果',content='记录',operation='test-op')
    assert artifacts.create(store,**artifact)['id']==artifacts.create(store,**artifact)['id']
    assert len(artifacts.list_for_task(store,tree['id']))==1
    print('P42 重启只恢复未完成的安全读，成果写后断电防重 OK')

    # 每次崩溃前都有一个新的安全只读回执时，连续无进展计数必须重置；旧字段缺失也要兼容。
    progress_tree = tasks.create(dict(source='main', target='one', message='连续读取'), graph,
                                 hub.main.catalog.stamp())
    progress_node = tasks.current(progress_tree)
    progress_queue = tool_queue.build([tool('read_file', path=f'{name}.txt') for name in ('a', 'b', 'c', 'd')],
                                      room, runtime.READONLY_TOOLS)
    progress_node['tool_queue'] = dict(progress_queue, stamp='readonly-progress')
    progress_tree.update(status='执行中', run=tasks.uid(), runs=1)
    # 故意不写新字段，模拟旧快照首次恢复。
    def crash_after_read(tree, index):
        node = tasks.current(tree)
        queue = node['tool_queue']
        tool_queue.start(queue, index)
        tool_queue.finish(queue, index, dict(status='success'))
        next_index = next((i for i, item in enumerate(queue['items']) if item['state'] == 'pending'), None)
        if next_index is not None:
            tool_queue.start(queue, next_index)
        tree['status'] = '执行中'
        store.save(tree, timeline=[(node['target'], 'system', 'work_checkpoint', '安全只读已落盘', node['id'])])

    crash_after_read(progress_tree, 0)
    store.save(progress_tree, start=True)
    for expected_restarts, index in ((1, 1), (2, 2), (3, 3)):
        store.restore()
        progress_tree = store.load(progress_tree['id'])
        assert progress_tree['status'] == '冷却重试中'
        assert progress_tree['restarts'] == expected_restarts
        node = tasks.current(progress_tree)
        node['state'] = '待处理'
        crash_after_read(progress_tree, index)
    store.restore()
    progress_tree = store.load(progress_tree['id'])
    assert progress_tree['status'] == '冷却重试中' and progress_tree['restarts'] == 4
    assert progress_tree['no_progress_restarts'] == 0, progress_tree

    # 没有新增安全只读成果时仍受连续无进展上限约束，且风险写入不进入自动恢复边界。
    for _ in range(tasks.MAX_NO_PROGRESS_RESTARTS):
        progress_tree['status'] = '执行中'
        store.save(progress_tree, timeline=[(node['target'], 'system', 'work_checkpoint', '无新增进展', node['id'])])
        store.restore()
        progress_tree = store.load(progress_tree['id'])
    assert progress_tree['status'] == '已中断' and progress_tree['no_progress_restarts'] == tasks.MAX_NO_PROGRESS_RESTARTS
    risky = dict(progress_tree, status='执行中', finished=False, effect='写入文件 · 未核实', effect_node=progress_tree['current'])
    assert not tasks.restartable(risky)
    print('P42 连续崩溃的新安全只读进展重置无进展计数；无进展上限、旧状态兼容和风险写入防护 OK')

    missing=workspace.ProgramNotStarted('未找到程序 rg')
    with patch('orchestra.workspace._run_program',side_effect=missing) as cmd,patch('orchestra.runtime.turn',side_effect=[
            reply(tool='run_program',args=dict(program='rg',arguments=['-F','old'],folder='D1')),reply(result='已核对')]):
        tree=wait(hub,begin(),'已完成')
    assert cmd.call_count==1 and any(x[0]=='search_code' for x in tasks.current(tree)['evidence'])
    assert not tree.get('effect')
    hub.request(dict(op='auto_approve',enabled=False))
    with patch('orchestra.runtime.turn',return_value=reply(tool='run_program',args=dict(program=sys.executable,
            arguments=['-c',"from pathlib import Path;Path('a.txt').unlink()"],cwd=str(project)))):
        tree=wait(hub,begin(),'等待授权')
    assert '高风险' in tree['approval']['title'] and (project/'a.txt').exists()
    hub.request(dict(op='cancel',id=tree['id'],rev=tree['rev']))
    assert (project/'a.txt').exists()
    hub.request(dict(op='auto_approve',enabled=True))
    with patch('orchestra.runtime.turn',side_effect=[reply(tool='run_program',args=dict(program=sys.executable,
            arguments=['-c','print(123)'],cwd=str(project))),reply(result='已完成检查')]):
        done = wait(hub,begin(),'已完成')
        assert not done.get('approval') and not done.get('effect')
    print('P42～43 缺少程序后改用已授权搜索，L5 高风险审批随全局开关切换 OK')

    # 模拟已启动但回执丢失，用户必须明确核实；同时补充的指示在原节点生效。
    with patch('orchestra.runtime.turn',side_effect=[reply(tool='run_program',args=dict(program=sys.executable,
            arguments=['-c','print(1)'],folder='D1')),reply(result='按补充指示完成')]) as model,patch('orchestra.project_tools.subprocess.Popen',side_effect=RuntimeError('启动边界中断')) as proc:
        tree=wait(hub,begin(),'失败')
        assert tree.get('effect')
        for args in ({},{'verified':True}):
            try:
                hub.request(dict(op='retry',id=tree['id'],rev=tree['rev'],**args))
                raise AssertionError('未完整核实被放行')
            except ValueError: pass
        hub.request(dict(op='retry',id=tree['id'],rev=tree['rev'],verified=True,applied=True,message='只需概述，不要重新执行'))
        resumed=wait(hub,tree['id'],'已完成')
        assert '只需概述，不要重新执行' in model.call_args.args[1] and proc.call_count==1
        assert resumed['runs']==2 and not resumed.get('effect') and tasks.current(resumed).get('verified_calls')
    print('P42～44 未知副作用核实、补充指示与原任务续办 OK')


if __name__=='__main__':
    root=Path(tempstore.mkdtemp('misc',prefix='orchestra-round2-'))
    hub,g=setup_org(root)
    try:
        trial(root,hub,g)
    finally:
        hub.close()
        shutil.rmtree(root,ignore_errors=True)
