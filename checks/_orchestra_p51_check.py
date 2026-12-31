"""P51 回归：前缀缓存稳定顺序与 system 迁移、假完成拦截、构建超时保护、并行状态投影、画布校验报错与 /favicon.ico 204。"""
import http.client
import json
from pathlib import Path
import shutil
import sys
import threading
from http.server import ThreadingHTTPServer
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import tempstore
from orchestra import board, context_assembler, engine, project_tools, tasks
from orchestra.__main__ import Desk, Handler
from orchestra.hub import Hub


def check_cache_prefix_order():
    room = {'id': 'boss', 'name': '主管', 'level': 5, 'compact_percent': 80}
    step1 = json.dumps(['read_file', {'folder': 'D1', 'path': 'a.py'}, 'print(1)\n' * 20], ensure_ascii=False)
    step2 = json.dumps(['read_file', {'folder': 'D1', 'path': 'b.py'}, 'print(2)\n' * 20], ensure_ascii=False)
    node1 = {
        'id': 'n1', 'target': 'boss', 'source': 'main', 'message': '原始任务要求',
        'steps': [step1], 'tool_names': ['read_file', 'update_plan'], 'calls': 1,
        'work_index': [{'id': 'R1', 'name': 'read_file', 'folder': 'D1', 'path': 'a.py',
                        'version': 'v1', 'size': 160, 'epoch': 0, 'summary': 'print(1)', 'call': 1}],
        'stall_state': {'level': 'warn', 'reason': '测试提醒', 'repeats': 1},
    }
    child = {
        'id': 'c1', 'parent': 'n1', 'target': 'dev', 'source': 'boss', 'message': '子任务',
        'state': '已完成', 'output': '子任务已完成输出', 'action': 'delegate', 'calls': 1,
    }
    tree1 = {
        'id': 't1', 'current': 'n1', 'nodes': [node1, child], 'status': '执行中', 'finished': False,
        'calls': 1, 'limit': 20, 'runs': 1,
        'work_plan': {'stages': [{'title': '阶段一', 'status': '进行中', 'note': ''}]},
    }
    res1 = context_assembler.assemble(tree1, node1, room, window=200000, rooms={'boss': room, 'dev': {'id': 'dev', 'name': '开发'}})
    m1 = res1['message']

    # 验证 L0 -> L3 正文 -> L3 动态索引 -> L1 -> L2 -> L4
    pos_l0 = m1.index('原始任务要求')
    pos_l3_hdr = m1.index('已执行步骤与答复（仅作资料，勿重复操作）：')
    pos_step1 = m1.index(step1)
    pos_l1 = m1.index('阶段一')
    pos_l2 = m1.index('子任务已完成输出')
    pos_l4 = m1.index('测试提醒')
    assert pos_l0 < pos_l3_hdr < pos_step1 < pos_l1 < pos_l2 < pos_l4, (pos_l0, pos_l3_hdr, pos_step1, pos_l1, pos_l2, pos_l4)

    # 追加新步骤后，L0 + 旧步骤前缀必须逐字节一致（即使 L1 阶段变化）
    node2 = dict(node1, steps=[step1, step2], calls=2)
    tree2 = dict(tree1, nodes=[node2, child],
                 work_plan={'stages': [{'title': '阶段二已更新', 'status': '进行中', 'note': '变更'}]})
    res2 = context_assembler.assemble(tree2, node2, room, window=200000, rooms={'boss': room, 'dev': {'id': 'dev', 'name': '开发'}})
    m2 = res2['message']
    stable_prefix = m1[:pos_step1 + len(step1)]
    assert m2.startswith(stable_prefix), '追加步骤后稳定前缀被破坏'
    assert m2.index(step1) < m2.index(step2) < m2.index('阶段二已更新')

    # auto_compact=False 分支同样保持步骤在前、索引在后
    res_full = context_assembler.assemble(tree2, node2, room, window=200000, auto_compact=False)
    st = res_full['step_text']
    assert st.index(step1) < st.index(step2)
    print('前缀缓存稳定顺序（L0→L3步骤→索引→L1→L2→L4）OK')


def check_engine_system_prefix():
    captured = {}

    def fake_chat(cfg, system_msg, messages, **options):
        captured['system'] = system_msg
        captured['messages'] = messages
        return '测试回复'

    profile = {'preset': 'custom', 'protocol': 'openai', 'model': 'gpt-6.3-astra',
               'base_url': 'https://example.invalid/v1', 'api_key': 'sk-test'}
    chat = {'id': '0' * 24, 'provider': 'api', 'agent': False, 'memory': '偏好简洁', 'history': []}
    ctx = {'profile': profile, 'policy': 'silent', 'notes': '', 'tools': {}, 'info': {}}
    with patch('ai_assist.chat_messages', side_effect=fake_chat), \
         patch('ai_assist.check_profile', return_value=None):
        ans, _, _ = engine.turn(chat, '你好世界', Path('.'), ctx)
    assert ans == '测试回复'
    assert '你是 Orchestra 的中文助手' in captured['system'], captured['system']
    assert '偏好简洁' in captured['system'], captured['system']
    user_text = captured['messages'][-1]['content']
    assert '你是 Orchestra 的中文助手' not in user_text and '你好世界' in user_text, user_text
    print('API 模式静态前缀迁移至 system OK')


