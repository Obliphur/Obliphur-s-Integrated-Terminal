"""P55 离线检查：阅读范围、回查、压缩交接和资料过期；无联网、模型与通知。"""
import json
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import tempstore
from orchestra import context_assembler, idle_context, runtime, tasks, work_progress, work_state, workspace


def check(root):
    folder = root / 'project'
    folder.mkdir()
    room = dict(id='one', level=2, mounts=[str(folder)])
    store = tasks.Store(root)
    path = folder / 'demo.txt'
    path.write_text('\n'.join(f'line{i}' for i in range(1, 13)) + '\n', 'utf8')
    node = tasks.node('main', 'one', '核对资料并交接')
    node.update(file_versions={}, tool_names=list(workspace.tools(room, False)) + ['future_reader', 'run_test'], calls=1)
    tree = dict(id='reading', nodes=[node], calls=1, workspace_epoch=0)

    def remember(name='read_file', **args):
        result = workspace.execute(room, name, args, None, file_versions=node['file_versions'])
        ref = work_state.remember(store, tree, node, room, name, args, result)
        work_state.receipt(node, dict(tool=name, args=args), result, ok=True)
        node['steps'].append(json.dumps([name, args, result], ensure_ascii=False))
        return ref

    def index(budget=4800):
        text = work_state.index_text(tree, node, room, budget)
        assert len(text) <= budget
        return text

    def hit(**args):
        return work_state.reuse(store, tree, node, room, dict(path=path.name, **args))

    ref = remember(path=path.name, start_line=2, end_line=6)
    part = hit(start_line=3, end_line=5)
    assert part == 'line3\nline4\nline5' and part.ref == ref and part.ranges == [[3, 5]]
    assert not part.complete and hit() is None and hit(start_line=5, end_line=7) is None
    assert hit(start_line=3, end_line=5, fresh=True) is None and hit(start_line=3, end_line=5, encoding='gbk') is None
    assert hit(start_line=3, end_line=5, folder='D2') is None
    remember(path=path.name, folder='D1', ranges=[[5, 8], [10, 12]])
    remember(path=path.name, head=1, encoding='ascii')
    assert '已读2-8,10-12/12；缺1-1,9-9' in index() and '全文已读' not in index()
    remember(path=path.name, ranges=[[1, 1], [9, 9]])
    assert '分段覆盖，非全文基线' in index() and hit() is None
    assert workspace.version_key(workspace.resolve(room, path.name)) not in node['file_versions']
    assert not index(10)
    print('P55 同版区间、缺口、编码隔离、增量取回和写入基线 OK')

    remember('search_code', path=path.name, query='line', limit=1)
    assert '已搜索（非已读）' in index() and '"query":"line"' in index() and '下页 offset=1' in index()
    tree['workspace_epoch'] += 1
    assert '已搜索' not in index()
    path.write_text('已改版\n新资料\n', 'utf8')
    assert '旧版摘要失效' in index() and ref not in index() and hit(start_line=3, end_line=5) is None
    colleague = dict(id='peer', target='peer', work_scope=work_state._scope(dict(room, id='peer')), evidence=[
        ['write_file', dict(path=path.name, after_sha='different'), '', True],
        ['write_file', dict(path='hidden.txt', after_sha='different'), '', True]])
    tree['nodes'].append(colleague)
    assert '同事变更回执' in index() and 'hidden.txt' not in index()
    colleague['work_scope'] = 'other'
    assert '同事变更回执' not in index()
    tree['nodes'].pop()
    remember(path=path.name, head=1)
    assert '已读1-1/2；缺2-2' in index() and '分段覆盖' not in index()
    assert not work_state.index_text(tree, node, dict(room, level=1), 4800)
    print('P55 搜索分页、工作区变化与版本过期 OK')

    url = 'https://docs.example.invalid/topic?key=do_not_store#section'
    assert not work_state.remember_source(node, room, 'future_reader', url=url, excerpt='')
    assert not work_state.remember_source(node, room, 'search_code', url=url, excerpt='搜索命中')
    assert not work_state.remember_source(node, room, 'future_reader', url='https://user:pw@docs.invalid/', excerpt='正文')
    assert work_state.remember_source(node, room, 'future_reader', url=url, excerpt='本页第一段')
    assert 'docs.example.invalid#' in index() and '部分已读' in index() and 'do_not_store' not in json.dumps(node)
    assert work_state.remember_source(node, room, 'future_reader', url=url, excerpt='结论：依赖版本一', complete=True)
    assert len(node['source_notes']) == 1 and '全文已读；已汇总摘录：结论' in index()
    node['tool_names'].remove('future_reader')
    assert 'docs.example.invalid' not in index()
    print('P55 仅接受已授权读取器的资料摘录，不把搜索或空链接当已读 OK')

    path.write_text('普通资料。' * 140 + '\n结论：编号 ALPHA 必须保留。\n' + '无关背景。'*150, 'utf8')
    ref = remember(path=path.name)
    work_progress.remember_decision(node, '选用哪个方案', '方案乙')
    work_state.receipt(node, dict(tool='run_test', args=dict(name='smoke')), '退出码 1', ok=False, write_epoch=2)
    work_state.receipt(node, dict(tool='run_test', args=dict(name='smoke')), '退出码 0', ok=True, write_epoch=3)
    tree['write_epoch'] = 3
    for _ in range(3):
        node['steps'].extend(['后续无关步骤' + str(i) for i in range(60)])
        node['steps'], changed = runtime._compact_steps(node['steps'], threshold=0, keep=1)
        assert changed and len(node['steps']) <= 50
    node = json.loads(json.dumps(node))
    tree['nodes'] = [node]
    saved = json.dumps(node)
    ctx = context_assembler.assemble(tree, node, room, window=64000, store=store)
    msg = ctx['message']
    assert '编号 ALPHA 必须保留' in msg and msg.count('编号 ALPHA') == 1
    assert '压缩交接' in msg and '宿主进度检查' not in msg and '方案乙' in msg
    assert '修改前 失败' in msg and '成功' in msg and 'smoke' in msg
    assert json.dumps(node) == saved and 'ALPHA' not in str(ctx['report'])
    assert '搜索或链接不算已读' not in context_assembler.assemble(tree, node, room, window=64000, auto_compact=False)['message']
    summary = idle_context._summary([dict(answer='a'*300 + '恢复条件：需重建索引。' + 'a'*300)], '', 300)
    assert '恢复条件：需重建索引' in summary
    print('P55 多轮压缩、业务答复、操作复测、资料原句及诊断隔离 OK')

    for i in range(work_state.MAX_ROWS + 1):
        remember('search_files', query=f'example{i}')
    assert len(node['work_index']) == work_state.MAX_ROWS
    assert ref not in index() and '仅存摘要' in index() and '编号 ALPHA' in index()
    with store.open() as db:
        assert db.execute('SELECT count(*) FROM tool_outputs WHERE task=?', (tree['id'],)).fetchone()[0] == work_state.MAX_ROWS
    assert len(node['reading_archive']) <= 64
    work_state.clear(store, tree)
    assert not index() and not node.get('source_notes') and not node.get('reading_archive')
    assert node['evidence'] and node['work_decisions']
    print('P55 淘汰正文后无旧编号、清空保留验收与用户决定 OK')


