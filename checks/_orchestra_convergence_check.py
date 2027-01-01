"""P58–59：程序边界、同项复测、派工语义和阶段收敛。"""
import os
from pathlib import Path
import shutil
from unittest.mock import patch

from _orchestra_p52_check import reply, setup_org, tool, wait_task
import tempstore
from orchestra import acceptance, approvals, tool_dispatch, tool_queue, verifier, work_progress, work_state
from orchestra.runtime import READONLY_TOOLS


def requirements():
    for text in ('六人 YSM 换装、自由建造、多房间迁移、光影和复杂 NPC 行为另排后续，不阻塞嵌入验收。',
                 '支持三人游戏、四人联机', '创建六个房间，两个员工入住', '示例：委派六名员工',
                 '后续规划：委派六人执行', '不要派六人', '设计六位成员的头像'):
        req = verifier.extract_requirements(text)
        verifier.enrich_requirements(req, {'min_workers': 6}, [])
        assert req['min_workers'] == 0, (text, req)
    for text in ('委派六人', '安排 6 名下属', '六名员工分别负责', '请派出六位成员',
                 '六人游戏另排后续。请委派六人完成当前任务'):
        assert verifier.extract_requirements(text)['min_workers'] == 6, text
    print('派工人数与场景人数隔离 OK')


def migrated_counts():
    # 仅构造脱敏旧快照；数量来自待实现功能，不是派工人数。旧规则、旧模型两种来源都覆盖。
    for source in ('rules', 'rules+model'):
        for message, expected in (('先核验，六人联机另排后续。可自行决定是否分工。', 0),
                                  ('分六个阶段完成。', 0), ('六个模块，可自行决定是否分工。', 0),
                                  ('请委派六人完成当前任务。', 6),
                                  ('六人游戏另排后续。安排两名员工分别执行。', 2)):
            root = dict(id='lead', target='lead', message=message, steps=[])
            old = dict(source=source, min_workers=6, distinct_workers=True, version='v0:old')
            tree = dict(nodes=[root], requirements=old, calls=100, verify_attempts=2)
            graph = dict(rooms=[], edges=[])
            eff = verifier.sync_requirements(tree, root, graph)
            assert eff['version'] != 'v0:old' and eff['reqs']['min_workers'] == expected, (source, message, eff)
            assert tree['calls'] == 100 and tree['verify_attempts'] == 2
            report = verifier.verify_completion(tree, root, '已整理', verifier.build_ledger(tree), graph)
            assert any('人数不足' in item for item in report['missing_items']) == bool(expected), report
    # 修复人数不能绕过其他验收项。原来的失败反馈不是一组可信的新执行回执。
    root = dict(id='lead', target='lead', message='六人游戏另排后续，先运行测试。', steps=[])
    tree = dict(nodes=[root], requirements=dict(source='rules', min_workers=6))
    verifier.sync_requirements(tree, root)
    report = verifier.verify_completion(tree, root, '已整理', verifier.build_ledger(tree), dict(rooms=[]))
    assert not report['ok'] and any('run_test' in item for item in report['gaps']), report
    print('P66 旧人数缓存纠正、真实人数保留、独立验收门禁 OK')


