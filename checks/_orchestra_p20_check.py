"""Orchestra P20 组织顾问、审批、版本快照和重跑对照验收。"""
import os
import secrets
import threading
import time
from http.server import ThreadingHTTPServer
from unittest.mock import patch
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import tempstore
from orchestra import areas, artifacts, board, relations, tasks
from orchestra.__main__ import Desk, Handler
from orchestra.hub import Hub


def reject(fn, *args, **kwargs):
    try:
        fn(*args, **kwargs)
    except ValueError:
        return
    raise AssertionError('错误地接受了无效操作')


def seed(hub):
    g = board.initial()
    g['rooms'][1].update(profile='demo', backup='alt', name='开发', memory='核对代码正确性', delegate=True)
    g['rooms'][2].update(profile='demo', name='独立审查', memory='核对代码正确性')
    g['rooms'].append(dict(g['rooms'][2], id='idle', name='旧岗位', memory='', x=540))
    g['profiles'].append(dict(id='alt', provider='codex', name='测试配置', model='', instruction=''))
    g.update(edges=[['main','one'],['one','two'],['main','idle']],
             relations=[dict(source='one', target='two', actions=['send','review']),
                        dict(source='two', target='one', actions=['notice'])])
    g = hub.request(dict(op='save_board', board=g))
    store = hub.main.tasks
    for i in range(6):
        t = tasks.create(dict(source='main', target='one', message='验收样本 ' + str(i)), g, hub.main.catalog.stamp())
        root = t['nodes'][0]
        start = 100 + 50 * i
        with patch('orchestra.tasks.time.time', return_value=start):
            store.save(t)
        t.update(run=tasks.uid(), status='执行中', calls=2, verify_attempts=1)
        root.update(state='执行中', calls=1)
        with patch('orchestra.tasks.time.time', return_value=start+2):
            store.save(t, start=True)
        child = tasks.node('one', 'two', '检查', parent=root['id'], action='review' if i < 5 else 'send')
        child.update(state='执行中', calls=1)
        t['nodes'].append(child)
        root.update(state='等待子任务')
        with patch('orchestra.tasks.time.time', return_value=start+5):
            store.save(t, turn='demo', turn_stats=(2000,1,1,80,20,0,.03,0))
        child.update(state='已完成')
        root.update(state='执行中')
        with patch('orchestra.tasks.time.time', return_value=start+15):
            store.save(t, turn='demo', turn_node=child['id'], turn_stats=(4000,1,1,10,5,0,.01,1))
        root.update(state='部分完成', output='不可泄露的旧答案')
        t.update(status='部分完成', finished=True)
        with patch('orchestra.tasks.time.time', return_value=start+20):
            store.save(t, end=True)
        art = artifacts.create(store, task_id=t['id'], node_id=t['id'], room_id='one', name='成果', content='样本')
        artifacts.review(store, artifact_id=art['id'], task_id=t['id'], reviewer_room='two', verdict='reject')
    return g, t


def request(hub, kind):
    plan = hub.request(dict(op='org_proposal'))
    item = next(a for a in plan['actions'] if a['kind'] == kind)
    return dict(op='org_apply', revision=plan['revision'], signature=plan['signature'], proposal_id=item['id'])


def check(hub):
    g, t = seed(hub)
    d = hub.request(dict(op='org_advisor'))
    assert d['totals']['tasks'] == 6 and d['overlap'] == [dict(left='one', right='two', similarity=100)]
    assert d['bottlenecks'][0]['kinds'] == dict(review=50, queue=12, sub=10), d['bottlenecks']
    assert d['bottlenecks'][0]['wait_share'] == 60
    fit = d['model_fit'][0]
    assert fit['avg_ms'] == 2000 and fit['repair_rate'] == fit['rejection_rate'] == 100
    assert not hub.request(dict(op='org_advisor', limit=2))['idle']
    req = request(hub, 'split_room')
    for kw in ({}, {'confirm':1}, {'confirm':'true'}, dict(confirm=True, revision=0),
               dict(confirm=True, signature='伪造'), dict(confirm=True, proposal_id='未知'),
               dict(confirm=True, proposal={'dangerous':False}), dict(dangerous=False), dict(confirm=True, board=g)):
        reject(hub.request, dict(req, **kw))
    with patch.object(hub.main.catalog, 'stamp', return_value='配置已变更'):
        reject(hub.request, dict(req, confirm=True))
    expanded = dict(g, areas=[dict(id='new', name='禁止挂载', color='jade', x=-240, y=0,
                                   w=200, h=180, folders=[str(hub.main.folder)])])
    assert areas.access(expanded) != areas.access(g)
    with patch('orchestra.org_advisor._change', return_value=expanded):
        reject(hub.request, dict(req, confirm=True))
    assert board.load(hub.main.folder) == g and not hub.request(dict(op='org_versions'))
    with patch('orchestra.board.update', side_effect=ValueError('保存失败')):
        reject(hub.request, dict(req, confirm=True))
    assert not hub.request(dict(op='org_versions'))
    res = hub.request(dict(req, confirm=True))
    assert res['before']['org_version'] == 0 and res['org_version'] == res['board']['org_version'] == 1
    split = res['board']['rooms'][-1]
    assert split['deny_files'] and split['level'] == 0 and split['profile'] == 'demo'
    assert areas.access(res['board']) == areas.access(g)
    assert relations.allowed(res['board'], 'one', split['id'], 'review')
    reject(hub.request, dict(req, confirm=True))
    history = hub.request(dict(op='org_advisor'))['history']
    assert any(h['id'] == t['id'] for h in history)
    rerun = dict(op='branch_task', org_rerun=True, revision=res['board']['revision'], id=t['id'], rev=t['rev'])
    reject(hub.request, rerun)
    result = hub.request(dict(rerun, confirm=True))
    deadline = time.monotonic() + 10
    while not next(j for j in hub.request(dict(op='jobs')) if j['id'] == result['id'])['done']:
        assert time.monotonic() < deadline
        time.sleep(.02)
    new = hub.main.tasks.load(result['id'])
    assert new['branch_of'] == t['id'] and new['org_version'] == 1 and new['status'] in ('已完成','已接收'), new
    assert new['nodes'][0]['message'] == t['nodes'][0]['message'] and '旧答案' not in str(new['nodes'][0]['steps'])
    compare = dict(op='org_compare', before=t['id'], after=new['id'])
    reject(hub.request, dict(compare, after=t['id']))
    report = hub.request(compare)
    old = report['before']
    assert old['success_rate'] == 0 and old['avg_ms'] == 3000 and old['avg_wait_seconds'] == 12
    assert old['total_tokens'] == 115 and old['estimated'] and old['cost_est'] == .04
    assert report['after']['success_rate'] == report['delta']['success_rate'] == 100
    assert report['after']['avg_ms'] is not None and report['after']['total_tokens'] > 0, report
    for kind in ('authorize','tune','switch_profile','archive_room'):
        req = request(hub, kind)
        if kind != 'tune':
            reject(hub.request, req)
        updated = hub.request(dict(req, confirm=True))['board']
    rooms = {r['id']:r for r in updated['rooms']}
    assert 'idle' not in rooms and rooms['one']['profile'] == 'alt' and rooms['one']['backup'] == 'demo'
    assert '交付前' in rooms['one']['memory'] and rooms['one']['policy'] == 'always'
    assert relations.allowed(updated, 'one', 'two', 'delegate') and not relations.allowed(updated, 'two', 'one', 'send')
    assert hub.request(dict(op='save_board', board=dict(updated, org_version=99)))['org_version'] == 5
    return compare


