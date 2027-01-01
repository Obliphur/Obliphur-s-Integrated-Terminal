"""P50 全量验收与压力测试：办公室真实回放、10 项验收清单、诊断完整性与隐私、200 步压力与前端展示。"""
import json
from pathlib import Path
import shutil
import sys
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import tempstore
from orchestra import context_assembler, loop_guard, metering, runtime, subtask_results, tasks, telemetry, work_state
from _orchestra_p14_check import setup_org, tool, wait_task


def check_diagnostics_and_privacy():
    tree = {}
    ctx = {
        '_prompt_stats': dict(dedup_chars=120, trimmed_chars=300, resume=False, cache_request=True),
        '_context_report': dict(
            window=32000, token_scale=1.15,
            layers_tokens=dict(L0_L1=400, L2=800, L3=6000, L4=100, L5_budget=2500),
            step_dedup_chars=500, step_trimmed_chars=1200,
            repeated_ops=2, folded_steps=1, restored_reads=3, subtasks_inline=1, subtasks_summary=1,
        ),
        'meter_prompt': '绝密任务正文内容不可以进入诊断',
    }
    for _ in range(30):
        telemetry.finish(tree, ctx, time.monotonic() - 0.05, '绝密', '绝密输出')
    d = tree['diagnostics']
    # Bug 18 & 19：合并步骤层去重/裁剪，保留有界（<=24）纯数值轮次摘要且零正文泄露
    assert d['step_dedup_chars'] == 500 * 30 and d['step_trimmed_chars'] == 1200 * 30
    assert d['dedup_chars'] == (120 + 500) * 30 and d['trimmed_chars'] == (300 + 1200) * 30
    assert len(d['turns']) == 24
    assert d['restored_reads'] == 90 and d['turns'][-1]['restored_reads'] == 3
    assert '绝密' not in json.dumps(d, ensure_ascii=False)


def check_stress_and_normal_paging():
    # 验收 6：30 次分页读文件 + 20 次分页搜索零误判
    node = {}
    for i in range(30):
        res = loop_guard.observe(node, 'read_file', dict(path='big.py', start_line=i * 50 + 1, end_line=(i + 1) * 50), f'line block {i}')
        assert res['action'] == 'continue', res
    for i in range(20):
        res = loop_guard.observe(node, 'search_code', dict(query='desk', offset=i * 20), f'hit {i}')
        assert res['action'] == 'continue', res

    # 验收 11：200 轮步骤 + 6 并发下属长短混合交付压力测试
    boss = tasks.node('main', 'boss', '汇总六名员工方案并完成模块重构')
    children = []
    for i in range(6):
        c = tasks.node('boss', f'emp{i}', f'子任务 {i}', parent=boss['id'], action='delegate')
        c['state'] = '已完成'
        body = (f'员工{i}方案：\n' + ('详细说明。' * (120 if i % 2 == 0 else 450)) + f'\n结论：阶段 {i} 完成。')
        subtask_results.record_output(c, body)
        children.append(c)
    boss['steps'] = [json.dumps(['read_file', {'path': f'mod_{i}.py'}, 'def f():\n    pass\n' * 120]) for i in range(200)]
    tree = dict(id=boss['id'], nodes=[boss, *children], scheduled=False, workspace_epoch=0, calls=200)
    room = {'id': 'boss', 'level': 1, 'mounts': ['x'], 'mode': 'controlled'}
    rooms = {f'emp{i}': {'name': f'员工-{i}'} for i in range(6)}

    t0 = time.monotonic()
    res = context_assembler.assemble(tree, boss, room, window=32000, scale=1.0, rooms=rooms)
    elapsed = time.monotonic() - t0
    assert elapsed < 1.5, f'200 步组装过慢: {elapsed:.2f}s'
    assert res['report']['all_subtasks_done']
    assert res['report']['step_trimmed_chars'] > 0
    assert '员工-0' in res['message'] and '员工-5' in res['message']
    assert metering.estimate(res['message']) <= 32000


