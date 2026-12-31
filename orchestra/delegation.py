"""只读的本地委派建议。排序不签发权限，不发消息，也不替代执行时的授权校验。"""
from collections import Counter
import json
from pathlib import Path
import re
import sqlite3

from . import (areas, communications, idle_context, knowledge, metering, relations,
               scheduler, toolsets, verifier, work_progress, workspace)


_DISPATCH = {'request_task', 'dispatch_parallel', 'dispatch_plan'}
_OPERATIONS = {
    'read_file': r'读取文件|阅读文件|查看文件|read_file',
    'list_files': r'列出目录|列出文件|list_files',
    'write_file': r'修改代码|改写文件|写文件|修复源码|编辑文件',
    'run_program': r'运行程序|执行命令|run_program',
    'courses': r'查询课程|查看课程|课程列表',
    'progress': r'学习进度|课程进度',
}
_FILE_OPS = {'list_files', 'read_file', 'write_file', 'run_test', 'run_program'}


def _requirements(job, node, grants, message):
    if message is None and not node.get('parent') and job.t.get('requirements'):
        return job.t['requirements']
    return verifier.extract_requirements(node['message'] if message is None else message,
                                         connected_names=grants)


def _operations(text, req):
    positive, _ = verifier._action_text(text)
    ops = set(req.get('required_ops', ()))
    ops.update(k for k, pattern in _OPERATIONS.items() if re.search(pattern, positive))
    ops.update(re.findall(r'(?<![a-zA-Z0-9_])mcp_[a-zA-Z0-9_-]{1,48}', positive))
    return ops.difference(req.get('excluded_ops', ()))


def _channels(job, node, grants):
    room = job.rooms[node['target']]
    if (job.t.get('scheduled') or not room.get('delegate') or room.get('paused') or
            room.get('portal') or not any('delegate' in v for v in grants.values())):
        return set()
    # 以本轮实际曝光工具为上限；兼容旧快照缺少 tool_names 的情况。
    allowed = toolsets.select(room, workspace.SHARE)
    channels = _DISPATCH.intersection(allowed, node.get('tool_names', allowed))
    if len(grants) < 2:
        channels.discard('dispatch_parallel')
    return channels


def _eligible(job, node, grants, excluded):
    source = node['target']
    pairs = job.t.get('pair_turns', {})
    for rid, room in job.rooms.items():
        name = room['name']
        if (rid in ('main', source, node.get('source')) or name in excluded or
                name != name.strip() or not name.isprintable() or len(name) > 40 or
                'delegate' not in grants.get(name, ()) or not room.get('profile') or
                room.get('paused') or room.get('portal') or not room.get('accept', True) or
                room.get('overrides', {}).get(source, room.get('policy')) == 'receive' or
                not relations.allowed(job.graph, source, rid, 'delegate')):
            continue
        # 在副本上模拟通信熔断，不能消耗真实的往返次数。
        key = '->'.join(sorted((source, rid)))
        trial = {'pair_turns': {key: pairs.get(key, 0)}}
        if not communications.register(trial, dict(source=source, target=rid), node):
            yield room


def _load(job):
    counts = Counter()
    hub = getattr(job.desk, 'hub', None)
    for active in list(getattr(hub, 'jobs', {}).values()):
        if active is job or active.desk is not job.desk or active.finished:
            continue
        for rid, state in active.state.get('room_states', {}).copy().items():
            if state.get('kind') not in ('idle', 'error'):
                counts[rid] += 1
    counts.update(n['target'] for n in job.t.get('nodes', ()) if not n.get('finished_at')
                  and n.get('state') in communications.ACTIVE_STATES)
    return counts


