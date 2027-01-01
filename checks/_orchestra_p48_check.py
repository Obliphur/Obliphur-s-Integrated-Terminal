"""P48 离线检查：六层上下文架构、动态 Token 预算、估算自校正、分段 notes 与统一最终预算检查。"""
import json
from pathlib import Path
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import ai_assist as ai
from orchestra import context_assembler, engine, idle_context, metering, source_tools, subtask_results, tasks, work_state


def check_budgets_and_scale():
    # 动态重分配：单人编程 → L3 显著大于 L2；多人讨论 → L2 显著大于 L3
    b_code = context_assembler.allocate_budgets(32000, has_subtasks=False, has_code_steps=True)
    b_disc = context_assembler.allocate_budgets(32000, has_subtasks=True, has_code_steps=False)
    b_both = context_assembler.allocate_budgets(32000, has_subtasks=True, has_code_steps=True)
    assert b_code['L3'] > b_code['L2'] * 5, b_code
    assert b_disc['L2'] > b_disc['L3'] * 2, b_disc
    assert b_both['L2'] > 0 and b_both['L3'] > 0 and b_both['reserve'] >= 512

    # 供应商用量自校正 EMA 平滑收敛 & 钳位
    s = 1.0
    for _ in range(10):
        s = metering.update_scale(s, 1000, 1800)
    assert 1.7 <= s <= 1.85, s
    assert metering.update_scale(1.0, 1000, 99999) <= 2.5
    assert metering.update_scale(1.0, 1000, 1) >= 0.5
    assert metering.calibrated_estimate('a' * 400, 1.5) == 150

    # 自动识别与固定预留上限
    assert idle_context.infer_context_window('gemini-helium-high') == 1000000
    assert idle_context.infer_context_window('claude-sonnet-5-6') == 1000000
    assert idle_context.infer_context_window('claude-opus-4-6') == 1000000
    assert idle_context.infer_context_window('claude-fable-5-1') == 1000000
    assert idle_context.infer_context_window('claude-haiku-4-5-20251001') == 200000
    assert idle_context.infer_context_window('gpt-6.3-astra') == 272000
    assert idle_context.infer_context_window('gpt-6.2-sol') == 500000
    assert idle_context.infer_context_window('gpt-5.2') == 400000
    assert idle_context.infer_context_window('gpt-5.4') == 1000000
    assert idle_context.infer_context_window('gpt-4o') == 128000
    assert idle_context.infer_context_window('unknown-custom-model') is None
    assert idle_context.DEFAULT_CONTEXT_WINDOW == 1000000
    assert idle_context.resolve_context_window({'model': 'unknown-custom-model'}) == 1000000
    assert idle_context.resolve_context_window({'model': 'unknown-custom-model', 'detected_context_window': 96000, 'detected_context_window_model': 'unknown-custom-model'}) == 96000
    assert idle_context.resolve_context_window({'model': 'other-custom-model', 'detected_context_window': 96000, 'detected_context_window_model': 'unknown-custom-model'}) == 1000000
    assert idle_context.resolve_context_window({'model': 'gemini-helium-high', 'context_window_tokens': 64000}) == 64000
    from ai_assist import ai_http
    assert ai_http._extract_context_window({'top_provider': {'context_length': 131072}}) == 131072
    assert ai_http._extract_context_window({'runtime': {'max_input_tokens': 1000000}}) == 1000000
    assert ai_http._extract_context_window({'limits': {'context': '262144'}}) == 262144
    assert ai_http._extract_context_window({'architecture': {'context_length': 163840.0}}) == 163840
    assert ai_http._extract_context_window({'context_length': 2097152}) == 2000000
    assert ai_http._extract_context_window({'max_tokens': 8192}) is None
    cli_prof = {'kind': 'cli', 'protocol': 'cli', 'provider': 'codex', 'model': 'my-codex-model'}
    cli_ck = ('codex', 'cli')
    with ai_http._STATE_LOCK:
        ai_http.MODEL_WINDOW_CACHE[cli_ck] = {'my-codex-model': 272000}
    try:
        assert ai_http.model_context_window(cli_prof) == 272000
        assert idle_context.resolve_context_window(cli_prof) == 272000
    finally:
        with ai_http._STATE_LOCK:
            ai_http.MODEL_WINDOW_CACHE.pop(cli_ck, None)
    fake_prof = {'protocol': 'openai', 'base_url': 'https://example.test/v1', 'api_key': 'sk-test', 'model': 'gpt-4o'}
    ck = ai_http._model_cache_key(fake_prof)
    with ai_http._STATE_LOCK:
        ai_http.MODEL_WINDOW_CACHE[ck] = {'gpt-4o': 256000}
    try:
        assert idle_context.resolve_context_window(fake_prof) == 256000
        assert idle_context.resolve_context_window(dict(fake_prof, context_window_tokens=100000)) == 100000
    finally:
        with ai_http._STATE_LOCK:
            ai_http.MODEL_WINDOW_CACHE.pop(ck, None)
    class _FakeCatalog:
        def resolve(self, ref):
            return {'model': 'gemini-helium-high'}
    assert idle_context.context_window({}, 'oit:test', _FakeCatalog()) == 1000000
    assert idle_context.context_window({'profile_limits': {'oit:test': {'context_window_tokens': 80000}}}, 'oit:test', _FakeCatalog()) == 80000
    assert idle_context.context_window({}, 'unknown') == 1000000

    # 200K 大窗口固定预留 16384，L3 不再被 54000 字符硬截断
    b_200k = context_assembler.allocate_budgets(200000, has_subtasks=False, has_code_steps=True)
    assert b_200k['reserve'] == 16384, b_200k
    big_node = tasks.node('main', 'boss', '大窗口源码核查')
    big_node['steps'] = [json.dumps(['read_file', {'path': f'mod_{i}.py'}, 'z' * 8000]) for i in range(12)]
    big_tree = dict(id=big_node['id'], nodes=[big_node], scheduled=False, workspace_epoch=0, calls=1)
    big_res = context_assembler.assemble(big_tree, big_node, {'id': 'boss', 'level': 1}, window=200000, scale=1.0)
    # P63 软工作预算按实际工作分配，不再把 200K 物理窗口整体当作工作容量。
    assert 54000 < len(big_res['step_text']) < 96000, len(big_res['step_text'])
    assert big_res['report']['layers_tokens']['L3'] <= big_res['report']['budgets']['L3']
    assert big_res['report']['work_budget'] == 24000, big_res['report']
    assert big_res['report']['work_kind'] and big_res['report']['work_budget_reason']
    # 固定原任务超出软预算时仍完整保留，不能反向修改目标或配置阈值。
    fixed_node = tasks.node('main', 'boss', '固定长要求：' + '不得省略的约束。' * 3200)
    fixed_tree = dict(id=fixed_node['id'], nodes=[fixed_node], scheduled=False, workspace_epoch=0, calls=1)
    fixed_res = context_assembler.assemble(fixed_tree, fixed_node, {'id': 'boss', 'level': 1}, window=200000, scale=1.0)
    assert fixed_node['message'] in fixed_res['message']
    assert fixed_res['report']['work_budget'] < metering.calibrated_estimate(fixed_node['message'], 1.0)
    assert fixed_res['report']['compact_hard_limit'] == 50000
    assert fixed_res['report']['budgets']['L5'] == 0

    # 盈余流转只迁移不复制：同时含下属与代码步骤时，总预算绝不超出百万窗口。
    boss = tasks.node('main', 'boss', '汇总审计结果')
    boss['steps'] = [json.dumps(['read_file', {'path': 'a.py'}, 'x' * 1200])]
    sub = tasks.node('boss', 'worker', '子审计', parent=boss['id'], action='delegate')
    sub.update(state='已完成', output='子任务发现 1 个问题')
    mix_tree = dict(id=boss['id'], nodes=[boss, sub], scheduled=False, workspace_epoch=0, calls=2)
    mix_res = context_assembler.assemble(
        mix_tree, boss, {'id': 'boss', 'level': 1}, window=1000000, scale=1.0,
        rooms={'boss': {'name': '主管'}, 'worker': {'name': '员工'}},
    )
    mb = mix_res['report']['budgets']
    assert sum(mb[k] for k in ('L0_L1', 'L2', 'L3', 'L4', 'L5')) <= mix_res['report']['window'], mb


