"""小屋地面导航。请求只含短距离的脚点轨迹，禁止通过终点跳过障碍物。"""
import math

from .room_space import ROOM_M, room_side
from .room_perspective import furniture_direction
from .room_world import RADIUS_M, snapshot, walkable

STEP = 1.5 / ROOM_M / 60


def free(scene, xy, actor='user'):
    side = scene.get('room_m', ROOM_M)
    companions = scene.get('companions',{}) if actor=='user' else {}
    def clear(p):
        return walkable(scene['furniture'], *p, room_m=side) and all(
            math.dist(p, row['anchor'][:2]) >= (RADIUS_M + row['radius_m']) / side - 1e-9
            for aid, row in scene['actors'].items() if aid != actor and aid not in companions)
    return clear(xy) and all(clear((xy[0]+dx,xy[1]+dy)) for dx,dy in companions.values())


def segment(scene, a, b, actor='user'):
    """用小于脚点半径八分之一的步距扫掠，路径规划与移动校验共用。"""
    n = max(1, math.ceil(math.dist(a, b) / STEP * scene.get('room_m', ROOM_M)/ROOM_M))
    return all(free(scene, (a[0]+(b[0]-a[0])*i/n, a[1]+(b[1]-a[1])*i/n), actor)
               for i in range(1, n+1))


def pair(value):
    return isinstance(value, (list, tuple)) and len(value) == 2 and all(
        type(x) in (int, float) and -1 <= x <= 1 for x in value)


def motion(store, request):
    """调用方持有房间锁。仅控制本人，不能通过移动自动离座或解除牵手。"""
    room = store.current_room()
    rid = room['id']
    if request.get('room_id') != rid or request.get('version') != 1:
        return dict(ok=False, toast='房间已变化')
    scene = snapshot(store, room)
    actor = scene['actors'].get('user')
    if not actor or actor['posture'] != 'stand' or scene['issues']:
        return dict(ok=False, toast='请先确认站立位置')
    if scene['party_blocked'] or any(store.hand_state(a,k)=='bound'
            for a in ['user',*scene['companions']] for k in ('left','right')):
        return dict(ok=False, toast='当前无法独自行走')
    pos = actor['anchor'][:2]
    start, path, facing = (request.get(k) for k in ('start','path','facing'))
    if not pair(start) or math.dist(start, pos) > 1e-6:
        return dict(ok=False, toast='位置已变化')
    if not pair(facing) or abs(math.hypot(*facing)-1) > 1e-5 or not isinstance(path, list) or len(path) > 32 or (not path and request.get('stop') is not True):
        return dict(ok=False)
    for p in path:
        if not pair(p) or math.dist(pos, p) > 1.5 / scene['room_m'] / 60 + 1e-7 or not segment(scene, pos, p):
            return dict(ok=False, toast='前方无法通行')
        pos = p
    import time
    label, beside = '房间中央', None
    fid = request.get('arrived')
    if fid is not None:
        item = scene['furniture'].get(fid) if isinstance(fid,str) else None
        if not item or not any(math.dist(pos, p)<1e-6 for p in approaches(item, scene['room_m'])):
            return dict(ok=False, toast='家具位置已变化')
        label = '门边' if item['kind']=='door' else item['label']
        if any(slot['type']=='seat' for slot in item['slots'].values()):
            beside = fid
        l,r,t,b = item['bounds']
        dx,dy = (l+r)/2-pos[0], (t+b)/2-pos[1]
        length = math.hypot(dx,dy)
        facing = [dx/length,dy/length]
    old = {key: getattr(store,key).copy() for key in ('positions','standing_at','seats','actor_poses',
                                                        'listening_doors','speaking_doors')}
    store._leave_seat('user')
    store._clear_door_focus('user')
    if beside:
        store.standing_at['user'] = beside
    store.positions['user'] = label
    store.actor_poses['user'] = dict(room_id=rid, label=label, xy=list(pos), facing=list(facing))
    for aid,(dx,dy) in scene['companions'].items():
        store._leave_seat(aid)
        store._clear_door_focus(aid)
        store.positions[aid]='房间中央'
        store.actor_poses[aid]=dict(room_id=rid,label='房间中央',xy=[pos[0]+dx,pos[1]+dy],facing=list(facing))
    now = time.monotonic()
    saved = request.get('stop') is True or now-getattr(store,'_last_walk_save',0) >= 2
    if saved:
        try:
            checkpoint(store)
            store._last_walk_save = now
        except (OSError,ValueError,TypeError):
            store.__dict__.update(old)
            return dict(ok=False, toast='位置保存失败，请刷新房间')
    return dict(ok=True, xy=pos, saved=saved)


