"""每张画布一个本地任务库。任务树与待办原子提交；Run 与模型调用独立记账。"""
import hashlib
import json
from . import areas
import secrets
import sqlite3
import time
from contextlib import contextmanager
from .board import require


def uid():
    return secrets.token_hex(12)


def node(source, target, message, kind='normal', parent='', action='send', *, alias='', depends_on=None):
    item = dict(id=uid(), parent=parent, source=source, target=target, message=message,
                kind=kind, action=action, state='待处理', steps=[], output='', calls=0)
    if alias:
        item['alias'] = str(alias)[:40]
    if depends_on:
        item['depends_on'] = list(depends_on)
    return item


def scope(graph):
    # 纯布局、颜色、折叠变化无需放弃任务；实际挂载范围和执行策略必须保持不变。
    rooms=[]
    for room in graph['rooms']:
        record={k:v for k,v in room.items() if k not in ('x','y','color','group')}
        record['mounts']=areas.paths(graph,room)
        rooms.append(record)
    data=[rooms,graph['profiles'],graph['edges'],graph.get('relations',[]),graph.get('rounds',8),graph.get('seconds',600)]
    return hashlib.sha256(json.dumps(data,sort_keys=True).encode()).hexdigest()


def create(req, graph, version):
    from . import org_adjust, verifier
    first = node(req['source'], req['target'], req['message'].strip(), req.get('kind','normal'),
                 action='notice' if req.get('kind')=='notice' else 'send')
    rooms = {r['id']: r for r in graph.get('rooms', [])}
    tgt = req['target']
    conn_names = [rooms[other]['name'] for e in graph.get('edges', []) if tgt in e
                  for other in e if other not in ('main', tgt) and other in rooms]
    criterion = req.get('criterion', '')[:2000]
    reqs = verifier.extract_requirements(first['message'], criterion, conn_names)
    return dict(id=first['id'], rev=0, version=version, graph=graph['revision'], scope=scope(graph),
                org_snapshot=org_adjust.snapshot(graph),
                nodes=[first], current=first['id'], events=[], calls=0, runs=0,
                limit=0, seconds=graph.get('seconds',600),
                files=req.get('files',[]), reset=bool(req.get('reset')), task=req.get('task','')[:100],
                scheduled=bool(req.get('scheduled')), status='排队中', created=time.time(), question='',
                criterion=criterion, requirements=reqs, verify_attempts=0, completion_report=None,
                error='', finished=False,
                portal_hops=int(req.get('portal_hops', 0) or 0))


def current(tree):
    return next(n for n in tree['nodes'] if n['id']==tree['current'])


def _room_state_priority(kind):
    return {
        'idle': 0, 'thinking': 1, 'tool': 2, 'dispatching': 3,
        'waiting_sub': 4, 'review': 5, 'waiting_user': 6, 'error': 7,
    }.get(kind, 0)


