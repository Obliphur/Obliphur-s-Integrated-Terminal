"""P41.5–9：临时工作区离线检查，覆盖队列快照、依赖、失败隔离及跨任务资源竞争。"""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys
import tempfile
from threading import Event
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import tempstore
from orchestra import devkit, tool_queue as queue

READ = devkit.READ | {'list_files', 'get_task_status'}


def call(tool, **args):
    return dict(tool=tool, args=args)


def read(path, **extra):
    return dict(call('read_file', path=path), **extra)


def write(path, **extra):
    return dict(call('write_file', path=path, content='测试'), **extra)


def settle(q, i, status='success'):
    queue.start(q, i)
    queue.finish(q, i, dict(status=status))


class QueueTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=tempstore.path('misc'), prefix='p41-queue-')
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        (self.root / 'sub').mkdir()
        self.room = dict(level=2, mounts=[str(self.root)])
        self.other = dict(level=5, mounts=[str(self.root / 'sub'), str(self.root)])

    def test_invalid(self):
        a = read('a', id='a')
        for bad in ([], [{}], [dict(tool='x', args=[])], [a, a], [read('b', id=' ')],
                    [read('a', id=1)], [read('a', depends_on=['missing'])],
                    [a, read('b', depends_on='a')], [a, read('b', depends_on=[{}])],
                    [dict(a, depends_on=['a'])], [a, read('b', depends_on=['a', 'a'])],
                    [dict(a, depends_on=['b']), read('b', id='b', depends_on=['a'])],
                    [write('x', depends_on=['r']), read('x', id='r')],
                    [write('x', depends_on=['y']), write('y', id='y')],
                    [call('x', value=float('nan'))], [a] * 1000):
            with self.subTest(bad=bad[:2]):
                self.assertRaises(ValueError, queue.build, bad, self.room, READ)

    def test_dependencies(self):
        calls = [read('c', depends_on=['b']), read('b', id='b', depends_on=['a']),
                 read('a', id='a'), read('d'), read('e')]
        q = queue.build(calls, self.room, READ)
        self.assertEqual(queue.ready(q, 2), [2, 3])
        self.assertEqual(queue.ready(q), [2, 3, 4])
        self.assertTrue(all(row['state'] == 'pending' for row in q['items']))
        self.assertRaises(ValueError, queue.start, q, 0)
        settle(q, 2, 'failed')
        self.assertEqual(queue.ready(q), [3, 4])
        self.assertEqual([r['state'] for r in q['items'][:3]], ['skipped', 'skipped', 'failed'])
        self.assertRaises(ValueError, queue.start, q, 1)
        self.assertRaises(ValueError, queue.finish, q, 2, dict(status='success'))
        self.assertRaises(ValueError, queue.finish, q, 3, dict(status='success'))

    def test_invalid_leading_plan(self):
        q = queue.build([call('update_plan', stages=[]), write('a'), call('run_test')], self.room, READ)
        self.assertEqual(queue.ready(q), [0])
        settle(q, 0, 'failed')
        self.assertFalse(queue.ready(q))
        self.assertEqual([r['state'] for r in q['items']], ['failed', 'skipped', 'skipped'])

    def test_order_and_footprints(self):
        patch_call = call('apply_patch', folder='D1', files=[dict(path='a'), dict(folder='D2', path='b')])
        calls = [patch_call, call('file_diff', folder='D2', path='x', other_path='sub/a'),
                 call('search_code', folder='D1', query='test'), call('list_files', folder='D2'),
                 call('read_file', folder='D2', path='submarine'), call('write_file', folder='D1', path='x'),
                 call('read_file', folder='D2', path='sub/x'), call('read_file', folder='D2', path='b')]
        q = queue.build(calls, self.other, READ)
        self.assertNotIn(self.root.name, json.dumps(q))
        self.assertEqual(queue.ready(q), [0])
        self.assertRaises(ValueError, queue.start, q, 5)
        settle(q, 0, 'failed')
        self.assertEqual(queue.ready(q), [4])
        self.assertEqual([i for i, r in enumerate(q['items']) if r['state'] == 'skipped'], [1, 2, 3, 7])
        settle(q, 4)
        self.assertEqual(queue.ready(q), [5])
        settle(q, 5)
        self.assertEqual(queue.ready(q), [6])
        settle(q, 6)
        self.assertEqual(queue.ready(q), [])

    def test_write_chain(self):
        q = queue.build([write('a'), write('b'), call('edit_file', path='a'), read('a'), read('b')],
                        self.room, READ)
        settle(q, 0, 'failed')
        self.assertEqual(queue.ready(q), [1])
        self.assertEqual([r['state'] for r in q['items'][2:]], ['skipped', 'skipped', 'pending'])
        settle(q, 1)
        self.assertEqual(queue.ready(q), [4])

    def test_move_targets(self):
        for action, dest in [('rename', 'b'), ('move', 'sub/b'), ('copy', 'sub/b')]:
            op = call('file_manage', action=action, path='sub/a', destination=dest)
            q = queue.build([op, read('sub/b'), read('b')], self.room, READ)
            settle(q, 0, 'failed')
            self.assertEqual(queue.ready(q), [2])

    def test_barriers(self):
        for name in ('get_task_status', 'request_task', 'dispatch_plan', 'ask_user', 'send_message', 'run_program'):
            q = queue.build([read('a'), call(name), read('b'), read('c')], self.room, READ)
            self.assertEqual(queue.ready(q), [0])
            settle(q, 0)
            self.assertEqual(queue.ready(q), [1])
            settle(q, 1)
            self.assertEqual(queue.ready(q), [2, 3])

    def test_snapshot(self):
        calls = [read('a'), read('b'), read('c'), write('d'), write('e')]
        q = queue.build(calls, self.room, READ)
        for i in queue.ready(q):
            queue.start(q, i)
        queue.finish(q, 1, dict(status='success', chars=8))
        restored = json.loads(json.dumps(q))
        self.assertEqual(queue.recover(restored), [])
        self.assertEqual(queue.ready(restored), [0, 2])
        self.assertEqual(restored['items'][1]['outcome']['chars'], 8)
        for i in (0, 2):
            settle(restored, i)
        queue.start(restored, 3)
        restored = json.loads(json.dumps(restored))
        self.assertEqual(queue.recover(restored), [3])
        self.assertEqual(queue.ready(restored), [])
        self.assertRaises(ValueError, queue.start, restored, 3)
        self.assertRaises(ValueError, queue.finish, restored, 3, dict(status='pending'))
        queue.finish(restored, 3, dict(status='failed'))
        self.assertEqual(queue.ready(restored), [4])

    def test_large_args(self):
        edit = call('edit_file', path='a', edits=[dict(oldText='x' * 2**21, newText='a' * 2**21)])
        q = queue.build([edit], self.room, READ)
        self.assertEqual(q['items'][0]['call'], edit)
        edit['args']['edits'].clear()
        self.assertEqual(len(q['items'][0]['call']['args']['edits']), 1)
        with patch.object(queue, '_MAX_BYTES', 256):
            self.assertRaises(ValueError, queue.build, [call('x', text='字'*100)], self.room, READ)

    def probe(self, first, second, *, blocked):
        # 第二次 check 表示确实进入过等待，不靠线程启动时间猜测。
        waiting = Event()
        entered = Event()
        def worker():
            checked = False
            def check():
                nonlocal checked
                if checked:
                    waiting.set()
                checked = True
            with queue.hold(self.other, second, check):
                entered.set()
        with ThreadPoolExecutor(1) as pool:
            with queue.hold(self.room, first, lambda: None):
                result = pool.submit(worker)
                if blocked:
                    self.assertTrue(waiting.wait(3))
                    self.assertFalse(entered.is_set())
                else:
                    result.result(timeout=3)
            result.result(timeout=3)
            self.assertTrue(entered.is_set())

    def test_resource_locks(self):
        alias = call('write_file', folder='D1', path='./a')
        self.probe(read('sub/a'), call('read_file', folder='D1', path='a'), blocked=False)
        self.probe(write('sub/a'), call('write_file', folder='D2', path='a'), blocked=False)
        self.probe(write('sub/a'), alias, blocked=True)
        self.probe(read('sub/a'), alias, blocked=True)
        self.probe(call('search_files', path='sub'), alias, blocked=True)
        self.probe(write('sub/a'), read(str(self.root / 'sub/a')), blocked=True)
        self.probe(call('file_manage', action='rename', path='sub/x', destination='a'), alias, blocked=True)
        self.probe(call('apply_patch', files=[dict(path='sub/a'), dict(path='sub/b')]),
                   call('apply_patch', folder='D1', files=[dict(path='b'), dict(path='a')]), blocked=True)
        self.probe(call('run_program'), call('read_file', folder='D2', path='x'), blocked=True)
        self.probe(read('sub/a'), call('external_tool'), blocked=True)

    def test_nested_hold(self):
        with queue.hold(self.room, write('a'), lambda: None):
            with self.assertRaisesRegex(ValueError, '锁内'):
                with queue.hold(self.room, read('a'), lambda: None):
                    self.fail('不应嵌套取锁')
        self.assertFalse(queue._requests)

    def test_cancel_and_release(self):
        checks = []
        def cancel():
            if checks:
                raise InterruptedError('取消')
            checks.append(True)
        def worker():
            with queue.hold(self.other, call('write_file', folder='D1', path='a'), cancel):
                self.fail('不应取得锁')
        with ThreadPoolExecutor(1) as pool:
            with self.assertRaisesRegex(ValueError, '工具失败'):
                with queue.hold(self.room, write('sub/a'), lambda: None):
                    self.assertRaises(InterruptedError, pool.submit(worker).result, timeout=3)
                    raise ValueError('工具失败')
        self.assertFalse(queue._requests)


if __name__ == '__main__':
    suite = unittest.main(verbosity=2, exit=False)
    if not suite.result.wasSuccessful():
        raise SystemExit(1)
    print('Orchestra P41.5-9 queue OK')
