"""小屋通用实物与操作点。实物只引用稳定位置，不保存重复的世界坐标。"""
import uuid
from .room_actions import Rejected
from .room_dressing import hands
from .room_space import number, poses


CAPABILITIES = ('support', 'contain', 'switch', 'seat')


def capabilities(item, row):
    allowed = row.get('capabilities')
    allowed = [k for k in CAPABILITIES if isinstance(allowed, list) and k in allowed]
    slots, seen, seats = [], set(), set()
    base = item.get('space', {}).get('anchor', [.5, .5])
    rows = row.get('slots')
    for raw in (rows[:24] if isinstance(rows, list) else []):
        if not isinstance(raw, dict):
            continue
        key = str(raw.get('id') or '').strip()[:48]
        kind = raw.get('type')
        if not key or key in seen or kind not in allowed:
            continue
        anchor = raw.get('anchor')
        anchor = anchor if isinstance(anchor, list) and len(anchor) == 2 else base
        anchor = [number(v, .5, 0., 1.) for v in anchor]
        if kind == 'seat':
            if not poses(item) or tuple(anchor) in seats:
                continue
            seats.add(tuple(anchor))
        seen.add(key)
        slots.append(dict(id=key, type=kind, anchor=anchor,
                          capacity=int(number(raw.get('capacity'), 1, 1, 100))))
    for kind in allowed:
        if any(x['type'] == kind for x in slots) or (kind == 'seat' and not poses(item)):
            continue
        count = item.get('space', {}).get('capacity', 1) if kind == 'seat' else 1
        for i in range(count):
            key = f'{kind}{i + 1}' if count > 1 else kind
            if key not in seen:
                anchor = [(i + .5) / count, base[1]] if count > 1 else base
                slots.append(dict(id=key, type=kind, capacity=1, anchor=anchor))
                seen.add(key)
    if slots:
        item.update(capabilities=allowed, slots=slots)


def operations(item):
    """旧家具按原几何提供基础操作点，不向存档写回推断结果。"""
    if not item or item.get('slots'):
        return item
    kind = item.get('kind')
    geometry = item.get('space', {}).get('geometry')
    if kind in ('desk', 'table') or geometry == 'table':
        default = 'support'
    elif kind in ('cabinet', 'bookshelf'):
        default = 'contain'
    elif 'sit' in poses(item):
        default = 'seat'
    else:
        return item
    result = dict(item)
    capabilities(result, dict(capabilities=[default]))
    return result


def menu(store, actor, rid, names):
    pos = store.position_of(actor)
    rows, nearby = [], []
    nonempty = {o['location'].get('container_id') for o in store.objects.values()}
    for raw in store.rooms[rid].get('layout', {}).get('items', []):
        item = operations(raw)
        if not item.get('slots'):
            continue
        slots = []
        for x in item['slots']:
            sid, fid = x['id'], item['id']
            slot = dict(id=sid, type=x['type'])
            if x['type'] in ('support', 'contain'):
                slot['full'] = sum(1 for obj in store.objects.values()
                                   if obj['location'].get('room_id') == rid
                                   and obj['location'].get('furniture_id') == fid
                                   and obj['location'].get('slot_id') == sid) >= x['capacity']
            if x['type'] == 'seat':
                slot['busy'] = any(v['room_id'] == rid and v['furniture_id'] == fid and v['slot_id'] == sid
                                   and seat_point(store, a) for a, v in store.seats.items())
            if x['type'] == 'switch':
                slot['on'] = store.switches.get(rid, {}).get(fid, {}).get(sid, False)
            slots.append(slot)
        nearby.append(dict(id=item['id'], label=item['label'], token=item['token'], slots=slots,
                           near=item['label'] == pos))
    for key, obj in store.objects.items():
        try:
            reachable(store, actor, rid, key)
        except Rejected:
            continue
        loc = obj['location']
        row = dict(id=key, name=obj['name'], state=loc['state'], container=bool(obj.get('capacity')),
                   slot=loc.get('slot_id', ''), inside=loc.get('container_id', ''),
                   template=obj.get('template'), mine=obj.get('owner') == actor)
        row['giftable'] = row['mine'] and key not in nonempty
        if row['template'] == 'book':
            row.update(page=obj.get('bookmarks', {}).get(actor, 0), pages=obj.get('pages', 0),
                       opened=bool(loc.get('open')))
        if row['template'] == 'consumable':
            row['remaining'] = obj['remaining']
        rows.append(row)
    people = [dict(id=a, name=names.get(a, a)) for a in store.occupants_in(rid)
              if a != actor and store.position_of(a) == pos]
    gifts = []
    for event in reversed(store.gift_records):
        if actor not in (event['sender'], event['recipient']):
            continue
        sent = event['sender'] == actor
        peer = event['recipient'] if sent else event['sender']
        gifts.append(dict(item_id=event['item_id'], name=event['name'], ts=event['ts'],
                          sent=sent, person=names.get(peer, peer)))
    pending = store.reading_plans.get(actor)
    plan_view = None
    if pending:
        dest = _find(store.rooms[rid], pending['furniture_id']) if pending['room_id'] == rid else None
        available = any(f['id'] == pending['furniture_id'] and x['type'] == 'seat'
                        and x['id'] == pending['slot_id'] and not x['busy']
                        for f in nearby for x in f['slots'])
        plan_view = dict(item_id=pending['item_id'], slot_id=pending['slot_id'],
                         label=dest['label'] if dest else '', available=bool(dest and available))
    return dict(position=pos, items=rows, furniture=nearby, people=people, seated=bool(seat_point(store, actor)),
                gifts=gifts, plan=plan_view)