def batch():
    run = tool('run_program', program='python', arguments=['--version'])
    read = tool('read_file', path='a')
    def prepare(*calls):
        return tool_dispatch.prepare(list(calls), {}, READONLY_TOOLS, {c['tool'] for c in calls}, dict(steps=[]))
    for success in (True, False):
        q = prepare(run, read, read)
        assert tool_queue.ready(q) == [0]
        tool_queue.start(q, 0)
        node = dict(tool_queue=q, tool_active=0)
        tool_dispatch.settle(node, run, '退出码 0' if success else '未知结果')
        assert tool_queue.ready(q) == ([1, 2] if success else [])
        if not success:
            assert all(row['state'] == 'skipped' for row in q['items'][1:])
    # Git 查询失败只拦截依赖项，而不是与其无关的文件读取。
    status = dict(tool('git', action='status'), id='status')
    q = prepare(status, read, dict(read, depends_on=['status']))
    tool_queue.start(q, 0)
    tool_dispatch.settle(dict(tool_queue=q, tool_active=0), status, '未知结果')
    assert q['items'][0]['state'] == 'failed' and tool_queue.ready(q) == [1]
    assert q['items'][2]['state'] == 'skipped'
    for program, reused in ((run, True), (tool('project_test', action='run'), False)):
        q = prepare(program, read)
        tool_queue.start(q, 0)
        tool_dispatch.settle(dict(tool_queue=q, tool_active=0), program, '退出码 0' if reused else '未知结果', reused=reused)
        assert not tool_queue.ready(q) and q['items'][1]['state'] == 'skipped'
    q = prepare(dict(read, id='first'), run, dict(read, depends_on=['first']))
    assert q['items'][2]['deps'] == [0, 1]
    try:
        prepare(dict(run, depends_on=['after']), dict(read, id='after'))
    except ValueError:
        pass
    else:
        raise AssertionError('程序不得依赖后置核对')
    for tail in (tool('write_file', path='x', content='y'), tool('ask_user', message='确认')):
        try:
            prepare(run, tail)
        except ValueError:
            continue
        raise AssertionError('不得自动续跑外部效果')
    print('批次程序成功后仅可读取、未知结果拦截 OK')


def retest():
    run = tool('run_program', program='python', arguments=['-m', 'pytest', 'test.py'])
    other = tool('run_program', program='python', arguments=['--version'])
    n, tree = dict(steps=[]), {}
    approvals.observe_failure(tree, n, run, '错误', dict(returncode=1))
    approvals.observe_failure(tree, n, other, '', dict(returncode=0))
    assert approvals.needs_correction(tree, n, run) and not approvals.needs_correction(tree, n, other)
    tree['write_epoch'] = 1
    assert not approvals.needs_correction(tree, n, run)
    approvals.observe_failure(tree, n, run, '成功', dict(returncode=0))
    assert tree['diagnostics']['program_retests_passed'] == 1 and not n['failed_programs']
    def receipt(start, ok, scope='same'):
        node = dict(steps=[], test_scope=scope, test_start=start)
        work_state.receipt(node, run, '退出码 ' + str(int(not ok)), ok=ok, write_epoch=int(ok))
        acceptance.mark_retest(tree, node, run, dict(returncode=int(not ok)))
        name, fields, output, passed = node['evidence'][-1]
        return dict(node='lead' if ok else 'worker', tool=name, args=fields, output=output, ok=passed)
    fail = receipt(0, False)
    for passed in (receipt(0, True), receipt(1, True, 'other')):
        assert acceptance.check_runs([passed, fail], tree)[0]
    passed = receipt(1, True)
    assert acceptance.check_runs([passed, fail], tree) == ([], False, True)
    tree['write_epoch'] += 1
    assert acceptance.check_runs([passed, fail], tree)[1]
    print('复测隔离不同命令、环境和并发，旧版通过不作现行凭证 OK')


def plan():
    node = dict(id='root', message='整理报告', target='one', steps=[])
    tree = dict(nodes=[node])
    parts = [dict(title='外部依赖', status='受阻', note='等待用户准备环境'),
             dict(title='离线检查', status='进行中', on_success='test:x')]
    assert work_progress.update(tree, node, dict(stages=parts))
    for i in range(38):
        parts[1]['note'] = str(i)
        assert not work_progress.update(tree, node, dict(stages=parts))
    assert tree['work_plan']['stages'][1]['note'] == '37'
    assert work_progress.settle_stage(tree, node, tool('run_test', name='x'), dict(status='success', returncode=0))
    report = verifier.verify_completion(tree, node, '报告', verifier.build_ledger(tree), dict(rooms=[]))
    assert not report['can_auto_repair'] and report['status'] == '部分完成'
    assert '等待用户准备环境' in str(report['missing_items'])
    print('进度备注合并、独立推进和受阻收敛 OK')


