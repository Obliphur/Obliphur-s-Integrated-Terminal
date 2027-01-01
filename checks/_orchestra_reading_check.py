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
    assert '压缩交接' in msg and '搜索或链接不算已读' in msg and '方案乙' in msg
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
        result = work_state.incremental_read(store, tree, node, room, args, perform)
        work_state.remember(store, tree, node, room, 'read_file', args, result)
        return result

    first = read(head=30, tail=20)
    other = read(ranges=[[25,40],[45,60],[110,120]])
    assert other.ranges == [[31,40],[45,60]] and other.new_lines==26 and other.repeated_lines==17
    assert calls[-1]['ranges']==other.ranges and 'ROW0025' not in other and 'ROW0045' in other
    assert not read(start_line=35, end_line=55).complete and calls[-1]['ranges']==[[41,44]]
    node = json.loads(json.dumps(node))
    tree['nodes'] = [node]
    sent = raw = hits = 0
    for i in range(348):
        args = ({'ranges':[[101,120],[1,20],[15,60]]}, {'head':60,'tail':20},
                {'start_line':2,'end_line':60,'folder':'D1','encoding':'UTF8'})[i%3]
        out = read(**args)
        hits += int(out.new_lines==0 and isinstance(out,work_state.Reused))
        assert out.ranges==[] and not out.complete and 'ROW' not in out
        sent += len(out)
        raw += len('\n'.join(body.splitlines()[:59]))
    assert hits==348 and len(calls)==3 and sent < raw*.2
    assert workspace.version_key(workspace.resolve(room, path.name)) not in node['file_versions']
    assert 'ROW0001' in work_state.open_result(store,tree,node,room,dict(id=node['work_index'][0]['id']))
    assert 'ROW0001' in read(head=1, fresh=True) and 'ROW0001' in read(head=1,encoding='auto')
    assert read().complete and read().new_lines==0
    assert node['file_versions'][workspace.version_key(workspace.resolve(room, path.name))]==first.version
    # 在分析与读取缺口之间改版：不能把两个版本拼成一个回执。
    work_state.clear(store,tree)
    read(head=10)
    def race(query):
        path.write_text(body.replace('ROW','NEW'), 'utf8')
        return perform(query)
    changed = work_state.incremental_read(store,tree,node,room,dict(path=path.name,head=15),race)
    assert 'NEW0001' in changed and changed.ranges==[[1,15]] and changed.version!=first.version
    read(head=30)
    with store.open() as db:
        db.execute('UPDATE tool_outputs SET stamp=0 WHERE task=?',(tree['id'],))
    assert 'NEW0001' in read(head=20)
    node['tool_names'].remove('read_file')
    denied = work_state.incremental_read(store,tree,node,room,dict(path=path.name,head=20),lambda q: None)
    assert denied is None
    node['steps'] = [json.dumps(['read_file',args,'旧内容']) for args in calls[:3]]
    node['steps'].append('保留用户答复')
    node['steps'], _ = runtime._compact_steps(node['steps'], threshold=0, keep=2)
    node.update(progress_eval={'coverage':{'key':[[1,20]]}},reading_archive=[{'summary':'旧内容'}])
    work_state.forget_sources(node,revoked=True)
    assert '旧内容' not in str(node) and '保留用户答复' in node['steps'] and 'progress_eval' not in node
    print(f'P62 跨回执、缺口、重启、过期与改版 OK：合成无新增 {hits}/348，回执字符减少 {1-sent/raw:.1%}')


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
        out = work_state.incremental_read(store, tree, node, room, args, perform)
        assert versions.setdefault(key, out.version) == out.version
        requested = lines(spans)
        previous = seen.setdefault(key, set())
        new = requested - previous
        actual = lines(out.ranges)
        assert actual == new and not getattr(out, 'truncated', False), (i, key, new ^ actual)
        assert getattr(out, 'repeated_lines', 0) == len(requested - new)
        assert isinstance(out, work_state.Reused) == (not new)
        assert [s for s in out.splitlines() if s.startswith('V')] == [
            f'V{key:02} / {k:04} / ' + '正文材料'*8 for k in sorted(new)]
        previous.update(new)
        reuses += not new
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
    assert folds >= 2 and calls == 105 and reuses == 348, (folds, calls, reuses)
    assert node.get('reading_archive'), len(node['work_index'])
    assert progress_eval.summary(node)['no_gain'] >= 32
    print(f'P68 分段重建：{folds} 次折叠，453 读 / {calls} 次正文读取，复用 {reuses} 次，'
          '14709 行仅返回 4131 行，末 32 读无重复正文 OK')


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
    assert json.dumps(boss)==before and proj['boost'] and proj['report']['work_budget']==24000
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
        assert stat['recovery_boost'] == stat['restored_errors'] == stat['blocker_refs'] == 1
        assert '上轮末行' in msg and '上轮首行' in msg and msg.endswith(tail)
        assert 'ONLY_IN_LOG' not in str(stat) and ref not in str(stat)
        assert all(v in msg for v in out['coverage'].values()) and 'LAST' in msg
        assert set(re.findall(r'R[0-9a-f]{14}',msg)) <= work_state.live_results(store,tree,boss)
    assert not project(auto_compact=False)['boost'] and not project(is_agy=True)['boost']
    assert not project(compact_ratio=.5)['boost'] and not project(window=32000)['boost']
    assert 'blockers' not in context_assembler.assemble(tree,boss,room,window=160000,tools={},store=store)['coverage']
    boss['cost_pressure'] = dict(level=3)
    assert not project()['boost']
    boss.pop('cost_pressure')
    boss['recovery_boost'] = proj['boost']
    assert not project()['boost']
    print('P83–87 同键去重、16 员工、千次检索、两次折叠、重启、跨窗回填及单次升档 OK')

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
    assert not project()['boost']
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