def _history(job, ids, terms):
    """按 task_time 索引只查一次近期完结任务；跳过归档、大快照和无关节点。"""
    scores = Counter()
    if len(ids) < 2 or len(terms) < 2:
        return scores
    try:
        with job.db.open() as db:
            db.execute('PRAGMA busy_timeout=50')
            # 先限行再过滤归档；新 SQLite 可直接由元数据排除大快照。
            size = 'octet_length(snapshot)' if sqlite3.sqlite_version_info >= (3, 43) else 'length(CAST(snapshot AS BLOB))'
            rows = db.execute(f'''SELECT CASE WHEN {size} <= 65536 THEN snapshot END
                FROM tasks WHERE rowid IN (SELECT rowid FROM tasks WHERE finished=1
                ORDER BY updated DESC LIMIT 24) AND id<>? AND id NOT IN (SELECT id FROM task_archive)''',
                              (job.t['id'],))
            for (raw,) in rows:
                if not raw:
                    continue
                try:
                    nodes = json.loads(raw)['nodes']
                    for n in nodes[:32]:
                        rid = n.get('target')
                        if rid not in ids or n.get('kind') == 'notice':
                            continue
                        words = knowledge._tokens(n['message'][:512])
                        overlap = len(words & terms)
                        if overlap >= 2 and 4 * overlap >= min(len(words), len(terms)):
                            if n.get('state') == '已完成':
                                scores[rid] += 3
                            elif n.get('state') in ('失败', '受阻', '部分完成'):
                                scores[rid] -= 3
                except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
                    continue
    except (sqlite3.Error, OSError):
        pass
    return scores


def _model(job, ref):
    if ref.startswith('oit:'):
        from .profiles import CLI
        try:
            cfg = job.desk.catalog.resolve(ref)
            provider = CLI.get(cfg['preset'], 'api')
        except (ValueError, OSError, KeyError):
            return None
        if provider == 'api' and not cfg.get('base_url'):
            return None
        window = cfg.get('context_window_tokens')
    else:
        profile = next((p for p in job.graph['profiles'] if p['id'] == ref), None)
        if not profile:
            return None
        provider, window = profile['provider'], None
    if type(window) is not int or job.graph.get('profile_limits', {}).get(ref, {}).get('context_window_tokens'):
        window = idle_context.context_window(job.graph, ref, job.desk.catalog)
    return provider, window


def _rank(job, node, grants, text, req, ops):
    terms = knowledge._tokens(text[:1200])
    targets = set(req.get('required_targets', ()))
    models, rows = {}, []
    downgrade = job.t.get('budget_policy') == 'downgrade' and metering.exceeded(job.t)
    registry = None
    file_work = bool(ops & _FILE_OPS or re.search(r'工作区|代码|文件|目录|源码', text))
    own = areas.effective(job.graph, job.rooms[node['target']])
    shared = set(map(Path, own['mounts'])) if file_work else set()
    for room in _eligible(job, node, grants, req.get('excluded_targets', ())):
        rid, name, ref = room['id'], room['name'], room['profile']
        if downgrade and room.get('backup'):
            ref = room['backup']
        if ref not in models:
            models[ref] = _model(job, ref)
        if not models[ref]:
            continue
        provider, window = models[ref]
        if room.get('mode') == 'native' and provider != 'codex':
            continue
        access = areas.effective(job.graph, room)
        tools = set(toolsets.select(room, workspace.tools(access, False, action='delegate')))
        if (room.get('mcp_tools') and room.get('mode', 'controlled') == 'controlled'
                and room.get('tool_plan', 'auto') in ('auto', 'custom', 'dev')
                and any(op.startswith('mcp_') for op in ops)):
            if registry is None:
                try:
                    registry = toolsets.registry(job.desk.folder)
                except (OSError, ValueError):
                    registry = {}
            tools.update('mcp_' + k for k in room['mcp_tools'] if k in registry)
        matched = ops & tools
        if ops and not matched:
            continue
        reasons = []
        score = 0
        if name in targets:
            reasons.append('指定人选')
        if matched:
            reasons.append('工具匹配' if matched == ops else '部分工具匹配')
        if file_work and tools & _FILE_OPS:
            paths = set(map(Path, access['mounts']))
            if (shared and matched & _FILE_OPS and not shared & paths
                    and re.search(r'当前工作区|本工作区|同一工作区|原目录', text)):
                continue
            if shared & paths:
                score += 6
                reasons.append('同工作区')
            if any(terms & knowledge._tokens(p.name) for p in paths):
                score += 4
                reasons.append('资料相关')
        # 职责、目录名只用于本地比对，不读取个人记忆、会话或文件内容。
        role = knowledge._tokens(name + ' ' + room.get('memory', '')[:1000])
        fit = min(8, 2 * len(terms & role))
        if fit:
            reasons.append('职责相关')
        score += fit
        if relations.allowed(job.graph, node['target'], rid, 'supervise'):
            score += 1
            reasons.append('可监督')
        if provider == 'demo':
            score -= 12
            reasons.append('演示配置')
        if window >= 64000:
            score += 2
            reasons.append('长上下文')
        elif window < 16000:
            score -= 2
        rows.append(dict(id=rid, name=name, score=score, matched=sorted(matched), reasons=reasons))
    if not rows:
        return rows
    from .experience import team_skills
    trained = team_skills(job,node,text) if len(rows)>1 else set()
    load = _load(job)
    history = _history(job, {r['id'] for r in rows}, terms)
    for row in rows:
        rid = row['id']
        if rid in trained:
            row['score'] += 3
            row['reasons'].append('已验证团队技能')
        if load[rid]:
            row['score'] -= min(12, 5 * load[rid])
            row['reasons'].append('在忙')
        if history[rid]:
            row['score'] += max(-6, min(6, history[rid]))
            row['reasons'].append('有同类经验' if history[rid] > 0 else '同类受阻')
    return sorted(rows, key=lambda r: (r['name'] not in targets, -len(r['matched']), -r['score'], r['id']))


