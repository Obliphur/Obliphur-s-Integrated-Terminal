"""P43：离线检查授权子集、工具发现、协议兼容、风险和待执行请求重验。"""
import json
from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from orchestra import capabilities as cap, native, tool_registry, toolsets, workspace


def visibility():
    room = dict(id='r', level=5, delegate=True, tool_plan='auto')
    raw = workspace.tools(room, True, action='review')
    tools = toolsets.select(room, raw)
    before = tools.copy()
    assert not cap.focus(room, tools, '你好！') and not cap.focus(room, tools, '翻译：hello')
    for node in (dict(criterion='请复核'), dict(files=['a']), dict(parent='p'), dict(steps=['已有结果'])):
        assert cap.focus(room, tools, '你好', node=node)
    assert not cap.focus(room, {}, '读取文件')
    read = cap.focus(room, tools, '查找代码')
    assert read['discover_tools'] == 'query?' and len(read) < len(tools)
    assert {'search_code', 'read_file', 'read_result', 'request_task', 'review_artifact'} <= read.keys()
    assert not {'edit_file', 'run_program', 'courses', 'schedule_task'} & read.keys()
    edit = cap.focus(room, tools, '查找代码', stage='修改并运行测试')
    assert {'read_file', 'edit_file', 'write_file', 'project_test', 'run_program'} <= edit.keys()
    single = '仅由主管本人修改 README.md，在末尾增加一行。不要委派，不运行命令。只读 README.md 一次并局部编辑。'
    minimal = {'read_file', 'edit_file', 'discover_tools'}
    for text in (single, single.replace('不要委派','不委派'), '只改当前工作区 index.html 一处，局部编辑，不委派，不运行命令。', '修改 文档.md，追加一行', 'edit notes.v2.txt'):
        for node in ({}, {'steps': ['已读']}):
            assert cap.focus(room, tools, text, node=node).keys() == minimal
    pins = {}
    cap.discover(pins, tools, {'query':'search_code'})
    assert cap.focus(room, tools, single, node=pins).keys() == minimal | {'search_code'}
    assert 'search_code' not in cap.focus(room, {k:v for k,v in tools.items() if k!='search_code'}, single, node=pins)
    for text in ('修改 a.txt 和 b.txt', '修改 src/a.txt 和 doc/a.txt', '修改 a.py 并运行测试', '委派修改 x.md'):
        assert 'request_task' in cap.focus(room, tools, text)
    assert 'run_program' in cap.focus(room, tools, single, stage='执行测试')
    assert 'request_task' in cap.focus(room, tools, single, node={'parent':'p'})
    assert 'request_task' in cap.focus(room, tools, '不要修改 README.md')
    broad = '先委派开发并运行测试，然后自己写入说明，最后复核'
    focused = cap.focus(room, dict(tools,update_plan='stages'), broad, stage='整理文档 write', node={'stage_write':True})
    assert {'write_file','read_file','edit_file','update_plan','discover_tools'} <= focused.keys()
    assert cap.focus(room, tools, broad).keys() <= focused.keys()
    assert {'request_task','run_program'} <= focused.keys()
    assert 'request_task' in cap.focus(room, tools, broad, stage='复核')
    assert 'schedule_task' in cap.focus(room, tools, '每天提醒我')
    assert 'courses' in cap.focus(room, tools, '查询课程', provider='demo')
    assert 'git' in cap.focus(room, tools, '用 git 看一下')
    assert tools == before == raw and 'discover_tools' not in toolsets.catalog()
    assert not toolsets.select(room, {'discover_tools': 'query?'})

    for level in range(6):
        for plan in toolsets.PLANS:
            scope = dict(room, level=level, mounts=['folder'], tool_plan=plan,
                         tool_allow=['read_file', 'run_program'])
            table = toolsets.select(scope, workspace.tools(scope, False))
            node = dict(discovered_tools=['run_program', 'discover_tools', 'mcp_bad', 'write_file', None])
            seen = cap.focus(scope, table, '运行程序 mcp_bad', node=node)
            assert all(k in table and table[k] == sig for k, sig in seen.items() if k != 'discover_tools')
            if level != 5:
                assert 'run_program' not in seen
                assert 'run_program' not in cap.discover(node, table, dict(query='run_program'))
            if plan != 'auto':
                assert seen == table == cap.focus(scope, table, '谢谢')
    print('P43 工具方案、六级权限、阶段裁剪和纯聊天 OK')


