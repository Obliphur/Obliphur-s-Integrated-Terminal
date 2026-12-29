"""P37：精确文本编辑、批次预检、只读差异和可恢复的文件操作。"""
from bisect import bisect_left
import codecs
from dataclasses import dataclass
import json
from pathlib import Path
import re

from . import areas, files_flow, workspace
from .board import require


SIGNATURES = {
    'edit_file': 'folder?,path,edits,version?',
    'apply_patch': 'folder?,files',
    'file_diff': 'folder?,path?,edits?,version?,files?,other_path?,other_folder?,revision_id?',
    'file_manage': 'action,folder?,path,destination?,destination_folder?,version?,revision_id?',
}
DESCRIPTIONS = {
    'edit_file': '先 read_file，再按原文一次替换 edits=[{oldText,newText}]。旧片段须唯一且互不重叠；插入请保留锚点，删除用空 newText。节选须传该次 version，文本限 2 MiB',
    'apply_patch': '一次预检和审批多文件原文替换，files=[{path,folder?,edits:[{oldText,newText}],version?}]。每个文件须先读取，只能列一次',
    'file_diff': '只读预览：传 path 和 edits 或传 files 预览补丁；传 path 和 other_path 比较文件；仅 path 查看本任务最近差异，可指定 revision_id',
    'file_manage': 'stat 查属性；mkdir 建单层目录；copy/move 到未占用的 destination，rename 的 destination 是同目录新文件名；delete 只删可恢复文本；restore 按本任务删除记录恢复到空缺原址，可传 revision_id。源文件先全文读取',
}
_EDITS = dict(type='array', minItems=1, maxItems=64, items=dict(
    type='object', required=['oldText', 'newText'], additionalProperties=False,
    properties=dict(oldText=dict(type='string', minLength=1), newText=dict(type='string'))))
_FILES = dict(type='array', minItems=1, maxItems=16, items=dict(
    type='object', required=['path', 'edits'], additionalProperties=False,
    properties=dict(folder=dict(type='string'), path=dict(type='string'), edits=_EDITS, version=dict(type='string'))))
_ACTIONS = ('stat', 'mkdir', 'copy', 'move', 'rename', 'delete', 'restore')
PARAM_SPECS = {
    ('edit_file', 'edits'): _EDITS, ('apply_patch', 'files'): _FILES,
    ('file_diff', 'edits'): _EDITS, ('file_diff', 'files'): _FILES,
    ('file_manage', 'action'): dict(type='string', enum=list(_ACTIONS)),
}


class Result(str):
    """回执只来自本次提交的计划，绝不事后重读路径推断成功版本。"""

    def __new__(cls, text, changes=()):
        result = super().__new__(cls, text)
        result.changes = list(changes)
        return result


# 与 files_flow.snapshot、file_restore._content 共用同一个可逆上限。
_MAX_BYTES = files_flow.MAX_SNAPSHOT


def _resolve(room, folder, name):
    require(isinstance(folder, str) and isinstance(name, str) and name.strip() and len(name) <= 2048 and name.isprintable(),
            '请提供有效的路径和目录编号')
    ref = Path(name)
    require('..' not in ref.parts and not name.startswith(('\\', '//')) and ':' not in name[len(ref.drive):],
            '请提供本机路径，不接受上级目录或备用数据流')
    path = workspace.resolve(room, name, folder)
    # 即使是 L5，delete/rename 也不能在用户要求操作链接时删除链接指向的文件。
    raw = ref if ref.is_absolute() else workspace.root(room, folder) / ref
    require(raw == path and not raw.is_symlink(), '不能经链接操作文件')
    return path


def _text(data):
    require(data is not None and len(data) <= _MAX_BYTES and b'\0' not in data, '仅支持 2 MiB 以内的 UTF-8 文本')
    return data.decode('utf-8-sig')


def _lf(value):
    return value.replace('\r\n', '\n').replace('\r', '\n')


