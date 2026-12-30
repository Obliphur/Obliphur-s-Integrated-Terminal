"""外部命令前后观察项目文件，不运行命令、不存正文、不签发写入回执。

两次采样之间也可能有用户或其他节点写入；差异只提示复核，不能证明因果、
执行成功或授权覆盖。未观察到差异也不能证明无副作用（包括工作目录外）。
"""
from collections import deque
from dataclasses import dataclass, field
import hashlib
import os
from pathlib import Path
import stat
import time

from . import areas, workspace

MAX_ENTRIES = 1536
MAX_FILES = 512
MAX_DEPTH = 8
MAX_FILE_BYTES = 512 * 1024
MAX_BYTES = 8 * 1024 * 1024
MAX_SECONDS = 0.4
MAX_CHANGES = 64

# 这些名称不属于观察对象，连 L5 也不主动读取。链接、离线占位文件等同样不跟随。
_EXCLUDED = {'__pycache__', 'node_modules', 'venv', 'site-packages', 'windows', 'system32',
             'program files', 'program files (x86)', 'programdata', 'system volume information',
             'config_local.py', 'ai_config.json', 'mcp_tools.json', 'local.properties',
             'id_rsa', 'id_ed25519', 'id_ecdsa', 'id_dsa', 'private', 'ssh', 'gnupg',
             'auth.json', 'ntuser.dat', 'passwd', 'shadow', 'keychains', 'login data'}
_PRIVATE = ('credential', 'password', 'secret', 'token', 'api_key', 'apikey', 'private_key', 'cookie', '.env.')
_SUFFIXES = ('.pem', '.key', '.pfx', '.p12', '.kdbx', '.jks', '.keystore', '.env',
             '.db', '.sqlite', '.sqlite3', '.pyc')
_UNSAFE_ATTRS = (stat.FILE_ATTRIBUTE_HIDDEN | stat.FILE_ATTRIBUTE_SYSTEM |
                 stat.FILE_ATTRIBUTE_REPARSE_POINT | stat.FILE_ATTRIBUTE_OFFLINE |
                 0x40000 | 0x400000)  # Windows：打开或读取时需召回内容
_ERRORS = (OSError, ValueError, RuntimeError, TypeError, KeyError, IndexError, OverflowError)


def _excluded(name):
    name = name.casefold()
    if os.name == 'nt':
        reserved = os.path.isreserved(name) if hasattr(os.path, 'isreserved') else Path(name).is_reserved()
        if reserved:
            return True
    return (name.startswith(('.', '$')) or name.endswith((' ', '.', *_SUFFIXES)) or
            name in _EXCLUDED or ':' in name or not name.isprintable() or
            any(word in name for word in _PRIVATE))


def _project(path):
    """在解析前拒绝网络路径、链接祖先、系统树及过宽的目录；解析后再核对。"""
    if (not path.is_absolute() or str(path).startswith(('\\\\', '//')) or
            len(str(path)) > 1024 or len(path.parts) > 48 or not path.name):
        return False
    if os.name == 'nt':
        import ctypes
        if ctypes.windll.kernel32.GetDriveTypeW(path.anchor) not in (2, 3, 6):
            return False
    parts = [p.casefold() for p in path.parts[1:]]
    if (any(_excluded(p) for p in parts) or Path.home().is_relative_to(path) or
            (parts[0] in ('users', 'home') and len(parts) <= 2) or
            parts[-1] in ('desktop', 'documents', 'downloads', 'pictures', 'music', 'videos', 'temp', 'tmp') or
            (os.name != 'nt' and parts[0] in ('bin', 'boot', 'dev', 'etc', 'lib', 'proc', 'root',
                                               'run', 'sbin', 'sys', 'usr', 'var', 'opt'))):
        return False
    for key in ('SystemRoot', 'ProgramFiles', 'ProgramFiles(x86)', 'ProgramData', 'APPDATA'):
        if os.environ.get(key) and path.is_relative_to(Path(os.environ[key])):
            return False
    if 'appdata' in parts:
        # 仅允许 Local/Temp 下的具体项目，不遍历应用数据或临时目录本身。
        rest = parts[parts.index('appdata') + 1:]
        if rest[:2] != ['local', 'temp'] or len(rest) <= 2:
            return False
    probe = Path(path.anchor)
    for part in path.parts[1:]:
        probe /= part
        info = probe.lstat()
        mask = _UNSAFE_ATTRS
        if part.casefold() == 'appdata':
            mask &= ~stat.FILE_ATTRIBUTE_HIDDEN
        if not stat.S_ISDIR(info.st_mode) or getattr(info, 'st_file_attributes', 0) & mask:
            return False
    return True


