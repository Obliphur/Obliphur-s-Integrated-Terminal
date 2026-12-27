"""将单件、配装、衣柜管理转换成一次可提交的变更。"""
import copy
from .comm_wardrobe import normalize_outfit, outfit_coverage_error, toggle_worn, visible_item_ids
from .room_actions import Rejected
from .room_layers import closure, ordered, plan_layers, required_hands, spec
from .room_inventory import (accessible, check_capacity, group, hang_count, hang_source,
                             hook_slot, return_items, source_error)


def ids(outfit):
    return {x['id'] for items in outfit.values() for x in items}


def hands(store, actor, preferred, count=1):
    pending = {x.get('hand') for x in store.pending_of(actor)}
    order = ('left', 'right') if preferred == 'left' else ('right', 'left')
    free = [side for side in order if side not in pending and 'both' not in pending
            and store.hand_state(actor, side) == 'free']
    if len(free) < count or (preferred and preferred not in free):
        raise Rejected('HANDS_BUSY', '需要两只空闲的手' if count == 2 else '当前没有可用的手。')
    return free[:count]


def _hang(store, actor, room, intent, catalog, key, action, preferred):
    fid = str(intent.get('furniture_id') or '')
    sid = str(intent.get('slot_id') or '')
    keys = group(catalog, key)
    current = store.outfit_of(actor)
    source = hang_source(store, actor, room, keys, ids(current), visible_item_ids(current))
    count = max(required_hands(catalog[k], action) for k in keys)
    if action == 'hang':
        if source['state'] not in ('worn', 'carried'):
            raise Rejected('ITEM_UNREACHABLE', '只能挂放自己穿着或随身携带的衣物')
        slot = hook_slot(store, actor, room, fid, sid)
        if hang_count(store, room, fid, sid) >= slot['capacity']:
            raise Rejected('NO_DESTINATION', '挂钩已满')
        if source['state'] == 'worn':
            desired = {p: [x for x in layer if x['id'] not in keys] for p, layer in current.items()}
            if error := outfit_coverage_error(desired):
                raise Rejected('INVALID_OUTFIT', error)
            count = max(count, plan_layers(current, desired, set(), keys))
            store.outfits[actor] = desired
        dest = dict(state='hung', owner=actor, room_id=room, furniture_id=fid, slot_id=sid)
        verb = '挂好'
    else:
        if (source['state'] != 'hung' or source['furniture_id'] != fid or source['slot_id'] != sid):
            raise Rejected('ITEM_UNREACHABLE', '这件衣物不在指定挂钩上')
        dest = dict(state='carried', owner=actor)
        verb = '从挂钩取回'
    used = hands(store, actor, preferred, count)
    for k in keys:
        store.clothing_locations[k] = dict(dest, item=copy.deepcopy(catalog[k]))
    for side in used[1:]:
        store._set_hand(actor, side, 'used', '调整衣物：' + verb)
    store._finish_clothing_action(room, actor, catalog[key], verb, used[0])
    return dict(action=action, actor=actor, target=actor, items=sorted(keys), hands=used,
                furniture_id=fid, slot_id=sid, destination=dest['state'])