def _edit(before, edits):
    require(isinstance(edits, list) and 1 <= len(edits) <= 64, '每个文件请提供 1 至 64 个 edits')
    raw = _text(before)
    text = _lf(raw)
    spans = []
    proposed = 0
    for item in edits:
        require(isinstance(item, dict) and set(item) == {'oldText', 'newText'} and
                all(isinstance(s, str) and '\0' not in s for s in item.values()), 'edits 需要 oldText、newText 字符串')
        proposed += len(item['newText'])
        require(proposed <= _MAX_BYTES and len(item['oldText']) <= _MAX_BYTES, '编辑文本超过 2 MiB')
        old, new = _lf(item['oldText']), _lf(item['newText'])
        require(old, 'oldText 不能为空；插入请保留唯一原文锚点')
        start = text.find(old)
        require(start >= 0, '找不到 oldText，请重新读取原文')
        require(text.find(old, start + 1) < 0, 'oldText 命中多处，请补充唯一上下文')
        spans.append((start, start + len(old), new))
    # read_file 统一为 LF。仅转换命中片段的换行，原文其他区域（包括混合行尾）逐字保留。
    crlf = [m.start() - i for i, m in enumerate(re.finditer('\r\n', raw))]
    cursor = pos = 0
    parts = []
    for start, stop, new in sorted(spans):
        require(start >= cursor, '多处 edits 相互重叠，请合并为一处')
        a = start + bisect_left(crlf, start)
        b = stop + bisect_left(crlf, stop)
        parts.append(raw[pos:a])
        if new == text[start:stop]:
            new = raw[a:b]
        elif '\n' in new:
            newline = re.search(r'\r\n|[\r\n]', raw[a:]) or re.search(r'\r\n|[\r\n]', raw)
            if newline:
                new = new.replace('\n', newline[0])
        parts.append(new)
        cursor, pos = stop, b
    parts.append(raw[pos:])
    after = (codecs.BOM_UTF8 if before.startswith(codecs.BOM_UTF8) else b'') + ''.join(parts).encode()
    require(len(after) <= _MAX_BYTES, '编辑结果超出文件历史可回退范围（2 MiB）')
    return after


def _baseline(path, data, args, versions, *, partial_ok=False):
    """客户端给出的摘要只作条件，不凭它签发全文写入权限。"""
    key = workspace.version_key(path)
    sha = files_flow.version(data)
    if data is None or ('version' in args and args['version'] != sha):
        raise files_flow.FileConflict(path)
    if versions.get(key) == sha and not versions.get('reread:' + key):
        return False
    if partial_ok and args.get('version') == sha and versions.get('partial:' + key) == sha:
        return True
    raise files_flow.FileConflict(path)


@dataclass
class _File:
    folder: str
    name: str
    path: Path
    before: bytes | None
    after: bytes | None
    partial: bool = False
    restore_id: str = ''

    def receipt(self):
        return dict(folder=self.folder, path=self.name, before_sha=files_flow.version(self.before),
                    after_sha=files_flow.version(self.after))

    def detail(self, *, preview=False):
        header = self.receipt()
        if not preview:
            header['target'] = str(self.path)
        if self.restore_id:
            header['revision_id'] = self.restore_id
        diff = (files_flow.difference(self.name, self.before, self.after)
                if self.before != self.after else '没有变化')
        return json.dumps(header, ensure_ascii=False) + '\n' + diff

    def verify(self, room, *, committed=False):
        expected = self.after if committed else self.before
        try:
            if _resolve(room, self.folder, self.name) == self.path and files_flow.snapshot(self.path) == expected:
                workspace.require_writable(room, self.path)
                return
        except (ValueError, OSError) as exc:
            raise files_flow.FileConflict(self.path) from exc
        raise files_flow.FileConflict(self.path)

    def apply(self, room, store, meta, *, undo=False):
        self.verify(room, committed=undo)
        before, after = (self.after, self.before) if undo else (self.before, self.after)
        files_flow.change(store, meta, room, self.folder, self.path, before, after, exclusive=True)


def _patch(room, args, versions, *, preview=False):
    entries = args.get('files', [args])
    require('files' not in args or args.keys() <= {'files', 'folder'}, '批次参数只接受 files 和默认 folder')
    require(isinstance(entries, list) and 1 <= len(entries) <= 16, '请提供 1 至 16 个文件')
    plan, seen = [], set()
    for entry in entries:
        require(isinstance(entry, dict) and set(entry) <= {'folder', 'path', 'edits', 'version'}, '文件条目参数无效')
        folder, name = entry.get('folder', args.get('folder', '')), entry.get('path')
        path = _resolve(room, folder, name)
        require(path not in seen, '同一文件不能重复提交')
        seen.add(path)
        if not preview:
            workspace.require_writable(room, path)
        before = files_flow.snapshot(path)
        if preview:
            partial = False
            if 'version' in entry and entry['version'] != files_flow.version(before):
                raise files_flow.FileConflict(path)
        else:
            partial = _baseline(path, before, entry, versions, partial_ok=True)
        after = _edit(before, entry.get('edits'))
        require(len(after)+sum(len(i.after or b'') for i in plan)<=8*1024*1024,'批次过大，请分批提交')
        plan.append(_File(folder, name, path, before, after, partial))
    return plan


