"""P54：使用离线模型与隐藏原生窗口，拦截托盘接口，不创建真实图标或系统通知。"""
import ctypes as c
from ctypes import wintypes as w
from collections import deque
from types import SimpleNamespace
from unittest.mock import Mock, patch
from pathlib import Path
import shutil
import subprocess

from _orchestra_p32_check import Desktop, DesktopNotifications, Desk, Hub, setup, wait, reply, tempstore
from orchestra import delivery
from orchestra.background import Tray


def desktop(hub):
    host = Desktop.__new__(Desktop)
    host.hub = hub
    host.window, host.tray, host.send = Mock(), Mock(), Mock()
    host.window.hwnd = 1
    host.window.post_callback.side_effect = lambda fn: fn()
    host.window.after.return_value = 1
    host.tray.balloon.return_value = True
    host.pending, host.balloons = [], deque()
    host.balloon = host.balloon_timer = None
    host.notices = DesktopNotifications(host.window, 'Orchestra', host.tray)
    host.notices.foreground = Mock(return_value=False)
    hub.on_delivery = host._notify
    hub.on_pending = host._pending
    hub.workflow_open = True
    return host


def check_routes(folder):
    hub, req = setup(folder)
    try:
        host = desktop(hub)
        with patch('orchestra.runtime.turn', return_value=reply(confirm='私密字段')):
            ids = []
            for i in range(2):
                tid = hub.request(dict(req, message='请帮我核对资料'+str(i)))['id']
                ids.append(tid)
                wait(hub, tid, '待确认')
        a, b = (hub.main.states[i] for i in ids)
        hub._refresh_pending()
        host.window.title_set.assert_called_with('(2 待处理) Orchestra · 工作流画布')
        host.tray.set_pending.assert_called_with(2, hidden=False, in_flight=True)
        hub.notify_user(hub.main, '主管', '文案变化', state=a)
        assert len(host.balloons) == 1 and host.tray.balloon.call_count == 1
        assert '私密字段' not in str(host.tray.mock_calls)
        key = delivery.identity('default', a)
        book = hub.deliveries
        assert 'submitted' in book.rows[key] and 'seen' not in book.rows[key]
        host._balloon_event(0x402)
        host._balloon_event(0x405)
        host.send.assert_called_once_with({'openNotice': {'canvas': 'default', 'id': ids[0]}})
        assert 'shown' in book.rows[key] and 'clicked' in book.rows[key] and 'seen' not in book.rows[key]
        assert host.tray.balloon.call_count == 2 and host.balloon[1] == ids[1]
        second = host.balloon
        host._expire_balloon(key)
        assert host.balloon == second
        host._expire_balloon(second)
        host.tray.expire_balloon.assert_called_once()
        assert host.balloon is None and 'expired' in book.rows[second] and 'seen' not in book.rows[second]
        hub.request(dict(op='notice_seen', id=ids[0], rev=a['rev'] - 1))
        assert 'seen' not in book.rows[key]
        hub.request(dict(op='notice_seen', id=ids[0], rev=a['rev']))
        assert 'seen' in book.rows[key] and 'processed' not in book.rows[key]
        assert len(hub.pending_routes) == 2
        hub.request(dict(op='cancel', id=ids[0], rev=a['rev']))
        hub._refresh_pending()
        assert 'processed' in hub.request(dict(op='task_detail', id=ids[0]))['delivery'][0]
        assert [r['id'] for r in host.pending] == ids[1:]
        hub.request(dict(op='pause', value=True))
    finally:
        hub.close()
    hub = Hub(Desk(folder))
    try:
        host = desktop(hub)
        hub.tick()
        assert len(host.pending) == 1 and host.pending[0]['id'] == b['id']
        host.tray.balloon.assert_not_called()
        host._tray_open()
        assert host.send.call_args.args[0]['openNotice']['id'] == b['id']
        hub.request(dict(op='cancel', id=b['id'], rev=b['rev']))
        hub.tick()
        assert host.pending == []
        host.tray.set_pending.assert_called_with(0, hidden=False, in_flight=False)
        host.window.title_set.assert_called_with('Orchestra · 工作流画布')
        print('同文案不同任务、按身份去重、托盘跳转、系统回执与前台查看分离、重启恢复及清除 OK')
    finally:
        hub.close()


def check_failover(folder):
    hub, _ = setup(folder)
    try:
        host = desktop(hub)
        hub.index['cross'] = '其他画布'
        desk = hub.desk('cross')
        state = dict(id='job', rev=1, status='执行中', approval=dict(id='a'), finished=False)
        desk.states['job'] = state
        def notify():
            hub.notify_user(desk, '主管', '需要授权', 'warn', state=state)
        host.notices.foreground.return_value = True
        notify()
        k = delivery.identity('cross', state)
        assert 'foreground' in hub.deliveries.rows[k] and 'seen' not in hub.deliveries.rows[k]
        host.notices.foreground.return_value = False
        state['rev'] += 1
        notify()
        host.tray.balloon.assert_not_called()
        state['approval'] = dict(id='b')
        host.tray.balloon.return_value = False
        with patch('win32_notify._ui') as ui:
            notify()
            ui.FlashWindow.assert_called_once()
        key = delivery.identity('cross', state)
        assert 'fallback' in hub.deliveries.rows[key] and 'submitted' not in hub.deliveries.rows[key]
        hub._refresh_pending()
        route, = hub.request(dict(op='jobs', view='updates'))['other_pending']
        assert route == dict(canvas='cross', name='其他画布', id='job')
        host._tray_open()
        host.send.assert_called_with(dict(openNotice=route))
        for fid in ('form-a', 'form-a', 'form-b'):
            state.update(status='待确认', approval=None, form=dict(id=fid))
            host.notices.foreground.return_value = True
            notify()
        assert len([k for k in hub.deliveries.rows if k[2]=='form']) == 2
        tray = Tray.__new__(Tray)
        tray.data = SimpleNamespace(tip='')
        tray.pinned = True
        tray.show = Mock(return_value=False)
        tray.hide = Mock()
        tray.set_pending(3, hidden=False)
        assert '3 项待处理' in tray.data.tip
        tray.set_pending(0, hidden=True)
        tray.hide.assert_not_called()
        tray.set_pending(0, hidden=False)
        tray.hide.assert_called_once()
        print('前台静默、不同授权与表单、跨画布定位、失败补偿与托盘标记 OK')
    finally:
        hub.close()


