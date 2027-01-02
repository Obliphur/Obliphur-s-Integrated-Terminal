"""Windows 单实例、通知区与无前端任务推进。"""
import ctypes as c
from ctypes import wintypes as w
import json
from pathlib import Path
import shutil
import subprocess
import sys
import threading
import time
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import tempstore
from orchestra import board, tasks
from win32_notify import DesktopNotifications
from orchestra.background import Instance, Tray
from orchestra.desktop import Desktop
from orchestra.__main__ import Desk
from orchestra.hub import Hub


def shell(folder):
    owner = Instance(folder)
    try:
        assert owner.owner
        got = threading.Event()
        owner.watch(got.set)
        subprocess.run([sys.executable, '-c', 'from orchestra.background import Instance;from pathlib import Path;'
                        'import sys;a=Instance(Path(sys.argv[1]));assert not a.owner;a.close()',str(folder)],cwd=ROOT,check=True)
        assert got.wait(3)
    finally:
        owner.close()
    later = Instance(folder)
    assert later.owner
    later.close()
    ui = c.WinDLL('user32')
    ui.CreateWindowExW.restype = w.HWND
    hwnd = w.HWND(ui.CreateWindowExW(0,'STATIC','P32',0,0,0,0,0,None,None,None,None))
    assert hwnd
    try:
        actions = []
        win = SimpleNamespace(hwnd=hwnd.value, post_callback=lambda f:f(), after=Mock(return_value=77), after_cancel=Mock())
        tray = Tray(win,lambda:actions.append('restore'),lambda:actions.append('quit'))
        assert tray.attached
        # 保留真实窗口回调，只拦截系统气泡，避免自检打扰用户。
        notices = DesktopNotifications(win, 'Orchestra', tray)
        sent = []
        def capture(op, ptr):
            data = ptr._obj
            sent.append((op, data.flags, data.title, data.info, data.style))
            return True
        with patch.object(tray.shell, 'Shell_NotifyIconW', side_effect=capture):
            notices.notify('员工' * 80, '消息😀' * 120, 'warn')
            assert [row[0] for row in sent] == [0, 1] and sent[-1][1] == 0x10
            assert len(sent[-1][2].encode('utf-16-le')) < 128 and len(sent[-1][3].encode('utf-16-le')) < 512
            assert sent[-1][4] & 0x10 and tray.visible and not tray.pinned
            assert tray.show() and tray.pinned
            win.after_cancel.assert_called_once_with(77)
            notices.notify('员工', '等待确认')
            assert [row[0] for row in sent] == [0, 1, 1] and tray.timer is None
            ui.SendMessageW(hwnd, tray.data.message, 1, 0x405)
            assert actions.pop() == 'restore'
            tray.hide()
            assert sent[-1][0] == 2
        tray.show()
        ui.SendMessageW(hwnd,tray.data.message,1,0x202)
        with patch.object(tray,'menu',return_value=2):
            ui.SendMessageW(hwnd,tray.data.message,1,0x205)
        assert actions == ['restore','quit']
    finally:
        ui.DestroyWindow(hwnd)
    assert not tray.visible
    desktop = Desktop.__new__(Desktop)
    desktop.hub = SimpleNamespace(workflow_open=True)
    desktop.window,desktop.tray,desktop.send,desktop._quit = Mock(),Mock(),Mock(),Mock()
    desktop._on_main_close()
    desktop.window.withdraw.assert_called_once()
    assert not desktop.hub.workflow_open
    desktop._quit.assert_not_called()
    desktop._restore()
    desktop.tray.hide.assert_called_once()
    assert desktop.hub.workflow_open
    desktop.tray.show.return_value = False
    desktop._on_main_close()
    desktop._quit.assert_called_once()
    print('P32.1 跨进程唤回、关闭隐藏、托盘恢复与退出、不可用回退 OK')


def setup(folder):
    desk = Desk(folder)
    graph = board.initial()
    graph['profiles'].append(dict(id='offline',name='离线',provider='codex',model='offline',instruction=''))
    graph['rooms'][1].update(profile='offline', retries=0)
    g = board.update(folder,graph)
    return Hub(desk),dict(op='queue',source='main',target='one',message='请处理这份资料',revision=g['revision'])


def wait(hub, tid, status):
    until = time.monotonic()+8
    while time.monotonic()<until:
        with hub.lock:
            if tid not in hub.jobs:
                tree = hub.main.tasks.load(tid)
                if tree['status']==status:
                    return tree
        time.sleep(.03)
    raise AssertionError(hub.main.tasks.load(tid)['events'][-6:])


def reply(**data):
    return json.dumps(data,ensure_ascii=False),'','mock'


