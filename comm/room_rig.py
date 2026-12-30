"""立牌骨架协议：局部轴为角色左、前、上（米）；世界平面归一化，高度用米。"""
import math

from .room_perspective import ROOM_M, furniture_direction
from .room_space import spatial_item, surface


def frame(item, pose, point, items=(), *, room_m=ROOM_M):
    """以事务分配的座位为原点，不用家具中心覆盖多人座偏移。"""
    item = spatial_item(item or {})
    x, y, kind = point
    standing = pose == 'stand' or kind == 'standing'
    facing = furniture_direction(item) if item else (0, 1)
    if item and (standing or item.get('kind') == 'piano'):
        facing = tuple(-v for v in facing)
    height = 0. if standing else (.49 if item.get('kind') == 'piano' else surface(item))
    support = 'feet' if standing else 'back' if pose == 'lie' else 'pelvis'
    result = dict(pose='stand' if standing else pose, facing=facing, anchor=(x, y, height), support=support)
    if room_m != ROOM_M:
        result['room_m'] = room_m
    if pose == 'lie' and item.get('kind') == 'bed' and not item.get('space'):
        result['pillow'] = True
    if pose != 'sit' or standing:
        return result
    # 只有在键盘或桌面前且手能触及时才建立手部约束。距离按世界轴占地计算。
    fx, fy = facing
    for obj in items:
        if obj.get('kind') not in ('piano', 'desk') or (obj is item and kind != 'piano'):
            continue
        if furniture_direction(obj) != (-fx, -fy):
            continue
        dx, dy = obj['x']-x, obj['y']-y
        span = abs(fy)*obj['w'] + abs(fx)*obj['h']
        side = dx*fy-dy*fx
        reach = (dx*fx+dy*fy-(abs(fx)*obj['w']+abs(fy)*obj['h'])/2)*room_m
        if not (.18 <= reach <= .55 and abs(side)+.025 < span/2):
            continue
        piano = obj['kind'] == 'piano'
        if piano and '琴凳' not in str(item.get('label','')) and kind != 'piano':
            continue
        result['work'] = dict(kind=obj['kind'], furniture_id=obj.get('id'), reach=reach+.06, z=.79 if piano else surface(obj))
        break
    return result


def world(rig, local):
    left, forward, up = local
    x, y, z = rig['anchor']
    fx, fy = rig['facing']
    side = rig.get('room_m', ROOM_M)
    return (x+(fy*left+fx*forward)/side, y+(-fx*left+fy*forward)/side, z+up)


def spine_angle(pose):
    return math.radians({'lean':20, 'recline':53, 'lie':90}.get(pose, 0))


def joints(spec):
    """主接触点恒为 (0,0,0)。衣着和朝向均不改变承重位置。"""
    pose = spec['pose']
    stand, flat = pose == 'stand', pose == 'lie'
    extended = pose in ('lie','recline')
    z = spec.get('anchor', (0, 0, .49))[2] if not stand else 0.
    tilt = spine_angle(pose)
    s, c = math.sin(tilt), math.cos(tilt)
    hip = .94 if stand else .145 if flat else .104

    def spine(h, side=0., forward=0.):
        return (side, forward*c-h*s, hip+h*c+forward*s)

    bones = dict(contact=(0.,0.,0.), pelvis=spine(.035), chest=spine(.30),
                 collar=spine(.505), neck=spine(.617), head=spine(.814),
                 crown=spine(.893, forward=-.015), hair=spine(.816, forward=-.067))
    # 标准床枕面高于被面 7 厘米，后脑和颈部随枕头抬起，骨盆不移动。
    if flat and spec.get('pillow'):
        for key in ('head','hair','crown','neck'):
            a,b,h = bones[key]
            bones[key] = (a,b,h+(.04 if key == 'neck' else .092))
    for sign, side in ((-1, 'right'), (1, 'left')):
        work = spec.get('work') if pose == 'sit' else None
        holding = side in spec.get('occupied', ())
        knee = (sign*.11, .03 if stand else .413, hip-.44 if stand else hip+.012)
        # 站立时小腿从膝盖向下延伸，不使用坐姿防悬脚的高凳限幅。
        ankle_z = .098 if stand else hip if extended else max(.098-z, hip-.54)
        ankle = (sign*.112, .015 if stand else (.85 if extended else .395), ankle_z)
        toe = (ankle[0], ankle[1]+(.06 if extended else .155), ankle[2]+(.18 if extended else -.038))
        elbow = spine(.222, sign*.238, .034)
        wrist = spine(-.04, sign*.227, .14) if stand else spine(.115,sign*.155,.305)
        if flat:
            wrist = spine(-.061,sign*.227,.088)
        if work and not holding:
            h = work['z']-z
            palm = (sign*.15, work['reach'], h+.036)
            wrist = (sign*.17, work['reach']-.085, h+.057)
            elbow = (sign*.24, .085, hip+.195)
        else:
            if holding or spec.get('piano') and not work:
                elbow = spine(.244,sign*.24,.085)
                wrist = spine(.315,sign*.153,.36)
            length = math.dist(wrist, elbow)
            palm = tuple(w+.09*(w-e)/length for w,e in zip(wrist, elbow))
        for key, value in dict(root=spine(0, sign*.098), knee=knee, ankle=ankle, toe=toe,
                               ear=spine(.829, sign*.139, .123 if flat and spec.get('pillow') else .031), shoulder=spine(.51, sign*.206),
                               elbow=elbow, wrist=wrist, palm=palm).items():
            bones[side+'_'+key] = value
    return bones
