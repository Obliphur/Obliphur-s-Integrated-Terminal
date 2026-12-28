"""小屋只读空间协议。只从已提交状态派生，不写入存档或代替物品事务。"""
from collections import Counter
import hashlib
import json
import math

from .comm_visuals import (_bounds, _item_anchor, _items, _location, actor_positions,
                           map_anchor, standee_pose)
from .room_objects import operations, piano_bench, point
from .room_perspective import furniture_direction
from .room_rig import frame
from .room_support import contacts
from .room_space import poses
from .room_space import ISO, ROOM_M, room_side, blocks_floor, height, surface

VERSION = 1
RADIUS_M = .04 * ROOM_M


def project(x, y, z=0.):
    """默认剖面坐标，z 是物理高度；旧立牌的美术偏移另由 map_anchor 处理。"""
    return (ISO['ox'] + ISO['hw']*(x-y),
            ISO['oy'] + ISO['hh']*(x+y) - ISO['pixelsPerMetre']*z)


def unproject(sx, sy, z=0.):
    u = (sx-ISO['ox']) / ISO['hw']
    v = (sy-ISO['oy']+ISO['pixelsPerMetre']*z) / ISO['hh']
    return (u+v)/2, (v-u)/2, z


def walkable(furniture, x, y, radius_m=RADIUS_M, *, room_m=ROOM_M):
    """圆盘与家具平面占地的静态查询，座位落点不走此判定。"""
    r = radius_m / room_m
    if not (0 < r <= .5 and r <= x <= 1-r and r <= y <= 1-r):
        return False
    for row in furniture.values():
        if row['collision']:
            l, right, t, b = row['bounds']
            if math.hypot(max(l-x, 0, x-right), max(t-y, 0, y-b)) < r-1e-9:
                return False
    return True


def _geometry(room, items, issues):
    counts = Counter(it.get('id') for it in items)
    result = {}
    labels = Counter(it.get('label') for it in items)
    for it in items:
        fid = it.get('id')
        if not fid or counts[fid] != 1:
            issues.append(dict(code='invalid_furniture_id', label=it.get('label')))
            continue
        if labels[it.get('label')] > 1:
            issues.append(dict(code='ambiguous_label', label=it.get('label')))
        slots = {}
        piano = it['kind'] == 'piano'
        for slot in operations(it).get('slots', []):
            sid, typ = slot['id'], slot['type']
            if piano and typ == 'seat':
                if piano_bench(room, it):
                    continue
                xy = _item_anchor(room, it['label'])[:2]
            else:
                xy = point(it, sid)
            slots[sid] = dict(type=typ, xy=xy, capacity=slot.get('capacity', 1))
        result[fid] = dict(poses=list(poses(it)), kind=it['kind'], label=it['label'], bounds=_bounds(it),
                           height_m=height(it), surface_m=surface(it), collision=blocks_floor(it),
                           facing=furniture_direction(it), slots=slots)
    return result