def check_work_budget():
    room = dict(id='boss', level=1)
    node = tasks.node('main', 'boss', '')
    tree = dict(nodes=[node], scheduled=False)
    for message, kind, low, high in (
        ('进度如何？', 'simple_status', 4, 8), ('查找入口文件', 'file_locate', 8, 16),
        ('解释这个函数', 'single_question', 12, 24), ('修改单模块', 'single_module', 16, 32),
        ('修改 a.py 和 b.py', 'cross_file', 24, 48), ('调试并发故障', 'complex_debug', 32, 64),
        ('阶段交接', 'phase_handoff', 16, 32), ('最终验收', 'final_acceptance', 32, 96),
    ):
        node['message'] = message
        for level in range(5):
            node['cost_pressure'] = dict(level=level, streak=12)
            rep = context_assembler.assemble(tree, node, room, window=1000000, protocol_tokens=2400)['report']
            assert rep['work_kind'] == kind and low * 1000 <= rep['work_budget'] <= high * 1000
            assert rep['work_pressure_level'] == level and rep['compact_hard_limit'] == 250000
            assert rep['budgets']['protocol'] == 2400
            assert sum(v for k, v in rep['budgets'].items() if k != 'reserve') <= rep['work_budget']

    # 只对可丢弃历史降载；升压和恢复不改变真实窗口、配置阈值或最新证据。
    node['message'] = '核对资料，禁止修改项目'
    error = '最近失败：依赖缺失，禁止跳过检查'
    latest = json.dumps(['run_test', {}, '前' * 1800 + '最新回执' + '后' * 1800], ensure_ascii=False)
    node['steps'] = [error] + [json.dumps(['read_file', dict(path=f'{i}.py'), 'x' * 9000]) for i in range(20)] + [latest]
    tail = '补充指示：只读核对，不能写入'
    chat = dict(provider='api', agent=False, memory='固定偏好', history=[dict(user='审批记录', approval=True)] +
                [dict(user='早期背景' + str(i) + '甲' * 250) for i in range(120)])
    def prompt(pressure, auto=True, extra=''):
        node['cost_pressure'] = pressure
        out = context_assembler.assemble(tree, node, room, window=1000000, auto_compact=auto,
                                         docs=extra, remember_excerpts=True)
        rep = out['report']
        ctx = dict(profile=dict(protocol='openai'), policy='auto', info={}, notes='旧经验',
                   context_window_tokens=rep['window'], _compact_limit=rep['compact_hard_limit'] if auto else 0,
                   _work_budget=rep['work_budget'], _step_span=out['step_span'], _context_report=rep,
                   _instruction_tail=tail)
        text = ''.join(engine._prompt(chat, out['message'] + tail, ctx, '', None, {'read_file':'path'}))
        stats = ctx['_prompt_stats']
        assert all(k in text for k in (error, latest, node['message'], tail, '固定偏好', '审批记录', extra))
        assert stats['input_estimate'] > metering.estimate(text)
        if auto and not extra:
            assert stats['input_estimate'] <= rep['work_budget'] and rep['layers_tokens']['L5'] > 0
        return text, stats['input_estimate']

    first = prompt(dict(level=0))
    tight = prompt(dict(level=4))
    assert tight[1] < first[1] and prompt(dict(streak=8)) == tight
    assert prompt(dict(level=0, streak=8)) == first
    assert prompt(dict(level=4), extra='全部约束。' * 6000)[1] > 30000
    full, _ = prompt(dict(level=4), auto=False)
    assert '\n'.join(node['steps']) in full and full.count('早期背景') == 120
    try:
        engine._prompt(chat, '禁止截断' * 400, dict(context_window_tokens=1024, _compact_limit=0), '', None, {})
    except engine.PromptBlocked:
        pass
    else:
        raise AssertionError('关闭自动压缩时，超过物理窗口应中止而非截断')
    print('P63 八类整包预算、固定要求、压力恢复与禁用裁剪 OK')


