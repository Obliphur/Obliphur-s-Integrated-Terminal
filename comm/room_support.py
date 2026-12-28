"""本地支撑动作。预占只在运行期生效，接触时再次核对布局与座位。"""
import math
import time
import uuid

from .room_actions import Rejected
from .room_space import poses, spatial_item
from .room_rig import joints, world


def geometry(room):
    from .comm_visuals import room_layout_digest
    return (room_layout_digest(room),tuple((i.get('id'),i.get('x'),i.get('y'),i.get('w'),i.get('h'))
                                          for i in room.get('layout',{}).get('items',[])))


def release(store, actor, token=None):
    claims = getattr(store, '_seat_claims', {})
    if actor in claims and (token is None or claims[actor]['token'] == token):
        del claims[actor]


def active(store):
    now = time.monotonic()
    claims = getattr(store, '_seat_claims', {})
    for actor, claim in list(claims.items()):
        rid = claim['room_id']
        if (claim['expires'] <= now or store.occupants.get(actor) != rid or rid not in store.rooms
                or claim['layout'] != geometry(store.rooms[rid])):
            release(store, actor)
    return claims


def reserved(store, actor, rid, fid, sid):
    return any(a != actor and (v['room_id'],v['furniture_id'],v['slot_id']) == (rid,fid,sid)
               for a,v in active(store).items())


def reserve(store, actor, rid, fid, sid, posture='sit'):
    from .room_objects import _find, _seat
    if any(store.hand_state(actor,k) in ('holding','held','bound') for k in ('left','right')):
        raise Rejected('BUSY','当前不能独自入座')
    item = _find(store.rooms[rid], fid)
    if not item or posture not in poses(spatial_item(item)):
        raise Rejected('INVALID_SLOT', '家具不支持该姿势')
    seat = _seat(store, actor, rid, item, sid)
    pending=store.reading_plans.get(actor)
    if pending and any(pending.get(k)!=v for k,v in seat.items()):
        raise Rejected('PLAN_PENDING','请先取消上次入座计划')
    token = uuid.uuid4().hex
    store._seat_claims[actor] = dict(seat, token=token, posture=posture, pending=(pending or {}).get('item_id'),
                                    layout=geometry(store.rooms[rid]), expires=time.monotonic()+25)
    return token


def complete(store, actor, token):
    claim = active(store).get(actor)
    if not claim or claim['token'] != token:
        return dict(ok=False, message='座位已变化，请重新选择')
    rid, fid = claim['room_id'], claim['furniture_id']
    from .room_objects import _find
    item = _find(store.rooms[rid], fid)
    if (not item or store.position_of(actor) != item['label'] or actor in store.seats
            or any(store.hand_state(actor,k) in ('holding','held','bound') for k in ('left','right'))):
        release(store, actor, token)
        return dict(ok=False, message='请先走到座位旁')
    try:
        if claim.get('pending'):
            pending = store.reading_plans.get(actor,{})
            if any(pending.get(k)!=claim[k] for k in ('room_id','furniture_id','slot_id')):
                return dict(ok=False,message='原入座计划已变化')
            return store.object_action(rid,actor,dict(action='finish_seat',item_id=claim['pending'],
                                                      request_id=token),new_turn=True)
        return store.object_action(rid, actor, dict(action='sit', furniture_id=fid,
            slot_id=claim['slot_id'], posture=claim['posture'], request_id=token), new_turn=True)
    finally:
        release(store, actor, token)


def current_support(store, actor, scene=None):
    """旧档可能只记录家具标签；仅使用快照能唯一解析的支撑点，不补写占座。"""
    seat = store.seats.get(actor)
    if seat:
        return seat.copy()
    if scene is None:
        from .room_world import snapshot
        scene = snapshot(store, store.rooms[store.occupants[actor]])
    loc = scene['actors'][actor]['location']
    if loc['kind'] == 'support':
        return dict(room_id=scene['room_id'], furniture_id=loc['furniture_id'], slot_id=loc['slot_id'])
    return {}


def exit_point(store, actor, seat):
    from .room_world import snapshot
    from .room_navigation import approaches, free
    scene = snapshot(store, store.rooms[seat['room_id']])
    item = scene['furniture'].get(seat['furniture_id'])
    if not item or actor not in scene['actors']:
        raise Rejected('INVALID_SLOT', '原座位已变化')
    pose = scene['actors'][actor]
    candidates = [p for p in approaches(item, scene['room_m']) if free(scene, p, actor)]
    if not candidates:
        raise Rejected('NO_EXIT', '座位周围没有起身空间')
    pos = min(candidates, key=lambda p: math.dist(p,pose['anchor'][:2]))
    return dict(room_id=seat['room_id'], label=item['label'], xy=list(pos), facing=list(pose['facing']))


def contacts(store, actor, rig):
    """从已提交的手持状态生成接触目标，不把画面上的物品写回库存。"""
    props, busy = [], set()
    for obj in getattr(store, 'objects', {}).values():
        loc = obj['location']
        if loc.get('state') == 'in_hand' and loc.get('holder') == actor:
            sides = list(loc.get('hands') or [])
            busy.update(sides)
            props.append(dict(kind=obj.get('template'), hands=sides, opened=bool(loc.get('open'))))
    for side, state in getattr(store,'hands',{}).get(actor,{}).items():
        if state.get('state') in ('bound','holding','held'):
            busy.add(side)
    spec = dict(rig, occupied=busy)
    targets = {k: world(spec,v) for k,v in joints(spec).items()
               if k in ('pelvis','chest','head','hair','left_knee','right_knee','left_ankle','right_ankle',
                        'left_toe','right_toe','left_palm','right_palm','left_shoulder','right_shoulder')}
    work = rig.get('work')
    return dict(points=targets, props=props, working=[side for side in ('left','right')
                if work and side not in busy])

def within_reach(store, actor, target):
    """旧位置保留标签语义。精确站位启用后，同标签仍须在一臂范围内。"""
    rid = store.occupants.get(actor)
    if not rid or store.occupants.get(target)!=rid or store.position_of(actor)!=store.position_of(target):
        return False
    if not {actor,target}.intersection(store.actor_poses):
        return True
    from .room_world import snapshot
    people = snapshot(store,store.rooms[rid])['actors']
    return math.dist(people[actor]['anchor'][:2],people[target]['anchor'][:2]) <= .20