def compute_room_states(tree, rooms_by_id=None):
    """计算画布房间的 P15 实时工作状态机与定向流转连线（空闲时不产生噪点）。"""
    status = tree.get('status', '')
    if tree.get('finished') and status in ('已完成', '已接收', '已取消', '部分完成'):
        return {}, []
    nodes = tree.get('nodes') or []
    by_id = {n['id']: n for n in nodes}
    children_of = {}
    for n in nodes:
        if n.get('parent'):
            children_of.setdefault(n['parent'], []).append(n)
    rnames = {k: (v.get('name', k) if isinstance(v, dict) else str(v)) for k, v in (rooms_by_id or {}).items()}
    states = {}
    edges = []
    title = (nodes[0]['message'][:80] if nodes else '') or tree.get('task', '')

    def put(rid, kind, **extra):
        cur = states.get(rid)
        if cur and _room_state_priority(cur['kind']) > _room_state_priority(kind):
            return
        row = dict(kind=kind, task_id=tree.get('id', ''), task_title=title, **extra)
        states[rid] = row

    for n in nodes:
        st = n.get('state', '')
        rid = n.get('target', '')
        if not rid or rid == 'main':
            continue
        op = str(n.get('live_op') or '').strip()
        recent = list(n.get('recent_ops') or [])[-6:]
        if st in ('失败', '已中断', '超时', '冷却重试中'):
            put(rid, 'error', node_id=n['id'], op=op or st, error=n.get('error') or tree.get('error', ''), recent_ops=recent)
        elif st in ('待确认', '等待授权'):
            put(rid, 'waiting_user', node_id=n['id'], op=op or st, recent_ops=recent,
                waiting_for=[tree.get('question') or (tree.get('approval') or {}).get('title') or st])
        elif st in ('等待并行子任务', '等待子任务'):
            kids = [by_id[cid] for cid in (n.get('waiting_batch') or []) if cid in by_id] or children_of.get(n['id'], [])
            done_cnt = sum(1 for c in kids if c.get('state') in ('已完成', '已接收', '已取消', '已改派', '已接管'))
            total_cnt = len(kids)
            wlist = [dict(id=c['id'], room_id=c['target'], name=rnames.get(c['target'], c['target']),
                          state=c.get('state', ''), op=c.get('live_op', '')) for c in kids]
            progress = f"{done_cnt}/{total_cnt}" if total_cnt else ''
            put(rid, 'waiting_sub', node_id=n['id'], op=op or (f"等待下属 {progress}" if progress else '等待下属'),
                progress=progress, done_count=done_cnt, total_count=total_cnt,
                waiting_targets=wlist, recent_ops=recent)
            for c in kids:
                if c.get('state') in ('待处理', '排队中', '执行中'):
                    edges.append(dict(source=rid, target=c['target'], kind='review' if c.get('action') == 'review' else 'dispatch'))
        elif st == '执行中':
            if n.get('action') == 'review':
                put(rid, 'review', node_id=n['id'], op=op or '审核中', recent_ops=recent)
            elif op.startswith(('派发', '下发', '委托')):
                put(rid, 'dispatching', node_id=n['id'], op=op, recent_ops=recent)
            elif op and op != '思考中':
                put(rid, 'tool', node_id=n['id'], op=op, recent_ops=recent)
            else:
                put(rid, 'thinking', node_id=n['id'], op=op or '思考中', recent_ops=recent)
            if n.get('source'):
                edges.append(dict(source=n['source'], target=rid, kind='review' if n.get('action') == 'review' else 'dispatch'))
    if not states and status in ('排队中', '执行中') and nodes:
        cur_n = current(tree)
        put(cur_n['target'], 'thinking', node_id=cur_n['id'], op=cur_n.get('live_op') or status, recent_ops=list(cur_n.get('recent_ops') or [])[-6:])
    return states, edges


def public(tree, rooms_by_id=None):
    n = current(tree)
    first = tree['nodes'][0]
    active_rooms = []
    for node_item in tree['nodes']:
        if node_item.get('state') == '执行中' and node_item.get('target') not in active_rooms:
            active_rooms.append(node_item['target'])
    if not active_rooms:
        active_rooms = [n['target']]
    room_states, active_edges = compute_room_states(tree, rooms_by_id)
    return dict(id=tree['id'], rev=tree['rev'], target=first['target'], source=first['source'], active=n['target'],
                active_rooms=active_rooms, resume_at=tree.get('resume_at', 0),
                status=tree['status'], task=tree['task'], title=first['message'][:100], message=first['message'][:4000], created=tree['created'], events=tree['events'][-50:],
                error=tree['error'], confirmation=bool(tree['question']), question=tree['question'],
                approval=tree.get('approval'), calls=tree['calls'], runs=tree['runs'], limit=tree['limit'],
                # done 仅表示当次运行已退出；finished 表示任务已终结。
                done=tree['status'] not in ('排队中','执行中'), finished=tree['finished'],
                partial=tree['status'] == '部分完成',
                completion_report=tree.get('completion_report'),
                room_states=room_states, active_edges=active_edges,
                preview='',
                uncertain=bool(tree.get('effect')), backup=bool(n.get('backup')), result=first['output'][:4000],
                branch_of=tree.get('branch_of',''), branch_label=tree.get('branch_label',''))


