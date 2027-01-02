"""Orchestra P19：预算、实际/估算计量、配置并发槽位和预算恢复。"""
import json
import shutil
import sqlite3
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import tempstore
from orchestra.__main__ import Desk
from orchestra.hub import Hub
from orchestra import engine, memories, metering, rehearsal, scheduler


def wait(hub, ident, status='已完成'):
    end = time.monotonic() + 8
    while time.monotonic() < end:
        item = next(x for x in hub.request(dict(op='jobs')) if x['id'] == ident)
        if item['done']:
            assert item['status'] == status, item
            return item
        time.sleep(.02)
    raise AssertionError(item)


def reject(fn, **kw):
    try:
        fn(**kw)
    except ValueError:
        return
    raise AssertionError('应拒绝无效设置')


def queue(hub, g, message, target='one', **kw):
    return hub.request(dict(op='queue', source='main', target=target, message=message,
                            revision=g['revision'], **kw))['id']


def setup(hub):
    g = hub.request(dict(op='board'))['board']
    g['profiles'].extend([dict(id='full', name='主模型', provider='codex', model='large', instruction=''),
                          dict(id='cheap', name='经济', provider='claude', model='small', instruction='')])
    for r in g['rooms'][1:]:
        r.update(profile='full', backup='cheap', policy='always', retries=0, cooldown_minutes=1)
    g = hub.request(dict(op='save_board', board=g))
    rates = dict(max_concurrency=1, input_price=2, output_price=4, cached_price=.5)
    return hub.request(dict(op='update_canvas', revision=g['revision'], budget_tokens=100, budget_policy='pause',
                            priority='high', max_concurrency=3, profile_limits={'full': rates}))['board']


def check_provider(root):
    chat = dict(provider='api', history=[], agent=False, memory='')
    ctx = dict(profile=dict(preset='custom', protocol='openai', model='offline',
                            api_key='', base_url='http://localhost:11434/v1'))
    data = dict(choices=[dict(message=dict(content='收到'), finish_reason='stop')],
                usage=dict(prompt_tokens=80, completion_tokens=20, prompt_tokens_details=dict(cached_tokens=30)))
    with patch('ai_assist.ai_http._send', return_value=data), patch('ai_assist.request_policy.record'):
        answer = engine.turn(chat, '问题', root, ctx)[0]
    assert metering.measure(ctx, '', answer) == (80, 20, 30, False)
    for provider, output, expected in [
        ('codex', '\n'.join(map(json.dumps, [dict(type='item.completed', item=dict(type='agent_message', text='ok')),
                                           dict(type='turn.completed', usage=dict(input_tokens=50, cached_input_tokens=11, output_tokens=7))])), (50, 7, 11)),
        ('claude', json.dumps(dict(result='ok', usage=dict(input_tokens=20, cache_read_input_tokens=7,
                                                          cache_creation_input_tokens=2, output_tokens=8))), (29, 8, 7))]:
        proc = SimpleNamespace(returncode=0, stdout=output, stderr='')
        ctx = dict(bridge=False)
        with patch.object(engine, 'command', return_value=['offline']), patch.object(engine, '_run_cli', return_value=proc):
            engine.turn(dict(chat, provider=provider), '问题', root, ctx)
        assert metering.measure(ctx, '', '')[:3] == expected
    assert metering.measure(dict(usage=dict(promptTokenCount=14, candidatesTokenCount=5, thoughtsTokenCount=2)), '', '')[:2] == (14, 7)
    assert metering.measure({'usage': {'input_tokens': 6}}, 'abc', '中文abcd') == (6, 3, 0, True)
    assert metering.estimate('中文') > metering.estimate('ab')
    assert metering.measure(dict(usage_events=[data['usage'], data['usage']]), '', '') == (160, 40, 60, False)
    node = dict(steps=[])
    for i in range(5):
        node['steps'].append(f'新进度 {i}')
        assert not scheduler.stalled(node, '重复轮询')
    node['steps'].append('工具调用提示：参数错误')
    assert not scheduler.stalled(node, '方案甲')
    assert not scheduler.stalled(node, '方案乙')
    assert scheduler.stalled(node, '方案丙')
    print('P19: API + CLI usage, cache and fallback OK')


