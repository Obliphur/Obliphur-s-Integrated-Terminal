# -*- coding: utf-8 -*-
"""冷归档的增量目录和只读定位。JSONL 是唯一原文，SQLite 可随时丢弃重建。"""

from contextlib import closing, contextmanager, suppress
from datetime import datetime
import hashlib
import json
import os
import re
import sqlite3
import threading


# 锁只保护短暂的文件读写、索引更新；完整混合检索与模型推理在锁外执行。
LOCK = threading.RLock()
_barriers: dict[str, int] = {}
_MAX_TS = (1 << 63) - 1


def barrier(path: str) -> int:
    """屏障独立于可重建的索引；读失败时不返回旧聊天。"""
    if not path:
        return 0
    with LOCK:
        old = _barriers.get(path, 0)
        try:
            with open(path + '.clear', encoding='ascii') as f:
                return max(old, int(f.read(32)))
        except FileNotFoundError:
            return old
        except (OSError, ValueError):
            return _MAX_TS


def _decode(line: bytes, floor: int) -> dict | None:
    try:
        obj = json.loads(line)
        if not isinstance(obj, dict):
            return None
        ts = int(obj.get('ts') or 0)
        if 'clear_gen' in obj and int(obj['clear_gen']) < floor:
            return None
        if not 0 <= ts < _MAX_TS or (floor and ts <= floor):
            return None
        obj['ts'] = ts
        return obj
    except (OverflowError, TypeError, ValueError):
        return None


def _message(line: bytes, floor: int) -> dict | None:
    row = _decode(line, floor)
    if row and row.get('role') in ('me', 'ai') and row.get('text'):
        return row
    return None


def load(path: str, floor: int, cards: bool = False) -> list[dict]:
    if not path:
        return []
    try:
        with LOCK, open(path, 'rb') as f:
            parse = _decode if cards else _message
            return [row for line in f if (row := parse(line, floor)) and (not cards or row.get('topic'))]
    except OSError:
        return []


def _purge(path: str, floor: int, full: bool) -> None:
    # 从前向后原位保留远端清空之后的记录，不再生成一份含私人对话的明文副本。
    try:
        if not full:
            with open(path, 'r+b') as f:
                end = 0
                while line := f.readline():
                    if _decode(line, floor):
                        cursor = f.tell()
                        if end != cursor - len(line):
                            f.seek(end)
                            f.write(line)
                            f.seek(cursor)
                        end += len(line)
                if end:
                    f.truncate(end)
                    return
        os.remove(path)
    except OSError:
        pass  # 即使文件被占用，所有读路径仍受独立屏障限制。


def clear(path: str, card_path: str, floor: int, full: bool) -> None:
    if not path:
        return
    with LOCK:
        prior = barrier(path)
        if prior == _MAX_TS:
            # 屏障暂不可读时只记下本轮清空请求，避免写入无限时间戳或误删较新的行。
            _barriers[path] = max(_barriers.get(path, 0), floor)
            return
        floor = max(floor, prior)
        _barriers[path] = floor
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path + '.clear', 'w', encoding='ascii') as f:
                f.write(str(floor))
                f.flush()
                os.fsync(f.fileno())
        except OSError:
            pass
        _purge(path, floor, full)
        _purge(card_path, floor, full)
        with suppress(OSError):
            os.remove(path + '.sqlite3')


# 预取保守地匹配实词，寒暄、指代、纯时间短语不作独立触发依据。
_FILLER = re.compile(
    r'还记得|记不记得|有没有|怎么样|怎么了|为什么|能不能|什么|觉得|想到|想起|记得|知道|你好|晚上好|早上好|今天|明天|昨天|'
    r'以前|之前|后来|那天|上次|上回|刚刚|最近|现在|这个|那个|那些|这些|我们|你们|他们|时候|这样|那么|真的|好像|一起|喜欢|'
    r'可以|已经|还是|如果|就是|说过|好吧|谢谢|哈哈|嗯嗯|好的|早安|晚安|然后|一下|想要|关于|那次|有点|好久|好呀|'
    r'下次|刚才|再说|看到|那时|每天|刚好|下午|晚上|上午|早上|这次|听说|其实|咋样|聊聊|那件事|'
    r'[的了呢吗啊吧呀哦嘛哈我你他她它这那在是有就不也都还把被让给和与跟对从到说又很想过着]')
