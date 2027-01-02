"""把可证明是单一 HTTPS 读取的请求收窄为宿主下载；不执行 curl 或解释任何脚本。"""
import http.client
import os
import re
import tempfile
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path

import tempstore
import updater
from . import project_tools, workspace
from .board import require

TITLE = '下载文件'
QUERY = '查询下载来源'
_LIMIT = 1 << 30
# 不复用安装器、脚本、动态库、配置文件、项目源码等目标。
_GROUPS = {suffix: group for group, suffixes in (
    ('依赖包', 'zip jar aar gz tgz xz bz2 tar 7z whl nupkg'),
    ('校验文件', 'sha256 sha512 sha1 md5 asc sig'),
    ('媒体资源', 'png jpg jpeg webp gif ogg wav flac mp3 mp4 webm'),
    ('资料', 'txt pdf csv')) for suffix in suffixes.split()}


@dataclass(frozen=True)
class Request:
    url: str
    host: str
    path: Path | None
    group: str
    directory: tuple
    limit: int
    seconds: int
    head: bool
    report: str

    def preview(self):
        if self.path:
            return TITLE, f'{self.url}\n新建：{self.path}\n上限：{self.limit} 字节'
        return QUERY, f'{self.url}\n仅获取' + ('响应头' if self.head else '响应正文')

    def scope(self):
        label = f'仅该员工从 https://{self.host} '
        if self.path:
            label += f'下载{self.group}到 {self.path.parent}，不覆盖、不执行，单文件最多 1 GiB'
        else:
            label += '查询响应头或读取最多 1 MiB 的正文，不写文件'
        return ['https-v1', self.host, self.group, self.directory], label


def _parse(room, args):
    # 只接收固定子集。无默认配置、认证、表单、上传、重定向、通配展开或任意输出模板。
    if (room.get('level') != workspace.FULL_ACCESS or room.get('deny_files') or
            set(args) - {'program', 'arguments', 'folder', 'cwd', 'timeout'} or
            args.get('program', '').lower() not in ('curl', 'curl.exe')):
        return
    argv = args.get('arguments')
    if not isinstance(argv, list) or not 1 <= len(argv) <= 32 or not all(isinstance(x, str) for x in argv):
        return
    url = argv[-1]
    if (len(url) > 2048 or not re.fullmatch(r'https://[a-zA-Z0-9.-]+(?::443)?/[a-zA-Z0-9_./+~-]+', url)
            or workspace.PRIVATE_PATH.search(url)):
        return
    host = urllib.parse.urlsplit(url).hostname
    if not re.fullmatch(r'(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}', host or ''):
        return
    if host.endswith(('.local', '.localhost', '.internal', '.lan')):
        return
    flags = iter(argv[:-1])
    head = False
    output = report = ''
    limit, seconds = _LIMIT, 86400  # 外层已限制操作时长，显式 --max-time 可进一步缩短。
    for flag in flags:
        if flag in ('--silent', '--show-error', '--fail', '--no-clobber', '--create-dirs', '--disable'):
            continue
        if flag == '--head' or re.fullmatch(r'-[fsSIq]+', flag):
            head |= flag == '--head' or 'I' in flag
        elif flag in ('--max-filesize', '--max-time'):
            value = next(flags)
            if not re.fullmatch('[1-9][0-9]{0,9}', value):
                return
            if flag == '--max-time':
                seconds = int(value)
            else:
                limit = int(value)
                if limit > _LIMIT:
                    return
        elif flag in ('-o', '--output') and not output:
            output = next(flags)
            if not output or output.startswith('-'):
                return
        elif flag in ('-w', '--write-out') and not report:
            report = next(flags)
            if report not in ('%{size_download}', '%{size_download} %{filename_effective}'):
                return
        else:
            return
    if not output:
        if not report:
            return Request(url, host, None, '查询', (), min(limit, 1 << 20), seconds, head, '')
        return
    if head or workspace.PRIVATE_PATH.search(output):
        return
    folder = args.get('folder') or 'D1'
    base = workspace.root(room, folder)
    raw = Path(output)
    if not raw.is_absolute():
        raw = base / (args.get('cwd') or '.') / raw
    relative = raw.relative_to(base)
    # 即使 L5 也按普通挂载规则排除跨区、链接、设备、隐藏路径。目录身份在发布前重验。
    path = workspace.resolve(dict(room, level=2), str(relative), folder)
    group = _GROUPS.get(path.suffix[1:].lower())
    if not group or os.path.lexists(path) or not path.parent.is_dir() or workspace.PRIVATE_PATH.search(str(path)):
        return
    info = path.parent.stat()
    return Request(url, host, path, group, (str(path.parent), info.st_dev, info.st_ino), limit, seconds, False, report)


def parse(room, args):
    try:
        return _parse(room, args)
    except (ValueError, TypeError, AttributeError, OSError, RuntimeError, StopIteration):
        return None


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _open(request, timeout):
    # 走系统代理及联网策略，不使用更新程序专用直连路线，也不跨站重定向。
    opener = urllib.request.build_opener(_NoRedirect())
    return opener.open(urllib.request.Request(request.url, method='HEAD' if request.head else 'GET'), timeout=timeout)


def _publish(src, target, check):
    """临时区与工作区可能跨卷；独占创建，失败只清理本次创建的残件。"""
    created = None
    try:
        with src.open('rb') as reader, target.open('xb') as writer:
            created = os.fstat(writer.fileno())
            while chunk := reader.read(1 << 20):
                check()
                writer.write(chunk)
            check()
    except BaseException:
        if created:
            try:
                if os.path.samestat(created, target.lstat()):
                    target.unlink()
            except OSError:
                pass
        raise


def execute(request, room, args, approve, cancel, timeout):
    require(approve and approve(*request.preview()), '用户拒绝下载')
    deadline = time.monotonic() + min(timeout, request.seconds)

    def check(*_):
        project_tools._check(cancel)
        require(time.monotonic() < deadline, '下载超时')

    def current():
        check()
        require(parse(room, args) == request, '下载目标或权限已变化，未覆盖文件')

    def fetch():
        check()
        return _open(request, max(.1, deadline - time.monotonic()))

    try:
        current()
        if request.head:
            with fetch() as response:
                body = str(response.headers).encode('utf8')[:65536]
        else:
            with tempfile.TemporaryDirectory(dir=tempstore.path('misc')) as folder:
                src = Path(folder) / 'result'
                updater.download_file(request.url, str(src), allowed_hosts={request.host}, max_download=request.limit,
                                      workers=1, progress=check, open_stream=fetch)
                current()
                if request.path:
                    _publish(src, request.path, check)
                    size = src.stat().st_size
                    body = (request.report.replace('%{size_download}', str(size)).replace(
                        '%{filename_effective}', str(request.path)) or f'已下载 {size} 字节：{request.path}').encode('utf8')
                else:
                    body = src.read_bytes()
    except (OSError, ValueError, http.client.HTTPException) as exc:
        return project_tools._result(1, {}, f'下载未完成：{exc}')
    out = project_tools._Capture()
    out.add(body)
    return project_tools._result(0, {'stdout': out})
