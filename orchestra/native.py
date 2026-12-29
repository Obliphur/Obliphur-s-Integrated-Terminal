"""把统一注册中心的授权声明适配到原生函数协议；保留旧导入入口。"""
import json

from .tool_registry import DESCRIPTIONS, schemas


def _gemini(schema):
    # Gemini 的 parameters 不是完整 JSON Schema，嵌套补丁、计划项也要裁掉不支持的键。
    schema.pop('additionalProperties', None)
    for prop in schema.get('properties', {}).values():
        _gemini(prop)
    if 'items' in schema:
        _gemini(schema['items'])


def declarations(tools, protocol):
    result = []
    for item in schemas(tools):
        schema = item.pop('inputSchema')
        if protocol == 'anthropic':
            result.append(dict(item, input_schema=schema))
        elif protocol == 'gemini':
            _gemini(schema)
            result.append(dict(item, parameters=schema))
        else:
            result.append(dict(type='function', function=dict(item, parameters=schema)))
    return [{'functionDeclarations': result}] if protocol == 'gemini' else result


def _call(block, key, envelope=None):
    # 只解开服务商的参数封套。业务类型统一留给运行时按当轮授权表处理。
    args = block.get(key, {})
    if isinstance(args, str):
        args = json.loads(args or '{}')
    if not isinstance(args, dict) or not isinstance(block.get('name'), str):
        raise ValueError('原生工具调用须包含工具名和参数对象')
    call = dict(tool=block['name'], args=args)
    for field in ('id', 'depends_on'):
        if envelope is not None and field in envelope:
            call[field] = envelope[field]
        elif field in block:
            call[field] = block[field]
    return call


def native_call(data, protocol):
    calls = []
    if protocol == 'anthropic':
        for block in data.get('content', []):
            if block.get('type') == 'tool_use':
                calls.append(_call(block, 'input'))
    elif protocol == 'gemini':
        for part in (data.get('candidates') or [{}])[0].get('content', {}).get('parts', []):
            if 'functionCall' in part and not part.get('thought'):
                calls.append(_call(part['functionCall'], 'args', part))
    else:
        message = (data.get('choices') or [{}])[0].get('message', {})
        for item in message.get('tool_calls') or []:
            calls.append(_call(item['function'], 'arguments', item))
    if not calls:
        return None
    return calls[0] if len(calls) == 1 else dict(tools=calls)