@dataclass(frozen=True)
class _Scope:
    level: int
    folder: str
    cwd: str
    base: Path | None
    root: Path
    identity: tuple

    def reference(self, path):
        return path.relative_to(self.base).as_posix() if self.base else str(path)


def _scope(room, folder, cwd):
    level = room.get('level', 0)
    mounts = room.get('mounts') or []
    if (type(level) is not int or level != areas.FULL_ACCESS or room.get('deny_files') or
            not isinstance(folder, str) or not isinstance(cwd, str) or len(cwd) > 1024 or
            len(mounts) > 24 or (not mounts and not cwd)):
        return None
    sub = Path(cwd or '.')
    if '..' in sub.parts or (sub.anchor and not sub.is_absolute()):
        return None
    base = None
    if mounts:
        folder = folder or 'D1'
        if folder not in areas.aliases(room):
            return None
        base = Path(mounts[int(folder[1:]) - 1])
        if sub.is_absolute() and not sub.is_relative_to(base):
            # run_program 对绝对 cwd 仍可能补上默认 D1，按实际挂载重映射。
            matches = [(i, Path(m)) for i, m in enumerate(mounts, 1) if sub.is_relative_to(Path(m))]
            if not matches:
                return None
            i, base = matches[0]
            folder = 'D' + str(i)
    candidate = base / sub if base else sub
    if not _project(candidate):
        return None
    root = workspace.resolve(room, cwd, folder)
    if root != candidate and not _project(root):
        return None
    if base:
        base = workspace.root(room, folder)
        if not root.is_relative_to(base):
            return None
    info = root.lstat()
    return _Scope(level, folder if base else '', cwd, base, root, (info.st_dev, info.st_ino))


@dataclass
class _Snapshot:
    scope: _Scope
    hashes: dict = field(default_factory=dict)
    listed: dict = field(default_factory=dict)
    partial: bool = False

    def absent(self, path):
        # 只有完整列举过的父目录才能证明缺失。超限、不可读、改成链接等均非删除。
        while path != self.scope.root:
            if path.parent in self.listed:
                return path not in self.listed[path.parent]
            path = path.parent
        return False


def _stamp(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_nlink


def _digest(path, info):
    flags = os.O_RDONLY | getattr(os, 'O_BINARY', 0) | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0)
    with os.fdopen(os.open(path, flags), 'rb', buffering=0) as stream:
        if _stamp(os.fstat(stream.fileno())) != _stamp(info):
            return None
        data = stream.read(info.st_size)
        if len(data) != info.st_size or _stamp(path.lstat()) != _stamp(info):
            return None
    return hashlib.sha256(data).hexdigest()


