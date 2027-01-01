"""本地委派建议。查询纯只读，运行时可记有界反馈；排序不签发权限，不发消息。"""
from collections import Counter
import json
from pathlib import Path
import re
import sqlite3

from . import (acceptance, areas, communications, idle_context, knowledge, metering, progress_eval,
               relations, scheduler, subtask_results, toolsets, verifier, work_progress, workspace)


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
    from .context_assembler import WORK_BUDGET_TARGETS
    kind = 'single_module' if ops & {'write_file', 'run_test', 'run_program', 'browser_test'} else 'file_locate'
    work = WORK_BUDGET_TARGETS[kind]
    return ((work + metering.estimate(text[:2048])) * rates['input_price'] + 1024 * rates['output_price']) / 1e6


def _benefit(job, node, row, text, ops):
    """可自行完成且无专长收益时，只有覆盖派工、回收复核和合并开销才建议转交。"""
    ref = node.get('profile') or job.rooms[node['target']]['profile']
    direct = _cost(job, ref, text, ops)
    other = _cost(job, job.rooms[row['id']]['profile'], text, ops)
    if direct is None or other is None:
        return False
    rates = job.graph['profile_limits'][ref]
    overhead = ((4096 if 'write_file' in ops else 2048) * rates['input_price'] + 512 * rates['output_price']) / 1e6
    return other + overhead < direct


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


def _stage_proof(job, node, stage, children):
    """仅判定是否需要再建议同一工作，不签发完成凭证。未核实的旧写入只能提示核对。"""
    binding = stage.get('on_success', '')
    kind, _, target = binding.partition(':')
    if kind == 'test':
        calls = [dict(node=c['id'], tool=tool, args=args, ok=ok, output=out)
                 for c in [node, *children] for tool, args, out, ok in c.get('evidence', ())
                 if tool == 'run_test' and args.get('name') == target]
        failed, stale, passed = acceptance.check_runs(calls, job.t)
        return '已验证' if passed and not failed and not stale else ('需复测' if failed or stale else '')
    if kind == 'write':
        alias, _, path = target.partition('/')
        folders = areas.paths(job.graph, job.rooms[node['target']])
        if re.fullmatch(r'D[1-9]\d{0,2}', alias) and int(alias[1:]) <= len(folders):
            key = workspace.version_key(Path(folders[int(alias[1:]) - 1]) / path)
            versions = node.get('file_versions', {})
            if versions.get('reread:' + key):
                return '需核对'
            for c in children:
                if c.get('blocked') or c.get('state') != '已完成':
                    continue
                current = (c.get('file_versions') or {}).get(key)
                if current and any(ok and tool == 'write_file' and args.get('after_sha') == current
                                   for tool, args, _, ok in c.get('evidence', ())):
                    return '需核对' if versions.get(key, current) == current else '已有新版本'
    return ''


def _events(job, node, grants, children):
    """只对调度有关的事件取指纹，不含读搜、计划润色、模型轮数或费用浮动。"""
    tree = job.t
    plan = {} if node.get('parent') else tree.get('work_plan', {})
    stage = work_progress.active_stage(plan)
    instructions = node.get('instructions', []) + communications.pending(tree, node['id'])
    deliveries = [(c['id'], c['target'], c['state'], bool(c.get('blocked')), subtask_results.revision(c))
                  for c in children]
    busy = _load(job)
    from . import task_config
    staff = [(rid, task_config.generation(tree, rid), room.get('profile'), room.get('paused'), room.get('accept'), bool(busy[rid]),
              room.get('level'), room.get('tool_plan'), room.get('tool_allow'), room.get('deny_files'))
             for rid, room in job.rooms.items() if room.get('name') in grants]
    # 仅旧快照在无编号时以标题区分阶段。归档、折叠或补充指示由队列转入台账不触发重派。
    return progress_eval.digest([stage.get('id') if plan.get('revision') else stage.get('title'),
                                 plan.get('revision'), stage.get('on_success'), stage.get('status'), bool(plan),
                                 [(i.get('id') or i.get('message')) for i in instructions],
                                 deliveries, staff, sorted((k, sorted(v)) for k, v in grants.items()), tree.get('org_version'),
                                 _stage_proof(job, node, stage, children),
                                 sorted(_channels(job, node, grants)), prohibited(job, node),
                                 None if node.get('parent') else [tree.get('requirements'), tree.get('repair_gaps'),
                                   tree.get('repair_version')], bool(tree.get('effect')), metering.exceeded(tree)])


