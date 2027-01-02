"""P61：多协议缓存覆盖、实时回调和账本一致性；只使用离线样本。"""
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import tempstore

tempstore.session('ai_p61_check')
from ai_assist import usage_log as log, usage_of, request_policy


def main():
    samples = [
        dict(prompt_tokens=1000, prompt_tokens_details=dict(cached_tokens=800), completion_tokens=40),
        dict(input_tokens=1000, input_tokens_details=dict(cached_tokens=800), output_tokens=40),
        dict(input_tokens=150, cache_read_input_tokens=800, cache_creation_input_tokens=50, output_tokens=40),
        dict(promptTokenCount=1000, cachedContentTokenCount=800, candidatesTokenCount=30, thoughtsTokenCount=10),
        dict(prompt_tokens=1000, prompt_cache_hit_tokens=800, completion_tokens=40),
        dict(input_tokens=1000, cached_input_tokens=800, output_tokens=40),
        dict(input_tokens=1000, cached_tokens=800, cache_read_tokens=4000, thinking_tokens=10, output_tokens=40),
    ]
    for usage in samples:
        p = log.parse_usage(usage)
        key = 'usageMetadata' if 'promptTokenCount' in usage else 'usage'
        observed = []
        request_policy.measure({'_on_usage': lambda *pair: observed.append(pair)}, usage)
        assert observed == [(1000, 800)] and usage_of({key: usage}) == log.usage_pair(p) == observed[0]
        assert p['output_tokens'] == 40 and p['usage_mode'] == 'single'
        assert p['usage_reported'] is True and p['cache_reported'] is True and p['estimated'] is False
    assert log.usage_pair({'usage': samples[1]}) == (1000, 800)
    assert log.usage_pair({'usageMetadata': samples[3]}) == (1000, 800)
    assert log.usage_pair({'input_tokens': 0, 'cached_tokens': 0}) == (0, 0)
    assert log.usage_pair({'input_tokens': 80, 'cache_read_tokens': 100}) == (80, None)
    assert log.usage_pair({'output_tokens': 8}) == (None, None)
    assert log.usage_pair({'input_tokens': 40, 'cache_read_input_tokens': -1}) == (None, None)
    assert log.usage_pair({'input_tokens': 40, 'cache_creation_input_tokens': 2**63-1}) == (None, None)
    assert log.usage_pair({'prompt_tokens': 40, 'prompt_cache_hit_tokens': 0,
                           'prompt_tokens_details': {'cached_tokens': 30}}) == (40, 0)
    assert log.usage_pair({'input_tokens': 120, 'estimated': True}) == (None, None)
    for value in (None, {}, {'usage': None}, {'prompt_tokens': True}, {'input_tokens': -2}):
        assert log.usage_pair(value) == (None, None)
    for value in ('0', -1, None, False, 1001, 0.0, float('inf'), float('nan')):
        assert log.usage_pair(dict(input_tokens=1000, input_tokens_details={'cached_tokens': value})) == (1000, None)
    zero = dict(input_tokens=1000, input_tokens_details=dict(cached_tokens=0))
    missing = dict(input_tokens=8000)
    events = [samples[1], zero, missing, None]
    expected = dict(measured=10000, covered=2000, hits=800, missing=1, zero=1, positive=1, unmetered=1)
    assert log.cache_counts(events) == expected
    with tempfile.TemporaryDirectory() as td:
        path = str(Path(td) / 'ledger.jsonl')
        for usage in events:
            assert log.record_entry(task='日常沟通', protocol='cli', model='模拟', outcome='成功', effort='',
                                    elapsed_ms=1, usage=usage, path=path)
        info = log.summary(path=path, origin='oit')
        assert info['hit_rate'] == 40 and info['coverage'] == 20
        assert log.cache_counts(info['entries']) == expected
        report = log.format_report(path=path)
        assert '40.0%' in report and '20.0%' in report and '缓 未提供' in report
        legacy = dict(input_tokens=120, cached_tokens=0, usage_version=3, event_type='call')
        with open(path, 'a', encoding='utf-8') as f:
            f.write(json.dumps(legacy) + '\n')
        before = Path(path).read_bytes()
        old = log.summary(path=path, days=0, origin='unknown')
        assert old['hit_rate'] is None and old['coverage'] == 0 and old['total']['missing'] == 1
        assert Path(path).read_bytes() == before

    # AGY 先缺失后恢复，不能用上一次已知值跨越多个窗口推定单次命中。
    prev = None
    for i, hits, expected_hits in [(100, 50, 50), (200, None, None), (300, 75, None), (400, 80, 5),
                                   (500, 20, None), (600, 20, 0), (100, 10, 10)]:
        now = dict(id='同一会话')
        usage = dict(input_tokens=i, output_tokens=i // 10)
        if hits is not None:
            usage['cached_tokens'] = hits
        delta = log.agy_usage(prev, now, usage)
        assert log.usage_pair(delta) == (100, expected_hits), delta
        assert log.parse_usage(delta)['usage_mode'] == 'delta'
        assert log.agy_usage(prev, now, delta) is delta
        prev = json.loads(json.dumps(now))
    print('P61 usage OK')


if __name__ == '__main__':
    main()