def _scan(room, scope, deadline):
    shot = _Snapshot(scope)
    pending = deque([(scope.root, 0)])
    entries = files = used = 0
    while pending:
        directory, depth = pending.popleft()
        if time.monotonic() >= deadline:
            shot.partial = True
            break
        try:
            # 不用 rglob、listdir 或整目录排序；上限也覆盖空目录和被过滤的条目。
            if workspace.resolve(room, scope.reference(directory), scope.folder) != directory:
                shot.partial = True
                continue
            children = set()
            with os.scandir(directory) as items:
                for item in items:
                    entries += 1
                    if entries > MAX_ENTRIES or time.monotonic() >= deadline:
                        shot.partial = True
                        return shot
                    if not _excluded(item.name) and item.name.casefold() != 'appdata':
                        children.add(directory / item.name)
            shot.listed[directory] = children
        except _ERRORS:
            shot.partial = True
            continue
        for path in sorted(children):
            if time.monotonic() >= deadline:
                shot.partial = True
                return shot
            try:
                if len(str(path)) > 1024:
                    shot.partial = True
                    continue
                info = path.lstat()
                if (getattr(info, 'st_file_attributes', 0) & _UNSAFE_ATTRS or
                        stat.S_ISLNK(info.st_mode) or info.st_dev != scope.identity[0]):
                    shot.partial = True
                    continue
                if stat.S_ISDIR(info.st_mode):
                    if depth < MAX_DEPTH:
                        pending.append((path, depth + 1))
                    else:
                        shot.partial = True
                    continue
                if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or
                        info.st_size > MAX_FILE_BYTES or used + info.st_size > MAX_BYTES):
                    shot.partial = True
                    continue
                if files >= MAX_FILES:
                    shot.partial = True
                    return shot
                files += 1
                used += info.st_size
                if workspace.resolve(room, scope.reference(path), scope.folder) != path:
                    shot.partial = True
                    continue
                digest = _digest(path, info)
                if digest:
                    shot.hashes[path] = digest
                else:
                    shot.partial = True
            except _ERRORS:
                shot.partial = True
    return shot


def before(room, args):
    """仅传入已授权工具的真实 folder/cwd；返回仅供本次 after 使用的内存状态。"""
    deadline = time.monotonic() + MAX_SECONDS
    try:
        if not isinstance(args, dict) or not isinstance(room, dict):
            return None
        scope = _scope(room, args.get('folder', ''), args.get('cwd', ''))
        if scope:
            return _scan(room, scope, deadline)
    except _ERRORS:
        pass
    return None


def task_summary(room, report, versions):
    """完整观察供复核；模型只接收当前节点已建立读写基线的文件名，不发送其他人的路径和哈希。"""
    relevant = []
    for change in report['changes']:
        try:
            path = workspace.resolve(room, change['path'], change['folder'])
        except _ERRORS:
            continue
        key = workspace.version_key(path)
        if any(prefix + key in versions for prefix in ('', 'partial:', 'reread:')):
            relevant.append([change['folder'], change['path'], change['kind']])
    if not relevant:
        return ''
    import json
    suffix = '（仅部分）' if report['partial'] or len(relevant) > 8 else ''
    return '工作区观察（来源不确定，不作写入凭证，请复核）' + suffix + '：' + json.dumps(relevant[:8], ensure_ascii=False)[:800]


def after(room, state):
    """差异沿用工作区路径和完整 SHA-256，缺失侧为 MISSING；不参与写入防重。"""
    result = dict(changes=[], partial=True, observed_only=True)
    if not isinstance(state, _Snapshot) or not isinstance(room, dict):
        return result
    deadline = time.monotonic() + MAX_SECONDS
    scope = state.scope
    try:
        if _scope(room, scope.folder, scope.cwd) != scope:
            return result
        current = _scan(room, scope, deadline)
    except _ERRORS:
        return result
    result['partial'] = state.partial or current.partial
    for path in sorted(state.hashes.keys() | current.hashes.keys()):
        old, new = state.hashes.get(path), current.hashes.get(path)
        if old == new or (not old and not state.absent(path)) or (not new and not current.absent(path)):
            continue
        if len(result['changes']) >= MAX_CHANGES:
            result['partial'] = True
            break
        kind = 'created' if not old else 'deleted' if not new else 'modified'
        result['changes'].append(dict(path=scope.reference(path), folder=scope.folder, kind=kind,
                                      before_sha=old or 'MISSING', after_sha=new or 'MISSING'))
    return result
