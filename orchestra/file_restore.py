"""任务文件回退：只接受服务端重建的完整计划，失败按逆序补偿。"""
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path

from . import areas, files_flow, workspace
from .board import require


def _target(graph, rev):
    scope = files_flow.room_scope(graph, rev['room_id'])
    require(scope['level'] >= 1, '当前无文件读取权限')
    raw, rel = rev['area_folder'], rev['rel_path']
    alias = ''
    if raw:
        alias = next(('D'+str(i) for i, p in enumerate(scope['mounts'], 1) if Path(p).resolve() == Path(raw)), '')
        require(alias and workspace.root(scope, alias) == Path(raw) and not Path(rel).anchor, '原工作区已解除绑定')
    else:
        require(scope['level'] == areas.FULL_ACCESS and Path(rel).is_absolute(), '跨区文件需要 L5 权限')
    target = workspace.resolve(scope, rel, alias)
    # L5 允许链接，但历史记录指向的是已解析路径，不能把回退重定向到别处。
    require(target == Path(raw) / rel, '历史路径已改变')
    return scope, alias, target


def _content(rev, side):
    text = rev[side + '_content']
    sha = rev[side + '_sha']
    if isinstance(text, bytes):
        require(text.startswith(files_flow.PNG) and len(text) <= files_flow.MAX_IMAGE
                and files_flow.version(text) == sha, '图片历史内容校验失败')
        return text
    data = None if sha == 'MISSING' and text == '' else text.encode()
    require(files_flow.version(data) == sha and len(data or b'') <= files_flow.MAX_SNAPSHOT, '文件历史内容校验失败')
    return data


@dataclass
class _Item:
    path: Path
    original: bytes | None
    current: bytes | None
    rev: dict
    count: int = 1

    @property
    def image(self):
        return any(data and data.startswith(files_flow.PNG) for data in (self.original, self.current))

    def summary(self):
        action = ('无变化' if self.original == self.current else '删除新建文件' if self.original is None
                  else '重新创建' if self.current is None else '恢复修改前版本')
        return dict(path=str(self.path), action=action, count=self.count,
                    current_sha=files_flow.version(self.current), restore_sha=files_flow.version(self.original),
                    diff_text=files_flow.difference(self.rev['rel_path'], self.current, self.original)
                    if self.current != self.original else '')

    def apply(self, store, graph, undo=False):
        scope, alias, path = _target(graph, self.rev)
        workspace.require_writable(scope, path, image=self.image)
        meta = {k:self.rev[k] for k in ('task_id', 'room_id', 'node_id')}
        before, after = self.current, self.original
        if undo:
            before, after = after, before
        files_flow.change(store, meta, scope, alias, path, before, after)


def _plan(store, graph, task, ident=None):
    ids = store.file_window(task, ident)
    files, chain = {}, []
    for key in ids:
        rev = store.file_revision(key, task)
        scope, _, path = _target(graph, rev)
        before, after = _content(rev, 'before'), _content(rev, 'after')
        workspace.require_writable(scope, path, image=isinstance(rev['before_content'], bytes) or isinstance(rev['after_content'], bytes))
        chain.append((key, str(path), rev['room_id'], rev['before_sha'], rev['after_sha']))
        if path in files:
            item = files[path]
            require(item.current == before, '文件历史中有外部修改，不能整组回退')
            item.count += 1
            item.current = after
            item.rev = rev
        else:
            files[path] = _Item(path, before, after, rev)
            require(len(files) <= 32, '文件超过 32 个，请逐条核对')
    _verify(files.values())
    digest = hashlib.sha256(json.dumps([task, graph['revision'], chain]).encode()).hexdigest()
    return list(files.values()), digest


def _verify(items, restored=False):
    for item in items:
        expected = item.original if restored else item.current
        require(files_flow.snapshot(item.path, image=item.image) == expected, f'{item.path.name} 已改变，不能回退')


def _commit(store, graph, items):
    done = []
    try:
        for item in items:
            if item.current != item.original:
                item.apply(store, graph)
                done.append(item)
        _verify(items, restored=True)
    except Exception as exc:
        pending = []
        for item in reversed(done):
            try:
                # 仍需复验回退刚写出的版本，不能覆盖期间他人的外部修改。
                item.apply(store, graph, undo=True)
            except Exception:
                pending.append(str(item.path))
        if pending:
            raise ValueError('回退中断，以下文件未能自动恢复，请核对文件历史：' + '、'.join(pending)) from exc
        if done:
            raise ValueError('回退中断，已恢复本次已改文件：' + str(exc)) from exc
        raise
    return dict(result='已安全回退', count=len(done))


def request(store, graph, req):
    op = req['op']
    if op in ('file_revision', 'file_rollback'):
        rev = store.file_revision(req['id'], req.get('task'))
        if op == 'file_revision':
            _target(graph, rev)
            return dict(diff_text=rev['diff_text'])
        require(req.get('confirm') is True, '回退需要二次确认')
        items, _ = _plan(store, graph, rev['task_id'], rev['id'])
        return _commit(store, graph, items)
    task = req.get('task')
    require(isinstance(task, str) and task and req.get('revision') == graph['revision'], '请刷新任务文件历史')
    items, digest = _plan(store, graph, task)
    if op == 'task_file_preview':
        return dict(plan=digest, files=[item.summary() for item in items],
                    count=sum(item.original != item.current for item in items))
    require(req.get('confirm') is True and req.get('plan') == digest, '请重新预览并确认回退')
    return _commit(store, graph, items)