def check_file_replay(root):
    # 真实调度器与临时工作区：空目录、新建、同轮重叠窗口、写后强制复核。
    folder = root / 'project'
    folder.mkdir()
    hub, graph = setup_org(root / 'replay')
    graph['rooms'][1].update(level=5, tool_plan='dev', policy='always')
    graph['areas'] = [dict(id='a', name='开发', color='jade', x=-260, y=0, w=200, h=200, folders=[str(folder)])]
    body = '\n'.join(f'LINE_{i:03d}__' + 'x' * 90 for i in range(1, 201))
    prompts = []
    replies = [tool('list_files', path=''), tool('write_file', path='page.txt', content=body),
               dict(tools=[tool('read_file', path='page.txt', head=150),
                           tool('read_file', path='page.txt', start_line=50, end_line=180)]),
               tool('read_file', path='page.txt', start_line=80, end_line=120, fresh=True),
               dict(result='已按要求写入并核对 page.txt')]

    def model(chat, msg, folder, ctx):
        prompts.append(msg)
        return json.dumps(replies[len(prompts) - 1], ensure_ascii=False), 'mock', 'mock'

    try:
        graph = hub.request(dict(op='save_board', board=graph))
        req = dict(op='queue', source='main', target='one', revision=graph['revision'], message='请写入文件 page.txt 并核对文本')
        with patch('orchestra.runtime.turn', side_effect=model):
            tid = hub.request(req)['id']
            wait_task(hub, tid)
        tree = hub.main.tasks.load(tid)
        assert (folder / 'page.txt').read_text('utf8') == body
        assert len(prompts) == 5 and '可见 0 项' in prompts[1] and 'read_result' not in prompts[1]
        assert '正文回查' in prompts[2] and 'LINE_080__' not in prompts[2]
        assert prompts[-1].count('LINE_100__') == 1 and 'LINE_180__' in prompts[-1]
        assert 'LINE_199__' not in prompts[-1] and len(prompts[-1]) < 24000
        # 同文件按波次先补缺，101 行已在读取层跳过；组装时仅余强制复核的 41 行重叠。
        reads = [row[1] for row in tree['nodes'][0]['evidence'] if row[0]=='read_file']
        assert [r['actual_ranges'] for r in reads] == [[[1,150]], [[151,180]], [[80,120]]]
        assert tree['diagnostics']['read_lines_saved'] == reads[1]['repeated_lines'] == 101
        assert reads[1]['new_lines'] == 30 and not reads[2].get('repeated_lines')
        assert any('"fresh": true' in s and 'LINE_100__' in s for s in tree['nodes'][0]['steps'])
        assert tree['diagnostics']['step_dedup_chars'] > 4000
        assert tree['diagnostics']['step_trimmed_chars'] > len(body) - 400
        print(f'P50 真实工作区空目录与写后重叠读取回放：末轮 {len(prompts[-1])} 字符 OK')
    finally:
        hub.close()


def check_full_office_replay(root):
    # 验收 1、2、3、4、9、10：办公室讨论真实数据回放 + 零额外 AI 摘要调用 + 写入幂等防重
    hub, graph = setup_org(root)
    emp1 = ('横向剖面布局方案：\n' + ('人物表现、互动与服装细节设计。' * 110) + '\n结论：完成横向分层。')[:1601]
    emp2 = ('管理逻辑与数据语义，实施成本与风险分析：' * 25)[:404]
    assert len(emp1) == 1601 and len(emp2) == 404

    boss_step = 0
    def model(chat, msg, folder, ctx):
        nonlocal boss_step
        if chat['target'] == 'two':
            return json.dumps(dict(result=emp1), ensure_ascii=False), 'mock', 'mock'
        if chat['target'] == 'design':
            return json.dumps(dict(result=emp2), ensure_ascii=False), 'mock', 'mock'
        boss_step += 1
        if boss_step == 1:
            return json.dumps(tool('dispatch_parallel', items=[
                dict(target='开发', message='横向剖面方案'),
                dict(target='设计', message='管理逻辑方案'),
            ]), ensure_ascii=False), 'mock', 'mock'
        if boss_step in (2, 3, 4):
            # 模拟主管重复查询下属状态（真实故障复现）→ 被 L1/L2 自动纠偏，不直接失败
            return json.dumps(tool('inspect_subtasks', include_steps=True), ensure_ascii=False), 'mock', 'mock'
        if boss_step == 5:
            assert 'read_subtask_result' in msg and '均已完成' in msg
            tree = hub.main.tasks.load(next(iter(hub.jobs)))
            c1 = next(c for c in tree['nodes'] if c.get('target') == 'two')
            return json.dumps(tool('read_subtask_result', task_id=c1['id'], offset=0, limit=3000), ensure_ascii=False), 'mock', 'mock'
        # 最终成功整合并确认诊断记录了步骤层/轮次摘要且零额外 AI 摘要调用
        assert (emp1 in msg or json.dumps(emp1, ensure_ascii=False)[1:-1] in msg)
        assert emp2 in msg
        return json.dumps(dict(result='办公室改造方案已完整整合交付'), ensure_ascii=False), 'mock', 'mock'

    try:
        req = dict(op='queue', source='main', target='one', revision=graph['revision'], message='整理办公室改造方案', reset=True)
        with patch('orchestra.runtime.turn', side_effect=model) as mocked:
            tid = hub.request(req)['id']
            wait_task(hub, tid)
        tree = hub.main.tasks.load(tid)
        assert tree['status'] == '已完成'
        assert tree['diagnostics'].get('auto_recoveries', 0) >= 1
        assert len(tree['diagnostics'].get('turns', [])) >= 4
        # 总模型调用 = 2 名员工 + 主管 6 步 = 8 次（零额外 AI 摘要调用）
        assert mocked.call_count == 8, mocked.call_count
        # 验收 12：最小化诊断文本静态校验
        tc_js = (ROOT / 'orchestra' / 'task_center.js').read_text('utf8')
        st_js = (ROOT / 'orchestra' / 'studio.js').read_text('utf8')
        assert '步骤层去重' in tc_js and '末轮分层 Token' in tc_js
        assert '继续任务' in st_js and '更换模型' in st_js and '查看详情' in st_js
    finally:
        hub.close()


