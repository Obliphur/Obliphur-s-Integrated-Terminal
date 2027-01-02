"""文件冲突请示和跨节点任务成果索引专项排查。"""
from _orchestra_p14_check import setup_org
from _orchestra_p32_check import reply, wait, patch, Path, tempstore, shutil
from orchestra import artifacts, work_progress, tasks


def check(root):
    hub, graph = setup_org(root)
    try:
        folder = root.resolve() / 'shared'
        folder.mkdir()
        target = folder/'shared.txt'
        target.write_text('已更新',encoding='utf8')
        graph['rooms'][2].update(level=5)
        graph['relations'][0]['actions'].append('supervise')
        graph = hub.request(dict(op='save_board',board=graph))
        req = dict(op='queue',source='main',target='one',message='完成资料核对',revision=graph['revision'])
        seq = [reply(tool='request_task',args=dict(wait=True, target='开发',message='核对')),
               reply(tool='write_file',args=dict(path=str(target),content='旧版1')),
               reply(tool='write_file',args=dict(path=str(target),content='旧版2')),
               reply(reply='revise:请只读取，不再修改'),reply(tool='read_file',args=dict(path=str(target))),
               reply(result='已检查'),reply(result='已核对')]
        with patch('orchestra.runtime.turn',side_effect=seq) as model:
            tree = wait(hub,hub.request(req)['id'],'已完成')
            assert '文件连续冲突' in model.call_args_list[3].args[1]
            assert '不再修改' in model.call_args_list[4].args[1]
            assert not tree.get('effect') and target.read_text(encoding='utf8')=='已更新'
        store = hub.main.tasks
        source = tree['nodes'][1]
        child = dict(depends_on=[source['id']],tool_names=['read_artifact','read_file'])
        art = artifacts.create(store,task_id=tree['id'],node_id=source['id'],room_id='two',name='前置资料',content='不传原文')
        store.record_file_revision(task_id=tree['id'],node_id=source['id'],room_id='two',area_folder=str(folder),
                                   rel_path=target.name,before=None,after=b'x',diff_text='test')
        room = dict(level=1,mounts=[str(folder)])
        indices = work_progress.shared_artifacts(store,tree,child)
        assert art['id']==indices[0]['id'] and '不传原文' not in str(indices)
        assert work_progress.shared_paths(store,tree,child,room)==['D1:shared.txt']
        for other in (dict(child,tool_names=[]),dict(child,depends_on=[tasks.current(tree)['id']])):
            assert not work_progress.shared_artifacts(store,tree,other)
            assert not work_progress.shared_paths(store,tree,other,room)
        print('P33.4 连续冲突由主管协调、未覆盖、文件与成果按依赖和权限交接 OK')
        from orchestra import files_flow, workspace
        target.write_bytes(b'a\nb\nc\n')
        proposal = dict(path=str(target),content='A\nb\nc\n')
        def merge(*args):
            files_flow.change(store,dict(task_id=tasks.uid(),node_id=tasks.uid(),room_id='two'),
                              dict(level=5,mounts=[]),'',target,b'a\nb\nc\n',b'a\nb\nC\n')
            return reply(tool='write_file',args=proposal)
        steps = iter([reply(tool='read_file',args=dict(path=str(target))),merge,
                      reply(tool='write_file',args=proposal),reply(result='完毕')])
        def run(*args):
            item = next(steps)
            return item(*args) if callable(item) else item
        graph['edges'].append(['main','two'])
        graph = hub.request(dict(op='save_board',board=graph))
        with patch('orchestra.runtime.turn',side_effect=run):
            done = wait(hub,hub.request(dict(req,target='two',revision=graph['revision']))['id'],'已完成')
        node = tasks.current(done)
        assert target.read_bytes()==b'A\nb\nC\n' and len(store.file_revisions(done['id']))==1
        assert any('幂等防重命中' in s for s in node['steps'])
        assert node['file_versions'][workspace.version_key(target)]==files_flow.version(target.read_bytes())
        print('P33.2 真实 Job 合并后相同调用命中防重，只写入一次 OK')
        batch = reply(tools=[dict(tool='read_file',args=dict(path=str(target))),
                             dict(tool='write_file',args=dict(path=str(target),content='过期内容'))])
        with patch('orchestra.runtime.turn',side_effect=[batch,reply(result='放弃旧写入')]) as model:
            guarded = wait(hub,hub.request(dict(req,target='two',reset=True,revision=graph['revision']))['id'],'已完成')
            assert '本批未执行' in model.call_args.args[1]
            assert target.read_bytes()==b'A\nb\nC\n' and not store.file_revisions(guarded['id'])
        print('跨阶段：同轮先读后写不能绕过版本保护 OK')
        # 主管决策期间用户补充的指令必须随改派移动，且不应把仅接收员工列作执行候选。
        graph['rooms'][4]['policy']='receive'
        graph = hub.request(dict(op='save_board',board=graph))
        import threading
        entered, resume = threading.Event(), threading.Event()
        def transfer(chat,msg,folder,ctx):
            if '下级模型调用失败' in msg:
                assert '汇总' not in msg and '设计' in msg
                entered.set()
                assert resume.wait(5)
                return reply(reply='reassign:设计')
            if chat['room_name']=='开发':
                raise RuntimeError('故障')
            if chat['room_name']=='设计':
                assert '仅核对蓝版' in msg
                return reply(result='蓝版核对完毕')
            if '蓝版核对完毕' in msg:
                return reply(result='完成')
            return reply(tool='request_task',args=dict(wait=True, target='开发',message='核对资料'))
        with patch('orchestra.runtime.turn',side_effect=transfer):
            tid = hub.request(dict(req,reset=True,revision=graph['revision']))['id']
            try:
                assert entered.wait(5)
                hub.request(dict(op='interject',id=tid,target='two',message='仅核对蓝版'))
            finally:
                resume.set()
            done = wait(hub,tid,'已完成')
        assert not done['task_injections'] and done['nodes'][-1]['target']=='design'
        print('P34.3 监督改派排除仅接收员工，审议期间新指示一并交接 OK')
    finally:
        hub.close()


if __name__=='__main__':
    root = Path(tempstore.mkdtemp('misc',prefix='orchestra-handover-'))
    try:
        check(root)
    finally:
        shutil.rmtree(root)
