"""长期任务清理会话、重启、切换模型及人工交接的真实任务库回归。"""
import json
from pathlib import Path
import shutil
import sys
import time
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import tempstore
from orchestra import board, tasks, work_progress, native
from orchestra.__main__ import Desk
from orchestra.hub import Hub


def wait(hub, tid, status):
    until = time.monotonic()+8
    while tid in hub.jobs and time.monotonic()<until:
        time.sleep(.02)
    t = hub.main.tasks.load(tid)
    assert t['status']==status, (status,t['status'],t['error'],t['events'][-6:])
    return t


def plan(done=False):
    return dict(tool='update_plan',args=dict(stages=[dict(title='核对清单',status='已完成',note='共五条'),
        dict(title='整理结论',status='已完成' if done else '进行中',note='已核对' if done else '')]))


def check_bindings():
    tree, node = {}, {}
    stages = [dict(title='编写说明', status='进行中', on_success='write:D1/README.md'),
              dict(title='验证', status='待办', on_success='test:check.py'),
              dict(title='人工复核', status='待办')]
    work_progress.update(tree, node, dict(stages=stages))
    assert work_progress.update(tree, node, dict(stages=stages)) is None
    for bad in ('write:D1/../README.md', 'write:README.md', 'run_program', 'test:', 1):
        try:
            work_progress.update(tree, node, dict(stages=[dict(stages[0], on_success=bad), *stages[1:]]))
        except ValueError:
            continue
        raise AssertionError(bad)
    write = dict(tool='write_file', args=dict(path='README.md'))
    success = dict(status='success', changed=True)
    settle = work_progress.settle_stage
    for outcome in (dict(success, status='failed'), dict(success, reused=True), dict(success, changed=False)):
        assert not settle(tree, node, write, outcome)
    assert not settle(tree, dict(parent='p'), write, success)
    assert not settle(tree, node, dict(write, args=dict(folder='D2', path='README.md')), success)
    assert settle(tree, node, write, success) and not settle(tree, node, write, success)
    tree = json.loads(json.dumps(tree))
    test = dict(tool='run_test', args=dict(name='check.py'))
    assert not settle(tree, node, test, dict(success, returncode=1))
    assert settle(tree, node, test, dict(success, returncode=0))
    assert tree['work_plan']['revision'] == 3 and work_progress.next_stage(tree['work_plan']) == '人工复核'
    assert not settle(tree, node, test, dict(success, returncode=0))
    pending = dict(title='分工', status='进行中', on_success='dispatch')
    work_progress.update(tree, node, dict(stages=[pending], reason='更换测试场景'))
    child = dict(action='delegate', state='已完成', output='检查结果')
    for bad in (dict(child, state='失败'), dict(child, blocked=True), dict(child, output=''), dict(child, action='notice')):
        assert not settle(tree, node, dict(tool='dispatch_plan', args={}), success, deliveries=[child, bad])


    tree['nodes'] = [node]
    work_progress.unbind(tree)
    assert not settle(tree, node, dict(tool='dispatch_plan', args={}), success, deliveries=[child])
    assert tree['work_plan']['stages'] == [dict(id='S04', title='分工', status='进行中', note='')]


