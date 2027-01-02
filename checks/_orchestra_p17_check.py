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
                                    dict(result='已拟定轮廓'),
                                    tool('follow_up', target='开发', message='更换配色', wait=True),
                                    dict(result='新版'), dict(result='交付')])
        assert [c[0] for c in calls] == ['one', 'two', 'two', 'one', 'two', 'one']
        assert calls[3][1].count('已拟定轮廓') == 1 and '更换配色' in calls[4][1] and '新版' in calls[5][1]
        assert len(detail['nodes'])==3 and detail['nodes'][1]['calls']==2
        assert detail['nodes'][2]['previous_task_id'] == detail['nodes'][1]['id']
        assert {'follow_up','progress_report'} <= {ev['kind'] for ev in detail['timeline']}
        def notices():
            return [m for m in api('inbox') if m['kind']=='通知']
        assert not notices()
        # 客户端持有原会话时仅追加要求；续接明确失效后再从节点恢复原始调查。
        cli = []
        def expired(chat, msg, ctx):
            cli.append((chat['target'], chat.get('sid'), msg))
            if len(cli) == 5:
                raise RuntimeError('session not found')
            return [tool('request_task', wait=True, target='开发', message='查底色K9'),
                    tool('get_task_status'), dict(result='第一稿K10'),
                    tool('follow_up', target='开发', message='换配色K11', wait=True), None,
                    dict(result='第二稿K12'), dict(result='配色完成')][len(cli)-1]
        state, detail, calls = run(expired)
        assert len(cli) == 7 and cli[4][1] and not cli[5][1]
        assert '查底色K9' not in cli[4][2] and '换配色K11' in cli[4][2]
        assert all(s in cli[5][2] for s in ('查底色K9', 'get_task_status', '第一稿K10', '换配色K11'))
        print('受控 CLI 原会话增量续接与失效后完整重建 OK')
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



