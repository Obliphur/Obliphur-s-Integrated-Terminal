"""L5 开发工具。直接执行参数向量；项目代码与工具链仍须可信，不是沙箱。"""
import codecs
import hashlib
import json
import math
import os
from pathlib import Path
import queue
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time

from .areas import FULL_ACCESS
from .board import require


SIGNATURES = {
    'project_test': 'action?,runner?,target?,folder?,cwd?',
    'git': 'action,paths?,message?,remote?,branch?,folder?,cwd?',
}
DESCRIPTIONS = {
    'project_test': 'L5：action=discover 仅发现项目、命令和用例；run 测试，rerun 用 target 单项复测，build 构建，syntax 检查语法。runner 取发现结果中的名称',
    'git': 'L5：action=status/diff/staged/branch/log/upstream（只比对本地跟踪引用）；stage/commit 传 paths 文件数组，commit 另传 message；push 当前分支到 remote（默认 origin）。写操作须预览授权',
}
_BRIEF = 3000             # 每路原始字节，首尾各半
_FULL = 240 * 1024       # 两路和标题须一起放入 work_state 的 512000 字结果页
_FLAGS = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


class ProgramNotStarted(ValueError):
    """没有创建子进程，可以安全地修正调用。"""


class Result(str):
    def __new__(cls, text, full_text, metadata):
        obj = super().__new__(cls, text)
        obj.full_text = full_text
        obj.metadata = metadata
        return obj

    def __getnewargs__(self):
        return str(self), self.full_text, self.metadata