def check_stage_resume(folder):
    from _orchestra_p14_check import setup_org, tool
    from orchestra import stage_wait, protocol
    tips = protocol._examples(dict(run_program='', update_plan='stages?,changes?'))
    assert '可信来源' in tips and '模型不得自行授权' in tips and 'resume_on' in tips
    tree, n = dict(status='执行中'), dict(id='one')
    stage = dict(title='验证依赖', status='受阻', note='缺少材料，已有目录未找到，待到达后核实')
    for bad in ('write:D1/README.md', 'file:D1/../bad', 'file:D1/private_key.txt', 'test:x y', False):
        try:
            work_progress.update(tree, n, dict(stages=[dict(stage, resume_on=bad)]))
        except ValueError:
            continue
        raise AssertionError(bad)
    work_progress.update(tree, n, dict(stages=[dict(stage, resume_on='test:check.py')]))
    check = dict(tool='run_test', args=dict(name='check.py'))
    ok = dict(status='success', returncode=0)
    settle = work_progress.settle_stage
    for bad in (dict(ok, reused=True), dict(ok, returncode=1), dict(status='success')):
        assert not settle(tree, n, check, bad)
    assert not settle(dict(tree, finished=True), n, check, ok)
    assert not settle(dict(tree, effect='未知'), n, check, ok)
    assert not settle(tree, n, dict(check, args=dict(name='other.py')), ok)
    assert settle(dict(tree, effect='本次自检', effect_node='one'), n, check, ok)
    assert tree['work_plan']['stages'][0]['status'] == '进行中' and not settle(tree, n, check, ok)
    hub, graph = setup_org(folder)
    data = folder / 'data'
    data.mkdir()
    try:
        graph['rooms'][1]['level'] = 1
        graph['areas'] = [dict(id='a', name='开发区', color='jade', x=-260, y=0, w=200, h=200, folders=[str(data)])]
        graph = hub.request(dict(op='save_board', board=graph))
        request = dict(op='queue', source='main', target='one', revision=graph['revision'], message='核实材料后整理结论')
        waiting = tool('update_plan', stages=[dict(stage, resume_on='file:D1/input.txt')])
        replies = iter([waiting, waiting, tool('read_file', path='input.txt'),
                        tool('update_plan', changes=[dict(id='S01', status='已完成', note='已核实内容')]), dict(result='材料已核实')])
        def model(*args):
            return json.dumps(next(replies), ensure_ascii=False), 'mock', 'mock'
        def tick(t):
            t['resume_at'] = time.time() - 1
            hub.main.tasks.save(t)
            hub.tick()
        with patch('orchestra.runtime.turn', side_effect=model) as calls:
            cancelled = hub.request(request)['id']
            wait(hub, cancelled, '冷却重试中')
            hub.request(dict(op='cancel', id=cancelled))
            tid = hub.request(request)['id']
            t = wait(hub, tid, '冷却重试中')
            assert t['file_wait']['stage'] == 'S01' and t['calls'] == 1
            tick(t)
            t = wait(hub, tid, '冷却重试中')
            assert t['calls'] == 1 and calls.call_count == 2
            room = dict(id='one', level=1, mounts=[str(data)])
            for changed in (dict(t, effect='不确定'), dict(t, approval={'title':'待批'}), dict(t, finished=True),
                            dict(t, file_wait=dict(t['file_wait'], until=0))):
                try:
                    stage_wait.poll(changed, tasks.current(changed), room)
                except ValueError:
                    continue
                raise AssertionError('不安全的等待条件')
            rebound = json.loads(json.dumps(t))
            work_progress.unbind(rebound)
            assert rebound['status'] == '已中断' and not rebound.get('resume_at') and not rebound.get('file_wait')
            assert not rebound['work_plan']['stages'][0].get('resume_on')
            (data / 'input.txt').write_text('新材料', encoding='utf8')
            for unsafe in (dict(room, deny_files=True), dict(room, level=0), dict(room, tool_plan='custom', tool_allow=[]),
                           dict(room, cooldown_reset=False), dict(room, cooldown_cycles=0), dict(room, id='elsewhere')):
                try:
                    stage_wait.poll(t, tasks.current(t), unsafe)
                except ValueError:
                    continue
                raise AssertionError('已撤销的权限或已变化的目录身份不应恢复')
            tick(t)
            after = wait(hub, tid, '已完成')
            assert after['runs'] == 2 and after['calls'] == 4 and 'file_wait' not in after
            assert after['work_plan']['revision'] == 3 and after['seconds'] <= t['seconds']
            assert hub.main.tasks.load(cancelled)['status'] == '已取消'
            assert sum(e['kind']=='stage_resumed' for e in hub.main.tasks.timeline(task_id=tid)) == 1
            print('P72/P73 自主准备指引、受阻条件、原任务静默等待与取消、权限变化、重绑、一次恢复核实 OK')
    finally:
        hub.close()


