"""默认离线。仅显式 --live oit:配置ID 时发送五组双轮合成请求（最多十次，可能付费）。"""
from pathlib import Path
import json
import shutil
import sqlite3
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import tempstore
from orchestra import board, engine, metrics, tasks, telemetry
from ai_assist import ai_http


def request(mode, reject=False, family='other', text='测试', *, session='session', memory=''):
    profile = dict(protocol='openai', model='demo', family=family, orchestra_cache=mode,
                   base_url='https://example.invalid/v1', api_key='local-test')
    chat = dict(id='0'*24, provider='api', agent=False, memory=memory, history=[])
    ctx = dict(profile=profile, policy='silent', notes='', tools={}, info={}, _cache_session=session)
    sent = []

    def send(profile, body, *args):
        sent.append(body.get('prompt_cache_key'))
        if reject and len(sent) == 1:
            raise ai_http.AIError('http', '服务商返回 400 不支持 prompt_cache_key')
        return dict(choices=[dict(message=dict(content='回复'), finish_reason='stop')])

    with patch.object(ai_http, 'CACHE_REJECT', set()), patch.object(ai_http, '_send', send), \
            patch.object(ai_http.policy, 'dispatch', lambda p, b, f: f(b)), \
            patch('ai_assist.check_profile'):
        engine.turn(chat, text, Path('.'), ctx)
    trace = ctx['_cache_trace']
    assert 'local-test' not in str(trace) and text not in str(trace)
    return sent, trace


def check_negotiation():
    profile = dict(protocol='openai', model='demo', family='deepseek', effort='high',
                   base_url='https://example.invalid/v1', api_key='test', config_id='demo')
    chat = dict(id='fixed', provider='api', agent=False, memory='', history=[])
    ctx = dict(profile=profile, policy='silent', notes='', tools={'read_file':'path'}, info={})
    ok = dict(choices=[dict(message=dict(content='完成'))], usage=dict(prompt_tokens=100, prompt_cache_hit_tokens=30))
    detail = ai_http._error_text(b'{"error":{"code":"unsupported_parameter","param":"prompt_cache_key","message":"bad field"}}')
    refusal = ai_http.AIError('http', '服务商返回 422: ' + detail)
    with patch.object(ai_http, 'CACHE_REJECT', ai_http.Rejections()), patch('ai_assist.check_profile'), \
            patch.object(ai_http, '_send', side_effect=[refusal, ok, ok, ok]) as send:
        tree = {}
        def ask():
            started = telemetry.start(ctx)
            reply, _, _ = engine.turn(chat, '检查', Path('.'), ctx)
            telemetry.finish(tree, ctx, started, '检查', reply)
            return ctx['_cache_trace']
        assert ask()['fallback_reason'] == 'rejected'
        first, retry = [c.args[1] for c in send.call_args_list]
        assert first == dict(retry, prompt_cache_key=first['prompt_cache_key'])
        assert first['tools'] and first['thinking']['type'] == 'enabled' and first['reasoning_effort'] == 'high'
        assert ctx['usage_events'] == [ok['usage']]
        assert ask()['fallback_reason'] == 'remembered' and send.call_args.args[1] == retry
        profile['config_id'] = 'another'
        assert ask()['sent'] == 'key' and send.call_count == 4
        assert tree['diagnostics']['cache_requests'] == 1
        assert tree['diagnostics']['cache_counts']['hits'] == 90  # 无键的供应商回执仍计入
        for msg in ('400: invalid prompt_cache_key quota', '500: unsupported prompt_cache_key', '422: unsupported cache_control'):
            send.side_effect = ai_http.AIError('http', '服务商返回 ' + msg)
            before = send.call_count
            try:
                ask()
            except ai_http.AIError:
                assert send.call_count == before + 1
            else:
                raise AssertionError('不能根据无关拒绝回退')