def branch(source_tree, graph, version, *, node_id='', message='', target='', backup=False, label=''):
    """从已有任务（或指定节点）派生独立平行分支；绝不继承未核实的 effect/approval/pending。"""
    nodes = source_tree['nodes']
    base = next((n for n in nodes if n['id']==node_id), None) if node_id else nodes[0]
    require(base is not None, '指定的分叉节点不存在')
    root_target = nodes[0]['target']
    dest = str(target or '').strip() or (base['target'] if base['source']=='main' else root_target)
    rooms = {r['id']: r for r in graph['rooms']}
    room = rooms.get(dest)
    require(room and dest!='main' and room.get('profile') and not room.get('paused'), '分支目标房间不可用')
    require(any({'main', dest}==set(e) for e in graph['edges']), '分支目标房间须与 main 直连')
    if backup:
        require(room.get('backup') and room['backup']!=room['profile'], '分支目标房间无可用备用配置')
    new_msg = str(message or '').strip() or base['message']
    require(0<len(new_msg)<=24000, '分支指令须在 1 至 24000 字之间')
    first = node('main', dest, new_msg, kind='normal', parent='', action='send')
    if backup:
        first['backup'] = True
    # 沿祖先收集只读参考成果
    by_id = {n['id']: n for n in nodes}
    chain = []
    cur = base
    while cur:
        if cur.get('output'):
            chain.append(f"原节点 {rooms.get(cur['target'],{}).get('name',cur['target'])}（{cur['state']}）：{cur['output'][:4000]}")
        cur = by_id.get(cur.get('parent')) if cur.get('parent') else None
    if chain:
        chain.reverse()
        first['steps'].append('分支自原任务，以下为原任务参考成果（仅作背景，勿重复原外部写入）：\n'+'\n---\n'.join(chain))
    from . import org_adjust
    root_id = source_tree.get('branch_root') or source_tree['id']
    return dict(id=first['id'], rev=0, version=version, graph=graph['revision'], scope=scope(graph),
                org_snapshot=org_adjust.snapshot(graph),
                nodes=[first], current=first['id'], events=['自任务 '+source_tree['id'][:8]+' 创建分支'],
                calls=0, runs=0, limit=0, seconds=graph.get('seconds',600),
                files=[], reset=True, task=source_tree.get('task','')[:100], scheduled=False,
                status='排队中', created=time.time(), question='',
                criterion=source_tree.get('criterion','')[:2000], error='', finished=False,
                branch_of=source_tree['id'], branch_root=root_id, branch_node=base['id'],
                branch_label=str(label or '')[:60])