def check_current_context():
    """按原任务末段构造合成的长任务书与排障回执，禁止读取用户数据库或调用供应商。"""
    room = dict(id='boss', level=2)
    message = ('先开发后最终验收\n## 原则\n保持现有数据\n## 早期界面\n' + '模拟早期说明。' * 1100 +
               '\n\n不得修改用户文件。\n## Gradle\n当前依赖\n## 交付\n核对全部条款')
    node = tasks.node('main', 'boss', message)
    node.update(calls=100, tool_names=['read_result', 'read_file'])
    stage = dict(title='Gradle', status='进行中', note='排查构建')
    tree = dict(nodes=[node], calls=100, work_plan=dict(stages=[stage], revision=1))
    def kind(*tools, failed=False):
        node['tool_receipts'] = [dict(tool=x, turn=99, result=dict(status='failed' if failed else 'success')) for x in tools]
        return context_assembler.work_budget(tree, node, window=1000000)['kind']
    assert kind('get_task_status') == 'simple_status' and kind('search_code') == 'file_locate'
    assert kind('read_file', 'read_result') == 'single_question'
    assert kind('edit_file') == 'single_module' and kind('apply_patch') == 'cross_file'
    assert kind('run_program', 'run_program', failed=True) == 'complex_debug'
    assert kind('run_program', failed=True) == 'single_question'
    assert kind('read_handoff') == 'phase_handoff'
    stage['status'] = '受阻'
    assert kind('update_plan') == 'single_question'
    stage['status'] = '进行中'
    node['steps'] = [json.dumps(['read_file', dict(path=f'file{i}.py'), '数据'*900+f' 第{i}份'], ensure_ascii=False) for i in range(64)]
    node['steps'].append('上级补充指令：仅限当前项目')
    node['steps'].append(json.dumps(['run_program', {}, '退出码 1，验证失败：缺少依赖'], ensure_ascii=False))
    assert kind('run_program', failed=True) == 'single_question'
    def build(**opts):
        return context_assembler.assemble(tree, node, room, window=1000000, scale=1.64,
                    tools=opts.pop('tools', node['tool_names']), **opts)
    steps = list(node['steps'])
    now = build()
    assert '模拟早期说明' not in now['message'] and now['report']['brief_saved_chars'] > 5000
    assert all(word in now['message'] for word in ['不得修改用户文件', '当前依赖', '仅限当前项目', '缺少依赖', 'id="task"'])
    assert message in build(auto_compact=False)['message'] and message in build(tools=[])['message']
    assert message in build(recovery_note='断点核实')['message']
    assert node['message'] == message and node['steps'] == steps
    for start in range(0, len(message), 600):
        page = work_state.open_result(None, tree, node, room, dict(id='task', offset=start, limit=600))
        assert page.partition('\n')[2] == message[start:start+600] and not getattr(page, 'complete', False)
    node['tool_names'] = ['read_file']
    try:
        work_state.open_result(None, tree, node, room, dict(id='task'))
    except ValueError:
        pass
    else:
        raise AssertionError('禁止无工具权限回查')
    node['tool_names'].append('read_result')
    stage['status'] = '已完成'
    assert kind('update_plan') == 'final_acceptance' and message in build()['message']
    # 同一份合成快照、相同失败回执，只替换旧分类的固定档位。不是实付金额对比。
    stage['status'] = '进行中'
    kind('run_program', failed=True)
    with patch.object(context_assembler, 'work_budget', return_value=dict(budget=65536, base_budget=65536,
                      level=0, kind='final_acceptance', reason='旧版对照')):
        old = build()
    before, after = (metering.calibrated_estimate(r['message'], 1.64) for r in (old, now))
    assert after < before and '缺少依赖' in old['message']
    print('P78/P80/P82 活动分档、完整回查、权限隔离、合成任务工作消息估算对照 OK', before, after)