def delivery():
    from orchestra import delivery_state
    graph = dict(rooms=[])
    node = dict(id='lead', target='lead', message='运行测试', steps=[], evidence=[])
    tree = dict(nodes=[node], test_sequence=1)
    verifier.sync_requirements(tree, node, graph)
    run = tool('run_test', name='a.py')
    def hint():
        return delivery_state.hint(tree, node, graph, {}, None)
    def review():
        return verifier.verify_completion(tree, node, '已检查，附本轮结果。', verifier.build_ledger(tree), graph)
    work_state.receipt(node, run, '退出码 1', ok=False, write_epoch=0)
    assert '直接汇总' not in hint()
    report = review()
    assert not report['ok'] and report['can_auto_repair']
    tree.update(verify_attempts=1, repair_key=report['repair_key'], repair_gaps=report['gaps'],
                repair_version=verifier.effective_requirements(tree, node)['version'])
    work_state.receipt(node, run, '退出码 1', ok=False, write_epoch=0)
    assert not review()['can_auto_repair']
    tree['write_epoch'] = 1
    assert review()['can_auto_repair']
    tree['test_sequence'] += 1
    work_state.receipt(node, run, '退出码 0', ok=True, write_epoch=1)
    assert '直接汇总' in hint()
    for _ in range(100):
        assert not hint()
    assert review()['ok']
    tree['write_epoch'] = 2
    assert '直接汇总' not in hint() and not review()['ok']
    assert '过期' in delivery_state.stage_report(tree, node)
    assert '核实' in delivery_state.stage_report(dict(tree, effect='私有操作'), node)
    print('P67 交付就绪去重、同版缺口停止补办、更新后复核、过期与待核实报告 OK')


def cross_module(folder):
    from _orchestra_p32_check import wait
    from orchestra import workspace
    hub, g = setup_org(folder)
    try:
        g['rooms'][1].update(level=5, policy='always', tool_plan='auto')
        g = hub.request(dict(op='save_board', board=g))
        ask = dict(op='queue', source='main', target='one', revision=g['revision'], message='核对项目并汇总')
        source = folder / 'input.txt'
        read = tool('read_file', path=str(source))
        run = tool('run_program', program='python', arguments=['-m','pytest'], cwd=str(folder))
        query = tool('git', action='status', cwd=str(folder))
        tail = tool('list_files', path=str(folder))
        original = workspace.execute
        for change in (False, True):
            source.write_text('原版','utf8')
            events = []
            def execute(room, name, args, approve, **opts):
                if name == 'run_program':
                    approve('本地模拟测试', '项目验证')
                    events.append(name)
                    return '退出码 0\n模拟成功'
                events.append(name)
                if name == 'git':
                    return '退出码 0\n分支状态'
                return original(room, name, args, approve, **opts)
            with patch('orchestra.runtime.turn', side_effect=[reply(tools=[query,read,run,tail]),
                    reply(result='工作区核对记录。')]) as model, patch.object(workspace, 'execute', side_effect=execute):
                tid = hub.request(ask)['id']
                first = wait(hub, tid, '等待授权')
                assert events == ['git','read_file'] and first['calls'] == 1, events
                detail = hub.main.tasks.details(tid)
                assert '等待授权' in detail['stage_report']
                receipts = detail['diagnostics']['last_batch']
                assert [r['status'] for r in receipts] == ['success','success','approval','waiting'], receipts
                assert 'input.txt' not in str(receipts)
                if change:
                    source.write_text('改版','utf8')
                hub.request(dict(op='approve', id=tid, rev=first['rev'], approval=first['approval']['id'], accept=True))
                tree = wait(hub, tid, '已完成')
                batch = tree['nodes'][0]['last_batch']['items']
                assert model.call_count == 2 and not tree.get('effect')
                if change:
                    assert events == ['git','read_file'] and [r['status'] for r in batch][-2:] == ['failed','skipped'], batch
                    assert '前置读取已过期' in model.call_args.args[1]
                else:
                    assert events == ['git','read_file','run_program','list_files'], events
                    assert all(r['status']=='success' for r in batch)
                    assert '直接汇总' in model.call_args.args[1]
        stages = [dict(title='线下验收', status='受阻',note='等待人工验证'),
                  dict(title='核对输入',status='进行中')]
        done = [stages[0], dict(title='核对输入', status='已完成', note='已读取')]
        replies = [reply(tool='update_plan',args=dict(stages=stages)),reply(**read),
                   reply(tool='update_plan',args=dict(stages=done)),reply(result='文件核对完毕，尚需现场验收。')]
        with patch('orchestra.runtime.turn', side_effect=replies) as model:
            tree = wait(hub, hub.request(ask)['id'], '部分完成')
        assert '可独立推进' in model.call_args_list[1].args[1]
        assert '仅剩受阻阶段' in model.call_args.args[1]
        assert 'S01 待人工验证' in tree['nodes'][0]['output'] and not tree['verify_attempts']
        assert 'read_file' in verifier.build_ledger(tree)['succeeded_tools']
        print('P67 模拟程序逐项审批、旧版读取失效、末项回执后单轮汇总、局部受阻仍完成独立事项 OK')
    finally:
        hub.close()


