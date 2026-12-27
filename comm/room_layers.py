"""分区遮挡和操作依赖。未知模板保持旧顺序，不按衣物名称猜测。"""
from .room_actions import Rejected


_BUILTIN = {}


def _register(keys, layer, slot, regions, *, mask=None, blocks=None, coat=False, cardigan=False):
    spec = dict(layer=layer, slot=slot, regions=regions,
                occludes={'closed': regions if mask is None else mask},
                blocks_access=regions if blocks is None else blocks)
    if coat or cardigan:
        spec.update(closure=['closed', 'open'], default_closure='open' if cardigan else 'closed')
        if coat:
            spec['hands'] = {'wear': 2, 'remove': 2}
        spec['occludes']['open'] = ['upper_arm', 'forearm']
    for key in keys.split():
        _BUILTIN[key] = spec


_arms = ['torso', 'upper_arm', 'forearm']
_register('claudia_daily_cardigan charlotte_daily_cardigan gemina_daily_cardigan',
          20, 'knit', _arms, cardigan=True)
_register('user_underwear_top', 0, 'base', ['torso'])
_register('user_forest_tee user_nav_tee', 5, 'tee', ['torso', 'upper_arm'])
_register('user_forest_shirt user_nav_shirt user_knight_shirt', 10, 'shirt', _arms)
_register('user_knight_tie', 12, 'tie', ['torso'], mask=[], blocks=[])
_register('user_forest_cardigan', 20, 'knit', _arms, mask=_arms[1:])
_register('user_knight_vest', 20, 'knit', ['torso'], mask=[])
_register('user_nav_jacket user_knight_coat', 30, 'coat', _arms, coat=True)
_register('user_nav_clip', 31, 'clip', ['torso'], mask=[], blocks=[])
_register('user_white_socks user_nav_socks user_forest_socks', 5, 'socks', ['foot', 'ankle'])
_register('user_forest_pants user_nav_pants user_knight_pants', 10, 'trousers', ['legs'])
_register('user_forest_pants_feet user_nav_pants_feet user_knight_pants_feet', 10, 'hem', ['ankle'])
_register('user_forest_shoes user_nav_shoes user_brown_leather_shoes', 20, 'shoes', ['foot'])


def spec(item):
    raw = item.get('wear_spec') or _BUILTIN.get(item['id'])
    if not isinstance(raw, dict) or not isinstance(raw.get('layer'), int):
        return {}
    if not isinstance(raw.get('regions'), list) or not all(isinstance(r, str) for r in raw['regions']):
        return {}
    return raw


def closure(item):
    rule = spec(item)
    states = rule.get('closure') or []
    return item.get('closure') if item.get('closure') in states else rule.get('default_closure', 'closed')


def ordered(layers):
    known = iter(sorted((x for x in layers if spec(x)), key=lambda x: spec(x)['layer']))
    return [next(known) if spec(x) else x for x in layers]


def visible(outfit):
    items = [x for entries in outfit.values() for x in entries]
    masks, shown = set(), {}
    for x in sorted(items, key=lambda v: spec(v).get('layer', 0), reverse=True):
        rule = spec(x)
        if not rule:
            continue
        regions = set(rule['regions'])
        left = regions - masks
        if left:
            shown[x['id']] = left
        mask = rule.get('occludes', {})
        if isinstance(mask, dict) and not rule.get('host'):
            covered = mask.get(closure(x), rule['regions'])
            if isinstance(covered, list):
                masks.update(r for r in covered if isinstance(r, str))
    result = {}
    for part, layers in outfit.items():
        legacy_outer = next((x['id'] for x in reversed(layers) if x.get('coverage') == 'C'), None)
        for item in layers:
            rule = spec(item)
            if not rule:
                if item.get('coverage') == 'N' or item['id'] == legacy_outer:
                    result.setdefault(part, []).append(item)
                continue
            left = shown.get(item['id'], set())
            if host := rule.get('host'):
                left = left & shown.get(str(host), set())
            if left:
                view = dict(item, partial=len(left) < len(rule['regions']))
                if rule.get('closure'):
                    view['closure'] = closure(item)
                result.setdefault(part, []).append(view)
    return result


def _slot(item):
    return spec(item).get('slot')


def replace_slots(outfit, added):
    """只替换新穿入的衣物明确占用的互斥槽位；连体旧衣整体移出。"""
    all_items = [x for layers in outfit.values() for x in layers]
    drop = set()
    for item in all_items:
        if item['id'] not in added or not (slot := _slot(item)):
            continue
        others = [x for x in all_items if x['id'] not in added and _slot(x) == slot]
        limit = spec(item).get('capacity', 1)
        if not isinstance(limit, int) or limit < 1:
            raise Rejected('LAYER_BLOCKED', '衣物槽位容量无效')
        for old in others[:max(0, len(others) + 1 - limit)]:
            drop.add(old['id'])
            if old.get('pair'):
                drop.update(x['id'] for x in all_items if x.get('pair') == old['pair'])
    return {part: ordered([x for x in layers if x['id'] not in drop]) for part, layers in outfit.items()}


def required_hands(item, action):
    values = spec(item).get('hands')
    count = values.get(action, 1) if isinstance(values, dict) else 1
    if count not in (1, 2):
        raise Rejected('LAYER_BLOCKED', '衣物手部要求无效')
    return count


def plan_layers(current, desired, added, removed):
    """查找外层、宿主和连体依赖。临时离身仅在计划副本体现，不改变开合。"""
    before = {x['id']: x for layers in current.values() for x in layers}
    after = {x['id']: x for layers in desired.values() for x in layers}
    combined = {**before, **after}
    for key, item in after.items():
        seen = set()
        node = key
        while node:
            if node in seen or node not in after:
                raise Rejected('LAYER_BLOCKED', '衣物依赖缺失或循环，请检查：' + key)
            seen.add(node)
            node = str(spec(after[node]).get('host') or '')
        if key in added and (slot := _slot(item)):
            n = sum(_slot(x) == slot for x in after.values())
            limit = spec(item).get('capacity', 1)
            if not isinstance(limit, int) or n > limit:
                raise Rejected('LAYER_BLOCKED', '配装中存在互斥衣物')
    affected = set(added | removed)
    pending = list(affected)
    while pending:
        inner = combined[pending.pop()]
        base = spec(inner)
        for key in before.keys() & after.keys() - affected:
            outer = before[key]
            rule = spec(outer)
            blocks = rule.get('blocks_access', [])
            if ((inner.get('pair') and outer.get('pair') == inner['pair'])
                    or rule.get('host') == inner['id']
                    or (base and rule and rule['layer'] > base['layer'] and isinstance(blocks, list)
                        and any(x in base['regions'] for x in blocks))):
                affected.add(key)
                pending.append(key)
    order = sorted(affected, key=lambda k: (spec(combined[k]).get('layer', 0), k))
    take_off = [k for k in reversed(order) if k in before]
    put_on = [k for k in order if k in after]
    operations = [('remove', k) for k in take_off] + [('wear', k) for k in put_on]
    return max((required_hands(combined[k], op) for op, k in operations), default=1)
