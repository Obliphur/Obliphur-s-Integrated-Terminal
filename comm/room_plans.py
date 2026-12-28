"""同房人物的本地行动。路线可丢弃，持物、书签和入座分别以事务回执为准。"""
import math
import time
from dataclasses import dataclass, field

from .room_actions import Rejected
from .room_conversation import Call, conversation_path, facing as toward
from .room_support import current_support, exit_point
from .room_life import Pastime, DURATION, choices, open_shelf
from .room_navigation import approaches, free, route, segment, checkpoint
from .room_objects import _find, _settings, menu, operations, seat_point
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
    reopening: bool = False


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
    call: Call | None = None
    life: Pastime | None = None
    yields: int = 0
    detour: bool = False


class LocalPlans:
    """由页面定时推进。后台停顿不补算，处理多人时每一步读取前一人的新落点。"""
    def __init__(self, store, clock=time.monotonic):
        self.store = store
        self.clock = clock
        self.tasks = {}
        self.cooldown,self.history = {},{}
        self.idle_seats = {}
        self.paused = {}
        self.serial = 0

    def suspend(self, actor):
        """离开页面或日程占用时释放路线和预占。仅记录可以安全复核的本地进度。"""
        s = self.store
        with s._lock:
            t = self.tasks.get(actor)
            self.cancel(actor)
            if not t or t.call:
                return
            r,p,now = t.reading,t.life,self.clock()
            if r and not r.returning and not r.reopening and t.phase in ('walk','contact','read'):
                if t.fid!=t.seat or not self._has_book(t):
                    return
                if not r.resume_at:
                    r.remaining = max(0.,r.due-now)
            elif p and p.slot and t.phase=='pastime':
                p.pause(now)
            else:
                return
            mark = s.objects.get(t.book,{}).get('bookmarks',{}).get(actor)
            self.paused[actor] = (t,now,(s.seats.get(actor) or {}).copy(),mark)

    def _has_book(self,t):
        s,a = self.store,t.actor
        obj = s.objects.get(t.book,{})
        loc = obj.get('location',{})
        return (loc.get('state')=='in_hand' and loc.get('holder')==a
                and bool(loc.get('open'))==bool(t.reading.page)
                and (not t.reading.page or obj.get('bookmarks',{}).get(a)==t.reading.page)
                and all(s.hand_state(a,k) in ('free','used') or k in loc.get('hands',())
                        for k in ('left','right')))

    def resume(self,actor,schedule):
        """只在角色、座位、书签、授权及环境仍匹配时续办，不补算后台时间。"""
        s = self.store
        with s._lock:
            if actor not in self.paused or schedule not in ('idle','rest'):
                return False
            t,when,seat,mark = self.paused.pop(actor)
            now = self.clock()
            if (now-when>900 or actor in self.tasks or actor in active(s) or actor in s.reading_plans
                    or actor in s.following or actor in s.following.values() or s.pending_of(actor)
                    or s.current_room_id()!=t.room or s.occupants.get(actor)!=t.room
                    or geometry(s.current_room())!=t.layout or s.migration_report['conflicts']
                    or s.activities.get(actor,{}).get('until',0)>time.time()*1000
                    or seat!=s.seats.get(actor,{}) or (seat and not seat_point(s,actor))
                    or s.last_user_interact.get(actor,0)!=(t.reading or t.life).interaction):
                return False
            if t.reading:
                r = t.reading
                if (not self._has_book(t) or mark!=s.objects[t.book].get('bookmarks',{}).get(actor)
                        or not reading_light(s,t.room)):
                    return False
                if t.phase=='read':
                    if not seat or seat.get('furniture_id')!=t.seat or seat.get('slot_id')!=r.seat_slot:
                        return False
                    r.resume_at,r.due = 0.,now+r.remaining
                else:
                    scene = snapshot(s,s.current_room())
                    row = scene['actors'][actor]
                    if scene['issues'] or row['posture']!='stand' or math.dist(row['anchor'][:2],t.last)>1e-6:
                        return False
                    try:
                        self._route(t,scene)
                        t.token = reserve(s,actor,t.room,t.seat,r.seat_slot)
                    except Rejected:
                        return False
                    t.phase,t.retries,t.detour = 'walk',0,False
            else:
                p = t.life
                if (not seat or seat.get('posture')!='sit' or seat.get('furniture_id')!=t.fid
                        or seat.get('slot_id')!=p.slot or any(s.hand_state(actor,k) not in ('free','used')
                        for k in ('left','right')) or (p.kind=='piano' and (phase_at()=='night' or schedule=='rest'))):
                    return False
                p.due,p.resume = now+p.left,0.
                self.idle_seats.pop(actor,None)
            self.tasks[actor] = t
            return True

    def cancel(self, actor):
        self.paused.pop(actor,None)
        task = self.tasks.pop(actor,None)
        if task and (task.life or task.reading):
            now = self.clock()
            self.cooldown[actor] = now+45
            self.history.setdefault(actor,{})[task.life.kind if task.life else 'read'] = now
        if task and task.life and task.life.slot and task.phase=='pastime':
            seat = self.store.seats.get(actor,{})
            if (seat.get('room_id')==task.room and seat.get('furniture_id')==task.fid
                    and seat.get('slot_id')==task.life.slot and seat.get('posture')=='sit'):
                # 隐藏或停止时不擅自起身。下次空闲仅可离开此前自己选定且没有变化的座位。
                self.idle_seats[actor] = (seat.copy(),task.layout,self.store.action_revision)
        if task and task.token:
            release(self.store, actor, task.token)

    def begin_idle(self,actor,schedule):
        """同房系统步进。按角色轮换，短时间内不重复领任务；不可达改选其他目标。"""
        s = self.store
        with s._lock:
            rid,now = s.current_room_id(),self.clock()
            if (schedule not in ('idle','rest') or actor=='user' or s.occupants.get(actor)!=rid
                    or actor in self.tasks or actor in active(s) or actor in s.reading_plans
                    or self.cooldown.get(actor,0)>now or s.migration_report['conflicts']
                    or s.activities.get(actor,{}).get('until',0)>time.time()*1000
                    or s.pending_of(actor) or actor in s.following or actor in s.following.values()
                    or any(s.hand_state(actor,k) not in ('used','free') for k in ('left','right'))):
                return False
            previous = self.idle_seats.pop(actor,None)
            if actor in s.seats:
                if (not previous or previous!=(s.seats[actor],geometry(s.current_room()),s.action_revision)
                        or not seat_point(s,actor)):
                    return False
                try:
                    self._action(Task(actor,rid,previous[1],previous[0]['furniture_id']),'stand')
                except Rejected:
                    return False
                self.cooldown[actor] = now+20
                return False
            # 首次优先处理书籍；之后选最久没做的活动，避免每次都去同一本书。
            history = self.history.setdefault(actor,{})
            options = choices(self,actor,rid,schedule,phase_at(),reading_light(s,rid))
            for life in sorted(options,key=lambda x:history.get(x.kind,-1)):
                if now-history.get(life.kind,-1000)<180:
                    continue
                if life.kind=='read':
                    if not self.begin_idle_read(actor,schedule):
                        continue
                elif life.kind=='listen':
                    scene = snapshot(s,s.current_room())
                    pos = scene['actors'][actor]['anchor'][:2]
                    self.tasks[actor] = Task(actor,rid,geometry(s.current_room()),'',phase='pastime',last=tuple(pos))
                    life.due = now+DURATION['listen']
                    life.origin = dict(label=s.position_of(actor))
                else:
                    try:
                        self.begin(actor,dict(action='seat_at' if life.slot else 'walk',
                                              furniture_id=life.fid,slot_id=life.slot))
                    except Rejected as exc:
                        if exc.code not in ('NO_PATH','INVALID_SLOT','FULL'):
                            return False
                        continue
                history[life.kind]=now
                if life.kind!='read':
                    life.interaction = s.last_user_interact.get(actor,0)
                    self.tasks[actor].life = life
                return True
            self.cooldown[actor] = now+20
            return False

    def _pastime(self,t,talking):
        s,a,p = self.store,t.actor,t.life
        now = self.clock()
        if p.slot:
            seat = s.seats.get(a,{})
            if (seat.get('room_id')!=t.room or seat.get('furniture_id')!=p.fid or seat.get('slot_id')!=p.slot
                    or seat.get('posture','sit')!='sit' or not seat_point(s,a)):
                return 'done'
        elif p.kind=='listen':
            player = self.tasks.get(p.item)
            if (not player or not player.life or player.life.kind!='piano' or player.phase!='pastime'
                    or s.seats.get(p.item,{}).get('furniture_id')!=player.fid
                    or player.life.resume or player.room!=t.room or a in s.seats or phase_at()=='night'
                    or s.position_of(a)!=p.origin['label'] or tuple(s.actor_poses.get(a,{}).get('xy',t.last))!=t.last
                    or not seat_point(s,p.item) or s.occupants.get(p.item)!=t.room):
                return 'done'
        elif (tuple(s.actor_poses.get(a,{}).get('xy',()))!=t.last or a in s.seats
              or s.position_of(a)!=s.actor_poses[a]['label']):
            return 'done'
        if p.kind in ('piano','window') and phase_at()=='night':
            if p.slot and not talking and not p.resume:
                self._action(t,'stand')
            return 'done'
        if talking:
            first = not p.resume
            p.pause(now)
            return 'refresh' if first else None
        if p.resume:
            if now<p.resume:
                return None
            p.due,p.resume = now+p.left,0.
            return 'refresh'
        if now<p.due:
            return None
        if p.slot:
            self._action(t,'stand')
        return 'done'

    def _tidy(self,t,scene):
        s,p = self.store,t.life
        obj = s.objects.get(p.item,{})
        loc = obj.get('location',{})
        if (obj.get('owner')!=t.actor or obj.get('template')!='book' or loc.get('open')
                or not open_shelf(s,t.room,p.shelf,p.section)):
            return 'done'
        if t.fid==p.fid:
            if loc!=p.origin or not reading_light(s,t.room):
                return 'done'
            # 先验证返回路线，再拿书。之后情况改变时保留真实的手持状态。
            t.fid = p.shelf
            self._route(t,scene)
            self._action(t,'take',item_id=p.item)
            t.phase,t.wait,t.retries = 'walk',.4,0
            return 'refresh'
        if loc.get('state')=='in_hand' and loc.get('holder')==t.actor:
            self._action(t,'put',item_id=p.item,furniture_id=p.shelf,slot_id=p.section)
        return 'done'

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
            candidates = []
            for goal in reading_choices(s,rid,furniture):
                key = goal['item_id']
                obj = s.objects[key]
                mark = obj.get('bookmarks',{}).get(actor,0)
                if key in claimed or (obj.get('hands')==2 and free<2) or mark >= (obj.get('pages') or 99999):
                    continue
                candidates.append((bool(mark),goal))
            # 不可达的首选书架不应挡住全部候选；同一书架只试一次寻路。
            unreachable = set()
            for _,choice in sorted(candidates,key=lambda row:not row[0]):
                shelf = s.objects[choice['item_id']]['location']['furniture_id']
                if shelf in unreachable:
                    continue
                try:
                    self.begin(actor,choice)
                    break
                except Rejected as exc:
                    if exc.code=='NO_PATH':
                        unreachable.add(shelf)
                    elif exc.code not in ('FULL','INVALID_SLOT'):
                        return False
            else:
                return False
            t = self.tasks[actor]
            t.reading = Reading(s.objects[t.book]['location'].copy(), choice['slot_id'],
                                s.last_user_interact.get(actor,0), 3 if schedule=='rest' else 6)
            return True

    def _approach(self,t,scene,start):
        user = scene['actors']['user']
        reserved = [other.path[-1] for other in self.tasks.values()
                    if other.actor!=t.actor and other.room==t.room and other.path]
        t.fid,t.path = conversation_path(scene,t.actor,start,reserved)
        t.detour = False
        t.call.target = tuple(user['anchor'][:2])
        t.call.label = user['position']

    def call_user(self,actor,come):
        """先校验目标和出口，不因不可达的呼唤合书或起身。调用方持房间锁。"""
        s = self.store
        rid = s.current_room_id()
        old = self.tasks.get(actor)
        if (actor=='user' or s.occupants.get(actor)!=rid or s.migration_report['conflicts']
                or actor in s.reading_plans or s.pending_of(actor)):
            raise Rejected('BUSY','人物不在这里或正忙')
        if old and (old.room!=rid or old.layout!=geometry(s.current_room())):
            raise Rejected('STALE_STATE','房间已变化，请重新选择')
        if old and old.call and old.phase!='listen':
            if come and old.phase=='chat':
                scene = snapshot(s,s.current_room())
                user = scene['actors']['user']
                if user['position']!=old.call.label or math.dist(user['anchor'][:2],old.last)>.20:
                    self._approach(old,scene,old.last)
                    old.phase,old.call.redirects,old.retries='walk',0,0
            old.call.until = self.clock()+8
            return
        reader = old if old and old.reading and old.phase=='read' and old.reading.page else None
        if old and old.life and old.phase=='pastime' and old.life.slot:
            seat = s.seats.get(actor,{})
            if (seat.get('furniture_id')!=old.fid or seat.get('slot_id')!=old.life.slot
                    or seat.get('posture','sit')!='sit' or not seat_point(s,actor)):
                raise Rejected('STALE_STATE','原座位已变化')
        if old and old.life and not come and old.phase=='pastime':
            old.life.pause(self.clock())
            return
        if old and not reader and not old.life and old.phase!='listen':
            raise Rejected('BUSY','已有行动，请先停止')
        if reader and reader.reading.reopening:
            raise Rejected('BUSY','正在重新落座')
        if reader:
            loc = s.objects.get(reader.book,{}).get('location',{})
            if loc.get('holder')!=actor or loc.get('state')!='in_hand':
                raise Rejected('STALE_STATE','手中的书已变化')
        if not come and reader:
            self._read(reader,True)
            return
        scene = snapshot(s,s.current_room())
        row = scene['actors'][actor]
        if scene['issues'] or (not come and row['posture'] not in ('sit','stand','lean')):
            raise Rejected('BUSY','当前姿势不适合回应')
        c = Call(seat=current_support(s,actor,scene),reader=reader,until=self.clock()+8,
                 interaction=s.last_user_interact.get(actor,0))
        t = Task(actor,rid,geometry(s.current_room()),'',phase='listen',call=c,
                 last=tuple(row['anchor'][:2]))
        if come:
            if ((actor in active(s) and not (old and old.life and old.token==active(s)[actor]['token']))
                    or actor in s.following or actor in s.following.values()
                    or any(s.hand_state(actor,k) in ('holding','held','bound') for k in ('left','right'))):
                raise Rejected('BUSY','当前无法独自行走')
            if not c.seat and row['posture']!='stand':
                raise Rejected('BUSY','请先确认座位')
            start = exit_point(s,actor,c.seat)['xy'] if c.seat else t.last
            self._approach(t,scene,start)
            t.phase,t.wait = 'answer',.32
            if reader:
                self._read(reader,True)
        if old and old.life:
            self.cancel(actor)
        self.tasks[actor] = t

    def _called(self,t,scene,talking):
        s,a,c = self.store,t.actor,t.call
        user = scene['actors']['user']
        now = self.clock()
        if s.pending_of(a) or a in s.following or a in s.following.values():
            return 'done'
        if t.phase in ('listen','chat'):
            interaction = s.last_user_interact.get(a,0)
            if talking or interaction!=c.interaction:
                c.until = now+8
                c.interaction = interaction
            if now<c.until and (t.phase=='listen' or math.dist(t.last,user['anchor'][:2])<=.22):
                return None
            if not c.reader or t.phase!='chat':
                return 'done'
            # 交谈期间不霸占旧座位；只在书、书签和座位仍适合时重新预占。
            old = c.reader
            if not reading_light(s,t.room) or a in active(s) or a in s.reading_plans:
                return 'done'
            try:
                old.token = reserve(s,a,t.room,old.seat,old.reading.seat_slot)
                old.phase,old.retries,old.wait = 'walk',0,0.
                old.reading.reopening = True
                old.reading.interaction = s.last_user_interact.get(a,0)
                self._route(old,scene)
            except Rejected:
                if old.token:
                    release(s,a,old.token)
                return 'done'
            self.tasks[a] = old
            return 'refresh'
        if t.phase in ('answer','stand_up'):
            if current_support(s,a,scene)!=c.seat:
                raise Rejected('STALE_STATE','原座位已变化')
            # 窄道中后到者的终点可能恰在前一人的拐点上。先在原座等待，
            # 不要起身占住出口；只等更早的呼唤，且每次仍复核座位和目标。
            if c.seat and t.yields<16:
                for who,earlier in self.tasks.items():
                    if who==a:
                        break
                    if (earlier.call and earlier.room==t.room and earlier.path and (
                            any(math.dist(pt,t.path[-1])<.085 for pt in earlier.path[:-1])
                            or math.dist(earlier.last,t.path[-1])<.085)):
                        t.yields+=1
                        t.wait=.12
                        return None
            start = exit_point(s,a,c.seat)['xy'] if c.seat else t.last
            if (c.label!=user['position'] or math.dist(c.target,user['anchor'][:2])>.035
                    or not free(scene,t.path[-1],a)):
                self._approach(t,scene,start)
            if c.reader and t.phase=='answer':
                self._action(t,'close_book',item_id=c.reader.book)
                t.phase,t.wait = 'stand_up',.3
                return 'refresh'
            if c.seat:
                self._action(t,'stand')
                t.last = tuple(s.actor_poses[a]['xy'])
            t.phase,t.wait = 'walk',.32 if c.seat else .12
            return 'refresh'
        if (c.label!=user['position'] or math.dist(c.target,user['anchor'][:2])>.035
                or math.dist(t.path[-1],user['anchor'][:2])>.20):
            if c.redirects>=3:
                raise Rejected('NO_PATH','对方正在移动，已停步')
            self._approach(t,scene,t.last)
            c.redirects+=1
        return 'step'

    def begin(self, actor, intent):
        s = self.store
        rid = s.current_room_id()
        previous = self.tasks.get(actor)
        replace = previous and ((previous.reading and intent.get('action') in ('walk','seat_at'))
                                or (previous.life and intent.get('action') in ('walk','seat_at','read_at')))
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
            scene = snapshot(s,s.current_room())
            if current_support(s,actor,scene):
                self._action(t,'stand')
                t.wait=.32
                scene = snapshot(s,s.current_room())
            if scene['actors'][actor]['posture']!='stand' or scene['issues']:
                raise Rejected('NO_PATH','需要先确认站立位置')
            self._route(t,scene)
            self.paused.pop(actor,None)
            self.tasks[actor] = t
        except Exception:
            release(s,actor,t.token)
            raise

    def _route(self,t,scene):
        pos = scene['actors'][t.actor]['anchor'][:2]
        t.last = tuple(pos)
        reserved = [other.path[-1] for other in self.tasks.values()
                    if other.actor!=t.actor and other.room==t.room and other.path]
        item = scene['furniture'][t.fid]
        goals = approaches(item, scene['room_m'])
        if item['kind']=='window':
            # 窗前常有书桌。给椅子和其他人留出空隙，优先在靠近来路的一侧停下。
            seats = [slot['xy'] for f in scene['furniture'].values() for slot in f['slots'].values()
                     if slot['type']=='seat']
            people = [row['anchor'][:2] for aid,row in scene['actors'].items() if aid!=t.actor]
            goals = sorted(goals,key=lambda p:(any(math.dist(p,q)<.13 for q in seats+people),math.dist(pos,p)))
        for p in goals:
            if any(math.dist(q,p)<.085 for q in reserved):
                continue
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
        if r.reopening:
            self._action(t,'read',item_id=t.book,page=r.page)
            r.reopening = False
            r.resume_at = 0.
            r.due = self.clock()+r.remaining
            return 'refresh'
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

    def _yield_lane(self,t,scene,pos,heading,length):
        """按计划先后让行。交叉者短暂停步，迎面者只选一次侧移点，不交换脚点。"""
        if t.detour or not length:
            return False
        for aid,other in self.tasks.items():
            if aid==t.actor:
                break
            if other.room!=t.room or other.phase!='walk' or not other.path or aid not in scene['actors']:
                continue
            xy = scene['actors'][aid]['anchor'][:2]
            if math.dist(pos,xy)>.27:
                continue
            delta = [b-a for a,b in zip(xy,other.path[0])]
            size = math.hypot(*delta)
            if not size:
                continue
            u,v = (q/size for q in delta)
            if u*heading[0]+v*heading[1]>.98:
                continue
            # 预测两个脚点未来约半秒的最小间隔，不对只是在附近经过的人让行。
            def point(p,d,n,k):
                return [x+y*min(n,.02*k) for x,y in zip(p,d)]
            if all(math.dist(point(pos,heading,length,k),point(xy,(u,v),size,k))>=.09 for k in range(1,8)):
                continue
            t.yields += 1
            if t.yields>12:
                return False
            dx,dy = pos[0]-xy[0],pos[1]-xy[1]
            if abs(u*dy-v*dx)<.09 and 0 < dx*u+dy*v < size+.08:
                # 已在对方路线中，向更近的路侧避让；狭路优先退到后方的空隙。
                sign = 1 if u*dy-v*dx>=0 else -1
                for back in (0,.08,.16):
                    for side in (sign,-sign):
                        p = pos[0]+back*u-.106*side*v,pos[1]+back*v+.106*side*u
                        if (abs(u*(p[1]-xy[1])-v*(p[0]-xy[0]))>=.09
                                and segment(scene,pos,p,t.actor)):
                            t.path.insert(0,p)
                            t.detour = True
                            return True
                return False
            t.wait = .16
            return True
        return False

    def _advance(self,t,dt,talking):
        s,a = self.store,t.actor
        r = t.reading
        if r:
            interaction = s.last_user_interact.get(a,0)
            talking = talking or interaction!=r.interaction
            r.interaction = interaction
            if ((talking and (t.phase!='read' or not r.page)) or s.pending_of(a) or a in s.reading_plans
                    or any(s.hand_state(a,k)=='in_hand' and k not in s.objects.get(t.book,{}).get('location',{}).get('hands',())
                           for k in ('left','right'))
                    or a in s.following or a in s.following.values()):
                return 'done'
        if (s.current_room_id()!=t.room or s.occupants.get(a)!=t.room
                or geometry(s.rooms[t.room])!=t.layout or s.migration_report['conflicts']):
            raise Rejected('STALE_STATE','人物或家具已移动')
        if t.token and active(s).get(a,{}).get('token')!=t.token:
            raise Rejected('FULL','座位预占已失效')
        if any(s.hand_state(a,k) in ('holding','held','bound') for k in ('left','right')):
            raise Rejected('BUSY','已停止独自行走')
        if t.life:
            p = t.life
            interaction = s.last_user_interact.get(a,0)
            talking = talking or interaction!=p.interaction
            p.interaction = interaction
            if t.phase!='pastime' and p.kind in ('window','piano') and phase_at()=='night':
                return 'done'
            carrying = p.kind=='tidy' and t.fid==p.shelf
            if carrying:
                held = s.objects.get(p.item,{}).get('location',{})
                if (held.get('state')!='in_hand' or held.get('holder')!=a or held.get('open')
                        or not reading_light(s,t.room) or not open_shelf(s,t.room,p.shelf,p.section)
                        or any(s.hand_state(a,k)=='in_hand' and k not in held.get('hands',())
                               for k in ('left','right'))):
                    return 'done'
            if (s.pending_of(a) or a in s.following or a in s.following.values() or a in s.reading_plans
                    or (not carrying and any(s.hand_state(a,k)=='in_hand' for k in ('left','right')))):
                return 'done'
            if t.phase=='pastime':
                return self._pastime(t,talking)
            if talking:
                return 'done'
        if t.wait>0:
            t.wait-=dt
            return None
        loc = s.objects.get(t.book,{}).get('location',{})
        if t.book and (t.fid==t.seat or (r and r.returning)):
            if (loc.get('state')!='in_hand' or loc.get('holder')!=a
                    or (r and r.returning and loc.get('open'))):
                raise Rejected('ITEM_UNREACHABLE','手中物品已变化')
        if r and r.reopening and (loc.get('open') or s.objects[t.book].get('bookmarks',{}).get(a)!=r.page
                                 or not reading_light(s,t.room) or talking):
            return 'done'
        if t.phase=='read':
            return self._read(t,talking)
        if t.phase=='rise':
            seat = s.seats.get(a,{})
            if (seat.get('furniture_id')!=t.seat or seat.get('slot_id')!=r.seat_slot or loc.get('open')):
                raise Rejected('STALE_STATE','座位或书本状态已变化')
            self._action(t,'stand')
            r.returning = True
            t.fid,t.phase,t.retries,t.wait = r.origin['furniture_id'],'walk',0,.32
            self._route(t,snapshot(s,s.current_room()))
            return 'refresh'
        scene = snapshot(s,s.current_room())
        row = scene['actors'][a]
        pos = row['anchor'][:2]
        if t.call:
            if scene['issues'] or math.dist(pos,t.last)>1e-6:
                raise Rejected('STALE_STATE','交谈位置已变化')
            reader = t.call.reader
            if reader:
                obj = s.objects.get(reader.book,{})
                held = obj.get('location',{})
                if (held.get('state')!='in_hand' or held.get('holder')!=a
                        or bool(held.get('open'))!=(t.phase=='answer')
                        or obj.get('bookmarks',{}).get(a)!=reader.reading.page):
                    raise Rejected('STALE_STATE','书本状态已变化')
            result = self._called(t,scene,talking)
            if result!='step':
                return result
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
                t.fid,t.phase,t.retries,t.wait = t.seat,'walk',0,.36
                self._route(t,scene)
                return 'refresh'
            if t.life and t.life.kind=='tidy':
                return self._tidy(t,scene)
            if t.life and t.life.slot:
                xy = scene['furniture'][t.fid]['slots'][t.life.slot]['xy']
                if any(math.dist(xy,p['anchor'][:2])<.08 for k,p in scene['actors'].items() if k!=a):
                    return 'done'
            if t.token:
                receipt=complete(s,a,t.token)
                if not receipt['ok']:
                    raise Rejected('FULL',receipt['message'])
                t.token=''
                if t.book:
                    t.phase,t.wait='read',.3
                    return 'refresh'
            if t.life:
                t.phase,t.life.due = 'pastime',self.clock()+DURATION[t.life.kind]
                return 'refresh'
            return 'done'
        goal=t.path[0]
        length=math.dist(pos,goal)
        step=min(length,dt*1.25/scene['room_m'])
        facing=[(v-u)/length for u,v in zip(pos,goal)] if length else row['facing']
        if self._yield_lane(t,scene,pos,facing,length):
            return None
        end=[u+step*d for u,d in zip(pos,facing)]
        if not segment(scene,pos,end,a):
            t.retries+=1
            if t.retries>5:
                raise Rejected('NO_PATH','通道暂时被占用')
            t.wait=.15+.05*t.retries
            if t.retries>=2:
                try:
                    t.detour=False
                    if t.call:
                        self._approach(t,scene,pos)
                    else:
                        self._route(t,scene)
                except Rejected:
                    pass
            return None
        if step==length:
            t.retries=0
            t.path.pop(0)
            if t.detour:
                t.wait,t.detour=.24,False
        label='房间中央'
        if not t.path and t.call:
            label=t.call.label if t.fid else '房间中央'
            item=scene['furniture'].get(t.fid,{'slots':{}})
            facing=toward(end,scene['actors']['user']['anchor'][:2],row['facing'])
            t.phase,t.call.until='chat',self.clock()+8
        elif not t.path:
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
