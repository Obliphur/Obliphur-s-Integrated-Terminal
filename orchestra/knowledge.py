"""单画布五轨知识索引。员工双轨保留旧文本接口，任务白板随任务原子归档。"""
import hashlib
import json
import math
import re
import secrets
import sqlite3
import time
from collections import Counter, defaultdict
from pathlib import Path

from . import metering, relations
from .board import require

LABELS = dict(persona='个性记忆', work='工作记忆', project='项目记忆', organization='组织记忆', task='任务白板')
DAY = 86400
# 仅将同一主体的明确、相反规则判为冲突，版本号、路径及条件不同不自动覆盖。
_RULE = re.compile(r'禁止使用|不允许使用|不使用|禁用|禁止|停用|关闭|允许使用|启用|开启|使用|\b(?:disable|enable|ban|use)\b', re.I)
_NEG = {'禁止使用', '不允许使用', '不使用', '禁用', '禁止', '停用', '关闭', 'disable', 'ban'}


def _sign(text):
    text = re.sub(r'(?:请|应当|必须|统一|一律|建议|默认|改为|现在)(?=采用|使用|禁用|禁止|启用|停用|关闭)', '', text.casefold())
    text = text.replace('采用了', '采用').replace('使用了', '使用')
    text = text.replace('采用', '使用').replace('运用', '使用').replace('首选', '优先使用')
    matches = list(_RULE.finditer(text))
    clean = re.sub(r'[\s，。！!：:；;、“”「」]+', '', text)
    if len(matches) != 1:
        return clean, None
    verb = matches[0].group()
    subject = clean.replace(verb, '', 1)
    return (subject, verb not in _NEG) if subject else (clean, None)


def _tokens(text):
    terms = set()
    for value in re.findall(r'[a-z0-9_+#.-]+|[\u3400-\u9fff]+', text.casefold()):
        if value[0].isascii():
            terms.add(value)
            terms.update(re.findall('[a-z0-9]+', value))
        else:
            terms.update(value[i:i+2] for i in range(len(value) - 1))
            if len(value) <= 8:
                terms.add(value)
    return terms


def _row(row):
    item = dict(row)
    item['tags'] = json.loads(item['tags'])
    return item


def _put(db, scope, owner, text, tags=(), task_id='', ttl=None, rows=None):
    now = time.time()
    if rows is None:
        rows = list(db.execute("SELECT * FROM memory_entries WHERE scope=? AND owner=? AND status='active'", (scope, owner)))
    sign = _sign(text)
    ident = secrets.token_hex(12)
    for old in rows:
        if old['ttl'] is not None and old['ttl'] <= now:
            db.execute("UPDATE memory_entries SET status='archived' WHERE id=?", (old['id'],))
            continue
        other = _sign(old['summary'])
        if sign == other:
            merged = sorted(set(tags) | set(json.loads(old['tags'])))[:24]
            db.execute('UPDATE memory_entries SET tags=?,updated_at=?,ttl=?,summary=? WHERE id=?',
                       (json.dumps(merged, ensure_ascii=False), now, ttl, text, old['id']))
            return old['id']
        if sign[0] == other[0] and None not in (sign[1], other[1]):
            db.execute("UPDATE memory_entries SET status='replaced', replaced_by=? WHERE id=?", (ident, old['id']))
    db.execute('INSERT INTO memory_entries(id,scope,owner,task_id,tags,summary,updated_at,ttl) VALUES(?,?,?,?,?,?,?,?)',
               (ident, scope, owner, task_id, json.dumps(tags, ensure_ascii=False), text, now, ttl))
    return ident


def upsert_entry(store, scope, owner, summary, *, tags=(), task_id='', ttl=None):
    """ttl 为到期时间戳；任务白板只允许写入已存在、未终结的实际任务。"""
    require(scope in LABELS and isinstance(owner, str) and owner.strip(), '记忆范围无效')
    require(isinstance(summary, str) and 0 < len(summary.strip()) <= 1000, '记忆条目须为 1 至 1000 字')
    require(isinstance(tags, (list, tuple)) and len(tags) <= 24 and all(isinstance(t, str) and len(t) <= 100 for t in tags), '标签无效')
    require(ttl is None or (type(ttl) in (float, int) and math.isfinite(ttl) and ttl > 0), '到期时间无效')
    with store.open() as db:
        db.row_factory = sqlite3.Row
        db.execute('BEGIN IMMEDIATE')
        if scope == 'task':
            require(db.execute('SELECT 1 FROM tasks WHERE id=? AND finished=0', (owner,)).fetchone(), '任务不存在或已终结')
            task_id = owner
        ident = _put(db, scope, owner, summary.strip(), sorted(set(tags)), task_id, ttl)
        return _row(db.execute('SELECT * FROM memory_entries WHERE id=?', (ident,)).fetchone())


