"""
ProxyController:把规则库,过滤代理,系统代理拼成一个对象,NetGuard 只和它打交道.

    start()         启动过滤代理，把最新用户配置保存为上游
    set_online(b)   联网时交还系统代理，离线时按名单过滤
    stop(restore)   关掉代理,并还原系统代理
"""

import ipaddress
import os
import threading
import time
from collections import deque

from .browserurl import Watcher
from .browserblock import BlockPageWatcher
from .rules import RuleStore, MODE_BLACKLIST, DEFAULT_TEMPLATE
from .server import FilterProxy, DEFAULT_PORT
from .sysproxy import SystemProxy
from .upgate import UpGate, UpResolver
from .upstream import route_for_url


class ProxyController:

    def __init__(self, data_dir: str, port: int = DEFAULT_PORT, rules: RuleStore = None,
                 sysproxy: SystemProxy = None, mode_getter=None, dev_getter=None, bypass_pid=None):
        self.rules = rules or RuleStore(os.path.join(data_dir, "net_rules.json"),
                                         template=DEFAULT_TEMPLATE)
        self.sys = sysproxy or SystemProxy(os.path.join(data_dir, "sysproxy_backup.json"))
        if dev_getter:
            self.rules.dev_getter = dev_getter
        # 按 UP 主区分 (MECHANICS 4.8): 浏览器此刻开着哪个页面, 由地址栏告诉规则库; 没有 UP 主名单时一次都不会去扫
        self.up = UpResolver(names_path=os.path.join(data_dir, "up_names.json"))
        self.rules.up_probe = UpGate(Watcher(), self.up)
        self.preferred_port = port
        self._mode_getter = mode_getter or (lambda: MODE_BLACKLIST)
        self._bypass_pid = bypass_pid
        self.online = False
        self.allowed = 0
        self.blocked = 0
        self.events = deque(maxlen=200)
        self.event_seq = 0
        self._server = None
        self._lock = threading.RLock()
        self._route_settings = None
        self._route_ports = set()
        self._block_pages = None

    @property
    def running(self) -> bool:
        return bool(self._server and self._server.running)

    @property
    def port(self) -> int:
        return self._server.port if self._server else self.preferred_port


    @property
    def filter_mode(self) -> str:
        return self._mode_getter()

    def _decide(self, host, exe):
        return self.rules.decide(host, exe, self.online, self.filter_mode)

    def _sync_route_settings(self):
        settings = self.sys.user_settings()
        if settings != self._route_settings:
            self._route_settings = settings
            self._route_ports.clear()
        return settings

    def _upstream(self, url):
        with self._lock:
            settings = self._sync_route_settings()
        upstream = route_for_url(settings, url)
        if upstream and self._is_loopback(upstream[0]):
            if upstream[1] == self.port:
                raise OSError("upstream points to the OIT filter")
            with self._lock:
                if settings == self._route_settings:
                    self._route_ports.add(upstream[1])
        return upstream

    @staticmethod
    def _is_loopback(host):
        if host.rstrip(".").lower() == "localhost":
            return True
        try:
            addr = ipaddress.ip_address(host)
        except ValueError:
            return False
        return (getattr(addr, "ipv4_mapped", None) or addr).is_loopback

    def upstream_ports(self):
        with self._lock:
            self._sync_route_settings()
            return set(self._route_ports)

    def _on_event(self, host, exe, allow, why):
        if allow:
            with self._lock:
                self.allowed += 1
            return
        with self._lock:
            self.blocked += 1
            pages = self._block_pages
            now = time.time()
            last = self.events[-1] if self.events else None
            if last and last["host"] == host and last["exe"] == exe and now - last["ts"] < 2:
                last["count"] += 1
            else:
                self.event_seq += 1
                self.events.append({"ts": now, "host": host, "exe": exe,
                                    "why": why, "count": 1})
        if pages is not None:
            pages.denied(host, exe, why)


    def start(self):
        with self._lock:
            if not self.running:
                srv = FilterProxy(self._decide, port=self.preferred_port,
                                  route_upstream=self._upstream, on_event=self._on_event,
                                  bypass_pid=self._bypass_pid)
                srv.start()
                self._server = srv
                self._block_pages = BlockPageWatcher(self._decide, srv.block_page_url)
            self.sys.install("127.0.0.1", self._server.port)

    def set_online(self, online: bool):
        with self._lock:
            self.online = bool(online)
            if online:
                self.sys.restore()
                self._route_ports.clear()

    def stop(self, restore: bool = True):
        with self._lock:
            if restore:
                self.sys.restore()
            if self._block_pages is not None:
                self._block_pages.stop()
                self._block_pages = None
            srv, self._server = self._server, None
            if srv is not None:
                srv.stop()
            self._route_ports.clear()


def _selftest():
    import tempfile
    d = tempfile.mkdtemp()
    from .sysproxy import MemoryBackend
    be = MemoryBackend({"ProxyEnable": 0})
    c = ProxyController(d, port=0, sysproxy=SystemProxy(os.path.join(d, "bk.json"), be))
    c.start()
    assert c.running and be.state["ProxyServer"] == f"127.0.0.1:{c.port}"
    c.start()
    c.set_online(True)
    assert be.state == {"ProxyEnable": 0}
    vpn = {"ProxyEnable": 1, "ProxyServer": "127.0.0.1:7890", "ProxyOverride": "*.internal"}
    be.state = vpn.copy()
    c.set_online(True)
    assert be.state == vpn
    c.set_online(False)
    c.start()
    assert c._upstream("https://example.test/") == ("127.0.0.1", 7890)
    assert c._upstream("https://host.internal/") is None
    c.stop()
    assert not c.running and be.state == vpn
    return "netproxy.controller selftest OK"


if __name__ == "__main__":
    import os as _os, sys as _sys
    _sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))
    import tempstore
    tempstore.autosession()      # 自检的临时文件进 %TEMP%\OIT 的会话目录, 退出即删 (tempstore.py)
    print(_selftest())
