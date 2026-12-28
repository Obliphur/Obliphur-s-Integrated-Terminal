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


def denied(fn, *args, **kwargs):
    try:
        fn(*args, **kwargs)
    except ValueError:
        return
    raise AssertionError('错误放行：' + str(fn))


def check(root, hub):
    data = root / '测试目录'
    data.mkdir()
    file = data / 'demo.py'
    original = b'\xef\xbb\xbfdef old():\r\n    return 1\r\n'
    file.write_bytes(original)
    (data / 'sample.csv').write_text('名称,值\n"一,二",20\n乙,3\n', 'utf8')
    (data / 'sample.json').write_text('{"列表":[3,4]}', 'utf8')
    (data / 'pixel.png').write_bytes(base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII='))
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
                return tool('write_file',folder='D1',path='demo.py',content='def new():\n    return 2\n')
            if len(seen)==2:
                return tool('handoff_file',target='下游',folder='D1',path='demo.py')
            if len(seen)==3:
                return tool('create_artifact',name='文档',content='验收稿')
            if len(seen)==4:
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
    call('save_board', board=g)
    browser(root,hub,tid)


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
        hub = Hub(Desk(root/'Orchestra'))
        try:
            check(root,hub)
        finally:
            hub.close()
    finally:
        shutil.rmtree(root,ignore_errors=True)
    print('Orchestra P16 OK')