def atoms(text):
    for line in re.split(r'[\r\n]+|(?<=[。！？；])', text):
        line = line.strip()
        for start in range(0, len(line), 360):
            yield line[start:start + 360]


def condensed(text):
    """整理输出按规则主体去重，冲突时取后出现的新决定。"""
    result = {}
    for atom in atoms(text):
        subject, polarity = _sign(atom)
        result[subject, polarity is None] = atom
    return '\n'.join(result.values())[:8000]


def sync_view(store, rid, view):
    """只在兼容视图发生变化时重建差量，保留未变条目的命中数及过期状态。"""
    with store.open() as db:
        db.row_factory = sqlite3.Row
        digests = {k: hashlib.sha256(v.encode()).hexdigest() for k, v in view.items()}
        known = dict(db.execute('SELECT scope,digest FROM memory_views WHERE room=?', (rid,)))
        if known == digests:
            return
        db.execute('BEGIN IMMEDIATE')
        for scope, digest in digests.items():
            if known.get(scope) == digest:
                continue
            existing = list(db.execute("SELECT * FROM memory_entries WHERE scope=? AND owner=? AND status='active'", (scope, rid)))
            old = {r['summary']: r['id'] for r in existing}
            current = dict.fromkeys(atoms(condensed(view[scope])))
            removed = defaultdict(list)
            for row in existing:
                if row['summary'] not in current:
                    removed[_sign(row['summary'])[0]].append(row)
            keep = set()
            for atom in current:
                if atom not in old:
                    keep.add(_put(db, scope, rid, atom, sorted(_tokens(atom))[:12], rows=removed[_sign(atom)[0]]))
            db.executemany("UPDATE memory_entries SET status='archived' WHERE id=? AND status='active'",
                           [(r['id'],) for rows in removed.values() for r in rows if r['id'] not in keep])
            db.execute('INSERT OR REPLACE INTO memory_views VALUES(?,?,?)', (rid, scope, digest))


def finish_task(db, ident):
    """在任务提交事务内将白板末次快照附给待整理的工作摘要，再退出活动索引。"""
    rows = db.execute("SELECT summary FROM memory_entries WHERE scope='task' AND task_id=? AND status='active' "
                      "AND (ttl IS NULL OR ttl>?) ORDER BY updated_at DESC LIMIT 20", (ident, time.time())).fetchall()
    if rows:
        digest = '\n【任务白板】\n' + '\n'.join(r[0] for r in reversed(rows))[-2000:]
        db.execute("UPDATE memory_jobs SET summary=substr(summary||?,-6000) WHERE task=? AND status='等待中' AND instr(summary,?)=0",
                   (digest, ident, digest))
    db.execute("UPDATE memory_entries SET status='archived' WHERE scope='task' AND task_id=? AND status='active'", (ident,))


def cleanup(store):
    with store.open() as db:
        now = time.time()
        db.execute("""UPDATE memory_entries SET status='archived' WHERE status='active' AND
                      (ttl<=? OR (scope IN ('work','persona','project') AND hit_count=0 AND updated_at<?)
                      OR (scope='task' AND NOT EXISTS (SELECT 1 FROM tasks WHERE id=task_id AND finished=0)))""",
                   (now, now - 180 * DAY))


def organization(store, graph):
    """从当前职责、实际有效授权和近 60 项任务的履约记录刷新协作图谱。"""
    rooms = {r['id']: r for r in graph['rooms'] if r['id'] != 'main' and not r.get('portal')}
    actions = dict(send='发送', delegate='委派', review='提审', notice='通知', supervise='监督')
    links = defaultdict(list)
    for a, b in graph['edges']:
        for source, target in ((a, b), (b, a)):
            if source not in rooms or target not in rooms:
                continue
            verbs = [label for key, label in actions.items() if relations.allowed(graph, source, target, key)]
            if verbs:
                links[target].append(rooms[source]['name'] + '→' + '/'.join(verbs))
    stats = defaultdict(Counter)
    with store.open() as db:
        db.row_factory = sqlite3.Row
        # 在办任务由原始交付回执通知；不把同一次分支完成再计入主管历史前缀。
        for row in db.execute('SELECT snapshot FROM tasks WHERE finished=1 ORDER BY updated DESC LIMIT 60'):
            for n in json.loads(row[0])['nodes']:
                stats[n['target']][n['state']] += 1
        db.execute('BEGIN IMMEDIATE')
        current = {r['owner']: r for r in db.execute("SELECT * FROM memory_entries WHERE scope='organization' AND status='active'")}
        for rid in rooms.keys() | current.keys():
            old, room = current.get(rid), rooms.get(rid)
            if room:
                c = stats[rid]
                text = (f"{room['name']}：{(room.get('memory') or '未填职责')[:120]}；履约完成{c['已完成'] + c['已接收']}，"
                        f"失败{c['失败'] + c['已中断']}，部分完成{c['部分完成']}；" + '、'.join(links[rid]))
                if old and old['summary'] == text:
                    continue
            if old and room:
                db.execute('UPDATE memory_entries SET summary=?,tags=?,updated_at=? WHERE id=?',
                           (text, json.dumps([room['name']], ensure_ascii=False), time.time(), old['id']))
            elif old:
                db.execute("UPDATE memory_entries SET status='archived' WHERE id=?", (old['id'],))
            else:
                _put(db, 'organization', rid, text, [room['name']], rows=[])


