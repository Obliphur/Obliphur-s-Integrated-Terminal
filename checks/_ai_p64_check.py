"""P64：同一中转的模型隔离、静态前缀、临时能力回退和后台单发。"""
import io
import json
from pathlib import Path
import sys
import time
import urllib.error
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ai_assist import AIError, ai_http as http, ai_tools, chat_messages, request_policy as policy
from comm.comm_util import cache_layout


def main():
    a = dict(protocol='openai', model='A', provider='custom', config_id='a', family='chatgpt',
             base_url='https://example.invalid/v1', api_key='test')
    messages = [dict(role='user', content='问题')]
    bodies = []
    clock = [100.0]
    ok = dict(choices=[dict(message=dict(content='好'))])
    error = AIError('http', '服务商返回 400: unsupported prompt_cache_key')

    def send(profile, body, *args):
        bodies.append(body)
        if len(bodies) == 1:
            raise error
        return ok

    def ask(p, **kw):
        return chat_messages(p, '规则', messages, cache=True, **kw)

    with patch.object(time, 'monotonic', lambda: clock[0]), patch.object(http, '_send', send):
        ask(a)
        ask(a, tools=True)
        ask(dict(a, model='B'))
        ask(dict(a, config_id='b'))
        ask(dict(a, cache_mode='off'))
        clock[0] += 601
        ask(a)
        assert ['prompt_cache_key' in b for b in bodies] == [True, False, False, True, True, False, True]
        assert 'tools' in bodies[2]
    for failure in (AIError('network', '超时'), AIError('http', '服务商返回 500: unsupported prompt_cache_key'),
                    AIError('http', '服务商返回 400: invalid prompt_cache_key quota'),
                    AIError('http', '服务商返回 400: invalid stream context_length_exceeded')):
        for sequence in ([failure], [error, failure]):
            with patch.object(http, '_send', side_effect=sequence) as mock:
                try:
                    ask(a)
                    raise AssertionError('应失败')
                except AIError:
                    pass
                assert mock.call_count == len(sequence)
                assert policy.scope(a, http.endpoint(a)) not in http.CACHE_REJECT

    for family, protocol in [('claude', 'anthropic'), ('chatgpt', 'openai'), ('deepseek', 'openai'), ('gemini', 'gemini')]:
        p = dict(a, family=family, protocol=protocol)
        prefixes = set()
        for n in range(100):
            system, msgs = cache_layout(p, '人设与规则'*128, f'当前时间：{n}', [dict(messages[0])])
            body = http._build_body(p, system, msgs, 2048, .2, True)
            ai_tools.apply_body(body, protocol, msgs, False)
            if protocol == 'openai':
                prefix = body['messages'][0]
            else:
                prefix = body['system'] if protocol == 'anthropic' else body['systemInstruction']
            prefixes.add(json.dumps([prefix, body.get('prompt_cache_key'), body['tools']], ensure_ascii=False))
        assert len(prefixes) == 1 and '当前时间' not in next(iter(prefixes))
    assert not policy.cache_enabled(dict(a, protocol='anthropic', _module='memory'), True)
    assert policy.cache_enabled(dict(a, _module='memory'), True)

    # 一旦发出，服务商参数拒绝、输出截断和 TLS 断开也不能让后台任务发第二次。
    single = dict(a, _single_generation=True, _module='memory')
    for reply in (error, dict(choices=[dict(finish_reason='length')], usage=dict(prompt_tokens=100))):
        with patch.object(http, '_send', side_effect=[reply]) as mock:
            try:
                ask(single, tools=True, web=True)
                raise AssertionError('应失败')
            except AIError:
                pass
            assert mock.call_count == 1 and 'tools' not in mock.call_args.args[1]
    with patch.object(http._OPENER, 'open', side_effect=urllib.error.URLError('SSLEOFError')) as mock:
        try:
            ask(single)
            raise AssertionError('应失败')
        except AIError:
            pass
        assert mock.call_count == 1

    class Stream(io.BytesIO):
        headers = {'Content-Type': 'text/event-stream'}

    sent = []

    def opening(req, **kw):
        sent.append(json.loads(req.data))
        if len(sent) == 1:
            raise urllib.error.HTTPError(req.full_url, 400, '', {}, io.BytesIO(b'{"error":{"message":"unsupported stream_options"}}'))
        return Stream(b'data: {"choices":[{"delta":{"content":"ok"}}]}\n\ndata: [DONE]\n\n')

    for p in (a, a, dict(a, model='B')):
        assert ask(p, on_delta=lambda s: None, opener=opening) == 'ok'
    assert ['stream_options' in b for b in sent] == [True, False, False, True]
    policy.reset_capabilities('a')
    assert policy.scope(a, http.endpoint(a)) not in http.STREAM_OPTS_REJECT
    print('AI P64 OK')


if __name__ == '__main__':
    main()
