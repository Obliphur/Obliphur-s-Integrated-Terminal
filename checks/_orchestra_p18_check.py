"""P18 五轨记忆、检索预算、白板协同、整理归档及工作台交互离线验收。"""
import json
import os
import secrets
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import tempstore
from orchestra import knowledge, memories, metering, native, tasks, workspace
from orchestra.__main__ import Desk, Handler
from orchestra.hub import Hub


def check_index(hub, graph):
    desk = hub.main
    db = desk.tasks
    pm, worker = graph['rooms'][1:3]
    ask = lambda **kw: hub.request(dict(op='knowledge', **kw))
    desk.save_memories('one', work='禁用某库\n' + '过去的无关经历。' * 850, persona='私有语气')
    desk.save_memories('two', work='另一房间私有经验')
    old = ask(scope='work', search='禁用某库')['entries'][0]
    assert set('id scope tags summary updated_at hit_count ttl'.split()) <= old.keys()
    fact = ask(set=True, scope='project', summary='持久化采用 SQLite', tags=['账本', 'ledger'])
    same = ask(set=True, scope='project', summary='持久化统一使用 SQLite。', tags=['接口'])
    assert fact['id'] == same['id'] and '账本' in same['tags']
    assert ask(scope='project', search='账本')['entries'][0]['hit_count'] == 0
    with ThreadPoolExecutor(max_workers=4) as pool:
        writes = list(pool.map(lambda i: knowledge.upsert_entry(db, 'project', 'canvas', '并发知识', tags=[str(i)]), range(6)))
    assert len({w['id'] for w in writes}) == 1
    assert len(ask(scope='project', search='并发知识')['entries'][0]['tags']) == 6
    assert knowledge.search_entries(db, '重构账本', top_k=1)[0]['id'] == fact['id']
    assert knowledge.search_entries(db, '更新', mounts=['D:/src/ledger'], top_k=1)[0]['id'] == fact['id']
    prompt = memories.format_for_prompt(desk, pm, '调整账本', graph=graph)
    assert all(s in prompt for s in ('私有语气', 'SQLite', '组织记忆', '开发', '委派', '履约完成')) and '另一房间' not in prompt, prompt
    other = memories.format_for_prompt(desk, worker, '调整账本', graph=graph)
    assert 'SQLite' in other and '私有语气' not in other and '组织记忆' not in other
    assert 'SQLite' not in memories.format_for_prompt(Desk(desk.folder.parent / 'other'), worker, '账本')
    ask(set=True, scope='project', summary='演示' * 450, tags=['截断测试'])
    for limit in (0, 8, 50, 240):
        short = memories.format_for_prompt(desk, pm, '截断测试', top_k=1, budget_tokens=limit)
        assert metering.estimate(short) <= limit and short.count('【') <= 1, short
        if limit >= 50:
            assert '演示' in short
    hub.request(dict(op='notes', target='one', clear=True, scope='persona'))
    assert not ask(scope='persona')['entries']
    cold = ask(set=True, scope='project', summary='冷门旧项')
    with db.open() as conn:
        conn.execute('UPDATE memory_entries SET updated_at=1 WHERE id=?', (cold['id'],))
    knowledge.upsert_entry(db, 'project', 'canvas', '超时旧项', ttl=time.time()-1)
    memories.schedule(db, 'one', '', '整理规则')
    memories.run_update(desk, db, graph, desk.catalog, 'one', manual=True, force_scopes=['work'],
                        llm_turn=lambda *_: json.dumps(dict(work='启用某库\n统一启用某库。', project='目录：src')))
    assert len(ask(scope='work', owner='one')['entries']) == 1
    replaced = ask(scope='work', search='禁用某库', include_archived=True)['entries'][0]
    assert old['id'] == replaced['id'] and replaced['status'] == 'replaced' and replaced['replaced_by']
    assert not ask(scope='project', search='旧项')['entries']
    assert len(ask(scope='project', search='旧项', include_archived=True)['entries']) == 2
    assert ask(scope='project', search='目录')['entries']
    print('P18 五轨索引、隔离、召回、去重替换及过期 OK')


