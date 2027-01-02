"""临时画布：真实工具调度、浏览器发送、失败续办和写入审批，模型用确定性离线回包。"""
from http.server import ThreadingHTTPServer
import os
import secrets
import subprocess
import threading
from _orchestra_p35_check import setup_org, Path, tempstore, shutil, patch, reply, wait
from orchestra.__main__ import Handler
from orchestra import protocol


def tool(name, **args):
    return dict(tool=name, args=args)


def mixed(hub, g, root):
    g['rooms'][1]['level']=5
    g=hub.request(dict(op='save_board', board=g))
    req=dict(op='queue',source='main',target='one',revision=g['revision'],message='定位入口')
    query=tool('list_files',path=str(root))
    git=tool('run_program',program='git',arguments=['--version'],cwd=str(root))
    plan=tool('update_plan',stages=[dict(title='定位',status='进行中')])
    done=tool('update_plan',stages=[dict(title='定位',status='已完成',note='已确认目录')])
    seq=[reply(**t) for t in (plan,query,git,plan)]+[reply(tools=[plan,query,git]),reply(**done),reply(result='已定位')]
    with patch('orchestra.runtime.turn',side_effect=seq):
        tree=wait(hub,hub.request(req)['id'],'已完成')
        steps=tree['nodes'][0]['steps']
        assert tree['calls']==7 and sum('git version' in s for s in steps)==2,steps
        assert not tree.get('effect') and not tree.get('error')
    print('七轮定位、更新计划与实际 Git 组合调用完成 OK')
    # 多次错误后最后一轮改正不应被前面相同的提示误杀。
    bad=reply(tools=[query,tool('not_available')])
    with patch('orchestra.runtime.turn',side_effect=[bad,bad,reply(tools=[tool('not_available'),query]),reply(**query),reply(result='目录已核对')]):
        tree=wait(hub,hub.request(req)['id'],'已完成')
        assert sum(s.startswith('["list_files"') for s in tree['nodes'][0]['steps'])==1
    assert 'malformed_tool' in protocol.parse('{"tools":[]}', 'silent', '请定位')
    # 任意命令不得在同批里自动串行执行；提醒模型尚未尝试的后续动作。
    with patch('orchestra.runtime.turn',side_effect=[reply(tools=[git,git]),reply(result='已确认版本')]) as m:
        tree=wait(hub,hub.request(req)['id'],'已完成')
        assert sum('git version' in s for s in tree['nodes'][0]['steps'])==1 and '余下 1 项未执行' in m.call_args.args[1]
    print('越权批次零执行、纠正后续行、程序不连跑 OK')
    return g


def browser(hub,g,root):
    data=root/'project';data.mkdir()
    g['rooms'][1].update(level=2,agent=True,policy='always')
    g['areas']=[dict(id='a',name='本地开发',color='jade',x=-260,y=0,w=200,h=200,folders=[str(data)])]
    hub.request(dict(op='save_board',board=g))
    class Quiet(Handler):
        def log_message(self,*args): pass
    opened=threading.Event()
    request=hub.request
    def api(req):
        result=request(req)
        if req['op']=='task_detail' and not result['state']['done']:
            opened.set()
        return result
    # 首次取得回执，随后 10 次同请求、同回执，触发机械循环保护后再由用户续办。
    names=['首份.txt','复用.txt','变更.md','重新确认.txt','密码.txt']
    seq=iter([reply(tool='list_connections',args={})]*11+[reply(result='原任务已续办'),
              reply(tool='write_file',args=dict(path='demo.txt',content='仅写一次')),reply(result='已写入 demo.txt'),
              reply(tools=[tool('write_file',path=name,content='仅测试\n') for name in names]),reply(result='分组整理完毕')])
    def model(*args):
        assert opened.wait(20)
        return next(seq)
    env=dict(os.environ,TEMP=str(root),TMP=str(root),TMPDIR=str(root))
    modules=Path.home()/'.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules'
    env['NODE_PATH']=os.pathsep.join(filter(None,[env.get('NODE_PATH'),str(modules)]))
    with patch.object(hub,'request',side_effect=api),patch('orchestra.runtime.turn',side_effect=model),ThreadingHTTPServer(('127.0.0.1',0),Quiet) as server:
        server.desk,server.host,server.token=hub,'127.0.0.1:'+str(server.server_port),secrets.token_urlsafe()
        threading.Thread(target=server.serve_forever,daemon=True).start()
        try:
            subprocess.run(['node',str(Path(__file__).with_suffix('.js')),'http://'+server.host+'/workflow#'+server.token],env=env,check=True,timeout=80)
        finally:
            opened.set();server.shutdown()
    assert (data/'demo.txt').read_text('utf8')=='仅写一次'
    first,second,third=sorted(hub.main.tasks.recent(),key=lambda t:t['created'])
    assert first['runs']==second['runs']==2 and first['status']==second['status']=='已完成'
    assert len(hub.main.tasks.file_revisions(second['id']))==1
    print('浏览器实发、原任务重试、暂停恢复、真实审批单次落盘 OK')
    assert third['status']=='已完成' and len(hub.main.tasks.file_revisions(third['id']))==len(names)
    assert all((data/name).read_text('utf8')=='仅测试\n' for name in names)
    print('浏览器实发、同任务受限复用、撤销后重新确认和敏感文件完整查看 OK')


if __name__=='__main__':
    for test in (mixed,browser):
        root=Path(tempstore.mkdtemp('misc',prefix='orchestra-recovery-'))
        hub,g=setup_org(root)
        try:test(hub,g,root)
        finally:
            hub.close();shutil.rmtree(root,ignore_errors=True)
