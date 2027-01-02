"""P40 离线检查：模型通信、受保护上下文、诊断与计费隔离。"""
import json
from pathlib import Path
import sys
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import ai_assist as ai
from orchestra import engine, metering, telemetry


def check_metrics():
    tree, ctx = dict(total_tokens=42, cached_tokens=12), {}
    with patch('orchestra.telemetry.time.monotonic', side_effect=[1, 1.025, 1.2, 2, 2.5]):
        start = telemetry.start(ctx)
        ctx.update(meter_prompt='私有正文', usage={'input_tokens': 100})
        telemetry.first(ctx)
        telemetry.first(ctx)
        telemetry.finish(tree, ctx, start, '任务', '回复')
        start = telemetry.start(ctx)
        assert 'usage' not in ctx and 'meter_prompt' not in ctx
        telemetry.finish(tree, ctx, start, '重试', '', failed=True)
    telemetry.tool(tree, 'read_file', .02, reused=True)
    d = tree['diagnostics']
    assert (d['calls'], d['failures'], d['first_count'], d['first_ms'], d['model_ms']) == (2, 1, 1, 25, 700)
    assert d['tools']['read_file'] == dict(calls=1, ms=20, reused=1)
    assert tree['total_tokens'] == 42 and tree['cached_tokens'] == 12 and '私有' not in str(d)
    blank = telemetry.finish({}, {}, time.monotonic(), '', '非流式')
    assert 'first_ms' not in blank
    ctx['_cli_timing'] = dict(launch=3, spawned=3.2, returned=7.5, probe=.8, requested='high', actual='high')
    with patch('orchestra.telemetry.time.monotonic', return_value=8):
        info = telemetry.finish({}, ctx, 1, '', '')['turns'][0]['cli']
    assert info == dict(prepare_ms=1200, probe_ms=800, spawn_ms=200, wait_ms=4300, parse_ms=500,
                        requested='high', actual='high'), info
    telemetry.start(ctx)
    assert '_cli_timing' not in ctx


def check_agy_usage():
    # 模拟 CLI 终态事件与跨轮重建的会话字典；无外部模型调用。
    import subprocess
    from ai_assist import ai_cli
    chat = dict(provider='agy', agent=False, memory='', history=[])
    ctx = dict(profile=dict(kind='cli', protocol='cli', provider='antigravity', model='mock'),
               authorized_cli='agy.exe', store={})
    with patch.object(ai, 'check_profile'), patch.object(ai_cli, 'command_path', return_value='agy.exe'), \
            patch.object(ai_cli, 'capabilities', return_value={}), patch.object(ai_cli, '_run_cli') as run, \
            patch('ai_assist.usage_log.record_entry'):
        for sid, i, o, expected in [('a', 16000, 600, (16000, 600)), ('a', 19000, 1150, (3000, 550)),
                                     ('a', 30000, 1700, (11000, 550)), ('b', 40000, 2000, (40000, 2000)),
                                     ('b', 100, 15, (100, 15)), ('b', 104, 17, (4, 2))]:
            result = dict(conversation_id=sid, status='SUCCESS', response='ok', usage=dict(input_tokens=i, output_tokens=o))
            run.return_value = subprocess.CompletedProcess([], 0, json.dumps(result), '')
            telemetry.start(ctx)
            answer, _, _ = engine.turn(chat, '检查', ROOT, ctx)
            assert metering.measure(ctx, '', answer)[:2] == expected
            assert ctx['usage_events'] == [ctx['usage']]
            ctx['store'] = json.loads(json.dumps(ctx['store']))
    # 缓存属于输入；多条事件或缺项不推断差分，更不能沿用更早的累计值。
    old = dict(id='a', agy_totals=[1000, 200, 300])
    current = dict(id='a')
    raw = dict(input_tokens=1600, output_tokens=280, input_tokens_details=dict(cached_tokens=700))
    events = [raw]
    metering.reconcile_agy_usage(old, current, events)
    assert metering.measure(dict(usage_events=events), '', '')[:3] == (600, 80, 400)
    assert raw['input_tokens'] == 1600 and current['agy_totals'] == [1600, 280, 700]
    for events in ([raw, raw], [dict(output_tokens=290)], []):
        untouched = list(events)
        dest = dict(current)
        metering.reconcile_agy_usage(current, dest, events)
        assert events == untouched and 'agy_totals' not in dest


