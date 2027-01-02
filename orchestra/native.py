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


def _text_chars(value):
    if isinstance(value, str):
        return len(value)
    if isinstance(value, list):
        return sum(len(p['text']) for p in value if isinstance(p, dict) and isinstance(p.get('text'), str))
    return 0


def native_call(data, protocol, *, diagnostics=None):
    """按原协议提取工具，诊断只记同一候选中可见的文本和参数长度，不保留报文。"""
    calls = []
    text_chars = args_chars = 0

    def add(block, key, envelope=None):
        nonlocal args_chars
        call = _call(block, key, envelope)
        calls.append(call)
        if diagnostics is not None:
            value = block.get(key, {})
            # 流式组装或原生对象已没有原始字节，用紧凑 JSON 计字符。
            args_chars += len(value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, separators=(',', ':')))
    if protocol == 'anthropic':
        for block in data.get('content', []):
            if block.get('type') == 'tool_use':
                add(block, 'input')
            elif block.get('type') == 'text':
                text_chars += _text_chars(block.get('text'))
    elif protocol == 'gemini':
        for part in (data.get('candidates') or [{}])[0].get('content', {}).get('parts', []):
            if part.get('thought'):
                continue
            if 'functionCall' in part:
                add(part['functionCall'], 'args', part)
            text_chars += _text_chars(part.get('text'))
    else:
        message = (data.get('choices') or [{}])[0].get('message', {})
        text_chars = _text_chars(message.get('content'))
        for item in message.get('tool_calls') or []:
            add(item['function'], 'arguments', item)
    if not calls:
        return None
    if diagnostics is not None:
        diagnostics['_native_stats'] = dict(calls=len(calls), text_chars=text_chars, args_chars=args_chars)
        if diagnostics.get('_dialog_draft') is not None:
            # 仅保存可见文本和协议关联信息，不把推理正文、整份响应或签名写进诊断。
            from ai_assist.ai_http import strip_think
            item = dict(calls=[[c['tool'], c.get('id')] for c in calls])
            if protocol == 'gemini':
                parts = data['candidates'][0]['content']['parts']
                visible = [p for p in parts if not p.get('thought')]
                item['signatures'] = [p.get('thoughtSignature') for p in visible if 'functionCall' in p]
            elif protocol == 'anthropic':
                visible = [p for p in data['content'] if p.get('type') == 'text']
            else:
                body = message.get('content') or ''
                visible = body if isinstance(body, list) else [dict(text=body)]
            item['text'] = strip_think(''.join(p['text'] for p in visible if isinstance(p, dict) and isinstance(p.get('text'), str)))
            diagnostics['_dialog_native'] = item
    return calls[0] if len(calls) == 1 else dict(tools=calls)