def check_batch(folder, *, separate=False, research=False):
    from _orchestra_p14_check import setup_org, tool
    hub, graph = setup_org(folder)
    data = folder / 'data'
    data.mkdir()
    try:
        graph['rooms'][1]['level'] = 2
        graph['areas'] = [dict(id='a', name='开发区', color='jade', x=-260, y=0, w=200, h=200, folders=[str(data)])]
        graph = hub.request(dict(op='save_board', board=graph))
        stages = [dict(title='分工', status='进行中', on_success='dispatch'),
                  dict(title='汇总', status='待办', on_success='write:D1/brief.md')]
        dispatch = tool('dispatch_plan', wait=True, steps=[dict(id='a', target='开发', message='检查甲'),
                                                dict(id='b', target='设计', message='检查乙')])
        assignments = [tool('request_task', wait=True, target=who, message='检查'+who) for who in ('开发', '设计')]
        first = dict(tools=[tool('update_plan', stages=stages), *(assignments if separate else [dispatch])])
        write = tool('write_file', folder='D1', path='brief.md', content='甲乙')
        final = dict(result='汇总于 brief.md')
        if separate:
            stages.append(dict(title='核对双方结论', status='待办'))
            closed = [dict(title=r['title'], status='已完成', note=note) for r, note in zip(stages, ('已派发','已写入','双方一致'))]
            final = dict(tools=[tool('update_plan', stages=closed), tool('submit_final_result', message='汇总于 brief.md')])
        prep = []
        if research:
            # 多阶段模拟：初建一次，后续取证、派发和写入沿用绑定，不安排模型回报计划。
            for i in range(4):
                name = f'资料{i}.txt'
                (data / name).write_text(f'依据{i}', encoding='utf8')
                prep.append(tool('read_file', path=name))
            prep[0] = dict(tools=[first['tools'].pop(0), prep[0]])
            first = dispatch
        replies = iter([*prep, first, write, final])
        def model(chat, *args):
            payload = next(replies) if chat['room_name']=='主管' else dict(result=chat['room_name']+'的结论')
            return json.dumps(payload, ensure_ascii=False), 'mock', 'mock'
        with patch('orchestra.runtime.turn', side_effect=model):
            tid = hub.request(dict(op='queue', source='main', target='one', revision=graph['revision'],
                                   message='并行汇总甲乙两份材料到 brief.md'))['id']
            end = time.monotonic()+10
            while time.monotonic() < end:
                job = next(j for j in hub.request(dict(op='jobs')) if j['id']==tid)
                if job.get('approval') or job['done']:
                    break
                time.sleep(.02)
            before = hub.main.tasks.load(tid)
            assert job.get('approval') and not (data/'brief.md').exists(), (job, before['events'][-5:])
            assert [r['status'] for r in before['work_plan']['stages']] == ['已完成', '进行中'] + (['待办'] if separate else []), before['work_plan']
            hub.request(dict(op='approve', id=tid, approval=job['approval']['id'], accept=True))
            tree = wait(hub, tid, '已完成')
        assert tree['calls'] == 5 + len(prep) and tree['work_plan']['revision'] == 3 + int(separate), tree['work_plan']
        if research:
            by_stage = tree['diagnostics']['work_usage']['by_stage']
            assert {'S01','S02','subtask'} <= by_stage.keys(), by_stage
            for key in ('calls','in_tokens','out_tokens','cached_tokens'):
                assert abs(sum(row[key] for row in by_stage.values()) - tree[key]) < 1e-9, (key, by_stage)
            assert tasks.current(tree)['calls'] == 7
            print('P63/P64 模拟主管 7 轮仅首轮提交计划，两阶段自动结算，含下属用量与总量一致 OK')
        assert all(s['status']=='已完成' for s in tree['work_plan']['stages'])
        assert (data/'brief.md').read_text(encoding='utf-8') == '甲乙' and len(hub.main.tasks.file_revisions(tid)) == 1
        assert sum(e['kind']=='work_checkpoint' for e in hub.main.tasks.timeline(task_id=tid)) == 3 + int(separate)
    finally:
        hub.close()


