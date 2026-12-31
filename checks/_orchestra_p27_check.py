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
    for row in batch:
        row['output'] = row['output'][:9000] + '\n约束：交付前必须复核编号 839。\n' + row['output'][9000:]
    steps = json.dumps(['batch_readonly',{},json.dumps(batch,ensure_ascii=False)],ensure_ascii=False)
    prompt = _agy_prompt('agy.exe', '任务正文'+steps+'最新指示',steps,'')
    assert prompt.startswith('任务正文') and prompt.endswith('最新指示')
    assert prompt.count('内容起点')==prompt.count('结尾')==prompt.count('编号 839')==3
    assert len(subprocess.list2cmdline(['agy.exe','-p',prompt]).encode('utf-16-le'))<=62000
    assert '命令行过长' in classify_error(ValueError('命令行过长'),'agy')[1]
    result=dict(conversation_id='session',status='SUCCESS',response='Hi')
    event=dict(event='result',result=result)
    profile = dict(command='agy', provider='antigravity', model='mock', effort='high')
    help_result = subprocess.CompletedProcess([], 0, '', '--model --effort --input-format stream-json')
    with patch.object(ai_cli, '_HELP', {}), patch.object(ai_cli, 'command_path', return_value='agy.exe'), \
            patch.object(ai_cli, '_run_cli') as run, patch('ai_assist.request_policy.record'):
        run.side_effect = [subprocess.TimeoutExpired('agy', 6), subprocess.CompletedProcess([], 1, '', ''),
                           help_result, subprocess.CompletedProcess([], 0, json.dumps(event), '')]
        assert ai_cli.capabilities(profile)['probe_failed']
        assert ai_cli.capabilities(profile)['stream_input']
        text = '首\n' + '正文"\📝' * 8000 + '\n尾'
        assert ai_cli.chat_messages(profile, '协议', [dict(role='user', content=text)]) == 'Hi'
        args = run.call_args.args[0]
        assert '--model' in args and '--effort' in args and '--input-format' in args and text not in args
        data = run.call_args.kwargs['input']
        assert len(data.splitlines()) == 1 and json.loads(data)['message']['content'].endswith(text)
        assert run.call_count == 4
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


