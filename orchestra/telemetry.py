"""任务级通信诊断。调用方持有任务锁；只累计数值，不留正文，不重复计费。"""
import time

from ai_assist.usage_log import parse_usage


def start(ctx):
    """同一个 ctx 可跨工具轮和重试复用，每次只保留本轮的观测。"""
    for key in ('_first_at', '_prompt_stats', '_native_stats', 'meter_prompt', 'usage', 'usage_events'):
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
    """各耗时均为累计毫秒；首字平均值的分母是 first_count 而不是 calls。
    合并步骤层去重/裁剪统计并保留最近 24 轮纯数值上下文摘要（严禁写入任何正文）。"""
    end = time.monotonic()
    row = tree.setdefault('diagnostics', {})
    stats = ctx.get('_prompt_stats', {})
    crep = ctx.get('_context_report') or {}
    step_dedup = int(crep.get('step_dedup_chars') or 0)
    step_trimmed = int(crep.get('step_trimmed_chars') or 0)
    _add(row, calls=1, failures=int(failed), model_ms=round((end - started) * 1000),
         prompt_chars=len(ctx.get('meter_prompt', message)), output_chars=len(raw or ''),
         session_reuses=int(not failed and stats.get('resume', False)),
         cache_requests=int(stats.get('cache_request', False)),
         dedup_chars=stats.get('dedup_chars', 0) + step_dedup,
         trimmed_chars=stats.get('trimmed_chars', 0) + step_trimmed,
         step_dedup_chars=step_dedup,
         step_trimmed_chars=step_trimmed)
    # 与预算同一组用量事件，独立读缓存及推理不再加到总 Token。
    usage = [parse_usage(u) for u in (ctx.get('usage_events') or [ctx.get('usage')])]
    _add(row, cache_read_tokens=sum(u.get('cache_read_tokens', 0) for u in usage),
         reasoning_tokens=sum(u['reasoning_tokens'] for u in usage))
    native = ctx.get('_native_stats')
    if crep or native:
        layers = crep.get('layers_tokens') or {}
        turns = row.setdefault('turns', [])
        turns.append(dict(
            turn=row['calls'],
            window=int(crep.get('window') or 0),
            token_scale=float(crep.get('token_scale') or 1.0),
            layers_tokens={k: int(v or 0) for k, v in layers.items()},
            step_dedup_chars=step_dedup,
            step_trimmed_chars=step_trimmed,
            condensed_reads=int(crep.get('condensed_reads') or 0),
            repeated_ops=int(crep.get('repeated_ops') or 0),
            folded_steps=int(crep.get('folded_steps') or 0),
            subtasks_inline=int(crep.get('subtasks_inline') or 0),
            subtasks_summary=int(crep.get('subtasks_summary') or 0),
        ))
        if native:
            turns[-1]['native'] = dict(calls=native['calls'], text_chars=native['text_chars'],
                                       args_chars=native['args_chars'], parsed_chars=len(raw or ''),
                                       output_tokens=usage[-1]['output_tokens'],
                                       reasoning_tokens=usage[-1]['reasoning_tokens'])
        del turns[:-24]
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