def route(scene, start, goal, actor='user'):
    """八邻接 A*。首尾保留精确坐标，斜步不得从两个障碍间挤过。"""
    import heapq
    from functools import lru_cache
    if not free(scene, goal, actor):
        return []
    if segment(scene, start, goal, actor):
        return [goal]
    scale = 64

    def xy(node):
        return node[0]/scale, node[1]/scale

    @lru_cache(None)
    def open_cell(node):
        return free(scene, xy(node), actor)

    costs, parents, heap = {}, {}, []
    x, y = (round(a*scale) for a in start)
    for i in range(x-1,x+2):
        for j in range(y-1,y+2):
            cell = i,j
            if open_cell(cell) and segment(scene, start, xy(cell), actor):
                cost = math.dist(start, xy(cell))
                parents[cell] = None
                costs[cell] = cost
                heapq.heappush(heap, (cost+math.dist(xy(cell),goal), cost, cell))
    while heap:
        _, cost, node = heapq.heappop(heap)
        if cost != costs[node]:
            continue
        here = xy(node)
        if math.dist(here, goal) <= 2/scale and segment(scene, here, goal, actor):
            path = [goal]
            while node is not None:
                path.append(xy(node))
                node = parents[node]
            # 从当前点看向尽量远的拐点，避免在空地来回折线。
            result, current = [], start
            while path:
                k = next(i for i,p in enumerate(path) if segment(scene,current,p,actor))
                current = path[k]
                result.append(current)
                path = path[:k]
            return result
        x, y = node
        for dx,dy in ((0,1),(0,-1),(1,0),(-1,0),(1,1),(-1,-1),(-1,1),(1,-1)):
            nxt = x+dx, y+dy
            new = cost + math.hypot(dx,dy)/scale
            if new >= costs.get(nxt, math.inf) or not open_cell(nxt):
                continue
            if dx and dy and not (open_cell((x+dx,y)) and open_cell((x,y+dy))):
                continue
            if not segment(scene, here, xy(nxt), actor):
                continue
            costs[nxt], parents[nxt] = new, node
            heapq.heappush(heap,(new+math.dist(xy(nxt),goal),new,nxt))
    return []


def approaches(item, room_m=ROOM_M):
    """从家具四边给出可站立的接近点，优先使用正面。"""
    l,r,t,b = item['bounds']
    gap = (RADIUS_M + .012*ROOM_M)/room_m
    fx,fy = item['facing']
    for u,v in ((fx,fy),(fy,-fx),(-fy,fx),(-fx,-fy)):
        for d in (0, .32, -.32, .44, -.44):
            yield ((l+r)/2 + u*((r-l)/2+gap) + v*d*(r-l),
                   (t+b)/2 + v*((b-t)/2+gap) + u*d*(b-t))

    # 狭窄家具正面的第一排可能已被呼唤者占满。补充一臂内的侧向站位，
    # 同样用于到达校验与读档，不能只给画面一个任意的家具标签。
    if item['kind'] in ('door','wardrobe','desk','cabinet','bookshelf'):
        for depth in (.12,.17,.21):
            for side in (0,.045,-.045,.085,-.085,.145,-.145):
                yield ((l+r)/2 + fx*((r-l)/2+depth) + fy*side,
                       (t+b)/2 + fy*((b-t)/2+depth) - fx*side)

        # 两侧被桌柜夹住时保留前角的斜向交谈点，仍须通过碰撞、距离和预占校验。
        for sign in (-1,1):
            yield ((l+r)/2 + fx*((r-l)/2+.065) + fy*sign*((r-l)/2+.065),
                   (t+b)/2 + fy*((b-t)/2+.065) - fx*sign*((b-t)/2+.065))

        if item['kind']=='wardrobe':
            for side,depth in ((.19,.19),(-.19,.19)):
                yield ((l+r)/2 + fx*((r-l)/2+depth) + fy*side,
                       (t+b)/2 + fy*((b-t)/2+depth) - fx*side)

    if item['kind'] in ('window','board','wall'):
        for extra in (.09,.16,.22):
            for d in (0,.38,-.38):
                yield ((l+r)/2 + fx*((r-l)/2+gap+extra) + fy*d*(r-l),
                       (t+b)/2 + fy*((b-t)/2+gap+extra) + fx*d*(b-t))


