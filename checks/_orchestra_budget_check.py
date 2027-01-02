"""P56：预算预留、真实请求体重试、取消释放、重启续办与用量归因；全程离线。"""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import shutil
import sys
import threading
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import tempstore
from orchestra import board, engine, metering, tasks
from orchestra.runtime import Job, ModelFailed, Waiting, SwitchProfile
from _orchestra_p19_check import Hub, Desk, queue, setup, wait


def response(reason='stop'):
    return dict(choices=[dict(message=dict(content='收到'), finish_reason=reason)],
                usage=dict(prompt_tokens=80, completion_tokens=20, prompt_tokens_details=dict(cached_tokens=30)))


def job_for(desk, **budget):
    g = board.load(desk.folder)
    job = Job(desk, dict(source='main', target='one', message='预算', **budget), g)
    job.t.update(run=job.id, status='执行中')
    n = tasks.current(job.t)
    n.update(state='执行中', profile='full')
    job.db.save(job.t, start=True)
    return job, n


def send(job, node):
    ctx = dict(profile=dict(preset='custom', protocol='openai', model='offline',
                            api_key='', base_url='http://localhost:11434/v1'))
    chat = dict(provider='api', history=[], agent=False, memory='')
    return job.call(node, chat, '测试用量', ctx, 0, chat=chat)


def expect(error, fn, *args):
    try:
        fn(*args)
    except error:
        return
    raise AssertionError(error)


def exercise(desk):
    # 旧任务超过金额上限也不能阻断调用，保留真实用量与 Token 限额。
    job, n = job_for(desk, budget_tokens=0, budget_cost=.00001)
    assert 'budget_cost' not in job.t
    job.t.update(budget_cost=.00001, cost_est=10.)
    with patch('ai_assist.ai_http._send', return_value=response()) as http:
        send(job, n)
        assert http.call_count == 1 and not job.t['budget_warning']
        assert job.t['total_tokens'] == 100 and job.t['cached_tokens'] == 30
        assert not {'cost_est', 'budget_cost', 'price_source'} & metering.public(job.t).keys()
    old = job.db.load(job.id)
    assert 'cost_est' not in old and 'budget_cost' not in old and old['total_tokens'] == 100
    # 可选的整理轮无预算时不发送、不记调用、不提前确认指示，回到本地压缩。
    job, n = job_for(desk, budget_tokens=1)
    n.update(steps=['最新批次'], instructions=[dict(message='补充限制')])
    ctx = dict(profile=dict(preset='custom', protocol='openai', model='offline', api_key='',
                            base_url='http://localhost:11434/v1'), _compact_handoff=True, _auxiliary=True, token_scale=1.)
    with patch('ai_assist.ai_http._send', side_effect=AssertionError('不得发送')) as http:
        job.call(n, dict(provider='api', history=[], agent=False, memory=''), '收尾', ctx, 0, allow_cooldown=False)
        assert not http.called and ctx['_handoff_done'] and job.t['calls'] == 0 and not job.budget_holds
        assert not n.get('budget_reply') and n['steps'] == ['最新批次'] and 'processed_at' not in n['instructions'][0]
    for budget in [dict(budget_tokens=1), dict(budget_tokens=1, budget_cost=.00001)]:
        job, n = job_for(desk, **budget)
        n['return_result'] = '已有交付'
        n['instructions'] = [dict(id='extra', source='main', message='补充说明')]
        with patch('ai_assist.ai_http._send') as http:
            expect(Waiting, send, job, n)
            assert not http.called and job.t['status'] == '预算挂起'
        assert not job.t['calls'] and not n['calls'] and 'cost_est' not in job.t and not job.budget_holds
        assert 'turn_inflight' not in n and 'budget_reply' not in n
        assert not n['communication'].get('read_at') and n['return_result'] == '已有交付'
        assert not n['instructions'][0].get('processed_at')
    job, n = job_for(desk, budget_tokens=1, budget_policy='downgrade')
    with patch('ai_assist.ai_http._send') as http:
        expect(SwitchProfile, send, job, n)
        assert not http.called and n['backup'] and not job.t['calls'] and not job.budget_holds
    job, n = job_for(desk, budget_tokens=1, budget_policy='warn')
    with patch('ai_assist.ai_http._send', return_value=response()) as http:
        send(job, n)
        assert http.call_count == 1 and job.t['budget_warning'] and not job.budget_holds
        assert job.t['total_tokens'] == 100 and 'price_source' not in job.t and 'cost_est' not in job.t
    # 第一次正常请求已消耗 100，截断重试的输出上限被放大，必须在第二次实际发送前挂起。
    job, n = job_for(desk, budget_tokens=3000)
    with patch('ai_assist.ai_http._send', return_value=response('length')) as http:
        expect(Waiting, send, job, n)
        assert http.call_count == job.t['calls'] == 1 and job.t['total_tokens'] == 100
        assert job.t['status'] == '预算挂起' and not job.budget_holds
    job, n = job_for(desk, budget_tokens=3000)
    with patch('ai_assist.ai_http._send', side_effect=ValueError('配置无效')):
        expect(ModelFailed, send, job, n)
    assert not job.budget_holds and job.t['total_tokens'] == 0
    print('预算预检、策略、截断重试逐次保护、失败释放 OK')