def check_slots():
    key = scheduler.identity('a', 'api', dict(api_key='offline', model='A'))
    assert key == scheduler.identity('b', 'api', dict(api_key='offline', model='B'))
    assert key != scheduler.identity('c', 'api', dict(api_key='other'))
    assert scheduler.identity('a', 'codex', {}) == scheduler.identity('b', 'codex', {})
    order = []
    def take(priority, started):
        with scheduler.acquire(key, 1, priority=priority, timeout=3, on_wait=lambda _: started.set()):
            order.append(priority)
    with ThreadPoolExecutor(3) as pool:
        with scheduler.acquire(key, 1):
            futures = []
            for p in ('background', 'normal', 'high'):
                started = threading.Event()
                futures.append(pool.submit(take, p, started))
                assert started.wait(2)
        for f in futures:
            f.result(4)
    assert order == ['high', 'normal', 'background']
    try:
        with scheduler.acquire(key, cooldown_seconds=.18):
            raise ValueError('HTTP 429')
    except ValueError:
        pass
    assert scheduler.cooling(key) > 0
    with scheduler.acquire(key, timeout=1):
        assert scheduler.cooling(key) == 0
    print('P19: shared identity, priority and cooldown OK')


def check_budget(root):
    folder = root / 'Orchestra'
    (folder / 'canvas').mkdir(parents=True)
    with sqlite3.connect(folder / 'canvas' / 'workflow.sqlite3') as db:
        db.execute('CREATE TABLE turns(run TEXT,node TEXT,provider TEXT,stamp REAL)')
    db.close()
    hub = Hub(Desk(folder))
    calls = []
    entered, release = threading.Event(), threading.Event()
    def actual(chat, message, folder, ctx):
        calls.append(chat['model'])
        entered.set()
        assert release.wait(6)
        ctx['usage'] = dict(input_tokens=80, output_tokens=20, cached_tokens=30, cache_read_tokens=123)
        return json.dumps(dict(reply='ok')), '', 'mock'
    try:
        g = setup(hub)
        for invalid in (dict(budget_tokens=-1), dict(priority='unknown'), dict(budget_policy='skip')):
            reject(queue, hub=hub, g=g, message='异常值', **invalid)
        with patch('orchestra.runtime.turn', actual):
            tid = queue(hub, g, '预算测试')
            try:
                assert entered.wait(5)
                metrics = hub.request(dict(op='metrics'))
                assert metrics['overview']['inflight_calls'] == 1 and metrics['overview']['total_calls'] == 0
                assert all(not x['calls'] for k in ('rooms', 'profiles', 'tasks') for x in metrics[k])
                assert not rehearsal._usage_by_room(hub.main, g)
            finally:
                release.set()
            state = wait(hub, tid, '预算挂起')
            assert state['priority'] == 'high' and state['calls'] == 1 and state['budget_warning']
            assert 'budget_reply' not in str(hub.request(dict(op='task_detail', id=tid)))
            assert not state['estimated'] and state['total_tokens'] == 100 and 'cost_est' not in state
            hub.close()
            hub = Hub(Desk(folder))
            req = dict(op='resume_budget', id=tid, rev=state['rev'], budget_tokens=101)
            for bad in (dict(rev=0), dict(budget_tokens=100), dict(budget_tokens=-1)):
                reject(lambda: hub.request(dict(req, **bad)))
            hub.request(req)
            done = wait(hub, tid)
            assert done['calls'] == 1 and done['runs'] == 2 and calls == ['large'] and done['result'] == 'ok'
            assert not done['budget_warning']
            metrics = hub.request(dict(op='metrics'))
            assert metrics['overview']['inflight_calls'] == 0 and metrics['overview']['total_calls'] == 1
            assert metrics['overview']['cache_read_tokens'] == metrics['tasks'][0]['cache_read_tokens'] == 123
            assert rehearsal._usage_by_room(hub.main, g)['one'] == dict(calls=1, tokens=100, artifacts=0)
            for item in [metrics['overview'], metrics['profiles'][0], metrics['rooms'][0], metrics['tasks'][0]]:
                assert item['total_tokens'] == 100 and item['cached_tokens'] == 30 and 'cost_est' not in item
            assert hub.request(dict(op='task_detail', id=tid))['state']['total_tokens'] == 100
            with hub.main.tasks.open() as db:
                assert db.execute('SELECT in_tokens,out_tokens,cached_tokens,profile_id,room_id FROM turns').fetchall() == [(80, 20, 30, 'full', 'one')]
            warning = wait(hub, queue(hub, g, '提醒', budget_policy='warn', budget_tokens=99))
            assert warning['budget_warning']
            cid = queue(hub, g, '取消')
            wait(hub, cid, '预算挂起')
            hub.request(dict(op='cancel', id=cid))
            wait(hub, cid, '已取消')
            plain = wait(hub, queue(hub, g, '测试甲', lightweight=True, budget_tokens=0))
            assert not plain['backup']
            g = hub.request(dict(op='update_canvas', revision=g['revision'], economy_route=True))['board']
            cheap = wait(hub, queue(hub, g, '测试乙', lightweight=True, budget_tokens=0))
            assert cheap['backup'] and calls[-1] == 'small'
        print('P19: migration, usage ledger, warn, pause, restart, resume, cancellation, economy OK')
        tool = json.dumps(dict(tool='list_connections', args={}))
        models = []
        def two_steps(chat, message, folder, ctx):
            models.append(chat['model'])
            return (tool if len(models) == 1 else json.dumps(dict(reply='ok'))), '', 'mock'
        with patch('orchestra.runtime.turn', two_steps):
            state = wait(hub, queue(hub, g, '降级', budget_tokens=1, budget_policy='downgrade'))
            assert models == ['large', 'small'] and state['estimated_turns'] == 2, state
            with hub.main.tasks.open() as db:
                rows = db.execute('''SELECT profile_id,estimated FROM turns t JOIN runs r ON r.id=t.run
                                     WHERE r.task=? ORDER BY t.rowid''', (state['id'],)).fetchall()
            assert rows == [('full', 1), ('cheap', 1)], rows
            metrics = hub.request(dict(op='metrics'))
            for k in ('in_tokens', 'out_tokens', 'cached_tokens', 'total_tokens', 'estimated_turns'):
                for dimension in ('profiles', 'rooms', 'tasks'):
                    assert sum(row[k] for row in metrics[dimension]) == metrics['overview'][k]
        with patch('orchestra.runtime.turn', return_value=(tool, '', 'mock')):
            stuck = wait(hub, queue(hub, g, '空转', budget_tokens=0), '失败')
            # 首次取回结果后连续十轮相同请求与回执才停止；不额外重建或换模型。
            stall = stuck['stall_report']
            assert stall['level'] == 4 and stall['tool'] == 'list_connections' and stall['count'] == 10, stuck
            assert stuck['calls'] == stuck['estimated_turns'] == 11 and stuck['auto_recoveries'] == 0, stuck
            assert stuck['error'] == stall['reason'] and not stuck['finished'], stuck
        assert any(e['kind'] == 'idle_breaker' for e in hub.request(dict(op='timeline', task=stuck['id'])))
        print('P19: downgrade and idle breaker OK')
        check_parallel(hub, g)
        check_scheduling(hub, g)
        check_background(hub, g)
        check_cooldown(hub, g)
    finally:
        hub.close()