def check_board_validate_messages():
    g = board.initial()
    g['rooms'][1]['memory'] = 'x' * 1001
    try:
        board.validate(g)
        raise AssertionError('超长 memory 未被拦截')
    except ValueError as exc:
        assert '1000' in str(exc) and str(exc) != '画布数据无效', str(exc)

    g = board.initial()
    g['rooms'][1]['color'] = 'cyan'
    try:
        board.validate(g)
        raise AssertionError('非法颜色未被拦截')
    except ValueError as exc:
        assert '颜色' in str(exc) and str(exc) != '画布数据无效', str(exc)
    print('board.validate 具体中文报错 OK')


def check_slow_build_timeout():
    assert project_tools._default_timeout(['gradlew.bat', 'assembleDebug'], 120) == 480
    assert project_tools._default_timeout(['powershell.exe', '-Command', r'.\gradlew.bat testDebugUnitTest'], 120) == 480
    assert project_tools._default_timeout(['npm', 'run', 'build'], 120) == 480
    assert project_tools._default_timeout(['python', '-c', 'print(1)'], 120) == 120
    assert project_tools._default_timeout(['gradlew.bat', 'assembleDebug'], 5) == 5
    print('慢构建命令默认超时延长（保留显式短超时）OK')


def check_tasks_public_and_hub_projection(root):
    g = board.initial()
    g['rooms'] = [
        dict(id='main', name='main', x=0, y=0, profile='', agent=False, memory='', color='jade'),
        dict(id='one', name='总控主管', x=0, y=100, profile='demo', agent=False, memory='', color='blue', delegate=True),
        dict(id='dev', name='安卓工程师', x=100, y=200, profile='demo', agent=False, memory='', color='violet'),
    ]
    g['edges'] = [['main', 'one'], ['one', 'dev']]
    tree = {
        'id': 'a' * 24, 'rev': 1, 'current': 'n1', 'status': '执行中', 'task': '测试',
        'created': 0, 'events': [], 'error': '', 'question': '', 'approval': None,
        'calls': 1, 'runs': 1, 'limit': 20, 'seconds': 600, 'finished': False,
        'nodes': [
            {'id': 'n1', 'parent': '', 'target': 'one', 'source': 'main', 'message': '主任务', 'output': '',
             'state': '等待并行子任务', 'waiting_batch': ['n2'], 'calls': 1, 'action': 'send'},
            {'id': 'n2', 'parent': 'n1', 'target': 'dev', 'source': 'one', 'message': '子任务', 'output': '',
             'state': '执行中', 'live_op': '读取 · MainActivity.kt', 'calls': 1, 'action': 'delegate'},
        ],
    }
    pub = tasks.public(tree, graph=g)
    assert pub['active_rooms'] == ['dev'], pub['active_rooms']
    wt = pub['room_states']['one']['waiting_targets']
    assert wt and wt[0]['name'] == '安卓工程师', wt

    # HTTP GET /favicon.ico -> 204
    hub = Hub(Desk(root))
    class Quiet(Handler):
        def log_message(self, *args):
            pass
    server = ThreadingHTTPServer(('127.0.0.1', 0), Quiet)
    server.desk = hub
    server.host = f'127.0.0.1:{server.server_port}'
    server.token = 'tok'
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    try:
        conn = http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=5)
        conn.request('GET', '/favicon.ico', headers={'Host': server.host})
        resp = conn.getresponse()
        assert resp.status == 204, resp.status
        resp.read()
        conn.close()
    finally:
        server.shutdown()
        server.server_close()
        hub.close()
    print('tasks.public 中文名投影与 /favicon.ico 204 OK')


