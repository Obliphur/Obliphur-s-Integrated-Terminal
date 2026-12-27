"""旧存档位置适配。只读取索引，不因查询重建实物。"""
import copy
from .room_actions import Rejected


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
