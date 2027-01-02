"""P37 离线自检：流式程序、项目复测、Git 预览与授权。仅操作临时项目及本地裸仓库。"""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import tempstore
from orchestra import project_tools as pt


def denied(fn, *args, contains='', **kwargs):
    try:
        fn(*args, **kwargs)
    except ValueError as exc:
        assert contains in str(exc), exc
        return exc
    raise AssertionError('错误地放行了操作：' + repr(args))


def program(root):
    started = []
    begin = lambda: started.append(True)
    ex = denied(pt.run, ['missing-oit-executable-1234567'], root, begin)
    assert isinstance(ex, pt.ProgramNotStarted) and not started
    py = [sys.executable, '-B', '-c']
    denied(pt.run, 'echo unsafe', root, begin)
    denied(pt.run, [*py, 'x\0'], root, begin)
    assert not started
    text = 'literal & echo hi > injected.txt'
    data = []
    result = pt.run([*py, 'import sys; print(sys.argv[1]); print("outside", file=sys.stderr)', text],
                    root, begin, progress=data.append)
    assert result.splitlines()[0] == '退出码 0' and result.metadata['exit_code'] == 0
    assert text in result.split('[stderr')[0] and 'outside' in result.split('[stderr')[1]
    assert started == [True] and not (root / 'injected.txt').exists() and text in ''.join(data)
    n = 900000
    result = pt.run([*py, f'''import sys
for stream in (sys.stderr, sys.stdout):
    stream.buffer.write(b'FIRST' + b'x'*{n} + b'LAST')
sys.exit(7)'''], root)
    assert result.startswith('退出码 7') and len(result) < 8000 and len(result.full_text) < 1100000
    meta = result.metadata
    for stream in ('stdout', 'stderr'):
        assert meta[stream + '_bytes'] == n + 9
        for key, out in (('_truncated_bytes', result), ('_full_truncated_bytes', result.full_text)):
            assert out.count('FIRST') == out.count('LAST') == 2
            assert f"截断 {meta[stream + key]} 字节" in out
            assert out.count('x') == 2 * (n - meta[stream + key])
    stop = threading.Event()
    stamp = time.monotonic()
    denied(pt.run, [*py, 'import time;print("ready",end="",flush=True);time.sleep(20)'], root,
           progress=lambda s: stop.set() if 'ready' in s else None, cancel=stop, timeout=6, contains='取消')
    denied(pt.run, [*py, 'pass'], root, begin, cancel=stop, contains='取消')
    expired = denied(pt.run, [*py, 'import time;print("still-running",flush=True);time.sleep(20)'],
                     root, timeout=1, contains='超时')
    assert isinstance(expired, pt.ProgramTimeout) and 'still-running' in expired.preview and '退出码' not in expired.preview
    assert time.monotonic() - stamp < 10 and started == [True]
    print('run: bounded stdout/stderr, literal arguments, progress, preflight, cancel & timeout OK')


