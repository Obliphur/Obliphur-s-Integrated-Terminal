"""仅在实际改派时筛选人选；普通委派由主管直接决定。"""
from collections import Counter
import json
from pathlib import Path
import re
import sqlite3

from . import (areas, communications, idle_context, knowledge, metering,
               relations, scheduler, toolsets, verifier, workspace)


_DISPATCH = {'request_task', 'dispatch_parallel', 'dispatch_plan'}
_OPERATIONS = {
    'read_file': r'读取文件|阅读文件|查看文件|read_file',
    'list_files': r'列出目录|列出文件|list_files',
    'write_file': r'修改代码|改写文件|写文件|修复源码|编辑文件',
    'run_program': r'运行程序|执行命令|run_program',
    'courses': r'查询课程|查看课程|课程列表',
    'progress': r'学习进度|课程进度',
}
_FILE_OPS = {'list_files', 'read_file', 'write_file', 'run_test', 'run_program', 'browser_test'}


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


def _cost(job, ref, text, ops):
    """仅以已配置单价估算同类工作；不是扣费或预算预留，不假定缓存命中。"""
    rates = job.graph.get('profile_limits', {}).get(ref, {})
    if not {'input_price', 'output_price'} <= rates.keys():
        return None
    # 仅用于改派人选间同量比较，不对执行上下文分档。
    work = 12288
    return ((work + metering.estimate(text[:2048])) * rates['input_price'] + 1024 * rates['output_price']) / 1e6


def _rank(job, node, grants, text, req, ops, *, owners=(), skip=(), mount=None, same_area=False):
    terms = knowledge._tokens(text[:1200])
    targets = set(req.get('required_targets', ()))
    models, rows, costs = {}, [], {}
    downgrade = job.t.get('budget_policy') == 'downgrade' and metering.exceeded(job.t)
    registry = None
    file_work = bool(ops & _FILE_OPS or re.search(r'工作区|代码|文件|目录|源码', text))
    own = areas.effective(job.graph, job.rooms[node['target']])
    shared = set(map(Path, own['mounts'])) if file_work else set()
    for room in _eligible(job, node, grants, req.get('excluded_targets', ())):
        rid, name, ref = room['id'], room['name'], room['profile']
        if rid in skip:
            continue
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
        if mount is not None and mount not in set(map(Path, access['mounts'])):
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
                    and (same_area or re.search(r'当前工作区|本工作区|同一工作区|原目录', text))):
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
        if rid in owners:
            reasons.insert(0, '原负责人')
            score += 8
        costs[rid] = _cost(job, ref, text, ops)
        rows.append(dict(id=rid, name=name, score=score, matched=sorted(matched), reasons=reasons))
    if not rows:
        return rows
    from .experience import team_skills
    trained = team_skills(job,node,text) if len(rows)>1 else set()
    load = _load(job)
    history = _history(job, {r['id'] for r in rows}, terms)
    # 缺少价格不等于免费；不以价格替代能力、指定人选或工作区匹配。
    highest = max(costs.values()) if None not in costs.values() else 0
    for row in rows:
        rid = row['id']
        if highest and costs[rid] < highest:
            saving = round(4 * (1 - costs[rid] / highest))
            if saving:
                row['score'] += saving
                row['reasons'].append('预计成本较低')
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
    if not _channels(job, node, grants) or prohibited(job, node, message):
        return []
    req = _requirements(job, node, grants, message)
    text = message if message is not None else node['message']
    if message is None and not node.get('parent'):
        text += '\n' + job.t.get('criterion', '')
    ops = _operations(text, req)
    rows = _rank(job, node, grants, text, req, ops, same_area=message is not None)
    # 监督改派的是整个已有子任务，不像多项分工可以由多人合并工具覆盖。
    if message is not None:
        rows = [r for r in rows if ops.issubset(r['matched']) and '在忙' not in r['reasons']
                and r['name'] not in (job.t.get('requirements') or {}).get('excluded_targets', ())]
    return rows


_NO_DELEGATE = re.compile(r'(?:不要|别|不得|不许|禁止|无需|不必|不能|不可|不允许|避免|不)[^，。；\n]{0,10}'
                          r'(?:委派|派工|派发|转交|分派|委托|分工|下发|外包|找人|协作|调用下属|转派|分给|委任)|'
                          r'(?:自己|自行|亲自|独自|你独立)(?:直接)?(?:完成|处理|执行)|仅你一人')
