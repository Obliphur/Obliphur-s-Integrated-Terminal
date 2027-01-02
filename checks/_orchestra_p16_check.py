"""P16：隔离工作区、审批与回退、受控交接、真实页面预览和拖放。"""
import base64
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
from unittest.mock import patch
from http.server import ThreadingHTTPServer

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import tempstore
from orchestra.__main__ import Desk, Handler
from orchestra.hub import Hub
from orchestra import areas, board, files_flow, native, tasks, workspace

PIXEL = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII=')


def denied(fn, *args, **kwargs):
    try:
        fn(*args, **kwargs)
    except ValueError:
        return
    raise AssertionError('错误放行：' + str(fn))


def check_levels(root, hub):
    from orchestra import org_adjust, verifier
    data = root / 'level-test'
    data.mkdir()
    g = board.initial()
    for kind in ('openai', 'api'):
        invalid = dict(g['profiles'][0], provider=kind)
        try:
            board.validate(dict(g, profiles=[invalid]))
        except ValueError as exc:
            assert all(word in str(exc) for word in ('provider', 'codex', 'claude', 'demo', '共享配置')), exc
        else:
            raise AssertionError('不应将 API 协议作为本地 provider 保存')
    for r in g['rooms'][1:]:
        r.update(profile='demo', level=0, agent=False)
    employee = g['rooms'][1]
    a = dict(id='dev', name='开发', x=-300, y=-200, w=600, h=500, color='jade', folders=[str(data)])
    g['areas'] = [a]
    old = dict(scope=tasks.scope(g), org_snapshot=org_adjust.snapshot(g), version='')
    route = lambda: board.route(g, dict(source='main', target='one', revision=0))['id']
    old_channel = route()
    outside = root / 'outside.ini'
    for level in range(6):
        a.update(level=level)
        board.validate(g)
        assert not areas.effective(g, g['rooms'][0])['level']
        assert all(areas.effective(g, r)['level'] == level for r in g['rooms'][1:])
        assert areas.effective(g, dict(employee, level=1))['level'] == 1
        assert not areas.effective(g, dict(employee, deny_files=True))['level']
        if level != 5:
            restricted = areas.effective(g, employee)
            assert 'run_program' not in workspace.tools(restricted, False)
            denied(workspace.execute, restricted, 'read_file', dict(path=str(outside)), None)
            denied(workspace.execute, restricted, 'run_program', dict(program=sys.executable), None)
    for bad in (-1, 6, True, 5.0, '5'):
        denied(board.validate, dict(g, areas=[dict(a,level=bad)]))
    assert tasks.scope(g) != old['scope'] and route() != old_channel
    assert org_adjust.diff_scope(old, g, '')['escalated']
    overlap = dict(g, areas=[a, dict(a,id='low',level=1)])
    assert areas.effective(overlap,employee)['level'] == 1
    assert areas.effective(dict(g, areas=[]), dict(employee, level=5))['level'] == 5
    assert not areas.effective(dict(g,areas=[]), employee)['level']
    denied(hub.request, dict(op='apply_plan', graph=g, name='非法提权'))
    scope = areas.effective(g, employee)
    schemas = {s['name']:s for s in native.schemas(workspace.tools(scope, False))}
    assert schemas['run_program']['inputSchema']['properties']['arguments']['type'] == 'array'
    db = hub.main.tasks
    meta = dict(task_id=tasks.uid(), node_id=tasks.uid(), room_id='one')
    def unexpected(*_):
        raise AssertionError('L5 不应逐次审批')
    def run(name, **args):
        return workspace.execute(scope, name, args, unexpected, db, meta)
    run('write_file', path=str(outside), content='测试')
    assert run('read_file', path='../outside.ini') == '测试'
    sample = root/'lines.txt'
    sample.write_bytes(b'one\r\ntwo\r\nthree')
    assert run('read_file', path=str(sample), start_line=2, end_line=2) == 'two'
    denied(run, 'read_file', path=str(sample), start_line=0)
    assert outside.name in run('list_files', path=str(root))
    row, = db.file_revisions(meta['task_id'])
    req = dict(op='file_rollback', id=row['id'], confirm=True)
    denied(files_flow.request, db, overlap, req)
    files_flow.request(db,g,req)
    assert not outside.exists()
    run('write_file', path='.inside.cfg', content='ok')
    assert (data / '.inside.cfg').read_text('utf8') == 'ok'
    result = run('run_program',program=sys.executable, arguments=['-c','print(42)'],cwd=str(root))
    assert '42' in result and verifier.successful('run_program',result)
    assert not verifier.successful('run_program','退出码 1')
    print('P16 工作区权限继承、隔离、L5 跨区读写、回退和免审批运行 OK')


