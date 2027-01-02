"""P67：模拟服务商回执、真实账本并发写入、CLI 恢复和历史异常窗口回放。"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import tempstore
import ai_assist as ai
from ai_assist import ai_http, ai_cli, usage_log as log
from comm import comm_maintenance
from orchestra import engine, telemetry


def ledger(root):
    path = str(root / 'stress.jsonl')
    vectors = [dict(prompt_tokens=100, prompt_tokens_details=dict(cached_tokens=80)),
               dict(input_tokens=100, input_tokens_details=dict(cached_tokens=0)),
               dict(input_tokens=10, cache_read_input_tokens=80, cache_creation_input_tokens=10),
               dict(promptTokenCount=100, cachedContentTokenCount=0),
               dict(prompt_tokens=100, prompt_cache_hit_tokens=80),
               dict(input_tokens=100, cached_input_tokens=0), dict(input_tokens=100),
               dict(input_tokens=100, cached_tokens=-1), {}, None]

    def insert(worker):
        for n in range(worker, 10000, 8):
            assert log.record_entry(task='模拟', origin='orchestra' if n % 2 else 'oit',
                                    module='practice' if n % 4 else 'memory', protocol='test',
                                    model='模拟', effort='', outcome='成功', elapsed_ms=n % 50,
                                    trace=dict(call_id=str(n), request_id=str(n), attempt_id=str(n)),
                                    usage=vectors[n % 10], path=path)

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(insert, range(8)))
    s = log.summary(path=path, days=0, study_hours=0)
    assert s['total']['calls'] == s['request_count'] == s['attempt_count'] == 10000
    assert s['hit_rate'] == 40.0 and s['coverage'] == 75.0
    assert s['by_origin']['oit']['calls'] == s['by_origin']['orchestra']['calls'] == 5000
    assert s['by_module']['practice']['calls'] == s['by_module']['memory']['calls'] == 2500
    assert telemetry.cache_counts(s['entries']) == dict(measured=800000, covered=600000, hits=240000,
                                                       zero=3000, positive=3000, missing=2000, unmetered=2000)


def api(root):
    log.set_path(str(root / 'requests.jsonl'))
    profile = dict(protocol='openai', provider='custom', model='m', family='chatgpt', api_key='local',
                   base_url='https://example.invalid/v1', _module='comm')
    msgs = [dict(role='user', content='查询')]
    used = []

    def reply(text, n, reason='stop'):
        return dict(choices=[dict(message=dict(content=text), finish_reason=reason)], usage=dict(prompt_tokens=n))

    search = reply('', 20)
    search['choices'][0]['message']['tool_calls'] = [dict(id='t', type='function',
        function=dict(name='oit_search', arguments=json.dumps(dict(query='测试'))))]
    response = dict(output=[dict(type='message', content=[dict(type='output_text', text='模拟结果')])],
                    usage=dict(input_tokens=1000, input_tokens_details=dict(cached_tokens=800)))
    with patch.object(ai_http, 'web_mode', return_value='responses'), \
            patch.object(ai_http, '_send', side_effect=[search, response, reply('截断', 40, 'length'), reply('好', 50)]):
        ai.chat_messages(profile, '规则', msgs, tools=True, web=True, max_tokens=2048,
                         on_usage=lambda *pair: used.append(pair))
    assert used == [(20, None), (1000, 800), (40, None), (50, None)], used
    s = log.summary(study_hours=0)
    assert (s['duration_count'], s['request_count'], s['attempt_count']) == (1, 3, 4)
    assert s['total']['input_tokens'] == 1110 and s['hit_rate'] == 80
    assert all(r['module'] == 'comm' for r in s['entries'])
    assert s['entries'][-1]['is_retry']

    class Stream(io.BytesIO):
        headers = {'Content-Type': 'text/event-stream'}

    for complete in (True, False):
        raw = b'data: {"choices":[{"delta":{"content":"ok"}}]}\n\ndata: {"choices":[],"usage":{"prompt_tokens":17}}\n\n'
        if complete:
            raw += b'data: [DONE]\n\n'
        try:
            ai.chat_messages(profile, '规则', msgs, on_delta=lambda s: None,
                             opener=lambda *a, **k: Stream(raw), on_usage=lambda *pair: used.append(pair))
            assert complete
        except ai.AIError:
            assert not complete
        assert used[-1] == (17, None)
    assert log.summary(study_hours=0)['total']['input_tokens'] == 1144


def cli(root):
    log.set_path(str(root / 'cli.jsonl'))
    profile = dict(provider='claude_code', protocol='cli', command='claude', _module='comm', _is_bg=True)
    store = {}
    result = json.dumps(dict(session_id='test-id', result='好', usage=dict(input_tokens=50, output_tokens=2)))
    proc = subprocess.CompletedProcess([], 0, result, '')
    with patch.object(ai_cli, 'command_path', return_value='mock'), patch.object(ai_cli, 'capabilities', return_value={}), \
            patch.object(ai_cli, '_run_cli', return_value=proc) as run:
        for i in range(200):
            if i % 2:
                store = json.loads(json.dumps(store))
            ai_cli.chat_messages(profile, '规则', [dict(role='user', content=f'主动或追发{i}')], session_store=store)
            assert ('--resume' in run.call_args.args[0]) == bool(i)
    with patch.object(engine, 'command', return_value=['mock']), patch.object(engine, '_run_cli', return_value=proc):
        chat = dict(provider='claude', id='0'*24, agent=False, memory='', history=[])
        engine.turn(chat, '测试', root, dict(profile=profile, policy='silent', tools={}, info={}, notes=''))
    s = log.summary(study_hours=0)
    assert s['by_origin']['orchestra']['calls'] == 1 and s['by_origin']['oit']['calls'] == 200
    assert s['total']['input_tokens'] == 201*50 and s['duration_count'] == 201
    assert 'test-id' not in (root / 'cli.jsonl').read_text('utf8')


def replay():
    # 只有汇总信息，不能推断另外五次的具体输入、时间点、计量覆盖或服务商响应。
    start = datetime(2026, 12, 23)
    assert 215609 - 9 * 16021 == 71420
    for active in (False, True):
        cfg = dict(mem_auto='旧记忆？', mem_live='旧事件', mem_live_ts=int(start.timestamp()*1000) if active else 1)
        calls = 0
        for i in range(14):
            now = start + timedelta(minutes=367*i/13)
            plan = comm_maintenance.dream_work(cfg, [], now)
            if plan:
                calls += 1
                cfg['dream_state'] = dict(plan[1], day=now.date().isoformat(), status='reserved')
            cfg = json.loads(json.dumps(cfg))
        assert calls == int(active)


if __name__ == '__main__':
    tempstore.session('ai_p67')
    with tempfile.TemporaryDirectory() as tmp, patch.object(ai_http._OPENER, 'open', side_effect=AssertionError('禁止联网')):
        try:
            replay()
            api(Path(tmp))
            cli(Path(tmp))
            ledger(Path(tmp))
        finally:
            log.set_path(None)
    print('P67 回放 14 次、工具轮次与截断、200 轮后台对话、100 次恢复、10000 条并发账本 OK')
