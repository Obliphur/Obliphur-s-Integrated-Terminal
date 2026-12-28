"""P33 文件协作：历史三方合并、审批、任务级预览和安全回退。"""
import json
from pathlib import Path
import shutil
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import tempstore
from orchestra import board, file_merge, files_flow, tasks, workspace


def denied(fn, *args, error=ValueError, **kwargs):
    try:
        fn(*args, **kwargs)
    except error as exc:
        return str(exc)
    raise AssertionError(f'错误放行：{fn}')


class Worker:
    def __init__(self, root, store, level=2, task=None):
        self.room = dict(level=level, mounts=[str(root)])
        self.meta = dict(task_id=task or tasks.uid(), node_id=tasks.uid(), room_id='one')
        self.store, self.versions, self.approvals = store, {}, []

    def read(self, path):
        return workspace.execute(self.room, 'read_file', dict(path=path.name), None, file_versions=self.versions)

    def write(self, path, content, allow=True):
        def approve(title, detail):
            assert self.room['level'] != 5
            self.approvals.append(detail)
            return allow
        return workspace.execute(self.room, 'write_file', dict(path=path.name, content=content), approve,
                                 self.store, self.meta, file_versions=self.versions)


def check_merge(root, db):
    path = root / 'merge.txt'
    base = 'a\nb\nc\nd\ne\nf\ng\nh\n'
    path.write_bytes(base.encode())
    mine, theirs = Worker(root, db), Worker(root, db, 5)
    assert mine.read(path) == theirs.read(path) == base
    proposal = base.replace('a', 'A')
    denied(mine.write, path, proposal, False)
    live = base.replace('h', 'H')
    theirs.write(path, live)
    mine.versions = json.loads(json.dumps(mine.versions))
    mine.store = tasks.Store(root)
    denied(mine.write, path, proposal, False)
    assert path.read_bytes() == live.encode() and not db.file_revisions(mine.meta['task_id'])
    assert '三方合并' in mine.approvals[-1] and files_flow.version(path.read_bytes()) in mine.approvals[-1]
    live = live.replace('g', 'G')
    theirs.write(path, live)
    result = mine.write(path, proposal)
    assert '三方合并' in result and mine.approvals[-1] != mine.approvals[-2]
    assert path.read_bytes() == live.replace('a', 'A').encode()
    assert result.after_sha == mine.versions[workspace.version_key(path)] == files_flow.version(path.read_bytes())
    rev = db.file_revision(db.file_revisions(mine.meta['task_id'])[0]['id'])
    assert rev['before_content'] == live and rev['after_sha'] == result.after_sha
    denied(mine.write, path, proposal + '!', error=files_flow.FileConflict)
    assert mine.read(path) == rev['after_content']
    mine.write(path, rev['after_content'].replace('c', 'C'))
    assert '三方合并' in theirs.write(path, live.replace('b', 'B'))
    assert path.read_bytes() == b'A\nB\nC\nd\ne\nf\nG\nH\n'
    assert not theirs.approvals
    blind = Worker(root, db, 5)
    denied(blind.write, path, proposal, error=files_flow.FileConflict)
    path.write_bytes(b'X\nB\nC\nd\ne\nf\nG\nH\n')
    denied(mine.write, path, proposal, error=files_flow.FileConflict)
    for a, b, c in ((b'a\nb', b'A\nb', b'Z\nb'), (b'a\nb', b'A\nb', b'A\nB'),
                    (b'a\nb', b'A\nb', b'a\nB\n'), (b'a\nb', b'A\nb', b'a\nB\nc'),
                    (b'a\nb', b'A\nb', b'a'), (b'a\nb\na', b'A\nb\na', b'a\nB\na'),
                    (b'a\nb\nc', b'b\na\nc', b'a\nb\nC'), (b'a\nb', b'A\nb', b'a\nA'),
                    (b'\xef\xbb\xbfa\nb', b'A\nb', b'a\nB'), (b'a\r\nb', b'A\nb', b'a\nB'),
                    (b'a\nb', b'A\nb', b'a\n\x00'), (b'a\nb', b'\xff\nb', b'a\nB')):
        assert file_merge.combine(a, b, c) is None, (a, b, c)
    print('P33.2 多版三方合并、审批重验、L5、实写回执、重读保护与歧义拒绝 OK')


