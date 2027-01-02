"""P62：模拟时钟验证模型入口、发送尝试、首字和完整调用分别计时。"""
import io
import json
from pathlib import Path
import subprocess
import sys
import time
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import tempstore
import ai_assist as ai
from ai_assist import ai_cli, ai_http, usage_log as log


def main():
    tempstore.session('ai-p62')
    path = Path(tempstore.mkdtemp('misc'))/'trace.jsonl'
    log.set_path(str(path))
    clock = [100.0]
    usage = []
    msgs = [dict(role='user', content='不会记录的内容')]

    def advance(ms):
        clock[0] += ms/1000

    def probe(_):
        advance(250)
        return {}

    def run(args, **kw):
        advance(10)
        kw['_cli_timing']['spawned'] = clock[0]
        advance(40)
        raw = '{"type":"item.completed","item":{"type":"agent_message","text":"好"}}\n' \
              '{"type":"turn.completed","usage":{"input_tokens":1000,"output_tokens":2}}'
        return subprocess.CompletedProcess(args, 0, raw)

    profile = dict(provider='codex', command='codex', protocol='cli', model='demo')
    with patch.object(time, 'monotonic', lambda: clock[0]), patch.object(ai_cli, 'command_path', return_value='mock'), \
            patch.object(ai_cli, 'capabilities', probe), patch.object(ai_cli, '_run_cli', run):
        assert ai.chat_messages(profile, '系统', msgs, on_usage=lambda *u: usage.append(u)) == '好'
        assert usage == [(1000, None)]
        row, = log.read_entries()
        assert row['probe_ms'] == row['prepare_ms'] == 250 and row['spawn_ms'] == 10
        assert abs(row['elapsed_ms'] - 300) <= 1 and row['send_ms'] == 50
        assert 'first_ms' not in row and '_call_trace' not in profile
        with patch.object(ai_cli, '_run_cli', side_effect=subprocess.TimeoutExpired('mock', 20)):
            try:
                ai.chat_messages(profile, '系统', msgs)
                raise AssertionError('应超时')
            except ai.AIError:
                pass
        assert log.read_entries()[-1]['elapsed_ms'] == 250
        assert log.summary()['duration_ms'] == 550

    # 走真实帮助缓存，只有首次读取帮助；两次都使用离线进程替身。
    def cli_run(args, **kw):
        if '--help' in args:
            return subprocess.CompletedProcess(args, 0, '--model')
        return run(args, **kw)

    with patch.object(time, 'monotonic', lambda: clock[0]), patch.object(ai_cli, 'command_path', return_value='mock'),             patch.dict(ai_cli._HELP, {}, clear=True), patch.object(ai_cli, '_run_cli', side_effect=cli_run) as runner:
        for hit in (False, True):
            assert ai.chat_messages(profile, '系统', msgs) == '好'
            assert log.read_entries()[-1]['probe_cached'] is hit
        assert runner.call_count == 3

    api = dict(provider='custom', model='gpt-5.3', protocol='openai', family='chatgpt', api_key='secret-test',
               base_url='https://example.invalid/v1', effort='xhigh', _origin='orchestra')
    attempts = []

    def send(*args):
        advance(80)
        attempts.append(args[1])
        if len(attempts) <= 2:
            raise ai.AIError('http', '服务商返回 400: unsupported reasoning_effort')
        return dict(choices=[dict(message=dict(content='ok'))], usage=dict(prompt_tokens=10))

    with patch.object(time, 'monotonic', lambda: clock[0]), patch.object(ai_http, '_send', send):
        assert ai.chat_messages(api, '系统', msgs) == 'ok'
        rows = log.read_entries()[-3:]
        assert len({r['attempt_id'] for r in rows}) == 3
        assert len({r['request_id'] for r in rows}) == len({r['call_id'] for r in rows}) == 1
        assert all(r['origin'] == 'orchestra' and r['send_ms'] == 80 for r in rows)
        assert log.summary(origin='orchestra')['duration_ms'] == 240

    class Stream(io.BytesIO):
        headers = {'Content-Type': 'text/event-stream'}

        def readline(self, *args):
            advance(50)
            return super().readline(*args)

    def opening(*args, **kwargs):
        advance(150)
        chunk = json.dumps(dict(choices=[dict(delta=dict(content='ok'))]))
        return Stream(('data: '+chunk+'\n\ndata: [DONE]\n\n').encode())

    with patch.object(time, 'monotonic', lambda: clock[0]):
        assert ai.chat_messages(dict(api, model='stream'), '系统', msgs, opener=opening, on_delta=lambda s: None) == 'ok'
        final = log.read_entries()[-1]
        assert 150 <= final['first_ms'] <= final['send_ms']
        assert final['generation_ms'] + final['first_ms'] == final['send_ms']
    with patch.object(ai_http, '_send', return_value=dict(error='异常', usage=dict(input_tokens=13))):
        try:
            ai.chat_messages(api, '系统', msgs)
            raise AssertionError('应失败')
        except ai.AIError:
            pass
        failed = log.read_entries()[-1]
        assert failed['input_tokens'] == 13 and failed['outcome'] == '失败'
    text = path.read_text('utf8')
    assert 'secret-test' not in text and '不会记录的内容' not in text
    log.set_path(None)
    print('AI P62 OK')


if __name__ == '__main__':
    main()