def check_01efcddb_regressions():
    # 回归 1：旧 [已折叠] 行命中关键词时，绝不允许挤掉最近一批 6 条未折叠工具结果
    stage = '为员工接入只读历史任务查询'
    old_folded = [
        f'[已折叠] read_file({{"path": "old_{i}.py"}}) → 只读历史任务查询 tasks.Store runtime capabilities 接入点'
        for i in range(40)
    ]
    fresh = [
        json.dumps(['read_result', {'id': f'RNEW{i}'}, f'FRESH_FILE_{i}_' + ('代码内容\n' * 120)], ensure_ascii=False)
        for i in range(5)
    ]
    node = {'id': 'n1', 'message': stage, 'steps': old_folded + fresh, 'tool_names': ['read_file', 'read_result'], 'work_index': []}
    tree = {'id': 't1', 'nodes': [node], 'workspace_epoch': 0, 'calls': 10, 'scheduled': False}
    room = {'id': 'one', 'level': 5, 'mounts': ['x'], 'mode': 'controlled'}
    ctx_text, _ = work_state.context_with_stats(tree, node, room, 32000, stage=stage, query_terms=(stage,), char_budget=18000)
    for i in range(5):
        assert f'FRESH_FILE_{i}_' in ctx_text, f'最新第 {i} 条未折叠结果被旧折叠行挤掉了'

    # 回归 2：_has_code_steps 须识别 read_result、无引号折叠行以及 work_index/file_versions
    assert context_assembler._has_code_steps(['[已折叠] read_file({"path": "a.py"}) → ...'])
    assert context_assembler._has_code_steps([json.dumps(['read_result', {'id': 'R1'}, 'ok'])])
    assert context_assembler._has_code_steps([], {'work_index': [{'id': 'R1'}]})
    b_after_fold = context_assembler.allocate_budgets(
        32000,
        has_subtasks=False,
        has_code_steps=context_assembler._has_code_steps(['[已折叠] read_file({"path": "a.py"}) → ...']),
    )
    assert b_after_fold['L3'] > b_after_fold['L5'] * 3, b_after_fold

    # 回归 3：fold() 只统计未折叠原始步骤，100 条旧折叠行 + 3 条小新步骤绝不反复触发 auto_compacted
    many_folded = ['（已按规则自动折叠 100 条早期步骤，保留最近 4 步详情）'] + [
        f'[已折叠] read_file({{"path": "m{i}.py"}}) → ' + ('摘要' * 120) for i in range(100)
    ]
    small_fresh = [json.dumps(['read_file', {'path': f'f{i}.py'}, 'short'], ensure_ascii=False) for i in range(3)]
    n_fold = {'steps': many_folded + small_fresh}
    _, did_fold = work_state.fold(n_fold, 32000, runtime._compact_steps)
    assert not did_fold, '旧折叠行不应反复触发 auto_compacted'

    # 回归 4：_compact_steps 将折叠摘要上限收敛到 48 条
    huge_steps = [json.dumps(['read_file', {'path': f'h{i}.py'}, '正文' * 200], ensure_ascii=False) for i in range(80)]
    compacted, changed = runtime._compact_steps(huge_steps, threshold=0, keep=4)
    assert changed
    assert len([s for s in compacted if s.startswith('[已折叠] ')]) <= 48
    assert '仅保留最近 48 条折叠摘要' in compacted[0]

    # 回归 5：loop_guard.observe() 在 guide/stop 时返回具体工具名与重复计数
    lg_node = {'calls': 0}
    verdict = None
    for step in range(1, 15):
        lg_node['calls'] = step
        v = loop_guard.observe(lg_node, 'read_result', {'id': 'R123'}, '相同内容')
        if v['action'] == 'stop':
            verdict = v
            break
    assert verdict and verdict['tool'] == 'read_result' and verdict['count'] >= 10, verdict
    assert lg_node['loop_history'][-1]['tool'] == 'read_result'

    # 回归 6：engine.turn() 记录系统提示 + 原生工具声明开销 _overhead_tokens，防止 token_scale 虚高
    import ai_assist as ai
    from orchestra import engine
    ctx_eng = dict(profile=dict(protocol='openai', family='chatgpt'), tools={'read_file': 'path', 'search_code': 'query'},
                   policy='auto', info={}, notes='', context_window_tokens=32000)
    chat_eng = dict(provider='api', agent=False, memory='偏好', history=[], sid='')
    with patch.object(ai, 'check_profile'), patch.object(ai, 'chat_messages', return_value='ok'):
        engine.turn(chat_eng, '检查代码', ROOT, ctx_eng)
    assert ctx_eng['_overhead_tokens'] > metering.estimate(engine._SYSTEM)
    assert runtime.TOKEN_SCALE_VERSION == 2


if __name__ == '__main__':
    check_diagnostics_and_privacy()
    check_stress_and_normal_paging()
    check_01efcddb_regressions()
    root = Path(tempstore.mkdtemp('misc', prefix='orchestra-p50-'))
    try:
        check_file_replay(root)
        check_full_office_replay(root)
        print('Orchestra P50 OK')
    finally:
        shutil.rmtree(root, ignore_errors=True)