def check_native_delivery():
    """窗口回调走实际 Win32 消息，只拦截通知区投递；覆盖交付与待办刷新竞态。"""
    ui = c.WinDLL('user32')
    ui.CreateWindowExW.restype = w.HWND
    hwnd = w.HWND(ui.CreateWindowExW(0, 'STATIC', 'P54', 0, 0, 0, 0, 0, None, None, None, None))
    assert hwnd
    try:
        book = delivery.Deliveries()
        host = desktop(SimpleNamespace(deliveries=book))
        host.window.hwnd = hwnd.value
        tray = Tray(host.window, host._tray_open, host._quit)
        host.notices.tray = host.tray = tray
        tray.balloon_listener = host._balloon_event
        assert tray.attached
        with patch.object(tray.shell, 'Shell_NotifyIconW', return_value=True) as shell:
            host._pending([dict(canvas='default', id='task')])
            first, second = [('default', task, '已完成', 5) for task in ('task', 'another')]
            for key in (first, second):
                assert book.begin(key)
                host._notify('主管', '收到新回复', 'info', key)
            host._pending([])
            assert host.balloon == first and tray.visible and '待处理' not in tray.data.tip
            assert all(call.args[0] != 2 for call in shell.call_args_list)
            old = tray.data.ident
            host._expire_balloon(first)
            assert tray.visible and tray.data.ident != old and host.balloon == second
            ui.SendMessageW(hwnd, tray.data.message, old, 0x405)
            assert host.balloon == second and 'clicked' not in book.rows[second]
            host.send.assert_not_called()
            ui.SendMessageW(hwnd, tray.data.message, tray.data.ident, 0x402)
            ui.SendMessageW(hwnd, tray.data.message, tray.data.ident, 0x405)
            host.send.assert_called_once_with(dict(openNotice=dict(canvas='default', id='another')))
            assert 'shown' in book.rows[second] and 'clicked' in book.rows[second]
            assert host.balloon is None and not tray.visible
            host._on_main_close()
            key = ('default', 'hidden', '已完成', 6)
            assert book.begin(key)
            host._notify('主管', '收到新回复', 'info', key)
            ui.SendMessageW(hwnd, tray.data.message, tray.data.ident, 0x404)
            assert host.balloon is None and tray.visible and tray.pinned
            host._restore()
            assert not tray.visible
    finally:
        ui.DestroyWindow(hwnd)
    print('清除待办时保留交付气泡、过期点击隔离、后台常驻入口 OK')


def check_js():
    js = (Path(__file__).resolve().parents[1] / 'orchestra' / 'studio.js').read_text('utf8')
    funcs = '\n'.join(js[js.index(start):js.index(end, js.index(start))] for start, end in (
        ('function noticeSeen(', 'function syncApproval('), ('async function switchTo(', 'async function newCanvas(')))
    test = '''
const assert=require('node:assert/strict'),desktop=true,canvasId='default',jobs=[{id:'busy',done:false}],
  storage={},board={},windows=new Map(),saving=false,busy=false,drag=false,document={hidden:false,hasFocus:()=>true,querySelector:()=>null};
let switchingCanvas=false,opened='',reloaded=false,seen,blocked=false;
function $(k){return {click:()=>opened=k}}
function notify(){blocked=true}
function saveView(force){reloaded=force}
function taskDetail(id){opened=id}
function api(op,args){seen=[op,args];return Promise.resolve()}
openNotice({canvas:'default',id:'abc'});assert.equal(opened,'abc');
openNotice({canvas:'default',id:''});assert.equal(opened,'inbox');
noticeSeen({id:'abc',rev:1});assert.equal(seen[0],'notice_seen');
document.querySelector=()=>({});openNotice({canvas:'other',id:'abc'});assert.ok(blocked&&!reloaded);
document.querySelector=()=>null;openNotice({canvas:'other',id:'abc'});
assert.ok(reloaded);assert.deepEqual(storage.openNotice,{canvas:'other',id:'abc'});
'''
    subprocess.run(['node', '-'], input=(funcs+test).encode(), check=True)
    print('前端任务与收件箱路由、跨画布重载、编辑保护 OK')


if __name__ == '__main__':
    root = Path(tempstore.mkdtemp('misc', prefix='orchestra-delivery-'))
    try:
        check_routes(root/'routes')
        check_failover(root/'fallback')
        check_native_delivery()
        check_js()
    finally:
        shutil.rmtree(root)