def check_versions(root):
    """两个真实任务先读同一版本，审批时重建 Desk/Job，不借助内存缓存。"""
    from orchestra.runtime import Job
    desk = Desk(root / 'versions')
    g = board.initial()
    g['profiles'].append(dict(id='mock', provider='codex', name='模拟', model='', instruction=''))
    g['rooms'][1].update(profile='mock', level=2)
    g['rooms'][2].update(profile='mock', level=5)
    g['areas'] = [dict(id='a', name='共享', color='jade', x=-300, y=0, w=600, h=200, folders=[str(root)])]
    g = board.update(desk.folder, g)
    path = root / 'shared.txt'
    old = b'\xef\xbb\xbfbase\r\n'
    path.write_bytes(old)
    read = dict(tool='read_file', args=dict(path=path.name))

    def write(content, name=path.name):
        return dict(tool='write_file', args=dict(path=name, content=content))

    def run(target, *steps, resume=None):
        tree = desk.tasks.load(resume) if resume else None
        job = Job(desk, dict(source='main', target=target, message='核对共享稿'), g,
                  tree=tree, approval=tree.pop('approval') if tree else None)
        plan = iter(steps)
        with patch('orchestra.runtime.turn', side_effect=lambda *_: (json.dumps(next(plan)), 's', 'mock')):
            job.run()
        saved = desk.tasks.load(job.id)
        assert saved['status'] in ('等待授权', '已完成') and not saved.get('effect'), job.state
        assert next(plan, None) is None
        return saved

    def conflicts(tree):
        return sum('重新读取' in step and 'read_file' in step for step in tasks.current(tree)['steps'])

    done = dict(result='核对完毕')
    recovered = run('two', dict(tool='run_program',args=dict(program='missing-rg-orchestra-test.exe')), read, done)
    assert any('未找到程序' in step for step in tasks.current(recovered)['steps'])
    pending = run('one', read, write('stale'))
    key = workspace.version_key(path.resolve())
    assert pending['approval'] and tasks.current(pending)['file_versions'][key] == files_flow.version(old)
    first = run('two', write('blind'), read, write('v1', str(path)), write('v2'), done)
    assert conflicts(first) == 1 and path.read_bytes() == b'v2'
    assert len(desk.tasks.file_revisions(first['id'])) == 2
    desk = Desk(desk.folder)
    merged = run('one', read, write('v2+merged'), resume=pending['id'])
    assert conflicts(merged) == 1 and path.read_bytes() == b'v2'
    assert '-v2' in merged['approval']['detail'] and not desk.tasks.file_revisions(merged['id'])

    # 已审批、已记历史但尚未替换时发生外改：回收历史和 effect，不能报告成功。
    record = desk.tasks.record_file_revision
    def raced(**kw):
        ident = record(**kw)
        path.write_bytes(b'v3')
        return ident
    with patch.object(desk.tasks, 'record_file_revision', side_effect=raced):
        rejected = run('one', done, resume=merged['id'])
    assert conflicts(rejected) == 2 and not desk.tasks.file_revisions(rejected['id'])
    assert path.read_bytes() == b'v3' and not list(root.glob('.oit-edit-*'))

    # 替换完成、工具记账前又有写入，重复原参数也不能命中错误版本的防重回执。
    change = files_flow.change
    def changed(*args, **kwargs):
        result = change(*args, **kwargs)
        path.write_bytes(b'v5')
        return result
    with patch.object(files_flow, 'change', side_effect=changed):
        last = run('two', read, write('v4'), write('v4'), done)
    node = tasks.current(last)
    assert conflicts(last) == 1 and path.read_bytes() == b'v5'
    assert node['file_versions'][key] == files_flow.version(b'v4')
    cached, = node['succeeded_calls'].values()
    assert cached['after_sha'] == node['file_versions'][key]
    # 两个审批同时返回：两份差异都合法，但只有先持锁的一份可落盘。
    from concurrent.futures import ThreadPoolExecutor
    barrier = threading.Barrier(2, timeout=5)
    task_id = tasks.uid()
    def compete(room):
        scope = dict(mounts=[str(root)], level=2)
        versions = {}
        meta = dict(task_id=task_id, room_id=room, node_id=tasks.uid())
        assert workspace.execute(scope, 'read_file', read['args'], None, file_versions=versions) == 'v5'
        try:
            workspace.execute(scope, 'write_file', write(room)['args'], lambda *_: barrier.wait() >= 0,
                              desk.tasks, meta, file_versions=versions)
            return room
        except files_flow.FileConflict:
            assert versions[key] == files_flow.version(b'v5')
            return None
    with ThreadPoolExecutor(2) as pool:
        winner, = filter(None, pool.map(compete, ['one', 'two']))
    row, = desk.tasks.file_revisions(task_id)
    assert row['room_id'] == winner == path.read_text('utf8')
    print('P33.1 双员工并发与旧版拦截、L5、重启审批、锁内复核和写后防重竞态 OK')