def plan(store, actor, room, intent, management):
    target = str(intent.get('target_id') or actor)
    key = str(intent.get('item_id') or '')
    action = str(intent.get('action') or '')
    preferred = str(intent.get('hand') or '')
    if not room or room not in store.rooms or store.occupants.get(actor) != room:
        raise Rejected('ITEM_UNREACHABLE', '操作者不在当前房间')
    if store.occupants.get(target) != room or store.position_of(actor) != store.position_of(target):
        raise Rejected('ITEM_UNREACHABLE', '双方必须在同一房间的同一个位置')
    catalog = store.clothing_catalog()
    if action in ('hang', 'unhang'):
        if target != actor:
            raise Rejected('ITEM_UNREACHABLE', '只能挂放或取回自己的衣物')
        return _hang(store, actor, room, intent, catalog, key, action, preferred)
    if action in ('take', 'store', 'pickup', 'place', 'give'):
        cabinet = str(intent.get('wardrobe_room_id') or room)
        if action in ('take', 'store'):
            if (cabinet != room and not management) or not accessible(store, actor, cabinet):
                raise Rejected('ITEM_UNREACHABLE', '当前无法取用该衣柜')
        keys = group(catalog, key)
        if action == 'store' and management:
            preferred = ''
        else:
            preferred = hands(store, actor, preferred)[0]
        if action == 'store':
            check_capacity(store, cabinet, [catalog[k] for k in keys])
        error = store._transfer_clothing(room, actor, target, key, action, preferred, cabinet)
        if error:
            raise Rejected('ITEM_UNREACHABLE', error)
        return dict(action=action, items=sorted(keys), target=target)

    if action in ('coverage', 'modifier'):
        side = hands(store, actor, preferred)[0]
        if action == 'coverage':
            error = store._apply_coverage(room, actor, target, key, intent.get('coverage'), side)
        else:
            error = store._apply_modifier(room, actor, target, key, intent.get('operation'),
                                                   intent.get('modifier'), side)
        if error:
            raise Rejected('INVALID_CHANGE', error)
        return dict(actor=actor, target=target, item=key, action=action,
                    confirm_by=target if target != actor else '')
    if action in ('open', 'close'):
        outfit = store.outfit_of(target)
        item = next((x for layer in outfit.values() for x in layer if x['id'] == key), None)
        state = 'open' if action == 'open' else 'closed'
        if not item or state not in (spec(item).get('closure') or []) or key not in visible_item_ids(outfit):
            raise Rejected('LAYER_BLOCKED', '这件衣物目前无法开合')
        if closure(item) == state:
            return {}
        used = hands(store, actor, preferred, required_hands(item, action))
        item['closure'] = state
        store.outfits[target] = outfit
        store.clothing_locations[key]['item']['closure'] = state
        for side in used:
            store._set_hand(actor, side, 'used', '调整衣物：开合')
        verb = '敞开' if action == 'open' else '扣好'
        who = store.name_map.get(actor, actor)
        whom = '' if actor == target else '为' + store.name_map.get(target, target)
        store.append_log(room, 'sys', '系统', ['all'], 'sys', f'{who}{whom}{verb}了{item["name"]}。')
        return dict(actor=actor, target=target, item=key, closure=state,
                    confirm_by=target if actor != target else '')
    if action not in ('wear', 'remove', 'toggle', 'apply_outfit'):
        raise Rejected('INVALID_ACTION', '衣物操作无效')
    at_cabinet = action in ('toggle', 'apply_outfit')
    if at_cabinet and not accessible(store, actor, room):
        raise Rejected('ITEM_UNREACHABLE', '当前房间没有可用的衣柜')
    current = store.outfit_of(target)
    worn = ids(current)
    if action == 'apply_outfit':
        preset = next((p for p in store.wardrobe_outfits(room, target)
                       if p['id'] == intent.get('preset_id')), None)
        if not preset or preset['missing']:
            raise Rejected('ITEM_MISSING', '这套配装缺少组件，无法使用' if preset else '找不到这套配装')
        desired = normalize_outfit(preset['outfit'], catalog)
        if ids(desired) != ids(preset['outfit']):
            raise Rejected('ITEM_MISSING', '配装组件无效')
    else:
        keys = group(catalog, key)
        removing = action == 'remove' or (action == 'toggle' and key in worn)
        if removing and not keys <= worn:
            raise Rejected('ITEM_UNREACHABLE', '这件衣物没有完整穿在目标身上')
        if removing and actor != target and not keys <= visible_item_ids(current):
            raise Rejected('ITEM_UNREACHABLE', '只能脱下其他角色当前能看到的衣物')
        if not removing and keys <= worn:
            return {}
        toggled = {target: current}
        if error := toggle_worn(toggled, target, catalog[key], catalog):
            raise Rejected('INVALID_OUTFIT', error)
        desired = toggled[target]
    desired = {part: ordered(layers) for part, layers in desired.items()}
    wanted = ids(desired)
    if error := outfit_coverage_error(desired):
        raise Rejected('INVALID_OUTFIT', error)
    added, removed = wanted - worn, worn - wanted
    if not (added or removed):
        return {}
    for selection in (added, removed):
        for k in sorted(selection):
            if not group(catalog, k) <= selection:
                raise Rejected('PAIR_INCOMPLETE', '连体衣必须整组操作')
    transfer = set()
    for k in sorted(added):
        loc = store.clothing_locations.get(k, {})
        if (action == 'toggle' and actor != target and loc.get('state') == 'worn'
                and loc.get('owner') == actor):
            transfer.add(k)
        elif problem := source_error(store, actor, room, k):
            raise Rejected(*problem)
    if transfer:
        source = {p: [x for x in layers if x['id'] not in transfer]
                  for p, layers in store.outfit_of(actor).items()}
        if error := outfit_coverage_error(source):
            raise Rejected('INVALID_OUTFIT', error)
        store.outfits[actor] = source
    used = hands(store, actor, preferred, plan_layers(current, desired, added, removed))
    destination = intent.get('return_to') or 'auto'
    if destination == 'auto':
        destination = 'wardrobe' if at_cabinet and actor == target else 'carried'
    store._remove_items_from_wardrobes(added)
    store._remove_items_from_dropped(added)
    return_items(store, actor, target, room, [catalog[k] for k in sorted(removed)], destination)
    store.outfits[target] = desired
    for k in added:
        store.clothing_locations[k] = dict(state='worn', owner=target, item=copy.deepcopy(catalog[k]))
    store._prune_stale_clothing_modifiers()
    for side in used:
        store._set_hand(actor, side, 'used', '调整衣物：换装')
    who = store.name_map.get(actor, actor)
    whom = store.name_map.get(target, target)
    store.append_log(room, 'sys', '系统', ['all'], 'sys',
                     f'{who}调整了穿着。' if actor == target else f'{who}帮助{whom}调整了穿着。')
    if added:
        store._maybe_grant_impression_clothing(target)
    return dict(actor=actor, target=target, added=sorted(added), removed=sorted(removed),
                hands=used, destination=destination, position=store.position_of(actor),
                confirm_by=target if actor != target else '')
