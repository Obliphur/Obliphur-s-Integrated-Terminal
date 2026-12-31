"""精简展示：只折叠普通对话、工作状态与三级策略，使用隔离临时画布。"""
from http.server import ThreadingHTTPServer
import os
import subprocess
import threading
import secrets
from _orchestra_p35_check import Path, tempstore, shutil, setup_org, patch, reply, wait, board, tasks
from orchestra.__main__ import Desk, Handler
from orchestra.hub import Hub


def policy(hub, g):
    current = {'timeout': 135, 'retries': 1, 'compact_percent': 42, 'cooldown_reset': False}
    def save(values, previous):
        return hub.request(dict(op='system_defaults', values=values, previous=previous))
    for bad in ({'level': 5}, {'auto_clear': True}, {'timeout': 0}, {'retries': True}, {'compact_percent': 101}):
        try:
            save(bad, {})
        except ValueError:
            continue
        raise AssertionError(bad)
    assert save(current, {}) == current
    try:
        save({}, {})
        raise AssertionError('旧窗口覆盖了新设置')
    except ValueError:
        pass
    assert hub.request(dict(op='board'))['system_defaults'] == current
    g['edges'].append(['main','two'])
    g['rooms'][2]['x'] = 395
    g['auto_defaults'] = dict(retries=2)
    g['rooms'][2].update(retries=3, timeout=200)
    g = hub.request(dict(op='save_board', board=g))
    rooms = board.effective_rooms(g, hub.main)
    assert rooms['one']['retries'] == 2 and rooms['two']['retries'] == 3
    assert rooms['one']['timeout'] == 135 and rooms['two']['timeout'] == 200
    assert not rooms['two']['cooldown_reset'] and rooms['two']['compact_percent'] == 42
    assert 'retries' not in g['rooms'][1] and 'timeout' not in g['auto_defaults']
    other = hub.request(dict(op='new_canvas', name='另一个画布', graph=board.initial()))['id']
    assert board.effective_rooms(board.load(hub.desk(other).folder), hub.desk(other))['one']['retries'] == 1
    print('系统、画布、员工三级继承，排除授权与清空策略 OK')
    return g


def chats(hub, g):
    req = dict(op='queue', source='main', target='one', message='你好', revision=g['revision'])
    with patch('orchestra.runtime.turn', return_value=reply(result='你好！')):
        tree = wait(hub, hub.request(req)['id'], '已完成')
    assert tasks.brief(tasks.public(tree))['simple_chat'], tree['nodes'][0].keys()
    assert tasks.poll_row(tasks.public(tree))['simple_chat']
    for extra in [dict(status='失败'),dict(status='部分完成'),dict(approval={'title':'x'}),dict(scheduled=True),
                  dict(had_attachments=True),dict(criterion='请验证'),dict(effect='待核实'),dict(question='请确认'),
                  dict(finished=False),dict(status='冷却重试中'),dict(work_plan={'stages':[1]}),dict(branch_of='b')]:
        assert not tasks.public(dict(tree, **extra))['simple_chat'], extra
    for extra in [dict(steps=['读取文件']),dict(tool_receipts=[{}]),dict(message='修改文件'),dict(notified_user=True)]:
        assert not tasks.public(dict(tree,nodes=[dict(tree['nodes'][0],**extra)]))['simple_chat']
    assert not hub.request(dict(op='inbox'))
    from orchestra import rehearsal
    for status, uncertain, human in [('冷却重试中', False, False), ('等待授权', False, True),
                                     ('已中断', False, False), ('已中断', True, True)]:
        hub.main.states['demo'] = dict(status=status, uncertain=uncertain, active='one',room_states={'one':dict(kind='error')})
        employee = next(p for p in rehearsal.live_snapshot(hub)['employees'] if p['id']=='one')
        assert employee['needs_attention'] == human, (status, employee)
    del hub.main.states['demo']
    print('普通问候可追溯，不隐藏审批、附件、失败、协作和实际工具工作 OK')


def browser(hub, root, script=Path(__file__).with_suffix('.js')):
    class Server(ThreadingHTTPServer):
        request_queue_size = 32

    class Quiet(Handler):
        def log_message(self, *args):
            pass
    env = dict(os.environ, TEMP=str(root), TMP=str(root), TMPDIR=str(root))
    modules = Path.home()/'.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules'
    env['NODE_PATH'] = os.pathsep.join(filter(None, [env.get('NODE_PATH'), str(modules)]))
    with Server(('127.0.0.1',0),Quiet) as server:
        server.desk, server.host, server.token = hub, '127.0.0.1:'+str(server.server_port), secrets.token_urlsafe()
        threading.Thread(target=server.serve_forever,daemon=True).start()
        try:
            subprocess.run(['node', str(script), 'http://'+server.host+'/workflow#'+server.token],
                           env=env, check=True, timeout=80)
        finally:
            server.shutdown()


if __name__=='__main__':
    root = Path(tempstore.mkdtemp('misc',prefix='orchestra-simple-'))
    try:
        hub, graph = setup_org(root)
        try:
            chats(hub, policy(hub, graph))
        finally:
            hub.close()
        hub = Hub(Desk(root/'Orchestra'))
        try:
            assert hub.system_defaults['timeout'] == 135
            browser(hub, root)
            with patch('orchestra.runtime.turn', return_value=reply(result='仅处理测试消息')):
                browser(hub, root, Path(__file__).with_name('_orchestra_draft_check.js'))
            assert not hub.chat_drafts
            print('跨画布草稿：窗口隔离、恢复、清空和发送后不回填 OK')
        finally:
            hub.close()
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print('精简界面与跨画布继承 OK')