def check(root):
    check_negotiation()
    assert request('auto')[0] == request('key')[0] != [None]
    assert request('auto', memory='更新偏好')[0] == request('auto')[0]
    assert request('auto', session='other')[0] != request('auto')[0]
    assert request('off', family='chatgpt')[0] == [None]
    keys, trace = request('key')
    assert keys[0] and trace['sent'] == 'key' and trace['key_digest']
    assert request('key', text='下一条消息')[0] == keys
    assert request('auto', family='chatgpt')[0] == keys
    keys, trace = request('key', True)
    assert len(keys) == 2 and keys[-1] is None and trace['fallback']
    raw = [dict(prompt_tokens=100, prompt_tokens_details=dict(cached_tokens=60)),
           dict(input_tokens=200, input_tokens_details=dict(cached_tokens=0)),
           dict(prompt_tokens=300), None]
    counts = telemetry.cache_counts(raw)
    assert counts == dict(measured=600, covered=300, hits=60, positive=1, zero=1, missing=1, unmetered=1)
    (root/'canvas').mkdir()
    with sqlite3.connect(root/'canvas'/'workflow.sqlite3') as db:
        db.execute('CREATE TABLE turns(run TEXT,node TEXT,provider TEXT,stamp REAL)')
        db.execute("INSERT INTO turns VALUES('old','old','api',0)")
    store = tasks.Store(root)
    tree = tasks.create(dict(source='main', target='one', message='测试'), board.initial(), 1)
    tree.update(run='r', status='执行中')
    store.save(tree, start=True)
    with store.open() as db:
        for i in range(116):
            ctx = dict(usage_events=raw, _context_report=dict(window=10000))
            telemetry.finish(tree, ctx, 0, '不存正文', '')
            store._insert_turn(db, 'r', 'one', 'api', i, 'cfg', 'one', (), ctx['_turn_audit'])
        assert db.execute("SELECT audit FROM turns WHERE run='old'").fetchone() == ('',)
    store.save(tree)
    diag = store.details(tree['id'])['diagnostics']
    assert len(diag['turns']) == 24 and len(diag['audit']) == 116
    usage, = diag['turn_usage']
    assert usage['room'] == usage['node'] == 'one' and usage['calls'] == 116
    assert (usage['measured'], usage['covered'], usage['hits']) == (69600, 34800, 6960)
    assert diag['cache_counts']['covered'] == 34800 and '不存正文' not in json.dumps(diag, ensure_ascii=False)
    ledger = metrics.summarize(store, board.initial(), {})
    for bucket in [ledger['overview'], ledger['tasks'][0], *[x for k in ('rooms','profiles') for x in ledger[k] if x['calls']==116]]:
        assert bucket['cache_covered'] == 34800 and bucket['cache_hits'] == 6960
    assert telemetry.cache_counts([dict(promptTokenCount=80, cachedContentTokenCount=60),
                                   dict(input_tokens=40, cache_read_input_tokens=30, cache_creation_input_tokens=10),
                                   dict(prompt_tokens=80, prompt_cache_hit_tokens=40),
                                   dict(prompt_tokens=100, cached_tokens=101), dict(input_tokens=10, estimated=True)]) == dict(
        measured=340, covered=240, hits=130, positive=3, zero=0, missing=1, unmetered=1)


def compare(profile, *, live=False):
    """仅测试请求形态，不读真实历史，不执行返回的工具。各组隔离冷启动，第二次观察热命中。"""
    import time
    import uuid
    import ai_assist as ai
    if profile.get('protocol') != 'openai':
        raise ValueError('缓存键对照仅支持 OpenAI 兼容 API')
    run = uuid.uuid4().hex
    task = '核对以下清单，只回答“好”，不要调用工具。\n'
    checklist = ''.join(f'第{i:03}项：验收记录。\n' for i in range(220))
    tools = engine.declarations({'read_file':'path'}, 'openai')
    results = []
    for group in 'ABCDE':
        keyed = group in 'BDE'
        scope = group + run
        for index in range(2):
            # A/B 单条拼接，C/D 原生消息，E 清单移到固定系统段。每组的首处变化都在长前缀后。
            system = scope + '，仅回答好。' + (checklist if group == 'E' else '')
            first = task + ('' if group == 'E' else checklist)
            question = '请核对。' if not index else '请再次核对。'
            messages = [dict(role='user', content=first), dict(role='assistant', content='好'), dict(role='user', content=question)]
            if group in 'AB':
                messages = [dict(role='user', content=first+'\n上次回复：好\n'+question)]
            events, trace = [], dict(strategy='key' if keyed else 'off')
            cfg = dict(profile, _origin='orchestra', _single_generation=True, max_output_tokens=128,
                       _native_adapter=(tools, lambda *_: None), _usage_sink=events, _orchestra_trace=trace,
                       orchestra_cache='key' if keyed else 'off', _orchestra_key=ai.cache_key(scope, profile['model']) if keyed else '')
            if live and results:
                time.sleep(3)
            ai.chat_messages(cfg, system, messages, max_tokens=128, cache=keyed)
            if trace['sent'] != ('key' if keyed else 'none'):
                raise RuntimeError('缓存参数与对照组不符，已停止')
            counts = telemetry.cache_counts(events or [None])
            results.append((group, index, counts))
            if live:
                print(group, '热' if index else '冷', time.strftime('%H:%M:%S'), counts, flush=True)
    return results


def check_compare():
    profile = dict(protocol='openai', family='other', model='demo', api_key='test', base_url='https://example.invalid/v1')
    reply = dict(choices=[dict(message=dict(content='好'))], usage=dict(prompt_tokens=2000))
    with patch.object(ai_http, '_send', return_value=reply) as send:
        results = compare(profile)
    assert len(results) == send.call_count == 10 and all(row[2]['missing'] == 1 for row in results)
    bodies = [call.args[1] for call in send.call_args_list]
    for idx, group in enumerate('ABCDE'):
        a, b = bodies[2*idx:2*idx+2]
        assert a['tools'] == b['tools'] and a['max_tokens'] == b['max_tokens'] == 128
        assert ('prompt_cache_key' in a) == (group in 'BDE') and a.get('prompt_cache_key') == b.get('prompt_cache_key')
        assert len(a['messages']) == (2 if group in 'AB' else 4)
        assert a['messages'][:-1] == b['messages'][:-1] and a['messages'][-1] != b['messages'][-1]
        assert (len(a['messages'][0]['content']) > 2000) == (group == 'E')


if __name__ == '__main__':
    root = Path(tempstore.mkdtemp('misc', prefix='orchestra-p53-'))
    try:
        check(root)
        check_compare()
        if len(sys.argv) == 3 and sys.argv[1] == '--live':
            import config
            from orchestra import profiles
            catalog = profiles.Catalog(Path(config.app_data_dir())/'orchestra')
            compare(profiles.auxiliary_api(catalog, sys.argv[2]), live=True)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print('Orchestra P53 OK')
