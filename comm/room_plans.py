"""同房人物的本地行动。路线可丢弃，持物、书签和入座分别以事务回执为准。"""
import math
from dataclasses import dataclass, field

from .room_actions import Rejected
from .room_navigation import approaches, route, segment, checkpoint
from .room_objects import _find, _settings
from .room_support import active, complete, geometry, release, reserve
from .room_world import snapshot


def shelf_books(store, rid):
    """只展示本房间已开放书架里的书，不从箱子、私人随身物或关闭分区取物。"""
    for key, obj in store.objects.items():
        loc = obj['location']
        if (obj.get('template') != 'book' or loc.get('state') not in ('contained','supported')
                or loc.get('room_id') != rid or loc.get('container_id')):
            continue
        fid, sid = loc.get('furniture_id'), loc.get('slot_id')
        item = _find(store.rooms[rid], fid)
        if (item and item['kind'] == 'bookshelf' and _settings(store,rid,fid,sid).get('open',True)
                and any(s['id']==sid and s['type'] in ('contain','support') for s in item.get('slots',[]))):
            yield key, fid


def reading_choices(store, rid, furniture):
    seats = [(f,slot) for f in furniture if f['kind'] not in ('bed','piano') and '琴凳' not in f['label']
             for slot in f['slots'] if slot['type']=='seat' and not slot['busy']]
    seats.sort(key=lambda row: row[0]['kind'] != 'chair')
    if seats:
        for key, _ in shelf_books(store, rid):
            for f,slot in seats[:4]:
                yield dict(action='read_at',item_id=key,furniture_id=f['id'],slot_id=slot['id'])


@dataclass
class Task:
    actor: str
    room: str
    layout: tuple
    fid: str
    seat: str = ''
    book: str = ''
    token: str = ''
    phase: str = 'walk'
    path: list = field(default_factory=list)
    retries: int = 0
    wait: float = 0.
    last: tuple = ()