def snapshot(store, room, *, activities=None, modes=None):
    """预检和渲染共用的投影。旧标签只生成候选，不擅自占用新座位。"""
    from .comm_snapshot import visual_room
    room = visual_room(store, room)
    side = room_side(room.get('layout'))
    rid = room['id']
    labels = {a: store.position_of(a) for a in store.occupants_in(rid)}
    points = actor_positions(room, labels)
    items = _items(room)
    issues, actors, used = [], {}, set()
    furniture = _geometry(room, items, issues)
    # 已提交的座位优先于同名的旧标签。
    assigned = getattr(store, 'seats', {})
    for aid in sorted(labels, key=lambda a: (a not in assigned, a)):
        label = labels[aid]
        item = _location(items, label)
        p = points[aid]
        seat = assigned.get(aid)
        mode = (seat or {}).get('posture') or (modes or {}).get(aid, 'auto')
        pose = standee_pose(item, p[2], mode)
        rig = frame(item, pose, p, items, room_m=side)
        floor = room['_visual'].get('floor', {}).get(aid)
        if floor and p[2] == 'standing':
            rig['facing'] = tuple(floor['facing'])
        loc = dict(kind='floor', x=p[0], y=p[1])
        if seat or pose != 'stand':
            fid = seat.get('furniture_id') if seat else (item or {}).get('id')
            slots = furniture.get(fid, {}).get('slots', {})
            candidates = [key for key, slot in slots.items() if slot['type'] == 'seat'
                          and math.dist(slot['xy'], p[:2]) < 1e-6]
            # 旧床的枕侧偏移由旧落点派生，不把床心强写回存档。
            offset = None
            if not candidates and not seat and p[2] == 'bed' and not item.get('slots'):
                beds = [key for key, slot in slots.items() if slot['type'] == 'seat']
                if len(beds) == 1:
                    x, y = slots[beds[0]]['xy']
                    offset = (p[0]-x, p[1]-y)
                    candidates = beds
            sid = seat.get('slot_id') if seat else next(iter(candidates), None)
            if (pose == 'stand' or len(candidates) != 1 or sid not in candidates
                    or (seat and (seat.get('room_id') != rid or aid not in room['_visual']['seats']))
                    or (fid, sid) in used):
                issues.append(dict(actor_id=aid, code='unresolved_support'))
                loc = dict(kind='legacy', label=label)
            else:
                used.add((fid, sid))
                loc = dict(kind='support', furniture_id=fid, slot_id=sid)
                if offset:
                    loc['offset'] = offset
        elif not walkable(furniture, *p[:2], room_m=side):
            issues.append(dict(actor_id=aid, code='blocked_floor'))
        if not item and label != '房间中央':
            issues.append(dict(actor_id=aid, code='unknown_label'))
        touch = contacts(store, aid, rig) if pose != 'stand' or room['_visual'].get('held', {}).get(aid) else None
        actors[aid] = dict(contacts=touch, location=loc, position=label, anchor=rig['anchor'],
                           facing=rig['facing'], look=dict(yaw=0, pitch=0),
                           posture=rig['pose'], contact=rig['support'], work=rig.get('work'),
                           activity=(activities or {}).get(aid, ''), radius_m=RADIUS_M,
                           map_kind=p[2], map_anchor=map_anchor(p, item))
    # 只跟随已建立的牵手关系，不把同位置或口头跟随推断为牵手。
    links = {(a,b) for a,sides in getattr(store,'holding',{}).items() for side,b in sides.items()
             if a in actors and b in actors and b and
             getattr(store,'hands',{}).get(b,{}).get(side,{}).get('link')==a}
    party = {'user'} if 'user' in actors else set()
    while True:
        members = party | {k for a,b in links if a in party or b in party for k in (a,b)}
        if members == party:
            break
        party = members
    offsets = {a:[v-u for u,v in zip(actors['user']['anchor'][:2],actors[a]['anchor'][:2])]
               for a in party if a!='user'}
    blocked = any(actors[a]['posture']!='stand' for a in party) or any(
        math.dist(actors[a]['anchor'][:2],actors[b]['anchor'][:2])>.24
        for a,b in links if a in party)
    scene = dict(version=VERSION, room_id=rid, room_m=side, furniture=furniture,
                 companions=offsets, party_blocked=blocked,
                 actors=actors, issues=issues)
    # 内容修订号只用于比较快照，命令顺序由每个控制会话的序号保证。
    raw = json.dumps(scene, sort_keys=True, ensure_ascii=False, allow_nan=False)
    scene['revision'] = hashlib.sha256(raw.encode()).hexdigest()[:24]
    return scene


def preflight(store):
    """仅返回可迁移的候选和冲突。放弃候选即可回退到原标签和座位。"""
    return {rid: snapshot(store, room) for rid, room in store.rooms.items()}


def valid_intent(scene, command, actor_id, last_seq):
    """仅校验空间意图的版本、顺序、目标。执行时仍须校验权限、路径及事务。"""
    if not isinstance(command, dict) or actor_id not in scene['actors']:
        return False
    seq = command.get('seq')
    if (type(command.get('version')) is not int or type(seq) is not int or not last_seq < seq <= 2**53-1
            or command.get('actor_id') != actor_id
            or any(command.get(k) != scene[k] for k in ('version', 'room_id', 'revision'))):
        return False
    action = command.get('action')
    if action == 'stop':
        return True
    if scene['issues']:
        return False
    if action == 'move':
        xy = command.get('x'), command.get('y')
        return all(type(n) in (int, float) and 0 <= n <= 1 for n in xy) and walkable(scene['furniture'], *xy, room_m=scene['room_m'])
    if action == 'approach':
        fid, sid = command.get('furniture_id'), command.get('slot_id')
        return (isinstance(fid, str) and fid in scene['furniture']
                and (sid is None or isinstance(sid, str) and sid in scene['furniture'][fid]['slots']))
    return False
