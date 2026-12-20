"""双端课时和复习资料的合并规则，与安卓 CourseSync 保持一致。"""
import copy
import time
import uuid


def stamp(row, key='sync_rev'):
    """毫秒相同时沿用本条记录的逻辑时钟，并用随机后缀裁决离线并发。"""
    old = str(row.get(key, '')).partition('-')[0]
    tick = max(time.time_ns() // 1_000_000, int(old) + 1 if old.isascii() and old.isdigit() and len(old) <= 13 else 0)
    row[key] = f'{tick:013d}-{uuid.uuid4().hex}'


def merge_lesson(local, remote):
    # 每次主动重置开启一轮新进度。同一轮仍保留较高的完成状态。
    rank = {'todo': 0, 'in_progress': 1, 'done': 2}
    reset = str(remote.get('reset_rev') or '')
    previous = str(local.get('reset_rev') or '')
    status = remote.get('status') or 'todo'
    fresh = reset > previous
    changed = False
    if status in rank and (fresh or (reset == previous and rank[status] > rank.get(local.get('status'), 0))):
        local.update(status=status, reset_rev=reset,
                     completed_at=str(remote.get('completed_at') or '') if status == 'done' else '',
                     passed_by=str(remote.get('passed_by') or '') if status == 'done' else '')
        changed = True
    reviews = int(remote.get('review_count') or 0)
    if reviews > int(local.get('review_count') or 0):
        local['review_count'] = reviews
        changed = True
    newer = str(remote.get('updated_at') or '') > str(local.get('updated_at') or '')
    rev = str(remote.get('note_rev') or '')
    note = str(remote.get('note') or '')[:2000]
    prior = str(local.get('note_rev') or '')
    if rev > prior or (not rev and not prior and note.strip() and (newer or not local.get('note'))):
        local.update(note=note, note_rev=rev)
        changed = True
    if newer:
        local['updated_at'] = remote['updated_at']
    return changed or newer, fresh or (newer and reset == previous)


# 资料有永久唯一编号，删除和毕业仅保留编号，防止旧快照复活记录。
def forget(state, item_id):
    state['learning_removed'] = sorted(set(state.get('learning_removed', [])) | {item_id})


def _buckets(state):
    yield 'triggers', state, 'triggers', 120
    courses = state['courses']
    yield 'expression_bank', courses['english'], 'expression_bank', 80
    for cid in ('music', 'literature', 'english'):
        yield 'weak:' + cid, courses[cid], 'weak_items', 60


def learning_doc(state):
    doc = {name: copy.deepcopy(owner[key]) for name, owner, key, _ in _buckets(state) if owner.get(key)}
    if state.get('learning_removed'):
        doc['removed'] = list(state['learning_removed'])
    return doc


def _order(row):
    return (str(row.get('sync_rev') or ''), str(row.get('updated_at') or row.get('last_ts')
                                               or row.get('created_at') or ''), row['id'])


def merge_learning(state, doc):
    removed = set(state.get('learning_removed', []))
    if isinstance(doc.get('removed'), list):
        removed.update(k for k in doc['removed'] if isinstance(k, str) and 0 < len(k) <= 80)
    changed = sorted(removed) != state.get('learning_removed', [])
    if changed:
        state['learning_removed'] = sorted(removed)
    for name, owner, key, limit in _buckets(state):
        old = owner.get(key) or []
        incoming = doc.get(name)
        items = {}
        for row in old + (incoming if isinstance(incoming, list) else []):
            if not isinstance(row, dict):
                continue
            rid = row.get('id')
            if not isinstance(rid, str) or not 0 < len(rid) <= 80 or rid in removed:
                continue
            if rid not in items or _order(row) > _order(items[rid]):
                items[rid] = row
        if key == 'weak_items':
            rows = sorted(items.values(), key=lambda r: (int(r.get('wrong_count') or 0), _order(r)))[-limit:]
        else:
            field = 'added_at' if key == 'expression_bank' else 'created_at'
            rows = sorted(items.values(), key=lambda r: (str(r.get(field) or ''), _order(r)), reverse=True)[:limit]
        if rows != old:
            owner[key] = copy.deepcopy(rows)
            changed = True
    return changed