def candidates(job, node, grants, *, message=None):
    """按当前节点可用委派权限排序；主管改派可传父节点、收窄的授权和子任务 message。"""
    if not _channels(job, node, grants):
        return []
    req = _requirements(job, node, grants, message)
    text = message if message is not None else node['message']
    if message is None and not node.get('parent'):
        text += '\n' + job.t.get('criterion', '')
    return _rank(job, node, grants, text, req, _operations(text, req))


_NO_DELEGATE = re.compile(r'(?:不要|别|不得|不许|禁止|无需|不必|不能|不可|不允许|避免|不)[^，。；\n]{0,10}'
                          r'(?:委派|派发|转交|分派|委托|分工|下发|外包|找人|协作|调用下属|转派|分给|委任)|'
                          r'(?:自己|自行|亲自|独自|你独立)(?:直接)?(?:完成|处理|执行)|仅你一人')
_REQUEST = re.compile(r'委派|委托|下发|分派|转交|派发|分工|找人|交给|安排.{0,6}(?:员工|同事|下属)|协作')
_PARALLEL = re.compile(r'并行|同步开展|同时|分别|各自|独立分支|分头')
_ORDER = re.compile(r'依赖|前置|然后|之后|完成后|再由|基于.{0,8}(?:结果|产出)|先[\s\S]{1,48}再')
_NO_MATCH = '委派建议：暂无合适的授权人选；自行处理可做部分，如实说明缺口，不替他人作答。'


def _choose(rows, required, count, ops):
    """优先满足点名与工具覆盖，不能把缺工具的人建议为整项任务的执行者。"""
    chosen = [r for r in rows if r['name'] in required]
    if len(chosen) < len(required):
        return []
    missing = ops.difference(*(r['matched'] for r in chosen))
    while missing or len(chosen) < count:
        choices = [r for r in rows if r not in chosen]
        if not choices or len(chosen) == 6:
            return []
        best = max(choices, key=lambda r: len(missing.intersection(r['matched'])))
        if missing and not missing.intersection(best['matched']):
            return []
        chosen.append(best)
        missing.difference_update(best['matched'])
    return chosen


