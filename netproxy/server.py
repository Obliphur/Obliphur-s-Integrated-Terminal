"""
本地过滤代理(HTTP 代理 + HTTPS CONNECT 隧道,不解密 HTTPS)
──────────────────────────────────────────────────────────
· 域名取自 CONNECT 目标 / 绝对 URI / Host 头,不碰加密内容.
· 每条连接先查进程名(procinfo),再交给 decide(host, exe) 判定;拒绝就回 403.
· 浏览器不能显示 CONNECT 的 403 正文; browserblock 将前台被拦页面转到本机提示页.
· 若给了 upstream(用户原来的 HTTP 代理),放行的流量转给它而不是直连.
· 每个请求一条连接(强制 Connection: close),实现简单,没有连接复用的状态要维护.
"""

import select
import secrets
import socket
import threading
import time
from urllib.parse import urlsplit
from html import escape

from i18n import tr

from . import procinfo

DEFAULT_PORT = 17890
HEAD_LIMIT = 64 * 1024
CONNECT_TIMEOUT = 10.0
SEND_TIMEOUT = 2.0
IDLE_TIMEOUT = 300.0
RECHECK_EVERY = 1.0          # 已建立的连接每隔多久重新过一遍规则

_REASON_ZH = {
    "offline": "当前离线,只放行网站白名单",
    "blockall": "当前离线,全屏蔽",
    "ban": "合约的网络禁令: 这个软件 / 网站禁止联网",
    "blacklist-app": "该应用在黑名单中",
    "blacklist-domain": "该网站在黑名单中",
    "not-whitelisted-up": "该页面不属于 UP 主白名单里的 UP 主",
    "self": "禁止回环到代理自身",
}
_HOP_HEADERS = {"proxy-connection", "connection", "keep-alive", "proxy-authorization",
                "proxy-authenticate", "te", "trailer", "upgrade"}


def split_hostport(target: str, default_port: int):
    target = target.strip()
    if target.startswith("["):
        end = target.find("]")
        host = target[1:end] if end > 0 else target
        rest = target[end + 1:] if end > 0 else ""
        port = rest[1:] if rest.startswith(":") else ""
    else:
        host, _, port = target.rpartition(":")
        if not host:
            host, port = target, ""
    return host.strip().lower(), (int(port) if port.isdigit() else default_port)