def check_large_read_context():
    node = tasks.node('main', 'boss', '核对工作区改动')
    tree = dict(nodes=[node], scheduled=False, workspace_epoch=0, calls=40)
    room = dict(id='boss', level=1)
    rows = [dict(tool='read_file', args=dict(path='legacy.py', ranges=[[1, 20], [90, 99]]), output='z' * 8000),
            dict(tool='search_files', args=dict(query='missing'), error='旧批次失败：路径错误')]
    steps = [json.dumps(['batch_readonly', {}, json.dumps(rows, ensure_ascii=False)], ensure_ascii=False)]
    for i in range(100):
        name = 'read_file' if i % 2 else 'search_code'
        args = dict(path=f'src/m{i}.py', start_line=50) if i % 2 else dict(query=f'sym_{i}', offset=i)
        steps.append(json.dumps([name, args, 'x' * 4000 + f'MIDDLE_{i}!' + 'y' * 4000]))
    protected = [json.dumps([name, dict(path='result.py'), 'a' * 600 + name + 'b' * 600])
                 for name in ('write_file', 'project_test', 'read_subtask_result', 'file_diff')]
    protected.append('第 1 项 read_file 失败：请核对模块路径')
    steps[92:92] = protected
    node.update(steps=list(steps), tool_receipts=[dict(turn=40)] * 8)
    # 显式 15% 仍可用于百万窗口，不随默认值变化；同一工作在 25% 下仍使用原软预算。
    defaults = context_assembler.assemble(tree, node, room, window=1000000, scale=1.05)
    assert defaults['report']['compact_hard_limit'] == 250000
    room = dict(room, compact_percent=15)
    assert idle_context.compact_threshold(1000000, room) == 150000
    normal = context_assembler.assemble(tree, node, room, window=1000000, scale=1.05)
    assert 16000 < normal['report']['layers_tokens']['L3'] <= normal['report']['work_budget']
    assert normal['report']['compact_percent'] == 15 and normal['report']['threshold_triggered'] is True
    assert 'MIDDLE_1!' not in normal['step_text'] and 'MIDDLE_99!' in normal['step_text']
    # 连续多轮组装同一批回执，不得把旧节选计为新压缩，也不能因动态阈值抬升而回填。
    ongoing = dict(node)
    def assemble_turn(**kw):
        return context_assembler.assemble(tree, ongoing, room, window=1000000, scale=1.05, remember_excerpts=True, **kw)
    first = assemble_turn()
    assert first['report']['threshold_triggered'] and ongoing['read_excerpts']['keys']
    for _ in range(8):
        current = assemble_turn()
        assert not current['report']['threshold_triggered'] and current['step_text']==first['step_text']
    ongoing['compact_state'] = dict(base=15,offset=10)
    assert assemble_turn()['step_text']==first['step_text']
    assert 'MIDDLE_1!' in assemble_turn(auto_compact=False)['step_text']
    ongoing['steps'] = steps + [steps[2]]
    assert 'MIDDLE_1!' in assemble_turn()['step_text'] and node['steps']==steps
    assert all(s in normal['step_text'] for s in protected + steps[-8:])
    raised_node = dict(node, compact_state=dict(base=15, offset=10, recent=[], calm_turns=0, last_compact_at=0.0, last_bump_at=0.0, last_decay_at=0.0))
    raised = context_assembler.assemble(tree, raised_node, room, window=1000000, scale=1.05)
    assert raised['report']['compact_percent'] == 15
    assert raised['step_text'] == normal['step_text']
    high = context_assembler.assemble(tree, node, dict(room, compact_percent=80), window=1000000, scale=1.05)
    assert not high['report']['threshold_triggered'] and high['report']['step_trimmed_chars'] > 0
    assert high['report']['work_budget'] == normal['report']['work_budget'] == defaults['report']['work_budget']
    assert high['report']['compact_hard_limit'] == 800000
    unbounded, stats = work_state.context_with_stats(tree, node, dict(room, compact_percent=80), 1000000, scale=1.05)
    assert stats['trimmed_chars'] == 0 and '\n'.join(steps) in unbounded
    # 小阈值仍可深度节选，但必须保留整批新回执、错误和验证结果。
    out = context_assembler.assemble(tree, node, dict(room, compact_percent=5), window=1000000, scale=1.05)
    text = out['step_text']
    assert node['steps'] == steps and all(s in text for s in protected + steps[-8:])
    assert 'legacy.py' in text and '旧批次失败' in text
    # 只按配置阈值压缩时，较早查询的路径、搜索词依然可回查。
    hard_only, _ = work_state.context_with_stats(tree, node, dict(room, compact_percent=5), 1000000, scale=1.05)
    assert 'src/m1.py' in hard_only and 'sym_0' in hard_only
    assert 'MIDDLE_1!' not in text and out['report']['condensed_reads'] > 80
    assert out['report']['layers_tokens']['L3'] < 45000
    full = context_assembler.assemble(tree, node, room, window=1000000, auto_compact=False)
    assert '\n'.join(steps) in full['step_text'] and full['report']['step_trimmed_chars'] == 0
    assert full['report']['layers_tokens']['L3'] > 150000

    # 60 万字符并不等价于 20 万 Token。重复执行也不能虚增压力。
    node['steps'] = steps[:85] * 2
    below = context_assembler.assemble(tree, node, dict(room, compact_percent=20), window=1000000, scale=1.05)
    assert not below['report']['threshold_triggered'] and below['report']['step_dedup_chars'] > 600000
    dedup, stats = work_state.context_with_stats(tree, node, dict(room, compact_percent=20), 1000000, scale=1.05)
    assert 600000 < len(dedup) < 800000 and not stats['trimmed_chars']
    assert all(s in dedup for s in steps[:85])
    smaller = context_assembler.assemble(tree, node, room, window=500000, scale=1.05)
    assert smaller['report']['step_trimmed_chars'] > 0 and smaller['report']['threshold_triggered']


