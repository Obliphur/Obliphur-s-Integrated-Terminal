"""P63：混合来源去重、全局软预算、完整耗时事件与分区清空。"""
import json
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import tempstore

tempstore.session('ai_p63_check')
from ai_assist import usage_log as log
from pages import ai_dialogs, web_modal


def main():
    with tempfile.TemporaryDirectory() as td:
        path = str(Path(td) / 'ledger.jsonl')
        log.save_settings(dict(daily_token_budget=5000), path=path)
        kwargs = dict(model='模拟', protocol='openai', outcome='成功', elapsed_ms=20, effort='',
                      usage=dict(input_tokens=100, output_tokens=10), path=path)
        # 不靠任务名或粗略时间匹配：相同任务、模型、用量也可属于不同来源。
        trace = dict(call_id='c', request_id='r', attempt_id='a', send_ms=10, tool_ms=False,
                     body='不应进入日志', first_ms=-1)
        for n in range(54):
            assert log.record_entry(task='日常沟通', origin='orchestra', trace=dict(trace, call_id=str(n)), **kwargs)
        assert log.record_entry(task='日常沟通', origin='orchestra', trace=dict(trace, call_id='0'), **kwargs)
        assert log.summary(path=path, origin='oit')['total']['calls'] == 0
        assert log.summary(path=path, origin='orchestra')['total']['calls'] == 54
        assert log.summary(path=path, origin='all')['total']['calls'] == 54
        for module in ('comm', 'memory', 'course', 'practice'):
            assert log.record_entry(task='模拟', module=module, trace=dict(trace, request_id=module),
                                    is_retry=module == 'practice', **kwargs)
        day = datetime.now().date().isoformat()
        duration = dict(event_type='duration', origin='oit', call_id='c', day=day, elapsed_ms=250, module='comm')
        with open(path, 'a', encoding='utf-8') as f:
            for row in (duration, duration, dict(day=day, task='未知旧数据', cached_tokens=0, input_tokens=10),
                        dict(day=day, event_type='未来事件', input_tokens=10000)):
                f.write(json.dumps(row) + '\n')
            f.write('损坏行\n')
        s = log.summary(path=path, origin='oit')
        assert s['duration_count'] == 1 and s['avg_duration_ms'] == 250 and s['total']['elapsed_ms'] == 80
        assert s['total']['calls'] == 4 and s['retry_failed']['calls'] == 1 and s['background']['calls'] == 1
        assert s['warnings'] and '全局' in s['warnings'][0]
        assert all(r['send_ms'] == 10 and 'first_ms' not in r and 'tool_ms' not in r for r in s['entries'])
        assert '不应进入日志' not in Path(path).read_text('utf-8')
        for category, count in (('course', 2), ('comm', 2), ('teaching', 1), ('practice', 1), ('memory', 1),
                                ('background', 1)):
            assert log.summary(path=path, origin='oit', category=category)['total']['calls'] == count
        # 已有用量弹窗默认 OIT；切换到全局视图才显示未归属数据。
        with patch.object(log, '_override_path', path), patch.object(web_modal, 'open_custom_window') as modal:
            ai_dialogs._open_usage_log()
            action = modal.call_args.kwargs['handle_action']
            own = action({'type': 'report'}, {})['text']
            assert '来源：OIT' in own and '未知旧数据' not in own
            assert '未知旧数据' in action({'type': 'report', 'origin': 'all'}, {})['text']
        assert log.summary(path=path, origin='unknown')['total']['calls'] == 1
        assert log.summary(path=path, origin='all')['total']['calls'] == 59
        assert not log.clear(path, origin='错误来源')
        assert log.clear(path, origin='oit', category='practice')
        assert log.summary(path=path, origin='oit', category='course')['total']['calls'] == 1
        assert log.clear(path, origin='orchestra')
        assert log.summary(path=path, origin='all')['total']['calls'] == 4
        assert log.clear(path, origin='oit')
        assert log.summary(path=path, origin='all')['total']['calls'] == 1
        assert '损坏行' in Path(path).read_text('utf-8')
        assert log.clear(path) and not Path(path).exists()
    print('P63 ledger OK')


if __name__ == '__main__':
    main()