def _feedback(node, children):
    """只按新直属委派和真实进展记反馈，不依据模型自述猜测未采纳动机。"""
    history = node.get('delegation_log') or []
    if not history:
        return
    row = history[-1]
    if not row.get('targets'):
        return
    assigned = [c for c in children[row['offset']:] if c.get('action') == 'delegate']
    if assigned:
        matched = [c for c in assigned if c['target'] in row['targets']]
        row['result'] = '已采纳' if matched else '另有分工'
        row['delivered'] = sum(c['state'] == '已完成' and bool(c.get('output')) and not c.get('blocked')
                               for c in matched)
    elif node.get('calls', 0) > row['call']:
        if progress_eval.summary(node)['kind'] in ('work', 'evidence'):
            row['result'] = '主管已推进'
        elif row.get('result') != '主管已推进':
            row['result'] = '未采纳，原因未知'


def refresh(job, node, grants, previous, *, record=False):
    """查询保持只读；仅运行时显式记录时跨重启去重，记录无正文、路径或绝对价格。"""
    if not any('delegate' in actions for actions in grants.values()):
        return None, ''
    children = [n for n in job.t['nodes'] if n.get('parent') == node['id']]
    if record:
        _feedback(node, children)
    event = _events(job, node, grants, children)
    last = (node.get('delegation_log') or [{}])[-1] if record else {}
    stalled = progress_eval.summary(node)['no_gain'] >= 4
    # 同一缺口只升级一次。正常推进后不因计数回落再次注入普通建议。
    if event == last.get('event') and (not stalled or last.get('escalated') or not last.get('targets')):
        return last['key'], ''
    key = event + ('!' if stalled or previous == event + '!' else '')
    if previous == key:
        return key, ''
    decision = dict(event=event, key=key, offset=len(children), call=node.get('calls', 0),
                    escalated=stalled, result='无需派工')
    advice = hint(job, node, grants, _decision=decision)
    if advice == _NO_MATCH:
        decision['result'] = '缺少授权或匹配能力'
    if advice and stalled and decision.get('targets'):
        advice = '连续无新增，先判断能否直接交付；仅在仍有独立缺口时考虑以下方案。' + advice
    if record and (advice or node.get('delegation_log') or decision['result'] != '无需派工'):
        node['delegation_log'] = [*node.get('delegation_log', [])[-11:], decision]
    return key, advice


def _assignment(decision, rows, ops, stage=''):
    decision.update(result='待观察', targets=[r['id'] for r in rows], stage=stage,
                    reasons=[r['reasons'][:3] for r in rows], tools=sorted(ops)[:6])


def _owners(children, focus):
    """优先匹配同一文件或模块；不向模型注入原派工内容或私有路径。"""
    terms = knowledge._tokens(focus[:1000])
    for c in children:
        if c.get('action') != 'delegate' or c.get('blocked') or c['state'] != '已完成' or not c.get('output'):
            continue
        overlap = terms & knowledge._tokens(c.get('message', '')[:1000])
        overlap.difference_update({'检查', '核对', '补齐', '测试', '验证', '模块', '修改', '文件', '写入', '代码', '调研'})
        if len(overlap) >= 2 or any(len(word) >= 4 for word in overlap):
            yield c['target']
            continue
        for tool, args, _, ok in c.get('evidence') or ():
            if ok and tool == 'write_file' and args.get('path') and Path(args['path']).name.casefold() in terms:
                yield c['target']
                break