def check_versioned_ranges():
    node = tasks.node('main', 'boss', '核对两个页段')
    tree = dict(nodes=[node], scheduled=False, workspace_epoch=0, calls=4)
    room = dict(id='boss', level=1)
    node['work_scope'] = work_state._scope(room)
    lines = [f'LINE_{i:03d}__' + 'x' * 150 for i in range(1, 101)]

    def record(args, ranges, *, version='v1', framed=False, truncated=False):
        text = ['【宿主头】'] if framed else []
        for a, b in ranges:
            if len(ranges) > 1:
                text.append(f'【第 {a}-{b} 行】')
            text.extend(lines[a-1:b])
        out = source_tools.ReadResult('\n'.join(text), version, ranges, len(lines), framed=framed, truncated=truncated)
        work_state.receipt(node, dict(tool='read_file', args=args), out)
        node['steps'].append(json.dumps(['read_file', args, out], ensure_ascii=False))

    record(dict(path='src/file.py', ranges=[[1, 40], [81, 100]]), [[1, 40], [81, 100]], framed=True)
    record(dict(path='src/file.py', start_line=21, end_line=90), [[21, 90]])
    record(dict(path='src/file.py', head=12), [[1, 12]], framed=True)
    saved = json.dumps(node, ensure_ascii=False)
    ctx = context_assembler.assemble(tree, node, room, window=272000)
    text = ctx['step_text']
    assert all(text.count(line) == 1 for line in lines)
    assert '第 13-20 行' in text and '第 91-100 行' in text
    assert ctx['report']['step_dedup_chars'] > 6000 and ctx['report']['condensed_reads'] == 1
    # 原始 142 行约 5.8K，去重后 100 行约 4.2K，5K 门槛不应丢掉未覆盖行。
    edge = context_assembler.assemble(tree, node, dict(room, compact_percent=20), window=25000)
    assert edge['report']['step_trimmed_chars'] == 0 and all(line in edge['step_text'] for line in lines)
    assert json.dumps(node, ensure_ascii=False) == saved
    full = context_assembler.assemble(tree, node, room, window=272000, auto_compact=False)
    assert '\n'.join(node['steps']) in full['step_text']
    # 路径、编码、版本、强制复查、截断任一不匹配时不能用旧覆盖替代。
    record(dict(path='src/file.py', head=12), [[1, 12]], version='v2', framed=True)
    record(dict(path='other.py', head=12), [[1, 12]], framed=True)
    record(dict(path='src/file.py', head=12, encoding='gbk'), [[1, 12]], framed=True)
    record(dict(path='src/file.py', head=12, fresh=True), [[1, 12]], framed=True)
    record(dict(path='src/file.py', end_line=12), [[1, 12]], truncated=True)
    text, _ = work_state.context_with_stats(tree, node, room, 272000)
    assert text.count(lines[0]) == 5 and text.count(lines[-1]) == 1
    assert node['steps'][-2] in text and node['steps'][-1] in text
    # 第一条被末条完全覆盖。预估去重后仍超 6000，不能再按原始长度扣一次而漏掉中间文件。
    node.update(steps=[], evidence=[])
    record(dict(path='a.py', head=80), [[1, 80]])
    record(dict(path='b.py', head=80), [[1, 80]])
    record(dict(path='a.py', head=81), [[1, 81]])
    tight = context_assembler.assemble(tree, node, dict(room, compact_percent=15), window=30000)
    assert tight['report']['layers_tokens']['L3'] < 4200 and node['steps'][-1] in tight['step_text']
    assert tight['step_text'].count(lines[40]) == 1
    print('P48 同版多段只保留未覆盖行，异版、异路径、异编码、新鲜读取、截断及禁用压缩隔离 OK')