_EN_STOP = set('and your yours you they them this that what when where how can did are was were has have for the with '
               'just again last time hello remember about today yes good morning'.split())


def _terms(text: str, query: bool = False) -> set[str]:
    low = text.lower()
    if query:
        low = _FILLER.sub(' ', low)
    terms = {t for t in re.findall(r'[a-z][a-z0-9_]{2,}', low) if t not in _EN_STOP}
    for run in re.findall(r'[\u3400-\u9fff]+', low):
        terms.update(run[i:i + 2] for i in range(len(run) - 1))
    return terms


def _token(term: str) -> str:
    # FTS 仅持有词项摘要和行号；词项摘要不是加密，不作为保密凭据。
    return hashlib.blake2s(term.encode('utf-8'), digest_size=10).hexdigest()


def _day(row: dict) -> str:
    day = str(row.get('at') or '')[:10]
    if re.fullmatch(r'\d{4}-\d{2}-\d{2}', day):
        return day
    if row['ts']:
        with suppress(OSError, OverflowError, ValueError):
            return datetime.fromtimestamp(row['ts'] / 1000).date().isoformat()
    return ''


def _refresh(db, path: str, floor: int):
    stat = os.stat(path)
    db.execute('CREATE TABLE IF NOT EXISTS meta(size, mtime, floor, total, earliest, latest, version, fts)')
    meta = db.execute('SELECT * FROM meta').fetchone()
    size, mtime = stat.st_size, stat.st_mtime_ns
    if meta and meta[2] == floor and meta[6] == 1 and meta[:2] == (size, mtime):
        return meta
    # OIT 只追加；清空、外部替换/截断、格式更新均令旧的字节偏移失效。
    if meta and meta[2] == floor and meta[6] == 1 and meta[0] < size:
        pos, _, _, total, earliest, latest, _, fts = meta
    else:
        db.execute('DROP TABLE IF EXISTS docs')
        db.execute('DROP TABLE IF EXISTS terms')
        db.execute('CREATE TABLE docs(pos INTEGER PRIMARY KEY, uid TEXT UNIQUE)')
        pos = total = 0
        earliest = latest = ''
        fts = 1
        try:
            db.execute("CREATE VIRTUAL TABLE terms USING fts5(tokens, content='', detail=none)")
        except sqlite3.OperationalError as exc:
            if 'no such module' not in str(exc):
                raise
            fts = 0
    with open(path, 'rb') as f:
        f.seek(pos)
        while line := f.readline():
            row = _message(line, floor)
            # FTS 行号从 1 开始，以便与文件首行的字节偏移 0 对应。
            rid = pos + 1
            pos = f.tell()
            if not row:
                continue
            uid = str(row.get('uid') or '') or None
            if not db.execute('INSERT OR IGNORE INTO docs VALUES(?,?)', (rid, uid)).rowcount:
                continue
            if fts:
                tokens = ' '.join(map(_token, _terms(str(row['text'])[:2000])))
                db.execute('INSERT INTO terms(rowid,tokens) VALUES(?,?)', (rid, tokens))
            total += 1
            day = _day(row)
            if day:
                earliest = min(earliest or day, day)
                latest = max(latest, day)
    meta = (pos, mtime, floor, total, earliest, latest, 1, fts)
    db.execute('DELETE FROM meta')
    db.execute('INSERT INTO meta VALUES(?,?,?,?,?,?,?,?)', meta)
    return meta


@contextmanager
def _index(path: str, floor: int):
    with closing(sqlite3.connect(path + '.sqlite3', timeout=0.25)) as db:
        with db:
            db.execute('PRAGMA temp_store=MEMORY')
            meta = _refresh(db, path, floor)
        yield db, meta


