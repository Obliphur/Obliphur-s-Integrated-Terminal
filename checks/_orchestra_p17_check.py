"""P17 离线验收：协同批次、消息回执、实时干预、逐级汇报和通信熔断。"""
import json
from pathlib import Path
import shutil
import threading
from unittest.mock import patch

from _orchestra_p14_check import setup_org, tool, wait_task, ROOT
import tempstore
from orchestra import communications, native


def reject(fn, **kwargs):
    try:
        fn(**kwargs)
    except ValueError:
        return
    raise AssertionError('错误请求未被拦截')


def check_instruction_pages():
    from types import SimpleNamespace
    tree = dict(nodes=[dict(id='a', parent='boss', target='dev', steps=[])])
    node = tree['nodes'][0]
    node['message'] = '整理资料'
    text = '普通记录。\n' * 800 + '唯一区别：中段原文\n' + '普通记录。\n' * 800
    item = communications.enqueue(tree, 'a', text)
    chunks = []
    def page(node, route, prompt, ctx, retries, **kwargs):
        assert not ctx['tools'] and ctx['_require_full'] and not route['history']
        part = prompt.split(']：\n', 1)[1]
        if len(chunks) == 1 and not getattr(job, 'restarted', False):
            job.restarted = True
            raise RuntimeError('分页中断')
        chunks.append(part)
        return json.dumps(dict(reply='中段原文' if '唯一区别' in part else '无')), '', ''
    job = SimpleNamespace(tree_lock=threading.RLock(), t=tree, save=lambda **k: None, event=lambda *a: None,
                          _room_name=str, call=page, cancel=threading.Event(), log=lambda *a: None)
    args = job, node, dict(provider='api'), dict(context_window_tokens=8000)
    try:
        communications.prepare_instructions(*args)
    except RuntimeError as exc:
        assert str(exc) == '分页中断'
    assert item['communication']['status'] == 'delivered' and item['page_cursor'] == len(chunks[0])
    tail = communications.prepare_instructions(*args)
    assert ''.join(chunks) == text.strip() and '中段原文' in tail
    assert item['communication']['status'] == 'delivered'
    communications.confirm_instructions(node)
    communications.complete(node, verified=False)
    assert item['communication']['status'] == 'read'
    communications.complete(node)
    assert item['communication']['status'] == 'executed'
    node['superseded_draft'] = '旧草稿'
    draft = dict(answer='旧草稿', result='')
    assert communications.superseded(job, node, draft) and not communications.superseded(job, node, draft)
    print('P17: 插话逐页续读、回执与旧草稿复核 OK')


