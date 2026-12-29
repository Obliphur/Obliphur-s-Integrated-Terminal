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
            repeated_ops=2, folded_steps=1, subtasks_inline=1, subtasks_summary=1,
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


if __name__ == '__main__':
    check_diagnostics_and_privacy()
    check_stress_and_normal_paging()
    root = Path(tempstore.mkdtemp('misc', prefix='orchestra-p50-'))
    try:
        check_full_office_replay(root)
        print('Orchestra P50 OK')
    finally:
        shutil.rmtree(root, ignore_errors=True)