class Store:
    def __init__(self, folder):
        path = folder/'canvas'
        path.mkdir(exist_ok=True)
        self.db = path/'workflow.sqlite3'
        with self.open() as db:
            db.executescript('''
            CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY, rev INTEGER, finished INTEGER, updated REAL, snapshot TEXT);
            CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY, task TEXT, started REAL, ended REAL, status TEXT);
            CREATE TABLE IF NOT EXISTS turns(run TEXT, node TEXT, provider TEXT, stamp REAL);
            CREATE TABLE IF NOT EXISTS inbox(id TEXT PRIMARY KEY, task TEXT, room TEXT, kind TEXT, message TEXT, stamp REAL, seen INTEGER);
            CREATE TABLE IF NOT EXISTS artifacts(id TEXT PRIMARY KEY, task TEXT NOT NULL, node TEXT NOT NULL, room TEXT NOT NULL, name TEXT NOT NULL, kind TEXT NOT NULL, version INTEGER NOT NULL, parent TEXT NOT NULL, status TEXT NOT NULL, content TEXT NOT NULL, review_notes TEXT NOT NULL, reviewer TEXT NOT NULL, stamp REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS timeline(id TEXT PRIMARY KEY, task TEXT NOT NULL, room TEXT NOT NULL, actor TEXT NOT NULL, kind TEXT NOT NULL, summary TEXT NOT NULL, ref TEXT NOT NULL, stamp REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS meetings(id TEXT PRIMARY KEY, topic TEXT NOT NULL, task TEXT NOT NULL, artifact TEXT NOT NULL, host TEXT NOT NULL, participants TEXT NOT NULL, rounds INTEGER NOT NULL, status TEXT NOT NULL, transcript TEXT NOT NULL, resolution TEXT NOT NULL, resolution_artifact TEXT NOT NULL, error TEXT NOT NULL, created REAL NOT NULL, updated REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS memory_jobs(room TEXT PRIMARY KEY, task TEXT NOT NULL, summary TEXT NOT NULL, run_at REAL NOT NULL, status TEXT NOT NULL, error TEXT NOT NULL, updated REAL NOT NULL);
            CREATE INDEX IF NOT EXISTS task_time ON tasks(finished,updated);
            CREATE INDEX IF NOT EXISTS artifact_task ON artifacts(task,stamp);
            CREATE INDEX IF NOT EXISTS timeline_task ON timeline(task,stamp);
            CREATE INDEX IF NOT EXISTS timeline_room ON timeline(room,stamp);
            CREATE INDEX IF NOT EXISTS meeting_time ON meetings(updated DESC);
            CREATE INDEX IF NOT EXISTS memory_job_due ON memory_jobs(status, run_at);
            ''')
            cols = {r[1] for r in db.execute('PRAGMA table_info(turns)').fetchall()}
            for col in ('duration_ms', 'in_chars', 'out_chars'):
                if col not in cols:
                    db.execute(f'ALTER TABLE turns ADD COLUMN {col} INTEGER NOT NULL DEFAULT 0')

    @contextmanager
    def open(self):
        db = sqlite3.connect(self.db,timeout=10)
        try:
            with db:
                yield db
        finally:
            db.close()

    def save(self, tree, *, start=False, end=False, turn='', turn_node=None, turn_stats=None, mail=None, clear=False, timeline=None):
        now = time.time()
        rev = tree['rev']+1
        ident = tree['id']
        data = json.dumps(dict(tree,rev=rev), ensure_ascii=False, separators=(',',':'))
        with self.open() as db:
            if rev==1:
                db.execute('INSERT INTO tasks VALUES(?,?,?,?,?)',(ident,rev,tree['finished'],now,data))
            else:
                updated = db.execute('UPDATE tasks SET rev=?,finished=?,updated=?,snapshot=? WHERE id=? AND rev=?',
                                     (rev,tree['finished'],now,data,ident,rev-1))
                require(updated.rowcount==1,'任务已更新，请刷新')
            if start:
                db.execute('INSERT INTO runs VALUES(?,?,?,NULL,?)',(tree['run'],ident,now,'执行中'))
            if turn:
                dur, inc, outc = turn_stats if turn_stats else (0, 0, 0)
                db.execute('INSERT INTO turns(run,node,provider,stamp,duration_ms,in_chars,out_chars) VALUES(?,?,?,?,?,?,?)',
                           (tree['run'],turn_node or tree['current'],turn,now,int(dur),int(inc),int(outc)))
            if end:
                db.execute('UPDATE runs SET ended=?, status=? WHERE task=? AND ended IS NULL',(now,tree['status'],ident))
            if clear:
                db.execute("UPDATE inbox SET seen=1 WHERE task=? AND kind IN ('待确认','等待授权','失败','已中断')",(ident,))
            if mail:
                if len(mail) == 3:
                    kind, message, mail_room = mail
                else:
                    kind, message = mail
                    mail_room = current(tree)['target']
                db.execute('INSERT INTO inbox VALUES(?,?,?,?,?,?,0)',(uid(),ident,mail_room,kind,message[:24000],now))
            if timeline:
                for item in timeline:
                    room_id, actor, kind, summary, ref = item
                    db.execute('INSERT INTO timeline VALUES(?,?,?,?,?,?,?,?)',
                               (uid(),ident,str(room_id),str(actor),str(kind),str(summary)[:500],str(ref)[:100],now))
        tree['rev'] = rev

    def load(self, ident):
        with self.open() as db:
            row = db.execute('SELECT snapshot FROM tasks WHERE id=?',(ident,)).fetchone()
        require(row,'未找到任务')
        return json.loads(row[0])

    def recent(self):
        with self.open() as db:
            rows = db.execute('''SELECT snapshot FROM tasks WHERE finished=0 OR id IN
                (SELECT id FROM tasks WHERE finished=1 ORDER BY updated DESC LIMIT 80) ORDER BY updated''').fetchall()
        return [json.loads(row[0]) for row in rows]

    def due_cooldowns(self, now=None):
        stamp = time.time() if now is None else now
        out = []
        with self.open() as db:
            rows = db.execute('SELECT snapshot FROM tasks WHERE finished=0').fetchall()
        for (snap,) in rows:
            t = json.loads(snap)
            ra = t.get('resume_at') or 0
            if t.get('status') == '冷却重试中' and ra and ra <= stamp:
                out.append(t)
        return out

    def restore(self):
        states = {}
        for tree in self.recent():
            if tree['status'] in ('排队中','执行中'):
                tree.update(status='已中断',error='运行中断，请核对已执行的操作后继续。')
                current(tree)['state']='已中断'
                for n in tree['nodes']:
                    if n.get('batch') and n.get('state')=='执行中':
                        n['state']='已中断'
                self.save(tree,end=True,mail=('已中断',tree['error']),
                          timeline=[(current(tree)['target'],'system','interrupted',tree['error'],tree['id'])])
            states[tree['id']] = public(tree)
        # 恢复重启前残留的执行中会议，避免僵尸态
        now = time.time()
        with self.open() as db:
            stale = db.execute("SELECT id, task, host FROM meetings WHERE status='执行中'").fetchall()
            for mid, task_id, host_id in stale:
                db.execute("UPDATE meetings SET status='已中断', error='运行中断，会议未完成。', updated=? WHERE id=?",
                           (now, mid))
                db.execute("INSERT INTO timeline VALUES(?,?,?,?,?,?,?,?)",
                           (uid(), task_id or '', host_id or '', 'system', 'meeting_interrupted',
                            '运行中断，会议未完成。', mid, now))
            # 将异常中断遗留的记忆整理任务重置为等待中，避免重启后卡死
            db.execute("UPDATE memory_jobs SET status='等待中', updated=? WHERE status='更新中'", (now,))
        return states

    def timeline(self, task_id=None, room_id=None, limit=200):
        limit = max(1, min(int(limit or 200), 500))
        with self.open() as db:
            db.row_factory = sqlite3.Row
            if task_id:
                rows = db.execute('SELECT * FROM timeline WHERE task=? ORDER BY stamp ASC, rowid ASC LIMIT ?',
                                  (task_id, limit)).fetchall()
            elif room_id:
                rows = db.execute('SELECT * FROM timeline WHERE room=? ORDER BY stamp DESC, rowid DESC LIMIT ?',
                                  (room_id, limit)).fetchall()
            else:
                rows = db.execute('SELECT * FROM timeline ORDER BY stamp DESC, rowid DESC LIMIT ?',
                                  (limit,)).fetchall()
        return [dict(r) for r in rows]

    def branches(self, ident):
        target = self.load(ident)
        root_id = target.get('branch_root') or target['id']
        with self.open() as db:
            rows = db.execute('SELECT snapshot FROM tasks ORDER BY updated DESC').fetchall()
        out = []
        for (snap,) in rows:
            t = json.loads(snap)
            if t['id'] == ident:
                continue
            t_root = t.get('branch_root') or t['id']
            if t_root == root_id or t.get('branch_of') == ident or ident == t.get('branch_of'):
                out.append(dict(id=t['id'], title=t['nodes'][0]['message'][:80], status=t['status'],
                                branch_of=t.get('branch_of',''), branch_label=t.get('branch_label',''),
                                finished=bool(t['finished'])))
        return out

    def related(self, task_a, task_b):
        if task_a == task_b:
            return True
        with self.open() as db:
            ra = db.execute('SELECT snapshot FROM tasks WHERE id=?', (task_a,)).fetchone()
            rb = db.execute('SELECT snapshot FROM tasks WHERE id=?', (task_b,)).fetchone()
        if not ra or not rb:
            return False
        ta, tb = json.loads(ra[0]), json.loads(rb[0])
        root_a = ta.get('branch_root') or ta['id']
        root_b = tb.get('branch_root') or tb['id']
        return root_a == root_b or ta.get('branch_of') == task_b or tb.get('branch_of') == task_a

    def details(self, ident):
        from . import artifacts
        tree = self.load(ident)
        with self.open() as db:
            rows=db.execute('''SELECT r.started,r.status,count(t.run) FROM runs r LEFT JOIN turns t ON t.run=r.id
                            WHERE r.task=? GROUP BY r.id ORDER BY r.started''',(ident,)).fetchall()
        fields=('id','parent','target','source','message','state','output','calls','action','directory','profile','supervisor','batch','waiting_batch','depends_on','alias','live_op','recent_ops','error')
        return dict(nodes=[{k:n[k] for k in fields if k in n} for n in tree['nodes']],
                    runs=rows,events=tree['events'],criterion=tree['criterion'],
                    requirements=tree.get('requirements'),completion_report=tree.get('completion_report'),
                    state=public(tree),
                    artifacts=artifacts.list_for_task(self, ident),
                    timeline=self.timeline(task_id=ident),
                    branches=self.branches(ident))

    def inbox(self, mark=None):
        with self.open() as db:
            if mark:
                db.execute('UPDATE inbox SET seen=1 WHERE id=?',(mark,))
            db.row_factory=sqlite3.Row
            return [dict(r) for r in db.execute('SELECT * FROM inbox ORDER BY seen,stamp DESC LIMIT 200')]