def check(root):
    hub, graph = setup_org(root)
    def api(op, **kwargs):
        return hub.request(dict(op=op, **kwargs))

    def queue(**kwargs):
        return api('queue', source='main', target='one', revision=graph['revision'], message='核对方案', **kwargs)['id']

    def run(script, status='已完成', **kwargs):
        calls = []
        def turn(chat, msg, folder, ctx):
            calls.append((chat['target'], msg, ctx['tools']))
            list(native.schemas(ctx['tools']))
            result = script[len(calls)-1] if isinstance(script, list) else script(chat, msg, ctx)
            return json.dumps(result, ensure_ascii=False), 's', 'mock'
        with patch('orchestra.runtime.turn', side_effect=turn):
            tid = queue(**kwargs)
            state = wait_task(hub, tid, status)
        return state, api('task_detail', id=tid), calls

    try:
        graph['edges'] += [['main','two'], ['two','design']]
        graph['rooms'][2]['delegate'] = True
        graph['relations'] += [dict(source='two',target='design',actions=['send','delegate']),
                               dict(source='design',target='one',actions=['send'])]
        graph = api('save_board', board=graph)
        ids = ['one','two']
        reject(queue, batch_targets=['one','one'])
        reject(queue, batch_targets=['one','rev'])
        reject(queue, batch_targets=ids, required_rooms=['design'])
        state, detail, calls = run(lambda c,m,x: dict(result=c['target']+'回执'), batch_targets=ids, required_rooms=ids,
                                   budget_tokens=50000)
        assert len(calls) == 2 and state['required_rooms'] == ids and len(detail['nodes']) == 3
        assert detail['completion_report']['ok'] and all(i+'回执' in state['result'] for i in ids)
        for node in detail['nodes'][1:]:
            c = node['communication']
            assert c['status']=='executed' and c['delivered_at'] <= c['read_at'] <= c['executed_at']
            assert [e['kind'] for e in detail['timeline'] if e['ref']==node['id'] and e['kind'] in communications.LABEL] == list(communications.LABEL)
            row = api('room_dialog', room=node['target'], peers=['main'])['rows'][-1]
            assert row['communication']['status']=='executed', row
        state, detail, calls = run([], '部分完成', batch_targets=ids, required_rooms=True, kind='notice')
        assert not calls and not detail['completion_report']['ok']
        state, detail, calls = run([], '已接收', batch_targets=ids, required_rooms=False, kind='notice')
        assert all(n['communication']['status']=='delivered' for n in detail['nodes'][1:])
        notice_id = state['id']
        run([dict(result='已阅读通知')])
        notices = api('task_detail', id=notice_id)['nodes']
        assert notices[1]['communication']['status']=='executed' and notices[2]['communication']['status']=='delivered'
        def nested(chat, msg, ctx):
            if chat['target']=='one' and '子任务材料' not in msg:
                return tool('request_task', wait=True, target='设计', message='核对文字')
            if chat['target']=='design':
                return dict(result='子任务材料') if '字体已定' in msg else tool('ask_user',message='字体？')
            return dict(result='已处理')
        state, detail, calls = run(nested,'待确认',batch_targets=ids, required_rooms=ids)
        assert state['active']=='design'
        with patch('orchestra.runtime.turn',side_effect=lambda c,m,f,x:(json.dumps(nested(c,m,x)), 's','mock')):
            api('respond', id=state['id'], rev=state['rev'], message='字体已定')
            assert wait_task(hub,state['id'])['calls']==5
        print('P17: atomic batches, nested resume, P13 gate & receipts OK')

        entered, release = threading.Event(), threading.Event()
        messages = []
        def slow(chat, msg, folder, ctx):
            messages.append(msg)
            if len(messages)==1:
                entered.set()
                assert release.wait(5)
            return json.dumps(dict(result='初稿' if len(messages)==1 else '修订稿')), 's','mock'
        with patch('orchestra.runtime.turn', side_effect=slow):
            tid = queue()
            assert entered.wait(5)
            try:
                reject(api, op='interject', id=tid, target='two', message='错误对象')
                assert api('interject',id=tid,target='one',message='改用蓝色')['status']=='delivered'
                assert api('task_detail', id=tid)['nodes'][0]['communication']['status']=='read'
            finally:
                release.set()
            assert wait_task(hub,tid)['result']=='修订稿'
        assert len(messages)==2 and '改用蓝色' in messages[1]
        reject(api, op='interject', id=tid, target='one', message='迟到')
        assert api('task_detail',id=tid)['nodes'][0]['instructions'][0]['communication']['status']=='executed'
        print('P17: interjection at completion boundary OK')

        # 下属仍被阻塞时主管应完成独立审议；只转交必要信息，过期请求不可先写后改。
        entered.clear()
        release.clear()
        reviewed = threading.Event()
        child_messages = []
        def supervise(chat, msg, folder, ctx):
            if '【等待期间的变更审议】' in msg:
                assert '主管私有内容' in msg and set(ctx['tools']) == {'follow_up'}
                reviewed.set()
                res = tool('follow_up', target='开发', message='仅采用新版规则')
            elif chat['target'] == 'two':
                child_messages.append(msg)
                if len(child_messages) == 1:
                    entered.set()
                    assert release.wait(5)
                    res = dict(result='旧版草稿')
                else:
                    res = dict(result='新版交付')
            elif not child_messages:
                res = tool('request_task', wait=True, target='开发', message='处理原版规则')
            else:
                res = dict(result='核对完成')
            return json.dumps(res), 's', 'mock'
        with patch('orchestra.runtime.turn', side_effect=supervise):
            tid = queue()
            assert entered.wait(5)
            try:
                api('interject',id=tid,target='one',message='要求采用新版规则；主管私有内容')
                assert reviewed.wait(5)
            finally:
                release.set()
            assert wait_task(hub,tid)['result'] == '核对完成'
        assert len(child_messages) == 2 and '仅采用新版规则' in child_messages[-1]
        assert all('主管私有内容' not in msg for msg in child_messages)
        assert any(e['kind']=='interject_reviewed' for e in api('task_detail',id=tid)['timeline'])

        state, detail, calls = run([tool('request_task', wait=True, target='开发', message='初版'),
                                    tool('report_progress', message='已拟定轮廓'),
                                    tool('follow_up', target='开发', message='更换配色'),
                                    dict(result='新版'), dict(result='交付')])
        assert '已拟定轮廓' in calls[2][1] and '更换配色' in calls[3][1] and '新版' in calls[4][1]
        assert len(detail['nodes'])==2 and detail['nodes'][1]['calls']==2
        assert {'follow_up','progress_report'} <= {ev['kind'] for ev in detail['timeline']}
        def notices():
            return [m for m in api('inbox') if m['kind']=='通知']
        assert not notices()
        state, detail, calls = run([tool('broadcast_down',message='规范更新'),dict(result='收到'),dict(result='结束')])
        assert {n['target'] for n in detail['nodes'][1:]} == {'two','design','sum'}
        assert len(calls) == 3 and not notices()
        entered.clear()
        release.clear()
        messages.clear()
        def waiting(chat, msg, folder, ctx):
            messages.append(msg)
            if len(messages)==1:
                res = tool('request_task', wait=True, target='开发', message='请汇报')
            elif len(messages)==2:
                entered.set()
                assert release.wait(5)
                res = dict(confirm='缺少字号')
            else:
                res = dict(result='上级已处理')
            return json.dumps(res), 's', 'mock'
        with patch('orchestra.runtime.turn', side_effect=waiting):
            tid = queue()
            assert entered.wait(5)
            try:
                api('interject', id=tid, target='one', message='字号改为十二')
            finally:
                release.set()
            assert wait_task(hub, tid)['result']=='上级已处理'
        assert '字号改为十二' in messages[-1] and '缺少字号' in messages[-1] and not notices()
        state, detail, calls = run([tool('request_task',wait=True, target='开发',message='检查'),
                                    tool('escalate',message='用户裁决')], '待确认')
        assert any('用户裁决' in m['message'] for m in notices())
        api('cancel',id=state['id'])
        prior_notices={m['id'] for m in notices()}
        print('P17: waiting interjection, progress, live correction, escalation & authorized broadcast OK')

        state, detail, calls = run([tool('request_task',wait=True, target='开发',message='分支'),
                                    tool('request_task',wait=True, target='设计',message='细化'),
                                    tool('send_message',target='主管',message='换文案回到起点'),
                                    dict(result='中层消化'),dict(result='完成')])
        assert len(detail['nodes'])==3 and detail['nodes'][-1]['call_chain']==['main','one','two','design']
        assert '熔断' in calls[3][1] and {m['id'] for m in notices()} == prior_notices
        script = []
        for i in range(communications.MAX_PAIR_TURNS):
            script.extend([tool('request_task',wait=True, target='开发',message=f'补充{i}'),dict(result=f'材料{i}')])
        script.append(tool('request_task',wait=True, target='开发',message='继续改写'))
        state, detail, calls = run(script,'待确认')
        assert '熔断' in state['question'] and any('熔断' in m['message'] for m in notices())
        api('cancel',id=state['id'])
        print('P17: call-chain and pair-turn circuit breakers OK')
    finally:
        hub.close()


if __name__ == '__main__':
    check_instruction_pages()
    temp = Path(tempstore.mkdtemp('misc',prefix='orchestra-p17-'))
    try:
        check(temp)
        src = (ROOT / 'orchestra' / 'studio.js').read_text('utf-8')
        assert all(key in src for key in ('batch_targets:ids','required_rooms:',"api('interject'",'...budget','receiptBadge'))
        print('Orchestra P17 OK')
    finally:
        shutil.rmtree(temp, ignore_errors=True)
