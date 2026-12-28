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


def node(source, target, message, kind='normal', parent='', action='send'):
    return dict(id=uid(), parent=parent, source=source, target=target, message=message,
                kind=kind, action=action, state='待处理', steps=[], output='', calls=0)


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
    first = node(req['source'], req['target'], req['message'].strip(), req.get('kind','normal'),
                 action='notice' if req.get('kind')=='notice' else 'send')
    return dict(id=first['id'], rev=0, version=version, graph=graph['revision'], scope=scope(graph),
                nodes=[first], current=first['id'], events=[], calls=0, runs=0,
                limit=graph.get('rounds',8), seconds=graph.get('seconds',600),
                files=req.get('files',[]), reset=bool(req.get('reset')), task=req.get('task','')[:100],
                scheduled=bool(req.get('scheduled')), status='排队中', created=time.time(), question='',
                criterion=req.get('criterion','')[:2000], error='', finished=False)


def current(tree):
    return next(n for n in tree['nodes'] if n['id']==tree['current'])


def public(tree):
    n = current(tree)
    first = tree['nodes'][0]
    return dict(id=tree['id'], rev=tree['rev'], target=first['target'], source=first['source'], active=n['target'],
                status=tree['status'], task=tree['task'], title=first['message'][:100], events=tree['events'][-50:],
                error=tree['error'], confirmation=bool(tree['question']), question=tree['question'],
                approval=tree.get('approval'), calls=tree['calls'], runs=tree['runs'], limit=tree['limit'],
                # done 仅表示当次运行已退出；finished 表示任务已终结。
                done=tree['status'] not in ('排队中','执行中'), finished=tree['finished'], preview='',
                uncertain=bool(tree.get('effect')), backup=bool(n.get('backup')), result=first['output'][:4000])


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
            CREATE INDEX IF NOT EXISTS task_time ON tasks(finished,updated);
            CREATE INDEX IF NOT EXISTS artifact_task ON artifacts(task,stamp);
            CREATE INDEX IF NOT EXISTS timeline_task ON timeline(task,stamp);
            CREATE INDEX IF NOT EXISTS timeline_room ON timeline(room,stamp);
            ''')

    @contextmanager
    def open(self):
        db = sqlite3.connect(self.db,timeout=10)
        try:
            with db:
                yield db
        finally:
            db.close()

    def save(self, tree, *, start=False, end=False, turn='', turn_node=None, mail=None, clear=False, timeline=None):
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
                db.execute('INSERT INTO turns VALUES(?,?,?,?)',(tree['run'],turn_node or tree['current'],turn,now))
            if end:
                db.execute('UPDATE runs SET ended=?, status=? WHERE task=? AND ended IS NULL',(now,tree['status'],ident))
            if clear:
                db.execute("UPDATE inbox SET seen=1 WHERE task=? AND kind IN ('待确认','等待授权','失败','已中断')",(ident,))
            if mail:
                kind, message = mail
                db.execute('INSERT INTO inbox VALUES(?,?,?,?,?,?,0)',(uid(),ident,current(tree)['target'],kind,message[:24000],now))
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

    def details(self, ident):
        from . import artifacts
        tree = self.load(ident)
        with self.open() as db:
            rows=db.execute('''SELECT r.started,r.status,count(t.run) FROM runs r LEFT JOIN turns t ON t.run=r.id
                            WHERE r.task=? GROUP BY r.id ORDER BY r.started''',(ident,)).fetchall()
        fields=('id','parent','target','source','message','state','output','calls','action','directory','profile','supervisor','batch','waiting_batch','error')
        return dict(nodes=[{k:n[k] for k in fields if k in n} for n in tree['nodes']],
                    runs=rows,events=tree['events'],criterion=tree['criterion'],state=public(tree),
                    artifacts=artifacts.list_for_task(self, ident),
                    timeline=self.timeline(task_id=ident))

    def inbox(self, mark=None):
        with self.open() as db:
            if mark:
                db.execute('UPDATE inbox SET seen=1 WHERE id=?',(mark,))
            db.row_factory=sqlite3.Row
            return [dict(r) for r in db.execute('SELECT * FROM inbox ORDER BY seen,stamp DESC LIMIT 200')]