def increments(root):
    folder = root / 'delta'
    folder.mkdir()
    room = dict(id='one', level=2, mounts=[str(folder)])
    store = tasks.Store(root)
    path = folder / 'delta.txt'
    body = '\n'.join(f'ROW{i:04} ' + '正文'*30 for i in range(1, 121))
    path.write_text(body, 'utf8')
    node = tasks.node('main', 'one', '核实文件')
    node.update(file_versions={}, tool_names=['read_file','read_result'])
    tree = dict(id='delta', nodes=[node])
    calls = []

    def perform(query):
        calls.append(query)
        return workspace.execute(room, 'read_file', query, None, file_versions=node['file_versions'])

    def read(**kw):
        args = dict(path=path.name, **kw)
        result = work_state.reuse(store, tree, node, room, args)
        if result is None:
            result = perform(args)
        work_state.remember(store, tree, node, room, 'read_file', args, result)
        return result

    first = read(head=30, tail=20)
    other = read(ranges=[[25,40],[45,60],[110,120]])
    assert other.ranges == [[25,40],[45,60],[110,120]] and 'ROW0025' in other and 'ROW0045' in other
    assert not read(start_line=35, end_line=55).complete
    node = json.loads(json.dumps(node))
    tree['nodes'] = [node]
    for _ in range(12):
        out = read(start_line=35, end_line=55)
        assert isinstance(out, work_state.Reused) and 'ROW0035' in out and 'ROW0055' in out
    assert len(calls)==3
    assert workspace.version_key(workspace.resolve(room, path.name)) not in node['file_versions']
    assert 'ROW0001' in work_state.open_result(store,tree,node,room,dict(id=node['work_index'][0]['id']))
    assert 'ROW0001' in read(head=1, fresh=True) and 'ROW0001' in read(head=1,encoding='auto')
    assert read().complete
    assert node['file_versions'][workspace.version_key(workspace.resolve(room, path.name))]==first.version
    path.write_text(body.replace('ROW','NEW'), 'utf8')
    changed = read(head=15)
    assert 'NEW0001' in changed and changed.ranges==[[1,15]] and changed.version!=first.version
    read(head=30)
    with store.open() as db:
        db.execute('UPDATE tool_outputs SET stamp=0 WHERE task=?',(tree['id'],))
    assert 'NEW0001' in read(head=20)
    node['tool_names'].remove('read_file')
    denied = work_state.reuse(store,tree,node,room,dict(path=path.name,head=20))
    assert denied is None
    node['steps'] = [json.dumps(['read_file',args,'旧内容']) for args in calls[:3]]
    node['steps'].append('保留用户答复')
    node['steps'], _ = runtime._compact_steps(node['steps'], threshold=0, keep=2)
    node.update(progress_eval={'coverage':{'key':[[1,20]]}},reading_archive=[{'summary':'旧内容'}])
    work_state.forget_sources(node,revoked=True)
    assert '旧内容' not in str(node) and '保留用户答复' in node['steps'] and 'progress_eval' not in node
    print('同版回查保持请求范围、重启、过期与改版 OK')


