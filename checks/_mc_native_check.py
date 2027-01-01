"""离线 Windows 跨进程实验：真实子窗、实际 Job/IPC；不启动游戏、不采集桌面。"""
import json
import os
from pathlib import Path
import socket
import sys
import threading
import time


def window():
    # 隔离子进程不加载用户站点的 pywin32。父子均直接创建不激活的屏外窗口。
    import ctypes as C
    from ctypes import wintypes as W
    create = C.WinDLL('user32', use_last_error=True).CreateWindowExW
    create.restype = W.HWND
    create.argtypes = [W.DWORD,W.LPCWSTR,W.LPCWSTR,W.DWORD,*([C.c_int]*4),W.HWND,W.HMENU,W.HINSTANCE,C.c_void_p]
    hwnd = create(0x08000080, 'STATIC', '', 0x80000000, -24000, -24000, 960, 640, None,None,None,None)
    if not hwnd:
        raise C.WinError(C.get_last_error())
    return hwnd


def client():
    import ctypes as C
    from ctypes import wintypes as W
    u = C.windll.user32
    # IPC 帧解析会重用 msg 名称，不能覆盖下一轮 PeekMessage 需要的结构体。
    winmsg = W.MSG()
    config = json.loads(sys.stdin.buffer.readline())
    assert config['profile']=={'test':True}
    handle = window()
    assert not u.IsWindowVisible(W.HWND(handle))
    with socket.create_connection(('127.0.0.1', config['port']), timeout=3) as peer:
        import select
        seq = 0
        def emit(kind, **values):
            nonlocal seq
            seq += 1
            row = dict(v=1, id=seq, session=config['session'], type=kind, **values)
            peer.sendall((json.dumps(row)+'\n').encode())
        emit('hello', secret=config['secret'], pid=os.getpid())
        emit('window_ready', hwnd=handle)
        emit('world_ready')
        data = b''
        until = time.monotonic()+20
        while time.monotonic()<until:
            while u.PeekMessageW(C.byref(winmsg), None, 0, 0, 1):
                u.TranslateMessage(C.byref(winmsg))
                u.DispatchMessageW(C.byref(winmsg))
            if not select.select([peer], [], [], .005)[0]:
                continue
            block = peer.recv(4096)
            assert block
            data += block
            while b'\n' in data:
                row, data = data.split(b'\n', 1)
                msg = json.loads(row)
                assert msg['session']==config['session']
                if msg['type']=='save_exit':
                    emit('save_complete')
                    u.DestroyWindow(W.HWND(handle))
                    return
                assert msg['type']=='viewport'
                emit('viewport_applied',request_id=msg['id'])
    raise AssertionError('测试子进程超时')


def check():
    import win32gui as g, win32con as c
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from mc_host import Host
    import mc_session
    parent = window()
    stop = threading.Event()
    ready = threading.Event()
    events, result = [], []
    host = Host()
    def report(kind, pid=0):
        events.append((kind,pid))
        if kind=='world_ready':
            ready.set()
    def work():
        result.append(mc_session.run([sys.executable,'-I',str(Path(__file__).resolve()),'--child'],
                                     Path(__file__).resolve().parent,{'test':True},host,stop,report))
    thread = threading.Thread(target=work,daemon=True)
    def pump(until, seconds):
        end = time.monotonic()+seconds
        while not until() and time.monotonic()<end:
            g.PumpWaitingMessages()
            time.sleep(.005)
        assert until(),events
    try:
        g.ShowWindow(parent,c.SW_SHOWNOACTIVATE)
        thread.start()
        pump(ready.is_set, 7)
        h = host._hwnd
        assert not g.IsWindowVisible(h) and not g.GetParent(h)
        dpi = host._win.dpi(parent)
        for i in range(20):
            for j, (w,height) in enumerate(((360,240),(800,540))):
                seq = i*3+j+1
                assert host.set_viewport(parent_hwnd=parent,x=16,y=52,width=w,height=height,
                                         dpi=dpi,visible=True,seq=seq)
                if not i and not j:
                    box = g.GetParent(h)
                    assert box and box != parent and host._win.owner(box) == os.getpid()
                assert g.GetParent(h)==box and g.GetParent(box)==parent and g.IsWindowVisible(h)
                assert g.GetClientRect(box)==(0,0,w,height)
                assert g.ScreenToClient(parent, g.ClientToScreen(h,(0,0)))==(16,52)
                assert g.GetWindowLong(h,c.GWL_STYLE)&c.WS_CHILD
                assert not g.GetWindowLong(h,c.GWL_EXSTYLE)&c.WS_EX_APPWINDOW
                assert g.GetClientRect(h)==(0,0,w,height),g.GetClientRect(h)
                host.detach_view(seq=seq-1)
                assert host.visible
            host.detach_view(seq=seq+1)
            assert not g.IsWindowVisible(h) and g.GetParent(h)==box and g.GetParent(box)==parent
        print('Win32 child: 20 cycles; dpi',dpi,'pid',events[0][1])
    finally:
        stop.set()
        try:
            pump(lambda:not thread.is_alive(),17)
            if result == [True] and 'box' in locals():
                pump(lambda:not g.IsWindow(box),2)
        finally:
            g.DestroyWindow(parent)
    assert result==[True] and [e[0] for e in events]==['process','window_ready','world_ready','saving','save_complete'],(result,events)
    assert not g.IsWindow(h)
    print('mc_native_check OK (synthetic IPC, HWND released)')


if __name__=='__main__':
    if os.name!='nt':
        print('mc_native_check SKIP: Windows only')
    elif sys.argv[1:]==['--child']:
        client()
    else:
        check()
