"""受管游戏资源的安全下载器（任务书 M5）。

仅使用标准库；不访问外网，除非 gate(host) 明确返回 True。
所有跳转逐跳校验协议/端口/主机/公网地址；不泄露查询串。
"""
from __future__ import annotations

import hashlib
import http.client
import ipaddress
import os
import pathlib
import shutil
import socket
import ssl
import time
import urllib.parse


class DownloadError(Exception):
    """下载错误，中文文案。"""


class DownloadPolicyDenied(DownloadError):
    pass


class DownloadIntegrityError(DownloadError):
    pass


class DownloadSpaceError(DownloadError):
    pass


MAX_REDIRECTS = 5
MAX_ATTEMPTS = 4
CHUNK = 1 << 16


def _is_public_ip(addr: str) -> bool:
    try:
        ip = ipaddress.ip_address(addr)
    except ValueError:
        return False
    if not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_unspecified:
        return False
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None:
            return _is_public_ip(str(ip.ipv4_mapped))
    return True


class Downloader:
    def __init__(self, gate, root: pathlib.Path, timeout: float = 30.0):
        if not callable(gate):
            raise DownloadError("缺少联网授权回调")
        self.gate = gate
        # Windows 的 TEMP 可能是短路径；只允许根目录自身的别名，不放宽后代检查。
        self.base = pathlib.Path(root).absolute()
        self.root = self.base.resolve()
        self.timeout = timeout

    # ── 策略 ────────────────────────────────────────────────
    def check_url(self, url: str) -> urllib.parse.SplitResult:
        u = urllib.parse.urlsplit(url)
        if u.scheme != "https":
            raise DownloadPolicyDenied("仅允许 HTTPS 地址")
        if u.username is not None or u.password is not None:
            raise DownloadPolicyDenied("地址不得包含凭据")
        try:
            port = u.port
        except ValueError as e:
            raise DownloadPolicyDenied("端口无效") from e
        if port not in (None, 443):
            raise DownloadPolicyDenied("仅允许默认 HTTPS 端口")
        host = (u.hostname or "").lower()
        if not host:
            raise DownloadPolicyDenied("地址缺少主机")
        try:
            ok = bool(self.gate(host))
        except Exception as e:
            raise DownloadPolicyDenied("联网授权回调异常") from e
        if not ok:
            raise DownloadPolicyDenied("网络策略拒绝：" + host)
        return u

    def resolve(self, host: str, port: int = 443) -> str:
        try:
            infos = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
        except OSError as e:
            raise DownloadError("域名解析失败：" + host) from e
        addrs = []
        for info in infos:
            addr = info[4][0]
            if addr not in addrs:
                addrs.append(addr)
        if not addrs:
            raise DownloadError("域名没有可用地址：" + host)
        for addr in addrs:
            if not _is_public_ip(addr):
                raise DownloadPolicyDenied("目标地址不是公网地址：" + host)
        return addrs[0]

    # ── 单跳请求 ────────────────────────────────────────────
    def _open(self, url: str, headers: dict, method: str = "GET"):
        u = self.check_url(url)
        host = u.hostname.lower()
        addr = self.resolve(host, 443)
        ctx = ssl.create_default_context()
        conn = http.client.HTTPSConnection(host, 443, timeout=self.timeout, context=ctx)
        conn._create_connection = lambda address, timeout=None, source_address=None: socket.create_connection(
            (addr, 443), timeout=timeout, source_address=source_address)
        path = urllib.parse.urlunsplit(("", "", u.path or "/", u.query, ""))
        hdrs = {"User-Agent": "OIT-Resource/1", "Accept-Encoding": "identity"}
        hdrs.update(headers or {})
        try:
            conn.request(method, path, headers=hdrs)
            resp = conn.getresponse()
        except (OSError, ssl.SSLError, http.client.HTTPException) as e:
            conn.close()
            raise DownloadError("连接失败：" + type(e).__name__) from e
        return conn, resp, u

    # ── 下载 ────────────────────────────────────────────────
    def fetch(self, url: str, dest: pathlib.Path, size: int, sha256: str,
              cancel, progress=None, base: int = 0, total: int = 0) -> int:
        self._check_cancel(cancel)
        digest = sha256.lower() if isinstance(sha256, str) else ''
        if type(size) is not int or size < 0 or len(digest) != 64 or any(c not in '0123456789abcdef' for c in digest):
            raise DownloadIntegrityError("锁清单缺少有效大小或摘要")
        expected = size
        dest = pathlib.Path(dest)
        self._check_inside(dest)
        part = dest.with_name(dest.name + ".part")
        self._check_inside(part)
        dest.parent.mkdir(parents=True, exist_ok=True)
        last_err = None
        for attempt in range(MAX_ATTEMPTS):
            if cancel is not None and cancel.is_set():
                raise DownloadError("已取消")
            try:
                self._check_inside(part)
                self._attempt(url, part, expected, digest, cancel, progress, base, total)
                self._check_inside(dest)
                self._check_inside(part)
                self._check_cancel(cancel)
                os.replace(part, dest)
                return expected
            except (DownloadPolicyDenied, DownloadSpaceError):
                raise
            except DownloadIntegrityError as e:
                last_err = e
                try:
                    part.unlink()
                except OSError:
                    pass
            except (DownloadError, ConnectionError, TimeoutError, http.client.HTTPException) as e:
                last_err = e if isinstance(e, DownloadError) else DownloadError('传输中断，分片已保留')
                if cancel is not None and cancel.is_set():
                    raise DownloadError("已取消") from e
            if attempt + 1 < MAX_ATTEMPTS:
                delay = min(2.0 ** attempt, 8.0)
                if cancel is None:
                    time.sleep(delay)
                elif cancel.wait(delay):
                    raise DownloadError("已取消")
        raise last_err or DownloadError("下载失败")

    @staticmethod
    def _check_cancel(cancel):
        if cancel is not None and cancel.is_set():
            raise DownloadError('已取消')

    def _check_inside(self, path: pathlib.Path) -> None:
        p = path.resolve()
        raw = path.absolute()
        expected = self.root / raw.relative_to(self.base) if raw.is_relative_to(self.base) else raw
        if (self.root not in p.parents or p != expected or path.is_symlink()
                or (path.exists() and (not path.is_file() or path.stat().st_nlink != 1))):
            raise DownloadPolicyDenied("下载目标越出受管目录")

    def _attempt(self, url, part, expected, digest, cancel, progress, base, total):
        have = part.stat().st_size if part.is_file() else 0
        if have > expected:
            part.unlink(missing_ok=True)
            have = 0
        if have == expected and part.is_file():
            if self._digest(part, cancel) == digest:
                return
            part.unlink(missing_ok=True)
            have = 0
        headers = {}
        if have:
            headers["Range"] = "bytes=%d-" % have
        current = url
        for _ in range(MAX_REDIRECTS + 1):
            if cancel is not None and cancel.is_set():
                raise DownloadError("已取消")
            conn, resp, _u = self._open(current, headers)
            try:
                status = resp.status
                if status in (301, 302, 303, 307, 308):
                    loc = resp.getheader("Location")
                    if not loc:
                        raise DownloadError("跳转缺少目标")
                    current = urllib.parse.urljoin(current, loc)
                    self.check_url(current)
                    continue
                if status == 416 and have:
                    part.unlink(missing_ok=True)
                    raise DownloadIntegrityError("续传范围无效")
                if status == 200:
                    mode = "wb"
                    got = 0
                elif status == 206:
                    cr = resp.getheader("Content-Range") or ""
                    if not have or cr != f'bytes {have}-{expected-1}/{expected}':
                        raise DownloadError("续传响应范围不符")
                    mode = "ab"
                    got = have
                else:
                    raise DownloadError("服务器返回状态 %d" % status)
                self._stream(resp, part, mode, got, expected, cancel, progress, base, total, current)
                break
            finally:
                conn.close()
        else:
            raise DownloadError("跳转次数过多")
        if part.stat().st_size < expected:
            raise DownloadError('传输中断，分片已保留')
        if part.stat().st_size != expected:
            raise DownloadIntegrityError("大小校验不符")
        if self._digest(part, cancel) != digest:
            raise DownloadIntegrityError("摘要校验不符")
        self.check_url(current)

    def _stream(self, resp, part, mode, got, expected, cancel, progress, base, total, current):
        self._check_cancel(cancel)
        self._check_inside(part)
        # 续传只需剩余空间；若站点返回完整响应，可复用旧分片占用的空间。
        reclaim = part.stat().st_size if mode == 'wb' and part.is_file() else 0
        if shutil.disk_usage(part.parent).free + reclaim < expected - got:
            raise DownloadSpaceError('受管目录空间不足')
        with part.open(mode) as f:
            while True:
                self._check_cancel(cancel)
                # 长连接期间也跟随策略变化。拒绝后立即关闭连接，保留已收到的分片。
                self.check_url(current)
                try:
                    chunk = resp.read(CHUNK)
                except (OSError, http.client.HTTPException) as exc:
                    raise DownloadError('传输中断，分片已保留') from exc
                self._check_cancel(cancel)
                if not chunk:
                    break
                got += len(chunk)
                if got > expected:
                    raise DownloadIntegrityError("下载超出预期大小")
                f.write(chunk)
                if progress:
                    progress(base + got, total)

    @classmethod
    def _digest(cls, path: pathlib.Path, cancel=None) -> str:
        h = hashlib.sha256()
        cls._check_cancel(cancel)
        with path.open("rb") as f:
            for chunk in iter(lambda: f.read(CHUNK), b""):
                cls._check_cancel(cancel)
                h.update(chunk)
        cls._check_cancel(cancel)
        return h.hexdigest()