def check_native_diagnostics():
    from orchestra import native
    tree, ctx = {}, {}
    secret, args = '私有', dict(path='私有路径')
    wire = dict(openai=dict(choices=[dict(message=dict(content=secret, tool_calls=[
        dict(function=dict(name='read_file', arguments=json.dumps(args, ensure_ascii=False))) for _ in range(3)]))]),
        gemini=dict(candidates=[dict(content=dict(parts=[dict(thought=True, text='不计入'), dict(text=secret)] +
            [dict(functionCall=dict(name='read_file', args=args)) for _ in range(3)]))]),
        anthropic=dict(content=[dict(type='text', text=secret), dict(type='thinking', thinking='不计入')] +
            [dict(type='tool_use', name='read_file', input=args) for _ in range(3)]))
    for proto, data in wire.items():
        started = telemetry.start(ctx)
        assert '_native_stats' not in ctx
        result = native.native_call(data, proto, diagnostics=ctx)
        raw = json.dumps(result, ensure_ascii=False)
        ctx['usage_events'] = [dict(prompt_tokens=222, completion_tokens=5418,
                                     completion_tokens_details=dict(reasoning_tokens=836))]
        d = telemetry.finish(tree, ctx, started, secret, raw)
        info = d['turns'][-1]['native']
        assert info['calls'] == len(result['tools']) == 3 and info['text_chars'] == 2
        assert 0 < info['args_chars'] < info['parsed_chars'] == len(raw)
        assert (info['output_tokens'], info['reasoning_tokens']) == (5418, 836)
        assert secret not in json.dumps(d, ensure_ascii=False)
    started = telemetry.start(ctx)
    ctx['usage'] = dict(input_tokens=100, output_tokens=60, cache_read_tokens=190, thinking_tokens=45)
    telemetry.finish(tree, ctx, started, '', '')
    assert d['cache_read_tokens'] == 190 and d['reasoning_tokens'] == 836 * 3 + 45
    assert len(d['turns']) == 3 and '_native_stats' not in ctx
    # 使用真正的 HTTP 适配与工具解析入口，只有传输替换成本地回包。
    data = wire['openai']
    data['choices'][0]['finish_reason'] = 'tool_calls'
    data['usage'] = dict(prompt_tokens=222, completion_tokens=5418, completion_tokens_details=dict(reasoning_tokens=836))
    ctx = dict(profile=dict(preset='custom', protocol='openai', model='offline', api_key='',
                            base_url='http://localhost:11434/v1'), tools={'read_file':'path'},
               policy='auto', info={}, notes='')
    chat = dict(provider='api', history=[], agent=False, memory='')
    with patch('ai_assist.ai_http._send', return_value=data), patch('ai_assist.request_policy.record'):
        started = telemetry.start(ctx)
        raw, _, _ = engine.turn(chat, '检查', ROOT, ctx)
    info = telemetry.finish({}, ctx, started, '', raw)['turns'][-1]['native']
    assert info['calls'] == 3 and info['output_tokens'] == 5418 and info['reasoning_tokens'] == 836
    assert info['text_chars'] == 2 and info['parsed_chars'] == len(raw)
    assert len(json.loads(raw)['tools']) == 3 and metering.measure(ctx, '', raw)[:2] == (222, 5418)


