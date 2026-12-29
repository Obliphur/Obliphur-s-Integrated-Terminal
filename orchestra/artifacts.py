"""独立成果对象（Artifact）持久化、版本追踪、审核流转与差异对比。"""
import difflib
import hashlib
import secrets
import sqlite3
import time
from .board import require

KINDS = ("text", "code", "design", "report", "file_manifest", "other")
STATUSES = ("草稿", "待审", "已驳回", "已通过", "已交付")
MAX_CONTENT = 200000
MAX_NOTES = 8000


def _row_to_dict(row, include_content=True):
    d = dict(row)
    if not include_content:
        d["size"] = len(d.pop("content", ""))
    return d


def create(store, *, task_id, node_id, room_id, name, content, kind="text", parent="", status="草稿", operation=None):
    name = str(name or "").strip()
    require(0 < len(name) <= 100, "成果名称须在 1 至 100 字之间")
    content = str(content if content is not None else "")
    require(0 < len(content) <= MAX_CONTENT, "成果内容须在 1 至 200000 字之间")
    kind = str(kind or "text").strip()
    require(kind in KINDS, f"不支持的成果类型：{kind}")
    require(status in STATUSES, f"无效的成果状态：{status}")
    parent = str(parent or "").strip()
    ident = (hashlib.sha256(f'{task_id}:{node_id}:{operation}'.encode()).hexdigest()[:24]
             if operation else secrets.token_hex(12))
    now = time.time()
    with store.open() as db:
        db.row_factory = sqlite3.Row
        if operation:
            # 成果和任务快照分开提交。崩溃恰好落在两者之间时重新取得同一版本，不能创建副本。
            db.execute('BEGIN IMMEDIATE')
            old = db.execute('SELECT * FROM artifacts WHERE id=?', (ident,)).fetchone()
            if old:
                expected = dict(task=task_id, node=node_id, name=name, content=content, kind=kind, parent=parent)
                require(all(old[k] == v for k, v in expected.items()), '成果操作与历史不一致，请核对')
                return _row_to_dict(old)
        if parent:
            prow = db.execute("SELECT task, version FROM artifacts WHERE id=?", (parent,)).fetchone()
            require(prow and prow["task"] == task_id, "父版本成果不存在或不属于当前任务")
            version = int(prow["version"]) + 1
        else:
            vmax = db.execute("SELECT COALESCE(MAX(version), 0) FROM artifacts WHERE task=? AND name=?",
                              (task_id, name)).fetchone()[0]
            version = int(vmax) + 1
        db.execute(
            "INSERT INTO artifacts(id,task,node,room,name,kind,version,parent,status,content,review_notes,reviewer,stamp,review_verdict,delivered) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (ident, task_id, node_id, room_id, name, kind, version, parent, status, content, "", "", now, "", 0),
        )
        row = db.execute("SELECT * FROM artifacts WHERE id=?", (ident,)).fetchone()
    return _row_to_dict(row)


def get(store, artifact_id, task_id=None):
    ident = str(artifact_id or "").strip()
    require(bool(ident), "请指定成果编号")
    with store.open() as db:
        db.row_factory = sqlite3.Row
        row = db.execute("SELECT * FROM artifacts WHERE id=?", (ident,)).fetchone()
    require(row is not None, "未找到成果")
    if task_id is not None:
        require(row["task"] == task_id, "无权访问其他任务的成果")
    return _row_to_dict(row)


def list_for_task(store, task_id, include_content=True):
    with store.open() as db:
        db.row_factory = sqlite3.Row
        rows = db.execute("SELECT * FROM artifacts WHERE task=? ORDER BY stamp ASC, rowid ASC",
                          (task_id,)).fetchall()
    return [_row_to_dict(r, include_content=include_content) for r in rows]