def _remaining(job, node, grants, channels, children, req, decision):
    """剩余工作不能重新套用初始派工人数，也不能用已完成的任务凑足人数。"""
    if any(not c.get('finished_at') and c.get('state') not in ('已完成','受阻','已改派','已接管','已取消','已接收')
           for c in children):
        return ''
    tree = job.t
    plan = {} if node.get('parent') else tree.get('work_plan', {})
    stage = work_progress.active_stage(plan)
    if stage.get('status') != '进行中' and any(s['status'] == '受阻' for s in plan.get('stages', ())):
        decision['result'] = '依赖受阻'
        return ''
    instructions = node.get('instructions', []) + communications.pending(tree, node['id'])
    extra = instructions[-1]['message'] if instructions else ''
    gaps = () if node.get('parent') else tree.get('repair_gaps') or ()
    if gaps and tree.get('repair_version') and tree['repair_version'] != verifier.effective_requirements(tree, node)['version']:
        gaps = ()
    # 不再套用整份任务书。只取活动阶段、明确补充或真实验收缺口；不复制原文给其他员工。
    binding = stage.get('on_success', '')
    focus = '\n'.join(filter(None, [stage.get('title'), extra, *gaps[:3]]))
    if (not focus or _NO_DELEGATE.search(focus) or re.search(r'最终汇总|最终集成|主管汇总|等待授权|等待用户|仅需汇总|^简单核对|^状态汇总', focus)
            or not channels.intersection(('request_task', 'dispatch_plan'))):
        return ''
    proof = _stage_proof(job, node, stage, children)
    if not extra and not gaps:
        if proof == '需核对':
            decision['result'] = '已有同目标写入'
            return '委派建议：已有同目标写入回执，先核对当前版本与剩余验证，不重复派工。'
        if proof == '已验证' or (not proof and any(c.get('message') == focus and c['state'] in ('受阻', '已完成')
                                                for c in children)):
            decision['result'] = '已有交付或无新条件'
            return ''
    # 阶段名仅用来匹配能力，不把员工计划当成新增指令或授权。
    current = verifier.extract_requirements(focus, connected_names=grants)
    excluded = set(req.get('excluded_targets', ())) | set(current.get('excluded_targets', ()))
    current['excluded_targets'] = sorted(excluded)
    ops = _operations(focus, current)
    mount = None
    if binding.startswith('write:'):
        ops.add('write_file')
        alias, _, path = binding[6:].partition('/')
        folders = areas.paths(job.graph, job.rooms[node['target']])
        if not re.fullmatch(r'D[1-9]\d{0,2}', alias) or int(alias[1:]) > len(folders):
            return ''
        mount = Path(folders[int(alias[1:]) - 1])
        focus += '\n' + path
    elif binding.startswith('test:'):
        ops.add('run_test')
        focus += '\n' + binding[5:]
    if 'review_artifact' in ops or ops.intersection(req.get('excluded_ops', ())):
        return ''
    # 独立复核不能由原作者承担；若无法可靠区分作者，保守排除已有交付者。
    owners = set(_owners(children, focus))
    skip = set()
    if acceptance._INDEPENDENT.search(focus) or (tree.get('independent_review') and '复核' in focus):
        skip = {c['target'] for c in children if c.get('output')}
    named = set(current.get('required_targets', ())) or set(req.get('required_targets', ()))
    rows = _rank(job, node, grants, focus, current, ops, owners=owners, skip=skip, mount=mount, same_area=True)
    eligible = [r for r in rows if '在忙' not in r['reasons'] and ops.issubset(r['matched'])
                and (not named or r['name'] in named)]
    if not eligible:
        decision.update(result='员工繁忙' if any('在忙' in r['reasons'] for r in rows) else '缺少授权或匹配能力',
                        tools=sorted(ops)[:6])
        return ''
    eligible.sort(key=lambda r: r['id'] not in owners)
    stage_id = stage.get('id', '')
    _assignment(decision, eligible[:3], ops, stage_id)
    labels = '、'.join(map(_label, eligible[:3]))
    task = '验收缺口' if gaps else stage_id or '新增要求'
    return (f'委派建议：先核验已有交付与版本。仅对{task}中独立且分工更省的事项考虑空闲人选 {labels}；'
            '不重派已完成项或无新条件的受阻项。仅传目标、授权范围、必要约束、证据编号及验证要求，避免并写；否则自行收尾。')


def hint(job, node, grants, *, _decision=None):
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
    if prohibited(job, node) or tree.get('effect'):
        return ''
    decision = _decision if _decision is not None else {}
    req = _requirements(job, node, grants, None)
    if req.get('conflict'):
        return ''
    children = [n for n in tree.get('nodes', ()) if n.get('parent') == node['id']]
    if (children or (not node.get('parent') and (tree.get('work_plan') or tree.get('repair_gaps')))
            or node.get('instructions') or communications.pending(tree, node['id'])):
        return _remaining(job, node, grants, channels, children, req, decision)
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
    rows = [r for r in _rank(job, node, grants, text, req, ops, same_area=True) if '在忙' not in r['reasons']]
    if not rows:
        decision['tools'] = sorted(ops)[:6]
        return _NO_MATCH
    # 只在明确分工、自己缺少工具或有人具备相关专长时建议派发。
    own_tools = node.get('tool_names', ())
    if (not request and not parallel and not ordered and ops.issubset(own_tools)
            and not any('职责相关' in r['reasons'] or '有同类经验' in r['reasons'] for r in rows)
            and not _benefit(job, node, rows[0], text, ops)):
        decision['result'] = '分工收益不足'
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
    elif (ordered or 'dispatch_parallel' not in channels or 'write_file' in ops):
        if 'dispatch_plan' in channels:
            plan = f'依赖分工 dispatch_plan 给{labels}，按实际前置关系填 depends_on'
        elif 'request_task' in channels:
            plan = f'按依赖逐个 request_task 给{labels}，收到前项结果再派下一项'
        else:
            return _NO_MATCH
    else:
        plan = f'并行分工 dispatch_parallel 给{labels}，仅拆独立项，避免并写同一文件'
    _assignment(decision, selected, ops)
    return f'委派建议：{plan}。按实际权限核对资料范围，仅传目标、必要限制、依赖与证据编号、验证要求，收到结果后核验汇总。'