def check_runtime(hub, graph):
    db = hub.main.tasks
    calls = []
    def scripted(chat, msg, folder, ctx):
        calls.append(chat['room_name'])
        assert 'write_whiteboard' in ctx['tools'] and 'read_whiteboard' in ctx['tools']
        if len(calls) == 1:
            response = dict(tool='write_whiteboard', args=dict(message='决策：网关采用蓝色协议'))
        elif len(calls) == 2:
            response = dict(tool='send_message', args=dict(target='开发', message='确认颜色'))
        elif len(calls) == 3:
            assert '蓝色协议' in ctx['notes'] and chat['room_name'] == '开发'
            response = dict(tool='read_whiteboard', args={})
        else:
            if len(calls) == 4:
                assert '蓝色协议' in msg
            response = dict(result='已确认蓝色')
        return json.dumps(response), 's', 'mock'
    schemas = {s['name'] for s in native.schemas(workspace.tools(dict(agent=False), False))}
    assert {'write_whiteboard', 'read_whiteboard'} <= schemas
    with patch('orchestra.runtime.turn', side_effect=scripted):
        tid = hub.request(dict(op='queue', source='main', target='one', task='可重复的标签',
                               message='确认颜色', revision=graph['revision']))['id']
        deadline = time.monotonic()+12
        while time.monotonic() < deadline:
            task = next(t for t in hub.request(dict(op='jobs')) if t['id'] == tid)
            if task['done']:
                break
            time.sleep(.02)
        assert task['status'] == '已完成' and len(calls) == 5, (calls, task)
    assert not memories.whiteboard(db, tid)
    assert knowledge.list_entries(db, scope='task', include_archived=True)[0]['task_id'] == tid
    assert '履约完成1' in memories.format_for_prompt(hub.main, graph['rooms'][1], graph=graph)
    job = memories.get_job(db, 'one')
    assert job['status'] == '等待中' and '蓝色协议' in job['summary'] and 230 < job['run_at'] - time.time() <= 240
    def digest(cfg, prompt, scopes):
        assert '蓝色协议' in prompt and 'project' in prompt
        return json.dumps(dict(work='按规范核对', project='网关采用蓝色协议'))
    assert memories.run_update(hub.main, db, graph, hub.main.catalog, 'one', llm_turn=digest)
    assert knowledge.list_entries(db, scope='project', query='蓝色协议')
    try:
        knowledge.upsert_entry(db, 'task', tid, '不应写入')
    except ValueError:
        pass
    else:
        raise AssertionError('终结任务仍可写入')
    tree = tasks.create(dict(source='main', target='one', message='另一个任务'), graph, '')
    db.save(tree)
    knowledge.upsert_entry(db, 'task', tree['id'], '临时消息')
    assert '临时消息' in memories.whiteboard(db, tree['id']) and not memories.whiteboard(db, tid)
    tree.update(status='已取消', finished=True)
    db.save(tree)
    assert not memories.whiteboard(db, tree['id'])
    print('P18 真实任务白板协作、完结归档、四分钟整理 OK')


def check_ui(root, hub):
    env = dict(os.environ, TEMP=str(root), TMP=str(root), TMPDIR=str(root))
    modules = Path.home() / '.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules'
    env['NODE_PATH'] = os.pathsep.join(filter(None, [env.get('NODE_PATH'), str(modules)]))
    class QuietHandler(Handler):
        def log_message(self, fmt, *args):
            pass

    script = r"""
    const {chromium}=require('playwright');
    (async()=>{
      const browser=await chromium.launch({channel:process.env.ORCHESTRA_BROWSER||(process.platform==='win32'?'msedge':'chromium')});
      try{
        const page=await browser.newPage();page.setDefaultTimeout(20000);
        page.on('pageerror',e=>console.error(e.message));
        await page.goto(process.argv[1]);
        await page.waitForFunction(()=>typeof openKnowledge==='function'&&!!board);
        await page.locator('#tasks').click();
        await page.locator('#tools').getByText('共享记忆',{exact:true}).click();
        const dlg=page.locator('#tools');
        await dlg.getByText('记录项目',{exact:true}).click();
        await dlg.locator('textarea').fill('验收 <i>安全显示</i>');
        await dlg.getByPlaceholder('标签，用逗号分隔').fill('前端验收');
        await dlg.getByText('保存',{exact:true}).click();
        await dlg.locator('textarea').waitFor({state:'detached'});
        await dlg.locator('input[type=search]').fill('前端验收');
        await dlg.getByText('搜索',{exact:true}).click();
        const card=dlg.locator('article').filter({hasText:'验收 <i>安全显示</i>'});
        await card.getByText('归档',{exact:true}).click();
        await page.locator('.modalPrompt').getByText('确定',{exact:true}).click();
        await dlg.getByText('暂无匹配记忆').waitFor();
        await dlg.locator('input[type=checkbox]').check();
        await card.getByText('已归档',{exact:true}).waitFor();
      }finally{await browser.close()}
    })().catch(e=>{console.error(e);process.exitCode=1});
    """
    with ThreadingHTTPServer(('127.0.0.1', 0), QuietHandler) as server:
        server.desk = hub
        server.host = '127.0.0.1:' + str(server.server_port)
        server.token = secrets.token_urlsafe()
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            subprocess.run(['node', '-e', script, 'http://' + server.host + '/workflow#' + server.token],
                           env=env, cwd=ROOT, timeout=45, check=True)
        finally:
            server.shutdown()
    print('P18 共享记忆面板新增、搜索、归档 OK')


if __name__ == '__main__':
    root = Path(tempstore.mkdtemp('misc', prefix='orchestra-p18-'))
    hub = Hub(Desk(root / 'desk'))
    try:
        g = hub.request(dict(op='board'))['board']
        g['profiles'].append(dict(id='mock', provider='codex', name='模拟', model='', instruction=''))
        g['rooms'][1].update(name='主管', profile='mock', delegate=True, policy='silent', auto_work_memory=True)
        g['rooms'][2].update(name='开发', profile='mock', policy='silent', memory='接口维护')
        g.update(edges=[['main', 'one'], ['one', 'two']], relations=[dict(source='one', target='two', actions=['send', 'delegate'])])
        g = hub.request(dict(op='save_board', board=g))
        check_index(hub, g)
        check_runtime(hub, g)
        check_ui(root, hub)
    finally:
        hub.close()
        shutil.rmtree(root, ignore_errors=True)
    print('Orchestra P18 OK')