def point(item, slot_id):
    slot = next((x for x in operations(item).get('slots', []) if x['id'] == slot_id), None)
    if not slot:
        return None
    u, v = slot['anchor']
    # 投影器在固定占地内旋转局部坐标，先旋转再乘宽高，长条座面也不会越界。
    from .room_perspective import furniture_direction
    fx, fy = furniture_direction(item)
    dx, dy = (u - .5) * fy + (v - .5) * fx, (v - .5) * fy - (u - .5) * fx
    return round(item['x'] + dx * item['w'], 5), round(item['y'] + dy * item['h'], 5)


def _find(room, fid):
    matches = [x for x in room.get('layout', {}).get('items', []) if x['id'] == fid]
    return operations(matches[0]) if len(matches) == 1 else None


def seat_point(store, actor):
    seat = store.seats.get(actor, {})
    if seat.get('room_id') != store.occupants.get(actor):
        return None
    item = _find(store.rooms.get(seat.get('room_id'), {}), seat.get('furniture_id'))
    if item and item['label'] == store.position_of(actor):
        return point(item, seat['slot_id'])


def compatible(store, rid, room):
    """改造后仍须容纳全部内容及已占用座位，禁止按显示名转移。"""
    counts = {}
    for loc in [x['location'] for x in store.objects.values()] + list(store.seats.values()):
        if loc.get('room_id') != rid:
            continue
        if not room:
            return False
        if loc.get('state') == 'dropped':
            continue
        fid, sid = loc['furniture_id'], loc['slot_id']
        item = _find(room, fid)
        kind = {'supported': 'support', 'contained': 'contain'}.get(loc.get('state'), 'seat')
        slot = next((x for x in (item or {}).get('slots', []) if x['id'] == sid and x['type'] == kind), None)
        counts[fid, sid] = counts.get((fid, sid), 0) + 1
        if not slot or counts[fid, sid] > slot['capacity']:
            return False
    return True


def _near(store, actor, rid, fid):
    item = _find(store.rooms[rid], fid)
    if not item or store.position_of(actor) != item['label']:
        raise Rejected('ITEM_UNREACHABLE', '请先走到对应家具旁')
    return item


def reachable(store, actor, rid, key, exclude=None):
    seen = {exclude}
    while key:
        if key in seen:
            raise Rejected('CYCLE', '不能将容器放入自身或其内容物')
        seen.add(key)
        obj = store.objects.get(key)
        if not obj:
            break
        loc = obj['location']
        if loc.get('container_id'):
            key = loc['container_id']
            continue
        if loc.get('state') in ('carried', 'in_hand') and loc.get('holder') == actor:
            return
        if loc.get('room_id') == rid:
            if loc.get('furniture_id'):
                _near(store, actor, rid, loc['furniture_id'])
                return
            if loc.get('position') == store.position_of(actor):
                return
        break
    raise Rejected('ITEM_UNREACHABLE', '当前无法取用')


def _slot(item, sid, kinds):
    for slot in item.get('slots', []):
        if slot['id'] == sid and slot['type'] in kinds:
            return slot
    raise Rejected('INVALID_SLOT', '操作点不存在或不支持该操作')


def _positive(value, limit, label):
    text = str(value).strip()
    if not text.isascii() or not text.isdigit() or len(text) > len(str(limit)) or not 1 <= int(text) <= limit:
        raise Rejected('INVALID_NUMBER', f'{label}需为 1 至 {limit} 的整数')
    return int(text)


def _seat(store, actor, rid, item, sid):
    if not item:
        raise Rejected('INVALID_SLOT', '目标座位已不存在')
    used = {seat['slot_id'] for a, seat in store.seats.items() if a != actor
            and seat['room_id'] == rid and seat['furniture_id'] == item['id'] and seat_point(store, a)}
    seat = next((x for x in item.get('slots', []) if x['type'] == 'seat'
                 and (not sid or x['id'] == sid) and x['id'] not in used), None)
    if not seat:
        raise Rejected('FULL', '没有可用座位')
    return dict(room_id=rid, furniture_id=item['id'], slot_id=seat['id'])


