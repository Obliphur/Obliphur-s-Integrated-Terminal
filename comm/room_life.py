"""眼前人物的空闲活动。候选不写存档；到达以后才计时，实物操作仍经原事务。"""
import math
from dataclasses import dataclass

from .comm_visuals import _items
from .room_objects import menu, piano_bench, _settings, _find
from .room_rig import frame
from .room_world import snapshot


@dataclass
class Pastime:
    kind: str
    fid: str = ''
    slot: str = ''
    item: str = ''
    shelf: str = ''
    section: str = ''
    origin: dict | None = None
    interaction: int = 0
    due: float = 0.
    resume: float = 0.
    left: float = 0.

    def label(self,phase):
        if self.resume:
            return '抬头倾听'
        if self.kind=='tidy':
            return '整理书籍中'
        if phase!='pastime':
            return {'piano':'走向钢琴','rest':'寻找座位','window':'走向窗户'}[self.kind]
        return {'piano':'弹琴中','rest':'闭目养神','window':'看窗外','listen':'听琴中'}[self.kind]

    def pause(self,now):
        if not self.resume:
            self.left = max(0.,self.due-now)
        self.resume = now+8


DURATION = {'piano':150,'window':60,'rest':120,'listen':50}


def open_shelf(store,rid,fid,sid):
    it = _find(store.rooms[rid],fid)
    slot = next((p for p in (it or {}).get('slots',[]) if p['id']==sid and p['type']=='contain'),None)
    if not slot or it['kind']!='bookshelf' or not _settings(store,rid,fid,sid).get('open',True):
        return False
    used = sum(loc.get('room_id')==rid and loc.get('furniture_id')==fid and loc.get('slot_id')==sid
               for loc in (o['location'] for o in store.objects.values()))
    return used<slot['capacity']


def choices(plans,actor,rid,schedule,phase,lit):
    s = plans.store
    room = s.rooms[rid]
    scene = snapshot(s,room)
    if scene['issues'] or scene['actors'][actor]['posture']!='stand':
        return
    others = [t for t in plans.tasks.values() if t.room==rid]
    # 听琴者留在原地，不占琴凳。只响应已经落座的演奏者。
    for t in others:
        if (t.life and t.life.kind=='piano' and t.phase=='pastime' and not t.life.resume
                and t.actor in scene['actors'] and scene['actors'][t.actor]['posture']=='sit'
                and (scene['actors'][t.actor].get('work') or {}).get('kind')=='piano'):
            yield Pastime('listen',item=t.actor)
            break
    rows = menu(s,actor,rid,{})['furniture']
    if lit:
        # 只整理自己摊在桌面上的合拢书本；不碰他人的、容器中的或随身的物品。
        desks = {f['id'] for f in rows if f['kind'] in ('desk','table')}
        dest = next(((f['id'],p['id']) for f in rows if f['kind']=='bookshelf'
                     for p in f['slots'] if p['type']=='contain' and p['open'] and not p['full']),None)
        if dest:
            for key,obj in s.objects.items():
                loc = obj['location']
                if (obj.get('owner')==actor and obj.get('template')=='book' and not loc.get('open')
                        and loc.get('state')=='supported' and loc.get('room_id')==rid
                        and loc.get('furniture_id') in desks and not loc.get('container_id')):
                    yield Pastime('tidy',loc['furniture_id'],item=key,shelf=dest[0],section=dest[1],origin=loc.copy())
                    break
        yield Pastime('read')
    items = _items(room)
    benches = {bench['id'] for it in items if it['kind']=='piano' and (bench:=piano_bench(room,it))}
    seats = []
    for row in rows:
        fid = row['id']
        f = scene['furniture'][fid]
        for slot in row['slots']:
            if (slot['type']!='seat' or slot['busy'] or 'sit' not in f['poses']
                    or slot['id'] not in f['slots']):
                continue
            sid = slot['id']
            xy = f['slots'][sid]['xy']
            if any(math.dist(xy,p['anchor'][:2])<.08 for a,p in scene['actors'].items() if a!=actor):
                continue
            if fid in benches or f['kind']=='piano':
                if schedule=='rest' or phase=='night' or not lit:
                    continue
                item = next(it for it in items if it['id']==fid)
                rig = frame(item,'sit',(*xy,item['kind']),items,room_m=scene['room_m'])
                if rig.get('work',{}).get('kind')=='piano':
                    yield Pastime('piano',fid,sid)
            elif f['kind'] in ('chair','sofa','bed') and '琴凳' not in f['label']:
                seats.append((f['kind'],Pastime('rest',fid,sid)))
    if schedule!='rest' and phase!='night':
        for fid,f in scene['furniture'].items():
            if f['kind']=='window' and not any(t.fid==fid for t in others):
                yield Pastime('window',fid)
    for _,choice in sorted(seats,key=lambda pair:('sofa','chair','bed').index(pair[0])):
        yield choice