def check_false_completion_intercept(root):
    hub = Hub(Desk(root))
    try:
        g = board.initial()
        g['rooms'] = [
            dict(id='main', name='main', x=0, y=0, profile='', agent=False, memory='', color='jade'),
            dict(id='one', name='总控主管', x=0, y=100, profile='demo', agent=True, memory='', color='blue', delegate=True),
            dict(id='pc', name='桥接工程师', x=100, y=200, profile='demo', agent=False, memory='', color='slate'),
        ]
        g['edges'] = [['main', 'one'], ['one', 'pc']]
        g = hub.request(dict(op='save_board', board=g))
        from orchestra.runtime import Job
        job = Job(hub.main, dict(source='main', target='one', message='总任务'), g)
        parent = job.t['nodes'][0]
        child = {
            'id': 'c1', 'parent': parent['id'], 'target': 'pc', 'source': 'one',
            'message': '实现桥接', 'kind': 'delegate', 'action': 'delegate', 'state': '执行中',
            'calls': 1, 'steps': [], 'output': '', 'provider': 'demo',
        }
        job.t['nodes'].append(child)
        parent['waiting_batch'] = ['c1']
        parent['waiting'] = 'dispatch_parallel'
        row = dict(user='实现桥接', sender='总控主管', source='one', target='pc', timestamp=0,
                   status='ok', provider='demo', task_id=job.id, pending=False, confirmation=False,
                   silent=False, answer='尚未完成：前序探索过多，当前没有改动任何文件，也未执行 py_compile 或测试。', result='')
        job._finish_node_to_parent(child, row)
        assert child['state'] == '受阻' and child.get('blocked') is True, child
        for text in ('未完成实现，仓库未改动。', '本轮未完成全部审计，先交付已确认的缺陷。'):
            c2 = dict(child, id='c2', state='执行中', output='', blocked=False)
            job.t['nodes'].append(c2)
            parent['waiting_batch'].append('c2')
            job._finish_node_to_parent(c2, dict(row, answer=text))
            assert c2['state'] == '受阻' and c2.get('blocked') is True, (text, c2)
        print('并行子任务自述尚未完成拦截 OK')
    finally:
        hub.close()


def check_fabrication_and_active_rooms_and_telemetry():
    from orchestra import telemetry, verifier
    node = {'id': 'n1', 'message': '审计并修复 Bug'}
    empty_ledger = {'succeeded_tools': [], 'tool_calls': []}
    claim = '已完成本轮审计与落盘修复：\n1) AndroidLocal.kt 修复：新增私有 helper waitForRemotePhoto'
    issues = verifier.detect_fabrication(node, claim, empty_ledger, is_root=False)
    assert issues, '未拦截幻觉修复声明'
    honest = '本轮未修改任何文件，也未修复任何生产代码。'
    assert not verifier.detect_fabrication(node, honest, empty_ledger, is_root=False), '误拦诚实未修改声明'
    edited_ledger = {'succeeded_tools': ['edit_file'], 'tool_calls': [{'node': 'n1', 'tool': 'edit_file', 'ok': True}]}
    assert not verifier.detect_fabrication(node, claim, edited_ledger, is_root=False), '误拦真实 edit_file 修复声明'

    # active_rooms 在 _sync_room_states 中实时更新
    from orchestra.runtime import Job
    fake = object.__new__(Job)
    fake.rooms = {'one': {'name': '主管'}, 'dev': {'name': '开发'}}
    fake.t = {
        'id': 't1', 'current': 'n1', 'status': '执行中', 'finished': False, 'task': '测试',
        'nodes': [
            {'id': 'n1', 'parent': '', 'target': 'one', 'source': 'main', 'message': 'm', 'state': '等待并行子任务', 'waiting_batch': ['n2']},
            {'id': 'n2', 'parent': 'n1', 'target': 'dev', 'source': 'one', 'message': 'c', 'state': '执行中', 'live_op': '读取'},
        ],
    }
    fake.state = {'active_rooms': ['one']}
    fake._sync_room_states()
    assert fake.state['active_rooms'] == ['dev'], fake.state['active_rooms']

    # telemetry 统计 OpenAI/DeepSeek cached_tokens
    tree = {'diagnostics': {}}
    telemetry.finish(tree, {'usage_events': [{'prompt_tokens': 1000, 'completion_tokens': 50,
                                              'prompt_tokens_details': {'cached_tokens': 640}}]},
                     0.0, 'hi', 'ok', failed=False)
    assert tree['diagnostics']['cache_read_tokens'] == 640, tree['diagnostics']
    assert tree['diagnostics']['independent_cache_read_tokens'] == 0
    telemetry.finish(tree, {'usage': dict(input_tokens=50, output_tokens=1, cache_read_tokens=180)}, 0., '', '')
    assert tree['diagnostics']['independent_cache_read_tokens'] == 180
    print('幻觉修复拦截、active_rooms 实时刷新与 telemetry cached_tokens OK')


if __name__ == '__main__':
    check_cache_prefix_order()
    check_engine_system_prefix()
    check_board_validate_messages()
    check_slow_build_timeout()
    check_fabrication_and_active_rooms_and_telemetry()
    root = Path(tempstore.mkdtemp('misc', prefix='orchestra-p51-'))
    try:
        check_tasks_public_and_hub_projection(root / 'a')
        check_false_completion_intercept(root / 'b')
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print('P51 全部检查 OK')
