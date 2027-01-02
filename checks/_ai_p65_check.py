# -*- coding: utf-8 -*-
"""P65：真实聊天文件、模拟时钟和模型；不访问网络或正式数据。"""
import json
import sys
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import config
from comm import Comm
from comm.comm_memory import apply_dream_live_removals


def result(c, kind='dream'):
    queue = getattr(c, '_' + kind + '_results')
    end = time.monotonic() + 10
    while not queue:
        assert time.monotonic() < end, kind
        time.sleep(.005)
    return queue.pop(0)


def run(tmp):
    clock = [datetime(2026, 12, 23)]
    calls = []
    answer = ['{"mem_auto":"","remove_live_ids":[]}']
    root = Path(tmp)
    personas = root / 'personas'
    personas.mkdir()
    for name in ('甲', '乙'):
        (personas / f'{name}.txt').write_text('你是测试角色。', encoding='utf-8')

    def fake(profile, system, messages, **kw):
        calls.append((profile, messages[-1]['content'], kw))
        if isinstance(answer[0], Exception):
            raise answer[0]
        return answer[0]

    def load():
        c = Comm(tmp, str(personas), now=lambda: clock[0], chat_fn=fake)
        c.set_persona('甲.txt')
        c._ai_problem = lambda: ''
        c.other_status = lambda: {'kind': 'sleep'}
        c.profile = lambda **kw: {'config_id': 'fake'}
        return c

    def event(c):
        c.cfg.update(mem_live='- [#E1] 新增实时事项' + str(c._ms()), mem_live_ts=c._ms(), mem_ts=c._ms())

    c = load()
    c.cfg.update(mem_live_ts=c._ms() - 7 * 86400_000, mem_auto='- 旧记忆?', mem_live='- [#E1] 多年前的事件')
    # 历史异常窗口：00:00 到 06:07 共 14 次，无新证据、内容不变。
    start = clock[0]
    for i in range(14):
        clock[0] = start + timedelta(minutes=367*i/13)
        assert not c._dream_kick()
    assert not calls and c.cfg['dream_state']['local_day'] == '2026-12-23'
    event(c)
    assert c._dream_kick() and not c._dream_kick()
    res = result(c)
    assert c._read_chat(c.pid)['dream_state']['status'] == 'reserved'
    profile, body, kw = calls[-1]
    assert profile['_module'] == 'memory' and profile['_task'] == 'Dreaming' and profile['_single_generation'] and profile['_is_bg']
    assert kw['cache'] and body.startswith('对方的人设') and body.rfind('当前时间') > body.rfind('近期对话')
    restart = load()
    assert not restart._dream_kick()
    restart.flush()
    c._dream_finish(*res)
    assert c.cfg['dream_state']['status'] == 'unchanged' and c.cfg['dream_day'] == '2026-12-23'
    # 90 天，每日 48 次检查；不因重启、孤立问号、滚动日期或未变化的实时事件产生重复请求。
    c.flush()
    c = load()
    for i in range(90 * 48):
        clock[0] += timedelta(minutes=30)
        assert not c._dream_kick()
    assert len(calls) == 1
    assert c.cfg['dream_state']['local_day'] == clock[0].date().isoformat()

    for text, status in [('{}', 'invalid'), ('{bad', 'invalid'), ('', 'invalid'), (TimeoutError(), 'error'),
                         ('{"no_change":true}', 'unchanged'), ('{"desk_item":null}', 'unchanged')]:
        clock[0] += timedelta(days=1)
        event(c)
        answer[0] = text
        n = len(calls)
        assert c._dream_kick()
        c._dream_finish(*result(c))
        assert c.cfg['dream_state']['status'] == status, c.cfg['dream_state']
        for _ in range(14):
            clock[0] += timedelta(minutes=30)
            assert not c._dream_kick()
        assert len(calls) == n + 1
    # 同日切换对象独立占位，版本冲突不写回。
    c.set_persona('乙.txt')
    event(c)
    answer[0] = '{"mem_auto":"- 错误覆盖"}'
    assert c._dream_kick()
    c.cfg['mem_ts'] += 1
    c._dream_finish(*result(c))
    assert c.cfg['dream_state']['status'] == 'stale' and '错误覆盖' not in c.cfg['mem_auto']
    c.set_persona('甲.txt')
    assert not c._dream_kick()
    # 跨日完成不绕过冷却，留物失败仅本地补交，重复交付不增加第二件。
    clock[0] = (clock[0] + timedelta(days=1)).replace(hour=23, minute=59)
    event(c)
    item = dict(title='便签', content='注意休息')
    answer[0] = json.dumps(dict(desk_item=item))
    assert c._dream_kick()
    res = result(c)
    clock[0] += timedelta(minutes=2)
    with patch.object(c.room_store, 'place_desk_item', side_effect=OSError()):
        c._dream_finish(*res)
    pending = c.cfg['dream_state']['pending']
    assert not c._dream_kick()
    c.flush()
    c = load()
    n = len(calls)
    clock[0] += timedelta(minutes=6)
    c._nightly_local()
    c._apply_dream_extras(pending, c.cfg['dream_day'])
    items = c.room_store.rooms['my_home']['desk_items']
    assert sum(i['title'] == '便签' for i in items) == 1 and len(calls) == n
    # 只有捎话也能生效；重放相同回执不会重复应用。
    clock[0] += timedelta(hours=4)
    event(c)
    answer[0] = '{"teacher_notes":[{"message":"复习"}]}'
    assert c._dream_kick()
    res = result(c)
    with patch('course.course_ai.get_course_ai_store') as store:
        c._dream_finish(*res)
        c._dream_finish(*res)
        assert store.return_value.add_teacher_notes.call_count == 1
    clock[0] += timedelta(days=1)
    event(c)
    assert c._dream_kick()
    res = result(c)
    c.clear()
    c._dream_finish(*res)
    assert not c.cfg['dream_day'] and not c.cfg['dream_notes'] and not c.cfg['dream_state'].get('ticket')
    event(c)
    assert not c._dream_kick()
    # 占位写盘失败不允许外发，恢复仅限明确未发送。
    clock[0] += timedelta(days=1)
    event(c)
    c.flush()
    n = len(calls)
    with patch.object(config, 'save_json_file', return_value=False):
        assert c._dream_kick()
        c._dream_finish(*result(c))
        c.flush()
    assert len(calls) == n and not c._dream_kick()
    clock[0] += timedelta(hours=2)
    answer[0] = '{"mem_auto":""}'
    assert c._dream_kick()
    c._dream_finish(*result(c))
    assert len(calls) == n + 1
    # 普通记忆失败保护，重启不能清空冷却，同一批最多两次；新增证据后可恢复。
    for i in range(40):
        c._add('me', f'消息{i}')
    answer[0] = ''
    for _ in range(2):
        assert c._mem_kick()
        c._mem_finish(*result(c, 'mem'))
        c.flush()
        c = load()
        assert not c._mem_kick()
        clock[0] += timedelta(hours=4)
    assert not c._mem_kick()
    c._add('me', '新证据')
    clock[0] += timedelta(minutes=2)
    answer[0] = '{"memories":[]}'
    assert c._mem_kick()
    c._mem_finish(*result(c, 'mem'))
    assert c.cfg['mem_upto'] == c.messages[-1]['ts']
    profile, body, kw = calls[-1]
    assert kw['cache'] and profile['_module'] == 'memory' and profile['_is_bg'] and body.startswith('对方的人设')
    assert not apply_dream_live_removals('- [#E1] [回访:2028-05-01] 未到期', ['E1'], today='2027-01-01')[1]
    c.flush()


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='oit_p65_') as tmp:
        run(tmp)
    print('AI P65 CHECK OK (12-23: 14 checks, 0 calls; 90 days: 4320 checks, 0 repeat calls)')