def discovery():
    room = dict(id='r', level=5)
    table = workspace.tools(room, False)
    table.update({f'mcp_ext_{i}': 'arguments: 外部登记说明' + str(i) for i in range(64)})
    node = {}
    message = '读取文件'
    def see():
        return cap.focus(room, table, message, node=node)
    assert not any(k.startswith('mcp_') for k in see())
    assert 'schedule_task' in cap.discover(node, table, dict(query='定时'))
    assert 'schedule_task' in see()
    assert 'mcp_ext_63' in cap.discover(node, table, dict(query='MCP_EXT_63'))
    assert 'mcp_ext_63' in see() and 'schedule_task' in see()
    assert 'mcp_ext_63' not in cap.focus(room, table, message, node={})
    table['mcp_ext_63'] = 'arguments: 更新后'
    assert see()['mcp_ext_63'] == table.pop('mcp_ext_63')
    assert 'mcp_ext_63' not in see()
    assert 'mcp_ext_63' not in cap.discover(node, table, dict(query='mcp_ext_63'))
    assert 'edit_file' in cap.discover(node, table, dict(query='编辑')) and 'edit_file' in see()
    for i in range(32):
        key = f'mcp_ext_{i}'
        assert key in cap.discover(node, table, dict(query=key)) and key in see()
    assert len(node['discovered_tools']) <= 12 and 'mcp_ext_0' not in see()
    assert len(json.dumps(node)) < 1000
    assert len(cap.discover(node, table, {})) < 4096
    assert 'mcp_ext_55' in cap.discover(node, table, dict(query='登记说明55'))
    assert 'mcp_ext_55' in see()
    saved = json.dumps(node)
    for bad in (None, {'query': []}, {'query': 'x' * 121}, {'name': 'write_file'}):
        try:
            cap.discover(node, table, bad)
        except ValueError:
            pass
        else:
            raise AssertionError(bad)
    assert json.dumps(node) == saved
    print('P43 发现命中、容量限制、撤权与节点隔离 OK')


def protocols():
    tools = cap.focus({}, dict(read_file='path', write_file='path,content'), '读取文件')
    assert 'discover_tools' in tool_registry.hints(tools)
    for protocol in ('openai', 'anthropic', 'gemini'):
        data = native.declarations(tools, protocol)
        text = json.dumps(data)
        assert 'discover_tools' in text and 'query' in text and 'write_file' not in text
    for configured in ('auto', 'json', 'native'):
        room = dict(tool_protocol=configured)
        assert toolsets.protocol(room, 'api') == configured
        for provider in ('agy', 'codex', 'claude', 'demo'):
            assert toolsets.protocol(room, provider) == 'json'
    print('P43 原生声明、文本工具提示和协议选择 OK')