def check_cli_usage(root):
    """回放三条真实计数，不调用 CLI，不读取实际会话。"""
    import ai_assist as ai
    from ai_assist import usage_log
    from orchestra import engine, idle_context, metering, telemetry
    path = str(root / 'usage.jsonl')
    samples = [(17439, 3455, 0, 2879), (23923, 3641, 17440, 3024), (27908, 4513, 41365, 3630)]
    ctx = dict(profile=dict(kind='cli', protocol='cli', provider='antigravity', model='mock', effort='high', _metrics={}),
               authorized_cli='agy.exe', store={}, timeout=3.0)
    chat = dict(provider='agy', agent=False, memory='', history=[])
    tree = {}
    with patch.object(ai, 'check_profile'), patch.object(ai_cli, 'command_path', return_value='agy.exe'), \
            patch.object(ai_cli, 'capabilities', return_value={}), patch.object(ai_cli, '_run_cli') as cli, \
            patch.object(usage_log, '_override_path', path), patch('ai_assist.request_policy.record'):
        for (i, o, c, t), expected in zip(samples, [(17439, 3455, 0, 2879), (6484, 186, 17440, 145), (3985, 872, 23925, 606)]):
            raw = dict(input_tokens=i, output_tokens=o, total_tokens=i+o, cache_read_tokens=c, thinking_tokens=t)
            event = dict(conversation_id='会话编号', status='SUCCESS', response='私有答复', usage=raw)
            cli.return_value = subprocess.CompletedProcess([], 0, json.dumps(event), '')
            start = telemetry.start(ctx)
            answer, _, _ = engine.turn(chat, '私有提问', root, ctx)
            assert 0 < cli.call_args.kwargs['timeout'] <= 3.0
            chat['store'] = ctx['store']
            idle_context.observe(chat, ctx, answer)
            if not tree:
                cold = expected[0] - metering.estimate(ctx['meter_prompt'])
            assert chat['store']['room']['cold_tokens'] == cold
            assert chat['last_context_tokens'] == sum(expected[:3])
            assert ctx['store']['room']['resumes'] == len(tree.get('diagnostics', {}).get('turns', []))
            telemetry.finish(tree, ctx, start, '私有提问', answer)
            timing = tree['diagnostics']['turns'][-1]['cli']
            assert timing['requested'] == 'high' and timing['actual'] == '默认'
            assert all(timing[k] >= 0 for k in ('prepare_ms','probe_ms','wait_ms','parse_ms'))
            assert '私有' not in str(tree['diagnostics'])
            assert len(ctx['usage_events']) == 1 and ctx['usage_events'][0] == ctx['usage']
            stats = usage_log.parse_usage(ctx['usage'])
            assert tuple(stats[k] for k in ('input_tokens','output_tokens','cache_read_tokens','reasoning_tokens')) == expected
            cost = (expected[0] + expected[1]*3) / 1e6
            assert metering.measure(ctx, '', answer, {}) == (*expected[:2], 0, cost, False)
            ctx['store'] = json.loads(json.dumps(ctx['store']))
        assert ctx['profile']['_metrics']['tokens'] == 32421
        rows = usage_log.read_entries(path=path)
        assert [r['input_tokens'] + r['output_tokens'] for r in rows] == [20894, 6670, 4857]
        assert [r['agy_cumulative']['input_tokens'] for r in rows] == [s[0] for s in samples]
        assert '会话编号' not in str(rows) and '私有' not in str(rows)
        total = usage_log.summary(path=path)['total']
        assert total['cache_read_tokens'] == tree['diagnostics']['cache_read_tokens'] == 41365
        assert total['reasoning_tokens'] == tree['diagnostics']['reasoning_tokens'] == 3630
        assert total['cached_tokens'] == 0
        assert '独立缓存读取 41,365' in usage_log.format_report(path=path)
        # 非 Orchestra 调用：同会话失败也要记增量；切换系统提示后不可扣旧基线。
        profile = dict(ctx['profile'], command='agy.exe', _usage_sink=[])
        store = {}
        for i, status, system in [(100,'SUCCESS','甲'), (130,'ERROR','甲'), (150,'SUCCESS','甲'), (180,'SUCCESS','乙')]:
            event.update(status=status, usage=dict(input_tokens=i, output_tokens=10, cache_read_tokens=2*i))
            cli.return_value = subprocess.CompletedProcess([], 0, json.dumps(event), '')
            try:
                ai_cli.chat_messages(profile, system, [dict(role='user', content='测试')], session_store=store)
                assert status == 'SUCCESS'
            except AIError:
                assert status == 'ERROR'
        assert [e['input_tokens'] for e in profile['_usage_sink']] == [100,30,20,180]
        assert [e['input_tokens'] for e in usage_log.read_entries(path=path)[-4:]] == [100,30,20,180]
    # 可选计数缺报、回退不能让主计数重复收费；主计数回退则整体重新起算。
    prev = dict(id='a', agy_totals=[100,50,0], agy_extra=dict(cache_read_tokens=200, thinking_tokens=8))
    for i, o, extra, expected in [(110, 52, {}, (10,2,0,0)),
                                  (120, 54, dict(cache_read_tokens=240, thinking_tokens=10), (10,2,40,2)),
                                  (130, 56, dict(cache_read_tokens=2, thinking_tokens=1), (10,2,2,1)),
                                  (15, 8, dict(cache_read_tokens=8, thinking_tokens=4), (15,8,8,4))]:
        current = dict(id='a')
        data = usage_log.agy_usage(prev, current, dict(input_tokens=i, output_tokens=o, **extra))
        stats = usage_log.parse_usage(data)
        assert tuple(stats[k] for k in ('input_tokens','output_tokens','cache_read_tokens','reasoning_tokens')) == expected
        prev = current
    print('Antigravity 三次共 32,421，独立缓存读取 41,365，思考 3,630；CLI 与任务回执一致 OK')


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
            assert api('metrics')['overview']['parallel_batches']==0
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
            assert api('metrics')['overview']['parallel_batches']==1
            assert calls.count('员工乙')==(2 if both else 1) and calls.count('员工甲')==2
    finally:
        hub.close()


if __name__=='__main__':
    root=Path(tempstore.mkdtemp('misc',prefix='orchestra-p27-'))
    try:
        client()
        check_cli_usage(root)
        run(root/'auto',auto=True)
        run(root/'both',both=True)
        run(root/'parallel')
        run(root/'dag',True)
        print('Orchestra P27 OK')
    finally:
        shutil.rmtree(root)
