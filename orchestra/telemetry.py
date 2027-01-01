"""任务级通信诊断。调用方持有任务锁；只累计数值，不留正文，不重复计费。"""
import time

from ai_assist.usage_log import parse_usage


def start(ctx):
    """同一个 ctx 可跨工具轮和重试复用，每次只保留本轮的观测。"""
    for key in ('_first_at', '_cli_timing', '_prompt_stats', '_native_stats', 'meter_prompt', 'usage', 'usage_events'):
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
    cli = ctx.get('_cli_timing')
    unsent = bool(failed and cli is not None and 'probe' in cli and 'launch' not in cli)
    _add(row, calls=1, failures=int(failed), model_ms=round((end - started) * 1000),
         unsent_probes=int(unsent), cli_probe_ms=round((cli or {}).get('probe', 0) * 1000),
         prompt_chars=0 if unsent else len(ctx.get('meter_prompt', message)), output_chars=len(raw or ''),
         session_reuses=int(not failed and stats.get('resume', False)),
         cache_requests=int(stats.get('cache_request', False)),
         dedup_chars=stats.get('dedup_chars', 0) + step_dedup,
         trimmed_chars=stats.get('trimmed_chars', 0) + step_trimmed,
         step_dedup_chars=step_dedup,
         step_trimmed_chars=step_trimmed,
         restored_reads=int(crep.get('restored_reads') or 0))
    # 与预算同一组用量事件，独立读缓存及推理不再加到总 Token。
    usage = [parse_usage(u) for u in (ctx.get('usage_events') or [ctx.get('usage')])]
    # 保留旧版综合读数兼容历史快照；独立读取与输入内命中分开显示，不能相加算命中率。
    _add(row, independent_cache_read_tokens=sum(u.get('cache_read_tokens', 0) for u in usage),
         cache_read_tokens=sum((u.get('cache_read_tokens') or u.get('cached_tokens') or 0) for u in usage),
         reasoning_tokens=sum(u['reasoning_tokens'] for u in usage))
    native = ctx.get('_native_stats')
    if crep or native or cli is not None:
        layers = crep.get('layers_tokens') or {}
        turns = row.setdefault('turns', [])
        turns.append(dict(
            turn=row['calls'],
            window=int(crep.get('window') or 0),
            compact_percent=int(crep.get('compact_percent') or 0),
            compact_limit=int(stats.get('compact_limit') or 0),
            work_budget=int(crep.get('work_budget') or 0),
            pressure=int(crep.get('work_pressure_level') or 0),
            input_estimate=int(stats.get('input_estimate') or 0),
            token_scale=float(crep.get('token_scale') or 1.0),
            layers_tokens={k: int(v or 0) for k, v in layers.items()},
            step_dedup_chars=step_dedup,
            step_trimmed_chars=step_trimmed,
            condensed_reads=int(crep.get('condensed_reads') or 0),
            restored_reads=int(crep.get('restored_reads') or 0),
            repeated_ops=int(crep.get('repeated_ops') or 0),
            folded_steps=int(crep.get('folded_steps') or 0),
            subtasks_inline=int(crep.get('subtasks_inline') or 0),
            subtasks_summary=int(crep.get('subtasks_summary') or 0),
        ))
        if cli is not None:
            launch = cli.get('launch', end)
            spawned = cli.get('spawned', launch)
            returned = cli.get('returned', end)
            probe = cli.get('probe', 0)
            # 只记录枚举和时间；没有进程句柄时不能将启动时间伪记为零。
            levels = ('auto', 'default', 'minimal', 'low', 'medium', 'high', 'xhigh', 'max', '默认')
            info = {k: cli[k] if cli.get(k) in levels else '未知' for k in ('requested', 'actual')}
            info.update(prepare_ms=max(0, round((launch-started-probe)*1000)), probe_ms=round(probe*1000),
                        wait_ms=max(0, round((returned-spawned)*1000)), parse_ms=max(0, round((end-returned)*1000)))
            if 'spawned' in cli:
                info['spawn_ms'] = round((spawned-launch)*1000)
            turns[-1]['cli'] = info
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
