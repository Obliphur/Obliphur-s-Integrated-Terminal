"""同房呼唤：只把明确的请求解释为走近，站位和朝向在本地求解。"""
import math
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .room_plans import Task

from .room_actions import Rejected
from .room_navigation import approaches, free, route


def addressed(text, named, occupants, names):
    """仅匹配完整称呼和祈使句；不把转述、否定、条件句或单纯提及当作指令。"""
    from .comm_room import summon_names
    raw = str(text).strip().casefold().rstrip('！!。~～？?，, ')
    if not raw:
        return [], False
    eligible = [a for a in occupants if a in named]
    if named:
        if len(eligible) != len(named):
            return [], False
        for aid in named:
            name = next((x for x in sorted(summon_names(aid,names),key=len,reverse=True)
                         if raw.startswith(x)), None)
            if not name:
                return [], False
            raw = raw[len(name):].lstrip(' ,，、！!：:')
            if aid != named[-1]:
                raw = raw.removeprefix('和').lstrip()
        if not raw:
            return eligible, False
    elif raw.startswith(('大家','你们')):
        eligible = list(occupants)
    elif len(occupants)==1:
        eligible = list(occupants)
    else:
        return [], False
    command = re.fullmatch(r'(?:大家|你们|你)?[，, ]*(?:请|能不能|麻烦)?(?:都|一起)?'
                           r'(?:过来|到我身边来?|来我这(?:里|边)?|靠近我)(?:一下|一点)?(?:吧|呀|啦|好吗|可以吗)?',raw)
    return (eligible, True) if command else ([], False)


@dataclass
class Call:
    target: tuple = ()
    label: str = ''
    seat: dict | None = None
    reader: 'Task | None' = None
    until: float = 0.
    redirects: int = 0
    interaction: int = 0


def facing(pos, target, fallback):
    d = math.dist(pos,target)
    return [(y-x)/d for x,y in zip(pos,target)] if d>1e-7 else fallback


def conversation_path(scene, actor, start, reserved):
    """优先用户正前及两侧；家具旁只选可持久化的真实接近点。"""
    user = scene['actors']['user']
    center = user['anchor'][:2]
    label = user['position']
    fx,fy = user['facing']
    fid = next((k for k,it in scene['furniture'].items() if it['label']==label or
                (label=='门边' and it['kind']=='door')), '')
    if fid:
        points = list(approaches(scene['furniture'][fid],scene['room_m']))
    else:
        points = [(center[0]+r*math.cos(i*math.pi/8),center[1]+r*math.sin(i*math.pi/8))
                  for i in range(16) for r in (.155,.185,.12)]
        if label=='房间中央' and math.dist(start,center)>=.125:
            points.append(start)
    available = []
    for p in points:
        d = math.dist(p,center)
        if not .092<=d<=.195 or not free(scene,p,actor):
            continue
        if any(math.dist(q,p)<.105 for q in reserved):
            continue
        front = ((p[0]-center[0])*fx+(p[1]-center[1])*fy)/d
        spacing = min((math.dist(q,p) for q in reserved), default=.17)
        score = abs(d-.155)*3 + .15*(1-front) + .15*math.dist(start,p) + max(0,.17-spacing)*2
        if math.dist(p,start)<1e-6:
            score -= .5
        available.append((score,p))
    for _,p in sorted(available,key=lambda v:v[0])[:5]:
        path = route(scene,start,p,actor)
        if path:
            return fid, path
    raise Rejected('NO_PATH','你身边没有可达的交谈位置')