def summary(path: str) -> tuple[int, str]:
    with LOCK:
        if not path or not os.path.isfile(path):
            return 0, ''
        floor = barrier(path)
        try:
            with _index(path, floor) as (_, meta):
                return meta[3], meta[4]
        except (OSError, sqlite3.Error):
            # 索引只用于加速。若数据库损坏，允许下一次访问惰性重建。
            with suppress(OSError):
                os.remove(path + '.sqlite3')
            rows = load(path, floor)
            return len(rows), min((d for row in rows if (d := _day(row))), default='')


def append(path: str, rows: list[dict]) -> int:
    with LOCK:
        floor = barrier(path)
        if floor == _MAX_TS:
            return -1
        seen = set()
        if os.path.isfile(path):
            try:
                with _index(path, floor) as (db, _):
                    for row in rows:
                        uid = row['uid']
                        if uid and db.execute('SELECT 1 FROM docs WHERE uid=?', (uid,)).fetchone():
                            seen.add(uid)
            except (OSError, sqlite3.Error):
                seen = {r.get('uid') for r in load(path, floor)}
        written = 0
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, 'ab') as f:
                for row in rows:
                    uid = row['uid']
                    if (floor and row['ts'] <= floor) or (uid and uid in seen):
                        continue
                    seen.add(uid)
                    f.write((json.dumps(row, ensure_ascii=False) + '\n').encode('utf-8'))
                    written += 1
        except OSError:
            return -1
        # 不把二级索引故障误报为归档写入失败。下次访问自动补齐文件尾部。
        if written:
            summary(path)
        return written


def evidence(path: str, uids) -> list[dict]:
    wanted = list(dict.fromkeys(str(u) for u in uids if u))
    with LOCK:
        if not wanted or not path or not os.path.isfile(path):
            return []
        floor = barrier(path)
        out = []
        try:
            with _index(path, floor) as (db, _), open(path, 'rb') as f:
                for uid in wanted:
                    hit = db.execute('SELECT pos FROM docs WHERE uid=?', (uid,)).fetchone()
                    if hit:
                        f.seek(hit[0] - 1)
                        row = _message(f.readline(), floor)
                        if row and row.get('uid') == uid:
                            out.append(row)
            return out
        except (OSError, sqlite3.Error):
            found = {r.get('uid'): r for r in load(path, floor)}
            return [found[u] for u in wanted if u in found]


def recall(path: str, query: str, limit: int, excluded: set[str]) -> list[dict]:
    query = str(query or '').strip()[:256]
    words = _terms(query, query=True)
    if not words or not path or limit <= 0:
        return []
    # 限制预检索开销。太长的复合请求交给按需调用的混合检索。
    if len(words) > 32:
        return []
    with LOCK:
        if not os.path.isfile(path):
            return []
        floor = barrier(path)
        matches = []
        try:
            with _index(path, floor) as (db, meta), open(path, 'rb') as f:
                if meta[7]:
                    # 优先从尾部取同时命中所有词的消息。即使常见词命中数万条，仍只读取有限的候选。
                    tokens = list(map(_token, words))
                    sql = 'SELECT rowid FROM terms WHERE terms MATCH ? ORDER BY rowid DESC LIMIT 64'
                    hits = db.execute(sql, (' AND '.join(tokens),)).fetchall()
                    if not hits and len(tokens) > 1:
                        hits = db.execute(sql, (' OR '.join(tokens),))
                else:
                    hits = db.execute('SELECT pos FROM docs ORDER BY pos DESC LIMIT 64')
                for (rid,) in hits:
                    f.seek(rid - 1)
                    row = _message(f.readline(), floor)
                    if not row or row.get('uid') in excluded:
                        continue
                    terms = _terms(str(row['text'])[:2000])
                    overlap = len(words & terms)
                    if overlap and (len(words) == 1 or overlap >= max(2, len(words) * .35)):
                        matches.append((overlap, row['ts'], row))
        except (sqlite3.Error, OSError):
            return []
        matches.sort(key=lambda m: (m[0], m[1]), reverse=True)
        return [row for _, _, row in matches[:min(limit, 8)]]