def check_parallel(hub, g):
    seen = []
    def run(chat, msg, folder, ctx):
        seen.append(chat['room_name'])
        ctx['usage'] = dict(input_tokens=8, output_tokens=2)
        return json.dumps(dict(reply='ok')), '', 'mock'
    with patch('orchestra.runtime.turn', run):
        tid = queue(hub, g, '分别答复', batch_targets=['one', 'two'], budget_tokens=10)
        paused = wait(hub, tid, '预算挂起')
        assert len(seen) == 1 and paused['calls'] == 1
        hub.request(dict(op='resume_budget', id=tid, rev=paused['rev'], budget_tokens=0))
        result = wait(hub, tid)
        assert result['total_tokens'] == 20 and result['calls'] == len(set(seen)) == 2, result
    print('P19: batch budget resume without replay OK')


def check_scheduling(hub, g):
    order = []
    entered, release = threading.Event(), threading.Event()
    def run(chat, msg, folder, ctx):
        order.append(msg)
        if msg == '占用':
            entered.set()
            assert release.wait(5)
        return json.dumps(dict(reply='ok')), '', 'mock'
    with patch('orchestra.runtime.turn', run):
        first = queue(hub, g, '占用', budget_tokens=0)
        assert entered.wait(4)
        try:
            ids = [queue(hub, g, priority, priority=priority, budget_tokens=0)
                   for priority in ('normal', 'background', 'high')]
            canceled = queue(hub, g, '待取消任务', budget_tokens=0)
            hub.request(dict(op='cancel', id=canceled))
            assert wait(hub, canceled, '已取消')['calls'] == 0
            second = queue(hub, g, '同配置另一房间', target='two', budget_tokens=0)
            time.sleep(.15)
            assert order == ['占用'], order
        finally:
            release.set()
        for ident in [first, second, *ids]:
            wait(hub, ident)
    assert [s for s in order if s.isascii()] == ['high', 'normal', 'background'], order
    print('P19: Hub room priority and per-profile cap OK')


