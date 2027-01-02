"""P42：临时目录与隔离的 SQLite 文件历史；不运行命令、模型或外部服务。"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import tempstore
from orchestra import files_flow, project_tools, tasks, tool_recovery as tr, workspace


def failures():
    secret = 'SECRET-DO-NOT-RECORD'
    ignored = [ValueError('参数 timeout 无效'), KeyError('timeout'), ValueError('已取消或超时'),
               ValueError('用户拒绝审批'), PermissionError('service unavailable'), ValueError('未授权 MCP 工具'),
               ValueError('MCP 任务取消或超时'), ValueError('任务超时'), subprocess.CalledProcessError(1, 'test'),
               ValueError('测试失败：503 service unavailable'), ValueError('MCP 调用失败，请检查服务配置及参数')]
    for exc in [*ignored, RuntimeError(secret), files_flow.FileConflict(Path('a.txt')), TimeoutError(secret)]:
        info = tr.classify(exc, started=True)
        assert info['uncertain'] is True and '核实' in info['hint'] and '严禁重试' in info['hint']
        assert secret not in str(info) and info['code']
    assert tr.classify(ValueError('程序运行超时（2 秒）'))['uncertain'] is True
    assert tr.classify(TimeoutError())['code'] == 'timeout'
    assert tr.classify(PermissionError())['code'] == 'permission'
    assert tr.classify(ValueError('已取消'))['code'] == 'cancelled'
    assert tr.classify(files_flow.FileConflict(Path('a.txt')))['code'] == 'conflict'
    node, name = {'pending': {'tool': 'test'}, 'effect': '不可清除'}, 'mcp_weather'
    backup = json.loads(json.dumps(node))
    for exc in ignored:
        for _ in range(3):
            tr.failed(node, name, exc)
        assert not tr.blocked(node, name)
    for key in ('run_program', 'project_test', 'run_test', 'write_file', 'git', 'read_file'):
        for _ in range(3):
            tr.failed(node, key, TimeoutError())
        assert not tr.blocked(node, key)
    with patch.object(tr.time, 'time', return_value=100) as now:
        err = ConnectionRefusedError(secret)
        wrapper = ValueError('MCP 调用失败，请检查服务配置及参数')
        wrapper.__cause__ = err
        tr.failed(node, name, err)
        tr.failed(node, name, ValueError('参数有误'))
        tr.failed(node, name, wrapper)
        assert not tr.blocked(node, name)
        assert secret not in str(node)
        node = json.loads(json.dumps(node))
        tr.failed(node, name, RuntimeError('HTTP 503'))
        assert tr.blocked(node, name) and not tr.blocked({}, name) and not tr.blocked(node, 'mcp_other')
        now.return_value = 129
        tr.failed(node, name, ValueError('工具暂不可用'))
        now.return_value = 131
        assert not tr.blocked(node, name)
        for _ in range(2):
            tr.failed(node, name, TimeoutError())
        assert tr.blocked(node, name)
        tr.succeeded(node, name)
        assert not tr.blocked(node, name) and node == backup


def argument_hint():
    from orchestra import approvals
    for flag, idx in (('-e', 2), ('--eval', 2), ('-e', 1), ('script.js', 2)):
        node = dict(steps=[])
        call = dict(tool='run_program', args=dict(program='node', arguments=[flag, f'page.goto(process.argv[{idx}])', 'local']))
        approvals.observe_failure({}, node, call, 'provider 配置：expected string, got undefined', dict(returncode=1))
        assert 'process.argv' not in node['steps'][-1] and 'provider' not in node['steps'][-1]
        retry = dict(call, args=dict(call['args'], timeout=600))
        assert approvals.needs_correction({}, node, retry)
        approvals.observe_failure({}, node, retry, '退出码 0', dict(returncode=0))
        assert not approvals.needs_correction({}, node, call)


def alternatives(root):
    allowed = {'run_program', 'git', 'search_code'}
    for program in ('git', 'rg'):
        # 复用真实的未启动异常；模拟 PATH 没有该程序。
        with patch.object(project_tools, '_which', return_value=None):
            try:
                project_tools._command([program], root)
            except workspace.ProgramNotStarted as exc:
                missing = exc
            else:
                raise AssertionError('未识别程序缺失')
        assert tr.classify(missing)['uncertain'] is False
        scope = dict(folder='D2', cwd='src')
        if program == 'git':
            good = [(['status'], 'status'), (['diff'], 'diff'), (['diff', '--cached'], 'staged')]
            bad = [['push'], ['diff', '--output=out'], ['diff', 'HEAD'], ['status', '--', 'sub'], ['-C', 'repo', 'status']]
            for argv, action in good:
                args = dict(scope, program=program, arguments=argv)
                assert tr.alternative('run_program', args, allowed, missing) == dict(tool='git', args=dict(scope, action=action))
        else:
            bad = [['-i', 'x'], ['--pre', 'x'], ['a.*'], ['a.b'], ['x', 'path'], ['x', '..'], ['x;ls'], ['a\nb']]
            for argv in (['-n', 'Target', '.'], ['Target'], ['-F', 'a.b']):
                args = dict(scope, program=program, arguments=argv)
                query = 'a.b' if '-F' in argv else 'Target'
                expected = dict(folder='D2', path='src', query=query, regex=False, case_sensitive=True)
                assert tr.alternative('run_program', args, allowed, missing) == dict(tool='search_code', args=expected)
        for argv in [*bad, [], [1], [''], 'bad']:
            assert tr.alternative('run_program', dict(args, arguments=argv), allowed, missing) is None
        for value in (dict(args, cwd='../'), dict(args, shell=True), dict(args, program='./' + program), dict(args, folder=[])):
            assert tr.alternative('run_program', value, allowed, missing) is None
        for exc in (ValueError(str(missing)), PermissionError(), TimeoutError(), workspace.ProgramNotStarted('拒绝访问')):
            assert tr.alternative('run_program', args, allowed, exc) is None
        assert tr.alternative('run_program', args, {'run_program'}, missing) is None
        assert tr.alternative('run_program', args, allowed - {'run_program'}, missing) is None
        assert tr.alternative('mcp_run', args, allowed, missing) is None
        missing.started = True
        assert tr.alternative('run_program', args, allowed, missing) is None


def files(root):
    base, other = root / 'work', root / 'other'
    base.mkdir()
    other.mkdir()
    room = dict(id='worker', level=2, mounts=[str(base), str(other)])
    store = tasks.Store(root)
    meta = dict(task_id=tasks.uid(), node_id=tasks.uid(), room_id=room['id'])
    versions = {}

    def execute(call):
        return workspace.execute(room, call['tool'], call['args'], lambda *_: True, store, meta, file_versions=versions)

    args = dict(folder='D1', path='a.txt', content='中文\r\nold\r\n')
    call = dict(tool='write_file', args=args)
    fp = tr.fingerprint(room, 'write_file', args)
    assert len(fp) <= 32 and '中文' not in fp
    assert fp == tr.fingerprint(room, 'write_file', dict(reversed(list(args.items()))))
    for new in (dict(room, mounts=room['mounts'][::-1]), dict(room, level=5), dict(room, tool_plan='chat')):
        assert tr.fingerprint(new, 'write_file', args) != fp
    for new in (dict(args, path='b.txt'), dict(args, content=''), dict(args, folder='D2')):
        assert tr.fingerprint(room, 'write_file', new) != fp
    assert tr.fingerprint(room, 'run_test', args) != fp
    with patch.dict(os.environ, PATH='isolated'):
        assert tr.fingerprint(room, 'write_file', args) != fp
    assert tr.verify(room, call) == 'unknown'
    output = execute(call)
    assert fp == tr.fingerprint(room, 'write_file', args)
    assert tr.verify(room, call) == tr.verify(room, call, output) == 'confirmed'
    assert tr.verify(room, call, dict(after_sha='wrong')) == 'unknown'
    assert tr.verify(room, call, dict(after_sha=output.after_sha, environment='wrong')) == 'unknown'
    assert tr.verify(room, dict(call, args=dict(args, content='')), dict(after_sha=output.after_sha)) == 'unknown'
    assert tr.verify(room, dict(call, args=dict(args, content=args['content'].replace('\r', '')))) == 'unknown'
    for scope in (dict(room, level=1), dict(room, mode='native'), dict(room, deny_files=True), dict(room, tool_plan='lookup'),
                  dict(room, tool_plan='custom', tool_allow=['write_file'])):
        assert tr.verify(scope, call, output) == 'unknown'
    for path in ('../work/a.txt', '.private', str(base / 'a.txt'), 'credentials.json'):
        assert tr.verify(room, dict(call, args=dict(args, path=path)), output) == 'unknown'
    for name in ('git', 'mcp_test', 'run_program', 'run_test', 'file_manage', 'send_message'):
        assert tr.verify(room, dict(call, tool=name), output) == 'unknown'
    a = dict(folder='D1', path='a.txt', edits=[dict(oldText='old', newText='new')])
    edit = dict(tool='edit_file', args=a)
    changed = execute(edit)
    assert tr.verify(room, call, output) == 'unknown'
    assert tr.verify(room, edit) == 'unknown'  # 不能仅凭命中新片段确认编辑。
    assert tr.verify(room, edit, changed.changes) == tr.verify(room, edit, changed) == 'confirmed'
    assert tr.verify(room, edit, dict(after_sha=changed.changes[0]['after_sha'])) == 'unknown'
    unrelated = dict(a, edits=[dict(oldText='old', newText='different')])
    assert tr.verify(room, dict(edit, args=unrelated), changed) == 'unknown'
    assert tr.verify(room, dict(edit, args=dict(a, version=output.after_sha))) == 'confirmed'
    assert tr.verify(room, dict(edit, args=dict(a, version='wrong')), changed) == 'unknown'
    rev = store.file_revision(store.file_revisions(meta['task_id'])[0]['id'])
    assert tr.verify(room, edit, rev) == 'confirmed'
    assert tr.verify(room, edit, dict(rev, before_content='wrong')) == 'unknown'
    assert tr.verify(room, edit, dict(rev, area_folder=str(other))) == 'unknown'
    execute(dict(call, args=dict(args, folder='D2')))
    b = dict(a, folder='D2')
    a = dict(a, edits=[dict(oldText='new', newText='done')])
    batch = dict(tool='apply_patch', args=dict(files=[a, b]))
    receipts = execute(batch).changes
    assert tr.verify(room, batch, receipts[::-1]) == 'confirmed'
    assert tr.verify(room, batch, dict(changes=receipts)) == 'confirmed'
    versioned = [dict(entry, version=row['before_sha']) for entry, row in zip([a, b], receipts)]
    assert tr.verify(room, dict(batch, args=dict(files=versioned))) == 'confirmed'
    for invalid in (receipts[:1], [receipts[0]] * 2, [], {}, None, ['unknown']):
        assert tr.verify(room, batch, invalid) == 'unknown'
    history = store.file_revisions(meta['task_id'])
    (other / 'a.txt').write_bytes(b'new unrelated')
    assert tr.verify(room, batch, receipts) == 'unknown'
    assert (other / 'a.txt').read_bytes() == b'new unrelated'
    assert history == store.file_revisions(meta['task_id'])


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(dir=tempstore.path('misc'), prefix='p42-recovery-') as directory:
        with patch.object(subprocess, 'Popen', side_effect=AssertionError('不得启动外部程序')):
            failures()
            argument_hint()
            alternatives(Path(directory))
            files(Path(directory).resolve())
    print('P42 工具分类、安全替代、环境防重、文件核实与节点冷却 OK')
