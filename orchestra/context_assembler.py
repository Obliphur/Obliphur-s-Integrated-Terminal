"""原任务与按序追加的工具历史在前；计划、交付和恢复信息放在末尾。"""
import math
import json

from . import dialog_history, idle_context, metering, rework, subtask_results, work_progress, work_state


def allocate_budgets(window, *, has_subtasks=False, has_code_steps=False, protocol_tokens=0,
                     compact_ratio=1.0, work_budget=None, fixed_tokens=None):
    """物理窗口预留输出；整包软预算内先扣协议和固定段，再按工作分配余量。"""
    win = int(window or idle_context.DEFAULT_CONTEXT_WINDOW)
    reserve = min(16384, max(256, win // 4))
    cap = max(0, min(win - reserve, work_budget if work_budget is not None else win))
    proto = max(0, int(protocol_tokens)) if protocol_tokens else min(4000, cap // 8)
    avail = max(0, cap - proto)
    l0_l1 = min(16000, avail * 15 // 100) if fixed_tokens is None else fixed_tokens
    rem = int(max(0, avail - l0_l1) * max(.25, min(1., compact_ratio)))
    if has_subtasks:
        weights = (28, 50, 11) if has_code_steps else (52, 19, 12)
    else:
        weights = (0, 80, 8) if has_code_steps else (0, 36, 14)
    l2, l3, l4 = (rem * w // 100 for w in weights)
    return dict(window=win, reserve=reserve, protocol=proto, avail=avail, L0_L1=l0_l1,
                L2=l2, L3=l3, L4=l4, L5=rem-l2-l3-l4)


def _has_code_steps(steps, node=None):
    if isinstance(node, dict) and (node.get('work_index') or node.get('file_versions')):
        return True
    code_names = ('read_file', 'read_result', 'search_code', 'search_files', 'list_files', 'batch_readonly', 'file_diff',
                  'write_file', 'edit_file', 'apply_patch', 'run_program', 'git', 'project_test')
    for s in (steps or ()):
        head = s[:80]
        if any(f'"{name}"' in head or f'[已折叠] {name}(' in head for name in code_names):
            return True
    return False


def _protect_steps(node, text, index_chars, *, retry=False):
    """只界定本轮投影的可省略部分，不改步骤台账，也不从源码正文推断失败。"""
    steps = node['steps']
    batch = work_state._latest_batch(node)
    end = len(text) - index_chars
    body, index = text[:end].rstrip('\n'), text[end:]
    cut = len(body)
    pinned = []
    failure = False
    for i, raw in enumerate(reversed(steps)):
        # 文件资料可按既有版本规则节选，不能把旧的整份资源或写入参数重新展开。
        source = raw.startswith(('["read_file"', '["read_result"', '["search_', '["list_files"', '["batch_readonly"'))
        error = not failure and not source and not raw.startswith('["write_file"') and (
            work_state._ERROR.search(raw) or '错误' in raw)
        failure = failure or bool(error)
        instruction = raw.startswith('上级补充指令：')
        if i >= batch and not error and not instruction:
            continue
        pos = body.rfind(raw)
        if retry and pos < 0 and not error and not instruction and not raw.startswith('["'):
            # 超窗重建时保护普通叙述步骤的首尾节选，不在节选之后再拼回原文。
            # 结构化回执、失败提示和上级指令仍按原规则保护。
            start = body.rfind(raw[:40])
            if start >= 0 and '…[已节选，可查结果索引]…' in body[start:] and raw[-40:] in body[start:]:
                cut = min(cut, start)
                continue
        if i < batch:
            if pos >= 0:
                cut = min(cut, pos)
                continue
            if source or raw.startswith('["write_file"'):
                # 投影已按版本回查/同版行合并或关键原句节选，保留该条，不恢复大段原文。
                start = body.rfind(raw.split(',', 1)[0] + ',')
                if start >= 0:
                    cut = min(cut, start)
                    continue
        if pos >= cut:
            continue
        if pos >= 0:
            # 仅移动独立的旧步骤，绝不从另一条回执或源码中删除同名片段。
            if (pos and body[pos-1] != '\n') or body[pos+len(raw):pos+len(raw)+1] not in ('', '\n'):
                pinned.append(raw)
                continue
            stop = min(len(body), pos + len(raw) + 1)
            body = body[:pos] + body[stop:]
            cut = max(pos, cut - (stop - pos))
        pinned.append(raw)
    # 宿主失败回执可能没有对应的正文步骤。
    for receipt in reversed(node.get('tool_receipts') or ()):
        result = receipt.get('result') or {}
        if result.get('status') == 'failed':
            error = result.get('error')
            if error and error not in text:
                pinned.append(f"{receipt.get('tool', '')} 失败：{error}")
            break
    return '\n'.join(filter(None, [body, *reversed(pinned), index])), cut


def _active_stage(tree):
    plan = tree.get('work_plan') or {}
    for st in ('进行中', '待办', '受阻'):
        for row in plan.get('stages') or ():
            if row.get('status') == st:
                return f"{row.get('title', '')} {row.get('note', '')}".strip()
    return ''


def finish_compact(node, room, window, compact, scale, *, overflow=False, reset=False):
    """只在回执已落账后重建基线；交接轮不是工作轮，不改变最近一批工具的边界。"""
    steps, changed = node.get('steps', []), False
    if steps:
        steps, changed = work_state.fold(node, window, compact, room=room, scale=scale,
                                         history=work_state.history_rows(node), force=True, overflow=overflow)
    if changed or reset:
        node.pop('dialog', None)
        node['steps'] = steps
        node.pop('read_excerpts', None)
        return True
    return False


def assemble(tree, node, room, *, window, compact=None, observed=False, handoff=False, prior_tokens=0, **options):
    """先按序组装完整请求。达到阈值才建立新基线，重试和回放不重写快照。"""
    window = int(window or idle_context.DEFAULT_CONTEXT_WINDOW)
    if options.get('max_chars') is not None or options.get('compact_ratio', 1.) < 1:
        return _render(tree, node, room, window=window, recovery=True, **options)
    scale = options.get('scale', 1.)
    protocol = options.get('protocol_tokens', 0)
    result = _render(tree, node, room, window=window, **options)
    if not compact or not result['report']['auto_compact']:
        return result
    capacity = window - result['report']['budgets']['reserve']
    threshold = idle_context.compact_threshold(window, room)
    size = protocol + result['input_tokens']
    pressure = max(size, prior_tokens) if result['dialog'] else size + prior_tokens
    # 固定协议或原始任务本身可能超过阈值。压缩后先放行一次实际工作，降回线下后重新布防。
    if handoff and node.get('compact_floor') is not None:
        floor = node['compact_floor']
        if pressure < threshold:
            node.pop('compact_floor')
        elif pressure <= capacity:
            if not floor:
                node['compact_floor'] = pressure
                return result
            if pressure < floor + max(1, threshold // 4):
                return result
    if not observed and pressure < threshold and size <= capacity:
        return result
    if (handoff and not node.get('parent') and (node.get('dialog') or node.get('steps'))
            and pressure + 1024 <= capacity):
        result['handoff'] = True
        return result
    # 正式压缩后用同一份步骤摘要重建基线，不再引用旧下标或拼回旧回答。
    reset = node.get('dialog') and result.get('dialog') and (size > capacity or len(node['dialog']) > 1)
    changed = finish_compact(node, room, window, compact, scale, overflow=size > capacity, reset=reset)
    if options.get('chain') and not node.get('history_compacted'):
        node['history_compacted'] = True
        changed = True
    if changed:
        result = _render(tree, node, room, window=window, **options)
        size = protocol + result['input_tokens']
    if size > capacity:
        # 只在物理超窗时尝试可回查节选，最终由发送层核对不可丢失的段落。
        result = _render(tree, node, room, window=window, recovery=True, **options)
    if changed:
        result['compacted'] = result['report']['threshold_triggered'] = True
    return result


def assignment(node, room):
    """目录使用当前绑定的别名，派工范围不是授权，也不指定临时目录。"""
    if not node.get('parent') or node.get('action') != 'delegate':
        return ''
    from .areas import aliases
    scope = dict(write_paths=node.get('write_paths') or [], level=room.get('level', int(bool(room.get('agent')))),
                 folders=aliases(room) if room.get('mounts') else {})
    return ('【派工范围】' + json.dumps(scope, ensure_ascii=False, separators=(',', ':')) +
            '\nwrite_paths 是拟修改路径，不授予权限，空列表表示未声明。以当前目录、可用工具和审批为准。'
            '交付时分列完成项、未验证项与阻碍。')


def _render(tree, node, room, *, window, docs='', shared_paths=(), shared_artifacts=(),
            recovery_note='', delivery_note='', tools=None, protocol_tokens=0, scale=1.0,
            auto_compact=True, is_agy=False, compact_ratio=1.0, mark_inline=True, rooms=None,
            max_chars=None, store=None, remember_excerpts=False, search_terms=(), recovery=False, dialog_route=None,
            dialog_tail='', instructions=(), chain=()):
    """组装 L0–L5 工作消息并输出结构化诊断报告（不含任何正文）。"""
    scale = max(0.5, min(2.5, float(scale or 1.0)))
    auto_compact = auto_compact and room.get('auto_compact', True)
    # 纯格式化可省略工具；运行时显式传空表表示本轮没有工具，不能回填受限正文。
    if tools is None:
        tools = node.get('tool_names', ())
    steps = node.get('steps') or ()
    children = subtask_results.descendants(tree, node.get('id'), direct_only=True)
    has_subtasks = bool(children) and not tree.get('scheduled')
    has_code = _has_code_steps(steps, node)
    window = int(window or idle_context.DEFAULT_CONTEXT_WINDOW)
    threshold = idle_context.compact_threshold(window, room)
    target = threshold if recovery and auto_compact else window

    # L0: 原始要求 + 附件摘录 + 待处理补充指示
    original = '\n'.join(filter(None, (node.get('message', ''), assignment(node, room))))
    stage_text = _active_stage(tree) if not node.get('parent') else ''
    l0_text = '\n'.join(p for p in (original, docs) if p)
    task_length = len(l0_text)
    l0_text, prefix = rework.project(node, chain, l0_text, None if recovery else dialog_route)

    # L1: 工作状态（阶段计划、下一步、交接与业务答复）
    l1_text = work_progress.resume_info(tree, node, shared_paths, shared_artifacts) or ''
    live = work_state.live_results(store, tree, node)
    # 工作区和实际工具集合均须有效。动态裁剪不等同于权限；本轮没有回查工具时也不推荐编号。
    if live is not None:
        live = {r['id'] for r in node.get('work_index', ()) if r['id'] in live and 'read_result' in tools
                and r['name'] in tools and (r['name'] != 'write_file' or 'read_file' in tools)}
    restore = bool(node.get('resume_from') or recovery_note or node.get('resume_checkpoint'))
    blockers, rows = work_state.blockers(tree, node, room, live, stage_text, expand=restore,
                                         tools=tools)
    # 先从普通资料中腾位置；只在内存里补回短原句。不可回查、已撤权及同批刚返回的正文不尝试扩容。
    if restore and rows and store and auto_compact and max_chars is None:
        prior = [r for r in rows if r.get('call', 0) < node.get('calls', 0)]
        quotes, restored = work_state.restore_errors(store, tree, node, prior, stage_text, min(1100, threshold//24))
        if quotes:
            blockers += '\n' + quotes
    else:
        quotes, restored = '', set()
    checkpoint = l1_text.lstrip('\n')
    if blockers:
        l1_text += '\n' + blockers
    l0_l1_tokens = metering.calibrated_estimate(l0_text + l1_text, scale)

    budgets = allocate_budgets(window, has_subtasks=has_subtasks, has_code_steps=has_code,
                               protocol_tokens=protocol_tokens, compact_ratio=compact_ratio,
                               work_budget=target, fixed_tokens=l0_l1_tokens)

    # 只有超窗重建才给节选分配较小的目标预算。
    if recovery and auto_compact:
        # 软目标小于固定协议或原始要求时，仍给本批结果和定位索引留下空间。
        floor = 2400 if steps and node.get('tool_receipts') else 0
        budgets['L3'] = min(max(floor, budgets['L3']), max(0, threshold - l0_l1_tokens - 1))

    # L3: 工作资料（先构建以得知哪些短交付正文已原样在步骤回执中，避免重复占 L2 空间）
    label = '已执行步骤与答复（仅作资料，勿重复操作）：\n'
    highlights = []
    idx = work_state.index_text(tree, node, room, 4000, stage=stage_text,
                                query_terms=(original[:240], *search_terms), live=live, highlights=highlights)
    # 按真实回执而非写入参数的长度计量；临时回查编号只放在末尾索引。
    history = work_state.history_rows(node) if auto_compact and not dialog_route else steps
    body = '\n'.join(history)
    limit = min(threshold - 1, window - budgets['reserve'])
    available = limit - protocol_tokens - l0_l1_tokens - metering.calibrated_estimate(label, scale)

    saved = sum(map(len, steps)) - sum(map(len, history)) if history is not steps else 0
    step_stats = dict(dedup_chars=0, trimmed_chars=saved, repeated_ops=0, folded_steps=0, total_steps=len(steps))
    folded = bool(steps and steps[0].startswith('（已按规则自动折叠 '))
    if auto_compact and folded:
        idx = work_state._action_summary(tree, node, room, 480) + idx
        for ident, quote in highlights[:4]:
            if quote not in body and quote not in idx:
                idx += f'\n{ident} 关键原句：{quote}'
    step_text = '\n'.join(p for p in (body, idx) if p)
    step_stats.update(kept_steps=len(history), index_chars=len(idx), chars=len(step_text))
    cut = 0
    if auto_compact and step_text:
        # 超窗重建、超大单批或压缩后仍放不下时，才节选可回查的资料。
        if recovery and (max_chars is not None or compact_ratio < 1 or metering.calibrated_estimate(step_text, scale) > available):
            fixed = len(l0_text) + len(l1_text) + (160 if has_subtasks else 0) + 120
            step_text, step_stats = work_state.context_with_stats(
                tree, node, room, window, stage=stage_text, query_terms=(original[:240], *search_terms),
                char_budget=None if max_chars is None else max(240, int(max_chars) - fixed),
                scale=math.ceil(scale * 8) / 8 if protocol_tokens and compact_ratio == 1 else scale,
                token_budget=max(1, budgets['L3'] if has_subtasks or compact_ratio < 1 or max_chars is not None
                                 else threshold - l0_l1_tokens - protocol_tokens - 1),
                fixed_tokens=l0_l1_tokens, store=store, live=live,
                remember_excerpts=remember_excerpts and compact_ratio == 1)
            if steps:
                step_text, cut = _protect_steps(node, step_text, step_stats['index_chars'], retry=max_chars is not None)
        elif steps:
            early = history[:-work_state._latest_batch(node)]
            cut = sum(len(row) + 1 for row in early)
            # 不移动旧指令；发送层二次裁剪也不能丢掉它。
            for i, row in enumerate(early):
                if row.startswith('上级补充指令：'):
                    cut = sum(len(part) + 1 for part in early[:i])
                    break
    l3_tokens = metering.calibrated_estimate(step_text, scale)
    l3_surplus = max(0, budgets['L3'] - l3_tokens)
    if has_subtasks:
        budgets['L3'] -= l3_surplus
        budgets['L2'] += l3_surplus

    # L2: 协作成果与下属完成状态（独立常驻）
    l2_text = ''
    team_parts = {}
    sub_stats = dict(total=0, done_count=0, active_count=0, blocked_count=0,
                     inline_count=0, summary_count=0, unread_total=0, all_done=False, chars=0)
    if has_subtasks:
        l2_text, sub_stats = subtask_results.format_section(
            tree, node, rooms,
            token_budget=budgets['L2'] if auto_compact else None,
            char_budget=None if auto_compact else sum(len(c.get('output') or '') + 512 for c in children) + 512,
            mark_inline=mark_inline,
            scale=scale,
            steps_text=step_text, parts=team_parts if dialog_route and not recovery else None,
        )
    l2_tokens = metering.calibrated_estimate(l2_text, scale)

    # 只传递真实恢复点，不把分析指标变成模型指令。
    l4_parts = []
    if recovery_note:
        l4_parts.append('断点恢复提示：' + recovery_note)
    if delivery_note:
        l4_parts.append(delivery_note)
    l4_text = '\n'.join(l4_parts)
    l4_tokens = metering.calibrated_estimate(l4_text, scale)

    # 拼装最终消息：稳定前缀在前、动态状态在后（L0 → L3 → L1 → L2 → L4），最大化前缀缓存命中
    sections = [l0_text]
    step_span = None
    if step_text:
        start = (len(l0_text) + 1 if l0_text else 0) + len(label)
        if cut:
            step_span = (start, start + cut)
        sections.append(label + step_text)
    # 资料索引、计划和后续插话会变化。只按组装时的位置区分，绝不反查用户正文。
    stable_chars = len(l0_text)
    if step_text:
        stable_chars = start + len(step_text) - step_stats['index_chars']
        if step_stats['index_chars']:
            stable_chars = max(len(l0_text), stable_chars - 1)
    if l1_text:
        sections.append(l1_text.lstrip('\n'))
    if l2_text:
        sections.append(l2_text)
    if l4_text:
        sections.append(l4_text)
    message = '\n'.join(s for s in sections if s)

    report = dict(
        stable_chars=stable_chars, task_chars=len(l0_text),
        window=int(window or budgets['window']),
        token_scale=round(scale, 3),
        compact_ratio=round(compact_ratio, 2),
        compact_percent=int(step_stats.get('compact_percent') or idle_context.effective_compact_percent(room, node.get('compact_state'))),
        threshold_triggered=bool(step_stats.get('threshold_triggered')),
        auto_compact=bool(auto_compact), protected_steps=bool(steps),
        work_budget=0, work_budget_target=0, work_budget_effective=0,
        work_kind='other', work_budget_reason='', brief_saved_chars=0,
        blocker_refs=len(rows), restored_errors=len(restored), recovery_boost=False,
        compact_hard_limit=threshold, work_pressure_level=0,
        layers_tokens=dict(
            L0_L1=l0_l1_tokens,
            L2=l2_tokens,
            L3=l3_tokens,
            L4=l4_tokens,
            L5_budget=budgets['L5'],
        ),
        budgets=dict(L0_L1=budgets['L0_L1'], L2=budgets['L2'], L3=budgets['L3'], L4=budgets['L4'], L5=budgets['L5'], protocol=budgets['protocol'], reserve=budgets['reserve']),
        step_dedup_chars=step_stats['dedup_chars'],
        step_trimmed_chars=step_stats['trimmed_chars'],
        condensed_reads=step_stats.get('condensed_reads', 0),
        restored_reads=step_stats.get('restored_reads', 0),
        repeated_ops=step_stats['repeated_ops'],
        folded_steps=max(int(folded), step_stats['folded_steps']),
        kept_steps=step_stats['kept_steps'],
        total_steps=step_stats['total_steps'],
        subtasks_inline=sub_stats['inline_count'],
        subtasks_summary=sub_stats['summary_count'],
        unread_subtask_chars=sub_stats['unread_total'],
        all_subtasks_done=sub_stats['all_done'],
    )
    coverage = {'task': l0_text[:len(l0_text)-task_length] + original, 'checkpoint': checkpoint,
                'blockers': blockers}
    if step_text and steps:
        # 只检查受保护的本批投影，不能把早期可裁剪段或索引误算成本批。
        latest = step_text[cut:] if auto_compact else '\n'.join(steps[-work_state._latest_batch(node):])
        if auto_compact and step_stats['index_chars']:
            latest = latest[:-step_stats['index_chars']]
        coverage['latest'] = latest.strip('\n')
    dialog = None
    if dialog_route and not recovery:
        dialog = dialog_history.prepare(node, l0_text, dict(index=idx, state=l1_text, **team_parts, recovery=l4_text), dialog_route)
        if prefix:
            dialog['prefix'] = prefix
        extra, _, _ = dialog_history.supplement(dialog, dialog_tail, instructions, dialog_tail)
        messages, _ = dialog_history.render(dialog, extra, native=dialog_route[-1])
        step_span = None
    size = metering.calibrated_estimate(dialog_history.dump(messages) if dialog else message, scale)
    return dict(message=message, dialog=dialog, input_tokens=size, compacted=False, step_text=step_text, step_span=step_span, l5_budget_tokens=budgets['L5'],
                report=report, coverage={k:v for k,v in coverage.items() if v})