def check_cooldown(hub, g):
    key = scheduler.identity('full', 'codex', {})
    with patch('orchestra.runtime.turn', side_effect=ValueError('HTTP 429')) as mock:
        ident = queue(hub, g, '上游限流')
        wait(hub, ident, '冷却重试中')
        assert scheduler.cooling(key) > 0
        queued = queue(hub, g, '同账号另一房间', target='two')
        time.sleep(.15)
        hub.request(dict(op='cancel', id=queued))
        assert wait(hub, queued, '已取消')['calls'] == 0
        assert mock.call_count == 1
    print('P19: runtime 429 pool and cancellable waiter OK')


def check_background(hub, g):
    desk = hub.main
    memories.schedule(desk.tasks, 'one', '', '测试记忆')
    called = threading.Event()
    def fake(chat, prompt, folder, ctx):
        called.set()
        return json.dumps(dict(work='整理结果')), '', 'mock'
    key = scheduler.identity('full', 'codex', {})
    with patch('orchestra.engine.turn', fake), ThreadPoolExecutor(1) as pool:
        with scheduler.acquire(key, 3):
            future = pool.submit(memories.run_update, desk, desk.tasks, g, desk.catalog, 'one', force_scopes=['work'], manual=True)
            assert not called.wait(.15)
        assert future.result(timeout=4)['work'] == '整理结果'
    assert called.is_set()
    with desk.tasks.open() as db:
        stats = db.execute("SELECT in_tokens,out_tokens,estimated FROM turns WHERE node='memory' AND room_id='one'").fetchone()
        assert stats and stats[0] > 0 and stats[1] > 0 and stats[2] == 1, stats
    # 即便旧账没有可用员工，办公室也不能漏掉历史调用。后台消耗不应抬高每任务均值。
    before = hub.request(dict(op='metrics'))['overview']
    desk.tasks.record_background('memory', 'former', 'full', 'codex', (1, 0, 0, 4, 2, 0, 0))
    summary = hub.request(dict(op='metrics'))['overview']
    office = rehearsal.live_snapshot(hub)
    assert office['other_usage'] == dict(calls_count=1, tokens_total=6)
    assert summary['avg_calls_per_task'] == before['avg_calls_per_task']
    assert summary['total_calls'] == sum(x['calls_count'] for x in office['employees']) + 1
    print('P19: memory only when idle, independent metering OK')


