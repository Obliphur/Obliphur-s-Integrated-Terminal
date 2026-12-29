"""P37.4–7：临时工作区、真实 SQLite 历史、批量补偿、一次审批及安全文件管理。"""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import tempstore
from orchestra import board, edit_tools, files_flow, tasks, workspace


def edit(path, old, new, **extra):
    return dict(path=path, edits=[dict(oldText=old, newText=new)], **extra)


class EditTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=tempstore.path('misc'), prefix='p37-edit-')
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        self.root = root / 'work'
        self.root.mkdir()
        self.store = tasks.Store(root)
        self.meta = dict(task_id=tasks.uid(), node_id=tasks.uid(), room_id='one')
        self.room = dict(level=2, mounts=[str(self.root)])
        self.versions, self.calls, self.effects = {}, [], []
        self.approve = lambda *pair: self.calls.append(pair) is None

    def call(self, name, args, grant=None):
        return edit_tools.execute(self.room, name, args, self.approve, self.store, self.meta,
                                  file_versions=self.versions, begin_write=lambda: self.effects.append(name),
                                  write_grant=grant)

    def manage(self, action, path, **options):
        return self.call('file_manage', dict(action=action, path=path, **options))

    def read(self, name):
        return workspace.execute(self.room, 'read_file', dict(path=name), None, file_versions=self.versions)

    def history(self):
        return self.store.file_revisions(self.meta['task_id'])

    def test_edit(self):
        path = self.root / 'a.txt'
        raw = b'\xef\xbb\xbfaaa\r\nbeta\r\nend\nlast'
        path.write_bytes(raw)
        changes = edit(path.name, 'beta\n', 'beta\ninsert\n')
        changes['edits'].append(dict(oldText='end\n', newText=''))
        preview = self.call('file_diff', changes)
        self.assertIn('+insert', preview)
        self.assertEqual(preview.changes, [])
        self.assertRaises(files_flow.FileConflict, self.call, 'edit_file', dict(changes, version=files_flow.version(raw)))
        self.read(path.name)
        for old in ('aa', '', 'no such string'):
            self.assertRaises(ValueError, self.call, 'edit_file', edit(path.name, old, 'x'))
        self.assertRaises(ValueError, self.call, 'edit_file', dict(changes, edits=changes['edits'] + [dict(oldText='eta', newText='')]))
        self.assertRaises(files_flow.FileConflict, self.call, 'edit_file', dict(changes, version='stale'))
        self.assertFalse(self.call('edit_file', edit(path.name, 'end', 'end')).changes)
        self.assertFalse(self.calls or self.history())
        result = self.call('edit_file', changes)
        self.assertIsInstance(result, str)
        self.assertEqual(path.read_bytes(), b'\xef\xbb\xbfaaa\r\nbeta\r\ninsert\r\nlast')
        self.assertEqual(result.changes[0]['after_sha'], self.history()[0]['after_sha'])
        self.assertIn('-end', self.call('file_diff', dict(path=path.name)))
        self.assertEqual(len(self.calls), 1)
        graph = board.initial()
        graph['areas'] = [dict(x=-300, y=0, w=600, h=200, folders=self.room['mounts'], level=2)]
        files_flow.request(self.store, graph, dict(op='file_rollback', id=self.history()[0]['id'], confirm=True))
        self.assertEqual(path.read_bytes(), raw)

    def test_segment(self):
        path = self.root / 'large.txt'
        raw = b'line\n' * 35000 + b'target\n'
        path.write_bytes(raw)
        key, sha = workspace.version_key(path), files_flow.version(raw)
        change = edit(path.name, 'target', 'done')
        self.assertRaises(files_flow.FileConflict, self.call, 'edit_file', dict(change, version=sha))
        part = workspace.execute(self.room, 'read_file', dict(path=path.name, tail=2), None, file_versions=self.versions)
        self.assertIn('target', part)
        self.assertEqual(part.version, sha)
        self.assertEqual(self.versions['partial:' + key], sha)
        self.assertNotIn(key, self.versions)
        self.assertRaises(files_flow.FileConflict, self.call, 'edit_file', change)
        self.assertRaises(files_flow.FileConflict, self.manage, 'delete', path.name, version=sha)
        self.assertRaises(files_flow.FileConflict, self.call, 'edit_file', dict(change, version='obsolete'))
        result = workspace.execute(self.room, 'edit_file', dict(change, version=part.version), self.approve,
                                   self.store, self.meta, file_versions=self.versions)
        self.assertEqual(path.read_bytes(), raw.replace(b'target', b'done'))
        self.assertEqual(result.changes[0]['after_sha'], files_flow.version(path.read_bytes()))
        self.assertRaises(files_flow.FileConflict, workspace.execute, self.room, 'write_file',
                          dict(path=path.name, content='blind'), self.approve, self.store, self.meta, file_versions=self.versions)
        self.assertEqual(len(self.calls), 1)

    def pair(self):
        a, b = self.root / 'a.md', self.root / 'b.md'
        for path in (a, b):
            path.write_bytes(b'old')
            self.read(path.name)
        return a, b, dict(files=[edit(a.name, 'old', 'A'), edit(b.name, 'old', 'B')])

    def test_batch(self):
        a, b, change = self.pair()
        one, two = change['files']
        for bad in (one, dict(two, path='config_local.py'), edit(b.name, 'missing', 'oops')):
            self.assertRaises(ValueError, self.call, 'apply_patch', dict(files=[one, bad]))
        self.assertFalse(self.calls or self.history())
        self.approve = lambda *pair: self.calls.append(pair) or False
        self.assertRaises(ValueError, self.call, 'apply_patch', change)
        title, detail = self.calls[0]
        self.assertIn('+A', detail)
        self.assertIn('+B', detail)
        self.assertIn(files_flow.version(b'old'), detail)
        self.assertFalse(self.history())
        grant = dict(title=title, detail=detail)
        self.assertRaises(ValueError, self.call, 'apply_patch', change, grant)
        self.approve = lambda *_: b.write_bytes(b'outside') > 0
        self.assertRaises(files_flow.FileConflict, self.call, 'apply_patch', change)
        self.assertEqual(a.read_bytes(), b'old')
        self.assertFalse(self.history())
        self.assertRaises(files_flow.FileConflict, self.call, 'apply_patch', change)
        b.write_bytes(b'old')
        self.approve = lambda *pair: self.calls.append(pair) is None
        self.calls.clear()
        result = self.call('apply_patch', change)
        self.assertEqual(self.calls, [(title, detail)])
        self.assertEqual([entry['path'] for entry in result.changes], ['a.md', 'b.md'])
        self.assertEqual([a.read_bytes(), b.read_bytes()], [b'A', b'B'])
        self.assertEqual(len(self.history()), 2)

    def test_grant_binding(self):
        a = self.root / 'binding.txt'
        original = b'old\n1\n2\n3\n4\n5\n6\nend'
        a.write_bytes(original)
        self.read(a.name)
        proposal = edit(a.name, 'old', 'new')
        grants = []
        def approve(title, detail):
            self.calls.append((title, detail))
            if grants and grants[0] == (title, detail):
                grants.pop()
                return True
            return False
        self.approve = approve
        self.assertRaises(ValueError, self.call, 'edit_file', proposal)
        grants.append(self.calls[0])
        a.write_bytes(original + b'!')  # 统一差异上下文之外的修改也要使审批失效。
        self.read(a.name)
        self.assertRaises(ValueError, self.call, 'edit_file', proposal)
        self.assertNotEqual(self.calls[-1], grants[0])
        a.write_bytes(original)
        self.read(a.name)
        self.call('edit_file', proposal)
        self.assertFalse(grants)
        a.write_bytes(original)
        self.read(a.name)
        self.assertRaises(ValueError, self.call, 'edit_file', proposal,
                          dict(title=self.calls[0][0], detail=self.calls[0][1]))
        self.assertEqual(a.read_bytes(), original)
        self.assertEqual(len(self.history()), 1)

    def test_compensation(self):
        a, b, change = self.pair()
        replace = os.replace
        def fail(src, dst):
            if dst == b:
                if external:
                    a.write_bytes(b'foreign')
                raise OSError('第二个文件失败')
            return replace(src, dst)
        with patch('orchestra.files_flow.os.replace', side_effect=fail):
            for external in (False, True):
                with self.assertRaisesRegex(ValueError, '未能自动恢复' if external else '已恢复'):
                    self.call('apply_patch', change)
                self.assertEqual(a.read_bytes(), b'foreign' if external else b'old')
                self.assertEqual(b.read_bytes(), b'old')
                self.assertFalse(list(self.root.glob('.oit-edit-*')))
        self.assertEqual(len(self.history()), 3)

    def test_manage(self):
        a = self.root / 'a.md'
        raw = b'\xef\xbb\xbfhello\r\n'
        a.write_bytes(raw)
        self.assertEqual(json.loads(self.manage('stat', a.name))['size'], len(raw))
        self.assertRaises(files_flow.FileConflict, self.manage, 'delete', a.name)
        self.read(a.name)
        self.manage('mkdir', 'folder')
        for forbidden in ('.', 'folder', '../x.md', '.hidden', 'credentials.json'):
            self.assertRaises(ValueError, self.manage, 'delete', forbidden)
        for dest in ('a.md', '../copy.md', 'folder/private.key', 'file.exe'):
            self.assertRaises(ValueError, self.manage, 'copy', a.name, destination=dest)
        self.manage('copy', a.name, destination='b.md')
        self.assertRaises(ValueError, self.manage, 'move', a.name, destination='b.md')
        self.assertRaises(ValueError, self.manage, 'rename', a.name, destination='folder/c.md')
        self.manage('rename', 'b.md', destination='c.md')
        result = self.manage('move', 'c.md', destination='folder/c.md')
        self.assertEqual(result.changes[-1]['after_sha'], 'MISSING')
        self.assertEqual(a.read_bytes(), raw)
        target = self.root / 'folder' / 'c.md'
        self.assertEqual(target.read_bytes(), raw)
        self.manage('delete', 'folder/c.md')
        self.assertFalse(target.exists())
        ident = self.history()[0]['id']
        self.assertRaises(ValueError, self.manage, 'restore', 'c.md', revision_id=ident)
        target.write_bytes(b'outside')
        self.assertRaises(ValueError, self.manage, 'restore', 'folder/c.md', revision_id=ident)
        target.unlink()
        self.manage('restore', 'folder/c.md', revision_id=ident)
        self.assertEqual(target.read_bytes(), raw)
        self.read('folder/c.md')
        self.manage('delete', 'folder/c.md')
        self.assertRaises(ValueError, self.manage, 'restore', 'folder/c.md', revision_id=ident)
        self.manage('restore', 'folder/c.md')
        self.assertEqual(target.read_bytes(), raw)

    def test_approval_revoked_and_rollback(self):
        path = self.root / 'a.md'
        path.write_bytes(b'old')
        self.read(path.name)
        self.approve = lambda *_: self.room.update(level=1) is None
        self.assertRaises(ValueError, self.manage, 'delete', path.name)
        self.assertEqual(path.read_bytes(), b'old')
        self.room['level'] = 2
        self.approve = lambda *pair: self.calls.append(pair) is None
        self.manage('move', path.name, destination='next.md')
        self.assertFalse(path.exists())
        self.assertEqual(len(self.calls), 1)
        graph = board.initial()
        graph['areas'] = [dict(x=-300, y=0, w=600, h=200, folders=self.room['mounts'], level=2)]
        task = dict(task=self.meta['task_id'], revision=graph['revision'])
        preview = files_flow.request(self.store, graph, dict(task, op='task_file_preview'))
        self.assertEqual(preview['count'], 2)
        files_flow.request(self.store, graph, dict(task, op='task_file_rollback', plan=preview['plan'], confirm=True))
        self.assertEqual(path.read_bytes(), b'old')
        self.assertFalse((self.root / 'next.md').exists())

    def test_exclusive(self):
        a, b = self.root / 'a.md', self.root / 'b.md'
        a.write_bytes(b'old')
        self.read(a.name)
        op = 'rename' if os.name == 'nt' else 'link'
        publish = getattr(os, op)
        def race(src, dst):
            b.write_bytes(b'foreign')
            return publish(src, dst)
        with patch('orchestra.files_flow.os.' + op, side_effect=race):
            self.assertRaises(FileExistsError, self.manage, 'move', a.name, destination=b.name)
        self.assertEqual(a.read_bytes(), b'old')
        self.assertEqual(b.read_bytes(), b'foreign')
        self.assertFalse(self.history() or list(self.root.glob('.oit-edit-*')))

    def test_permissions(self):
        path = self.root / 'a.txt'
        path.write_bytes(b'old')
        self.room['level'] = 1
        self.read(path.name)
        change = edit(path.name, 'old', 'new')
        self.assertIn('+new', self.call('file_diff', change))
        self.assertRaises(ValueError, self.call, 'edit_file', change)
        self.assertRaises(ValueError, self.manage, 'mkdir', 'abc')
        self.assertRaises(ValueError, self.manage, 'stat', '../x')
        self.room['level'] = 5
        self.room['mounts'] = []
        self.call('edit_file', dict(change, path=str(path)))
        self.assertEqual(path.read_bytes(), b'new')
        self.assertEqual(self.effects, ['edit_file'])
        self.assertFalse(self.calls)


if __name__ == '__main__':
    suite = unittest.main(verbosity=2, exit=False)
    if not suite.result.wasSuccessful():
        raise SystemExit(1)
    print('Orchestra P37.4-7 OK')