def headless(folder):
    hub,req = setup(folder)
    tree = tasks.create(req,board.load(folder),hub.main.catalog.stamp())
    hub.main.tasks.save(tree)
    hub.close()
    hub = Hub(Desk(folder))
    worker = threading.Thread(target=hub.loop,daemon=True)
    try:
        with patch('orchestra.runtime.turn',return_value=reply(result='已完成')) as model:
            worker.start()
            done = wait(hub,tree['id'],'已完成')
            assert done['restarts']==model.call_count==1
    finally:
        hub.close()
        worker.join(2)
        assert not worker.is_alive()
    print('P32.1 后台调度无界面恢复安全任务，仅执行一次 OK')


def background_alerts(folder):
    hub, req = setup(folder)
    alerts = []
    hub.on_notification = lambda *args: alerts.append(args)
    try:
        with patch('orchestra.runtime.turn', return_value=reply(result='静默交付')):
            wait(hub, hub.request(req)['id'], '已完成')
            assert not alerts
        with patch('orchestra.runtime.turn', return_value=reply(reply='私密消息')):
            wait(hub, hub.request(dict(req, message='请回答这个问题？'))['id'], '已完成')
            assert len(alerts) == 1 and '新回复' in alerts[-1][1] and '私密消息' not in str(alerts)
        with patch('orchestra.runtime.turn', side_effect=[reply(tool='notify_user', args={'message':'私密通知'}), reply(result='结束')]):
            wait(hub, hub.request(req)['id'], '已完成')
            assert len(alerts) == 2 and '收件箱' in alerts[-1][1] and hub.request(dict(op='unread')) == 1
        with patch('orchestra.runtime.turn', return_value=reply(confirm='私密问题')):
            wait(hub, hub.request(req)['id'], '待确认')
            assert len(alerts) == 3 and '答复' in alerts[-1][1] and '私密' not in str(alerts)
        hub.request(dict(op='jobs'))
        hub.request(dict(op='jobs'))
        assert len(alerts) == 3
        print('P32 后台收件、回复、待确认与静默交付，无轮询重放 OK')
    finally:
        hub.close()


def stages(count):
    return reply(tool='update_plan',args=dict(stages=[dict(title=f'环节{i}',status='已完成' if i<=count else '待办',
                 note='已检查' if i<=count else '') for i in range(1,6)]))


def progression(folder):
    hub,req = setup(folder)
    try:
        # 普通结果和显式提交都不触发宿主续推，原始计划不能被标成已完成。
        for end in (reply(result='阶段交付1'), reply(tool='submit_final_result', args=dict(message='阶段交付1'))):
            with patch('orchestra.runtime.turn', side_effect=[stages(1), end]) as model:
                tree = wait(hub, hub.request(req)['id'], '已完成')
                assert not tree['verify_attempts'] and not tree.get('advanced_count')
                assert model.call_count == 2 and tasks.current(tree)['output'] == '阶段交付1'
                assert [r['status'] for r in tree['work_plan']['stages']] == ['已完成'] + ['待办']*4
        with patch('orchestra.runtime.turn', side_effect=[stages(i) for i in range(1,6)] + [reply(result='最终交付')]) as model:
            tree = wait(hub,hub.request(req)['id'],'已完成')
            assert model.call_count == 6 and tree['work_plan']['revision'] == 5
            assert not tree['verify_attempts'] and not tree.get('advanced_count')
        with patch('orchestra.runtime.turn',side_effect=[stages(1),reply(confirm='确认？')]) as model:
            tree = wait(hub,hub.request(req)['id'],'待确认')
            assert model.call_count==2 and not tree.get('advanced_count')
        print('P32.2 五阶段自主更新、双入口交付不续推、请示中止 OK')
    finally:
        hub.close()


def guards(folder):
    from orchestra.runtime import Job
    from concurrent.futures import ThreadPoolExecutor
    hub,req = setup(folder)
    try:
        seq = [reply(tool='update_plan',args=dict(stages=[dict(title=f'反复调整{i}',status='进行中')],reason='调整')) for i in range(12)]
        with patch('orchestra.runtime.turn',side_effect=seq+[reply(confirm='等待决定')]) as model:
            tree = wait(hub,hub.request(req)['id'],'待确认')
            assert model.call_count==13 and '等待决定' in tree['question'] and not tree['finished']
            assert not tasks.current(tree).get('stall_report') and not tree.get('effect')
            assert all('宿主进度检查' not in call.args[1] for call in model.call_args_list)
        job = Job(hub.main,req,board.load(folder))
        job.started = time.monotonic()
        original = job.deadline = job.started + 20
        hub.request(dict(op='pause',value=True))
        with ThreadPoolExecutor(4) as pool:
            try:
                batch = [pool.submit(job.check) for _ in range(4)]
                time.sleep(.32)
            finally:
                hub.request(dict(op='pause',value=False))
            for f in batch:
                f.result()
        assert .3 < job.deadline-original < .85,job.deadline-original
        hub.request(dict(op='pause',value=True))
    finally:
        hub.close()
    hub = Hub(Desk(folder))
    try:
        assert hub.main.paused
        hub.request(dict(op='pause',value=False))
        assert not hub.main.paused and hub.wake_idle.is_set()
    finally:
        hub.close()
    print('P32.3 改计划不替模型请示、四路并行暂停不重复延期、暂停跨重启 OK')