def list_entries(store, *, scope='', owner='', include_archived=False, limit=120, query=''):
    """管理视图只检索，不计入模型命中次数。"""
    require(not scope or scope in LABELS, '未知记忆类型')
    where, args = [], []
    for key, value in (('scope', scope), ('owner', owner)):
        if value:
            where.append(key + '=?')
            args.append(value)
    if not include_archived:
        where.append("status='active' AND (ttl IS NULL OR ttl>?)")
        args.append(time.time())
    if query:
        where.append("instr(lower(summary || ' ' || tags),lower(?))>0")
        args.append(query)
    clause = ' WHERE ' + ' AND '.join(where) if where else ''
    with store.open() as db:
        db.row_factory = sqlite3.Row
        return [_row(r) for r in db.execute('SELECT * FROM memory_entries' + clause + ' ORDER BY updated_at DESC LIMIT ?',
                                            (*args, min(500, max(1, int(limit)))))]


def _line(item):
    return '【' + LABELS[item['scope']] + '】' + item['summary']


def search_entries(store, query='', *, room_id='', task_id='', scopes=None, top_k=8, budget_tokens=900,
                   mounts=(), room_name='', colleagues=()):
    """先在数据库隔离员工和任务，再按标签、路径、指令与目标员工加权，含标题和换行计费。"""
    requested = _tokens(query)
    folders = _tokens(' '.join(Path(p).name for p in mounts))
    target = _tokens(room_name + ' ' + room_id)
    allowed = set(scopes if scopes is not None else LABELS)
    scored = []
    with store.open() as db:
        db.row_factory = sqlite3.Row
        rows = db.execute("""SELECT * FROM memory_entries WHERE status='active' AND (ttl IS NULL OR ttl>?) AND
                           ((scope IN ('work','persona') AND owner=?) OR (scope='task' AND task_id=?)
                           OR scope IN ('project','organization'))""", (time.time(), room_id, task_id))
        for row in rows:
            scope = row['scope']
            if scope not in allowed or (scope == 'organization' and row['owner'] not in colleagues):
                continue
            item = _row(row)
            tags = _tokens(' '.join(item['tags']))
            words = _tokens(item['summary'])
            shared = words | tags
            score = (4 * len(requested & words) + 7 * len(requested & tags) + 5 * len(folders & shared)
                     + 3 * len(target & shared))
            if scope == 'organization':
                score += 12
            elif scope == 'task':
                score += 14
            elif scope == 'persona':
                score += 3
            elif scope == 'work':
                score += 1
            if score or not requested:
                item['score'] = score
                scored.append(item)
        scored.sort(key=lambda i: (i['score'], i['updated_at']), reverse=True)
        result, remaining = [], int(budget_tokens)
        for item in scored:
            if len(result) >= top_k or remaining <= 0:
                break
            cost = metering.estimate(_line(item) + '\n')
            if cost > remaining:
                if result or remaining < 16:
                    continue
                lo, hi = 0, len(item['summary'])
                while lo < hi:
                    mid = (lo + hi + 1) // 2
                    if metering.estimate(_line(dict(item, summary=item['summary'][:mid] + '…')) + '\n') <= remaining:
                        lo = mid
                    else:
                        hi = mid - 1
                item['summary'] = item['summary'][:lo] + '…'
            remaining -= cost
            result.append(item)
        db.executemany('UPDATE memory_entries SET hit_count=hit_count+1 WHERE id=?', [(i['id'],) for i in result])
    return result


def render(items):
    return '\n'.join(map(_line, items))


def whiteboard(store, task_id, query=''):
    return render(search_entries(store, str(query), task_id=task_id, scopes=['task']))