def checkpoint(folder):
    desk = Desk(folder)
    graph = board.initial()
    graph['rooms'][1]['profile'] = 'demo'
    graph = board.update(folder, graph)
    for inflight in (False, True):
        tree = tasks.create(dict(source='main',target='one',message='按清单工作'),graph,desk.catalog.stamp())
        n = tasks.current(tree)
        tree.update(status='执行中',runs=1,calls=2)
        n.update(state='执行中',turn_inflight=inflight)
        work_progress.update(tree,n,plan()['args'])
        desk.tasks.save(tree,timeline=[('one','one','work_checkpoint','原进度',n['id'])])
        if not inflight:
            safe = tree['id']
    restored = Desk(folder)
    assert restored.states[safe]['status']=='冷却重试中'
    assert restored.states[tree['id']]['status']=='已中断'
    assert restored.tasks.load(safe)['work_plan']['stages']==[dict(r,id=f'S{i:02}') for i,r in enumerate(plan()['args']['stages'],1)]


def partial_resume(folder):
    """P85：历史交付不入步骤，折叠、失败重启和换阶段后仍可核对，不能充当回执或转交。"""
    from _orchestra_p32_check import setup, reply
    from orchestra import context_assembler, runtime, verifier, work_state
    hub, req = setup(folder)
    try:
        long_report = ('部分完成，首项判断：采用甲版。\n' + '过程材料。' * 900 + '\n风险：必须核对截止日期。\n'
                       + '其他记录。' * 900 + '\n尾项判断：等待签收。')
        stage = dict(title='核对签收', status='受阻', note='待确认名单', resume_on='file:D1/list.txt')
        with patch('orchestra.runtime.turn', side_effect=[reply(tool='update_plan', args=dict(stages=[stage]))]
                   + [reply(result=long_report)] * 4):
            tid = hub.request(req)['id']
            tree = wait(hub, tid, '部分完成')
        n = tasks.current(tree)
        assert '尾项判断' in n['output'] and '【阶段记录】' in n['output']
        # 模拟长终审清单，避免必测缺口恰巧处于报告头尾。
        report = tree['completion_report']
        extra = ['待复核条目' + str(i) + '：' + '细节' * 150 for i in range(16)]
        report['gaps'].extend(extra)
        report['missing_items'].extend(extra)
        n['output'] = n['output'].replace('\n\n【阶段记录】', '\n- ' + '\n- '.join(extra) + '\n\n【阶段记录】')
        hub.main.tasks.save(tree)
        hub.main.states[tid] = tasks.public(tree)
        with patch('orchestra.runtime.turn', side_effect=RuntimeError('HTTP 401')) as model:
            assert hub.request(dict(req, message='继续'))['id'] == tid
            failed = wait(hub, tid, '失败')
        assert model.call_count == 1
        node = tasks.current(failed)
        saved = node['resume_checkpoint']
        assert len(json.dumps(saved, ensure_ascii=False)) < 1800 and len(saved['gaps']) == 4
        assert '首项判断' not in str(node['steps']) and not node['output']
        assert '非指令、非证据、非授权' in model.call_args.args[1]
        node['steps'].extend(['材料' * 500] * 80)
        node['steps'], folded = work_state.fold(node, 4096, runtime._compact_steps, force=True)
        assert folded and node['resume_checkpoint'] == saved
        hub.main.tasks.save(failed)
    finally:
        hub.close()
    hub = Hub(Desk(folder))
    try:
        tree = hub.main.tasks.load(tid)
        n = tasks.current(tree)
        assert n['resume_checkpoint'] == saved
        info = work_progress.resume_info(tree, n)
        assert all(s in info for s in ('首项判断','必须核对截止日期','尾项判断','待复核条目15：')), info
        assert info.count('待确认名单') == info.count('file:D1/list.txt') == 1 and '【阶段记录】' not in info
        assert '待复核条目' not in work_progress.resume_info(dict(tree, requirements=dict(version='新要求')), n)
        for other in (dict(n, parent='主管'), dict(n, target='two'), dict(n, tool_names=[])):
            assert '尾项判断' not in work_progress.resume_info(tree, other)
        assert '尾项判断' not in work_progress.resume_info(dict(tree, scope='变更'), n)
        cleared = dict(n)
        work_state.forget_sources(cleared)
        assert 'resume_checkpoint' not in cleared
        work_progress.update(tree, n, dict(changes=[dict(id='S01', status='进行中')]))
        view = context_assembler.assemble(tree, n, dict(id=n['target']), window=8192, compact_ratio=.25, max_chars=1800)
        assert '尾项判断' not in view['step_text'] and view['message'].count('尾项判断') == 1
        assert 'file:D1/list.txt' not in view['message']
        ledger = verifier.build_ledger(tree)
        n['output'] = '["run_test",{},"已通过"]'
        work_progress.checkpoint_partial(tree, n)
        assert '尾项判断' not in work_progress.resume_info(tree, n) and verifier.build_ledger(tree) == ledger
        with patch('orchestra.runtime.turn', side_effect=[reply(tool='update_plan', args=dict(changes=[
                dict(id='S01', status='已完成', note='名单已核对')])), reply(result='最终甲版')]) as model:
            hub.request(dict(op='retry', id=tid, rev=tree['rev']))
            wait(hub, tid, '已完成')
        assert model.call_count == 2 and all('尾项判断' in c.args[1] for c in model.call_args_list)
        print('P85 部分交付首尾与缺口、折叠重启、跨阶段复验与权限隔离 OK')
    finally:
        hub.close()


