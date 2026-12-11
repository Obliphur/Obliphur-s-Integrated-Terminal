"""为已放行的请求选择用户的代理线路。"""

import atexit
import ctypes
import re
import sys
import threading
from ctypes import wintypes
from urllib.parse import urlsplit


def _bypasses(url, rules):
    host = url.hostname.rstrip(".").lower()
    port = url.port or (443 if url.scheme == "https" else 80)
    authority = f"[{host}]:{port}" if ":" in host else f"{host}:{port}"
    for rule in re.split(r"[;\s]+", rules.lower()):
        if not rule:
            continue
        if rule == "<local>":
            if "." not in host and ":" not in host:
                return True
            continue
        if "://" in rule:
            scheme, rule = rule.split("://", 1)
            if scheme != url.scheme:
                continue
        pattern = re.escape(rule).replace(r"\*", ".*").replace(r"\?", ".")
        if re.fullmatch(pattern, host) or re.fullmatch(pattern, authority):
            return True
    return False


def _http_endpoint(address):
    try:
        endpoint = urlsplit(address if "://" in address else f"http://{address}")
        port = endpoint.port
    except ValueError as exc:
        raise OSError("invalid upstream address") from exc
    if (endpoint.scheme != "http" or not endpoint.hostname or endpoint.username is not None
            or port == 0 or endpoint.path not in ("", "/") or endpoint.query or endpoint.fragment):
        raise OSError("unsupported upstream proxy")
    return endpoint.hostname, port or 80


def route_for_url(settings, url, resolve_pac=None):
    """返回 HTTP 代理地址或 None（直连）。PAC 失败时由过滤代理返回连接错误。"""
    if settings.get("AutoConfigURL"):
        return (resolve_pac or _pac_route)(settings["AutoConfigURL"], url)
    server = settings.get("ProxyServer")
    if settings.get("ProxyEnable") != 1 or not server:
        return None
    dest = urlsplit(url)
    if _bypasses(dest, settings.get("ProxyOverride") or ""):
        return None
    if "=" in server:
        entries = {}
        for part in server.split(";"):
            scheme, sep, address = part.partition("=")
            if sep:
                entries[scheme.strip().lower()] = address.strip()
        server = entries.get(dest.scheme)
    return _http_endpoint(server) if server else None


class _AutoProxyOptions(ctypes.Structure):
    _fields_ = [("flags", wintypes.DWORD), ("detect_flags", wintypes.DWORD),
                ("url", wintypes.LPCWSTR), ("reserved", ctypes.c_void_p),
                ("reserved_flags", wintypes.DWORD), ("auto_logon", wintypes.BOOL)]


class _ProxyInfo(ctypes.Structure):
    _fields_ = [("access_type", wintypes.DWORD), ("proxy", ctypes.c_void_p),
                ("bypass", ctypes.c_void_p)]


class _PacSession:
    def __init__(self):
        winhttp = ctypes.WinDLL("winhttp", use_last_error=True)
        winhttp.WinHttpOpen.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.LPCWSTR,
                                        wintypes.LPCWSTR, wintypes.DWORD)
        winhttp.WinHttpOpen.restype = wintypes.HANDLE
        winhttp.WinHttpCloseHandle.argtypes = (wintypes.HANDLE,)
        winhttp.WinHttpSetTimeouts.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_int,
                                               ctypes.c_int, ctypes.c_int)
        winhttp.WinHttpGetProxyForUrl.argtypes = (wintypes.HANDLE, wintypes.LPCWSTR,
                                                 ctypes.POINTER(_AutoProxyOptions), ctypes.POINTER(_ProxyInfo))
        self.free = ctypes.WinDLL("kernel32").GlobalFree
        self.free.argtypes = (ctypes.c_void_p,)
        self.free.restype = ctypes.c_void_p
        self.handle = winhttp.WinHttpOpen("OIT", 1, None, None, 0)  # WINHTTP_ACCESS_TYPE_NO_PROXY
        if not self.handle:
            raise ctypes.WinError(ctypes.get_last_error())
        self.winhttp = winhttp
        winhttp.WinHttpSetTimeouts(self.handle, 5000, 5000, 5000, 5000)
        atexit.register(winhttp.WinHttpCloseHandle, self.handle)

    def route(self, pac_url, url):
        options = _AutoProxyOptions(flags=2, url=pac_url)  # WINHTTP_AUTOPROXY_CONFIG_URL
        info = _ProxyInfo()
        try:
            if not self.winhttp.WinHttpGetProxyForUrl(self.handle, url, ctypes.byref(options), ctypes.byref(info)):
                raise ctypes.WinError(ctypes.get_last_error())
            if info.access_type == 1:  # WINHTTP_ACCESS_TYPE_NO_PROXY
                return None
            if info.access_type != 3 or not info.proxy:  # WINHTTP_ACCESS_TYPE_NAMED_PROXY
                raise OSError("no usable PAC route")
            first = re.split(r"[;\s]+", ctypes.wstring_at(info.proxy).strip(), maxsplit=1)[0]
            return _http_endpoint(first)
        finally:
            for pointer in (info.proxy, info.bypass):
                if pointer:
                    self.free(pointer)


_pac_lock = threading.Lock()
_session = None


def _pac_route(pac_url, url):
    if sys.platform != "win32":
        raise OSError("PAC requires WinHTTP")
    global _session
    with _pac_lock:
        if _session is None:
            _session = _PacSession()
    return _session.route(pac_url, url)