def browser_check(hub, root):
    seed(hub)
    env = os.environ.copy()
    modules = Path.home() / '.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules'
    env['NODE_PATH'] = os.pathsep.join(filter(None, (env.get('NODE_PATH'), str(modules))))
    env['TEMP'] = env['TMP'] = env['TMPDIR'] = str(root)
    with ThreadingHTTPServer(('127.0.0.1', 0), Handler) as server:
        server.desk = hub
        server.host = '127.0.0.1:' + str(server.server_port)
        server.token = secrets.token_urlsafe()
        env['P20_URL'] = 'http://' + server.host + '/workflow#' + server.token
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            subprocess.run(['node', '-'], input=UI.encode('utf8'), env=env, cwd=ROOT, timeout=60, check=True)
        finally:
            server.shutdown()
            thread.join()
    assert hub.request(dict(op='org_versions'))[0]['org_version'] == 1


UI = r"""
const {chromium}=require('playwright'), assert=require('node:assert/strict');
(async()=>{
 const browser=await chromium.launch({channel:process.platform==='win32'?'msedge':'chromium',headless:true});
 try{
  const page=await browser.newPage(), errors=[], sent=[];
  page.setDefaultTimeout(9000);
  page.on('pageerror', e=>errors.push(e.message));
  page.on('request', r=>{if(r.method()==='POST') sent.push(r.postDataJSON())});
  page.on('response',async r=>{if(!r.ok()&&r.url().endsWith('/api'))console.error(await r.text())});
  await page.goto(process.env.P20_URL);
  await page.waitForFunction(()=>typeof openAdvisor==='function' && board && !busy);
  await page.evaluate(()=>openAdvisor());
  const panel=page.locator('#toolBody'), btn=name=>page.getByRole('button',{name,exact:true});
  const row=panel.locator('.bar').filter({hasText:'增设 独立审查·分流'});
  await row.getByText('审批').click();
  assert(await btn('确认应用').isDisabled());
  await btn('取消').click();
  assert(!sent.some(x=>x.op==='org_apply'));
  await row.getByText('审批').click();
  await page.getByLabel('已核对并同意这项变更').check();
  await btn('确认应用').click();
  await page.getByLabel('历史代表任务').waitFor();
  const req=sent.find(x=>x.op==='org_apply');
  assert(req.confirm===true && req.signature && req.proposal_id && !('proposal' in req) && !('board' in req));
  assert.equal(await page.evaluate(()=>board.org_version),1);
  await btn('在当前组织重跑').click();
  await btn('重跑').click();
  await page.getByLabel('验收分支').waitFor();
  await page.waitForFunction(async()=> (await api('jobs')).some(x=>x.branch_of && x.finished));
  await btn('查看对照').click();
  await panel.getByText('优化后',{exact:true}).waitFor();
  assert((await panel.textContent()).includes('115'));
  assert.deepEqual(errors,[]);
  console.log('P20 browser OK');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
"""


def main():
    root = Path(tempstore.mkdtemp('misc', prefix='orchestra-p20-'))
    folder = root / 'Orchestra'
    hub = Hub(Desk(folder))
    try:
        compare = check(hub)
    finally:
        hub.close()
    hub = Hub(Desk(folder))
    try:
        snapshots = hub.request(dict(op='org_versions'))
        assert len(snapshots) == 5 and snapshots[-1]['snapshot']['org_version'] == 0
        assert 'idle' in snapshots[0]['snapshot']['rooms'] and 'idle' not in snapshots[0]['after']['rooms']
        assert hub.request(compare)['before']['total_tokens'] == 115
    finally:
        hub.close()
    hub = Hub(Desk(root / 'Web'))
    try:
        browser_check(hub, root)
    finally:
        hub.close()
    print('Orchestra P20 OK')


if __name__ == '__main__':
    main()