def rework_hub(root, *, partial=False):
    """真实任务树、请求序列和交付落盘，模型及网络完全离线。"""
    from types import SimpleNamespace
    from ai_assist import ai_http as http
    from orchestra import areas, board, context_assembler, dialog_history, rework, runtime, subtask_results, work_state
    hub, g = setup_org(root)
    desk = hub.main
    profile = dict(preset='custom', protocol='openai', family='other', model='test',
                   base_url='https://example.invalid/v1', api_key='test')
    sent = []
    def send(cfg, body, *a, **kw):
        sent.append(body)
        if len(sent) == 1:
            msg = dict(content='独有调查过程X42', tool_calls=[dict(type='function', id='check-A',
                       function=dict(name='get_task_status', arguments='{}'))])
        else:
            msg = dict(content=json.dumps(dict(result='颜色交付V'+str(len(sent)-1), partial=partial and len(sent)==2), ensure_ascii=False))
        return dict(choices=[dict(message=msg)])

    main = []
    def model(chat, msg, folder, ctx):
        if chat['target'] != 'one':
            return real(chat, msg, folder, ctx)
        main.append(msg)
        i = len(main)
        if i == 1:
            step = tool('request_task', wait=True, target='开发', message='研究底色X20', write_paths=['a.txt'])
        elif i == 2:
            step = tool('follow_up', target='开发', message='再看蓝色X21', write_paths=['b.txt'])
        elif i == 3:
            step = tool('wait_subtasks', targets=['开发'])
        elif i == 4:
            job = next(iter(hub.jobs.values()))
            first = job.t['nodes'][1]
            step = tool('follow_up', target='开发', task_id=first['id'], message='再看浅蓝X22', wait=True)
        elif i == 5:
            step = tool('request_task', wait=True, target='开发', message='独立项目X23')
        else:
            step = dict(result='颜色汇总完毕')
        return json.dumps(step, ensure_ascii=False), '', '离线'

    real = runtime.turn
    try:
        with (patch.object(desk.catalog, 'resolve', return_value=profile), patch('ai_assist.check_profile'),
              patch.object(http, '_open_url', side_effect=AssertionError('禁止联网')),
              patch.object(http, '_send_stream', send), patch.object(http, '_send', send),
              patch.object(runtime, 'turn', side_effect=model)):
            g['rooms'][2].update(profile='oit:local', level=0, deny_files=True)
            g = hub.request(dict(op='save_board', board=g))
            tid = hub.request(dict(op='queue', source='main', target='one', revision=g['revision'], message='核对颜色'))['id']
            wait_task(hub, tid)
        t = desk.tasks.load(tid)
        assert len(main) == 6 and len(sent) == 5, (len(main), len(sent), [m[-280:] for m in main])
        parent, a, b, c, other = t['nodes']
        assert [x['output_revision'] for x in (a,b,c,other)] == [1,2,3,1]
        if partial:
            assert a['state'] == '受阻' and a['blocked'] and not a['communication']['executed_at']
            assert b['state'] == '已完成' and not b.get('blocked') and '前版受阻' in str(sent[2])
            assert not rework.can_continue(dict(t, effect_node=a['id']), a)
            for state in ('已取消', '已中断', '已接管'):
                assert not rework.can_continue(t, dict(a, state=state))
            assert not rework.can_continue(t, dict(a, pending={'tool':'run_program'}))
            assert not rework.can_continue(t, dict(a, last_tool_error={'uncertain':True}))
            assert not rework.can_continue(t, dict(a, dependency_blocked=True))
        assert b['previous_task_id'] == a['id'] and c['previous_task_id'] == b['id'] and 'previous_task_id' not in other
        assert b['async_child'] and b['write_paths'] == ['a.txt','b.txt'] and '颜色交付V2' in main[3]
        assert not b.get('evidence') and not b.get('file_versions') and not b['steps'] and len(b['dialog']) == 1
        assert '独有调查过程X42' not in str(b) and '独有调查过程X42' not in str(other)
        one, two, three, four, fresh = [v['messages'] for v in sent]
        assert two[2]['tool_calls'][0]['id'] == two[3]['tool_call_id'] == 'check-A'
        assert three[1:len(two)] == two[1:] and four[1:len(three)] == three[1:]
        assert '再看蓝色X21' in three[-1]['content'] and '再看浅蓝X22' in four[-1]['content']
        assert str(four).count('独有调查过程X42') == str(four).count('颜色交付V1') == 1
        assert '独有调查过程X42' not in str(fresh) and 'check-A' not in str(fresh)
        assert sent[0]['prompt_cache_key'] == sent[3]['prompt_cache_key'] != sent[4]['prompt_cache_key']
        for i, old in enumerate((a,b,c),1):
            result = subtask_results.read(t, parent, dict(task_id=old['id']))
            assert result.revision == i and '颜色交付V'+str(i) in result
        prior = t['nodes'][1:]
        assert communications._follow_target(t,parent,prior,a['id']) == c
        reject(communications._follow_target, tree=t,parent=parent,prior=prior,ident=None)
        reject(communications._follow_target, tree=t,parent=parent,prior=[other],ident=a['id'])
        busy = [a,b,c,dict(other, state='执行中', finished_at=None)]
        reject(communications._follow_target, tree=t,parent=parent,prior=busy,ident=None)
        assert communications._follow_target(t,parent,busy,a['id']) == c
        print('返工三版、异步与同步续办、原生工具前缀、缓存作用域及独立派工 OK')

        # 用数据库重载后的快照恢复，模型改变时回退有序文本，不能伪造同路由原生调用。
        job = SimpleNamespace(t=t, desk=desk)
        room = areas.effective(g, board.effective_rooms(g, desk)['two'])
        chat = desk.load(a['delivery_chat'])
        def bind(**kw):
            return rework.bind(job, dict(c), room, dict(chat, **kw))
        assert bind() == [a,b] and bind(context='none') == []
        swapped = bind(id='a'*24, model='second')
        assert swapped == [a,b]
        route = ['openai', a['profile'], 'second', None, True]
        node = dict(c, steps=[], dialog=[])
        def assemble(route):
            return context_assembler.assemble(t, node, room, window=64000, chain=swapped, dialog_route=route)
        rows, _ = dialog_history.render(assemble(route)['dialog'])
        assert '独有调查过程X42' in str(rows) and not any(r.get('role')=='tool' for r in rows)
        assert '再看浅蓝X22' in rows[-1]['content']
        original = assemble(a['dialog'][0]['route'])
        ctx = dict(profile=profile, tools={'get_task_status':''}, notes='', info={}, policy='auto',
                   context_window_tokens=64000, _compact_limit=0, _dialog=original['dialog'])
        effects = [http.AIError('http', '服务商返回 422 unsupported tool_calls'),
                   dict(choices=[dict(message=dict(content='文本接续成功'))])]
        with (patch.object(http, '_send', side_effect=effects) as wire, patch('ai_assist.check_profile'),
              patch.object(http, '_open_url', side_effect=AssertionError('禁止联网'))):
            real(dict(chat, history=[]), original['message'], ROOT, ctx)
        before, after = [call.args[1] for call in wire.call_args_list]
        assert 'tool_call_id' in str(before) and 'tool_call_id' not in str(after) and 'tools' not in after
        assert all(s in str(after) for s in ('独有调查过程X42', '颜色交付V1', '再看浅蓝X22'))
        print('返工原生回执被拒后整链文本回退 OK')
        plain = context_assembler.assemble(t, node, room, window=64000, chain=swapped)
        assert 'get_task_status' in plain['message'] and '颜色交付V2' in plain['message']
        compact = context_assembler.assemble(t, node, room, window=64000, chain=swapped,
                  compact=runtime._compact_steps, observed=True, dialog_route=route)
        assert compact['compacted'] and node['history_compacted'] and not compact['dialog'].get('prefix')
        assert '再看浅蓝X22' in compact['message'] and '前次工作摘要' in compact['message']
        retry = context_assembler.assemble(t, node, room, window=64000, chain=swapped, dialog_route=route)
        assert '独有调查过程X42' not in str(retry) and '前次工作摘要' in retry['message']
        assert bind(cut=len(chat['history'])) == [] and bind(history=[]) == []
        assert not rework.bind(job, dict(c, profile='oit:another'), room, dict(chat, id='b'*24))
        old = dict(a, steps=['["run_test",{},"测试通过X80"]'], dialog=[], file_versions={'x':'old'})
        carried, _ = rework.project(node, [old], node['message'], None)
        assert '测试通过X80' in carried and not node.get('file_versions') and not node.get('evidence')
        assert not rework.bind(job, dict(c), dict(room, level=4), chat)
        assert not rework.bind(job, dict(c, target='design'), room, chat)
        assert not rework.bind(job, dict(c, parent='other'), room, chat)
        assert not rework.bind(job, dict(c, previous_revision=9), room, chat)
        work_state.forget_sources(b, revoked=True)
        assert not bind()
        print('返工快照恢复、同接收方换模、正式压缩、清空与权限隔离 OK')
    finally:
        hub.close()

if __name__ == '__main__':
    check_instruction_pages()
    temp = Path(tempstore.mkdtemp('misc',prefix='orchestra-p17-'))
    try:
        check(temp)
        rework_hub(temp / "rework")
        rework_hub(temp / "partial", partial=True)
        src = (ROOT / 'orchestra' / 'studio.js').read_text('utf-8')
        assert all(key in src for key in ('batch_targets:ids','required_rooms:',"api('interject'",'...budget','receiptBadge'))
        print('Orchestra P17 OK')
    finally:
        shutil.rmtree(temp, ignore_errors=True)