def parallel(desk):
    for cancel in (False, True):
        job, n = job_for(desk, budget_tokens=2100)
        first = dict(meter_prompt='测试', token_scale=2.)
        second = dict(first)
        waiting = threading.Event()
        def sibling():
            with job._budget_reservation(n, {}, second, None):
                waiting.set()
                second['_reserve_output'](1500)
                assert len(job.budget_holds) == 1
        with ThreadPoolExecutor(1) as pool:
            with job._budget_reservation(n, {}, first, None):
                first['_reserve_output'](1500)
                future = pool.submit(sibling)
                assert waiting.wait(3)
                if cancel:
                    job.cancel.set()
                    expect(metering.BudgetBlocked, future.result, 3)
                else:
                    assert not future.done()
                    with job.tree_lock:
                        metering.add(job.t, 80, 20, 30, False)
                        job._release_budget(first)
                    future.result(3)
            assert not job.budget_holds and '_reserve_output' not in first and '_reserve_output' not in second
    print('并行任务预留等待、按实结算、取消回收 OK')


def recovered(root):
    hub = Hub(Desk(root))
    try:
        g = setup(hub)
        assert g['profile_limits']['full'] == {'max_concurrency': 1} and 'budget_cost' not in g
        # 新库不再创建金额列；模拟旧库后仍能写入、重启并读取用量。
        with hub.main.tasks.open() as db:
            assert 'cost_est' not in {r[1] for r in db.execute('PRAGMA table_info(turns)')}
            db.execute('ALTER TABLE turns ADD COLUMN cost_est REAL NOT NULL DEFAULT 0')
        # 真实执行队列，拦截客户端启动；重启后只执行一次。
        with patch.object(engine, 'command', return_value=['offline']), patch('orchestra.stream.run') as cli:
            tid = queue(hub, g, '请简短回答', budget_tokens=10)
            paused = wait(hub, tid, '预算挂起')
            assert not cli.called and paused['calls'] == 0
            old = hub.main.tasks.load(tid)
            old.update(budget_tokens=0, budget_cost=1, cost_est=1, price_source='默认单价',
                       budget_warning='下一次请求预计需 $1，剩余 $0（本地估价）')
            old['diagnostics'] = dict(work_usage=dict(by_stage=dict(S01=dict(cost_est=1, total_tokens=20))))
            hub.main.tasks.save(old)
            hub.close()
            hub = Hub(Desk(root))
            paused = wait(hub, tid, '预算挂起')
            assert not cli.called and '$' not in paused['budget_warning'] and 'budget_cost' not in paused
            assert hub.main.tasks.details(tid)['diagnostics']['work_usage']['by_stage']['S01'] == {'total_tokens': 20}
            cli.return_value.returncode = 0
            cli.return_value.stdout = '\n'.join(map(json.dumps, [dict(type='item.completed', item=dict(
                type='agent_message', text=json.dumps(dict(reply='ok')))),
                dict(type='turn.completed', usage=dict(input_tokens=50, output_tokens=10))]))
            hub.request(dict(op='resume_budget', id=tid, rev=paused['rev'], budget_tokens=60000))
            state = wait(hub, tid)
            assert cli.call_count == state['calls'] == 1 and state['total_tokens'] == 60
            assert not state['budget_warning'] and state['result'] == 'ok'
        exercise(hub.main)
        parallel(hub.main)
    finally:
        hub.close()
    print('任务队列、挂起、重启、更新预算后继续 OK')


def compression():
    n = dict(id='主管')
    tree = {}
    n.update(calls=4, progress_eval=dict(call=3, kind='evidence'))
    ctx = dict(_stage_id='S02', _compact_limit=150000, _work_budget=24000)
    stats = (75000, 20, 600, False)
    metering.attribute(tree,n,ctx,stats)
    assert 'cost_pressure' not in n
    usage = tree['diagnostics']['work_usage']
    assert usage['above_target']==1 and 'above_threshold' not in usage
    assert usage['by_stage']['S02']==usage['after_progress']['evidence']==usage['by_work_kind']['other']
    assert usage['by_stage']['S02']['total_tokens']==75020 and 'cost_est' not in tree
    ctx = dict(_compact_limit=15000, _step_span=(4, 11004))
    chat = dict(provider='api', agent=False, history=[], memory='')
    message = '原始指令' + '资' * 11000 + '最新答复'
    out = ''.join(engine._prompt(chat, message, ctx, '', None, {}))
    assert '原始指令' in out and '最新答复' in out and message in out
    assert message in ''.join(engine._prompt(chat, message, dict(ctx, _step_span=None), '', None, {}))
    totals = {}
    for i in range(147):
        stats = metering.measure(dict(usage={k: total // 147 + (i < total % 147) for k, total in (
            ('input_tokens', 8675062), ('cached_tokens', 366710), ('output_tokens', 51322))}), '', '')
        metering.add(totals, *stats)
    assert (totals['in_tokens'], totals['cached_tokens'], totals['out_tokens']) == (8675062,366710,51322)
    assert 'cost_pressure' not in n
    print('147 轮真实分段总量守恒、无本地估价 OK')


if __name__ == '__main__':
    root = Path(tempstore.mkdtemp('misc', prefix='orchestra-budget-'))
    try:
        with patch('ai_assist.request_policy.record'), patch('ai_assist.ai_http._open_url', side_effect=AssertionError('禁止联网')):
            recovered(root)
            compression()
    finally:
        shutil.rmtree(root)
    print('Orchestra P56 OK')