def check_cache_diagnostics():
    """只走模拟传输；未上报和明确零命中不能混为一谈。"""
    secret = '私有提示不可落账'
    chat = dict(id='one', provider='api', context_profile='oit:test', agent=False, memory='固定偏好', history=[])
    tree = {}
    def context():
        return dict(profile=dict(protocol='openai', family='chatgpt', model='模型甲'),
                    tools={'search_code': 'query', 'read_file': 'path'}, policy='auto', info={}, notes=secret,
                    _context_report=dict(work_kind='single_question', work_budget_reason='当前资料核对',
                                         work_budget=18000, work_budget_target=24000, work_budget_effective=17777,
                                         brief_saved_chars=730))
    a, b = context(), context()
    def run(ctx, text=secret, cached=0):
        def send(cfg, system, messages, **kw):
            assert secret not in system and secret in messages[-1]['content']
            calls.append((system, cfg.get('_native_adapter', ([],))[0]))
            usage = dict(prompt_tokens=1600, completion_tokens=5)
            if cached is not None:
                usage['prompt_tokens_details'] = dict(cached_tokens=cached)
            cfg['_usage_sink'].append(usage)
            return '好'
        with patch.object(ai, 'check_profile'), patch.object(ai, 'chat_messages', side_effect=send) as post:
            start = telemetry.start(ctx)
            raw, _, _ = engine.turn(chat, text, ROOT, ctx)
            assert post.call_count == 1
            last = telemetry.finish(tree, ctx, start, text, raw)['turns'][-1]
            assert last['work_kind'] == 'single_question' and last['work_budget_reason'] == '当前资料核对'
            assert last['work_budget_target'] == 24000 and last['work_budget_effective'] == 17777
            assert last['brief_saved_chars'] == 730
            assert tree['diagnostics']['brief_saved_chars'] == tree['diagnostics']['calls'] * 730
            return last['cache']
    calls = []
    assert run(a)['first_change'] == run(b)['first_change'] == 'first'
    a['tools'] = dict(reversed(a['tools'].items()))
    a['notes'] += '新的召回资料'
    rep = run(a, cached=500)
    assert calls[0] == calls[-1] and rep['first_change'] == 'recall' and not rep['tools_changed']
    assert rep['common_tokens_estimate'] > 0 and rep['cached_tokens'] == 500 and rep['hint'] == 'reported_hit'
    assert run(a, cached=None)['hint'] == 'not_reported'
    assert run(a)['hint'] == 'unknown'
    rep = run(a, secret + '新任务')
    assert rep['first_change'] == 'current' and rep['reported'] and rep['cached_tokens'] == 0
    a['tools'].pop('read_file')
    rep = run(a)
    assert rep['first_change'] == 'tools' and rep['tools_changed'] and rep['hint'] == 'possible_prefix_change'
    assert len(calls[-1][1]) == 1 and run(b)['first_change'] == 'none'
    a['profile']['model'] = '模型乙'
    assert run(a)['first_change'] == 'first'
    chat['history'] = [dict(user='旧话')]
    assert run(a)['first_change'] == 'history'
    chat['memory'] = '更新固定偏好'
    assert run(a)['first_change'] == 'system'
    assert secret not in str(tree) and secret not in str(a['_cache_previous'])
    tree.clear()
    assert run(a)['first_change'] == 'first'
    tree['diagnostics']['turns'].clear()
    assert run(a)['first_change'] == 'first'
    tree['diagnostics'].clear()
    assert run(a)['first_change'] == 'first' and tree['diagnostics']['brief_saved_chars'] == 730
    assert run(context())['first_change'] == 'first'
    a['tool_protocol'] = 'json'
    assert run(a)['tools_estimate'] == 0
    a['tools'] = {}
    assert run(a)['tools_changed']
    # 即使工作材料很长，分区指纹也有上限，且不复制原文到诊断记录。
    assert len(telemetry._blocks(secret * 100000)) <= 256
    # 跨越旧版 64K、128K 和 256K 边界：只追加时不能从第一个块开始失配。
    probe, sample = {}, {}
    def observe(content, usage):
        telemetry.cache_sample(probe, chat, {}, '', '', '', '', content)
        probe['usage'] = usage
        telemetry.finish(sample, probe, time.monotonic(), content, '')
        return probe['_turn_audit']
    for size in (65536, 131072, 262144, 524288, 1048576):
        content = '文' * size
        observe(content, None)
        audit = observe(content + '新增', dict(prompt_tokens=size))
        assert audit['change'] == 'current' and audit['common'] >= size * .96
        lo, hi = audit['change_span']
        assert lo <= size <= hi and audit['missing'] == 1 and audit['zero'] == audit['hits'] == 0
        audit = observe(content[:730] + '改' + content[731:], dict(prompt_tokens=size, cached_tokens=0))
        assert audit['change_span'] == [512, 768] and audit['zero'] == 1 and audit['common'] == 512
    assert '新增' not in str(probe['_cache_previous'])
    for _ in range(26):
        run(a)
    assert len(tree['diagnostics']['turns']) == 24
    assert secret not in json.dumps(tree, ensure_ascii=False)
    print('声明顺序、召回隔离、缓存观测、并行执行上下文和清空 OK')


