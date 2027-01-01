"""P34 本地能力匹配与委派建议；不启动客户端，也不接触用户画布。"""
from copy import deepcopy
from pathlib import Path
import shutil
import sqlite3
import sys
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import tempstore
from orchestra import board, communications, delegation, tasks, toolsets, workspace
from orchestra.profiles import Catalog


def fixture(store, message='分析库存周转风险并提出长短期优化策略'):
    graph = board.initial()
    graph['profiles'].append(dict(id='cli', name='离线测试', provider='codex', model='', instruction=''))
    # 离线基准固定为中等窗口，不受系统默认窗口变化影响；下方分别比较 128k 和 8k。
    graph['profile_limits'] = {'cli': {'context_window_tokens': 32768}}
    source, a = graph['rooms'][1:]
    source.update(profile='cli', delegate=True, name='主管', tool_plan='manage')
    a.update(profile='cli', name='甲组')
    b = dict(a, id='worker', name='乙组', x=400)
    graph['rooms'].append(b)
    graph['edges'].extend([['one', 'two'], ['one', 'worker']])
    graph['relations'] = [dict(source='one', target=k, actions=['delegate']) for k in ('two', 'worker')]
    board.validate(graph)
    tree = tasks.create(dict(source='main', target='one', message=message), graph, 0)
    desk = SimpleNamespace(folder=store.db.parent, catalog=Catalog(store.db.parent), hub=SimpleNamespace(jobs={}))
    job = SimpleNamespace(t=tree, desk=desk, db=store, graph=graph, rooms=board.effective_rooms(graph))
    grants = {'甲组': ['delegate'], '乙组': ['delegate']}
    n = tasks.current(tree)
    n['tool_names'] = sorted(toolsets.select(source, workspace.tools(source, grants)))
    return job, n, grants


def permissions(store):
    job, n, grants = fixture(store)
    a = job.rooms['two']
    before = deepcopy(job.t)

    def ids():
        return [x['id'] for x in delegation.candidates(job, n, grants)]

    assert ids() == ['two', 'worker'] and before == job.t
    for changes in (dict(paused=True), dict(accept=False), dict(policy='receive'),
                    dict(overrides={'one': 'receive'}), dict(profile=''), dict(profile='lost'), dict(portal='peer')):
        with patch.dict(a, changes):
            assert ids() == ['worker'], changes
    with patch.dict(a, policy='receive', overrides={'one': 'always'}):
        assert ids()[0] == 'two'
    with patch.dict(grants, {'甲组': ['send', 'review']}):
        assert ids() == ['worker']
    edge = job.graph['relations'][0]
    with patch.dict(edge, actions=['supervise', 'send']):
        assert ids() == ['worker']
    with patch.dict(edge, actions=['delegate', 'supervise']):
        assert '可监督' in delegation.candidates(job, n, grants)[0]['reasons']
    with patch.dict(n, call_chain=['two', 'one']):
        assert ids() == ['worker']
    with patch.dict(job.t['pair_turns'], {'one->two': communications.MAX_PAIR_TURNS}):
        assert ids() == ['worker']
    with patch.dict(job.t, scheduled=True):
        assert not ids()
    with patch.dict(n, tool_names=['send_message']):
        assert not ids()
    with patch.dict(job.rooms['one'], tool_plan='lookup'):
        assert not ids()
    assert job.t == before