def check_relevance_and_layers():
    boss = tasks.node('main', 'boss', '整合办公室横向剖面与管理逻辑方案')
    c1 = tasks.node('boss', 'emp1', '横向剖面', parent=boss['id'], action='delegate')
    c2 = tasks.node('boss', 'emp2', '管理逻辑', parent=boss['id'], action='delegate')
    c1['state'] = c2['state'] = '已完成'
    subtask_results.record_output(c1, '横向剖面长方案：\n' + '空间互动细节。' * 250)
    subtask_results.record_output(c2, '管理逻辑短方案：权限清晰、成本可控。')
    boss['tool_names'] = ['read_file', 'search_code', 'inspect_subtasks', 'run_test', 'read_subtask_result']
    boss['work_scope'] = work_state._scope({'id': 'boss', 'level': 1, 'mounts': ['x'], 'mode': 'controlled'})
    # 塞入 25 条 read_file 索引 + 1 条协作索引 + 1 条测试失败索引
    boss['work_index'] = [
        dict(id=f'R{i:03d}', name='read_file', folder='D1', path=f'src/mod_{i}.py', ranges='1-100',
             epoch=0, summary=f'def fn_{i}(): pass', key=f'k{i}', version='v1', stamp=[1, 1, 1, 1])
        for i in range(25)
    ] + [
        dict(id='RSUB', name='inspect_subtasks', folder='', path='', epoch=0,
             summary='横向剖面已完成', key='ksub'),
        dict(id='RTST', name='run_test', folder='', path='', epoch=0,
             summary='退出码 1 失败：办公室布局断言未过', key='ktst'),
    ]
    tree = dict(id=boss['id'], nodes=[boss, c1, c2], scheduled=False, workspace_epoch=0, calls=5,
                work_plan=dict(stages=[dict(title='整合横向剖面与管理逻辑', status='进行中', note='结合员工反馈')]))
    room = {'id': 'boss', 'level': 1, 'mounts': ['x'], 'mode': 'controlled'}
    with patch('orchestra.work_state._current', return_value=True):
        idx = work_state.index_text(tree, boss, room, 1800, stage='横向剖面', query_terms=('办公室',))
    # 协作结果与测试结果优先保留，不会被 25 条 read_file 挤掉（Bug 09/10/11）
    assert 'RSUB' in idx and 'RTST' in idx, idx

    # 六层组装输出完整结构化报告且无正文泄露
    boss['steps'] = [json.dumps(['read_file', {'path': f'f{i}.py'}, 'x' * 3000]) for i in range(15)]
    res = context_assembler.assemble(tree, boss, room, window=16000, scale=1.2,
                                     rooms={'emp1': {'name': '员工-1'}, 'emp2': {'name': '员工-2'}})
    rep = res['report']
    assert '员工-2' in res['message'] and '管理逻辑短方案' in res['message']
    assert 'read_subtask_result' in res['message']
    assert rep['window'] == 16000 and rep['token_scale'] == 1.2
    assert 'L0_L1' in rep['layers_tokens'] and 'L2' in rep['layers_tokens'] and 'L3' in rep['layers_tokens']
    assert '管理逻辑短方案' not in json.dumps(rep, ensure_ascii=False)