def check_coverage():
    # 相同文字出现在偏好、通知或历史中，不能替已丢失的本轮探针充数。
    secret = '不可写入诊断'
    task, checkpoint, blockers, latest, tail = [secret + k for k in ('原任务', '断点', '阻塞', '近期', '指示')]
    probes = dict(task=task, checkpoint=checkpoint, blockers=blockers, latest=latest)
    copies = '\n'.join(probes.values()) + tail
    chat = dict(provider='api', agent=False, memory=copies, history=[dict(user=copies, pending=True), dict(user=copies)])
    old = '早' * 20000
    message = '\n'.join((task, old, latest, blockers, checkpoint)) + tail
    tree = {}
    ctx = dict(profile=dict(protocol='anthropic', family='claude'), images=[(b'image', 'image/png')],
               _context_report=dict(protected_steps=True), _compact_limit=14000, _work_budget=6300,
               _step_span=(len(task)+1, len(task)+1+len(old)), _instruction_tail=tail,
               _coverage_probes=dict(probes, private=secret), context_window_tokens=32000)
    with patch.object(ai, 'check_profile'), patch.object(ai, 'chat_messages', return_value='ok') as send:
        start = telemetry.start(ctx)
        engine.turn(chat, message, ROOT, ctx)
        content = send.call_args.args[2][-1]['content'][-1]['text']
        assert content.endswith(tail) and old not in content and '_coverage_probes' not in ctx
        assert 'private' not in str(send.call_args)
        stats = ctx['_prompt_stats']['coverage']
        assert secret not in str(stats)
        stats.update(private=secret, fingerprint=99887766)
        stats['kept']['private'] = 1
        info = telemetry.finish(tree, ctx, start, message, 'ok')['turns'][-1]['coverage']
        assert info['boundary'] == 'api_messages' and info['message_trimmed_chars'] > 0
        assert info['expected_count'] == info['assembled_count'] == info['kept_count'] == 5
        assert info['assembled'] == info['kept'] == dict.fromkeys((*probes, 'tail'), 1)
        assert not any(v in str(tree) for v in (secret, 'fingerprint', '99887766', 'private'))

        # 故意把断点放入可裁区。即使历史有原任务，投影也只算投影；尾巴仅在末端命中。
        brief = secret + '投影中引用的原文：' + blockers
        message = brief + '\n' + checkpoint + old + tail + '不是末端'
        ctx.update(_coverage_probes=dict(brief=brief, checkpoint=checkpoint, blockers=blockers),
                   _step_span=(len(brief)+1, len(brief)+1+len(checkpoint+old)))
        start = telemetry.start(ctx)
        engine.turn(chat, message, ROOT, ctx)
        info = telemetry.finish(tree, ctx, start, message, 'ok')['turns'][-1]['coverage']
        assert info['assembled'] == dict(brief=1, checkpoint=1, blockers=0, tail=0)
        assert info['kept'] == dict(brief=1, checkpoint=0, blockers=0, tail=0)

    # 真实客户端不启动：先模拟一次失败再原样重试，计量按轮隔离，流式入口不接收正文探针。
    import subprocess
    chat.update(provider='claude', sid='session', history=[])
    ctx = dict(cancel=object(), _coverage_probes=dict(task=task))
    ok = subprocess.CompletedProcess([], 0, '{"result":"ok"}', '')
    with patch.object(engine, 'command', return_value=['mock']), patch('orchestra.stream.run') as run:
        def stream(*args):
            assert args[3] == task and '_coverage_probes' not in args[-1]
            if run.call_count == 1:
                raise TimeoutError()
            return ok
        run.side_effect = stream
        for i in range(2):
            start = telemetry.start(ctx)
            try:
                engine.turn(chat, task, ROOT, ctx)
            except TimeoutError:
                assert not i
            info = telemetry.finish(tree, ctx, start, task, '', failed=not i)['turns'][-1]['coverage']
            assert info['boundary'] == 'cli_stdin' and info['failed'] == int(not i)
            assert info['kept'] == {'task': 1}

    # Windows 命令行二次节选发生在 _prompt 之后，以交给适配器的文本为准。
    step = json.dumps(['read_file', {}, '阅' * 40000], ensure_ascii=False)
    message = '\n'.join((task, step, checkpoint)) + tail
    chat.update(provider='agy', history=[dict(user='背景' * 1200)])
    ctx = dict(profile=dict(protocol='cli'), authorized_cli='agy.exe', step_text=step, _instruction_tail=tail,
               _coverage_probes=dict(task=task, checkpoint=checkpoint, latest=step), context_window_tokens=160000)
    with patch.object(engine.sys, 'platform', 'win32'), patch.object(engine, '_agy_capabilities', return_value={}), \
            patch.object(ai, 'check_profile'), patch.object(ai, 'chat_messages', return_value='ok') as send:
        start = telemetry.start(ctx)
        engine.turn(chat, message, ROOT, ctx)
        assert step not in send.call_args.args[2][-1]['content']
        info = telemetry.finish(tree, ctx, start, message, 'ok')['turns'][-1]['coverage']
        assert info['boundary'] == 'agy_messages' and info['agy_trimmed_chars'] > 0
        assert info['assembled_count'] == 4 and info['kept'] == dict(task=1, checkpoint=1, latest=0, tail=1)
    for _ in range(24):
        ctx['_context_report'] = dict(window=160000)
        telemetry.finish(tree, ctx, telemetry.start(ctx), '', '')
    turns = tree['diagnostics']['turns']
    assert len(turns) == 24 and all('coverage' not in row for row in turns)
    print('组装、二次裁剪、API/CLI 宿主边界覆盖与诊断隔离 OK')