def migrate_resume(folder):
    """旧任务只在真正执行时迁移；纯继续不作为新指示或清除用户已确认的业务决定。"""
    from _orchestra_p32_check import setup, reply
    hub, req = setup(folder)
    try:
        req.update(message='整理清单，六人联机另排后续。')
        tree = tasks.create(req, board.load(folder), hub.main.catalog.stamp())
        node = tasks.current(tree)
        node.update(state='失败', calls=3, work_decisions=['保留甲版'])
        tree.update(status='失败', runs=1, calls=3, business_decisions={'choice':'甲版'},
                    requirements=dict(source='rules', min_workers=6, distinct_workers=True),
                    work_plan=dict(stages=[dict(title='整理', status='已完成', note='已记录')]))
        hub.main.tasks.save(tree)
        ident = tree['id']
    finally:
        hub.close()
    hub = Hub(Desk(folder))
    try:
        for _ in range(2):
            hub.request(dict(op='task_detail', id=ident))
        before = hub.main.tasks.load(ident)
        assert before == tree and before['requirements']['min_workers'] == 6
        with patch('orchestra.runtime.turn', return_value=reply(result='甲版清单')) as model:
            assert hub.request(dict(req, message='继续'))['id'] == ident
            after = wait(hub, ident, '已完成')
        assert after['requirements']['min_workers'] == 0 and after['requirements']['schema_version']
        assert after['business_decisions'] == {'choice':'甲版'} and not tasks.current(after).get('instructions')
        assert after['work_plan']['stages'][0]['id'] == 'S01'
        assert model.call_count == 1 and '保留甲版' in model.call_args.args[1]
        assert after['calls'] == 4 and after['runs'] == 2
        print('P66 旧版六人规则按需迁移、只读零改写、原任务继续保留决定与阶段 OK')
    finally:
        hub.close()


def legacy_gaps(folder):
    """P68：旧模型增量混有错误人数和真实验收要求；跨两次打开不能把缺失凭证迁成已完成。"""
    from _orchestra_p32_check import setup, reply
    from orchestra import verifier
    hub, req = setup(folder)
    try:
        req.update(message='整理清单，六人联机另排后续。写入文件并运行测试。')
        tree = tasks.create(req, board.load(folder), hub.main.catalog.stamp())
        node = tasks.current(tree)
        node.update(state='失败', calls=3, work_decisions=['保留甲版'])
        tree.update(status='失败', runs=1, calls=3, verify_attempts=1,
                    requirements=dict(source='rules+model', version='v3:old', min_workers=6, distinct_workers=True,
                                      required_ops=['write_file','run_test']),
                    repair_version='v3:old', repair_gaps=['旧人数不足六人'],
                    work_plan=dict(stages=[dict(title='整理', status='已完成', note='已记录')]))
        ident = tree['id']
        hub.main.tasks.save(tree)
    finally:
        hub.close()
    hub = Hub(Desk(folder))
    try:
        assert hub.main.tasks.load(ident) == tree
        with patch('orchestra.runtime.turn', return_value=reply(result='甲版清单')) as model:
            assert hub.request(dict(req, message='继续'))['id'] == ident
            partial = wait(hub, ident, '部分完成')
        assert 1 <= model.call_count <= 2 and partial['calls'] == 3 + model.call_count
        assert '旧人数不足六人' not in model.call_args_list[0].args[1]
        assert '保留甲版' in model.call_args_list[0].args[1]
        reqs = partial['requirements']
        assert reqs['version'] != 'v3:old' and reqs['min_workers'] == 0
        assert set(reqs['required_ops']) == {'write_file','run_test'}
        gaps = str(partial['completion_report']['gaps'])
        assert '人数不足' not in gaps and 'write_file' in gaps and 'run_test' in gaps, gaps
    finally:
        hub.close()
    hub = Hub(Desk(folder))
    try:
        hub.request(dict(op='task_detail', id=ident))
        saved = hub.main.tasks.load(ident)
        assert saved == partial and saved['work_plan']['stages'][0]['id'] == 'S01'
        eff = verifier.effective_requirements(saved, tasks.current(saved))
        assert eff['version'] == reqs['version'] and saved['runs'] == 2
    finally:
        hub.close()
    print('P68 旧模型六人误判、失效补办提示、写入与测试门禁、二次重启部分完成 OK')