class LocalPlans:
    """由页面定时推进。后台停顿不补算，处理多人时每一步读取前一人的新落点。"""
    def __init__(self, store):
        self.store = store
        self.tasks = {}
        self.serial = 0

    def cancel(self, actor):
        task = self.tasks.pop(actor,None)
        if task and task.token:
            release(self.store, actor, task.token)

    def begin(self, actor, intent):
        s = self.store
        rid = s.current_room_id()
        if (actor=='user' or s.occupants.get(actor)!=rid or actor in self.tasks
                or s.migration_report['conflicts'] or (actor in s.reading_plans and intent.get('action')!='finish_seat')):
            raise Rejected('BUSY','人物不在本房间或已有行动')
        if intent.get('expected_revision',s.action_revision)!=s.action_revision:
            raise Rejected('STALE_STATE','房间已变化，请重新选择')
        if any(s.hand_state(actor,k) in ('bound','held','holding') for k in ('left','right')):
            raise Rejected('BUSY','当前无法独自行走')
        if intent.get('action')=='finish_seat':
            pending=s.reading_plans.get(actor,{})
            if pending.get('room_id')!=rid or pending.get('item_id')!=intent.get('item_id'):
                raise Rejected('NO_PLAN','原入座计划已变化')
            intent=dict(pending,action='seat_at')
        fid = intent.get('furniture_id')
        item = _find(s.rooms[rid],fid)
        if not item or intent.get('action') not in ('walk','read_at','seat_at'):
            raise Rejected('INVALID_ACTION','目标不可用')
        t = Task(actor,rid,geometry(s.rooms[rid]),fid)
        if intent['action']=='read_at':
            t.book = intent.get('item_id')
            t.fid = dict(shelf_books(s,rid)).get(t.book)
            if not t.fid or not any(s.hand_state(actor,k)=='free' for k in ('left','right')):
                raise Rejected('ITEM_UNREACHABLE','没有可取的书或没有空手')
        if intent['action']!='walk':
            t.seat = fid
            t.token = reserve(s,actor,rid,fid,intent.get('slot_id'),intent.get('posture') or 'sit')
        try:
            if actor in s.seats:
                self._action(t,'stand')
            scene = snapshot(s,s.current_room())
            if scene['actors'][actor]['posture']!='stand' or scene['issues']:
                raise Rejected('NO_PATH','需要先确认站立位置')
            self._route(t,scene)
            self.tasks[actor] = t
        except Exception:
            release(s,actor,t.token)
            raise

    def _route(self,t,scene):
        pos = scene['actors'][t.actor]['anchor'][:2]
        t.last = tuple(pos)
        for p in approaches(scene['furniture'][t.fid]):
            path = route(scene,pos,p,t.actor)
            if path:
                t.path = path
                return
        raise Rejected('NO_PATH','没有可达的靠近点')

    def _action(self,t,action,**kw):
        receipt = self.store.object_action(t.room,t.actor,dict(action=action,**kw),new_turn=True)
        if not receipt['ok']:
            raise Rejected(receipt['code'],receipt['message'])

    def _advance(self,t,dt):
        s,a = self.store,t.actor
        if (s.current_room_id()!=t.room or s.occupants.get(a)!=t.room
                or geometry(s.rooms[t.room])!=t.layout or s.migration_report['conflicts']):
            raise Rejected('STALE_STATE','人物或家具已移动')
        if t.token and active(s).get(a,{}).get('token')!=t.token:
            raise Rejected('FULL','座位预占已失效')
        if any(s.hand_state(a,k) in ('holding','held','bound') for k in ('left','right')):
            raise Rejected('BUSY','已停止独自行走')
        if t.wait>0:
            t.wait-=dt
            return None
        if t.phase=='read':
            if s.seats.get(a,{}).get('furniture_id')!=t.seat:
                raise Rejected('STALE_STATE','已离开座位')
            page = s.objects.get(t.book,{}).get('bookmarks',{}).get(a,1)
            self._action(t,'read',item_id=t.book,page=page)
            return 'done'
        scene = snapshot(s,s.current_room())
        row = scene['actors'][a]
        pos = row['anchor'][:2]
        if row['posture']!='stand' or math.dist(pos,t.last)>1e-6:
            raise Rejected('STALE_STATE','位置发生变化')
        if t.book and t.fid==t.seat:
            obj = s.objects.get(t.book,{}).get('location',{})
            if obj.get('state')!='in_hand' or obj.get('holder')!=a:
                raise Rejected('ITEM_UNREACHABLE','手中物品已变化')
        if t.phase=='contact':
            if t.book and t.fid!=t.seat:
                if dict(shelf_books(s,t.room)).get(t.book)!=t.fid:
                    raise Rejected('ITEM_UNREACHABLE','原书已经移走')
                self._action(t,'take',item_id=t.book)
                t.fid,t.phase,t.retries = t.seat,'walk',0
                self._route(t,scene)
                return 'refresh'
            if t.token:
                receipt=complete(s,a,t.token)
                if not receipt['ok']:
                    raise Rejected('FULL',receipt['message'])
                t.token=''
                if t.book:
                    t.phase,t.wait='read',.3
                    return 'refresh'
            return 'done'
        goal=t.path[0]
        length=math.dist(pos,goal)
        step=min(length,dt*1.25/scene['room_m'])
        facing=[(v-u)/length for u,v in zip(pos,goal)] if length else row['facing']
        end=[u+step*d for u,d in zip(pos,facing)]
        if not segment(scene,pos,end,a):
            t.retries+=1
            if t.retries>5:
                raise Rejected('NO_PATH','通道暂时被占用')
            t.wait=.15+.05*t.retries
            if t.retries>=2:
                try:
                    self._route(t,scene)
                except Rejected:
                    pass
            return None
        if step==length:
            t.path.pop(0)
        label='房间中央'
        if not t.path:
            item=scene['furniture'][t.fid]
            label='门边' if item['kind']=='door' else item['label']
            l,r,top,b=item['bounds']
            dx,dy=(l+r)/2-end[0],(top+b)/2-end[1]
            n=math.hypot(dx,dy)
            facing=[dx/n,dy/n]
            t.phase,t.wait='contact',.16
        old={k:getattr(s,k).copy() for k in ('positions','standing_at','actor_poses','listening_doors','speaking_doors')}
        s._clear_door_focus(a)
        s.standing_at.pop(a,None)
        s.positions[a]=label
        s.actor_poses[a]=dict(room_id=t.room,label=label,xy=end,facing=facing)
        t.last=tuple(end)
        if not t.path:
            if any(slot['type']=='seat' for slot in item['slots'].values()):
                s.standing_at[a]=t.fid
            try:
                checkpoint(s)
            except (OSError,ValueError,TypeError):
                s.__dict__.update(old)
                raise Rejected('SAVE_FAILED','无法保存人物位置')
            return 'refresh'
        return dict(xy=end,facing=facing)

    def tick(self,dt=.08):
        self.serial+=1
        moves, errors, refresh = {}, {}, False
        with self.store._lock:
            for actor,t in list(self.tasks.items()):
                try:
                    result=self._advance(t,min(.12,max(0.,dt)))
                    if isinstance(result,dict):
                        moves[actor]=result
                    elif result:
                        refresh=True
                        if result=='done':
                            self.cancel(actor)
                except Rejected as exc:
                    errors[actor]=str(exc)
                    self.cancel(actor)
                    refresh=True
        return dict(room_id=self.store.current_room_id(),seq=self.serial,moves=moves,errors=errors,refresh=refresh)