def capabilities(store):
    job, n, grants = fixture(store, '读取文件并修改文件')
    a, b = job.rooms['two'], job.rooms['worker']
    folder = store.db.parent
    job.graph['areas'] = [dict(id='area', name='项目', color='jade', level=2, x=-200, y=0, w=450, h=200,
                               folders=[str(folder)]),
                          dict(id='other', name='其他', color='jade', level=2, x=300, y=0, w=200, h=200,
                               folders=[str(folder.parent)])]
    board.validate(job.graph)

    def rows(text=None):
        return delegation.candidates(job, n, grants, message=text)

    result = rows()
    assert result[0]['matched'] == ['read_file', 'write_file'] and '同工作区' in result[0]['reasons'], result
    assert str(folder) not in str(result)
    assert [r['id'] for r in rows('当前工作区修改文件')] == ['two']
    with patch.dict(b, backup='demo'), patch.dict(job.t, budget_policy='downgrade', budget_tokens=10, total_tokens=11):
        assert '演示配置' in rows('分析信息')[1]['reasons']
    with patch.dict(a, tool_plan='lookup'):
        assert rows()[0]['id'] == 'worker' and rows()[1]['matched'] == ['read_file']
    for changes in (dict(tool_plan='chat'), dict(mode='chat'), dict(deny_files=True), dict(tool_plan='manage'),
                    dict(tool_plan='custom', tool_allow=['progress'])):
        with patch.dict(a, changes):
            assert [r['id'] for r in rows()] == ['worker'], changes
    assert not rows('必须运行测试')
    with patch.dict(a, level=3), patch.dict(job.graph['areas'][0], folders=[str(workspace.ROOT)]):
        assert rows('必须运行测试')[0]['matched'] == ['run_test']
    with patch.dict(a, bridge=False):
        assert rows('查询课程列表')[0]['id'] == 'worker'
    with patch.dict(b, mcp_tools=['search']), patch.object(toolsets, 'registry', return_value={'search': {}}) as read:
        assert rows('请使用 mcp_search 查询')[0]['id'] == 'worker'
        assert not rows('请使用 mcp_other 查询') and read.call_count == 2
    with patch.dict(b, memory='专长库存周转，私密占位'):
        result = rows('分析库存周转')
        assert result[0]['id'] == 'worker' and '私密占位' not in str(result)
    with patch.dict(b, profile='oit:long'), patch.object(job.desk, 'catalog') as catalog:
        catalog.resolve.return_value = dict(preset='codex', context_window_tokens=128000)
        long, baseline = rows('研读完整资料')
        assert long['id'] == 'worker' and '长上下文' in long['reasons'] and long['score'] > baseline['score']
        with patch.dict(job.graph['profile_limits'], {'oit:long': {'context_window_tokens': 8000}}):
            normal, short = rows('研读完整资料')
            assert normal == baseline and normal['id'] == 'two' and normal['score'] > short['score']
            assert short['id'] == 'worker' and '长上下文' not in short['reasons']
        catalog.resolve.side_effect = ValueError('配置失效')
        assert rows('研读完整资料') == [baseline]


def prohibitions(store):
    for text in ('请主管不要派工', '本次任务禁止委派给任何员工。', '你不得把任务转交给其他人', '只允许主管本人完成',
                 '收集资料，不许调用其他员工！', '这次别再分工', '请勿委派', '不要 swarm', 'Do not delegate this task.'):
        job, node, grants = fixture(store, text)
        assert delegation.forbidden(job, node), text
        assert not delegation.hint(job, node, grants)
    for text in ('你可以自行完成', '无需分工', '不必委派', '自行决定是否派工', '请亲自处理', '不要委派给甲组',
                 '主管要不要委派？', '这次可不可以不委派', '示例：不要委派', '例如，禁止委派', '产品说明：\n- 主管不得派工',
                 '在这个产品里，主管禁止派工', '禁止使用', '翻译：禁止委派', '解释下面的句子：\n不要派工',
                 '如果员工不可用，不要派工', '任务消息“不要派工”', '```\n禁止派工\n```', '不要委派，但现在可以委派'):
        job, node, grants = fixture(store, text)
        assert not delegation.forbidden(job, node), text
    job, node, grants = fixture(store, '主管不得委派')
    child = tasks.node('one', 'worker', '允许委派', parent=node['id'], action='delegate')
    job.t['nodes'].append(child)
    communications.enqueue(job.t, child['id'], '允许分工', source='one')
    assert delegation.forbidden(job, child)
    communications.enqueue(job.t, node['id'], '可以重新委派')
    assert not delegation.forbidden(job, child) and not delegation.prohibited(job, node)
    node['instructions'] = communications.consume(job.t, node['id'])
    communications.enqueue(job.t, node['id'], '主管禁止派工')
    assert delegation.forbidden(job, node)
    communications.enqueue(job.t, node['id'], '撤销之前的禁止派工要求。现在可以分工')
    assert not delegation.forbidden(job, node)
    print('P65 区分明确派工禁令、软偏好和产品描述，仅用户能解除禁令 OK')