def historical_tail(folder):
    """P68：真实调度、临时 Git 和文件工具，仅模拟主管回复。末八轮按历史事件顺序提交。"""
    import subprocess
    from _orchestra_loop_guard_check import FINAL_EVENTS, historical_usage
    from _orchestra_p31_check import wait
    from orchestra import engine, progress_eval, project_tools, tasks
    repo = folder / 'fixture'
    repo.mkdir(parents=True)
    repo = repo.resolve()
    path = repo / 'sample.txt'
    path.write_text('入口\n' + '\n'.join(f'条目{i}' for i in range(1, 51)), 'utf8')
    subprocess.run([project_tools._which('git'), 'init', '-q'], cwd=repo, check=True, timeout=15)
    hub, g = setup_org(folder)
    try:
        g['rooms'][1].update(level=5, policy='always', tool_plan='dev', retries=0)
        g = hub.request(dict(op='save_board', board=g))
        ask = dict(op='queue', source='main', target='one', revision=g['revision'], message='核实清单入口', reset=True)
        def plan(note):
            return tool('update_plan', stages=[dict(title='核对清单', status='进行中', note=note)])
        ops = dict(g=tool('git', action='status', cwd=str(repo)),
                   s=tool('search_code', path=str(path), query='入口'),
                   m=tool('file_manage', action='stat', path=str(path)),
                   r=tool('read_file', path=str(path), ranges=[[20,30],[10,21]]))
        # 先取得旧证据，避免把第一次查询误算成空转；再只改变计划备注和读取切片。
        initial = [plan('核实入口'), ops['g'], ops['s'], tool('read_file', path=str(path), head=40)]
        tail_usage = list(historical_usage())[-len(FINAL_EVENTS):]
        for deliver in (False, True):
            prompts, sizes = [], []
            def respond(chat, msg, folder, ctx):
                i = len(prompts)
                projection = dict(ctx)
                engine._prompt(chat, msg, projection, '', None, ctx['tools'])
                sizes.append(projection['_prompt_stats']['input_estimate'])
                prompts.append(msg)
                if not i:
                    return reply(tools=initial)
                if i <= len(FINAL_EVENTS):
                    # 仅保留历史末八轮用量合计，均摊作计量输入，不推算实际节省金额。
                    inputs, outputs, cached, _, _ = tail_usage[i-1]
                    ctx['usage'] = dict(input_tokens=inputs, output_tokens=outputs, cached_tokens=cached)
                    return reply(tools=[plan(str(i)) if code == 'p' else ops[code] for code in FINAL_EVENTS[i-1][1]])
                if deliver and i == 9:
                    # 不能以「收敛」阻止新的实质动作；只有成功的文件回执才推进阶段。
                    return reply(tool='write_file', args=dict(path=str(repo / 'result.txt'), content='清单首行是入口。'))
                if deliver and i == 10:
                    return reply(tool='update_plan', args=dict(stages=[dict(title='核对清单', status='已完成', note='已记录入口')]))
                if deliver and i == 11:
                    return reply(result='清单首行是入口。')
                assert i == 9, '无有效进展仍继续请求'
                return reply(tools=[plan('再看一次'), ops['g']])
            with patch('orchestra.runtime.turn', side_effect=respond):
                ident = hub.request(ask)['id']
                tree = wait(hub, ident, '已完成' if deliver else '待确认')
            node = tasks.current(tree)
            assert len(prompts) == tree['calls'] == (12 if deliver else 10) and not tree.get('effect')
            levels = [i for i in range(1,9) if f'连续 {i} 轮' in prompts[i+1]]
            assert levels == [2,4,6,8], levels
            assert [FINAL_EVENTS[i-1][0] for i in levels] == [16,46,74,105]
            diag = tree['diagnostics']
            assert (diag['measured_input'], diag['measured_cached']) == (578105, 47872)
            assert tree['estimated_turns'] == len(prompts) - 8
            usage = diag['work_usage']
            for groups in (usage['by_stage'], usage['after_progress']):
                for key in ('calls','in_tokens','cached_tokens','out_tokens','estimated_turns'):
                    assert sum(row[key] for row in groups.values()) == tree[key], (key, groups)
                assert abs(sum(row['cost_est'] for row in groups.values()) - tree['cost_est']) < 1e-9
            assert usage['after_progress']['review']['calls'] >= 6
            assert 0 < min(sizes) and max(sizes) <= 64000 and sum(sizes) <= 35000 * len(sizes), sizes
            receipts = node['tool_receipts']
            failed = [r for r in receipts if r['result']['status'] != 'success']
            assert not failed, failed
            for turn, (_, batch) in enumerate(FINAL_EVENTS, 2):
                names = [r['tool'] for r in receipts if r['turn']==turn]
                assert names == ['update_plan' if c=='p' else ops[c]['tool'] for c in batch], (turn, names)
            assert tree['work_plan']['revision'] == (2 if deliver else 1) and tree['diagnostics']['covered_reads'] == 1
            assert tree['diagnostics']['read_lines_saved'] == 21
            assert progress_eval.summary(node)['no_gain'] == (0 if deliver else 8)
            if deliver:
                assert (repo / 'result.txt').read_text('utf8') == '清单首行是入口。'
                assert node['output'] == '清单首行是入口。' and not node.get('stall_report')
            else:
                assert node['stall_report']['count'] == 8 and not tree['finished']
                assert max(r['turn'] for r in receipts) == 9 and not (repo / 'result.txt').exists()
                print(f'P68 临时项目末八轮最终输入估算：均值 {sum(sizes[1:9])//8}，峰值 {max(sizes[1:9])}')
                assert 'S01' in tree['question'] and '已保留' in tree['question']
    finally:
        hub.close()
    print('P68 末八轮真实调度：逐项回执、578105 输入计量守恒、2/4/6/8 轮纠偏（历史跨度 105 秒）、暂停与正常交付 OK')