def check_restore(root, db):
    g = board.initial()
    g['areas'] = [dict(id='a', name='共享', color='jade', x=-300, y=0, w=600, h=200,
                       folders=[str(root)], level=2)]
    a, b, c = (root / name for name in ('new.md', 'b.txt', 'c.txt'))
    original = b'\xef\xbb\xbfhello\r\n'
    b.write_bytes(original)
    worker = Worker(root, db)
    task = worker.meta['task_id']
    worker.write(a, 'new')
    worker.read(b)
    worker.write(b, 'first')
    worker.write(b, 'second')
    def call(op='task_file_preview', **kwargs):
        return files_flow.request(db, g, dict(dict(op=op, task=task, revision=g['revision']), **kwargs))
    def commit(plan, **kwargs):
        return call('task_file_rollback', plan=plan, **dict(dict(confirm=True), **kwargs))
    before = call()
    assert before['count'] == 2 and before['files'][0]['action'] == '删除新建文件'
    assert before['files'][1]['count'] == 2 and '-second' in before['files'][1]['diff_text']
    plan = before['plan']
    denied(commit, plan, confirm=1)
    denied(commit, plan, revision=1)
    denied(commit, 'bad')
    g['areas'][0]['level'] = 1
    denied(commit, plan)
    g['rooms'][1]['deny_files'] = True
    denied(call)
    g['rooms'][1]['deny_files'] = False
    g['areas'][0]['level'] = 2
    b.write_bytes(b'external')
    denied(commit, plan)
    assert a.read_bytes() == b'new' and b.read_bytes() == b'external' and len(db.file_revisions(task)) == 3
    b.write_bytes(b'second')
    worker.write(c, '')
    denied(commit, plan)
    plan = call()['plan']
    replace = files_flow.os.replace
    def fail(src, dst):
        if dst == b:
            raise OSError('模拟第二处替换失败')
        return replace(src, dst)
    with patch('orchestra.files_flow.os.replace', side_effect=fail):
        assert '已恢复' in denied(commit, plan)
    assert a.read_bytes() == b'new' and b.read_bytes() == b'second' and c.read_bytes() == b''
    assert len(db.file_revisions(task)) == 6 and not list(root.glob('.oit-edit-*'))
    denied(commit, plan)
    plan = call()['plan']
    assert commit(plan)['count'] == 3
    assert not a.exists() and b.read_bytes() == original and not c.exists()
    denied(commit, plan)
    assert not call()['count']
    print('P33.3 任务完整预览、原字节恢复、权限撤销、确认复验、失败补偿及过期计划拒绝 OK')

    worker = Worker(root, db)
    task = worker.meta['task_id']
    worker.write(a, 'new')
    worker.read(b)
    worker.write(b, 'another')
    plan = call()['plan']
    def external(src, dst):
        if dst == b:
            a.write_bytes(b'foreign')
            raise OSError('模拟恢复时发生外改')
        return replace(src, dst)
    with patch('orchestra.files_flow.os.replace', side_effect=external):
        assert '未能自动恢复' in denied(commit, plan)
    assert a.read_bytes() == b'foreign' and b.read_bytes() == b'another'
    denied(call)
    other = Worker(root, db)
    other.read(b)
    other.write(b, 'outsider')
    other.write(b, 'another')
    assert '其他任务' in denied(call)
    row = next(r for r in db.file_revisions(task) if r['rel_path'] == b.name)
    denied(call, 'file_rollback', confirm=True, id=row['id'])
    assert b.read_bytes() == b'another'
    worker = Worker(root, db)
    task = worker.meta['task_id']
    worker.read(b)
    worker.write(b, 'first')
    b.write_bytes(b'manual')
    worker.read(b)
    worker.write(b, 'last')
    assert '外部修改' in denied(call)
    row = next(r for r in db.file_revisions(task) if r['before_sha'] == files_flow.version(b'manual'))
    with db.open() as conn:
        conn.execute('UPDATE file_revisions SET before_content=? WHERE id=?', ('fake', row['id']))
    denied(call, 'file_rollback', confirm=True, id=row['id'])
    assert b.read_bytes() == b'last'
    print('P33.3 补偿期间外改、他人同 SHA、历史断链与损坏拒绝 OK')


def check_page(root):
    import os
    import secrets
    import subprocess
    import threading
    from http.server import ThreadingHTTPServer
    from orchestra.__main__ import Desk, Handler
    from orchestra.hub import Hub

    class Quiet(Handler):
        def log_message(self, *args):
            pass

    folder = root / 'ui'
    folder.mkdir()
    desk = Desk(root / 'Orchestra')
    graph = board.initial()
    graph['areas'] = [dict(id='a', name='共享', color='jade', x=-300, y=0, w=600, h=200,
                           folders=[str(folder)], level=2)]
    graph = board.update(desk.folder, graph)
    tree = tasks.create(dict(source='main', target='one', message='页面回退'), graph, '')
    desk.tasks.save(tree)
    worker = Worker(folder, desk.tasks, task=tree['id'])
    a, b = folder / 'a.txt', folder / 'b.txt'
    worker.write(a, 'new')
    b.write_bytes(b'old')
    worker.read(b)
    worker.write(b, 'changed')
    env = dict(os.environ, TMP=str(root), TEMP=str(root), TMPDIR=str(root))
    modules = Path.home()/'.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules'
    if modules.is_dir():
        env['NODE_PATH'] = os.pathsep.join(filter(None, [env.get('NODE_PATH'), str(modules)]))
    with ThreadingHTTPServer(('127.0.0.1', 0), Quiet) as server:
        server.desk = Hub(desk)
        server.host = '127.0.0.1:' + str(server.server_port)
        server.token = secrets.token_urlsafe()
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            subprocess.run(['node', str(Path(__file__).with_suffix('.js')), 'http://'+server.host+'/workflow#'+server.token],
                           cwd=ROOT, env=env, check=True, timeout=60)
            assert not a.exists() and b.read_bytes() == b'old'
        finally:
            server.shutdown()
            server.desk.close()


if __name__ == '__main__':
    root = Path(tempstore.mkdtemp('misc', prefix='p33-')).resolve()
    try:
        db = tasks.Store(root)
        check_merge(root, db)
        check_restore(root, db)
        check_page(root)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print('Orchestra P33 OK')
