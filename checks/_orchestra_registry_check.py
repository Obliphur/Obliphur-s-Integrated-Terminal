"""P41 离线：授权工具声明、参数归一、跨协议批次、MCP 包装及可保存的回执。"""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from orchestra import devkit, edit_tools, image_tool, native, project_tools, protocol, source_tools, tool_registry, toolsets, workspace


def inventory():
    tools = {}
    for level in range(6):
        tools.update(workspace.tools(dict(level=level, mounts=[str(ROOT)], delegate=True), True, 'review'))
    tools.update(report_progress='message', follow_up='target,message', broadcast_down='message',
                 read_handoff='id', update_plan='stages,reason?', generate_image=image_tool.SIGNATURE)
    assert tools.keys() == toolsets.catalog().keys()
    tools.update(discover_tools='query?', mcp_demo='arguments: 演示：查词, 分页')
    return tools


def declarations(tools):
    items = {s['name']: s for s in native.schemas(tools)}
    assert items.keys() == tools.keys() == tool_registry.hints(tools).keys()
    for name, item in items.items():
        fields = item['inputSchema']['properties']
        assert set(fields) == {f.rstrip('?') for f in tools[name].partition(':')[0].split(',') if f}
        assert '扩展工具，参数' not in item['description']
    assert items['discover_tools']['inputSchema']['required'] == []
    assert items['run_test']['inputSchema']['properties']['name']['enum'] == list(workspace.TESTS)
    assert items['create_room']['inputSchema']['properties']['auto_compact']['type'] == 'boolean'
    assert items['mcp_demo']['inputSchema']['properties']['arguments']['type'] == 'string'
    assert '演示：查词, 分页' in items['mcp_demo']['description']
    for kind in ('anthropic', 'gemini', 'openai'):
        decl = native.declarations(tools, kind)
        if kind == 'gemini':
            assert 'additionalProperties' not in json.dumps(decl)
            decl = decl[0]['functionDeclarations']
        elif kind == 'openai':
            decl = [d['function'] for d in decl]
        assert [d['name'] for d in decl] == list(tools)
        for d in decl:
            schema = d.get('parameters') or d['input_schema']
            assert schema['required'] == items[d['name']]['inputSchema']['required']
            assert d['description'] == items[d['name']]['description']
    items['edit_file']['inputSchema']['properties']['edits']['items']['required'].clear()
    assert devkit.param('edit_file', 'edits')['items']['required'] == ['oldText', 'newText']
    selected = {name: tools[name] for name in ('discover_tools', 'edit_file', 'search_code', 'mcp_demo')}
    for options in ({'tool_protocol': 'json'}, {'json_fallback': True}, {'authorized_cli': 'cli'}, {}):
        text = protocol.prompt(dict(policy='auto', tools=selected, info={}, notes='', **options))
        assert all(key in text for key in ('discover_tools', 'query?', '已授权', '演示：查词', 'oldText',
                                            'regex?:boolean', 'context?:integer', 'depends_on'))
        assert 'run_program' not in text and 'schedule_task' not in text


def normalize(tools):
    def call(tool, **args):
        return tool_registry.normalize(dict(tool=tool, args=args), tools)['args']

    body = '  {"tool":"run_program","args":{}}\r\n'
    original = dict(path='a', content=body)
    assert call('write_file', **original) == original
    assert call('write_file', path='a', content='') == dict(path='a', content='')
    assert call('request_task', target='甲', message='null')['message'] == 'null'
    assert call('remember', message=body, scope='invalid_scope') == dict(message=body, scope='work')
    assert call('remember', message=body, scope=' Persona ') == dict(message=body, scope='persona')
    assert call('remember', message=body) == dict(message=body)
    assert call('run_program', program='python', arguments='["123","[]","false"]')['arguments'] == ['123','[]','false']
    assert call('search_code', query='true', context='2', regex='false', case_sensitive='TRUE') == dict(
        query='true', context=2, regex=False, case_sensitive=True)
    assert call('read_file', path='a', ranges='[["1", "2"],{"start":3,"end":4}]')['ranges'] == [[1, 2], [3, 4]]
    assert call('schedule_task', minutes='30', once='false', message='[]')['once'] is False
    assert call('create_room', name='乙', memory='职责', actions='send,delegate', retries='3')['actions'] == ['send', 'delegate']
    assert call('discover_tools') == {} and call('discover_tools', query='代码') == {'query': '代码'}
    edit = dict(path='b', edits=[dict(oldText=body, newText='[1]')])
    assert call('apply_patch', files=json.dumps([edit])) == dict(files=[edit])
    steps = [dict(id='a', target='甲', message='[]'), dict(target='乙', message='2', depends_on=['a'])]
    assert call('dispatch_plan', steps=json.dumps(steps))['steps'] == steps
    assert call('dispatch_parallel', items=[steps[0], dict(target='乙', message='{}')])['items'][0] == steps[0]
    payload = dict(word='  false ', nested=[False, 1, None, dict(body=body)])
    wrapped = call('mcp_demo', arguments=payload)
    assert wrapped == call('mcp_demo', arguments=json.dumps(payload))
    assert json.loads(wrapped['arguments']) == payload and call('mcp_demo') == {'arguments': '{}'}
    hidden = dict(tool='run_program', args={'arguments':'not-json'}, id='a', depends_on=[])
    assert tool_registry.normalize(hidden, {}) == hidden

    for broken in (dict(tool='read_file', args=dict(path='a', head=True)),
                   dict(tool='search_code', args=dict(query='x', regex='unknown')),
                   dict(tool='read_file', args=dict(path='a', ranges=[[0, 1]])),
                   dict(tool='run_program', args=dict(program='p', arguments='-c command')),
                   dict(tool='apply_patch', args=dict(files=[dict(path='p', edits=[{'oldText':'a'}])])),
                   dict(tool='write_file', args=dict(path='a', content={})),
                   dict(tool='list_connections', args={'_receipt':'假回执'}),
                   dict(tool='review_artifact', args=dict(id='a', verdict='maybe')),
                   dict(tool='discover_tools', args=dict(query=1)),
                   dict(tool='remember', args=dict(message='内容', scope=[])),
                   dict(tool='mcp_demo', args=dict(arguments='[]')),
                   dict(tool='mcp_demo', args=dict(arguments={'n':float('nan')})),
                   dict(tool='mcp_demo', args=dict(arguments={}, extra=True)),
                   dict(tool='courses', args=[], id='a'), dict(tool='courses', args={}, id=1),
                   dict(tool='courses', args={}, depends_on='["a"]'),
                   dict(tool='courses', args={}, depends_on=[{}]), dict(tools=[]), dict(tools=[dict(tools=[])])):
        try:
            tool_registry.normalize(broken, tools)
        except ValueError:
            continue
        raise AssertionError(broken)