def reading_trace():
    """P68：前十次保留脱敏区间。其余按分段行数、版本数和多段比例构造，不是原任务逐条日志。"""
    yield from [(0, [[1,48]]), (1, [[170,251],[270,347]]), (0, [[61,71]]), (2, [[1,93]]),
                (3, [[1,13],[24,33]]), (4, [[179,222],[786,811]]), (5, [[9,48],[99,141]]),
                (3, [[34,45]]), (0, [[49,60]]), (1, [[1,88],[110,139]])]

    def divide(total, n, i):
        return total // n + int(i < total % n)

    ends = {}
    def segment(keys, new_lines, repeats, old_lines, multi_new, multi_old):
        # 每次推进留四行重叠；其余旧行由同版复查分摊。重复窗口故意改变顺序、切分点和交叠。
        overlap = 4 * (len(keys) - len(set(keys) - ends.keys()))
        j = 0
        for i, key in enumerate(keys):
            before = ends.get(key, 0)
            last = ends[key] = before + divide(new_lines, len(keys), i)
            first = max(1, before - 3)
            yield key, ([[first, first+7], [first+8, last]] if i < multi_new else [[first, last]])
            for _ in range(divide(repeats, len(keys), i)):
                size = divide(old_lines - overlap, repeats, j)
                start = 1 + (j * 7) % (last - size + 1)
                end = start + size - 1
                mid = start + j % (size - 1)
                yield key, ([[mid, end], [start, mid]] if j < multi_old else [[start, end]])
                j += 1

    # 23 个路径、33 个字节版本。末 88 读中 12 次有新行，最后 32 读完全重复。
    # 旧路径先用完再换版本；前十读已覆盖 630 行。
    versions = [key for key in range(6, 33) for _ in range(4 if key < 8 else 3)]
    yield from segment(versions, 3168, 272, 8262, 55, 190)
    yield from segment([30 + i % 3 for i in range(12)], 333, 44, 1622, 10, 35)
    for i in range(32):
        length = divide(694, 32, i)
        yield 30 + i % 3, ([[1, 7], [8, length]] if i < 22 else [[1, length]])


def historical_reads(root):
    """独立集合核算每次应返回的行，并检查真实读取、回执索引、进展计数和折叠恢复。"""
    from collections import Counter
    from orchestra import progress_eval
    folder = root / 'ranges'
    folder.mkdir()
    store = tasks.Store(root)
    room = dict(id='one', level=2, mounts=[str(folder)])
    node = tasks.node('main', 'one', '核实区间')
    node.update(file_versions={}, tool_names=['read_file', 'read_result'])
    tree = dict(id='ranges', nodes=[node])
    seen, versions, records = {}, {}, []
    folds = reuses = calls = 0
    def perform(query):
        nonlocal calls
        calls += 1
        return workspace.execute(room, 'read_file', query, None, file_versions=node['file_versions'])

    def lines(spans):
        return {line for a,b in spans for line in range(a,b+1)}

    for i, (key, spans) in enumerate(reading_trace(), 1):
        # 后十个版本替换同一路径的早期内容，同时改用等价的目录与编码写法。
        path = folder / f'source{key if key < 23 else key-17}.txt'
        if key not in versions:
            size = 820 if key < 6 else 320
            path.write_text('\n'.join(f'V{key:02} / {k:04} / ' + '正文材料'*8 for k in range(1, size+1)), 'utf8')
        args = dict(path=path.name, ranges=spans)
        # 同一版也交替使用显式和隐式写法，确保两种写法合并覆盖。
        if (key >= 23) != (i % 5 == 0):
            args.update(encoding='UTF8', folder='D1')
        node['calls'] = i
        out = work_state.reuse(store, tree, node, room, args)
        if out is None:
            out = perform(args)
        assert versions.setdefault(key, out.version) == out.version
        requested = lines(spans)
        previous = seen.setdefault(key, set())
        new = requested - previous
        actual = lines(out.ranges)
        assert actual == requested and not getattr(out, 'truncated', False)
        assert [s for s in out.splitlines() if s.startswith('V')] == [
            f'V{key:02} / {k:04} / ' + '正文材料'*8 for k in sorted(requested)]
        previous.update(new)
        reuses += isinstance(out, work_state.Reused)
        records.append((len(requested), len(new), len(spans) > 1))
        assert work_state.remember(store, tree, node, room, 'read_file', args, out)
        kind = progress_eval.observe(node, 'read_file', args, out, tree=tree)
        assert kind == ('information' if new else 'review'), (i, kind)
        node['steps'].append(json.dumps(['read_file', args, out], ensure_ascii=False))
        node['steps'], folded = work_state.fold(node, 128000, runtime._compact_steps, room=room)
        folds += folded
        if folded or i in (365, 421):
            tree = json.loads(json.dumps(tree))
            node = tree['nodes'][0]
            store = tasks.Store(root)

    def stats(rows):
        return len(rows), sum(not n for _,n,_ in rows), sum(r for r,_,_ in rows), sum(n for _,n,_ in rows)
    assert stats(records) == (453, 348, 14709, 4131), stats(records)
    assert stats(records[-88:]) == (88, 76, 2649, 333)
    assert stats(records[-32:]) == (32, 32, 694, 0)
    assert Counter((multi, not n) for _,n,multi in records) == {
        (True, True):247, (False, True):101, (True, False):70, (False, False):35}
    assert len(set(versions.values())) == 33 and len(list(folder.glob('*.txt'))) == 23
    assert folds >= 2 and calls + reuses == 453, (folds, calls, reuses)
    assert node.get('reading_archive'), len(node['work_index'])
    assert progress_eval.summary(node)['no_gain'] >= 32
    print(f'P68 分段重建：{folds} 次折叠，453 读 / {calls} 次正文读取，复用 {reuses} 次，'
          '14709 行按请求返回，4131 行新增仅作统计 OK')