def encodings(root):
    py = [sys.executable, '-B', '-c']
    progress = []
    parent = os.environ.get('PYTHONIOENCODING')
    env = dict(os.environ, PYTHONIOENCODING='gbk')
    result = pt.run([*py, "print('完成😀');raise ValueError('画布数据无效')"],
                    root, progress=progress.append, env=env)
    assert env['PYTHONIOENCODING'] == 'gbk' and os.environ.get('PYTHONIOENCODING') == parent
    assert result.metadata['exit_code'] == 1
    for output in (''.join(progress), result, result.full_text):
        assert '完成😀' in output and 'ValueError: 画布数据无效' in output and '�' not in output, output
    # 原生工具可能各自选择输出编码；两个管道必须分别判别，不能依赖父进程语言或换行。
    progress.clear()
    result = pt.run([*py, '''import sys, time
for pipe, encoding, text in [(sys.stdout,'utf8','正常😀'), (sys.stderr,'gbk','错误：画布数据无效')]:
    for b in text.encode(encoding):
        pipe.buffer.write(bytes([b])); pipe.buffer.flush(); time.sleep(.01)'''], root, progress=progress.append)
    for output in (''.join(progress), result, result.full_text):
        assert '正常😀' in output and '错误：画布数据无效' in output and '�' not in output, output
    # 确定性覆盖逐字节拆开、跨长短预览边界截断，以及无进度订阅时的相同解码。
    for codec, word in [('utf8', '中😀文'), ('gbk', '画布数据无效')]:
        capture = pt._Capture()
        line = 'prefix:' + word
        chunks = [capture.add(bytes([byte])) for byte in line.encode(codec)]
        assert ''.join(chunks) + capture.add(b'') == line == capture.text(pt._BRIEF)
        stream = pt._Capture()
        content = ('a' + word * (pt._FULL // 4) + 'b').encode(codec)
        for start in range(0, len(content), 16381):
            stream.add(content[start:start+16381])
        stream.add(b'')
        for limit in (pt._FULL, pt._BRIEF):
            text = stream.text(limit)
            assert text.startswith('a' + word) and text.endswith(word + 'b') and '�' not in text
    print('命令输出：解释器隔离、双管道分块解码及截断 OK')


def project(root):
    tests = root / 'tests'
    tests.mkdir()
    test = tests / 'test_math.py'
    test.write_text('''import unittest
from pathlib import Path
Path('collected').touch()
class Math(unittest.TestCase):
    def test_bad(self): self.assertEqual(0, 1)
    def test_ok(self): self.assertEqual(1, 1)
''', encoding='utf8')
    room = dict(level=5, mounts=[str(root)])
    seen = []

    def call(action, **args):
        return pt.execute(room, 'project_test', dict(action=action, **args), None, begin=lambda: seen.append(action))

    for name in pt.SIGNATURES:
        for level in (0, 1, 2, 3, 4, 6, '5', 5.0):
            denied(pt.execute, dict(room, level=level), name, {}, None, contains='L5')
    for kw in (dict(elevated=True), dict(program='sudo'), dict(runner='cmd'), dict(target='--help'), dict(target='../bad.py')):
        denied(call, 'run', **kw)
    found = call('discover')
    assert 'unittest' in found and 'tests/test_math.py' in found and not (root / 'collected').exists() and not seen
    from unittest.mock import patch
    with patch.object(pt, '_capture', wraps=pt._capture) as capture:
        run = call('run', runner='unittest', timeout=330)
        assert capture.call_args.kwargs['timeout'] == 330
    stats = run.metadata['stats']
    assert run.startswith('退出码 1') and stats['failed'] == 1 and stats['total'] == 2 and 'test_bad' in stats['failures'][0], run
    one = call('rerun', runner='unittest', target='tests/test_math.py::Math::test_ok')
    assert one.startswith('退出码 0') and one.metadata['stats']['total'] == 1, one
    # 项目测试的等价验收记录不代表员工另行调用过 run_program 或 run_test。
    from orchestra import acceptance, verifier, work_state
    node = dict(id='worker', steps=[])
    for action, result, target in [('run', run, ''), ('rerun', one, 'tests/test_math.py::Math::test_ok')]:
        args = dict(action=action, runner='unittest', target=target)
        work_state.receipt(node, dict(tool='project_test', args=args), result, write_epoch=0)
    ledger = verifier.build_ledger(dict(nodes=[node]))
    text = '单项退出码 0，整套未通过。'
    verifier.declare(node, text, dict(claims=['project_test'], partial=True))
    assert not verifier.detect_fabrication(node, text, ledger) and verifier.reports_partial(text, node)
    failed, stale, passed = acceptance.check_runs(ledger['tool_calls'])
    assert len(failed) == 1 and not stale and passed
    verifier.declare(node, text, dict(claims=['run_program', 'run_test']))
    assert len(verifier.detect_fabrication(node, text, ledger)) == 2
    syntax = call('syntax', target='tests/test_math.py')
    assert syntax.startswith('退出码 0') and seen == ['run', 'rerun', 'syntax']
    test.write_text('invalid syntax!', encoding='utf8')
    assert call('syntax', target='tests/test_math.py').startswith('退出码 1')
    (root / 'package.json').write_text('{"scripts":{"test":"unused","build":"unused"}}')
    assert 'npm' in call('discover').metadata['commands']['build']
    print('project_test: L5, discovery, failure statistics, single test & syntax OK')


def git(root):
    repo = root / 'repo'
    repo.mkdir()
    remote = root / 'remote.git'
    room = dict(level=5, mounts=[str(repo)])
    logs, effects = [], []

    def raw(*cmd, cwd=repo):
        return subprocess.check_output([pt._which('git'), *cmd], cwd=cwd, timeout=15,
                                       creationflags=pt._FLAGS).decode().strip()

    def yes(title, body):
        logs.append((title, body))
        return True

    def call(action, approve=yes, **args):
        return pt.execute(room, 'git', dict(action=action, **args), approve, begin=lambda: effects.append(action))

    raw('init', '-q', '-b', 'main')
    raw('init', '-q', '--bare', '-b', 'main', str(remote))
    raw('config', 'user.name', 'Orchestra Test')
    raw('config', 'user.email', 'test@example.invalid')
    raw('config', 'core.autocrlf', 'false')
    raw('remote', 'add', 'origin', str(remote))
    a, b = repo / 'picked file', repo / 'other'
    a.write_text('one\n')
    b.write_text('two\n')
    for bad in ([], '.', ['.'], ['..'], ['../x'], ['--all'], [':/'], ['*.txt'], ['.git/config'], ['other', 'other']):
        denied(call, 'stage', paths=bad)
    for bad in (dict(force=True), dict(remote='--force'), dict(remote='file://bogus'), dict(branch='+main'), dict(branch='main:other')):
        denied(call, 'push', **bad)
    class Job:
        auto = True

        def _auto_approve(self):
            return self.auto

        def approve(self, title, body, *, readonly=False):
            assert readonly and self.auto and 'changed' in body
            return yes(title, body)

    job = Job()
    denied(call, 'stage', None, paths=[a.name])
    denied(call, 'stage', lambda *_: False, paths=[a.name])
    assert a.name in call('status') and not logs and not effects and not raw('ls-files')

    def race(*_):
        a.write_text('changed\n')
        return True
    denied(call, 'stage', race, paths=[a.name], contains='变化')
    assert not effects and not raw('ls-files')
    stage = call('stage', job.approve, paths=[a.name])
    assert stage.startswith('退出码 0') and raw('ls-files') == a.name and 'changed' in call('staged'), stage
    assert a.name in logs[-1][1] and 'sha256' in logs[-1][1]
    raw('add', '--', b.name)
    denied(call, 'commit', paths=[a.name], message='no', contains='无关')
    raw('rm', '-q', '--cached', '--', b.name)
    a.write_text('not staged\n')
    denied(call, 'commit', paths=[a.name], message='no', contains='未暂存')
    a.write_text('changed\n')
    denied(call, 'commit', lambda *_: False, paths=[a.name], message='no')
    hook = repo / '.git/hooks/pre-commit'
    hook.parent.mkdir(exist_ok=True)
    hook.write_text('#!/bin/sh\nexit 1\n')
    hook.chmod(0o700)
    denied(call, 'commit', paths=[a.name], message='no', contains='钩子')
    hook.unlink()
    assert effects == ['stage']
    committed = call('commit', paths=[a.name], message='only one')
    assert committed.startswith('退出码 0') and raw('ls-tree', '--name-only', 'HEAD') == a.name, committed
    assert 'only one' in call('log') and 'main' in call('branch') and 'changed' in logs[-1][1]
    sha = raw('rev-parse', 'HEAD')
    raw('config', 'remote.origin.mirror', 'true')
    denied(call, 'push', contains='镜像')
    raw('config', '--unset', 'remote.origin.mirror')
    denied(call, 'push', lambda *_: False)
    assert not raw('branch', cwd=remote)
    pushed = call('push', remote='origin', branch='main')
    assert pushed.startswith('退出码 0') and sha in logs[-1][1] and raw('rev-parse', 'main', cwd=remote) == sha, pushed
    assert effects == ['stage', 'commit', 'push'] and len(logs) == 3
    raw('branch', '--set-upstream-to=origin/main', 'main')
    assert '0\t0' in call('upstream')
    a.write_text('another change\n')
    assert 'another change' in call('diff', paths=[a.name])
    print('git: local-only reads, approval, isolation, races, stage, commit & local push OK')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(dir=tempstore.path('misc'), prefix='orchestra-project-') as tmp:
        root = Path(tmp).resolve()
        program(root)
        encodings(root)
        project(root)
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith('GIT_')}
        env.update(GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull, GIT_ALLOW_PROTOCOL='file')
        with patch.dict(os.environ, env, clear=True):
            git(root)
    print('Orchestra project tools OK')
