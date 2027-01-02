"""离线跨房间验收：中途退出、监督、返工、工具审批和恢复。"""
import json
import shutil
import sys
import time
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import tempstore
from orchestra.__main__ import Desk
from orchestra.hub import Hub
from orchestra import tasks


def tool(name,**args):
    return dict(tool=name,args=args)


def check(root):
    folder=root/'Orchestra'
    hub=Hub(Desk(folder))
    def api(op,**kw):
        return hub.request(dict(op=op,**kw))
    def restart():
        nonlocal hub
        hub.close()
        hub=Hub(Desk(folder))
    def wait(ident,status):
        end=time.monotonic()+8
        while time.monotonic()<end:
            j=next(r for r in api('jobs') if r['id']==ident)
            if j['done']:
                assert j['status']==status,j
                return j
            time.sleep(.02)
        raise AssertionError('等待超时')
    def queue(message='开发计算器',target='one'):
        return api('queue',source='main',target=target,message=message,revision=g['revision'])['id']
    def reject(op,**kw):
        try:
            api(op,**kw)
        except ValueError:
            return
        raise AssertionError('应被拒绝：'+op)
    calls=[]
    plan=[]
    def mock(chat,msg,folder,ctx):
        calls.append((chat['room_name'],msg,chat['provider'],ctx.get('native_dir')))
        a=plan.pop(0)
        if isinstance(a,Exception):
            raise a
        return json.dumps(a,ensure_ascii=False),'sid','模拟'
    try:
        g=api('board')['board']
        g.update(rounds=16,edges=[['main','one'],['one','two'],['one','three']],relations=[
            dict(source='one',target='two',actions=['delegate','supervise']),
            dict(source='one',target='three',actions=['review'])])
        g['rooms'][1].update(name='主管',delegate=True,profile='mock',backup='spare')
        g['rooms'][2].update(name='开发',profile='mock')
        g['rooms'].append(dict(g['rooms'][2],id='three',name='审查'))
        g['profiles'].extend([dict(id='mock',provider='codex',name='模拟',model='',instruction=''),
                              dict(id='spare',provider='claude',name='备用',model='',instruction='')])
        g=api('save_board',board=g)
        with patch('orchestra.runtime.turn',side_effect=mock):
            plan.extend([tool('request_task',wait=True, target='开发',message='实现'),tool('ask_user',message='选什么颜色？'),dict(reply='user:请用户确认配色')])
            ident=queue()
            j=wait(ident,'待确认')
            assert not j['finished'] and j['active']=='two' and not j['approval']
            assert not api('inbox') and api('unread')==0
            restart()
            j=wait(ident,'待确认')
            assert len(calls)==3 and '【主管审议】' in calls[2][1]
            g['rooms'][2]['x']+=1
            g=api('save_board',board=g)
            plan.extend([RuntimeError('短暂故障'),dict(reply='retry'),dict(result='初版'),
                         tool('request_review',target='审查',message='检查初版'),dict(result='驳回：缺少除零检查'),
                         tool('request_task',wait=True, target='开发',message='修复除零'),dict(result='修正版'),
                         tool('request_review',target='审查',message='检查修正版'),dict(result='通过'),
                         tool('submit_final_result',message='交付计算器')])
            api('respond',id=ident,message='浅色',rev=j['rev'])
            j=wait(ident,'已完成')
            assert '浅色' in calls[3][1] and '短暂故障' in calls[4][1] and '浅色' in calls[5][1] and '驳回' in calls[8][1]
            assert not plan and j['calls']==13 and j['runs']==2 and j['result']=='交付计算器',j
            d=api('task_detail',id=ident)
            assert len(d['nodes'])==5 and all(n['parent']==ident for n in d['nodes'][1:])
            assert d['nodes'][1]['supervisor']=='one' and sum(r[2] for r in d['runs'])==13
            assert api('unread')==0 and not api('inbox')
            reject('respond',id=ident,message='重复答复')
            print('P1/P2: delegate, restart, answer, supervise, reject, repair, review OK')
            plan.extend([RuntimeError('断线'),dict(result='已恢复')])
            ident=queue('备用测试')
            j=wait(ident,'失败')
            api('retry',id=ident,backup=True,rev=j['rev'])
            wait(ident,'已完成')
            assert calls[-1][2]=='claude'
            print('P3: fallback OK')
            plan.extend([RuntimeError('session not found'),dict(result='重建成功')])
            j=wait(queue('历史重建'),'已完成')
            assert j['calls']==2 and any('重建' in s for s in j['events'])
            g['rooms'].append(dict(g['rooms'][2],name='替补',id='four'))
            g['edges'].append(['one','four'])
            g=api('save_board',board=g)
            plan.extend([tool('request_task',wait=True, target='开发',message='尝试改派'),RuntimeError('故障'),
                         dict(reply='reassign:替补'),dict(result='替补交付'),dict(result='完成改派')])
            j=wait(queue(),'已完成')
            assert calls[-2][0]=='替补' and '替补交付' in calls[-1][1]
            print('P2: invalid session recovery, supervised reassignment OK')
            plan.extend([tool('request_task',wait=True, target='审查',message='不得委派')])
            j=wait(queue(),'失败')
            assert '委托' in j['error'] or '工具' in j['error']
            api('cancel',id=j['id'])
            plan.extend([tool('notify_user',message='已开工'),tool('escalate',message='需要介入')])
            j=wait(queue(),'待确认')
            view = api('inbox_view')
            assert [m['message'] for m in view['rows']] == ['已开工'] and api('unread') == 1
            assert view['rows'][0]['sender'] == '主管'
            api('inbox', mark='all')
            assert api('unread') == 0 and api('inbox')[0]['seen']
            reject('clear_inbox')
            with hub.desk('default').tasks.open() as db:
                db.execute("INSERT INTO inbox VALUES(?,?,?,?,?,?,0)", ('later', '', 'one', '通知', '新来信', time.time()))
            assert api('clear_inbox', before=view['before']) == 1
            assert [m['message'] for m in api('inbox')] == ['新来信'] and api('unread') == 1
            assert wait(j['id'],'待确认')['status'] == '待确认'
            api('cancel',id=j['id'])
            assert wait(j['id'],'已取消')['finished']
            print('P2: denied edge, notify, escalate, cancel OK')
            g['rooms'][1].update(level=2)
            g['areas']=[dict(id='shared',x=-250,y=0,w=180,h=200,color='jade',name='开发区',folders=[str(root)])]
            g=api('save_board',board=g)
            file=root/'work.txt'
            plan.extend([tool('write_file',path='work.txt',content='已写入'),dict(confirm='继续？'),dict(result='完成')])
            ident=queue('写入')
            j=wait(ident,'等待授权')
            assert not file.exists()
            restart()
            reject('approve',id=ident,approval='stale',accept=True)
            file.write_text('外部变更',encoding='utf8')
            api('approve',id=ident,approval=j['approval']['id'],accept=True)
            j2=wait(ident,'等待授权')
            assert j2['approval']['id']!=j['approval']['id'] and file.read_text('utf8')=='外部变更'
            api('approve',id=ident,approval=j2['approval']['id'],accept=True)
            j=wait(ident,'待确认')
            assert file.read_text('utf8')=='已写入'
            stamp=file.stat().st_mtime_ns
            restart()
            api('respond',id=ident,rev=j['rev'],message='继续')
            wait(ident,'已完成')
            assert file.stat().st_mtime_ns==stamp
            print('P1: persisted approval, changed diff, no duplicate write OK')
            tree=tasks.create(dict(source='main',target='one',message='意外中断'),g,hub.main.catalog.stamp())
            tree.update(status='执行中',effect='可能已执行')
            hub.main.tasks.save(tree)
            restart()
            j=wait(tree['id'],'已中断')
            reject('retry',id=j['id'])
            api('cancel',id=j['id'])
            print('P1: interrupted action requires verification OK')
            g['rooms'][1].update(mode='chat')
            g=api('save_board',board=g)
            plan.extend([tool('read_file',path='work.txt')])
            assert '未授权' in wait(queue(),'失败')['error']
            plan.extend([dict(confirm='继续？')])
            j=wait(queue(),'待确认')
            g['rooms'][1].update(mode='controlled')
            g=api('save_board',board=g)
            reject('respond',id=j['id'],rev=j['rev'],message='不得沿用旧授权')
            api('cancel',id=j['id'])
            assert not plan
            print('P3: chat-only tools, changed authorization prevented OK')
    finally:
        hub.close()


if __name__=='__main__':
    root=Path(tempstore.mkdtemp('misc',prefix='orchestra-flow-'))
    try:
        check(root)
        print('Orchestra workflow OK')
    finally:
        shutil.rmtree(root)