def blocked_goals():
    """P88：脱敏回放超出短期去重窗口的查询；不执行命令、不访问用户目录。"""
    import json
    from orchestra import loop_guard, progress_eval, source_tools
    search = tool('search_code', query='换个说法')
    test = tool('run_test', name='next.py')
    stages = [dict(title='实测', status='受阻', note='等待设备'),
              dict(title='修复', status='进行中', on_success='write:D1/a')]
    node = dict(id='root', message='修改文件并运行测试', steps=[])
    tree = dict(nodes=[node], requirements=verifier.extract_requirements(node['message']))
    work_progress.update(tree, node, dict(stages=stages))
    checkpoints = {}
    for i in range(1, 33):
        node.update(calls=i, progress_reports=[dict(message=f'已完成 {i} 项')])
        # 交替在查询前后混入新页、旧页、无关文件，既不多记，也不冲销累计的查询。
        def recall():
            start = (i % 9) * 10
            progress_eval.observe(node, 'read_result', dict(id='R1', offset=start),
                                  f'历史资料 R1，字符 {start}:{start+10}/100', tree=tree, reused=True)
        if i % 3 == 0:
            recall()
        for j in range(3):
            key = str((i * 3 + j) % 49)
            progress_eval.observe(node, 'search_code', dict(query=key), '命中' + key, tree=tree)
        if i % 2 == 0:
            recall()
            out = source_tools.ReadResult('节选', 'v1', [[i,i]], 70)
            progress_eval.observe(node, 'read_file', dict(path='other'), out, tree=tree)
        progress_eval.observe(node, 'inspect_subtasks', {}, '轮询', tree=tree)
        progress_eval.plan(node, False)
        assert progress_eval.summary(node)['no_result'] == i and not progress_eval.summary(node)['no_gain']
        tree = json.loads(json.dumps(tree))
        node = tree['nodes'][0]
        hint = progress_eval.guidance(node, tree)
        if hint:
            checkpoints[i] = hint['action']
            assert i == hint['count'] and (i == 32 or progress_eval.guidance(node, tree) is None)
        if i < 32:
            assert loop_guard.evaluate_turn(node, tree, calls=[search])['action'] == 'continue'
    assert checkpoints == {6:'guide', 12:'guide', 18:'rebuild', 24:'guide', 32:'guide'}, checkpoints
    assert loop_guard.evaluate_turn(node, tree, calls=[search])['action'] == 'continue'
    tree['work_plan']['stages'][1]['status'] = '已完成'
    verdict = loop_guard.evaluate_turn(node, tree, calls=[search])
    assert verdict['action'] == 'converge' and verdict['goal_stalled']
    page = tool('read_result', id='R2', offset=0)
    assert loop_guard.evaluate_turn(node, tree, calls=[page, search])['goal_stalled']
    assert loop_guard.evaluate_turn(node, tree, calls=[page])['action'] == 'continue'
    for c in (test, tool('project_test', action='run'), tool('run_program', program='pytest'),
              tool('browser_test', path='a.html'), tool('write_file'), tool('dispatch_parallel')):
        assert loop_guard.evaluate_turn(node, tree, calls=[search, c])['action'] == 'continue'
    assert loop_guard.evaluate_turn(node, tree, raw='已核实')['action'] == 'continue'
    assert progress_eval.guidance(node, tree)['count'] == 32
    for extra in (dict(effect='待核实'), dict(approval={'id':'a'}), dict(question='等待'),
                  dict(nodes=[node, dict(parent='root', state='执行中')])):
        assert not progress_eval.guidance(node, dict(tree, **extra))
    assert not progress_eval.guidance(dict(node, waiting_batch=['x']), tree)
    assert not progress_eval.guidance(node, dict(tree, work_plan=dict(stages=[stages[1]])))
    research = dict(tree, work_plan=dict(stages=[stages[0]]), requirements={})
    assert not progress_eval.guidance(node, research)
    research['work_plan']['stages'] = [dict(stages[0], resume_on='file:D1/notes')]
    assert not progress_eval.guidance(node, research)
    for status in ('等待授权','待确认','预算挂起'):
        assert not progress_eval.guidance(node, dict(tree, nodes=[node,dict(parent='root',state=status)]))
    assert progress_eval.guidance(node, dict(research, write_epoch=0, requirements=tree['requirements']))['action'] == 'converge'
    node['calls'] += 1
    progress_eval.observe(node, 'run_test', test['args'], '退出码 1\n失败位置', tree=tree)
    assert progress_eval.summary(node)['no_result'] == 0
    for i in range(8):
        node['calls'] += 1
        progress_eval.observe(node, 'run_test', test['args'], '退出码 1\n失败位置', tree=tree)
    verdict = loop_guard.evaluate_turn(node, tree, calls=[test])
    assert verdict['action'] == 'converge' and 'goal_stalled' not in verdict
    assert loop_guard.evaluate_turn(node, tree, calls=[tool('run_test', name='new.py')])['action'] == 'continue'
    node['calls'] += 1
    progress_eval.observe(node, 'edit_file', {}, '已修改', tree=tree, changed=True)
    for i in range(1, 70):
        node['calls'] += 1
        args = dict(path='a', ranges=[[i, i]])
        assert loop_guard.evaluate_turn(node, tree, calls=[tool('read_file', **args)])['action'] == 'continue'
        out = source_tools.ReadResult('节选', 'v1', args['ranges'], 70)
        progress_eval.observe(node, 'read_file', args, out, tree=tree)
        assert not progress_eval.summary(node)['no_result'] and not progress_eval.guidance(node, tree)
    for i in range(1, 49):
        node['calls'] += 1
        if i % 3:
            progress_eval.observe(node, 'search_code', {}, f'结果{i}', tree=tree)
        else:
            progress_eval.observe(node, 'read_result', dict(id='R3', offset=i),
                                  f'历史资料 R3，字符 {i}:{i+1}/100', tree=tree, reused=True)
        assert progress_eval.summary(node)['no_result'] == i - i // 3
    assert loop_guard.evaluate_turn(node, tree, calls=[search])['goal_stalled']
    # 即使每轮都是新的查询结果，受阻工程也不能靠更新检索词维持短周期 L0 而无限绕过收敛。
    for engineering in (True, False):
        progress_eval.clear(node)
        sample = tree if engineering else research
        first = None
        for i in range(105):
            node['calls'] += 1
            progress_eval.observe(node, 'search_code', {}, f'命中{i % 49}', tree=sample)
            hint = progress_eval.guidance(node, sample)
            if hint and hint['action']=='converge' and not first:
                first = i + 1
        assert first == (32 if engineering else None), first
    print('P88 受阻工程 49 种轮换、6/12/18/24/32 分级、真验证与新覆盖、审批和并行隔离 OK')


