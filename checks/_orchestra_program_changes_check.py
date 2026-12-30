"""P37.12 离线自检：只观察外部命令前后的项目差异，不推断写入者。"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import tempstore
from orchestra import program_changes as changes, workspace


def project(base, name):
    root = base / name
    root.mkdir()
    return root


def command(base):
    root = project(base, 'project')
    src = project(root, 'src')
    (src / '旧.txt').write_bytes(b'old')
    (src / 'same.txt').write_bytes(b'aaa')
    (src / 'keep.txt').write_bytes(b'keep')
    room = dict(level=5, mounts=[])
    code = ("from pathlib import Path; Path('旧.txt').unlink(); Path('same.txt').write_bytes(b'bbb'); "
            "Path('new').mkdir(); Path('new/result.py').write_bytes(b'print(4)'); raise SystemExit(7)")
    args = dict(cwd=str(src), program=sys.executable, arguments=['-B', '-c', code])
    state = changes.before(room, args)
    versions = {}
    # 此脚本删除临时文件；L5 也必须绑定审批，拒绝时不得启动。
    try:
        workspace.execute(room, 'run_program', args, None, file_versions=versions)
        raise AssertionError('未审批就启动了删除操作')
    except ValueError as exc:
        assert '拒绝执行' in str(exc) and (src / '旧.txt').exists()
    def approve(title, detail):
        return '高风险' in title and 'unlink' in detail and '旧.txt' in detail
    out = workspace.execute(room, 'run_program', args, approve, file_versions=versions)
    assert '退出码 7' in out
    result = changes.after(room, state)
    assert result['observed_only'] and not result['partial'] and not versions
    rows = {Path(r['path']).name: r for r in result['changes']}
    assert len(rows) == 3 and all(not r['folder'] and Path(r['path']).is_absolute() for r in rows.values())
    assert rows['旧.txt']['kind'] == 'deleted' and rows['旧.txt']['after_sha'] == 'MISSING'
    assert rows['same.txt']['kind'] == 'modified' and rows['same.txt']['before_sha'] == hashlib.sha256(b'aaa').hexdigest()
    assert rows['result.py']['kind'] == 'created' and rows['result.py']['before_sha'] == 'MISSING'
    assert rows['result.py']['after_sha'] == hashlib.sha256(b'print(4)').hexdigest()
    assert 'print(4)' not in json.dumps(result) and 'print(4)' not in repr(state)
    assert not changes.task_summary(room, result, {})
    baseline = {'partial:' + workspace.version_key((src / 'same.txt').resolve()): rows['same.txt']['before_sha']}
    summary = changes.task_summary(room, result, baseline)
    assert 'same.txt' in summary and '不作写入凭证' in summary
    assert all(s not in summary for s in ('旧.txt', 'result.py', rows['same.txt']['after_sha']))
    assert len(result['changes']) == 3 and result['observed_only']
    print('P37.12 无挂载 L5、真实非零退出、增删改 SHA 与写入凭证隔离 OK')


def aliases(base):
    first, second = project(base, 'first'), project(base, 'second')
    src = project(second, 'src')
    room = dict(level=5, mounts=[str(first), str(second)])
    one = changes.before(room, {})
    two = changes.before(room, dict(folder='D2', cwd='src'))
    absolute = changes.before(room, dict(folder='D1', cwd=str(src)))
    (first / 'a').write_bytes(b'x')
    (second / 'outside').write_bytes(b'x')
    (src / 'b').write_bytes(b'x')
    result = changes.after(room, one)
    assert [(r['folder'], r['path']) for r in result['changes']] == [('D1', 'a')]
    result = changes.after(room, two)
    assert changes.after(room, absolute) == result
    assert [(r['folder'], r['path']) for r in result['changes']] == [('D2', 'src/b')]
    for revoked in (dict(room, level=0), dict(room, mounts=[str(second)]), dict(room, deny_files=True)):
        denied = changes.after(revoked, two)
        assert denied['partial'] and not denied['changes']
    # 两个窗口重叠，同一条变化可能会出现两次；不发布任何一方的成功归因。
    a, b = [changes.before(room, {}) for _ in range(2)]
    (first / 'a').write_bytes(b'y')
    left, right = changes.after(room, a), changes.after(room, b)
    assert left == right and left['observed_only'] and len(left['changes']) == 1
    assert not {'success', 'writer', 'receipt'}.intersection(left)
    print('P37.12 D1/D2、子目录、权限复验与重叠观察 OK')


def safety(base):
    root = project(base, 'safe')
    room = dict(level=5, mounts=[str(root)])
    full = dict(level=5, mounts=[])
    with patch.object(os, 'scandir', side_effect=AssertionError('禁止枚举')):
        for cwd in ('', '.', str(Path.home()), str(Path.home().anchor), str(root / '.git'),
                    str(root / '..'), str(root / 'AppData'), r'\\invalid\share\demo', '//invalid/share/demo',
                    os.environ.get('SystemRoot', '/etc')):
            assert changes.before(full, dict(cwd=cwd)) is None
        for args in (dict(folder='D2'), dict(cwd='..'), dict(cwd=str(base))):
            assert changes.before(room, args) is None
        assert changes.before(dict(room, level=0), {}) is None
        assert changes.after(full, None)['partial']
    for name in ('config_local.py', 'credentials.json', 'ai_config.json', '.env', 'test.key', 'api_token.txt'):
        (root / name).write_bytes(b'not for scanning')
    for name in ('.git', '.ssh', 'node_modules', 'secrets'):
        (project(root, name) / 'data').write_bytes(b'not for scanning')
    outside = base / 'outside.txt'
    outside.write_bytes(b'private')
    os.link(outside, root / 'hardlink.txt')
    try:
        (root / 'shortcut').symlink_to(base, target_is_directory=True)
    except OSError:
        pass  # Windows 未授予创建符号链接权限
    with patch.object(changes, '_digest', side_effect=AssertionError('禁止读取')):
        old = changes.before(room, {})
        assert old and old.partial and not old.hashes
    ok = root / 'ok.py'
    ok.write_bytes(b'1')
    before = changes.before(room, {})
    ok.write_bytes(b'2')
    original = workspace.resolve

    def reject(scope, path, folder):
        if Path(path).name == ok.name:
            raise ValueError('不可访问')
        return original(scope, path, folder)

    with patch.object(workspace, 'resolve', side_effect=reject):
        denied = changes.after(room, before)
        assert denied['partial'] and not denied['changes']
    root.rename(base / 'replaced')
    root.mkdir()
    result = changes.after(room, before)
    assert result['partial'] and not result['changes']
    print('P37.12 禁止宽目录、敏感项、链接、解析失败与项目替换 OK')


def limits(base):
    root = project(base, 'limits')
    room = dict(level=5, mounts=[str(root)])
    empty = changes.before(room, {})
    for name in ('a', 'b', 'c'):
        (root / name).write_bytes(b'123')
    all_files = changes.before(room, {})
    assert all_files and not all_files.partial
    for key, limit in [('MAX_FILES', 1), ('MAX_FILE_BYTES', 2), ('MAX_BYTES', 4),
                       ('MAX_ENTRIES', 2), ('MAX_SECONDS', 0)]:
        with patch.object(changes, key, limit):
            partial = changes.before(room, {})
            result = changes.after(room, all_files)
            assert partial.partial and result['partial'] and not result['changes'], key
        result = changes.after(room, partial)
        assert result['partial'] and not result['changes'], key
    with patch.object(changes, 'MAX_CHANGES', 2):
        result = changes.after(room, empty)
        assert len(result['changes']) == 2 and result['partial']
    (root / 'b').write_bytes(b'1' * (changes.MAX_FILE_BYTES + 1))
    result = changes.after(room, all_files)
    assert result['partial'] and not result['changes']
    (project(root, 'nested') / 'test').touch()
    with patch.object(changes, 'MAX_DEPTH', 0):
        assert changes.before(room, {}).partial
    print('P37.12 文件、条目、字节、深度、时间和输出截断不伪造增删 OK')


if __name__ == '__main__':
    base = Path(tempstore.mkdtemp('misc', prefix='p37-changes-')).resolve()
    try:
        command(base)
        aliases(base)
        safety(base)
        limits(base)
    finally:
        shutil.rmtree(base)
