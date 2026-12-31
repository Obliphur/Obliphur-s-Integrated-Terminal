"""真实调度和回环：上行回报、局部受阻、续办隔离、终态回执与长任务书。"""
import json
import shutil
import time
import uuid
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from _orchestra_p14_check import Desk, Hub, setup_org, tool, wait_task
import tempstore
from orchestra import mobile_ipc, tasks


def reply(**data):
    return json.dumps(data, ensure_ascii=False), 's', '模拟'


def check(root):
    hub, g = setup_org(root)
    g['relations'].extend([dict(source='two', target='one', actions=['send']),
                           dict(source='one', target='main', actions=['notice'])])
    g = hub.request(dict(op='save_board', board=g))
    folder = hub.main.folder
    def send(message, **opts):
        return hub.request(dict(op='queue', source='main', target='one', revision=g['revision'], message=message, **opts))['id']

    def snap():
        return mobile_ipc.handle(hub, dict(v=1, op='snapshot', rid=uuid.uuid4().hex))

    def wait(tid, status='已完成'):
        result = wait_task(hub, tid, status)
        end = time.monotonic() + 4
        while tid in hub.jobs and time.monotonic() < end:
            time.sleep(.01)
        assert tid not in hub.jobs
        return result

    calls = Counter()
    def run(chat, msg, *args):
        room = chat['target']
        calls[room] += 1
        if room == 'one':
            if calls[room] == 1:
                return reply(tool='dispatch_plan', args=dict(steps=[
                    dict(id='first', target='开发', message='整理甲'),
                    dict(id='second', target='设计', message='整理乙')]))
            assert '上行材料' in msg and '最终交付甲' in msg and '乙成果' in msg
            return reply(result='汇总完毕')
        if room == 'two' and calls[room] == 1:
            return reply(tool='send_message', args=dict(target='主管', message='上行材料'))
        return reply(result='最终交付甲' if room=='two' else '乙成果')

    try:
        with patch('orchestra.runtime.turn', side_effect=run):
            tid = send('整理资料')
            wait(tid)
        tree = hub.main.tasks.load(tid)
        assert len(tree['nodes']) == 3 and calls == Counter(one=2, two=2, design=1)
        assert tree['pair_turns']['one->two'] == 1 and len(tree['nodes'][0]['progress_reports']) == 1
        assert not any('熔断' in s for s in tree['events'])
        print('直属员工上行不新建节点，不占往返次数，不递归唤醒主管 OK')

        calls.clear()
        def blocked(chat, msg, *args):
            room = chat['target']
            calls[room] += 1
            if room == 'one':
                if calls[room] == 1:
                    return reply(tool='dispatch_plan', args=dict(steps=[
                        dict(id='a', target='开发', message='材料甲'), dict(id='b', target='设计', message='材料乙'),
                        dict(id='c', target='审查', message='核对甲', depends_on=['a']),
                        dict(id='d', target='汇总', message='核对乙', depends_on=['b']),
                        dict(id='e', target='审查', message='复核甲', depends_on=['c'])]))
                assert '乙已复核' in msg and '受阻' in msg
                return reply(result='部分完成，甲缺少资料')
            if room == 'sum':
                assert '乙材料' in msg
                return reply(result='乙已复核')
            return reply(result='未完成：缺资料' if room=='two' else '乙材料')
        with patch('orchestra.runtime.turn', side_effect=blocked):
            partial = send('按顺序整理资料')
            state = wait(partial, '部分完成')
        assert state['partial'] and calls == Counter(one=2, two=1, design=1, sum=1), calls
        nodes = hub.main.tasks.load(partial)['nodes']
        assert [c['state'] for c in nodes[1:]] == ['受阻','已完成','受阻','已完成','受阻']
        print('分支受阻逐层阻断依赖，独立后继完成，主管回报不冒充成功 OK')

        from types import SimpleNamespace
        with patch('orchestra.runtime.turn', side_effect=ValueError('HTTP 422')), patch.object(hub,'on_notification') as alert:
            failed = send('核对第二批资料', task='第二批')
            state = wait(failed, '失败')
            assert alert.call_count==1 and '主管' in alert.call_args.args[0]
            job = SimpleNamespace(graph=g, desk=hub.main, state=dict(state, active='two'), _room_name=lambda rid:'开发')
            for status in ('失败','超时','已中断','预算挂起','部分完成'):
                job.state['status']=status
                hub._notify_job(job)
            assert alert.call_count==1
            job.state.update(status='已中断', uncertain=True)
            hub._notify_job(job)
            assert alert.call_count==2 and '任务中心' in alert.call_args.args[0] and '核实' in alert.call_args.args[1]
        assert '系统回执' in state['stop_report']
        for _ in range(2):
            snapshot = snap()
            assert [r['status'] for r in snapshot['rooms'] if r['id']=='one']==['空闲']
            assert sum(row['from']=='系统' for row in snapshot['messages']) == 1
        hub.close()
        hub = Hub(Desk(folder))
        with patch('orchestra.runtime.turn', return_value=reply(result='已核对')):
            assert send('继续刚才的任务', task='第二批') == failed
            assert wait(failed)['runs'] == 2
        assert not any(row['from']=='系统' for row in snap()['messages'])
        print('失败回执不重发、不污染员工状态，重启后按话题原地续办 OK')

        def resume(chat, msg, *args):
            assert chat['target']=='one' and '乙已复核' in msg and '补回甲' in msg
            if '甲材料补齐' not in msg:
                return reply(tool='request_task', args=dict(target='开发', message='仅补回甲'))
            return reply(result='本次已合并')
        with patch('orchestra.runtime.turn', side_effect=lambda c,m,*a: reply(result='甲材料补齐') if c['target']=='two' else resume(c,m)):
            assert send('请继续原任务 '+partial+'，补回甲') == partial
            assert wait(partial)['runs']==2
        history = hub.request(dict(op='history', source='main', target='one', revision=g['revision']))
        assert [x['result'] for x in history if x.get('task_id')==partial] == ['本次已合并']
        assert len(hub.main.tasks.load(partial)['nodes'])==7
        print('指定原任务保留子任务正文、独立成果和历史，续办不重派已完成员工 OK')

        with patch('orchestra.runtime.turn', side_effect=[reply(tool='notify_user',args=dict(message='请留意')),
                    reply(tool='notify_user',args=dict(message='请留意')),reply(result='结束')]):
            wait(send('通知检查'))
        assert sum(i['message']=='请留意' for i in hub.request(dict(op='inbox'))) == 1
        print('重复用户通知只投递一次 OK')

        # 旧版保存的并行回传熔断：主管仍在等待批次，已有一名员工交付。
        old = tasks.create(dict(source='main', target='one', message='整理旧资料'), g, hub.main.catalog.stamp())
        lead = old['nodes'][0]
        a = tasks.node('one','two','甲',parent=lead['id'],action='delegate')
        b = tasks.node('one','design','乙',parent=lead['id'],action='delegate')
        a.update(state='受阻', blocked=True, output='通信循环熔断：main → one → two → one')
        b.update(state='已完成', output='此前已交付的乙材料')
        lead.update(state='失败', provider='codex', profile='mock', waiting_batch=[a['id'], b['id']],
                    waiting=tool('dispatch_parallel', items=[dict(target='开发',message='甲'),dict(target='设计',message='乙')]))
        old['nodes'].extend([a,b])
        old.update(status='失败', error='并行任务受阻')
        hub.main.tasks.save(old)
        hub.main.states[old['id']] = tasks.public(old)
        with patch('orchestra.runtime.turn', return_value=reply(result='只读查询')):
            q = send('原任务 '+old['id']+' 不要继续，只报告状态')
            assert q != old['id']
            wait(q)
        assert hub.main.tasks.load(old['id'])['runs']==0
        with patch('orchestra.runtime.turn', return_value=reply(result='部分完成，需补材料')) as turn:
            resumed = send('原任务 '+old['id']+' 发生熔断。请自行判断能否接续，不能继续时汇报。')
            assert resumed==old['id']
            wait(resumed,'部分完成')
            assert turn.call_count==1 and turn.call_args.args[0]['target']=='one'
            assert '此前已交付的乙材料' in turn.call_args.args[1]
        print('旧版熔断记录原地接管，否定指令不重试、不重算兄弟交付 OK')

        stop = mobile_ipc.start(hub)
        def forward(message):
            return mobile_ipc.forward('check', dict(op='send', v=1, rid=uuid.uuid4().hex, target='one',
                                      canvas='default', revision=g['revision'], message=message), folder=folder)
        try:
            text = '整理以下资料\n'+'内容。'*8800+'任务书结束'
            def read(chat, msg, *args):
                assert '任务书结束' in msg
                return reply(result='报告。'*1600+'最终结论')
            with patch('orchestra.runtime.turn', side_effect=read):
                res = forward(text)
                assert res['ok'], res
                wait(res['id'])
            assert hub.main.tasks.load(res['id'])['nodes'][0]['message']==text
            assert snap()['messages'][-1]['text'].endswith('最终结论')
            history = hub.request(dict(op='history', source='main', target='one', revision=g['revision']))
            assert '任务书.md' in history[-1]['attachments'] and history[-1]['document'].endswith(text)
            assert not forward('字'*(tasks.MAX_MESSAGE+1))['ok']
        finally:
            stop()
        print('长任务书真实回环完整送达、报告超过千字保留结论、超限拒绝 OK')
    finally:
        hub.close()


if __name__=='__main__':
    root = Path(tempstore.mkdtemp('misc', prefix='orchestra-p52-'))
    try:
        check(root)
        print('Orchestra P52 OK')
    finally:
        shutil.rmtree(root, ignore_errors=True)
