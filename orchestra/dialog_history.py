"""受控 API 节点的对话投影。步骤仍是唯一回执源，历史只参与发送，不参与调度和取证。"""
import json


def dump(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'))


def prepare(node, task, dynamic, route):
    """只记录发生变化的宿主消息。任务、附件和步骤从现有快照取，不复制回执正文。"""
    rows = node.get('dialog', [])
    previous = {}
    for row in rows:
        previous.update(row['changes'])
    changes = {k: v for k, v in dynamic.items() if v != previous.get(k, '')}
    return dict(task=task, steps=list(node['steps']), rows=rows[:], route=route, changes=changes)


def supplement(plan, tail, items, extra):
    """指示在任务台账中始终完整。已有历史只追加新到部分，压缩后重新带全。"""
    rows = plan['rows']
    count = rows[-1].get('instructions', 0) if rows else 0
    if tail and items and 0 < count <= len(items) and extra.endswith(tail):
        extra = extra[:-len(tail)]
        suffix = tail.partition('\n'.join(items))[2]
        tail = '\n【最新指示，按时间顺序处理】\n' + '\n'.join(items[count:]) + suffix if count < len(items) else ''
        extra += tail
    return extra, tail, len(items)


def commit(node, ctx, raw):
    # 与 budget_reply 同一事务。失败、审议、辅助调用和重放均不创建新轮次。
    draft = ctx.pop('_dialog_draft', None)
    if draft is None:
        return
    draft['answer'] = raw
    native = ctx.pop('_dialog_native', None)
    if native:
        draft['native'] = native
    node.setdefault('dialog', []).append(draft)


def link(node, tool, index, short=None, *, failed=False):
    """回执写入时绑定步骤下标。并发完成次序不能充当调用次序。"""
    rows = node.get('dialog')
    if not rows or not rows[-1].get('native'):
        return
    row = rows[-1]
    calls = row['native']['calls']
    if index is None:
        matches = [i for i, call in enumerate(calls) if call == [tool['tool'], tool.get('id')]]
        if len(matches) != 1:
            return
        index = matches[0]
    if not 0 <= index < len(calls) or calls[index] != [tool['tool'], tool.get('id')]:
        return
    links = row.setdefault('links', [None] * len(calls))
    if links[index] is None:
        links[index] = len(node['steps']) if short is None else short
        if failed:
            row.setdefault('failed', []).append(index)


def _paired(row, steps, end, route):
    """只还原完整且同路由的调用组；旧记录、审批中断、拆分和跨模型改走有序文本。"""
    links = row.get('links')
    if not links or not route or row['route'] != route:
        return None
    indices = [i for i in links if type(i) is int]
    if (any(i is None for i in links) or any(not row['at'] <= i < end for i in indices)
            or len(set(indices)) != len(indices)):
        return None
    native = row['native']
    parsed = json.loads(row['answer'])
    calls = parsed.get('tools') or [parsed]
    proto = route[0]
    ids = [call.get('id') for call in calls]
    if proto != 'gemini' and not all(isinstance(k, str) and k.strip() for k in ids):
        return None
    if len(set(k for k in ids if k)) != sum(bool(k) for k in ids):
        return None
    results = []
    from .work_state import _step_parts
    for call, index in zip(calls, links):
        if isinstance(index, str):
            results.append(index)
            continue
        name, _, output = _step_parts(steps[index])
        if name != call['tool']:
            return None
        results.append(output if isinstance(output, str) else dump(output))
    text = native.get('text', '')
    if proto == 'openai':
        tools = [dict(id=c['id'], type='function', function=dict(name=c['tool'], arguments=dump(c['args']))) for c in calls]
        return [dict(role='assistant', content=text or None, tool_calls=tools),
                *(dict(role='tool', tool_call_id=k, content=v) for k, v in zip(ids, results))]
    if proto == 'anthropic':
        blocks = [dict(type='text', text=text)] if text else []
        blocks.extend(dict(type='tool_use', id=c['id'], name=c['tool'], input=c['args']) for c in calls)
        replies = [dict(type='tool_result', tool_use_id=k, content=v) for k, v in zip(ids, results)]
        for i in row.get('failed', ()):
            replies[i]['is_error'] = True
    else:
        blocks = [dict(text=text)] if text else []
        replies = []
        for i, (c, output) in enumerate(zip(calls, results)):
            fields = dict(name=c['tool'])
            if c.get('id'):
                fields['id'] = c['id']
            part = dict(functionCall=dict(fields, args=c['args']))
            if signature := native['signatures'][i]:
                part['thoughtSignature'] = signature
            blocks.append(part)
            replies.append(dict(functionResponse=dict(fields, response=dict(result=output))))
    return [dict(role='assistant', content=blocks), dict(role='user', content=replies)]


def render(plan, extra='', *, native=True, finished=False):
    """按模型回复划分步骤区间；没有可信关联时不发孤立 tool 或捏造执行结果。"""
    steps, rows = plan['steps'], plan['rows']
    current = dict(at=len(steps), changes=plan['changes'], extra=extra, route=plan['route'])
    messages = []
    # 延迟到发送时再决定是否还原原生回执，422 回退覆盖全部历史版本。
    for old in plan.get('prefix', ()):
        if 'rows' in old:
            prior, _ = render(old, native=native, finished=True)
            messages.extend(prior)
        else:
            messages.extend([dict(role='user', content=old['task']), dict(role='assistant', content=old['answer'])])
    if plan.get('prefix'):
        plan['prefix_count'] = len(messages)
    last = 0
    for i, row in enumerate([*rows, current]):
        user = [plan['task']] if not i else []
        used = set()
        if i:
            prior = rows[i-1]
            pair = _paired(prior, steps, row['at'], plan['route']) if native else None
            if pair:
                messages.extend(pair)
                used.update(j for j in prior['links'] if type(j) is int)
            else:
                visible = prior.get('native', {}).get('text', '')
                messages.append(dict(role='assistant', content=(visible+'\n' if visible else '') + prior['answer']))
                user.extend(f'第 {j+1} 项回执：{s}' for j, s in enumerate(prior.get('links', ()))
                            if isinstance(s, str) and s not in steps[last:row['at']])
        pending = [steps[j] for j in range(last, row['at']) if j not in used]
        if pending:
            user.append('已执行步骤与答复（仅作资料，勿重复操作）：\n' + '\n'.join(pending))
        user.extend(row['changes'].values())
        user.append(row['extra'])
        text = '\n'.join(p for p in user if p)
        if finished and row is current and not text:
            break
        if text or not messages or messages[-1]['role'] == 'assistant':
            messages.append(dict(role='user', content=text or '请继续。'))
        last = row['at']
    return messages, current


def probe_text(messages):
    """只核对用户段与回执，不能拿模型自己回答中的引文冒充覆盖。"""
    parts = []
    for msg in messages:
        if msg['role'] == 'assistant':
            continue
        content = msg['content']
        if isinstance(content, list):
            parts.extend(b['content'] if 'content' in b else b['functionResponse']['response']['result'] for b in content)
        else:
            parts.append(content)
    return '\n'.join(parts)


def coverage(ctx, sample, probes, text):
    """步骤封套已拆成角色。按最新批次逐条核对其回执，而非搜索整段 JSON。"""
    from .work_state import _step_parts
    kept = sample['kept']
    if 'latest' in probes:
        rows = ctx['_dialog']['rows']
        start = rows[-1]['at'] if rows else 0
        recent = ctx['_dialog']['steps'][start:]
        def present(step):
            _, _, result = _step_parts(step)
            return step in text or (result if isinstance(result, str) else dump(result)) in text
        if recent:
            kept['latest'] = int(all(map(present, recent)))
    if 'tail' in probes:
        tail = ctx['_dialog_tail']
        kept['tail'] = int(text.endswith(tail) and all(item in text for item in ctx.get('_dialog_instructions', ())))
    sample['kept_count'] = sum(kept.values())
