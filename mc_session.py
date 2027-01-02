"""受管会话。回环通道只传窗口和生命周期事件，不把登录材料写入事件。"""
import json
import secrets
import select
import socket
import time

from mc_process import Child


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError('重复字段')
    return obj


class Channel:
    def __init__(self):
        self.session = secrets.token_hex(24)
        self.secret = secrets.token_hex(32)
        self.rx = self.tx = self.ack = 0
        self.window = self.ready = self.saved = False
        self.last = None
        self.stopping = False
        self.rejoining = False
        self.reconnects = 0

    def event(self, line, pid, host):
        if len(line) >= 4096:
            raise ValueError('帧过长')
        o = json.loads(line.decode('utf8'), object_pairs_hook=_unique)
        if not isinstance(o, dict) or type(o.get('v')) is not int or o['v'] != 1 or o.get('session') != self.session:
            raise ValueError('会话无效')
        n, kind = o.get('id'), o.get('type')
        if type(n) is not int or not self.rx < n < 2**63:
            raise ValueError('序号无效')
        if not self.rx or self.rejoining:
            if (kind != 'hello' or type(o.get('pid')) is not int or o['pid'] != pid or
                    not isinstance(o.get('secret'), str) or not o['secret'].isascii() or
                    not secrets.compare_digest(self.secret, o['secret'])):
                raise ValueError('握手无效')
            self.rejoining = False
            self.last = None
        elif kind == 'window_ready' and not self.window:
            host.attach(pid, o.get('hwnd'))
            self.window = True
        elif kind == 'world_ready' and self.window:
            self.ready = True
        elif kind == 'viewport_applied':
            ack = o.get('request_id')
            if type(ack) is not int or not self.ack < ack <= self.tx - int(self.stopping):
                raise ValueError('回执无效')
            self.ack = ack
        elif kind == 'save_complete' and self.stopping:
            self.saved = True
        elif kind == 'error':
            raise RuntimeError('游戏启动或保存失败')
        elif kind != 'heartbeat':
            raise ValueError('事件顺序无效')
        self.rx = n
        return kind

    def send(self, peer, kind, **fields):
        self.tx += 1
        data = dict(v=1, session=self.session, id=self.tx, type=kind, **fields)
        peer.sendall((json.dumps(data) + '\n').encode('ascii'))

    def pump(self, server, child, host, stop, report):
        deadline = time.monotonic()+90
        while time.monotonic() < deadline:
            if child.wait(0) or stop.is_set():
                return False
            if not select.select([server], [], [], .15)[0]:
                continue
            peer, addr = server.accept()
            with peer:
                if addr[0] != '127.0.0.1':
                    continue
                peer.settimeout(1)
                try:
                    return self._receive(peer, child, host, stop, report)
                except (OSError, ValueError, RecursionError) as exc:
                    if not self.rx or self.rejoining:
                        continue
                    # 仅给已就绪、尚未要求保存的同一进程恢复传输；不重置双向序号。
                    if (not isinstance(exc, ConnectionError) or not self.ready or self.stopping
                            or self.reconnects >= 2 or stop.is_set()):
                        raise
                    self.rejoining = True
                    self.reconnects += 1
                    deadline = time.monotonic()+5
                    host.detach_view()
                    report('reconnecting')
        raise TimeoutError('桥握手超时')

    def _receive(self, peer, child, host, stop, report):
        buf = b''
        began = last = time.monotonic()
        while True:
            now = time.monotonic()
            # 关服刷盘使用独立宽限期，不被启动或心跳超时提前中断。
            if not self.stopping and not stop.is_set():
                if now-last > (12 if self.rx and not self.rejoining else 2) or (not self.ready and now-began > 240):
                    raise TimeoutError('游戏响应超时')
            elif stop.is_set() and (not self.rx or self.rejoining):
                return False
            if self.rx and not self.rejoining and not self.stopping:
                if stop.is_set():
                    self.send(peer, 'save_exit')
                    self.stopping = True
                    end = now+14
                    report('saving')
                elif self.window:
                    view = (host.visible, host.width, host.height)
                    if view != self.last:
                        self.send(peer, 'viewport', visible=view[0], width=view[1], height=view[2])
                        self.last = view
            if self.stopping and now >= end:
                return False
            if not select.select([peer], [], [], .1)[0]:
                if child.wait(0):
                    return False
                continue
            chunk = peer.recv(4096)
            if not chunk:
                raise ConnectionError('桥已断开')
            buf += chunk
            while b'\n' in buf:
                line, buf = buf.split(b'\n', 1)
                kind = self.event(line, child.pid, host)
                last = time.monotonic()
                if kind == 'hello' and self.ready:
                    report('world_ready')
                if kind in ('window_ready', 'world_ready') and not self.stopping:
                    report(kind)
                if self.saved:
                    if not child.clean_exit(max(0, end-time.monotonic())):
                        return False
                    report('save_complete')
                    return True
            if len(buf) >= 4096:
                raise ValueError('帧过长')


def run(args, directory, profile, host, stop, report):
    """未启动返回 None，未确认保存返回 False，确认保存且正常退出返回 True。"""
    try:
        if stop.is_set():
            return None
        channel = Channel()
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
            if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
                listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            listener.bind(('127.0.0.1', 0))
            listener.listen(4)
            if stop.is_set():
                return None
            child = Child(args, directory, dict(port=listener.getsockname()[1], session=channel.session,
                                                secret=channel.secret, profile=profile))
            try:
                report('process', child.pid)
                return channel.pump(listener, child, host, stop, report)
            finally:
                child.close()
    finally:
        host.close()