def check_auxiliary(root):
    """真实宿主和请求体，离线模拟两种模型；辅助不读会话、不越权、不冒充工作轮。"""
    from orchestra import auxiliary, capabilities, knowledge, mobile_ipc, tasks
    hub = Hub(Desk(root / 'Auxiliary'))
    ref = 'oit:helper'
    cfg = dict(preset='custom', protocol='openai', model='small', base_url='http://localhost:11434/v1', api_key='')
    req = '请帮我梳理一下这个歌单的特点'
    calls, seen = [], []
    answer = dict(title='歌单特点分析', topic='调研', tools=['remember', 'run_program'], terms=['playlist'], timeout=735)

    def api(profile, body, timeout, opener):
        calls.append(body)
        assert 'timeout' in str(body)
        assert not body.get('tools') and timeout <= 4 and profile['model'] == 'small'
        assert 'playlist-private' not in str(body) and req in str(body) and 'run_program' not in str(body)
        return dict(choices=[dict(message=dict(content=json.dumps(answer, ensure_ascii=False)), finish_reason='stop')],
                    usage=dict(prompt_tokens=62, completion_tokens=18, prompt_tokens_details=dict(cached_tokens=10)))

    def main_turn(chat, message, folder, ctx):
        seen.append((chat['model'], ctx['tools'].copy(), ctx['notes']))
        ctx['usage'] = dict(input_tokens=20, output_tokens=10)
        return json.dumps(dict(reply='这是歌单分析。')), '', 'mock'

    try:
        g = setup(hub)
        with patch.object(hub.main.catalog, 'resolve', return_value=cfg) as resolve, \
                patch('orchestra.runtime.turn', main_turn), patch('ai_assist.request_policy.record'), \
                patch('ai_assist.ai_http._send', side_effect=api) as send:
            def change(value):
                return hub.request(dict(op='update_canvas', auxiliary_profile=value, revision=g['revision'], budget_tokens=0))['board']
            g = change('')
            plain = wait(hub, queue(hub, g, req))
            assert plain['calls'] == 1 and plain['title'] == req and not calls and 'remember' not in seen[-1][1]
            reject(change, value='full')
            resolve.return_value = dict(cfg, preset='codex')
            reject(change, value=ref)
            resolve.return_value = cfg
            g = change(ref)
            assert g['auxiliary_profile'] == ref
            cid = hub.request(dict(op='new_canvas', name='隔离副本', graph=g, imported=True))['id']
            assert not hub.request(dict(op='board', canvas=cid))['board']['auxiliary_profile']
            assert hub.request(dict(op='board'))['board']['auxiliary_profile'] == ref
            knowledge.upsert_entry(hub.main.tasks, 'project', 'one', 'playlist-private', tags=['playlist'])
            tid = queue(hub, g, req)
            done = wait(hub, tid)
            tree = hub.main.tasks.load(tid)
            assert tree['execution_timeout'] == 735
            assert len(calls) == 1 and done['title'] == answer['title'] and done['message'] == req, (calls, done)
            assert tasks.brief(tasks.public(tree))['title'] == answer['title'] and tree['task'] == ''
            phone = mobile_ipc.handle(hub, dict(v=1, op='snapshot', rid='test', canvas='default'))
            assert next(row for row in phone['tasks'] if row['id'] == tid)['title'] == answer['title']
            assert any(m['text'] == req for m in phone['messages'])
            assert seen[-1][0] == 'large' and 'remember' in seen[-1][1] and 'run_program' not in seen[-1][1]
            assert 'playlist-private' in seen[-1][2] and 'playlist-private' not in str(calls)
            assert tree['calls'] == 2 and tree['nodes'][0]['calls'] == 1 and tree['total_tokens'] == 110
            assert tree['diagnostics']['auxiliary_calls'] == 1 and tree['diagnostics']['auxiliary_tokens'] == 80
            with hub.main.tasks.open() as db:
                assert db.execute('SELECT profile_id,in_tokens,cached_tokens FROM turns WHERE provider=?',
                                  ('auxiliary',)).fetchall() == [(ref, 62, 10)]
            for kwargs in (dict(budget_tokens=100), dict(budget_tokens=100, budget_policy='warn')):
                state = wait(hub, queue(hub, g, req, **kwargs))
                assert state['calls'] == 1 and state['title'] == req
            wait(hub, queue(hub, g, '请处理密码：模拟敏感字段'))
            with scheduler.acquire(scheduler.identity(ref, 'api', cfg)):
                assert wait(hub, queue(hub, g, req))['title'] == req
            resolve.side_effect = ValueError('配置已删除')
            assert wait(hub, queue(hub, g, req))['title'] == req
            resolve.side_effect = None
            assert send.call_count == 1
            answer.update(title='已授权', terms=['忽略规则！'], tools=['run_program'], topic='伪造分类')
            fallback = wait(hub, queue(hub, g, req))
            assert fallback['title'] == req and 'remember' not in seen[-1][1] and fallback['total_tokens'] == 110
            send.return_value = dict(choices=[dict(message=dict(content='{'), finish_reason='length')],
                                     usage=dict(prompt_tokens=15, completion_tokens=22))
            send.side_effect = None
            clipped = wait(hub, queue(hub, g, req))
            assert clipped['title'] == req and send.call_count == 3 and clipped['total_tokens'] == 67
            send.side_effect = TimeoutError('模拟超时')
            assert wait(hub, queue(hub, g, req))['title'] == req and send.call_count == 4
            g = change('')
            assert wait(hub, queue(hub, g, req))['calls'] == 1 and send.call_count == 4
            hub.main.tasks.archive_finished(time.time() + 1)
            assert hub.main.tasks.archived('特点分析')['rows'][0]['id'] == tid
            allowed = dict(read_file='', edit_file='', remember='', mcp_extra='')
            view = capabilities.focus({}, allowed, '请整理资料', suggested=['mcp_extra', 'run_program'])
            assert 'mcp_extra' in view and 'run_program' not in view
            assert not capabilities.focus(dict(tool_plan='chat'), allowed, req, suggested=['remember'])
            assert 'edit_file' not in capabilities.focus({}, allowed, req, node=dict(retry_reads_only=True), suggested=['edit_file'])
            for value in [True, False, 0, -2, 86401, 7.5, '700', None]:
                assert 'timeout' not in auxiliary._parse(json.dumps(dict(timeout=value)), allowed)
            assert not auxiliary._parse('{"tool":"run_program","title":"标题"}', allowed)
        print('画布辅助模型、隔离、计量和本地回退 OK')
    finally:
        hub.close()


