"""任务级通信诊断。调用方持有任务锁；只累计数值，不留正文，不重复计费。"""
import time


def start(ctx):
    """同一个 ctx 可跨工具轮和重试复用，每次只保留本轮的观测。"""
    for key in ('_first_at', '_prompt_stats', 'meter_prompt', 'usage', 'usage_events'):
        ctx.pop(key, None)
    return time.monotonic()


def first(ctx):
    """只在真实、非空的流式文本回调里调用，不用完整返回时间代替首字。"""
    if '_first_at' not in ctx:
        ctx['_first_at'] = time.monotonic()


def _add(row, **counts):
    for key, value in counts.items():
        row[key] = row.get(key, 0) + value


def finish(tree, ctx, started, message, raw, failed=False):
    """各耗时均为累计毫秒；首字平均值的分母是 first_count 而不是 calls。"""
    end = time.monotonic()
    row = tree.setdefault('diagnostics', {})
    stats = ctx.get('_prompt_stats', {})
    _add(row, calls=1, failures=int(failed), model_ms=round((end - started) * 1000),
         prompt_chars=len(ctx.get('meter_prompt', message)), output_chars=len(raw or ''),
         session_reuses=int(not failed and stats.get('resume', False)),
         cache_requests=int(stats.get('cache_request', False)),
         dedup_chars=stats.get('dedup_chars', 0), trimmed_chars=stats.get('trimmed_chars', 0))
    stamp = ctx.get('_first_at')
    if stamp is not None and started <= stamp <= end:
        _add(row, first_count=1, first_ms=round((stamp - started) * 1000))
    return row


def tool(tree, name, elapsed, reused=False):
    """elapsed 为单调时钟秒差。命中幂等缓存也算一次工具请求，单独标出。"""
    row = tree.setdefault('diagnostics', {})
    ms = max(0, round(elapsed * 1000))
    _add(row, tool_calls=1, tool_ms=ms, tool_reuses=int(reused))
    tools = row.setdefault('tools', {})
    if name not in tools and len(tools) >= 64:
        name = '其他'
    _add(tools.setdefault(name, {}), calls=1, ms=ms, reused=int(reused))
