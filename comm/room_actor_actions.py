"""小屋人设只提交意图。以执行器的回执和日志为准，不发布预写的结果。"""
import json
from .room_objects import menu


def options(store, actor, rid, names):
    """只列出本人的可达物品、附近操作点与可执行参数。"""
    view = menu(store, actor, rid, names)
    actions = []
    nearby = [(f, slot) for f in view['furniture'] if f['near'] for slot in f['slots']]
    free = sum(store.hand_state(actor, side) == 'free' and not any(
        a.get('hand') in (side, 'both') for a in store.pending_of(actor)) for side in ('left', 'right'))
    if view['seated']:
        actions.append(dict(action='stand'))
    pending = view['plan']
    seats = [(f, x) for f in view['furniture'] for x in f['slots'] if x['type'] == 'seat' and not x['busy']]
    if not pending and rid == store.current_room_id():
        from .room_plans import reading_choices
        if free:
            actions.extend(reading_choices(store,rid,view['furniture']))
        actions.extend(dict(action='seat_at',furniture_id=f['id'],slot_id=slot['id'])
                       for f,slot in seats if not f['near'])
    if pending:
        actions.append(dict(action='cancel_seat', item_id=pending['item_id']))
        if pending['available']:
            actions.append(dict(action='finish_seat', item_id=pending['item_id']))
    for f, slot in nearby:
        dest = dict(furniture_id=f['id'], slot_id=slot['id'])
        if free and slot['type'] == 'contain':
            actions.append(dict(action='close_slot' if slot['open'] else 'open_slot', **dest))
        if free and slot['type'] == 'turn' and not slot['busy']:
            actions.append(dict(action='turn', **dest))
        if free and slot['type'] == 'switch' and slot['on']:
            actions.extend(dict(action='brightness', level=n, **dest) for n in (1,2,3) if n != slot['level'])
        if free and slot['type'] == 'hang':
            for c in view['clothes']:
                if c['state'] == 'hung':
                    if c['furniture_id'] == f['id'] and c['slot_id'] == slot['id']:
                        actions.append(dict(action='unhang', item_id=c['id'], **dest))
                elif not slot['full']:
                    actions.append(dict(action='hang', item_id=c['id'], **dest))
        if (slot['type'] == 'switch' and free) or (slot['type'] == 'seat' and not slot['busy']):
            actions.append(dict(action='switch' if slot['type'] == 'switch' else 'sit',
                                furniture_id=f['id'], slot_id=slot['id']))
    for item in view['items']:
        key = item['id']
        held = item['state'] == 'in_hand'
        if not held and free < store.objects[key].get('hands', 1):
            continue
        actions.append(dict(action='carry' if held else 'take', item_id=key))
        if item['template'] == 'book':
            if held:
                if item['opened']:
                    actions.append(dict(action='close_book', item_id=key))
                page = item['page'] + 1 if item['opened'] else item['page'] or 1
                if page <= (item['pages'] or 99999):
                    actions.append(dict(action='read', item_id=key, page=page))
            if held or item['state'] == 'carried':
                for f in view['furniture']:
                    if f['kind'] == 'bookshelf':
                        actions.extend(dict(action='return_book', item_id=key, furniture_id=f['id'], slot_id=x['id'])
                                       for x in f['slots'] if x['type'] == 'contain' and x['open'] and not x['full'])
        if not pending and item['template'] in ('book', 'consumable'):
            for f, slot in seats:
                actions.append(dict(action='take_seat', item_id=key, furniture_id=f['id'], slot_id=slot['id']))
        if held or item['state'] == 'carried':
            if item['template'] == 'consumable' and item['mine']:
                actions.append(dict(action='consume', item_id=key))
            actions.append(dict(action='drop', item_id=key))
            for f, slot in nearby:
                if slot['type'] == 'hang' and item['template'] == 'bag' and item['mine'] and not slot['full']:
                    actions.append(dict(action='hang_bag', item_id=key, furniture_id=f['id'], slot_id=slot['id']))
                if slot['type'] in ('support', 'contain') and slot.get('open', True) and not slot['full']:
                    actions.append(dict(action='put', item_id=key, furniture_id=f['id'], slot_id=slot['id']))
            if any(a['id'] == 'user' for a in view['people']):
                actions.append(dict(action='give', item_id=key, target_id='user'))
                if item['giftable']:
                    actions.append(dict(action='gift', item_id=key, target_id='user'))
    fixtures = [dict(id=f['id'], name=f['label'], near=f['near']) for f in view['furniture']]
    books = {action['item_id']:store.objects[action['item_id']]['name'] for action in actions
             if action['action']=='read_at'}
    return json.dumps(dict(items=view['items'], shelf_books=books, clothes=view['clothes'], furniture=fixtures,
                           plan=pending, actions=actions), ensure_ascii=False, separators=(',', ':'))


def object_intent(raw):
    if not isinstance(raw, dict) or not any(raw.values()):
        return None
    return {field: str(raw.get(field) or '').strip()[:80] for field in
            ('action', 'item_id', 'furniture_id', 'slot_id', 'target_id', 'container_id', 'hand', 'page', 'level')}


def proposal(parsed, actor):
    """一次回合只规划一次库存变化，防止后半段失败造成部分执行。"""
    if parsed.get('object_action'):
        return 'object_action', object_intent(parsed['object_action'])
    if parsed.get('clothing'):
        return 'clothing_action', parsed['clothing']
    if parsed.get('wardrobe_item_id'):
        return 'clothing_action', dict(action='toggle', target_id=actor, item_id=parsed['wardrobe_item_id'])
    for field, action in (('clothing_modifiers', 'modifier'), ('clothing_coverage', 'coverage')):
        if parsed.get(field):
            return 'clothing_action', dict(parsed[field][0], action=action)
    if parsed.get('package'):
        return 'package', parsed['package']
    return None


def execute(store, rid, actor, method, intent, **context):
    if method == 'object_action' and intent.get('action') in ('hang', 'unhang'):
        method = 'clothing_action'
    if method == 'package':
        if intent.get('expected_revision', store.action_revision) != store.action_revision:
            return dict(ok=False, code='STALE_STATE', message='房间状态已变化')
        if (intent.get('wardrobe_room_id') or rid) != rid:
            error = '当前无法取用'
        else:
            error = store.change_package(rid, actor, intent)
        return dict(ok=not error, code='ITEM_UNREACHABLE' if error else 'OK', message=error)
    if method not in ('object_action', 'clothing_action'):
        raise ValueError('未知小屋意图')
    return getattr(store, method)(rid, actor, intent, new_turn=True, **context)
