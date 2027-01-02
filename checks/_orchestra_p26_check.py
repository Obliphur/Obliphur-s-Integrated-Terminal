"""离线验证主管审议，不需要真实模型或客户端。"""
from pathlib import Path
import json
import shutil
import sys
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import tempstore
from orchestra import board
from orchestra.__main__ import Desk
from orchestra.hub import Hub


def tool(name,**args):
    return dict(tool=name,args=args)


def check(root):
    hub=Hub(Desk(root/'desk'))
    def api(op,**kw):
        return hub.request(dict(op=op,**kw))
    graph=board.initial()
    graph['profiles'].append(dict(id='mock',provider='codex',model='',name='模拟',instruction=''))
    leader,worker=graph['rooms'][1:]
    leader.update(name='组长',profile='mock',delegate=True)
    worker.update(name='开发',profile='mock')
    graph['rooms'].extend([dict(leader,id='boss',name='总监'),dict(worker,id='art',name='设计')])
    graph['edges']=[['main','boss'],['main','one'],['boss','one'],['one','two'],['one','art']]
    graph['relations']=[dict(source=a,target=b,actions=['delegate','supervise']) for a,b in graph['edges'][2:]]
    graph=api('save_board',board=graph)
    def run(responder,target='one',expected='已完成'):
        calls=[]
        def turn(chat,msg,folder,ctx):
            review='【主管审议】' in msg
            if review:
                assert not ctx['tools'] and not ctx['bridge'] and not chat.get('sid') and not chat['agent']
            calls.append((chat['room_name'],review,msg))
            return json.dumps(responder(chat['room_name'],msg,review),ensure_ascii=False),'mock','模拟'
        with patch.object(hub.pool,'submit',side_effect=lambda f,*a:f(*a)),patch('orchestra.runtime.turn',turn):
            ident=api('queue',source='main',target=target,message='整理材料',revision=graph['revision'],reset=True)['id']
        state=hub.main.states[ident]
        assert state['status']==expected,(state['status'],state['error'],calls[-1:])
        assert state['calls']==len(calls)
        assert not any(mail['task']==ident and mail['kind']=='通知' for mail in api('inbox'))
        return state,calls,api('task_detail',id=ident)

    def delegate(name='开发'):
        return tool('request_task',wait=True, target=name,message='处理材料')

    def chain(name,msg,review):
        if review:
            return dict(reply='escalate:跨组规范需统一' if name=='组长' else 'approve:按现有规范实施')
        if name=='总监':
            return dict(result='总监汇总') if '组长汇总' in msg else delegate('组长')
        if name=='组长':
            return dict(result='组长汇总') if '开发完毕' in msg else delegate()
        return dict(result='开发完毕') if '按现有规范实施' in msg else tool('escalate',message='能否沿用旧规范？')

    try:
        state,calls,detail=run(chain,'boss')
        assert [name for name,review,_ in calls if review]==['组长','总监']
        assert sum(e['kind']=='manager_decision' for e in detail['timeline'])==2
        assert not state['question'] and not state['approval']

        def parallel(name,msg,review):
            if review:
                return dict(reply='answer_all:统一使用中文')
            if name=='组长':
                if '开发完毕' in msg and '设计完毕' in msg:
                    return dict(result='并行汇总')
                return tool('dispatch_parallel',wait=True, items=[dict(target=k,message=k+'材料',action='delegate') for k in ('开发','设计')])
            return dict(result=name+'完毕') if '统一使用中文' in msg else tool('ask_user',message='本项目使用哪种语言？')
        state,calls,detail=run(parallel)
        assert sum(review for _,review,_ in calls)==1
        assert any('复用' in e['summary'] for e in detail['timeline'])

        def request(name,msg,review):
            if review:
                return dict(reply='revise:使用原目录')
            if name=='组长':
                return dict(result='已汇总') if '材料齐全' in msg else delegate()
            return dict(result='材料齐全') if '使用原目录' in msg else tool('request_approval',message='是否迁移目录？')
        run(request)
        def takeover(name,msg,review):
            if review:
                return dict(reply='takeover:由我汇总')
            if name=='组长':
                return dict(result='主管接管完成') if '请主管接管' in msg else delegate()
            return dict(confirm='需要主管处理')
        state,calls,detail=run(takeover)
        assert detail['nodes'][1]['state']=='已接管'

        def invalid(name,msg,review):
            if review:
                return tool('write_file',path='不应写入',content='测试')
            return delegate() if name=='组长' else tool('request_approval',message='确认方案？')
        state,calls,_=run(invalid,expected='待确认')
        assert '未收到明确' in state['question'] and not state['approval']
        api('cancel',id=state['id'])

        from orchestra import decisions
        parent=dict(id='a',target='one',profile='mock',message='检查')
        node=dict(id='b',parent='a',message='检查',target='two')
        from types import SimpleNamespace
        job=SimpleNamespace(rooms={'one':{}},route=lambda n:dict(provider='api'),cancel=None,log=None,
                            t=dict(criterion=''),_room_name=lambda r:r,
                            call=lambda *a,**kw:('{"reply":"approve:允许扩大目录"}','',''))
        action,_=decisions._consult(job,parent,node,dict(kind='request_access',question='扩大权限',trail=[]))
        assert action=='escalate'
        graph['relations'][1]['actions']=['delegate']
        graph=api('save_board',board=graph)
        state,calls,_=run(request,expected='待确认')
        assert all(not review for _,review,_ in calls) and state['question']=='是否迁移目录？'
    finally:
        hub.close()


if __name__=='__main__':
    root=Path(tempstore.mkdtemp('misc',prefix='orchestra-p26-'))
    try:
        check(root)
        print('Orchestra P26 OK')
    finally:
        shutil.rmtree(root)