# 执行层只识别完整、直接的用户指令。偏好、条件、指定某人不得接手等不是全局禁令。
_SCOPE = re.compile(r'^(?:整个任务|本次任务|这个任务|当前任务|该任务|这次|本次|全程|现在|接下来|后续|改为|改成|改口|但是|但|'
                    r'请(?!(?:委派|派工|分工))|主管|你|本人|务必|一律|绝对|暂时|继续|再|直接|都|也|先|执行要求：)+')
_STAFF = (r'(?:任何)?(?:其他的?)?(?:人|员工|同事|下属|助手|代理|agent)(?:执行|处理|完成|协作|帮忙)?')
_ACTION = (r'(?:(?:委派|派工|分派|派发|分工|转派|转交|外包|委托)(?:任务|工作|本任务|本次任务|这个任务|任何工作|任何任务)?'
           rf'(?:给?{_STAFF})?|(?:调用|使用|启用|安排|交给){_STAFF}|swarm)')
_FORBID = re.compile(r'(?:(?:不得|禁止|严禁|不要|不许|不准|不能|不可|不允许|请勿|勿|别)(?:再|继续|擅自|进行|向下|把任务|将任务)?'
                     + _ACTION + r'|(?:只允许|只能|只准|仅限|仅|只)由?(?:你|主管)(?:本人|一人|单独|自己|亲自|独自)?(?:完成|执行|处理))'
                     r'(?:了)?|(?:donot|never|mustnot|don\'t)delegate(?:thistask)?', re.I)
_ALLOW = re.compile(r'(?:(?:可以|允许|准许|同意|恢复|请|必须|可|不再禁止)(?:你|主管)?(?:重新|继续|开始|自由)?'
                    + _ACTION + r'|(?:取消|解除|撤销)(?:之前的|原来的)?(?:(?:禁止|不得|不要|不许)(?:委派|分工|派工)(?:的要求)?'
                    r'|(?:委派|分工|派工)的?(?:限制|禁令)))(?:了)?|(?:youmay|youcan|please)delegate(?:thistask)?', re.I)
_MATERIAL = re.compile(r'示例|举例|例如|比如|假设|如果|假如|产品|功能描述|产品需求|场景|文案|翻译|解释|演示|模拟|教程|参考资料|引用|是否|如何|[?？]')


def _policy(job, node):
    root = job.t['nodes'][0]
    messages = [root['message'], job.t.get('criterion', '')] if root.get('source') == 'main' else []
    additions = [i for current in ([root, node] if root is not node else [node])
                 for i in current.get('instructions', []) + communications.pending(job.t, current['id'])
                 if i.get('source', 'main') == 'main']
    messages.extend(i.get('message', '') for i in sorted(additions, key=lambda i: i.get('created_at')
                    if isinstance(i.get('created_at'), (int, float)) else 0))
    policy = None
    for message in messages:
        if not message or not re.search(r'委派|分派|转派|派发|派工|分工|委托|转交|外包|下属|代理|助手|员工|同事|其他人|仅|只|swarm|agent|delegate', message, re.I):
            continue
        raw = re.sub(r'```[\s\S]*?(?:```|$)|`[^`\n]*`|“[^”]*”|「[^」]*」|"[^"\n]*"', '', verifier._instructions(message))
        material = False
        for line in raw.splitlines():
            if not line.strip():
                material = False
                continue
            if _MATERIAL.search(line) and line.rstrip().endswith(('：', ':')):
                material = True
            if material or line.lstrip().startswith('>'):
                continue
            for sentence in re.findall(r'[^。；;！!？?]+[？?]?', line):
                if _MATERIAL.search(sentence):
                    continue
                for clause in re.split(r'[，,]', sentence):
                    command = re.sub(r'\s+', '', clause).strip('.。').lstrip('-*•')
                    command = _SCOPE.sub('', command)
                    if _FORBID.fullmatch(command):
                        policy = True
                    elif _ALLOW.fullmatch(command):
                        policy = False
    return policy


def forbidden(job, node):
    """仅限执行层的明确用户禁令；允许派工仅解除该禁令，不附加任何操作权限。"""
    return _policy(job, node) is True


def prohibited(job, node, message=None):
    """软偏好只抑制推荐，不得用于执行层拒绝。"""
    policy = _policy(job, node)
    if policy is not None:
        return policy
    root = job.t['nodes'][0]
    if _NO_DELEGATE.search(message or '') or _NO_DELEGATE.search(job.t.get('criterion') or ''):
        return True
    for current in ([root, node] if node is not root else [node]):
        if _NO_DELEGATE.search(current['message']):
            return True
        for item in current.get('instructions', []) + communications.pending(job.t, current['id']):
            if _NO_DELEGATE.search(item['message']):
                return True
    return False
