"""旧存档位置适配。只读取索引，不因查询重建实物。"""
import copy
from .comm_wardrobe import PARTS, visible_item_ids
from .room_actions import Rejected


def group(catalog, key):
    if key not in catalog:
        raise Rejected('ITEM_MISSING', '找不到这件衣物')
    pair = catalog[key].get('pair')
    if not pair:
        return {key}
    parts = [x for x in catalog.values() if x.get('pair') == pair]
    if len(parts) < 2 or len({x['part'] for x in parts}) != len(parts):
        raise Rejected('PAIR_INCOMPLETE', '连体衣缺少配套部位')
    return {x['id'] for x in parts}


def hook_slot(store, actor, rid, fid, sid):
    from .room_objects import _near, _slot
    return _slot(_near(store, actor, rid, fid), sid, ('hang',))


def hang_count(store, rid, fid, sid):
    """同一挂钩的衣物与通用物品共用容量，连体衣只占一位。"""
    def here(loc):
        return (loc.get('state') == 'hung' and loc.get('room_id') == rid
                and loc.get('furniture_id') == fid and loc.get('slot_id') == sid)

    units = {('pair', pair) if (pair := loc['item'].get('pair')) else ('id', key)
             for key, loc in store.clothing_locations.items() if here(loc)}
    return len(units) + sum(here(obj['location']) for obj in store.objects.values())


def hang_source(store, actor, rid, keys, worn, visible):
    """列表和操作共用同一组权限检查；不能只核对连体衣的一个部位。"""
    loc = store.clothing_locations.get(next(iter(keys)), {})
    state = loc.get('state')
    for key in keys:
        part = store.clothing_locations.get(key, {})
        if (part.get('owner') != actor or part.get('state') != state
                or (part.get('item') or {}).get('id') != key):
            raise Rejected('ITEM_UNREACHABLE', '只能操作自己完整持有的衣物')
        if state == 'hung' and any(part.get(k) != loc.get(k) for k in ('room_id', 'furniture_id', 'slot_id')):
            raise Rejected('PAIR_INCOMPLETE', '连体衣不在同一个挂钩上')
    if state == 'hung' and loc.get('room_id') == rid:
        hook_slot(store, actor, rid, loc.get('furniture_id'), loc.get('slot_id'))
    elif state != 'carried' and not (state == 'worn' and keys <= worn and keys & visible):
        raise Rejected('ITEM_UNREACHABLE', '只能操作自己可见的穿着、随身衣物或近旁挂放的衣物')
    return loc


def hang_choices(store, actor, rid):
    """按衣物返回本人的挂放、取回选项，连体衣优先显示可见的主体。"""
    if not rid or rid not in store.rooms or store.occupants.get(actor) != rid:
        return []
    catalog = store.clothing_catalog()
    outfit = store.outfit_of(actor)
    worn = {x['id'] for layers in outfit.values() for x in layers}
    visible = visible_item_ids(outfit)
    order = {part: i for i, (part, _) in enumerate(PARTS)}
    result, seen = [], set()
    for key, loc in store.clothing_locations.items():
        if key in seen or loc.get('owner') != actor or loc.get('state') not in ('worn', 'carried', 'hung'):
            continue
        try:
            keys = group(catalog, key)
            seen.update(keys)
            source = hang_source(store, actor, rid, keys, worn, visible)
        except Rejected:
            continue
        candidates = keys & visible if source['state'] == 'worn' else keys
        main = min(candidates, key=lambda k: (order.get(catalog[k]['part'], len(order)), k))
        row = dict(id=main, name=catalog[main]['name'], state=source['state'])
        if source['state'] == 'hung':
            row.update(furniture_id=source['furniture_id'], slot_id=source['slot_id'])
        result.append(row)
    return sorted(result, key=lambda row: row['id'])


def accessible(store, actor, rid):
    room = store.rooms.get(rid) or {}
    return bool((room.get('wardrobe') or {}).get('enabled') and
                (store.occupants.get(actor) == rid or
                 (not room.get('locked_inside') and store.has_key(actor, rid))))


def source_error(store, actor, rid, item_id):
    loc = store.clothing_locations.get(item_id) or {}
    state = loc.get('state')
    if state in ('carried', 'worn') and loc.get('owner') != actor:
        return 'ITEM_HELD_BY_OTHER', '衣物正由其他角色保管或穿着'
    if state == 'carried' and loc.get('owner') == actor:
        return None
    if loc.get('room_id') == rid:
        if state == 'wardrobe' and accessible(store, actor, rid):
            return None
        if state == 'dropped' and loc.get('position') == store.position_of(actor):
            return None
    return 'ITEM_UNREACHABLE', '当前无法取用，请检查衣柜或摆放位置'


def check_capacity(store, rid, extra=()):
    wardrobe = store.rooms[rid]['wardrobe']
    capacity = wardrobe.get('capacity')
    if capacity is None:
        return
    units = {('pair', x['pair']) if x.get('pair') else ('id', x['id'])
             for x in [*wardrobe.get('items', []), *extra]}
    if not isinstance(capacity, int) or len(units) > capacity:
        raise Rejected('NO_DESTINATION', '衣柜已满，请选择随身或其他位置')


def return_items(store, actor, target, room, items, destination):
    if not items:
        return
    if destination == 'wardrobe':
        if not accessible(store, actor, room):
            raise Rejected('NO_DESTINATION', '当前衣柜不可用')
        check_capacity(store, room, items)
        store._add_items_to_wardrobe(room, items)
        stored = [x['id'] for x in store.rooms[room]['wardrobe']['items']]
        if any(stored.count(x['id']) != 1 for x in items):
            raise Rejected('NO_DESTINATION', '衣物未能完整归柜，已取消换装')
        loc = dict(state='wardrobe', room_id=room)
    elif destination == 'carried':
        loc = dict(state='carried', owner=target)
    else:
        raise Rejected('NO_DESTINATION', '请选择可用的去向')
    for item in items:
        store.clothing_locations[item['id']] = dict(loc, item=copy.deepcopy(item))