def long_replay():
    """按长任务的实际轮数和百万窗口构造回执，离线检查最终请求而非只检查中间摘要。"""
    from orchestra import engine
    room = dict(id='one', level=1)
    node = tasks.node('main', 'one', '保留验收要求' + '约束信息'*1900)
    tree = dict(nodes=[node], scheduled=False, calls=0)
    work_progress.remember_decision(node, '路径选择', '保留已有数据')
    chat = dict(provider='api', agent=False, history=[dict(user='旧'*6000, answer='旧'*1200)], memory='固定记忆')
    ctx = dict(profile=dict(protocol='openai'), policy='auto', tools={'read_file':'path'}, info={}, notes='',
               context_window_tokens=1000000, token_scale=1.84)
    sizes, limits, folds = [], [], 0
    for i in range(353):
        tree['calls'] = i
        node['steps'].append(json.dumps(['run_program' if i%4 == 0 else 'read_file', dict(path=f'fake{i}.py'),
                                         str(i)+'资料'*410+'z'*2700+f'结果{i}'], ensure_ascii=False))
        node['steps'], hit = work_state.fold(node, 1000000, runtime._compact_steps, room=room, scale=1.84)
        folds += hit
        res = context_assembler.assemble(tree, node, room, window=1000000, scale=1.84, remember_excerpts=True)
        limit = idle_context.compact_threshold(1000000, room, state=node.get('compact_state'))
        limits.append(limit)
        ctx.update(_compact_limit=limit, _step_span=res['step_span'], _context_report=res['report'],
                   _work_budget=res['report']['work_budget'])
        msg = ''.join(engine._prompt(chat, res['message'], ctx, '', None, ctx['tools']))
        sizes.append(ctx['_prompt_stats']['input_estimate'])
        assert sizes[-1] < limit == 250000 and node['message'] in msg and f'结果{i}' in msg and '保留已有数据' in msg
        node['compact_state'], _ = idle_context.update_compact_state(
            node.get('compact_state'), room, compacted=hit or res['report']['threshold_triggered'])
    assert folds > 1 and max(sizes) <= 64000 and 20000 <= sum(sizes) // len(sizes) <= 35000
    print('353 轮回放 OK：折叠次数、平均估算、峰值估算、固定阈值、末轮估算', folds, sum(sizes)//len(sizes), max(sizes), max(limits), sizes[-1])


if __name__ == '__main__':
    long_replay()
    root = Path(tempstore.mkdtemp('misc', prefix='orchestra-reading-'))
    try:
        check(root)
        increments(root)
        historical_reads(root)
        continuity(root)
    finally:
        shutil.rmtree(root, ignore_errors=True)
