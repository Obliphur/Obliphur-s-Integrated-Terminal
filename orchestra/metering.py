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
    return {k: tree.get(k, v) for k, v in dict(DEFAULTS, **EMPTY, budget_warning='', price_source='').items()}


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


def price_source(rates):
    """单价来源按实际调用时记录；绝不用当前配置倒推旧账。"""
    count = len(PRICES.keys() & rates.keys())
    return '默认单价' if not count else '配置单价' if count == len(PRICES) else '含默认单价'


def projected(ctx, rates, output):
    """整包校准估算。预检不假定缓存命中，重发须加回本轮已上报但未结算的用量。"""
    scale = max(.5, min(2.5, float(ctx.get('token_scale') or 1.)))
    tokens = ceil((estimate(ctx['meter_prompt']) + ctx.get('_overhead_tokens', 0)) * scale)
    tokens += 64 + 4096 * len(ctx.get('images') or ())
    if (ctx.get('_prompt_stats') or {}).get('resume'):
        tokens += ctx.get('_prior_context', 0)
    price = {**PRICES, **rates}
    cost = (tokens * max(price['input_price'], price['cached_price']) + output * price['output_price']) / 1e6
    prior = measure(ctx, '', '', rates, failed=True) if ctx.get('usage_events') else (0, 0, 0, 0.)
    return tokens + output + prior[0] + prior[1], cost + prior[3]


def shortage(tree, tokens, cost):
    """只有预计超额才拦截，恰好用尽时仍按既有规则保存并重放付费回执。"""
    bt, bc = tree.get('budget_tokens'), tree.get('budget_cost')
    if bt and tree['total_tokens'] + tokens > bt:
        return f"下一次请求预计需 {tokens} Token，剩余 {max(0, bt-tree['total_tokens'])} Token"
    if bc and tree['cost_est'] + cost > bc + 1e-12:
        return f"下一次请求预计需 ${cost:.8g}，剩余 ${max(0., bc-tree['cost_est']):.8g}（本地估价）"
    return ''


class BudgetBlocked(Exception):
    """本次发送预算不足；同轮前序请求可能已有计量回执。"""


def pressure(tree, node, stats, limit, *, target=0):
    """C0–C4 只收紧可裁剪资料；单轮过高或持续低缓存、低进展均可触发。"""
    from . import progress_eval
    progress = progress_eval.summary(node)
    high = min(64000, (limit or 0) // 2, target or 64000)
    if (not limit or not stats[0] or stats[2] * 4 >= stats[0]
            or progress['kind'] in ('work', 'evidence')):
        node.pop('cost_pressure', None)
        return
    mark = [tree.get('write_epoch', 0), node.get('best_done', 0), len(node.get('instructions') or ()),
            len(node.get('work_decisions') or ()), len(node.get('succeeded_calls') or ()),
            sum(1 for c in tree.get('nodes', ()) if c.get('parent') == node['id'] and c.get('output'))]
    old = node.get('cost_pressure') or {}
    if old.get('mark') != mark:
        old = {}
    streak = min(8, old.get('streak', 0) + 1) if stats[0] >= max(4096, high) else 0
    level = (streak + 1)//2
    # 保留最多二十个数值样本，不含正文。小额调用自然挤出旧样本，不能靠一次小请求冲掉压力。
    recent = old.get('recent', [])[-19:] + [[stats[0] - stats[2], round(stats[3], 8), int(progress['kind'] == 'information')]]
    n = len(recent)
    uncached = sum(r[0] for r in recent[-5:])
    cost = sum(r[1] for r in recent[-10:])
    if n >= 5 and uncached >= 120000:
        level = max(level, 1 + int(uncached >= 200000))
    if n >= 10 and uncached >= 80000 and (cost >= .25 or sum(r[0] for r in recent[-10:]) >= 320000):
        level = max(level, 3)
        if n == 20 and sum(r[2] for r in recent) < 5:
            level = 4
    if progress['kind'] == 'information':
        level = min(level, 2)
    node['cost_pressure'] = dict(mark=mark, streak=streak, level=level, recent=recent)


def attribute(tree, node, ctx, stats):
    """按发起调用时的阶段、上一轮进展分组；非工具调用与首次请求不冒充零进展。"""
    from . import progress_eval
    diag = tree.setdefault('diagnostics', {})
    usage = diag.setdefault('work_usage', {})
    stage = ctx.get('_stage_id') or ('review' if ctx.get('review_room') else 'unplanned')
    stages = usage.setdefault('by_stage', {})
    if len(stages) >= 32 and stage not in stages:
        stage = 'other'
    state = node.get('progress_eval') or {}
    prior = progress_eval.summary(node)['kind'] if state.get('call') == node.get('calls', 0)-1 else 'other'
    # 三个维度是同一费用的不同切面；只在各自维度内求和，不加入任务总额。
    category = (ctx.get('_context_report') or {}).get('work_kind') or 'other'
    for group, key in ((stages, stage), (usage.setdefault('after_progress', {}), prior),
                       (usage.setdefault('by_work_kind', {}), category)):
        row = group.setdefault(key, {})
        add(row, *stats)
        row['calls'] = row.get('calls', 0) + 1
    target = ctx.get('_work_budget') or 0
    limit = ctx.get('_compact_limit') or 0
    if not stats[4] and stats[0] and limit:
        for key, bound in (('above_target', target), ('above_threshold', limit)):
            if bound and stats[0] > bound:
                usage[key] = usage.get(key, 0) + 1


def reconcile_agy_usage(previous, current, events):
    """兼容直接传入原始事件的旧调用方；CLI 已统一差分的事件原样保留。"""
    from ai_assist.usage_log import agy_usage
    if len(events) != 1 or not isinstance(events[0], dict):
        current.pop('agy_totals', None)
        current.pop('agy_extra', None)
    elif '_agy_cumulative' not in events[0]:
        events[0] = agy_usage(previous, current, events[0])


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