def check_notes_and_final_budget():
    # Bug 13：notes 超过剩余预算时按行逐段保留，而非整体丢弃
    notes = '\n'.join(f'重要经验第 {i} 条：保持结构清晰并核对验收标准。' for i in range(120))
    chat = dict(provider='api', agent=False, memory='偏好', history=[], sid='')
    ctx = dict(profile=dict(protocol='openai', family='chatgpt'), tools={}, policy='auto',
               info={}, notes=notes, context_window_tokens=1200)
    prefix, bg, current = engine._prompt(chat, '请整理方案', ctx, '', None, {})
    assert '重要经验第 0 条' in prefix, prefix[:300]
    assert ctx['_prompt_stats']['trimmed_chars'] > 0
    assert metering.estimate(prefix + bg + current) <= 900

    # Bug 14：大窗口下固定内容+当前消息仍超限时触发统一最终预算安全节选
    huge_msg = '原始任务头部要求\n' + ('冗长正文内容。' * 2500) + '\n结尾验收标准'
    ctx2 = dict(profile=dict(protocol='openai', family='chatgpt'), tools={}, policy='auto',
                info={}, notes='短偏好', context_window_tokens=2000)
    p2, bg2, c2 = engine._prompt(chat, huge_msg, ctx2, '', None, {})
    assert '安全节选' in c2 and '原始任务头部要求' in c2 and '结尾验收标准' in c2
    assert metering.estimate(p2 + bg2 + c2) <= 1650

    # 即便无历史、无记忆也须走相同的最终检查，当前追加段不允许中间截断。
    tail = '【补充】' + '甲' * 150 + '中间值-42' + '乙' * 180
    for notes in ('', '短偏好'):
        context = dict(ctx2, notes=notes, _instruction_tail=tail)
        text = ''.join(engine._prompt(chat, huge_msg + tail, context, '', None, {}))
        assert text.endswith(tail) and metering.estimate(text) <= 1500
        assert context['_prompt_stats']['trimmed_chars'] > 0
        try:
            engine._prompt(chat, huge_msg, dict(context, _instruction_tail=huge_msg), '', None, {})
        except ValueError as exc:
            assert '预算不足' in str(exc)
        else:
            raise AssertionError('超长补充不可静默裁掉')


