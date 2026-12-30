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
            assert metering.measure(ctx, '', answer, {})[:2] == expected
            assert ctx['usage_events'] == [ctx['usage']]
            ctx['store'] = json.loads(json.dumps(ctx['store']))
    # 缓存属于输入；多条事件或缺项不推断差分，更不能沿用更早的累计值。
    old = dict(id='a', agy_totals=[1000, 200, 300])
    current = dict(id='a')
    raw = dict(input_tokens=1600, output_tokens=280, input_tokens_details=dict(cached_tokens=700))
    events = [raw]
    metering.reconcile_agy_usage(old, current, events)
    assert metering.measure(dict(usage_events=events), '', '', {})[:3] == (600, 80, 400)
    assert raw['input_tokens'] == 1600 and current['agy_totals'] == [1600, 280, 700]
    for events in ([raw, raw], [dict(output_tokens=290)], []):
        untouched = list(events)
        dest = dict(current)
        metering.reconcile_agy_usage(current, dest, events)
        assert events == untouched and 'agy_totals' not in dest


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
            assert send.call_args.kwargs['cache'] == (protocol == 'anthropic')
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
    check_agy_usage()
    check_context()
    print('Orchestra telemetry OK')