def check(root, hub):
    data = root / '测试目录'
    data.mkdir()
    file = data / 'demo.py'
    original = b'\xef\xbb\xbfdef old():\r\n    return 1\r\n'
    file.write_bytes(original)
    (data / 'sample.csv').write_text('名称,值\n"一,二",20\n乙,3\n', 'utf8')
    (data / 'sample.json').write_text('{"列表":[3,4]}', 'utf8')
    (data / 'pixel.png').write_bytes(PIXEL)
    private = ['.hide','config_local.py','ai_config.json','credentials.json','secret.key','key.pem','test.pfx']
    for name in private:
        (data / name).write_text('不可访问', 'utf8')
    call = lambda op, **kwargs: hub.request(dict(op=op, **kwargs))
    g = board.initial()
    g['rooms'][1].update(name='主管', profile='mock', delegate=True, level=2, agent=True)
    g['rooms'][2].update(name='下游', profile='mock')
    g['profiles'].append(dict(id='mock', provider='codex', name='模拟', model='', instruction=''))
    g['areas'] = [dict(id='a', name='测试工作区', color='jade', x=-260, y=0, w=200, h=200, folders=[str(data)])]
    g['edges'] = [['main','one'],['one','two']]
    g['relations'] = [dict(source='one',target='two',actions=['send','delegate'])]
    g = call('save_board', board=g)
    scope = areas.effective(g, g['rooms'][1])
    assert not areas.paths(g,g['rooms'][2])
    assert {x['name'] for x in call('workspace_tree',area='a',folder='D1')['entries']} == {'demo.py','sample.csv','sample.json','pixel.png'}
    for bad in private + ['../bad',str(file)]:
        denied(call,'workspace_preview',room='one',path=bad)
    denied(call,'workspace_preview',room='two',path='demo.py')
    denied(call,'workspace_preview',area='a',folder='D2',path='demo.py')
    assert call('workspace_preview',room='one',path='demo.py')['text'].startswith('def old')
    assert call('workspace_preview',room='one',path='pixel.png')['kind']=='image'
    multi = dict(g,areas=[dict(g['areas'][0],folders=[str(data),str(root)])])
    assert len(files_flow.request(hub.main.tasks,multi,dict(op='workspace_preview',room='one',path='demo.py'))['choices'])==2
    print('P16 工作区沙箱与预览 OK')
    db = hub.main.tasks
    seen, handoffs = [], []
    def tool(name, /, **args):
        return json.dumps(dict(tool=name,args=args)), 's', 'mock'
    def scripted(chat, msg, folder, ctx):
        assert list(native.schemas(ctx['tools']))
        if chat['room_name']=='主管':
            seen.append('主管')
            if len(seen)==1:
                return tool('read_file',folder='D1',path='demo.py')
            if len(seen)==2:
                return tool('write_file',folder='D1',path='demo.py',content='def new():\n    return 2\n')
            if len(seen)==3:
                return tool('handoff_file',target='下游',folder='D1',path='demo.py')
            if len(seen)==4:
                return tool('create_artifact',name='文档',content='验收稿')
            if len(seen)==5:
                with db.open() as con:
                    aid = con.execute('SELECT id FROM artifacts WHERE name=?',('文档',)).fetchone()[0]
                return tool('share_artifact',target='下游',artifact_id=aid,message='请核对')
        else:
            assert 'read_file' not in ctx['tools'] and 'read_handoff' in ctx['tools']
            ident = re.search(r'id=([0-9a-f]{24})', msg)[1]
            if ident not in handoffs:
                handoffs.append(ident)
                return tool('read_handoff',id=ident)
            assert ('return 2' if len(handoffs)==1 else '验收稿') in msg, msg
        return json.dumps(dict(result='核对完毕')), 's', 'mock'
    with patch('orchestra.runtime.turn', side_effect=scripted):
        tid = call('queue',source='main',target='one',revision=g['revision'],message='本地验收')['id']
        end = time.monotonic()+15
        approvals = 0
        while time.monotonic()<end:
            j = next(j for j in call('jobs') if j['id']==tid)
            if j.get('approval'):
                assert file.read_bytes()==original and not db.file_revisions(tid)
                call('approve',id=tid,approval=j['approval']['id'],accept=True)
                approvals += 1
            elif j['done']:
                break
            time.sleep(.03)
        assert j['status']=='已完成' and approvals==1 and len(handoffs)==2, (j,seen,handoffs)
    row, = call('task_detail',id=tid)['file_revisions']
    assert row == call('file_revisions',area='a',folder='D1',path='demo.py')['rows'][0]
    ref = dict(task=tid,id=row['id'])
    assert '+def new' in call('file_revision',**ref)['diff_text']
    denied(files_flow.read_handoff,db,g,tid,'two',handoffs[0])
    denied(call,'file_rollback',**ref)
    new = file.read_bytes()
    file.write_bytes(b'edited')
    denied(call,'file_rollback',**ref,confirm=True)
    assert file.read_bytes()==b'edited'
    file.write_bytes(new)
    call('file_rollback',**ref,confirm=True)
    assert file.read_bytes()==original
    print('P16 实际审批、文件和成果交接、人工变更保护、原字节回退 OK')
    tmp = tasks.create(dict(source='main',target='one',message='快照'),g,'')
    db.save(tmp)
    ident = tmp['id']
    args = dict(folder='D1',path='demo.py')
    hid = files_flow.handoff(db,g,ident,'one','two',args)
    file.write_bytes(new)
    assert 'def old' in files_flow.read_handoff(db,g,ident,'two',hid)
    denied(files_flow.read_handoff,db,g,ident,'one',hid)
    denied(files_flow.read_handoff,db,g,tid,'two',hid)
    denied(files_flow.read_handoff,db,dict(g,edges=[]),ident,'two',hid)
    denied(files_flow.handoff,db,g,ident,'two','one',args)
    denied(files_flow.handoff,db,g,ident,'one','two',dict(path='secret.key'))
    meta = dict(task_id=ident,node_id=ident,room_id='one')
    args = dict(path='new.md',content='abc')
    denied(workspace.execute,scope,'write_file',args,lambda *_: False,db,meta)
    assert not db.file_revisions(ident)
    def fail_replace(*_):
        assert len(db.file_revisions(ident))==1 and not (data/'new.md').exists()
        raise ValueError('模拟原子替换失败')
    with patch('orchestra.files_flow.os.replace',side_effect=fail_replace):
        denied(workspace.execute,scope,'write_file',args,lambda *_: True,db,meta)
    assert not db.file_revisions(ident) and not (data/'new.md').exists()
    workspace.execute(scope,'write_file',args,lambda *_: True,db,meta)
    call('file_rollback',id=db.file_revisions(ident)[0]['id'],confirm=True)
    assert not (data/'new.md').exists()
    print('P16 交接快照、任务/房间隔离、撤权、拒绝写入和新建回退 OK')
    forwarded = []
    def relay_turn(chat, msg, folder, ctx):
        forwarded.append(chat['room_name'])
        if chat['room_name']=='下游':
            assert 'relay-note' in msg, msg
        return json.dumps(dict(result='已核对')), 's', 'mock'
    with patch('orchestra.runtime.turn',side_effect=relay_turn):
        relay = call('queue',source='main',target='one',revision=g['revision'],message='请查收',attachment_target='two',
                     files=[dict(name='任务.txt',type='text/plain',data=base64.b64encode(b'relay-note').decode())])['id']
        end = time.monotonic()+10
        while time.monotonic()<end:
            j = next(j for j in call('jobs') if j['id']==relay)
            if j['done']:
                break
            time.sleep(.03)
        assert j['status']=='已完成' and forwarded[:2]==['下游','主管'], (j, forwarded)
    print('P16 主管转交任务附件 OK')
    g['rooms'][1]['profile'] = g['rooms'][2]['profile'] = 'demo'
    g['areas'].append(dict(id='a_old', name='旧工作区', color='jade', x=40, y=40, w=260, h=180, folders=[str(data)]))
    call('save_board', board=g)
    browser(root,hub,tid)


