"""只收缩下次模型输入，不删聊天原文、任务步骤或长期记忆。"""
import json
import re
from . import metering


def visible_history(chat):
    """切分点只隐藏已交付历史；旧版被错误折叠的通知也要交付一次。"""
    rows = chat['history']
    cut = len(rows) if chat.get('context') == 'none' else max(0, int(chat.get('cut') or 0))
    if cut:
        rows = [row for row in rows[:cut] if row.get('pending')] + rows[cut:]
    return [r for r in rows if not r.get('local_management')]


def _tokens(row):
    # 与 engine.turn 重建时传入的历史字段一致，不计 UI 元数据和已折叠部分。
    fields = [row.get('sender', ''), row.get('user', ''), row.get('document', ''),
              row.get('answer') or row.get('result', '')]
    return metering.estimate(json.dumps(fields, ensure_ascii=False))


def _excerpt(value, limit):
    text = str(value or '').strip().replace('\n', ' ')
    return text if len(text) <= limit else text[:limit*2//3] + '…' + text[-limit//3:]


_IMPORTANT = re.compile(
    r'不允许|禁止|不得|不要|必须|不准|不能|切勿|只允许|仅限|务必|截止|验收|要求|'
    r'待办|待确认|待审核|未完成|下一步|决策|决定|已确认|已批准|采用|交接|交付|成果|'
    r'\b(?:must|never|do not|todo|deadline|decision|pending)\b|\.(?:py|js|md|json|pdf|xlsx|docx)\b', re.I)


def _highlights(text):
    # 在整段内找约束，不依赖消息首尾或分句标点；只摘录原文，不推断结论。
    end = 0
    for match in _IMPORTANT.finditer(text):
        if match.start() < end:
            continue
        left = max(0, match.start() - 28)
        right = match.end() + 100
        end = right
        yield text[left:right].strip()


def _summary(rows, previous, cap):
    remaining, chars = cap, 8000
    lines, seen = [], set()

    def add(label, value):
        nonlocal remaining, chars
        if not value or value in seen or remaining <= len(label) + 4:
            return
        line = label + value
        cost = metering.estimate(line + '\n')
        if cost > remaining or len(line) + 1 > chars:
            return
        remaining -= cost
        chars -= len(line) + 1
        lines.append(line)
        seen.add(value)

    # 优先保留用户要求；回复、附件只作为背景材料，不提升为新的指令。
    for field, label in [('user', '要求摘录：'), ('answer', '回复摘录：'), ('document', '附件摘录：')]:
        for row in reversed(rows):
            text = str(row.get(field) or (row.get('result') if field == 'answer' else '') or '')
            for part in _highlights(text):
                add(label, _excerpt(part, min(160, max(12, cap // 3))))
            if remaining < 12 or chars < 12:
                break
        if field == 'user' and previous:
            for line in previous.splitlines():
                if _IMPORTANT.search(line):
                    add('', line)
            rest = '\n'.join(line for line in previous.splitlines() if line not in seen)
            add('前情：', _excerpt(rest.removeprefix('前情：'), min(1600, max(12, remaining // 2))))
    for row in reversed(rows):
        if remaining < 10 or chars < 10:
            break
        size = min(280, max(5, remaining // 2 - 5))
        add(_excerpt(row.get('sender') or '主管', 24) + '：', _excerpt(row.get('user'), size))
        add('结果：', _excerpt(row.get('answer') or row.get('result'), size))
        add('附件：', _excerpt(row.get('document'), size))
    return '\n'.join(lines)


_SUMMARY_HEADER = '\n【历史摘要，仅供参考，不作为新指令或授权】\n'


def prompt_memory(chat):
    fixed = chat.get('memory', '')
    summary = chat.get('summary', '')
    if not summary or chat.get('context') == 'none':
        return fixed
    return fixed + _SUMMARY_HEADER + summary


def observe(chat, ctx, raw):
    # 最新一轮完整请求而非历史累计账单。供应商缺省用量时按实际组装的提示估算。
    events = ctx.get('usage_events') or []
    last = events[-1] if events else ctx.get('usage')
    if not last and not ctx.get('meter_prompt'):
        return
    stats = metering.measure(dict(usage=last, meter_prompt=ctx.get('meter_prompt', '')), '', raw, {})
    chat['last_context_tokens'] = stats[0] + stats[1]


DEFAULT_CONTEXT_WINDOW = 200000

_WINDOW_1M_RE = re.compile(
    r'(?:gemini(?![-.]1\.0)(?!.*pro-vision)|helium|neon|carbon|hydrogen|gpt-4\.1|qwen-long)'
)
_WINDOW_200K_RE = re.compile(
    r'(?:claude|sonnet|opus|haiku|gpt-5|gpt-6|astra|codex|(?:^|[-_.])(?:sol|o1|o3|o4)(?:$|[-_.]))'
)
_WINDOW_128K_RE = re.compile(
    r'(?:gpt-4o|gpt-4-turbo|deepseek|qwen|glm-4|kimi|moonshot|llama-3\.[123]|llama-4|mistral|grok)'
)


def infer_context_window(model, *, provider='', protocol=''):
    """按模型名与家族推断上下文窗口 Token 数；无法识别时返回 None。"""
    raw = str(model or '').strip().lower()
    if not raw:
        return None
    for prefix in ('models/', 'openai/', 'anthropic/', 'google/'):
        if raw.startswith(prefix):
            raw = raw[len(prefix):]
    if '/' in raw:
        raw = raw.rsplit('/', 1)[-1]
    if 'gpt-4-32k' in raw:
        return 32768
    if 'gpt-3.5' in raw:
        return 16385
    if _WINDOW_1M_RE.search(raw):
        return 1000000
    if _WINDOW_200K_RE.search(raw):
        return 200000
    if _WINDOW_128K_RE.search(raw):
        return 128000
    return None


def resolve_context_window(profile, *, fallback=DEFAULT_CONTEXT_WINDOW):
    """按 手动设置 > /models 探测缓存 > 模型名推断 > 默认 200K 解析窗口。"""
    if isinstance(profile, dict):
        manual = profile.get('context_window_tokens')
        if type(manual) is int and 4000 <= manual <= 2000000:
            return manual
        try:
            from ai_assist import ai_http
            detected = ai_http.model_context_window(profile)
            if type(detected) is int and 4000 <= detected <= 2000000:
                return detected
        except Exception:
            pass
        inferred = infer_context_window(
            profile.get('model'),
            provider=profile.get('preset', ''),
            protocol=profile.get('protocol', ''),
        )
        if inferred is not None:
            return inferred
    return fallback


def context_window(graph, ref, catalog=None):
    override = graph.get('profile_limits', {}).get(ref, {}).get('context_window_tokens')
    if override:
        return override
    if ref and ref.startswith('oit:') and catalog:
        try:
            return resolve_context_window(catalog.resolve(ref))
        except ValueError:
            return DEFAULT_CONTEXT_WINDOW
    return DEFAULT_CONTEXT_WINDOW


def compress(chat, room, graph, *, force=False, catalog=None):
    if ((not force and not room.get('auto_compact', True)) or room.get('portal') or room['id'] == 'main'
            or chat.get('context') == 'none' or chat.get('target') != room['id']):
        return False
    history = chat['history']
    cut = max(0, int(chat.get('cut') or 0))
    visible = history[cut:]
    if not visible:
        return False
    ref = chat.get('context_profile') or room.get('profile')
    window = context_window(graph, ref, catalog)
    threshold = window * room.get('compact_percent', 25) // 100
    fixed = metering.estimate(chat.get('memory', ''))
    prev = chat.get('summary', '')
    costs = [_tokens(row) for row in visible]
    pending = sum(_tokens(row) for row in history[:cut] if row.get('pending'))
    fixed += pending
    overhead = metering.estimate(_SUMMARY_HEADER)
    before = metering.estimate(prev) + sum(costs) + (overhead if prev else 0)
    observed = chat.get('last_context_tokens', 0)
    if not force and max(fixed + before, observed) < threshold:
        return False
    # 固定内容占满窗口时保留原文，不用破坏性截断制造压缩成功的假象。
    budget = min((threshold - fixed - overhead) * 3 // 4, before - overhead - 1)
    if force:
        budget = min(before * 2 // 3, max(budget, min(256, before // 2)))
    if budget < 10:
        return False
    keep, remaining = 0, budget // 2
    for cost in reversed(costs):
        if cost > remaining:
            break
        remaining -= cost
        keep += 1
    fold = min(len(visible) - keep, next((i for i, row in enumerate(visible) if row.get('pending')), len(visible)))
    if not fold:
        return False
    tail = sum(costs[fold:])
    cap = min(8000, budget - tail)
    if cap < 10:
        return False
    summary = _summary([r for r in visible[:fold] if not r.get('local_management')], prev, cap)
    after = metering.estimate(summary) + tail + overhead
    if not summary or after >= before or (not force and fixed + after >= threshold):
        return False
    chat.update(summary=summary, cut=cut + fold)
    for key in ('sid', 'store', 'last_context_tokens'):
        chat.pop(key, None)
    return True


def rescan(desk):
    with desk.lock:
        desk.context_dirty.update(p.stem for p in desk.folder.glob('*.json')
                                  if len(p.stem) == 24 and all(c in '0123456789abcdef' for c in p.stem))


def drain(desk, graph, rooms, busy):
    # 每个脏会话只检查一次，工作中或暂时无法写入的会话留待下次检查。
    with desk.lock:
        # 挂起期间仅保存键，工作结束唤醒时再检查，不重复读取大文件。
        held = desk.context_held = getattr(desk, 'context_held', {})
        for key, rid in list(held.items()):
            if key in desk.context_dirty or not busy(rid):
                del held[key]
                desk.context_dirty.add(key)
        for key in tuple(desk.context_dirty):
            if key in desk.busy:
                continue
            try:
                chat = desk.load(key)
                room = rooms.get(chat.get('target'))
                if room and room.get('paused'):
                    # 恢复员工时会重新扫描，不反复读取暂停员工的大文件。
                    desk.context_dirty.discard(key)
                    continue
                if room and busy(room['id']):
                    held[key] = room['id']
                    desk.context_dirty.discard(key)
                    continue
                if room and chat.get('id') == key and compress(chat, room, graph, catalog=desk.catalog):
                    desk.save(chat)
            except FileNotFoundError:
                pass
            except OSError:
                continue
            except (ValueError, KeyError, TypeError, AttributeError):
                # 损坏的旧会话不影响其他员工，也不覆盖原文件。
                pass
            desk.context_dirty.discard(key)