def check_context():
    old = dict(user='旧记录', answer='保留一次')
    history = [old] * 5000 + [dict(user='长' * 6000), dict(user='通知', pending=True),
                              dict(user='审批', confirmation=True), dict(user='新记录', answer='含"引号\n')]
    chat = dict(provider='api', agent=False, memory='偏好', history=history, sid='忽略')
    ctx = dict(profile=dict(protocol='openai', family='chatgpt'), tools={'read_file': 'path'},
               policy='auto', info={'criterion': '验收条件'}, notes='偏好', context_window_tokens=4000)
    message = '原始要求\n["read_file",{},"工具回执"]\n主管决定：不允许写入'
    begin = time.monotonic()
    with patch.object(ai, 'check_profile'), patch.object(ai, 'chat_messages', return_value='ok') as send:
        engine.turn(chat, message, ROOT, ctx)
        prompt = ctx['meter_prompt']
        assert send.call_args.kwargs['cache'] and '_native_adapter' in send.call_args.args[0]
        assert prompt.count('保留一次') == 1 and prompt.endswith(message) and '新记录' in prompt
        assert ctx['_prompt_stats']['dedup_chars'] > 0 and ctx['_prompt_stats']['trimmed_chars'] >= 6000
        assert metering.estimate(prompt) <= 3000 and len(history) == 5004
        assert all(k in prompt for k in ('通知', '审批', '验收条件')) and not ctx['_prompt_stats']['resume']
        assert json.loads(prompt.split('仅作背景：\n')[1].split('\n')[0])[-1][-1] == '含"引号\n'
        for protocol, family in [('anthropic', 'claude'), ('gemini', 'gemini'), ('openai', 'other')]:
            ctx.update(profile=dict(protocol=protocol, family=family), context_window_tokens=8)
            engine.turn(chat, message, ROOT, ctx)
            msgs = send.call_args.args[2]
            assert len(msgs) == (2 if protocol == 'anthropic' else 1)
            assert send.call_args.kwargs['cache'] == (protocol != 'gemini')
            assert msgs[-1]['content'].endswith(message) and '通知' in msgs[-1]['content'] and '审批' in msgs[-1]['content']
    print(f'5004 条历史 × 4 轮组装：{time.monotonic()-begin:.3f}s')
    assert engine._session(dict(chat, provider='codex'), {}) == '忽略'
    assert not engine._session(dict(chat, provider='agy'), {'store': {'room': {'id':'old','sig':'stale'}}})
    step = json.dumps(['read_file', {'path': 'a.py'}, '开头' + '文' * 40000 + '结尾'], ensure_ascii=False)
    steps = '拒绝审批\n' + step
    result = engine._agy_prompt('agy', '任务\n' + steps + '\n插话', steps, '')
    assert '拒绝审批' in result and result.endswith('插话') and json.loads(result.splitlines()[-2])[2].endswith('结尾')


if __name__ == '__main__':
    check_metrics()
    check_native_diagnostics()
    check_cache_diagnostics()
    check_agy_usage()
    check_coverage()
    check_context()
    print('Orchestra telemetry OK')