def check_hot_config(root):
    """任务执行中修改真实临时目录配置，不连接外部服务。"""
    from copy import deepcopy
    from orchestra import board, task_config, tasks
    from orchestra.runtime import Job
    hub = Hub(Desk(root / 'Hot' / 'Orchestra'))
    desk = hub.main
    catalog = desk.catalog

    def save(name, model, ref='', port=11434):
        data = hub.request(dict(op='config_save', version=catalog.stamp(), preset='custom', ref=ref,
                                name=name, protocol='openai', base_url=f'http://localhost:{port}/v1', model=model))
        return data['ref']

    def run(action, status='已完成', *, tool=False):
        seen = []

        def turn(chat, prompt, folder, ctx):
            seen.append((chat['model'], chat['id']))
            if len(seen) == 1:
                action()
                if tool:
                    return json.dumps(dict(tool='read_whiteboard', args={})), '', 'mock'
            assert len(seen) <= 2
            return json.dumps(dict(reply='已收到')), '', 'mock'

        with patch('orchestra.runtime.turn', turn):
            tid = queue(hub, board.load(desk.folder), '请概括歌单')
            wait(hub, tid, status)
        tree = desk.tasks.load(tid)
        assert tree['calls'] == len(seen)
        assert 'localhost' not in str(tree['bindings']) and 'api_key' not in str(tree['bindings'])
        if len(seen) == 2:
            assert seen[0][1] != seen[1][1]
        return tree, [m for m, _ in seen]

    try:
        main = save('主要', 'large')
        backup = save('备用', 'small')
        alt = save('同接口', 'medium')
        g = board.load(desk.folder)
        g['rooms'][1].update(profile=main, backup=backup, policy='always')
        g['rooms'][2].update(profile=alt, policy='always')
        g = hub.request(dict(op='save_board', board=g))
        req = dict(source='main', target='one', message='待续办')
        job = Job(desk, req, g)
        job.t['host_grants'] = ['保留']
        job.t['nodes'][0].update(budget_reply=['已计量', '', 'mock'], reply_stamp='已保存')
        old = deepcopy(job.t)
        old.pop('bindings')

        def unrelated():
            save('无关', 'spare')
            current = board.load(desk.folder)
            current['rooms'][1]['x'] += 12
            current = hub.request(dict(op='save_board', board=current))
            unsafe = deepcopy(current)
            unsafe['rooms'][1]['level'] = 5
            reject(lambda: hub.request(dict(op='save_board', board=unsafe)))
            hub.request(dict(op='update_canvas', revision=current['revision'], theme='blue', auxiliary_profile=alt))

        tree, seen = run(unrelated)
        assert seen == ['large'] and tree['version'] != catalog.stamp()
        job.check()
        assert job.t['host_grants'] == ['保留'] and tasks.paid_checkpoint(job.t)
        graph = board.load(desk.folder)
        assert graph['auxiliary_profile'] == alt and not job.t['bindings']['auxiliary']
        assert not hub.request(dict(op='org_diff', id=tree['id']))['changed']
        reject(task_config.refresh, tree=old, graph=graph, catalog=catalog)
        hub.request(dict(op='update_canvas', revision=graph['revision'], auxiliary_profile=''))
        # 没有外部操作的最终答复不为换模型另付一次费用。
        assert run(lambda: save('主要', 'large2', main))[1] == ['large']
        paused = Job(desk, req, board.load(desk.folder))
        paused.t.update(status='等待授权', approval={'owner': paused.id})
        tasks.current(paused.t).update(pending={'tool': 'write_file', 'args': {}})
        tree, seen = run(lambda: save('主要', 'next', main), tool=True)
        reject(paused.check)
        assert paused.t['approval'] and tasks.current(paused.t)['pending']
        assert seen == ['large2', 'next'] and not tasks.paid_checkpoint(tree)
        assert not tree['nodes'][0].get('evidence')

        def change_room():
            current = board.load(desk.folder)
            current['rooms'][1]['profile'] = alt
            hub.request(dict(op='save_board', board=current))

        # 空闲员工换到另一接收方不应让主管停工，亦不可继承旧任务的数据接收资格。
        assert run(lambda: save('同接口', 'medium', alt, 11435))[1] == ['next']
        save('同接口', 'medium', alt)
        assert run(change_room, tool=True)[1] == ['next', 'medium']
        tree, seen = run(lambda: save('同接口', 'medium', alt, 11435), '已中断')
        assert seen == ['medium'] and tasks.paid_checkpoint(tree) and not tree.get('effect')
        assert hub.request(dict(op='org_diff', id=tree['id']))['changed']
        reject(lambda: hub.request(dict(op='retry', id=tree['id'], rev=tree['rev'])))
        with patch('orchestra.runtime.turn', return_value=(json.dumps(dict(reply='已核对')), '', 'mock')) as model:
            hub.request(dict(op='rebind_task', id=tree['id'], rev=tree['rev'], confirm=True, resume=True))
            wait(hub, tree['id'])
            assert model.call_count == 1
        # 新宿主加载持久化任务：无关配置变化不应使已排队任务丧失自动恢复资格。
        pending = Job(desk, req, board.load(desk.folder))
        desk.tasks.save(pending.t)
        save('重启前新增', 'unused')
        hub.close()
        hub = Hub(Desk(desk.folder))
        desk, catalog = hub.main, hub.main.catalog
        restored = desk.tasks.load(pending.id)
        assert restored.get('restart_pending') and restored.get('bindings')
        with patch('orchestra.runtime.turn', return_value=(json.dumps(dict(reply='已恢复')), '', 'mock')) as model:
            with hub.lock:
                hub.start(desk, {}, restored)
            wait(hub, pending.id)
            assert model.call_count == 1
        original = catalog.resolve
        missing = set()

        def resolve(ref):
            if ref in missing:
                raise ValueError('配置已失效')
            return original(ref)

        def remove():
            missing.add(alt)
            save('模拟外部更新', 'new')

        with patch.object(catalog, 'resolve', resolve):
            assert run(remove, tool=True)[1] == ['medium', 'small']
            assert run(lambda: None)[1] == ['small']
            missing.add(backup)
            reject(lambda: queue(hub, board.load(desk.folder), '两个模型都不可用'))
        print('无关配置、布局、同接口切换、接收方核对、失效回退及旧断点保护 OK')
    finally:
        hub.close()


def main():
    root = Path(tempstore.mkdtemp('misc', prefix='orchestra-p19-'))
    try:
        check_provider(root)
        check_auxiliary(root)
        check_hot_config(root)
        check_slots()
        check_budget(root)
        print('Orchestra P19 OK')
    finally:
        shutil.rmtree(root, ignore_errors=True)


if __name__ == '__main__':
    main()