def _label(row):
    tags = row['reasons'][:2]
    if '部分工具匹配' in tags:
        tags = [{'read_file': '读取', 'write_file': '写入', 'run_test': '自检', 'run_program': '程序',
                 'list_files': '目录清单', 'courses': '课程', 'progress': '进度', 'create_artifact': '成果'
                 }.get(op, '专项工具') for op in row['matched'][:2]]
    return json.dumps(row['name'], ensure_ascii=False) + ('（' + '、'.join(tags) + '）' if tags else '')


def refresh(job, node, grants, previous):
    """同次执行仅在阶段、补充指示、交付或人选忙闲变化时重新排序，不逐轮查库。"""
    if not any('delegate' in actions for actions in grants.values()):
        return None, ''
    tree = job.t
    plan = {} if node.get('parent') else tree.get('work_plan', {})
    instructions = node.get('instructions', []) + communications.pending(tree, node['id'])
    busy = tuple(sorted(rid for rid in _load(job) if job.rooms.get(rid, {}).get('name') in grants))
    key = (work_progress.next_stage(plan), bool(plan), len(tree['nodes']), len(instructions),
           instructions[-1].get('id') if instructions else '', busy)
    if key == previous:
        return key, ''
    return key, hint(job, node, grants)


def _remaining(job, node, grants, channels, children, text, req):
    """剩余工作不能重新套用初始派工人数，也不能用已完成的任务凑足人数。"""
    if any(not c.get('finished_at') and c.get('state') not in ('已完成','受阻','已改派','已接管','已取消','已接收')
           for c in children):
        return ''
    plan = {} if node.get('parent') else job.t.get('work_plan', {})
    stage = work_progress.next_stage(plan)
    instructions = node.get('instructions', []) + communications.pending(job.t, node['id'])
    extra = instructions[-1]['message'] if instructions else ''
    if (plan and not stage and not extra) or _NO_DELEGATE.search(stage):
        return ''
    if not (stage or extra or req.get('needs_extraction') or len(text) >= 100
            or re.search(r'多阶段|跨模块|剩余|补办|继续实施', text)):
        return ''
    # 阶段名仅用来匹配能力，不把员工计划当成新增指令或授权。
    focus = '\n'.join(filter(None, (stage, extra))) or text
    current = verifier.extract_requirements(focus, connected_names=grants)
    excluded = set(req.get('excluded_targets', ())) | set(current.get('excluded_targets', ()))
    current['excluded_targets'] = sorted(excluded)
    ops = _operations(focus, current)
    if 'review_artifact' in ops or ops.intersection(req.get('excluded_ops', ())):
        return ''
    eligible = [r for r in _rank(job, node, grants, focus, current, ops)
                if '在忙' not in r['reasons'] and ops.issubset(r['matched'])]
    named = set(current.get('required_targets', ())) or set(req.get('required_targets', ()))
    if named:
        eligible = [r for r in eligible if r['name'] in named]
    if not eligible or not channels.intersection(('request_task', 'dispatch_plan')):
        return ''
    labels = '、'.join(map(_label, eligible[:3]))
    return (f'委派建议：先核验已有交付。仅对明确剩余、独立且分工更省的事项考虑空闲人选 {labels}；'
            '优先由原员工补缺，不重派已完成项或无新条件的受阻项。只传必要范围、约束和证据编号，避免并写；否则自行收尾。')


