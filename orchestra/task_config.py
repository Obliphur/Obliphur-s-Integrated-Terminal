"""任务只跟踪已绑定的接收方；目录版本仅作重查信号，不能替代授权。"""
import hashlib
import json

import ai_assist as ai
from . import areas, board, org_adjust, profiles, tasks


class Changed(ValueError):
    """当前条件不足以静默续办；交由原任务的核对入口处理。"""


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def signature(tree, cfg):
    # 只存任务内的比较值，绝不将配置、地址、命令或密钥复制进任务。
    api = cfg.get('preset') not in profiles.CLI_PROVIDERS and not ai.is_cli_profile(cfg)
    endpoint = [cfg.get(k) for k in ('preset', 'provider', 'protocol', 'kind', 'base_url', 'command', 'api_key')]
    valid = True
    if api:
        try:
            ai.check_profile(cfg)
        except (ai.AIError, ValueError):
            valid = False
    return dict(receiver=_digest([tree['id'], endpoint]), api=api, valid=valid,
                model=_digest([cfg.get('model'), cfg.get('supports_vision')]))


def _read(tree, catalog, ref):
    try:
        return signature(tree, catalog.resolve(ref))
    except ValueError:
        return None


def _refs(tree, graph):
    refs = {r.get(k, '') for r in graph['rooms'] for k in ('profile', 'backup')}
    refs.update(n.get('override_profile', '') for n in tree['nodes'])
    return {ref for ref in refs if ref and ref.startswith('oit:')}


def bind(tree, graph, catalog):
    """仅在新任务、显式重绑或旧版整份配置仍一致时建立基线。"""
    if 'bindings' in tree:
        return
    if tree['version'] != catalog.stamp():
        raise Changed('配置或授权已变化，请在原任务核对并调整')
    refs = _refs(tree, graph)
    aux = graph.get('auxiliary_profile', '') if not tree['runs'] else ''
    if aux:
        refs.add(aux)
    records = {ref: _read(tree, catalog, ref) for ref in refs}
    if refs and tree['version'] != catalog.stamp():
        raise Changed('共享配置正在更新，请稍后重试')
    tree['bindings'] = dict(catalog=tree['version'], profiles=records, auxiliary=aux,
                            access=_access(graph))


def _access(graph):
    # 包括没有文件权限的员工及临时员工，不能因拖动位置而跨越模型白名单。
    return _digest([areas.access(graph), {r['id']: sorted(limit) for r in graph['rooms']
                                        if (limit := areas.model_limit(graph, r)) is not None}])


def layout_only(old, new):
    """保存时只放行外观和主模型选择；精确接收方由每个任务独立核对。"""
    def invariant(g):
        return (tasks.scope(dict(g, rooms=[dict(r, profile='') for r in g['rooms']])), _access(g),
                [(r['id'], r.get('paused', False)) for r in g['rooms']], g.get('profile_limits', {}),
                g.get('auto_defaults', {}), g.get('economy_route', False), g.get('max_concurrency', 2))
    return invariant(old) == invariant(new)


def _in_use(tree, rid):
    return any(n['target'] == rid and not n.get('finished_at') for n in tree['nodes'])


def _can_switch(tree, room):
    if room.get('mode') == 'native' or room.get('portal'):
        return False
    for n in tree['nodes']:
        if n['target'] == room['id'] and any(n.get(k) for k in (
                'pending', 'tool_queue', 'pending_wait', 'awaiting_review', 'consult')):
            return False
    return not tree.get('effect') and not tree.get('approval')


def _check_board(tree, graph, merged, catalog, records, blocked):
    previous = tree['org_snapshot']['rooms']
    restored, changes = [], []
    for room in graph['rooms']:
        old = previous.get(room['id'], {}).get('profile', '')
        new = room['profile']
        restored.append(dict(room, profile=old))
        if old != new:
            changes.append((room, old, new))
    if (tasks.scope(dict(graph, rooms=restored)) != tree['scope'] or
            tree['bindings']['access'] != _access(merged) or
            any(r.get('paused', False) != previous.get(r['id'], {}).get('paused', False) for r in graph['rooms'])):
        raise Changed('画布已改变，配置或授权已变化，请在原任务核对并调整')
    for room, old, new in changes:
        a = records.get(old)
        b = _read(tree, catalog, new) if new.startswith('oit:') else None
        limit = areas.model_limit(graph, room)
        if (not a or not b or not a['api'] or not b['api'] or not b['valid'] or a['receiver'] != b['receiver']
                or (limit is not None and new not in limit) or not _can_switch(tree, room)):
            if _in_use(tree, room['id']):
                raise Changed('配置或授权已变化，请核对员工模型和未执行操作')
            # 不打断无关的在途工作，但新接收方不能继承本任务的委派或终审资格。
            blocked.add(room['id'])
        if new.startswith('oit:') and new not in records:
            records[new] = b
    return {room['id'] for room, _, _ in changes}