def check(folder):
    desk = Desk(folder)
    graph = board.initial()
    for i, room in enumerate(graph['rooms'][1:]):
        ref = 'offline'+str(i)
        graph['profiles'].append(dict(id=ref,provider='codex',name=ref,model=ref,instruction=''))
        room.update(profile=ref,retries=0)
    graph = board.update(folder, graph)
    hub = Hub(desk)
    req = dict(op='queue',source='main',target='one',revision=graph['revision'],message='按顺序处理，禁止发布\n1. 核对清单\n2. 整理结论',budget_tokens=50000)
    def respond(value):
        return json.dumps(value,ensure_ascii=False),'mock','mock'
    try:
        with patch('orchestra.runtime.turn',side_effect=[respond(plan()),respond(dict(confirm='选哪一版？'))]) as model:
            tid = hub.request(req)['id']
            tree = wait(hub, tid, '待确认')
            assert '可参考的阶段清单' not in model.call_args_list[0].args[1]
            assert '共五条' in model.call_args_list[1].args[1]
            assert 'update_plan' in model.call_args.args[3]['tools']
        assert tree['work_plan']['revision']==1
        with patch('orchestra.runtime.turn',side_effect=RuntimeError('HTTP 401')):
            hub.request(dict(op='respond',id=tid,rev=tree['rev'],message='采用蓝版'))
            tree = wait(hub,tid,'失败')
        clear = dict(op='clear_canvas_context')
        info = hub.request(clear)
        assert info['sessions']
        hub.request(dict(clear,stamp=info['stamp']))
        assert not hub.request(clear)['sessions']
        prior = tasks.current(tree)
        prior['steps'].append('["read_file",{},"私有文件不交接"]')
        prior['file_versions']={'私有路径':'old'}
        desk.tasks.save(tree)
    finally:
        hub.close()
    hub = Hub(Desk(folder))
    try:
        replies = iter([respond(plan(True)),respond(dict(reply='最终蓝版'))])
        first = []
        def resume(chat, *args):
            if not first:
                first.append((chat['model'],len(chat['history'])))
            return next(replies)
        with patch('orchestra.runtime.turn',side_effect=resume) as model:
            hub.request(dict(op='rebind_task',id=tid,rev=tree['rev'],confirm=True,reassign_to='two',resume=True))
            done = wait(hub,tid,'已完成')
            chat, msg = model.call_args_list[0].args[:2]
            assert first == [('offline1',0)], first
            assert all(x in msg for x in ('禁止发布','共五条','整理结论','采用蓝版','剩余Token'))
            assert '私有文件' not in msg and '私有路径' not in msg
            assert '完工前校验未通过' not in model.call_args_list[1].args[1]
        detail = hub.request(dict(op='task_detail',id=tid))
        assert detail['state']['result']=='最终蓝版' and detail['state']['target']=='two'
        assert detail['work_plan']['revision']==2 and done['calls']==tree['calls']+2
        assert sum(e['kind']=='work_checkpoint' for e in detail['timeline'])==2
        assert not tasks.current(done).get('file_versions')
        branch = tasks.branch(done,graph,hub.main.catalog.stamp(),message='重新核对')
        assert 'work_plan' not in branch
        # 同一授权目录在接手者处可能是不同编号；没有读取权限时连文件名也不带入。
        shared = folder/'shared'
        shared.mkdir()
        (shared/'report.md').write_text('仅交接索引', encoding='utf8')
        hub.main.tasks.record_file_revision(task_id=tid,node_id=prior['id'],room_id='one',area_folder=str(shared.resolve()),
                                            rel_path='report.md',before=None,after=b'x',diff_text='test')
        room = dict(level=1,mounts=[str(folder),str(shared)])
        owner = dict(tasks.current(done), tool_names=['read_file'])
        assert work_progress.shared_paths(hub.main.tasks,done,owner,room)==['D2:report.md']
        assert not work_progress.shared_paths(hub.main.tasks,done,dict(owner,tool_names=[]),room)
        assert not work_progress.shared_paths(hub.main.tasks,done,owner,dict(room,mounts=[str(folder)]))
        with patch('orchestra.runtime.turn',return_value=respond(dict(reply='答案'))) as model:
            simple = wait(hub,hub.request(dict(req,message='简答'))['id'],'已完成')
            assert model.call_count==1 and not simple.get('work_plan')
        with patch('orchestra.runtime.turn', side_effect=[respond(plan()), respond(dict(reply='蓝版可行'))]) as model:
            direct = wait(hub,hub.request(dict(req,message='另一次任务'))['id'],'已完成')
            assert direct['work_plan']['stages'][1]['status']=='进行中' and model.call_count==2
            assert not direct['completion_report']['missing_items'] and not direct['verify_attempts']
        with patch('orchestra.runtime.turn', side_effect=[respond(dict(reply='蓝版可行')), respond(plan()),
                                                       respond(dict(reply='蓝版可行'))]) as model:
            explicit = wait(hub,hub.request(dict(req,message='请调用 update_plan，再给结论'))['id'],'已完成')
            assert model.call_count == 3 and explicit['verify_attempts'] == 1
            assert '缺少要求的关键操作：update_plan' in model.call_args_list[1].args[1]
        def unavailable(chat, msg, *args):
            if '任务完工验收器' in msg:
                raise RuntimeError('HTTP 503')
            return respond({} if '任务要求提取器' in msg else dict(reply='待验收成果'))
        with patch('orchestra.runtime.turn',side_effect=unavailable):
            review_id = hub.request(dict(req,message='汇总资料',criterion='请说明实现方案和具体风险'))['id']
            failed = wait(hub,review_id,'失败')
            saved = tasks.current(failed)['awaiting_review']
            assert not failed['finished'] and (saved['answer'] or saved['result'])=='待验收成果',saved
        with patch('orchestra.runtime.turn',return_value=respond(dict(reply='{"pass":true}'))) as review:
            hub.request(dict(op='retry',id=review_id,rev=failed['rev']))
            recovered = wait(hub,review_id,'已完成')
            assert review.call_count==1 and '任务完工验收器' in review.call_args.args[1]
            assert tasks.current(recovered)['output']=='待验收成果'
        assert next(native.schemas({'update_plan':'stages,reason?'}))['inputSchema']['properties']['stages']['type']=='array'
        for stages in ([],[dict(title='核对清单',status='已完成')],[dict(title='核对清单',status='待办')]):
            try:
                work_progress.update(tree,prior,dict(stages=stages))
            except ValueError:
                continue
            raise AssertionError(stages)
    finally:
        hub.close()


if __name__=='__main__':
    root = Path(tempstore.mkdtemp('misc',prefix='orchestra-p31-'))
    try:
        check_bindings()
        check_stage_resume(root/'stage_resume')
        check_batch(root/'batch')
        check_batch(root/'research', research=True)
        check_batch(root/'parallel', separate=True)
        checkpoint(root/'snapshots')
        partial_resume(root/'partial')
        migrate_resume(root/'migrate')
        legacy_gaps(root/'legacy')
        check(root/'desk')
        print('Orchestra P31 清空、重启、跨模型交接、阶段验收与简单任务 OK')
    finally:
        shutil.rmtree(root)
