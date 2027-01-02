"""P66：离线 CLI 会话分支、课程与独立检验回放。"""
import json
import os
import subprocess
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tempstore
from ai_assist import ai_cli, usage_log, AIError
from course.course_ai import CourseAIStore
from comm import Comm
from comm.comm_util import cache_layout


tempstore.session('ai_p66_check')
PROFILE = dict(config_id='local', model='m', protocol='cli', kind='cli', command='claude')


def check_teacher_entry():
    """通过真实网页教师入口及兼容转发器确认题号和检验隔离标志。"""
    from pages.course_page import CoursePage
    from threading import Lock
    from types import SimpleNamespace
    from unittest.mock import Mock

    exercise = dict(id='ex-a', effective_mode='test')
    bank = SimpleNamespace(_lock=Lock(), _state={'exercises': {'unit': exercise}})
    ask = Mock(return_value={'reply': '收到'})
    page = SimpleNamespace(
        registry={}, ai_store=SimpleNamespace(ask_teacher=ask),
        store=SimpleNamespace(adaptive_teaching_enabled=lambda: False),
        _practice_store=lambda _: bank, _ai_profile=lambda _: PROFILE,
        _teacher_jobs_lock=Lock(), _teacher_jobs={}, _web_server=None,
        _build_learner_summary=lambda _: '', _prune_jobs=CoursePage._prune_jobs,
        _call_compat=CoursePage._call_compat,
    )
    with patch('pages.course_page.handlers_ai.threading.Thread',
               side_effect=lambda target, **_: SimpleNamespace(start=target)):
        for mode, converted, independent in [('test', False, True), ('review', False, True),
                                               ('test', True, False), ('practice', False, False)]:
            exercise.update(effective_mode=mode, converted_to_practice=converted)
            job = CoursePage._handle_ai_action(page, 'ai_teacher_ask', dict(
                course='physics', unit='unit', prompt='作答', exercise_id='ex-a', practice_mode=True))
            result = page._teacher_jobs[job['job_id']]
            assert result['status'] == 'done', result
            assert ask.call_args.kwargs['exercise_id'] == 'ex-a'
            assert ask.call_args.kwargs['independent_test'] is independent


