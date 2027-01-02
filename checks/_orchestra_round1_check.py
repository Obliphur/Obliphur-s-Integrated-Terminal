"""P37～40 隔离项目：真实工具、结构化验收、长任务回放和缓存清理。"""
import json
import sys
from _orchestra_p35_check import setup_org, Path, tempstore, shutil, patch, reply, wait
from orchestra import areas, work_state, workspace, verifier, tasks, board, native


def trial(root,hub,g):
    data=root/'project';data.mkdir()
    g['rooms'][1].update(level=5,tool_plan='dev',policy='always')
    g.setdefault('profile_limits', {})[g['rooms'][1]['profile']] = {'context_window_tokens': 32000}
    g['areas']=[dict(id='a',name='开发',color='jade',x=-260,y=0,w=200,h=200,folders=[str(data)])]
    g=hub.request(dict(op='save_board',board=g))
    room=areas.effective(g,board.effective_rooms(g)["one"])
    store=hub.main.tasks
    def queue(message,model,status='已完成'):
        replies = None if callable(model) else iter(model)
        handoffs = []
        def turn(chat, msg, folder, ctx):
            if ctx.get('_compact_handoff'):
                assert 'compact_ready' in msg
                handoffs.append(msg)
                return reply(compact_ready=True, summary='已记录本轮资料，继续核对未读部分')
            return model(chat, msg, folder, ctx) if callable(model) else next(replies)
        with patch('orchestra.runtime.turn',side_effect=turn):
            ident=hub.request(dict(op='queue',source='main',target='one',revision=g['revision'],message=message))['id']
            tree = wait(hub,ident,status)
            assert tree['diagnostics'].get('auxiliary_calls', 0) == len(handoffs)
            return tree
    tools=workspace.tools(room,False)
    schemas={s['name']:s['inputSchema'] for s in native.schemas(tools)}
    assert schemas['edit_file']['properties']['edits']['type']=='array'
    assert schemas['read_file']['properties']['ranges']['type']=='array'
    assert 'git' not in workspace.tools(dict(room,level=2),False)
    desktop=data/'desktop.py'
    desktop.write_text('# other\n'*133+'DEFAULT_VIEW = "office"\n'+'# note 0123456789\n'*66000,'utf8')
    from orchestra.files_flow import version
    sha=version(desktop.read_bytes())
    read=reply(tool='read_file',args=dict(path='desktop.py',start_line=134,end_line=134))
    edit=reply(tool='edit_file',args=dict(path='desktop.py',edits=[dict(oldText='"office"',newText='"canvas"')],version=sha))
    tree=queue('请修改 desktop.py 的视图默认值',[read,edit,reply(reply='已写入目标文件')])
    assert tree['completion_report']['ok'] and '"canvas"' in desktop.read_text('utf8') and len(store.file_revisions(tree['id']))==1
    n=tree['nodes'][0];n['steps'].clear()
    def verify():return verifier.verify_completion(tree,n,'已写入目标文件',verifier.build_ledger(tree,store),g)
    assert verify()['ok']
    desktop.write_text('# new\n','utf8')
    assert not verify()['ok']
    print('P37–38 >1 MiB 节选、版本绑定局部编辑、清空展示历史仍验收、外改拦截 OK')
    for i in range(7):
        (data/f'part{i}.py').write_text('# before\n'*133+f'FOUND{i} = True\n'+'# 0123456789\n'*900,'utf8')
    seq=[]
    def cycle(chat,msg,folder,ctx):
        seq.append(msg)
        assert '宿主进度检查' not in msg
        if len(seq) == 10:
            assert 'FOUND0' in msg and 'FOUND1' in msg
            return reply(reply='已定位并核实')
        return reply(tool='read_file',args=dict(path=f'part{(len(seq)-1)%7}.py',start_line=134))
    tree=queue('定位默认视图相关文件',cycle)
    n=tree['nodes'][0];d=tree['diagnostics']
    assert len(seq)==10 and not d.get('corrections') and d['tool_reuses']==2 and d['calls']==10+d['auxiliary_calls'],d
    assert 0 < d['auxiliary_calls'] < len(seq) and any('已记录本轮资料' in msg for msg in seq)
    assert all('已覆盖' not in msg for msg in seq)
    row=n['work_index'][0];ident=row['id'];request=dict(id=ident,limit=300)
    assert 'FOUND0' in work_state.open_result(store,tree,n,room,request)
    for invalid in (dict(room,level=1),dict(room,mounts=[]),dict(room,id='two')):
        try:work_state.open_result(store,tree,n,invalid,request)
        except ValueError:pass
        else:raise AssertionError('旧授权读取了索引')
    assert work_state.reuse(store,tree,n,room,row['arguments']) is not None
    (data/'part0.py').write_text('changed','utf8')
    assert work_state.reuse(store,tree,n,room,row['arguments']) is None
    hub.request(dict(op='clear_tool_results',id=tree['id'],rev=tree['rev'],confirmed=True))
    assert not store.load(tree['id'])['nodes'][0].get('work_index')
    with store.open() as db:assert not db.execute('SELECT 1 FROM tool_outputs WHERE task=?',(tree['id'],)).fetchone()
    print('P38–40 七步回放：不注入纠偏、2 次复用、索引跨折叠保留、撤权拒绝、缓存重置 OK')
    # 第一次读取、八轮同版无新增；不消耗另一次监督调用，第十轮直接根据证据交付。
    tail = []
    def converge(chat,msg,folder,ctx):
        tail.append(msg)
        if len(tail) > 1:
            assert 'FOUND1' in msg and '已覆盖' not in msg
        if len(tail) == 10:
            return reply(reply='已核对重复行，保留现有结论')
        return reply(tool='read_file', args=dict(path='part1.py', ranges=[[134,134]]))
    tree=queue('核对现有资料',converge)
    assert len(tail)==10 and tree['diagnostics']['tool_reuses']==8, (len(tail), tree['diagnostics'])
    assert tree['calls']==len(tail)+tree['diagnostics'].get('auxiliary_calls',0) and tree['completion_report']['ok']
    print('P61–62 同版读取透明复用，交付仍经原验收 OK')
    tree=queue('检查日志',[reply(tool='run_program',args={'program':sys.executable,'arguments':['-c',"print('A'*15000+'END')"]}),reply(reply='日志已检查')])
    n=tree['nodes'][0];ref=n['work_index'][-1]['id']
    assert 'END' in work_state.open_result(store,tree,n,room,dict(id=ref,offset=14500))
    print('P37–40 实际长输出、分页取回与原命令不重放 OK')


if __name__=='__main__':
    root=Path(tempstore.mkdtemp('misc',prefix='orchestra-round1-'))
    hub,g=setup_org(root)
    try:trial(root,hub,g)
    finally:hub.close();shutil.rmtree(root,ignore_errors=True)