def _reading_step(store, actor, rid, req, key, change):
    """分两次提交，首步只取书，不预占座位。继续时核对实物、房间及原操作点。"""
    action = req['action']
    pending = store.reading_plans.get(actor)
    if action == 'take_seat':
        if pending:
            raise Rejected('PLAN_PENDING', '请先完成或取消上一次入座')
        reachable(store, actor, rid, key)
        book = store.objects[key]
        if book.get('template') != 'book':
            raise Rejected('INVALID_ITEM', '请选择书籍')
        item = _find(store.rooms[rid], req.get('furniture_id'))
        dest = _seat(store, actor, rid, item, req.get('slot_id'))
        if store.seats.get(actor) == dest:
            raise Rejected('ALREADY_SEATED', '已在该座位，请直接拿书')
        if book['location']['state'] != 'in_hand':
            sides = hands(store, actor, req.get('hand'), book.get('hands', 1))
            book['location'] = dict(state='in_hand', holder=actor, hands=sides)
        store.reading_plans[actor] = dict(dest, item_id=key)
        change.update(item_id=key, destination=book['location'], pending=dest)
        return '手持《' + book['name'] + '》，准备到' + item['label'] + '入座'
    if not pending or pending['item_id'] != key:
        raise Rejected('NO_PLAN', '没有对应的待入座操作')
    change.update(item_id=key)
    if action == 'cancel_seat':
        del store.reading_plans[actor]
        return '取消了入座计划'
    loc = store.objects.get(key, {}).get('location', {})
    if pending['room_id'] != rid or loc.get('state') != 'in_hand' or loc.get('holder') != actor:
        raise Rejected('ITEM_UNREACHABLE', '请带上原书回到原房间，或取消入座')
    item = _find(store.rooms[rid], pending['furniture_id'])
    dest = _seat(store, actor, rid, item, pending['slot_id'])
    store.move_position(actor, item['label'], store.name_map.get(actor, actor))
    _near(store, actor, rid, dest['furniture_id'])
    store.standing_at.pop(actor, None)
    store.seats[actor] = dest
    del store.reading_plans[actor]
    change.update(dest, position=item['label'])
    return '拿着书在' + item['label'] + '坐下了'


