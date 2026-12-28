"""同房人物的本地行动。路线可丢弃，持物、书签和入座分别以事务回执为准。"""
import math
import time
from dataclasses import dataclass, field

from .room_actions import Rejected
from .room_navigation import approaches, route, segment, checkpoint
from .room_objects import _find, _settings, menu, operations
from .room_time import phase_at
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


def reading_light(store, rid):
    room = store.rooms[rid]
    if phase_at() != 'night' or room.get('lamp_mode') in ('lamp','ceiling'):
        return True
    switches = store.switches.get(rid, {})
    return any(slot['type']=='switch' and switches.get(f['id'],{}).get(slot['id'])
               for f in room['layout']['items'] for slot in operations(f).get('slots',[]))


@dataclass
class Reading:
    # 临时意图，不是库存副本。中断时只丢弃后续步骤，不撤销真实动作。
    origin: dict
    seat_slot: str
    interaction: int
    pages_left: int
    page: int = 0
    due: float = 0.
    returning: bool = False
    resume_at: float = 0.
    remaining: float = 0.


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
    reading: Reading | None = None


class LocalPlans:
    """由页面定时推进。后台停顿不补算，处理多人时每一步读取前一人的新落点。"""
    def __init__(self, store, clock=time.monotonic):
        self.store = store
        self.clock = clock
        self.tasks = {}
        self.serial = 0

    def cancel(self, actor):
        task = self.tasks.pop(actor,None)
        if task and task.token:
            release(self.store, actor, task.token)

    def begin_idle_read(self, actor, schedule):
        """仅同房系统步进可创建连续阅读。模型或手动 read_at 仍停在翻开书处。"""
        s = self.store
        with s._lock:
            rid = s.current_room_id()
            if (schedule not in ('idle','rest') or actor=='user' or s.occupants.get(actor)!=rid
                    or actor in self.tasks or actor in s.seats or actor in active(s)
                    or s.pending_of(actor) or actor in s.following or actor in s.following.values()
                    or s.activities.get(actor,{}).get('until',0) > time.time()*1000
                    or s.migration_report['conflicts'] or not reading_light(s,rid)):
                return False
            states = [s.hand_state(actor,k) for k in ('left','right')]
            free = states.count('free')
            if not free or any(st not in ('free','used') for st in states):
                return False
            furniture = menu(s,actor,rid,{})['furniture']
            claimed = {t.book for t in self.tasks.values()}
            choice = None
            for goal in reading_choices(s,rid,furniture):
                key = goal['item_id']
                obj = s.objects[key]
                mark = obj.get('bookmarks',{}).get(actor,0)
                if key in claimed or (obj.get('hands')==2 and free<2) or mark >= (obj.get('pages') or 99999):
                    continue
                if choice is None or mark:
                    choice = goal
                if mark:
                    break
            if not choice:
                return False
            try:
                self.begin(actor,choice)
            except Rejected:
                return False
            t = self.tasks[actor]
            t.reading = Reading(s.objects[t.book]['location'].copy(), choice['slot_id'],
                                s.last_user_interact.get(actor,0), 3 if schedule=='rest' else 6)
            return True

    def begin(self, actor, intent):
        s = self.store
        rid = s.current_room_id()
        previous = self.tasks.get(actor)
        replace = previous and previous.reading and intent.get('action') in ('walk','seat_at')
        if (actor=='user' or s.occupants.get(actor)!=rid or (previous and not replace)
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
            if any(other.book==t.book for other in self.tasks.values()):
                raise Rejected('BUSY','已有其他人前往取这本书')
            t.fid = dict(shelf_books(s,rid)).get(t.book)
            if not t.fid or not any(s.hand_state(actor,k)=='free' for k in ('left','right')):
                raise Rejected('ITEM_UNREACHABLE','没有可取的书或没有空手')
        if intent['action']!='walk':
            t.seat = fid
            t.token = reserve(s,actor,rid,fid,intent.get('slot_id'),intent.get('posture') or 'sit')
        # 新目标先通过版本、家具和预占校验，再让系统阅读让位。旧令牌不能释放新预占。
        if replace:
            self.cancel(actor)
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

    def _read(self,t,talking):
        s,a,r = self.store,t.actor,t.reading
        seat = s.seats.get(a,{})
        if (seat.get('furniture_id')!=t.seat or (r and (seat.get('slot_id')!=r.seat_slot
                or seat.get('room_id')!=t.room or seat.get('posture','sit')!='sit'))):
            raise Rejected('STALE_STATE','已离开座位')
        obj = s.objects.get(t.book,{})
        page = obj.get('bookmarks',{}).get(a,1)
        if not r:
            self._action(t,'read',item_id=t.book,page=page)
            return 'done'
        if r.page:
            if not obj['location'].get('open') or page!=r.page:
                raise Rejected('STALE_STATE','手中的书或页码已变化')
        # 只有已经入座且翻开书的阅读可以暂停。保留本页剩余时间，不在谈话期间补翻。
        now = self.clock()
        if talking:
            if not r.page:
                return 'done'
            first = not r.resume_at
            if first:
                r.remaining = max(0.,r.due-now)
            r.resume_at = now+8
            return 'refresh' if first else None
        if r.resume_at:
            if now<r.resume_at:
                return None
            r.resume_at = 0.
            r.due = now+r.remaining
            return 'refresh'
        lit = reading_light(s,t.room)
        if r.page and lit and now<r.due:
            return None
        if not lit or not r.pages_left or (r.page and page>=(obj.get('pages') or 99999)):
            if r.page:
                self._action(t,'close_book',item_id=t.book)
            t.phase,t.wait = 'rise',.32
            return 'refresh'
        # 一次只翻一页，系统休眠再回来也不追补整段页码。
        if r.page:
            page += 1
        self._action(t,'read',item_id=t.book,page=page)
        r.page,r.due = page,now+45
        r.pages_left -= 1
        return 'refresh'

    def _return(self,t):
        s,r = self.store,t.reading
        fid,sid = r.origin['furniture_id'],r.origin['slot_id']
        item = _find(s.rooms[t.room],fid)
        kind = 'contain' if r.origin['state']=='contained' else 'support'
        if (not item or item['kind']!='bookshelf' or not _settings(s,t.room,fid,sid).get('open',True)
                or not any(x['id']==sid and x['type']==kind for x in item.get('slots',[]))):
            raise Rejected('NO_DESTINATION','原书架分区已关闭或发生变化，书仍在手中')
        # put 必须已到达，兼容开放层板和收纳分区；由事务最终核验容量。
        self._action(t,'put',item_id=t.book,furniture_id=fid,slot_id=sid)
        return 'done'

    def _advance(self,t,dt,talking):
        s,a = self.store,t.actor
        r = t.reading
        if r:
            interaction = s.last_user_interact.get(a,0)
            talking = talking or interaction!=r.interaction
            r.interaction = interaction
            if ((talking and (t.phase!='read' or not r.page)) or s.pending_of(a)
                    or a in s.following or a in s.following.values()):
                return 'done'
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
        loc = s.objects.get(t.book,{}).get('location',{})
        if t.book and (t.fid==t.seat or (r and r.returning)):
            if (loc.get('state')!='in_hand' or loc.get('holder')!=a
                    or (r and r.returning and loc.get('open'))):
                raise Rejected('ITEM_UNREACHABLE','手中物品已变化')
        if t.phase=='read':
            return self._read(t,talking)
        if t.phase=='rise':
            seat = s.seats.get(a,{})
            if (seat.get('furniture_id')!=t.seat or seat.get('slot_id')!=r.seat_slot or loc.get('open')):
                raise Rejected('STALE_STATE','座位或书本状态已变化')
            self._action(t,'stand')
            r.returning = True
            t.fid,t.phase,t.retries = r.origin['furniture_id'],'walk',0
            self._route(t,snapshot(s,s.current_room()))
            return 'refresh'
        scene = snapshot(s,s.current_room())
        row = scene['actors'][a]
        pos = row['anchor'][:2]
        if row['posture']!='stand' or math.dist(pos,t.last)>1e-6:
            raise Rejected('STALE_STATE','位置发生变化')
        if t.phase=='contact':
            if r and r.returning:
                return self._return(t)
            if t.book and t.fid!=t.seat:
                if (dict(shelf_books(s,t.room)).get(t.book)!=t.fid
                        or (r and s.objects[t.book]['location']!=r.origin)):
                    raise Rejected('ITEM_UNREACHABLE','原书已经移走')
                if r and not reading_light(s,t.room):
                    return 'done'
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

    def tick(self,dt=.08,*,talking=()):
        self.serial+=1
        moves, errors, refresh = {}, {}, False
        with self.store._lock:
            for actor,t in list(self.tasks.items()):
                try:
                    result=self._advance(t,min(.12,max(0.,dt)),actor in talking)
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
