"""文件历史、画布文件请求与任务内只读交接。"""
import difflib
import hashlib
import json
import os
from pathlib import Path
import threading
import time

import tempstore
from . import areas, artifacts, relations, tasks, workspace
from .board import require

_lock = threading.RLock()


class FileConflict(ValueError):
    """写入基线不符，目标尚未被本次操作修改。"""

    def __init__(self, path):
        super().__init__(f'文件版本冲突：{path.name} 未读取或已改变。请用 read_file 重新读取并合并最新内容后再写入。')


def version(data):
    return 'MISSING' if data is None else hashlib.sha256(data).hexdigest()


MAX_SNAPSHOT = 2 * 1024 * 1024
MAX_IMAGE = 8 * 1024 * 1024
PNG = bytes.fromhex("89504e470d0a1a0a")


def snapshot(path, *, image=False):
    if not path.exists():
        return None
    limit = MAX_IMAGE if image and path.suffix.lower() == '.png' else MAX_SNAPSHOT
    require(path.is_file() and path.stat().st_size <= limit and path.stat().st_nlink == 1, '目标不是普通文件、过大或为硬链接')
    with path.open("rb") as stream:
        data=stream.read(limit+1)
    require(len(data)<=limit,"文件读取期间超出历史容量")
    return data


def difference(rel, before, after):
    if any(data and data.startswith(PNG) for data in (before, after)):
        return f'{rel} · PNG 图片 · {len(before or b"")} → {len(after or b"")} 字节'
    lines = lambda data: (data or b'').decode('utf8').splitlines(True)
    return ''.join(line if line.endswith('\n') else line+'\n\\ 行尾无换行\n' for line in
                   difflib.unified_diff(lines(before), lines(after), fromfile=rel if before is not None else '/dev/null',
                                        tofile=rel if after is not None else '/dev/null')) or '空文件变更'


def change(store, meta, scope, alias, path, before, after, approve=None, *, merged=False, exclusive=False):
    folder, rel = workspace.location(scope, alias, path)

    def verify():
        reference = str(path) if scope.get('level') == areas.FULL_ACCESS else rel
        try:
            if workspace.resolve(scope, reference, alias) == path and snapshot(path, image=bool(before and before.startswith(PNG))) == before:
                return
        except (ValueError, OSError) as exc:
            raise FileConflict(path) from exc
        raise FileConflict(path)

    if before == after:
        with _lock:
            verify()
        return '没有变化'
    diff = difference(rel, before, after)
    if approve is not None:
        # 仅比对统一差异不够：上下文之外的并发修改也必须使旧审批失效。
        detail = ('三方合并\n' if merged else '') + f'{version(before)} → {version(after)}\n{diff}'
        require(approve('写入文件 '+str(path), detail), '用户拒绝写入')
    with _lock:
        verify()
        tmp = None
        ident = None
        try:
            if after is not None:
                # 必须与目标同卷，使用 tempstore 创建同目录原子替换文件。
                fd, tmp = tempstore.mkstemp(str(path.parent), prefix='.oit-edit-')
                with os.fdopen(fd, 'wb') as out:
                    out.write(after)
                    out.flush()
                    os.fsync(out.fileno())
            ident = store.record_file_revision(**meta, area_folder=str(folder or ''), rel_path=rel,
                                                before=before, after=after, diff_text=diff)
            verify()
            if after is None:
                path.unlink()
            elif exclusive and before is None:
                # 复制、移动和恢复要求目标空缺；即使末次核对后有人抢建也不能覆盖。
                if os.name == 'nt':
                    os.rename(tmp, path)
                    tmp = None
                else:
                    os.link(tmp, path)  # 同目录临时链接由 finally 清除
            else:
                os.replace(tmp, path)
                tmp = None
        except Exception:
            if ident:
                with store.open() as db:
                    db.execute('DELETE FROM file_revisions WHERE id=?', (ident,))
            raise
        finally:
            if tmp:
                Path(tmp).unlink(missing_ok=True)
    return '已写入 '+rel


def room_scope(graph, rid):
    r = next((r for r in graph['rooms'] if r['id'] == rid), None)
    require(r, '员工不存在')
    return areas.effective(graph, r)


def request(store, graph, req):
    op = req['op']
    require(req.get('revision', graph['revision']) == graph['revision'], '请刷新画布')
    if op in ('file_revision', 'file_rollback', 'task_file_preview', 'task_file_rollback'):
        from . import file_restore
        with _lock:
            return file_restore.request(store, graph, req)
    if op == 'file_revisions' and req.get('task'):
        return dict(rows=store.file_revisions(req['task']))
    if req.get('area'):
        area = next((a for a in graph.get('areas', []) if a['id'] == req['area']), None)
        require(area, '工作区不存在')
        scope = dict(mounts=area['folders'])
    else:
        scope = room_scope(graph, req.get('room'))
    alias, path = req.get('folder',''), req.get('path','')
    if op == 'workspace_tree':
        return workspace.list_tree(scope, alias, path, offset=req.get('offset',0))
    if op == 'workspace_preview':
        if not alias and len(scope['mounts']) > 1 and not (scope.get('level') == areas.FULL_ACCESS and Path(path).is_absolute()):
            return dict(choices=areas.aliases(scope))
        return workspace.preview(scope, alias, path, thumbnail=req.get('thumbnail') is True)
    base, rel = workspace.location(scope, alias, workspace.resolve(scope, path, alias))
    return dict(rows=store.file_revisions('', area_folder=str(base or ''), rel_path=rel))


def handoff(store, graph, task, source, dest, args, artifact=False):
    require(relations.allowed(graph, source, dest, 'send') and dest != 'main', '未授权交接')
    recipient = room_scope(graph, dest)
    require(not recipient.get('portal') and recipient.get('mode','controlled') == 'controlled', '仅支持受控员工')
    require(recipient.get('overrides',{}).get(source,recipient.get('policy')) != 'receive', '接收方仅接收通知，不能读取交接包')
    aid = args.get('artifact_id','') if artifact else ''
    if artifact:
        obj = artifacts.get(store, aid, task_id=task)
        require(obj['room'] == source, '只能交接该员工成果')
        label, content = obj['name'], obj['content']
    else:
        scope = room_scope(graph, source)
        label = args['path']
        content = workspace.execute(scope, 'read_file', dict(path=label, folder=args.get('folder', ''), fresh=True), None)
        require(getattr(content,'complete',True),'文件过大，不能把节选作为完整文件交接')
    ident = tasks.uid()
    with store.open() as db:
        require(db.execute('SELECT 1 FROM tasks WHERE id=? AND finished=0',(task,)).fetchone(), '任务已结束')
        db.execute('INSERT INTO task_handoffs VALUES(?,?,?,?,?,?,?,?)',
                   (ident,task,source,dest,label,aid,json.dumps(dict(name=label,content=content),ensure_ascii=False),time.time()))
    return ident


class HandoffResult(str):
    def __new__(cls, text, rel_path='', folder=''):
        obj = super().__new__(cls, text)
        obj.rel_path = str(rel_path or '')
        obj.folder = str(folder or '')
        return obj


def read_handoff(store, graph, task, dest, ident):
    with store.open() as db:
        row = db.execute('''SELECT h.source_room,h.bundle,h.rel_path FROM task_handoffs h JOIN tasks t ON h.task_id=t.id
                            WHERE h.id=? AND t.id=? AND t.finished=0 AND h.target_room=?''',(ident,task,dest)).fetchone()
    require(row and relations.allowed(graph,row[0],dest,'send'), '交接包已失效或未授权')
    return HandoffResult(row[1], rel_path=row[2] or '')