def blocked_runtime(folder):
    """仅用临时组织和样例文件，验证发送前提示及发送后拦截，不额外调用模型。"""
    from _orchestra_p31_check import wait
    hub, g = setup_org(folder)
    try:
        g['rooms'][1].update(level=5, policy='always', tool_plan='dev', retries=0)
        g = hub.request(dict(op='save_board', board=g))
        sample = folder / 'fixture.txt'
        sample.write_text('\n'.join(f'关键词{i:02d}' for i in range(33)), 'utf8')
        ask = dict(op='queue', source='main', target='one', revision=g['revision'], message='运行测试，核对文件', reset=True)
        replies = [reply(tool='update_plan', args=dict(stages=[dict(title='实测', status='受阻', note='等待设备')]))]
        replies.extend(reply(tool='search_code', args=dict(path=str(sample), query=f'关键词{i:02d}')) for i in range(33))
        with patch('orchestra.runtime.turn', side_effect=replies) as model:
            tree = wait(hub, hub.request(ask)['id'], '部分完成')
        node = tree['nodes'][0]
        assert tree['calls'] == model.call_count == 34 and node['stall_report']['count'] == 32
        assert max(r['turn'] for r in node['tool_receipts']) == 33 and not tree.get('effect')
        assert [i for i in range(1, 33) if f'受阻工程连续 {i} 轮' in model.call_args_list[i+1].args[1]] == [6,12,18,24,32]
        print('P88 临时项目全部剩余受阻，32 轮后停止查询，无额外模型调用 OK')
    finally:
        hub.close()