def transports(tools):
    calls = [dict(id='a', tool='read_file', args=dict(path='demo', head='1')),
             dict(id='b', depends_on=['a'], tool='inspect_subtasks', args=dict(include_steps='false'))]
    expected = dict(tools=[dict(calls[0], args=dict(path='demo', head=1)), dict(calls[1], args=dict(include_steps=False))])
    wire = {'openai': dict(choices=[dict(message=dict(tool_calls=[]))]), 'anthropic': dict(content=[]),
            'gemini': dict(candidates=[dict(content=dict(parts=[dict(thought=True, functionCall={})]))])}
    for item in calls:
        name, args = item['tool'], item['args']
        extra = {k: v for k, v in item.items() if k not in ('tool', 'args')}
        wire['openai']['choices'][0]['message']['tool_calls'].append(dict(function=dict(name=name, arguments=json.dumps(args)), **extra))
        wire['anthropic']['content'].append(dict(type='tool_use', name=name, input=args, **extra))
        wire['gemini']['candidates'][0]['content']['parts'].append(dict(functionCall=dict(name=name, args=args, **extra)))
    for kind, data in wire.items():
        parsed = native.native_call(data, kind)
        assert parsed == dict(tools=calls)
        from_text = protocol.parse(json.dumps(parsed), 'auto', '')
        assert tool_registry.normalize(from_text, tools) == expected
        assert tool_registry.normalize(expected, tools) == expected
        assert native.native_call({}, kind) is None
    assert calls[0]['args']['head'] == '1'
    assert protocol.parse(json.dumps(dict(calls[1], comment='附注')), 'auto', '') == calls[1]
    assert 'malformed_tool' in protocol.parse('{"tools":[{},{}]}', 'silent', '')
    assert protocol.parse('{"result":"交付"}', 'always', '') == {'reply': '交付'}


def receipts():
    def result(name, *args, **kwargs):
        row = tool_registry.outcome(name, *args, **kwargs)
        data = json.dumps(row, ensure_ascii=False, allow_nan=False)
        assert '私有正文' not in data and len(data) < 2048 and json.loads(data) == row
        return row

    long = '私有正文' * 50000
    file = source_tools.ReadResult('退出码 1\n' + long, 'hash', [[1, 10]], 1000, truncated=True)
    read = result('read_file', file, reused=True)
    assert read['status'] == 'success' and read['reused'] and read['truncated'] and read['total_lines'] == 1000
    assert result('search_code', '【本页 2 个命中；已截断，下页 offset=2】\n私有正文')['next_offset'] == 2
    assert result('write_file', workspace.WriteResult('没有变化', 'v'))['changed'] is False
    edit = edit_tools.Result(long, [dict(folder='D1', path='a', before_sha='1', after_sha='2', content=long)])
    saved = result('apply_patch', edit)
    assert saved['change_count'] == 1 and saved['changes'][0]['after_sha'] == '2'
    cmd = project_tools.Result('退出码 2', long, dict(returncode=2, truncated_bytes=400, extra=long))
    receipt = result('project_test', cmd)
    assert receipt['status'] == 'failed' and receipt['returncode'] == 2 and receipt['truncated_bytes'] == 400
    assert result('run_program', '退出码 0\n私有正文')['returncode'] == 0
    assert result('run_test', '退出码 -1\n')['status'] == 'failed'
    assert result('mcp_demo', error='错误' * 500)['truncated']
    batch = [dict(tool='read_file', output=long), dict(tool='list_files', error='失败')]
    row = result('batch_readonly', json.dumps(batch))
    assert row['failed'] == 1 and row['count'] == 2 and row['status'] == 'failed'


if __name__ == '__main__':
    tools = inventory()
    declarations(tools)
    normalize(tools)
    transports(tools)
    receipts()
    print(f'Orchestra P41 统一注册中心（{len(tools)} 项工具、三种原生协议、JSON/CLI、MCP、批次回执）OK')