def plan(store, request):
    scene = snapshot(store, store.current_room())
    user = scene['actors'].get('user')
    if (not user or scene['issues'] or user['posture'] != 'stand'
            or request.get('room_id') != scene['room_id'] or request.get('version') != 1):
        return dict(ok=False, toast='请先确认站立位置')
    if scene['party_blocked'] or (scene['companions'] and request.get('slot_id')):
        return dict(ok=False,toast='牵手时请先一起停在空地')
    start = user['anchor'][:2]
    fid = request.get('furniture_id')
    target = request.get('near_actor')
    if target is not None:
        person = scene['actors'].get(target) if isinstance(target,str) else None
        if not person or target=='user':
            return dict(ok=False, toast='对方不在这里')
        x,y=person['anchor'][:2]
        label=person['position']
        fid=next((key for key,obj in scene['furniture'].items() if obj['label']==label or
                  (label=='门边' and obj['kind']=='door')),None)
        candidates = approaches(scene['furniture'][fid], scene['room_m']) if fid else (
            (x+.13*math.sin(i*math.pi/8),y+.13*math.cos(i*math.pi/8)) for i in range(16))
        goals=sorted((p for p in candidates if math.dist(p,(x,y))<=.195),key=lambda p:math.dist(start,p))
    elif fid is not None:
        item = scene['furniture'].get(fid) if isinstance(fid,str) else None
        if not item:
            return dict(ok=False, toast='家具已变化')
        # 转向后接近点的枚举顺序会改变，已在可用接近点时保留原脚点。
        goals = list(approaches(item, scene['room_m']))
        if any(math.dist(start, p) < 1e-6 for p in goals):
            goals = [start]
    else:
        goal = request.get('goal')
        if not pair(goal):
            return dict(ok=False, toast='请选择房间内的地面')
        goals = [goal]
    for goal in goals:
        path = route(scene, start, goal)
        if path:
            result = dict(ok=True, path=path, start=start, furniture_id=fid)
            if request.get('slot_id'):
                from .room_support import reserve, Rejected
                try:
                    result['claim'] = reserve(store,'user',scene['room_id'],fid,request['slot_id'],
                                              request.get('posture','sit'))
                except Rejected as exc:
                    return dict(ok=False, toast=str(exc))
            return result
    return dict(ok=False, toast='这里无法到达，请选择附近的空地')


def saved_poses(store, records):
    """旧版无此字段。只接受房间、位置标签、坐标和朝向仍匹配的自由站姿。"""
    result = {}
    if not isinstance(records,dict):
        return result
    for aid, pose in records.items():
        if not isinstance(pose,dict) or aid not in store.occupants or aid in store.seats:
            continue
        side = room_side(store.rooms[store.occupants[aid]].get('layout'))
        gap = RADIUS_M / side
        xy, facing = pose.get('xy'), pose.get('facing')
        if (pose.get('room_id') != store.occupants[aid] or pose.get('label') != store.position_of(aid)
                or not pair(xy) or not pair(facing) or abs(math.hypot(*facing)-1)>1e-5
                or any(not gap <= n <= 1-gap for n in xy)):
            continue
        from .comm_visuals import _items, _bounds
        from .room_space import blocks_floor
        items = _items(store.rooms[pose['room_id']])
        if any(math.hypot(max(l-xy[0],0,xy[0]-r),max(t-xy[1],0,xy[1]-b)) < gap-1e-9
               for it in items if blocks_floor(it) for l,r,t,b in [_bounds(it)]):
            continue
        if pose['label'] != '房间中央' and not any(
                (it['label'] == pose['label'] or (it['kind']=='door' and pose['label']=='门边'))
                and any(math.dist(xy, p)<1e-6 for p in approaches(
                    dict(bounds=_bounds(it), kind=it['kind'], facing=furniture_direction(it)),side))
                for it in items):
            continue
        result[aid] = dict(room_id=pose['room_id'], label=pose['label'], xy=list(xy), facing=list(facing))
    return result


def checkpoint(store):
    """仅在停步或低频检查点落盘，拒绝覆盖其他页面已提交的事务。"""
    import json
    from pathlib import Path
    path = Path(store.path)
    if path.exists():
        disk = json.loads(path.read_bytes())
        if disk.get('action_revision', 0) != store.action_revision:
            raise OSError('房间已更新')
    store.save()