def costs(store):
    job, n, grants = fixture(store, '跨模块综合分析库存周转风险、供应链与成本')
    worker = job.rooms['worker']
    worker['profile'] = 'second'
    job.graph['profiles'].append(dict(job.graph['profiles'][-1], id='second', name='二号'))
    prices = job.graph['profile_limits']
    prices['cli'].update(input_price=8, output_price=24)
    prices['second'] = dict(context_window_tokens=32768)
    # 不把未知定价当作便宜，不凭单价派发简单工作。
    assert delegation.candidates(job, n, grants)[0]['id'] == 'two'
    assert '不委派' in delegation.hint(job, n, grants)
    prices['second'].update(input_price=7.9, output_price=23.9)
    assert '不委派' in delegation.hint(job, n, grants)
    prices['second'].update(input_price=1, output_price=3)
    before = deepcopy((job.graph, job.rooms, job.t))
    ranked = delegation.candidates(job, n, grants)
    assert ranked[0]['id'] == 'worker' and '预计成本较低' in ranked[0]['reasons']
    assert '乙组' in delegation.hint(job, n, grants)
    with patch.dict(n, message='简单核对：统计一项'):
        assert not delegation.hint(job, n, grants)
    with patch.dict(grants, 乙组=['send']):
        assert '乙组' not in delegation.hint(job, n, grants)
    with patch.dict(n, message='禁止派工，复杂调研由主管亲自完成'):
        assert not delegation.hint(job, n, grants)
        assert not delegation.candidates(job, n, grants, message='库存调研')
    assert before == (job.graph, job.rooms, job.t)
    print('P65 仅比较已有配置单价、扣除交接开销，禁止派工与改派权限不放宽 OK')


def history(store):
    job, n, grants = fixture(store)

    def first():
        return delegation.candidates(job, n, grants)[0]['id']

    def record(rid, text, status='已完成'):
        tree = tasks.create(dict(source='main', target=rid, message=text), job.graph, 0)
        tree.update(finished=True, status=status)
        tasks.current(tree).update(state=status, output='绝密历史原文')
        store.save(tree)
        return tree['id']

    assert first() == 'two'
    record('worker', '说明英语语法')
    assert first() == 'two'
    record('worker', '分析库存周转风险，绝密内容')
    assert first() == 'worker'
    busy = SimpleNamespace(desk=job.desk, finished=False, state={'room_states': {'worker': {'kind': 'working'}}})
    with patch.dict(job.desk.hub.jobs, active=busy):
        assert first() == 'two'
    with patch.object(store, 'open', side_effect=sqlite3.OperationalError('数据库忙')):
        assert first() == 'two'
    with patch.object(store, 'open', wraps=store.open) as opened:
        assert first() == 'worker' and opened.call_count == 1
        with patch.dict(job.rooms['two'], paused=True):
            assert first() == 'worker' and opened.call_count == 1
    record('worker', n['message'], '失败')
    assert first() == 'two'
    record('worker', n['message'])
    assert first() == 'worker'
    store.archive_finished(1e12)
    record('worker', n['message'] + 'x' * 70000)
    with store.open() as db:
        db.execute("INSERT INTO tasks VALUES ('bad',1,1,1,'{')")
    assert first() == 'two'


def hints(store):
    for msg in ('你好', '简单核对：委派两人并行处理', '不要委派，先查证再汇总', '由你自己完成复杂排查',
                '解释并行与依赖的区别', '先说你好再说再见', '分别解释这两个词', '同时给我中英两种说法'):
        job, n, grants = fixture(store, msg)
        with patch.object(store, 'open', side_effect=AssertionError(msg)):
            assert not delegation.hint(job, n, grants), msg
    msg = '委派两名员工分别调研库存风险与供货风险'
    job, n, grants = fixture(store, msg)

    def hint():
        return delegation.hint(job, n, grants)

    before = deepcopy(job.t)
    assert 'dispatch_parallel' in hint() and '甲组' in hint() and '乙组' in hint()
    assert before == job.t
    with patch.dict(job.t, scheduled=True):
        assert not hint()
    with patch.dict(job.t, limit=1):
        assert not hint()
    with patch.dict(n, lightweight=True):
        assert not hint()
    with patch.dict(n, tool_names=['request_task']):
        assert 'request_task' in hint() and 'dispatch_' not in hint()
    with patch.dict(job.rooms['worker'], paused=True):
        assert '缺口' in hint() and '乙组' not in hint()
    with patch.dict(grants, 乙组=['send'], 甲组=['send']):
        assert not hint()
    with patch.dict(job.t, nodes=[n, tasks.node('one', 'two', msg, parent=n['id'])]):
        assert not hint()
    job, n, grants = fixture(store, '请安排两名员工独立完成各自的市场调研')
    assert 'dispatch_parallel' in hint()
    job, n, grants = fixture(store, '请安排一名员工先检查资料，再交付分析报告')
    assert '单人委派' in hint()
    job, n, grants = fixture(store, '请先做市场调研，再根据调研结果撰写报告')
    assert 'dispatch_plan' in hint() and 'depends_on' in hint()
    with patch.dict(n, tool_names=['dispatch_parallel']):
        assert '缺口' in hint()
    job, n, grants = fixture(store, '请交给乙组分析库存风险')
    assert 'request_task' in hint() and '乙组' in hint() and '甲组' not in hint()
    with patch.dict(job.rooms['worker'], paused=True):
        assert '缺口' in hint() and '甲组' not in hint()
    job, n, grants = fixture(store, '交给乙组分析库存风险')
    with patch.dict(grants, {'甲组': ['delegate']}, clear=True):
        assert '甲组' not in hint() and '乙组' not in hint()
    job, n, grants = fixture(store, '跨模块综合分析库存周转风险、供应链与成本')
    assert '不委派' in hint()
    with patch.dict(job.rooms['worker'], memory='库存周转风险；秘密提示', notes='个人信息'):
        record = tasks.create(dict(source='main', target='worker', message='库存周转风险，绝密内容'), job.graph, 0)
        record.update(finished=True, status='已完成')
        tasks.current(record).update(state='已完成', output='绝密历史原文')
        store.save(record)
        result = hint()
        assert 'request_task' in result and '乙组' in result
        assert all(k not in result for k in ('个人信息', '秘密提示', '绝密', str(store.db), '库存周转'))
    job, n, grants = fixture(store, '委派开发先修改文件再运行测试')
    for rid, tool in [('two', 'write_file'), ('worker', 'run_test')]:
        job.rooms[rid].update(tool_plan='custom', tool_allow=[tool], level=3)
    job.graph['areas'] = [dict(x=-250, y=0, w=800, h=300, level=3, folders=[str(workspace.ROOT)])]
    result = hint()
    assert '依赖分工' in result and '写入' in result and '自检' in result and str(workspace.ROOT) not in result
    with patch.dict(job.rooms['worker'], tool_allow=[]):
        assert '缺口' in hint()