def _revision(room, store, meta, folder, path, ident='', *, restore=False):
    """按已授权的真实路径及当前任务、员工核对历史，不信任模型给出的历史编号。"""
    require(store and meta, '需要任务文件历史')
    base, rel = workspace.location(room, folder, path)
    if not ident:
        rows = store.file_revisions(meta['task_id'], area_folder=str(base or ''), rel_path=rel, limit=1)
        require(rows, '本任务没有该文件的历史')
        ident = rows[0]['id']
    rev = store.file_revision(ident, meta['task_id'])
    require(rev['room_id'] == meta['room_id'] and rev['area_folder'] == str(base or '') and rev['rel_path'] == rel,
            '文件历史与当前员工或路径不匹配')
    if restore:
        require(rev['after_sha'] == 'MISSING' and rev['before_sha'] != 'MISSING', '只能恢复已删除的文件')
        store.file_window(meta['task_id'], ident)  # 拒绝后续任务或本任务的新修改，包括改回相同摘要。
    return rev


def _diff(room, args, store, meta):
    modes = {'files', 'edits', 'other_path', 'revision_id'} & args.keys()
    require(len(modes) <= 1, '请指定一种差异来源')
    if 'files' in modes or 'edits' in modes:
        return Result('\n'.join(p.detail(preview=True) for p in _patch(room, args, {}, preview=True)))
    folder, name = args.get('folder', ''), args.get('path')
    path = _resolve(room, folder, name)
    if 'other_path' in modes:
        other = _resolve(room, args.get('other_folder', folder), args['other_path'])
        a, b = files_flow.snapshot(path), files_flow.snapshot(other)
        _text(a)
        _text(b)
        return Result(_File(folder, name, path, a, b).detail(preview=True))
    rev = _revision(room, store, meta, folder, path, args.get('revision_id'))
    return Result(rev['diff_text'])


def _manage(room, args, store, meta, versions):
    action = args['action']
    folder, name = args.get('folder', ''), args.get('path')
    path = _resolve(room, folder, name)
    workspace.require_writable(room, path)
    before = files_flow.snapshot(path)
    if action == 'restore':
        require(before is None, '只可恢复到空缺的原路径')
        rev = _revision(room, store, meta, folder, path, args.get('revision_id'), restore=True)
        from .file_restore import _content
        after = _content(rev, 'before')
        _text(after)
        return [_File(folder, name, path, None, after, restore_id=rev['id'])]
    _baseline(path, before, args, versions)
    _text(before)
    source = _File(folder, name, path, before, before if action == 'copy' else None)
    if action == 'delete':
        return [source]
    dest = args.get('destination')
    dest_folder = args.get('destination_folder', folder)
    if action == 'rename':
        require(isinstance(dest, str) and dest and Path(dest).name == dest and dest_folder == folder,
                'rename 只接受同目录的新文件名')
        dest = str(Path(name).with_name(dest))
    target = _resolve(room, dest_folder, dest)
    workspace.require_writable(room, target)
    require(target != path and not target.exists(), '目标已存在，不能覆盖')
    # 先独占创建新文件，后移除原文件。复制的原文件也参加审批和整组复验，但不记写入。
    return [_File(dest_folder, dest, target, None, before), source]


def _commit(room, store, meta, plan):
    with files_flow._lock:
        for item in plan:
            item.verify(room)
            if item.restore_id:
                _revision(room, store, meta, item.folder, item.path, item.restore_id, restore=True)
        done = []
        try:
            for item in plan:
                if item.before != item.after:
                    item.apply(room, store, meta)
                    done.append(item)
            for item in plan:
                item.verify(room, committed=True)
        except Exception as exc:
            pending = []
            for item in reversed(done):
                try:
                    # 与任务回退一致：补偿也记历史，绝不能覆盖别人刚写入的版本。
                    item.apply(room, store, meta, undo=True)
                except Exception:
                    pending.append(item.name)
            if pending:
                raise ValueError('写入中断，以下文件未能自动恢复，请核对文件历史：' + '、'.join(pending)) from exc
            if done:
                raise ValueError('写入中断，已恢复本次已改文件：' + str(exc)) from exc
            raise
    return done