def continuity(root):
    """真实结果库、宿主回执和发送层；全程无联网或模型调用。"""
    import re
    import ai_assist as ai
    from concurrent.futures import ThreadPoolExecutor
    from unittest.mock import patch
    from orchestra import approvals, engine, project_tools, telemetry, tool_registry
    store = tasks.Store(root)
    tools = ['read_result','run_program','search_code']
    room = dict(id='one', level=5)
    boss = tasks.node('main','one','排查构建问题并修复。' + '验收约束'*2400)
    boss.update(tool_names=tools, calls=1)
    workers = [tasks.node('one',str(i),'检索') for i in range(16)]
    for worker in workers:
        worker.update(tool_names=tools, parent=boss['id'])
    stage = dict(id='S04', title='构建', status='受阻',note='核实只读环境')
    tree = dict(id='continuity', nodes=[boss]+workers, calls=1, scheduled=False,
                scope='范围', version='版本', requirements=dict(version='原始要求'),
                work_plan=dict(stages=[stage], revision=1,last_id=4))
    call = dict(tool='run_program',args={'program':'compiler','arguments':['probe']})
    failed = '退出码 1\n' + '普通日志\n'*500 + 'ReadOnlyFileSystemException: ONLY_IN_LOG'
    def execute(output):
        name = call['tool']
        result = tool_registry.outcome(name,output)
        ref = work_state.remember(store,tree,boss,room,name,call['args'],output)
        work_state.receipt(boss,call,output,ok=not result['returncode'])
        approvals.observe_failure(tree,boss,call,output,result)
        return ref
    boss['output'] = '上轮首行' + '历史材料'*2000 + '上轮末行'
    work_progress.checkpoint_partial(tree, boss)
    boss['output'] = ''
    ref = execute(failed)
    assert ref and execute(failed)==ref and len(boss['evidence'])==2
    assert 'ONLY_IN_LOG' not in str(boss['failed_programs'])
    def search(n, i):
        return work_state.remember(store,tree,n,dict(room,id=n['target']), 'search_code',dict(query=str(i)),f'hit{i}')
    assert len({search(boss,1) for _ in range(100)})==1
    with store.open() as db:
        assert db.execute('SELECT count(*) FROM tool_outputs WHERE task=?',(tree['id'],)).fetchone()[0]==2
    for i in range(1000):
        search(boss if i<160 else workers[i%16],i)
        if i<160:
            boss['steps'].append(json.dumps(['search_code',dict(query=str(i)),f'hit{i}']))
            if i%70==69:
                boss['steps'], folded = runtime._compact_steps(boss['steps'],threshold=0,keep=6)
                assert folded
    # 每位员工独立写入自己的索引，共用同一结果库；多节点大量失败也不能挤掉主管断点。
    def concurrent(worker):
        for i in range(9):
            assert work_state.remember(store,tree,worker,dict(room,id=worker['target']),
                                       'run_program',dict(program='probe', arguments=[str(i)]), failed)
    with ThreadPoolExecutor(16) as pool:
        list(pool.map(concurrent, workers))
    tree = json.loads(json.dumps(tree))
    store = tasks.Store(root)
    boss = tree['nodes'][0]
    with store.open() as db:
        counts = dict(db.execute('SELECT node,count(*) FROM tool_outputs WHERE task=? GROUP BY node',(tree['id'],)))
    assert sum(counts.values())==96 and len(counts)==17 and min(counts.values())>=2
    assert 'ONLY_IN_LOG' in work_state.open_result(store,tree,boss,room,dict(id=ref))
    boss.update(calls=51, progress_eval=dict(no_result=12),
                tool_receipts=[dict(turn=51,tool='search_code',result=dict(status='success'))])
    boss['steps'].append(json.dumps(['search_code',{},'x'*12000+'LAST']))
    def project(**kw):
        return context_assembler.assemble(tree,boss,room,window=kw.pop('window',160000),tools=tools,store=store,**kw)
    before = json.dumps(boss)
    proj = project()
    assert json.dumps(boss)==before and not proj['report']['work_budget']
    assert 'ONLY_IN_LOG' in proj['coverage']['blockers'] and ref in proj['coverage']['blockers']
    assert 'ONLY_IN_LOG' not in str(proj['report']) and ref not in str(proj['report'])
    for window in (128000,1000000):
        out = project(window=window)
        ctx = dict(_compact_limit=window//4,context_window_tokens=window,_step_span=out['step_span'],
                   _context_report=out['report'],_work_budget=out['report']['work_budget'])
        tail = '\n本轮补充指示'
        message = out['message'] + tail
        ctx.update(_coverage_probes=out['coverage'], _instruction_tail=tail, profile=dict(protocol='openai'))
        start = telemetry.start(ctx)
        with patch.object(ai, 'check_profile'), patch.object(ai, 'chat_messages', return_value='ok') as send:
            engine.turn(dict(provider='api',history=[],memory='',agent=False),message,root,ctx)
        msg = send.call_args.args[2][-1]['content']
        stat = telemetry.finish({},ctx,start,message,'ok')['turns'][-1]['coverage']
        assert stat['kept'] == dict(task=1, checkpoint=1, blockers=1, latest=1, tail=1), stat
        assert not stat['recovery_boost'] and stat['restored_errors'] == stat['blocker_refs'] == 1
        assert '上轮末行' in msg and '上轮首行' in msg and msg.endswith(tail)
        assert 'ONLY_IN_LOG' not in str(stat) and ref not in str(stat)
        assert all(v in msg for v in out['coverage'].values()) and 'LAST' in msg
        assert set(re.findall(r'R[0-9a-f]{14}',msg)) <= work_state.live_results(store,tree,boss)
    assert 'blockers' not in context_assembler.assemble(tree,boss,room,window=160000,tools={},store=store)['coverage']
    boss['cost_pressure'] = dict(level=3)
    assert project()['message'] == proj['message']
    boss.pop('cost_pressure')
    print('同键去重、16 员工、千次检索、两次折叠、重启与跨窗回填 OK')

    # 旧快照里有编号但数据库无正文；新任务跨库总上限也不能挤掉关键失败。
    with store.open() as db:
        db.executemany('INSERT INTO tool_outputs VALUES(?,?,?,?,?)',
                       [(f'other{i}',f'job{i//80}','other',2000000000,b'') for i in range(1024)])
    search(tree['nodes'][1],88888)
    with store.open() as db:
        assert db.execute('SELECT count(*) FROM tool_outputs').fetchone()[0]==1024
        assert db.execute('SELECT 1 FROM tool_outputs WHERE id=?',(ref,)).fetchone()
        db.execute('UPDATE tool_outputs SET stamp=0 WHERE id=?',(ref,))
    for auto in (True,False):
        msg = project(auto_compact=auto)['message']
        assert ref not in msg and '原文不可回查' in msg and 'ReadOnlyFileSystemException' in msg
    try: work_state.open_result(store,tree,boss,room,dict(id=ref))
    except ValueError: pass
    else: raise AssertionError('过期仍返回正文')
    boss['tool_names']=['read_result','search_code']
    assert 'blockers' not in project()['coverage']
    boss['tool_names']=tools
    assert 'blockers' not in context_assembler.assemble(tree,boss,dict(room,level=1),window=160000,store=store)['coverage']
    execute('退出码 0\nOK')
    assert not boss['failed_programs'] and 'blockers' not in project()['coverage']
    output = project_tools.Result('退出码 1\n简报', '退出码 1\n'+'x\n'*300000+'ReadOnlyError: 尾部失败原因',
                                  dict(returncode=1,full_truncated_bytes=123))
    ref = execute(output)
    boss['calls'] += 1
    assert '仅存部分' in work_state.open_result(store,tree,boss,room,dict(id=ref))
    assert ref in project()['coverage']['blockers'] and '尾部失败原因' in project()['coverage']['blockers']
    work_state.clear(store,tree)
    assert 'blockers' not in project()['coverage'] and ref not in project()['message']
    assert '上轮末行' not in project()['message'] and '尾部失败原因' not in project()['message']
    assert boss['evidence'] and 'detail' not in next(iter(boss['failed_programs'].values()))
    with store.open() as db:
        assert not db.execute('SELECT 1 FROM tool_priority WHERE id=?',(ref,)).fetchone()
    print('P90 全局上限、过期回退、工具及目录撤权、成功解除、清理不复活 OK')