def refresh(tree, graph, catalog, *, running=False):
    """不改授权锚点 version。所有比较完成前不替换快照，避免并行分支看见半次更新。"""
    stamp = catalog.stamp()
    state = tree.get('bindings')
    if not state:
        if (tree['version'] != stamp or tree.get('scope') not in (tasks.scope(graph), tasks.scope(graph, legacy=True))):
            raise Changed('配置或授权已变化，请在原任务核对并调整')
        return
    moved = graph['revision'] != tree['graph']
    if running and not moved and state['catalog'] == stamp:
        return
    merged = org_adjust.with_temporary(graph, tree)
    records = state['profiles'].copy()
    blocked = set(state.get('blocked', ()))
    switched = _check_board(tree, graph, merged, catalog, records, blocked) if moved or not running else set()
    if any(_in_use(tree, rid) for rid in blocked):
        raise Changed('配置或授权已变化，请先核对新接收方')
    refs = _refs(tree, merged)
    for ref in refs:
        if ref in records and stamp == state['catalog']:
            continue
        new = _read(tree, catalog, ref)
        old = records.get(ref)
        if ref in records and old != new:
            targets = {n['target'] for n in tree['nodes'] if n.get('override_profile') == ref}
            affected = [r for r in merged['rooms'] if ref in (r.get('profile'), r.get('backup')) or r['id'] in targets]
            if (not old or not old['api'] or (new and (not new['api'] or new['valid'] and new['receiver'] != old['receiver']))
                    or not all(_can_switch(tree, r) for r in affected)):
                if not affected or any(_in_use(tree, r['id']) for r in affected):
                    raise Changed('配置或授权已变化，请核对模型接收方和未执行操作')
                blocked.update(r['id'] for r in affected)
                continue
            # 删除或失效只能使用原先绑定的备用接口；不能把随后重建的同名配置当成原配置。
            if not new or not new['valid']:
                new = dict(old, valid=False)
            if new != old:
                switched.update(r['id'] for r in affected if r['profile'] == ref or r['id'] in targets or
                                any(n['target'] == r['id'] and n.get('backup') for n in tree['nodes']))
        records[ref] = new
    if state['catalog'] != stamp and state.get('image'):
        cid = catalog.reload().task_assign.get('image')
        ref = 'oit:' + cid if cid else ''
        if ref != state['image'] or _read(tree, catalog, ref) != state['image_signature']:
            raise Changed('配置或授权已变化，请核对生图接收方')
    if stamp != catalog.stamp():
        raise Changed('共享配置正在更新，请在原任务重试')
    if switched:
        tree.update(scope=tasks.scope(graph), org_snapshot=org_adjust.snapshot(graph))
        if any(_in_use(tree, rid) for rid in switched):
            tree.pop('host_grants', None)
            tree.pop('business_decisions', None)
            tree.pop('cli_grants', None)
        generations = state.setdefault('generations', {})
        for rid in switched:
            generations[rid] = generations.get(rid, 0) + 1
        for n in tree['nodes']:
            if n['target'] not in switched or n.get('finished_at'):
                continue
            n.pop('context_usage', None)
            n.pop('resume_checkpoint', None)
            n['images_sent'] = False
            if n.pop('budget_reply', None):
                n.pop('reply_stamp', None)
                n['steps'].append('模型已切换，尚未执行的旧回复已撤回，请核对现有进度。')
    state.update(catalog=stamp, profiles=records, blocked=sorted(blocked))
    tree['graph'] = graph['revision']


def available_route(graph, req, catalog):
    """新建及聊天续办预检：主配置已删除时只允许使用预先绑定的备用 API。"""
    try:
        return board.route(graph, req, catalog)
    except ValueError:
        room = next((r for r in graph['rooms'] if r['id'] == req['target']), None)
        if (not room or not room['profile'].startswith('oit:') or room.get('mode') == 'native'
                or not room.get('backup', '').startswith('oit:') or room['backup'] == room['profile']):
            raise
        cfg = catalog.resolve(room['backup'])
        if cfg.get('preset') in profiles.CLI_PROVIDERS or ai.is_cli_profile(cfg):
            raise
        try:
            ai.check_profile(cfg)
        except ai.AIError:
            raise Changed('主配置及备用模型均不可用，请检查员工配置') from None
        rooms = [dict(r, profile=r['backup']) if r is room else r for r in graph['rooms']]
        return board.route(dict(graph, rooms=rooms), req, catalog)


def remember_staff(tree, graph, catalog):
    state = tree['bindings']
    state['access'] = _access(graph)
    for ref in _refs(tree, graph) - state['profiles'].keys():
        state['profiles'][ref] = _read(tree, catalog, ref)


def generation(tree, target):
    return tree.get('bindings', {}).get('generations', {}).get(target, 0)


def can_send(tree, ref, cfg):
    state = tree.get('bindings')
    return not state or signature(tree, cfg) == state['profiles'].get(ref)