def shutdown_checkpoint(folder):
    """正常退出与取消竞态，真实任务库往返，不连接模型。"""
    from orchestra import progress_eval
    for cancel in (False, True):
        base = folder / str(cancel)
        hub, req = setup(base)
        entered = threading.Event()
        def finish(chat, message, folder, ctx):
            entered.set()
            assert hub.stop.wait(4)
            with hub.lock:
                return reply(result='已收到的答复')
        try:
            with patch('orchestra.runtime.turn', side_effect=finish) as model:
                ident = hub.request(req)['id']
                assert entered.wait(5)
                if cancel:
                    hub.request(dict(op='cancel', id=ident))
                assert hub.close()
                assert model.call_count == 1
        finally:
            if not hub.stop.is_set():
                hub.close()
        tree = hub.main.tasks.load(ident)
        node = tasks.current(tree)
        if cancel:
            assert tree['status'] == '已取消' and not node.get('budget_reply')
        else:
            assert tree.get('clean_pause') and tasks.paid_checkpoint(tree), (tree['status'], tree['error'])
            assert not tasks.restartable(dict(tree, effect='效果未知'))
            assert not tasks.restartable(dict(tree, approval={'id':'旧审批'}))
            assert not tasks.restartable(dict(tree, question='请确认'))
            tree['limit'] = tree['calls']
            assert tasks.restartable(tree) and not tasks.public(tree)['needs_renew']
            hub.main.tasks.save(tree)
        hub = Hub(Desk(base))
        try:
            with patch('orchestra.runtime.turn', side_effect=AssertionError('已付费回复不应重发')) as model:
                hub.tick(True)
                done = wait(hub, ident, '已取消' if cancel else '已完成')
                assert not model.called and done['calls'] == 1
                if not cancel:
                    assert tasks.current(done)['output'] == '已收到的答复'
                    assert not tasks.current(done).get('budget_reply')
        finally:
            hub.close()
    node = dict(calls=1)
    args = dict(action='status')
    for count in range(1, 6):
        node['calls'] = count
        progress_eval.observe(node, 'git', args, '状态 A', tree={})
    progress_eval.resume(node, {})
    assert not progress_eval.summary(node)['no_gain']
    node['calls'] += 1
    assert progress_eval.observe(node, 'git', args, '状态 A', tree={}) == 'review'
    assert progress_eval.observe(node, 'git', args, '状态 B', tree={}) != 'review'
    print('P66 正常退出保存付费回复、重启零重发、用户取消不复活与无效路径保留 OK')


def recovery(folder):
    hub,req = setup(folder)
    graph = board.load(folder)
    graph['rooms'][1].update(retries=1,cooldown_minutes=5)
    graph = board.update(folder,graph)
    req.update(revision=graph['revision'])
    try:
        with patch('orchestra.recovery.connected',return_value=False),patch('orchestra.runtime.turn',side_effect=ConnectionError()):
            offline = wait(hub,hub.request(req)['id'],'冷却重试中')
            assert tasks.current(offline)['offline_wait']
        other = tasks.create(req,graph,hub.main.catalog.stamp())
        other.update(status='冷却重试中',resume_at=time.time()+300,error='HTTP 429')
        hub.main.tasks.save(other)
    finally:
        hub.close()
    hub = Hub(Desk(folder))
    try:
        with patch('orchestra.recovery.connected',return_value=True),patch('orchestra.runtime.turn',return_value=reply(result='恢复')) as model:
            hub.request(dict(op='pause',value=True))
            hub.tick(True)
            assert not hub.jobs
            hub.request(dict(op='pause',value=False))
            hub.tick(True)
            done = wait(hub,offline['id'],'已完成')
            assert not tasks.current(done).get('offline_wait') and model.call_count==1
            assert hub.main.tasks.load(other['id'])['status']=='冷却重试中'
            hub.request(dict(op='cancel',id=other['id']))
            assert not hub.main.states[other['id']]['resume_at']
            assert any(t['kind']=='network_resumed' for t in hub.request(dict(op='timeline',task=done['id'])))
        print('P32.4 断网到重连、重启、暂停闸门、限流隔离 OK')
    finally:
        hub.close()


if __name__=='__main__':
    root = Path(tempstore.mkdtemp('misc',prefix='orchestra-p32-'))
    try:
        shell(root)
        headless(root/'background')
        background_alerts(root/'alerts')
        progression(root/'stages')
        guards(root/'guards')
        recovery(root/'network')
        shutdown_checkpoint(root/'shutdown')
    finally:
        shutil.rmtree(root)