def check_references(root):
    """真 Hub 调度，模拟模型输入，确认按次授权不等于先强制投递。"""
    hub = Hub(Desk(root/'references'))
    try:
        g = board.initial()
        g['profiles'].append(dict(id='mock', provider='codex', name='模拟', model='', instruction=''))
        g['rooms'][1].update(profile='mock', name='主管', delegate=True)
        g['rooms'][2].update(profile='mock', name='甲')
        g['rooms'].extend([dict(g['rooms'][2], id='three', name='乙', x=400),
                           dict(g['rooms'][2], id='four', name='丙', x=600)])
        g['edges'] = [['main','one']] + [['one', k] for k in ('two','three','four')]
        g = hub.request(dict(op='save_board', board=g))
        ref = dict(name='参考图.png', type='image/png', data=base64.b64encode(PIXEL).decode())
        note = dict(name='资料.txt', type='text/plain', data=base64.b64encode(b'private-note').decode())
        req = dict(op='queue', source='main', target='one', revision=g['revision'], files=[ref,note],
                   reference_targets=['two','three'], message='并行处理本次委托')
        direct = tasks.create(dict(req, reference_targets=[]), g, '')
        assert 'reference_targets' not in direct['nodes'][0]
        for targets in ('two', ['two','two'], [None], ['one'], ['main'], ['missing']):
            denied(hub.request, dict(req, reference_targets=targets))
        for patch_req in (dict(files=[note]), dict(files=[dict(ref, data=note['data'])]), dict(kind='notice'),
                          dict(attachment_target='two'), dict(scheduled=True), dict(portal_hops=1)):
            denied(hub.request, dict(req, **patch_req))
        denied(tasks.create_batch, dict(req, batch_targets=['one','two']), g, '')
        for bad in ('main', 'two', '主管', ['one']):
            denied(tasks.validate_reference_targets, g, bad, ['two'])
        denied(tasks.validate_reference_targets, dict(g, edges=[['main','one']]), 'one', ['two'])
        denied(tasks.validate_reference_targets, dict(g, edges=[['one','two']]), 'one', ['two'])
        for change in (dict(paused=True), dict(overrides={'one':'receive'}), dict(mode='native'), dict(portal='p')):
            denied(tasks.validate_reference_targets, dict(g, rooms=[dict(r, **change) if r['id']=='two' else r
                                                                     for r in g['rooms']]), 'one', ['two'])
        seen = []
        def turn(chat, msg, folder, ctx):
            name = chat['room_name']
            seen.append((name, list(ctx['images']), 'private-note' in msg))
            if len(seen) == 1:
                assert '本次参考图' in msg and '甲、乙' in msg
                return json.dumps(dict(tool='dispatch_parallel', args=dict(wait=True, items=[
                    dict(target=k, message='协助处理') for k in ('甲','乙','丙')]))), 's', 'mock'
            return json.dumps(dict(result=name+'已处理')), 's', 'mock'
        with patch('orchestra.runtime.turn', side_effect=turn):
            tid = hub.request(req)['id']
            end = time.monotonic()+12
            while time.monotonic()<end:
                j = next(j for j in hub.request(dict(op='jobs')) if j['id']==tid)
                if j['done']:
                    break
                time.sleep(.03)
            assert j['status']=='已完成', j
        image = [(PIXEL, 'image/png')]
        assert seen[0]==('主管', image, True) and seen[-1][:2]==('主管', []), seen
        assert sorted(seen[1:-1])==sorted([('甲', image, False), ('乙', image, False), ('丙', [], False)]), seen
        tree = hub.main.tasks.load(tid)
        assert tree['nodes'][0]['reference_targets']==['two','three']
        assert tree['diagnostics']['direct_images']==1 and tree['diagnostics']['delegated_images']==2
        row = hub.request(dict(op='history', source='main', target='one', revision=g['revision']))[-1]
        assert '本次参考图' not in row['document'] and 'private-note' in row['document']
        detail = hub.request(dict(op='task_detail', id=tid))
        assert {n['target']: n.get('images_sent_count', 0) for n in detail['nodes']} == {
            'one': 1, 'two': 1, 'three': 1, 'four': 0}
        assert all(n['source']=='one' and n['action']=='delegate' for n in detail['nodes'][1:])
        assert not next(n for n in tree['nodes'] if n['target']=='four').get('images_sent')
        print('P16 直属并行委派参考图多选、文本隔离及无效授权拒绝 OK')
    finally:
        hub.close()