def main():
    check_teacher_entry()
    calls = []
    reasons = []

    def run(args, **kw):
        sid = args[args.index('--resume') + 1] if '--resume' in args else f'new-{len(calls)}'
        calls.append((sid, kw.get('input', '') or str(args)))
        return subprocess.CompletedProcess(args, 0, json.dumps(dict(session_id=sid, result='答案')), '')

    with tempfile.TemporaryDirectory() as root, patch.object(ai_cli, 'command_path', return_value='mock'), \
            patch.object(ai_cli, 'capabilities', return_value={}), patch.object(ai_cli, '_run_cli', side_effect=run) as cli, \
            patch.object(usage_log, 'record_entry', side_effect=lambda **k: reasons.append(k['context_reason'])):
        t = CourseAIStore(root)
        t._state['context']['auto_compress'] = False
        with patch.object(t, 'resolve_role_profile', return_value=PROFILE), patch.object(t, '_save'):
            def ask(q, course='physics', **kw):
                return t.ask_teacher(course=course, course_label=course, prompt=q, unit='A', **kw)

            first = {}
            for i in range(300):
                c = ('physics', 'biology', 'chemistry')[i % 3]
                ask(str(i), c, learner_summary=f'当前进度 {i}')
                assert calls[-1][0] == first.setdefault(c, calls[-1][0]), (i, reasons[-1])
            assert len(set(first.values())) == 3
            # 同一学科重启后继续，切换配置或压缩后不跨越旧边界。
            t._state = t._normalize(json.loads(json.dumps(t._state)))
            ask('恢复教学')
            assert calls[-1][0] == first['physics']
            with patch.dict(PROFILE, provider='other'):
                ask('配置变化')
                assert reasons[-1] == 'profile_changed'
            t._course_ctx('physics')['summary_through_id'] = 299
            ask('压缩后教学')
            assert reasons[-1] == 'compressed'
            opts = dict(practice_axes=[20, 30], review_mode='auto')
            for n in range(100):
                stem = f'【当前题目】\n题干{n}\n\n【学生提问/作答】\n求提示'
                ask(stem, exercise_id=str(n), **opts)
                sid = calls[-1][0]
                assert reasons[-1] in ('new_session', 'compressed')
                for j in range(5):
                    ask(f'追问{j}', exercise_id=str(n), **opts)
                    assert calls[-1][0] == sid, reasons[-1]
            assert len(t._state['cli_sessions']) <= 40
            assert '题干99' not in json.dumps(t._state['cli_sessions'], ensure_ascii=False)
            ask('独立交卷', exercise_id='99', independent_test=True, **opts)
            assert reasons[-1] == 'isolated' and '追问4' not in calls[-1][1] and '题干99' in calls[-1][1]

        class Chat:
            pid = ''
            messages = []
            cfg = {}
            class ai:
                config_for = staticmethod(lambda _: 'local')
                profile = staticmethod(lambda _: PROFILE)
            def persona_name(self):
                return ''

        chat = Chat()

        def turn(i, reset=False):
            chat.messages.append(dict(role='me', uid=str(i), text=str(i)))
            p = Comm.profile(chat)
            assert p['_module'] == 'comm'
            p['_session_reset'] = reset
            system, messages = cache_layout(p, '系统', f'\n当前状态{i}', [dict(role='user', content=str(i))])
            result = ai_cli.chat_messages(p, system, messages, session_store=p['_session_store'],
                                          session_key=p['_session_key'])
            assert f'当前状态{i}' in calls[-1][1]
            chat.messages.append(dict(role='ai', text=result))

        for i in range(500):
            turn(i)
            assert reasons[-1] == ('new_session' if not i else 'reused'), (i, reasons[-1])
        chat.messages.pop()
        turn(501)
        assert reasons[-1] == 'history_changed'
        chat.messages[-2]['text'] = '修改后的消息'
        turn(502)
        assert reasons[-1] == 'history_changed'
        turn(503, reset=True)
        assert reasons[-1] == 'branch_changed'
        next(iter(chat.cfg['cli_sessions'].values()))['updated'] = 1
        turn(504)
        assert reasons[-1] == 'expired'
        cli.side_effect = lambda *a, **kw: subprocess.CompletedProcess([], 1, '', '失败')
        try:
            turn(505)
        except AIError:
            pass
        assert reasons[-1] == 'resume_failed' and not chat.cfg['cli_sessions']
        cli.side_effect = run
        chat.messages.clear()
        turn(506)
        assert reasons[-1] == 'new_session'
        # 使用真实对象存取链，验证切换、写盘、重启、同步边界和清空。
        personas = os.path.join(root, 'personas')
        os.mkdir(personas)
        for name in ('甲.txt', '乙.txt'):
            with open(os.path.join(personas, name), 'w', encoding='utf8') as f:
                f.write('测试角色')

        def reopen():
            obj = Comm(root, personas)
            obj.set_persona('甲.txt')
            obj.ai = Chat.ai()
            return obj

        chat = reopen()
        turn(507)
        key, state = next(iter(chat.cfg['cli_sessions'].items()))
        state.update(agy_totals=[100, 20, None], agy_extra={'thinking_tokens': 3}, unknown='不能保存')
        for n, m in enumerate(chat.messages, 1):
            m.update(ts=n, at='2026-12-23T00:00:00', uid=str(m.get('uid') or 'ai'))
        chat.set_persona('乙.txt')
        assert not chat.cfg['cli_sessions']
        chat.set_persona('甲.txt')
        assert chat.cfg['cli_sessions'][key]['id'] == state['id']
        chat.flush()
        chat = reopen()
        saved = chat.cfg['cli_sessions'][key]
        assert saved['agy_totals'] == [100, 20, None] and saved['agy_extra'] == {'thinking_tokens': 3}
        assert 'unknown' not in saved and state['id'] not in json.dumps(chat.sync_doc())
        turn(508)
        assert reasons[-1] == 'reused' and calls[-1][0] == state['id']
        chat.clear()
        chat.flush()
        assert not chat._read_chat(chat.pid)['cli_sessions']
    print('AI P66 OK')


if __name__ == '__main__':
    main()
