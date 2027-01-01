"""离线验证实际发送参数、计量覆盖率和持久化。"""
from pathlib import Path
import json
import shutil
import sqlite3
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import tempstore
from orchestra import board, engine, tasks, telemetry
from ai_assist import ai_http


def request(mode, reject=False, family='other', text='测试'):
    profile = dict(protocol='openai', model='demo', family=family, orchestra_cache=mode,
                   base_url='https://example.invalid/v1', api_key='local-test')
    chat = dict(id='0'*24, provider='api', agent=False, memory='', history=[])
    ctx = dict(profile=profile, policy='silent', notes='', tools={}, info={})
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


def check(root):
    assert request('auto')[0] == [None]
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
    assert diag['cache_counts']['covered'] == 34800 and '不存正文' not in json.dumps(diag, ensure_ascii=False)


if __name__ == '__main__':
    root = Path(tempstore.mkdtemp('misc', prefix='orchestra-p53-'))
    try:
        check(root)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print('Orchestra P53 OK')
