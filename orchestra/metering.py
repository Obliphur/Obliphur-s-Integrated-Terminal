"""按次计量，缓存命中包含在输入内；单价为每百万 Token 的美元数。"""
from math import ceil
from ai_assist.usage_log import parse_usage
from .board import require

DEFAULTS = dict(budget_tokens=0, budget_cost=0., budget_policy='warn', priority='normal')
PRICES = dict(input_price=1., output_price=3., cached_price=.25)
EMPTY = dict(in_tokens=0, out_tokens=0, cached_tokens=0, total_tokens=0, cost_est=0., estimated_turns=0, estimated=False)


def settings(req, graph):
    s = {k: req.get(k, graph.get(k, v)) for k, v in DEFAULTS.items()}
    require(type(s['budget_tokens']) is int and 0 <= s['budget_tokens'] <= 2**53-1, 'Token 预算无效')
    require(type(s['budget_cost']) in (int, float) and 0 <= s['budget_cost'] <= 1e12, '费用预算无效')
    require(s['budget_policy'] in ('warn', 'pause', 'downgrade'), '预算策略无效')
    require(s['priority'] in ('high', 'normal', 'background'), '任务优先级无效')
    return s


def public(tree):
    return {k: tree.get(k, v) for k, v in dict(DEFAULTS, **EMPTY, budget_warning='').items()}


def exceeded(t):
    return bool((t.get('budget_tokens') and t.get('total_tokens', 0) >= t['budget_tokens']) or
                (t.get('budget_cost') and t.get('cost_est', 0) >= t['budget_cost']))


def estimate(text):
    # 计量口径不变：ASCII 每四字符一个，其余每字符一个。长源码不要在每轮逐字符跑 Python。
    size = len(text)
    ascii_size = size if text.isascii() else len(text.encode('ascii', 'ignore'))
    return size - ascii_size + (ascii_size + 3) // 4


def calibrated_estimate(text, scale=1.0):
    """按供应商历史实测比率校正 Token 估算，倍率钳位在 [0.5, 2.5]。"""
    factor = max(0.5, min(2.5, float(scale or 1.0)))
    base = estimate(text)
    return base if factor == 1.0 else max(1 if text else 0, ceil(base * factor))


def update_scale(old_scale, estimated_tokens, actual_input_tokens):
    """EMA 平滑更新供应商 Token 估算偏差倍率。"""
    if not (estimated_tokens and actual_input_tokens and estimated_tokens > 0 and actual_input_tokens > 0):
        return max(0.5, min(2.5, float(old_scale or 1.0)))
    old = max(0.5, min(2.5, float(old_scale or 1.0)))
    ratio = max(0.5, min(2.5, float(actual_input_tokens) / float(estimated_tokens)))
    return round(0.7 * old + 0.3 * ratio, 4)


def reconcile_agy_usage(previous, current, events):
    """Antigravity 的单条终态 usage 是会话累计值。只在同一会话的完整计数间取差。
    ai_cli 每轮重建会话字典；基线随会话保存，仅保存数值，不改变供应商原始回执。"""
    baseline = previous.get('agy_totals') if previous else None
    current.pop('agy_totals', None)
    if not current.get('id') or len(events) != 1 or not isinstance(events[0], dict):
        return
    usage = events[0]
    if not (any(type(usage.get(k)) is int and usage[k] >= 0 for k in ('input_tokens', 'prompt_tokens', 'promptTokenCount'))
            and any(type(usage.get(k)) is int and usage[k] >= 0 for k in ('output_tokens', 'completion_tokens', 'candidatesTokenCount'))):
        return
    parsed = parse_usage(usage)
    cached = parsed['cached_tokens'] or usage.get('cached_tokens') or usage.get('cached_input_tokens') or 0
    totals = [parsed['input_tokens'], parsed['output_tokens'], cached if type(cached) is int else 0]
    current['agy_totals'] = totals
    if (not previous or current['id'] != previous.get('id') or not isinstance(baseline, list)
            or len(baseline) != 3 or any(type(n) is not int or n < 0 for n in baseline)):
        return
    # 计数回退表示重置；不能用旧会话的某一项去扣新会话的另一项。
    if any(now < last for now, last in zip(totals, baseline)):
        return
    i, o, c = (now - last for now, last in zip(totals, baseline))
    events[0] = dict(input_tokens=i, output_tokens=o, cached_tokens=c)


def measure(ctx, message, raw, rates, failed=False):
    events = ctx.get('usage_events', [])
    if len(events) > 1:
        parts = [measure(dict(usage=u), message, raw, rates, failed) for u in events]
        return (*[sum(column) for column in list(zip(*parts))[:4]], any(p[4] for p in parts))
    u = (events[0] if events else ctx.get('usage')) or {}
    if not isinstance(u, dict):
        u = {}
    stats = parse_usage(u)
    i, o = stats['input_tokens'], stats['output_tokens']
    c = stats['cached_tokens'] or u.get('cached_tokens') or u.get('cached_input_tokens') or 0
    missing_i = not any(type(u.get(k)) is int for k in ('input_tokens', 'prompt_tokens', 'promptTokenCount'))
    missing_o = not any(type(u.get(k)) is int for k in ('output_tokens', 'completion_tokens', 'candidatesTokenCount'))
    if missing_i and not failed:
        i = estimate(ctx.get('meter_prompt', message))
    if missing_o and not failed:
        o = estimate(raw or '')
    c = min(i, max(0, c)) if type(c) is int else 0
    price = {**PRICES, **rates}
    cost = ((i-c)*price['input_price'] + c*price['cached_price'] + o*price['output_price']) / 1e6
    return i, o, c, cost, (missing_i or missing_o) and not failed


def add(row, i, o, c, cost, estimated):
    for k, v in zip(('in_tokens', 'out_tokens', 'cached_tokens', 'estimated_turns'), (i, o, c, int(estimated))):
        row[k] = row.get(k, 0) + v
    row['total_tokens'] = row['in_tokens'] + row['out_tokens']
    row['cost_est'] = round(row.get('cost_est', 0.) + cost, 12)
    row['estimated'] = bool(row['estimated_turns'])