def long_replay(roles=False):
    """按长任务的实际轮数和百万窗口构造回执，离线检查最终请求而非只检查中间摘要。"""
    from unittest.mock import patch
    import ai_assist as ai
    from orchestra import engine, metering
    room = dict(id='one', level=1)
    node = tasks.node('main', 'one', '保留验收要求' + '约束信息'*1900)
    tree = dict(nodes=[node], scheduled=False, calls=0)
    work_progress.remember_decision(node, '路径选择', '保留已有数据')
    chat = dict(provider='api', agent=False, history=[dict(user='旧'*6000, answer='旧'*1200)], memory='固定记忆')
    ctx = dict(profile=dict(protocol='openai'), policy='auto', tools={'read_file':'path'}, info={}, notes='',
               context_window_tokens=1000000, token_scale=1.84)
    from orchestra import dialog_history
    ctx['_dialog_enabled'] = roles
    route = ['openai', 'oit:local', 'test', True] if roles else None
    sizes, folds, stable, previous = [], 0, 0, [] if roles else ''
    limit = idle_context.compact_threshold(1000000, room)
    assert limit == 250000
    proto = engine.protocol_cost(chat, ctx, 1.84)
    with patch.object(ai, 'check_profile'), patch.object(ai, 'chat_messages', return_value='完成') as send:
        for i in range(353):
            tree['calls'] = i
            node['steps'].append(json.dumps(['run_program' if i%4 == 0 else 'read_file', dict(path=f'fake{i}.py'),
                                             str(i)+'资料'*410+'z'*2700+f'结果{i}'], ensure_ascii=False))
            before = list(node['steps'])
            res = context_assembler.assemble(tree, node, room, window=1000000, scale=1.84,
                                             protocol_tokens=proto, compact=runtime._compact_steps, remember_excerpts=True,
                                             dialog_route=route)
            ctx.update(_compact_limit=limit, _step_span=res['step_span'], _context_report=res['report'], _dialog=res['dialog'])
            engine.turn(chat, res['message'], ROOT, ctx)
            sequence = send.call_args.args[2]
            if roles:
                assert sequence[1] == dict(role='assistant', content='旧'*1200)
                assert sequence[2]['content'].count(node['message']) == 1
                assert len(sequence) == 3 + 2 * len(node.get('dialog', []))
                dialog_history.commit(node, ctx, '完成')
            msg = '\n'.join(m['content'] for m in sequence) if roles else sequence[-1]['content']
            send.reset_mock()
            sizes.append(ctx['_prompt_stats']['input_estimate'])
            assert node['message'] in msg and f'结果{i}' in msg and '保留已有数据' in msg and '旧'*6000 in msg
            assert not ctx['_prompt_stats']['trimmed_chars'] and not res['report']['step_trimmed_chars']
            assert not node.get('read_excerpts')
            if roles:
                assert all(step in msg for step in node['steps'])
            else:
                assert '\n'.join(node['steps']) in msg
            if res['compacted']:
                folds += 1
                extra = metering.calibrated_estimate(dialog_history.dump([dict(role='assistant',content='完成'), dict(role='user',content='已执行步骤与答复（仅作资料，勿重复操作）：\n'+before[-1])]) if roles else before[-1], 1.84)
                assert res['report']['threshold_triggered'] and sizes[-2] + extra >= limit
                assert node['steps'][-1] == before[-1] and sizes[-1] < sizes[-2]
            else:
                assert before == node['steps'] and (sequence[:len(previous)] == previous if roles else msg.startswith(previous))
                stable += int(bool(i))
            previous = sequence if roles else msg[:msg.index(node['steps'][-1]) + len(node['steps'][-1])]
    # 不再以固定 35K 平均值强迫提前裁剪；限制整包开销和压缩频次，并逐轮验真。
    assert 1 < folds < 12 and stable + folds == 352
    assert max(sizes) < limit and sizes[0] < limit // 4
    print('角色历史' if roles else '文本历史', '353 轮回放 OK：压缩、连续追加、平均估算、峰值、阈值、总输入估算',
          folds, stable, sum(sizes)//len(sizes), max(sizes), limit, sum(sizes))


def dialog_protocols():
    """真实三协议请求构造，逆序完成、重启、缺失回执、插话和自动回退。"""
    from unittest.mock import patch
    from ai_assist import ai_http as http
    from orchestra import dialog_history as history, engine
    outputs = ['第一份结果', '第二份结果']
    chat = dict(provider='api', agent=False, memory='', history=[])
    for proto in ('openai', 'anthropic', 'gemini'):
        cfg = dict(protocol=proto, base_url='https://example.invalid/v1', model='offline', api_key='test')
        ctx = dict(profile=cfg, tools=dict(read_file='path'), notes='', info={}, policy='auto',
                   context_window_tokens=128000, _compact_limit=0)
        node = tasks.node('main', 'one', '完整要求')
        calls = [dict(name='read_file', id='c'+str(i), args=dict(path=f'{i}.txt')) for i in range(2)]
        responses = dict(
            openai=dict(choices=[dict(message=dict(content='同时读', reasoning_content='不记录推理', tool_calls=[
                dict(id=c['id'], function=dict(name=c['name'], arguments=json.dumps(c['args']))) for c in calls]))]),
            anthropic=dict(content=[dict(type='tool_use', id=c['id'], name=c['name'], input=c['args']) for c in calls]),
            gemini=dict(candidates=[dict(content=dict(parts=[dict(functionCall=c, thoughtSignature='独立签名') for c in calls]))]))
        route = [proto, 'oit:local', 'offline', True]
        def request(*, fallback=False):
            plan = history.prepare(node, node['message'], {}, route)
            ctx['_dialog'] = plan
            effects = [responses[proto]]
            if fallback:
                effects = [http.AIError('http', '服务商返回 422 unsupported tool_calls'),
                           dict(choices=[dict(message=dict(content='已改用文本'))])]
            with patch.object(http, '_send', side_effect=effects) as send, patch('ai_assist.check_profile'):
                raw, _, _ = engine.turn(chat, node['message'], ROOT, ctx)
            return raw, send.call_args.args[1]
        raw, _ = request()
        history.commit(node, ctx, raw)
        assert '不记录推理' not in str(node)
        for i in (1, 0):
            history.link(node, json.loads(raw)['tools'][i], i)
            node['steps'].append(history.dump(['read_file', calls[i]['args'], outputs[i]]))
            node = json.loads(json.dumps(node))
            if i == 1:
                _, body = request()
                assert outputs[1] in str(body) and not any(k in str(body) for k in ('tool_call_id', 'tool_use_id', 'functionResponse'))
        ctx.update(_dialog_instructions=['用户：新增要求'], _instruction_tail='\n用户：新增要求', _dialog_extra='\n用户：新增要求')
        _, body = request()
        assert str(body).count('完整要求') == 1 and str(body).count('新增要求') == 1
        if proto == 'openai':
            rows = body['messages']
            assert [r['role'] for r in rows] == ['system','user','assistant','tool','tool','user']
            assert [(r['tool_call_id'],r['content']) for r in rows[3:5]] == list(zip(('c0','c1'), outputs))
            _, retry = request(fallback=True)
            assert 'tools' not in retry and 'tool_call_id' not in str(retry) and all(s in str(retry) for s in outputs)
        elif proto == 'anthropic':
            replies = body['messages'][-2]['content']
            assert [(r['tool_use_id'], r['content']) for r in replies] == list(zip(('c0','c1'), outputs))
        else:
            assert body['contents'][-3]['parts'][0]['thoughtSignature'] == '独立签名'
            replies = [p['functionResponse'] for p in body['contents'][-2]['parts']]
            assert [(r['id'],r['response']['result']) for r in replies] == list(zip(('c0','c1'), outputs))
        history.commit(node, ctx, '已接收')
        plan = history.prepare(node, '完整要求', {}, [proto,'oit:backup','new',True])
        extra, _, _ = history.supplement(plan, ctx['_instruction_tail'], ctx['_dialog_instructions'], ctx['_instruction_tail'])
        rebuilt = history.render(plan, extra)[0]
        assert str(rebuilt).count('新增要求') == 1 and '独立签名' not in str(rebuilt)
        assert all(s in str(rebuilt) for s in outputs)
        ctx.update(_dialog=plan, context_window_tokens=512)
        with patch.object(http, '_send') as send, patch('ai_assist.check_profile'):
            try:
                engine.turn(chat, '完整要求', ROOT, ctx)
            except engine.PromptBlocked:
                assert not send.called
            else:
                raise AssertionError('超窗发送')
        work_state.forget_sources(node, revoked=True)
        assert 'dialog' not in node and outputs[0] not in str(node)


def handoff_edges():
    from orchestra import protocol
    assert protocol.compact_summary('```json\n{"compact_ready":true,"summary":"收尾"}\n```') == '收尾'
    for row in [dict(compact_ready=1), dict(compact_ready=True, tool='write_file'), dict(compact_ready=False),
                dict(compact_ready=True, summary='x'*1201), dict(compact_ready=True, summary=' ')]:
        assert not protocol.compact_summary(json.dumps({'summary':'未确认', **row}))
    node = tasks.node('main', 'boss', '原任务不可丢失')
    steps = [str(i) + '资料'*500 for i in range(12)]
    node.update(steps=list(steps), tool_receipts=[dict(turn=7)] * 3)
    tree = dict(nodes=[node], scheduled=False)
    room = dict(id='boss', compact_percent=25)
    def assemble(prior=0, **kw):
        return context_assembler.assemble(tree, node, room, window=100000, handoff=True,
               dialog_route=['openai','oit:local','test',True], prior_tokens=prior, compact=runtime._compact_steps, **kw)
    assert not assemble(24999).get('handoff') and assemble(25000).get('handoff')
    assert node['steps'] == steps and not assemble(25000, auto_compact=False).get('handoff')
    node['compact_floor'] = 0
    assert not assemble(25000).get('handoff') and not assemble(25000).get('handoff')
    assert not assemble().get('handoff') and assemble(25000).get('handoff')
    assert not assemble(83400).get('handoff') and node['steps'][-3:] == steps[-3:]
    node['parent'] = 'other'
    assert not assemble(25000).get('handoff')


def dialog_hub(root, handoff=''):
    """实际调度、工具回执、序列化快照和多轮 HTTP 请求；不连接供应商。"""
    from unittest.mock import patch
    from orchestra import board
    from orchestra.__main__ import Desk
    from orchestra.hub import Hub
    from ai_assist import ai_http as http
    desk = Desk(root/('dialog' + handoff))
    graph = board.initial()
    if handoff:
        graph['profile_limits'] = {'oit:local': dict(context_window_tokens=64000)}
        graph['rooms'][1].update(compact_percent=1, auto_compact=handoff != 'off')
    graph['rooms'][1].update(profile='oit:local', level=0, deny_files=True)
    graph = board.update(desk.folder, graph)
    hub = Hub(desk)
    sent = []
    profile = dict(preset='custom', protocol='openai', family='other', model='test',
                   base_url='https://example.invalid/v1', api_key='test')

    checkpoints = []
    save = tasks.Store.save
    def observe(store, tree, **kwargs):
        node = tree['nodes'][0]
        if handoff == 'valid' and node.get('tool_receipts') and not (tree.get('task_injections') or node.get('instructions')):
            from orchestra import communications
            communications.enqueue(tree, node['id'], '补充约束：只核对状态')
        result = save(store, tree, **kwargs)
        if tree['nodes'][0].get('compact_floor') == 0:
            checkpoints.append(store.load(tree['id']))
        return result

    def send(cfg, body, *args, **kwargs):
        sent.append(body)
        msg = dict(content='{"result":"核对完毕"}')
        if len(sent) == 2 and handoff not in ('', 'off'):
            if handoff == 'failed':
                raise ValueError('离线模拟整理失败')
            if handoff == 'valid':
                msg = dict(content='{"compact_ready":true,"summary":"已核对部署记录，下一步核实交付"}')
            elif handoff == 'tool':
                msg = dict(content='{"tool":"get_task_status","args":{}}')
        if len(sent) == 1:
            msg = dict(content='本轮仅核对状态', tool_calls=[dict(id='one', type='function',
                       function=dict(name='get_task_status', arguments='{}'))])
        return dict(choices=[dict(message=msg)])

    try:
        with (patch.object(hub.pool, 'submit', side_effect=lambda f,*a:f(*a)),
              patch.object(tasks.Store, 'save', observe),
              patch.object(desk.catalog, 'resolve', return_value=profile),
              patch.object(http, '_send_stream', send), patch.object(http, '_send', send),
              patch.object(http, '_open_url', side_effect=AssertionError('禁止联网')), patch('ai_assist.check_profile')):
            tid = hub.request(dict(op='queue', source='main', target='one', message='核对状态', revision=graph['revision']))['id']
            assert desk.states[tid]['status'] == '已完成', desk.states[tid]
        requested = handoff not in ('', 'off')
        assert len(sent) == 2 + int(requested), len(sent)
        a, b = [r['messages'] for r in sent[:2]]
        assert a == b[:len(a)] and b[2]['tool_calls'][0]['id'] == b[3]['tool_call_id'] == 'one', str(b[1:])[:600]
        assert b[3]['role'] == 'tool' and b[3]['content']
        tree = tasks.Store(desk.folder).load(tid)
        node = tree['nodes'][0]
        assert '本轮仅核对状态' not in str(tree['diagnostics'])
        assert ('compact_ready' in str(b)) == requested
        if requested:
            saved = checkpoints[0]
            assert tasks.restartable(saved) and not saved['nodes'][0].get('dialog')
            assert bool(saved['nodes'][0].get('compact_note')) == (handoff == 'valid')
            after = str(sent[-1]['messages'])
            assert '核对状态' in after and 'get_task_status' in after and '本轮仅核对状态' not in after
            assert 'compact_ready' not in after and 'compact_ready' not in str(tree)
            assert ('已核对部署记录' in after) == (handoff == 'valid')
            assert '已核对部署记录' not in str(tree['diagnostics'])
            assert len(node['dialog']) == 1 and len(node['tool_receipts']) == 1 and not node.get('budget_reply')
            assert tree['calls'] == 3 and tree['diagnostics']['auxiliary_calls'] == 1
            if handoff == 'valid':
                assert '补充约束：只核对状态' in str(b) and after.count('补充约束：只核对状态') == 1
                assert not saved['nodes'][0]['instructions'][0].get('processed_at') and node['instructions'][0]['processed_at']
                assert '已核对部署记录' in work_progress.resume_info(tree, node)
                work_state.forget_sources(node, revoked=True)
                assert 'compact_note' not in node and 'compact_floor' not in node
        else:
            assert len(node['dialog']) == 2
    finally:
        hub.close()


if __name__ == '__main__':
    long_replay()
    long_replay(roles=True)
    dialog_protocols()
    handoff_edges()
    root = Path(tempstore.mkdtemp('misc', prefix='orchestra-reading-'))
    try:
        check(root)
        increments(root)
        historical_reads(root)
        continuity(root)
        for case in ('', 'valid', 'missing', 'tool', 'failed', 'off'):
            dialog_hub(root, case)
        print('原生对话回执与压缩交接 OK')
    finally:
        shutil.rmtree(root, ignore_errors=True)