def plan(store, actor, rid, req, management):
    if rid not in store.rooms or store.occupants.get(actor) != rid:
        raise Rejected('ITEM_UNREACHABLE', '操作者不在当前房间')
    action = req.get('action')
    key = str(req.get('item_id') or '')
    fid, sid = str(req.get('furniture_id') or ''), str(req.get('slot_id') or '')
    hand = str(req.get('hand') or '')
    pos = store.position_of(actor)
    change = dict(actor=actor, action=action, position=pos)
    if action == 'create' and management and actor == 'user':
        template = str(req.get('template') or '')
        name = str(req.get('name') or '').strip()[:60]
        if not name or template not in ('book', 'box', 'item', 'consumable'):
            raise Rejected('INVALID_ITEM', '请选择物品种类并填写名称')
        key = 'obj_' + uuid.uuid4().hex
        store.objects[key] = dict(id=key, template=template, name=name, owner=actor,
                                  capacity=6 if template == 'box' else 0, hands=2 if template == 'box' else 1,
                                  location=dict(state='carried', holder=actor))
        if template == 'book' and 'pages' in req:
            store.objects[key]['pages'] = _positive(req['pages'], 99999, '总页数')
        if template == 'consumable':
            store.objects[key]['remaining'] = _positive(req.get('uses', 1), 999, '份数')
        change.update(item_id=key)
        summary = '添置了一件随身物品'
    elif action in ('take_seat', 'finish_seat', 'cancel_seat'):
        summary = _reading_step(store, actor, rid, req, key, change)
    elif action == 'stand':
        seat = store.seats.pop(actor, None)
        if not seat:
            return {}
        store.standing_at[actor] = seat['furniture_id']
        summary = '起身了'
    elif action in ('sit', 'switch'):
        item = _near(store, actor, rid, fid)
        if action == 'sit':
            dest = _seat(store, actor, rid, item, sid)
            if store.seats.get(actor) == dest:
                return {}
            store.standing_at.pop(actor, None)
            store.seats[actor] = dest
            store.reading_plans.pop(actor, None)
            change.update(dest)
            summary = '在' + item['label'] + '坐下了'
        else:
            _slot(item, sid, ('switch',))
            hands(store, actor, hand)
            switches = store.switches.setdefault(rid, {}).setdefault(fid, {})
            switches[sid] = not switches.get(sid, False)
            change.update(furniture_id=fid, slot_id=sid, on=switches[sid])
            summary = ('打开' if switches[sid] else '关闭') + '了' + item['label'] + '的开关'
    else:
        if action not in ('take', 'carry', 'drop', 'give', 'gift', 'put', 'read', 'close_book', 'consume'):
            raise Rejected('INVALID_ACTION', '不支持该物品操作')
        reachable(store, actor, rid, key)
        obj = store.objects[key]
        loc = obj['location']
        count = 2 if obj.get('hands') == 2 else 1
        if action != 'take' and loc['state'] not in ('in_hand', 'carried'):
            raise Rejected('ITEM_UNREACHABLE', '请先拿起物品')
        if action in ('gift', 'consume') and obj.get('owner') != actor:
            raise Rejected('NOT_OWNER', '只能赠送或消耗自己的物品')
        if action in ('read', 'close_book') and (obj.get('template') != 'book' or loc['state'] != 'in_hand'):
            raise Rejected('INVALID_ITEM', '请先把书拿在手中')
        if action == 'consume' and obj.get('template') != 'consumable':
            raise Rejected('INVALID_ITEM', '该物品不能消耗')
        if action == 'take' and loc['state'] == 'in_hand':
            return {}
        if loc['state'] != 'in_hand':
            sides = hands(store, actor, hand, count)
        dest = None
        if action == 'read':
            page = _positive(req.get('page'), obj.get('pages') or 99999, '页码')
            bookmarks = obj.setdefault('bookmarks', {})
            if bookmarks.get(actor) == page and loc.get('open'):
                return {}
            loc['open'] = True
            bookmarks[actor] = page
            change.update(item_id=key, page=page, opened=True)
            summary = f'把《{obj["name"]}》翻到第 {page} 页'
        elif action == 'close_book':
            if not loc.pop('open', False):
                return {}
            change.update(item_id=key, opened=False)
            summary = f'合上了《{obj["name"]}》'
        elif action == 'consume':
            left = _positive(obj.get('remaining'), 999, '剩余份数') - 1
            if left:
                obj['remaining'] = left
            else:
                del store.objects[key]
            change.update(item_id=key, remaining=left)
            summary = f'用了一份「{obj["name"]}」，还剩 {left} 份'
        elif action == 'take':
            dest = dict(state='in_hand', holder=actor, hands=sides)
            summary = '拿起了' + obj['name']
        elif action == 'carry':
            dest = dict(state='carried', holder=actor)
            summary = '收起了物品'
        elif action == 'drop':
            dest = dict(state='dropped', room_id=rid, position=pos)
            summary = '放下了' + obj['name']
        elif action in ('give', 'gift'):
            target = str(req.get('target_id') or '')
            if target == actor or store.occupants.get(target) != rid or store.position_of(target) != pos:
                raise Rejected('ITEM_UNREACHABLE', '对方不在身边')
            dest = dict(state='in_hand', holder=target, hands=hands(store, target, '', count))
            change['confirm_by'] = target
            verb = '递给了'
            if action == 'gift':
                if any(x['location'].get('container_id') == key for x in store.objects.values()):
                    raise Rejected('NOT_EMPTY', '请先取出容器里的物品再赠送')
                obj['owner'] = target
                change.update(owner=target)
                verb = '赠送给了'
            summary = '把' + obj['name'] + verb + store.name_map.get(target, target)
        else:
            container = str(req.get('container_id') or '')
            if container:
                reachable(store, actor, rid, container, exclude=key)
                cap = store.objects[container].get('capacity', 0)
                dest = dict(state='contained', container_id=container)
            else:
                slot = _slot(_near(store, actor, rid, fid), sid, ('support', 'contain'))
                cap = slot['capacity']
                dest = dict(state='supported' if slot['type'] == 'support' else 'contained',
                            room_id=rid, furniture_id=fid, slot_id=sid)
            if sum(x['location'] == dest for x in store.objects.values()) >= cap:
                raise Rejected('NO_DESTINATION', '没有可用的放置空间')
            summary = '放好了' + (obj['name'] if dest['state'] == 'supported' else '物品')
        if dest is not None:
            if loc == dest:
                return {}
            obj['location'] = dest
            if store.reading_plans.get(actor, {}).get('item_id') == key and action != 'take':
                del store.reading_plans[actor]
            change.update(item_id=key, destination=dest)
    log = store.append_log(rid, 'sys', '系统', ['all'], 'sys', store.name_map.get(actor, actor) + summary + '。')
    if action == 'gift':
        store.gift_records.append(dict(item_id=key, name=obj['name'], sender=actor, recipient=target,
                                       room_id=rid, ts=log['ts'], log_id=log['id']))
    return change