def browser(root,hub,tid):
    env = dict(os.environ, TMP=str(root), TEMP=str(root), TMPDIR=str(root))
    modules = Path.home()/'.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules'
    if modules.is_dir():
        env['NODE_PATH'] = os.pathsep.join(filter(None,[env.get('NODE_PATH'),str(modules)]))
    class QuietHandler(Handler):
        def log_message(self, *args):
            pass
    with ThreadingHTTPServer(('127.0.0.1',0),QuietHandler) as server:
        server.desk = hub
        server.host = '127.0.0.1:'+str(server.server_port)
        server.token = secrets.token_urlsafe()
        threading.Thread(target=server.serve_forever,daemon=True).start()
        try:
            subprocess.run(['node',str(Path(__file__).with_suffix('.js')),'http://'+server.host+'/workflow#'+server.token,tid],
                           cwd=ROOT,env=env,check=True,timeout=65)
        finally:
            server.shutdown()


if __name__=='__main__':
    root = Path(tempstore.mkdtemp('misc',prefix='p16-'))
    try:
        check_versions(root)
        hub = Hub(Desk(root/'Orchestra'))
        try:
            check_levels(root,hub)
            check(root,hub)
            check_references(root)
        finally:
            hub.close()
    finally:
        shutil.rmtree(root,ignore_errors=True)
    print('Orchestra P16 OK')