def integration(root):
    from _orchestra_p14_check import setup_org
    from _orchestra_p32_check import reply, wait
    hub,g = setup_org(root)
    req = dict(op='queue',source='main',target='one',revision=g['revision'],reset=True)
    try:
        with patch('orchestra.runtime.turn',return_value=reply(result='Hello')) as model:
            wait(hub,hub.request(dict(req,message='翻译：你好'))['id'],'已完成')
            assert model.call_count==1 and '委派建议' not in model.call_args.args[3]['notes']
        def action(chat,msg,folder,ctx):
            if chat['room_name']=='开发':
                return reply(result='库存分析已交付')
            if '库存分析已交付' in msg:
                return reply(result='已核对库存')
            assert '委派建议' in ctx['notes'] and '开发' in ctx['notes'] and 'request_task' in ctx['notes'],ctx['notes']
            return reply(tool='request_task',args=dict(target='开发',message='核对库存风险'))
        with patch('orchestra.runtime.turn',side_effect=action):
            done = wait(hub,hub.request(dict(req,message='请交给开发分析库存风险'))['id'],'已完成')
            assert done['nodes'][1]['target']=='two' and len(done['nodes'])==2
            assert done['nodes'][0]['delegation_log'][0]['delivered'] == 1
        for tool, args in [('request_task', dict(target='开发', message='核对库存')),
                           ('dispatch_parallel', dict(items=[dict(target=t, message='查库存') for t in ('开发','设计')])),
                           ('dispatch_plan', dict(steps=[dict(id='a', target='开发', message='核对库存')]))]:
            responses = [reply(tool=tool, args=args), reply(result='我已自行分析库存。')]
            with patch('orchestra.runtime.turn', side_effect=responses) as model:
                done = wait(hub,hub.request(dict(req,message='分析库存风险，主管禁止派工。'))['id'],'已完成')
                assert len(done['nodes']) == 1 and model.call_count == 2
                assert '明确禁止派工' in model.call_args.args[1]
        with patch('orchestra.runtime.turn',return_value=reply(tool='request_task',args=dict(target='审查',message='越权委派'))):
            failed = wait(hub,hub.request(dict(req,message='请交给审查分析库存风险'))['id'],'失败')
            assert len(failed['nodes'])==1 and '未授权' in failed['error']
        print('P34 实际派发、简单任务单轮、未授权拒绝 OK')
    finally:
        hub.close()


if __name__ == '__main__':
    root = Path(tempstore.mkdtemp('misc', prefix='orchestra-p34-'))
    try:
        db = tasks.Store(root)
        permissions(db)
        capabilities(db)
        costs(db)
        prohibitions(db)
        history(db)
        hints(db)
        integration(root)
        print('Orchestra P34 能力匹配与委派建议 OK')
    finally:
        shutil.rmtree(root)
