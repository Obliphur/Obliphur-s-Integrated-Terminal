"""任务级通信诊断。调用方持有任务锁；只累计数值，不留正文，不重复计费。"""
from contextvars import ContextVar
from functools import wraps
import hashlib
import threading
import time

from ai_assist.usage_log import cache_counts, parse_usage


# 任务库由多个任务共享。只在当前执行线程绑定计时器，不给界面查询记账。
db_scope = ContextVar('orchestra_db_scope', default=None)


class Timings:
    def __init__(self):
        self.lock = threading.Lock()
        self.pending = {}

    def add(self, name, started):
        elapsed = max(0, time.perf_counter() - started)
        with self.lock:
            self.pending[name] = self.pending.get(name, 0) + elapsed

    def flush(self, tree):
        with self.lock:
            if self.pending:
                counters = tree.setdefault('diagnostics', {}).setdefault('timings', {})
                for name, seconds in self.pending.items():
                    counters[name] = counters.get(name, 0) + seconds
                self.pending.clear()


def track_db(fn):
    @wraps(fn)
    def tracked(job, *args, **kwargs):
        token = db_scope.set((job.db, job.timings))
        try:
            return fn(job, *args, **kwargs)
        finally:
            db_scope.reset(token)
    return tracked


def _blocks(text):
    """分界只取决于块序号。追加内容不重排旧块；每区最多 256 枚指纹。"""
    from .metering import estimate
    blocks = []
    pos = 0
    while pos < len(text):
        # 每 32 块扩大粒度，最后一块收纳剩余正文；差异定位到块，不假装逐字精确。
        width = 256 << (len(blocks) // 32) if len(blocks) < 255 else len(text) - pos
        part = text[pos:pos+width]
        blocks.append((hash(part), estimate(part), len(part)))
        pos += width
    return tuple(blocks)


def cache_sample(ctx, chat, cfg, tools, system, recall, history, current, *, anchor=''):
    """按本地请求逻辑顺序采样，不推断服务商内部模板、自动缓存或路由。"""
    # 执行上下文由每个节点独立创建，不跨任务、并行节点、切换模型或重建后的会话复用。
    info = ctx.get('info') or {}
    scope = hash(str((id(ctx), chat.get('id'), chat.get('context_profile'), ctx.get('review_profile'),
                      cfg.get('protocol'), cfg.get('model'), cfg.get('base_url'), ctx.get('review_room'),
                      info.get('task'), info.get('room'), cfg.get('family'), cfg.get('config_id'),
                      cfg.get('cache_mode') or cfg.get('orchestra_cache'), ctx.get('_cache_session'))))
    # 图片在用户内容前，不能把其后的相同文字算作连续前缀；不读取图片内容。
    # 纯 JSON 协议的声明已计入 system；以零长度签名观测工具集变化，避免再次计量。
    signatures = _blocks(tools) if tools else ((hash(str(sorted(ctx.get('tools', {}).items()))), 0, 0),)
    sections = dict(tools=signatures, system=_blocks(system))
    if not ctx.get('images'):
        sections.update(anchor=_blocks(anchor), recall=_blocks(recall), history=_blocks(history), current=_blocks(current))
    ctx['_cache_sample'] = scope, sections
    trace = ctx.get('_cache_trace')
    if trace is not None:
        for name, value in (('tools', tools or sorted(ctx.get('tools', {}).items())), ('system', system)):
            trace[name + '_digest'] = hashlib.sha256(str(value).encode('utf8', 'replace')).hexdigest()[:16]


def _cache_report(ctx, row, usage, failed):
    previous = ctx.pop('_cache_previous', None)
    sample = ctx.pop('_cache_sample', None)
    if failed or sample is None:
        return None
    scope, sections = sample
    # 只保留上一份本地指纹。诊断列表引用仅作同任务及清空判据，列表里不写入正文或指纹。
    turns = row.setdefault('turns', [])
    ctx['_cache_previous'] = scope, sections, turns
    before = previous[1] if previous and previous[0] == scope and previous[2] is turns and turns else None
    change = 'first'
    common = 0
    change_span = None
    if before is not None:
        change = 'none'
        for name, blocks in sections.items():
            if name not in before:
                change = 'images'
                break
            offset = matched = 0
            for old, new in zip(before[name], blocks):
                if old != new:
                    break
                common += new[1]
                offset += new[2]
                matched += 1
            if before[name] != blocks:
                change = name
                widths = [seq[matched][2] if matched < len(seq) else 0 for seq in (before[name], blocks)]
                if max(widths):
                    change_span = [offset, offset + min(widths)]
                break
        if change == 'none' and ('current' not in before or 'current' not in sections):
            change = 'images'
    # 多次结算的合计不能和最后一个请求的前缀直接比较；字段缺失也不是零命中证明。
    reported = usage[-1]['cache_reported']
    hits = usage[-1]['cached_tokens']
    if len(usage) > 1:
        hint = 'multiple_events'
    elif not reported:
        hint = 'not_reported'
    elif hits:
        hint = 'reported_hit'
    elif before is None:
        hint = 'no_baseline'
    elif change in ('tools', 'system', 'images'):
        hint = 'possible_prefix_change'
    else:
        hint = 'unknown'
    scale = max(.5, min(2.5, float(ctx.get('token_scale') or 1.)))
    return dict(common_tokens_estimate=round(common * scale), first_change=change, change_span=change_span,
                tools_changed=bool(before and sections['tools'] != before['tools']),
                system_changed=bool(before and sections['system'] != before['system']),
                reported=reported, cached_tokens=hits if reported else None, hint=hint,
                tools_estimate=round(sum(block[1] for block in sections['tools']) * scale),
                system_estimate=round(sum(block[1] for block in sections['system']) * scale))


def start(ctx):
    """同一个 ctx 可跨工具轮和重试复用，每次只保留本轮的观测。"""
    for key in ('_first_at', '_cli_timing', '_prompt_stats', '_native_stats', '_cache_sample',
                '_cache_trace', '_turn_audit', 'meter_prompt', 'usage', 'usage_events'):
        ctx.pop(key, None)
    return time.monotonic()


def first(ctx):
    """只在真实、非空的流式文本回调里调用，不用完整返回时间代替首字。"""
    if '_first_at' not in ctx:
        ctx['_first_at'] = time.monotonic()


def _add(row, **counts):
    for key, value in counts.items():
        row[key] = row.get(key, 0) + value


def _coverage_report(stats):
    """未到适配器边界不采样；无探针与探针未命中不同。仅白名单枚举及计数可以持久化。"""
    sample = stats.get('coverage')
    if not isinstance(sample, dict) or sample.get('boundary') not in ('api_messages', 'agy_messages', 'cli_stdin'):
        return None
    result = dict(boundary=sample['boundary'])
    for stage in ('assembled', 'kept'):
        flags = sample.get(stage) or {}
        result[stage] = {key: flags[key] for key in ('task', 'brief', 'checkpoint', 'blockers', 'latest', 'tail')
                         if type(flags.get(key)) is int and flags[key] in (0, 1)}
    for key in ('expected_count', 'assembled_count', 'kept_count', 'trimmed_chars', 'message_trimmed_chars',
                'agy_trimmed_chars'):
        if type(sample.get(key)) is int:
            result[key] = sample[key]
    return result


def finish(tree, ctx, started, message, raw, failed=False):
    """各耗时均为累计毫秒；首字平均值的分母是 first_count 而不是 calls。
    合并步骤层去重/裁剪统计并保留最近 24 轮数值与规则枚举（严禁写入任何正文）。"""
    end = time.monotonic()
    row = tree.setdefault('diagnostics', {})
    stats = ctx.get('_prompt_stats', {})
    crep = ctx.get('_context_report') or {}
    step_dedup = int(crep.get('step_dedup_chars') or 0)
    step_trimmed = int(crep.get('step_trimmed_chars') or 0)
    brief_saved = max(0, int(crep.get('brief_saved_chars') or 0))
    cli = ctx.get('_cli_timing')
    unsent = bool(failed and cli is not None and 'probe' in cli and 'launch' not in cli)
    _add(row, calls=1, failures=int(failed), model_ms=round((end - started) * 1000),
         unsent_probes=int(unsent), cli_probe_ms=round((cli or {}).get('probe', 0) * 1000),
         prompt_chars=0 if unsent else len(ctx.get('meter_prompt', message)), output_chars=len(raw or ''),
         session_reuses=int(not failed and stats.get('resume', False)),
         cache_requests=int((ctx.get('_cache_trace') or {}).get('sent') in ('key', 'explicit')),
         dedup_chars=stats.get('dedup_chars', 0) + step_dedup,
         trimmed_chars=stats.get('trimmed_chars', 0) + step_trimmed,
         step_dedup_chars=step_dedup,
         step_trimmed_chars=step_trimmed, brief_saved_chars=brief_saved,
         restored_reads=int(crep.get('restored_reads') or 0))
    # 与预算同一组用量事件，独立读缓存及推理不再加到总 Token。
    usage = [parse_usage(u) for u in (ctx.get('usage_events') or [ctx.get('usage')])]
    # 保留旧版综合读数兼容历史快照；独立读取与输入内命中分开显示，不能相加算命中率。
    _add(row, independent_cache_read_tokens=sum(u.get('cache_read_tokens', 0) for u in usage),
         cache_read_tokens=sum((u.get('cache_read_tokens') or u.get('cached_tokens') or 0) for u in usage),
         reasoning_tokens=sum(u['reasoning_tokens'] for u in usage))
    native = ctx.get('_native_stats')
    cache = _cache_report(ctx, row, usage, failed)
    counts = cache_counts(ctx.get('usage_events') or [ctx.get('usage')])
    _add(row.setdefault('cache_counts', {}), **counts)
    audit = dict(ctx.get('_cache_trace') or {})
    audit.update(counts, failed=bool(failed), turn=row['calls'],
                 protocol_tokens=(crep.get('budgets') or {}).get('protocol', 0),
                 anchor_chars=stats.get('anchor_chars', 0), json_fallback=bool(ctx.get('json_fallback')),
                 folded=bool(crep.get('folded_steps')), work_budget=crep.get('work_budget', 0))
    if cache:
        audit.update(change=cache['first_change'], common=cache['common_tokens_estimate'])
        if cache['change_span'] is not None:
            audit['change_span'] = cache['change_span']
    ctx['_turn_audit'] = audit
    coverage = _coverage_report(stats)
    if crep or native or cache or coverage or cli is not None:
        layers = crep.get('layers_tokens') or {}
        turns = row.setdefault('turns', [])
        turns.append(dict(
            turn=row['calls'],
            window=int(crep.get('window') or 0),
            compact_percent=int(crep.get('compact_percent') or 0),
            compact_limit=int(stats.get('compact_limit') or 0),
            work_budget=int(crep.get('work_budget') or 0),
            work_budget_target=int(crep.get('work_budget_target') or 0),
            work_budget_effective=int(crep.get('work_budget_effective') or 0),
            work_kind=crep.get('work_kind', ''), work_budget_reason=crep.get('work_budget_reason', ''),
            pressure=int(crep.get('work_pressure_level') or 0),
            input_estimate=int(stats.get('input_estimate') or 0),
            token_scale=float(crep.get('token_scale') or 1.0),
            layers_tokens={k: int(v or 0) for k, v in layers.items()},
            step_dedup_chars=step_dedup,
            step_trimmed_chars=step_trimmed, brief_saved_chars=brief_saved,
            condensed_reads=int(crep.get('condensed_reads') or 0),
            restored_reads=int(crep.get('restored_reads') or 0),
            repeated_ops=int(crep.get('repeated_ops') or 0),
            folded_steps=int(crep.get('folded_steps') or 0),
            subtasks_inline=int(crep.get('subtasks_inline') or 0),
            subtasks_summary=int(crep.get('subtasks_summary') or 0),
        ))
        if coverage:
            coverage['failed'] = int(bool(failed))
            for key in ('blocker_refs', 'restored_errors', 'recovery_boost'):
                coverage[key] = int(crep.get(key) or 0)
            turns[-1]['coverage'] = coverage
        if cache:
            turns[-1]['cache'] = cache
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