def risks():
    for name in ('read_file', 'discover_tools', 'search_files', 'file_diff', 'progress', 'list_schedules'):
        assert cap.risk(name, {}) == 'read'
    for name in ('write_file', 'edit_file', 'apply_patch', 'remember', 'send_message'):
        assert cap.risk(name, {}) == 'write'
    for name in ('run_test', 'mcp_read', 'unknown_extension'):
        assert cap.risk(name, dict(action='read', trusted=True)) == 'critical'
    for name, read, write, critical in (
            ('git', ['diff', 'staged', 'status', 'log', 'upstream', 'branch'], ['stage', 'commit'], ['push']),
            ('file_manage', ['stat'], ['mkdir', 'rename', 'move', 'copy', 'restore'], ['delete']),
            ('project_test', ['discover'], ['build', 'run', 'rerun', 'syntax'], [])):
        for action in read + write + critical:
            wanted = 'read' if action in read else 'write' if action in write else 'critical'
            assert cap.risk(name, dict(action=action)) == wanted, action
    for action in ('status', 'diff', 'staged', 'log', 'branch', 'upstream'):
        assert cap.effect('git', dict(action=action)) == 'R1'
    for args in (dict(action='diff', message='x'), dict(action='branch', branch='a'),
                 dict(action='log', paths=['a']), dict(action='status', paths=[]), dict(action='show')):
        assert cap.effect('git', args) == 'R5' and cap.risk('git', args) == 'critical'
    assert cap.effect('project_test', {}) == 'R1' and cap.effect('project_test', dict(action='run')) == 'R4'
    assert cap.effect('run_program', dict(program='git', arguments=['status'])) == 'R4'
    assert cap.effect('git', dict(action='stage')) == 'R3' and cap.effect('git', dict(action='push')) == 'R5'
    assert cap.effect('update_plan', {}) == 'R2' and cap.effect('get_task_status', {}) == 'R0'
    assert cap.effect('not_known', {}) == 'R5'
    def program(exe, *args):
        return cap.risk('run_program', dict(program=exe, arguments=list(args)))
    for cmd in [('git', '--version'), ('git', 'grep', 'push'), ('rg', 'rm'),
                (sys.executable, '-m', 'pytest'), ('python', '-c', 'print(42)'),
                ('python', '-B', '-c', "img.save(buf, format='PNG')"),
                ('python', '-c', "print(format(123, 'x'))"),
                ('missing-rg-orchestra-test.exe',), ('npm', 'test'), ('pwsh', '-Command', 'Get-Location')]:
        assert program(*cmd) == 'write', cmd
    for cmd in [(r'C:\bin\CURL.EXE', '-T', 'a'), ('rm', '-rf', 'tmp'), ('git', '-C', '.', 'push'),
                ('bash', '-c', 'rm test'), ('powershell.exe', '-Command', 'Remove-Item x'),
                ('cmd.exe', '/c', 'del /q test'), ('cmd', '/c', 'format C:'), ('python', '-c', 'os.unlink(x)'),
                ('python', '-m', 'pip', 'install', 'pkg'), ('npm', 'publish'), ('scp', 'x', 'y:z')]:
        assert program(*cmd) == 'critical', cmd
    print('P43 只读、普通写入、强审批及 L5 常用命令兼容 OK')


def stamps():
    room = dict(id='r', level=2, mounts=['a', 'b'], mcp_tools=['x'], tool_plan='auto')
    tools = dict(read_file='path', mcp_x='arguments: 查询')
    original = cap.stamp(room, tools)
    assert len(original) <= 32 and original == cap.stamp(dict(room, x=300), dict(reversed(tools.items())))
    for change in (dict(id='s'), dict(level=5), dict(deny_files=True), dict(mode='native'),
                   dict(tool_plan='custom'), dict(tool_allow=['list_files']), dict(mounts=['b', 'a']),
                   dict(delegate=True), dict(bridge=False), dict(mcp_tools=[]), dict(mcp_bindings=dict(x='new'))):
        assert cap.stamp(dict(room, **change), tools) != original, change
    assert cap.stamp(room, dict(tools, mcp_x='arguments: 改动')) != original
    assert cap.stamp(room, dict(read_file='path')) != original
    with patch.object(Path, 'stat') as stat:
        scope = dict(room, mounts=[str(Path.cwd())])
        stat.return_value.st_dev, stat.return_value.st_ino = 1, 2
        before = cap.stamp(scope, tools)
        stat.return_value.st_ino = 3
        assert cap.stamp(scope, tools) != before
    print('P43 权限、工作根身份、扩展和签名指纹 OK')


if __name__ == '__main__':
    visibility()
    discovery()
    protocols()
    risks()
    stamps()
    print('Orchestra P43 capabilities OK')