class FilterProxy:

    def __init__(self, decide, host: str = "127.0.0.1", port: int = DEFAULT_PORT,
                 upstream=None, on_event=None, max_conns: int = 256, bypass_pid=None,
                 route_upstream=None):
        self.decide = decide
        self.host = host
        self.preferred_port = port
        self.port = port
        self.upstream = upstream or (lambda: None)
        self.route_upstream = route_upstream or (lambda url: self.upstream())
        self.on_event = on_event or (lambda *a, **k: None)
        self.bypass_pid = bypass_pid
        self._sem = threading.BoundedSemaphore(max_conns)
        self._sock = None
        self._thread = None
        self._stop = threading.Event()
        self._pages = {}
        self._pages_lock = threading.Lock()
        self._active_socks = set()
        self._active_lock = threading.Lock()

    def _track_sock(self, sock):
        with self._active_lock:
            self._active_socks.add(sock)

    def _untrack_sock(self, sock):
        with self._active_lock:
            self._active_socks.discard(sock)

    @property
    def running(self) -> bool:
        return bool(self._thread and self._thread.is_alive() and not self._stop.is_set())


    def start(self) -> int:
        if self.running:
            return self.port
        self._stop.clear()
        last = None
        for offset in range(0, 21):
            port = self.preferred_port + offset if self.preferred_port else 0
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            try:
                s.bind((self.host, port))
                s.listen(128)
            except OSError as e:
                s.close()
                last = e
                if not self.preferred_port:
                    break
                continue
            self._sock = s
            self.port = s.getsockname()[1]
            self._thread = threading.Thread(target=self._accept_loop, daemon=True,
                                            name="oit-filter-proxy")
            self._thread.start()
            return self.port
        raise OSError(f"cannot bind filter proxy: {last}")

    def stop(self):
        self._stop.set()
        with self._pages_lock:
            self._pages.clear()
        s, self._sock = self._sock, None
        if s is not None:
            try:
                s.close()
            except OSError:
                pass
        with self._active_lock:
            socks = list(self._active_socks)
            self._active_socks.clear()
        for sock in socks:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                sock.close()
            except OSError:
                pass

    def _accept_loop(self):
        s = self._sock
        while not self._stop.is_set():
            try:
                cli, addr = s.accept()
            except OSError:
                break
            if not self._sem.acquire(blocking=False):
                cli.close()
                continue
            threading.Thread(target=self._serve, args=(cli, addr), daemon=True).start()


    def _serve(self, cli, addr):
        try:
            self._handle(cli, addr)
        except Exception:
            pass
        finally:
            try:
                cli.close()
            except OSError:
                pass
            self._sem.release()

    @staticmethod
    def _read_head(sock):
        buf = b""
        while b"\r\n\r\n" not in buf:
            if len(buf) > HEAD_LIMIT:
                return None, b""
            try:
                chunk = sock.recv(8192)
            except OSError:
                return None, b""
            if not chunk:
                return None, b""
            buf += chunk
        head, _, rest = buf.partition(b"\r\n\r\n")
        return head, rest

    def _reply(self, cli, code: int, reason: str, body_text: str = "", why: str = "", title: str = ""):
        body = (f"<html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width'>"
                f"<title>{escape(title or str(code))}</title></head><body "
                f"style='font-family:sans-serif;margin:3em'><h2>{escape(title) if title else f'{code} {reason}'}</h2>"
                f"<p>{body_text}</p><p style='color:#888'>Obliphur's Integrated Terminal</p>"
                f"</body></html>").encode("utf-8")
        head = (f"HTTP/1.1 {code} {reason}\r\nContent-Type: text/html; charset=utf-8\r\n"
                f"Content-Length: {len(body)}\r\nConnection: close\r\n"
                f"Cache-Control: no-store\r\nX-Content-Type-Options: nosniff\r\n"
                f"Referrer-Policy: no-referrer\r\n"
                f"Content-Security-Policy: default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'\r\n"
                f"X-OIT-Reason: {why}\r\n\r\n").encode("latin-1")
        try:
            cli.sendall(head + body)
        except OSError:
            pass

    def _deny(self, cli, host, why, original=""):
        msg = escape(tr(_REASON_ZH.get(why, why)))
        text = f"{escape(tr('已拦截'))}: <b>{escape(host)}</b><br>{msg}"
        if original:
            text += f"</p><p><a href='{escape(original, quote=True)}'>{escape(tr('重新访问'))}</a>"
        self._reply(cli, 403, "Forbidden", text, why, tr("OIT 已拦截此网站"))

    def block_page_url(self, host, why, original):
        """提示页只放在内存里, 随机地址不能用来代理任意目标或改规则."""
        with self._pages_lock:
            if len(self._pages) >= 256:
                self._pages.pop(next(iter(self._pages)))
            token = secrets.token_urlsafe(24)
            self._pages[token] = (host, why, original)
        return f"http://127.0.0.1:{self.port}/oit-block/{token}"

    def _local_page(self, cli, method, host, port, path):
        if host != "127.0.0.1" or port != self.port or not path.startswith("/oit-block/"):
            return False
        with self._pages_lock:
            page = self._pages.get(path.removeprefix("/oit-block/"))
        if method != "GET" or page is None:
            self._reply(cli, 404, "Not Found")
        else:
            self._deny(cli, *page[:2], original=page[2])
        return True

    def _dial(self, host: str, port: int):
        return socket.create_connection((host, port), timeout=CONNECT_TIMEOUT)

    def _open_tunnel(self, host: str, port: int):
        """到目标的 TCP 通道:有上游代理就用 CONNECT 穿过去,否则直连."""
        hp = f"[{host}]:{port}" if ":" in host else f"{host}:{port}"
        authority = f"[{host}]" if ":" in host else host
        if port != 443:
            authority = hp
        up = self.route_upstream(f"https://{authority}/")
        if not up:
            s = self._dial(host, port)
            s.settimeout(None)      # 10 秒只管建立连接; 之后和客户端一侧一样阻塞, 由 _relay 管空闲
            return s
        s = self._dial(up[0], up[1])
        try:
            s.sendall(f"CONNECT {hp} HTTP/1.1\r\nHost: {hp}\r\n\r\n".encode("latin-1"))
            head, rest = self._read_head(s)
            if head is None or b" 200" not in head.split(b"\r\n", 1)[0]:
                raise OSError("upstream refused CONNECT")
            if rest:
                raise OSError("unexpected data after upstream CONNECT")
            s.settimeout(None)
            return s
        except Exception:
            s.close()
            raise

    def _is_self(self, host: str, port: int) -> bool:
        return port == self.port and (host in ("localhost", "::1") or host.startswith("127."))

    def _decide(self, host: str, exe: str, pid: int = 0):
        if self.bypass_pid and pid:
            try:
                if self.bypass_pid(pid):
                    return True, "release"
            except Exception:
                pass
        return self.decide(host, exe)

    def _handle(self, cli, addr):
        cli.settimeout(15)
        head, rest = self._read_head(cli)
        if head is None:
            return
        lines = head.split(b"\r\n")
        try:
            method, target, version = lines[0].decode("latin-1").split(" ", 2)
        except ValueError:
            self._reply(cli, 400, "Bad Request")
            return
        pid, exe = procinfo.client_info(addr[1], self.port)

        if method.upper() == "CONNECT":
            host, port = split_hostport(target, 443)
            allow, why = self._decide(host, exe, pid)
            if allow and self._is_self(host, port):
                allow, why = False, "self"
            self.on_event(host, exe, allow, why)
            if not allow:
                self._deny(cli, host, why)
                return
            try:
                up = self._open_tunnel(host, port)
            except OSError:
                self._reply(cli, 502, "Bad Gateway", f"无法连接 {host}:{port}")
                return
            try:
                cli.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
                if rest:
                    up.sendall(rest)
                cli.settimeout(None)
                self._relay(cli, up, check=self._rechecker(host, exe, pid),
                            stop=self._stop, register=self._track_sock,
                            unregister=self._untrack_sock)
            finally:
                up.close()
            return

        headers = []
        host_header = ""
        for raw in lines[1:]:
            line = raw.decode("latin-1")
            name, _, value = line.partition(":")
            lname = name.strip().lower()
            if lname == "host":
                host_header = value.strip()
            if lname in _HOP_HEADERS:
                continue
            headers.append(line)

        if target.lower().startswith("http://"):
            u = urlsplit(target)
            host, port = (u.hostname or "").lower(), (u.port or 80)
            path = (u.path or "/") + (("?" + u.query) if u.query else "")
        elif target.startswith("/") and host_header:
            host, port = split_hostport(host_header, 80)
            path = target
        else:
            self._reply(cli, 400, "Bad Request", "不支持的请求目标")
            return
        if not host:
            self._reply(cli, 400, "Bad Request")
            return

        if self._local_page(cli, method, host, port, path):
            return

        allow, why = self._decide(host, exe, pid)
        if allow and self._is_self(host, port):
            allow, why = False, "self"
        self.on_event(host, exe, allow, why)
        if not allow:
            self._deny(cli, host, why)
            return

        authority = f"[{host}]" if ":" in host else host
        if port != 80:
            authority = f"{authority}:{port}"
        url = f"http://{authority}{path}"
        try:
            up_addr = self.route_upstream(url)
            if up_addr:
                up = self._dial(up_addr[0], up_addr[1])
                first = f"{method} {url} {version}"
            else:
                up = self._dial(host, port)
                first = f"{method} {path} {version}"
        except OSError:
            self._reply(cli, 502, "Bad Gateway", f"无法连接 {host}:{port}")
            return
        try:
            out = [first] + headers + ["Connection: close", "", ""]
            up.sendall("\r\n".join(out).encode("latin-1") + rest)
            up.settimeout(None)
            cli.settimeout(None)
            self._relay(cli, up, check=self._rechecker(host, exe, pid),
                        stop=self._stop, register=self._track_sock,
                        unregister=self._untrack_sock)
        finally:
            up.close()

    def _rechecker(self, host: str, exe: str, pid: int = 0):
        """已建立的隧道也要服从新规则:名单改了,联网会话结束了,下一秒内就掐断.
        (浏览器会把连接长期复用,只在建立时检查一次的话,新加的黑名单对已打开的站点无效.)"""
        def check() -> bool:
            allow, why = self._decide(host, exe, pid)
            if not allow:
                self.on_event(host, exe, False, why)
            return allow
        return check

    @staticmethod
    def _send_all(sock, data: bytes, stop=None, check=None, last_check: float = 0.0,
                  timeout: float = SEND_TIMEOUT):
        """分块发送并检查停止信号/规则重检，避免 sendall 永久阻塞。"""
        view = memoryview(data)
        sent = 0
        deadline = time.monotonic() + timeout
        while sent < len(view):
            if stop is not None and stop.is_set():
                return False, last_check
            now = time.monotonic()
            if check and now - last_check >= RECHECK_EVERY:
                last_check = now
                if not check():
                    return False, last_check
            remain = deadline - now
            if remain <= 0:
                return False, last_check
            wait = min(0.25, remain)
            try:
                _, writable, _ = select.select([], [sock], [], wait)
            except (OSError, ValueError):
                return False, last_check
            if not writable:
                continue
            try:
                n = sock.send(view[sent:])
            except socket.timeout:
                continue
            except OSError:
                return False, last_check
            if n <= 0:
                return False, last_check
            sent += n
            deadline = time.monotonic() + timeout
        return True, last_check

    @staticmethod
    def _relay(a, b, idle: float = IDLE_TIMEOUT, check=None, stop=None,
               register=None, unregister=None):
        if register:
            register(a)
            register(b)
        try:
            if stop is not None and stop.is_set():
                return
            for sock in (a, b):
                try:
                    sock.settimeout(SEND_TIMEOUT)
                except OSError:
                    pass
            peers = {a: b, b: a}
            last_active = last_check = time.monotonic()
            while peers:
                if stop is not None and stop.is_set():
                    return
                wait = RECHECK_EVERY if check else idle
                if stop is not None:
                    wait = min(wait, 0.25)
                try:
                    ready, _, _ = select.select(list(peers), [], [], wait)
                except (OSError, ValueError):
                    return
                now = time.monotonic()
                if stop is not None and stop.is_set():
                    return
                if check and now - last_check >= RECHECK_EVERY:
                    last_check = now
                    if not check():
                        return
                if not ready:
                    if now - last_active >= idle:
                        return
                    continue
                last_active = now
                for s in ready:
                    if s not in peers:
                        continue
                    try:
                        data = s.recv(65536)
                    except socket.timeout:
                        continue
                    except OSError:
                        data = b""
                    if not data:
                        other = peers.pop(s)
                        try:
                            other.shutdown(socket.SHUT_WR)
                        except OSError:
                            pass
                        continue
                    target = peers.get(s)
                    if target is None:
                        return
                    ok, last_check = FilterProxy._send_all(
                        target, data, stop=stop, check=check, last_check=last_check)
                    if not ok:
                        return
        finally:
            if unregister:
                unregister(a)
                unregister(b)