class _Capture:
    """两个有界缓冲区共享短、长预览；计数始终以解码前的字节为准。"""
    def __init__(self):
        self.head = bytearray()
        self.tail = bytearray()
        self.total = 0
        self.encoding = None
        self.pending = b''
        self.tail_prefix = None

    def _part(self, data, final=False):
        decoder = codecs.getincrementaldecoder(self.encoding or 'utf8')('replace')
        return decoder.decode(data, final), decoder.getstate()[0]

    def _decode(self, block):
        # 每路单独判别。先输出 ASCII，跨块的半个字符留待下块，不能直接当成 GBK。
        data = self.pending + block
        if self.encoding is None:
            try:
                text, used = codecs.utf_8_decode(data, 'strict', not block)
            except UnicodeDecodeError:
                self.encoding = 'gb18030'
            else:
                self.pending = data[used:]
                if not text.isascii():
                    self.encoding = 'utf8'
                return text
        text, self.pending = self._part(data, not block)
        return text

    def add(self, data):
        text = self._decode(data)
        self.total += len(data)
        n = _FULL // 2 - len(self.head)
        self.head.extend(data[:n])
        self.tail.extend(data[n:])
        if len(self.tail) > _FULL // 2:
            # 只保留截断处的半个字符，用来判定尾部首字是否完整。
            start = self.head if self.tail_prefix is None else self.tail_prefix
            self.tail_prefix = self._part(start + self.tail[:-(_FULL // 2)])[1]
            del self.tail[:-(_FULL // 2)]
        return text

    def text(self, size):
        data = self.head + self.tail
        if self.total <= size:
            return self._part(data, True)[0]
        half = size // 2
        head = self._part(data[:half])[0]
        before = data[:-half] if self.tail_prefix is None else self.tail_prefix + self.tail[:-half]
        pending = self._part(before)[1]
        tail = self._part(pending + data[-half:], True)[0]
        return head + f'\n…[已截断 {self.total-size} 字节]…\n' + tail[bool(pending):]


def _result(code, streams, note='', **info):
    meta = dict(exit_code=code, returncode=code, **info)
    for key, stream in streams.items():
        meta[key + '_bytes'] = stream.total
        meta[key + '_truncated_bytes'] = max(0, stream.total - _BRIEF)
        meta[key + '_full_truncated_bytes'] = max(0, stream.total - _FULL)
    meta['truncated_bytes'] = sum(max(0, s.total - _BRIEF) for s in streams.values())
    meta['full_truncated_bytes'] = sum(max(0, s.total - _FULL) for s in streams.values())

    def render(size):
        return f'退出码 {code}\n' + note + '\n'.join(
            f'[{key} · {s.total} 字节]\n{s.text(size)}' for key, s in streams.items())
    return Result(render(_BRIEF), render(_FULL), meta)


def _which(name):
    # Windows 的 which 可能隐式先搜当前目录。只查 PATH 中的绝对目录，
    # 也不把项目里的同名 git.exe 等当成系统工具。
    for folder in os.get_exec_path():
        if not os.path.isabs(folder):
            continue
        for suffix in ('.exe', '.com', '') if os.name == 'nt' else ('',):
            path = os.path.join(folder, name + suffix)
            if os.path.isfile(path) and os.access(path, os.X_OK):
                return path
    return None


def _command(command, cwd):
    require(isinstance(command, (tuple, list)) and command and
            all(isinstance(s, str) and '\0' not in s for s in command) and command[0].strip(),
            '请提供程序名及独立的字符串参数')
    name, *args = command
    if not cwd.is_dir():
        raise ProgramNotStarted('工作目录不存在')
    if os.path.dirname(name):
        exe = str(cwd / name)
        if os.name == 'nt' and not os.path.isfile(exe) and not Path(exe).suffix:
            exe += '.exe'
    else:
        exe = _which(name)
    if not exe or not os.path.isfile(exe) or not os.access(exe, os.X_OK):
        raise ProgramNotStarted(f'未找到程序 {name}，未执行。请检查路径或改用其他工具，搜索代码可用 git grep 或 Python。')
    # Windows 即使 shell=False 也可能隐式用 cmd 解释批处理文件。
    if os.name == 'nt' and Path(exe).suffix.lower() not in ('.exe', '.com'):
        raise ProgramNotStarted('请直接调用可执行文件，不能运行批处理。未启动；请先复用合法可用工具，或在授权隔离目录获取并核验可信工具，按官方支持方式直接调用，不得包装绕过限制。')
    program = Path(exe).stem.lower()
    require(program not in ('sudo', 'su', 'doas', 'pkexec', 'runas', 'gsudo', 'psexec', 'psexec64') and
            not (program in ('powershell', 'pwsh', 'cmd') and re.search(r'\b(?:runas|sudo|gsudo)\b', ' '.join(args), re.I)),
            '禁止请求提权运行')
    return [exe, *args]


def _stop(proc):
    if os.name == 'nt':
        if proc.poll() is None:
            try:
                kill = os.path.join(os.environ['SystemRoot'], 'System32', 'taskkill.exe')
                subprocess.run([kill, '/PID', str(proc.pid), '/T', '/F'], timeout=3, creationflags=_FLAGS,
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except (KeyError, OSError, subprocess.TimeoutExpired):
                pass
    else:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    if proc.poll() is None:
        proc.kill()
    proc.wait()


def _check(cancel):
    if cancel is not None and (cancel() if callable(cancel) else cancel.is_set()):
        raise ValueError('已取消')


def _capture(command, cwd, begin=None, *, cancel=None, progress=None, timeout=120, env=None):
    _check(cancel)
    require(type(timeout) in (int, float) and math.isfinite(timeout) and timeout > 0, '超时秒数必须为正数')
    cwd = cwd.absolute()
    command = _command(command, cwd)
    if re.fullmatch(r'(?:py|pythonw?(?:\d+(?:\.\d+)?t?)?)(?:\.exe)?', Path(command[0]).name, re.I):
        # 仅为直接启动的解释器指定管道编码，不修改宿主或调用方传入的环境。
        env = dict(os.environ if env is None else env, PYTHONIOENCODING='utf-8')
    if begin:
        begin()
    _check(cancel)
    try:
        proc = subprocess.Popen(command, cwd=cwd, env=env, shell=False, stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=_FLAGS,
                                start_new_session=os.name != 'nt')
    except OSError as exc:
        raise ProgramNotStarted(f'程序未能启动：{exc}') from exc
    deadline = time.monotonic() + timeout
    events = queue.Queue(maxsize=32)
    done = threading.Event()
    streams = {name: _Capture() for name in ('stdout', 'stderr')}

    def send(key, data):
        while not done.is_set():
            try:
                events.put((key, data), timeout=.1)
                return
            except queue.Full:
                pass

    def pump(key):
        with getattr(proc, key) as pipe:
            try:
                while not done.is_set() and (block := pipe.read1(16384)):
                    send(key, block)
            except OSError as exc:
                send(key, exc)
            finally:
                send(key, b'')

    # 主线程串行回调，不依赖换行；两路并发排空，避免只读其中一路导致死锁。
    readers = [threading.Thread(target=pump, args=(key,), daemon=True) for key in streams]
    try:
        for reader in readers:
            reader.start()
        active = len(readers)
        while active or proc.poll() is None:
            _check(cancel)
            left = deadline - time.monotonic()
            if left <= 0:
                raise ValueError(f'程序运行超时（{timeout} 秒）')
            try:
                key, block = events.get(timeout=min(.05, left))
            except queue.Empty:
                continue
            if isinstance(block, OSError):
                raise ValueError(f'读取 {key} 失败：{block}') from block
            if not block:
                active -= 1
            text = streams[key].add(block)
            if progress and text:
                progress(text)
        return proc.returncode, streams
    except BaseException:
        _stop(proc)
        raise
    finally:
        done.set()
        for reader in readers:
            if reader.ident is not None:
                reader.join(.3)


_SLOW_BUILD_HEADS = {'gradle', 'gradlew', 'gradlew.bat', 'cargo', 'mvn', 'mvnw', 'mvnw.cmd', 'dotnet', 'pytest'}
_SLOW_JS_HEADS = {'npm', 'npm.cmd', 'pnpm', 'pnpm.cmd', 'yarn', 'yarn.cmd'}
_SHELL_HEADS = {'powershell', 'powershell.exe', 'pwsh', 'pwsh.exe', 'cmd', 'cmd.exe'}
_SLOW_BUILD_RE = re.compile(r'(?:^|[\s/\\;&|])(?:gradlew?(?:\.bat)?|cargo|mvnw?(?:\.cmd)?|dotnet|pytest)(?:\s|$)|(?:^|\s)(?:npm|pnpm|yarn)(?:\.cmd)?\s+(?:run\s+)?(?:build|test)\b', re.I)


def _is_slow_build_command(command):
    if not command:
        return False
    parts = [str(p) for p in command if p is not None and str(p).strip()]
    if not parts:
        return False
    head = Path(parts[0]).name.lower()
    if head in _SLOW_BUILD_HEADS:
        return True
    if head in _SLOW_JS_HEADS and any(p.lower() in ('build', 'test') for p in parts[1:]):
        return True
    if head in _SHELL_HEADS and _SLOW_BUILD_RE.search(' '.join(parts[1:])):
        return True
    return _SLOW_BUILD_RE.search(' '.join(parts)) is not None


def _default_timeout(command, timeout=120):
    if timeout == 120 and _is_slow_build_command(command):
        return 480
    return timeout


def run(command, cwd, begin=None, *, cancel=None, progress=None, timeout=120, env=None):
    timeout = _default_timeout(command, timeout)
    return _result(*_capture(command, Path(cwd), begin, cancel=cancel, progress=progress, timeout=timeout, env=env))


def _read(path):
    if path.is_file() and not path.is_symlink():
        with path.open('rb') as f:
            return f.read(128 * 1024).decode('utf-8-sig', 'replace')
    return ''


def _discover(cwd):
    """仅看当前项目的标记文件，不加载项目模块或执行测试收集钩子。"""
    commands = {'run': {}, 'build': {}, 'syntax': {}}
    tests, builds, syntax = commands.values()
    examples = []
    py = [sys.executable, '-m']
    checks = sorted((cwd / 'checks').glob('*_check.py'))
    items = sorted(cwd.glob('test*.py')) + sorted((cwd / 'tests').glob('test*.py'))
    if checks or items or any(cwd.glob('*.py')) or any((cwd / p).is_file() for p in
            ('pyproject.toml', 'pytest.ini', 'setup.cfg', 'requirements.txt')):
        if (cwd / 'pytest.ini').is_file() or 'pytest' in _read(cwd / 'pyproject.toml') or any(
                re.search(r'^(?:import pytest|from pytest|def test_)', _read(p), re.M) for p in items[:5]):
            tests['pytest'] = py + ['pytest', '-q']
        if items or not checks:
            start = ['-s', 'tests'] if (cwd / 'tests').is_dir() and not (cwd / 'tests/__init__.py').exists() else []
            tests['unittest'] = py + ['unittest', 'discover', *start, '-v']
            tests.setdefault('pytest', py + ['pytest', '-q'])
        if checks:
            tests['check'] = [sys.executable, '<target>']
        examples.extend(p.relative_to(cwd).as_posix() for p in (items + checks)[:80])
        syntax['python'] = py + ['compileall', '-q', '-x', r'(^|[\\/])(\.git|\.venv|venv|node_modules)([\\/]|$)', '.']
        builds['python'] = py + ['build', '--no-isolation']
    if (cwd / 'package.json').is_file():
        try:
            data = json.loads(_read(cwd / 'package.json'))
        except ValueError:
            data = {}
        scripts = data.get('scripts') if isinstance(data, dict) else None
        if isinstance(scripts, dict) and 'test' in scripts:
            tests['npm'] = ['npm', 'test']
        if isinstance(scripts, dict) and 'build' in scripts:
            builds['npm'] = ['npm', 'run', 'build']
        syntax['node'] = ['node', '--check', '<target>']
    if (cwd / 'go.mod').is_file():
        tests['go'], builds['go'] = ['go', 'test', './...'], ['go', 'build', './...']
    if (cwd / 'Cargo.toml').is_file():
        tests['cargo'], builds['cargo'], syntax['cargo'] = ['cargo', 'test'], ['cargo', 'build'], ['cargo', 'check']
    if (cwd / 'gradle/wrapper/gradle-wrapper.jar').is_file():
        gradle = ['java', '-classpath', 'gradle/wrapper/gradle-wrapper.jar', 'org.gradle.wrapper.GradleWrapperMain']
        tests['gradle'], builds['gradle'] = gradle + ['test'], gradle + ['build']
    return commands, examples


def _relative(room, cwd, path):
    require(isinstance(path, str) and 0 < len(path) <= 512 and not path.startswith(('-', '@')) and
            not re.search(r'[\x00-\x1f:*?\[\]]', path), '请指定单个项目内相对文件，不能使用选项或通配符')
    path = path.replace('\\', '/')
    require(all(part not in ('', '.', '..') and part.rstrip('. ') == part and part.casefold() != '.git'
                for part in path.split('/')), '项目相对文件路径无效')
    from . import workspace
    actual = workspace.resolve(room, cwd / path)
    require(actual.is_relative_to(cwd) and actual == cwd / path and not (cwd / path).is_symlink(), '路径越界或经过链接')
    return path


def _target(room, cwd, runner, action, cmd, target):
    if not target:
        require(action != 'rerun' and '<target>' not in cmd, '请提供单项 target')
        return cmd
    require(isinstance(target, str) and len(target) <= 512 and action in ('run', 'rerun', 'syntax'), '此操作不支持 target')
    if runner in ('go', 'cargo', 'gradle'):
        require(action != 'syntax' and re.fullmatch(r'[\w][\w.:]*', target), '请使用单个测试名')
        if runner == 'go':
            return cmd + ['-run', '^' + re.escape(target) + '$']
        return cmd + (['--tests', target] if runner == 'gradle' else [target, '--', '--exact'])
    if runner == 'unittest' and re.fullmatch(r'\w+(?:\.\w+)*', target) and not target.endswith('.py'):
        return [sys.executable, '-m', 'unittest', '-v', target]
    path, *case = target.split('::')
    path = _relative(room, cwd, path)
    require((cwd / path).is_file() and (not case or (runner in ('pytest', 'unittest') and
            all(re.fullmatch(r'\w+', part) for part in case))), '测试文件不存在或用例名无效')
    if runner == 'npm':
        require(re.fullmatch(r'[\w./-]+', path), 'npm 仅接受简单文件路径')
        return cmd + ['--', path]
    if runner == 'node':
        return cmd[:-1] + [path]
    require(path.endswith('.py'), '请指定 Python 文件')
    if runner == 'python':
        return [sys.executable, '-m', 'py_compile', path]
    if runner == 'check':
        require(path.startswith('checks/') and path.endswith('_check.py'), '请指定 checks 下的自检脚本')
        return [sys.executable, path]
    if runner == 'unittest':
        p = Path(path)
        return [sys.executable, '-m', 'unittest', 'discover', '-s', str(p.parent), '-p', p.name, '-v'] + (
            ['-k', '*.' + '.'.join(case)] if case else [])
    require(runner == 'pytest', '此工具不支持单项复测')
    return cmd + ['--', '::'.join([path, *case])]


def _test_stats(text):
    """匹配常见测试框架的汇总；没有统计不猜测成功数。"""
    stats = {}
    text = re.sub(r'\x1b\[[0-9;]*m', '', text)
    match = re.search(r'^Ran (\d+) tests? in ', text, re.M)
    if match:
        stats['total'] = int(match[1])
        stats.update(failed=0, errors=0)
        for key, count in re.findall(r'\b(failures|errors|skipped)=(\d+)', text):
            stats['failed' if key == 'failures' else key] = int(count)
    else:
        for count, key in re.findall(r'\b(\d+) (passed|failed|errors?|skipped)\b', text):
            stats['errors' if key.startswith('error') else key] = int(count)
        if stats:
            stats.setdefault('failed', 0)
    failed = re.findall(r'^(?:FAILED |ERROR |FAIL: |ERROR: |--- FAIL: )([^\r\n]{1,200})', text, re.M)
    if failed:
        stats['failures'] = failed[:10]
        if 'failed' not in stats:
            stats['failed'] = len(failed)
    return stats


def _project(room, cwd, args, begin, cancel, progress):
    action = args.get('action', 'discover')
    require(isinstance(action, str) and isinstance(args.get('target', ''), str) and
            isinstance(args.get('runner', ''), str), '项目操作、运行器和测试目标必须为字符串')
    commands, examples = _discover(cwd)
    if action == 'discover':
        data = dict(commands=commands, targets=examples)
        text = '项目命令（未执行；<target> 需指定单项）：\n' + json.dumps(data, ensure_ascii=False, indent=2)
        return Result(text, text, data)
    kind = 'run' if action == 'rerun' else action
    require(kind in commands, '未知项目操作')
    options = commands[kind]
    target = args.get('target', '')
    runner = args.get('runner') or ('check' if str(target).endswith('_check.py') else next(iter(options), ''))
    require(isinstance(runner, str) and runner in options, '未发现该命令，请先 discover 并选择 runner')
    cmd = _target(room, cwd, runner, action, options[runner], target)
    if runner == 'npm' and os.name == 'nt':
        # 不经 npm.cmd；只有固定脚本名称、校验过的单个测试路径进入 npm。
        node = _which('node')
        cli = Path(node).parent / 'node_modules/npm/bin/npm-cli.js' if node else None
        if not cli or not cli.is_file():
            raise ProgramNotStarted('未找到 Node 同目录下的 npm-cli.js')
        cmd = [node, str(cli), *cmd[1:]]
    env = dict(os.environ, PYTHONUTF8='1', PYTHONUNBUFFERED='1')
    # 独立临时字节码缓存避免 Python 同秒等长改动命中旧 .pyc，不清理用户工作区缓存。
    if kind in ('run', 'syntax'):
        with tempfile.TemporaryDirectory(prefix='oit_pycache_') as cache_dir:
            env['PYTHONPYCACHEPREFIX'] = cache_dir
            code, streams = _capture(cmd, cwd, begin, cancel=cancel, progress=progress, env=env)
    else:
        code, streams = _capture(cmd, cwd, begin, cancel=cancel, progress=progress, env=env)
    note = '命令：' + json.dumps(cmd, ensure_ascii=False) + '\n'
    stats = {}
    if kind == 'run':
        stats = _test_stats('\n'.join(s.text(_FULL) for s in streams.values()))
        if stats:
            note += '测试统计：' + json.dumps(stats, ensure_ascii=False) + '\n'
        if stats.get('total') == 0:
            note += '未运行任何测试，不能视为通过。\n'
    return _result(code, streams, note, action=action, runner=runner, stats=stats)


_DIFF = ['--no-ext-diff', '--no-textconv', '--no-renames']
_READ = {
    'status': ['status', '--short', '--branch', '--ignore-submodules=all'],
    'diff': ['diff', *_DIFF], 'staged': ['diff', '--cached', *_DIFF],
    'branch': ['branch', '-vv', '--no-color'], 'log': ['log', '-20', '--oneline', '--decorate'],
    'upstream': ['rev-list', '--left-right', '--count', 'HEAD...@{upstream}'],
}
_WRITE = {'stage': '暂存', 'commit': '提交', 'push': '推送'}
_GIT_ARGUMENTS = {'push': {'remote', 'branch'}, 'commit': {'paths', 'message'}, 'stage': {'paths'},
                  'status': {'paths'}, 'diff': {'paths'}, 'staged': {'paths'}}


def read_query(name, args):
    """仅认可执行器内置的只读参数向量；不按程序名猜测任意命令的效果。"""
    if not isinstance(args, dict) or not all(isinstance(args.get(k, ''), str) for k in ('cwd', 'folder')):
        return False
    if name == 'project_test':
        return (args.get('action', 'discover') == 'discover'
                and args.keys() <= {'action', 'runner', 'target', 'folder', 'cwd'}
                and all(isinstance(v, str) for v in args.values()))
    action = args.get('action')
    if (name != 'git' or not isinstance(action, str) or action not in _READ
            or not args.keys() <= _GIT_ARGUMENTS.get(action, set()) | {'action', 'folder', 'cwd'}):
        return False
    if 'paths' not in args:
        return True
    paths = args['paths']
    return (isinstance(paths, list) and 1 <= len(paths) <= 64 and all(isinstance(p, str) and p for p in paths)
            and len(paths) == len(set(paths)) and sum(map(len, paths)) <= 4096)


def _paths(room, cwd, paths):
    require(isinstance(paths, list) and 1 <= len(paths) <= 64, '请明确提供 paths 文件数组（1 至 64 项）')
    selected = [_relative(room, cwd, p) for p in paths]
    require(len(set(selected)) == len(selected) and sum(map(len, selected)) <= 4096, '路径重复或过长')
    return selected


def _fingerprint(path, cancel):
    if not path.exists():
        return '删除'
    require(path.is_file(), '仅能选择具体文件，不能暂存整个目录')
    digest = hashlib.sha256()
    with path.open('rb') as f:
        while block := f.read(65536):
            _check(cancel)
            digest.update(block)
    return f'{path.stat().st_size} 字节 sha256={digest.hexdigest()}'


def _preview(text):
    if len(text) > 8000:
        digest = hashlib.sha256(text.encode()).hexdigest()
        text = text[:4000] + f'\n…预览截断，完整摘要 {digest}…\n' + text[-4000:]
    return text


class _Git:
    def __init__(self, room, cwd, cancel):
        self.room, self.cwd, self.cancel = room, cwd, cancel
        # 不继承宿主可能指向另一仓库、索引或自定义配置命令的环境变量。
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith('GIT_') or k in
               ('GIT_CONFIG_GLOBAL', 'GIT_CONFIG_NOSYSTEM', 'GIT_AUTHOR_NAME', 'GIT_AUTHOR_EMAIL',
                'GIT_COMMITTER_NAME', 'GIT_COMMITTER_EMAIL')}
        protocols = os.environ.get('GIT_ALLOW_PROTOCOL', 'file:https:ssh').split(':')
        allowed = ':'.join(p for p in ('file', 'https', 'ssh') if p in protocols)
        self.env = dict(env, GIT_TERMINAL_PROMPT='0', GIT_NO_LAZY_FETCH='1', GIT_ALLOW_PROTOCOL=allowed,
                        GCM_INTERACTIVE='never', LC_ALL='C')
        self.command = ['git', '--no-pager', '--literal-pathspecs', '--no-optional-locks',
                        '-c', 'core.fsmonitor=false', '-c', 'color.ui=false', '-c', 'core.quotePath=false',
                        '-c', 'log.showSignature=false']

    def call(self, cmd, begin=None, progress=None):
        return _capture(self.command + cmd, self.cwd, begin, env=self.env, cancel=self.cancel, progress=progress)

    def query(self, *cmd, optional=False):
        code, streams = self.call(list(cmd))
        if optional and code == 1:
            return ''
        require(code == 0, 'Git 检查失败：' + streams['stderr'].text(_BRIEF))
        out = streams['stdout']
        require(out.total <= _FULL, 'Git 检查结果过长，无法安全确认写入范围')
        return (out.head + out.tail).decode('utf8').rstrip('\r\n')

    def check_repo(self, action):
        # 不绕过仓库策略，也不在一次文件/提交授权内额外执行钩子。
        gitdir = self.cwd / '.git'
        require(gitdir.is_dir() and gitdir.resolve() == gitdir and
                Path(self.query('rev-parse', '--show-toplevel')).resolve() == self.cwd,
                '请在普通 Git 仓库根目录执行写操作')
        hooks = self.cwd / self.query('rev-parse', '--git-path', 'hooks')
        names = {'stage': ['post-index-change'], 'push': ['pre-push'],
                 'commit': ['post-index-change', 'pre-commit', 'prepare-commit-msg', 'commit-msg', 'post-commit',
                            'reference-transaction']}
        require(not any((hooks / n).is_file() and os.access(hooks / n, os.X_OK) for n in names[action]),
                '检测到额外 Git 钩子，不能保证授权范围，请手动核对操作')

    def changes(self, action, args):
        paths = _paths(self.room, self.cwd, args.get('paths'))
        files = [f'{json.dumps(p, ensure_ascii=False)}：{_fingerprint(self.cwd / p, self.cancel)}' for p in paths]
        state = self.query('status', '--porcelain=v2', '--branch', '--untracked-files=all', '--', *paths)
        details = ['\n'.join(files), state]
        if action == 'stage':
            # 已删除的目录即使现在不存在，也不能当成单文件 pathspec。
            tracked = set(self.query('ls-files', '-z', '--', *paths).rstrip('\0').split('\0')) - {''}
            require(tracked <= set(paths) and all((self.cwd / p).is_file() or p in tracked for p in paths),
                    '不能选择不存在的文件或已删除的目录')
            cmd = ['add', '--', *paths]
            diff = self.query('diff', *_DIFF, '--', *paths)
            for path in paths:
                if path not in tracked:
                    with (self.cwd / path).open('rb') as f:
                        data = f.read(2001)
                    text = '[二进制]' if b'\0' in data else data[:2000].decode('utf8', 'replace')
                    diff += f'\n新增 {path}（预览前 2000 字节）\n{text}'
        else:
            message = args.get('message')
            require(isinstance(message, str) and message.strip() and len(message) <= 2000 and '\0' not in message,
                    '请提供非空提交说明（至多 2000 字）')
            staged = self.query('diff', '--cached', '--name-only', '-z', *_DIFF).rstrip('\0').split('\0')
            require(set(staged) == set(paths), '暂存区与 paths 不完全一致，禁止带入无关修改；请先选择性暂存')
            require(not self.query('diff', '--name-only', *_DIFF, '--', *paths), '已选文件还有未暂存修改，请重新核对')
            require(not any((self.cwd / '.git' / f).exists() for f in ('MERGE_HEAD', 'CHERRY_PICK_HEAD', 'REVERT_HEAD')),
                    '请先手动完成进行中的 Git 操作')
            details.insert(0, '提交说明：' + json.dumps(message, ensure_ascii=False))
            cmd = ['commit', '--only', '-m', message, '--', *paths]
            diff = self.query('diff', '--cached', *_DIFF, '--', *paths)
        return cmd, '\n'.join(details + [_preview(diff)])

    def push(self, args):
        remote = args.get('remote', 'origin')
        current = self.query('symbolic-ref', '--short', 'HEAD')
        branch = args.get('branch', current)
        require(isinstance(remote, str) and re.fullmatch(r'[\w][\w.-]{0,99}', remote) and
                branch == current and re.fullmatch(r'[\w][\w./-]{0,199}', current), '请指定已配置远端名及当前分支，不接受选项、URL 或 refspec')
        url = self.query('remote', 'get-url', '--push', '--all', remote)
        require(url and not re.search(r'[\x00-\x1f]|::|^[-+]|[?#]', url) and
                not re.search(r'(?:https?://[^/]*|://[^/]*:[^/]*)@', url, re.I),
                '推送仅支持无内嵌凭证、无额外参数的单一地址')
        require(self.query('config', '--bool', '--get', f'remote.{remote}.mirror', optional=True) != 'true', '禁止镜像推送')
        sha = self.query('rev-parse', '--verify', 'HEAD')
        ref = f'refs/heads/{branch}'
        old = self.query('rev-parse', '--verify', '--quiet', f'refs/remotes/{remote}/{branch}', optional=True)
        commits = self.query('log', '-21', '--oneline', f'{old}..{sha}' if old else sha)
        details = (f'将推送当前分支 {branch} 的提交 {sha}\n至 {remote} ({url}) {ref}\n'
                   f'本地跟踪值：{old or "未知，可能新建远端分支"}（未联网核对，非强推）\n'
                   f'将包含此提交可达的历史，最近至多 21 项：\n{_preview(commits)}')
        cmd = ['push', '--no-force', '--no-follow-tags', '--recurse-submodules=no', '--', remote, f'{sha}:{ref}']
        return cmd, details

    def execute(self, args, approve, begin, progress):
        action = args.get('action')
        require(isinstance(action, str) and action in _READ.keys() | _WRITE.keys(), '不支持的 Git 操作')
        require(args.keys() <= _GIT_ARGUMENTS.get(action, set()) | {'action', 'folder', 'cwd'}, '此 Git 操作不接受这些参数')
        if action in _READ:
            cmd = _READ[action]
            if 'paths' in args:
                cmd = cmd + ['--', *_paths(self.room, self.cwd, args['paths'])]
            note = '仅本地比对：左列领先，右列落后（未 fetch）\n' if action == 'upstream' else ''
            return _result(*self.call(cmd, progress=progress), note, action=action)
        require(callable(approve), 'Git 写操作须预览并明确授权')

        def plan():
            self.check_repo(action)
            return self.push(args) if action == 'push' else self.changes(action, args)

        cmd, detail = plan()
        title = '允许 Git ' + _WRITE[action] + '？'
        # Job.approve 默认立即登记副作用，不能再调用 begin。这里只取明确授权，
        # 复验通过后才用 begin 登记；自动同意模式不等于明确的 Git 授权。
        owner = getattr(approve, '__self__', None)
        opts = {}
        if callable(getattr(owner, '_auto_approve', None)):
            require(not owner._auto_approve(), '请关闭自动同意后，逐项确认 Git 写操作')
            if begin is not None:
                opts['readonly'] = True
        require(approve(title, f'仓库：{self.cwd}\n{detail}', **opts) is True, '用户拒绝 Git 写操作')
        _check(self.cancel)
        require(self.room.get('level') == FULL_ACCESS and plan() == (cmd, detail), '授权期间内容或权限变化，请重新预览')
        return _result(*self.call(cmd, begin, progress), action=action)


def execute(room, name, args, approve, *, begin=None, cancel=None, progress=None):
    from . import workspace
    require(type(room.get('level')) is int and room['level'] == FULL_ACCESS, '该开发工具仅限 L5')
    require(name in SIGNATURES and isinstance(args, dict), '未知开发工具或参数错误')
    require(args.keys() <= set(SIGNATURES[name].replace('?', '').split(',')), '不接受额外参数、任意命令、强推或提权选项')
    _check(cancel)
    path, folder = args.get('cwd', ''), args.get('folder', '')
    require(isinstance(path, str) and isinstance(folder, str), 'cwd 和 folder 必须是字符串')
    if not folder and room.get('mounts'):
        folder = 'D1'
    cwd = workspace.resolve(room, path or ('' if folder else str(Path.home())), folder)
    require(cwd.is_dir(), '项目目录不存在')
    if name == 'project_test':
        return _project(room, cwd, args, begin, cancel, progress)
    return _Git(room, cwd, cancel).execute(args, approve, begin, progress)
