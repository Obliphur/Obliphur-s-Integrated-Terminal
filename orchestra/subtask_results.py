"""协作成果独立管理：复用子任务节点 output，提供版本化摘要、已读区间跟踪与分页全文读取。"""
import hashlib
import json
import re

from .board import require

SHORT_INLINE_LIMIT = 1600
PREVIEW_SHORT_LIMIT = 1200
PREVIEW_LONG_LIMIT = 600
DEFAULT_READ_LIMIT = 6000
MAX_READ_LIMIT = 24000
_CONCLUSION_RE = re.compile(r'结论|总结|汇总|建议|方案|风险|已完成|最终|验收|结论：|要点|下一步|实施顺序')


class SubtaskResult(str):
    """read_subtask_result 的带元数据回执。"""


def _digest(text):
    return hashlib.sha256(str(text or '').encode('utf-8', 'surrogatepass')).hexdigest()[:16]


def result_id(child):
    return 'S' + str(child.get('id') or '')[:8]


def revision(child):
    text = str(child.get('output') or '')
    rev = child.get('output_revision')
    if isinstance(rev, int) and rev > 0:
        return rev
    return 1 if text else 0


def record_output(node, output):
    """在节点写入 output 时统一登记哈希与递增版本号。"""
    text = str(output or '')
    node['output'] = text
    if not text:
        node.pop('output_sha', None)
        return revision(node)
    sha = _digest(text)
    if node.get('output_sha') != sha:
        prev = node.get('output_revision', node.get('previous_revision'))
        node['output_revision'] = (prev if isinstance(prev, int) and prev >= 0 else 0) + 1
        node['output_sha'] = sha
    elif not node.get('output_revision'):
        node['output_revision'] = 1
    return node['output_revision']


def _merge_ranges(ranges):
    cleaned = []
    for item in ranges or ():
        if isinstance(item, (list, tuple)) and len(item) == 2:
            s, e = int(item[0]), int(item[1])
            if e > s:
                cleaned.append([max(0, s), e])
    if not cleaned:
        return []
    cleaned.sort()
    merged = [cleaned[0]]
    for s, e in cleaned[1:]:
        if s <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e])
    return merged


def _covered_length(ranges, total):
    if total <= 0:
        return 0
    covered = 0
    for s, e in _merge_ranges(ranges):
        lo, hi = max(0, s), min(total, e)
        if hi > lo:
            covered += hi - lo
    return covered


def read_state(parent, child):
    """读取 parent 对 child 当前版本成果的已读区间与未读字数。"""
    text = str(child.get('output') or '')
    total = len(text)
    rev = revision(child)
    store = parent.get('subtask_reads') or {}
    entry = store.get(child.get('id'))
    if not isinstance(entry, dict) or entry.get('revision') != rev or rev == 0:
        ranges = []
    else:
        ranges = _merge_ranges(entry.get('ranges'))
    covered = _covered_length(ranges, total)
    unread = max(0, total - covered)
    already_read = total == 0 or unread == 0
    return dict(revision=rev, ranges=ranges, covered=covered, unread_chars=unread, already_read=already_read)


def mark_read(parent, child, start, end):
    """记录 parent 已查看 child 当前版本成果的 [start, end) 区间。"""
    cid = child.get('id')
    total = len(str(child.get('output') or ''))
    rev = revision(child)
    if not cid or rev <= 0 or total <= 0:
        return
    lo = max(0, min(total, int(start)))
    hi = max(lo, min(total, int(end)))
    if hi <= lo:
        return
    store = parent.setdefault('subtask_reads', {})
    entry = store.get(cid)
    if not isinstance(entry, dict) or entry.get('revision') != rev:
        ranges = []
    else:
        ranges = list(entry.get('ranges') or [])
    ranges.append([lo, hi])
    store[cid] = dict(revision=rev, ranges=_merge_ranges(ranges))


def first_unread_offset(parent, child):
    total = len(str(child.get('output') or ''))
    if total <= 0:
        return 0
    ranges = read_state(parent, child)['ranges']
    pos = 0
    for s, e in ranges:
        if s > pos:
            return pos
        pos = max(pos, e)
    return 0 if pos >= total else pos


