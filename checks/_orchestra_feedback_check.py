"""用户授权、独立审查、断网恢复及验收反馈集成测试。"""
from _orchestra_p35_check import records, Path, tempstore, shutil, patch, wait, reply, setup_org


def review(hub,g):
    req = dict(op='queue',source='main',target='one',revision=g['revision'],message='请给出简短的建议，交给另一名员工独立复核')
    def model(chat,msg,folder,ctx):
        if '任务要求提取器' in msg:
            return reply(reply='{}')
        if '任务完工验收器' in msg:
            assert chat['target']=='rev' and not ctx['tools'] and not chat['history'] and not chat['memory']
            return reply(reply='{"pass":true}')
        return reply(result='优先减少重复操作')
    with patch('orchestra.runtime.turn',side_effect=model) as calls:
        tid=hub.request(req)['id']
        first=wait(hub,tid,'等待授权')
        assert '审查' in first['approval']['title'] and '优先减少重复操作' in first['approval']['detail']
        count = calls.call_count
        assert 'awaiting_review' in first['nodes'][0]
        hub.request(dict(op='approve',id=tid,approval=first['approval']['id'],accept=True))
        done=wait(hub,tid,'已完成')
        assert calls.call_count == count+1 and done['calls']==calls.call_count and not done.get('effect')
        with hub.main.tasks.open() as db:
            assert db.execute("SELECT count(*) FROM turns WHERE room_id='rev'").fetchone()[0]==1
        print('P36.2 独立复核先预览授权、空会话/无工具、审查人计量、不重复生成交付 OK')
    g['rooms'][-1]['paused']=True
    g=hub.request(dict(op='save_board',board=g))
    with patch('orchestra.runtime.turn',side_effect=model) as calls:
        failed=wait(hub,hub.request(dict(req,revision=g['revision']))['id'],'部分完成')
        assert not any('任务完工验收器' in c.args[1] for c in calls.call_args_list)
        assert not failed['completion_report']['ok']
        print('P36.2 无独立审核人不冒充通过 OK')
    return g


def feedback(hub,g,root):
    g['rooms'][1]['level']=5
    g=hub.request(dict(op='save_board',board=g))
    path=root/'test.txt'
    req=dict(op='queue',source='main',target='one',revision=g['revision'],message='修改文件里的标记')
    path.write_text('原标记',encoding='utf8')
    for i in range(4):
        with patch('orchestra.runtime.turn',side_effect=[reply(tool='read_file',args=dict(path=str(path))),
                reply(tool='write_file',args=dict(path=str(path),content=f'标记{i}')),reply(result='已更新')]) as calls:
            t=wait(hub,hub.request(req)['id'],'已完成')
            assert calls.call_count==3 and t['completion_report']['ok']
            notes = calls.call_args_list[0].args[3]['notes']
            if i==3:
                assert '技能：' in notes and '原标记' not in notes and str(path) not in notes
    row,=records(hub.main.tasks)
    assert row['successes']==4 and row['source']==t['id']
    print('P36.4 实际四轮读写、验收、学习与技能复用，未增加调用 OK')
    def offline(chat,msg,*args):
        if '任务完工验收器' in msg:
            raise RuntimeError('HTTP 503')
        if '任务要求提取器' in msg:
            return reply(reply='{}')
        if 'read_file' not in msg:
            return reply(tool='read_file',args=dict(path=str(path)))
        if 'write_file' not in msg:
            return reply(tool='write_file',args=dict(path=str(path),content='已验证'))
        return reply(result='已更新并核对具体风险')
    with patch('orchestra.runtime.turn',side_effect=offline):
        tid=hub.request(dict(req,criterion='请说明实现方案和具体风险'))['id']
        failed=wait(hub,tid,'失败')
        assert 'awaiting_review' in failed['nodes'][0] and records(hub.main.tasks)==[row]
    with patch('orchestra.runtime.turn',return_value=reply(reply='{"pass":true}')) as model:
        hub.request(dict(op='retry',id=tid,rev=failed['rev']))
        wait(hub,tid,'已完成')
        assert model.call_count==1 and len(hub.main.tasks.file_revisions(tid))==1
        assert records(hub.main.tasks)[0]['successes']==5
    print('P36.4 终审中断不记失败、恢复只审一次且不重写 OK')
    from orchestra import workspace
    g['areas']=[dict(id='project',name='测试',color='jade',x=-400,y=0,w=700,h=300,level=3,folders=[str(workspace.ROOT)])]
    g=hub.request(dict(op='save_board',board=g))
    check=reply(tool='run_test',args=dict(folder='D1',name=workspace.TESTS[0]))
    def approved_test(count, status):
        tid = hub.request(dict(req, revision=g['revision'], message='修改文件后运行自检'))['id']
        seen = set()
        for _ in range(count):
            state = wait(hub, tid, '等待授权')
            approval = state['approval']
            assert approval['title'] == '运行 OIT 自检' and approval['id'] not in seen
            seen.add(approval['id'])
            hub.request(dict(op='approve', id=tid, approval=approval['id'], accept=True))
        return wait(hub, tid, status)
    seq=[check,reply(tool='read_file',args=dict(path=str(path))),
         reply(tool='write_file',args=dict(path=str(path),content='修订')),check,reply(result='更新并通过自检')]
    with patch('orchestra.runtime.turn',side_effect=seq), patch('orchestra.workspace._run_program',return_value='退出码 0') as runner:
        approved_test(2, '已完成')
        assert runner.call_count == 2
    print('P36.3 写入后重验不会误用修改前的自检缓存 OK')
    for i in range(2):
        seq=[reply(tool='read_file',args=dict(path=str(path))),
             reply(tool='write_file',args=dict(path=str(path),content=f'未通过{i}')),check]+[reply(result=f'本轮未通过，缺少证据{j}') for j in range(5)]
        with patch('orchestra.runtime.turn',side_effect=seq), patch('orchestra.workspace._run_program',return_value='退出码 1'):
            partial=approved_test(1, '部分完成')
            assert partial['completion_report']['evidence_failed']
    rejected=[r for r in records(hub.main.tasks) if r['failures']]
    assert len(rejected)==1 and not rejected[0]['enabled'] and rejected[0]['failures']==2
    print('P36.4 真实自检失败回执两次，自动停用未通过的方法 OK')


if __name__=='__main__':
    root=Path(tempstore.mkdtemp('misc',prefix='orchestra-loop-'))
    hub,g=setup_org(root)
    try:
        g=review(hub,g)
        feedback(hub,g,root)
    finally:
        hub.close()
        shutil.rmtree(root)