def live(folder):
    hub, g = setup_org(folder)
    try:
        g['rooms'][1].update(level=5)
        g = hub.request(dict(op='save_board', board=g))
        ask = dict(op='queue', source='main', target='one', revision=g['revision'], message='核对目录')
        query = tool('list_files', path=str(folder))
        git = tool('run_program', program='git', arguments=['--version'], cwd=str(folder))
        replies = [reply(tools=[git, query]), reply(result='已核对目录')]
        if os.name == 'nt':
            replies.insert(0, reply(tool='run_program', args={'program': 'not-a-real-script.cmd'}))
        with patch('orchestra.runtime.turn', side_effect=replies):
            job = wait_task(hub, hub.request(ask)['id'])
        tree = hub.main.tasks.load(job['id'])
        history = tree['nodes'][0]['steps']
        assert sum('git version' in s for s in history) == 1, history
        assert sum(s.startswith('["list_files"') for s in history) == 1 and not tree.get('effect')
        if os.name == 'nt':
            assert any('不能运行批处理' in s or '不支持直接运行批处理' in s for s in history)
    finally:
        hub.close()
    print('本地真实调度与未启动纠偏 OK')


if __name__ == '__main__':
    requirements()
    migrated_counts()
    batch()
    retest()
    plan()
    blocked_goals()
    folder = Path(tempstore.mkdtemp('misc', prefix='orchestra-convergence-'))
    try:
        delivery()
        cross_module(folder/'mixed')
        historical_tail(folder/'history')
        blocked_runtime(folder/'blocked')
        live(folder)
    finally:
        shutil.rmtree(folder)
