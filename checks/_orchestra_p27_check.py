"""离线复现两个员工回复 Hi 时的并行受阻及续办。"""
import json
from pathlib import Path
import shutil
import subprocess
import sys
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ai_assist import ai_cli, AIError
import tempstore
from orchestra import board
from orchestra.__main__ import Desk
from orchestra.hub import Hub


def client():
    from orchestra.engine import _agy_prompt
    from orchestra.recovery import classify_error
    batch = [dict(tool='read_file', args={'path':f'{i}.py'},output='内容起点'+'📝"\\'*6000+'结尾') for i in range(3)]
    steps = json.dumps(['batch_readonly',{},json.dumps(batch,ensure_ascii=False)],ensure_ascii=False)
    prompt = _agy_prompt('agy.exe', '任务正文'+steps+'最新指示',steps,'')
    assert prompt.startswith('任务正文') and prompt.endswith('最新指示')
    assert prompt.count('内容起点')==prompt.count('结尾')==3
    assert len(subprocess.list2cmdline(['agy.exe','-p',prompt]).encode('utf-16-le'))<=62000
    assert '命令行过长' in classify_error(ValueError('命令行过长'),'agy')[1]
    result=dict(conversation_id='session',status='SUCCESS',response='Hi')
    event=dict(event='result',result=result)
    samples=[json.dumps(result),json.dumps([event]),'"Hi"',json.dumps([result]),
             '{"event":"init"}\n'+json.dumps(event),'\ufeff'+json.dumps(result)]
    for raw in samples:
        assert ai_cli._agy_output(raw,'')['response']=='Hi'
    for raw in ('','null','[]','{"event":"step_update","step_update":{"text_delta":"Hi"}}'):
        try:
            ai_cli._agy_output(raw,'')
        except AIError:
            continue
        raise AssertionError(raw)
    store={}
    def cli(args,**kw):
        if store:
            assert '--conversation' in args and 'session' in args
        return subprocess.CompletedProcess(args,0,json.dumps([event]),'')
    with patch.object(ai_cli,'command_path',return_value='agy.exe'),patch.object(ai_cli,'capabilities',return_value={}), \
            patch.object(ai_cli,'_run_cli',cli),patch('ai_assist.request_policy.record'):
        for _ in range(2):
            assert ai_cli.chat_messages(dict(command='agy',provider='antigravity'),'只回复 Hi',
                [dict(role='user',content='测试')],session_store=store)=='Hi'
            assert store['default']['id']=='session'


def run(folder,dag=False,both=False,auto=False):
    hub=Hub(Desk(folder))
    def api(op,**kw):
        return hub.request(dict(op=op,**kw))
    g=board.initial()
    g['profiles'].append(dict(id='cli',provider='codex',model='',name='模拟',instruction=''))
    g['rooms'][1].update(name='主管',profile='cli',delegate=True)
    g['rooms'][2].update(name='员工甲',profile='cli')
    g['rooms'].append(dict(g['rooms'][2],name='员工乙',id='three'))
    g['edges']=[['main','one'],['one','two'],['one','three']]
    if auto:
        api('auto_approve',enabled=True)
        for room in g['rooms'][2:]:
            room['mode']='native'
    g=api('save_board',board=g)
    calls=[]
    def mock(chat,msg,folder,ctx):
        name=chat['room_name']
        calls.append(name)
        if name=='主管':
            if calls.count(name)==1:
                steps=[dict(id='a',target='员工甲',message='回复 Hi'),dict(id='b',target='员工乙',message='回复 Hi')]
                if dag:
                    steps[1]['depends_on']=['a']
                data=dict(tool='dispatch_plan',args=dict(steps=steps)) if dag else dict(tool='dispatch_parallel',args=dict(items=steps))
            else:
                assert 'Hi' in msg
                data=dict(result='汇总完毕')
        elif auto:
            import time
            time.sleep(0.1)
            data=dict(result='Hi')
        elif (name=='员工甲' or both) and calls.count(name)==1:
            raise AIError('format','Antigravity 标准输出为空')
        else:
            if name=='员工乙' and dag:
                assert '前置依赖步骤成果' in msg
            data=dict(result='Hi')
        return json.dumps(data),'session','模拟'
    try:
        with patch('orchestra.runtime.turn',side_effect=mock), patch('orchestra.engine.command_path',return_value='codex.exe'):
            with patch.object(hub.pool,'submit',side_effect=lambda f,*a:f(*a)):
                tid=api('queue',source='main',target='one',message='通信测试',revision=g['revision'])['id']
            state=hub.main.states[tid]
            if auto:
                assert state['status']=='已完成' and calls.count('员工甲')==calls.count('员工乙')==1,state
                return
            assert state['status']=='失败' and '员工甲' in state['error'] and '标准输出为空' in state['error'],state
            if both:
                assert '员工乙' in state['error'] and state['calls']==3
            assert calls.count('员工乙')==(0 if dag else 1)
            hub.close()
            hub=Hub(Desk(folder))
            c=dict(id='a'*24,history=[dict(user='旧消息',pending=True)],sid='旧会话',summary='旧摘要',store={'room':{'id':'旧'}})
            hub.main.save(c)
            old=dict(id='b'*24,history=[dict(user='已重置过')],cut=1,summary='')
            hub.main.save(old)
            info=api('clear_canvas_context')
            assert info['sessions']>=2 and info['count']>=2
            assert api('history_epoch')==0
            try:
                api('clear_canvas_history',stamp=info['stamp'])
            except ValueError:
                pass
            else:
                raise AssertionError('不能跨操作确认')
            api('clear_canvas_context',stamp=info['stamp'])
            for item in (c,old):
                assert not (hub.main.folder/(item['id']+'.json')).exists()
            assert api('history_epoch')==api('jobs',view='updates')['history_epoch']==1
            assert api('list')['rows']==[]
            assert api('clear_canvas_context')['sessions']==0
            with patch.object(hub.pool,'submit',side_effect=lambda f,*a:f(*a)):
                api('retry',id=tid,rev=state['rev'])
            assert hub.main.states[tid]['status']=='已完成',hub.main.states[tid]
            assert calls.count('员工乙')==(2 if both else 1) and calls.count('员工甲')==2
    finally:
        hub.close()


if __name__=='__main__':
    root=Path(tempstore.mkdtemp('misc',prefix='orchestra-p27-'))
    try:
        client()
        run(root/'auto',auto=True)
        run(root/'both',both=True)
        run(root/'parallel')
        run(root/'dag',True)
        print('Orchestra P27 OK')
    finally:
        shutil.rmtree(root)