def check_forced_compaction():
    from orchestra import runtime
    # 恰好达到阈值就折叠，按供应商实测倍率校正，不再等到窗口的 75%。
    steps = ['甲' * 50000, '乙' * 49999]
    node = dict(steps=steps)
    assert not work_state.fold(node, 1000000, runtime._compact_steps, scale=2.5)[1]
    assert work_state.fold(node, 1000000, runtime._compact_steps, force=True)[1]
    steps[-1] += '乙'
    folded, changed = work_state.fold(node, 1000000, runtime._compact_steps, scale=2.5)
    assert changed and len(folded[1]) < 1000 and folded[-1] == steps[-1]
    # 复现大批非读搜回执，不能只节选读文件，完全跳过其他工具。
    boss = tasks.node('main', 'boss', '必须保留任务约束，不能更改权限')
    boss['steps'] = [json.dumps(['run_program', {'id': i}, '中'*12000+f'最新结论{i}'], ensure_ascii=False) for i in range(36)]
    tree = dict(nodes=[boss], scheduled=False)
    result = context_assembler.assemble(tree, boss, dict(id='boss'), window=1000000)
    assert '最新结论35' in result['message'] and metering.estimate(result['message']) < 150000
    # 工作资料本身没超，但加上历史、审批、工具、系统与插话后超出，必须在发送前二次压缩。
    tail = '最新插话：保持当前限制'
    # 模拟二次发送时更换模型、插入长协议，既不能依靠软预算阻断，也不能忽略硬预算。
    start, end = result['step_span']
    old_steps = '早' * 72000
    message = result['message'][:start] + old_steps + result['message'][start:] + tail
    chat = dict(provider='api', agent=False, memory='固定记忆', history=[dict(user='待确认', pending=True),dict(user='旧'*80000)])
    ctx = dict(profile=dict(protocol='openai', family='chatgpt'), tools={'read_file':'path'}, policy='auto',
               info={}, notes='备注', context_window_tokens=1000000, _step_span=(start, end + len(old_steps)),
               _context_report=result['report'], _work_budget=result['report']['work_budget'],
               token_scale=1.84, _instruction_tail=tail, _compact_limit=150000)
    with patch.object(ai, 'check_profile'), patch.object(ai, 'chat_messages', return_value='好') as send:
        engine.turn(chat, message, ROOT, ctx)
        actual = send.call_args.args[1] + send.call_args.args[2][-1]['content']
        assert all(k in actual for k in (boss['message'], '最新结论35', '待确认', '固定记忆', '早期回执已压缩'))
        assert actual.endswith(tail) and ctx['_prompt_stats']['input_estimate'] < 150000
        assert (metering.estimate(ctx['meter_prompt']) + ctx['_overhead_tokens']) * 1.84 < 150000
        for opts in [dict(_require_full=True), dict(_step_span=None), dict(_compact_limit=30)]:
            try:
                engine.turn(chat, message, ROOT, dict(ctx, **opts))
            except engine.PromptBlocked:
                continue
            raise AssertionError('固定段超限不应发送')
        assert send.call_count == 1
        engine.turn(chat, message, ROOT, dict(ctx, _compact_limit=0))
        assert send.call_count == 2 and message in send.call_args.args[2][-1]['content']


if __name__ == '__main__':
    check_budgets_and_scale()
    check_work_budget()
    check_current_context()
    check_large_read_context()
    check_versioned_ranges()
    check_relevance_and_layers()
    check_notes_and_final_budget()
    check_forced_compaction()
    print('Orchestra P48 OK')