def review(store, *, artifact_id, task_id, reviewer_room, verdict, notes=""):
    verdict = str(verdict or "").strip().lower()
    require(verdict in ("approve", "reject"), "审核结论须为 approve 或 reject")
    new_status = "已通过" if verdict == "approve" else "已驳回"
    notes = str(notes or "").strip()[:MAX_NOTES]
    with store.open() as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM artifacts WHERE id=?", (artifact_id,)).fetchone()
        require(row is not None and row["task"] == task_id, "成果不存在或不属于当前任务")
        db.execute(
            "UPDATE artifacts SET status=?, review_verdict=?, delivered=0, reviewer=?, review_notes=? WHERE id=?",
            (new_status, verdict, reviewer_room, notes, artifact_id),
        )
        updated = db.execute("SELECT * FROM artifacts WHERE id=?", (artifact_id,)).fetchone()
    return _row_to_dict(updated)


def _is_rejected(row):
    verdict = row["review_verdict"] if "review_verdict" in row.keys() else ""
    return verdict == "reject" or row["status"] == "已驳回"


def _is_approved(row):
    verdict = row["review_verdict"] if "review_verdict" in row.keys() else ""
    return verdict == "approve" or row["status"] == "已通过"


def deliver(store, artifact_id, task_id, *, require_approved=False):
    ident = str(artifact_id or "").strip()
    require(bool(ident), "请指定成果编号")
    with store.open() as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM artifacts WHERE id=?", (ident,)).fetchone()
        require(row is not None and row["task"] == task_id, "成果不存在或不属于当前任务")
        if _is_rejected(row):
            require(False, "该版本成果已被驳回，请修订新版本并通过审核后再交付")
        if (require_approved or row["status"] == "待审") and not _is_approved(row):
            require(False, "该版本成果尚未审核通过，不能直接交付")
        db.execute("UPDATE artifacts SET status='已交付', delivered=1 WHERE id=?", (ident,))
        updated = db.execute("SELECT * FROM artifacts WHERE id=?", (ident,)).fetchone()
    return _row_to_dict(updated)


def mark_batch_pending(store, artifact_ids, task_id):
    ids = [str(x or "").strip() for x in artifact_ids if str(x or "").strip()]
    if not ids:
        return []
    with store.open() as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN IMMEDIATE")
        rows = []
        for ident in ids:
            row = db.execute("SELECT * FROM artifacts WHERE id=?", (ident,)).fetchone()
            require(row is not None and row["task"] == task_id, "成果不存在或不属于当前任务")
            if _is_rejected(row):
                require(False, "该版本成果已被驳回，请修订新版本后再提审")
            rows.append(row)
        for ident in ids:
            db.execute("UPDATE artifacts SET status='待审' WHERE id=?", (ident,))
        updated = [db.execute("SELECT * FROM artifacts WHERE id=?", (ident,)).fetchone() for ident in ids]
    return [_row_to_dict(r) for r in updated]


def mark_status(store, artifact_id, task_id, status):
    require(status in STATUSES, f"无效的成果状态：{status}")
    if status == "已交付":
        return deliver(store, artifact_id, task_id)
    with store.open() as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM artifacts WHERE id=?", (artifact_id,)).fetchone()
        require(row is not None and row["task"] == task_id, "成果不存在或不属于当前任务")
        if status == "待审" and _is_rejected(row):
            require(False, "该版本成果已被驳回，请修订新版本后再提审")
        db.execute("UPDATE artifacts SET status=? WHERE id=?", (status, artifact_id))
        updated = db.execute("SELECT * FROM artifacts WHERE id=?", (artifact_id,)).fetchone()
    return _row_to_dict(updated)


def diff(store, id_a, id_b, task_id, right_task_id=None):
    other_task = str(right_task_id or "").strip() or task_id
    if other_task != task_id:
        require(store.related(task_id, other_task), "无权跨无关任务对比成果")
    left = get(store, id_a, task_id=task_id)
    right = get(store, id_b, task_id=other_task)
    lines = list(difflib.unified_diff(
        left["content"].splitlines(True),
        right["content"].splitlines(True),
        fromfile=f"{left['name']} v{left['version']} ({left['id'][:6]})",
        tofile=f"{right['name']} v{right['version']} ({right['id'][:6]})",
    ))
    return dict(
        left={k: left[k] for k in ("id", "task", "name", "version", "status", "room")},
        right={k: right[k] for k in ("id", "task", "name", "version", "status", "room")},
        diff="".join(lines) or "内容无差异",
    )