def summary(text, max_len=240):
    """纯规则提取摘要：保留开头主旨/标题与末尾关键结论，零 AI 调用。"""
    raw = str(text or '').strip()
    if not raw:
        return ''
    if len(raw) <= max_len:
        return raw.replace('\n', ' ')
    lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    head_parts = []
    for ln in lines[:4]:
        if len(' / '.join(head_parts + [ln])) > max_len * 2 // 3:
            break
        head_parts.append(ln)
    if not head_parts:
        head = raw[:max_len * 2 // 3].replace('\n', ' ').strip()
    else:
        head = ' / '.join(head_parts)
    # 末尾优先选取含结论/建议/风险关键词的行
    tail_candidates = [ln for ln in lines[-6:] if ln not in head_parts and _CONCLUSION_RE.search(ln)]
    if not tail_candidates and lines and lines[-1] not in head_parts:
        tail_candidates = [lines[-1]]
    if not tail_candidates:
        return head[:max_len]
    left = max_len - len(head) - 3
    if left < 18:
        return head[:max_len]
    tail = tail_candidates[-1][:left]
    return f'{head} … {tail}' if tail else head[:max_len]


def _employee_name(target, rooms=None):
    if isinstance(rooms, dict):
        info = rooms.get(target)
        if isinstance(info, dict):
            return info.get('name') or target
        if isinstance(info, str) and info:
            return info
    return str(target or '')


def descendants(tree, parent_id, *, direct_only=False):
    """返回 parent_id 下的子任务节点列表（按树中顺序），过滤无输出的纯通知。"""
    if not parent_id:
        return []
    nodes = tree.get('nodes') or []
    allowed = {parent_id}
    rows = []
    for child in nodes:
        if child.get('parent') not in allowed:
            continue
        if not direct_only:
            allowed.add(child.get('id'))
        if child.get('kind') == 'notice' and not str(child.get('output') or '').strip():
            continue
        rows.append(child)
    return rows


def _is_done(child):
    return child.get('state') in ('已完成', '已接收', '已改派', '已接管')


def _is_active(child):
    return child.get('state') in ('待处理', '排队中', '执行中', '冷却重试中', '等待子任务', '等待并行子任务')


def meta(tree, parent, child, rooms=None):
    """构建结构化子任务成果元数据（不含完整长正文）。"""
    text = str(child.get('output') or '')
    total = len(text)
    rs = read_state(parent, child)
    preview_len = total if total <= PREVIEW_SHORT_LIMIT else PREVIEW_LONG_LIMIT
    return dict(
        task_id=child.get('id', ''),
        previous_task_id=child.get('previous_task_id', ''),
        alias=child.get('alias', ''),
        employee=_employee_name(child.get('target', ''), rooms),
        target=child.get('target', ''),
        state=child.get('state', ''),
        result_id=result_id(child),
        length=total,
        preview_length=preview_len,
        truncated=total > preview_len,
        already_read=rs['already_read'],
        read_ranges=rs['ranges'],
        unread_chars=rs['unread_chars'],
        revision=rs['revision'],
        summary=summary(text),
    )


def resolve_child(tree, parent, task_id):
    """在 parent 的后代子任务内按 id / alias / result_id 精确查找，禁止越权。"""
    ident = str(task_id or '').strip()
    require(ident, '请指定子任务编号 task_id')
    pool = descendants(tree, parent.get('id'))
    hits = [c for c in pool if c.get('id') == ident or result_id(c) == ident or (c.get('alias') and c.get('alias') == ident)]
    # 优先精确 id 命中
    exact_id = [c for c in hits if c.get('id') == ident]
    if len(exact_id) == 1:
        return exact_id[0]
    require(len(hits) == 1, '该子任务不存在、不唯一或无权访问')
    return hits[0]


def read(tree, parent, args, rooms=None):
    """分页读取指定下属子任务的完整交付正文，并更新 parent 的已读区间。"""
    child = resolve_child(tree, parent, args.get('task_id'))
    text = str(child.get('output') or '')
    offset = args.get('offset', 0)
    limit = args.get('limit', DEFAULT_READ_LIMIT)
    require(type(offset) is int and 0 <= offset <= len(text), '请指定有效字符偏移 offset')
    require(type(limit) is int and 1 <= limit <= MAX_READ_LIMIT, f'请指定有效页长 limit（1～{MAX_READ_LIMIT}）')
    end = min(len(text), offset + limit)
    mark_read(parent, child, offset, end)
    rs = read_state(parent, child)
    emp = _employee_name(child.get('target', ''), rooms)
    rid = result_id(child)
    header = (
        f'下属交付 {emp}（task_id={child["id"]}，{rid}，版本 {rs["revision"]}，'
        f'状态：{child.get("state", "")}，字符 {offset}:{end}/{len(text)}，未读 {rs["unread_chars"]} 字）'
    )
    if end < len(text):
        header += f' · 续读 offset={end}'
    elif not rs['already_read']:
        header += f' · 尚有未读区间，建议 offset={first_unread_offset(parent, child)}'
    body = text[offset:end] if text else '（当前尚无交付正文）'
    out = SubtaskResult(header + '\n' + body)
    out.task_id = child['id']
    out.result_id = rid
    out.revision = rs['revision']
    out.start = offset
    out.end = end
    out.total = len(text)
    out.complete = rs['already_read']
    out.employee = emp
    return out


def _estimate(text, scale=1.0):
    from . import metering
    return metering.estimate(text) if scale == 1.0 else max(1, int(round(metering.estimate(text) * max(0.5, min(2.5, scale)))))


def bind_step(child, index, entry):
    """只绑定宿主实际投递过的完整回执，不能按正文子串认领其它工具的输出。"""
    child['delivery_step'] = [revision(child), index, _digest(entry)]


def in_history(parent, child, steps_text=None):
    ref = child.get('delivery_step')
    if not ref or ref[0] != revision(child):
        return False
    _, index, digest = ref
    steps = parent.get('steps', ())
    if index >= len(steps) or _digest(steps[index]) != digest:
        # 正式压缩可能移动或移除回执；找不到完整回执时从子节点重建。
        return any(_digest(row) == digest and (steps_text is None or row in steps_text) for row in steps)
    return steps_text is None or steps[index] in steps_text


def format_section(tree, parent, rooms=None, *, token_budget=None, char_budget=None, mark_inline=True, scale=1.0, steps_text='', parts=None):
    """生成独立常驻的协作成果与下属完成状态区块（覆盖串行与并行）。
    若短成果全文已原样出现在本轮 steps_text 中，仅保留完成状态与索引避免重复占预算；
    若已被源码读取挤出 steps_text，则在独立区块内完整恢复正文。"""
    children = descendants(tree, parent.get('id'), direct_only=True)
    stats = dict(total=len(children), done_count=0, active_count=0, blocked_count=0,
                 inline_count=0, summary_count=0, unread_total=0, all_done=False, chars=0)
    if not children or tree.get('scheduled'):
        return '', stats
    done_nodes = [c for c in children if _is_done(c)]
    active_nodes = [c for c in children if _is_active(c)]
    blocked_nodes = [c for c in children if c.get('state') == '受阻' or c.get('blocked')]
    stats.update(
        done_count=len(done_nodes),
        active_count=len(active_nodes),
        blocked_count=len(blocked_nodes),
        all_done=len(done_nodes) == len(children) and not active_nodes and not blocked_nodes,
    )
    if char_budget is None:
        if token_budget is not None:
            char_budget = max(400, int(token_budget * 3 // 2))
        else:
            char_budget = 16000
    lines = ['协作成果与下属状态（独立常驻，不随源码读取被裁掉；不代表验收结论）：']
    used = len(lines[0]) + 1
    if stats['all_done']:
        banner = f'已派发的 {len(children)} 名下属均已完成，成果已就绪；无需再查询下属状态，请直接基于成果推进或按 task_id 读取未读正文。'
        lines.append(banner)
        used += len(banner) + 1
    elif active_nodes:
        names = '、'.join(_employee_name(c.get('target', ''), rooms) for c in active_nodes[:6])
        banner = f'进度：{len(done_nodes)}/{len(children)} 已完成；仍在执行：{names}。'
        lines.append(banner)
        used += len(banner) + 1

    if parts is not None:
        parts['team'] = '\n'.join(lines)
    # 原生历史按任务和版本分别追加。分页进度变化只更新状态，不重放已送达正文。
    reserve_per_item = 140
    for idx, child in enumerate(children):
        m = meta(tree, parent, child, rooms)
        text = str(child.get('output') or '')
        remaining_items = len(children) - idx - 1
        reserve = remaining_items * reserve_per_item
        avail = char_budget - used - reserve
        tag = f"- {m['employee']}（task_id={m['task_id']}，{m['result_id']}，v{m['revision']}，{m['state']}，{m['length']} 字）"
        if m['previous_task_id']:
            tag += f"（接续 {m['previous_task_id']}）"
        key = f'team:{m["task_id"]}:{m["revision"]}'
        if m['length'] == 0:
            line = tag + ('：尚无交付正文' if not child.get('error') else f'：{str(child.get("error"))[:120]}')
            if parts is not None:
                parts[key] = line
            lines.append(line)
            used += len(line) + 1
            continue
        if steps_text and in_history(parent, child, steps_text):
            if mark_inline:
                mark_read(parent, child, 0, len(text))
            line = f"{tag}（正文见交付回执）"
            if parts is not None:
                parts[key] = line
            lines.append(line)
            used += len(line) + 1
            stats['inline_count'] += 1
            continue
        can_inline = (
            m['length'] <= SHORT_INLINE_LIMIT
            and len(tag) + m['length'] + 4 <= avail
            and (token_budget is None or _estimate(tag + '\n' + text, scale) <= max(120, token_budget - _estimate('\n'.join(lines), scale)))
        )
        if can_inline:
            if mark_inline:
                mark_read(parent, child, 0, len(text))
            block = f"{tag}（已完整展示）：\n{text}"
            if parts is not None:
                parts[key] = f'{tag}（已完整展示）'
                parts[key + ':full'] = text
            lines.append(block)
            used += len(block) + 1
            stats['inline_count'] += 1
            continue
        # 长成果或预算紧张：保留摘要 + 未读字数 + 读取指令
        unread = m['unread_chars']
        stats['unread_total'] += unread
        stats['summary_count'] += 1
        next_off = first_unread_offset(parent, child)
        status_note = '已全文读取' if not unread else f'尚有 {unread} 字未读，调用 read_subtask_result(task_id="{m["task_id"]}", offset={next_off})'
        sum_limit = max(60, min(260, avail - len(tag) - len(status_note) - 16))
        brief = summary(text, sum_limit)
        block = f"{tag}｜{status_note}\n  摘要：{brief}"
        if parts is not None:
            parts[key] = f'{tag}｜{status_note}'
            parts[key + ':brief'] = f'  摘要：{brief}'
        lines.append(block)
        used += len(block) + 1
    out = '\n'.join(lines)
    stats['chars'] = len(out)
    return out, stats
