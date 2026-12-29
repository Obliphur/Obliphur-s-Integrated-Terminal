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
        with patch('orchestra.runtime.turn',side_effect=model):
            ident=hub.request(dict(op='queue',source='main',target='one',revision=g['revision'],message=message))['id']
            return wait(hub,ident,status)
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
        if '宿主进度检查：' in msg:
            assert '7 步' in msg and '134' in msg and 'FOUND0' in msg
            return reply(reply='已定位并停止重复阅读')
        assert len(seq)<=17
        return reply(tool='read_file',args=dict(path=f'part{(len(seq)-1)%7}.py',start_line=134))
    tree=queue('定位默认视图相关文件',cycle)
    n=tree['nodes'][0];d=tree['diagnostics']
    assert len(seq)==15 and d['corrections']==1 and d['tool_reuses']==7 and d['calls']==15,d
    assert max(map(len,seq))<27000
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
    print('P38–40 七步回放：第 14 步纠偏、7 次复用、索引跨折叠保留、撤权拒绝、缓存重置 OK')
    tree=queue('检查日志',[reply(tool='run_program',args={'program':sys.executable,'arguments':['-c',"print('A'*15000+'END')"]}),reply(reply='日志已检查')])
    n=tree['nodes'][0];ref=n['work_index'][-1]['id']
    assert 'END' in work_state.open_result(store,tree,n,room,dict(id=ref,offset=14500))
    print('P37–40 实际长输出、分页取回与原命令不重放 OK')


if __name__=='__main__':
    root=Path(tempstore.mkdtemp('misc',prefix='orchestra-round1-'))
    hub,g=setup_org(root)
    try:trial(root,hub,g)
    finally:hub.close();shutil.rmtree(root,ignore_errors=True)