def hint(job, node, grants):
    """在刷新授权、提取约束后按节点调用；仅给出模型参考，不写入任务或记忆。"""
    tree = job.t
    if (not grants or tree.get('scheduled') or node.get('kind') == 'notice' or node.get('pending')
            or node.get('coordinator') or node.get('attachment_target') or scheduler.lightweight(node)
            or metering.exceeded(tree) or (tree.get('limit') and tree['limit'] - tree.get('calls', 0) < 3)):
        return ''
    channels = _channels(job, node, grants)
    if not channels:
        return ''
    text = node['message']
    if not node.get('parent'):
        text += '\n' + tree.get('criterion', '')
    if (_NO_DELEGATE.search(text) or (node.get('parent') and _NO_DELEGATE.search(tree['nodes'][0]['message']))
            or any(_NO_DELEGATE.search(item['message']) for item in
                   node.get('instructions', []) + communications.pending(tree, node['id']))):
        return ''
    req = _requirements(job, node, grants, None)
    children = [n for n in tree.get('nodes', ()) if n.get('parent') == node['id']]
    if children:
        return _remaining(job, node, grants, channels, children, text, req)
    positive, _ = verifier._action_text(text)
    required = set(req.get('required_targets', ()))
    if _REQUEST.search(positive):
        # 被点名的人可能根本未授权；不能默默换成另一个有权限的人。
        required.update(r['name'] for rid, r in job.rooms.items()
                        if rid not in ('main', node['target']) and r['name'] in positive)
    minimum = max(req.get('min_workers', 0), len(required))
    request = minimum > 0 or bool(_REQUEST.search(positive))
    parallel, ordered = bool(_PARALLEL.search(positive)), bool(_ORDER.search(positive))
    ops = _operations(text, req)
    staged = (parallel or ordered) and (len(positive.strip()) >= 16 or re.search(
        r'并行|分头|调研|分析|设计|实现|开发|测试|评审|验证|排查|撰写|汇总', positive))
    if not (request or staged or len(ops) >= 2 or req.get('needs_extraction')
            or len(positive.strip()) >= 100 or work_progress.suggest(text[:1200])
            or re.search(r'复杂|多阶段|综合分析|深度调研|全面排查|系统设计|跨模块', positive)):
        return ''
    if 'review_artifact' in ops:
        return '委派建议：正式审核须走提审权限，不能以普通委派替代。'
    if minimum > 6:
        return '委派建议：人数较多，核对授权后分批委派，缺员请如实说明。'
    if minimum and (minimum > len(grants) or not required.issubset(grants)):
        return _NO_MATCH
    rows = _rank(job, node, grants, text, req, ops)
    if not rows:
        return _NO_MATCH
    # 只在明确分工、自己缺少工具或有人具备相关专长时建议派发。
    own_tools = node.get('tool_names', ())
    if (not request and not parallel and not ordered and ops.issubset(own_tools)
            and not any('职责相关' in r['reasons'] or '有同类经验' in r['reasons'] for r in rows)):
        return '委派建议：未发现明显分工收益，建议自行完成，不委派。'
    count = max(1, minimum)
    if (parallel or ordered) and count == 1 and not required and len(rows) >= 2 and not re.search(
            r'(?:一|1)(?:名|位|个)?(?:人|员工|同事|下属)|单人', positive):
        count = 2
    selected = _choose(rows, required, count, ops)
    if not selected:
        return _NO_MATCH
    if tree.get('limit') and tree['limit'] - tree.get('calls', 0) < len(selected) + 2:
        return '委派建议：剩余调用次数不足，暂不委派，如实说明限制。'
    labels = '、'.join(map(_label, selected))
    if len(selected) == 1:
        tool = 'request_task' if 'request_task' in channels else 'dispatch_plan'
        if tool not in channels:
            return _NO_MATCH
        plan = f'单人委派 {tool} 给{labels}'
    elif (ordered or 'dispatch_parallel' not in channels or
          (not parallel and {'write_file', 'run_test'} <= ops)):
        if 'dispatch_plan' in channels:
            plan = f'依赖分工 dispatch_plan 给{labels}，按实际前置关系填 depends_on'
        elif 'request_task' in channels:
            plan = f'按依赖逐个 request_task 给{labels}，收到前项结果再派下一项'
        else:
            return _NO_MATCH
    else:
        plan = f'并行分工 dispatch_parallel 给{labels}，仅拆独立项，避免并写同一文件'
    return f'委派建议：{plan}。按实际权限核对资料范围，仅传必要信息，收到结果后核验汇总。'