def _authorize(room, approve, begin_write, title, detail):
    # 绝不单靠 write_grant 放行。运行时 approve 核对完整 title、detail 并一次性消费授权。
    level, mounts = room['level'], tuple(room.get('mounts', ()))
    if level == areas.FULL_ACCESS:
        if begin_write:
            begin_write()
    else:
        require(approve and approve(title, detail), '用户拒绝文件操作')
    require(room.get('level') == level and tuple(room.get('mounts', ())) == mounts and not room.get('deny_files'),
            '工作区权限已变化，请重新确认')


def _directory(room, args, approve, begin_write):
    folder, name = args.get('folder', ''), args.get('path')
    path = _resolve(room, folder, name)
    require(path.parent.is_dir() and not path.exists(), '只可在已有父目录创建新目录')
    _authorize(room, approve, begin_write, '创建目录 ' + str(path), 'MISSING → DIRECTORY')
    with files_flow._lock:
        require(room['level'] >= 2 and _resolve(room, folder, name) == path and not path.exists(), '目录或权限已改变')
        path.mkdir()
    return Result('已创建目录 ' + name, [dict(folder=folder, path=name, before_sha='MISSING', after_sha='DIRECTORY')])


def execute(room, name, args, approve, revision_store=None, revision_meta=None, *,
            file_versions=None, begin_write=None, write_grant=None) -> Result:
    require(isinstance(name, str) and name in SIGNATURES and isinstance(args, dict), '文件工具或参数无效')
    require(args.keys() <= set(SIGNATURES[name].replace('?', '').split(',')), '不支持额外参数：' + SIGNATURES[name])
    require(areas.valid_level(room.get('level')) and room['level'] >= 1 and not room.get('deny_files'), '需要文件读取权限')
    if name == 'file_diff':
        return _diff(room, args, revision_store, revision_meta)
    if name == 'file_manage':
        action = args.get('action')
        require(action in _ACTIONS, '不支持该文件操作')
        if action not in ('copy', 'move', 'rename'):
            require('destination' not in args and 'destination_folder' not in args, '此操作不接受目标路径')
        require('revision_id' not in args or action == 'restore', '仅恢复文件可指定历史编号')
        require('version' not in args or action in ('copy', 'move', 'rename', 'delete'), '此操作不接受文件版本')
        if action == 'stat':
            path = _resolve(room, args.get('folder', ''), args.get('path'))
            kind = 'directory' if path.is_dir() else 'file' if path.is_file() else 'missing'
            info = dict(path=args['path'], type=kind, exists=kind != 'missing')
            if info['exists']:
                stat = path.stat()
                info.update(size=stat.st_size, mtime_ns=stat.st_mtime_ns)
            return Result(json.dumps(info, ensure_ascii=False))
    require(room['level'] >= 2 and revision_store and revision_meta, '需要文件写入权限和任务历史')
    versions = file_versions if file_versions is not None else {}
    if name == 'file_manage':
        if action == 'mkdir':
            return _directory(room, args, approve, begin_write)
        plan = _manage(room, args, revision_store, revision_meta, versions)
        title = '文件操作 ' + action
    else:
        require((name == 'apply_patch') == ('files' in args), 'apply_patch 请传 files，edit_file 请传 path、edits')
        plan = _patch(room, args, versions)
        title = '精确编辑文件' if name == 'edit_file' else '批量应用补丁'
    if not any(item.before != item.after for item in plan):
        return Result('没有变化')
    detail = '\n'.join(item.detail() for item in plan)
    # 删除无需额外授权等级，但即使是 L5 也要让用户确认一次准确的文件版本和差异。
    if room['level'] == areas.FULL_ACCESS and name == 'file_manage' and args.get('action') == 'delete':
        require(approve and approve(title, detail), '用户拒绝删除文件')
    else:
        _authorize(room, approve, begin_write, title, detail)
    done = _commit(room, revision_store, revision_meta, plan)
    changes = []
    for item in done:
        key = workspace.version_key(item.path)
        receipt = item.receipt()
        versions.pop('partial:' + key, None)
        versions.pop('reread:' + key, None)
        if item.partial or item.restore_id:
            # 从未读过全文：局部修改或恢复成功也不得使后续 write_file 获得覆盖权限。
            versions.pop(key, None)
            versions['reread:' + key] = True
        else:
            versions[key] = receipt['after_sha']
        changes.append(receipt)
    return Result('已完成 ' + title + '\n' + json.dumps(changes, ensure_ascii=False), changes)
